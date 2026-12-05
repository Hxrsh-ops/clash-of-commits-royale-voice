"""
LEXI GPU-Accelerated Speech Recognition Engine (RTX 3070 Ti CUDA + Silero Neural VAD).
- Automatically registers pip-installed NVIDIA cuBLAS/cuDNN DLL directories on Windows.
- Loads Faster-Whisper `small.en` (244M params) on CUDA float16 (~40-70 ms on RTX 3070 Ti)
  with automatic CPU int8 fallback if CUDA is unavailable.
- Runs Silero Neural VAD (`vad_filter=True` via ONNXRuntime) to reject room noise, fan hum,
  and keyboard clicks so only real close-mic human speech is decoded.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

CLASH_INITIAL_PROMPT = (
    "Clash Royale voice commands: deploy Valkyrie, Fireball, Hog Rider, Musketeer, Giant, "
    "Mega Knight, Skeleton King, Wizard, Witch, Inferno Dragon, Cannon, Tesla, Skeletons, "
    "Ice Spirit, The Log, Prince, Dark Prince, Balloon, Arrows, Zap, Goblin Barrel, Goblins, "
    "Minions, left bridge, right bridge, middle, center, 4-3, defend left tower, defend right tower, "
    "Say the hand names distinctly: barrel means Goblin Barrel, gang means Goblin Gang, king means Skeleton King. "
    "Typical phrases: barrel right tower; gang left bridge; king defend right; play slot two at left bridge; "
    "play four on right; play slot four at right bridge; deploy Mega Knight behind my king tower. "
    "The word slot may sound like slow, four like for, and two like too or to. "
    "Common speech-recognition errors: jay ant means Giant; fruitless battery means Fireball; "
    "fireball on the laptop may mean Fireball on the left tower; define the right tower means defend right tower; "
    "main towel means main tower. Prefer these Clash Royale terms when the sound is close. "
    "attack left, attack right, counter air, use ability, start battle, battle, open decks, "
    "open shop, open social, open events, go home, click cancel, tap ok, go back, switch mode, "
    "switch to merge tactics, trophy road, deck 1, deck 2, deck 3."
)

_HALLUCINATION_BLOCKLIST = {
    "", ".", "...", "you", "you.", "thank you", "thank you.", "thanks", "thanks.",
    "thanks for watching", "thanks for watching.", "bye", "bye.", "okay.", "okay",
    "subscribe", "subtitles by", "amara.org", "mbc",
}


def register_nvidia_dll_paths() -> list[str]:
    """Add pip-installed nvidia/*/bin folders to Windows DLL search path for CTranslate2 CUDA."""
    added: list[str] = []
    if os.name != "nt":
        return added
    roots = [
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia",
        Path(__file__).resolve().parent.parent.parent / ".venv" / "Lib" / "site-packages" / "nvidia",
    ]
    seen: set[str] = set()
    for root in roots:
        if not root.exists():
            continue
        for bin_dir in root.glob("*/bin"):
            s = str(bin_dir.resolve())
            if s in seen or not bin_dir.is_dir():
                continue
            seen.add(s)
            try:
                os.add_dll_directory(s)
                os.environ["PATH"] = s + os.pathsep + os.environ.get("PATH", "")
                added.append(s)
            except Exception:
                pass
    return added


class GpuWhisperEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self.device_used: str = "unloaded"
        self.model_size: str = os.getenv("LEXI_WHISPER_MODEL", "small.en")
        self.last_error: str | None = None

    def load(self):
        with self._lock:
            if self._model is not None:
                return self._model
            register_nvidia_dll_paths()
            import ctranslate2
            from faster_whisper import WhisperModel

            has_cuda = False
            try:
                has_cuda = ctranslate2.get_cuda_device_count() > 0
            except Exception:
                has_cuda = False

            if has_cuda:
                try:
                    self._model = WhisperModel(
                        self.model_size,
                        device="cuda",
                        compute_type="float16",
                    )
                    self.device_used = f"cuda:{self.model_size}"
                    self.last_error = None
                    return self._model
                except Exception as exc:
                    self.last_error = f"CUDA init fallback ({str(exc)[:100]})"

            fallback_size = "base.en" if self.model_size == "small.en" else self.model_size
            self._model = WhisperModel(
                fallback_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=6,
            )
            self.device_used = f"cpu:{fallback_size}"
            return self._model

    def transcribe_f32(
        self,
        audio_f32: np.ndarray,
        use_silero_vad: bool = True,
    ) -> dict[str, Any]:
        if audio_f32 is None or len(audio_f32) < 2400:
            return {"text": "", "asr_ms": 0.0, "device": self.device_used}

        model = self.load()
        t0 = time.perf_counter()
        try:
            vad_params = (
                dict(min_silence_duration_ms=260, speech_pad_ms=180, threshold=0.48)
                if use_silero_vad
                else None
            )
            segments, _info = model.transcribe(
                audio_f32,
                language="en",
                beam_size=1,
                best_of=1,
                temperature=0.0,
                vad_filter=use_silero_vad,
                vad_parameters=vad_params,
                without_timestamps=True,
                condition_on_previous_text=False,
                no_speech_threshold=0.58,
                log_prob_threshold=-0.9,
                initial_prompt=CLASH_INITIAL_PROMPT,
            )
            raw_text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as exc:
            # If CUDA runtime fails mid-flight, transparently fall back to CPU int8
            if self.device_used.startswith("cuda:"):
                with self._lock:
                    self._model = None
                    self.last_error = f"CUDA runtime fallback: {str(exc)[:100]}"
                from faster_whisper import WhisperModel
                with self._lock:
                    self._model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=6)
                    self.device_used = "cpu:base.en"
                segments, _ = self._model.transcribe(
                    audio_f32,
                    language="en",
                    beam_size=1,
                    vad_filter=use_silero_vad,
                    without_timestamps=True,
                    condition_on_previous_text=False,
                    initial_prompt=CLASH_INITIAL_PROMPT,
                )
                raw_text = " ".join(s.text.strip() for s in segments).strip()
            else:
                self.last_error = str(exc)[:160]
                raw_text = ""

        clean = raw_text.strip()
        if clean.lower() in _HALLUCINATION_BLOCKLIST:
            clean = ""
        asr_ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"text": clean, "asr_ms": asr_ms, "device": self.device_used}

    def status(self) -> dict[str, Any]:
        return {
            "loaded": self._model is not None,
            "device": self.device_used,
            "model": self.model_size,
            "error": self.last_error,
        }


gpu_whisper = GpuWhisperEngine()
