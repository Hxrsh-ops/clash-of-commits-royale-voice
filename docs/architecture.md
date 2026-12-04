# Controller and dashboard contracts

The API runs one controller worker under the FastAPI lifecycle. Typed commands enter a bounded FIFO. Each command has a stable id, snake_case card and location, and a monotonic timestamp. Reuse its id when resubmitting a recognized instruction.

Each action reads the latest timestamped hand and elixir. Hand slots are numbered 1 through 4 from left to right. Unknown elixir is None in Python and null in JSON. Pause clears queued commands. The mock observation loop refreshes the simulated state while the dashboard is idle.

A dispatched event means the adapter returned. A confirmed event requires a newer observation with a changed card in that slot. Validation failures are rejected. If dispatch may have occurred but verification fails, the controller reports unconfirmed and pauses. Events share the command id. Mock latency starts at typed command creation and includes verification on terminal events.

POST /api/command/text and /api/command/stream-demo accept a JSON text field. GET /api/state and WS /ws/events expose the state and up to 100 recent events. Every viewer gets its own snapshots; a slow viewer cannot consume another viewer's events. POST /api/pause and /api/resume control mock execution.

AdbExecutor takes a PhoneCalibration bound to a device serial, Android display dimensions and orientation. Record four slot centers and arena bounds as fractions of the visible phone content. PhoneCalibration.from_mirror converts a calibrated content rectangle and screen point into fractions. The adapter verifies geometry before tapping and maps normalized coordinates to oriented Android pixels. Recalibrate after geometry changes. The dashboard runs only MockActionExecutor until reliable live observations and permitted hardware testing are available.
