# Sibox — Cloud GPU/TPU & SSH Workstation for Makers & AI Agents

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Platform: macOS](https://img.shields.io/badge/macOS-Apple%20Silicon%20%26%20Intel-1F1F1F.svg)](packaging/macos/build_dmg.sh)
[![Packages](https://img.shields.io/badge/Packages-ghcr.io%2Fmanifoldor%2Fsibox-2496ED.svg)](https://github.com/manifoldor/sibox/pkgs/container/sibox)

English | [简体中文](README.zh-CN.md)

**Sibox** is an open-source personal compute control plane and native macOS desktop workstation (`NSWindow` + `WKWebView` + Menu Bar). It lets developers, creators, and local AI coding agents orchestrate **Google Colab**, **AutoDL Cloud**, and **self-hosted SSH GPU machines** with multi-session scheduling, cost guardrails, and unified artifact sync.

## Screenshots

| Workbench | Centered Launch Modal (2-Column) |
| :---: | :---: |
| ![Sibox Workbench](docs/screenshots/workbench.png) | ![Sibox Launch Modal](docs/screenshots/launch-modal.png) |

| Compute, Keychain & Ledger | Artifact Vault & Offline 3D Viewer |
| :---: | :---: |
| ![Compute & Keychain](docs/screenshots/compute-ledger.png) | ![Artifact Vault 3D](docs/screenshots/artifacts-3d.png) |

## Architecture

```mermaid
flowchart LR
  App["Sibox.app (WKWebView + Menubar + Quit Guard)"] --> API["FastAPI + Auth Middleware + SQLite WAL"]
  MCP["AI Agents via sibox-mcp (10 stdio tools)"] --> API
  API --> Mgr["SiboxManager · SessionRegistry · TunnelPool · IdleGuardPool"]
  Mgr --> Colab["ColabProvider (GPU G4..T4 / TPU v6e1)"]
  Mgr --> AutoDL["AutoDLProvider (Pro API · CNY · /root/autodl-tmp)"]
  Mgr --> SSH["SSHHostProvider (~/.ssh/config GPU Nodes)"]
  Colab & AutoDL & SSH --> Tunnel["Single-SSH ControlMaster Tunnel + openrsync/tar Sync"]
  Tunnel --> Vault["Artifact Vault (Video Relay + Offline 3D Viewer + Metadata)"]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for module details, multi-session conflict strategies, and auto-recovery mechanics.

## Key Capabilities

- **Native macOS Desktop & Menu Bar Companion (`Sibox.app`)**: Embedded `WKWebView` workspace paired with a dynamic menu bar status item (`Idle`, `Provisioning`, `GPU + uptime`, `Idle countdown`). Quitting while instances are active warns before exit so you can either keep the headless daemon & `IdleGuard` protecting your cloud VMs or sync-and-stop all sessions cleanly.
- **Multi-Instance Parallel Scheduling**: Run workloads across Colab, AutoDL, and SSH simultaneously, or overlay profiles onto a running machine (`replace`, `parallel`, `reuse`, `ask`), with automatic local port remapping (`:6006 -> :6007`) and dynamic service URL/log routing.
- **Billing Safety & Auto-Recovery**: Per-session billing rate attribution (preventing aggregate rate double-counting across parallel Colab sessions), cross-provider reconciliation for background VMs, automatic cleanup of newly allocated orphan VMs on mid-deploy cancel, SSH ControlMaster tunnel auto-healing, and an SSE disconnect/resync banner.
- **Centered Modals & Bilingual UI**: Clean workspace with a 2-column centered landscape launch modal, unified dialog framing, zero external CDNs, full `EN` / `中文` runtime switching, and an offline `.glb`/`.ply`/`.obj` 3D viewer.

## Compute Providers

| Provider | Adapter | Billing & Guardrails | Storage Root | Highlights |
| :--- | :--- | :--- | :--- | :--- |
| **Google Colab** | `ColabProvider` | Per-session CU/hr + Idle Auto-Stop + MCP cap | `/content` | GPU & TPU (`--gpu` / `--tpu`), 503 auto-grab, Drive mount, fallback routing |
| **AutoDL Cloud** | `AutoDLProvider` | CNY ¥/hr + Keychain Token | `/root/autodl-tmp/sibox` | Pro OpenAPI, safe `power_off` preserving weights, `/etc/network_turbo` |
| **SSH Nodes** | `SSHHostProvider` | `$0` (Self-hosted) | `$HOME/sibox` | Reads `~/.ssh/config`, per-profile `uv` venvs, PID-only safe release |

## 7 Pluggable Workload Profiles (`profiles/`)

| Profile | Stack | Default Local Ports | Batch Queue | Dependency Lock |
| :--- | :--- | :--- | :---: | :---: |
| `comfyui` | ComfyUI · MiniMax-H3 · RealESRGAN | `:8188`, `:6006`, `:8888` | Yes | `constraints.txt` |
| `llm-serve` | vLLM · SGLang · OpenAI API · Open WebUI | `:8000/v1`, `:3000`, `:8888` | Yes | `constraints.txt` |
| `llm-finetune` | LLaMA-Factory · Unsloth · LoRA/QLoRA | `:7865`, `:6006`, `:8888` | Yes | `constraints.txt` |
| `robotics-sim` | MuJoCo/MJX · Genesis · ManiSkill3 · Viser | `:8080`, `:6006`, `:8888` | Yes | `constraints.txt` |
| `remote-dev` | Cursor/VS Code Remote-SSH · JupyterLab | `ssh sibox-colab`, `:8888` | Interactive | `constraints.txt` |
| `audio-studio` | WhisperX · faster-whisper · F5-TTS | `:7861`, `:8888` | Yes | `constraints.txt` |
| `spatial-3d` | gsplat · Nerfstudio · TRELLIS · Hunyuan3D | `:7007`, `:7862`, `:8888` | Yes | `constraints.txt` |

## Quick Start (macOS)

### Option A: Download `Sibox.app` / `.dmg`

1. Install [`uv`](https://docs.astral.sh/uv/) if not already present (`brew install uv`).
2. Download `Sibox-1.0.0-macos.dmg` from [GitHub Releases](https://github.com/manifoldor/sibox/releases) and drag `Sibox.app` to `/Applications`.
3. **First-launch Gatekeeper note**: open-source releases are ad-hoc signed without an Apple Developer ID. On first launch, **Right-Click → Open** `Sibox.app`, or clear the quarantine attribute in Terminal:
   ```bash
   xattr -dr com.apple.quarantine /Applications/Sibox.app
   ```
   On first run, `Sibox.app` automatically initializes its isolated environment at `~/Library/Application Support/Sibox/venv` and opens the native desktop window backed by `http://127.0.0.1:7870`.

### Option B: Run from Source

```bash
git clone https://github.com/manifoldor/sibox.git
cd sibox
uv sync
uv run sibox doctor        # Inspect tools, Colab auth state, SSH keys, Keychain, MCP clients
uv run sibox up            # Launch Sibox Studio at http://127.0.0.1:7870
```

### Option C: Run with Docker (GitHub Packages)

```bash
docker run --rm -p 127.0.0.1:7870:7870 \
  -v sibox-data:/data \
  ghcr.io/manifoldor/sibox:latest
```

### Connect Compute Providers

- **Google Colab (Zero GCP App Setup)**: Install `uv tool install google-colab-cli` (or click **One-click Install** in the Sibox Setup Wizard), then click **Connect Google Account** in **Setup** or **Compute & Ledger**, sign in on Google's official OAuth page, and paste the returned authorization code back into Sibox. Your OAuth refresh token is stored locally in macOS Keychain (`google-colab-cli`) and auto-refreshed. *(Users behind restrictive firewalls need working local proxy access to Google.)*
- **Skip Google Colab (AutoDL / Self-Hosted SSH Only)**: No Google account or Colab quota? Skip Colab completely in Step 2 of the Setup Wizard and configure an **AutoDL Developer Token** (CNY pay-as-you-go) or existing **`~/.ssh/config` GPU hosts** directly.

### Build Standalone `.app` & `.dmg`

```bash
./packaging/macos/build_dmg.sh --bundle-runtime
# Outputs: dist/Sibox.app & dist/Sibox-1.0.0-macos.dmg
```

## AI Agent Integration (`sibox-mcp`)

Register Sibox's 10-tool MCP server safely (preserving existing entries with `.bak` backup) into Antigravity, Claude Desktop, or Cursor:

```bash
uv run sibox mcp install --client antigravity
```

Available MCP tools: `sibox_status`, `sibox_list_providers`, `sibox_list_profiles`, `sibox_launch_profile`, `sibox_submit_batch_job`, `sibox_job_status`, `sibox_sync_artifacts`, `sibox_list_artifacts`, `sibox_stop_runtime`, `sibox_remote_exec`.

## Documentation

- [Architecture Guide (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [Changelog (`CHANGELOG.md`)](CHANGELOG.md)
- [Contributing Guide (`CONTRIBUTING.md`)](CONTRIBUTING.md)
- [Security Policy (`SECURITY.md`)](SECURITY.md)
- [简体中文文档 (`README.zh-CN.md`)](README.zh-CN.md)

## Security & Privacy

- Tokens (`autodl_token`, `hf_token`) are stored in **macOS Keychain** (`dev.sibox.secrets`), automatically scrubbed from logs and redacted `sibox-diagnostics.zip` exports.
- Local API endpoints enforce loopback `Host` checks, cross-origin `Origin` blocking, and `0600` local token / `HttpOnly; SameSite=Strict` cookie authentication.
- Dangerous `remote_exec` commands and SSH host shutdown/reboot commands are blocked by guardrails; see [SECURITY.md](SECURITY.md).

## License

[MIT License](LICENSE)
