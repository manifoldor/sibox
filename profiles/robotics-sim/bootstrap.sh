#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
ENGINE="${SIBOX_SIM_ENGINE:-mujoco_mjx}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/robotics-sim}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$OUT_DIR" "$SIBOX_ROOT/sim_logs"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

echo "=== [1/5] Accelerator inspection (GPU / TPU) ==="
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=name,memory.total --format=csv,noheader
else
  echo "No NVIDIA GPU detected; checking TPU/JAX runtime..."
  ls -la /dev/accel* 2>/dev/null || true
fi

echo "=== [2/5] Installing Robotics Sim stack ($ENGINE, smoke=$SIBOX_SMOKE) ==="
PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/robotics-sim"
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

$PIP_CMD viser tensorboard jupyterlab numpy
if [[ "$SIBOX_SMOKE" != "1" ]]; then
  $PIP_CMD imageio imageio-ffmpeg
  case "$ENGINE" in
    mujoco_mjx) $PIP_CMD mujoco mujoco-mjx brax jax ;;
    genesis)    $PIP_CMD genesis-world ;;
    maniskill3) $PIP_CMD mani_skill ;;
    lerobot)    $PIP_CMD lerobot ;;
    *)          $PIP_CMD mujoco mujoco-mjx ;;
  esac
fi

echo "=== [3/5] Starting TensorBoard (:6006) & JupyterLab (:8888) ==="
if ! curl -sf "http://127.0.0.1:6006" >/dev/null 2>&1; then
  setsid nohup tensorboard --logdir "$SIBOX_ROOT/sim_logs" --host 127.0.0.1 --port 6006 \
    > "$SIBOX_ROOT/logs/tensorboard_sim.log" 2>&1 < /dev/null &
  record_pid "$!"
fi
if ! curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$SIBOX_ROOT" \
    > "$SIBOX_ROOT/logs/jupyter_sim.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

echo "=== [4/5] Starting Viser Web 3D Viewer (127.0.0.1:8080) ==="
cat <<'PY' > "$SIBOX_ROOT/logs/sibox_viser_sim.py"
import math, os, time
import viser

server = viser.ViserServer(host="127.0.0.1", port=8080)
server.scene.add_grid("/grid", width=6.0, height=6.0, cell_size=0.5)
server.scene.add_frame("/world", axes_length=0.6, axes_radius=0.025)

link1 = server.scene.add_frame("/arm/base", axes_length=0.35, axes_radius=0.02, position=(0.0, 0.0, 0.2))
ee = server.scene.add_icosphere("/arm/end_effector", radius=0.09, color=(26, 115, 232), position=(0.5, 0.0, 0.6))
server.scene.add_icosphere("/target", radius=0.07, color=(19, 115, 51), position=(0.6, 0.4, 0.45))

with server.gui.add_folder("Sibox Robotics Monitor"):
    server.gui.add_markdown(
        f"**Engine:** `{os.environ.get('SIBOX_SIM_ENGINE', 'mujoco_mjx')}`  \n"
        f"**Task:** `{os.environ.get('SIBOX_SIM_TASK', 'franka_reach')}`"
    )
    speed = server.gui.add_slider("Preview Speed", min=0.2, max=3.0, step=0.1, initial_value=1.0)

t = 0.0
while True:
    t += 0.05 * speed.value
    ee.position = (0.45 * math.cos(t), 0.45 * math.sin(t), 0.55 + 0.18 * math.sin(t * 2.0))
    link1.wxyz = (math.cos(t * 0.5), 0.0, 0.0, math.sin(t * 0.5))
    time.sleep(0.03)
PY

if ! curl -sf "http://127.0.0.1:8080" >/dev/null 2>&1; then
  setsid nohup python3 "$SIBOX_ROOT/logs/sibox_viser_sim.py" > "$SIBOX_ROOT/logs/viser_sim.log" 2>&1 < /dev/null &
  VISER_PID=$!
  record_pid "$VISER_PID"
  for _ in $(seq 1 45); do
    if curl -sf "http://127.0.0.1:8080" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$VISER_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done
fi

echo "=== [5/5] Robotics Sim Ready (:8080 Viser, :6006 TB, :8888 Jupyter) ==="
curl -sf "http://127.0.0.1:8080" >/dev/null 2>&1 && echo "Viser 3D Viewer healthy on 127.0.0.1:8080"
