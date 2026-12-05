# Security Policy — LEXI

## Security Architecture
- **Local-First Execution:** Speech recognition (Vosk / Faster-Whisper), screen capture (Windows DXGI / MSS), OpenCV vision heuristics, and ADB touch injection run locally on the host machine. No game credentials or private tokens are required.
- **Zero Hardcoded Secrets:** All optional API keys (`GEMINI_API_KEY`, `OLLAMA_BASE_URL`) are loaded exclusively from environment variables or a gitignored `.env` file.
- **Explicit CORS Allowlist:** Cross-origin API access is restricted via `ALLOWED_ORIGINS` (defaulting to local loopback ports and the deployed Cloud Demo origin, configurable via `LEXI_ALLOWED_ORIGINS`).
- **HTTP Security Headers:** All HTTP responses set `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`, and `Content-Security-Policy`.
- **Input Validation & Payload Limits:** All API request models enforce strict Pydantic length and range bounds, and raw audio uploads are capped at 5 MiB (`HTTP 413`).
- **Explicit Arming & Simulation Guard:** Voice input starts disarmed by default; simulation mode blocks any physical ADB device input.

## Reporting a Vulnerability
Please open a private security advisory or contact the repository maintainers via GitHub.
