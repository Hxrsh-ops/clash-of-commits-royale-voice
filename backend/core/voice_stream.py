"""
Member 1: Always-On, Wake-Word-Free Smart Streaming Voice Engine.
- Adaptive ambient noise floor rejects hackathon hall chatter.
- Sliding micro-window Faster-Whisper (base.en, int8, seeded with Clash Royale vocab)
  emits partial transcripts every ~300ms so clauses deploy MID-SENTENCE!
"""

from __future__ import annotations

import threading
import time
from typing import Callable

import numpy as np

from backend.core.cards import CARDS

CLASH_VOCAB_PROMPT = (
    "Clash Royale live voice commands: deploy, drop, defend, counter air, push, cancel, stop, "
    "left bridge, right bridge, middle, center, back left, back right, tower, "
    + ", ".join(c.name for c in CARDS[:35])
)


class AlwaysOnVoiceEngine:
    def __init__(
        self,
        on_partial: Callable[[str, bool, float], None],
        on_audio_level: Callable[[float, bool], None] | None = None,
    ) -> None:
        self.on_partial = on_partial
        self.on_audio_level = on_audio_level
        self.armed: bool = False
        self.model_loaded: bool = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._model = None
        self.ambient_rms: float = 0.008
        self.last_error: str | None = None

    def _ensure_model(self) -> None:
        if self._model is None:
            from faster_whisper import WhisperModel
            # Prefer small.en if cached locally for sharper accent accuracy, fallback to base.en
            try:
                self._model = WhisperModel("small.en", device="cpu", compute_type="int8", local_files_only=True)
            except Exception:
                self._model = WhisperModel("base.en", device="cpu", compute_type="int8")
            self.model_loaded = True

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            self.armed = True
            return True
        self._stop_event.clear()
        self.armed = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def set_armed(self, armed: bool) -> None:
        self.armed = armed
        if armed and (self._thread is None or not self._thread.is_alive()):
            self.start()

    def stop(self) -> None:
        self.armed = False
        self._stop_event.set()

    def _transcribe_chunk(self, audio: np.ndarray) -> tuple[str, float]:
        t0 = time.perf_counter()
        segments, _ = self._model.transcribe(
            audio,
            language="en",
            beam_size=1,
            best_of=1,
            temperature=0.0,
            condition_on_previous_text=False,
            initial_prompt=CLASH_VOCAB_PROMPT,
            vad_filter=False,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        asr_ms = round((time.perf_counter() - t0) * 1000, 2)
        return text, asr_ms

    def _run_loop(self) -> None:
        try:
            import sounddevice as sd
            self._ensure_model()
        except Exception as exc:
            self.last_error = str(exc)
            self.armed = False
            return

        sample_rate = 16000
        block_samples = 1280  # 80ms
        speech_buf: list[np.ndarray] = []
        speaking = False
        silence_blocks = 0
        last_infer_ts = 0.0

        def callback(indata, frames, time_info, status):  # type: ignore[no-untyped-def]
            if not self.armed or self._stop_event.is_set():
                return
            mono = indata[:, 0].copy()
            rms = float(np.sqrt(np.mean(mono * mono) + 1e-12))
            nonlocal speaking, silence_blocks, speech_buf
            threshold = max(0.014, self.ambient_rms * 2.4)

            if self.on_audio_level:
                self.on_audio_level(round(min(1.0, rms * 12.0), 3), rms > threshold)

            if rms > threshold:
                speaking = True
                silence_blocks = 0
                speech_buf.append(mono)
                # Keep sliding cap of ~6 seconds
                if len(speech_buf) > 75:
                    speech_buf = speech_buf[-75:]
            else:
                if speaking:
                    silence_blocks += 1
                    speech_buf.append(mono)
                    if silence_blocks >= 6:  # ~480ms silence ends utterance
                        speaking = False
                else:
                    # Adapt ambient hall noise floor smoothly
                    self.ambient_rms = 0.95 * self.ambient_rms + 0.05 * rms

        try:
            with sd.InputStream(
                samplerate=sample_rate,
                channels=1,
                dtype="float32",
                blocksize=block_samples,
                callback=callback,
            ):
                while not self._stop_event.is_set():
                    time.sleep(0.05)
                    if not self.armed or not speech_buf:
                        continue
                    now = time.monotonic()
                    if speaking and (now - last_infer_ts) >= 0.28 and len(speech_buf) >= 3:
                        last_infer_ts = now
                        clip = np.concatenate(speech_buf)
                        text, asr_ms = self._transcribe_chunk(clip)
                        if text:
                            self.on_partial(text, False, asr_ms)
                    elif not speaking and speech_buf:
                        clip = np.concatenate(speech_buf)
                        speech_buf.clear()
                        if len(clip) >= sample_rate * 0.18:
                            text, asr_ms = self._transcribe_chunk(clip)
                            self.on_partial(text, True, asr_ms)
                        else:
                            self.on_partial("", True, 0.0)
        except Exception as exc:
            self.last_error = str(exc)
            self.armed = False
