#!/usr/bin/env bash
# Starts the SEZLink backend and frontend together on localhost.
#
#   ./dev.sh                                        backend on 8042, frontend on 3000
#   SEZLINK_BACKEND_PORT=9000 PORT=3001 ./dev.sh    other ports
#
# Ctrl+C stops both. Needs backend/.venv and frontend/node_modules (see README.md).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="$ROOT/backend/.venv/bin/python"
NEXT="$ROOT/frontend/node_modules/.bin/next"
BACKEND_PORT="${SEZLINK_BACKEND_PORT:-8042}"
FRONTEND_PORT="${PORT:-3000}"

say() { printf '\n  %s\n' "$1"; }
fail() { say "$1" >&2; exit 1; }

[ -x "$PY" ] || fail "Backend is not installed. Run: cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
[ -x "$NEXT" ] || fail "Frontend is not installed. Run: cd frontend && npm install"

# True when something already answers on 127.0.0.1 for that port.
listening() {
  "$PY" - "$1" <<'EOF'
import socket
import sys

s = socket.socket()
s.settimeout(0.5)
sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)
EOF
}

for name in backend frontend; do
  if [ "$name" = backend ]; then port="$BACKEND_PORT"; var=SEZLINK_BACKEND_PORT; else port="$FRONTEND_PORT"; var=PORT; fi
  if listening "$port"; then
    fail "Port $port is already in use, so the $name cannot start.
    See what holds it:      lsof -nP -iTCP:$port -sTCP:LISTEN
    Stop that program, or choose another port:   $var=<port> ./dev.sh"
  fi
done

cd "$ROOT/backend"
# Idle connections are kept for five minutes. The web server reuses its connection to the API, and with the default
# five seconds a request that arrived as the API was closing an idle one was reset and shown as an error.
"$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "$BACKEND_PORT" --reload --reload-dir app --timeout-keep-alive 300 &
BACKEND_PID=$!

cd "$ROOT/frontend"
BACKEND_INTERNAL_URL="http://127.0.0.1:$BACKEND_PORT" "$NEXT" dev --hostname 127.0.0.1 --port "$FRONTEND_PORT" &
FRONTEND_PID=$!

stop() {
  trap - INT TERM EXIT
  kill "$FRONTEND_PID" "$BACKEND_PID" 2>/dev/null || true
  # next and uvicorn each start helper processes; anything still holding a port goes too.
  for port in "$FRONTEND_PORT" "$BACKEND_PORT"; do
    for pid in $(lsof -t -nP -iTCP:"$port" -sTCP:LISTEN 2>/dev/null); do kill "$pid" 2>/dev/null || true; done
  done
  wait 2>/dev/null || true
}
trap 'stop; say "SEZLink stopped."; exit 0' INT TERM
trap 'stop' EXIT

for _ in $(seq 1 60); do
  if listening "$BACKEND_PORT" && listening "$FRONTEND_PORT"; then break; fi
  if ! kill -0 "$BACKEND_PID" 2>/dev/null || ! kill -0 "$FRONTEND_PID" 2>/dev/null; then
    fail "A server stopped while starting. The cause is in the output above."
  fi
  sleep 1
done

say "SEZLink is running.
    Landing     http://localhost:$FRONTEND_PORT
    Workspace   http://localhost:$FRONTEND_PORT/overview
    API docs    http://127.0.0.1:$BACKEND_PORT/docs
  Press Ctrl+C to stop both servers."

while kill -0 "$BACKEND_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do sleep 1; done
fail "A server stopped. The cause is in the output above."
