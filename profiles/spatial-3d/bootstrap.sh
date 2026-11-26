#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
PIPELINE="${SIBOX_3D_PIPELINE:-gsplat}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/spatial-3d}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$OUT_DIR"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

echo "=== [1/4] Environment check ==="
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader || true
df -h "$SIBOX_ROOT" || true

echo "=== [2/4] Installing Spatial 3D stack ($PIPELINE, smoke=$SIBOX_SMOKE) ==="
PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/spatial-3d"
  if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    command -v uv >/dev/null 2>&1 && uv venv "$VENV_DIR" || python3 -m venv "$VENV_DIR"
  fi
  export PATH="$VENV_DIR/bin:$PATH"
  if command -v uv >/dev/null 2>&1; then
    PIP_CMD="uv pip install --python $VENV_DIR/bin/python -q"
  else
    PIP_CMD="$VENV_DIR/bin/python -m pip install -q"
  fi
elif command -v uv >/dev/null 2>&1; then
  PIP_CMD="uv pip install --system -q"
fi
SIBOX_PINNED_DEPS="${SIBOX_PINNED_DEPS:-1}"
SIBOX_CONSTRAINTS_FILE="${SIBOX_CONSTRAINTS_FILE:-}"
if [[ "$SIBOX_PINNED_DEPS" == "1" && -n "$SIBOX_CONSTRAINTS_FILE" && -f "$SIBOX_CONSTRAINTS_FILE" ]]; then
  PIP_CMD="$PIP_CMD -c $SIBOX_CONSTRAINTS_FILE"
fi

$PIP_CMD viser trimesh gradio numpy pillow jupyterlab
if [[ "$SIBOX_SMOKE" != "1" ]]; then
  $PIP_CMD imageio imageio-ffmpeg
  case "$PIPELINE" in
    gsplat)            $PIP_CMD gsplat || true ;;
    trellis|hunyuan3d) $PIP_CMD diffusers transformers accelerate safetensors || true ;;
  esac
fi

echo "=== [3/4] Starting Jupyter (:8888), Viser 3D (:7007) & WebUI (:7862) ==="
if ! curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$SIBOX_ROOT" \
    > "$SIBOX_ROOT/logs/jupyter_3d.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

cat <<'PY' > "$SIBOX_ROOT/logs/sibox_viser_3d.py"
import time
import numpy as np
import viser

server = viser.ViserServer(host="127.0.0.1", port=7007)
server.scene.add_grid("/grid", width=4.0, height=4.0, cell_size=0.25)

n = 2500
theta = np.linspace(0, 12 * np.pi, n)
r = 0.65 + 0.15 * np.sin(theta * 3)
pts = np.stack([r * np.cos(theta), r * np.sin(theta), np.linspace(0.05, 1.4, n)], axis=-1).astype(np.float32)
cols = np.zeros((n, 3), dtype=np.uint8)
cols[:, 0] = (40 + 180 * np.linspace(0, 1, n)).astype(np.uint8)
cols[:, 1] = 115
cols[:, 2] = 232

server.scene.add_point_cloud("/preview/splats", points=pts, colors=cols, point_size=0.018)
while True:
    time.sleep(1.0)
PY

if ! curl -sf "http://127.0.0.1:7007" >/dev/null 2>&1; then
  setsid nohup python3 "$SIBOX_ROOT/logs/sibox_viser_3d.py" > "$SIBOX_ROOT/logs/viser_3d.log" 2>&1 < /dev/null &
  V3D_PID=$!
  record_pid "$V3D_PID"
  for _ in $(seq 1 30); do
    if curl -sf "http://127.0.0.1:7007" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$V3D_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done
fi

cat <<'PY' > "$SIBOX_ROOT/logs/sibox_3d_ui.py"
import os
from pathlib import Path
import trimesh
import gradio as gr

OUT_DIR = Path(os.environ.get("SIBOX_OUTPUT_DIR", "/content/sibox_outputs/spatial-3d"))
OUT_DIR.mkdir(parents=True, exist_ok=True)

def export_sample_glb():
    mesh = trimesh.creation.icosphere(subdivisions=3, radius=0.8)
    out = OUT_DIR / "sample_spatial_asset.glb"
    mesh.export(str(out))
    return f"已导出 3D 测试资产：{out}"

with gr.Blocks(title="Sibox Spatial 3D") as demo:
    gr.Markdown(f"## Sibox 3D 重建与生成控制台\nViser 3D Viewer 已监听 `:7007`，产物输出目录：`{OUT_DIR}`")
    btn = gr.Button("生成测试 .glb Mesh 到产物目录", variant="primary")
    status = gr.Textbox(label="状态")
    btn.click(export_sample_glb, outputs=status)

demo.launch(server_name="127.0.0.1", server_port=7862, quiet=True)
PY

if ! curl -sf "http://127.0.0.1:7862" >/dev/null 2>&1; then
  setsid nohup python3 "$SIBOX_ROOT/logs/sibox_3d_ui.py" > "$SIBOX_ROOT/logs/spatial3d_ui.log" 2>&1 < /dev/null &
  record_pid "$!"
  sleep 2
fi

echo "=== [4/4] Spatial 3D Ready (:7007 Viser, :7862 WebUI) ==="
curl -sf "http://127.0.0.1:7007" >/dev/null 2>&1 && echo "3D Viewer healthy on 127.0.0.1:7007"
