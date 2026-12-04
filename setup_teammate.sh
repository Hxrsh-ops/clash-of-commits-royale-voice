#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if [ "${1:-}" = "--runtime" ]; then
    .venv/bin/python -m pip install -r requirements-runtime.txt
fi
.venv/bin/python -m pytest -q
echo 'Ready. Run: .venv/bin/python main.py'
