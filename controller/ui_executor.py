"""UI (menu / button) action adapters. Voice produces voice.parser.UiCommand;
these execute it. Mock by default: the Lexi brief keeps simulated execution until
coordinates are verified on the real phone."""
from __future__ import annotations

import json
from threading import Lock
from typing import Protocol

from config import DATA_DIR
from controller.adb_executor import AdbExecutor


class UiExecutor(Protocol):
    def execute(self, command) -> str:
        """Perform the action once; return a short status message; raise on failure."""
        ...


class MockUiExecutor:
    def __init__(self) -> None:
        self.lock = Lock()
        self.actions: list[tuple[str, int | None]] = []

    def execute(self, command) -> str:
        with self.lock:
            self.actions.append((command.action, command.number))
        number = "" if command.number is None else f" {command.number}"
        return f"Simulated tap: {command.action}{number}"


def load_buttons(path=DATA_DIR / "ui_buttons.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["buttons"]


class AdbUiExecutor:
    """Taps calibrated button positions (fractions of the phone content) over ADB.
    Refuses any action whose position is still null in data/ui_buttons.json."""

    def __init__(self, adb: AdbExecutor, buttons: dict | None = None) -> None:
        self.adb = adb
        self.buttons = buttons if buttons is not None else load_buttons()

    def position(self, command) -> tuple[float, float]:
        spot = self.buttons.get(command.action)
        if command.action == "open_chest" and command.number is not None:
            spot = self.buttons.get("select_chest")      # "open chest two" taps chest 2
        if isinstance(spot, list) and spot and isinstance(spot[0], list):   # numbered
            if command.number is None or not (1 <= command.number <= len(spot)):
                raise ValueError(f"{command.action}: no button for number {command.number}")
            spot = spot[command.number - 1]
        if not (isinstance(spot, list) and len(spot) == 2 and all(isinstance(v, (int, float)) for v in spot)):
            raise ValueError(f"{command.action}: button not calibrated in data/ui_buttons.json")
        if not all(0 <= v <= 1 for v in spot):
            raise ValueError(f"{command.action}: calibrated point outside phone content")
        return spot[0], spot[1]

    def execute(self, command) -> str:
        x, y = self.adb.calibration.pixels(self.position(command))
        self.adb.shell("input", "tap", str(x), str(y))
        return f"Tapped {command.action} at {x},{y}"
