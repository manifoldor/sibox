#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
SIBOX_PID_FILE="${SIBOX_PID_FILE:-$SIBOX_ROOT/.sibox_pids}"
ENGINE="${SIBOX_AUDIO_ENGINE:-whisperx}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/audio-studio}"
IN_DIR="${SIBOX_INPUT_DIR:-$SIBOX_ROOT/sibox_inputs/audio-studio}"

mkdir -p "$SIBOX_ROOT" "$SIBOX_ROOT/logs" "$OUT_DIR" "$IN_DIR"
record_pid() { printf '%s\n' "$1" >> "$SIBOX_PID_FILE"; }

echo "=== [1/4] System audio packages (ffmpeg) ==="
if ! command -v ffmpeg >/dev/null 2>&1 && [[ "$(id -u)" == "0" ]]; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq && apt-get install -y -qq ffmpeg
fi
command -v ffmpeg >/dev/null 2>&1 && ffmpeg -version | head -n 1 || echo "ffmpeg unavailable (non-root)"

echo "=== [2/4] Installing Audio Studio dependencies ($ENGINE, smoke=$SIBOX_SMOKE) ==="
PIP_CMD="pip install -q"
if [[ "$SIBOX_IS_COLAB" == "0" ]]; then
  VENV_DIR="$SIBOX_ROOT/venvs/audio-studio"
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

$PIP_CMD gradio jupyterlab
if [[ "$SIBOX_SMOKE" != "1" ]]; then
  $PIP_CMD faster-whisper soundfile
  case "$ENGINE" in
    whisperx) $PIP_CMD whisperx || true ;;
    f5_tts)   $PIP_CMD f5-tts || true ;;
    ace_step) $PIP_CMD diffusers accelerate || true ;;
  esac
fi

echo "=== [3/4] Starting Jupyter (:8888) & Audio Studio WebUI (127.0.0.1:7861) ==="
if ! curl -sf "http://127.0.0.1:8888/api" >/dev/null 2>&1; then
  setsid nohup jupyter lab --ip=127.0.0.1 --port=8888 --no-browser --allow-root \
    --ServerApp.token='' --ServerApp.password='' --notebook-dir="$SIBOX_ROOT" \
    > "$SIBOX_ROOT/logs/jupyter_audio.log" 2>&1 < /dev/null &
  record_pid "$!"
fi

cat <<'PY' > "$SIBOX_ROOT/logs/sibox_audio_ui.py"
import os
from pathlib import Path
import gradio as gr

OUT_DIR = Path(os.environ.get("SIBOX_OUTPUT_DIR", "/content/sibox_outputs/audio-studio"))
OUT_DIR.mkdir(parents=True, exist_ok=True)
_MODEL = None

def transcribe(audio_path, model_size, language):
    global _MODEL
    if not audio_path:
        return "请先上传音频文件", ""
    from faster_whisper import WhisperModel
    if _MODEL is None:
        _MODEL = WhisperModel(model_size, device="cuda", compute_type="float16")
    lang_arg = None if language == "auto" else language
    segments, info = _MODEL.transcribe(audio_path, language=lang_arg)
    srt_lines, text_lines = [], []
    for idx, seg in enumerate(segments, 1):
        def fmt(sec):
            h = int(sec // 3600)
            m = int((sec % 3600) // 60)
            s = sec % 60
            return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")
        srt_lines.append(f"{idx}\n{fmt(seg.start)} --> {fmt(seg.end)}\n{seg.text.strip()}\n")
        text_lines.append(seg.text.strip())
    out_srt = OUT_DIR / f"{Path(audio_path).stem}.srt"
    out_srt.write_text("\n".join(srt_lines), encoding="utf-8")
    return "\n".join(text_lines), f"已保存字幕至 {out_srt} (语言: {info.language})"

with gr.Blocks(title="Sibox Audio Studio") as demo:
    gr.Markdown(f"## Sibox Audio Studio · 输出目录 `{OUT_DIR}`")
    with gr.Row():
        inp = gr.Audio(type="filepath", label="输入音频 / 视频伴音")
        with gr.Column():
            ms = gr.Dropdown(["large-v3", "medium", "small"], value=os.environ.get("SIBOX_AUDIO_MODEL", "large-v3"), label="模型规格")
            lg = gr.Dropdown(["zh", "en", "auto"], value=os.environ.get("SIBOX_AUDIO_LANG", "zh"), label="语言")
            btn = gr.Button("开始高精度转写并输出 SRT", variant="primary")
    out_txt = gr.Textbox(lines=8, label="转写全文")
    out_status = gr.Textbox(label="产物输出状态")
    btn.click(transcribe, [inp, ms, lg], [out_txt, out_status])

demo.launch(server_name="127.0.0.1", server_port=7861, quiet=True)
PY

if ! curl -sf "http://127.0.0.1:7861" >/dev/null 2>&1; then
  setsid nohup python3 "$SIBOX_ROOT/logs/sibox_audio_ui.py" > "$SIBOX_ROOT/logs/audio_ui.log" 2>&1 < /dev/null &
  A_PID=$!
  record_pid "$A_PID"
  for _ in $(seq 1 45); do
    if curl -sf "http://127.0.0.1:7861" >/dev/null 2>&1; then
      break
    fi
    if ! kill -0 "$A_PID" 2>/dev/null; then
      break
    fi
    sleep 1
  done
fi

echo "=== [4/4] Audio Studio Ready (:7861 WebUI) ==="
curl -sf "http://127.0.0.1:7861" >/dev/null 2>&1 && echo "Audio UI healthy on 127.0.0.1:7861"
