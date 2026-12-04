"""Gives every test a fresh parser, an empty queue and a fixed game state, so tests never depend on luck."""

import pytest

import backend.main as main
from backend.core.incremental_parser import IncrementalCommandParser
from backend.core.models import GameState, HandSlot


def fixed_state() -> GameState:
    hand = [
        HandSlot(slot=0, card_name="Valkyrie", elixir_cost=4, affordable=True, confidence=1.0),
        HandSlot(slot=1, card_name="Knight", elixir_cost=3, affordable=True, confidence=1.0),
        HandSlot(slot=2, card_name="Fireball", elixir_cost=4, affordable=True, confidence=1.0),
        HandSlot(slot=3, card_name="Skeletons", elixir_cost=1, affordable=True, confidence=1.0),
    ]
    return GameState(elixir=10.0, hand=hand)


@pytest.fixture(autouse=True)
def fresh_game_globals(monkeypatch):
    monkeypatch.setattr(main, "parser", IncrementalCommandParser())
    monkeypatch.setattr(
        main.vision_engine,
        "step_and_read",
        lambda **kwargs: (fixed_state(), 1.0),
    )
    main.queue_manager.pending.clear()
    main.queue_manager.history.clear()
    yield
    main.queue_manager.pending.clear()
    main.queue_manager.history.clear()