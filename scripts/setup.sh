#!/usr/bin/env bash
# Linux/macOS equivalent of setup.bat.   ./scripts/setup.sh [--lite]
set -euo pipefail; cd "$(dirname "$0")/.."
command -v python3 >/dev/null || { echo "[FAIL] python3 not found"; exit 1; }; command -v node >/dev/null || { echo "[FAIL] node not found"; exit 1; }
python3 -c 'import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)' || { echo "[FAIL] Python 3.10+ required"; exit 1; }
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q --upgrade pip && .venv/bin/python -m pip install -q -r requirements.txt
[ "${1:-}" = "--lite" ] || .venv/bin/python -m pip install -q -r requirements-ml.txt || echo "[WARN] sentence-transformers not installed; lexical fallback will be used"
[ -f .env ] || { cp .env.example .env; echo "created .env"; }
(cd frontend && npm install --no-audit --no-fund --loglevel=error)
.venv/bin/python -m backend.cli init-db
command -v ollama >/dev/null || echo "[WARN] Ollama not installed (https://ollama.com/download); set FEEDBACK_BACKEND=offline_demo to explore without it"
.venv/bin/python scripts/check_env.py --quick; echo "Setup finished. Next: ./scripts/start.sh"
