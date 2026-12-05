"""
Shared environment configuration for all 5 clan members.
Reads optional .env values so teammates can point directly at the Clan Hub laptop.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "llava:latest")
BACKEND_HOST = os.getenv("BACKEND_HOST", "127.0.0.1")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))

_DEFAULT_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "https://lexi-clash-royale-voice.onrender.com",
]
_extra_origins = [
    o.strip() for o in os.getenv("LEXI_ALLOWED_ORIGINS", "").split(",") if o.strip()
]
ALLOWED_ORIGINS: list[str] = list(dict.fromkeys(_DEFAULT_ORIGINS + _extra_origins))
MAX_AUDIO_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MiB cap for voice audio uploads

# Ensure local/LAN Ollama calls never route through campus/VPN HTTP proxies
for _k in ("NO_PROXY", "no_proxy"):
    existing = os.environ.get(_k, "")
    extras = ["localhost", "127.0.0.1"]
    parts = [p.strip() for p in existing.split(",") if p.strip()]
    for e in extras:
        if e not in parts:
            parts.append(e)
    os.environ[_k] = ",".join(parts)
