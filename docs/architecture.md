# Four-member integration contracts

This scaffold coexists with the legacy `backend/` and `frontend/` application.
It does not bridge the legacy Pydantic models or title-case card identifiers.
Use `core/schemas.py` dataclasses and lowercase snake_case identifiers throughout
the new modules. Changes to these contracts must be coordinated with all members.

## Data flow

Voice worker -> CommandQueue -> ControllerService -> ActionExecutor

Vision worker -> GameStateStore -> ControllerService

ControllerService -> EventBus.results -> main UI thread

Member 1 submits Command(card, location, timestamp, confidence). Timestamp is
`time.monotonic()` at recognition; preserve the same Command across repeated
partial results. Submit only completed command clauses. Queue submission returns
False when paused, full, or given an identical recently submitted command. This
does not deduplicate independently timestamped ASR revisions; Member 1 must
deduplicate those before submission. Repeat intentional commands get new timestamps.

Member 2 publishes GameState(hand, elixir, match_active, timestamp), where hand
contains Card(name, slot, cost), slots are 0..3, and timestamp is the capture time
from the same monotonic clock on this machine. Publish only reliable observations;
do not refresh timestamps on cached frames. GameStateStore copies snapshots under
a condition lock and discards out-of-order/equal timestamps. Never mutate a state
while handing it to update(). Separate processes need an explicit IPC bridge.

Member 3 owns serial validation, location resolution, dispatch, and observation
verification. Unknown cards/locations, inactive matches, insufficient elixir,
stale commands, and stale states produce failure results. Defaults are configurable
in config.py. Locations in data/arena_map.json are normalized arena-relative x/y
coordinates with origin at top left. Real adapters must separately calibrate
hand-slot and arena rectangles in their target coordinate space.

ActionExecutor.dispatch raises on dispatch failure. It must return promptly and
must not report game acceptance itself. A newer observation showing a different
card in the selected slot provides a minimal verification signal. This heuristic
needs tuning with real vision confidence and frame stability; it cannot prove
acceptance on its own. Elixir drop alone is deliberately insufficient evidence.
Unverified dispatches and adapter exceptions pause and clear pending commands;
there are no automatic retries. Inspect fresh state before calling queue.resume().

Member 4 drains EventBus.results using a PySide6 timer or signal bridge on the UI
thread. ActionResult.success means observation verification succeeded. latency_ms
measures recognition timestamp through result publication, including verification;
it is not end-of-speech latency or input-dispatch latency. Stage-level measurements
and hardware benchmarks remain TODOs in core/metrics.py and the adapters.

## Lifecycle and emergency pause

Launch worker services from main.py; keep Qt on the main thread. Controller.run()
owns FIFO consumption. Controller.pause() blocks new submissions and dispatch,
clears waiting commands and publishes cancellation results. It cannot undo an
already dispatched input. Dispatch shares a lock with pause, so adapters must not
block indefinitely. Controller.stop() requests shutdown and clears queued work;
join every worker on exit. The demo currently uses mock producers and one controller
thread; the other three team modules are intentionally placeholders.

No physical mouse, microphone, network request, or device action occurs in the demo.
