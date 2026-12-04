"""Latest-only game state, isolated from producer and consumer mutations."""

from copy import deepcopy
from threading import Condition
from time import monotonic

from core.schemas import GameState


class GameStateStore:
    def __init__(self) -> None:
        self._condition = Condition()
        self._state: GameState | None = None

    def update(self, state: GameState) -> bool:
        with self._condition:
            if self._state is not None and state.timestamp <= self._state.timestamp:
                return False
            self._state = deepcopy(state)
            self._condition.notify_all()
            return True

    def latest(self) -> GameState | None:
        with self._condition:
            return deepcopy(self._state)

    def wait_after(self, timestamp: float, timeout: float) -> GameState | None:
        deadline = monotonic() + timeout
        with self._condition:
            while self._state is None or self._state.timestamp <= timestamp:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            return deepcopy(self._state)
