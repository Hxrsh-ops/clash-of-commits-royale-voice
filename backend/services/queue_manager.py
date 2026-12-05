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
        # Optional vision-grounded resolver: clause -> (nx, ny, description) or None.
        self.ui_resolver = None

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
        if clause.kind == "clarify":
            if clause.intent == "bridge_side":
                question = "Which bridge should I use, left or right?"
            elif clause.intent == "card_position" and clause.card_name:
                question = f"Where should I place {clause.card_name}? Say left bridge, right bridge, a lane, or a tower."
            elif clause.intent == "slot_position" and clause.slot is not None:
                question = f"Where should I place hand slot {clause.slot + 1}? Say left bridge, right bridge, a lane, or a tower."
            else:
                question = "Which deck slot should I select, 1 through 5?"
            ev = ExecutionEvent(
                event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
                card_name=clause.card_name or "LEXI", elixir_cost=0, zone=clause.zone,
                tile_x=9.0, tile_y=16.0, raw_clause=clause.raw_text, reason=question,
                latency=LatencyBreakdown(asr_ms=asr_ms, parse_ms=clause.parse_ms,
                    total_ms=round(asr_ms + clause.parse_ms, 2)),
            )
            self.history.append(ev)
            return ev

        if clause.kind == "control" and clause.intent == "cancel":
            # Pending orders -> drop them. Nothing pending -> the player means the on-screen Cancel button.
            if self.pending or self.vision.mode != "scrcpy_adb":
                return self.clear_queue()
            clause = clause.model_copy(update={"kind": "nav", "intent": "nav_dialog_cancel", "zone": "menu"})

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
            hit = None
            if self.ui_resolver is not None and self.vision.mode == "scrcpy_adb":
                try:
                    hit = self.ui_resolver(clause)
                except Exception:
                    hit = None
            if hit:
                self.driver.last_input_error = None
                exec_ms = self.driver.tap_normalized_phone(hit[0], hit[1], self.vision.calibration)
                desc = hit[2]
            else:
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

        if clause.kind == "deploy_slot":
            idx = clause.slot
            if idx is None or idx < 0 or idx >= len(state.hand):
                return self._record_ignored(clause, "Choose a hand slot from 1 to 4", asr_ms)
            if state.mode == "scrcpy_adb" and state.screen_context != "battle":
                return self._record_ignored(clause, f"Card placement is disabled on the {state.screen_context} screen", asr_ms)
            hand_slot = state.hand[idx]
            known = hand_slot.card_name != "Unknown" and hand_slot.confidence >= 0.45
            card_name = hand_slot.card_name if known else f"Card {idx + 1}"
            cost = hand_slot.elixir_cost if known else 0
            if known and state.elixir < cost:
                return self._record_ignored(clause, f"Need {cost} elixir to play {card_name}; current elixir is {state.elixir:.1f}", asr_ms)
            return self._fire_now(idx, card_name, cost, clause, clause.tile_x, clause.tile_y,
                                  "Selected by explicit hand slot; card identity is unknown" if not known else
                                  f"Played {card_name} from hand slot {idx + 1}", vision_ms, asr_ms)

        if clause.kind in ("deploy", "tactical") and state.mode == "scrcpy_adb" and state.screen_context != "battle":
            return self._record_ignored(clause, f"Card placement is disabled on the {state.screen_context} screen", asr_ms)

        slot, tx, ty, reason = resolve_clause_to_card(clause, state)
        if (slot is None or slot.slot < 0) and clause.kind == "deploy" and clause.card_name and self.vision.mode == "scrcpy_adb":
            live_idx = next((i for i, name in enumerate(self.vision.manual_hand_names)
                             if name and name.lower() == clause.card_name.lower()), None)
            if live_idx is None:
                live_idx = self.vision.find_card_slot_live(clause.card_name)
            if live_idx is not None:
                from backend.core.cards import CARD_MAP
                from backend.core.models import HandSlot
                info = CARD_MAP.get(clause.card_name)
                cost = info.cost if info else 4
                slot = HandSlot(slot=live_idx, card_name=clause.card_name, elixir_cost=cost, affordable=True, confidence=0.6)
                reason = f"Matched {clause.card_name} live in hand slot {live_idx + 1}"
        if slot is None or slot.slot < 0:
            if self.vision.mode == "scrcpy_adb" and any(s.card_name == "Unknown" for s in state.hand):
                if clause.kind == "deploy":
                    reason = f"Hand scan is uncertain, so I can't safely identify {clause.card_name}. Say 'play slot one/two/three/four at {clause.zone}' or wait for the card scan."
                elif clause.kind == "tactical":
                    side = clause.zone if clause.zone in ("left", "right") else "left or right"
                    reason = f"Hand scan is uncertain, so I can't safely choose a defense card. Say 'play slot one/two/three/four at defend {side}'."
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
        if not input_error and self.vision.mode == "simulation":
            self.vision.cycle_card(slot_idx)
        elif not input_error and self.vision.mode == "scrcpy_adb":
            # After a live card is played the four-card hand rotates. Drop manual
            # labels so the next card name cannot accidentally target the old slot.
            self.vision.manual_hand_names[:] = [None, None, None, None]
            reason = f"{reason}. Live hand labels cleared after play; re-identify uncertain cards before using names again."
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

    def _record_ignored(self, clause: ParsedClause, reason: str, asr_ms: float) -> ExecutionEvent:
        ev = ExecutionEvent(
            event_id=uuid.uuid4().hex[:8], timestamp=time.time(), status="ignored",
            card_name=clause.card_name or (f"Card {clause.slot + 1}" if clause.slot is not None else "LEXI"),
            elixir_cost=0, slot=clause.slot, zone=clause.zone, tile_x=clause.tile_x, tile_y=clause.tile_y,
            raw_clause=clause.raw_text, reason=reason,
            latency=LatencyBreakdown(asr_ms=asr_ms, parse_ms=clause.parse_ms,
                                     total_ms=round(asr_ms + clause.parse_ms, 2)),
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
