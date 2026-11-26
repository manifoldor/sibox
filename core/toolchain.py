"""Local macOS/Linux toolchain & CLI readiness inspector with short TTL cache."""

from __future__ import annotations

from pathlib import Path
import shutil
import time
from typing import Any, Callable, Optional


class ToolchainDoctor:
    """Probes local binaries, credentials, MCP registrations, and SSH hosts."""

    def __init__(
        self,
        *,
        base_dir: Path,
        db_path: Path,
        inspect_colab_fn: Callable[[], dict[str, Any]],
        has_secret_fn: Callable[[str], bool],
        is_keychain_fn: Callable[[], bool],
        ssh_hosts_fn: Callable[[], list[str]],
        ttl_sec: float = 60.0,
    ) -> None:
        self._base_dir = base_dir
        self._db_path = db_path
        self._inspect_colab = inspect_colab_fn
        self._has_secret = has_secret_fn
        self._is_keychain = is_keychain_fn
        self._ssh_hosts = ssh_hosts_fn
        self._ttl_sec = ttl_sec
        self.cached: Optional[dict[str, Any]] = None
        self.cached_at: float = 0.0

    def invalidate(self) -> None:
        self.cached = None
        self.cached_at = 0.0

    def probe(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        if not force and self.cached and (now - self.cached_at) < self._ttl_sec:
            return self.cached

        colab_auth = self._inspect_colab()
        if colab_auth.get("authenticated"):
            colab_label = f"{colab_auth.get('colab_version') or 'colab CLI'} · 已授权"
        elif colab_auth.get("installed"):
            colab_label = f"{colab_auth.get('colab_version') or 'colab CLI'} · 待登录 Google"
        else:
            colab_label = "未安装 colab CLI"

        ssh_dir = Path.home() / ".ssh"
        ssh_key_ok = (ssh_dir / "id_ed25519.pub").is_file() or (ssh_dir / "id_ecdsa.pub").is_file()
        rsync_ok = shutil.which("rsync") is not None
        ffmpeg_ok = shutil.which("ffmpeg") is not None
        menubar_ok = (self._base_dir / "bin" / "sibox-menubar").is_file()

        mcp_file = Path.home() / ".gemini" / "config" / "mcp_config.json"
        comfy_mcp_ok = False
        sibox_mcp_ok = False
        try:
            if mcp_file.is_file():
                mcp_txt = mcp_file.read_text(encoding="utf-8", errors="ignore")
                comfy_mcp_ok = '"comfy-mcp"' in mcp_txt
                sibox_mcp_ok = '"sibox-mcp"' in mcp_txt
        except OSError:
            pass

        autodl_ok = bool(self._has_secret("autodl_token"))
        keychain_ok = bool(self._is_keychain())
        sqlite_ok = self._db_path.is_file()

        self.cached = {
            "colab": {
                "ok": bool(colab_auth.get("authenticated")),
                "installed": bool(colab_auth.get("installed")),
                "auth_state": colab_auth.get("state", "not_installed"),
                "label": colab_label,
                "version": colab_auth.get("colab_version") or "未安装",
            },
            "autodl": {"ok": autodl_ok, "label": "AutoDL Token ✓" if autodl_ok else "AutoDL 待填 Token"},
            "keychain": {"ok": True, "label": "macOS Keychain" if keychain_ok else "本地安全文件Vault"},
            "sqlite": {"ok": sqlite_ok, "label": "SQLite WAL 状态库" if sqlite_ok else "SQLite 待初始化"},
            "ssh_key": {"ok": ssh_key_ok, "label": "SSH ed25519" if ssh_key_ok else "缺少密钥"},
            "rsync": {"ok": rsync_ok, "label": "rsync 增量同步" if rsync_ok else "缺少 rsync"},
            "ffmpeg": {"ok": ffmpeg_ok, "label": "ffmpeg / ffprobe" if ffmpeg_ok else "缺少 ffmpeg"},
            "comfy_mcp": {"ok": comfy_mcp_ok, "label": "comfy-mcp" if comfy_mcp_ok else "未配置 comfy-mcp"},
            "sibox_mcp": {"ok": sibox_mcp_ok, "label": "sibox-mcp" if sibox_mcp_ok else "未注册 sibox-mcp"},
            "menubar": {"ok": menubar_ok, "label": "SiboxBar 状态栏" if menubar_ok else "未编译 SiboxBar"},
            "ssh_hosts_detected": self._ssh_hosts(),
        }
        self.cached_at = now
        return self.cached
