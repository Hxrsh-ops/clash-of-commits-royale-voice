# RoyaleVoice — Voice-to-Action Clash Royale Controller (PS-AI-01)

Ultra-fast, 100% local voice-to-action AI controller for **Clash of Commits (VIT Chennai)** that reads your Clash Royale hand & elixir bar, spots enemy lane threats, and plays real matches hands-free over **scrcpy + ADB**.

## Core Standout Architecture
1. **Always-On, Wake-Word-Free Voice Engine (`backend/core/voice_stream.py`)**
   - Adaptive ambient noise floor rejects hackathon hall chatter; strict Clash Royale intent filter ignores side conversations.
2. **Mid-Sentence Incremental Clause Execution (`backend/core/incremental_parser.py`)**
   - Saying *"deploy valkyrie in the middle and then defend right"* deploys **Valkyrie** the instant *"middle"* is heard—without waiting for the rest of the sentence.
3. **Sub-5ms OpenCV Vision + Enemy Threat Radar (`backend/modules/vision.py`)**
   - Reads live HSV elixir (`0.0–10.0`), 4-card hand slots, and red enemy threat lanes (powering zero-direction *"Defend!"* callouts).
4. **Smart Elixir Pre-Buffer Queue (`backend/services/queue_manager.py`)**
   - Buffers cards spoken early and auto-deploys within 40ms the instant elixir reaches cost (`"cancel"` aborts).
5. **Option A Fast Driver (`backend/services/adb_driver.py`)**
   - `scrcpy` Win32 direct clicks (`<5ms`) + persistent `adb shell` fallback on the canonical **18×32 Clash Royale tile grid**.
6. **eSports Live HUD (`frontend/`) + Offline `llama3.1:8b` AI Coach (`backend/core/coach.py`)**

## Quick Start
```powershell
# On Clan Hub Laptop (RTX 3070)
.\start_clan_hub.ps1

# On Teammate Laptops
powershell -ExecutionPolicy Bypass -File .\setup_teammate.ps1 -HubIP <HUB_IP>
```
Run tests: `.\.venv\Scripts\pytest.exe -v`
