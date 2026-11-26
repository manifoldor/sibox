#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
DIST_DIR="$ROOT_DIR/dist"
APP_DIR="$DIST_DIR/Sibox.app"
BUNDLE_RUNTIME="1"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --bundle-runtime)
      BUNDLE_RUNTIME="1"
      shift
      ;;
    --dev-link)
      BUNDLE_RUNTIME="0"
      shift
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 2
      ;;
  esac
done

rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

ICON_WORK="$(mktemp -d /tmp/sibox-icon-XXXXXX)"
trap 'rm -rf "$ICON_WORK"' EXIT
ICONSET_DIR="$ICON_WORK/Sibox.iconset"
mkdir -p "$ICONSET_DIR"
MASTER_PNG="$ICON_WORK/master_1024.png"

echo "[package] Rendering vector Sibox.icns..."
/usr/bin/swift "$SCRIPT_DIR/generate_icon.swift" "$MASTER_PNG"
for sz in 16 32 128 256 512; do
  sips -z "$sz" "$sz" "$MASTER_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}.png" >/dev/null
  double=$((sz * 2))
  sips -z "$double" "$double" "$MASTER_PNG" --out "$ICONSET_DIR/icon_${sz}x${sz}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET_DIR" -o "$APP_DIR/Contents/Resources/Sibox.icns"

echo "[package] Compiling Sibox.app menubar binary..."
/usr/bin/swiftc -O -framework Cocoa -framework WebKit "$ROOT_DIR/menubar/SiboxBar.swift" -o "$APP_DIR/Contents/MacOS/Sibox"
cp "$SCRIPT_DIR/Info.plist.template" "$APP_DIR/Contents/Info.plist"

if [[ "$BUNDLE_RUNTIME" == "1" ]]; then
  echo "[package] Embedding standalone runtime payload inside Sibox.app/Contents/Resources/runtime..."
  RUNTIME_DIR="$APP_DIR/Contents/Resources/runtime"
  mkdir -p "$RUNTIME_DIR/bin"
  for pkg in core providers studio mcp_server profiles; do
    rsync -a --exclude '__pycache__' --exclude '*.pyc' --exclude '.DS_Store' "$ROOT_DIR/$pkg" "$RUNTIME_DIR/"
  done
  cp "$ROOT_DIR/bin/sibox-mcp" "$RUNTIME_DIR/bin/"
  cp "$ROOT_DIR/sibox.sh" "$ROOT_DIR/menubar.sh" "$ROOT_DIR/pyproject.toml" "$ROOT_DIR/uv.lock" "$ROOT_DIR/LICENSE" "$ROOT_DIR/README.md" "$ROOT_DIR/README.zh-CN.md" "$RUNTIME_DIR/"
  chmod +x "$RUNTIME_DIR/sibox.sh" "$RUNTIME_DIR/menubar.sh" "$RUNTIME_DIR/bin/sibox-mcp" "$RUNTIME_DIR"/profiles/*/*.sh
else
  printf '%s\n' "$ROOT_DIR" > "$APP_DIR/Contents/Resources/sibox_root.txt"
fi

echo "[package] Applying ad-hoc codesign..."
codesign --force --deep --sign - "$APP_DIR"
codesign --verify --deep --strict "$APP_DIR"
echo "[package] Built & verified: $APP_DIR"
