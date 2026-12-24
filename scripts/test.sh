#!/usr/bin/env bash
# Linux/macOS equivalent of test.bat.
cd "$(dirname "$0")/.."; failed=0
.venv/bin/python -m pytest || failed=1
(cd frontend && npm test && npm run build) || failed=1
if command -v gcc >/dev/null; then .venv/bin/python embedded/tests/run_parity.py || failed=1; else echo "embedded C parity: SKIPPED (gcc not installed)"; fi
[ $failed = 0 ] && echo "ALL TESTS PASSED" || { echo "SOME TESTS FAILED"; exit 1; }
