"""
LEXI Gemini Live & Multimodal Vision Brain.
Provides two seamless tiers powered by the official `google-genai` SDK:
  1. Real-Time Gemini Live (`gemini-3.8-live`) over WebSockets:
     - Streams live phone video frames + live 16 kHz PCM voice audio bidirectionally.
     - Calls non-blocking Clash Royale tools (`tap_screen`, `deploy_card`, `navigate_menu`).
     - Streams 24 kHz spoken audio + transcripts back to the operator UI.
  2. Fast Vision-Action Brain (`gemini-3.5-flash-lite` / `gemini-3.5-flash`):
     - Handles any natural-language or visual command (e.g. "switch from merge tactics to
       trophy road", "claim the reward", "what's on my screen?", "counter left push") by
       inspecting the latest live phone frame and executing exact ADB taps/deploys.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any, Awaitable, Callable

import cv2
import numpy as np
from dotenv import load_dotenv

# Load .env from project root without overriding explicit shell env vars
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)

LIVE_MODEL = os.getenv("LEXI_GEMINI_LIVE_MODEL", "gemini-3.8-live")
VISION_MODEL = os.getenv("LEXI_GEMINI_VISION_MODEL", "gemini-3.5-flash-lite")


def _load_knowledge_summary() -> str:
    """Compact Clash Royale knowledge summary loaded from local RoyaleAPI dataset."""
    cards_path = _PROJECT_ROOT / "knowledge" / "raw" / "cards.json"
    if not cards_path.exists():
        return "Standard Clash Royale 1v1, 2v2, Trophy Road, and Merge Tactics rules."
    try:
        cards = json.loads(cards_path.read_text(encoding="utf-8"))
        top_names = [c.get("name", "") for c in cards[:60] if isinstance(c, dict) and c.get("name")]
        extra = ""
        tac_path = _PROJECT_ROOT / "knowledge" / "lumberlove_tactics.json"
        if tac_path.exists():
            try:
                tac = json.loads(tac_path.read_text(encoding="utf-8"))
                extra = (
                    f" Current Arena Knowledge: {tac.get('arena', '')}. "
                    "Key placements: 4-3 center pull (9.0, 20.5) vs Hog/Ram/Giant; "
                    "anti-splash lane tank (4.0, 22.5) vs Mega Knight/Wizard/Witch; "
                    "high anti-air (9.0, 19.0) vs Balloon. Hold small spells for Goblin Barrel."
                )
            except Exception:
                pass
        return (
            f"Loaded {len(cards)} Clash Royale cards from RoyaleAPI dataset "
            f"(e.g., {', '.join(top_names[:25])}).{extra} "
            "Standard 1v1 arena is 18x32 tiles with 4-card hand at bottom (y~0.86) and purple elixir bar (y~0.95). "
            "Merge Tactics is a 4-player hex-board auto-chess mode with blue bar at bottom. "
            "On Home screen: yellow Battle button is at center (0.50, 0.825); the Game Mode Selector (Gold Trophy / Merge Tactics switcher) is to the RIGHT of Battle at (0.78, 0.825); Deck shortcut is to the LEFT at (0.25, 0.825); "
            "on Exit dialog, red Cancel is at (0.32, 0.63) and blue OK is at (0.65, 0.63)."
        )
    except Exception:
        return "Standard Clash Royale rules and card counters."


def _build_system_instruction(profile: dict[str, Any] | None = None) -> str:
    kb = _load_knowledge_summary()
    prof_text = ""
    if profile:
        deck = [c.get("name", "") for c in (profile.get("detected_deck") or []) if isinstance(c, dict)]
        prof_text = (
            f"\nPlayer Profile: {profile.get('player_name', 'Player')} "
            f"| Trophies: {profile.get('trophies', 'unknown')} "
            f"| Deck: {', '.join(deck) if deck else 'not scanned yet'}."
        )
    return (
        "You are LEXI, an ultra-fast, intelligent voice-controlled Clash Royale AI copilot "
        "built for hands-free play. You can SEE the user's live Android Clash Royale screen "
        "and EXECUTE real taps and card deployments via tools.\n"
        f"Knowledge Base: {kb}{prof_text}\n\n"
        "CRITICAL RULES:\n"
        "1. Always look closely at the actual screen first! Distinguish Trophy Road 1v1 vs Merge Tactics vs Home vs Decks vs Popups.\n"
        "2. When the user asks to tap something, switch game modes, close a popup, claim a chest, or play a card, "
        "CALL the appropriate tool (`tap_screen`, `deploy_card`, or `navigate_menu`) immediately — do not just talk about it!\n"
        "3. Normalized screen coordinates `(nx, ny)` go from `(0.0, 0.0)` top-left to `(1.0, 1.0)` bottom-right.\n"
        "4. Keep spoken/text replies super short (1 concise sentence, <15 words) so you feel fast like Jarvis.\n"
        "5. You work in steps: do ONLY the next action you can see on this frame (e.g. open the mode selector), "
        "you will be shown the new screen afterwards. When the goal is already achieved, reply DONE and call no tool.\n"
        "6. Never tap the yellow Battle button unless the user asked to start a battle."
    )


def _encode_frame_jpeg(frame_bgr: np.ndarray, max_width: int = 540, quality: int = 72) -> bytes:
    h, w = frame_bgr.shape[:2]
    if w > max_width:
        nh = max(1, int(round(h * (max_width / float(w)))))
        frame_bgr = cv2.resize(frame_bgr, (max_width, nh), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    return buf.tobytes() if ok else b""


class LexiGeminiBrain:
    """Manages both Gemini 3.8 Live sessions and fast Gemini Vision tool-calling."""

    def __init__(
        self,
        execute_tool: Callable[[str, dict[str, Any]], dict[str, Any]],
        get_latest_frame: Callable[[], np.ndarray | None],
        get_profile: Callable[[], dict[str, Any] | None],
    ) -> None:
        self._execute_tool = execute_tool
        self._get_latest_frame = get_latest_frame
        self._get_profile = get_profile
        self.live_connected: bool = False
        self.live_model: str = LIVE_MODEL
        self.vision_model: str = VISION_MODEL
        self.last_error: str | None = None
        self.last_reply: str = ""
        self._client = None
        self._live_client = None

    @property
    def api_key(self) -> str:
        load_dotenv(_PROJECT_ROOT / ".env", override=False)
        return os.getenv("GEMINI_API_KEY", "").strip()

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _get_client(self):
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _get_live_client(self):
        if self._live_client is None:
            from google import genai

            self._live_client = genai.Client(
                api_key=self.api_key,
                http_options={"api_version": "v1alpha"},
            )
        return self._live_client

    @staticmethod
    def _tool_declarations(non_blocking: bool = False):
        from google.genai import types

        beh = "NON_BLOCKING" if non_blocking else None

        def decl(name: str, description: str, props: dict[str, Any], required: list[str]):
            kwargs: dict[str, Any] = {
                "name": name,
                "description": description,
                "parameters": types.Schema(
                    type=types.Type.OBJECT,
                    properties=props,
                    required=required,
                ),
            }
            if beh:
                kwargs["behavior"] = beh
            return types.FunctionDeclaration(**kwargs)

        return [
            types.Tool(
                function_declarations=[
                    decl(
                        "tap_screen",
                        "Tap any exact normalized coordinate (nx, ny in 0.0..1.0) on the Android Clash Royale screen. "
                        "Use this to switch game modes, close popups, claim rewards, or tap any UI element you see.",
                        {
                            "nx": types.Schema(type=types.Type.NUMBER, description="Horizontal position 0.0 (left) to 1.0 (right)"),
                            "ny": types.Schema(type=types.Type.NUMBER, description="Vertical position 0.0 (top) to 1.0 (bottom)"),
                            "reason": types.Schema(type=types.Type.STRING, description="Short description of what is being tapped"),
                        },
                        ["nx", "ny", "reason"],
                    ),
                    decl(
                        "deploy_card",
                        "Deploy one of the 4 cards in hand (slot 1..4) to an arena zone during a live battle.",
                        {
                            "slot": types.Schema(type=types.Type.INTEGER, description="Card slot number 1, 2, 3, or 4"),
                            "zone": types.Schema(
                                type=types.Type.STRING,
                                description="Arena zone: left, right, middle, bridge left, bridge right, behind king, center_4_3",
                            ),
                            "reason": types.Schema(type=types.Type.STRING, description="Short tactical reason"),
                        },
                        ["slot", "zone", "reason"],
                    ),
                    decl(
                        "navigate_menu",
                        "Execute a standard Clash Royale menu navigation shortcut.",
                        {
                            "action": types.Schema(
                                type=types.Type.STRING,
                                description="One of: start_battle, open_decks, open_home, open_shop, open_events, open_social, tap_ok, go_back, good_game",
                            ),
                        },
                        ["action"],
                    ),
                ]
            )
        ]

    def ask_vision_action(self, user_prompt: str) -> dict[str, Any]:
        """
        Fast multimodal Vision+Tool call using Gemini Flash.
        Inspects the latest live phone frame, executes any requested tools directly on the phone,
        and returns a concise reply + executed actions.
        """
        if not self.configured:
            return {"ok": False, "error": "GEMINI_API_KEY is not configured in .env", "reply": "", "actions": []}

        t0 = time.perf_counter()
        self.last_error = None
        try:
            from google.genai import types

            client = self._get_client()
            frame = self._get_latest_frame()
            parts: list[Any] = []
            if frame is not None:
                jpg = _encode_frame_jpeg(frame, max_width=540, quality=75)
                if jpg:
                    parts.append(types.Part.from_bytes(data=jpg, mime_type="image/jpeg"))
            parts.append(types.Part.from_text(text=user_prompt))

            config = types.GenerateContentConfig(
                system_instruction=_build_system_instruction(self._get_profile()),
                tools=self._tool_declarations(non_blocking=False),
                temperature=0.2,
            )

            resp = None
            last_exc: Exception | None = None
            for model_name in (self.vision_model, "gemini-3.5-flash"):
                try:
                    resp = client.models.generate_content(
                        model=model_name,
                        contents=types.Content(role="user", parts=parts),
                        config=config,
                    )
                    break
                except Exception as exc:
                    last_exc = exc
            if resp is None:
                raise last_exc or RuntimeError("Gemini vision request failed")

            actions_taken: list[dict[str, Any]] = []
            reply_texts: list[str] = []

            if resp.candidates:
                for part in resp.candidates[0].content.parts or []:
                    if getattr(part, "function_call", None):
                        fc = part.function_call
                        args = dict(fc.args or {})
                        result = self._execute_tool(fc.name, args)
                        actions_taken.append({"tool": fc.name, "args": args, "result": result})
                    elif getattr(part, "text", None):
                        reply_texts.append(part.text.strip())

            reply = " ".join(t for t in reply_texts if t).strip()
            if not reply and actions_taken:
                summaries = [a["result"].get("description") or a["tool"] for a in actions_taken]
                reply = "Done: " + "; ".join(summaries)
            self.last_reply = reply
            return {
                "ok": True,
                "reply": reply,
                "actions": actions_taken,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "model": self.vision_model,
            }
        except Exception as exc:
            self.last_error = str(exc)[:240]
            return {"ok": False, "error": self.last_error, "reply": "", "actions": []}

    def map_ui(self, frame_bgr: np.ndarray) -> list[dict[str, Any]]:
        """One Gemini call that lists every tappable control on a menu screen (label + position)."""
        if not self.configured:
            return []
        from google.genai import types

        jpg = _encode_frame_jpeg(frame_bgr, max_width=540, quality=75)
        if not jpg:
            return []
        prompt = (
            "This is a Clash Royale phone screen. List EVERY tappable button, tab, icon, popup option and mode "
            "tile you can see. Reply with ONLY a JSON array. Each item: "
            '{"label": "short visible text or icon name", "aliases": ["other names a player might say"], '
            '"nx": 0.0-1.0 horizontal centre, "ny": 0.0-1.0 vertical centre}. '
            "Use the real centre of each control. Max 30 items."
        )
        client = self._get_client()
        resp = client.models.generate_content(
            model=self.vision_model,
            contents=types.Content(
                role="user",
                parts=[types.Part.from_bytes(data=jpg, mime_type="image/jpeg"), types.Part.from_text(text=prompt)],
            ),
            config=types.GenerateContentConfig(temperature=0.0, response_mime_type="application/json"),
        )
        data = json.loads(resp.text or "[]")
        return data if isinstance(data, list) else []

    def run_agent(self, goal: str, max_steps: int = 4) -> dict[str, Any]:
        """Multi-step see -> act loop for anything the local parser cannot handle."""
        t0 = time.perf_counter()
        done: list[str] = []
        all_actions: list[dict[str, Any]] = []
        reply = ""
        for step in range(max_steps):
            prompt = f"User goal: {goal}"
            if done:
                prompt += f"\nAlready done: {'; '.join(done)}.\nLook at the new screen and continue, or reply DONE."
            res = self.ask_vision_action(prompt)
            if not res.get("ok"):
                return {**res, "actions": all_actions, "steps": step}
            reply = res.get("reply", "") or reply
            acts = res.get("actions") or []
            if not acts:
                break
            all_actions.extend(acts)
            done.extend(str(a["result"].get("description") or a["tool"]) for a in acts)
            if any(a["tool"] == "deploy_card" for a in acts):
                break
            time.sleep(0.8)  # let the game animate to the next screen
        return {
            "ok": True,
            "reply": reply or ("Done: " + "; ".join(done) if done else "Nothing to do."),
            "actions": all_actions,
            "steps": len(done),
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    def transcribe_audio_wav(self, wav_bytes: bytes) -> dict[str, Any]:
        """
        High-accuracy, noise-resistant voice transcription using Gemini Flash native audio
        (REST — immune to WebSocket 403s). Ignores distant background chatter and returns
        ONLY the close-mic speaker's Clash Royale command.
        """
        if not wav_bytes or len(wav_bytes) < 1000:
            return {"ok": True, "text": "", "asr_ms": 0.0, "engine": "gemini_audio"}
        if not self.configured:
            return {"ok": False, "text": "", "error": "GEMINI_API_KEY missing in .env", "asr_ms": 0.0}

        t0 = time.perf_counter()
        try:
            from google.genai import types

            client = self._get_client()
            prompt = (
                "Listen to this short microphone clip from a Clash Royale player. "
                "Transcribe ONLY the primary close-mic speaker's voice command in clean English. "
                "IGNORE all distant background voices, room chatter, keyboard clicks, and fan noise. "
                "Common commands: start battle, open decks, go to home, go to shop, open social, "
                "open events, go back, tap ok, deploy valkyrie middle, defend left, defend right, "
                "attack left, attack right, counter air, use ability, good game, switch to trophy road. "
                "If there is NO clear speech from the primary speaker, output exactly: NONE\n"
                "Otherwise output ONLY the exact transcribed command text with no quotes or extra words."
            )
            resp = client.models.generate_content(
                model=self.vision_model,
                contents=types.Content(
                    role="user",
                    parts=[
                        types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
                        types.Part.from_text(text=prompt),
                    ],
                ),
                config=types.GenerateContentConfig(temperature=0.0, max_output_tokens=48),
            )
            text = (resp.text or "").strip().strip('"').strip("'").strip()
            if not text or text.upper() == "NONE" or text.lower() in ("none.", "silence", "no speech"):
                text = ""
            asr_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {"ok": True, "text": text, "asr_ms": asr_ms, "engine": self.vision_model}
        except Exception as exc:
            self.last_error = str(exc)[:220]
            return {"ok": False, "text": "", "error": self.last_error, "asr_ms": round((time.perf_counter() - t0) * 1000, 1)}

    async def run_live_bridge(
        self,
        audio_in_queue: asyncio.Queue[bytes | None],
        text_in_queue: asyncio.Queue[str],
        on_event: Callable[[dict[str, Any]], Awaitable[None]],
        on_audio_out: Callable[[bytes], Awaitable[None]],
    ) -> None:
        """
        Bidirectional Gemini 3.8 Live session bridge:
        - Streams 16 kHz PCM audio from browser mic + live JPEG frames from scrcpy.
        - Executes non-blocking ADB tools in real time.
        - Streams 24 kHz PCM spoken audio & live transcripts back to the browser.
        """
        if not self.configured:
            await on_event({"type": "live_error", "error": "GEMINI_API_KEY is missing in .env"})
            return

        from google.genai import types

        client = self._get_live_client()
        config = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=types.Content(
                parts=[types.Part(text=_build_system_instruction(self._get_profile()))]
            ),
            tools=self._tool_declarations(non_blocking=True),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
        )

        self.last_error = None
        try:
            async with client.aio.live.connect(model=self.live_model, config=config) as session:
                self.live_connected = True
                await on_event({"type": "live_status", "connected": True, "model": self.live_model})

                stop_evt = asyncio.Event()

                async def send_video_loop() -> None:
                    while not stop_evt.is_set():
                        frame = self._get_latest_frame()
                        if frame is not None:
                            jpg = _encode_frame_jpeg(frame, max_width=480, quality=65)
                            if jpg:
                                await session.send_realtime_input(
                                    video=types.Blob(data=jpg, mime_type="image/jpeg")
                                )
                        await asyncio.sleep(1.0)

                async def send_audio_loop() -> None:
                    while not stop_evt.is_set():
                        chunk = await audio_in_queue.get()
                        if chunk is None:
                            stop_evt.set()
                            break
                        await session.send_realtime_input(
                            audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
                        )

                async def send_text_loop() -> None:
                    while not stop_evt.is_set():
                        msg = await text_in_queue.get()
                        if msg:
                            await session.send_realtime_input(text=msg)

                async def recv_loop() -> None:
                    async for response in session.receive():
                        sc = getattr(response, "server_content", None)
                        if sc:
                            if getattr(sc, "interrupted", False):
                                await on_event({"type": "live_interrupted"})
                            if getattr(sc, "input_transcription", None) and sc.input_transcription.text:
                                await on_event({
                                    "type": "live_transcript",
                                    "role": "user",
                                    "text": sc.input_transcription.text,
                                })
                            if getattr(sc, "output_transcription", None) and sc.output_transcription.text:
                                self.last_reply = sc.output_transcription.text
                                await on_event({
                                    "type": "live_transcript",
                                    "role": "lexi",
                                    "text": sc.output_transcription.text,
                                })
                            if getattr(sc, "model_turn", None) and sc.model_turn.parts:
                                for part in sc.model_turn.parts:
                                    inline = getattr(part, "inline_data", None)
                                    if inline and getattr(inline, "data", None):
                                        await on_audio_out(inline.data)
                                    elif getattr(part, "text", None):
                                        self.last_reply = part.text
                                        await on_event({
                                            "type": "live_transcript",
                                            "role": "lexi",
                                            "text": part.text,
                                        })

                        tc = getattr(response, "tool_call", None)
                        if tc and getattr(tc, "function_calls", None):
                            fn_responses = []
                            for fc in tc.function_calls:
                                args = dict(fc.args or {})
                                result = self._execute_tool(fc.name, args)
                                await on_event({
                                    "type": "live_tool",
                                    "tool": fc.name,
                                    "args": args,
                                    "result": result,
                                })
                                fn_responses.append(
                                    types.FunctionResponse(
                                        id=fc.id,
                                        name=fc.name,
                                        response=result,
                                    )
                                )
                            await session.send_tool_response(function_responses=fn_responses)

                tasks = [
                    asyncio.create_task(send_video_loop()),
                    asyncio.create_task(send_audio_loop()),
                    asyncio.create_task(send_text_loop()),
                    asyncio.create_task(recv_loop()),
                ]
                done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                stop_evt.set()
                for p in pending:
                    p.cancel()
                for d in done:
                    if not d.cancelled() and d.exception():
                        raise d.exception()
        except Exception as exc:
            self.last_error = str(exc)[:240]
            await on_event({"type": "live_error", "error": self.last_error})
        finally:
            self.live_connected = False
            await on_event({"type": "live_status", "connected": False, "model": self.live_model})
