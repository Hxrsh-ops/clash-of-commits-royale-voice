# Setup and team ownership

Use Python 3.11+ from the repository root. The standalone mock demo needs no
third-party packages:

```powershell
python main.py
```

Expected output: two OK results, Valkyrie to middle and Fireball to right_bridge.
The mock begins with ten elixir and spends four on each action.

For tests:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-scaffold.txt
.\.venv\Scripts\python.exe -m pytest tests/test_controller.py tests/test_integration.py -q
```

On Linux/macOS use .venv/bin/python. The existing requirements.txt and
requirements-teammate.txt belong to the legacy application. They are deliberately
preserved; installing them is unnecessary for the new scaffold. Running all tests
also collects legacy smoke tests, which require that application's dependencies.

| Member | Ownership | Next task |
| --- | --- | --- |
| 1 | voice/ | Replace mock producer with Vosk and sounddevice; stable command deduplication |
| 2 | vision/ | Publish timestamped latest-only game observations using MSS/OpenCV |
| 3 | controller/, core/, config.py, main.py | Implement and calibrate a permitted input adapter; strengthen real observation verification |
| 4 | ui/ | Implement PySide6 dashboard, overlay, calibration, start/stop/pause controls |

Member 3 implementation order:

1. Review schemas with Members 1, 2, and 4 before changing interfaces.
2. Run the mock demo and controller tests on a machine with Python.
3. Agree on arena/hand-slot calibration with Member 2.
4. Implement a real adapter behind ActionExecutor without changing the controller.
5. Wire actual workers into main.py with explicit stop events and thread joins.
6. Measure decision, dispatch, and observation latency separately with monotonic time.

Do not commit model weights, virtual environments, logs, or caches. Models and
assets have placeholder directories. Download models before offline use.

Verification completed on December 4, 2026: the mock demo printed two successful
results and exited normally; all 11 controller/integration test cases passed.
The project .venv contains pytest. This verifies the standalone scaffold only;
the legacy application and real microphone, vision, UI, and device adapters were
not exercised.
