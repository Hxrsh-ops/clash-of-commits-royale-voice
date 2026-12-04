"""Convert configured normalized arena positions to adapter coordinates."""

import json
from pathlib import Path

from config import DATA_DIR


class CoordinateMapper:
    def __init__(self, path: Path = DATA_DIR / "arena_map.json") -> None:
        self.locations = json.loads(path.read_text(encoding="utf-8"))

    def resolve(self, location: str) -> tuple[float, float]:
        x, y = self.locations[location]
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError("Arena coordinates must be normalized to [0, 1]")
        return float(x), float(y)

    @staticmethod
    def to_pixels(point: tuple[float, float], rect: tuple[int, int, int, int]) -> tuple[int, int]:
        x, y, width, height = rect
        if width <= 0 or height <= 0:
            raise ValueError("Arena dimensions must be positive")
        return x + round(point[0] * (width - 1)), y + round(point[1] * (height - 1))
