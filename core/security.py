"""Localhost auth token, Host/Origin validation, remote exec guardrails, and log redaction."""

from __future__ import annotations

import os
from pathlib import Path
import re
import secrets
from typing import Optional
from urllib.parse import urlparse

from .config import DATA_DIR

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]", "testserver"}

_SSH_LIFECYCLE_RE = re.compile(
    r"(?:^|[;&|\s])(?:sudo\s+)?(?:/usr/sbin/|/sbin/)?(?:shutdown|reboot|poweroff|halt|init\s+0)\b",
    re.IGNORECASE,
)

_CATASTROPHIC_EXEC_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"rm\s+-[a-zA-Z]*[rR][a-zA-Z]*f[a-zA-Z]*\s+/(?:\*|\s|$)"), "禁止执行根目录递归删除命令 (rm -rf /)"),
    (re.compile(r"rm\s+-[a-zA-Z]*f[a-zA-Z]*[rR][a-zA-Z]*\s+/(?:\*|\s|$)"), "禁止执行根目录递归删除命令 (rm -fr /)"),
    (re.compile(r"rm\s+-[a-zA-Z]*[rR][a-zA-Z]*\s+~(?:/|\s|$)"), "禁止递归删除用户主目录 (rm -rf ~)"),
    (re.compile(r"\bmkfs\.[a-z0-9]+\b", re.IGNORECASE), "禁止格式化磁盘命令 (mkfs)"),
    (re.compile(r"\bdd\s+[^\n]*\bof=/dev/(?:sd|nvme|vd|hd|disk)", re.IGNORECASE), "禁止直接覆写块设备 (dd of=/dev/...)"),
    (re.compile(r":\(\)\s*\{\s*:\|\:&\s*\};\s*:"), "禁止执行 Fork Bomb"),
)


def ensure_api_token(token_path: Optional[Path] = None) -> str:
    """Read SIBOX_API_TOKEN or lazily generate/persist a 0600 local bearer token."""
    env_tok = os.environ.get("SIBOX_API_TOKEN", "").strip()
    if env_tok:
        return env_tok

    path = token_path or (DATA_DIR / ".api_token")
    if path.is_file():
        try:
            existing = path.read_text(encoding="utf-8").strip()
            if len(existing) >= 16:
                return existing
        except OSError:
            pass

    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    path.write_text(token + "\n", encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def is_allowed_host(host_header: str) -> bool:
    """Allow only loopback Host headers (plus FastAPI TestClient's testserver)."""
    raw = (host_header or "").strip().lower()
    if not raw:
        return False
    if raw.startswith("["):
        end = raw.find("]")
        hostname = raw[: end + 1] if end != -1 else raw
    else:
        hostname = raw.split(":", 1)[0]
    return hostname in _LOCAL_HOSTS


def is_allowed_origin(origin_header: Optional[str]) -> bool:
    """Reject cross-site browser origins from reaching mutating localhost endpoints."""
    if not origin_header:
        return True
    raw = origin_header.strip()
    if not raw or raw == "null":
        return False
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    return host in {"127.0.0.1", "localhost", "::1", "testserver"}


def check_exec_safety(
    command: str,
    *,
    provider_id: str,
    block_dangerous: bool = True,
) -> Optional[str]:
    """Return a human-readable rejection message if remote_exec violates Sibox safety guardrails."""
    cmd = (command or "").strip()
    if not cmd:
        return "远端命令不能为空"
    if provider_id == "ssh_host" and _SSH_LIFECYCLE_RE.search(cmd):
        return "安全护栏已拦截：SSH 自建节点禁止执行关机/重启宿主机指令，仅可释放 Sibox 进程。"
    if block_dangerous:
        for pat, reason in _CATASTROPHIC_EXEC_PATTERNS:
            if pat.search(cmd):
                return f"安全护栏已拦截：{reason}"
    return None


def redact_text(text: str, extra_secrets: Optional[list[str]] = None) -> str:
    """Scrub secret tokens, passwords, and local user home paths before logging or exporting."""
    if not text:
        return text
    out = text
    for sec in extra_secrets or ():
        s = (sec or "").strip()
        if len(s) >= 4:
            out = out.replace(s, "***REDACTED***")

    out = re.sub(r"hf_[A-Za-z0-9]{10,}", "hf_***REDACTED***", out)
    out = re.sub(
        r"(Authorization\s*:\s*(?:Bearer\s+)?)[^\s\"']+",
        r"\1***REDACTED***",
        out,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"(root_password[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}]+",
        r"\1***REDACTED***",
        out,
        flags=re.IGNORECASE,
    )
    home_str = str(Path.home())
    if home_str and len(home_str) > 1:
        out = out.replace(home_str, "~")
    return out
