"""Run the four-member integration scaffold: python main.py."""

from queue import Empty
from threading import Thread

from config import ControllerConfig
from controller.action_executor import MockActionExecutor
from controller.command_queue import CommandQueue
from controller.controller_service import ControllerService
from core.events import EventBus
from core.game_state import GameStateStore
from ui.dashboard import display_result
from vision.vision_service import publish_mock_state
from voice.voice_service import publish_mock_commands


def main() -> None:
    config = ControllerConfig()
    states, events = GameStateStore(), EventBus()
    commands = CommandQueue(config.queue_capacity)
    publish_mock_state(states)
    controller = ControllerService(commands, states, events, MockActionExecutor(states), config)
    worker = Thread(target=controller.run, name="controller")
    worker.start()
    try:
        publish_mock_commands(commands)
        for _ in range(2):
            try:
                display_result(events.results.get(timeout=2))
            except Empty:
                raise RuntimeError("Mock controller did not produce results")
    finally:
        controller.stop()
        worker.join(timeout=2)
        if worker.is_alive():
            raise RuntimeError("Controller failed to shut down")


if __name__ == "__main__":
    main()
