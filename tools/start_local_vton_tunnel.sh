#!/usr/bin/env bash
# Opens the PC try-on engine (tools/local_vton_service.py, port 8900) to a server that is not on this PC, through Cloudflare Tunnel.
# See docs/EXTERNAL_DEPLOYMENT_GUIDE.md. Linux / macOS / WSL.
#
#   ./tools/start_local_vton_tunnel.sh --python /path/to/fashn-vton-1.5/.venv/bin/python --weights-dir /path/to/fashn-vton-1.5/weights
#   ./tools/start_local_vton_tunnel.sh --no-engine          # the engine is already running (same token as before)
#
# What it does, in order:
#   1. makes a random token for the engine (VTON_SERVICE_TOKEN, or a new one) and prints it — the server needs that same value;
#   2. starts the engine with --host 127.0.0.1 and that token (unless --no-engine), waits for /health;
#   3. starts a Cloudflare quick tunnel to http://127.0.0.1:8900 and prints the https address it got.
# Then, on the server (Render/Railway env): LOCAL_VTON_BASE_URL = the https address, LOCAL_VTON_TOKEN = the token, PROVIDER_MODE = fashn or
# local_vton depending on where the try-on should run.
#
# The tunnel is open to the internet: the token is what keeps strangers out, so keep it and do not also open the port in the firewall. A quick
# tunnel address changes every time this script starts; a named tunnel (cloudflared tunnel create) keeps one address if you need that.
set -euo pipefail

PORT=8900
HOST_ADDR=http://127.0.0.1:$PORT
PYTHON=${VTON_PYTHON:-python}
WEIGHTS_DIR=${VTON_WEIGHTS_DIR:-./weights}
RUN_ENGINE=1
ENGINE_LOG=${TMPDIR:-/tmp}/local_vton_service.log
HERE=$(cd "$(dirname "$0")" && pwd)

while [ $# -gt 0 ]; do
  case "$1" in
    --python) PYTHON=$2; shift 2 ;;
    --weights-dir) WEIGHTS_DIR=$2; shift 2 ;;
    --port) PORT=$2; HOST_ADDR=http://127.0.0.1:$PORT; shift 2 ;;
    --no-engine) RUN_ENGINE=0; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

command -v cloudflared >/dev/null 2>&1 || {
  echo "cloudflared is not installed. Install it first:" >&2
  echo "  https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/" >&2
  echo "  macOS: brew install cloudflared   |   Debian/Ubuntu: see the .deb on that page   |   Windows: use start_local_vton_tunnel.ps1" >&2
  exit 1
}

TOKEN=${VTON_SERVICE_TOKEN:-}
if [ -z "$TOKEN" ]; then
  TOKEN=$("$PYTHON" -c 'import secrets; print(secrets.token_hex(24))' 2>/dev/null || openssl rand -hex 24)
fi
export VTON_SERVICE_TOKEN=$TOKEN
echo "engine token (put this into the server's LOCAL_VTON_TOKEN): $TOKEN"

ENGINE_PID=""
cleanup() { [ -n "$ENGINE_PID" ] && kill "$ENGINE_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

if [ "$RUN_ENGINE" = "1" ]; then
  echo "starting the engine: $PYTHON $HERE/local_vton_service.py --host 127.0.0.1 --port $PORT --weights-dir $WEIGHTS_DIR"
  "$PYTHON" "$HERE/local_vton_service.py" --host 127.0.0.1 --port "$PORT" --weights-dir "$WEIGHTS_DIR" >"$ENGINE_LOG" 2>&1 &
  ENGINE_PID=$!
  for _ in $(seq 1 90); do
    if "$PYTHON" - "$HOST_ADDR" <<'PY' >/dev/null 2>&1
import sys, urllib.request
urllib.request.urlopen(sys.argv[1] + "/health", timeout=2)
PY
    then break; fi
    kill -0 "$ENGINE_PID" 2>/dev/null || { echo "the engine stopped. Last lines of $ENGINE_LOG:" >&2; tail -20 "$ENGINE_LOG" >&2; exit 1; }
    sleep 2
  done
  echo "engine is up on $HOST_ADDR (log: $ENGINE_LOG)"
else
  echo "not starting the engine (--no-engine): expecting it on $HOST_ADDR with this token"
fi

echo
echo "starting the tunnel. The engine must keep answering only this token; leave this window open while you use the site."
cloudflared tunnel --url "$HOST_ADDR" 2>&1 | tee /dev/stderr | while IFS= read -r line; do
  case "$line" in
    *trycloudflare.com*)
      url=$(printf '%s' "$line" | grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' | head -1)
      if [ -n "${url:-}" ]; then
        cat <<INFO

  tunnel address: $url
  on the server (Render/Railway env):
    LOCAL_VTON_BASE_URL=$url
    LOCAL_VTON_TOKEN=$TOKEN
INFO
      fi
      ;;
  esac
done
