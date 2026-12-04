# 5-Member Team Collaboration & Laptop Setup Guide

**Goal:** All 5 members code in parallel with **zero merge conflicts**, **zero wasted setup time at VIT**, and **shared access to your RTX 3070 GPU (`llama3.1:8b` & `llava`)** over a local hotspot/LAN.

---

## 1. What to Install on ALL 4 Teammates' Laptops TONIGHT (Before Leaving)

Have every teammate install these 4 essentials **tonight on home Wi-Fi**:
1. **Git** (`git --version` works) + **GitHub account logged in** (HTTPS credential manager or SSH key tested).
2. **Python 3.11** (check *"Add Python to PATH"* during Windows install).
3. **Node.js LTS (v20 or v22+)** (`node -v` and `npm -v` work) — needed especially for Member 5 (Frontend) and anyone previewing the UI.
4. **VS Code** (with Python, Prettier/ESLint, and **GitLens** or **Live Share** extensions installed).

> **Important:** Do **NOT** install Ollama or download 10 GB models on all 5 laptops unless someone else also has an NVIDIA GPU. Your RTX 3070 laptop acts as the **Clan Hub Server** that shares `Ollama`, `FastAPI`, and the `React HUD` over local Wi-Fi/Hotspot!

---

## 2. How the 5-Laptop "Clan Hub" Architecture Works

```text
  [Member 1..5 Laptops]  ──(Mobile Hotspot / LAN)──▶  [YOUR Laptop: Clan Hub (RTX 3070)]
     • Edit own folder                                 • Ollama GPU  :11434 (llama3.1:8b / llava)
     • Run pytest / Vite locally                       • FastAPI     :8000  (/docs + /ws/events)
     • Point .env to <HUB_IP>                          • React HUD   :5173
```

### One-Time Windows Firewall Setup on YOUR Laptop (Run Tonight as Admin)
Campus Wi-Fi or Windows Firewall often blocks incoming LAN connections on custom ports. Run this **once** in an **Administrator PowerShell** on your laptop so teammates can reach your backend, frontend, and Ollama:

```powershell
New-NetFirewallRule -DisplayName "Hackathon Clan Hub (8000,5173,11434)" -Direction Inbound -Protocol TCP -LocalPort 8000,5173,11434 -Action Allow -Profile Any
```

### Network Tip at VIT Kasturba Hall
College Wi-Fi frequently enables **AP/Client Isolation** (blocking laptop-to-laptop traffic even on the same Wi-Fi).
- **Fix:** Have 1 teammate turn on a **5GHz Phone Hotspot** (it works as a local LAN router even with Mobile Data turned OFF for offline demos!) and connect all 5 laptops to that hotspot.
- Run `.\start_clan_hub.ps1` on your laptop — it automatically prints your exact Hub IP and `.env` lines to paste in the team WhatsApp group.

---

## 3. Pushing the Repo & Onboarding Teammates in 2 Minutes

### Step A — On YOUR Laptop (Tonight)
1. Create a **private GitHub repo** (e.g., `clash-of-commits-clan`).
2. Add all 4 teammates as **Collaborators** on GitHub (Settings → Collaborators).
3. Push this pre-prepared repo:
   ```powershell
   cd "e:\ANTIGRAVITY\VIT HACKATHON"
   git remote add origin https://github.com/<YOUR_USER>/<YOUR_REPO>.git
   git push -u origin main
   ```

### Step B — On Each Teammate's Laptop (Tonight or At Hour 0)
1. Clone the repo and checkout their personal branch:
   ```powershell
   git clone https://github.com/<YOUR_USER>/<YOUR_REPO>.git
   cd <YOUR_REPO>
   git checkout -b feat/m2-ml   # m1-core, m2-ml, m3-sys, m4-tests, m5-ui
   ```
2. Run the 1-command setup script (pre-caches Python + npm packages **tonight** so zero downloads are needed tomorrow!):
   - **Windows:**
     ```powershell
     powershell -ExecutionPolicy Bypass -File .\setup_teammate.ps1 -HubIP 127.0.0.1
     ```
     *(Add `-Full` only on laptops that also need local Whisper/OCR/PyAutoGUI.)*
   - **macOS / Linux:**
     ```bash
     bash ./setup_teammate.sh 127.0.0.1
     ```
3. Tomorrow at the venue, when you run `.\start_clan_hub.ps1`, they simply update `<HUB_IP>` in `.env` and `frontend/.env` (or re-run `setup_teammate` with your Hub IP).

---

## 4. Merge-Conflict-Free Folder Ownership & Git Rules

Every member edits **only their own directory** during sprints:

| Member | Branch | Owned Folder | Rule |
| :--- | :--- | :--- | :--- |
| **Member 1** | `feat/m1-core` | `backend/core/` | Core AI, planner, orchestrator, and `backend/main.py` router wiring |
| **Member 2** | `feat/m2-ml` | `backend/modules/` | ML, Vision/OCR, Audio, Graphs, Data pipelines |
| **Member 3** | `feat/m3-sys` | `backend/services/` | OS actions, Docker, Security/Crypto, SQLite persistence |
| **Member 4** | `feat/m4-tests` | `tests/`, `demo_workspace/` | `pytest` tests, realistic demo datasets, edge cases |
| **Member 5** | `feat/m5-ui` | `frontend/src/` | React + Tailwind + Recharts HUD & pitch deck |

### Git Discipline During the 24 Hours
1. **Golden Rule:** `main` must **always** run (`pytest -q` and `npm run build` pass). Never push broken code directly to `main`.
2. **Sync every 60–90 minutes:**
   ```bash
   git add .
   git commit -m "feat(m2): add ocr bounding box parser"
   git pull origin main --rebase
   git push origin feat/m2-ml
   ```
3. **Member 1 (or 4) is the Merge Captain:** Merges ready feature branches into `main` every 90 minutes and checks `/api/health` + `pytest -q`.
4. **If Internet Drops Completely (Offline Git Fallback):**
   Run a local Git server on your Clan Hub laptop (`git daemon --reuseaddr --base-path="e:\ANTIGRAVITY" --export-all --enable=receive-pack`) or transfer via `git bundle create update.bundle main` on your USB pendrive!
