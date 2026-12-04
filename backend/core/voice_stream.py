"""
Real-Time Zero-Lag Streaming Voice Engine for LEXI.
Engine: Vosk (vosk-model-small-en-in-0.4) using its FULL Indian-English language model
(NOT a flat unigram word list, which collapses n-gram priors and hallucinates short words).
Features:
  - Adaptive RMS speech gate with hangover tail (prevents silence/fan hum from firing commands)
  - Automatic native-rate fallback + linear resample to 16 kHz if mic rejects 16 kHz directly
  - Dead-mic detection warning (e.g., muted Bluetooth HFP headset)
  - Supports Mic Device Selection via /api/voice/devices
If the Vosk model is missing, voice is unavailable and the UI reports the reason.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Callable

VOSK_MODEL_DIR = Path(__file__).resolve().parent.parent.parent / "models" / "vosk-model-small-en-in-0.4"


def list_input_devices() -> list[dict[str, object]]:
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        default_idx = sd.default.device[0]
        out = []
        for idx, d in enumerate(devices):
            if d["max_input_channels"] > 0:
                out.append({
                    "index": idx,
                    "name": d["name"],
                    "samplerate": int(d["default_samplerate"]),
                    "is_default": idx == default_idx,
                })
        return out
    except Exception:
        return []


def _downsample_int16(samples, src_rate: int, dst_rate: int = 16000) -> bytes:
    import numpy as np

    if src_rate == dst_rate or len(samples) == 0:
        return samples.astype(np.int16).tobytes()
    ratio = dst_rate / float(src_rate)
    out_len = max(1, int(round(len(samples) * ratio)))
    x_old = np.linspace(0.0, 1.0, len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, out_len, endpoint=False)
    resampled = np.interp(x_new, x_old, samples.astype(np.float32))
    return np.clip(resampled, -32768, 32767).astype(np.int16).tobytes()


class AlwaysOnVoiceEngine:
    def __init__(
        self,
        on_partial: Callable[[str, bool, float], None],
        on_audio_level: Callable[[float, bool], None] | None = None,
    ) -> None:
        self.on_partial = on_partial
        self.on_audio_level = on_audio_level
        self.armed: bool = False
        self.preferred_engine: str = "faster_whisper"
        self.engine_name: str = "faster_whisper" if self._has_faster_whisper() else ("vosk_en_in" if VOSK_MODEL_DIR.exists() else "unavailable")
        self.model_loaded: bool = False
        self.device_index: int | None = None
        self.ambient_rms: float = 0.004
        self.last_error: str | None = None
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._vosk_model = None
        self._whisper_model = None

    @staticmethod
    def _has_faster_whisper() -> bool:
        try:
            import faster_whisper  # noqa: F401
            return True
        except Exception:
            return False

    def set_engine(self, engine: str) -> None:
        if engine not in ("faster_whisper", "vosk_en_in"):
            return
        was_armed = self.armed
        self.stop()
        self.preferred_engine = engine
        self.engine_name = engine
        self.last_error = None
        if was_armed:
            self.start()

    def set_device(self, device_index: int | None) -> None:
        was_armed = self.armed
        self.stop()
        self.device_index = device_index
        self.last_error = None
        if was_armed:
            self.start()

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            self.armed = True
            return True
        self._stop_event.clear()
        self.last_error = None
        self.armed = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        return True

    def set_armed(self, armed: bool) -> None:
        if armed:
            self.start()
        else:
            self.armed = False

    def stop(self) -> None:
        self.armed = False
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None

    def _run_loop(self) -> None:
        if self.preferred_engine == "faster_whisper" and self._has_faster_whisper():
            self.engine_name = "faster_whisper"
            self._run_whisper_loop()
            return
        if VOSK_MODEL_DIR.exists():
            self.engine_name = "vosk_en_in"
            self._run_vosk_loop()
        else:
            self.engine_name = "unavailable"
            self.last_error = "No local speech engine available (install faster-whisper or Vosk model)."
            self.armed = False

    def _run_whisper_loop(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
            from faster_whisper import WhisperModel

            if self._whisper_model is None:
                self._whisper_model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
            self.model_loaded = True
        except Exception as exc:
            self.last_error = f"Faster-Whisper init failed ({exc}); falling back to Vosk."
            if VOSK_MODEL_DIR.exists():
                self.engine_name = "vosk_en_in"
                self._run_vosk_loop()
            else:
                self.armed = False
            return

        prompt = (
            "Lexi, Clash Royale commands: start battle, open decks, open shop, open social, "
            "go back, tap ok, deploy Valkyrie, Hog Rider, Fireball, Musketeer, Cannon, "
            "Skeletons, Ice Spirit, The Log, middle, bridge, defend left, defend right, "
            "attack left, attack right, counter air, use ability, good game, cancel."
        )
        speech_buf: list = []
        hangover_blocks = 0
        silent_chunks = 0

        try:
            stream, capture_sr, block_frames = self._open_stream(sd)
            with stream:
                while not self._stop_event.is_set():
                    data, _ = stream.read(block_frames)
                    if not self.armed:
                        speech_buf.clear()
                        continue

                    raw_i16 = np.frombuffer(bytes(data), dtype=np.int16)
                    samples = raw_i16.astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(samples * samples) + 1e-12))
                    peak = float(np.max(np.abs(samples))) if samples.size else 0.0

                    if peak < 0.0008:
                        silent_chunks += 1
                        if silent_chunks >= 35 and not self.last_error:
                            self.last_error = (
                                "No audio detected from this mic (level near zero). "
                                "Switch to Google Live Speech or Microphone Array."
                            )
                    else:
                        silent_chunks = 0
                        if self.last_error and "No audio detected" in self.last_error:
                            self.last_error = None

                    threshold = max(0.009, self.ambient_rms * 2.3)
                    speaking = rms > threshold
                    if speaking:
                        hangover_blocks = 5  # 500ms pause finishes utterance
                    elif hangover_blocks > 0:
                        hangover_blocks -= 1
                    else:
                        self.ambient_rms = 0.94 * self.ambient_rms + 0.06 * min(rms, 0.02)

                    active = speaking or hangover_blocks > 0
                    if self.on_audio_level:
                        self.on_audio_level(round(min(1.0, rms * 14.0), 3), active)

                    if active:
                        pcm16 = _downsample_int16(raw_i16, capture_sr, 16000)
                        speech_buf.append(np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0)

                    # Transcribe when user pauses or utterance reaches 3.0s
                    total_samples = sum(len(c) for c in speech_buf)
                    if speech_buf and ((not active and total_samples >= 4000) or total_samples >= 48000):
                        audio_f32 = np.concatenate(speech_buf)
                        speech_buf.clear()
                        t0 = time.perf_counter()
                        segments, _ = self._whisper_model.transcribe(
                            audio_f32,
                            language="en",
                            beam_size=1,
                            vad_filter=False,
                            initial_prompt=prompt,
                        )
                        text = " ".join(s.text.strip() for s in segments).strip()
                        asr_ms = round((time.perf_counter() - t0) * 1000, 1)
                        if text and text.lower() not in ("thank you.", "thanks.", "you", "bye.", "."):
                            self.on_partial(text, True, max(20.0, asr_ms))
        except Exception as exc:
            self.last_error = str(exc)
            self.armed = False

    def _open_stream(self, sd):
        # Try 16 kHz directly first; if device rejects it, use its native rate and resample.
        try:
            stream = sd.RawInputStream(
                samplerate=16000,
                blocksize=1600,
                device=self.device_index,
                dtype="int16",
                channels=1,
            )
            return stream, 16000, 1600
        except Exception:
            info = sd.query_devices(self.device_index, "input")
            native_sr = int(info["default_samplerate"])
            block = max(512, int(native_sr * 0.1))
            stream = sd.RawInputStream(
                samplerate=native_sr,
                blocksize=block,
                device=self.device_index,
                dtype="int16",
                channels=1,
            )
            return stream, native_sr, block

    def _run_vosk_loop(self) -> None:
        try:
            import numpy as np
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
            if self._vosk_model is None:
                self._vosk_model = Model(str(VOSK_MODEL_DIR))
            self.model_loaded = True
            # Full built-in Indian-English language model (no broken unigram collapse)
            rec = KaldiRecognizer(self._vosk_model, 16000)
            rec.SetWords(False)
        except Exception as exc:
            self.last_error = str(exc)
            self.armed = False
            return

        last_partial = ""
        last_partial_ts = 0.0
        hangover_blocks = 0
        silent_chunks = 0
        silence_pcm = bytes(3200)  # 100ms of 16kHz int16 zeros

        try:
            stream, capture_sr, block_frames = self._open_stream(sd)
            with stream:
                while not self._stop_event.is_set():
                    data, _ = stream.read(block_frames)
                    if not self.armed:
                        continue

                    raw_i16 = np.frombuffer(bytes(data), dtype=np.int16)
                    samples = raw_i16.astype(np.float32) / 32768.0
                    rms = float(np.sqrt(np.mean(samples * samples) + 1e-12))
                    peak = float(np.max(np.abs(samples))) if samples.size else 0.0

                    # Detect dead/muted mic (common with Bluetooth HFP when not in call mode)
                    if peak < 0.0008:
                        silent_chunks += 1
                        if silent_chunks >= 35 and not self.last_error:
                            self.last_error = (
                                "No audio detected from this mic (level near zero). "
                                "Switch to Microphone Array or check headset mute."
                            )
                    else:
                        silent_chunks = 0
                        if self.last_error and "No audio detected" in self.last_error:
                            self.last_error = None

                    threshold = max(0.008, self.ambient_rms * 2.2)
                    speaking = rms > threshold
                    if speaking:
                        hangover_blocks = 7  # 700ms tail to finish utterances cleanly
                    elif hangover_blocks > 0:
                        hangover_blocks -= 1
                    else:
                        # Adapt noise floor gently while quiet
                        self.ambient_rms = 0.94 * self.ambient_rms + 0.06 * min(rms, 0.02)

                    if self.on_audio_level:
                        self.on_audio_level(round(min(1.0, rms * 14.0), 3), speaking or hangover_blocks > 0)

                    # Only feed real audio when speech or hangover is active; feed clean silence otherwise
                    if speaking or hangover_blocks > 0:
                        pcm = _downsample_int16(raw_i16, capture_sr, 16000)
                    else:
                        if not last_partial:
                            continue
                        pcm = silence_pcm

                    t0 = time.perf_counter()
                    if rec.AcceptWaveform(pcm):
                        res = json.loads(rec.Result())
                        text = res.get("text", "").strip()
                        asr_ms = round((time.perf_counter() - t0) * 1000, 1)
                        last_partial = ""
                        if text:
                            self.on_partial(text, True, max(15.0, asr_ms))
                    else:
                        part = json.loads(rec.PartialResult()).get("partial", "").strip()
                        if part and part != last_partial and (time.perf_counter() - last_partial_ts) >= 0.08:
                            last_partial = part
                            last_partial_ts = time.perf_counter()
                            asr_ms = round((time.perf_counter() - t0) * 1000, 1)
                            self.on_partial(part, False, max(15.0, asr_ms))
        except Exception as exc:
            self.last_error = str(exc)
            self.armed = False
