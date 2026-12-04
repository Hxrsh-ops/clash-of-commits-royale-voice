"""Offline streaming speech recognition with Vosk, restricted to game vocabulary."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from voice.parser import CONTROL_WORDS, FILLERS, SEPARATORS


class ModelNotFoundError(FileNotFoundError):
    """Raised when the Vosk model folder is missing."""


@dataclass
class RecognitionResult:
    text: str
    is_final: bool
    confidence: float | None = None


def build_grammar(card_aliases: dict, location_aliases: dict) -> list[str]:
    """All words the player may say. A small vocabulary = faster, more accurate Vosk."""
    words = {w for aliases in (card_aliases, location_aliases)
             for phrase in aliases for w in phrase.lower().split()}
    words |= SEPARATORS | set(CONTROL_WORDS) | FILLERS
    return sorted(words) + ["[unk]"]


def missing_words(model_path: str | Path, words: list[str]) -> list[str] | None:
    """Words not in the model's vocabulary, or None if the model has no words.txt."""
    files = list(Path(model_path).rglob("words.txt"))
    if not files:
        return None
    vocab = {line.split()[0] for line in files[0].read_text(encoding="utf-8").splitlines() if line}
    return [w for w in words if w != "[unk]" and w not in vocab]


class Recognizer:
    """Feed 16 kHz int16 audio chunks; get partial and final transcripts back."""

    def __init__(self, model_path: str | Path, grammar: list[str],
                 samplerate: int = 16000) -> None:

        if not (Path(model_path) / "am").is_dir():
            raise ModelNotFoundError(
                f"Vosk model not found at {model_path}. Download "
                "vosk-model-small-en-us-0.15 and extract it there.")
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self._model = Model(str(model_path))
        self._rec = KaldiRecognizer(self._model, samplerate, json.dumps(grammar))
        self._rec.SetWords(True)
        self._last_partial = ""

    def feed(self, chunk: bytes) -> RecognitionResult | None:
        """Result when the transcript changed or an utterance ended, else None."""
        if self._rec.AcceptWaveform(chunk):
            res = json.loads(self._rec.Result())
            self._last_partial = ""
            return RecognitionResult(_clean(res.get("text", "")), True, _confidence(res))
        partial = _clean(json.loads(self._rec.PartialResult()).get("partial", ""))
        if partial and partial != self._last_partial:
            self._last_partial = partial
            return RecognitionResult(partial, False)
        return None

    def flush(self) -> RecognitionResult:
        """Final result for whatever audio is buffered (end of a recording)."""
        res = json.loads(self._rec.FinalResult())
        self._last_partial = ""
        return RecognitionResult(_clean(res.get("text", "")), True, _confidence(res))

    def reset(self) -> None:
        self._rec.Reset()
        self._last_partial = ""


def _clean(text: str) -> str:
    return " ".join(w for w in text.split() if w != "[unk]")


def _confidence(res: dict) -> float | None:
    words = [w for w in res.get("result", []) if w.get("word") != "[unk]"]
    return sum(w["conf"] for w in words) / len(words) if words else None


def wav_chunks(path: str | Path, chunk_ms: int = 50):
    """Yield (chunk_bytes, audio_time_s) from a 16 kHz mono 16-bit WAV file."""
    import wave
    with wave.open(str(path), "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            raise ValueError(f"{path}: need 16 kHz mono 16-bit PCM WAV")
        frames = int(16000 * chunk_ms / 1000)
        t = 0.0
        while data := w.readframes(frames):
            t += len(data) / 2 / 16000
            yield data, t
