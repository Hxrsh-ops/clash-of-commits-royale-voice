#!/usr/bin/env bash
# One-command macOS / Linux teammate setup script.
# Usage: bash ./setup_teammate.sh <HUB_IP> [--full]
set -euo pipefail

HUB_IP="${1:-127.0.0.1}"
MODE="${2:-light}"

echo "[1/4] Creating Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate

echo "[2/4] Installing Python dependencies..."
pip install --upgrade pip
if [ "$MODE" = "--full" ]; then
  pip install -r requirements.txt
else
  pip install -r requirements-teammate.txt
fi

echo "[3/4] Writing .env and frontend/.env pointing to Clan Hub ($HUB_IP)..."
cat > .env <<EOF
OLLAMA_BASE_URL=http://${HUB_IP}:11434
OLLAMA_MODEL=llama3.1:8b
OLLAMA_VISION_MODEL=llava:latest
BACKEND_HOST=0.0.0.0
BACKEND_PORT=8000
NO_PROXY=localhost,127.0.0.1,${HUB_IP}
EOF

echo "VITE_API_TARGET=http://${HUB_IP}:8000" > frontend/.env

echo "[4/4] Installing frontend packages..."
if [ -f frontend/package.json ]; then (cd frontend && npm install); else echo "    No React frontend; the Lexi dashboard is served by python main.py --dashboard"; fi

echo "Setup complete! Run tests with: .venv/bin/pytest -q"
