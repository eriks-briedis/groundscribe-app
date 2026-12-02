#!/usr/bin/env bash
# Retakes the README screenshots from the real application, with a fake model and invented demo material.
#
#   e2e/readme-screenshots/run.sh [output directory]      default: docs/images
#
# Starts what start-stack.sh starts (a fresh database in a temporary directory, the API, the worker and the
# web app) on ports of its own, so that it can run beside the e2e suite, plus the fake model endpoint of
# fake-model.mjs. Everything is stopped and the temporary directory removed when it ends. Needs the same
# set-up as the e2e suite (see docs/development.md). Images are compressed without loss when Pillow is installed.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
cd "$here/../.."

out="${1:-docs/images}"
export API_PORT=8043
export WEB_PORT=5187
export HOST=127.0.0.1
fake_port=8079

data="$(mktemp -d "${TMPDIR:-/tmp}/groundscribe-shots.XXXXXX")"
export GROUNDSCRIBE_DATABASE_URL="sqlite+pysqlite:///$data/groundscribe.db"
export GROUNDSCRIBE_BLOB_ROOT="$data/blobs"
export GROUNDSCRIBE_KEY_ROOT="$data/keys"

pids=()
stop() {
  trap - INT TERM EXIT
  kill ${pids[@]+"${pids[@]}"} 2>/dev/null || true
  wait 2>/dev/null || true
  rm -rf "$data"
}
trap stop INT TERM EXIT

uv run groundscribe db upgrade
uv run uvicorn groundscribe.api.asgi:served_app --factory --host "$HOST" --port "$API_PORT" >/dev/null 2>&1 &
pids+=($!)
uv run groundscribe worker run >/dev/null 2>&1 &
pids+=($!)
(cd frontend && exec node node_modules/vite/bin/vite.js >/dev/null 2>&1) &
pids+=($!)
node "$here/fake-model.mjs" "$fake_port" >/dev/null &
pids+=($!)

for _ in $(seq 1 120); do
  curl --silent --fail "http://$HOST:$WEB_PORT/api/health" >/dev/null 2>&1 && break
  sleep 1
done
curl --silent --fail "http://$HOST:$WEB_PORT/api/health" >/dev/null

node "$here/shoot.mjs" "http://$HOST:$WEB_PORT" "$fake_port" "$out"

python3 - "$out" <<'PY' || true
import pathlib, sys
try:
    from PIL import Image
except ImportError:
    sys.exit(0)
for path in sorted(pathlib.Path(sys.argv[1]).glob("*.png")):
    with Image.open(path) as image:
        image.load()
        image.save(path, optimize=True)
PY
