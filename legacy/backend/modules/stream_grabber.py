"""Low-latency, measured capture from the visible scrcpy client window.

The desktop capture path is a sampler: the phone/scrcpy encoder and the host
display compositor set the true source rate. We therefore report measured
rates and never advertise the configured scrcpy ceiling as achieved FPS.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Literal

import cv2
import numpy as np

from backend.modules.account_learner import grab_phone_frame_adb
from backend.modules.calibrator import (
    detect_scrcpy_window,
    find_scrcpy_hwnd,
    fit_rect_to_phone_aspect,
    grab_window_printwindow,
)

ScreenContext = Literal["home", "decks", "battle"]


def classify_screen_context(frame_bgr: np.ndarray) -> ScreenContext:
    h, w = frame_bgr.shape[:2]
    if h < 100 or w < 80:
        return "home"
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    # On portrait phones the elixir meter sits below the four-card row near
    # the bottom edge. The old 0.93..0.97 strip crossed card art instead.
    elixir_roi = hsv[int(0.965 * h):int(0.992 * h), int(0.24 * w):int(0.95 * w)]
    if elixir_roi.size:
        purple = cv2.inRange(elixir_roi, np.array([130, 90, 90]), np.array([175, 255, 255]))
        if float(purple.mean() / 255.0) > 0.08:
            return "battle"
    # Detect a battle from the stable card/action band as well as arena colors;
    # Clash arenas vary widely and many current arenas are mostly stone/sand.
    hand_roi = hsv[int(0.85 * h):int(0.945 * h), int(0.24 * w):int(0.76 * w)]
    if hand_roi.size:
        hand_blue = float(cv2.inRange(hand_roi, np.array([95, 70, 55]), np.array([135, 255, 255])).mean() / 255.0)
        hand_purple = float(cv2.inRange(hand_roi, np.array([130, 55, 55]), np.array([175, 255, 255])).mean() / 255.0)
        if hand_blue > 0.10 and hand_purple > 0.035:
            return "battle"
    arena_roi = hsv[int(0.15 * h):int(0.72 * h), int(0.20 * w):int(0.80 * w)]
    if arena_roi.size:
        turf = cv2.inRange(arena_roi, np.array([28, 70, 70]), np.array([68, 255, 255]))
        if float(turf.mean() / 255.0) > 0.30:
            return "battle"
    decks_roi = hsv[int(0.90 * h):int(0.98 * h), int(0.21 * w):int(0.38 * w)]
    battle_roi = hsv[int(0.90 * h):int(0.98 * h), int(0.41 * w):int(0.59 * w)]
    if decks_roi.size and battle_roi.size:
        decks_blue = float(cv2.inRange(decks_roi, np.array([95, 110, 120]), np.array([125, 255, 255])).mean() / 255.0)
        battle_blue = float(cv2.inRange(battle_roi, np.array([95, 110, 120]), np.array([125, 255, 255])).mean() / 255.0)
        if decks_blue > 0.34 and decks_blue > battle_blue + 0.04:
            return "decks"
    # Also detect the bright blue "Decks" top sub-tab (y=0.09..0.15, x=0.04..0.46)
    top_decks = hsv[int(0.09 * h):int(0.15 * h), int(0.04 * w):int(0.46 * w)]
    top_coll = hsv[int(0.09 * h):int(0.15 * h), int(0.52 * w):int(0.94 * w)]
    if top_decks.size and top_coll.size:
        td_blue = float(cv2.inRange(top_decks, np.array([95, 120, 140]), np.array([122, 255, 255])).mean() / 255.0)
        tc_dark = float(cv2.inRange(top_coll, np.array([95, 60, 40]), np.array([130, 220, 140])).mean() / 255.0)
        if td_blue > 0.35 and tc_dark > 0.25:
            return "decks"
    return "home"


def crop_to_phone_aspect(frame_bgr: np.ndarray, phone_size: tuple[int, int]) -> np.ndarray:
    """Center-crop desktop letterboxing so video and controls use the phone surface."""
    if phone_size[0] <= 0 or phone_size[1] <= 0:
        return frame_bgr
    phone_aspect = phone_size[0] / phone_size[1]
    frame_h, frame_w = frame_bgr.shape[:2]
    frame_aspect = frame_w / max(1, frame_h)
    if frame_aspect > phone_aspect:
        crop_w = max(1, round(frame_h * phone_aspect))
        x0 = max(0, (frame_w - crop_w) // 2)
        return frame_bgr[:, x0:x0 + crop_w]
    if frame_aspect < phone_aspect:
        crop_h = max(1, round(frame_w / phone_aspect))
        y0 = max(0, (frame_h - crop_h) // 2)
        return frame_bgr[y0:y0 + crop_h, :]
    return frame_bgr


class LiveStreamGrabber:
    """Continuously samples scrcpy while keeping only the newest encoded frame."""

    def __init__(self, max_fps: float | None = None) -> None:
        self.latest_frame: np.ndarray | None = None
        self.latest_jpeg: bytes | None = None
        self.frame_id = 0
        self.frame_captured_at = 0.0
        self.source = "none"
        self.capture_backend = "unavailable"
        self.fps = 0.0
        self.screen_context: ScreenContext = "home"
        self.threat_lane = "none"
        self.max_fps = max(1.0, min(240.0, max_fps or float(os.getenv("LEXI_CAPTURE_MAX_FPS", "144"))))
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._adb_path: str | None = None
        self._device_id: str | None = None
        self._phone_size: tuple[int, int] | None = None
        self._video_clients = 0
        self._lock = threading.Lock()
        self._window: tuple[int, int, int, int] | None = None
        self._window_checked_at = 0.0
        self._samples: dict[str, float | int] = {
            "capture_fps": 0.0,
            "source_fps": 0.0,
            "encode_fps": 0.0,
            "capture_ms": 0.0,
            "encode_ms": 0.0,
            "jpeg_bytes": 0,
            "captured_frames": 0,
            "encoded_frames": 0,
            "dropped_frames": 0,
            "transport_fps": 0.0,
            "browser_decode_fps": 0.0,
            "browser_render_fps": 0.0,
            "decode_ms": 0.0,
            "render_ms": 0.0,
            "transport_ms": 0.0,
        }
        self._fps_window_start = time.monotonic()
        self._capture_window_count = 0
        self._source_window_count = 0
        self._encode_window_count = 0
        self._client_window_count = 0
        self._client_decode_total = 0.0
        self._client_render_total = 0.0
        self._client_transport_total = 0.0

    def set_adb(self, adb_path: str | None, device_id: str | None) -> None:
        self._adb_path, self._device_id = adb_path, device_id

    def set_phone_size(self, phone_size: tuple[int, int] | None) -> None:
        self._phone_size = phone_size

    def add_video_client(self) -> None:
        with self._lock:
            self._video_clients += 1

    def remove_video_client(self) -> None:
        with self._lock:
            self._video_clients = max(0, self._video_clients - 1)

    def snapshot(self) -> tuple[int, bytes | None, float]:
        with self._lock:
            return self.frame_id, self.latest_jpeg, self.frame_captured_at

    def diagnostics(self) -> dict[str, float | int | str]:
        with self._lock:
            return {
                **self._samples,
                "source": self.source,
                "capture_backend": self.capture_backend,
                "frame_id": self.frame_id,
                "configured_capture_ceiling_fps": self.max_fps,
            }

    def record_client_frame(self, decode_ms: float, render_ms: float, transport_ms: float = 0.0) -> None:
        """Record one frame acknowledged after browser decode and canvas paint."""
        with self._lock:
            self._client_window_count += 1
            self._client_decode_total += max(0.0, decode_ms)
            self._client_render_total += max(0.0, render_ms)
            self._client_transport_total += max(0.0, transport_ms)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="lexi-capture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        camera = getattr(self, "_capture_camera", None)
        if camera is not None:
            try:
                camera.stop()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    def _publish_metrics(self, capture_ms: float, encode_ms: float, jpeg_bytes: int) -> None:
        with self._lock:
            self._encode_window_count += 1
            self._samples["capture_ms"] = round(capture_ms, 2)
            self._samples["encode_ms"] = round(encode_ms, 2)
            self._samples["jpeg_bytes"] = jpeg_bytes
            self._samples["encoded_frames"] = int(self._samples["encoded_frames"]) + 1

    def _record_capture_sample(self, capture_ms: float, changed: bool) -> None:
        now = time.monotonic()
        with self._lock:
            self._capture_window_count += 1
            self._samples["captured_frames"] = int(self._samples["captured_frames"]) + 1
            self._samples["capture_ms"] = round(capture_ms, 2)
            if changed:
                self._source_window_count += 1
            elapsed = now - self._fps_window_start
            if elapsed >= 1.0:
                self._samples["capture_fps"] = round(self._capture_window_count / elapsed, 1)
                self._samples["source_fps"] = round(self._source_window_count / elapsed, 1)
                self._samples["encode_fps"] = round(self._encode_window_count / elapsed, 1)
                self._samples["transport_fps"] = round(self._client_window_count / elapsed, 1)
                self._samples["browser_decode_fps"] = round(self._client_window_count / elapsed, 1)
                self._samples["browser_render_fps"] = round(self._client_window_count / elapsed, 1)
                if self._client_window_count:
                    self._samples["decode_ms"] = round(self._client_decode_total / self._client_window_count, 2)
                    self._samples["render_ms"] = round(self._client_render_total / self._client_window_count, 2)
                    self._samples["transport_ms"] = round(self._client_transport_total / self._client_window_count, 2)
                self._samples["dropped_frames"] = max(
                    0, self._encode_window_count - self._client_window_count
                )
                self._capture_window_count = self._source_window_count = 0
                self._encode_window_count = self._client_window_count = 0
                self._client_decode_total = self._client_render_total = 0.0
                self._client_transport_total = 0.0
                self._fps_window_start = now
                self.fps = float(self._samples["capture_fps"])

    def _get_window(self) -> tuple[int, int, int, int] | None:
        now = time.monotonic()
        if now - self._window_checked_at >= 0.5:
            self._window = detect_scrcpy_window("scrcpy")
            self._window_checked_at = now
        return self._window

    def _loop(self) -> None:
        import mss

        sct = mss.MSS()
        dx_camera = None
        dx_region: tuple[int, int, int, int] | None = None
        prefer_dxgi = os.name == "nt" and os.getenv("LEXI_CAPTURE_BACKEND", "auto").lower() != "mss"
        if prefer_dxgi:
            try:
                import dxcam
                dx_camera = dxcam.create(output_color="BGR", max_buffer_len=4)
                self._capture_camera = dx_camera
                self.capture_backend = "dxgi"
            except Exception:
                self.capture_backend = "mss"
        else:
            self.capture_backend = "mss"
        last_adb_grab = 0.0
        last_source_sample: np.ndarray | None = None
        interval = 1.0 / self.max_fps
        while not self._stop.is_set():
            loop_start = time.perf_counter()
            frame: np.ndarray | None = None
            src = "none"
            capture_start = time.perf_counter()
            hwnd = find_scrcpy_hwnd("scrcpy") if os.name == "nt" else None
            # When scrcpy is behind a maximized LEXI window (or minimized), DXGI/MSS
            # would capture LEXI instead of scrcpy. Use Win32 PrintWindow (DWM texture)
            # so the live mirror stays 30-60 FPS and crystal clear even when covered!
            if hwnd is not None:
                try:
                    import ctypes
                    fg = int(ctypes.windll.user32.GetForegroundWindow())
                except Exception:
                    fg = 0
                if fg != hwnd:
                    pw_frame = grab_window_printwindow(hwnd)
                    if pw_frame is not None:
                        frame = pw_frame
                        src = "scrcpy_window"
                        self.capture_backend = "dwm_window"

            win = self._get_window() if frame is None else None
            if win is not None:
                phone_win = fit_rect_to_phone_aspect(win, self._phone_size)
                wx, wy, ww, wh = phone_win
                # Clamp to non-negative monitor bounds so maximized windows never fail DXGI/MSS
                mon = sct.monitors[1] if len(sct.monitors) > 1 else {"left": 0, "top": 0, "width": 2560, "height": 1440}
                left = max(int(mon["left"]), wx)
                top = max(int(mon["top"]), wy)
                right = min(int(mon["left"]) + int(mon["width"]), wx + ww)
                bottom = min(int(mon["top"]) + int(mon["height"]), wy + wh)
                clamped = (left, top, max(1, right - left), max(1, bottom - top))
                if dx_camera is not None and right > left and bottom > top:
                    try:
                        if dx_region != clamped:
                            if getattr(dx_camera, "is_capturing", False):
                                dx_camera.stop()
                            dx_camera.start(
                                region=(left, top, right, bottom),
                                target_fps=max(1, int(round(self.max_fps))),
                                # Keep a regular sample clock; downstream visual
                                # dedupe prevents repeated images being encoded.
                                video_mode=True,
                            )
                            dx_region = clamped
                        frame = dx_camera.get_latest_frame(copy=True)
                        if frame is not None:
                            src = "scrcpy_window"
                    except Exception:
                        try:
                            dx_camera.stop()
                        except Exception:
                            pass
                        dx_camera = None
                        self._capture_camera = None
                        self.capture_backend = "mss"
                if frame is None and right > left and bottom > top:
                    try:
                        shot = sct.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
                        frame = np.asarray(shot)[:, :, :3].copy()
                        src = "scrcpy_window"
                    except Exception:
                        self._window = None
            capture_ms = (time.perf_counter() - capture_start) * 1000

            now = time.monotonic()
            if frame is None and self._adb_path and self._device_id and now - last_adb_grab >= 0.55:
                last_adb_grab = now
                capture_start = time.perf_counter()
                frame = grab_phone_frame_adb(self._adb_path, self._device_id)
                capture_ms = (time.perf_counter() - capture_start) * 1000
                if frame is not None:
                    src = "adb_screencap"

            if frame is not None:
                if self._phone_size and all(self._phone_size):
                    frame = crop_to_phone_aspect(frame, self._phone_size)
                h, w = frame.shape[:2]
                sample = cv2.cvtColor(cv2.resize(frame, (24, 24), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
                changed = last_source_sample is None or float(cv2.absdiff(sample, last_source_sample).mean()) >= 0.5
                self._record_capture_sample(capture_ms, changed)
                if changed:
                    last_source_sample = sample
                with self._lock:
                    self.latest_frame = frame
                    self.source = src
                    if changed:
                        self.screen_context = classify_screen_context(frame)
                if changed:
                    with self._lock:
                        need_jpeg = self._video_clients > 0 or self.latest_jpeg is None
                    if need_jpeg:
                        encode_start = time.perf_counter()
                        target_w = min(720, w)
                        target_h = max(1, int(target_w * h / max(1, w)))
                        vis = cv2.resize(frame, (target_w, target_h), interpolation=cv2.INTER_AREA) if target_w != w else frame
                        ok, buf = cv2.imencode(".jpg", vis, [int(cv2.IMWRITE_JPEG_QUALITY), 78])
                        encode_ms = (time.perf_counter() - encode_start) * 1000
                        if ok:
                            with self._lock:
                                self.frame_id += 1
                                self.latest_jpeg = buf.tobytes()
                                self.frame_captured_at = time.monotonic()
                            self._publish_metrics(capture_ms, encode_ms, int(buf.size))

            remaining = interval - (time.perf_counter() - loop_start)
            self._stop.wait(max(0.001, remaining))
        if dx_camera is not None:
            try:
                dx_camera.stop()
                dx_camera.release()
            except Exception:
                pass
        self._capture_camera = None
        sct.close()
