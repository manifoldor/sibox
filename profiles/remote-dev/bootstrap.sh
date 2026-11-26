#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
STACK="${SIBOX_DEV_STACK:-cuda_pytorch}"
WORKSPACE="${SIBOX_WORKSPACE_DIR:-$SIBOX_ROOT/workspace}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/remote-dev}"

if [[ "$WORKSPACE" == "/content/"* && "$SIBOX_ROOT" != "/content" ]]; then
  WORKSPACE="$SIBOX_ROOT/${WORKSPACE#/content/}"
fi

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$WORKSPACE" "$OUT_DIR"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

echo "=== [1/4] Accelerator & Host Info ==="
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi >/dev/null 2>&1; then
  nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader
else
  ls -la /dev/accel* 2>/dev/null || echo "CPU/TPU environment"
fi
df -h "$SIBOX_ROOT" || true

echo "=== [2/4] Installing developer toolchain ($STACK, smoke=$SIBOX_SMOKE) ==="
MISSING=()
command -v tmux >/dev/null 2>&1 || MISSING+=(tmux)
command -v rg >/dev/null 2>&1 || MISSING+=(ripgrep)
command -v htop >/dev/null 2>&1 || MISSING+=(htop)
if [[ ${#MISSING[@]} -gt 0 && "$(id -u)" == "0" ]]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq "${MISSING[@]}" || true
fi

PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/remote-dev"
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

$PIP_CMD jupyterlab
if [[ "$STACK" == "jax_tpu" && "$SIBOX_SMOKE" != "1" ]]; then
  $PIP_CMD jax flax optax
fi

echo "=== [3/4] Starting JupyterLab on 127.0.0.1:8888 ==="
if curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  echo "JupyterLab already running on 127.0.0.1:8888"
else
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$WORKSPACE" \
    > "$SIBOX_ROOT/logs/jupyter_dev.log" 2>&1 < /dev/null &
  JUP_PID=$!
  record_pid "$JUP_PID"
  for _ in $(seq 1 45); do
    if curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$JUP_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done
fi

echo "=== [4/4] Remote Dev Sandbox Ready ==="
curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1 && echo "JupyterLab healthy on :8888 (workspace=$WORKSPACE)"
