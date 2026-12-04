"""Pure decision boundary for independently testing Member 3 logic."""

from time import monotonic

from config import ControllerConfig
from controller.coordinate_mapper import CoordinateMapper
from controller.validator import validate
from core.schemas import Card, Command, GameState


def decide(command: Command, state: GameState | None, mapper: CoordinateMapper,
           config: ControllerConfig) -> tuple[Card, tuple[float, float]]:
    card = validate(command, state, monotonic(), config)
    return card, mapper.resolve(command.location)
