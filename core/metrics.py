"""Monotonic elapsed-time measurement helpers."""

from time import monotonic


def elapsed_ms(started_at: float) -> float:
    return max(0.0, (monotonic() - started_at) * 1000)
