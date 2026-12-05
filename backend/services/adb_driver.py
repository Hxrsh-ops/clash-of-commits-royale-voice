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
    if name.lower() == "adb":
        for sdk in (os.environ.get("ANDROID_SDK_ROOT"), os.environ.get("ANDROID_HOME")):
            if sdk:
                candidate = Path(sdk) / "platform-tools" / "adb.exe"
                if candidate.is_file():
                    return str(candidate)
        local_sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk" / "platform-tools" / "adb.exe"
        if local_sdk.is_file():
            return str(local_sdk)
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
        self.last_input_error: str | None = None
        self.last_input_path: str = "none"
        self.scrcpy_max_fps = max(1, min(240, int(float(os.getenv("LEXI_SCRCPY_MAX_FPS", "144")))))
        self._scrcpy_process: subprocess.Popen[bytes] | None = None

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
        if self._scrcpy_process and self._scrcpy_process.poll() is None:
            return True
        from backend.modules.calibrator import detect_scrcpy_window
        if detect_scrcpy_window("scrcpy") is not None:
            return True
        try:
            self._scrcpy_process = subprocess.Popen(
                [
                    self.scrcpy_path,
                    "--window-title", "scrcpy",
                    "--max-fps", str(self.scrcpy_max_fps),
                    "--video-bit-rate", "12M",
                    "--max-size", "1920",
                    "--no-audio",
                    "--stay-awake",
                    "--window-x", "40",
                    "--window-y", "40",
                    "--window-height", "920",
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(0.25)
            return self._scrcpy_process.poll() is None
        except Exception:
            self._scrcpy_process = None
            return False

    def _ensure_shell(self) -> subprocess.Popen[bytes] | None:
        if not self.adb_path or not self.connected_device:
            return None
        if self._shell_proc is None or self._shell_proc.poll() is not None:
            try:
                self._shell_proc = subprocess.Popen(
                    [self.adb_path, "-s", self.connected_device, "shell"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    bufsize=0,
                )
            except OSError as exc:
                self.last_input_error = f"Could not start ADB shell: {exc}"
                self._shell_proc = None
        return self._shell_proc

    def _shell_write(self, cmd: str) -> bool:
        """Write a single LF-terminated command to the persistent Android shell."""
        proc = self._ensure_shell()
        if not proc or not proc.stdin:
            return False
        try:
            proc.stdin.write((cmd.rstrip("\r\n") + "\n").encode("utf-8"))
            proc.stdin.flush()
            self.last_input_path = "adb-shell"
            return True
        except (BrokenPipeError, OSError) as exc:
            self._shell_proc = None
            self.last_input_error = f"ADB input pipe failed: {exc}"
            return False

    @staticmethod
    def tile_to_screen(tile_x: float, tile_y: float, cfg: CalibrationConfig) -> tuple[int, int]:
        ax, ay, aw, ah = cfg.arena_rect
        px = int(ax + (max(0.0, min(18.0, tile_x)) / 18.0) * aw)
        py = int(ay + (max(0.0, min(32.0, tile_y)) / 32.0) * ah)
        return px, py

    @staticmethod
    def _screen_to_phone(px: int, py: int, cfg: CalibrationConfig) -> tuple[int, int]:
        """Map calibrated scrcpy-client desktop pixels to native phone coordinates."""
        rect = cfg.scrcpy_rect
        phone_w, phone_h = cfg.phone_size
        if not rect:
            ax, ay, aw, ah = cfg.arena_rect
            client_w, client_h = aw / 0.90, ah / 0.62
            rect = (round(ax - 0.05 * client_w), round(ay - 0.11 * client_h), round(client_w), round(client_h))
        if rect and rect[2] > 0 and rect[3] > 0:
            left, top, width, height = rect
            nx = (px - left) / width
            ny = (py - top) / height
        else:
            # Old calibration files predate scrcpy_rect; retain their standard
            # Clash Royale card/arena mapping until the user recalibrates.
            nx = px / max(1, 520)
            ny = py / max(1, 1100)
        return (
            int(max(0.0, min(1.0, nx)) * phone_w),
            int(max(0.0, min(1.0, ny)) * phone_h),
        )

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
            self.last_input_error = None
            if not self.connected_device:
                self.last_input_error = "No authorised Android device is connected over ADB."
                return 0.0
            # Use direct normalized phone coordinates over persistent binary-LF ADB shell
            # so deployments ALWAYS hit Clash Royale regardless of scrcpy window position/size.
            slot_nx, slot_ny = self._normalized_hand_slot(slot_idx, cfg)
            arena_nx = 0.07 + (max(0.0, min(18.0, tile_x)) / 18.0) * 0.86
            arena_ny = 0.11 + (max(0.0, min(32.0, tile_y)) / 32.0) * 0.63
            pw, ph = cfg.phone_size
            p_slot_x, p_slot_y = int(slot_nx * pw), int(slot_ny * ph)
            p_arena_x, p_arena_y = int(arena_nx * pw), int(arena_ny * ph)
            first_tap = f"input tap {p_slot_x} {p_slot_y}"
            second_tap = f"input tap {p_arena_x} {p_arena_y}"
            if self._shell_write(first_tap):
                time.sleep(0.07)
                if not self._shell_write(second_tap):
                    try:
                        fallback = subprocess.run(
                            [self.adb_path, "-s", self.connected_device, "shell", *second_tap.split()],
                            capture_output=True, timeout=3,
                        ) if self.adb_path else None
                        if fallback and fallback.returncode == 0:
                            self.last_input_error = None
                            self.last_input_path = "adb-mixed"
                        else:
                            detail = fallback.stderr.decode(errors="replace")[:200] if fallback else "ADB unavailable"
                            self.last_input_error = f"Card selected but placement tap failed: {detail}"
                    except (OSError, subprocess.SubprocessError) as exc:
                        self.last_input_error = f"Card selected but placement tap failed: {exc}"
            elif self.adb_path:
                try:
                    self.last_input_error = None
                    select = subprocess.run([self.adb_path, "-s", self.connected_device, "shell", *first_tap.split()], capture_output=True, timeout=3)
                    if select.returncode:
                        raise RuntimeError(select.stderr.decode(errors="replace")[:200] or "Card selection tap failed")
                    time.sleep(0.05)
                    place = subprocess.run([self.adb_path, "-s", self.connected_device, "shell", *second_tap.split()], capture_output=True, timeout=3)
                    if place.returncode:
                        raise RuntimeError(place.stderr.decode(errors="replace")[:200] or "Arena placement tap failed")
                    self.last_input_path = "adb-one-shot"
                    self.last_input_error = None
                except (OSError, subprocess.SubprocessError) as exc:
                    self.last_input_error = f"ADB tap failed: {exc}"
                except RuntimeError as exc:
                    self.last_input_error = f"ADB tap failed: {exc}"
            else:
                self.last_input_error = "ADB shell input is not available."

        return round((time.perf_counter() - t0) * 1000, 2)

    @staticmethod
    def _normalized_hand_slot(slot_idx: int, cfg: CalibrationConfig) -> tuple[float, float]:
        """Map calibrated desktop hand rectangles back to phone-relative tap points."""
        idx = min(3, max(0, slot_idx))
        if cfg.scrcpy_rect and idx < len(cfg.hand_slot_rects):
            sx, sy, sw, sh = cfg.scrcpy_rect
            x, y, w, h = cfg.hand_slot_rects[idx]
            if sw > 0 and sh > 0:
                nx = (x + w / 2 - sx) / sw
                ny = (y + h / 2 - sy) / sh
                if 0.05 <= nx <= 0.95 and 0.70 <= ny <= 0.98:
                    return round(nx, 4), round(ny, 4)
        # Typical portrait Clash Royale hand centers; used only when calibration
        # has no usable scrcpy client rectangle.
        return (0.305 + idx * 0.19, 0.8925)

    def tap_normalized_phone(self, nx: float, ny: float, cfg: CalibrationConfig) -> float:
        """Taps normalized (0..1, 0..1) coordinates directly on the connected Android phone."""
        t0 = time.perf_counter()
        self.last_input_error = None
        pw, ph = cfg.phone_size
        px = int(max(0.0, min(1.0, nx)) * pw)
        py = int(max(0.0, min(1.0, ny)) * ph)
        if not self._shell_write(f"input tap {px} {py}"):
            if self.adb_path and self.connected_device:
                try:
                    res = subprocess.run(
                        [self.adb_path, "-s", self.connected_device, "shell", "input", "tap", str(px), str(py)],
                        capture_output=True,
                        timeout=3,
                    )
                    if res.returncode:
                        self.last_input_error = res.stderr.decode(errors="replace")[:200]
                    else:
                        self.last_input_path = "adb-one-shot"
                except (OSError, subprocess.SubprocessError) as exc:
                    self.last_input_error = f"ADB tap failed: {exc}"
            else:
                self.last_input_error = "No authorised Android device is connected over ADB."
        return round((time.perf_counter() - t0) * 1000, 2)

    def perform_nav_action(self, intent: str, cfg: CalibrationConfig) -> tuple[float, str]:
        """Executes hands-free Clash Royale menu navigation, battle start, OK, Back, Decks, Emotes."""
        self.last_input_error = None
        nav_coords: dict[str, tuple[float, float, str]] = {
            "nav_tab_shop": (0.09, 0.955, "Opened Shop tab"),
            "nav_tab_decks": (0.25, 0.955, "Opened Decks/Collection tab"),
            "nav_tab_home": (0.50, 0.955, "Opened Battle Home tab"),
            "nav_tab_events": (0.75, 0.955, "Opened Events tab"),
            "nav_tab_clan": (0.91, 0.955, "Opened Clan/Social tab"),
            "nav_battle": (0.50, 0.825, "Tapped Battle button"),
            # The mode selector is the small button immediately left of Battle.
            # x=.78 hits the trophy/ladder area on the current Home layout.
            "nav_mode_select": (0.22, 0.835, "Opened Game Mode selector"),
            "nav_pass_royale": (0.72, 0.20, "Opened Pass Royale"),
            "nav_top_menu": (0.91, 0.125, "Opened Settings/Menu"),
            "nav_ok": (0.65, 0.63, "Tapped OK button"),
            "nav_play_again": (0.50, 0.86, "Tapped Play Again / Continue"),
            "nav_dialog_cancel": (0.32, 0.63, "Tapped Cancel button on dialog"),
            "nav_deck_1": (0.18, 0.16, "Selected Deck 1"),
            "nav_deck_2": (0.34, 0.16, "Selected Deck 2"),
            "nav_deck_3": (0.50, 0.16, "Selected Deck 3"),
            "nav_deck_4": (0.66, 0.16, "Selected Deck 4"),
            "nav_deck_5": (0.82, 0.16, "Selected Deck 5"),
        }
        if intent == "nav_back":
            t0 = time.perf_counter()
            if not self._shell_write("input keyevent 4"):
                self.last_input_error = "No authorised Android device is connected over ADB."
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
            self.last_input_error = None
            if not self.connected_device:
                self.last_input_error = "No authorised Android device is connected over ADB."
                return 0.0
            px, py = self._screen_to_phone(cx, cy, cfg)
            if not self._shell_write(f"input tap {px} {py}"):
                self.last_input_error = "ADB shell input is not available."
        return round((time.perf_counter() - t0) * 1000, 2)
