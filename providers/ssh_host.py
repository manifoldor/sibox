"""Active SSH / self-hosted GPU node provider adapter (~/.ssh/config & custom hosts)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import re
import shlex
import time
from typing import Any, Optional

from .base import (
    AcceleratorSpec,
    BaseProvider,
    BillingInfo,
    ProviderCapabilities,
    ProviderInfo,
    SessionStatus,
)


def detect_ssh_hosts(ssh_config_path: Optional[Path] = None) -> list[str]:
    """Parse ~/.ssh/config Host entries, excluding wildcards and colab-* aliases."""
    cfg_path = ssh_config_path or (Path.home() / ".ssh" / "config")
    if not cfg_path.is_file():
        return []
    hosts: list[str] = []
    seen: set[str] = set()
    try:
        text = cfg_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return []

    for line in text.splitlines():
        m = re.match(r"^\s*Host\s+(.+)$", line, flags=re.IGNORECASE)
        if not m:
            continue
        for token in m.group(1).split():
            tok = token.strip()
            if not tok or "*" in tok or "?" in tok:
                continue
            if tok.startswith("colab-") or tok == "sibox-colab":
                continue
            if tok not in seen:
                seen.add(tok)
                hosts.append(tok)
    return hosts


def _load_hosts_meta(meta_path: Optional[Path]) -> dict[str, dict[str, Any]]:
    if not meta_path or not meta_path.is_file():
        return {}
    try:
        raw = json.loads(meta_path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return raw
    except Exception:
        pass
    return {}


class SSHHostProvider(BaseProvider):
    """Concrete BaseProvider managing self-hosted SSH GPU machines cleanly inside $HOME/sibox."""

    def __init__(
        self,
        ssh_config_path: Optional[Path] = None,
        hosts_meta_path: Optional[Path] = None,
    ) -> None:
        self.ssh_config_path = ssh_config_path
        self.hosts_meta_path = hosts_meta_path
        self._host_cache: dict[str, dict[str, Any]] = {}
        self._last_probe_all_at: float = 0.0
        self._active_sessions: dict[str, SessionStatus] = {}

    @staticmethod
    def host_from_session(session_name: str) -> str:
        if session_name.startswith("ssh:"):
            parts = session_name.split(":", 2)
            if len(parts) >= 2 and parts[1]:
                return parts[1]
        return session_name

    def detected_hosts(self) -> list[str]:
        hosts = detect_ssh_hosts(self.ssh_config_path)
        meta = _load_hosts_meta(self.hosts_meta_path)
        allow = meta.get("hosts") if isinstance(meta.get("hosts"), list) else None
        if allow:
            return [h for h in allow if isinstance(h, str)]
        return hosts

    def info(self) -> ProviderInfo:
        hosts = self.detected_hosts()
        host_preview = ", ".join(hosts) if hosts else "未检测到 Host"
        return ProviderInfo(
            id="ssh_host",
            name="SSH 节点",
            status="active",
            adapter_class="SSHHostProvider",
            subtitle=f"{len(hosts)} 台节点" if hosts else "未配置",
            description=f"读取 ~/.ssh/config ({host_preview}) · 独立 venv 与安全进程释放。",
            capabilities=ProviderCapabilities(
                ephemeral_vm=False,
                supports_billing=False,
                supports_auto_grab=False,
                supports_drivemount=False,
            ),
            meta={
                "detected_hosts": hosts,
                "probed": self._host_cache,
            },
        )

    def ssh_target(self, session_name: str) -> str:
        return self.host_from_session(session_name)

    def ssh_base_args(self, session_name: str) -> list[str]:
        alias = self.host_from_session(session_name)
        return [
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ServerAliveCountMax=3",
            alias,
        ]

    def remote_root(self, session_name: str) -> str:
        alias = self.host_from_session(session_name)
        cached = self._host_cache.get(alias) or {}
        home = cached.get("home")
        if home:
            return f"{home.rstrip('/')}/sibox"
        return "sibox"

    @staticmethod
    def build_release_pid_file_cmd(pid_file_path: str) -> str:
        """Build a strict PID-only cleanup script targeting one specific PID file."""
        q_pid = shlex.quote(pid_file_path)
        return (
            f"PID_FILE={q_pid}; "
            'if [ -f "$PID_FILE" ]; then '
            'while read -r pid; do '
            'case "$pid" in ""|*[!0-9]*) continue;; esac; '
            'kill -TERM "$pid" 2>/dev/null || true; '
            'done < "$PID_FILE"; '
            'sleep 1; '
            'while read -r pid; do '
            'case "$pid" in ""|*[!0-9]*) continue;; esac; '
            'kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null || true; '
            'done < "$PID_FILE"; '
            'rm -f "$PID_FILE"; '
            "fi; "
            "echo SIBOX_RELEASED"
        )

    @staticmethod
    def build_release_cmd(remote_root: str) -> str:
        """Build a strict PID-only cleanup script (never shuts down or reboots host)."""
        return SSHHostProvider.build_release_pid_file_cmd(f"{remote_root.rstrip('/')}/.sibox_pids")

    async def probe_host(self, alias: str) -> dict[str, Any]:
        """Run a fast, strictly read-only probe over SSH to inspect home dir, GPU, and disk."""
        probe_cmd = (
            'printf "HOME=%s\\n" "$HOME"; '
            'nvidia-smi --query-gpu=name,memory.total,utilization.gpu --format=csv,noheader,nounits 2>/dev/null | head -n 1 | awk \'{print "GPU=" $0}\' || true; '
            'df -BG --output=size,avail "$HOME" 2>/dev/null | tail -n 1 | awk \'{print "DISK=" $1 "/" $2}\' || true'
        )
        proc = await asyncio.create_subprocess_exec(
            "ssh",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=3",
            alias,
            probe_cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        info: dict[str, Any] = {
            "host": alias,
            "online": False,
            "home": None,
            "gpu_name": None,
            "vram_gib": None,
            "gpu_util_pct": None,
            "disk_summary": None,
            "checked_at": time.time(),
            "error": None,
        }
        try:
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=5.0)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            info["error"] = "连接超时"
            self._host_cache[alias] = info
            return info

        if proc.returncode != 0:
            info["error"] = err_b.decode("utf-8", "replace").strip() or f"SSH exit {proc.returncode}"
            self._host_cache[alias] = info
            return info

        info["online"] = True
        text = out_b.decode("utf-8", "replace")
        for line in text.splitlines():
            if line.startswith("HOME="):
                info["home"] = line[5:].strip()
            elif line.startswith("GPU="):
                cols = [c.strip() for c in line[4:].split(",")]
                if len(cols) >= 2 and cols[0]:
                    info["gpu_name"] = cols[0]
                    try:
                        info["vram_gib"] = round(float(cols[1]) / 1024.0, 1)
                    except ValueError:
                        pass
                if len(cols) >= 3:
                    try:
                        info["gpu_util_pct"] = int(float(cols[2]))
                    except ValueError:
                        pass
            elif line.startswith("DISK="):
                info["disk_summary"] = line[5:].strip()
        self._host_cache[alias] = info
        return info

    async def probe_all_hosts(self, force: bool = False) -> list[dict[str, Any]]:
        now = time.time()
        hosts = self.detected_hosts()
        if not hosts:
            return []
        if not force and (now - self._last_probe_all_at) < 45.0 and all(h in self._host_cache for h in hosts):
            return [self._host_cache[h] for h in hosts]
        results = await asyncio.gather(*(self.probe_host(h) for h in hosts))
        self._last_probe_all_at = time.time()
        return list(results)

    def list_accelerators(self) -> list[AcceleratorSpec]:
        specs: list[AcceleratorSpec] = []
        for alias in self.detected_hosts():
            c = self._host_cache.get(alias) or {}
            gpu_name = c.get("gpu_name") or "SSH GPU 节点"
            vram = f"{c['vram_gib']} GiB VRAM" if c.get("vram_gib") is not None else "待探测显存"
            disk = c.get("disk_summary") or "常驻磁盘"
            online = c.get("online")
            badge = "在线 SSH" if online is True else ("离线" if online is False else "待探测")
            specs.append(
                AcceleratorSpec(
                    id=alias,
                    name=f"{alias} · {gpu_name}",
                    kind="GPU",
                    vram=vram,
                    ram="宿主机内存",
                    disk=str(disk),
                    rate_cu_hr=0.0,
                    badge=badge,
                    supports_high_mem=False,
                    online=online,
                    extra={"home": c.get("home"), "error": c.get("error")},
                )
            )
        return specs

    async def get_status(self, session_name: str) -> SessionStatus:
        alias = self.host_from_session(session_name)
        st = self._active_sessions.get(session_name) or self._active_sessions.get(alias)
        if st and st.active:
            return st
        return SessionStatus(active=False, session_name=session_name, hardware=alias)

    async def list_active_sessions(self) -> list[SessionStatus]:
        return [s for s in self._active_sessions.values() if s.active]

    async def get_billing(self) -> BillingInfo:
        return BillingInfo(balance=None, unit="SSH", usage_rate=0.0, active_assignments=len(self._active_sessions))

    async def allocate(
        self,
        session_name: str,
        accelerator: str,
        high_mem: bool = False,
    ) -> tuple[int, str]:
        alias = self.host_from_session(accelerator or session_name)
        probe = await self.probe_host(alias)
        if not probe.get("online"):
            return 1, probe.get("error") or f"SSH 节点 {alias} 不可达"

        root_dir = self.remote_root(alias)
        proc = await asyncio.create_subprocess_exec(
            *self.ssh_base_args(alias),
            f"mkdir -p {shlex.quote(root_dir)} && echo SIBOX_OK",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out_b, _ = await proc.communicate()
        out = out_b.decode("utf-8", "replace").strip()
        if proc.returncode == 0:
            self._active_sessions[session_name] = SessionStatus(
                active=True,
                session_name=session_name,
                session_id=f"ssh-{alias}",
                hardware=probe.get("gpu_name") or alias,
                shape=probe.get("disk_summary") or "SSH Host",
                vm_status="ONLINE",
            )
        return proc.returncode or 0, out

    async def stop(self, session_name: str) -> tuple[int, str]:
        """Release ONLY Sibox-tracked processes; never shutdown/reboot the SSH host."""
        alias = self.host_from_session(session_name)
        root_dir = self.remote_root(alias)
        release_cmd = self.build_release_cmd(root_dir)
        proc = await asyncio.create_subprocess_exec(
            *self.ssh_base_args(alias),
            release_cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
            out = out_b.decode("utf-8", "replace").strip()
            rc = proc.returncode or 0
        except Exception as exc:
            rc, out = 1, str(exc)
        self._active_sessions.pop(session_name, None)
        self._active_sessions.pop(alias, None)
        return rc, out

    async def stop_pid_file(self, alias: str, pid_file_path: str) -> tuple[int, str]:
        """Release processes tracked in a specific PID file without disturbing interactive sessions."""
        alias_clean = self.host_from_session(alias)
        release_cmd = self.build_release_pid_file_cmd(pid_file_path)
        proc = await asyncio.create_subprocess_exec(
            *self.ssh_base_args(alias_clean),
            release_cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
            return proc.returncode or 0, out_b.decode("utf-8", "replace").strip()
        except Exception as exc:
            return 1, str(exc)

    async def upload_file(
        self,
        session_name: str,
        local_path: str,
        remote_path: str,
    ) -> tuple[int, str]:
        alias = self.host_from_session(session_name)
        parent = str(Path(remote_path).parent)
        mkdir_proc = await asyncio.create_subprocess_exec(
            *self.ssh_base_args(alias),
            f"mkdir -p {shlex.quote(parent)}",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        await mkdir_proc.communicate()

        scp_proc = await asyncio.create_subprocess_exec(
            "scp",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=10",
            local_path,
            f"{alias}:{remote_path}",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out_b, _ = await scp_proc.communicate()
        return scp_proc.returncode or 0, out_b.decode("utf-8", "replace").strip()
