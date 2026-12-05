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
from core.schemas import Command
from time import monotonic


def main() -> None:
    config = ControllerConfig()
    states, events = GameStateStore(), EventBus()
    commands = CommandQueue(config.queue_capacity)
    publish_mock_state(states)
    controller = ControllerService(commands, states, events, MockActionExecutor(states), config)
    worker = Thread(target=controller.run, name="controller")
    worker.start()
    try:
        commands.submit_batch([Command('valkyrie', 'middle', monotonic()),
                               Command('fireball', 'right_bridge', monotonic())])
        for _ in range(3):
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
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dashboard", action="store_true")
    if parser.parse_args().dashboard:
        import uvicorn
        uvicorn.run("api_server:app", host="127.0.0.1", port=8000, workers=1)
    else:
        main()
