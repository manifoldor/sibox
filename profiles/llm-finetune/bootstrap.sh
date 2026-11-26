#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
FRAMEWORK="${SIBOX_FT_FRAMEWORK:-llamafactory_unsloth}"
HF_TOKEN="${HF_TOKEN:-}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/llm-finetune}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$OUT_DIR" "$SIBOX_ROOT/ft_logs"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

export HF_HUB_ENABLE_HF_TRANSFER=1
if [[ -n "$HF_TOKEN" ]]; then
  export HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"
fi

echo "=== [1/5] Hardware inspection ==="
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader || true
df -h "$SIBOX_ROOT" || true

echo "=== [2/5] Installing fine-tuning dependencies ($FRAMEWORK, smoke=$SIBOX_SMOKE) ==="
PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/llm-finetune"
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

$PIP_CMD tensorboard jupyterlab
if [[ "$SIBOX_SMOKE" != "1" ]]; then
  if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
    python3 -c "import torch" >/dev/null 2>&1 || $PIP_CMD torch
  fi
  $PIP_CMD huggingface_hub hf_transfer peft bitsandbytes datasets accelerate trl
  if [[ "$FRAMEWORK" == "llamafactory_unsloth" ]]; then
    if [[ ! -d "$SIBOX_ROOT/LLaMA-Factory/.git" ]]; then
      git clone --depth 1 https://github.com/hiyouga/LLaMA-Factory.git "$SIBOX_ROOT/LLaMA-Factory"
    fi
    $PIP_CMD -e "$SIBOX_ROOT/LLaMA-Factory[metrics]" || $PIP_CMD llamafactory
    $PIP_CMD unsloth || true
  elif [[ "$FRAMEWORK" == "unsloth" ]]; then
    $PIP_CMD unsloth
  fi
fi

echo "=== [3/5] Starting TensorBoard (:6006) & JupyterLab (:8888) ==="
if ! curl -sf "http://127.0.0.1:6006" >/dev/null 2>&1; then
  setsid nohup tensorboard --logdir "$SIBOX_ROOT/ft_logs" --host 127.0.0.1 --port 6006 \
    > "$SIBOX_ROOT/logs/tensorboard_ft.log" 2>&1 < /dev/null &
  record_pid "$!"
fi
if ! curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$SIBOX_ROOT" \
    > "$SIBOX_ROOT/logs/jupyter_ft.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

echo "=== [4/5] Starting Fine-tuning WebUI on remote 127.0.0.1:7860 (local :7865) ==="
if curl -sf "http://127.0.0.1:7860" >/dev/null 2>&1; then
  echo "Fine-tuning WebUI already listening on 127.0.0.1:7860"
elif [[ "$SIBOX_SMOKE" != "1" && -d "$SIBOX_ROOT/LLaMA-Factory" ]]; then
  setsid nohup env GRADIO_SERVER_NAME=127.0.0.1 GRADIO_SERVER_PORT=7860 \
    llamafactory-cli webui \
    > "$SIBOX_ROOT/logs/llamafactory_webui.log" 2>&1 < /dev/null &
  FT_PID=$!
  record_pid "$FT_PID"
  for _ in $(seq 1 90); do
    if curl -sf "http://127.0.0.1:7860" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$FT_PID" 2>/dev/null; then
      break
    fi
    sleep 2
  done
else
  $PIP_CMD gradio
  cat <<'PY' > "$SIBOX_ROOT/logs/sibox_ft_ui.py"
import gradio as gr, os
def info():
    return f"Active OUT_DIR: {os.environ.get('SIBOX_OUTPUT_DIR', '')}"
with gr.Blocks(title="Sibox Fine-tune Monitor") as demo:
    gr.Markdown("## Sibox 微调工作台已就绪\n使用 JupyterLab (:8888) 或批处理脚本执行微调。")
    gr.Textbox(value=info(), label="Checkpoint 输出目录")
demo.launch(server_name="127.0.0.1", server_port=7860, quiet=True)
PY
  setsid nohup python3 "$SIBOX_ROOT/logs/sibox_ft_ui.py" > "$SIBOX_ROOT/logs/llamafactory_webui.log" 2>&1 < /dev/null &
  record_pid "$!"
  sleep 3
fi

echo "=== [5/5] Ready ==="
curl -sf "http://127.0.0.1:7860" >/dev/null 2>&1 && echo "WebUI healthy on remote :7860" || tail -n 30 "$SIBOX_ROOT/logs/llamafactory_webui.log"
