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
import struct
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.config import ALLOWED_ORIGINS, MAX_AUDIO_UPLOAD_BYTES, OLLAMA_BASE_URL, OLLAMA_MODEL
from backend.core.cards import ZONES
from backend.core.coach import generate_coach_report
from backend.core.gemini_brain import LexiGeminiBrain
from backend.core.incremental_parser import IncrementalCommandParser
from backend.core.knowledge_base import knowledge
from backend.core.models import CalibrationConfig, ExecutionEvent, LatencyBreakdown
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
    text: str = Field(max_length=500)
    is_final: bool = True
    asr_ms: float = Field(default=0.0, ge=0.0, le=60000.0)
    bypass_wake: bool = True


class VoiceEngineRequest(BaseModel):
    engine: str = Field(max_length=40)  # "faster_whisper" | "vosk_en_in"


class AiAskRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)


class StreamSimulateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)
    step_delay_ms: int = Field(default=180, ge=0, le=2000)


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


def process_transcript_text(
    text: str,
    is_final: bool = True,
    asr_ms: float = 0.0,
    bypass_wake: bool = False,
) -> list[dict[str, Any]]:
    live_transcript_state["raw_text"] = text
    live_transcript_state["is_final"] = is_final
    clauses = parser.feed_partial(text, is_final=is_final, bypass_wake=bypass_wake)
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

_NAV_TOOL_MAP = {
    "start_battle": "nav_battle",
    "open_decks": "nav_tab_decks",
    "open_home": "nav_tab_home",
    "open_shop": "nav_tab_shop",
    "open_events": "nav_tab_events",
    "open_social": "nav_tab_clan",
    "tap_ok": "nav_ok",
    "go_back": "nav_back",
    "good_game": "nav_emote_gg",
}


def _execute_gemini_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    """Executes Gemini Live / Vision tool calls directly on the Android phone via ADB."""
    import uuid

    cfg = vision_engine.calibration
    if name == "tap_screen":
        nx = float(args.get("nx", 0.5))
        ny = float(args.get("ny", 0.5))
        reason = str(args.get("reason", f"Tapped ({nx:.2f}, {ny:.2f})"))
        ms = adb_driver.tap_normalized_phone(nx, ny, cfg)
        ok = adb_driver.last_input_error is None
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="executed" if ok else "ignored",
            card_name="AI TAP",
            elixir_cost=0,
            zone=f"{nx:.2f},{ny:.2f}",
            tile_x=round(nx * 18, 1),
            tile_y=round(ny * 32, 1),
            raw_clause=reason,
            reason=adb_driver.last_input_error or reason,
            latency=LatencyBreakdown(exec_ms=ms, total_ms=ms),
        )
        queue_manager.history.append(ev)
        return {"ok": ok, "description": reason, "exec_ms": ms, "error": adb_driver.last_input_error}

    if name == "deploy_card":
        slot = max(1, min(4, int(args.get("slot", 1))))
        zone = str(args.get("zone", "middle")).lower().strip()
        reason = str(args.get("reason", f"Deployed slot {slot} to {zone}"))
        tx, ty = ZONES.get(zone, (9.0, 20.0))
        ms = adb_driver.deploy_card(slot - 1, tx, ty, cfg, mode=vision_engine.mode)
        ok = adb_driver.last_input_error is None
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="executed" if ok else "ignored",
            card_name=f"SLOT {slot}",
            elixir_cost=0,
            slot=slot - 1,
            zone=zone,
            tile_x=tx,
            tile_y=ty,
            raw_clause=reason,
            reason=adb_driver.last_input_error or reason,
            latency=LatencyBreakdown(exec_ms=ms, total_ms=ms),
        )
        queue_manager.history.append(ev)
        return {"ok": ok, "description": reason, "exec_ms": ms, "error": adb_driver.last_input_error}

    if name == "navigate_menu":
        action = str(args.get("action", "")).lower().strip()
        intent = _NAV_TOOL_MAP.get(action, action)
        ms, desc = adb_driver.perform_nav_action(intent, cfg)
        ok = adb_driver.last_input_error is None
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="executed" if ok else "ignored",
            card_name="AI MENU",
            elixir_cost=0,
            zone=intent,
            tile_x=9.0,
            tile_y=16.0,
            raw_clause=action,
            reason=adb_driver.last_input_error or desc,
            latency=LatencyBreakdown(exec_ms=ms, total_ms=ms),
        )
        queue_manager.history.append(ev)
        return {"ok": ok, "description": desc, "exec_ms": ms, "error": adb_driver.last_input_error}

    return {"ok": False, "error": f"Unknown tool: {name}"}


gemini_brain = LexiGeminiBrain(
    execute_tool=_execute_gemini_tool,
    get_latest_frame=lambda: stream_grabber.latest_frame,
    get_profile=load_learned_profile,
)


_user_forced_simulation = False


async def _background_tick() -> None:
    adb_check_counter = 0
    while True:
        await asyncio.sleep(0.08)
        adb_check_counter += 1
        if adb_check_counter % 25 == 0:
            dev = adb_driver.check_device()
            stream_grabber.set_adb(adb_driver.adb_path, dev)
            if dev and not _user_forced_simulation and vision_engine.mode != "scrcpy_adb":
                vision_engine.mode = "scrcpy_adb"
            if dev and vision_engine.calibration.phone_size == (1260, 2800):
                phone_size = adb_driver.get_phone_size()
                if phone_size:
                    vision_engine.calibration.phone_size = phone_size
                    stream_grabber.set_phone_size(phone_size)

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


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    global event_loop
    event_loop = asyncio.get_running_loop()
    dev = adb_driver.check_device()
    stream_grabber.set_adb(adb_driver.adb_path, dev)
    stream_grabber.start()
    if dev:
        vision_engine.mode = "scrcpy_adb"
        psize = adb_driver.get_phone_size()
        if psize:
            vision_engine.calibration.phone_size = psize
            stream_grabber.set_phone_size(psize)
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
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self' ws: wss:;",
    )
    return response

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
        "gemini_configured": gemini_brain.configured,
        "gemini_live": gemini_brain.live_connected,
        "gemini_vision_model": gemini_brain.vision_model,
    }


@app.get("/api/diagnostics/stream")
def stream_diagnostics() -> dict[str, Any]:
    """Measured capture, JPEG, transport and browser decode/render counters."""
    return stream_grabber.diagnostics()


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    state, _ = vision_engine.step_and_read(
        adb_connected=adb_driver.connected_device is not None,
        adb_device=adb_driver.connected_device,
        latest_frame=stream_grabber.latest_frame,
        screen_context=stream_grabber.screen_context,
        stream_source=stream_grabber.source,
        stream_fps=stream_grabber.fps,
    )
    return {
        "state": state.model_dump(),
        "history": [e.model_dump() for e in queue_manager.history[-25:]],
        "queue": [q.clause.model_dump() for q in queue_manager.pending],
    }


@app.post("/api/command/text")
async def command_text(req: TextCommandRequest) -> dict[str, Any]:
    events = process_transcript_text(
        req.text,
        is_final=req.is_final,
        asr_ms=req.asr_ms,
        bypass_wake=req.bypass_wake,
    )
    ai_reply = ""
    # Hybrid Smart Fallback: if the <50ms local fast-path didn't match a natural-language
    # or visual command (e.g. "switch to trophy road", "what's on my screen?"), let Gemini Vision act!
    if not events and req.is_final and gemini_brain.configured and len(req.text.strip().split()) >= 2:
        ai_res = await asyncio.to_thread(gemini_brain.ask_vision_action, req.text.strip())
        ai_reply = ai_res.get("reply", "")
        if ai_res.get("actions"):
            events = [e.model_dump() for e in queue_manager.history[-len(ai_res["actions"]):]]
    await broadcast({
        "type": "transcript",
        "transcript": dict(live_transcript_state),
        "events": events,
        "ai_reply": ai_reply,
    })
    return {"events": events, "consumed_len": parser.consumed_len, "ai_reply": ai_reply}


@app.post("/api/ai/ask")
async def ai_ask(req: AiAskRequest) -> dict[str, Any]:
    res = await asyncio.to_thread(gemini_brain.ask_vision_action, req.prompt.strip())
    if res.get("actions"):
        recent = [e.model_dump() for e in queue_manager.history[-len(res["actions"]):]]
        await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": recent, "ai_reply": res.get("reply", "")})
    return res


@app.post("/api/voice/transcribe")
async def voice_transcribe(request: Request) -> dict[str, Any]:
    """Noise-filtered Gemini Audio transcription + instant <15ms fast-path execution."""
    wav_bytes = await request.body()
    if len(wav_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Audio payload exceeds 5 MiB limit.")
    tr = await asyncio.to_thread(gemini_brain.transcribe_audio_wav, wav_bytes)
    text = (tr.get("text") or "").strip()
    asr_ms = float(tr.get("asr_ms") or 0.0)
    if not text:
        return {"ok": tr.get("ok", True), "text": "", "events": [], "ai_reply": "", "asr_ms": asr_ms, "error": tr.get("error")}

    events = process_transcript_text(text, is_final=True, asr_ms=asr_ms, bypass_wake=not parser.require_wake_word)
    ai_reply = ""
    if not events and gemini_brain.configured and len(text.split()) >= 2:
        ai_res = await asyncio.to_thread(gemini_brain.ask_vision_action, text)
        ai_reply = ai_res.get("reply", "")
        if ai_res.get("actions"):
            events = [e.model_dump() for e in queue_manager.history[-len(ai_res["actions"]):]]
    await broadcast({
        "type": "transcript",
        "transcript": dict(live_transcript_state),
        "events": events,
        "ai_reply": ai_reply,
    })
    return {"ok": True, "text": text, "events": events, "ai_reply": ai_reply, "asr_ms": asr_ms}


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


@app.post("/api/voice/engine")
def set_voice_engine(req: VoiceEngineRequest) -> dict[str, Any]:
    voice_engine.set_engine(req.engine)
    return {"engine": voice_engine.engine_name, "armed": voice_engine.armed, "error": voice_engine.last_error}


@app.post("/api/mode")
def set_mode(req: ModeRequest) -> dict[str, Any]:
    global _user_forced_simulation
    if req.mode == "scrcpy_adb":
        dev = adb_driver.check_device()
        stream_grabber.set_adb(adb_driver.adb_path, dev)
        if not dev:
            return {"mode": vision_engine.mode, "error": "No authorised Android device is connected over ADB."}
        phone_size = adb_driver.get_phone_size()
        if phone_size:
            vision_engine.calibration.phone_size = phone_size
            stream_grabber.set_phone_size(phone_size)
        _user_forced_simulation = False
    elif req.mode == "simulation":
        _user_forced_simulation = True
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
    cfg = build_proportional_calibration(
        win_rect,
        vision_engine.calibration.window_title,
        vision_engine.calibration.phone_size,
    )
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
    stream_grabber.set_adb(adb_driver.adb_path, dev)
    if dev:
        vision_engine.mode = "scrcpy_adb"
    ok = adb_driver.launch_scrcpy() if dev else False
    cr_ok = adb_driver.launch_clash_royale() if dev else False
    phone_size = adb_driver.get_phone_size() if dev else None
    if phone_size:
        vision_engine.calibration.phone_size = phone_size
        stream_grabber.set_phone_size(phone_size)
    win_rect = None
    deadline = time.monotonic() + 1.2
    while ok and not win_rect and time.monotonic() < deadline:
        win_rect = detect_scrcpy_window(vision_engine.calibration.window_title)
        if not win_rect:
            time.sleep(0.08)
    if win_rect:
        vision_engine.calibration = build_proportional_calibration(
            win_rect,
            vision_engine.calibration.window_title,
            phone_size or vision_engine.calibration.phone_size,
        )
        if phone_size:
            vision_engine.calibration.phone_size = phone_size
        save_calibration(vision_engine.calibration)
    return {
        "launched": ok,
        "clash_royale_launched": cr_ok,
        "device": dev,
        "phone_size": phone_size,
        "scrcpy_found": adb_driver.scrcpy_path is not None,
        "calibrated": win_rect is not None,
        "win_rect": win_rect,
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
            _, jpg, _ = stream_grabber.snapshot()
            if jpg is not None and jpg is not last_bytes:
                last_bytes = jpg
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
                )
            await asyncio.sleep(0.03)

    return StreamingResponse(frame_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws/video")
async def video_ws(websocket: WebSocket) -> None:
    """Send one JPEG at a time; wait for browser decode/paint ACK before advancing.

    The client acknowledges the frame it actually rendered, so a slow transport
    or decoder skips to the newest capture instead of building a stale queue.
    """
    await websocket.accept()
    stream_grabber.add_video_client()
    sent_id = -1
    try:
        while True:
            frame_id, jpg, _captured_at = stream_grabber.snapshot()
            if jpg is None or frame_id == sent_id:
                await asyncio.sleep(0.004)
                continue
            sent_id = frame_id
            sent_at = time.perf_counter()
            await websocket.send_bytes(struct.pack("!Q", frame_id) + jpg)
            try:
                ack = await asyncio.wait_for(websocket.receive_json(), timeout=2.0)
            except asyncio.TimeoutError:
                continue
            if ack.get("type") == "frame_rendered" and int(ack.get("frame_id", -1)) == sent_id:
                stream_grabber.record_client_frame(
                    float(ack.get("decode_ms", 0.0)),
                    float(ack.get("render_ms", 0.0)),
                    max(0.0, (time.perf_counter() - sent_at) * 1000
                        - float(ack.get("decode_ms", 0.0)) - float(ack.get("render_ms", 0.0))),
                )
    except WebSocketDisconnect:
        return
    finally:
        stream_grabber.remove_video_client()


@app.websocket("/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    ws_clients.add(websocket)
    try:
        state, _ = vision_engine.step_and_read(
            adb_connected=adb_driver.connected_device is not None,
            adb_device=adb_driver.connected_device,
            latest_frame=stream_grabber.latest_frame,
            screen_context=stream_grabber.screen_context,
            stream_source=stream_grabber.source,
            stream_fps=stream_grabber.fps,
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


@app.websocket("/ws/live-audio")
async def live_audio_ws(websocket: WebSocket) -> None:
    """Bidirectional Gemini 3.8 Live bridge: browser mic PCM16 <-> Gemini Live <-> ADB tools."""
    await websocket.accept()
    audio_q: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=48)
    text_q: asyncio.Queue[str] = asyncio.Queue(maxsize=16)

    async def on_event(ev: dict[str, Any]) -> None:
        try:
            await websocket.send_json(ev)
        except Exception:
            pass
        if ev.get("type") == "live_tool":
            recent = [e.model_dump() for e in queue_manager.history[-1:]]
            await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": recent})

    async def on_audio_out(pcm24k: bytes) -> None:
        try:
            await websocket.send_bytes(pcm24k)
        except Exception:
            pass

    bridge_task = asyncio.create_task(
        gemini_brain.run_live_bridge(audio_q, text_q, on_event, on_audio_out)
    )
    try:
        while True:
            msg = await websocket.receive()
            if msg["type"] == "websocket.disconnect":
                break
            if msg.get("bytes"):
                if audio_q.full():
                    try:
                        audio_q.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                await audio_q.put(msg["bytes"])
            elif msg.get("text"):
                import json as _json
                try:
                    data = _json.loads(msg["text"])
                    if data.get("type") == "text" and data.get("text"):
                        await text_q.put(str(data["text"]))
                except Exception:
                    pass
    except WebSocketDisconnect:
        pass
    finally:
        await audio_q.put(None)
        bridge_task.cancel()
        try:
            await bridge_task
        except (asyncio.CancelledError, Exception):
            pass
