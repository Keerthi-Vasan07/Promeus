#!/usr/bin/env bash
# Linux/macOS equivalent of start.bat (both servers run detached; logs and pids in data/).
set -euo pipefail; cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] && [ -d frontend/node_modules ] || ./scripts/setup.sh
.venv/bin/python scripts/check_env.py --quick
start_bg() {                                       # start_bg <name> <command...>: detached, own process group, no inherited pipes
  local name=$1; shift
  if command -v setsid >/dev/null 2>&1; then setsid nohup "$@" > "data/$name.log" 2>&1 < /dev/null &
  else nohup "$@" > "data/$name.log" 2>&1 < /dev/null & fi
  echo $! > "data/$name.pid"
}
start_bg backend .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
start_bg frontend npm --prefix frontend run dev
for _ in $(seq 1 60); do curl -sf http://127.0.0.1:8000/api/health >/dev/null && break; sleep 1; done
curl -sf http://127.0.0.1:8000/api/health >/dev/null || { echo "[FAIL] backend did not start; see data/backend.log"; exit 1; }
echo "Dashboard: http://127.0.0.1:5173   API docs: http://127.0.0.1:8000/docs   (stop with ./scripts/stop.sh)"
