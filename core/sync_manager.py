"""Incremental bidirectional artifact & input synchronization over ControlMaster rsync/tar."""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
import shutil
import time
from typing import Any, Callable, Optional

from providers.base import BaseProvider

from .config import ARTIFACTS_DIR
from .profiles import ProfileSpec
from .tunnel import TunnelManager


class SyncManager:
    """Handles bidirectional rsync (with tar fallback) between local artifacts/staging and remote runtime."""

    def __init__(self, log_cb: Optional[Callable[[str, str], None]] = None) -> None:
        self.log_cb = log_cb
        self.last_sync_at: Optional[float] = None
        self.last_sync_str: str = "尚未同步"
        self.last_transport: str = "rsync"
        self.last_push_str: str = "未推送"
        self.last_file_count: int = 0
        self.last_error: Optional[str] = None
        self._lock = asyncio.Lock()

    def _log(self, msg: str) -> None:
        if self.log_cb:
            self.log_cb("sync", msg)

    async def sync_profile(
        self,
        provider: BaseProvider,
        tunnel: TunnelManager,
        session_name: str,
        profile: ProfileSpec,
        remote_output_dir: Optional[str] = None,
        subdir: Optional[str] = None,
        hf_sync: bool = False,
        hf_repo_id: str = "",
    ) -> dict[str, Any]:
        async with self._lock:
            target_dir = ARTIFACTS_DIR / profile.id
            if subdir:
                target_dir = target_dir / subdir
            target_dir.mkdir(parents=True, exist_ok=True)
            remote_dir = remote_output_dir or profile.resolve_remote_output_dir(
                provider.remote_root(session_name)
            )

            self._log(f"正在从 {remote_dir} 增量拉回 {profile.name} 产物 -> {target_dir}")
            rc, transport, msg = await tunnel.rsync_pull(
                provider,
                session_name,
                remote_dir,
                target_dir,
                timeout=300.0,
            )
            self.last_transport = transport
            if rc != 0:
                self.last_error = msg or f"sync failed (rc={rc})"
                self._log(f"拉回失败 ({transport})：{self.last_error}")
                return {
                    "ok": False,
                    "transport": transport,
                    "error": self.last_error,
                    "local_dir": str(target_dir),
                }

            files = [p for p in target_dir.rglob("*") if p.is_file()]
            self.last_sync_at = time.time()
            self.last_sync_str = datetime.now().strftime("%H:%M:%S")
            self.last_file_count = len(files)
            self.last_error = None
            self._log(f"拉回完成 ({transport} 通道)：共 {len(files)} 个文件在 {target_dir}")

            hf_note = None
            if hf_sync and hf_repo_id.strip() and files:
                hf_bin = shutil.which("hf") or shutil.which("huggingface-cli")
                if hf_bin:
                    self._log(f"可选同步至 HF Hub ({hf_repo_id}) 已触发...")
                    proc = await asyncio.create_subprocess_exec(
                        hf_bin,
                        "upload",
                        hf_repo_id.strip(),
                        str(target_dir),
                        f"sibox/{profile.id}",
                        stdin=asyncio.subprocess.DEVNULL,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                    )
                    out, _ = await proc.communicate()
                    if proc.returncode == 0:
                        hf_note = f"Synced to {hf_repo_id}"
                    else:
                        hf_note = f"HF upload skipped/failed: {out.decode('utf-8', 'replace')[:120]}"
                        self._log(hf_note)

            return {
                "ok": True,
                "transport": transport,
                "files": len(files),
                "local_dir": str(target_dir),
                "synced_at": self.last_sync_str,
                "hf_note": hf_note,
            }

    async def push_inputs(
        self,
        provider: BaseProvider,
        tunnel: TunnelManager,
        session_name: str,
        profile: ProfileSpec,
        local_path: Path,
        remote_input_dir: Optional[str] = None,
    ) -> dict[str, Any]:
        async with self._lock:
            target_remote = remote_input_dir or profile.resolve_remote_input_dir(
                provider.remote_root(session_name)
            )
            self._log(f"正在推送本地素材 {local_path} -> {target_remote}")
            rc, transport, msg = await tunnel.rsync_push(
                provider,
                session_name,
                local_path,
                target_remote,
                timeout=300.0,
            )
            self.last_transport = transport
            if rc != 0:
                self._log(f"素材推送失败 ({transport})：{msg}")
                return {"ok": False, "transport": transport, "error": msg, "remote_dir": target_remote}
            self.last_push_str = datetime.now().strftime("%H:%M:%S")
            self._log(f"素材推送完成 ({transport}) -> {target_remote}")
            return {
                "ok": True,
                "transport": transport,
                "remote_dir": target_remote,
                "pushed_at": self.last_push_str,
            }
