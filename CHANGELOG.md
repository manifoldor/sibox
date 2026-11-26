# Changelog

## v1.0.0 (2026-11-26)

Initial public release of **Sibox** — a unified, zero-CDN cloud GPU/TPU & SSH workstation for macOS, Web Studio, and AI coding agents.

### Native macOS Desktop & Menu Bar App (`Sibox.app`)
- Native `NSWindow` + `WKWebView` desktop container integrated with the macOS Menu Bar companion (`menubar/SiboxBar.swift`), displaying live template cube states (idle, deploying, active GPU + uptime, idle-guard countdown).
- **App Quit Billing-Safety Guard**: Prompts before quitting (`Cmd+Q` or Menu Bar -> Quit) whenever active cloud or SSH sessions are running, letting you either keep the headless daemon & `IdleGuard` alive or sync outputs and stop all instances before exit.
- Standalone relocatable `.app` / `.dmg` bundler (`./packaging/macos/build_dmg.sh --bundle-runtime`), LaunchAgent login autostart, and Homebrew Cask formula (`packaging/macos/homebrew/sibox.rb`).

### Multi-Instance Orchestration & Auto-Recovery
- **Concurrent Sessions (`SessionRegistry`, `TunnelPool`, `IdleGuardPool`)**: Run multiple workloads across Google Colab, AutoDL, and SSH nodes simultaneously with isolated ControlMaster tunnels, per-session hardware polling, and independent `IdleGuard` countdowns.
- **Conflict Strategies & Port Remapping**: Supports `replace`, `parallel`, `reuse`, and `ask` strategies with automatic local port conflict remapping (e.g., `:6006 -> :6007`) and port deduplication for co-hosted profiles.
- **Safety & Reliability Hardening**:
  - Per-session Colab/AutoDL rate attribution (`_resolve_session_rate`) preventing double-counted CU/hr across parallel sessions.
  - Cross-provider cloud reconciliation pruning externally stopped/preempted background instances without false pruning on network errors.
  - Automatic teardown of newly allocated orphan VMs on mid-deploy cancellation, preserving existing sessions.
  - Automatic ControlMaster SSH tunnel healing on unexpected drops (respecting explicit user disconnects) and graceful `tunnel_pool.stop_all()` cleanup on backend shutdown.
  - Credential logout / token clear `409 Conflict` guards while sessions are active, plus isolated SSH batch PID cleanup (`.sibox_job_<id>.pids`).

### Web Studio UI & Bilingual UX
- Modular zero-build ES frontend (`studio/static/app.js`, `studio/static/js/*.js`) with responsive topbar, Workbench-integrated `+ New Run` CTA, multi-session switcher pills, and SSE disconnect/auto-resync banner.
- Centered, 2-column landscape Launch Modal (`980px`) and consistent centered dialog system across Stop Confirm, Upload, Profile Spec, Delete Artifact, and 3-Step Onboarding Wizard.
- Full `中文` / `English` runtime localization (`studio/static/i18n.js`), Universal Artifact Vault with ffmpeg video relay, SQLite experiment metadata/search, and zero-CDN offline `.glb`/`.ply`/`.obj` 3D viewer (`studio/static/viewer3d.js`).

### 3 Compute Providers, 7 Profiles & AI Agent MCP
- **`ColabProvider`**, **`AutoDLProvider`**, and **`SSHHostProvider`** implementing a common `BaseProvider` adapter contract (`providers/`).
- **7 Pluggable Workloads (`profiles/`)**: `comfyui`, `llm-serve`, `llm-finetune`, `robotics-sim`, `remote-dev`, `audio-studio`, and `spatial-3d` — each version-pinned via `constraints.txt`.
- **`sibox-mcp`**: 10-tool stdio MCP server with safe `.bak`-preserving installer for Antigravity, Claude Desktop, and Cursor, plus redacted `sibox-diagnostics.zip` exports and macOS Keychain secret management.
