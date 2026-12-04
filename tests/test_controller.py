"""Standalone Member 3 tests; no legacy backend dependencies required."""

from time import monotonic

import pytest

from config import ControllerConfig
from controller.action_executor import MockActionExecutor
from controller.command_queue import CommandQueue
from controller.controller_service import ControllerService
from controller.coordinate_mapper import CoordinateMapper
from core.events import EventBus
from core.game_state import GameStateStore
from core.schemas import Card, Command, GameState


def setup_controller(elixir=6, executor=None):
    states = GameStateStore()
    states.update(GameState([Card("valkyrie", 1, 4), Card("fireball", 2, 4)], elixir, True, monotonic()))
    commands, events = CommandQueue(), EventBus()
    adapter = executor or MockActionExecutor(states)
    controller = ControllerService(commands, states, events, adapter,
                                   ControllerConfig(verification_timeout_s=0.01))
    return controller, states, commands, adapter


def test_state_is_copied_and_old_frames_are_rejected():
    states = GameStateStore()
    hand = [Card("valkyrie", 1, 4)]
    assert states.update(GameState(hand, 6, True, 10))
    hand.clear()
    snapshot = states.latest()
    snapshot.hand.clear()
    assert len(states.latest().hand) == 1
    assert not states.update(GameState([], 0, False, 9))
    assert states.wait_after(10, 0.001) is None


def test_sequential_actions_use_updated_elixir():
    controller, _, _, adapter = setup_controller()
    assert controller.process(Command("valkyrie", "middle", monotonic())).success
    result = controller.process(Command("fireball", "right_bridge", monotonic()))
    assert not result.success
    assert "elixir" in result.message
    assert len(adapter.actions) == 1


def test_unknown_elixir_rejects_without_dispatch():
    controller, _, _, adapter = setup_controller(elixir=None)
    result = controller.process(Command("valkyrie", "middle", monotonic()))
    assert result.status == "rejected"
    assert result.message == "Elixir is unknown"
    assert not adapter.actions


@pytest.mark.parametrize("card,location,age", [
    ("valkyrie", "middle", 5), ("unknown", "middle", 0),
    ("valkyrie", "unknown", 0),
])
def test_invalid_commands_do_not_dispatch(card, location, age):
    controller, _, _, adapter = setup_controller()
    assert not controller.process(Command(card, location, monotonic() - age)).success
    assert adapter.actions == []


def test_pause_clears_queue_and_rejects_new_commands():
    controller, _, commands, adapter = setup_controller()
    command = Command("valkyrie", "middle", monotonic())
    assert commands.submit(command)
    assert not commands.submit(command)
    controller.pause()
    assert not commands.submit(Command("fireball", "middle", monotonic()))
    assert not controller.process(command).success
    assert adapter.actions == []


def test_unverified_dispatch_pauses_without_retry():
    class NoObservation:
        def dispatch(self, card, position):
            pass
    controller, _, commands, _ = setup_controller(executor=NoObservation())
    result = controller.process(Command("valkyrie", "middle", monotonic()))
    assert not result.success
    assert "unverified" in result.message
    assert commands.paused


def test_coordinate_mapping_uses_configured_resolution():
    assert CoordinateMapper.to_pixels((1, 1), (100, 200, 400, 600)) == (499, 799)


@pytest.mark.parametrize("active,age", [(False, 0), (True, 1)])
def test_inactive_or_stale_state_rejects_action(active, age):
    states = GameStateStore()
    states.update(GameState([Card("valkyrie", 1, 4)], 6, active, monotonic() - age))
    adapter = MockActionExecutor(states)
    controller = ControllerService(CommandQueue(), states, EventBus(), adapter)
    assert not controller.process(Command("valkyrie", "middle", monotonic())).success
    assert adapter.actions == []
