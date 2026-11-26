#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
MODEL="${SIBOX_FT_MODEL:-Qwen/Qwen3-14B}"
METHOD="${SIBOX_FT_METHOD:-qlora}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/llm-finetune}"
mkdir -p "$OUT_DIR" "$SIBOX_ROOT/ft_logs"

if [[ "$SIBOX_IS_COLAB" == "0" && -d "$SIBOX_ROOT/venvs/llm-finetune/bin" ]]; then
  export PATH="$SIBOX_ROOT/venvs/llm-finetune/bin:$PATH"
fi

if [[ "$SIBOX_SMOKE" == "1" ]]; then
  echo '{"status":"smoke_ok","model":"'"$MODEL"'","method":"'"$METHOD"'"}' > "$OUT_DIR/training_metrics.json"
  exit 0
fi

echo "=== Running Headless Fine-tuning Batch Job ($MODEL / $METHOD) ==="
cat <<YAML > "$SIBOX_ROOT/logs/sibox_sft.yaml"
model_name_or_path: ${MODEL}
stage: sft
do_train: true
finetuning_type: lora
lora_rank: 32
lora_target: all
quantization_bit: $([[ "$METHOD" == "qlora" ]] && echo "4" || echo "null")
dataset: identity,alpaca_en_demo
template: qwen3
cutoff_len: 2048
max_samples: 200
per_device_train_batch_size: 2
gradient_accumulation_steps: 4
learning_rate: 1.0e-4
num_train_epochs: 1.0
logging_steps: 5
save_steps: 50
output_dir: ${OUT_DIR}
logging_dir: ${SIBOX_ROOT}/ft_logs
overwrite_output_dir: true
bf16: true
YAML

if command -v llamafactory-cli >/dev/null 2>&1; then
  llamafactory-cli train "$SIBOX_ROOT/logs/sibox_sft.yaml"
else
  echo "llamafactory-cli unavailable; check bootstrap logs." >&2
  exit 1
fi
echo "=== Fine-tuning Batch Job Completed ==="
ls -lh "$OUT_DIR"
