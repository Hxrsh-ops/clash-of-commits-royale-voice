# Clash of Commits (VIT Chennai) — 24-Hour Hackathon Master Playbook

**Event:** Clash of Commits (IEEE RAS VIT Chennai × SENSE × Atom Robotics)
**Venue:** Kasturba Hall, VIT Chennai
**Schedule:** Dec 4, 2026 (10:00 AM) → Dec 5, 2026 (6:00 PM)
**Team Size:** 5 Members ("Clan")
**Target Track & PPT Selection:** `PS-AI-01` — *Offline Voice-to-Action System Controller* (with full Pivot Plan below if the venue announces a twist or assigns a different PS)

---

## 1. Competition Rules, Format & Winning Strategy

| Stage | Format | What Decides Qualification |
| :--- | :--- | :--- |
| **Round 1: Build Your Base** | Online 10-slide Idea Deck | Clear problem, target users, architecture, tech stack, execution roadmap (Top ~120–150 clans shortlist). |
| **Round 2: The Raid** | 24-Hour Offline Build + **Clan War I** | Working prototype, **ELIXIR** economy/checkpoints, judged on **Innovation, Technical Depth, Impact, Execution** → **Top 8 clans** advance. |
| **Round 3: Arena Finals** | **Clan War II** + **Crown Match** | Top 8 knockout pitches, live demo, **live audience vote** + judges decide the champion. |

### Non-Negotiable Rules & Logistics
1. **Institute Portal + WhatsApp:** Ensure all 5 members completed the institute portal registration (mandatory even after Devfolio shortlist) and are in the official WhatsApp group.
2. **Fresh Build Integrity:** Do **not** pre-build the finished app before the clock starts. Pre-installing dependencies, downloading offline AI weights (`Ollama`, `Whisper`, `RapidOCR`), setting up environment checks, and preparing architecture plans is fair prep and saves 3–4 hours of venue Wi-Fi bottlenecks.
3. **ELIXIR & Checkpoints:** Treat every mentor review / checkpoint seriously—document progress cleanly on Git commits (*"Commits count"*), show live incremental demos at each mentor check-in, and use mentor feedback to refine your pitch for Clan War I.
4. **Audience Vote in Finals:** Make the UI visually dramatic for a hall projector! Show a **Live HUD** (audio waveform, live transcript, screen perception bounding boxes, step-by-step reasoning trace, and spoken `"Yes, go ahead"` safety gate) so the audience immediately "gets" it in 10 seconds.

---

## 2. 5-Member Clan Role Split

### Plan A: `PS-AI-01` — Offline Voice-to-Action System Controller
Every member owns a decoupled module communicating over clean JSON / local WebSockets (`localhost:8000`) so nobody blocks anyone else:

| Member | Role | Core Ownership | Key Files / Modules |
| :--- | :--- | :--- | :--- |
| **Member 1 (Tech Lead / Architect)** | **Brain & Agent Planner** | Ollama tool-calling loop (`llama3.1:8b`), multi-step task planner, JSON action schema, risk classifier & spoken confirmation gate (`"Yes, go ahead"`). | `backend/planner.py`, `backend/safety.py`, `backend/orchestrator.py` |
| **Member 2 (Perception Engineer)** | **Screen Vision & UIA** | Hybrid screen reader: Tier 1 OS/File search, Tier 2 Windows UI Automation tree (`uiautomation`/`pywinauto`), Tier 3 `mss` + `RapidOCR` + `llava` fallback. | `backend/perception.py`, `backend/vision_ocr.py` |
| **Member 3 (Voice & Audio Lead)** | **Offline Speech Pipeline** | Mic capture (`sounddevice` + VAD/push-to-talk), `faster-whisper` (`base.en`/`small.en` `int8`) transcription, `pyttsx3` local TTS, voice confirmation listener. | `backend/voice_in.py`, `backend/voice_out.py` |
| **Member 4 (OS Action Engineer)** | **Action Executor & Sandbox** | Safe desktop execution (`pyautogui`, `pyperclip`, `python-docx`/`pypdf` table extractor, local mock message/email app or WhatsApp/Notepad/Explorer demo flows) + undo/abort hotkey. | `backend/executor.py`, `demo_workspace/` |
| **Member 5 (Frontend & Pitch Lead)** | **Live HUD + Demo + Deck** | Sleek React/WebSocket HUD (status orb, live transcript, action timeline, bounding-box preview, confirmation modal), Git/Devfolio hygiene, Clan War I & II pitch + live demo script. | `frontend/`, pitch deck, demo video backup |

### Plan B: Rapid Pivot Matrix (If Venue Reveals a Twist or New PS)
Because the pre-cached stack includes **FastAPI + WebSockets + Ollama (`llama3.1:8b` & `llava`) + Faster-Whisper + RapidOCR + React/Node**, your 5-member split adapts in 15 minutes to *any* track:
- **Member 1:** Backend API + LLM/Agent logic (`FastAPI` + `Ollama`)
- **Member 2:** Data/ML/Vision/Retrieval pipeline (`Python` + `OpenCV`/`OCR`/`llava`)
- **Member 3:** Core Domain Engine / Automation / Security / Smart Contract / Business logic
- **Member 4:** Integration, Mock Datasets, Edge Cases, Testing & Backup Video
- **Member 5:** Frontend UI (`React/Vite` or `Tailwind`) + Storytelling & Pitch Deck

---

## 3. 24-Hour Execution Timeline (Dec 4, 10:00 AM → Dec 5, 6:00 PM)

- **10:00 AM – 11:00 AM (Hour 0–1): Lock Scope & Contracts**
  - Confirm exact PS / twist from organizers.
  - Freeze the 3 end-to-end demo scenarios (do NOT build 20 half-working commands; build 3 bulletproof multi-step workflows).
  - Freeze JSON WebSocket/API contract between Frontend HUD, Planner, Voice, Perception, and Executor.
  - Initialize Git repo, push initial scaffold commit.
- **11:00 AM – 4:00 PM (Hour 1–6): Parallel Core Build (MVP V1)**
  - Voice input → text → Ollama JSON tool call → single-step OS action works end-to-end.
  - Screen OCR + UIA element tree outputs clickable coordinates + control names.
  - Frontend HUD connects to FastAPI WebSocket and renders live state.
- **4:00 PM – 9:00 PM (Hour 6–11): Multi-Step Orchestration + Safety Gate**
  - Chain multi-step reasoning (`Observe → Plan Next Step → Execute → Re-Observe`).
  - Implement **Risk Classifier + Spoken Confirmation Gate** (`"Yes, go ahead"` / `"Cancel"`).
  - Add Tier 1 deterministic document/table extraction (`docx`, `pdf`, `csv`, folder search) so lab-report-style tasks never fail on tiny OCR errors.
- **9:00 PM – 2:00 AM (Hour 11–16): Integration & Airplane-Mode Stress Test**
  - **Turn Wi-Fi OFF** on the demo laptop and run all 3 demo scenarios 10 times in a row.
  - Handle failure recovery (if window isn't focused, bring to front; if OCR misses, retry with UIA or `llava`; global Panic Stop hotkey `ESC` / `Ctrl+Shift+X`).
- **2:00 AM – 6:00 AM (Hour 16–20): Polish, Latency Optimization & Mentor Feedback**
  - Rotate 1–2 hour power naps so at least 3 members are always sharp.
  - Pre-warm Ollama (`keep_alive: -1`) and Whisper on startup so demo latency is <2s.
  - Add visual overlay / screen-annotation preview in the HUD.
- **6:00 AM – 9:00 AM (Hour 20–23): Feature Freeze & Demo Hardening**
  - **NO NEW FEATURES after 7:00 AM.**
  - Record a 90-second unedited screen-capture backup video (with airplane mode icon clearly visible!) in case a mic fails on stage.
  - Prepare judging Q&A cards (latency, privacy, accuracy, failure recovery, mobile ADB extension).
- **9:00 AM – 10:00 AM (Hour 23–24): Final Submission & Clan War I Rehearsal**
  - Verify Devfolio/Portal submission, Git commit history, README, and 3-minute live demo timing.

---

## 4. Physical Packing & Venue Checklist (Check Tonight!)

### Hardware & Power (Critical at Kasturba Hall)
- [ ] **2× Multi-socket Extension Boards / Power Strips** (hackathon halls often have 1 socket per table for 5 laptops!).
- [ ] **All 5 Laptop Chargers** + **1–2 USB-C Power Banks**.
- [ ] **Dedicated USB Microphone or Wired Earphones with clean mic** (laptop built-in mics pick up noisy hackathon hall chatter! Close-mic wired headset makes Whisper 2× more accurate in a loud hall).
- [ ] **USB Pendrive** (offline file transfer between the 5 laptops if Wi-Fi drops, plus storing model backups).
- [ ] **HDMI Cable + USB-C to HDMI Adapter** (for Arena Finals projector!).
- [ ] **Mobile Hotspot / Extra Data SIM** (backup for Devfolio/Git pushes; remember your demo itself runs 100% offline!).
- [ ] **Android Phone + USB Debugging Cable** *(Bonus Flex!)*: If you have time for a stretch goal, `adb` lets your offline voice assistant control a real Android phone over USB (`adb shell input tap/text`, `uiautomator dump`)!

### Personal Survival Kit for 24 Hours
- [ ] Water bottles, electrolyte sachets, light snacks (nuts/protein bars), mints.
- [ ] Hoodie/jacket (Kasturba Hall AC gets cold at 2 AM).
- [ ] Pain reliever, eye drops, wet wipes, toothbrush/face wash for morning finals!
- [ ] College IDs + Devfolio/Institute Portal QR Pass printed or saved offline on phone.
