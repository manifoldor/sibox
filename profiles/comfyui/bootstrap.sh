#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
SKIP_WEIGHTS="${SKIP_WEIGHTS:-0}"
MODEL_QUANT="${MODEL_QUANT:-int8_convrot}"
UPGRADE_TORCH_CU130="${UPGRADE_TORCH_CU130:-0}"
HF_TOKEN="${HF_TOKEN:-}"
COMFY_DIR="${COMFY_DIR:-$SIBOX_ROOT/ComfyUI}"
PORT="${COMFY_PORT:-8188}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

echo "=== [1/6] Environment check ==="
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader || true
df -h "$SIBOX_ROOT" || true

PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/comfyui"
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

python3 - <<'PY' || true
try:
    import torch
    print(f"torch={torch.__version__} cuda={torch.version.cuda} available={torch.cuda.is_available()}")
except Exception as exc:
    print("torch check:", exc)
PY

echo "=== [2/6] System packages (aria2, ffmpeg) ==="
MISSING_PKGS=()
command -v aria2c >/dev/null 2>&1 || MISSING_PKGS+=(aria2)
command -v ffmpeg >/dev/null 2>&1 || MISSING_PKGS+=(ffmpeg)
if [[ ${#MISSING_PKGS[@]} -gt 0 && "$(id -u)" == "0" ]]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq "${MISSING_PKGS[@]}"
fi
command -v aria2c >/dev/null 2>&1 && aria2c --version | head -n 1 || echo "aria2c missing (non-root fallback)"
command -v ffmpeg >/dev/null 2>&1 && ffmpeg -version | head -n 1 || echo "ffmpeg missing"

echo "=== [3/6] ComfyUI setup ==="
if [[ ! -d "$COMFY_DIR/.git" ]]; then
  git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
else
  echo "ComfyUI already exists at $COMFY_DIR"
fi

if [[ "$UPGRADE_TORCH_CU130" == "1" ]]; then
  echo "Installing PyTorch cu130..."
  $PIP_CMD --upgrade torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130
elif [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  python3 -c "import torch" >/dev/null 2>&1 || $PIP_CMD torch torchvision torchaudio
fi

REQ_FILTERED="/tmp/comfy_requirements_${USER:-root}.txt"
grep -viE '^(torch|torchvision|torchaudio)([<>=!~;[:space:]\[]|$)' "$COMFY_DIR/requirements.txt" > "$REQ_FILTERED"
$PIP_CMD -r "$REQ_FILTERED"

aria2_fetch() {
  local url="$1"
  local dest="$2"
  local dir
  local file
  dir="$(dirname "$dest")"
  file="$(basename "$dest")"
  mkdir -p "$dir"
  if [[ -s "$dest" && ! -f "${dest}.aria2" ]]; then
    echo "Exists: $dest"
    return 0
  fi
  if command -v aria2c >/dev/null 2>&1; then
    local args=(
      -x 16 -s 16 -k 1M -c
      --file-allocation=none
      --console-log-level=warn
      --summary-interval=10
      -d "$dir" -o "$file"
    )
    if [[ -n "$HF_TOKEN" && "$url" == *"huggingface.co"* ]]; then
      args+=(--header="Authorization: Bearer ${HF_TOKEN}")
    fi
    echo "Downloading -> $dest"
    aria2c "${args[@]}" "$url"
  else
    echo "Downloading via curl -> $dest"
    if [[ -n "$HF_TOKEN" && "$url" == *"huggingface.co"* ]]; then
      curl -fL -H "Authorization: Bearer ${HF_TOKEN}" "$url" -o "$dest"
    else
      curl -fL "$url" -o "$dest"
    fi
  fi
}

echo "=== [4/6] Model weights (quant=$MODEL_QUANT, skip=$SKIP_WEIGHTS, smoke=$SIBOX_SMOKE) ==="
if [[ "$SKIP_WEIGHTS" != "1" && "$SIBOX_SMOKE" != "1" ]]; then
  HF_BASE="https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main"
  case "$MODEL_QUANT" in
    int8_convrot)
      aria2_fetch "$HF_BASE/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors" \
        "$COMFY_DIR/models/diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors"
      aria2_fetch "$HF_BASE/vae/minimax_h3_video_vae_int8_convrot.safetensors" \
        "$COMFY_DIR/models/vae/minimax_h3_video_vae_int8_convrot.safetensors"
      ;;
    fp8_scaled)
      aria2_fetch "$HF_BASE/diffusion_models/minimax_h3_fl2va_pruned_fp8_scaled.safetensors" \
        "$COMFY_DIR/models/diffusion_models/minimax_h3_fl2va_pruned_fp8_scaled.safetensors"
      aria2_fetch "$HF_BASE/vae/minimax_h3_video_vae_fp16.safetensors" \
        "$COMFY_DIR/models/vae/minimax_h3_video_vae_fp16.safetensors"
      ;;
    *)
      echo "Unsupported MODEL_QUANT: $MODEL_QUANT" >&2
      exit 2
      ;;
  esac

  aria2_fetch "$HF_BASE/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors" \
    "$COMFY_DIR/models/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
  aria2_fetch "$HF_BASE/vae/minimax_h3_audio_vae_fp32.safetensors" \
    "$COMFY_DIR/models/vae/minimax_h3_audio_vae_fp32.safetensors"
  aria2_fetch "$HF_BASE/loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors" \
    "$COMFY_DIR/models/loras/minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"
  aria2_fetch "$HF_BASE/loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors" \
    "$COMFY_DIR/models/loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
  aria2_fetch "$HF_BASE/embeddings/minimaxh3_art_is_explosion.safetensors" \
    "$COMFY_DIR/models/embeddings/minimaxh3_art_is_explosion.safetensors"
  aria2_fetch "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth" \
    "$COMFY_DIR/models/upscale_models/RealESRGAN_x2plus.pth"
fi

echo "=== [5/6] Workflow templates ==="
WF_DIR="$COMFY_DIR/user/default/workflows"
mkdir -p "$WF_DIR"
WF_BASE="https://raw.githubusercontent.com/Comfy-Org/workflow_templates/main/templates"
for wf in \
  video_minimax_h3_t2v.json \
  video_minimax_h3_i2v.json \
  video_minimax_h3_i2v_continuation.json; do
  if [[ ! -s "$WF_DIR/$wf" ]]; then
    curl -fsSL "$WF_BASE/$wf" -o "$WF_DIR/$wf" || true
  fi
done

echo "=== [6/6] Starting ComfyUI on 127.0.0.1:$PORT ==="
mkdir -p "$COMFY_DIR/output"
if curl -sf "http://127.0.0.1:${PORT}/system_stats" >/dev/null 2>&1; then
  echo "ComfyUI already listening on 127.0.0.1:${PORT}"
else
  setsid nohup python3 "$COMFY_DIR/main.py" --listen 127.0.0.1 --port "$PORT" \
    > "$SIBOX_ROOT/logs/comfyui.log" 2>&1 < /dev/null &
  COMFY_PID=$!
  record_pid "$COMFY_PID"
  for _ in $(seq 1 90); do
    if curl -sf "http://127.0.0.1:${PORT}/system_stats" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$COMFY_PID" 2>/dev/null; then
      break
    fi
    sleep 2
  done
fi

if ! curl -sf "http://127.0.0.1:${PORT}/system_stats" > "$SIBOX_ROOT/logs/comfy_stats.json"; then
  echo "ERROR: ComfyUI failed to become ready within 180s. Last log lines:" >&2
  tail -n 60 "$SIBOX_ROOT/logs/comfyui.log" >&2 || true
  exit 1
fi
cat "$SIBOX_ROOT/logs/comfy_stats.json"
df -h "$SIBOX_ROOT" || true
