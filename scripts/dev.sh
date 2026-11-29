#!/usr/bin/env bash
# Run the whole application for development: database migration, API with
# reload, background worker and the web app, stopped together with Ctrl-C.
#
#   scripts/dev.sh            API on 127.0.0.1:8000, web on 127.0.0.1:5173
#   API_PORT=8010 WEB_PORT=5183 scripts/dev.sh
#   HOST=0.0.0.0 scripts/dev.sh   reachable from other machines by IP address
#   HOST=0.0.0.0 ALLOWED_HOSTS=desk.local scripts/dev.sh   and by that name
set -euo pipefail

cd "$(dirname "$0")/.."

export API_PORT="${API_PORT:-8000}"
export WEB_PORT="${WEB_PORT:-5173}"
export HOST="${HOST:-127.0.0.1}"

if [ ! -d frontend/node_modules ]; then
  npm --prefix frontend install
fi

uv run groundscribe db upgrade

pids=()
stop() {
  trap - INT TERM EXIT
  # Written this way because bash before 4.4 treats an empty array as unset.
  kill ${pids[@]+"${pids[@]}"} 2>/dev/null || true
  wait 2>/dev/null || true
}
trap stop INT TERM EXIT

uv run uvicorn groundscribe.api.asgi:served_app --factory \
  --host "$HOST" --port "$API_PORT" --reload --reload-dir backend/src &
pids+=($!)

uv run groundscribe worker run &
pids+=($!)

npm --prefix frontend run dev &
pids+=($!)

echo "GroundScribe: http://$HOST:$WEB_PORT (API on port $API_PORT)"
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
