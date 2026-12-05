"""
Vision-grounded UI map for instant menu control.

Hardcoded tap coordinates break the moment a popup, event banner or game-mode screen shifts the layout.
Instead, whenever the phone sits on a non-battle screen, Gemini reads the frame once in the background
and returns every tappable element with its label and position. Voice commands then resolve against
that cache in microseconds ("click cancel" -> the real Cancel button), and the cache is thrown away
the moment the screen changes.
"""

from __future__ import annotations

import difflib
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np


@dataclass
class UiElement:
    label: str
    nx: float
    ny: float
    aliases: list[str] = field(default_factory=list)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", str(text).lower())).strip()


def frame_signature(frame: np.ndarray) -> np.ndarray:
    """Tiny grayscale thumbnail used to tell whether the screen changed."""
    import cv2

    small = cv2.resize(frame, (18, 32), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY) if small.ndim == 3 else small
    return gray.astype(np.float32)


class UiNavigator:
    MIN_INTERVAL_S = 2.5
    SAME_SCREEN_DIFF = 14.0

    def __init__(
        self,
        map_frame: Callable[[np.ndarray], list[dict[str, Any]]],
        get_frame: Callable[[], np.ndarray | None],
    ) -> None:
        self._map_frame = map_frame
        self._get_frame = get_frame
        self._elements: list[UiElement] = []
        self._map_sig: np.ndarray | None = None
        self._last_started = 0.0
        self._busy = False
        self._lock = threading.Lock()
        self.last_error: str | None = None
        self.last_map_ms: float = 0.0

    # --- state -------------------------------------------------------------
    @property
    def ready(self) -> bool:
        return bool(self._elements)

    def _is_same_screen(self, frame: np.ndarray | None) -> bool:
        if frame is None or self._map_sig is None:
            return False
        try:
            diff = float(np.mean(np.abs(frame_signature(frame) - self._map_sig)))
        except Exception:
            return False
        return diff < self.SAME_SCREEN_DIFF

    def snapshot(self) -> dict[str, Any]:
        return {
            "ready": self.ready,
            "busy": self._busy,
            "elements": [e.label for e in self._elements],
            "map_ms": self.last_map_ms,
            "error": self.last_error,
        }

    # --- background prewarm ------------------------------------------------
    def tick(self, in_battle: bool) -> None:
        """Called every few hundred ms from the main loop. Cheap unless a re-map is needed."""
        if in_battle or self._busy:
            return
        now = time.monotonic()
        if now - self._last_started < self.MIN_INTERVAL_S:
            return
        frame = self._get_frame()
        if frame is None or self._is_same_screen(frame):
            return
        self._busy = True
        self._last_started = now
        threading.Thread(target=self._analyze, args=(frame.copy(),), daemon=True).start()

    def _analyze(self, frame: np.ndarray) -> None:
        t0 = time.perf_counter()
        try:
            raw = self._map_frame(frame)
            elements: list[UiElement] = []
            for item in raw or []:
                try:
                    nx, ny = float(item["nx"]), float(item["ny"])
                except Exception:
                    continue
                if not (0.0 <= nx <= 1.0 and 0.0 <= ny <= 1.0):
                    continue
                elements.append(
                    UiElement(
                        label=str(item.get("label", "")).strip(),
                        nx=nx,
                        ny=ny,
                        aliases=[str(a) for a in (item.get("aliases") or [])],
                    )
                )
            with self._lock:
                self._elements = elements
                self._map_sig = frame_signature(frame)
            self.last_error = None
        except Exception as exc:  # network / quota / parse errors must never kill the loop
            self.last_error = str(exc)[:160]
        finally:
            self.last_map_ms = round((time.perf_counter() - t0) * 1000, 1)
            self._busy = False

    # --- lookup ------------------------------------------------------------
    def find(self, query: str) -> UiElement | None:
        """Best element for `query`, only if the screen still matches the cached map."""
        if not self._elements or not self._is_same_screen(self._get_frame()):
            return None
        q = _norm(query)
        if not q:
            return None
        q_tokens = set(q.split())
        best: tuple[float, UiElement | None] = (0.0, None)
        with self._lock:
            elements = list(self._elements)
        for el in elements:
            for name in [el.label, *el.aliases]:
                n = _norm(name)
                if not n:
                    continue
                score = difflib.SequenceMatcher(None, q, n).ratio()
                n_tokens = set(n.split())
                if q_tokens and q_tokens <= n_tokens:
                    score = max(score, 0.9)
                if n == q:
                    score = 1.0
                if score > best[0]:
                    best = (score, el)
        return best[1] if best[0] >= 0.62 else None
