"""Controller-to-UI event queue. UI drains this on its own thread."""

from queue import Queue

from core.schemas import ActionResult


class EventBus:
    def __init__(self) -> None:
        self.results: Queue[ActionResult] = Queue()

    def publish(self, result: ActionResult) -> None:
        self.results.put(result)
