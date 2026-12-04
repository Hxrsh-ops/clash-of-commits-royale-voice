"""USB ADB adapter. Calibration points are fractions of the visible phone content."""
import re
import subprocess
from dataclasses import dataclass
from typing import Callable

from core.schemas import Card


@dataclass(frozen=True)
class PhoneCalibration:
    serial: str
    natural_size: tuple[int, int]
    orientation: int
    slots: tuple[tuple[float, float], ...]
    arena: tuple[float, float, float, float]  # left, top, right, bottom

    def __post_init__(self):
        if not self.serial or min(self.natural_size) < 2 or self.orientation not in range(4):
            raise ValueError("Invalid device calibration")
        l, t, r, b = self.arena
        if not (0 <= l < r <= 1 and 0 <= t < b <= 1 and len(self.slots) == 4):
            raise ValueError("Invalid calibrated arena or hand")
        if any(not (0 <= x <= 1 and 0 <= y <= 1) for x, y in self.slots):
            raise ValueError("Hand point outside phone content")

    @staticmethod
    def from_mirror(point, viewport):
        x, y, width, height = viewport
        if width < 2 or height < 2:
            raise ValueError("Invalid mirror content rectangle")
        u, v = (point[0] - x)/(width - 1), (point[1] - y)/(height - 1)
        if not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("Point outside mirror content")
        return u, v

    def pixels(self, point):
        w, h = self.natural_size
        if self.orientation % 2:
            w, h = h, w
        return round(point[0]*(w - 1)), round(point[1]*(h - 1))


class AdbExecutor:
    def __init__(self, calibration: PhoneCalibration, run: Callable = subprocess.run):
        self.calibration = calibration
        self.run = run

    def shell(self, *args):
        return self.run(["adb", "-s", self.calibration.serial, "shell", *args],
                        check=True, timeout=2, capture_output=True, text=True).stdout

    def dispatch(self, card: Card, position: tuple[float, float]) -> None:
        c = self.calibration
        u, v = position
        if card.slot not in range(1, 5) or not (0 <= u <= 1 and 0 <= v <= 1):
            raise ValueError("Invalid slot or arena point")
        sizes = re.findall(r"(?:Physical|Override) size:\s*(\d+)x(\d+)", self.shell("wm", "size"))
        rotation = re.search(r"SurfaceOrientation:\s*([0-3])", self.shell("dumpsys", "input"))
        if not sizes or tuple(map(int, sizes[-1])) != c.natural_size or not rotation or int(rotation[1]) != c.orientation:
            raise ValueError("Display geometry changed or unavailable; recalibrate")
        l, t, r, b = c.arena
        for point in (c.slots[card.slot - 1], (l + u*(r-l), t + v*(b-t))):
            x, y = c.pixels(point)
            self.shell("input", "tap", str(x), str(y))
