#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
ENGINE="${SIBOX_SERVE_ENGINE:-vllm}"
MODEL="${SIBOX_LLM_MODEL:-Qwen/Qwen3-32B-FP8}"
MAX_LEN="${SIBOX_MAX_MODEL_LEN:-32768}"
ENABLE_WEBUI="${SIBOX_ENABLE_WEBUI:-0}"
HF_TOKEN="${HF_TOKEN:-}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/llm-serve}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$OUT_DIR"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

export HF_HUB_ENABLE_HF_TRANSFER=1
if [[ -n "$HF_TOKEN" ]]; then
  export HUGGING_FACE_HUB_TOKEN="$HF_TOKEN"
fi

echo "=== [1/5] Hardware inspection ==="
nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader || true
df -h "$SIBOX_ROOT" || true

echo "=== [2/5] Installing serving packages ($ENGINE, smoke=$SIBOX_SMOKE) ==="
PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/llm-serve"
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
if [[ "$SIBOX_SMOKE" != "1" ]]; then
  if [[ "$ENGINE" == "sglang" ]]; then
    $PIP_CMD "sglang[all]" huggingface_hub hf_transfer
  else
    $PIP_CMD vllm huggingface_hub hf_transfer
  fi
  if [[ "$ENABLE_WEBUI" == "1" ]]; then
    $PIP_CMD open-webui
  fi
fi

echo "=== [3/5] Launching Jupyter file explorer (:8888) ==="
if ! curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$SIBOX_ROOT" \
    > "$SIBOX_ROOT/logs/jupyter_serve.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

echo "=== [4/5] Starting $ENGINE server on 127.0.0.1:8000 ==="
if curl -sf "http://127.0.0.1:8000/v1/models" >/dev/null 2>&1; then
  echo "OpenAI-compatible server already listening on 127.0.0.1:8000"
elif [[ "$SIBOX_SMOKE" == "1" ]]; then
  cat <<'PY' > "$SIBOX_ROOT/logs/smoke_openai.py"
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
        self.wfile.write(json.dumps({"data": [{"id": "sibox-smoke-model"}]}).encode())
HTTPServer(("127.0.0.1", 8000), H).serve_forever()
PY
  setsid nohup python3 "$SIBOX_ROOT/logs/smoke_openai.py" > "$SIBOX_ROOT/logs/llm_serve.log" 2>&1 < /dev/null &
  record_pid "$!"
  sleep 1
else
  if [[ "$ENGINE" == "sglang" ]]; then
    setsid nohup python3 -m sglang.launch_server \
      --model-path "$MODEL" --host 127.0.0.1 --port 8000 \
      --context-length "$MAX_LEN" \
      > "$SIBOX_ROOT/logs/llm_serve.log" 2>&1 < /dev/null &
  else
    setsid nohup python3 -m vllm.entrypoints.openai.api_server \
      --model "$MODEL" --host 127.0.0.1 --port 8000 \
      --max-model-len "$MAX_LEN" --enable-auto-tool-choice --tool-call-parser hermes \
      > "$SIBOX_ROOT/logs/llm_serve.log" 2>&1 < /dev/null &
  fi
  SERVE_PID=$!
  record_pid "$SERVE_PID"
  for _ in $(seq 1 180); do
    if curl -sf "http://127.0.0.1:8000/v1/models" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$SERVE_PID" 2>/dev/null; then
      break
    fi
    sleep 3
  done
fi

if ! curl -sf "http://127.0.0.1:8000/v1/models" > "$SIBOX_ROOT/logs/llm_models.json"; then
  echo "ERROR: LLM server failed to start on :8000. Tail log:" >&2
  tail -n 60 "$SIBOX_ROOT/logs/llm_serve.log" >&2 || true
  exit 1
fi

if [[ "$ENABLE_WEBUI" == "1" && "$SIBOX_SMOKE" != "1" ]] && ! curl -sf "http://127.0.0.1:3000" >/dev/null 2>&1; then
  setsid nohup env OPENAI_API_BASE_URL=http://127.0.0.1:8000/v1 OPENAI_API_KEY=sibox \
    WEBUI_AUTH=False PORT=3000 HOST=127.0.0.1 open-webui serve \
    > "$SIBOX_ROOT/logs/open_webui.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

echo "=== [5/5] Server Ready ==="
cat "$SIBOX_ROOT/logs/llm_models.json"
