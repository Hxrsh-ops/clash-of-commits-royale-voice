# Technical Blueprint: PS-AI-01 — Offline Voice-to-Action System Controller

> **Official Problem Summary:**
> *"A 100% offline voice assistant that executes real multi-step desktop or mobile actions privately with zero internet."*
> **Example Scenario from Organizers:**
> *"A student turns off Wi-Fi and mobile data on their laptop and says aloud: 'Open my Physics folder, find yesterday's lab report, copy the final table, and paste it into a new message draft for Arjun.' Without touching the keyboard or mouse, the assistant hears the command, reads what is visible on the screen, clicks through the apps step by step, and pauses to ask for a quick spoken 'Yes, go ahead' before sending anything sensitive."*

---

## 1. Why Naive Solutions Fail (And How You Win)

Most teams at a hackathon will take a screenshot, feed it to a slow 7B vision model (`llava`) at every step, guess `(x, y)` coordinates, and watch it click the wrong pixel after 18 seconds per step.

**Your Winning Architecture = Hybrid 3-Tier Perception + Local ReAct Planner + Spoken Safety Gate:**

```text
[Mic Audio]
   │  (Push-to-talk Hotkey OR Local Energy/Silero VAD)
   ▼
[Faster-Whisper (base.en, int8, CPU)]  ──(~250ms)──▶  Transcript
                                                          │
   ┌──────────────────────────────────────────────────────┘
   ▼
[Local LLM Planner: Ollama llama3.1:8b (GPU, Q4_K_M, JSON Tools)]
   │
   ├──▶ Tier 1: Deterministic OS/File Tools (<50ms)
   │      • search_files(folder, query, date_hint)
   │      • extract_last_table(docx/pdf/xlsx/md)
   │      • clipboard_set / clipboard_get
   │      • open_app / focus_window
   │
   ├──▶ Tier 2: Windows UI Automation Tree (<150ms)
   │      • list_ui_elements() -> exact control names, roles & bounding boxes
   │      • click_ui_element(name) / type_into(name, text)
   │
   └──▶ Tier 3: Screen Vision + Offline OCR Fallback (~200ms - 2s)
          • mss screenshot + RapidOCR (exact text bounding boxes on screen)
          • llava:latest (only when visual layout/icon understanding is needed)
   │
   ▼
[Safety & Risk Gate]
   • LOW RISK  (open folder, read file, copy text, open draft) -> Execute immediately
   • HIGH RISK (send message/email, delete file, submit form, shell cmd)
       ──▶ PAUSE -> Speak prompt via pyttsx3:
           "Ready to send this message to Arjun. Say 'Yes, go ahead' to confirm or 'Cancel'."
       ──▶ Listen 5s via Whisper -> Confirm or Abort!
```

---

## 2. 8 GB VRAM Resource Budget (Verified for Your RTX 3070 Laptop)

Do **not** load PyTorch CUDA + Whisper GPU + Ollama at the same time—you will hit CUDA OOM! Use this exact split:

| Component | Device | Memory Footprint | Typical Latency |
| :--- | :--- | :--- | :--- |
| **Ollama `llama3.1:8b` (`Q4_K_M`)** | **GPU (RTX 3070 8GB)** | ~5.5 GB VRAM | ~0.6–1.2s per action step |
| **Faster-Whisper `base.en` (`int8`)** | **CPU** | ~250 MB RAM | ~0.25–0.45s |
| **RapidOCR ONNXRuntime** | **CPU** | ~120 MB RAM | ~0.15–0.30s per screenshot |
| **Windows UIA (`uiautomation`)** | **CPU** | ~30 MB RAM | ~0.08–0.15s |
| **PyTTSx3 (Windows SAPI5)** | **CPU** | ~15 MB RAM | Instant streaming |
| **Ollama `llava:latest` (7B Vision)** | **GPU (on-demand swap)** | ~4.7 GB VRAM | ~2–4s (only invoke when OCR/UIA cannot see an icon/image) |

**Pro Tip:** Keep `keep_alive: -1` on `llama3.1:8b` during normal runs so it stays hot in VRAM, and only call `llava` for visual fallback (or run `qwen2.5:3b` + `llava` simultaneously if you pull `qwen2.5:3b`!).

---

## 3. Clean Action Tool Schema (For Member 1 & Member 4)

Give `llama3.1:8b` a small, crystal-clear set of 8–10 deterministic tools (too many tools confuse 8B models):

1. `find_files(directory: str, query: str, recent_days: int | None)` — Searches Desktop/Documents/Physics etc. offline.
2. `read_document_table(file_path: str, which: str = "last")` — Reads `.docx`, `.pdf`, `.csv`, `.txt` and copies clean table text.
3. `open_path_or_app(target: str)` — Opens folder in Explorer, opens file, or launches app (`notepad`, `thunderbird`, local chat app, browser).
4. `inspect_screen(mode: str = "uia_and_ocr")` — Returns active window title, UIA clickable buttons/inputs, and RapidOCR text boxes with `(x, y)` centers.
5. `click_target(label: str | None, x: int | None, y: int | None)` — Resolves label via UIA/OCR or clicks `(x, y)` with `pyautogui`.
6. `type_text(text: str, press_enter: bool = False)` — Pastes/types safely (uses clipboard paste for multi-line tables so formatting doesn't break!).
7. `hotkey(keys: list[str])` — e.g., `["ctrl", "v"]`, `["alt", "tab"]`.
8. `ask_confirmation(action_summary: str)` — **Mandatory** before any irreversible/external action (`send`, `delete`, `overwrite`, `execute_shell`).
9. `done(summary: str)` — Announces completion via TTS and updates HUD.

---

## 4. Three Killer Demo Scenarios (Build These First!)

1. **Scenario 1 (Direct Match to Official Prompt — Zero Internet Proof):**
   - Turn **Airplane Mode / Wi-Fi OFF** on stage!
   - Say: *"Open my Physics folder, find yesterday's lab report, copy the final table, and paste it into a new message draft for Arjun."*
   - Assistant finds `Physics/Lab_Report_Dec02.docx`, opens/extracts the final table, opens the local message/draft window for Arjun, pastes the table, and **pauses** before sending: *"Draft ready for Arjun. Say 'Yes, go ahead' to send, or 'Cancel'."*
   - Say: *"Yes, go ahead."* → It sends!
2. **Scenario 2 (Screen-Vision Multi-App Workflow):**
   - Have a messy PDF invoice or error dialog open on screen.
   - Say: *"Read the error on my screen, explain it briefly, and save a fix checklist to Notes."*
   - Assistant captures screen (`mss` + `RapidOCR` + `UIA`), summarizes with `llama3.1:8b`, opens Notepad/Notes, and writes the checklist.
3. **Scenario 3 (Accessibility / System Control + Safety Block):**
   - Say: *"Switch to dark mode / mute volume / organize screenshots on my Desktop into a Hackathon folder, and ask before deleting temp files."*
   - Demonstrates real OS control + safety refusal when user says *"Cancel"*.

---

## 5. Judging Q&A Cheat Sheet

- **Q: "Is it really 100% offline?"**
  - **A:** Show Airplane Mode ON in Windows taskbar + `netstat` / zero outbound requests. Whisper (`ctranslate2`), RapidOCR (`onnxruntime`), `llama3.1:8b` (`Ollama localhost:11434`), and `pyttsx3` (SAPI5) all run 100% locally.
- **Q: "Why didn't you just use a vision model for every click?"**
  - **A:** Vision-only agents take 10–20s per click and hallucinate coordinates. Our 3-tier pipeline uses OS APIs + Windows UI Automation first (<150ms, 100% deterministic) and falls back to RapidOCR + `llava` only for custom/non-UIA apps.
- **Q: "How do you prevent dangerous mistakes?"**
  - **A:** Every tool has a risk tier (`LOW` vs `HIGH`). Irreversible actions (`send`, `delete`, `submit`) trigger a deterministic Python gate (not just a prompt suggestion!) that locks execution until spoken confirmation (`"Yes, go ahead"`).
- **Q: "What about mobile control?"**
  - **A:** The same planner drives Android over local USB (`adb shell uiautomator dump` + `adb shell input tap/text`), keeping 100% offline privacy.
