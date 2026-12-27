#!/usr/bin/env bash
# Install a built wheel in a clean environment and use it outside this checkout.
# Usage: scripts/check-package.sh dist/<name>.whl
set -euo pipefail

WHEEL="$(realpath "$1")"
WORK="$(mktemp -d)"
SERVER_PID=""
cleanup() {
    [[ -z "$SERVER_PID" ]] || kill "$SERVER_PID" 2>/dev/null || true
    rm -rf "$WORK"
}
trap cleanup EXIT

fail() { echo "✗ $*" >&2; exit 1; }

python3 -m venv "$WORK/venv"
PATH="$WORK/venv/bin:$PATH"
pip install -q "$WHEEL"

mkdir -p "$WORK/project/api"
cd "$WORK/project"
echo "flask" > api/requirements.txt
printf 'name: demo\nmodules:\n- {name: api, path: api}\n' > project.yml

echo "▸ command line"
controlplane --version
devops-control-plane --version > /dev/null
# Not `| grep -q`: it stops reading at the match, and the command fails on its next line
OUT="$(controlplane detect)" || fail "detect failed: $OUT"
grep -q "python-flask" <<< "$OUT" || fail "detect did not find the module"
echo "SECRET=1" > .env
controlplane vault lock .env -p "check-package-1" > /dev/null || fail "vault lock failed"

echo "▸ project with its own src folder"
mkdir src
echo "OWNER = 'project'" > src/app.py
python -c "from src.app import OWNER" || fail "the package hides the project's src folder"
rm -r src

echo "▸ dashboard without the web extra"
OUT="$(controlplane web 2>&1)" && fail "web started without Flask"
grep -q "devops-control-plane\[web\]" <<< "$OUT" || fail "no install hint: $OUT"

echo "▸ dashboard"
pip install -q "${WHEEL}[web]"
PORT="$(python -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')"
URL="http://127.0.0.1:$PORT"
wait_for_server() {
    for _ in $(seq 60); do
        curl -sf -o /dev/null "$URL/" && return
        sleep 0.5
    done
    cat server.log
    fail "dashboard did not answer"
}
controlplane web --port "$PORT" > server.log 2>&1 &
SERVER_PID=$!
wait_for_server
OUT="$(curl -sf "$URL/api/stacks")" || fail "stacks did not load"
grep -q "python-flask" <<< "$OUT" || fail "stack data is missing"

echo "▸ restart from the dashboard"
curl -sf -X POST -H "Content-Type: application/json" -d '{}' -o /dev/null "$URL/api/server/restart" \
    || fail "restart was refused"
for _ in $(seq 60); do
    [[ "$(grep -c "Web Admin" server.log)" -ge 2 ]] && break
    sleep 0.5
done
[[ "$(grep -c "Web Admin" server.log)" -ge 2 ]] || { cat server.log; fail "server did not restart"; }
wait_for_server

echo "✓ package works"
