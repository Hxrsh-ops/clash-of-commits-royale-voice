"""Mock producer. TODO Member 1: Vosk worker publishing final structured commands."""

from time import monotonic

from controller.command_queue import CommandQueue
from core.schemas import Command


def publish_mock_commands(commands: CommandQueue) -> None:
    commands.submit(Command("valkyrie", "middle", monotonic(), 1.0))
    commands.submit(Command("fireball", "right_bridge", monotonic(), 1.0))
