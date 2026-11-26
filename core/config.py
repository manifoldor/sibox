"""Portable paths, environment helpers, confinement, notifications, and persistent settings."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .errors import ValidationError


SIBOX_VERSION = "1.0.0"

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent
PROFILES_DIR = BASE_DIR / "profiles"
STUDIO_DIR = BASE_DIR / "studio"
STATIC_DIR = STUDIO_DIR / "static"

LEGACY_DATA_DIR = BASE_DIR / "data"
LEGACY_ARTIFACTS_DIR = BASE_DIR / "artifacts"


def _resolve_data_dir() -> Path:
    override = os.environ.get("SIBOX_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Sibox"
    return Path.home() / ".local" / "share" / "sibox"


def _resolve_logs_dir(data_dir: Path) -> Path:
    override = os.environ.get("SIBOX_LOGS_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Logs" / "Sibox"
    return data_dir / "logs"


def _dir_has_real_files(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    for entry in directory.rglob("*"):
        if entry.is_file() and not entry.name.startswith("."):
            return True
    return False


def _resolve_artifacts_dir() -> Path:
    override = os.environ.get("SIBOX_ARTIFACTS_DIR", "").strip()
    if override:
        return Path(override).expanduser()
    if _dir_has_real_files(LEGACY_ARTIFACTS_DIR):
        return LEGACY_ARTIFACTS_DIR
    return Path.home() / "SiboxArtifacts"


DATA_DIR = _resolve_data_dir()
STAGING_DIR = DATA_DIR / "staging"
LOGS_DIR = _resolve_logs_dir(DATA_DIR)
ARTIFACTS_DIR = _resolve_artifacts_dir()

for _d in (DATA_DIR, STAGING_DIR, ARTIFACTS_DIR, PROFILES_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def _migrate_legacy_data_once() -> None:
    """Copy legacy repo-local JSON/JSONL files into DATA_DIR non-destructively if missing."""
    try:
        if DATA_DIR.resolve() == LEGACY_DATA_DIR.resolve() or not LEGACY_DATA_DIR.is_dir():
            return
    except OSError:
        return
    for fname in ("settings.json", "ledger.jsonl", "jobs.json", "ssh_hosts.json"):
        src = LEGACY_DATA_DIR / fname
        dst = DATA_DIR / fname
        if src.is_file() and not dst.exists():
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            except OSError:
                pass


_migrate_legacy_data_once()


def get_storage_paths() -> dict[str, str]:
    """Return resolved portable Sibox storage directories for diagnostics & UI."""
    return {
        "base_dir": str(BASE_DIR),
        "data_dir": str(DATA_DIR),
        "logs_dir": str(LOGS_DIR),
        "artifacts_dir": str(ARTIFACTS_DIR),
        "staging_dir": str(STAGING_DIR),
    }


def child_env(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    env = os.environ.copy()
    path_parts = [
        str(Path.home() / ".local" / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    existing = env.get("PATH", "")
    deduped = [p for p in path_parts if p]
    env["PATH"] = ":".join(deduped + ([existing] if existing else []))
    if extra:
        env.update(extra)
    return env


def resolve_confined(base_dir: Path, rel_path: str) -> Path:
    """Strictly confine relative path inside base_dir, raising ValidationError on escape."""
    if not rel_path or "\x00" in rel_path:
        raise ValidationError("Invalid path")
    clean = rel_path.lstrip("/")
    if not clean:
        raise ValidationError("Invalid path")
    base_resolved = base_dir.resolve()
    candidate = (base_resolved / clean).resolve()
    if candidate == base_resolved or not candidate.is_relative_to(base_resolved):
        raise ValidationError("Path escapes workspace directory")
    return candidate


def send_macos_notification(title: str, message: str, sound: str = "Glass") -> None:
    if not shutil.which("osascript"):
        return
    script = (
        "on run argv\n"
        "  display notification (item 2 of argv) with title (item 1 of argv) sound name (item 3 of argv)\n"
        "end run\n"
    )
    try:
        subprocess.Popen(
            ["osascript", "-", title, message, sound],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        ).communicate(script, timeout=3)
    except Exception:
        pass


class SiboxSettings(BaseModel):
    idle_guard_enabled: bool = True
    idle_minutes: int = Field(default=20, ge=5, le=240)
    idle_gpu_threshold: int = Field(default=5, ge=1, le=50)
    budget_alert_cu: float = Field(default=50.0, ge=0.0, le=5000.0)
    budget_alert_cny: float = Field(default=30.0, ge=0.0, le=10000.0)
    sync_enabled: bool = True
    sync_interval_minutes: int = Field(default=10, ge=1, le=180)
    grab_interval_sec: int = Field(default=60, ge=10, le=3600)
    grab_max_attempts: int = Field(default=60, ge=0, le=1000)
    hf_sync_enabled: bool = False
    hf_repo_id: str = ""
    auto_stop_grace_sec: int = Field(default=60, ge=15, le=600)
    fallback_ssh_host: str = ""
    fallback_after_attempts: int = Field(default=5, ge=1, le=100)
    fallback_provider: str = ""
    fallback_autodl_gpu: str = "RTX-4090"
    mcp_max_budget_cu: float = Field(default=30.0, ge=0.0, le=5000.0)
    mcp_max_budget_cny: float = Field(default=15.0, ge=0.0, le=10000.0)
    mcp_block_dangerous_exec: bool = True
    autodl_base_url: str = "https://api.autodl.com"
    autodl_default_image_uuid: str = ""
    autodl_default_region: str = ""
    autodl_expand_disk_gb: int = Field(default=0, ge=0, le=500)
    autodl_enable_turbo: bool = True
    onboarding_completed: bool = False
    ui_language: Literal["zh", "en"] = "zh"


class SettingsStore:
    """JSON-backed persistence for Sibox runtime guardrails and sync preferences."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or (DATA_DIR / "settings.json")
        self.settings = self._load()

    def _load(self) -> SiboxSettings:
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                return SiboxSettings(**raw)
            except Exception:
                pass
        s = SiboxSettings()
        self.save(s)
        return s

    def save(self, settings: SiboxSettings) -> SiboxSettings:
        self.settings = settings
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(settings.model_dump_json(indent=2), encoding="utf-8")
        return self.settings

    def update(self, patch: dict) -> SiboxSettings:
        merged = self.settings.model_dump()
        merged.update(patch)
        return self.save(SiboxSettings(**merged))
