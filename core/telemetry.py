"""Remote GPU/TPU/disk telemetry over multiplexed SSH."""

from __future__ import annotations

import shlex
from typing import Any

from providers.base import BaseProvider

from .tunnel import TunnelManager


def _build_telemetry_cmd(remote_root: str) -> str:
    q_root = shlex.quote(remote_root or "/content")
    return (
        "nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits 2>/dev/null || echo 'NO_GPU';"
        "echo '---DISK---';"
        f"df -BG --output=size,used,avail {q_root} 2>/dev/null | tail -n 1 || echo 'NO_DISK'"
    )


async def probe_remote_hardware(
    provider: BaseProvider,
    tunnel: TunnelManager,
    session_name: str,
) -> dict[str, Any]:
    """Read GPU VRAM/utilization and remote disk usage safely."""
    cmd = _build_telemetry_cmd(provider.remote_root(session_name))
    rc, out = await tunnel.exec_remote(provider, session_name, cmd, timeout=12.0)
    info: dict[str, Any] = {
        "available": False,
        "gpu_name": None,
        "vram_used_gib": None,
        "vram_total_gib": None,
        "gpu_util_pct": None,
        "disk_total_gb": None,
        "disk_used_gb": None,
        "disk_free_gb": None,
        "error": None,
    }
    if rc != 0:
        info["error"] = out.strip()
        return info

    parts = out.split("---DISK---")
    gpu_block = parts[0].strip() if parts else ""
    disk_block = parts[1].strip() if len(parts) > 1 else ""

    if gpu_block and "NO_GPU" not in gpu_block:
        first_line = gpu_block.splitlines()[0]
        cols = [c.strip() for c in first_line.split(",")]
        if len(cols) >= 4:
            try:
                info["gpu_name"] = cols[0]
                info["vram_used_gib"] = round(float(cols[1]) / 1024.0, 1)
                info["vram_total_gib"] = round(float(cols[2]) / 1024.0, 1)
                info["gpu_util_pct"] = int(float(cols[3]))
                info["available"] = True
            except ValueError:
                pass

    if disk_block and "NO_DISK" not in disk_block:
        tokens = disk_block.replace("G", "").split()
        if len(tokens) >= 3:
            try:
                info["disk_total_gb"] = int(float(tokens[0]))
                info["disk_used_gb"] = int(float(tokens[1]))
                info["disk_free_gb"] = int(float(tokens[2]))
                info["available"] = True
            except ValueError:
                pass

    return info
