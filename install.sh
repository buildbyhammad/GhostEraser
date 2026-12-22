#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d ".venv" ]; then
  echo "[+] Creating virtual environment in .venv..."
  python3 -m venv .venv
fi

PY="./.venv/bin/python"
echo "[+] Upgrading pip..."
"$PY" -m pip install --upgrade pip

echo "[+] Installing GhostEraser dependencies..."
"$PY" -m pip install -r requirements.txt

echo "[+] Verifying AI models..."
"$PY" -m ghosteraser.setup_models

echo ""
echo "GhostEraser is ready. Run: $PY -m ghosteraser.server"
