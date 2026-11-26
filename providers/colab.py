"""Google Colab compute provider backed by google-colab-cli."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import shutil
from typing import Optional

from core.colab_auth import is_auth_required_error
from core.config import child_env

from .base import (
    AcceleratorSpec,
    BaseProvider,
    BillingInfo,
    ProviderCapabilities,
    ProviderInfo,
    SessionStatus,
)


COLAB_ACCELERATORS: list[AcceleratorSpec] = [
    AcceleratorSpec(
        id="G4",
        name="G4 · RTX PRO 6000 Blackwell",
        kind="GPU",
        vram="95.0 GiB VRAM",
        ram="181 GB RAM",
        disk="236 GB SSD",
        rate_cu_hr=10.05,
        badge="旗舰 96G",
        supports_high_mem=True,
    ),
    AcceleratorSpec(
        id="H100",
        name="H100 SXM",
        kind="GPU",
        vram="80.0 GiB HBM3",
        ram="167 GB RAM",
        disk="236 GB SSD",
        rate_cu_hr=13.80,
        badge="FP8 极速",
        supports_high_mem=True,
    ),
    AcceleratorSpec(
        id="A100",
        name="A100 SXM",
        kind="GPU",
        vram="80.0 GiB HBM2e",
        ram="167 GB RAM",
        disk="236 GB SSD",
        rate_cu_hr=11.40,
        badge="训练均衡",
        supports_high_mem=True,
    ),
    AcceleratorSpec(
        id="L4",
        name="L4 Ada",
        kind="GPU",
        vram="24.0 GiB VRAM",
        ram="53 GB RAM",
        disk="166 GB SSD",
        rate_cu_hr=1.96,
        badge="高性价比",
        supports_high_mem=False,
    ),
    AcceleratorSpec(
        id="T4",
        name="T4 Turing",
        kind="GPU",
        vram="15.0 GiB VRAM",
        ram="12.7 GB RAM",
        disk="112 GB SSD",
        rate_cu_hr=1.15,
        badge="轻量调试",
        supports_high_mem=True,
    ),
    AcceleratorSpec(
        id="V6E1",
        name="TPU v6e-1",
        kind="TPU",
        vram="32.0 GiB HBM",
        ram="170 GB RAM",
        disk="200 GB SSD",
        rate_cu_hr=2.85,
        badge="JAX 矩阵",
        supports_high_mem=False,
    ),
    AcceleratorSpec(
        id="V5E1",
        name="TPU v5e-1",
        kind="TPU",
        vram="16.0 GiB HBM",
        ram="47 GB RAM",
        disk="200 GB SSD",
        rate_cu_hr=1.65,
        badge="JAX 入门",
        supports_high_mem=False,
    ),
]

_ACCEL_MAP: dict[str, AcceleratorSpec] = {spec.id: spec for spec in COLAB_ACCELERATORS}
_SESSION_RE = re.compile(
    r"\[([^\]]+)\]\s+(\S+)\s+\|\s+Hardware:\s+([^|]+)\|\s+Shape:\s+([^|\n]+)"
)
_MANAGED_START = "# >>> sibox-managed >>>"
_MANAGED_END = "# <<< sibox-managed <<<"


def _default_colab_bin() -> str:
    which_bin = shutil.which("colab")
    if which_bin:
        return which_bin
    for candidate in (
        Path.home() / ".local" / "bin" / "colab",
        Path("/opt/homebrew/bin/colab"),
        Path("/usr/local/bin/colab"),
    ):
        if candidate.is_file():
            return str(candidate)
    return "colab"


def _default_ssh_identity() -> str:
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519", "id_ecdsa", "id_rsa"):
        if (ssh_dir / name).is_file():
            return f"~/.ssh/{name}"
    return "~/.ssh/id_ed25519"


def _subprocess_env(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    return child_env(extra)


class ColabProvider(BaseProvider):
    """Concrete Google Colab provider wrapping colab CLI and OpenSSH ProxyCommand."""

    def __init__(self, colab_bin: Optional[str] = None) -> None:
        self.colab_bin = colab_bin or _default_colab_bin()

    def refresh_bin(self) -> str:
        self.colab_bin = _default_colab_bin()
        return self.colab_bin

    def info(self) -> ProviderInfo:
        return ProviderInfo(
            id="colab",
            name="Google Colab",
            status="active",
            adapter_class="ColabProvider",
            subtitle="已激活",
            description="OAuth2 钥匙串授权 · 支持 GPU (G4–T4) 与 TPU (v6e1/v5e1)。",
            capabilities=ProviderCapabilities(
                ephemeral_vm=True,
                supports_billing=True,
                supports_auto_grab=True,
                supports_drivemount=True,
            ),
            meta={
                "colab_bin": self.colab_bin,
                "supports_tpu": True,
                "supports_gpu": True,
            },
        )

    def remote_root(self, session_name: str) -> str:
        return "/content"

    def ssh_target(self, session_name: str) -> str:
        return "root@colab-runtime"

    async def mount_drive(self, session_name: str, mount_path: str = "/content/drive") -> tuple[int, str]:
        """Mount Google Drive inside an active Colab runtime via colab drivemount."""
        return await self._run(
            [self.colab_bin, "drivemount", "-s", session_name, mount_path],
            timeout=60.0,
        )

    def list_accelerators(self) -> list[AcceleratorSpec]:
        return list(COLAB_ACCELERATORS)

    def get_accelerator(self, accelerator_id: str) -> AcceleratorSpec:
        key = accelerator_id.upper().strip()
        if key not in _ACCEL_MAP:
            raise ValueError(f"Unsupported Colab accelerator: {accelerator_id}")
        return _ACCEL_MAP[key]

    def build_allocate_cmd(
        self,
        session_name: str,
        accelerator: str,
        high_mem: bool = False,
    ) -> list[str]:
        spec = self.get_accelerator(accelerator)
        if spec.kind == "TPU":
            return [self.colab_bin, "new", "-s", session_name, "--tpu", spec.id]
        cmd = [self.colab_bin, "new", "-s", session_name, "--gpu", spec.id]
        if high_mem and spec.supports_high_mem:
            cmd.append("--high-mem")
        return cmd

    async def _run(
        self,
        cmd: list[str],
        timeout: float = 30.0,
        env_extra: Optional[dict[str, str]] = None,
    ) -> tuple[int, str]:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=_subprocess_env(env_extra),
        )
        try:
            out_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, f"Command timed out ({timeout}s): {' '.join(cmd)}"
        return proc.returncode or 0, out_bytes.decode("utf-8", errors="replace")

    async def list_active_sessions(self) -> list[SessionStatus]:
        rc, out = await self._run([self.colab_bin, "sessions"], timeout=20.0)
        if rc != 0:
            return []
        sessions: list[SessionStatus] = []
        for line in out.splitlines():
            m = _SESSION_RE.search(line)
            if m:
                sessions.append(
                    SessionStatus(
                        active=True,
                        session_name=m.group(1).strip(),
                        session_id=m.group(2).strip(),
                        hardware=m.group(3).strip(),
                        shape=m.group(4).strip(),
                    )
                )
        return sessions

    async def get_status(self, session_name: str) -> SessionStatus:
        sessions = await self.list_active_sessions()
        match = next((s for s in sessions if s.session_name == session_name), None)
        if not match:
            return SessionStatus(active=False, session_name=session_name)

        rc_st, out_st = await self._run(
            [self.colab_bin, "status", "-s", session_name],
            timeout=20.0,
        )
        # Note: colab status exits 0 even when missing; verify Hardware: presence
        if rc_st == 0 and "Hardware:" in out_st:
            if ms := re.search(r"Status:\s*(\S+)", out_st):
                match.vm_status = ms.group(1).strip()
        return match

    async def get_billing(self) -> BillingInfo:
        rc, out = await self._run([self.colab_bin, "usage"], timeout=20.0)
        if rc != 0:
            if is_auth_required_error(out):
                return BillingInfo(error="Google Colab 尚未登录或授权已过期，请点击「连接 Google 账号」完成授权。")
            return BillingInfo(error=out.strip() or "colab usage failed")
        balance: Optional[float] = None
        usage_rate = 0.0
        active_assignments = 0
        if mb := re.search(r"Current balance:\s*([\d.]+)", out):
            balance = float(mb.group(1))
        if mr := re.search(r"Usage rate:\s*([\d.]+)/hr", out):
            usage_rate = float(mr.group(1))
        if ma := re.search(r"Active assignments:\s*(\d+)", out):
            active_assignments = int(ma.group(1))
        return BillingInfo(
            balance=balance,
            unit="CU",
            usage_rate=usage_rate,
            active_assignments=active_assignments,
        )

    async def allocate(
        self,
        session_name: str,
        accelerator: str,
        high_mem: bool = False,
    ) -> tuple[int, str]:
        cmd = self.build_allocate_cmd(session_name, accelerator, high_mem=high_mem)
        return await self._run(
            cmd,
            timeout=90.0,
            env_extra={"COLAB_CLI_ASSIGN_RETRIES": "0"},
        )

    async def stop(self, session_name: str) -> tuple[int, str]:
        return await self._run([self.colab_bin, "stop", "-s", session_name], timeout=45.0)

    async def upload_file(
        self,
        session_name: str,
        local_path: str,
        remote_path: str,
    ) -> tuple[int, str]:
        return await self._run(
            [self.colab_bin, "upload", "-s", session_name, local_path, remote_path],
            timeout=120.0,
        )

    def ssh_base_args(self, session_name: str) -> list[str]:
        identity = _default_ssh_identity()
        return [
            "ssh",
            "-o",
            f"ProxyCommand={self.colab_bin} ssh --proxy-mode -s {session_name}",
            "-o",
            f"IdentityFile={identity}",
            "-o",
            "StrictHostKeyChecking=no",
            "-o",
            "UserKnownHostsFile=/dev/null",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ServerAliveCountMax=3",
            "root@colab-runtime",
        ]

    def render_ssh_alias_block(self, alias: str = "sibox-colab", session_name: str = "sibox-default") -> str:
        identity = _default_ssh_identity()
        return (
            f"{_MANAGED_START}\n"
            f"Host {alias}\n"
            f"    User root\n"
            f"    HostName colab-runtime\n"
            f"    IdentityFile {identity}\n"
            f"    StrictHostKeyChecking no\n"
            f"    UserKnownHostsFile /dev/null\n"
            f"    ServerAliveInterval 30\n"
            f"    ServerAliveCountMax 3\n"
            f"    ProxyCommand {self.colab_bin} ssh --proxy-mode -s {session_name}\n"
            f"{_MANAGED_END}\n"
        )

    def ensure_ssh_alias(
        self,
        alias: str = "sibox-colab",
        session_name: str = "sibox-default",
        ssh_config_path: Optional[Path] = None,
    ) -> Path:
        """Safely insert or update ONLY the fenced sibox-managed block in ~/.ssh/config."""
        cfg_path = ssh_config_path or (Path.home() / ".ssh" / "config")
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        existing = cfg_path.read_text(encoding="utf-8", errors="ignore") if cfg_path.is_file() else ""
        block = self.render_ssh_alias_block(alias=alias, session_name=session_name)

        pattern = re.compile(
            rf"{re.escape(_MANAGED_START)}[\s\S]*?{re.escape(_MANAGED_END)}\n?",
            re.MULTILINE,
        )
        if pattern.search(existing):
            updated = pattern.sub(block, existing, count=1)
        else:
            sep = "\n\n" if existing and not existing.endswith("\n\n") else ("\n" if existing and not existing.endswith("\n") else "")
            updated = f"{existing}{sep}{block}"

        cfg_path.write_text(updated, encoding="utf-8")
        try:
            os.chmod(cfg_path, 0o600)
        except OSError:
            pass
        return cfg_path
