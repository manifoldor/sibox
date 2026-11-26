"""Single-SSH ControlMaster multi-port tunnel, multiplexed exec, and bidirectional rsync."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import socket
import tempfile
from typing import Any, Callable, Optional
import urllib.error
import urllib.request

from providers.base import BaseProvider

from .config import child_env
from .profiles import PortSpec


def probe_port_open(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def probe_http_ready(url: str, timeout: float = 1.0) -> bool:
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except (urllib.error.URLError, ValueError, OSError, TimeoutError):
        return False


class TunnelManager:
    """Manages ONE ControlMaster SSH connection carrying N forwarded ports + multiplexed rsync/exec."""

    def __init__(self, log_cb: Optional[Callable[[str, str], None]] = None) -> None:
        self.log_cb = log_cb
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.watch_task: Optional[asyncio.Task[Any]] = None
        self.session_name: Optional[str] = None
        self.ssh_target: Optional[str] = None
        self.ports: list[PortSpec] = []
        self.forwarded_ports: list[PortSpec] = []
        self.skipped_ports: list[int] = []
        self.sock_path: Optional[Path] = None

    def _log(self, msg: str) -> None:
        if self.log_cb:
            self.log_cb("tunnel", msg)

    @staticmethod
    def control_socket_path(session_name: str) -> Path:
        # Keep strictly under macOS sun_path 104-char limit
        safe = re.sub(r"[^a-zA-Z0-9_-]", "_", session_name)[:28] or "default"
        return Path(f"/tmp/sibox-cm-{safe}.sock")

    def build_ssh_cmd(
        self,
        provider: BaseProvider,
        session_name: str,
        ports: list[PortSpec],
        sock_path: Optional[Path] = None,
    ) -> list[str]:
        """Build ONE OpenSSH ControlMaster argv forwarding multiple ports cleanly."""
        sock = sock_path or self.control_socket_path(session_name)
        base = provider.ssh_base_args(session_name)
        if not base or base[0] != "ssh":
            raise ValueError("Provider ssh_base_args must begin with 'ssh'")

        target = base[-1]
        opts = base[1:-1]
        cmd = [
            "ssh",
            "-M",
            "-S",
            str(sock),
            "-o",
            "ControlPersist=no",
            "-o",
            "ExitOnForwardFailure=yes",
            "-N",
        ]
        for p in ports:
            cmd.extend(["-L", f"127.0.0.1:{p.local}:127.0.0.1:{p.remote}"])
        cmd.extend(opts)
        cmd.append(target)
        return cmd

    def _rsync_rsh(
        self,
        provider: BaseProvider,
        session_name: str,
        control_sock: Optional[Path] = None,
        ssh_config_path: Optional[Path] = None,
    ) -> str:
        if control_sock is not None:
            return f"ssh -S {control_sock}"
        if ssh_config_path is not None:
            return f"ssh -F {ssh_config_path}"
        base = provider.ssh_base_args(session_name)
        return " ".join(base[:-1])

    def build_rsync_pull_cmd(
        self,
        provider: BaseProvider,
        session_name: str,
        remote_dir: str,
        local_dir: Path,
        control_sock: Optional[Path] = None,
        ssh_config_path: Optional[Path] = None,
    ) -> list[str]:
        """Build portable macOS openrsync-compatible pull command."""
        target = provider.ssh_target(session_name)
        rsh = self._rsync_rsh(provider, session_name, control_sock=control_sock, ssh_config_path=ssh_config_path)
        src = f"{target}:{remote_dir.rstrip('/')}/"
        dst = f"{str(local_dir).rstrip('/')}/"
        return ["rsync", "-az", "--partial", "--stats", "-e", rsh, src, dst]

    def build_rsync_push_cmd(
        self,
        provider: BaseProvider,
        session_name: str,
        local_path: Path,
        remote_dir: str,
        control_sock: Optional[Path] = None,
        ssh_config_path: Optional[Path] = None,
    ) -> list[str]:
        """Build portable macOS openrsync-compatible push command."""
        target = provider.ssh_target(session_name)
        rsh = self._rsync_rsh(provider, session_name, control_sock=control_sock, ssh_config_path=ssh_config_path)
        src = f"{str(local_path).rstrip('/')}/" if local_path.is_dir() else str(local_path)
        dst = f"{target}:{remote_dir.rstrip('/')}/"
        return ["rsync", "-az", "--partial", "--stats", "-e", rsh, src, dst]

    @staticmethod
    def _write_temp_ssh_config(provider: BaseProvider, session_name: str) -> Path:
        """Render an option-safe OpenSSH config file so openrsync -e avoids space splitting."""
        base = provider.ssh_base_args(session_name)
        target = provider.ssh_target(session_name)
        host_token = target.split("@", 1)[-1]
        user_token = target.split("@", 1)[0] if "@" in target else ""
        lines = [f"Host {host_token}"]
        if user_token:
            lines.append(f"    User {user_token}")
        i = 1
        while i < len(base) - 1:
            tok = base[i]
            if tok == "-p" and i + 1 < len(base) - 1:
                lines.append(f"    Port {base[i + 1]}")
                i += 2
            elif tok == "-i" and i + 1 < len(base) - 1:
                lines.append(f"    IdentityFile {base[i + 1]}")
                i += 2
            elif tok == "-o" and i + 1 < len(base) - 1:
                opt = base[i + 1]
                if "=" in opt:
                    k, v = opt.split("=", 1)
                    lines.append(f"    {k} {v}")
                i += 2
            else:
                i += 1
        fd, path_str = tempfile.mkstemp(prefix="sibox-rsync-", suffix=".cfg", dir="/tmp")
        os.close(fd)
        p = Path(path_str)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            os.chmod(p, 0o600)
        except OSError:
            pass
        return p

    def is_process_running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def is_control_alive(
        self,
        session_name: Optional[str] = None,
        ssh_target: Optional[str] = None,
    ) -> bool:
        sock = self.sock_path or (self.control_socket_path(session_name) if session_name else None)
        if not sock or not sock.exists():
            return False
        target = ssh_target or self.ssh_target or "root@colab-runtime"
        proc = await asyncio.create_subprocess_exec(
            "ssh",
            "-S",
            str(sock),
            "-O",
            "check",
            target,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        rc = await proc.wait()
        return rc == 0

    @staticmethod
    def _port_pair_set(ports: list[PortSpec]) -> set[tuple[int, int]]:
        return {(int(p.local), int(p.remote)) for p in ports}

    async def start(
        self,
        provider: BaseProvider,
        session_name: str,
        ports: list[PortSpec],
    ) -> dict[str, Any]:
        if (
            self.is_process_running()
            and self.session_name == session_name
            and self._port_pair_set(self.ports) == self._port_pair_set(ports)
        ):
            return {"ok": True, "message": "多端口 SSH 复用隧道已在运行"}

        if self.is_process_running():
            await self.stop()

        sock = self.control_socket_path(session_name)
        if sock.exists():
            try:
                sock.unlink()
            except OSError:
                pass

        usable: list[PortSpec] = []
        skipped: list[int] = []
        for p in ports:
            if await asyncio.to_thread(probe_port_open, "127.0.0.1", p.local, 0.2):
                skipped.append(p.local)
                self._log(f"警告：本地端口 :{p.local} ({p.label}) 已被占用，本轮跳过转发该端口。")
            else:
                usable.append(p)

        if not usable:
            return {"ok": False, "message": f"目标端口均已被占用 ({skipped})"}

        target = provider.ssh_target(session_name)
        cmd = self.build_ssh_cmd(provider, session_name, usable, sock_path=sock)
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            env=child_env(),
        )
        self.proc = proc
        self.session_name = session_name
        self.ssh_target = target
        self.ports = list(ports)
        self.forwarded_ports = usable
        self.skipped_ports = skipped
        self.sock_path = sock

        port_summary = ", ".join(f":{p.local}->{p.remote}" for p in usable)
        self._log(f"正在建立单连接多端口 SSH 隧道 [{port_summary}] (target={target})...")

        async def _watch() -> None:
            if proc.stdout:
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace").strip()
                    if text:
                        self._log(text)
            rc = await proc.wait()
            self._log(f"SSH 复用隧道已关闭 (exit={rc})")
            if sock.exists():
                try:
                    sock.unlink()
                except OSError:
                    pass

        self.watch_task = asyncio.create_task(_watch())
        return {"ok": True, "message": f"已启动单 SSH 复用隧道 ({port_summary})"}

    async def stop(self) -> bool:
        was_open = False
        sock = self.sock_path
        target = self.ssh_target or "root@colab-runtime"
        if sock and sock.exists():
            was_open = True
            proc_exit = await asyncio.create_subprocess_exec(
                "ssh",
                "-S",
                str(sock),
                "-O",
                "exit",
                target,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                await asyncio.wait_for(proc_exit.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                proc_exit.kill()

        if self.proc is not None and self.proc.returncode is None:
            was_open = True
            self._log("正在断开本地 SSH 复用隧道...")
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                try:
                    os.killpg(self.proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await self.proc.wait()

        if self.watch_task:
            try:
                await asyncio.wait_for(self.watch_task, timeout=2.0)
            except asyncio.TimeoutError:
                self.watch_task.cancel()

        if sock and sock.exists():
            try:
                sock.unlink()
            except OSError:
                pass

        self.proc = None
        self.watch_task = None
        self.session_name = None
        self.ssh_target = None
        self.forwarded_ports = []
        self.skipped_ports = []
        return was_open

    async def exec_remote(
        self,
        provider: BaseProvider,
        session_name: str,
        remote_cmd: str,
        timeout: float = 30.0,
    ) -> tuple[int, str]:
        """Run a remote command via live ControlMaster socket when open, else direct SSH."""
        target = provider.ssh_target(session_name)
        if (
            self.session_name == session_name
            and await self.is_control_alive(session_name, ssh_target=target)
            and self.sock_path
        ):
            cmd = ["ssh", "-S", str(self.sock_path), target, remote_cmd]
        else:
            cmd = [*provider.ssh_base_args(session_name), remote_cmd]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=child_env(),
        )
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
            return 124, f"Remote command timed out ({timeout}s)"
        return proc.returncode or 0, out.decode("utf-8", errors="replace")

    async def stream_tar_pull(
        self,
        provider: BaseProvider,
        session_name: str,
        remote_dir: str,
        local_dir: Path,
        timeout: float = 300.0,
    ) -> tuple[int, str]:
        """Stream tar archive from remote_dir to local_dir multiplexed over ControlMaster."""
        local_dir.mkdir(parents=True, exist_ok=True)
        q_remote = shlex.quote(remote_dir)
        remote_cmd = f"if [ -d {q_remote} ]; then tar -C {q_remote} -cf - .; else echo '__EMPTY__'; fi"
        target = provider.ssh_target(session_name)

        if (
            self.session_name == session_name
            and await self.is_control_alive(session_name, ssh_target=target)
            and self.sock_path
        ):
            ssh_cmd = ["ssh", "-S", str(self.sock_path), target, remote_cmd]
        else:
            ssh_cmd = [*provider.ssh_base_args(session_name), remote_cmd]

        ssh_proc = await asyncio.create_subprocess_exec(
            *ssh_cmd,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=child_env(),
        )
        try:
            tar_bytes, err_bytes = await asyncio.wait_for(ssh_proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            ssh_proc.kill()
            await ssh_proc.wait()
            return 124, "Timed out pulling remote directory"

        if ssh_proc.returncode != 0:
            return ssh_proc.returncode or 1, err_bytes.decode("utf-8", errors="replace").strip()

        if tar_bytes.strip() == b"__EMPTY__" or len(tar_bytes) == 0:
            return 0, "Remote output directory is empty"

        tar_proc = await asyncio.create_subprocess_exec(
            "tar",
            "-C",
            str(local_dir),
            "-xf",
            "-",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await tar_proc.communicate(input=tar_bytes)
        return tar_proc.returncode or 0, out.decode("utf-8", errors="replace").strip()

    async def stream_tar_push(
        self,
        provider: BaseProvider,
        session_name: str,
        local_path: Path,
        remote_dir: str,
        timeout: float = 300.0,
    ) -> tuple[int, str]:
        """Fallback tar-pipe push when rsync is missing on remote host."""
        q_remote = shlex.quote(remote_dir)
        remote_cmd = f"mkdir -p {q_remote} && tar -C {q_remote} -xf -"
        target = provider.ssh_target(session_name)
        if (
            self.session_name == session_name
            and await self.is_control_alive(session_name, ssh_target=target)
            and self.sock_path
        ):
            ssh_cmd = ["ssh", "-S", str(self.sock_path), target, remote_cmd]
        else:
            ssh_cmd = [*provider.ssh_base_args(session_name), remote_cmd]

        if local_path.is_dir():
            tar_src_cmd = ["tar", "-C", str(local_path), "-cf", "-", "."]
        else:
            tar_src_cmd = ["tar", "-C", str(local_path.parent), "-cf", "-", local_path.name]

        tar_proc = await asyncio.create_subprocess_exec(
            *tar_src_cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        tar_bytes, tar_err = await tar_proc.communicate()
        if tar_proc.returncode != 0:
            return tar_proc.returncode or 1, tar_err.decode("utf-8", "replace").strip()

        ssh_proc = await asyncio.create_subprocess_exec(
            *ssh_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=child_env(),
        )
        try:
            out, _ = await asyncio.wait_for(ssh_proc.communicate(input=tar_bytes), timeout=timeout)
        except asyncio.TimeoutError:
            ssh_proc.kill()
            await ssh_proc.wait()
            return 124, "Timed out pushing to remote directory"
        return ssh_proc.returncode or 0, out.decode("utf-8", "replace").strip()

    async def rsync_pull(
        self,
        provider: BaseProvider,
        session_name: str,
        remote_dir: str,
        local_dir: Path,
        timeout: float = 300.0,
    ) -> tuple[int, str, str]:
        """Incremental rsync pull over multiplexed SSH, falling back cleanly to tar."""
        local_dir.mkdir(parents=True, exist_ok=True)
        q_remote = shlex.quote(remote_dir)
        probe_cmd = (
            f"if [ ! -d {q_remote} ]; then echo NO_DIR; "
            "elif command -v rsync >/dev/null 2>&1; then echo HAS_RSYNC; "
            "else echo NO_RSYNC; fi"
        )
        rc_p, out_p = await self.exec_remote(provider, session_name, probe_cmd, timeout=15.0)
        if rc_p != 0:
            rc_t, msg_t = await self.stream_tar_pull(provider, session_name, remote_dir, local_dir, timeout=timeout)
            return rc_t, "tar", msg_t
        if "NO_DIR" in out_p:
            return 0, "rsync", "Remote output directory is empty"

        if shutil.which("rsync") and "HAS_RSYNC" in out_p:
            target = provider.ssh_target(session_name)
            ctrl = (
                self.sock_path
                if (
                    self.session_name == session_name
                    and await self.is_control_alive(session_name, ssh_target=target)
                )
                else None
            )
            tmp_cfg = None if ctrl else self._write_temp_ssh_config(provider, session_name)
            try:
                cmd = self.build_rsync_pull_cmd(
                    provider,
                    session_name,
                    remote_dir,
                    local_dir,
                    control_sock=ctrl,
                    ssh_config_path=tmp_cfg,
                )
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    env=child_env(),
                )
                out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
                out_txt = out_b.decode("utf-8", "replace").strip()
                if proc.returncode == 0:
                    return 0, "rsync", out_txt
                self._log(f"rsync 拉回返回码 {proc.returncode}，自动切换 tar 兜底。")
            except asyncio.TimeoutError:
                return 124, "rsync", "rsync pull timed out"
            finally:
                if tmp_cfg and tmp_cfg.exists():
                    tmp_cfg.unlink(missing_ok=True)

        rc_t, msg_t = await self.stream_tar_pull(provider, session_name, remote_dir, local_dir, timeout=timeout)
        return rc_t, "tar", msg_t

    async def rsync_push(
        self,
        provider: BaseProvider,
        session_name: str,
        local_path: Path,
        remote_dir: str,
        timeout: float = 300.0,
    ) -> tuple[int, str, str]:
        """Incremental rsync push over multiplexed SSH, falling back cleanly to tar."""
        if not local_path.exists():
            return 1, "rsync", f"Local path not found: {local_path}"

        q_remote = shlex.quote(remote_dir)
        rc_p, out_p = await self.exec_remote(
            provider,
            session_name,
            f"mkdir -p {q_remote} && (command -v rsync >/dev/null 2>&1 && echo HAS_RSYNC || echo NO_RSYNC)",
            timeout=20.0,
        )
        if rc_p == 0 and shutil.which("rsync") and "HAS_RSYNC" in out_p:
            target = provider.ssh_target(session_name)
            ctrl = (
                self.sock_path
                if (
                    self.session_name == session_name
                    and await self.is_control_alive(session_name, ssh_target=target)
                )
                else None
            )
            tmp_cfg = None if ctrl else self._write_temp_ssh_config(provider, session_name)
            try:
                cmd = self.build_rsync_push_cmd(
                    provider,
                    session_name,
                    local_path,
                    remote_dir,
                    control_sock=ctrl,
                    ssh_config_path=tmp_cfg,
                )
                proc = await asyncio.create_subprocess_exec(
                    *cmd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    env=child_env(),
                )
                out_b, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
                out_txt = out_b.decode("utf-8", "replace").strip()
                if proc.returncode == 0:
                    return 0, "rsync", out_txt
            except asyncio.TimeoutError:
                return 124, "rsync", "rsync push timed out"
            finally:
                if tmp_cfg and tmp_cfg.exists():
                    tmp_cfg.unlink(missing_ok=True)

        rc_t, msg_t = await self.stream_tar_push(provider, session_name, local_path, remote_dir, timeout=timeout)
        return rc_t, "tar", msg_t

    async def probe_ports(self, ports: list[PortSpec]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for p in ports:
            tcp_open = await asyncio.to_thread(probe_port_open, "127.0.0.1", p.local, 0.25)
            http_ready = False
            hp = p.health_path if (p.health_path and p.health_path != "None") else None
            if tcp_open and p.protocol == "http" and hp:
                http_ready = await asyncio.to_thread(
                    probe_http_ready,
                    f"http://127.0.0.1:{p.local}{hp}",
                    0.8,
                )
            elif tcp_open:
                http_ready = True
            results.append(
                {
                    "local": p.local,
                    "remote": p.remote,
                    "label": p.label,
                    "primary": p.primary,
                    "protocol": p.protocol,
                    "url": p.local_url(),
                    "tcp_open": tcp_open,
                    "ready": http_ready,
                }
            )
        return results


class TunnelPool:
    """Manages isolated ControlMaster TunnelManager instances keyed by session_id."""

    def __init__(self, log_cb: Optional[Callable[[str, str], None]] = None) -> None:
        self.log_cb = log_cb
        self._tunnels: dict[str, TunnelManager] = {}

    def get(self, session_id: str) -> TunnelManager:
        mgr = self._tunnels.get(session_id)
        if mgr is None:
            mgr = TunnelManager(log_cb=self.log_cb)
            self._tunnels[session_id] = mgr
        return mgr

    def get_if_exists(self, session_id: str) -> Optional[TunnelManager]:
        return self._tunnels.get(session_id)

    async def stop_session(self, session_id: str) -> bool:
        mgr = self._tunnels.pop(session_id, None)
        if mgr is None:
            return False
        return await mgr.stop()

    async def stop_all(self) -> None:
        for sid in list(self._tunnels.keys()):
            await self.stop_session(sid)

    def active_session_ids(self) -> list[str]:
        return [sid for sid, mgr in self._tunnels.items() if mgr.is_process_running()]

