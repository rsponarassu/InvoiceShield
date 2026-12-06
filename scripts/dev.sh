#!/usr/bin/env bash
set -euo pipefail

if [[ ! -x .venv/bin/uvicorn || ! -d frontend/node_modules ]]; then
  echo "Dependencies are missing. Run 'make setup' first." >&2
  exit 1
fi

api_pid=""
web_pid=""
cleanup() {
  [[ -z "$api_pid" ]] || kill "$api_pid" 2>/dev/null || true
  [[ -z "$web_pid" ]] || kill "$web_pid" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

.venv/bin/uvicorn app.main:app --app-dir backend --reload --host 0.0.0.0 --port 8000 &
api_pid=$!
(cd frontend && pnpm dev --host 0.0.0.0 --port 3000) &
web_pid=$!
wait -n "$api_pid" "$web_pid"
