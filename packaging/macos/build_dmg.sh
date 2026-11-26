#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
APP_DIR="$DIST_DIR/Sibox.app"
DMG_PATH="$DIST_DIR/Sibox-1.0.0-macos.dmg"
STAGE_DIR="$DIST_DIR/dmg_stage"

"$SCRIPT_DIR/build_app.sh" "$@"

rm -rf "$STAGE_DIR" "$DMG_PATH"
mkdir -p "$STAGE_DIR"
cp -R "$APP_DIR" "$STAGE_DIR/"
ln -s /Applications "$STAGE_DIR/Applications"

cat > "$STAGE_DIR/README.txt" <<'TXT'
Sibox 1.0.0 for macOS (MIT Open Source)
https://github.com/manifoldor/sibox
========================================

1. Drag Sibox.app into Applications.
2. Prerequisite: install uv if not already present:
     brew install uv
   On first launch, Sibox.app creates its isolated Python venv at:
     ~/Library/Application Support/Sibox/venv
   and opens http://127.0.0.1:7870.
3. First-launch macOS Gatekeeper notice (ad-hoc signed open-source build):
   If macOS warns that the developer cannot be verified, Right-Click Sibox.app -> Open,
   or run in Terminal:
     xattr -dr com.apple.quarantine /Applications/Sibox.app
4. Optional CLI / MCP quickstart:
     uv tool install git+https://github.com/manifoldor/sibox.git
     sibox doctor
     sibox mcp install --client antigravity
TXT

echo "[package] Creating compressed DMG: $DMG_PATH ..."
hdiutil create \
  -volname "Sibox 1.0.0" \
  -srcfolder "$STAGE_DIR" \
  -ov \
  -format UDZO \
  "$DMG_PATH" >/dev/null

rm -rf "$STAGE_DIR"
shasum -a 256 "$DMG_PATH"
echo "[package] Built DMG cleanly: $DMG_PATH"
