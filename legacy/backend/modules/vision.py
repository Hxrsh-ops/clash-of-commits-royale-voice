"""
Member 2: Computer Vision + Live Match Simulator.
- In 'scrcpy_adb' mode: grabs frames via mss, reads HSV Elixir bar,
  matches 4-slot hand cards against templates (if present), and scans red Threat Radar.
- In 'simulation' mode: runs a realistic Clash Royale match state (live elixir regen,
  8-card deck cycling, simulated enemy left/right lane threats) for instant zero-phone testing.
"""

from __future__ import annotations

import json
import random
import time
from pathlib import Path

import cv2
import numpy as np

from backend.core.cards import CARD_MAP, DEFAULT_DECK
from backend.core.models import CalibrationConfig, GameState, HandSlot, ThreatSignal

CALIBRATION_FILE = Path(__file__).resolve().parent.parent.parent / "calibration.json"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent / "demo_workspace" / "card_templates"


def load_calibration() -> CalibrationConfig:
    if CALIBRATION_FILE.exists():
        try:
            return CalibrationConfig(**json.loads(CALIBRATION_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    return CalibrationConfig()


def save_calibration(cfg: CalibrationConfig) -> None:
    CALIBRATION_FILE.write_text(cfg.model_dump_json(indent=2), encoding="utf-8")


class VisionEngine:
    # Normalized card-row geometry for a portrait Clash Royale screen. The old
    # crop started too high and spread slots across the entire width, missing
    # most of the actual card art on common phone aspect ratios.
    HAND_Y0 = 0.85
    HAND_Y1 = 0.935
    HAND_X0 = 0.22
    HAND_STEP = 0.19
    HAND_WIDTH = 0.17
    HAND_MATCH_MIN = 0.52
    HAND_MATCH_GAP = 0.045
    def __init__(self) -> None:
        self.mode: str = "simulation"
        self.game_mode: str = "standard_1v1"
        self.calibration: CalibrationConfig = load_calibration()
        self.deck: list[str] = list(DEFAULT_DECK)
        self.hand_names: list[str] = self.deck[:4]
        # Manual live-hand labels are entered by the player when card-art
        # matching is uncertain. They are session-only and cleared after a play.
        self.manual_hand_names: list[str | None] = [None, None, None, None]
        self.queue_names: list[str] = self.deck[4:]
        self.elixir: float = 6.5
        self.elixir_rate: int = 1
        self._last_tick: float = time.monotonic()
        self._match_start: float = time.monotonic()
        self._threat: ThreatSignal = ThreatSignal(lane="none", intensity=0.0)
        self._templates: dict[str, np.ndarray] = self._load_templates()
        self._last_frame: np.ndarray | None = None

    def _load_templates(self) -> dict[str, np.ndarray]:
        loaded: dict[str, np.ndarray] = {}
        if TEMPLATES_DIR.exists():
            for p in TEMPLATES_DIR.glob("*.png"):
                img = cv2.imread(str(p))
                if img is not None:
                    loaded[p.stem] = cv2.resize(img, (64, 80))
        return loaded

    def reload_templates(self) -> int:
        self._templates = self._load_templates()
        return len(self._templates)

    def cycle_card(self, slot_idx: int) -> None:
        if 0 <= slot_idx < 4 and self.queue_names:
            played = self.hand_names[slot_idx]
            cost = CARD_MAP.get(played).cost if played in CARD_MAP else 3
            self.elixir = max(0.0, self.elixir - cost)
            self.hand_names[slot_idx] = self.queue_names.pop(0)
            self.queue_names.append(played)

    def inject_threat(self, lane: str = "right", intensity: float = 0.9) -> ThreatSignal:
        tx = 3.8 if lane == "left" else 14.2 if lane == "right" else 9.0
        self._threat = ThreatSignal(lane=lane, intensity=intensity, tile_x=tx, tile_y=14.0)
        return self._threat

    def _read_elixir_hsv(self, frame_bgr: np.ndarray) -> float:
        fh, fw = frame_bgr.shape[:2]
        y0, y1 = int(0.965 * fh), min(fh, int(0.992 * fh))
        x0, x1 = int(0.24 * fw), min(fw, int(0.95 * fw))
        crop = frame_bgr[max(0, y0) : y1, max(0, x0) : x1]
        if crop.size == 0:
            return self.elixir
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        # Clash Royale elixir bar is vibrant magenta/purple (H: 130..175, S: 80..255, V: 80..255)
        mask = cv2.inRange(hsv, np.array([130, 80, 80]), np.array([175, 255, 255]))
        col_has_elixir = (mask.mean(axis=0) > 40).astype(np.float32)
        filled_ratio = float(col_has_elixir.mean())
        return round(min(10.0, max(0.0, filled_ratio * 10.0)), 2)

    def _scan_threat_radar(self, frame_bgr: np.ndarray) -> ThreatSignal:
        fh, fw = frame_bgr.shape[:2]
        arena = frame_bgr[int(0.11 * fh) : int(0.73 * fh), int(0.05 * fw) : int(0.95 * fw)]
        if arena.size == 0:
            return ThreatSignal(lane="none", intensity=0.0)
        hsv = cv2.cvtColor(arena, cv2.COLOR_BGR2HSV)
        # Red enemy HP bar / spawn ring detection
        m1 = cv2.inRange(hsv, np.array([0, 140, 120]), np.array([10, 255, 255]))
        m2 = cv2.inRange(hsv, np.array([170, 140, 120]), np.array([180, 255, 255]))
        red = cv2.bitwise_or(m1, m2)
        mid_x = red.shape[1] // 2
        left_score = float(red[:, :mid_x].mean() / 255.0)
        right_score = float(red[:, mid_x:].mean() / 255.0)
        if max(left_score, right_score) < 0.008:
            return ThreatSignal(lane="none", intensity=0.0)
        if left_score > right_score:
            return ThreatSignal(lane="left", intensity=min(1.0, left_score * 30), tile_x=3.8, tile_y=14.0)
        return ThreatSignal(lane="right", intensity=min(1.0, right_score * 30), tile_x=14.2, tile_y=14.0)

    def find_card_slot_live(self, card_name: str) -> int | None:
        """Find a named card only when the live template match is unambiguous."""
        frame = self._last_frame
        tmpl = self._templates.get(card_name)
        if frame is None or tmpl is None:
            return None
        scores = self._hand_template_scores(frame)
        ranked = sorted(((entry.get(card_name, -1.0), idx) for idx, entry in enumerate(scores)), reverse=True)
        if not ranked or ranked[0][0] < self.HAND_MATCH_MIN:
            return None
        next_best = ranked[1][0] if len(ranked) > 1 else -1.0
        return ranked[0][1] if ranked[0][0] - next_best >= self.HAND_MATCH_GAP else None

    def _hand_template_scores(self, frame_bgr: np.ndarray) -> list[dict[str, float]]:
        fh, fw = frame_bgr.shape[:2]
        scores: list[dict[str, float]] = []
        for idx in range(4):
            x0 = int((self.HAND_X0 + idx * self.HAND_STEP) * fw)
            x1 = min(fw, x0 + int(self.HAND_WIDTH * fw))
            y0, y1 = int(self.HAND_Y0 * fh), min(fh, int(self.HAND_Y1 * fh))
            crop = frame_bgr[y0:y1, max(0, x0):x1]
            slot_scores: dict[str, float] = {}
            if crop.size:
                resized = cv2.resize(crop, (64, 80))
                for name, tmpl in self._templates.items():
                    score = float(cv2.matchTemplate(resized, tmpl, cv2.TM_CCOEFF_NORMED)[0][0])
                    slot_scores[name] = score
            scores.append(slot_scores)
        return scores

    def _match_hand_templates(self, frame_bgr: np.ndarray) -> list[HandSlot]:
        slots: list[HandSlot] = []
        scores = self._hand_template_scores(frame_bgr)
        for idx in range(4):
            ranked = sorted(scores[idx].items(), key=lambda item: item[1], reverse=True)
            card_name, best_score = ranked[0] if ranked else ("Unknown", -1.0)
            second_score = ranked[1][1] if len(ranked) > 1 else -1.0
            confident = best_score >= self.HAND_MATCH_MIN and best_score - second_score >= self.HAND_MATCH_GAP
            if not confident:
                card_name = "Unknown"
            conf = round(max(0.0, best_score), 2) if confident else 0.0
            info = CARD_MAP.get(card_name)
            cost = info.cost if info else 0
            slots.append(
                HandSlot(
                    slot=idx,
                    card_name=card_name,
                    elixir_cost=cost,
                    affordable=bool(info and self.elixir >= cost),
                    confidence=conf,
                )
            )
        return slots

    def step_and_read(
        self,
        adb_connected: bool = False,
        adb_device: str | None = None,
        latest_frame: np.ndarray | None = None,
        screen_context: str = "home",
        stream_source: str = "none",
        stream_fps: float = 0.0,
    ) -> tuple[GameState, float]:
        t0 = time.perf_counter()
        now = time.monotonic()
        dt = now - self._last_tick
        self._last_tick = now
        elapsed_match = int(now - self._match_start)

        if self.mode == "scrcpy_adb" and latest_frame is not None:
            self._last_frame = latest_frame
            if screen_context == "battle":
                self.elixir = self._read_elixir_hsv(latest_frame)
                self._threat = self._scan_threat_radar(latest_frame)
                hand_slots = self._match_hand_templates(latest_frame)
            else:
                self._threat = ThreatSignal(lane="none", intensity=0.0)
                hand_slots = self._build_unknown_hand()
        elif self.mode == "scrcpy_adb":
            hand_slots = self._build_unknown_hand()
        else:
            # Simulation mode: realistic Clash Royale elixir regen (1 elixir / 2.8s in 1x)
            if self.game_mode == "triple_elixir":
                self.elixir_rate = 3
            elif self.game_mode == "double_elixir":
                self.elixir_rate = 2
            elif self.game_mode == "ramp_up":
                self.elixir_rate = 3 if elapsed_match >= 120 else (2 if elapsed_match >= 60 else 1)
            else:
                self.elixir_rate = 3 if elapsed_match >= 240 else (2 if elapsed_match >= 120 else 1)
            regen_per_sec = (1.0 / 2.8) * self.elixir_rate
            self.elixir = round(min(10.0, self.elixir + dt * regen_per_sec), 2)
            # Decay simulated threat gradually
            if self._threat.intensity > 0:
                new_int = max(0.0, round(self._threat.intensity - dt * 0.06, 2))
                self._threat = ThreatSignal(
                    lane=self._threat.lane if new_int > 0 else "none",
                    intensity=new_int,
                    tile_x=self._threat.tile_x,
                    tile_y=self._threat.tile_y,
                )
            elif random.random() < 0.015:
                self.inject_threat(random.choice(["left", "right"]), 0.75)
            hand_slots = self._build_sim_hand()

        if self.mode == "scrcpy_adb" and screen_context == "battle":
            for idx, manual_name in enumerate(self.manual_hand_names):
                if manual_name and idx < len(hand_slots):
                    info = CARD_MAP.get(manual_name)
                    if info:
                        hand_slots[idx] = HandSlot(
                            slot=idx, card_name=manual_name, elixir_cost=info.cost,
                            affordable=self.elixir >= info.cost, confidence=1.0,
                        )

        vision_ms = round((time.perf_counter() - t0) * 1000, 2)
        state = GameState(
            mode="scrcpy_adb" if self.mode == "scrcpy_adb" else "simulation",
            screen_context=screen_context if self.mode == "scrcpy_adb" else "battle",  # type: ignore[arg-type]
            stream_source=stream_source,
            stream_fps=stream_fps,
            game_mode=self.game_mode,  # type: ignore[arg-type]
            match_active=(screen_context == "battle" if self.mode == "scrcpy_adb" else True),
            elixir=self.elixir,
            elixir_rate=self.elixir_rate,  # type: ignore[arg-type]
            match_seconds=elapsed_match,
            hand=hand_slots,
            next_card=(self.queue_names[0] if self.queue_names else "Unknown") if self.mode == "scrcpy_adb" else (self.queue_names[0] if self.queue_names else "Skeletons"),
            threat=self._threat,
            adb_connected=adb_connected,
            adb_device=adb_device,
            calibrated=CALIBRATION_FILE.exists() or self.mode == "simulation",
        )
        return state, vision_ms

    def _build_sim_hand(self) -> list[HandSlot]:
        slots: list[HandSlot] = []
        for idx, name in enumerate(self.hand_names[:4]):
            info = CARD_MAP.get(name)
            cost = info.cost if info else 4
            slots.append(
                HandSlot(
                    slot=idx,
                    card_name=name,
                    elixir_cost=cost,
                    affordable=self.elixir >= cost,
                    confidence=1.0,
                )
            )
        return slots

    def _build_unknown_hand(self) -> list[HandSlot]:
        return [
            HandSlot(slot=idx, card_name="Unknown", elixir_cost=0, affordable=False, confidence=0.0)
            for idx in range(4)
        ]
