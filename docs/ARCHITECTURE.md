# Sibox Architecture

Sibox separates compute provider orchestration, session scheduling, tunneling, billing guardrails, and persistence inside framework-agnostic `core/` and `providers/` packages, exposed uniformly to the native macOS shell (`Sibox.app`), Web Studio UI, and `sibox-mcp`.

## High-Level System Topology

```mermaid
flowchart TB
  subgraph Client["Local Clients (macOS / Browser / AI Agents)"]
    App["Sibox.app (Swift NSWindow + WKWebView + Menu Bar)"]
    Web["Studio WebUI (Zero-CDN ES Modules · Bilingual ZH/EN)"]
    Agent["AI Agents (Antigravity / Claude / Cursor via sibox-mcp)"]
  end

  subgraph Control["FastAPI Control Plane (127.0.0.1:7870)"]
    API["studio/server.py (create_app Factory + Auth/CORS Middleware)"]
    Mgr["core/manager.py (SiboxManager)"]
    Reg["core/sessions.py (SessionRegistry + Port Allocator)"]
    Bus["core/events.py (EventBus + Secret Redaction)"]
    Guard["core/idle_guard.py (IdleGuardPool)"]
    Tunnel["core/tunnel.py (TunnelPool · SSH ControlMaster)"]
    Sync["core/sync.py (openrsync / tar over Multiplexed SSH)"]
    DB["core/store.py (SQLite WAL · Sessions / Jobs / Ledger)"]
    Sec["core/secrets.py (macOS Keychain / 0600 Vault)"]
  end

  subgraph Providers["Compute Adapters (providers/)"]
    Colab["ColabProvider (GPU & TPU via google-colab-cli)"]
    AutoDL["AutoDLProvider (Pro OpenAPI · CNY/hr)"]
    SSH["SSHHostProvider (~/.ssh/config Nodes · PID Scoped)"]
  end

  App --> Web
  Web -->|REST + SSE| API
  Agent -->|stdio MCP| API
  API --> Mgr
  Mgr --> Reg
  Mgr --> Bus
  Mgr --> Guard
  Mgr --> Tunnel
  Mgr --> Sync
  Mgr --> DB
  Mgr --> Sec
  Mgr --> Colab & AutoDL & SSH
```

## Module Layout

| Directory | Responsibility |
| :--- | :--- |
| `core/manager.py` | Orchestrates interactive deployments, batch queue execution, monitor loop, per-session billing attribution, cross-provider reconciliation, and recovery. |
| `core/sessions.py` | Persistent `SessionRegistry` tracking active multi-provider sessions, host/port ownership, automatic local port conflict remapping, and `reuse` port deduplication. |
| `core/tunnel.py` | `TunnelPool` managing per-session single-connection `ssh -M` ControlMaster tunnels (`ProxyCommand`, `ExitOnForwardFailure`, socket cleanup, health probes). |
| `core/idle_guard.py` | Per-session `IdleGuardPool` monitoring GPU utilization and idle countdown thresholds to sync outputs and power off forgotten cloud VMs. |
| `core/sync.py` | Bidirectional artifact/input synchronization over the session's ControlMaster SSH socket (`openrsync` with automatic `tar` fallback). |
| `core/store.py` | SQLite WAL persistence for active sessions, multi-currency billing ledger (`CU` / `CNY`), batch job queue, artifact metadata, and settings. |
| `core/secrets.py` & `core/colab_auth.py` | macOS Keychain secret storage (`dev.sibox.secrets`), token redaction, and inline Google Colab OAuth2 PKCE flow. |
| `core/events.py` & `core/errors.py` | Bounded SSE `EventBus` with credential scrubbing and semantic domain exceptions (`ValidationError`, `NotFoundError`, `ConflictError`). |
| `providers/` | `BaseProvider` interface implemented by `ColabProvider`, `AutoDLProvider`, and `SSHHostProvider`. |
| `studio/` | FastAPI `create_app()` server (`server.py`) and zero-build ES module frontend (`static/app.js`, `static/js/*.js`, `static/js/views/*.js`, `static/i18n.js`, `static/viewer3d.js`). |
| `menubar/SiboxBar.swift` | Native Swift desktop `WKWebView` shell + macOS menu bar supervisor with active-session quit billing-safety prompt. |
| `mcp_server/` | 10-tool stdio MCP server (`sibox-mcp`) bridging AI agents safely to the local control plane. |
| `profiles/` | Declarative workload definitions (`profile.yaml`, locked `constraints.txt`, `bootstrap.sh`, optional `batch_run.sh`). |

## Multi-Instance Scheduling & Conflict Resolution

Sibox supports concurrent workloads across multiple providers and accelerators:

- **Conflict Strategies** (`replace`, `parallel`, `reuse`, `ask`):
  - `replace`: Syncs artifacts from the target session, stops it cleanly, then deploys the new workload.
  - `parallel`: Keeps existing sessions running, allocates an isolated session name, and automatically remaps any colliding local ports (e.g., `:6006 -> :6007`) via `SessionRegistry.allocate_local_ports()`.
  - `reuse`: Overlays an additional profile onto an existing running VM when provider and accelerator match, deduplicating shared ports (`Jupyter`, `TensorBoard`) and appending profile-specific ports.
- **Mid-Deploy Cancel Rollback**: If a deploy creates a brand-new `colab` or `autodl` VM and the user aborts before Stage 5 Ready, `SiboxManager` tears down that newly allocated orphan VM automatically while leaving previously running sessions untouched.

## Billing Safety & Reliability Guardrails

- **Per-Session Rate Attribution**: Rather than duplicating aggregate CLI usage rates across parallel Colab instances, `_resolve_session_rate()` resolves each session's rate from its accelerator spec (`rate_cu_hr` / AutoDL `price_cny_hr`) while preserving aggregate burn in `total_usage_rate`.
- **Cross-Provider Reconciliation**: `refresh_cloud_status()` inspects both the focused provider and any other cloud provider that has registered active sessions, pruning externally stopped/preempted instances when provider APIs report healthy (`error is None`) and skipping pruning on transient network errors.
- **SSH Tunnel Auto-Healing**: `_monitor_loop()` calls `_reconcile_session_tunnel()` every cycle to automatically restart unexpectedly dropped ControlMaster sockets while respecting explicit user disconnects (`_manual_tunnel_stopped`), and closes all tunnels gracefully via `tunnel_pool.stop_all()` on shutdown.
- **SSE Auto-Reconnect**: The Web Studio surfaces a non-intrusive reconnect banner on `EventSource.onerror` and refreshes full status automatically when the stream recovers.
- **Native Quit Billing Guard**: Quitting `Sibox.app` (`Cmd+Q` or Menu Bar -> Quit) while cloud/SSH instances are running prompts the user with three choices: quit UI only (keeping the headless daemon + `IdleGuard` active), sync & stop all instances then quit, or cancel.

## Local Storage Paths (macOS)

- **State, SQLite DB & Staged Inputs**: `~/Library/Application Support/Sibox` (`$XDG_DATA_HOME/sibox` on Linux; override with `SIBOX_DATA_DIR`)
- **Logs**: `~/Library/Logs/Sibox` (override with `SIBOX_LOGS_DIR`)
- **Pulled Artifacts**: `~/SiboxArtifacts` (override with `SIBOX_ARTIFACTS_DIR`)
