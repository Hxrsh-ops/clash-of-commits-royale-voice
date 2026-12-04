# Universal Pivot & Twist Playbook (When the PS Changes at the Venue)

Hackathon organizers often **alter your chosen problem statement with an on-the-spot twist**, or **reveal/reassign a completely new PS** at the venue. This playbook ensures your 5-member clan pivots in **under 30 minutes** without wasting hours debating or re-installing tools.

---

## 1. The First 30 Minutes: "Decode & Lock" Protocol

Do **not** touch code for the first 25 minutes after the PS is announced. Follow this exact clock:

| Time | Who | Output |
| :--- | :--- | :--- |
| **00:00 – 00:08** | All 5 members | Read the exact PS + twist + judging rubric. Highlight: **(a) Hard Constraints** (e.g., offline-only, no external APIs, specific dataset/protocol), **(b) Primary User**, **(c) Required Live Demo Action**. |
| **00:08 – 00:18** | All 5 members | Pick **ONE Core Loop** + **2 Wow Features**. Cut 80% of nice-to-haves. Ask: *"If we only finish 3 screens and 1 end-to-end flow, will a judge immediately understand why it wins?"* |
| **00:18 – 00:25** | Member 1 + 5 | Freeze the **API / WebSocket Contract** (`GET /api/...`, `POST /api/...`, `/ws/events` JSON payloads) and the **SQLite / JSON schema**. |
| **00:25 – 00:30** | All 5 members | Assign each member **1 independent module** from the Universal Squad Matrix below and push the first Git commit (`git commit -m "init: scope & contracts"`). |

---

## 2. 5-Member Universal Squad Matrix (Works for ANY Track)

Instead of binding people to one narrow PS, lock into **capability roles** that stay identical no matter what the PS becomes:

| Member | Universal Role | What You Own in ANY PS | Tech Already Cached |
| :--- | :--- | :--- | :--- |
| **Member 1** | **System Architect & AI/Core Logic** | FastAPI backend (`backend/`), core reasoning/orchestration engine, Ollama (`llama3.1:8b`/`llava`) or algorithmic solver, API contracts. | `fastapi`, `uvicorn`, `ollama`, `pydantic` |
| **Member 2** | **Data, Vision & ML/Graph Engineer** | Signal/vision/OCR pipeline, anomaly detection, graph analysis, dataset parsing, model training/evaluation metrics. | `scikit-learn`, `pandas`, `networkx`, `rapidocr-onnxruntime`, `opencv`, `faster-whisper` |
| **Member 3** | **Systems, Security & Automation Lead** | OS/Docker/Process execution, crypto/auth/proxy/rules engine, sandboxing, real-time WebSocket event streaming & logging. | `docker` CLI, `cryptography`, `psutil`, `pyautogui`, `uiautomation`, `sqlite3` |
| **Member 4** | **Integration, Fixtures & Stress-Test Lead** | Realistic demo data generator, edge-case handling, unit/smoke tests (`pytest`), fallback/mock modes, backup demo video recording. | `pytest`, `python-docx`, `pypdf`, `openpyxl`, `requests` |
| **Member 5** | **Frontend HUD & Pitch Lead** | React + Tailwind + Recharts live visual dashboard (`frontend/`), live metrics/logs visualization, Git hygiene, ELIXIR check-ins & 3-min stage pitch. | `react`, `vite`, `tailwindcss`, `recharts`, `lucide-react` |

---

## 3. Common Twists on `PS-AI-01` (And Instant Counter-Moves)

If they **keep `PS-AI-01` but alter it**, here are the most likely twists and how your cached stack handles them immediately:

1. **Twist: "Must support a specific app / domain (e.g., Excel/Billing/Browser/VS Code/PDFs)"**
   - *Counter-move:* `openpyxl`, `pypdf`, `python-docx`, `uiautomation`, and `RapidOCR` are already installed. Build one deterministic tool wrapper for that file/app type + keep UIA/OCR as fallback.
2. **Twist: "Must work in a noisy environment / multi-language / wake-word only"**
   - *Counter-move:* Use `faster-whisper-base` (already cached in HuggingFace! Supports 99 languages, unlike `base.en`) + wired headset mic + push-to-talk fallback button on the HUD.
3. **Twist: "Must control a mobile phone OR browser cleanly"**
   - *Counter-move:* Connect any Android phone via USB (`adb`) and run `adb shell uiautomator dump` + `adb shell input tap/text`, or drive local Chromium/Edge via `uiautomation` + keyboard shortcuts (`Ctrl+L`, `Tab`, `Enter`).
4. **Twist: "Must prove zero data leakage / audit trail / role-based permissions"**
   - *Counter-move:* Log every voice transcript, screen read, and tool call to `sqlite3` with a SHA-256 hash chain (`cryptography` / `hashlib`), and display an **Audit & Privacy Firewall** panel in the React HUD.

---

## 4. Rapid Blueprints Across All 16 Official Clash of Commits Tracks

If the venue swaps or opens a different PS from the 6 tracks, use these instant starting architectures with your cached stack:

### AI & Machine Learning
- **`PS-AI-02` (Custom AI Model From Scratch — No Pre-trained Checkpoints):**
  - *Pivot:* Use `numpy` / `scipy` / `scikit-learn` (or PyTorch) to build a lightweight 1D-CNN / MLP / Spectral Feature classifier from blank weights. **Do NOT use Ollama/Whisper checkpoints for the model itself.** Show live training loss/F1 curves in `Recharts` + robustness test under injected synthetic noise!
- **`PS-AI-03` (Autonomous AI War Room — Multi-Agent Outage Repair):**
  - *Pivot:* Run 4 distinct Ollama `llama3.1:8b` role prompts (`Investigator → Fixer → Tester → Reviewer`) in a FastAPI loop against a **real intentionally buggy local microservice** (e.g., a small FastAPI/Docker app you deliberately break live on stage!). Stream agent messages & diff verification to the React HUD.

### Web & Applications
- **`PS-WEB-01` (Mini-Cloud Hosting Platform):** Use `docker` CLI (already installed!) + Python `subprocess` + reverse proxy port routing + WebSocket log streaming to the React HUD + health-check auto-rollback to previous container tag.
- **`PS-WEB-02` (Unbreakable Task Automation Engine):** Build a SQLite-backed idempotent state machine (`step_id`, `idempotency_key`, `checkpoint_json`) where killing the FastAPI worker mid-run and restarting resumes from the exact failed node without duplicating side effects!
- **`PS-WEB-03` (Zero-Lag Multiplayer Creative Studio):** HTML5 `<canvas>` + WebSocket delta sync + vector clock / LWW-Element-Set or operation log with per-user undo stack (`undo_stack[user_id]`) and offline IndexedDB/localStorage queue that auto-merges on reconnect.

### Cybersecurity
- **`PS-CYB-01` (Deepfake Shield & Fake-Media Detector):** `opencv` + `scipy` (FFT/spectral/blink/edge artifacts + subtle adversarial pixel perturbation "shield" before export) + live webcam/video stream frame scoring in Recharts.
- **`PS-CYB-02` (Live Security Guard for AI Assistants & Tools):** FastAPI reverse proxy sitting in front of Ollama/tool execution! Regex + `llama3.1:8b` policy classifier detects prompt injection, PII/API key patterns, and dangerous shell/file paths, blocking or redacting in real time with a live Attack Intercept dashboard.
- **`PS-CYB-03` (Living Hacker Trap / Smart Decoy System):** Spin up fake vulnerable FastAPI endpoints (`/admin`, `/.env`, `/api/v1/users`) + fake SSH/HTTP banner ports, log attacker payloads into `sqlite3`, classify TTPs with `scikit-learn`/rules, and auto-ban IPs while visualizing attacker path in `networkx`/HUD.

### Fintech & Business Innovation
- **`PS-FIN-01` (Intelligent Financial Management Ecosystem):** SQLite ledger + `pandas` cashflow forecasting + `ollama` natural-language budget advisor + `Recharts` category/burn-rate charts.
- **`PS-FIN-02` (Startup Validation & Market Simulation Engine):** Monte Carlo simulator in `numpy`/`pandas` (CAC, LTV, churn, burn rate) + `llama3.1:8b` adversarial customer/competitor personas stress-testing pricing + `Recharts` runway fan charts.
- **`PS-FIN-03` (Financial Fraud & Risk Detection Network):** `networkx` transaction graph (mule rings, cycle detection, fan-in/fan-out) + `scikit-learn` `IsolationForest` behavioral scoring + live flagged-transaction alert feed in React.

### Blockchain & Web3
- **`PS-BLK-01 / 02 / 03` (Battery Passport / Decentralised Identity / Crypto Fraud Graph):**
  - *Pivot:* If full EVM testnet isn't required or Wi-Fi is slow, use **cryptographic signed ledgers** (`cryptography` Ed25519 signatures + Merkle/hash chain in SQLite) or a local Hardhat/Ganache node + `networkx` for multi-hop fund tracing (`PS-BLK-03`) + QR code verifiable credentials (`PS-BLK-02`).

---

## 5. Five Golden Rules When a Surprise PS Drops

1. **Never build auth/login first** unless the PS explicitly demands security/identity. Hardcode a demo user selector (`Switch Role: Student / Admin / Analyst`) and build the core engine first.
2. **Seed rich, realistic data in Hour 1.** Judges hate empty `[]` dashboards.
3. **Always expose a "Simulate / Trigger Event" button in the UI** (e.g., *"Inject Outage"*, *"Simulate Fraud Ring"*, *"Trigger Prompt Injection"*) so live demos never stall waiting for external events.
4. **Commit small, frequent Git commits** (*Clash of Commits* literally tracks/values commits and ELIXIR check-ins!).
5. **Freeze features 3 hours before submission.** Spend the last 3 hours exclusively on reliability, clean UI polish, backup video recording, and rehearsing a sharp 3-minute demo.
