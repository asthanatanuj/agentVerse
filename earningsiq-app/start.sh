#!/usr/bin/env bash
# EarningsIQ: installs dependencies (first run) and opens the web UI at http://127.0.0.1:8080
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
[ -d .venv ] || "$PY" -m venv .venv
. .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
python -m ui.server
