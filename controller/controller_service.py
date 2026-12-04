"""Serial controller worker; each action waits for a newer vision observation."""

from queue import Empty
from threading import Event
from time import monotonic

from config import ControllerConfig
from controller.action_executor import ActionExecutor
from controller.command_queue import CommandQueue
from controller.coordinate_mapper import CoordinateMapper
from controller.decision_engine import decide
from core.events import EventBus
from core.game_state import GameStateStore
from core.metrics import elapsed_ms
from core.schemas import ActionResult, Command


class ControllerService:
    def __init__(self, commands: CommandQueue, states: GameStateStore,
                 events: EventBus, executor: ActionExecutor,
                 config: ControllerConfig = ControllerConfig()) -> None:
        self.commands, self.states, self.events = commands, states, events
        self.executor, self.config = executor, config
        self.mapper = CoordinateMapper()
        self.stop_event = Event()

    def _publish(self, command: Command, status: str, message: str) -> ActionResult:
        result = ActionResult(command, status, message, elapsed_ms(command.timestamp))
        self.events.publish(result)
        return result

    def process(self, command: Command) -> ActionResult:
        dispatch_attempted = False
        try:
            # Shared lock ensures pause cannot finish while a dispatch is starting.
            with self.commands.lock:
                if self.commands.paused or self.stop_event.is_set():
                    raise ValueError("Controller is paused or stopped")
                before = self.states.latest()
                card, position = decide(command, before, self.mapper, self.config)
                dispatched_at = monotonic()
                dispatch_attempted = True
                self.executor.dispatch(card, position)
                self._publish(command, 'dispatched', 'Input dispatched')
            deadline = monotonic() + self.config.verification_timeout_s
            cursor = dispatched_at
            while monotonic() < deadline:
                if self.commands.paused or self.stop_event.is_set():
                    return self._publish(command, "unconfirmed", "Action dispatched; verification interrupted")
                after = self.states.wait_after(cursor, min(0.05, max(0, deadline - monotonic())))
                if after is None:
                    continue
                cursor = after.timestamp
                if after.match_active and any(c.slot == card.slot and c.name != card.name for c in after.hand):
                    return self._publish(command, "confirmed", "Action verified by a newer hand observation")
            # No retry: an unobserved action may already have been accepted.
            self.pause()
            return self._publish(command, "unconfirmed", "Dispatch unverified; paused pending state reconciliation")
        except Exception as exc:
            if dispatch_attempted:
                self.pause()
            return self._publish(command, "unconfirmed" if dispatch_attempted else "rejected", str(exc))

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                command = self.commands.get()
            except Empty:
                continue
            self.process(command)

    def pause(self) -> None:
        for command in self.commands.pause():
            self._publish(command, "rejected", "Cancelled by emergency pause")

    def stop(self) -> None:
        self.stop_event.set()
        self.pause()
