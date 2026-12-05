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

No official Clash Royale API is required for the implemented screen capture and ADB touch path. Optional model keys are not required for known local commands; see the later voice audit for the currently configured optional Gemini feature and its limits.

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

## Follow-up audit: voice and operator screen (2026-12-05)

The screenshots showed a voice selector promoting Gemini hands-free voice as the best option. In this checkout that option records a browser-side clip, waits for a silence boundary, then submits a one-shot transcription request. It cannot act on “left bridge” before the user finishes the rest of a sentence. Vosk is the streaming option: it emits partial recognition results from the local microphone and feeds the incremental parser. The selector now recommends Vosk and labels Whisper/Gemini as pause-based options. The browser mic panel also lets the user choose its actual input device; previously it silently used the browser default while the local Vosk selector controlled a separate device list.

The Gemini audio capture gate used a 0.015 RMS minimum, which can reject ordinary headset speech. The VAD now uses a lower bounded adaptive threshold; the voice filters preserve more speech consonants, AudioContext is resumed explicitly, and the mic is never monitored through the speakers. The local Vosk gate is also less aggressive. Audio still depends on Windows/browser mic permissions, device routing, headset settings, and the quality of the installed Vosk model. Check the meter and transcript before changing command aliases. Faster-Whisper is intentionally described as pause-based because this implementation decodes buffered utterances rather than partial words.

The LEXI window had lost its live phone canvas even though the backend video socket and one-frame ACK protocol were present. The canvas is restored as the main work surface. It paints each received frame before acknowledging it; UI React state updates are limited to once per second to avoid turning every decoded frame into a full interface rerender. The stage displays browser-rendered FPS, while the telemetry separates host capture and browser render rates. These are measured local rates, not a promise that the device itself is producing 120/144 FPS.

A microphone callback previously called vision analysis synchronously for every transcript partial. It now consumes the most recent state produced by the regular vision tick, avoiding OCR/frame work on the microphone thread. The Home-screen mode-selector coordinate was also corrected to the button left of Battle; the old x=0.78 coordinate hit the opposite side of the screen. A request for a card “at the bridge” without a side now asks which bridge instead of silently choosing the right lane. Explicitly negated deployment clauses are ignored.

A `GEMINI_API_KEY` variable is present in the local environment, but its secret value is intentionally not included in this report; billing status cannot be inferred from the key. Gemini voice transcription and natural-language vision actions remain optional cloud features. Background screen-map requests are now disabled unless `LEXI_ENABLE_CLOUD_UI_MAP=1`; local voice and known command parsing do not require the key.

Remaining limits: Vosk partials can revise or omit words, so card recognition is not infallible; the game-state and hand/elixir recognition remain visual estimates; ADB reports command dispatch rather than confirmed in-game effect; named mode changes beyond opening the mode selector may still use the optional Gemini vision path. Validate the phone image and low-risk menu taps before relying on battle deployment. For actual real-device voice-to-action latency, measure audio capture → partial recognition → parse → ADB dispatch → observed screen response separately; the UI's command latency does not include a proven game response time.

## Operator layout and current runtime check (2026-12-05)

The Battle screen now follows the supplied LEXI Engine reference: a left pipeline and live object list, a large phone mirror, a voice/transcript and action queue column, a game-state/hand/insights column, and a bottom strip for measured performance, event history, and voice/queue controls. Navigation to Commands, Strategy, Voice, Analytics, Profiles, and Settings remains available in the header. The interface no longer promises a capture rate in its empty-state copy.

The browser microphone path uses the selected browser input, streams 16 kHz mono PCM locally to `/ws/mic-stream`, and uses the adaptive speech gate shared with the native microphone path. The gate floor is 0.0045 RMS instead of a fixed 0.010 floor, which previously discarded quieter ordinary speech. The streaming path attempts a first partial at 6,400 samples (~0.4 s of 16 kHz audio) and then at 340 ms intervals; actual first-action time also includes device/browser scheduling, ASR decode, parser completion, and ADB dispatch. Mic access itself and recognition accuracy still require a user-side speech check.

The Windows capture helper now avoids repeating a no-op `SetWindowPos` on every `PrintWindow` capture. During this session the stale backend stopped returning even health responses; restarting only the LEXI server and running its phone-link/calibration flow restored the scrcpy mirror. On the connected phone's static Home screen, one post-recovery sample measured about 19 FPS host capture, 8 FPS changed-frame delivery, ~3 ms browser decode, and <1 ms canvas paint. This was not an active-battle or sustained-FPS benchmark, and does not establish the device encoder rate. When scrcpy has no valid window, the ADB screenshot fallback can still be very slow; use the app's Connect Android control or relaunch the project launcher to create and calibrate scrcpy.

The Windows launcher now reuses a responding LEXI API/UI and refuses to kill arbitrary processes occupying ports 8000/3000. It starts Uvicorn without the development auto-reloader. If a stale service owns a port but does not answer as LEXI, the launcher reports its PID instead of force-closing that process. Start with `.\launch_lexi_app.ps1`; for manual backend startup use `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`.


## Live command and hand-scan correction (2026-12-05)

The attached battle image showed speech reaching the transcript (`witch right bridge`) while the action was rejected because LEXI reported a different configured starter hand. The live recognizer had been using a hand crop at 77% screen height and slot coordinates spread across the width. The visible cards sit lower and closer together. Vision and calibration now use the card row near 86–93.5% screen height, and the elixir strip near the bottom edge. A live match with weak template matches reports `Unknown` instead of claiming the configured starter cards are present.

ADB deployment taps now come from calibrated hand-slot centers mapped back to phone-relative coordinates. This corrects the horizontal positions and the prior 85.5%-height tap that could land above the card row. “Guard/hold/cover left or right tower” is parsed as a defense intent, not as the `Guards` card. If card art cannot be identified, the player can still issue `play slot two at left bridge` (also accepts first/second/third/fourth card wording) or tap one of the numbered slots in the hand panel. LEXI reports the identity as unknown rather than inventing a card. A known card-name command still requires a confident hand scan; the slot command is the recovery path for uncertain art.

The live transcript is labeled separately from the typed-command field. Browser capture retains the selected input device, disables browser echo cancellation that can gate Bluetooth headset speech, and routes the ScriptProcessor output through a muted gain node so mic audio is not monitored through the speakers. The input meter and transcript still need an actual spoken test on the target headset; no live ULT WEAR sample was available during this code verification. For a local diagnostic, arm voice and speak a short known phrase while checking the meter, transcript, and action event. Do not use a real match to test a command that could deploy a card.

Verification for these changes: `pytest -q` (37 passed) and `npm run build` succeeded. With scrcpy absent, the backend measured about 0.4 FPS through ADB screenshot fallback. I started only the scrcpy mirror (no game launch or phone taps); after it appeared, host capture sampling measured about 63 FPS at ~1.1 ms per capture. The low-resolution pixel-change and changed-frame encode counters were around 1 FPS on the observed mostly static view, so this is not a sustained game-motion, device-encoder, or browser-render benchmark. Read `/api/diagnostics/stream` during active gameplay and check each counter independently.


## Follow-up: hand alignment and dictation fallback (2026-12-05)

A second supplied screenshot exposed that the hand row spans a wider portion of the phone than the previous adjustment assumed. The card rectangles and ADB tap centers are now aligned to the measured four-card row (approximately 22–94% screen width and 85–93.5% height). A mocked ADB dispatch test verifies it sends the card-slot tap before the arena tap, without sending input to the attached phone.

The Battle screen now says explicitly when voice is paused and tells the user to resume listening. A `Win+H` button focuses the typed-command field for Windows Voice Typing, so users can dictate a full command through the system recognizer and press Enter to send. This is a fallback path, not the mid-sentence LEXI stream; Microsoft documents Voice Typing as requiring internet and online speech recognition. LEXI's in-app local microphone mode remains the path for incremental mid-sentence actions.

The Voice tab's mic test now asks for a non-command phrase and states that it only transcribes, so testing the microphone cannot deploy a card. Action queue explanations wrap within the panel instead of forcing horizontal scrolling.

## Hand names, placement, and voice safety (2026-12-05)

The hand panel no longer deploys a card at a guessed middle point when clicked. Select a slot, then click your half of the phone mirror below the river to place it. The backend accepts only the live battle context and player-side arena coordinates for this operation. The Arena AI sandbox follows the same select-then-place flow.

Card art remains uncertain when the template score is weak. During a live battle, identify the current four cards with the per-slot selectors. The built-in parser recognizes canonical names plus the requested aliases `barrel` → Goblin Barrel, `gang` → Goblin Gang, and `king` → Skeleton King. Once LEXI plays a card, it clears manual hand labels because the live hand rotates; identify the current hand again before issuing another card-name command. Explicit numbered-slot commands remain usable. A card name or slot without a position asks for one; a bare “bridge” asks left or right.

Windows Voice Typing often turns “slot” into “slow”; the local command parser corrects that only in a clear card-slot phrase and normalizes common number homophones. Local Faster-Whisper/Vosk prompts now bias toward the requested Clash Royale card names and example phrases. Windows `Win+H` recognition itself is provided by Windows, so LEXI cannot change its acoustic model; the app shows the recognized text and will not send any tap when it does not match a local command. Unrecognized text no longer invokes the slow Gemini gameplay agent. Use the separate explicit AI ask feature for conversational questions.

Spoken slot shorthand now also accepts `play 4 on right`, `play four on the right lane`, `play for at right bridge` (common `four` ASR homophone), and `play to on left` (`two` homophone). Card aliases and placement phrases were expanded, including common recognizer variants such as `mega night` → Mega Knight and `valkerie` → Valkyrie, plus side, flank, bridge-side, tower, and behind-king-tower wording. Ambiguous location prefixes such as `left side` wait for the following word or the recognizer's pause/final event, preventing an early placement at `left side` when the user is still saying `left side bridge`.

When the local streaming mic is armed, its recognized commands are processed automatically; the paper-plane/Enter action is only shown for manual text entry. The `Win+H` control arms Windows dictation auto-processing: text inserted into the command field is sent locally after 1.25 seconds of silence, with no Enter or paper-plane click. That debounce gives Windows a chance to insert the rest of a phrase, but `Win+H` remains pause-based dictation and does not provide guaranteed mid-utterance partials. Use the LEXI streaming microphone for mid-sentence clause execution; on that path, a card plus a complete position executes before later clauses in the sentence.

The ADB two-tap sequence now reports a failed arena tap as an error rather than logging a card as executed. Verification for this follow-up: `pytest -q` (45 passed), `npm run build`, and Python compile checks passed. No live battle tap or microphone speech was used for this verification. The backend currently answering on port 8000 has the old /api/cards response format, so the new backend changes are not active until launch_lexi_app.ps1 restarts the project verified server; the frontend source is served by Vite and will hot-update.

## Follow-up: speech recovery and live mic reliability (2026-12-05)

Tests now cover the corrupted phrases shown in the latest screenshots: `jay ant` → Giant, `fruitless battery` → Fireball, Fireball “on the laptop” → left tower, “define the right tower” → defend right, “right of way” → right lane, “main towel” → main tower, and “Alexi” as a Lexi wake-name variant. These repairs are contextual and still require a recognized card/action plus a usable position before deployment. A standalone card name does not cause a guessed tap.

The browser microphone previously started with ambient RMS 0.008, creating an initial voice gate of roughly 0.014 RMS—over three times the browser UI's own speech indicator threshold. Its rolling partial recognizer also ran end-of-clip VAD against clips that intentionally stop mid-word. The stream now starts at the native mic's lower noise floor, skips Silero VAD on rolling partials, retains VAD at utterance end, and avoids logging a false “no command matched” after a command already fired mid-sentence. Browser noise suppression is disabled because it can clip consonants on Bluetooth HFP; Whisper VAD still filters the completed utterance.

The Battle transcript no longer displays a fake sample phrase while it waits for actual recognized words. It reports WebSocket connection state, errors on disconnect, and limits queued microphone audio so slow inference cannot build a long stale backlog. Win+H auto-send now clearly identifies itself as a fallback mode and pauses LEXI's mic while Windows Voice Typing is active, avoiding two recognizers competing for the same Bluetooth input.

LEXI can choose a tactical defense card only when the current hand is identified well enough; with uncertain card art and no labels, it intentionally asks for a numbered slot instead of risking the wrong card. The supplied screenshot showed OnePlus Buds 3 selected even though the user had previously specified ULT WEAR. The updated frontend now prefers ULT WEAR when the browser exposes that input, while preserving an explicit user selection. Voice recognition can still vary by microphone and room, so final acceptance must be performed with the user's headset and Arena AI sandbox before a practice battle. No live-game action was used during code verification.
