"""Rotating file logger and redacted one-click diagnostics archive (.zip)."""

from __future__ import annotations

import io
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import platform
import sys
from typing import Any, Optional
import zipfile

from .config import LOGS_DIR, get_storage_paths
from .security import redact_text


def setup_file_logger(log_path: Optional[Path] = None) -> logging.Logger:
    """Configure Sibox rotating file logger under ~/Library/Logs/Sibox (5 MB x 4)."""
    target = log_path or (LOGS_DIR / "sibox.log")
    target.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("sibox")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    resolved_target = str(target.resolve())
    for h in logger.handlers:
        if isinstance(h, RotatingFileHandler) and getattr(h, "baseFilename", None) == resolved_target:
            return logger

    handler = RotatingFileHandler(
        resolved_target,
        maxBytes=5 * 1024 * 1024,
        backupCount=4,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(handler)
    return logger


def build_diagnostics_bundle(manager: Any) -> bytes:
    """Export a redacted diagnostics .zip safe for sharing in GitHub issues."""
    extra_secrets = manager.secrets.known_secret_values() if hasattr(manager, "secrets") else []

    def _scrub(text: str) -> str:
        return redact_text(text, extra_secrets=extra_secrets)

    def _dump(obj: Any) -> str:
        return _scrub(json.dumps(obj, ensure_ascii=False, indent=2, default=str))

    paths = get_storage_paths()
    toolchain = manager.probe_toolchain(force=False) if hasattr(manager, "probe_toolchain") else {}
    sys_info = {
        "platform": platform.platform(),
        "system": sys.platform,
        "python": sys.version.split()[0],
        "storage_paths": paths,
        "toolchain": toolchain,
    }

    settings_dict = (
        manager.settings_store.settings.model_dump()
        if hasattr(manager, "settings_store")
        else {}
    )
    secrets_status = manager.secrets.status() if hasattr(manager, "secrets") else {}

    providers_summary = []
    if hasattr(manager, "providers"):
        for pid, prov in manager.providers.items():
            try:
                providers_summary.append({"id": pid, **prov.info().model_dump()})
            except Exception as exc:
                providers_summary.append({"id": pid, "error": str(exc)})

    status_snapshot = {
        "active_provider_id": getattr(manager, "active_provider_id", None),
        "active_profile_id": getattr(manager, "active_profile_id", None),
        "active_accelerator": getattr(manager, "active_accelerator", None),
        "session_name": getattr(manager, "session_name", None),
        "cached_status": getattr(manager, "cached_status", {}),
        "cached_hw": getattr(manager, "cached_hw", {}),
        "cached_ports": getattr(manager, "cached_ports", []),
    }

    jobs_summary = {
        "stats": manager.job_runner.stats() if hasattr(manager, "job_runner") else {},
        "jobs": [j.model_dump() for j in manager.job_runner.list_jobs()[:30]] if hasattr(manager, "job_runner") else [],
    }
    ledger_summary = manager.ledger.summary() if hasattr(manager, "ledger") else {}

    log_lines = [
        f"{item.get('ts', '')} [{item.get('source', 'SIBOX')}] {item.get('line', '')}"
        for item in list(getattr(manager, "logs", []))[-600:]
    ]
    disk_log = LOGS_DIR / "sibox.log"
    if disk_log.is_file():
        try:
            tail_lines = disk_log.read_text(encoding="utf-8", errors="ignore").splitlines()[-400:]
            log_lines.append("\n--- sibox.log tail ---")
            log_lines.extend(tail_lines)
        except OSError:
            pass
    recent_logs_txt = _scrub("\n".join(log_lines))

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("system_info.json", _dump(sys_info))
        zf.writestr("settings_redacted.json", _dump({"settings": settings_dict, "secrets_status": secrets_status}))
        zf.writestr("providers_summary.json", _dump(providers_summary))
        zf.writestr("status_snapshot.json", _dump(status_snapshot))
        zf.writestr("jobs_summary.json", _dump(jobs_summary))
        zf.writestr("ledger_summary.json", _dump(ledger_summary))
        zf.writestr("recent_logs.txt", recent_logs_txt)
    return buf.getvalue()
