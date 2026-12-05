"""
Member 3: Smart Elixir Pre-Buffer Queue & Execution Coordinator.
- Executes immediately if live elixir >= card cost.
- Buffers into pending_queue when short on elixir, auto-firing within 40ms once ready!
- Instantly clears pending_queue on "stop" / "cancel".
"""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass

from backend.core.models import ExecutionEvent, GameState, LatencyBreakdown, ParsedClause
from backend.core.tactical import resolve_clause_to_card
from backend.modules.vision import VisionEngine
from backend.services.adb_driver import AdbScrcpyDriver


@dataclass
class QueuedOrder:
    clause: ParsedClause
    asr_ms: float
    enqueued_at: float


class ElixirQueueManager:
    def __init__(self, vision: VisionEngine, driver: AdbScrcpyDriver) -> None:
        self.vision = vision
        self.driver = driver
        self.pending: list[QueuedOrder] = []
        self.history: list[ExecutionEvent] = []

    def clear_queue(self, reason: str = "Voice cancel command") -> ExecutionEvent:
        count = len(self.pending)
        self.pending.clear()
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="cancelled",
            card_name="QUEUE",
            elixir_cost=0,
            zone="none",
            tile_x=9.0,
            tile_y=20.0,
            raw_clause="cancel",
            reason=f"{reason} ({count} queued cleared)",
        )
        self.history.append(ev)
        return ev

    def submit_clause(self, clause: ParsedClause, state: GameState, vision_ms: float, asr_ms: float = 0.0) -> ExecutionEvent:
        if clause.kind == "control" and clause.intent == "cancel":
            return self.clear_queue()

        if clause.kind == "wake":
            ev = ExecutionEvent(
                event_id=uuid.uuid4().hex[:8],
                timestamp=time.time(),
                status="executed",
                card_name="LEXI",
                elixir_cost=0,
                zone=clause.intent or "wake",
                tile_x=9.0,
                tile_y=16.0,
                raw_clause=clause.raw_text,
                reason="LEXI awake — sidebar expanded" if clause.intent == "wake" else "LEXI minimized to pill",
                latency=LatencyBreakdown(
                    asr_ms=asr_ms,
                    parse_ms=clause.parse_ms,
                    vision_ms=0.0,
                    exec_ms=0.0,
                    total_ms=round(asr_ms + clause.parse_ms, 2),
                ),
            )
            self.history.append(ev)
            return ev

        if clause.kind == "nav" and clause.intent:
            exec_ms, desc = self.driver.perform_nav_action(clause.intent, self.vision.calibration)
            input_error = self.driver.last_input_error
            ev = ExecutionEvent(
                event_id=uuid.uuid4().hex[:8],
                timestamp=time.time(),
                status="error" if input_error else "executed",
                card_name="MENU",
                elixir_cost=0,
                zone=clause.intent,
                tile_x=9.0,
                tile_y=16.0,
                raw_clause=clause.raw_text,
                reason=f"Input failed: {input_error}" if input_error else desc,
                latency=LatencyBreakdown(
                    asr_ms=asr_ms,
                    parse_ms=clause.parse_ms,
                    vision_ms=0.0,
                    exec_ms=exec_ms,
                    total_ms=round(asr_ms + clause.parse_ms + exec_ms, 2),
                ),
            )
            self.history.append(ev)
            return ev

        if clause.kind == "ability":
            exec_ms = self.driver.trigger_ability(self.vision.calibration, mode=self.vision.mode)
            input_error = self.driver.last_input_error if self.vision.mode == "scrcpy_adb" else None
            ev = ExecutionEvent(
                event_id=uuid.uuid4().hex[:8],
                timestamp=time.time(),
                status="error" if input_error else "executed",
                card_name="Champion Ability",
                elixir_cost=1,
                zone="champion",
                tile_x=9.0,
                tile_y=24.0,
                raw_clause=clause.raw_text,
                reason=f"Input failed: {input_error}" if input_error else "Triggered Champion active ability button",
                latency=LatencyBreakdown(
                    asr_ms=asr_ms,
                    parse_ms=clause.parse_ms,
                    vision_ms=vision_ms,
                    exec_ms=exec_ms,
                    total_ms=round(asr_ms + clause.parse_ms + vision_ms + exec_ms, 2),
                ),
            )
            self.history.append(ev)
            return ev

        slot, tx, ty, reason = resolve_clause_to_card(clause, state)
        if slot is None or slot.slot < 0:
            ev = ExecutionEvent(
                event_id=uuid.uuid4().hex[:8],
                timestamp=time.time(),
                status="ignored",
                card_name=slot.card_name if slot else (clause.card_name or "Unknown"),
                elixir_cost=slot.elixir_cost if slot else 0,
                zone=clause.zone,
                tile_x=tx,
                tile_y=ty,
                raw_clause=clause.raw_text,
                reason=reason,
                latency=LatencyBreakdown(
                    asr_ms=asr_ms,
                    parse_ms=clause.parse_ms,
                    vision_ms=vision_ms,
                    exec_ms=0.0,
                    total_ms=round(asr_ms + clause.parse_ms + vision_ms, 2),
                ),
            )
            self.history.append(ev)
            return ev

        # Enough elixir -> DEPLOY IMMEDIATELY!
        if state.elixir >= slot.elixir_cost and not self.pending:
            return self._fire_now(slot.slot, slot.card_name, slot.elixir_cost, clause, tx, ty, reason, vision_ms, asr_ms)

        # Short on elixir -> SMART ELIXIR PRE-BUFFER QUEUE!
        self.pending.append(QueuedOrder(clause=clause, asr_ms=asr_ms, enqueued_at=time.monotonic()))
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="queued",
            card_name=slot.card_name,
            elixir_cost=slot.elixir_cost,
            slot=slot.slot,
            zone=clause.zone,
            tile_x=tx,
            tile_y=ty,
            raw_clause=clause.raw_text,
            reason=f"Elixir {state.elixir:.1f}/{slot.elixir_cost} — auto-deploying when ready",
            latency=LatencyBreakdown(
                asr_ms=asr_ms,
                parse_ms=clause.parse_ms,
                vision_ms=vision_ms,
                exec_ms=0.0,
                total_ms=round(asr_ms + clause.parse_ms + vision_ms, 2),
            ),
        )
        self.history.append(ev)
        return ev

    def _fire_now(
        self,
        slot_idx: int,
        card_name: str,
        cost: int,
        clause: ParsedClause,
        tx: float,
        ty: float,
        reason: str,
        vision_ms: float,
        asr_ms: float,
    ) -> ExecutionEvent:
        exec_ms = self.driver.deploy_card(slot_idx, tx, ty, self.vision.calibration, mode=self.vision.mode)
        input_error = self.driver.last_input_error if self.vision.mode == "scrcpy_adb" else None
        if not input_error:
            self.vision.cycle_card(slot_idx)
        total_ms = round(asr_ms + clause.parse_ms + vision_ms + exec_ms, 2)
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8],
            timestamp=time.time(),
            status="error" if input_error else "executed",
            card_name=card_name,
            elixir_cost=cost,
            slot=slot_idx,
            zone=clause.zone,
            tile_x=tx,
            tile_y=ty,
            raw_clause=clause.raw_text,
            reason=f"Input failed: {input_error}" if input_error else reason,
            latency=LatencyBreakdown(
                asr_ms=asr_ms,
                parse_ms=clause.parse_ms,
                vision_ms=vision_ms,
                exec_ms=exec_ms,
                total_ms=total_ms,
            ),
        )
        self.history.append(ev)
        return ev

    def tick_queue(self, state: GameState, vision_ms: float) -> list[ExecutionEvent]:
        """Auto-fires queued actions the exact millisecond live elixir >= required cost."""
        if not self.pending:
            return []
        fired: list[ExecutionEvent] = []
        # Process head of queue strictly in order
        head = self.pending[0]
        slot, tx, ty, reason = resolve_clause_to_card(head.clause, state)
        if slot is None or slot.slot < 0:
            self.pending.pop(0)
            return fired
        if state.elixir >= slot.elixir_cost:
            self.pending.pop(0)
            wait_sec = round(time.monotonic() - head.enqueued_at, 2)
            ev = self._fire_now(
                slot.slot,
                slot.card_name,
                slot.elixir_cost,
                head.clause,
                tx,
                ty,
                f"{reason} (auto-fired after {wait_sec}s elixir wait)",
                vision_ms,
                head.asr_ms,
            )
            fired.append(ev)
        return fired
