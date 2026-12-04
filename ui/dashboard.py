"""Console stand-in. TODO Member 4: drain events using a PySide6 timer/signals."""

from core.schemas import ActionResult


def display_result(result: ActionResult) -> None:
    status = "OK" if result.success else "REJECTED"
    print(f"{status}: {result.command.card} -> {result.command.location}: "
          f"{result.message} ({result.latency_ms:.1f} ms)")
