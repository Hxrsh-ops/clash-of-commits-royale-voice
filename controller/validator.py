"""Pure validation of a command against a recent vision snapshot."""

from config import ControllerConfig
from core.schemas import Card, Command, GameState


def validate(command: Command, state: GameState | None, now: float, config: ControllerConfig) -> Card:
    if not 0 <= now - command.timestamp <= config.command_max_age_s:
        raise ValueError("Command is stale or has a future timestamp")
    if state is None or not 0 <= now - state.timestamp <= config.state_max_age_s:
        raise ValueError("Game state is unavailable or stale")
    if not state.match_active:
        raise ValueError("Match is not active")
    card = next((card for card in state.hand if card.name == command.card), None)
    if card is None:
        raise ValueError("Card is not in the current hand")
    if card.slot not in range(1, 5) or card.cost < 0:
        raise ValueError("Invalid card metadata")
    if state.elixir is None:
        raise ValueError('Elixir is unknown')
    if state.elixir < card.cost:
        raise ValueError("Insufficient elixir")
    return card
