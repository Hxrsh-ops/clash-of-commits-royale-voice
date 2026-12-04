"""Voice worker: microphone -> Vosk -> parser -> command queue.

Output contract: each item put on command_queue is a list[Command]
(core.schemas.Command(card, location)), one list per batch of newly
recognized commands. Timing is reported separately via on_metric /
on_commands so the shared Command schema stays unchanged.

Run standalone to test with your mic:
    python -m voice.voice_service
    python -m voice.voice_service --list-devices
    python -m voice.voice_service --check-vocab
"""
from __future__ import annotations

import argparse
import logging
import queue
import threading
import time
from pathlib import Path
from typing import Callable

from voice.microphone import Microphone, MicrophoneError, list_devices
from voice.parser import CommandParser, _load
from voice.recognizer import (ModelNotFoundError, Recognizer, build_grammar,
                              missing_words)

log = logging.getLogger("voice")

ROOT = Path(__file__).resolve().parent.parent
try:  # use the team config if present
    from config import VOSK_MODEL_PATH as DEFAULT_MODEL  # type: ignore
except Exception:
    DEFAULT_MODEL = ROOT / "models" / "vosk"

TranscriptCb = Callable[[str, bool, float], None]   # text, is_final, timestamp
ControlCb = Callable[[str], None]                    # "pause" | "resume"
MetricCb = Callable[[str, float], None]              # stage name, milliseconds
CommandsCb = Callable[[list, float], None]           # list[Command], audio capture time


class VoiceService(threading.Thread):
    """Puts list[Command] on command_queue; reports transcripts, controls, metrics."""

    def __init__(self, command_queue: queue.Queue, stop_event: threading.Event,
                 on_transcript: TranscriptCb | None = None,
                 on_control: ControlCb | None = None,
                 on_metric: MetricCb | None = None,
                 on_commands: CommandsCb | None = None,
                 model_path: str | Path = DEFAULT_MODEL,
                 device: int | str | None = None) -> None:
        super().__init__(name="VoiceService", daemon=True)
        self.command_queue = command_queue
        self.stop_event = stop_event
        self.on_transcript = on_transcript or (lambda *a: None)
        self.on_control = on_control or (lambda *a: None)
        self.on_metric = on_metric or (lambda *a: None)
        self.on_commands = on_commands or (lambda *a: None)
        self.model_path = model_path
        self.device = device
        self.error: Exception | None = None      # set if startup failed
        self.ready = threading.Event()

    def run(self) -> None:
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

                if result.text and utterance_start is None:
                    utterance_start = captured_at
                self.on_transcript(result.text, result.is_final, captured_at)

                t1 = time.perf_counter()
                parsed = parser.parse(result.text, result.is_final)
                self.on_metric("parse_ms", (time.perf_counter() - t1) * 1000)

                if parsed.control:
                    self.on_control(parsed.control)
                if parsed.commands:
                    self.command_queue.put(parsed.commands)          # list[Command]
                    self.on_commands(parsed.commands, captured_at)
                    if utterance_start is not None:
                        self.on_metric("speech_to_command_ms",
                                       (captured_at - utterance_start) * 1000)

                if result.is_final:
                    parser.reset()
                    utterance_start = None
        log.info("Voice service stopped")


def _main() -> None:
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
    q: queue.Queue = queue.Queue()
    stop = threading.Event()
    svc = VoiceService(
        q, stop, model_path=args.model, device=device,
        on_transcript=lambda t, f, ts: print(f"{'FINAL ' if f else '  ... '}{t}"),
        on_control=lambda c: print(f"  >> CONTROL: {c}"),
        on_commands=lambda cmds, t: print(f"  [queued {(time.monotonic() - t) * 1000:.0f} ms "
                                          f"after the audio chunk was captured]"),
    )
    svc.start()
    svc.ready.wait()
    if svc.error:
        return
    print("Speak commands, e.g. 'valkyrie middle then fireball right bridge'. Ctrl+C to quit.")
    try:
        while True:
            commands = q.get()                                   # list[Command]
            for cmd in commands:
                print(f"  -> COMMAND {cmd}")
    except KeyboardInterrupt:
        stop.set()
        svc.join(timeout=1)


if __name__ == "__main__":
    _main()
