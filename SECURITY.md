# Security Policy

## Supported Versions

| Version | Supported |
| :--- | :--- |
| `1.x` | Yes |

## Reporting a Vulnerability

Please do **not** open a public GitHub Issue with live tokens, logs containing credentials, or exploitable details.

1. Use **GitHub Security Advisories** (**Security -> Advisories -> Report a vulnerability**) on [`manifoldor/sibox`](https://github.com/manifoldor/sibox/security/advisories) to report issues privately.
2. Include reproduction steps, affected component (`studio/server.py`, `core/`, `providers/`, `menubar/`, or `mcp_server/`), and expected vs. actual behavior.

## Security Model Overview

Sibox is designed as a **localhost-only** compute orchestrator with layered guardrails:

- **macOS Keychain & Encrypted Vault**: `autodl_token` and `hf_token` are stored in macOS Keychain (`dev.sibox.secrets` via `/usr/bin/security`), and Google Colab OAuth refresh tokens live in `google-colab-cli`'s Keychain entry. Credential mutations (Colab logout / AutoDL token clear) return `409 Conflict` while a runtime or deploy for that provider is active.
- **Local API Middleware**: FastAPI binds to `127.0.0.1:7870` by default and validates `Host` headers, blocks cross-origin mutation `Origin` headers, and authenticates API requests via a `0600` local API token or `HttpOnly; SameSite=Strict` cookie.
- **Execution & SSH Node Isolation**:
  - `remote_exec` rejects destructive/dangerous command patterns by default.
  - `SSHHostProvider` executes inside `$HOME/sibox` with per-profile virtual environments and releases services exclusively via recorded PID files (`~/.sibox_pids`, `.sibox_job_<id>.pids`), blocking `shutdown`, `reboot`, `poweroff`, `halt`, and `init 0`.
- **Automatic Log & Diagnostics Redaction**: Secrets, tokens, and local `$HOME` usernames are scrubbed from `EventBus` log lines and redacted `sibox-diagnostics.zip` exports (`GET /api/diagnostics/bundle`).
