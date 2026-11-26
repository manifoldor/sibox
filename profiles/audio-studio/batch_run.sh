#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
IN_DIR="${SIBOX_INPUT_DIR:-$SIBOX_ROOT/sibox_inputs/audio-studio}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/audio-studio}"
MODEL_SIZE="${SIBOX_AUDIO_MODEL:-large-v3}"
LANG="${SIBOX_AUDIO_LANG:-zh}"
mkdir -p "$IN_DIR" "$OUT_DIR"

if [[ "$SIBOX_IS_COLAB" == "0" && -d "$SIBOX_ROOT/venvs/audio-studio/bin" ]]; then
  export PATH="$SIBOX_ROOT/venvs/audio-studio/bin:$PATH"
fi

if [[ "$SIBOX_SMOKE" == "1" ]]; then
  echo '{"status":"smoke_ok","input_dir":"'"$IN_DIR"'"}' > "$OUT_DIR/audio_batch_manifest.json"
  exit 0
fi

echo "=== Running Batch Audio Transcription ($MODEL_SIZE / $LANG) ==="
python3 - <<'PY' "$IN_DIR" "$OUT_DIR" "$MODEL_SIZE" "$LANG"
import json, sys
from pathlib import Path
from faster_whisper import WhisperModel

in_dir, out_dir, model_size, lang = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
files = [p for p in sorted(in_dir.glob("*")) if p.suffix.lower() in {".wav", ".mp3", ".m4a", ".mp4", ".flac"}]
if not files:
    manifest = {"status": "no_input_files", "input_dir": str(in_dir), "processed": 0}
    (out_dir / "audio_batch_manifest.json").write_text(json.dumps(manifest, indent=2))
    print("No input files found in", in_dir)
    raise SystemExit(0)

model = WhisperModel(model_size, device="cuda", compute_type="float16")
lang_arg = None if lang == "auto" else lang
for f in files:
    segments, info = model.transcribe(str(f), language=lang_arg)
    items = [{"start": s.start, "end": s.end, "text": s.text.strip()} for s in segments]
    (out_dir / f"{f.stem}.json").write_text(json.dumps({"language": info.language, "segments": items}, ensure_ascii=False, indent=2))
    print(f"Processed {f.name}: {len(items)} segments")
PY
ls -lh "$OUT_DIR"
