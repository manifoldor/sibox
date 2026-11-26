"""Google Colab CLI detection, 3-state Keychain auth check, and in-UI OAuth2 helper."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Optional
from urllib.parse import parse_qs, urlparse

from core.config import child_env

KEYRING_SERVICE_NAME = "google-colab-cli"
KEYRING_USERNAME = "oauth_token"
INSTALL_COLAB_CMD = "uv tool install google-colab-cli"
FLOW_TTL_SECONDS = 600

_AUTH_REQUIRED_MARKERS = (
    "enter the authorization code",
    "eof when reading a line",
    "invalid_grant",
    "no valid default credentials",
    "to authorize colab-cli",
    "token has been expired or revoked",
)

_NETWORK_ERROR_MARKERS = (
    "connectionerror",
    "max retries exceeded",
    "timed out",
    "sslerror",
    "proxyerror",
    "name or service not known",
    "temporary failure in name resolution",
    "failed to establish a new connection",
)

_START_OAUTH_SCRIPT = r"""
import json, os
from importlib import resources
import colab_cli.auth as ca
from google_auth_oauthlib.flow import InstalledAppFlow

cfg = None
cfg_path = os.path.expanduser("~/.colab-cli-oauth-config.json")
if os.path.exists(cfg_path):
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
else:
    res = resources.files("colab_cli").joinpath("oauth_config.json")
    if res.is_file():
        cfg = json.loads(res.read_text(encoding="utf-8"))

if not cfg:
    raise RuntimeError("Missing google-colab-cli OAuth config")

flow = InstalledAppFlow.from_client_config(cfg, ca.PUBLIC_SCOPES)
flow.redirect_uri = ca.REMOTE_REDIRECT_URI
auth_url, state = flow.authorization_url(prompt="consent", token_usage="remote")
print(json.dumps({
    "auth_url": auth_url,
    "code_verifier": getattr(flow, "code_verifier", None),
    "state": state,
}))
""".strip()

_COMPLETE_OAUTH_SCRIPT = r"""
import json, os, sys
from importlib import resources
import colab_cli.auth as ca
from google_auth_oauthlib.flow import InstalledAppFlow

payload = json.loads(sys.stdin.read())
code = (payload.get("code") or "").strip()
code_verifier = payload.get("code_verifier")
if not code:
    raise RuntimeError("Empty authorization code")

cfg = None
cfg_path = os.path.expanduser("~/.colab-cli-oauth-config.json")
if os.path.exists(cfg_path):
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
else:
    res = resources.files("colab_cli").joinpath("oauth_config.json")
    if res.is_file():
        cfg = json.loads(res.read_text(encoding="utf-8"))

if not cfg:
    raise RuntimeError("Missing google-colab-cli OAuth config")

kwargs = {}
if code_verifier:
    kwargs["code_verifier"] = code_verifier
flow = InstalledAppFlow.from_client_config(cfg, ca.PUBLIC_SCOPES, **kwargs)
flow.redirect_uri = ca.REMOTE_REDIRECT_URI
flow.fetch_token(code=code)
ca._save_token_to_keyring(flow.credentials.to_json())
ca._remove_legacy_token()
print(json.dumps({"ok": True}))
""".strip()


def resolve_colab_bin(
    explicit_bin: Optional[str] = None,
    which_fn: Callable[..., Optional[str]] = shutil.which,
) -> Optional[str]:
    """Locate the google-colab-cli (`colab`) executable on macOS/Linux."""
    if explicit_bin:
        p = Path(explicit_bin).expanduser()
        if p.is_file():
            return str(p)
        found_explicit = which_fn(explicit_bin, path=child_env().get("PATH"))
        if found_explicit:
            return found_explicit

    found = which_fn("colab", path=child_env().get("PATH"))
    if found:
        return found

    for candidate in (
        Path.home() / ".local" / "bin" / "colab",
        Path("/opt/homebrew/bin/colab"),
        Path("/usr/local/bin/colab"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def resolve_colab_python(colab_bin: str) -> Optional[str]:
    """Resolve the Python interpreter used inside google-colab-cli's environment."""
    p = Path(colab_bin).expanduser()
    try:
        resolved = p.resolve()
    except OSError:
        resolved = p

    try:
        if resolved.is_file():
            with resolved.open("r", encoding="utf-8", errors="ignore") as f:
                first_line = f.readline().strip()
            if first_line.startswith("#!"):
                shebang = first_line[2:].strip()
                parts = shebang.split()
                if parts:
                    cand = Path(parts[0])
                    if parts[0].endswith("/env") and len(parts) > 1:
                        cand_name = shutil.which(parts[1], path=child_env().get("PATH"))
                        if cand_name:
                            return cand_name
                    elif cand.is_file() and "python" in cand.name.lower():
                        return str(cand)
    except OSError:
        pass

    for py_name in ("python", "python3"):
        sibling = resolved.parent / py_name
        if sibling.is_file():
            return str(sibling)
    return None


def extract_auth_code(raw_input: str) -> str:
    """Extract OAuth authorization code from raw input or pasted callback URL."""
    text = (raw_input or "").strip()
    if not text:
        return ""
    if text.startswith("http://") or text.startswith("https://"):
        parsed = urlparse(text)
        qs = parse_qs(parsed.query)
        if "code" in qs and qs["code"]:
            return qs["code"][0].strip()
    return text


def is_auth_required_error(output: str) -> bool:
    """Return True if colab CLI output indicates missing or revoked Google credentials."""
    low = (output or "").lower()
    return any(marker in low for marker in _AUTH_REQUIRED_MARKERS)


def is_network_error(output: str) -> bool:
    """Return True if colab CLI output indicates a proxy/network failure reaching Google."""
    low = (output or "").lower()
    return any(marker in low for marker in _NETWORK_ERROR_MARKERS)


class ColabAuthManager:
    """Manage Google Colab CLI installation check, 3-state OAuth status, and in-UI login/logout."""

    def __init__(
        self,
        *,
        which_fn: Optional[Callable[..., Optional[str]]] = None,
        run_fn: Optional[Callable[..., tuple[int, str, str]]] = None,
        legacy_token_path: Optional[Path] = None,
        platform_name: Optional[str] = None,
    ) -> None:
        self._which = which_fn or shutil.which
        self._run = run_fn or self._default_run
        self._legacy_token_path = legacy_token_path or (Path.home() / ".config" / "colab-cli" / "token.json")
        self._platform = platform_name or sys.platform
        self._flows: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _default_run(
        cmd: list[str],
        *,
        input_text: Optional[str] = None,
        timeout: float = 30.0,
        env: Optional[dict[str, str]] = None,
    ) -> tuple[int, str, str]:
        try:
            proc = subprocess.run(
                cmd,
                input=input_text,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=timeout,
                env=env or child_env(),
            )
            return proc.returncode, proc.stdout or "", proc.stderr or ""
        except subprocess.TimeoutExpired:
            return 124, "", f"Command timed out after {timeout:.0f}s"
        except OSError as exc:
            return 127, "", str(exc)

    def _has_keyring_token(self, colab_python: Optional[str]) -> bool:
        if self._platform == "darwin":
            # Metadata-only check (NO -w flag): exits 0 without triggering Keychain password prompts
            rc, _, _ = self._run(
                [
                    "security",
                    "find-generic-password",
                    "-s",
                    KEYRING_SERVICE_NAME,
                    "-a",
                    KEYRING_USERNAME,
                ],
                timeout=5.0,
            )
            return rc == 0

        if not colab_python:
            return False
        rc, _, _ = self._run(
            [
                colab_python,
                "-c",
                "import keyring, sys; sys.exit(0 if keyring.get_password('google-colab-cli', 'oauth_token') else 1)",
            ],
            timeout=10.0,
        )
        return rc == 0

    def inspect(self, colab_bin: Optional[str] = None, *, check_live: bool = False) -> dict[str, Any]:
        """Inspect 3-state Google Colab readiness (`not_installed` / `not_logged_in` / `authorized` / `expired`)."""
        bin_path = resolve_colab_bin(colab_bin, which_fn=self._which)
        if not bin_path:
            return {
                "state": "not_installed",
                "installed": False,
                "authenticated": False,
                "colab_bin": None,
                "colab_python": None,
                "colab_version": None,
                "has_keyring_token": False,
                "has_legacy_token": False,
                "balance_cu": None,
                "usage_rate": None,
                "network_error": None,
                "install_cmd": INSTALL_COLAB_CMD,
                "message": "尚未安装 google-colab-cli，可点击一键安装或使用 AutoDL / SSH 节点。",
            }

        colab_python = resolve_colab_python(bin_path)
        rc_ver, out_ver, err_ver = self._run([bin_path, "version"], timeout=5.0)
        ver_lines = [ln.strip() for ln in (out_ver + "\n" + err_ver).splitlines() if ln.strip()]
        colab_version = ver_lines[0][:64] if (rc_ver == 0 and ver_lines) else "installed"

        has_keyring = self._has_keyring_token(colab_python)
        has_legacy = self._legacy_token_path.is_file()

        base = {
            "colab_bin": bin_path,
            "colab_python": colab_python,
            "colab_version": colab_version,
            "has_keyring_token": has_keyring,
            "has_legacy_token": has_legacy,
            "balance_cu": None,
            "usage_rate": None,
            "network_error": None,
            "install_cmd": INSTALL_COLAB_CMD,
        }

        if not has_keyring and not has_legacy:
            return {
                **base,
                "state": "not_logged_in",
                "installed": True,
                "authenticated": False,
                "message": "已安装 colab CLI，但尚未授权 Google 账号。",
            }

        if not check_live:
            return {
                **base,
                "state": "authorized",
                "installed": True,
                "authenticated": True,
                "message": "已检测到本地 Keychain 中的 Google Colab 授权凭证。",
            }

        rc_live, out_live, err_live = self._run([bin_path, "usage"], timeout=18.0)
        combined = f"{out_live}\n{err_live}".strip()
        if rc_live == 0:
            balance_cu = None
            usage_rate = None
            if mb := re.search(r"Current balance:\s*([\d.]+)", combined):
                balance_cu = float(mb.group(1))
            if mr := re.search(r"Usage rate:\s*([\d.]+)/hr", combined):
                usage_rate = float(mr.group(1))
            return {
                **base,
                "state": "authorized",
                "installed": True,
                "authenticated": True,
                "balance_cu": balance_cu,
                "usage_rate": usage_rate,
                "message": "Google Colab 账号已授权且连通正常。",
            }

        if is_auth_required_error(combined):
            return {
                **base,
                "state": "expired",
                "installed": True,
                "authenticated": False,
                "message": "Google 授权凭证已失效或被撤销，请重新点击「连接 Google 账号」。",
            }

        if is_network_error(combined):
            return {
                **base,
                "state": "authorized",
                "installed": True,
                "authenticated": True,
                "network_error": combined[:240],
                "message": "本地已有授权凭证，但当前网络访问 Google 失败（请检查本机代理设置）。",
            }

        return {
            **base,
            "state": "authorized",
            "installed": True,
            "authenticated": True,
            "network_error": combined[:240],
            "message": "已检测到本地凭证，但实时校验返回异常。",
        }

    def start_oauth(self, colab_bin: Optional[str] = None) -> dict[str, Any]:
        """Generate a Google OAuth2 authorization URL and hold its PKCE code_verifier in memory."""
        bin_path = resolve_colab_bin(colab_bin, which_fn=self._which)
        if not bin_path:
            raise RuntimeError("尚未安装 google-colab-cli，请先安装后再授权。")
        colab_python = resolve_colab_python(bin_path)
        if not colab_python:
            raise RuntimeError(f"无法定位 {bin_path} 对应的 Python 环境。")

        rc, out, err = self._run([colab_python, "-c", _START_OAUTH_SCRIPT], timeout=15.0)
        if rc != 0:
            detail = (err or out).strip()[:240]
            raise RuntimeError(f"生成 Google 授权链接失败：{detail}")

        try:
            data = json.loads(out.strip().splitlines()[-1])
            auth_url = str(data["auth_url"])
        except Exception as exc:
            raise RuntimeError(f"解析 Google 授权链接失败：{exc}") from exc

        flow_id = secrets.token_urlsafe(16)
        now = time.time()
        with self._lock:
            expired = [k for k, v in self._flows.items() if now - float(v.get("created_at", 0)) > FLOW_TTL_SECONDS]
            for k in expired:
                self._flows.pop(k, None)
            if len(self._flows) >= 16:
                oldest = min(self._flows.items(), key=lambda item: float(item[1].get("created_at", 0)))[0]
                self._flows.pop(oldest, None)
            self._flows[flow_id] = {
                "code_verifier": data.get("code_verifier"),
                "created_at": now,
            }

        return {
            "ok": True,
            "flow_id": flow_id,
            "auth_url": auth_url,
            "expires_in": FLOW_TTL_SECONDS,
        }

    def complete_oauth(
        self,
        flow_id: str,
        raw_code: str,
        colab_bin: Optional[str] = None,
    ) -> dict[str, Any]:
        """Exchange pasted Google authorization code for tokens and save into colab-cli's Keychain."""
        fid = (flow_id or "").strip()
        code = extract_auth_code(raw_code)
        if not fid:
            raise ValueError("缺少授权会话 ID（flow_id），请重新点击「连接 Google 账号」。")
        if not code:
            raise ValueError("请粘贴 Google 页面返回的授权码（Authorization Code）。")

        with self._lock:
            entry = self._flows.get(fid)
        if not entry or (time.time() - float(entry.get("created_at", 0))) > FLOW_TTL_SECONDS:
            with self._lock:
                self._flows.pop(fid, None)
            raise ValueError("当前授权会话已过期，请重新点击「连接 Google 账号」。")

        bin_path = resolve_colab_bin(colab_bin, which_fn=self._which)
        if not bin_path:
            raise RuntimeError("尚未安装 google-colab-cli，请先安装后再授权。")
        colab_python = resolve_colab_python(bin_path)
        if not colab_python:
            raise RuntimeError(f"无法定位 {bin_path} 对应的 Python 环境。")

        payload = json.dumps({
            "code": code,
            "code_verifier": entry.get("code_verifier"),
        })
        rc, out, err = self._run(
            [colab_python, "-c", _COMPLETE_OAUTH_SCRIPT],
            input_text=payload,
            timeout=45.0,
        )
        if rc != 0:
            combined = f"{err}\n{out}".strip()
            low = combined.lower()
            if "invalid_grant" in low:
                raise RuntimeError("授权码无效或已过期（invalid_grant），请重新获取授权码再试。")
            if is_network_error(combined):
                raise RuntimeError("连接 Google 换取凭证失败，请检查本机网络或代理设置后重试。")
            raise RuntimeError(f"Google 授权换票失败：{combined[:260]}")

        with self._lock:
            self._flows.pop(fid, None)

        return {
            "ok": True,
            "auth": self.inspect(bin_path, check_live=True),
        }

    def logout(self, colab_bin: Optional[str] = None) -> dict[str, Any]:
        """Remove local google-colab-cli OAuth token from OS keyring and legacy file."""
        with self._lock:
            self._flows.clear()

        bin_path = resolve_colab_bin(colab_bin, which_fn=self._which)
        colab_python = resolve_colab_python(bin_path) if bin_path else None

        if self._platform == "darwin":
            self._run(
                [
                    "security",
                    "delete-generic-password",
                    "-s",
                    KEYRING_SERVICE_NAME,
                    "-a",
                    KEYRING_USERNAME,
                ],
                timeout=8.0,
            )

        if colab_python and (self._platform != "darwin" or self._has_keyring_token(colab_python)):
            self._run(
                [
                    colab_python,
                    "-c",
                    (
                        "import keyring\n"
                        "try:\n"
                        "    keyring.delete_password('google-colab-cli', 'oauth_token')\n"
                        "except Exception:\n"
                        "    pass\n"
                    ),
                ],
                timeout=10.0,
            )

        try:
            self._legacy_token_path.unlink(missing_ok=True)
        except OSError:
            pass

        return {
            "ok": True,
            "auth": self.inspect(bin_path, check_live=False),
        }

    def install_cli(self) -> dict[str, Any]:
        """Install google-colab-cli using `uv tool install google-colab-cli`."""
        uv_bin = self._which("uv", path=child_env().get("PATH"))
        if not uv_bin:
            raise RuntimeError("未检测到 uv，请先在终端安装：curl -LsSf https://astral.sh/uv/install.sh | sh")

        rc, out, err = self._run([uv_bin, "tool", "install", "google-colab-cli"], timeout=180.0)
        if rc != 0:
            detail = (err or out).strip()[-280:]
            raise RuntimeError(f"安装 google-colab-cli 失败：{detail}")

        new_bin = resolve_colab_bin(None, which_fn=self._which)
        return {
            "ok": True,
            "colab_bin": new_bin,
            "output": (out or err).strip()[:400],
            "auth": self.inspect(new_bin, check_live=False),
        }
