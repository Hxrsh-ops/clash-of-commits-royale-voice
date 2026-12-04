# Winning Strategy: PS-AI-01 — Voice-to-Action Clash Royale Controller

> **Official Locked PS (`PS-AI-01`):**
> *"An ultra-fast, local voice-to-action AI controller that reads your Clash Royale hand, tracks elixir, and plays real matches hands-free."*
> **Official Tech Tags:** `Faster-Whisper / Vosk` · `OpenCV / YOLOv8` · `ADB / scrcpy` · `PyQt / Electron` (or React/WebSocket HUD)

---

## 1. Why Our Solution Will Beat Everyone Else

Most teams will wire **Whisper → LLM → `adb shell input tap`**. That takes **1.5–3.0 seconds per command**—completely unplayable in Clash Royale when a Hog Rider crosses the bridge in 1.2 seconds.

**Our Architectural Edge:**
1. **Zero-LLM Hot Path (<150ms total latency):** During live gameplay, we do **NOT** call an 8B LLM for every spoken command. We use a **streaming voice + phonetic/fuzzy Clash Royale NLU parser** (`<5ms`) + **fast OpenCV/histogram hand & elixir reader** (`<5ms`) + **persistent ADB / `scrcpy` / Win32 `SendInput` tap** (`<15ms`).
2. **Reserve `llama3.1:8b` for High-Value Intelligence:** Out-of-band **Tactical Strategy Builder** (convert natural phrases like *"build an anti-hog cycle macro"* into rules) and **Post-Match AI Coach** analyzing reaction speed, elixir efficiency, and deck synergies.
3. **Pro-Level Tactical Awareness (18×32 Tile Grid):** Understands Clash Royale's canonical **18×32 arena grid**, card roles (win condition, splash, swarm, air defense, building, spell), and **multi-step chained combos** (*"Drop Valkyrie in the middle, then Fireball the right bridge"*).

---

## 2. Five "Jaw-Dropping" Capabilities That Win Clan War I & Arena Finals

| # | Capability | Why Judges & Audience Love It |
| :--- | :--- | :--- |
| **1** | **Sub-200ms Live Latency Telemetry** | Displays exact pipeline timing on the HUD (`Voice→ASR`, `Vision`, `Tap`, `Total ms`) to visually *prove* real-time responsiveness over cloud assistants. |
| **2** | **Smart Elixir Queue (Pre-Buffering)** | Shout *"Valkyrie middle, then Fireball right bridge"* at 3.5 elixir → deploys Valkyrie immediately when elixir hits 4, queues Fireball, and auto-fires the millisecond elixir hits 4! Supports `"Cancel!"`. |
| **3** | **Tactical Intent & Smart Countering** | Say *"Counter air!"*, *"Stop Hog!"*, or *"Defend left!"* → scans your 4 current hand cards, picks the best affordable counter (e.g., Musketeer / Cannon / Arrows), and drops it at the optimal defensive tile. |
| **4** | **Live Arena Mini-Map & Card Vision Overlay** | Side-by-side eSports HUD showing detected 4-card hand + elixir costs, live fractional elixir bar (0.0–10.0 + 2×/3× mode), and an 18×32 arena map pulsing where each troop was just deployed. |
| **5** | **Post-Match Local AI Coach + 2-Click Auto-Calibrator** | Any phone/emulator calibrates in 5 seconds (click top-left & bottom-right of arena + hand). Post-match, `llama3.1:8b` generates an instant performance & elixir-efficiency report completely offline. |

---

## 3. Target Hardware Setup (Pick One Right Now!)

- **Option A (Recommended): Real Android Phone + USB Cable + `scrcpy` + `adb`**
  - Enable **Developer Options → USB Debugging** on one teammate's Android phone with Clash Royale installed.
  - Download `scrcpy` (includes `adb.exe`!) onto your laptop.
  - *Latency Hack:* Capture frames cleanly from the `scrcpy` window via `mss` (60 FPS, ~3ms) and either click the `scrcpy` window directly via Win32 `SendInput` (~5ms) or keep a **persistent `adb shell` stdin pipe** open (~15ms, avoiding the 100ms `adb.exe` process spawn cost!).
- **Option B: PC Emulator (BlueStacks / LDPlayer / Google Play Games)**
  - Run Clash Royale in a fixed portrait window on Windows; capture via `mss` and click directly via Win32 `SendInput` / `pyautogui` (`<5ms`).
- **Mandatory Demo Safety Net:** Build a **Calibration + Replay Test Mode** where the vision & voice engines can also run against a pre-recorded match screen/video if venue Wi-Fi drops Supercell servers during finals!

---

## 4. Updated 5-Member Module Ownership (Start Immediately!)

Every member works in their isolated folder on their feature branch:

### Member 1 — Voice & Ultra-Fast Command Parser (`backend/core/`)
- **Voice Capture & ASR:** Low-latency mic stream (`sounddevice`) with tight VAD (250–350ms silence cutoff) + Push-to-Talk hotkey + `faster-whisper` (`base.en` `int8`) seeded with a Clash Royale `initial_prompt` containing all card names & nicknames (`valk`, `skarmy`, `fb`, `log`, `hog`, `mk`, `pekka`, etc.).
- **Streaming Partial Booster (Vosk / Keyword Spotter):** Optional fast-path trigger for single-card callouts & `"Cancel"` / `"Stop"`.
- **Command Grammar & NLU (`parser.py`):** Converts multi-step text (*"Drop Valkyrie in the middle, then Fireball the right bridge"*) into structured `ActionStep(card, zone, delay_ms)` lists in `<5ms` (fuzzy phonetic matching + role intent like `counter_air`, `counter_swarm`, `building_pull`).

### Member 2 — Clash Royale Computer Vision Engine (`backend/modules/`)
- **Screen Capture (`capture.py`):** 30–60 FPS region capture (`mss`) of the calibrated game window.
- **Elixir Reader (`elixir.py`):** Sub-2ms HSV magenta/purple pixel-ratio scan across the elixir bar → returns exact float (`0.0–10.0`) + detects 1×/2×/3× elixir state.
- **4-Slot Hand Recognizer (`hand_vision.py`):** Extracts the 4 card slots (+ Next card), matches against local Clash Royale card thumbnail templates using OpenCV histogram + normalized cross-correlation (and greyscale/saturation check for whether a card is currently affordable or greyed out!).
- **Calibrator:** 2-step calibration JSON (`arena_rect`, `hand_slots[0..3]`, `elixir_bar_rect`) saved locally so any phone/emulator works on the spot.

### Member 3 — Action Executor, Elixir Queue & Persistent ADB/Win32 (`backend/services/`)
- **Arena Coordinate Engine (`arena.py`):** Maps zone names (`left_bridge`, `right_bridge`, `middle`, `anti_hog_center`, `back_left`, `back_right`, `left_tower`, `right_tower`, `pocket`, etc.) and raw `(tile_x, tile_y)` on the **18×32 grid** into exact screen `(x, y)` pixels.
- **Fast Tap Driver (`executor.py`):**
  - Tap card slot `i` → 25ms → Tap arena `(x, y)` (or drag-and-drop option for reliable deployment!).
  - Supports **Persistent ADB Shell pipe** (Android) AND **Win32 `SendInput`/`pyautogui`** (`scrcpy`/Emulator).
- **Smart Elixir Queue (`queue_manager.py`):** Async loop polling live elixir every 40ms; executes queued steps automatically when `elixir >= card_cost`, supports multi-step sequences (`then`), and instant `"Cancel"` abort.

### Member 4 — Card Knowledge Base, Coaching AI & Reliability (`tests/`, `backend/core/coach.py`)
- **Clash Royale Card Dataset (`cards.json`):** All ~110+ cards with exact `elixir_cost`, `aliases`, `roles` (`air_defense`, `splash`, `tank`, `swarm`, `win_con`, `spell`, `building`), and **card thumbnail pack** for Member 2's template matcher!
- **Post-Match AI Coach (`ollama` `llama3.1:8b`):** Consumes the match telemetry log (`commands`, `latency_ms`, `elixir_timeline`) and outputs a tactical review.
- **Tests & Demo Safety:** `pytest` suite covering parser edge cases (*"valkyrie mid then fb right bridge"*), queue cancellation, and a recorded-match simulator video/image feeder so you can test all night without losing trophies!

### Member 5 — eSports Live Overlay HUD & Pitch (`frontend/src/`)
- **Live Overlay / Control Dashboard (React + WebSockets + Recharts):**
  - **Voice Pulse & Live Transcript** with highlighted recognized cards & zones.
  - **Latency Pill:** `E2E: 118ms` + breakdown chart.
  - **Detected 4-Card Hand + Elixir Bar + Queued Action Banner.**
  - **Interactive 18×32 Arena Mini-Map** pulsing where each card is placed.
  - **2-Click Calibration Wizard UI** + **Post-Match AI Coach Tab.**
- **Storytelling & Finals Deck:** Frame it for **Accessibility (hands-free gaming for motor-impaired players)** + **Ultra-Low-Latency Edge AI**, with live stage demo on projector!

---

## 5. Hour-by-Hour Sprint Plan (From Now → Submission)

- **Hour 0–2 (NOW — Setup & Lock):**
  - Pick phone + `scrcpy`/`adb` OR PC emulator; run 1-minute Clash Royale Training Camp match and grab 1 screenshot + card crop templates.
  - Freeze WebSocket & JSON contracts (`VisionState`, `ParsedCommand`, `ExecutionEvent`).
- **Hour 2–7 (Parallel Core Build):**
  - M1: Whisper + Clash Royale prompt + `<5ms` multi-step parser.
  - M2: Calibration + Elixir bar reader + 4-slot card template matcher.
  - M3: 18×32 tile mapper + card-tap + Smart Elixir Queue.
  - M4: `cards.json` + card icon pack + Training Camp test harness.
  - M5: WebSocket HUD showing live transcript, 4-card hand, elixir, and arena mini-map.
- **Hour 7–13 (Live Training Camp Integration):**
  - End-to-end voice → tap in real **Clash Royale Training Camp** matches!
  - Tune VAD cutoff & card matching accuracy to 95%+ and total latency `<250ms`.
- **Hour 13–18 (Extraordinary Differentiators):**
  - Smart Elixir Queue (`"then"` multi-step combos + `"Cancel"`).
  - Tactical Intent (*"Counter air"*, *"Anti-hog cannon"*).
  - Post-match `llama3.1:8b` AI Coach + Latency Telemetry Graph.
- **Hour 18–21 (Hardening & Stress Test):**
  - Play 5 full live 1v1 matches **100% hands-free**; fix edge cases (double elixir, noisy hall mic, unrecognized slang).
  - Record an unedited backup video of a live match + voice cam.
- **Hour 21–24 (Freeze & Finals Pitch):**
  - Feature freeze! Polish HUD visuals for projector readability and rehearse the 3-minute live match demo.
