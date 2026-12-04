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
BACKEND_HOST = os.getenv("BACKEND_HOST", "0.0.0.0")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))

# Ensure local/LAN Ollama calls never route through campus/VPN HTTP proxies
for _k in ("NO_PROXY", "no_proxy"):
    existing = os.environ.get(_k, "")
    extras = ["localhost", "127.0.0.1"]
    parts = [p.strip() for p in existing.split(",") if p.strip()]
    for e in extras:
        if e not in parts:
            parts.append(e)
    os.environ[_k] = ",".join(parts)
