"""
Shared Pydantic contracts across all 5 modules (Voice, Parser, Vision, Executor, HUD).
"""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class HandSlot(BaseModel):
    slot: int  # 0..3
    card_name: str = "Unknown"
    elixir_cost: int = 0
    affordable: bool = False
    confidence: float = 0.0


class ThreatSignal(BaseModel):
    lane: Literal["left", "right", "center", "none"] = "none"
    intensity: float = 0.0  # 0.0 .. 1.0
    tile_x: float = 9.0
    tile_y: float = 12.0


class GameState(BaseModel):
    mode: Literal["simulation", "scrcpy_adb"] = "simulation"
    screen_context: Literal["home", "decks", "battle"] = "home"
    stream_source: str = "none"
    stream_fps: float = 0.0
    game_mode: Literal[
        "standard_1v1",
        "double_elixir",
        "triple_elixir",
        "sudden_death",
        "ramp_up",
        "rage",
    ] = "standard_1v1"
    match_active: bool = True
    elixir: float = 6.0
    elixir_rate: Literal[1, 2, 3] = 1
    match_seconds: int = 45
    hand: list[HandSlot] = Field(default_factory=list)
    next_card: str = "Skeletons"
    threat: ThreatSignal = Field(default_factory=ThreatSignal)
    adb_connected: bool = False
    adb_device: str | None = None
    calibrated: bool = True


class ParsedClause(BaseModel):
    clause_id: str
    raw_text: str
    kind: Literal["deploy", "deploy_slot", "tactical", "control", "ability", "nav", "wake", "clarify"]
    card_name: str | None = None
    slot: int | None = None  # Explicit 0..3 hand slot when card vision is uncertain.
    intent: str | None = None  # defend, counter_air, counter_swarm, push, cycle, spell_tower, cancel, ability, nav_*, wake, sleep
    zone: str = "middle"
    tile_x: float = 9.0
    tile_y: float = 19.0
    parse_ms: float = 0.0


class LatencyBreakdown(BaseModel):
    asr_ms: float = 0.0
    parse_ms: float = 0.0
    vision_ms: float = 0.0
    exec_ms: float = 0.0
    total_ms: float = 0.0


class ExecutionEvent(BaseModel):
    event_id: str
    timestamp: float
    status: Literal["executed", "queued", "cancelled", "ignored", "error"]
    card_name: str
    elixir_cost: int
    slot: int | None = None
    zone: str
    tile_x: float
    tile_y: float
    raw_clause: str
    reason: str = ""
    latency: LatencyBreakdown = Field(default_factory=LatencyBreakdown)


class CalibrationConfig(BaseModel):
    window_title: str = "scrcpy"
    scrcpy_rect: tuple[int, int, int, int] | None = None
    phone_size: tuple[int, int] = (1260, 2800)
    arena_rect: tuple[int, int, int, int] = (20, 90, 420, 620)  # x, y, w, h
    elixir_bar_rect: tuple[int, int, int, int] = (115, 760, 310, 20)
    hand_slot_rects: list[tuple[int, int, int, int]] = Field(
        default_factory=lambda: [
            (105, 650, 72, 92),
            (185, 650, 72, 92),
            (265, 650, 72, 92),
            (345, 650, 72, 92),
        ]
    )
    champion_ability_rect: tuple[int, int, int, int] = (365, 565, 48, 48)
