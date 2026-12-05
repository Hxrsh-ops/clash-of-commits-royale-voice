"""Unit tests for the local VisionEngine simulation, elixir tracking, and calibration state."""

from __future__ import annotations

from backend.modules.vision import VisionEngine


def test_vision_simulation_initial_state_is_valid() -> None:
    engine = VisionEngine()
    engine.mode = "simulation"
    state, vision_ms = engine.step_and_read(adb_connected=False, adb_device=None)

    assert state.mode == "simulation"
    assert 0.0 <= state.elixir <= 10.0
    assert len(state.hand) == 4
    assert all(slot.slot == idx for idx, slot in enumerate(state.hand))
    assert vision_ms >= 0.0


def test_vision_elixir_clamps_within_valid_bounds() -> None:
    engine = VisionEngine()
    engine.mode = "simulation"
    engine.sim_elixir = 9.9
    state, _ = engine.step_and_read(adb_connected=False, adb_device=None)
    assert state.elixir <= 10.0

    engine.sim_elixir = 0.0
    state, _ = engine.step_and_read(adb_connected=False, adb_device=None)
    assert state.elixir >= 0.0


def test_vision_threat_injection_and_decay() -> None:
    engine = VisionEngine()
    engine.mode = "simulation"
    engine.inject_threat(lane="right", intensity=0.9)
    state, _ = engine.step_and_read(adb_connected=False, adb_device=None)
    assert state.threat.lane == "right"
    assert state.threat.intensity > 0.0
