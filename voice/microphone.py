"""Continuous microphone capture (16 kHz, mono, int16) for Vosk."""
from __future__ import annotations

import queue
import time


class MicrophoneError(RuntimeError):
    """Raised when no usable input device is available."""


class Microphone:
    """Streams raw audio chunks from the default (or given) input device.

    read() returns (chunk_bytes, capture_time) where capture_time is
    time.monotonic() when the chunk arrived, used for latency tracking.
    """

    def __init__(self, samplerate: int = 16000, blocksize: int = 800,
                 device: int | str | None = None) -> None:
        try:
            import sounddevice as sd
        except OSError as e:  # PortAudio missing
            raise MicrophoneError(f"Audio backend unavailable: {e}") from e
        self.samplerate = samplerate
        self._q: queue.Queue[tuple[bytes, float]] = queue.Queue(maxsize=100)
        try:
            self._stream = sd.RawInputStream(samplerate=samplerate, blocksize=blocksize,
                                             dtype="int16", channels=1, device=device,
                                             callback=self._callback)
            self._stream.start()
        except Exception as e:
            raise MicrophoneError(
                f"Could not open microphone (device={device!r}): {e}. "
                "Run `python -m voice.voice_service --list-devices`.") from e

    def _callback(self, indata, frames, time_info, status) -> None:
        item = (bytes(indata), time.monotonic())
        try:
            self._q.put_nowait(item)
        except queue.Full:  # consumer fell behind: drop oldest, keep latest audio
            try:
                self._q.get_nowait()
            except queue.Empty:
                pass
            self._q.put_nowait(item)

    def read(self, timeout: float = 0.5) -> tuple[bytes, float] | None:
        """Next audio chunk, or None if nothing arrived within timeout."""
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def close(self) -> None:
        self._stream.stop()
        self._stream.close()

    def __enter__(self) -> "Microphone":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def list_devices() -> str:
    import sounddevice as sd
    return str(sd.query_devices())
