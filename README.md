# LEXI — Hands-Free Voice-to-Action Clash Royale Controller

**Live Interactive Cloud Demo:** https://lexi-clash-royale-voice.onrender.com

LEXI is a local-first, low-latency voice and screen controller for Clash Royale built for **hands-free accessibility** and real-time competitive play. It combines streaming speech recognition, incremental mid-sentence command parsing, local OpenCV vision heuristics, an elixir-aware execution queue, and calibrated Android touch injection over scrcpy/ADB.

## Problem Statement Alignment
- **Zero End-of-Sentence Wait:** Streams 100 ms microphone blocks through local Vosk/Faster-Whisper and parses commands incrementally — saying *"deploy giant in the left bridge and then defend right tower"* executes Giant the moment *"bridge"* is spoken, before the second clause finishes.
- **Zero-Backlog Video Mirror:** Windows DXGI Desktop Duplication (`dxcam`, sub-millisecond capture) with automatic MSS fallback and a binary WebSocket (`/ws/video`) using one-frame browser decode acknowledgements so stale frames never pile up.
- **Vision & Elixir Queue:** Local OpenCV heuristics track screen context, 4-card hand templates, elixir level, and lane threats. Commands spoken before elixir is ready queue cleanly and fire the instant elixir reaches cost.
- **Calibrated Physical Phone Control + Interactive Cloud Sandbox:** Maps scrcpy window coordinates to native phone pixels with ADB fallback, plus a full 18×32 interactive Arena Sandbox for testing without a phone.
- **Optional Local/Vision AI:** Optional Gemini Vision multi-step menu navigation (`GEMINI_API_KEY`) and optional local Ollama post-match review; core voice and gameplay require no paid APIs.

## Accessibility (WCAG 2.1 AA)
LEXI is designed for hands-free and keyboard-first accessibility:
- **Hands-Free Voice Control:** Full battle deployment, tactical defense, menu navigation, and queue cancellation by voice, with optional wake-word gating and browser SpeechSynthesis talk-back.
- **WCAG 2.1 AA Web Control Desk:** Semantic HTML landmarks (`banner`, `navigation`, `main`, `region`), skip-to-content link, `role="tablist"`/`role="tab"` navigation, `role="progressbar"` elixir tracking, `aria-live` polite/assertive regions for transcripts and alerts, keyboard-accessible arena placement, high-contrast `:focus-visible` outlines, and `@media (prefers-reduced-motion: reduce)` / `@media (prefers-contrast: more)` support.

## Security
See [SECURITY.md](SECURITY.md) for full details:
- Explicit CORS allowlist (`ALLOWED_ORIGINS` / `LEXI_ALLOWED_ORIGINS`), never wildcard `*`.
- HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `Content-Security-Policy`) on all responses.
- Strict Pydantic length/range validation and 5 MiB cap (`HTTP 413`) on audio uploads.
- Zero hardcoded secrets; microphone starts disarmed and simulation mode blocks physical device taps.

## Quick Start (Windows Local Hardware Mode)

```powershell
.\launch_lexi_app.ps1
```

Connect an Android phone with USB debugging enabled and accept the authorization prompt. For manual commands, measured stream metrics, and benchmarks, see [PERFORMANCE_AND_OPERATIONS.md](PERFORMANCE_AND_OPERATIONS.md).

## Testing & Verification

```powershell
# Backend unit, integration, vision, streaming, and security tests
.\.venv\Scripts\pytest.exe -q tests/test_smoke.py tests/test_stream_control.py tests/test_vision.py tests/test_integration.py tests/test_security_and_api.py

# Frontend production build
cd legacy\frontend && npm run build
```
