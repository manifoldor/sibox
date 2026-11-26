#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_PATH="$SCRIPT_DIR/bin/sibox-menubar"
SRC_PATH="$SCRIPT_DIR/menubar/SiboxBar.swift"

mkdir -p "$SCRIPT_DIR/bin"
if [[ ! -x "$BIN_PATH" || "$SRC_PATH" -nt "$BIN_PATH" ]]; then
  echo "[sibox-menubar] Compiling SiboxBar.swift..."
  /usr/bin/swiftc -O -framework Cocoa -framework WebKit -o "$BIN_PATH" "$SRC_PATH"
fi

if pgrep -f "$BIN_PATH" >/dev/null 2>&1; then
  echo "[sibox-menubar] SiboxBar already running."
  exit 0
fi

SIBOX_API_URL="${SIBOX_API_URL:-http://127.0.0.1:7870}" \
  nohup "$BIN_PATH" </dev/null >/dev/null 2>&1 &
echo "[sibox-menubar] Launched SiboxBar."
