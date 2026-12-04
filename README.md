# LEXI — Clash Royale Voice Controller

LEXI is a local-first voice and screen controller for Clash Royale. It combines a streaming voice recognizer, incremental command parsing, local vision heuristics, an elixir queue, and Android input over scrcpy/ADB. The UI has a live mirror, operator controls, account scan, calibration preview, and a local match review.

## Start

On Windows, run:

```powershell
.\launch_lexi_app.ps1
```

The launcher opens the local control desk at `http://localhost:3000` and starts the backend at port 8000. Connect the phone over USB, enable USB debugging, and accept its authorization prompt. The mirror requests up to 144 FPS, while the stable rate depends on the Android device, USB link, scrcpy build, Windows display path, and browser. LEXI reports measured rates in the live desk.

Run the backend and frontend separately with the commands in [PERFORMANCE_AND_OPERATIONS.md](PERFORMANCE_AND_OPERATIONS.md). That guide describes the measured stream counters, tests, device limitations, and benchmark steps.

## Core components

- Local Vosk voice recognition and a streaming incremental command parser.
- OpenCV screen context, elixir, hand-template, and threat heuristics.
- Latest-frame video delivery with browser decode/paint acknowledgements.
- scrcpy window taps with calibrated ADB input fallback.
- Optional post-match commentary through an already-running local Ollama service; no paid model is required.

The controller uses visual heuristics rather than a Clash Royale game-state API. Card and threat recognition can be uncertain, so verify the live state and action on the phone during demonstrations.
