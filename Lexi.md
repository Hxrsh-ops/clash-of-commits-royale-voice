# Lexi | Voice-to-Action Clash Royale Controller

PS-AI-01 · Four-person hackathon team · Project brief and Codex context

## Product decision

The player runs Clash Royale on a physical Android phone connected over USB. Lexi runs on a laptop. The player can watch the phone or its mirrored window and speak into the laptop microphone. The laptop handles recognition, vision, validation, input and feedback. No custom Android APK or phone overlay is planned for the MVP.

Speech and vision work locally after setup. The game still needs its normal network connection. The player chooses every move. Lexi translates that intent into input.

Member 4 already has a dashboard prototype. Preserve it and inspect its interfaces before changing anything. The architecture below is the integration plan. Implementation and performance remain to be verified.

## What the player sees

1. Connect the Android phone, authorize USB debugging on the trusted laptop and start scrcpy.
2. Start Lexi, open the local dashboard at http://127.0.0.1:8000 and select the microphone, device and eight-card deck.
3. Calibrate the mirrored play area. Check that the preview identifies the hand and elixir correctly.
4. Enable listening. The target experience includes a spoken start-match command from a recognized lobby and hands-free play after setup. Implement lobby navigation separately and report clearly if the demo still requires manual match entry.
5. Say “Valk middle, then Fireball right bridge.”
6. Watch the compact laptop overlay show the transcript, status and measured reaction time. The browser dashboard retains the detailed history.
7. Say “pause” or use the emergency stop. Pending actions are discarded.

Before live testing, check organizer and game permissions. Automated input may carry account risk. Use recorded frames and a simulated executor during development.

## Architecture

~~~mermaid
flowchart TD
    Phone[Android phone] --> Mirror[scrcpy over USB]
    Mirror --> Vision[MSS and OpenCV]
    Mic[Laptop microphone] --> Voice[SoundDevice and Vosk]
    Voice --> Queue[Ordered commands]
    Vision --> State[Latest game state]
    Queue --> Controller[Controller]
    State --> Controller
    Controller --> Adapter[Mock or ADB adapter]
    Adapter --> Phone
    Voice --> Events[Local event stream]
    Vision --> Events
    Controller --> Events
    Events --> API[FastAPI and Uvicorn]
    API --> Web[Browser dashboard]
    API --> Overlay[Desktop overlay]
    Web --> Controls[Pause and resume]
    Controls --> Controller
~~~

Use Python 3.12. Run one backend process with dedicated voice, vision and controller workers. Start and stop workers through the application lifecycle. Use one Uvicorn worker to avoid duplicate device ownership. Keep blocking work outside the API event loop.

FastAPI serves the dashboard and control endpoints. WebSockets push live updates. The controller can dispatch even if the browser disconnects. A slow viewer must never stall gameplay.

## Team ownership

| Member | Owns | First independent test |
|---|---|---|
| 1 | Voice input and parsing | Recorded speech produces two ordered commands |
| 2 | Screen capture and game state | A recorded match produces timestamped hand and elixir updates |
| 3 | Controller, device adapter and integration | Mock commands and states produce the expected simulated actions |
| 4 | Existing dashboard, API and overlay | Replay sample events and verify pause, reconnect and latency display |

### Member 1 — Voice

Use SoundDevice to feed microphone samples into Vosk. Load the offline model once. Normalize aliases such as hog, valk and mid. Split compound instructions while preserving order. Use RapidFuzz conservatively and reject ambiguous matches. Publish partial transcripts for display. Commit each recognized instruction once. Give pause and cancel priority over queued plays. Test accents, background game audio, silence and repeated words.

### Member 2 — Vision

Mirror with scrcpy. Capture only the visible game content using MSS. Exclude borders, black bars and desktop overlays. Keep the mirror visible and invalidate calibration if it moves or resizes. Start with a fixed deck and OpenCV template matching across four cropped slots. Collect normal and dimmed card examples. Estimate elixir using bar colour and optionally cross-check the digit. Detect lobby, active match, results and unknown screens. Publish unknown values explicitly. Never silently reuse an old confident reading.

### Member 3 — Controller

Own shared schemas, worker startup, calibration mapping and the mock and Android input adapters. Consume ordered commands and read a fresh immutable state before each action. Validate screen, confidence, slot, cost and legal target for the card type. Map named zones or tile references to normalized arena positions, then to physical phone coordinates using the calibrated viewport. Account for orientation and scaling. Laptop pixels cannot be sent directly as phone coordinates.

Select the current slot and target through the adapter. Distinguish input dispatched from deployment confirmed. Wait for fresh visual evidence before the next action. If evidence is inconclusive, report unconfirmed and avoid blind retries. Reject insufficient elixir by default. Expire old commands and clear pending work on pause, disconnect or match end.

### Member 4 — Dashboard and overlay

Keep HTML, CSS, JavaScript, FastAPI, Uvicorn and WebSockets. Psutil is optional for resource statistics. Reuse the voice and vision workers. Remove duplicate device capture from the dashboard after integration. Show connection, listening state, transcript, hand, elixir, queue, outcome, reason and timing.

A browser dashboard alone leaves the overlay requirement open. Proposed solution is a small always-on-top PySide6 window subscribing to the same events. Place it over a noncritical margin of the mirror and verify it never contaminates vision crops. Show the last command, result and latency. Keep detailed controls in the browser.

## Shared contracts

Use snake_case card and location IDs, slots 1–4 from left to right, and monotonic timestamps in seconds within the backend. Unknown elixir is null. Keep the latest frame state under a lock. Use a bounded FIFO queue for commands and separate event delivery for each viewer.

Example messages follow. Agree on names before parallel implementation.

~~~json
{"type":"command","id":"a1","batch":"b1","order":1,"card":"valkyrie","location":"middle","speech_end_s":100.0}
{"type":"command","id":"a2","batch":"b1","order":2,"card":"fireball","location":"right_bridge","speech_end_s":100.0}
{"type":"state","frame":42,"captured_s":100.1,"screen":"match","elixir":9,"hand":[{"slot":1,"card":"knight","cost":3},{"slot":2,"card":"valkyrie","cost":4},{"slot":3,"card":"fireball","cost":4},{"slot":4,"card":"skeletons","cost":1}]}
{"type":"result","id":"a1","status":"dispatched","latency_ms":280,"reason":null}
~~~

The numbers are illustrative. With nine elixir, Valkyrie costs four. Recheck the new hand and remaining elixir before Fireball. With only six starting elixir, the second command should be rejected if the refreshed reading is below four.

Proposed local API, adaptable to the existing dashboard:

| Interface | Purpose |
|---|---|
| GET / | Serve dashboard |
| GET /api/state | Initial or reconnect snapshot |
| POST /api/start | Arm listening after readiness checks |
| POST /api/pause | Disarm and clear pending commands |
| POST /api/resume | Resume after checking device and state |
| POST /api/stop | Stop workers and release devices |
| WS /ws | Transcript, state, status, result and metrics events |

Bind to loopback. Serve assets locally. Avoid recording microphone audio or full screen frames by default.

## Suggested repository layout

~~~text
Lexi/
  main.py                 application entry point
  config.py               device, timing and confidence settings
  core/                   schemas, shared state, events, metrics
  voice/                  microphone, recognizer, parser, service
  vision/                 capture, card, elixir and screen detectors
  controller/             validation, queue, mapping, mock and ADB adapters
  api/                    FastAPI routes, lifecycle and WebSockets
  dashboard/              existing HTML, CSS and JavaScript
  overlay/                desktop overlay client
  data/                   deck, costs, aliases, locations and calibration
  assets/card_templates/  labelled card crops
  models/                 local model files
  scripts/                setup, calibration and replay utilities
  tests/                  unit tests, integration tests and fixtures
  docs/                   setup, contracts and demo instructions
  requirements.txt
  README.md
  .gitignore
~~~

Adapt paths to existing work. Keep machine-specific calibration, virtual environments, large models and logs out of Git. Document model downloads and external Android Platform Tools and scrcpy installation. Verify dependency compatibility on the demo laptop.

## Integration order and acceptance

1. Inspect Member 4's prototype. Freeze shared schemas and provide replay fixtures. Use GitHub feature branches for voice, vision, controller and UI.
2. Connect a typed command, mock state, simulated executor and dashboard. Verify rejected and successful outcomes.
3. Replace typed input with Vosk. Replace mock state with live vision. Keep simulated execution until slot and coordinate previews are accurate.
4. Test the permitted device adapter with one command. Then test two commands, changed slots, insufficient elixir and an ambiguous phrase.
5. Verify the overlay, voice pause, stale frames, USB disconnect, browser reconnect and clean shutdown. Test hands-free match entry separately.
6. Record a reproducible demo and publish measured results, supported deck, locations, device, limitations and setup commands.

Use pytest throughout. Track command accuracy, slot accuracy, elixir accuracy, unintended actions and successful placements. Measure speech end to input dispatch with a common clock. Include recognition endpoint delay. Record visual confirmation separately. For compound commands report first-action latency and total completion time. Show median and p95 over repeated trials.

Initial goals are 50–100 ms between state updates and under 400 ms from speech end to first dispatch. These are targets. Label mock timings and never present them as live results.

## Instructions for Codex

Read the repository and this brief before editing. Preserve the existing dashboard and teammates' changes. Work on the assigned module and its tests. Reuse shared contracts and document any interface changes. Keep mock mode runnable without a phone. Do not replace the dashboard with a new framework or introduce cloud inference. Report changed files, commands run, test results and anything still unverified on physical hardware.
