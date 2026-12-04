"""
Member 3: Option A Execution Driver (scrcpy Win32 fast click + Persistent ADB Shell pipe).
Auto-discovers adb.exe & scrcpy.exe installed via WinGet.
"""

from __future__ import annotations

import glob
import os
import shutil
import subprocess
import time
from pathlib import Path

from backend.core.models import CalibrationConfig


def find_binary(name: str) -> str | None:
    on_path = shutil.which(name)
    if on_path:
        return on_path
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        pattern = str(Path(local_app) / "Microsoft" / "WinGet" / "Packages" / "*scrcpy*" / "**" / f"{name}.exe")
        matches = glob.glob(pattern, recursive=True)
        if matches:
            return matches[0]
    return None


class AdbScrcpyDriver:
    def __init__(self) -> None:
        self.adb_path = find_binary("adb")
        self.scrcpy_path = find_binary("scrcpy")
        self._shell_proc: subprocess.Popen[str] | None = None
        self.connected_device: str | None = None

    def check_device(self) -> str | None:
        if not self.adb_path:
            return None
        try:
            res = subprocess.run(
                [self.adb_path, "devices"],
                capture_output=True,
                text=True,
                timeout=6,
            )
            for line in res.stdout.splitlines():
                s = line.strip()
                if not s or s.startswith("List of") or s.startswith("*"):
                    continue
                parts = s.split()
                if len(parts) >= 2 and parts[1] == "device":
                    self.connected_device = parts[0]
                    return self.connected_device
        except Exception:
            pass
        self.connected_device = None
        return None

    def launch_clash_royale(self) -> bool:
        if not self.adb_path or not self.connected_device:
            return False
        try:
            res = subprocess.run(
                [
                    self.adb_path,
                    "-s",
                    self.connected_device,
                    "shell",
                    "monkey",
                    "-p",
                    "com.supercell.clashroyale",
                    "-c",
                    "android.intent.category.LAUNCHER",
                    "1",
                ],
                capture_output=True,
                timeout=6,
            )
            return res.returncode == 0
        except Exception:
            return False

    def get_phone_size(self) -> tuple[int, int] | None:
        if not self.adb_path or not self.connected_device:
            return None
        try:
            res = subprocess.run(
                [self.adb_path, "-s", self.connected_device, "shell", "wm", "size"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            for part in res.stdout.replace("Physical size:", "").split():
                if "x" in part:
                    w_s, h_s = part.strip().split("x")
                    return (int(w_s), int(h_s))
        except Exception:
            pass
        return None

    def launch_scrcpy(self) -> bool:
        if not self.scrcpy_path:
            return False
        try:
            subprocess.Popen(
                [
                    self.scrcpy_path,
                    "--window-title", "scrcpy",
                    "--max-fps", "60",
                    "--stay-awake",
                    "--window-x", "40",
                    "--window-y", "40",
                    "--window-height", "920",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception:
            return False

    def _ensure_shell(self) -> subprocess.Popen[str] | None:
        if not self.adb_path or not self.connected_device:
            return None
        if self._shell_proc is None or self._shell_proc.poll() is not None:
            self._shell_proc = subprocess.Popen(
                [self.adb_path, "-s", self.connected_device, "shell"],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                text=True,
                bufsize=1,
            )
        return self._shell_proc

    @staticmethod
    def tile_to_screen(tile_x: float, tile_y: float, cfg: CalibrationConfig) -> tuple[int, int]:
        ax, ay, aw, ah = cfg.arena_rect
        px = int(ax + (max(0.0, min(18.0, tile_x)) / 18.0) * aw)
        py = int(ay + (max(0.0, min(32.0, tile_y)) / 32.0) * ah)
        return px, py

    def deploy_card(
        self,
        slot_idx: int,
        tile_x: float,
        tile_y: float,
        cfg: CalibrationConfig,
        mode: str = "simulation",
    ) -> float:
        """
        Executes card selection + arena tap. Returns execution latency in milliseconds.
        In 'simulation' mode, measures dispatch overhead without clicking the desktop.
        """
        t0 = time.perf_counter()
        if slot_idx < 0 or slot_idx >= len(cfg.hand_slot_rects):
            return 0.0

        sx, sy, sw, sh = cfg.hand_slot_rects[slot_idx]
        card_cx = sx + sw // 2
        card_cy = sy + sh // 2
        arena_cx, arena_cy = self.tile_to_screen(tile_x, tile_y, cfg)

        if mode == "scrcpy_adb":
            # Prefer ultra-fast direct Win32 click on scrcpy window (<5ms)
            try:
                import pyautogui
                pyautogui.PAUSE = 0.0
                pyautogui.click(card_cx, card_cy)
                time.sleep(0.025)
                pyautogui.click(arena_cx, arena_cy)
            except Exception:
                proc = self._ensure_shell()
                if proc and proc.stdin:
                    pw, ph = cfg.phone_size
                    p_slot_x = int((0.22 + slot_idx * 0.19 + 0.085) * pw)
                    p_slot_y = int(0.835 * ph)
                    p_arena_x = int((0.05 + (max(0.0, min(18.0, tile_x)) / 18.0) * 0.90) * pw)
                    p_arena_y = int((0.11 + (max(0.0, min(32.0, tile_y)) / 32.0) * 0.62) * ph)
                    proc.stdin.write(f"input tap {p_slot_x} {p_slot_y}\n")
                    proc.stdin.write(f"input tap {p_arena_x} {p_arena_y}\n")
                    proc.stdin.flush()

        return round((time.perf_counter() - t0) * 1000, 2)

    def tap_normalized_phone(self, nx: float, ny: float, cfg: CalibrationConfig) -> float:
        """Taps normalized (0..1, 0..1) coordinates directly on the connected Android phone."""
        t0 = time.perf_counter()
        pw, ph = cfg.phone_size
        px = int(max(0.0, min(1.0, nx)) * pw)
        py = int(max(0.0, min(1.0, ny)) * ph)
        proc = self._ensure_shell()
        if proc and proc.stdin:
            proc.stdin.write(f"input tap {px} {py}\n")
            proc.stdin.flush()
        elif self.adb_path and self.connected_device:
            subprocess.run(
                [self.adb_path, "-s", self.connected_device, "shell", "input", "tap", str(px), str(py)],
                capture_output=True,
                timeout=3,
            )
        return round((time.perf_counter() - t0) * 1000, 2)

    def perform_nav_action(self, intent: str, cfg: CalibrationConfig) -> tuple[float, str]:
        """Executes hands-free Clash Royale menu navigation, battle start, OK, Back, Decks, Emotes."""
        nav_coords: dict[str, tuple[float, float, str]] = {
            "nav_tab_shop": (0.10, 0.94, "Opened Shop tab"),
            "nav_tab_decks": (0.30, 0.94, "Opened Decks/Collection tab"),
            "nav_tab_home": (0.50, 0.94, "Opened Battle Home tab"),
            "nav_tab_clan": (0.70, 0.94, "Opened Clan/Social tab"),
            "nav_tab_events": (0.90, 0.94, "Opened Events tab"),
            "nav_battle": (0.50, 0.72, "Tapped Battle button"),
            "nav_ok": (0.50, 0.85, "Tapped OK / Play Again"),
            "nav_deck_1": (0.18, 0.16, "Selected Deck 1"),
            "nav_deck_2": (0.34, 0.16, "Selected Deck 2"),
            "nav_deck_3": (0.50, 0.16, "Selected Deck 3"),
            "nav_deck_4": (0.66, 0.16, "Selected Deck 4"),
            "nav_deck_5": (0.82, 0.16, "Selected Deck 5"),
        }
        if intent == "nav_back":
            t0 = time.perf_counter()
            proc = self._ensure_shell()
            if proc and proc.stdin:
                proc.stdin.write("input keyevent 4\n")
                proc.stdin.flush()
            return round((time.perf_counter() - t0) * 1000, 2), "Sent Android BACK"
        if intent in ("nav_emote_gg", "nav_emote_wp"):
            t1 = self.tap_normalized_phone(0.14, 0.83, cfg)
            time.sleep(0.08)
            nx = 0.28 if intent == "nav_emote_gg" else 0.48
            t2 = self.tap_normalized_phone(nx, 0.73, cfg)
            return round(t1 + t2, 2), f"Sent emote ({intent})"
        if intent in nav_coords:
            nx, ny, desc = nav_coords[intent]
            ms = self.tap_normalized_phone(nx, ny, cfg)
            return ms, desc
        return 0.0, f"Unknown nav intent: {intent}"

    def trigger_ability(self, cfg: CalibrationConfig, mode: str = "simulation") -> float:
        t0 = time.perf_counter()
        ax, ay, aw, ah = cfg.champion_ability_rect
        cx, cy = ax + aw // 2, ay + ah // 2
        if mode == "scrcpy_adb":
            try:
                import pyautogui
                pyautogui.PAUSE = 0.0
                pyautogui.click(cx, cy)
            except Exception:
                proc = self._ensure_shell()
                if proc and proc.stdin:
                    proc.stdin.write(f"input tap {cx} {cy}\n")
                    proc.stdin.flush()
        return round((time.perf_counter() - t0) * 1000, 2)

    def tap_normalized_phone(self, nx: float, ny: float, cfg: CalibrationConfig) -> float:
        """Taps normalized (0..1, 0..1) coordinates directly on the connected Android phone."""
        t0 = time.perf_counter()
        pw, ph = cfg.phone_size
        px = int(max(0.0, min(1.0, nx)) * pw)
        py = int(max(0.0, min(1.0, ny)) * ph)
        proc = self._ensure_shell()
        if proc and proc.stdin:
            proc.stdin.write(f"input tap {px} {py}\n")
            proc.stdin.flush()
        elif self.adb_path and self.connected_device:
            subprocess.run(
                [self.adb_path, "-s", self.connected_device, "shell", "input", "tap", str(px), str(py)],
                capture_output=True,
                timeout=3,
            )
        return round((time.perf_counter() - t0) * 1000, 2)

    def perform_nav_action(self, intent: str, cfg: CalibrationConfig) -> tuple[float, str]:
        """Executes hands-free Clash Royale menu navigation, battle start, OK, Back, Decks, Emotes."""
        nav_coords: dict[str, tuple[float, float, str]] = {
            "nav_tab_shop": (0.10, 0.94, "Opened Shop tab"),
            "nav_tab_decks": (0.30, 0.94, "Opened Decks/Collection tab"),
            "nav_tab_home": (0.50, 0.94, "Opened Battle Home tab"),
            "nav_tab_clan": (0.70, 0.94, "Opened Clan/Social tab"),
            "nav_tab_events": (0.90, 0.94, "Opened Events tab"),
            "nav_battle": (0.50, 0.72, "Tapped Battle button"),
            "nav_ok": (0.50, 0.85, "Tapped OK / Play Again"),
            "nav_deck_1": (0.18, 0.16, "Selected Deck 1"),
            "nav_deck_2": (0.34, 0.16, "Selected Deck 2"),
            "nav_deck_3": (0.50, 0.16, "Selected Deck 3"),
            "nav_deck_4": (0.66, 0.16, "Selected Deck 4"),
            "nav_deck_5": (0.82, 0.16, "Selected Deck 5"),
        }
        if intent == "nav_back":
            t0 = time.perf_counter()
            proc = self._ensure_shell()
            if proc and proc.stdin:
                proc.stdin.write("input keyevent 4\n")
                proc.stdin.flush()
            return round((time.perf_counter() - t0) * 1000, 2), "Sent Android BACK"
        if intent in ("nav_emote_gg", "nav_emote_wp"):
            t1 = self.tap_normalized_phone(0.14, 0.83, cfg)
            time.sleep(0.08)
            nx = 0.28 if intent == "nav_emote_gg" else 0.48
            t2 = self.tap_normalized_phone(nx, 0.73, cfg)
            return round(t1 + t2, 2), f"Sent emote ({intent})"
        if intent in nav_coords:
            nx, ny, desc = nav_coords[intent]
            ms = self.tap_normalized_phone(nx, ny, cfg)
            return ms, desc
        return 0.0, f"Unknown nav intent: {intent}"
