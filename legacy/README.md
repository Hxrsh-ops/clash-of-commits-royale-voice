# LEXI — Clash Royale Voice Controller

LEXI is a local-first voice and screen controller for Clash Royale. It combines a streaming voice recognizer, incremental command parsing, local vision heuristics, an elixir queue, and Android input over scrcpy/ADB. The UI has a live mirror, operator controls, account scan, calibration preview, and a local match review.

The Battle workspace is organized for live play: system pipeline and detected objects on the left, the phone mirror, streaming voice/transcript and action queue, current game state/hand/insights, then measured performance, event log, and voice/queue controls. Other workflows remain accessible from the header.

## Start

On Windows, run:

```powershell
.\launch_lexi_app.ps1
```

The launcher opens the local control desk at `http://localhost:3000` and starts the backend at port 8000. Connect the phone over USB, enable USB debugging, and accept its authorization prompt. Scrcpy requests up to 144 FPS; the stable rate depends on the Android device, USB link, scrcpy build, Windows display path, and browser. LEXI reports measured capture, changed-frame delivery, decode, and render rates separately. The launcher reuses a responsive LEXI instance and does not kill unrelated processes that happen to use those ports.

Run the backend and frontend separately with the commands in [PERFORMANCE_AND_OPERATIONS.md](PERFORMANCE_AND_OPERATIONS.md). That guide describes the measured stream counters, tests, device limitations, and benchmark steps.

## Core components

- Local Vosk voice recognition and a streaming incremental command parser.
- OpenCV screen context, elixir, hand-template, and threat heuristics.
- Latest-frame video delivery with browser decode/paint acknowledgements.
- scrcpy window taps with calibrated ADB input fallback.
- Optional post-match commentary through an already-running local Ollama service; no paid model is required.

The controller uses visual heuristics rather than a Clash Royale game-state API. Card and threat recognition can be uncertain, so verify the live state and action on the phone during demonstrations.

## Voice behavior

Use **Vosk Local · streaming actions** for battle commands. Vosk provides partial words, so LEXI can act when a complete clause arrives (for example, as soon as it hears “left bridge”) while listening for the next clause. **Faster-Whisper** and **Gemini Cloud** transcribe after a pause and therefore cannot provide that mid-sentence timing. Gemini features may incur API usage: unknown natural-language requests and named game-mode changes can use Gemini when a key is configured. Automatic Gemini screen-map calls are disabled by default; set `LEXI_ENABLE_CLOUD_UI_MAP=1` only if you want that feature.

LEXI asks which side when a card is requested at an unspecified “bridge,” and ignores explicit negated deploy commands. Card names and aliases come from the local card catalog. If a command is not understood, check the selected microphone, input meter, and transcript before changing phrase rules.
