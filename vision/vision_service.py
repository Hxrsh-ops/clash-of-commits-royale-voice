"""Mock producer. TODO Member 2: publish fresh screen observations every 50–100 ms."""

from time import monotonic

from core.game_state import GameStateStore
from core.schemas import Card, GameState


def publish_mock_state(states: GameStateStore) -> None:
    states.update(GameState([
        Card("valkyrie", 0, 4), Card("fireball", 1, 4),
        Card("hog_rider", 2, 4), Card("musketeer", 3, 4),
    ], 10, True, monotonic()))
