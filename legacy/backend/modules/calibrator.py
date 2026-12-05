"""
Member 2: 1-Click scrcpy Window Auto-Detector & Proportional Calibrator.
Finds the live scrcpy window via pygetwindow and computes exact Clash Royale
arena, 4-card hand, elixir bar, and Champion ability bounding boxes.
"""

from __future__ import annotations

import base64
from typing import Any

import cv2
import numpy as np

from backend.core.models import CalibrationConfig


def detect_scrcpy_window(title_hint: str = "scrcpy") -> tuple[int, int, int, int] | None:
    """Returns (left, top, width, height) of the scrcpy client area if open."""
    try:
        import pygetwindow as gw
        matches = [
            w for w in gw.getAllWindows()
            if w.title and title_hint.lower() in w.title.lower() and w.width > 150 and w.height > 250
        ]
        if not matches:
            return None
        win = matches[0]
        # Trim standard Windows 10/11 titlebar (~32px) and thin side borders (~8px)
        cx = int(win.left + 8)
        cy = int(win.top + 32)
        cw = max(120, int(win.width - 16))
        ch = max(240, int(win.height - 40))
        return (cx, cy, cw, ch)
    except Exception:
        return None


def find_scrcpy_hwnd(title_hint: str = "scrcpy") -> int | None:
    """Return Win32 HWND for the scrcpy window (even if occluded behind LEXI or minimized)."""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd: int, _lparam: int) -> bool:
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if title_hint.lower() in buf.value.lower():
                found.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(_enum_cb, 0)
        return found[0] if found else None
    except Exception:
        return None


def grab_window_printwindow(hwnd: int) -> np.ndarray | None:
    """
    Capture a Win32 window's own DWM GPU texture via PrintWindow(PW_RENDERFULLCONTENT).
    Works even when scrcpy is completely behind a maximized LEXI window!
    Automatically un-minimizes silently (SW_SHOWNOACTIVATE) if minimized.
    """
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32

        # Avoid SetWindowPos on every captured frame: even a no-op can trigger
        # compositor work and drag the PrintWindow fallback well below target FPS.
        HWND_NOTOPMOST = -2
        HWND_BOTTOM = 1
        SWP_FLAGS = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
        GWL_EXSTYLE = -20
        WS_EX_TOPMOST = 0x00000008
        get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        if get_style(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST:
            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_FLAGS)

        # If user minimized scrcpy, restore silently at the VERY BOTTOM behind all windows
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
            user32.SetWindowPos(hwnd, HWND_BOTTOM, 0, 0, 0, 0, SWP_FLAGS)

        rect = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w < 80 or h < 120:
            return None

        hwnd_dc = user32.GetWindowDC(hwnd)
        if not hwnd_dc:
            return None
        mem_dc = gdi32.CreateCompatibleDC(hwnd_dc)
        bmp = gdi32.CreateCompatibleBitmap(hwnd_dc, w, h)
        old_obj = gdi32.SelectObject(mem_dc, bmp)
        try:
            # PW_CLIENTONLY (1) | PW_RENDERFULLCONTENT (2) = 3
            ok = user32.PrintWindow(hwnd, mem_dc, 3)
            if not ok:
                ok = user32.PrintWindow(hwnd, mem_dc, 2)
            if not ok:
                return None

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", wintypes.DWORD),
                    ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG),
                    ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD),
                    ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD),
                    ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG),
                    ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD),
                ]

            bmi = BITMAPINFOHEADER()
            bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.biWidth = w
            bmi.biHeight = -h  # top-down DIB
            bmi.biPlanes = 1
            bmi.biBitCount = 32
            bmi.biCompression = 0  # BI_RGB

            buf = ctypes.create_string_buffer(w * h * 4)
            lines = gdi32.GetDIBits(mem_dc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
            if lines != h:
                return None
            arr = np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 4))
            bgr = arr[:, :, :3].copy()
            # Reject all-black frames if GPU surface wasn't ready
            if float(bgr.mean()) < 1.0:
                return None
            return bgr
        finally:
            gdi32.SelectObject(mem_dc, old_obj)
            gdi32.DeleteObject(bmp)
            gdi32.DeleteDC(mem_dc)
            user32.ReleaseDC(hwnd, hwnd_dc)
    except Exception:
        return None


def fit_rect_to_phone_aspect(
    win_rect: tuple[int, int, int, int],
    phone_size: tuple[int, int] | None = None,
) -> tuple[int, int, int, int]:
    """Return the centered portrait phone surface inside a possibly letterboxed scrcpy window."""
    wx, wy, ww, wh = win_rect
    if phone_size and phone_size[0] > 0 and phone_size[1] > 0:
        phone_aspect = phone_size[0] / phone_size[1]
        window_aspect = ww / max(1, wh)
        if window_aspect > phone_aspect:
            content_w = max(1, round(wh * phone_aspect))
            wx += (ww - content_w) // 2
            ww = content_w
        elif window_aspect < phone_aspect:
            content_h = max(1, round(ww / phone_aspect))
            wy += (wh - content_h) // 2
            wh = content_h
    return (wx, wy, ww, wh)


def build_proportional_calibration(
    win_rect: tuple[int, int, int, int],
    window_title: str = "scrcpy",
    phone_size: tuple[int, int] | None = None,
) -> CalibrationConfig:
    wx, wy, ww, wh = fit_rect_to_phone_aspect(win_rect, phone_size)
    arena_rect = (
        int(wx + 0.05 * ww),
        int(wy + 0.11 * wh),
        int(0.90 * ww),
        int(0.62 * wh),
    )
    elixir_bar_rect = (
        int(wx + 0.24 * ww),
        int(wy + 0.965 * wh),
        int(0.71 * ww),
        max(12, int(0.027 * wh)),
    )
    # Four hand cards sit together in the lower third of a portrait capture.
    # Keep calibration geometry aligned with VisionEngine's hand recognizer.
    slot_w = int(0.17 * ww)
    slot_h = int(0.085 * wh)
    slot_y = int(wy + 0.85 * wh)
    hand_slot_rects = [
        (int(wx + (0.22 + i * 0.19) * ww), slot_y, slot_w, slot_h)
        for i in range(4)
    ]
    champion_ability_rect = (
        int(wx + 0.84 * ww),
        int(wy + 0.68 * wh),
        max(32, int(0.12 * ww)),
        max(32, int(0.07 * wh)),
    )
    return CalibrationConfig(
        window_title=window_title,
        scrcpy_rect=(wx, wy, ww, wh),
        phone_size=phone_size or (1260, 2800),
        arena_rect=arena_rect,
        elixir_bar_rect=elixir_bar_rect,
        hand_slot_rects=hand_slot_rects,
        champion_ability_rect=champion_ability_rect,
    )


def render_calibration_preview_b64(cfg: CalibrationConfig) -> dict[str, Any]:
    """Grabs current screen region around calibration and draws overlay boxes as base64 PNG."""
    try:
        import mss
        ax, ay, aw, ah = cfg.arena_rect
        ex, ey, ew, eh = cfg.elixir_bar_rect
        x1 = max(0, min(ax, ex) - 30)
        y1 = max(0, ay - 60)
        x2 = max(ax + aw, ex + ew) + 30
        y2 = ey + eh + 30

        with mss.MSS() as sct:
            shot = sct.grab({"left": x1, "top": y1, "width": max(100, x2 - x1), "height": max(100, y2 - y1)})
            img = np.array(shot)[:, :, :3].copy()

        def draw_box(rect: tuple[int, int, int, int], color: tuple[int, int, int], label: str) -> None:
            rx, ry, rw, rh = rect
            cv2.rectangle(img, (rx - x1, ry - y1), (rx - x1 + rw, ry - y1 + rh), color, 2)
            cv2.putText(img, label, (rx - x1 + 4, max(14, ry - y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1)

        draw_box(cfg.arena_rect, (0, 255, 130), "ARENA 18x32")
        draw_box(cfg.elixir_bar_rect, (255, 0, 220), "ELIXIR")
        draw_box(cfg.champion_ability_rect, (0, 210, 255), "ABILITY")
        for idx, sr in enumerate(cfg.hand_slot_rects):
            draw_box(sr, (255, 200, 0), f"S{idx + 1}")

        ok, buf = cv2.imencode(".png", img)
        if not ok:
            return {"ok": False, "error": "PNG encode failed"}
        return {"ok": True, "image_b64": base64.b64encode(buf.tobytes()).decode("ascii")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
