#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:${HOME}/.local/bin:${HOME}/.cargo/bin:${PATH}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PORT="7870"
HOST="127.0.0.1"
OPEN_BROWSER="1"
WITH_MENUBAR="0"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --port|-p)
      PORT="$2"
      shift 2
      ;;
    --host)
      HOST="$2"
      shift 2
      ;;
    --no-open)
      OPEN_BROWSER="0"
      shift
      ;;
    --with-menubar)
      WITH_MENUBAR="1"
      shift
      ;;
    -h|--help)
      echo "Usage: ./sibox.sh [--port 7870] [--host 127.0.0.1] [--no-open] [--with-menubar]"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -n "${SIBOX_VENV_DIR:-}" ]]; then
  VENV_DIR="$SIBOX_VENV_DIR"
elif [[ "$SCRIPT_DIR" == *.app/* || ! -w "$SCRIPT_DIR" ]]; then
  VENV_DIR="${HOME}/Library/Application Support/Sibox/venv"
else
  VENV_DIR="$SCRIPT_DIR/.venv"
fi

VENV_PY="$VENV_DIR/bin/python"
if [[ ! -x "$VENV_PY" ]]; then
  if ! command -v uv >/dev/null 2>&1; then
    echo "[sibox] Missing uv. Install with: brew install uv (or curl -LsSf https://astral.sh/uv/install.sh | sh)" >&2
    exit 1
  fi
  mkdir -p "$(dirname "$VENV_DIR")"
  echo "[sibox] Creating virtual environment at $VENV_DIR via uv sync..."
  UV_PROJECT_ENVIRONMENT="$VENV_DIR" uv sync --frozen --project "$SCRIPT_DIR" || UV_PROJECT_ENVIRONMENT="$VENV_DIR" uv sync --project "$SCRIPT_DIR"
fi

export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"

URL="http://${HOST}:${PORT}"
HEALTH_URL="${URL}/api/health"
LOCK_DIR="${TMPDIR:-/tmp}/sibox-start-${PORT}.lock"

_already_healthy() {
  command -v curl >/dev/null 2>&1 && curl -fsS --max-time 1 "$HEALTH_URL" >/dev/null 2>&1
}

if _already_healthy; then
  echo "[sibox] Sibox Studio already running at ${URL}"
  if [[ "$OPEN_BROWSER" == "1" ]] && command -v open >/dev/null 2>&1; then
    open "$URL"
  fi
  exit 0
fi

# Atomic startup lock prevents race between Sibox.app, sibox-mcp, and LaunchAgent
LOCK_ACQUIRED="0"
for _ in 1 2 3 4 5 6 7 8 9 10; do
  if mkdir "$LOCK_DIR" 2>/dev/null; then
    echo "$$" > "$LOCK_DIR/pid"
    LOCK_ACQUIRED="1"
    break
  fi
  if [[ -f "$LOCK_DIR/pid" ]]; then
    LOCK_PID="$(cat "$LOCK_DIR/pid" 2>/dev/null || true)"
    if [[ -n "$LOCK_PID" ]] && ! kill -0 "$LOCK_PID" 2>/dev/null; then
      rm -rf "$LOCK_DIR"
      continue
    fi
  fi
  sleep 0.3
  if _already_healthy; then
    echo "[sibox] Sibox Studio already running at ${URL}"
    exit 0
  fi
done

if [[ "$LOCK_ACQUIRED" == "1" ]]; then
  trap 'rm -rf "$LOCK_DIR"' EXIT INT TERM
fi

echo "[sibox] Starting Sibox Studio at ${URL} ..."

if [[ "$OPEN_BROWSER" == "1" ]] && command -v open >/dev/null 2>&1; then
  (sleep 1.4 && open "$URL") &
fi

if [[ "$WITH_MENUBAR" == "1" && -x "$SCRIPT_DIR/menubar.sh" ]]; then
  (sleep 1.6 && SIBOX_API_URL="$URL" "$SCRIPT_DIR/menubar.sh") || true
fi

if [[ "$LOCK_ACQUIRED" == "1" ]]; then
  rm -rf "$LOCK_DIR"
  trap - EXIT INT TERM
fi

cd "$SCRIPT_DIR"
exec "$VENV_PY" -m uvicorn studio.server:app --host "$HOST" --port "$PORT" --log-level warning
