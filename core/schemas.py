"""Stable cross-team contracts. All timestamps use time.monotonic()."""

from dataclasses import dataclass, field
from uuid import uuid4
from typing import Literal


@dataclass(frozen=True)
class Command:
    card: str
    location: str
    timestamp: float
    confidence: float | None = None
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass(frozen=True)
class Card:
    name: str
    slot: int
    cost: int


@dataclass(frozen=True)
class GameState:
    hand: list[Card]
    elixir: int | None
    match_active: bool
    timestamp: float


@dataclass(frozen=True)
class ActionResult:
    command: Command
    status: Literal["dispatched", "confirmed", "rejected", "unconfirmed"]
    message: str
    latency_ms: float

    @property
    def success(self) -> bool:
        return self.status == 'confirmed'
