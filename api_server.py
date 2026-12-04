"""Local mock integration for the existing dashboard. Start via main.py --dashboard."""
import asyncio
import re
from collections import deque
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from threading import Lock, Thread
from time import monotonic

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from config import ROOT
from controller.action_executor import MockActionExecutor
from controller.command_queue import CommandQueue
from controller.controller_service import ControllerService
from core.game_state import GameStateStore
from core.schemas import ActionResult, Command
from vision.vision_service import publish_mock_state


class History:
    def __init__(self):
        self.lock = Lock()
        self.items = deque(maxlen=100)
        self.version = 0

    def publish(self, result: ActionResult):
        command = result.command
        with self.lock:
            self.version += 1
            self.items.append(dict(event_id=f"{command.id}:{result.status}", command_id=command.id,
                                   card_name=command.card, zone=command.location, status=result.status,
                                   reason=result.message, latency={"total_ms": round(result.latency_ms, 2)}))


class Typed(BaseModel):
    text: str = Field(min_length=1, max_length=250)


def parse(text):
    # Deliberately narrow typed replay grammar. Voice recognition owns natural speech.
    commands = []
    for clause in re.split(r"(?:,\s*(?:then\s+)?|\s+(?:and then|then)\s+)", text.lower().strip()):
        match = re.fullmatch(r"(?:drop |deploy )?(valk(?:yrie)?|fireball) (?:in the |at the )?(middle|mid|right bridge|left bridge)[.!]?", clause.strip())
        if not match:
            raise HTTPException(422, "Use a card (Valk or Fireball) and middle, left bridge, or right bridge.")
        card, zone = match.groups()
        commands.append(Command("valkyrie" if card.startswith("valk") else card,
                                "middle" if zone == "mid" else zone.replace(" ", "_"), monotonic()))
    return commands


@asynccontextmanager
async def lifespan(app):
    states, queue, history = GameStateStore(), CommandQueue(), History()
    adapter = MockActionExecutor(states)
    service = ControllerService(queue, states, history, adapter)
    app.state.controller = service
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
        service.stop()
        await asyncio.to_thread(worker.join)


app = FastAPI(lifespan=lifespan)


def snapshot(service):
    with service.commands.lock, service.events.lock:
        state = service.states.latest()
        return dict(type="init", version=service.events.version, history=list(service.events.items),
                    state=dict(mode="controller_mock", elixir=state.elixir, paused=service.commands.paused,
                               hand=[dict(slot=c.slot, card_name=c.name, cost=c.cost) for c in state.hand]))


@app.get("/api/state")
def state():
    return snapshot(app.state.controller)


@app.post("/api/command/stream-demo")
@app.post("/api/command/text")
def submit(body: Typed):
    batch = parse(body.text)
    queue = app.state.controller.commands
    if not queue.submit_batch(batch):
        raise HTTPException(409, "Controller paused or queue unavailable")
    return {"ids": [c.id for c in batch]}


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
            key = payload["version"], payload["state"]["paused"]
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
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True))
else:
    public = ROOT / "frontend" / "public"

    @app.get("/")
    def dashboard():
        return FileResponse(public / "index-mock.html")

    @app.get("/controller-demo.js")
    def dashboard_script():
        return FileResponse(public / "controller-demo.js", media_type="text/javascript")
