#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/ComfyUI/output}"
WF_DIR="$SIBOX_ROOT/ComfyUI/user/default/workflows"
mkdir -p "$OUT_DIR"

echo "=== ComfyUI Headless Batch Queue Ready Check ==="
curl -sf "http://127.0.0.1:8188/system_stats" | head -c 600
echo ""
ls -lh "$WF_DIR" || true
ls -lh "$OUT_DIR" || true
