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
        return self.submit_batch([command])

    def submit_batch(self, commands: list[Command]) -> bool:
        with self.lock:
            if not commands or self.paused:
                return False
            cutoff = max(c.timestamp for c in commands) - 10
            self._seen = {c for c in self._seen if c.timestamp >= cutoff}
            ids = {c.id for c in commands}
            if len(ids) != len(commands) or ids.intersection(c.id for c in self._seen):
                return False
            if len(commands) + self._queue.qsize() > self._queue.maxsize:
                return False
            for command in commands:
                self._queue.put_nowait(command)
            self._seen.update(commands)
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
