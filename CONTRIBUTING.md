# Contributing to Sibox

Thank you for helping make **Sibox** better!

## Development Setup

```bash
uv sync
uv run sibox up --port 7870
```

## Running Tests & Static Checks

Tests run completely offline without allocating Colab/AutoDL instances or modifying real Keychain entries:

```bash
uv run python -m py_compile core/*.py providers/*.py studio/*.py mcp_server/*.py tests/*.py
bash -n sibox.sh menubar.sh bin/sibox-mcp profiles/*/*.sh packaging/macos/*.sh
node --check studio/static/i18n.js studio/static/viewer3d.js
for f in studio/static/app.js studio/static/js/*.js studio/static/js/views/*.js; do
  node --input-type=module --check < "$f"
done
/usr/bin/swiftc -typecheck -framework Cocoa -framework WebKit menubar/SiboxBar.swift
SIBOX_SECRET_BACKEND=file uv run python -m unittest discover -s tests -v
```

## Architecture & Frontend Structure

- Backend control plane, session registry, tunnel pool, and error hierarchy live under `core/`, `providers/`, `studio/server.py`, and `mcp_server/` (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)).
- The WebUI uses zero-build native ES modules (`studio/static/app.js`, `studio/static/js/state.js`, `studio/static/js/modals.js`, `studio/static/js/views/*.js`) and styles in `studio/static/style.css`.

## Adding a New Workload Profile (`profiles/<id>/`)

1. Create `profiles/<id>/profile.yaml` declaring ports, `recommended_gpu`, `alt_gpus`, UI parameters, and output globs.
2. Add `profiles/<id>/constraints.txt` with compatible `>=min,<max` version ranges.
3. Add `profiles/<id>/bootstrap.sh` supporting `SIBOX_ROOT`, `SIBOX_IS_COLAB`, `SIBOX_SMOKE`, `SIBOX_PID_FILE`, and `SIBOX_CONSTRAINTS_FILE`.
4. Optionally add `profiles/<id>/batch_run.sh` for unattended batch queue execution.
5. Reload profiles in the UI (`场景库 / Profiles -> Reload`) and verify with `unittest`.

## Building the macOS `.app` and `.dmg`

```bash
./packaging/macos/build_dmg.sh --bundle-runtime
```
