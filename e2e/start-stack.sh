#!/usr/bin/env bash
# Run the real application for browser tests: a fresh database in a temporary
# directory, the API and the web app, on ports kept for this purpose.
#
#   e2e/start-stack.sh        web on 127.0.0.1:5185, API on 127.0.0.1:8041
#
# Everything is stopped, and the temporary directory removed, when the script
# is interrupted or terminated.
set -euo pipefail

cd "$(dirname "$0")/.."

export API_PORT=8041
export WEB_PORT=5185
export HOST=127.0.0.1

data="$(mktemp -d "${TMPDIR:-/tmp}/groundscribe-e2e.XXXXXX")"
export GROUNDSCRIBE_DATABASE_URL="sqlite+pysqlite:///$data/groundscribe.db"
export GROUNDSCRIBE_BLOB_ROOT="$data/blobs"
export GROUNDSCRIBE_KEY_ROOT="$data/keys"

pids=()
stop() {
  trap - INT TERM EXIT
  # Written this way because bash before 4.4 treats an empty array as unset.
  kill ${pids[@]+"${pids[@]}"} 2>/dev/null || true
  wait 2>/dev/null || true
  rm -rf "$data"
}
trap stop INT TERM EXIT

uv run groundscribe db upgrade

uv run uvicorn groundscribe.api.asgi:served_app --factory --host "$HOST" --port "$API_PORT" &
pids+=($!)

# Background jobs, such as reading an uploaded source, need the worker.
uv run groundscribe worker run &
pids+=($!)

# Vite itself rather than `npm run dev`: stopping npm would leave Vite running.
(cd frontend && exec node node_modules/vite/bin/vite.js) &
pids+=($!)

# Until any of them ends. A loop rather than `wait -n`, which the bash 3.2
# that macOS ships does not have.
running() {
  for pid in "${pids[@]}"; do
    kill -0 "$pid" 2>/dev/null || return 1
  done
}
while running; do
  sleep 1
done
