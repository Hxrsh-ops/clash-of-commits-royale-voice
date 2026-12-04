"""
Central FastAPI + WebSocket Hub for Voice-to-Action Clash Royale Controller.
Coordinates:
  - Always-On Streaming Voice (Member 1)
  - Incremental Mid-Sentence Clause Parser (Member 1)
  - OpenCV Vision + Live Match Simulator (Member 2)
  - Smart Elixir Queue + Persistent ADB/scrcpy Driver (Member 3)
  - Local llama3.1:8b Post-Match AI Coach (Member 4)
"""

from __future__ import annotations

import asyncio
import subprocess
import time
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.config import OLLAMA_BASE_URL, OLLAMA_MODEL
from backend.core.coach import generate_coach_report
from backend.core.incremental_parser import IncrementalCommandParser
from backend.core.knowledge_base import knowledge
from backend.core.models import CalibrationConfig
from backend.core.voice_stream import AlwaysOnVoiceEngine, list_input_devices
from backend.modules.account_learner import (
    annotate_live_frame_b64,
    grab_scrcpy_or_adb_frame,
    load_learned_profile,
    scan_account_from_frame,
)
from backend.modules.calibrator import (
    build_proportional_calibration,
    detect_scrcpy_window,
    render_calibration_preview_b64,
)
from backend.modules.stream_grabber import LiveStreamGrabber
from backend.modules.vision import VisionEngine, save_calibration
from backend.services.adb_driver import AdbScrcpyDriver
from backend.services.queue_manager import ElixirQueueManager


class TextCommandRequest(BaseModel):
    text: str
    is_final: bool = True
    asr_ms: float = 0.0


class StreamSimulateRequest(BaseModel):
    text: str
    step_delay_ms: int = 180


class ModeRequest(BaseModel):
    mode: str  # "simulation" | "scrcpy_adb"


class GameModeRequest(BaseModel):
    game_mode: str  # standard_1v1 | double_elixir | triple_elixir | sudden_death | ramp_up | rage


class ThreatRequest(BaseModel):
    lane: str = "right"
    intensity: float = 0.9


class VoiceToggleRequest(BaseModel):
    armed: bool


class WakeConfigRequest(BaseModel):
    awake: bool | None = None
    require_wake_word: bool | None = None


class MicDeviceRequest(BaseModel):
    device_index: int | None = None


vision_engine = VisionEngine()
stream_grabber = LiveStreamGrabber()
adb_driver = AdbScrcpyDriver()
queue_manager = ElixirQueueManager(vision_engine, adb_driver)
parser = IncrementalCommandParser()
ws_clients: set[WebSocket] = set()
event_loop: asyncio.AbstractEventLoop | None = None

live_transcript_state: dict[str, Any] = {
    "raw_text": "",
    "consumed_len": 0,
    "is_final": True,
    "audio_level": 0.0,
    "speech_active": False,
}


async def broadcast(payload: dict[str, Any]) -> None:
    dead: list[WebSocket] = []
    for ws in list(ws_clients):
        try:
            await ws.send_json(payload)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


def process_transcript_text(text: str, is_final: bool = True, asr_ms: float = 0.0) -> list[dict[str, Any]]:
    live_transcript_state["raw_text"] = text
    live_transcript_state["is_final"] = is_final
    clauses = parser.feed_partial(text, is_final=is_final)
    live_transcript_state["consumed_len"] = parser.consumed_len

    state, vision_ms = vision_engine.step_and_read(
        adb_connected=adb_driver.connected_device is not None,
        adb_device=adb_driver.connected_device,
        latest_frame=stream_grabber.latest_frame,
        screen_context=stream_grabber.screen_context,
        stream_source=stream_grabber.source,
        stream_fps=stream_grabber.fps,
    )
    events_out: list[dict[str, Any]] = []
    for cl in clauses:
        ev = queue_manager.submit_clause(cl, state, vision_ms=vision_ms, asr_ms=asr_ms)
        events_out.append(ev.model_dump())
    return events_out


def _voice_on_partial(text: str, is_final: bool, asr_ms: float) -> None:
    events = process_transcript_text(text, is_final=is_final, asr_ms=asr_ms)
    if event_loop and event_loop.is_running():
        asyncio.run_coroutine_threadsafe(
            broadcast(
                {
                    "type": "transcript",
                    "transcript": dict(live_transcript_state),
                    "events": events,
                }
            ),
            event_loop,
        )


def _voice_on_level(level: float, speech_active: bool) -> None:
    live_transcript_state["audio_level"] = level
    live_transcript_state["speech_active"] = speech_active


voice_engine = AlwaysOnVoiceEngine(on_partial=_voice_on_partial, on_audio_level=_voice_on_level)


async def _background_tick() -> None:
    adb_check_counter = 0
    while True:
        await asyncio.sleep(0.08)
        adb_check_counter += 1
        if adb_check_counter % 25 == 0:
            dev = adb_driver.check_device()
            stream_grabber.set_adb(adb_driver.adb_path, dev)

        state, vision_ms = vision_engine.step_and_read(
            adb_connected=adb_driver.connected_device is not None,
            adb_device=adb_driver.connected_device,
            latest_frame=stream_grabber.latest_frame,
            screen_context=stream_grabber.screen_context,
            stream_source=stream_grabber.source,
            stream_fps=stream_grabber.fps,
        )
        fired = queue_manager.tick_queue(state, vision_ms=vision_ms)
        if fired:
            state, _ = vision_engine.step_and_read(
                adb_connected=adb_driver.connected_device is not None,
                adb_device=adb_driver.connected_device,
                latest_frame=stream_grabber.latest_frame,
                screen_context=stream_grabber.screen_context,
                stream_source=stream_grabber.source,
                stream_fps=stream_grabber.fps,
            )

        await broadcast(
            {
                "type": "tick",
                "state": state.model_dump(),
                "queue": [
                    {
                        "card": q.clause.card_name or q.clause.intent,
                        "zone": q.clause.zone,
                        "raw": q.clause.raw_text,
                    }
                    for q in queue_manager.pending
                ],
                "transcript": dict(live_transcript_state),
                "voice": {
                    "armed": voice_engine.armed,
                    "engine": voice_engine.engine_name,
                    "device_index": voice_engine.device_index,
                    "model_loaded": voice_engine.model_loaded,
                    "ambient_rms": round(voice_engine.ambient_rms, 4),
                    "awake": parser.awake,
                    "require_wake_word": parser.require_wake_word,
                    "error": voice_engine.last_error,
                },
                "new_events": [e.model_dump() for e in fired],
            }
        )


def _ensure_ollama_running() -> None:
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        op.open(f"{OLLAMA_BASE_URL}/api/tags", timeout=1.5).close()
        return
    except Exception:
        pass
    try:
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except Exception:
        pass


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    global event_loop
    event_loop = asyncio.get_running_loop()
    _ensure_ollama_running()
    dev = adb_driver.check_device()
    stream_grabber.set_adb(adb_driver.adb_path, dev)
    stream_grabber.start()
    if dev:
        vision_engine.mode = "scrcpy_adb"
        psize = adb_driver.get_phone_size()
        if psize:
            vision_engine.calibration.phone_size = psize
    task = asyncio.create_task(_background_tick())
    try:
        yield
    finally:
        task.cancel()
        stream_grabber.stop()
        voice_engine.stop()


app = FastAPI(title="LEXI — Clash Royale AI Trainer Engine", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

_CARDS_DIR = Path(__file__).resolve().parent.parent / "demo_workspace" / "card_templates"
if _CARDS_DIR.exists():
    app.mount("/static/cards", StaticFiles(directory=str(_CARDS_DIR)), name="cards")


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "status": "ready",
        "mode": vision_engine.mode,
        "adb_binary": adb_driver.adb_path is not None,
        "scrcpy_binary": adb_driver.scrcpy_path is not None,
        "adb_device": adb_driver.connected_device,
        "ollama_url": OLLAMA_BASE_URL,
        "model": OLLAMA_MODEL,
        "voice_armed": voice_engine.armed,
    }


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    state, _ = vision_engine.step_and_read(
        adb_connected=adb_driver.connected_device is not None,
        adb_device=adb_driver.connected_device,
    )
    return {
        "state": state.model_dump(),
        "history": [e.model_dump() for e in queue_manager.history[-25:]],
        "queue": [q.clause.model_dump() for q in queue_manager.pending],
    }


@app.post("/api/command/text")
async def command_text(req: TextCommandRequest) -> dict[str, Any]:
    events = process_transcript_text(req.text, is_final=req.is_final, asr_ms=req.asr_ms)
    await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": events})
    return {"events": events, "consumed_len": parser.consumed_len}


@app.post("/api/command/stream-demo")
async def stream_demo(req: StreamSimulateRequest) -> dict[str, Any]:
    """
    Simulates real-time word-by-word ASR streaming so you can watch
    'deploy valkyrie in the middle' execute BEFORE 'and then defend right' finishes!
    """
    words = req.text.split()
    all_events: list[dict[str, Any]] = []
    parser.reset_utterance()
    for i in range(1, len(words) + 1):
        partial = " ".join(words[:i])
        is_final = i == len(words)
        evs = process_transcript_text(partial, is_final=is_final, asr_ms=85.0)
        all_events.extend(evs)
        await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": evs})
        if not is_final:
            await asyncio.sleep(req.step_delay_ms / 1000.0)
    return {"events": all_events}


@app.post("/api/voice/arm")
def toggle_voice(req: VoiceToggleRequest) -> dict[str, Any]:
    voice_engine.set_armed(req.armed)
    return {"armed": voice_engine.armed, "engine": voice_engine.engine_name, "error": voice_engine.last_error}


@app.get("/api/voice/devices")
def voice_devices() -> dict[str, Any]:
    return {"devices": list_input_devices(), "selected": voice_engine.device_index}


@app.post("/api/voice/device")
def set_voice_device(req: MicDeviceRequest) -> dict[str, Any]:
    voice_engine.set_device(req.device_index)
    return {"selected": voice_engine.device_index, "armed": voice_engine.armed}


@app.post("/api/mode")
def set_mode(req: ModeRequest) -> dict[str, Any]:
    if req.mode in ("simulation", "scrcpy_adb"):
        vision_engine.mode = req.mode
    return {"mode": vision_engine.mode}


@app.post("/api/game-mode")
def set_game_mode(req: GameModeRequest) -> dict[str, Any]:
    allowed = {"standard_1v1", "double_elixir", "triple_elixir", "sudden_death", "ramp_up", "rage"}
    if req.game_mode in allowed:
        vision_engine.game_mode = req.game_mode
    return {"game_mode": vision_engine.game_mode}


@app.post("/api/calibration/auto-scrcpy")
def auto_calibrate_scrcpy() -> dict[str, Any]:
    win_rect = detect_scrcpy_window(vision_engine.calibration.window_title)
    if not win_rect:
        return {"ok": False, "error": "No open scrcpy window found. Launch scrcpy first."}
    cfg = build_proportional_calibration(win_rect, vision_engine.calibration.window_title)
    vision_engine.calibration = cfg
    save_calibration(cfg)
    return {"ok": True, "win_rect": win_rect, "calibration": cfg.model_dump()}


@app.get("/api/calibration/preview")
def preview_calibration() -> dict[str, Any]:
    return render_calibration_preview_b64(vision_engine.calibration)


@app.post("/api/threat/inject")
def inject_threat(req: ThreatRequest) -> dict[str, Any]:
    sig = vision_engine.inject_threat(req.lane, req.intensity)
    return sig.model_dump()


@app.post("/api/scrcpy/launch")
def launch_scrcpy() -> dict[str, Any]:
    dev = adb_driver.check_device()
    ok = adb_driver.launch_scrcpy() if dev else False
    cr_ok = adb_driver.launch_clash_royale() if dev else False
    phone_size = adb_driver.get_phone_size() if dev else None
    if phone_size:
        vision_engine.calibration.phone_size = phone_size
    return {
        "launched": ok,
        "clash_royale_launched": cr_ok,
        "device": dev,
        "phone_size": phone_size,
        "scrcpy_found": adb_driver.scrcpy_path is not None,
    }


@app.post("/api/calibration")
def update_calibration(cfg: CalibrationConfig) -> dict[str, Any]:
    vision_engine.calibration = cfg
    save_calibration(cfg)
    return {"saved": True, "calibration": cfg.model_dump()}


@app.post("/api/coach/report")
def coach_report() -> dict[str, Any]:
    return generate_coach_report(queue_manager.history)


@app.get("/api/knowledge/summary")
def knowledge_summary() -> dict[str, int]:
    return knowledge.summary()


@app.get("/api/knowledge/card/{card_name}")
def knowledge_card(card_name: str) -> dict[str, Any]:
    card = knowledge.get_card(card_name)
    if not card:
        return {"found": False, "card_name": card_name}
    return {"found": True, "card": card}


@app.get("/api/lexi/profile")
def lexi_profile() -> dict[str, Any]:
    prof = load_learned_profile()
    return {"profile": prof}


@app.post("/api/lexi/scan-account")
def lexi_scan_account() -> dict[str, Any]:
    dev = adb_driver.check_device()
    frame, source = grab_scrcpy_or_adb_frame(adb_driver.adb_path, dev)
    if frame is None:
        return {"ok": False, "error": "No phone frame available. Check USB debugging or scrcpy."}
    profile = scan_account_from_frame(frame, vision_engine._templates)
    deck_names = [d["name"] for d in profile.get("detected_deck", []) if d.get("name") and d["name"] != "Unknown"]
    if len(deck_names) >= 4:
        vision_engine.deck = deck_names
        vision_engine.hand_names = deck_names[:4]
        vision_engine.queue_names = deck_names[4:]
    return {"ok": True, "source": source, "profile": profile}


@app.get("/api/vision/live-frame")
def vision_live_frame() -> dict[str, Any]:
    dev = adb_driver.connected_device or adb_driver.check_device()
    frame, source = grab_scrcpy_or_adb_frame(adb_driver.adb_path, dev)
    if frame is None:
        return {"ok": False, "error": "Phone not connected or screen locked"}
    state, _ = vision_engine.step_and_read(adb_connected=dev is not None, adb_device=dev)
    return annotate_live_frame_b64(
        frame,
        elixir=state.elixir,
        hand_slots=[s.model_dump() for s in state.hand],
        threat_lane=state.threat.lane,
        source=source,
    )


@app.post("/api/lexi/wake")
def lexi_wake(req: WakeConfigRequest) -> dict[str, bool]:
    if req.awake is not None:
        parser.awake = req.awake
    if req.require_wake_word is not None:
        parser.require_wake_word = req.require_wake_word
    return {"awake": parser.awake, "require_wake_word": parser.require_wake_word}


@app.get("/api/vision/stream.mjpg")
async def vision_mjpeg_stream() -> StreamingResponse:
    async def frame_gen():
        last_bytes = None
        while True:
            jpg = stream_grabber.latest_jpeg
            if jpg is not None and jpg is not last_bytes:
                last_bytes = jpg
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            await asyncio.sleep(0.03)

    return StreamingResponse(frame_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    ws_clients.add(websocket)
    try:
        state, _ = vision_engine.step_and_read(
            adb_connected=adb_driver.connected_device is not None,
            adb_device=adb_driver.connected_device,
        )
        await websocket.send_json(
            {
                "type": "init",
                "state": state.model_dump(),
                "history": [e.model_dump() for e in queue_manager.history[-25:]],
            }
        )
        while True:
            raw_msg = await websocket.receive_text()
            try:
                import json as _json
                msg = _json.loads(raw_msg)
                if msg.get("type") == "voice_partial":
                    events = process_transcript_text(
                        msg.get("text", ""),
                        is_final=bool(msg.get("is_final", False)),
                        asr_ms=float(msg.get("asr_ms", 35.0)),
                    )
                    await broadcast(
                        {
                            "type": "transcript",
                            "transcript": dict(live_transcript_state),
                            "events": events,
                        }
                    )
            except Exception:
                pass
    except WebSocketDisconnect:
        ws_clients.discard(websocket)
