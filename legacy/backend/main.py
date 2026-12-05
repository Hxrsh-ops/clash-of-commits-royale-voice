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
import os
import struct
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.config import ALLOWED_ORIGINS, MAX_AUDIO_UPLOAD_BYTES, OLLAMA_BASE_URL, OLLAMA_MODEL
from backend.core.cards import CARD_MAP, ZONES
from backend.core.coach import generate_coach_report
from backend.core.gemini_brain import LexiGeminiBrain
from backend.core.gpu_asr import gpu_whisper
from backend.core.incremental_parser import IncrementalCommandParser
from backend.core.knowledge_base import knowledge
from backend.core.ui_navigator import UiNavigator
from backend.core.models import CalibrationConfig, ExecutionEvent, LatencyBreakdown, ParsedClause
from backend.core.voice_stream import AlwaysOnVoiceEngine, list_input_devices, _speech_threshold
from backend.modules.account_learner import (
    annotate_live_frame_b64,
    grab_scrcpy_or_adb_frame,
    load_learned_profile,
    scan_account_from_frame,
)
from backend.modules.arena_sim import DirectArenaSandbox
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


class HandSlotRequest(BaseModel):
    slot: int = Field(ge=0, le=3)
    card_name: str | None = Field(default=None, max_length=64)


class PlayAtRequest(BaseModel):
    slot: int = Field(ge=0, le=3)
    tile_x: float = Field(ge=0.0, le=18.0)
    tile_y: float = Field(ge=0.0, le=32.0)


class VoiceEngineRequest(BaseModel):
    engine: str = Field(max_length=40)  # "faster_whisper" | "vosk_en_in"


class AiAskRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=500)


class ArenaToggleRequest(BaseModel):
    active: bool


class ArenaAutoPlayRequest(BaseModel):
    auto_play: bool


class ArenaWaveRequest(BaseModel):
    lane: str | None = None


class CustomMacroRequest(BaseModel):
    phrase: str
    command: str
    description: str = ""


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
_latest_game_state = None
_latest_vision_ms = 0.0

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


_MODE_NAMES = ("merge tactics", "trophy road", "ladder", "2v2", "draft", "classic challenge", "grand challenge", "party mode", "touchdown", "duel")


_CUSTOM_MACROS_FILE = Path(__file__).resolve().parent.parent / "custom_commands.json"


def _load_custom_macros() -> list[dict[str, str]]:
    if _CUSTOM_MACROS_FILE.exists():
        try:
            data = json.loads(_CUSTOM_MACROS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
    return []


def _save_custom_macros(macros: list[dict[str, str]]) -> None:
    _CUSTOM_MACROS_FILE.write_text(json.dumps(macros, indent=2), encoding="utf-8")


_custom_macros: list[dict[str, str]] = _load_custom_macros()


def _expand_custom_macro(text: str) -> str:
    low = text.strip().lower()
    for m in _custom_macros:
        phrase = str(m.get("phrase", "")).strip().lower()
        if phrase and (low == phrase or phrase in low):
            return str(m.get("command", text))
    return text


def process_transcript_text(
    text: str,
    is_final: bool = True,
    asr_ms: float = 0.0,
    bypass_wake: bool = False,
    flush: bool = False,
) -> list[dict[str, Any]]:
    text = _expand_custom_macro(text)
    live_transcript_state["raw_text"] = text
    live_transcript_state["is_final"] = is_final
    clauses = parser.feed_partial(text, is_final=is_final, bypass_wake=bypass_wake, flush=flush)
    live_transcript_state["consumed_len"] = parser.consumed_len

    # Vision runs on the background tick. Never make the microphone/ASR thread
    # wait for OCR or frame analysis before it can dispatch a parsed command.
    state, vision_ms = _latest_game_state, 0.0
    if state is None:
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
        if arena_sandbox.active and ev.status == "executed" and ev.card_name not in ("MENU", "LEXI", "LEXI AI", "QUEUE", "AI TAP", "AI MENU"):
            arena_sandbox.spawn_unit("player", ev.card_name, ev.tile_x, ev.tile_y)
        events_out.append(ev.model_dump())
    return events_out


_agent_lock = threading.Lock()


def start_agent(goal: str) -> ExecutionEvent:
    """Run Gemini's see->act loop in the background so voice never blocks. Returns an immediate 'working' event."""
    import uuid

    def _event(status: str, reason: str, exec_ms: float = 0.0) -> ExecutionEvent:
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status=status,
            card_name="LEXI AI",
            elixir_cost=0,
            zone="agent",
            tile_x=9.0,
            tile_y=16.0,
            raw_clause=goal,
            reason=reason,
            latency=LatencyBreakdown(exec_ms=exec_ms, total_ms=exec_ms),
        )
        queue_manager.history.append(ev)
        return ev

    if not gemini_brain.configured:
        return _event("ignored", "Gemini key missing: only built-in commands work")
    if not _agent_lock.acquire(blocking=False):
        return _event("ignored", "LEXI AI is still busy with the previous request")

    working = _event("queued", f"LEXI AI working on: {goal}")

    def _work() -> None:
        try:
            res = gemini_brain.run_agent(goal)
            final = _event(
                "executed" if res.get("ok") else "error",
                res.get("reply") or res.get("error") or "No result",
                float(res.get("latency_ms") or 0.0),
            )
            if event_loop and event_loop.is_running():
                asyncio.run_coroutine_threadsafe(
                    broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": [final.model_dump()], "ai_reply": final.reason}),
                    event_loop,
                )
        finally:
            _agent_lock.release()

    threading.Thread(target=_work, daemon=True).start()
    return working


_flush_handle: asyncio.TimerHandle | None = None
_utterance_events = 0


def _do_flush(text: str) -> None:
    """No new ASR word for ~200 ms: stop holding an ambiguous trailing 'left'/'right' and fire it."""
    events = process_transcript_text(text, is_final=False, flush=True)
    global _utterance_events
    _utterance_events += len(events)
    if events:
        asyncio.ensure_future(broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": events}))


def _schedule_flush(text: str, is_final: bool) -> None:
    global _flush_handle
    if _flush_handle is not None:
        _flush_handle.cancel()
        _flush_handle = None
    if not is_final and event_loop:
        _flush_handle = event_loop.call_later(0.2, _do_flush, text)


def _voice_on_partial(text: str, is_final: bool, asr_ms: float) -> None:
    global _utterance_events
    events = process_transcript_text(text, is_final=is_final, asr_ms=asr_ms)
    _utterance_events += len(events)
    if event_loop and event_loop.is_running():
        event_loop.call_soon_threadsafe(_schedule_flush, text, is_final)
    if is_final:
        _utterance_events = 0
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


ui_navigator = UiNavigator(
    map_frame=gemini_brain.map_ui,
    get_frame=lambda: stream_grabber.latest_frame,
)

_INTENT_QUERY = {
    "nav_dialog_cancel": "cancel",
    "nav_ok": "ok",
    "nav_play_again": "play again",
    "nav_battle": "battle",
    "nav_mode_select": "game mode",
    "nav_pass_royale": "pass royale",
    "nav_top_menu": "menu settings",
}


def _ui_resolve(clause: Any) -> tuple[float, float, str] | None:
    query = _INTENT_QUERY.get(clause.intent or "")
    if not query:
        return None
    el = ui_navigator.find(query)
    return (el.nx, el.ny, f"Tapped {el.label or query}") if el else None


queue_manager.ui_resolver = _ui_resolve
arena_sandbox = DirectArenaSandbox()

_user_forced_simulation = False


async def _background_tick() -> None:
    global _latest_game_state, _latest_vision_ms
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
        _latest_game_state, _latest_vision_ms = state, vision_ms
        if (adb_check_counter % 5 == 0 and vision_engine.mode == "scrcpy_adb"
                and gemini_brain.configured and os.getenv("LEXI_ENABLE_CLOUD_UI_MAP", "0") == "1"):
            ui_navigator.tick(in_battle=(state.screen_context == "battle"))
        fired = queue_manager.tick_queue(state, vision_ms=vision_ms)
        if arena_sandbox.active:
            for fev in fired:
                if fev.status == "executed" and fev.card_name not in ("MENU", "LEXI", "LEXI AI", "QUEUE"):
                    arena_sandbox.spawn_unit("player", fev.card_name, fev.tile_x, fev.tile_y)
            ai_move = arena_sandbox.step(vision_engine)
            if ai_move:
                import uuid as _uuid
                ai_ev = ExecutionEvent(
                    event_id=_uuid.uuid4().hex[:8],
                    timestamp=time.time(),
                    status="executed",
                    card_name=ai_move["card"],
                    elixir_cost=0,
                    zone=ai_move["zone"],
                    tile_x=ai_move["tx"],
                    tile_y=ai_move["ty"],
                    raw_clause="autonomous ai",
                    reason=f"Autonomous LEXI: {ai_move['reason']}",
                    latency=LatencyBreakdown(parse_ms=0.3, exec_ms=0.2, total_ms=0.5),
                )
                queue_manager.history.append(ai_ev)
                fired.append(ai_ev)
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
                "arena": arena_sandbox.snapshot() if arena_sandbox.active else None,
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
                    "active_device_index": voice_engine.active_device_index,
                    "model_loaded": voice_engine.model_loaded,
                    "ambient_rms": round(voice_engine.ambient_rms, 4),
                    "awake": parser.awake,
                    "require_wake_word": parser.require_wake_word,
                    "error": voice_engine.last_error,
                    "notice": voice_engine.last_notice,
                },
                "new_events": [e.model_dump() for e in fired],
            }
        )


CLOUD_DEMO = os.getenv("LEXI_CLOUD_DEMO", "").strip().lower() in ("1", "true", "yes")


@asynccontextmanager
async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
    global event_loop, _user_forced_simulation
    event_loop = asyncio.get_running_loop()
    if CLOUD_DEMO:
        _user_forced_simulation = True
        vision_engine.mode = "simulation"
        arena_sandbox.active = True
        arena_sandbox.reset()
    else:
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
    if not CLOUD_DEMO:
        # Pre-warm Faster-Whisper tiny.en silently in background so first voice command is instant
        def _silent_warmup() -> None:
            try:
                _get_stream_whisper()
            except Exception:
                pass
        threading.Thread(target=_silent_warmup, daemon=True, name="lexi-whisper-warmup").start()
    try:
        yield
    finally:
        task.cancel()
        if not CLOUD_DEMO:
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
        "ui_map": ui_navigator.snapshot(),
        "cloud_demo": CLOUD_DEMO,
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
    if not events and req.is_final and req.text.strip():
        warning = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
            card_name="LEXI", elixir_cost=0, zone="none", tile_x=9.0, tile_y=16.0,
            raw_clause=req.text.strip(),
            reason="No local command matched; no game input was sent. Try a card name plus a position, such as ‘barrel right tower’.",
        )
        events = [warning.model_dump()]
        queue_manager.history.append(warning)
    await broadcast({
        "type": "transcript",
        "transcript": dict(live_transcript_state),
        "events": events,
        "ai_reply": ai_reply,
    })
    return {"events": events, "consumed_len": parser.consumed_len, "ai_reply": ai_reply}


@app.post("/api/command/dictation")
async def command_dictation(req: TextCommandRequest) -> dict[str, Any]:
    """Execute a completed Windows Voice Typing phrase without sharing mic-stream parser state."""
    text = _expand_custom_macro(req.text.strip())
    dictation_parser = IncrementalCommandParser()
    clauses = dictation_parser.feed_partial(text, is_final=True, bypass_wake=True)
    state, vision_ms = _latest_game_state, 0.0
    if state is None:
        state, vision_ms = vision_engine.step_and_read(
            adb_connected=adb_driver.connected_device is not None,
            adb_device=adb_driver.connected_device,
            latest_frame=stream_grabber.latest_frame,
            screen_context=stream_grabber.screen_context,
            stream_source=stream_grabber.source,
            stream_fps=stream_grabber.fps,
        )
    events = [queue_manager.submit_clause(clause, state, vision_ms, req.asr_ms).model_dump()
              for clause in clauses]
    if not events and text:
        warning = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
            card_name="LEXI", elixir_cost=0, zone="none", tile_x=9.0, tile_y=16.0,
            raw_clause=text, reason="No local command matched; no game input was sent.",
        )
        queue_manager.history.append(warning)
        events = [warning.model_dump()]
    live_transcript_state.update({"raw_text": text, "consumed_len": len(text), "is_final": True})
    await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": events})
    return {"events": events, "consumed_len": len(text)}


@app.get("/api/cards")
def list_cards() -> dict[str, Any]:
    return {
        "api_version": 2,
        "features": {"dictation_auto_send": True, "expanded_voice_phrases": True},
        "cards": [{"name": c.name, "cost": c.cost, "aliases": list(c.aliases)}
                  for c in sorted(CARD_MAP.values(), key=lambda item: item.name.lower())],
    }


@app.post("/api/hand/slot")
def set_live_hand_slot(req: HandSlotRequest) -> dict[str, Any]:
    if not 0 <= req.slot < 4:
        return {"ok": False, "error": "Hand slot must be between 1 and 4."}
    name = req.card_name.strip() if req.card_name else None
    if name and name not in CARD_MAP:
        return {"ok": False, "error": "Choose a card from the supplied card list."}
    vision_engine.manual_hand_names[req.slot] = name
    return {"ok": True, "slot": req.slot, "card_name": name}


@app.post("/api/game/play-at")
async def play_hand_slot_at(req: PlayAtRequest) -> dict[str, Any]:
    state = _latest_game_state
    if state is None or state.mode != "scrcpy_adb" or state.screen_context != "battle":
        return {"ok": False, "error": "Phone card placement is available only during a live battle."}
    if not 0 <= req.slot < 4 or not 0 <= req.tile_x <= 18 or not 16 <= req.tile_y <= 32:
        return {"ok": False, "error": "Choose one of the four cards and a position on your half of the arena."}
    clause = ParsedClause(
        clause_id=uuid.uuid4().hex[:8], raw_text=f"hand slot {req.slot + 1} at arena position",
        kind="deploy_slot", slot=req.slot, zone="arena position", tile_x=req.tile_x, tile_y=req.tile_y,
    )
    event = queue_manager.submit_clause(clause, state, vision_ms=0.0)
    await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": [event.model_dump()]})
    return {"ok": event.status in ("executed", "queued"), "event": event.model_dump()}


@app.post("/api/arena/play-at")
async def play_sandbox_slot_at(req: PlayAtRequest) -> dict[str, Any]:
    state = _latest_game_state
    if state is None or state.mode != "simulation" or not arena_sandbox.active:
        return {"ok": False, "error": "Start the local arena sandbox before placing a card."}
    if not 0 <= req.slot < 4 or not 0 <= req.tile_x <= 18 or not 16 <= req.tile_y <= 32:
        return {"ok": False, "error": "Choose one of the four cards and a position on your half of the arena."}
    clause = ParsedClause(
        clause_id=uuid.uuid4().hex[:8], raw_text=f"hand slot {req.slot + 1} at arena position",
        kind="deploy_slot", slot=req.slot, zone="arena position", tile_x=req.tile_x, tile_y=req.tile_y,
    )
    event = queue_manager.submit_clause(clause, state, vision_ms=0.0)
    if event.status == "executed":
        arena_sandbox.spawn_unit("player", event.card_name, event.tile_x, event.tile_y)
    await broadcast({"type": "transcript", "transcript": dict(live_transcript_state), "events": [event.model_dump()]})
    return {"ok": event.status == "executed", "event": event.model_dump()}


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
    tr = await asyncio.to_thread(gemini_brain.transcribe_audio_wav, wav_bytes)
    text = (tr.get("text") or "").strip()
    asr_ms = float(tr.get("asr_ms") or 0.0)
    if not text:
        return {"ok": tr.get("ok", True), "text": "", "events": [], "ai_reply": "", "asr_ms": asr_ms, "error": tr.get("error")}

    events = process_transcript_text(text, is_final=True, asr_ms=asr_ms, bypass_wake=not parser.require_wake_word)
    ai_reply = ""
    if not events:
        warning = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
            card_name="LEXI", elixir_cost=0, zone="none", tile_x=9.0, tile_y=16.0,
            raw_clause=text, reason="I heard you, but no local game command matched. No game input was sent.",
        )
        events = [warning.model_dump()]
        queue_manager.history.append(warning)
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
    return {"armed": voice_engine.armed, "engine": voice_engine.engine_name, "error": voice_engine.last_error,
            "notice": voice_engine.last_notice, "active_device_index": voice_engine.active_device_index}


@app.get("/api/voice/devices")
def voice_devices() -> dict[str, Any]:
    return {"devices": list_input_devices(), "selected": voice_engine.device_index,
            "active": voice_engine.active_device_index}


@app.post("/api/voice/device")
def set_voice_device(req: MicDeviceRequest) -> dict[str, Any]:
    voice_engine.set_device(req.device_index)
    return {"selected": voice_engine.device_index, "armed": voice_engine.armed,
            "notice": voice_engine.last_notice, "active_device_index": voice_engine.active_device_index}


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


@app.post("/api/arena/toggle")
def arena_toggle(req: ArenaToggleRequest) -> dict[str, Any]:
    global _user_forced_simulation
    arena_sandbox.active = req.active
    if req.active:
        _user_forced_simulation = True
        vision_engine.mode = "simulation"
        arena_sandbox.reset()
    else:
        arena_sandbox.auto_play = False
        _user_forced_simulation = False
        if adb_driver.connected_device:
            vision_engine.mode = "scrcpy_adb"
    return {"arena": arena_sandbox.snapshot(), "mode": vision_engine.mode}


@app.post("/api/arena/autoplay")
def arena_autoplay(req: ArenaAutoPlayRequest) -> dict[str, Any]:
    arena_sandbox.auto_play = req.auto_play
    return {"arena": arena_sandbox.snapshot()}


@app.post("/api/arena/reset")
def arena_reset() -> dict[str, Any]:
    arena_sandbox.reset()
    return {"arena": arena_sandbox.snapshot()}


@app.post("/api/arena/wave")
def arena_wave(req: ArenaWaveRequest) -> dict[str, Any]:
    arena_sandbox.spawn_enemy_wave(req.lane)
    return {"arena": arena_sandbox.snapshot()}


@app.get("/api/commands/custom")
def get_custom_macros() -> dict[str, Any]:
    return {"macros": _custom_macros}


@app.post("/api/commands/custom")
def add_custom_macro(req: CustomMacroRequest) -> dict[str, Any]:
    import uuid as _uuid
    phrase = req.phrase.strip().lower()
    command = req.command.strip()
    if not phrase or not command:
        return {"ok": False, "error": "Both trigger phrase and command chain are required."}
    # Replace existing macro with same phrase
    _custom_macros[:] = [m for m in _custom_macros if m.get("phrase", "").lower() != phrase]
    item = {
        "id": _uuid.uuid4().hex[:8],
        "phrase": phrase,
        "command": command,
        "description": req.description.strip() or f'Runs "{command}"',
    }
    _custom_macros.insert(0, item)
    _save_custom_macros(_custom_macros)
    return {"ok": True, "macro": item, "macros": _custom_macros}


@app.delete("/api/commands/custom/{macro_id}")
def delete_custom_macro(macro_id: str) -> dict[str, Any]:
    _custom_macros[:] = [m for m in _custom_macros if m.get("id") != macro_id]
    _save_custom_macros(_custom_macros)
    return {"ok": True, "macros": _custom_macros}


def _get_stream_whisper():
    return gpu_whisper.load()


def _transcribe_rolling_f32(audio_f32, use_silero_vad: bool = False) -> str:
    # Rolling clips end mid-word by definition. Silero's end-of-clip padding can
    # discard the very location word needed to make a command actionable.
    res = gpu_whisper.transcribe_f32(audio_f32, use_silero_vad=use_silero_vad)
    return str(res.get("text") or "")


@app.get("/api/voice/status")
def voice_asr_status() -> dict[str, Any]:
    return {
        "asr": gpu_whisper.status(),
        "voice_armed": voice_engine.armed,
        "engine": voice_engine.engine_name,
        "device_index": voice_engine.device_index,
        "error": voice_engine.last_error,
    }


@app.post("/api/voice/test-wav")
async def voice_test_wav(request: Request) -> dict[str, Any]:
    """2-second mic diagnostic: measures dB/peak and transcribes on GPU Whisper + Silero VAD."""
    import io
    import wave
    import numpy as np

    raw = await request.body()
    if len(raw) > MAX_AUDIO_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Audio payload exceeds 5 MiB limit.")
    if not raw or len(raw) < 100:
        return {"ok": False, "error": "Empty audio clip"}
    try:
        with wave.open(io.BytesIO(raw), "rb") as wf:
            frames = wf.readframes(wf.getnframes())
        i16 = np.frombuffer(frames, dtype=np.int16)
        f32 = i16.astype(np.float32) / 32768.0
    except Exception:
        i16 = np.frombuffer(raw, dtype=np.int16)
        f32 = i16.astype(np.float32) / 32768.0

    rms = float(np.sqrt(np.mean(f32 * f32) + 1e-12))
    peak = float(np.max(np.abs(f32))) if f32.size else 0.0
    res = await asyncio.to_thread(gpu_whisper.transcribe_f32, f32, True)
    return {
        "ok": True,
        "rms": round(rms, 4),
        "peak": round(peak, 4),
        "silent": peak < 0.002,
        "text": res.get("text", ""),
        "asr_ms": res.get("asr_ms", 0.0),
        "device": res.get("device", gpu_whisper.device_used),
    }


@app.websocket("/ws/mic-stream")
async def mic_stream_ws(websocket: WebSocket) -> None:
    """
    True Mid-Sentence Streaming Voice WebSocket:
    - Receives continuous 16 kHz Int16 PCM chunks from browser's selected mic.
    - Runs rolling Faster-Whisper partial transcription every ~420 ms WHILE speaking,
      firing completed clauses immediately mid-sentence (e.g. 'deploy giant left bridge'
      fires before 'and then defend right tower' finishes!).
    - On utterance end, if no local command fired, forwards cleanly to Gemini Agent.
    """
    import numpy as np

    await websocket.accept()
    pre_roll: list[np.ndarray] = []
    speech_buf: list[np.ndarray] = []
    speaking = False
    silence_chunks = 0
    # Keep the initial browser-mic gate aligned with the native mic path; 0.008
    # made the first threshold ~0.014 RMS and silently missed normal headset speech.
    ambient_rms = 0.003
    last_partial_ts = 0.0
    last_partial_text = ""
    utterance_events = 0
    transcribing = False
    speech_samples = 0

    try:
        while True:
            raw = await websocket.receive_bytes()
            if not raw:
                continue
            i16 = np.frombuffer(raw, dtype=np.int16)
            f32 = i16.astype(np.float32) / 32768.0
            rms = float(np.sqrt(np.mean(f32 * f32) + 1e-12))

            # A fixed 0.010 RMS floor misses ordinary headset speech. Use the
            # same adaptive floor as the native mic engine and keep learning
            # ambient noise only while idle.
            threshold = _speech_threshold(ambient_rms)
            is_speech = rms > threshold
            live_transcript_state["audio_level"] = round(min(1.0, rms * 18.0), 3)
            live_transcript_state["speech_active"] = bool(is_speech or speaking)

            if not speaking:
                pre_roll.append(f32)
                if len(pre_roll) > 4:
                    pre_roll.pop(0)
                if is_speech:
                    speaking = True
                    silence_chunks = 0
                    utterance_events = 0
                    last_partial_text = ""
                    parser.reset_utterance()
                    speech_buf = list(pre_roll)
                    speech_samples = sum(len(chunk) for chunk in speech_buf)
                    pre_roll.clear()
                    last_partial_ts = time.monotonic()
                else:
                    ambient_rms = 0.94 * ambient_rms + 0.06 * min(rms, 0.02)
                continue

            speech_buf.append(f32)
            speech_samples += len(f32)
            now = time.monotonic()

            if is_speech:
                silence_chunks = 0
                # Rolling mid-sentence partial pass every 420 ms while still talking!
                if not transcribing and speech_samples >= 6400 and (now - last_partial_ts) >= 0.34:
                    transcribing = True
                    last_partial_ts = now
                    clip = np.concatenate(speech_buf)
                    t0 = time.perf_counter()
                    try:
                        partial = await asyncio.to_thread(_transcribe_rolling_f32, clip)
                    except Exception:
                        partial = ""
                    finally:
                        transcribing = False
                    asr_ms = round((time.perf_counter() - t0) * 1000, 1)
                    if partial and partial != last_partial_text:
                        last_partial_text = partial
                        evs = process_transcript_text(
                            partial,
                            is_final=False,
                            asr_ms=asr_ms,
                            bypass_wake=not parser.require_wake_word,
                        )
                        utterance_events += len(evs)
                        await broadcast({
                            "type": "transcript",
                            "transcript": dict(live_transcript_state),
                            "events": evs,
                        })
                        await websocket.send_json({"type": "partial", "text": partial, "events": evs, "asr_ms": asr_ms})
            else:
                silence_chunks += 1
                if silence_chunks >= 7 or speech_samples >= 96000:
                    clip = np.concatenate(speech_buf)
                    speech_buf.clear()
                    speech_samples = 0
                    speaking = False
                    silence_chunks = 0
                    t0 = time.perf_counter()
                    try:
                        final_text = await asyncio.to_thread(_transcribe_rolling_f32, clip, True)
                    except Exception:
                        final_text = last_partial_text
                    asr_ms = round((time.perf_counter() - t0) * 1000, 1)
                    if final_text:
                        evs = process_transcript_text(
                            final_text,
                            is_final=True,
                            asr_ms=asr_ms,
                            bypass_wake=not parser.require_wake_word,
                        )
                        utterance_events += len(evs)
                        # A command may already have fired on a rolling partial.
                        # Do not append a false “no command matched” warning at VAD end.
                        if not evs and utterance_events == 0:
                            warning = ExecutionEvent(
                                event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
                                card_name="LEXI", elixir_cost=0, zone="none", tile_x=9.0, tile_y=16.0,
                                raw_clause=final_text,
                                reason="I heard you, but no local game command matched. No game input was sent.",
                            )
                            queue_manager.history.append(warning)
                            evs = [warning.model_dump()]
                        await broadcast({
                            "type": "transcript",
                            "transcript": dict(live_transcript_state),
                            "events": evs,
                        })
                        await websocket.send_json({"type": "final", "text": final_text, "events": evs, "asr_ms": asr_ms})
                        utterance_events = 0
                    else:
                        parser.reset_utterance()
    except WebSocketDisconnect:
        pass
    finally:
        live_transcript_state["speech_active"] = False
        live_transcript_state["audio_level"] = 0.0


_FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _FRONTEND_DIST.exists():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIST), html=True), name="frontend")
