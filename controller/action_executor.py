"""Input adapter contract. Default scaffold only operates on mock state."""

from threading import Lock
from time import monotonic
from typing import Protocol

from core.game_state import GameStateStore
from core.schemas import Card, GameState


class ActionExecutor(Protocol):
    def dispatch(self, card: Card, position: tuple[float, float]) -> None:
        """Dispatch once; raise on failure. Return does not prove game acceptance."""
        ...


class MockActionExecutor:
    def __init__(self, state_store: GameStateStore) -> None:
        self.state_store = state_store
        self.lock = Lock()
        self.actions: list[tuple[int, tuple[float, float]]] = []

    def dispatch(self, card: Card, position: tuple[float, float]) -> None:
        with self.lock:
            state = self.state_store.latest()
            if state is None or card not in state.hand or state.elixir is None or state.elixir < card.cost:
                raise ValueError("Mock state changed before dispatch")
            self.actions.append((card.slot, position))
            # TODO Member 3: replace with a configured permitted input adapter.
            replacement = Card("skeletons", card.slot, 1)
            hand = [replacement if c.slot == card.slot else c for c in state.hand]
            self.state_store.update(GameState(hand, state.elixir - card.cost, True, monotonic()))
