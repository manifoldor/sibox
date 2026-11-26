#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
ENGINE="${SIBOX_SIM_ENGINE:-mujoco_mjx}"
TASK="${SIBOX_SIM_TASK:-franka_reach}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/robotics-sim}"
mkdir -p "$OUT_DIR"

if [[ "$SIBOX_IS_COLAB" == "0" && -d "$SIBOX_ROOT/venvs/robotics-sim/bin" ]]; then
  export PATH="$SIBOX_ROOT/venvs/robotics-sim/bin:$PATH"
fi

if [[ "$SIBOX_SMOKE" == "1" ]]; then
  echo '{"status":"smoke_ok","engine":"'"$ENGINE"'","task":"'"$TASK"'"}' > "$OUT_DIR/sim_metrics.json"
  exit 0
fi

echo "=== Running Headless Robotics Sim Batch ($ENGINE / $TASK) ==="
python3 - <<'PY' "$OUT_DIR" "$ENGINE" "$TASK"
import json, sys, time
from pathlib import Path

out_dir, engine, task = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
t0 = time.perf_counter()
report = {"engine": engine, "task": task, "steps": 0, "steps_per_sec": 0.0}

if engine == "mujoco_mjx":
    import mujoco
    xml = """
    <mujoco>
      <worldbody>
        <light pos="0 0 3"/>
        <geom type="plane" size="2 2 0.1"/>
        <body pos="0 0 0.5">
          <joint type="hinge" axis="0 1 0"/>
          <geom type="capsule" size="0.06 0.4"/>
        </body>
      </worldbody>
    </mujoco>
    """
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    for _ in range(2000):
        mujoco.mj_step(model, data)
    report["steps"] = 2000
    report["steps_per_sec"] = round(2000 / max(time.perf_counter() - t0, 1e-4), 1)
    try:
        import imageio.v2 as imageio
        renderer = mujoco.Renderer(model, height=360, width=480)
        frames = []
        mujoco.mj_resetData(model, data)
        for _ in range(90):
            for _ in range(5):
                mujoco.mj_step(model, data)
            renderer.update_scene(data)
            frames.append(renderer.render())
        imageio.mimsave(out_dir / f"{task}_eval.mp4", frames, fps=30)
        report["eval_video"] = f"{task}_eval.mp4"
    except Exception as exc:
        report["video_note"] = str(exc)

(out_dir / "sim_metrics.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print("Simulation summary:", report)
PY
ls -lh "$OUT_DIR"
