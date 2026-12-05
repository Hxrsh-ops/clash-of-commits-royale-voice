"""Local mock integration for the existing dashboard. Start via main.py --dashboard."""
import asyncio
from collections import deque
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from threading import Event, Lock, Thread
from time import monotonic

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from config import ROOT
from controller.action_executor import MockActionExecutor
from controller.command_queue import CommandQueue
from controller.controller_service import ControllerService
from controller.ui_executor import MockUiExecutor
from core.game_state import GameStateStore
from core.schemas import ActionResult
from vision.vision_service import publish_mock_state
from voice.parser import CommandParser, UiCommand
from voice.voice_service import VoiceService


class History:
    def __init__(self):
        self.lock = Lock()
        self.items = deque(maxlen=100)
        self.version = 0
        self.voice_events = deque(maxlen=32)

    def voice_event(self, event):
        with self.lock:
            self.voice_events.append(event)
            self.version += 1

    def publish(self, result: ActionResult):
        command = result.command
        with self.lock:
            self.version += 1
            self.items.append(dict(event_id=f"{command.id}:{result.status}", command_id=command.id,
                                   card_name=command.card, zone=command.location, status=result.status,
                                   reason=result.message, latency={"total_ms": round(result.latency_ms, 2)}))

    def publish_ui(self, command: UiCommand, status: str, message: str):
        number = "" if command.number is None else str(command.number)
        with self.lock:
            self.version += 1
            self.items.append(dict(event_id=f"{command.id}:{status}", command_id=command.id,
                                   card_name=f"UI {command.action}", zone=number, status=status,
                                   reason=message,
                                   latency={"total_ms": round((monotonic() - command.timestamp) * 1000, 2)}))


class Typed(BaseModel):
    text: str = Field(min_length=1, max_length=250)


def run_ui(command: UiCommand) -> str:
    """Execute a menu/button action (voice or typed). Paused -> rejected, like card plays."""
    service = app.state.controller
    if service.commands.paused:
        service.events.publish_ui(command, "rejected", "Controller paused")
        return "rejected"
    try:
        message = app.state.ui_executor.execute(command)
    except Exception as exc:
        service.events.publish_ui(command, "rejected", str(exc))
        return "rejected"
    service.events.publish_ui(command, "dispatched", message)
    return "dispatched"


def control(service, action):
    if action == "pause":
        service.pause()
    else:
        service.commands.resume()


@asynccontextmanager
async def lifespan(app):
    states, queue, history = GameStateStore(), CommandQueue(), History()
    adapter = MockActionExecutor(states)
    service = ControllerService(queue, states, history, adapter)
    app.state.controller = service
    app.state.ui_executor = MockUiExecutor()
    app.state.voice = None
    app.state.voice_lock = asyncio.Lock()
    publish_mock_state(states)
    worker = Thread(target=service.run)
    worker.start()

    async def observe():
        while True:
            await asyncio.sleep(0.08)
            with queue.lock:
                states.update(replace(states.latest(), timestamp=monotonic()))

    task = asyncio.create_task(observe())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await stop_voice()
        service.stop()
        await asyncio.to_thread(worker.join)


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def add_security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
    return response


def snapshot(service):
    with service.commands.lock, service.events.lock:
        state = service.states.latest()
        voice = app.state.voice
        listening = bool(voice and voice.ready.is_set() and voice.is_alive() and not voice.error)
        return dict(type="init", version=service.events.version, history=list(service.events.items),
                    state=dict(listening=listening, voice_error=str(voice.error) if voice and voice.error else None,
                               voice_events=list(service.events.voice_events), mode="controller_mock",
                               elixir=state.elixir, paused=service.commands.paused,
                               hand=[dict(slot=c.slot, card_name=c.name, cost=c.cost) for c in state.hand]))


@app.get("/api/state")
def state():
    return snapshot(app.state.controller)


@app.post("/api/command/stream-demo")
@app.post("/api/command/text")
def submit(body: Typed):
    parsed = CommandParser().parse(body.text, is_final=True)
    if parsed.control:
        control(app.state.controller, parsed.control)
        return {"ids": [], "control": parsed.control}
    if parsed.rejected or not parsed.actions:
        raise HTTPException(422, "; ".join(r.reason for r in parsed.rejected) or "No command recognized")
    queue = app.state.controller.commands
    if queue.paused:
        raise HTTPException(409, "Controller paused or queue unavailable")
    batch = parsed.commands
    if batch and not queue.submit_batch(batch):
        raise HTTPException(409, "Controller paused or queue unavailable")
    ui = [{"id": u.id, "action": u.action, "number": u.number, "status": run_ui(u)}
          for u in parsed.ui_commands]
    return {"ids": [c.id for c in batch], "ui": ui}


@app.post("/api/start")
async def start_voice():
    async with app.state.voice_lock:
        voice = app.state.voice
        if voice is None or not voice.is_alive():
            service = app.state.controller
            voice = VoiceService(service.commands, Event(), on_event=service.events.voice_event,
                                 on_control=lambda action: control(service, action),
                                 on_ui_command=run_ui)
            app.state.voice = voice
            voice.start()
        await asyncio.to_thread(voice.ready.wait)
        if voice.error or not voice.is_alive():
            raise HTTPException(503, str(voice.error or "Voice worker stopped"))
        return {"listening": True}


@app.post("/api/stop")
async def stop_voice():
    async with app.state.voice_lock:
        voice = app.state.voice
        if voice:
            voice.stop_event.set()
            app.state.controller.pause()
            await asyncio.to_thread(voice.join)
            app.state.voice = None
        app.state.controller.pause()
        return {"listening": False, "paused": True}


@app.post("/api/pause")
def pause():
    app.state.controller.pause()
    return {"paused": True}


@app.post("/api/resume")
def resume():
    app.state.controller.commands.resume()
    return {"paused": False}


@app.websocket("/ws")
@app.websocket("/ws/events")
async def events(socket: WebSocket):
    await socket.accept()
    last = None
    disconnected = asyncio.create_task(socket.receive())
    try:
        while not disconnected.done():
            payload = snapshot(app.state.controller)
            key = payload["version"], payload["state"]["paused"], payload["state"]["listening"], payload["state"]["voice_error"]
            if key != last:
                await socket.send_json(payload)
                last = key
            await asyncio.sleep(0.05)
    except (WebSocketDisconnect, OSError):
        pass
    finally:
        disconnected.cancel()
        with suppress(asyncio.CancelledError):
            await disconnected


dist = ROOT / "frontend" / "dist"
if dist.is_dir() and (dist.parent / "package.json").is_file():
    app.mount("/", StaticFiles(directory=dist, html=True))
else:
    public = ROOT / "frontend" / "public"

    @app.get("/")
    def dashboard():
        return FileResponse(public / "index-mock.html")

    @app.get("/controller-demo.js")
    def dashboard_script():
        return FileResponse(public / "controller-demo.js", media_type="text/javascript")
