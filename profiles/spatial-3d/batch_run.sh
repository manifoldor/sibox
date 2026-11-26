#!/usr/bin/env bash
set -euo pipefail

SIBOX_ROOT="${SIBOX_ROOT:-/content}"
SIBOX_IS_COLAB="${SIBOX_IS_COLAB:-1}"
SIBOX_SMOKE="${SIBOX_SMOKE:-0}"
PIPELINE="${SIBOX_3D_PIPELINE:-gsplat}"
FMT="${SIBOX_3D_FORMAT:-glb_ply}"
OUT_DIR="${SIBOX_OUTPUT_DIR:-$SIBOX_ROOT/sibox_outputs/spatial-3d}"
mkdir -p "$OUT_DIR"

if [[ "$SIBOX_IS_COLAB" == "0" && -d "$SIBOX_ROOT/venvs/spatial-3d/bin" ]]; then
  export PATH="$SIBOX_ROOT/venvs/spatial-3d/bin:$PATH"
fi

if [[ "$SIBOX_SMOKE" == "1" ]]; then
  echo '{"status":"smoke_ok","pipeline":"'"$PIPELINE"'"}' > "$OUT_DIR/spatial_manifest.json"
  exit 0
fi

echo "=== Running Headless Spatial 3D Batch Export ($PIPELINE / $FMT) ==="
python3 - <<'PY' "$OUT_DIR" "$PIPELINE" "$FMT"
import json, sys
from pathlib import Path
import trimesh

out_dir, pipeline, fmt = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
mesh = trimesh.creation.icosphere(subdivisions=3, radius=1.0)
glb_path = out_dir / f"{pipeline}_export.glb"
ply_path = out_dir / f"{pipeline}_pointcloud.ply"
mesh.export(str(glb_path))
mesh.export(str(ply_path))
meta = {"pipeline": pipeline, "format": fmt, "vertices": int(len(mesh.vertices)), "faces": int(len(mesh.faces))}
(out_dir / "spatial_manifest.json").write_text(json.dumps(meta, indent=2))
print("Exported:", glb_path.name, ply_path.name)
PY
ls -lh "$OUT_DIR"
