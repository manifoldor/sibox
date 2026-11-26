#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/llm-serve}"
MODEL="${SIBOX_LLM_MODEL:-Qwen/Qwen3-32B-FP8}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
mkdir -p "$OUT_DIR"

if [[ "$SIBOX_SMOKE" == "1" ]]; then
  echo '{"status":"smoke_ok","model":"'"$MODEL"'"}' > "$OUT_DIR/benchmark_report.json"
  exit 0
fi

echo "=== Running OpenAI API Latency & Throughput Benchmark ==="
python3 - <<'PY' "$OUT_DIR" "$MODEL"
import json, sys, time, urllib.request
from pathlib import Path

out_dir, model = Path(sys.argv[1]), sys.argv[2]
payload = json.dumps({
    "model": model,
    "messages": [{"role": "user", "content": "请用 5 句话简要概括 CUDA 张量核心的计算原理。"}],
    "max_tokens": 256,
    "temperature": 0.2,
}).encode("utf-8")

t0 = time.perf_counter()
req = urllib.request.Request(
    "http://127.0.0.1:8000/v1/chat/completions",
    data=payload,
    headers={"Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=120) as resp:
    data = json.loads(resp.read().decode("utf-8"))
dt = time.perf_counter() - t0
usage = data.get("usage", {})
report = {
    "model": model,
    "elapsed_sec": round(dt, 3),
    "usage": usage,
    "tokens_per_sec": round(usage.get("completion_tokens", 0) / max(dt, 0.001), 2),
    "reply_preview": data["choices"][0]["message"]["content"][:400],
}
(out_dir / "benchmark_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print("Benchmark saved:", report["tokens_per_sec"], "tok/s")
PY
