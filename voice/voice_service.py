"""Voice worker: microphone -> Vosk -> parser -> CommandQueue.

Contract (core/schemas.py, controller/command_queue.py, Lexi brief):
  - every recognized instruction is sent once, in spoken order, with
    commands.submit(Command(card, location, timestamp=speech_end_s, confidence))
    where speech_end_s = time.monotonic() of the audio chunk that completed it
  - "pause" / "cancel" / "stop" call commands.pause() (clears pending plays) before
    anything else in that utterance; "resume" calls commands.resume()
  - on_event(dict) publishes JSON-ready events for the dashboard / overlay:
      {"type":"transcript","text":..,"final":bool,"t_s":..}
      {"type":"command","id":"b1-1","batch":"b1","order":1,"card":..,"location":..,
       "speech_end_s":..,"confidence":..,"accepted":bool}
      {"type":"control","action":"pause"|"resume","t_s":..}
      {"type":"rejected","batch":..,"text":..,"reason":..,"t_s":..}

Run standalone to test with your mic:
    python -m voice.voice_service
    python -m voice.voice_service --list-devices
    python -m voice.voice_service --check-vocab
"""
from __future__ import annotations

import argparse
import logging
import itertools
import threading
import time
from pathlib import Path
from time import monotonic
from typing import Callable, Protocol

from core.schemas import Command
from voice.microphone import Microphone, MicrophoneError, list_devices
from voice.parser import CommandParser, UiCommand, _load
from voice.recognizer import (ModelNotFoundError, Recognizer, build_grammar,
                              display_text, missing_words)

log = logging.getLogger("voice")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = ROOT / "models" / "vosk"

TranscriptCb = Callable[[str, bool, float], None]   # text, is_final, monotonic timestamp
ControlCb = Callable[[str], None]                    # "pause" | "resume"
MetricCb = Callable[[str, float], None]              # stage name, milliseconds
EventCb = Callable[[dict], None]                     # JSON-ready event
UiCb = Callable[[UiCommand], None]                   # menu / button action


class CommandSink(Protocol):
    """What the voice worker needs from controller.command_queue.CommandQueue."""
    def submit(self, command: Command) -> bool: ...
    def pause(self) -> list[Command]: ...
    def resume(self) -> None: ...


def publish_mock_commands(commands: CommandSink) -> None:
    """Mock producer used by main.py's integration scaffold."""
    commands.submit(Command("valkyrie", "middle", monotonic(), 1.0))
    commands.submit(Command("fireball", "right_bridge", monotonic(), 1.0))


class VoiceService(threading.Thread):
    """Listens continuously and submits Commands to the shared CommandQueue."""

    def __init__(self, commands: CommandSink, stop_event: threading.Event,
                 on_transcript: TranscriptCb | None = None,
                 on_control: ControlCb | None = None,
                 on_metric: MetricCb | None = None,
                 on_event: EventCb | None = None,
                 on_ui_command: UiCb | None = None,
                 model_path: str | Path = DEFAULT_MODEL,
                 device: int | str | None = None) -> None:
        super().__init__(name="VoiceService", daemon=True)
        self.commands = commands
        self.stop_event = stop_event
        self.on_transcript = on_transcript or (lambda *a: None)
        self.on_control = on_control or self._default_control
        self.on_metric = on_metric or (lambda *a: None)
        self.on_event = on_event or (lambda *a: None)
        self.on_ui_command = on_ui_command or (lambda *a: None)
        self._batches = itertools.count(1)
        self.model_path = model_path
        self.device = device
        self.error: Exception | None = None      # set if startup failed
        self.ready = threading.Event()

    def _emit(self, event: dict) -> None:
        try:
            self.on_event(event)
        except Exception:                      # a slow/broken viewer never stalls voice
            log.exception("on_event failed")

    def _default_control(self, action: str) -> None:
        if action == "pause":
            cleared = self.commands.pause()
            log.info("Voice pause: cleared %d pending command(s)", len(cleared))
        elif action == "resume":
            self.commands.resume()

    def run(self) -> None:
        try:
            self._listen()
        except Exception as exc:
            self.error = exc
            log.error("Voice stopped: %s", exc)
        finally:
            self.ready.set()

    def _listen(self) -> None:
        try:
            cards, locations = _load("card_aliases.json"), _load("location_aliases.json")
            parser = CommandParser(cards, locations)
            recognizer = Recognizer(self.model_path, build_grammar(cards, locations))
            mic = Microphone(device=self.device)
        except (ModelNotFoundError, MicrophoneError) as e:
            self.error = e
            log.error("Voice service not started: %s", e)
            self.ready.set()
            return

        self.ready.set()
        log.info("Voice service listening")
        utterance_start: float | None = None
        batch, order = None, 0
        with mic:
            while not self.stop_event.is_set():
                item = mic.read(timeout=0.2)
                if item is None:
                    continue
                chunk, captured_at = item

                t0 = time.perf_counter()
                result = recognizer.feed(chunk)
                self.on_metric("recognize_ms", (time.perf_counter() - t0) * 1000)
                if result is None:
                    continue

                shown = display_text(result.text)
                if shown and utterance_start is None:
                    utterance_start = captured_at
                    batch, order = f"b{next(self._batches)}", 0
                self.on_transcript(shown, result.is_final, captured_at)
                if shown or result.is_final:
                    self._emit({"type": "transcript", "text": shown,
                                "final": result.is_final, "t_s": captured_at})

                t1 = time.perf_counter()
                parsed = parser.parse(result.text, result.is_final,
                                      timestamp=captured_at, confidence=result.confidence)
                self.on_metric("parse_ms", (time.perf_counter() - t1) * 1000)

                if parsed.control:                       # priority over queued plays
                    self.on_control(parsed.control)
                    self._emit({"type": "control", "action": parsed.control,
                                "t_s": captured_at})
                for action in parsed.actions:            # spoken order, deploys and UI
                    order += 1
                    if isinstance(action, UiCommand):
                        try:
                            self.on_ui_command(action)
                            accepted = True
                        except Exception:
                            log.exception("on_ui_command failed")
                            accepted = False
                        self._emit({"type": "ui_command", "id": action.id, "batch": batch,
                                    "order": order, "action": action.action,
                                    "number": action.number, "speech_end_s": action.timestamp,
                                    "confidence": action.confidence, "accepted": accepted})
                    else:
                        accepted = self.commands.submit(action)
                        if not accepted:
                            log.info("Queue rejected %s (paused, full or duplicate)", action)
                        self._emit({"type": "command", "id": action.id, "batch": batch,
                                    "order": order, "card": action.card,
                                    "location": action.location,
                                    "speech_end_s": action.timestamp,
                                    "confidence": action.confidence, "accepted": accepted})
                    if utterance_start is not None:
                        self.on_metric("speech_to_command_ms",
                                       (action.timestamp - utterance_start) * 1000)
                for rej in parsed.rejected:
                    self._emit({"type": "rejected", "batch": batch, "text": rej.text,
                                "reason": rej.reason, "t_s": captured_at})

                if result.is_final:
                    parser.reset()
                    utterance_start, batch, order = None, None, 0
        log.info("Voice service stopped")


def _main() -> None:
    from queue import Empty

    from controller.command_queue import CommandQueue

    ap = argparse.ArgumentParser(description="Test the voice module with your microphone.")
    ap.add_argument("--model", default=str(DEFAULT_MODEL))
    ap.add_argument("--device", default=None, help="input device index or name")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--check-vocab", action="store_true")
    args = ap.parse_args()

    if args.list_devices:
        print(list_devices())
        return
    if args.check_vocab:
        grammar = build_grammar(_load("card_aliases.json"), _load("location_aliases.json"))
        missing = missing_words(args.model, grammar)
        if missing is None:
            print("Model has no words.txt; watch Vosk warnings at startup instead.")
        else:
            print("All words known." if not missing else f"MISSING: {missing}")
        return

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    commands, stop = CommandQueue(), threading.Event()
    svc = VoiceService(
        commands, stop, model_path=args.model, device=device,
        on_transcript=lambda t, f, ts: print(f"{'FINAL ' if f else '  ... '}{t}"),
        on_metric=lambda n, ms: n == "speech_to_command_ms" and print(f"  [{n}: {ms:.0f} ms]"),
        on_event=lambda e: e["type"] == "rejected" and print(f"  !! ignored '{e['text']}': {e['reason']}"),
        on_ui_command=lambda u: print(f"  -> UI {u.action}" + (f" {u.number}" if u.number else "")),
    )
    svc.start()
    svc.ready.wait()
    if svc.error:
        return
    print("Speak commands, e.g. 'valk middle then fireball right bridge'. Ctrl+C to quit.")
    try:
        while True:
            try:
                cmd = commands.get(timeout=0.2)
            except Empty:
                continue
            lag = (monotonic() - cmd.timestamp) * 1000
            print(f"  -> COMMAND {cmd.card} @ {cmd.location}  (conf={cmd.confidence}, "
                  f"dequeued {lag:.0f} ms after audio)")
    except KeyboardInterrupt:
        stop.set()
        svc.join(timeout=1)


if __name__ == "__main__":
    _main()
