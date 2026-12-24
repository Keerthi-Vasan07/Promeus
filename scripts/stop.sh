#!/usr/bin/env bash
cd "$(dirname "$0")/.."
for f in data/backend.pid data/frontend.pid; do
  if [ -f "$f" ]; then pid=$(cat "$f"); kill -- "-$pid" 2>/dev/null || kill "$pid" 2>/dev/null || true; rm -f "$f"; fi
done
echo "PROMEUS stopped."
