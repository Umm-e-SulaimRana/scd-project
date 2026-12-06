#!/usr/bin/env bash
set -euo pipefail
mkdir -p runtime
export KB_DATABASE="${KB_DATABASE:-$PWD/runtime/kb.sqlite3}"
export APP_DATABASE="${APP_DATABASE:-$PWD/runtime/accounts.sqlite3}"
export TRACE_DATABASE="${TRACE_DATABASE:-$PWD/runtime/trace.sqlite3}"
pids=()
start() {
  python -m uvicorn "services.$1.main:app" --port "$2" > "runtime/$1.log" 2>&1 &
  pids+=("$!")
}
trap 'kill "${pids[@]}" 2>/dev/null || true' EXIT
start tools 8005
start scouts 8004
start kb 8006
start agentops 8013
start gateway 8000
printf 'Gateway http://127.0.0.1:8000 | Dashboard http://127.0.0.1:8013/dashboard\n'
wait -n "${pids[@]}"
