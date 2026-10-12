#!/usr/bin/env bash
set -euo pipefail
TASK_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
exec "$TASK_ROOT/backend/.venv/bin/python" "$TASK_ROOT/scripts/browser_e2e.py" "$@"
