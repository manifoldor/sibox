"""Standard CLI entrypoint (`sibox`) for launching Studio, diagnostics, MCP setup, and autostart."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Optional
import webbrowser

import uvicorn

from core.autostart import disable_autostart, enable_autostart, get_autostart_status
from core.colab_auth import ColabAuthManager
from core.config import (
    BASE_DIR,
    DATA_DIR,
    SIBOX_VERSION,
    child_env,
    get_storage_paths,
)
from core.mcp_installer import inspect_mcp_clients, install_mcp_client
from core.secrets import SecretStore
from providers.ssh_host import SSHHostProvider


def _find_ssh_pubkey() -> Optional[dict[str, str]]:
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
        p = ssh_dir / name
        if p.is_file():
            try:
                content = p.read_text(encoding="utf-8", errors="ignore").strip()
            except OSError:
                content = ""
            return {"name": name, "path": str(p), "preview": content[:72] + ("..." if len(content) > 72 else "")}
    return None


def collect_doctor_report() -> dict[str, Any]:
    """Run read-only environment, credential, storage, MCP, and autostart checks."""
    env = child_env()
    path_val = env.get("PATH", "")

    def _which_ver(cmd: str, args: list[str]) -> dict[str, Any]:
        exe = shutil.which(cmd, path=path_val)
        if not exe:
            return {"ok": False, "path": None, "version": None}
        ver = None
        try:
            res = subprocess.run(
                [exe, *args],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=3,
            )
            lines = [ln.strip() for ln in (res.stdout or "").splitlines() if ln.strip()]
            if lines:
                ver = lines[0][:80]
        except Exception:
            pass
        return {"ok": True, "path": exe, "version": ver}

    ssh_hosts = SSHHostProvider(hosts_meta_path=DATA_DIR / "ssh_hosts.json").detected_hosts()
    db_file = DATA_DIR / "sibox.db"
    menubar_bin = BASE_DIR / "bin" / "sibox-menubar"

    return {
        "sibox_version": SIBOX_VERSION,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "tools": {
            "ssh": _which_ver("ssh", ["-V"]),
            "rsync": _which_ver("rsync", ["--version"]),
            "ffmpeg": _which_ver("ffmpeg", ["-version"]),
            "colab": _which_ver("colab", ["version"]),
            "uv": _which_ver("uv", ["--version"]),
            "menubar": {
                "ok": menubar_bin.is_file(),
                "path": str(menubar_bin) if menubar_bin.is_file() else None,
            },
        },
        "ssh_pubkey": _find_ssh_pubkey(),
        "ssh_hosts": ssh_hosts,
        "secrets": SecretStore().status(),
        "sqlite": {
            "ok": db_file.is_file(),
            "path": str(db_file),
            "size_bytes": db_file.stat().st_size if db_file.is_file() else 0,
        },
        "storage_paths": get_storage_paths(),
        "colab_auth": ColabAuthManager().inspect(check_live=False),
        "mcp_clients": inspect_mcp_clients(),
        "autostart": get_autostart_status(),
    }


def _print_doctor_human(rep: dict[str, Any]) -> None:
    print(f"Sibox Doctor ({rep['sibox_version']}) · {rep['platform']} · Python {rep['python']}")
    print("\n[Toolchain]")
    for name, info in rep["tools"].items():
        mark = "OK" if info.get("ok") else "MISSING"
        extra = info.get("version") or info.get("path") or ""
        print(f"  - {name:10s}: {mark:7s} {extra}")

    ca = rep.get("colab_auth") or {}
    ca_state = ca.get("state", "unknown")
    if ca_state == "authorized":
        ca_hint = "ready (Keychain token present)"
    elif ca_state == "not_logged_in":
        ca_hint = "installed, not signed in (open Sibox Studio -> Setup or run `colab usage`)"
    else:
        ca_hint = f"not installed (run `{ca.get('install_cmd', 'uv tool install google-colab-cli')}`, or use AutoDL / SSH)"
    print(f"\n[Google Colab Auth] state={ca_state} ({ca_hint})")

    pk = rep.get("ssh_pubkey")
    print(f"\n[SSH] pubkey={'OK (' + pk['path'] + ')' if pk else 'MISSING (~/.ssh/id_ed25519.pub)'}, hosts={rep['ssh_hosts'] or 'none'}")
    sec = rep["secrets"]
    print(f"[Secrets] backend={sec['backend']}, autodl_token={sec['keys']['autodl_token']['configured']}, hf_token={sec['keys']['hf_token']['configured']}")
    print(f"[Storage] data={rep['storage_paths']['data_dir']}")
    print(f"          logs={rep['storage_paths']['logs_dir']}")
    print(f"          artifacts={rep['storage_paths']['artifacts_dir']}")
    print("\n[MCP Clients]")
    for c in rep["mcp_clients"]:
        state = "registered" if c["registered"] else "not registered"
        print(f"  - {c['name']:15s}: {state} ({c['path']})")
    auto = rep["autostart"]
    print(f"\n[Autostart] enabled={auto['enabled']} ({auto['plist_path']})")


def _cmd_up(args: argparse.Namespace) -> int:
    url = f"http://{args.host}:{args.port}"
    print(f"[sibox] Starting Sibox Studio {SIBOX_VERSION} at {url} ...")

    if not args.no_open:
        def _open() -> None:
            time.sleep(1.3)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    if args.with_menubar:
        menubar_sh = BASE_DIR / "menubar.sh"
        if menubar_sh.is_file():
            env = child_env({"SIBOX_API_URL": url})
            subprocess.Popen(
                [str(menubar_sh)],
                cwd=str(BASE_DIR),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )

    uvicorn.run("studio.server:app", host=args.host, port=args.port, log_level="warning")
    return 0


def _cmd_mcp(args: argparse.Namespace) -> int:
    if args.mcp_action == "status":
        print(json.dumps(inspect_mcp_clients(), ensure_ascii=False, indent=2))
        return 0

    targets = ["antigravity", "claude", "cursor"] if args.client == "all" else [args.client]
    results = []
    for cid in targets:
        res = install_mcp_client(cid, api_url=args.api_url, dry_run=args.dry_run)
        results.append(res)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


def _cmd_autostart(args: argparse.Namespace) -> int:
    if args.auto_action == "status":
        res = get_autostart_status()
    elif args.auto_action == "enable":
        res = enable_autostart()
    else:
        res = disable_autostart()
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sibox", description="Sibox Cloud GPU/TPU & SSH Workstation CLI")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("version", help="Show Sibox version")

    up_p = sub.add_parser("up", help="Start Sibox Studio local web server")
    up_p.add_argument("--host", default="127.0.0.1")
    up_p.add_argument("--port", type=int, default=7870)
    up_p.add_argument("--no-open", action="store_true")
    up_p.add_argument("--with-menubar", action="store_true")

    doc_p = sub.add_parser("doctor", help="Inspect local dependencies, credentials, MCP, and storage")
    doc_p.add_argument("--json", action="store_true", help="Output structured JSON")

    mcp_p = sub.add_parser("mcp", help="Inspect or install sibox-mcp into local AI clients")
    mcp_sub = mcp_p.add_subparsers(dest="mcp_action", required=True)
    mcp_sub.add_parser("status", help="List detected AI clients and sibox-mcp registration")
    mcp_inst = mcp_sub.add_parser("install", help="Merge sibox-mcp into client MCP config safely")
    mcp_inst.add_argument("--client", default="antigravity", choices=["antigravity", "claude", "cursor", "all"])
    mcp_inst.add_argument("--api-url", default="http://127.0.0.1:7870")
    mcp_inst.add_argument("--dry-run", action="store_true")

    auto_p = sub.add_parser("autostart", help="Manage macOS LaunchAgent login autostart")
    auto_sub = auto_p.add_subparsers(dest="auto_action", required=True)
    auto_sub.add_parser("status")
    auto_sub.add_parser("enable")
    auto_sub.add_parser("disable")

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "version":
        print(f"sibox {SIBOX_VERSION}")
        return 0
    if args.command == "up":
        return _cmd_up(args)
    if args.command == "doctor":
        rep = collect_doctor_report()
        if args.json:
            print(json.dumps(rep, ensure_ascii=False, indent=2))
        else:
            _print_doctor_human(rep)
        return 0
    if args.command == "mcp":
        return _cmd_mcp(args)
    if args.command == "autostart":
        return _cmd_autostart(args)

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
