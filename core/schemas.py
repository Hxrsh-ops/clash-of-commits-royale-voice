"""Stable cross-team contracts. All timestamps use time.monotonic()."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Command:
    card: str
    location: str
    timestamp: float
    confidence: float | None = None


@dataclass(frozen=True)
class Card:
    name: str
    slot: int
    cost: int


@dataclass(frozen=True)
class GameState:
    hand: list[Card]
    elixir: int
    match_active: bool
    timestamp: float


@dataclass(frozen=True)
class ActionResult:
    command: Command
    success: bool
    message: str
    latency_ms: float
