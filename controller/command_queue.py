"""Bounded FIFO with atomic pause, clear, and duplicate suppression."""

from queue import Empty, Full, Queue
from threading import RLock

from core.schemas import Command


class CommandQueue:
    def __init__(self, capacity: int = 64) -> None:
        self._queue: Queue[Command] = Queue(maxsize=capacity)
        self.lock = RLock()
        self.paused = False
        self._seen: set[Command] = set()

    def submit(self, command: Command) -> bool:
        # Voice must reuse the original timestamp when republishing a partial.
        with self.lock:
            self._seen = {c for c in self._seen if c.timestamp >= command.timestamp - 10}
            if self.paused or command in self._seen:
                return False
            try:
                self._queue.put_nowait(command)
            except Full:
                return False
            self._seen.add(command)
            return True

    def get(self, timeout: float = 0.05) -> Command:
        return self._queue.get(timeout=timeout)

    def pause(self) -> list[Command]:
        with self.lock:
            self.paused = True
            cleared = []
            while True:
                try:
                    cleared.append(self._queue.get_nowait())
                except Empty:
                    return cleared

    def resume(self) -> None:
        with self.lock:
            self.paused = False
