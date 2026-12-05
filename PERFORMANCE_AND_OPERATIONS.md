# LEXI performance and operations

## What changed

- Replaced the 40 FPS polling loop and per-sample JPEG work with a configurable sampler (`LEXI_CAPTURE_MAX_FPS`, default ceiling 144, hard limit 240). Scrcpy requests up to 144 FPS (`LEXI_SCRCPY_MAX_FPS`) and a 1920-pixel maximum dimension. Actual rates are measured; the request is not reported as achieved performance.
- Added optional Windows DXGI Desktop Duplication capture (`dxcam`) with automatic MSS fallback. DXGI reduced host capture time on this machine; `LEXI_CAPTURE_BACKEND=mss` selects the fallback for comparison. DXcam documents DXGI capture and region sampling in its [official README](https://github.com/ra1nty/DXcam/blob/main/README.md).
- Cached scrcpy window discovery for 500 ms, only JPEG-encodes visibly changed frames, keeps the newest frame, and resizes once to at most 720 pixels wide.
- Added `/ws/video`, which sends one JPEG at a time and waits for the browser to decode and paint it before advancing. A slow browser receives the latest frame instead of accumulating a stale backlog. The existing `/api/vision/stream.mjpg` endpoint remains for compatibility.
- Added `/api/diagnostics/stream`. It reports host capture sampling rate, a pixel-change estimate of source updates, changed-frame encode rate and time, JPEG size, browser frame acknowledgements, browser decode/render time, and the configured ceiling. The browser video uses `createImageBitmap` and a desynchronized canvas where supported.
- Reworked the interface around the live mirror, voice controls, current hand/elixir, measured stream metrics, quick commands, and an action feed. Account scan, calibration, mic selection, wake-word control, simulation mode, and local match review remain available.
- Fixed calibrated ADB fallback taps to map scrcpy-window pixels into native phone coordinates. If a deploy, menu action, or ability cannot reach the phone, LEXI now reports an input error instead of logging it as an executed action. Old calibration files are still readable; recalibrating records the scrcpy client bounds for exact mapping.
- Removed automatic Ollama startup from both backend and launcher. Speech, parsing, vision, and phone control remain local. Match review can use an already-running Ollama instance and falls back to local telemetry when unavailable.
- Audited voice handling: the Vosk model is present and the engine streams 100 ms microphone blocks into incremental partial/final parsing. Corrected the stale “Whisper fallback” claim; if Vosk is missing, voice control now reports unavailable rather than implying a fallback that was not implemented. The engine remains disarmed until the user arms it.

## Measurements and limits

The stream panel separates capture sampling, changed-frame encoding, browser delivery acknowledgements, and browser decode/paint time. `source_fps` is a low-resolution pixel-change estimate, not a device encoder counter. Capture FPS is how quickly this host samples the scrcpy window. This checkout does not currently expose scrcpy's internal device encoder FPS, so don't present the pixel-change estimate as a measured Android encoder rate.

The binary video socket applies one-frame backpressure. Therefore the displayed delivered/rendered rate is the rate the connected browser can decode and paint, not an independent raw USB packet rate. `transport_ms` estimates local socket/ack overhead after subtracting measured decode and paint time; it is not an isolated USB transport measurement. Scrcpy does not currently expose a separate USB packet timing counter through this integration. Input latency is still measured in the command event; it does not include a verified on-screen game response. The display capture and browser may run below 144 FPS due to phone refresh rate, USB, Windows compositor, scrcpy, or browser decode performance.

The connected phone reports 144 Hz as a supported peak mode, but Android mode 5 (60 Hz) was active during the check. With scrcpy running, DXGI host sampling measured 60–62 FPS; observed capture time ranged from 0.56 to 10.18 ms. The initial ADB screenshot fallback measured about 0.5 FPS and one capture took 1.93 seconds; this was the primary source of the lag. On a quiet screen, the pixel-change estimate dropped to 0 FPS, correctly indicating that sampling faster than the display does not create new source frames. One observed browser frame decoded in 4.4 ms and painted in 0.4 ms; this was a spot measurement, not a sustained animation benchmark.

The Android SDK copy of `adb.exe` found and authorised device `10BE3U0G9Q000CP`, despite `adb` not being on PATH. Scrcpy 5.0.1 and the Clash Royale package are installed. The `open decks` command reached the phone and a direct ADB screenshot confirmed the Collection screen appeared. Its dispatch latency was 20.12 ms with ASR set to zero; this is command-to-input dispatch, not speech-to-game response time. Scrcpy uses its platform decoder/renderer defaults; actual hardware acceleration depends on the installed scrcpy build, GPU drivers, and browser. LEXI uses a browser-native JPEG decoder and GPU-composited canvas where supported.

No repository `.env` file or Clash Royale API credential was present. No official Clash Royale API is required for the implemented screen capture and ADB touch path. `.env.example` only contains optional local Ollama/backend settings.

## Run

### Windows launcher

```powershell
cd 'E:\ANTIGRAVITY\VIT HACKATHON'
.\launch_lexi_app.ps1
```

The launcher starts FastAPI on port 8000 and Vite on port 3000, then attempts phone mirroring and calibration. Confirm the Android USB-debugging prompt on the phone. If the device doesn't appear, install Android platform-tools, add `adb.exe` to PATH or `ANDROID_SDK_ROOT`, reconnect USB, and check `adb devices -l`.

### Manual run

```powershell
cd 'E:\ANTIGRAVITY\VIT HACKATHON'
.\.venv\Scripts\uvicorn.exe backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```powershell
cd 'E:\ANTIGRAVITY\VIT HACKATHON\frontend'
npm run dev -- --host 127.0.0.1 --port 3000 --strictPort
```

Open `http://127.0.0.1:3000`. Optional: set `LEXI_CAPTURE_MAX_FPS` and `LEXI_SCRCPY_MAX_FPS` before starting the backend. Both default to 144, capped at 240 by LEXI; device and host refresh rates set the actual stable rate.

## Verify and benchmark

Run the test suite:

```powershell
cd 'E:\ANTIGRAVITY\VIT HACKATHON'
.\.venv\Scripts\pytest.exe -q
cd frontend
npm run build
```

For a real-device check, connect and authorize the phone, open the mirror, wait for a few seconds of active animation, and read `/api/diagnostics/stream`. Compare `capture_fps`, `source_fps`, `encode_fps`, `transport_fps`, `decode_ms`, and `render_ms` separately. Repeat on the target display and USB port before claiming a sustained rate. Confirm touch input with a low-risk menu action first, then verify that an action is reflected on the phone before using a battle command.
