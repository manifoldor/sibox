"""Safe multi-client MCP registration helper for Antigravity, Claude Desktop, and Cursor."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any, Optional

from .config import BASE_DIR


def _default_mcp_clients() -> dict[str, tuple[str, Path]]:
    home = Path.home()
    return {
        "antigravity": ("Antigravity", home / ".gemini" / "config" / "mcp_config.json"),
        "claude": ("Claude Desktop", home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"),
        "cursor": ("Cursor", home / ".cursor" / "mcp.json"),
    }


def resolve_sibox_mcp_command() -> str:
    """Resolve the installed sibox-mcp executable (preferring .venv or repo bin shim)."""
    for candidate in (
        BASE_DIR / ".venv" / "bin" / "sibox-mcp",
        BASE_DIR / "bin" / "sibox-mcp",
    ):
        if candidate.is_file():
            return str(candidate)
    which_cmd = shutil.which("sibox-mcp")
    if which_cmd:
        return which_cmd
    return str(BASE_DIR / "bin" / "sibox-mcp")


def build_sibox_mcp_entry(api_url: str = "http://127.0.0.1:7870") -> dict[str, Any]:
    return {
        "command": resolve_sibox_mcp_command(),
        "env": {
            "SIBOX_API_URL": api_url.rstrip("/"),
        },
    }


def _read_mcp_json_safe(path: Path) -> tuple[dict[str, Any], Optional[str]]:
    if not path.is_file():
        return {}, None
    try:
        raw_txt = path.read_text(encoding="utf-8")
        if not raw_txt.strip():
            return {}, None
        data = json.loads(raw_txt)
        if not isinstance(data, dict):
            return {}, f"Root JSON in {path} is not an object"
        return data, None
    except Exception as exc:
        return {}, f"Invalid JSON in {path}: {exc}"


def inspect_mcp_clients(
    clients_override: Optional[dict[str, tuple[str, Path]]] = None,
) -> list[dict[str, Any]]:
    """Read-only inspection of known local AI MCP client configuration files."""
    clients = clients_override or _default_mcp_clients()
    results: list[dict[str, Any]] = []
    for cid, (label, path) in clients.items():
        data, parse_err = _read_mcp_json_safe(path)
        servers = data.get("mcpServers") if isinstance(data.get("mcpServers"), dict) else {}
        sibox_entry = servers.get("sibox-mcp") if isinstance(servers.get("sibox-mcp"), dict) else None
        results.append(
            {
                "id": cid,
                "name": label,
                "path": str(path),
                "parent_exists": path.parent.is_dir(),
                "file_exists": path.is_file(),
                "registered": sibox_entry is not None,
                "server_count": len(servers),
                "current_command": (sibox_entry or {}).get("command", ""),
                "parse_error": parse_err,
            }
        )
    return results


def install_mcp_client(
    client_id: str,
    *,
    api_url: str = "http://127.0.0.1:7870",
    dry_run: bool = False,
    path_override: Optional[Path] = None,
) -> dict[str, Any]:
    """Safely merge sibox-mcp into a target MCP client JSON without overwriting other servers."""
    clients = _default_mcp_clients()
    if client_id not in clients and path_override is None:
        raise ValueError(f"Unsupported MCP client: {client_id}")

    label = clients.get(client_id, (client_id, Path()))[0]
    target_path = path_override or clients[client_id][1]
    data, parse_err = _read_mcp_json_safe(target_path)
    if parse_err:
        raise ValueError(parse_err)

    merged = dict(data)
    existing_servers = merged.get("mcpServers")
    if existing_servers is None:
        servers: dict[str, Any] = {}
    elif isinstance(existing_servers, dict):
        servers = dict(existing_servers)
    else:
        raise ValueError(f"'mcpServers' in {target_path} is not a JSON object")

    entry = build_sibox_mcp_entry(api_url=api_url)
    servers["sibox-mcp"] = entry
    merged["mcpServers"] = servers

    backup_path: Optional[str] = None
    if not dry_run:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.is_file():
            bak = target_path.with_name(target_path.name + ".bak")
            shutil.copy2(target_path, bak)
            backup_path = str(bak)
        target_path.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "client_id": client_id,
        "name": label,
        "path": str(target_path),
        "dry_run": dry_run,
        "backup_path": backup_path,
        "entry": entry,
        "server_count": len(servers),
        "registered": True,
    }
