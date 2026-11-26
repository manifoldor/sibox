"""macOS LaunchAgent autostart management for Sibox Studio / Sibox.app."""

from __future__ import annotations

from pathlib import Path
import plistlib
import subprocess
import sys
from typing import Any, Optional

from .config import BASE_DIR, LOGS_DIR


LAUNCH_AGENT_LABEL = "dev.sibox.studio"


def default_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LAUNCH_AGENT_LABEL}.plist"


def resolve_autostart_program() -> list[str]:
    """Prefer installed Sibox.app bundle, else repo dist/Sibox.app, else sibox.sh."""
    for app_bin in (
        Path("/Applications/Sibox.app/Contents/MacOS/Sibox"),
        BASE_DIR / "dist" / "Sibox.app" / "Contents" / "MacOS" / "Sibox",
    ):
        if app_bin.is_file():
            return [str(app_bin), "--menubar-only"]
    return [str(BASE_DIR / "sibox.sh"), "--no-open", "--with-menubar"]


def render_launchagent_plist(program_args: Optional[list[str]] = None) -> bytes:
    args = program_args or resolve_autostart_program()
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "Label": LAUNCH_AGENT_LABEL,
        "ProgramArguments": args,
        "RunAtLoad": True,
        "KeepAlive": False,
        "WorkingDirectory": str(BASE_DIR),
        "StandardOutPath": str(LOGS_DIR / "launchagent.out.log"),
        "StandardErrorPath": str(LOGS_DIR / "launchagent.err.log"),
        "EnvironmentVariables": {
            "SIBOX_HOME": str(BASE_DIR),
            "SIBOX_AUTO_MANAGED_SERVER": "1",
        },
    }
    return plistlib.dumps(payload, fmt=plistlib.FMT_XML, sort_keys=False)


def get_autostart_status(plist_path: Optional[Path] = None) -> dict[str, Any]:
    target = plist_path or default_plist_path()
    enabled = target.is_file()
    program_args: list[str] = []
    if enabled:
        try:
            parsed = plistlib.loads(target.read_bytes())
            if isinstance(parsed, dict) and isinstance(parsed.get("ProgramArguments"), list):
                program_args = [str(x) for x in parsed["ProgramArguments"]]
        except Exception:
            pass
    return {
        "enabled": enabled,
        "label": LAUNCH_AGENT_LABEL,
        "plist_path": str(target),
        "program_args": program_args or resolve_autostart_program(),
        "supported": sys.platform == "darwin",
    }


def enable_autostart(
    plist_path: Optional[Path] = None,
    program_args: Optional[list[str]] = None,
) -> dict[str, Any]:
    target = plist_path or default_plist_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = render_launchagent_plist(program_args=program_args)
    target.write_bytes(raw)

    # Never touch launchd when testing with an explicit custom plist path.
    if plist_path is None and sys.platform == "darwin":
        subprocess.run(
            ["launchctl", "unload", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        subprocess.run(
            ["launchctl", "load", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    return get_autostart_status(plist_path=target)


def disable_autostart(plist_path: Optional[Path] = None) -> dict[str, Any]:
    target = plist_path or default_plist_path()
    if plist_path is None and sys.platform == "darwin" and target.is_file():
        subprocess.run(
            ["launchctl", "unload", str(target)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
    if target.is_file():
        target.unlink()
    return get_autostart_status(plist_path=target)
