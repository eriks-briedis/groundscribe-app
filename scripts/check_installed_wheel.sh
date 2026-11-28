#!/usr/bin/env bash
# Prove the application works installed as a package, with no checkout around
# it: build the wheel, install it into a fresh environment, and from another
# directory migrate a database and serve.
#
#   scripts/check_installed_wheel.sh          serves on port 8099
#   PORT=8123 scripts/check_installed_wheel.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/.." && pwd)"
port="${PORT:-8099}"
work="$(mktemp -d)"
server=""

cleanup() {
  if [ -n "$server" ]; then
    kill "$server" 2>/dev/null || true
    wait "$server" 2>/dev/null || true
  fi
  rm -rf "$work"
}
trap cleanup EXIT

fail() {
  echo "FAILED: $1" >&2
  [ -f "$work/serve.log" ] && cat "$work/serve.log" >&2
  exit 1
}

uv build --quiet --out-dir "$work/dist" "$repo"
uv venv --quiet --python 3.12 "$work/venv"
# The versions in the lockfile, as constraints: what is tested is what the
# image and a checkout run, not whatever was released this morning.
uv export --quiet --project "$repo" --frozen --no-dev --no-emit-project --no-hashes \
  --output-file "$work/constraints.txt"
uv pip install --quiet --python "$work/venv/bin/python" \
  --constraint "$work/constraints.txt" "$work"/dist/*.whl
groundscribe="$work/venv/bin/groundscribe"

# Everything below runs outside the checkout, where nothing can be found by
# accident, and with a home of its own so no real data directory is touched.
mkdir "$work/elsewhere" "$work/home"
cd "$work/elsewhere"
export HOME="$work/home"
unset GROUNDSCRIBE_DATA_DIR GROUNDSCRIBE_DATABASE_URL GROUNDSCRIBE_BLOB_ROOT \
  GROUNDSCRIBE_KEY_ROOT GROUNDSCRIBE_PROMPTS_ROOT GROUNDSCRIBE_WEB_ROOT

"$work/venv/bin/python" - <<'PY' || fail "the installed package does not carry its migrations and prompts"
from groundscribe.paths import checkout_root, migrations_root, package_root, prompts_root

assert checkout_root() is None, "the installed package thinks it is a checkout"
for shipped in (migrations_root(), prompts_root()):
    assert package_root() in shipped.parents, f"{shipped} is outside the package"
assert (migrations_root() / "env.py").is_file()
assert any(prompts_root().glob("*/metadata.yaml"))
PY

GROUNDSCRIBE_DATA_DIR="$work/migrated" "$groundscribe" db upgrade \
  || fail "db upgrade did not run from another directory"
[ -f "$work/migrated/groundscribe.db" ] || fail "db upgrade did not create the database"

"$groundscribe" serve --port "$port" --data-dir "$work/data" >"$work/serve.log" 2>&1 &
server=$!

for _ in $(seq 1 50); do
  curl --silent --fail --output /dev/null "http://127.0.0.1:$port/health" && break
  kill -0 "$server" 2>/dev/null || fail "serve exited before it answered"
  sleep 0.2
done

status="$(curl --silent --fail "http://127.0.0.1:$port/api/auth/status")" \
  || fail "the API did not answer under /api"
case "$status" in
  '{"setup_required":true,"user":null,'*) ;;
  *) fail "unexpected status: $status" ;;
esac
no_docs="$(curl --silent --output /dev/null --write-out '%{http_code}' "http://127.0.0.1:$port/api/docs")"
[ "$no_docs" = 401 ] || fail "/api/docs answered $no_docs to a signed-out client, not 401"
( cd "$work/elsewhere" && ! "$groundscribe" contracts export >"$work/export.log" 2>&1 ) \
  || fail "contracts export wrote somewhere without being told where"
grep --quiet -- "--path" "$work/export.log" || fail "contracts export did not ask for --path"
[ -f "$work/data/groundscribe.db" ] || fail "serve did not create the database in --data-dir"
[ -f "$work/data/keys/secrets.key" ] || fail "serve did not create its key in --data-dir"
grep --quiet "GroundScribe is running at http://127.0.0.1:$port" "$work/serve.log" \
  || fail "serve did not say where it is running"
grep --quiet "create the administrator account" "$work/serve.log" \
  || fail "serve did not mention first-run setup"
[ -z "$(ls -A "$work/elsewhere")" ] || fail "serve wrote into the working directory"

kill "$server"
stopped=0
wait "$server" || stopped=$?
server=""
# The server shuts down, then ends by the signal it was sent: 128 + SIGTERM.
[ "$stopped" -eq 143 ] || fail "serve did not stop on SIGTERM (exit status $stopped)"
grep --quiet "Application shutdown complete" "$work/serve.log" \
  || fail "serve was stopped without shutting down"

echo "ok: the installed wheel migrates and serves from another directory"
