"""Sibox MCP Server (stdio) exposing cloud GPU/TPU, AutoDL, & SSH node control to local AI Agents."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Optional

import httpx
from mcp.server.mcpserver import MCPServer

SIBOX_DIR = Path(__file__).resolve().parent.parent
if str(SIBOX_DIR) not in sys.path:
    sys.path.insert(0, str(SIBOX_DIR))

from core.security import ensure_api_token  # noqa: E402

API_URL = os.environ.get("SIBOX_API_URL", "http://127.0.0.1:7870").rstrip("/")
mcp = MCPServer("sibox")


async def _ensure_studio_running() -> None:
    """Start Sibox Studio background server automatically if :7870 is unreachable."""
    async with httpx.AsyncClient(base_url=API_URL, timeout=2.5) as client:
        try:
            r = await client.get("/api/health")
            if r.status_code < 500:
                return
        except httpx.HTTPError:
            pass

    sibox_sh = SIBOX_DIR / "sibox.sh"
    if sibox_sh.is_file():
        subprocess.Popen(
            [str(sibox_sh), "--no-open", "--port", "7870"],
            cwd=str(SIBOX_DIR),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(16):
            await asyncio.sleep(0.4)
            async with httpx.AsyncClient(base_url=API_URL, timeout=2.0) as client:
                try:
                    r = await client.get("/api/health")
                    if r.status_code < 500:
                        return
                except httpx.HTTPError:
                    continue


async def _api_request(
    method: str,
    path: str,
    *,
    json_body: Optional[dict[str, Any]] = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    await _ensure_studio_running()
    token = ensure_api_token()
    headers = {"X-Sibox-Token": token}
    async with httpx.AsyncClient(base_url=API_URL, timeout=timeout, headers=headers) as client:
        resp = await client.request(method, path, json=json_body)
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            detail = data.get("detail") if isinstance(data, dict) else resp.text
            raise RuntimeError(f"Sibox API error ({resp.status_code}): {detail}")
        return data


@mcp.tool()
async def sibox_status(force: bool = False) -> dict[str, Any]:
    """Inspect live Sibox runtime status, active Colab/AutoDL/SSH node, telemetry, tunnel ports, and billing."""
    return await _api_request("GET", f"/api/status?force={1 if force else 0}")


@mcp.tool()
async def sibox_list_providers(probe_ssh: bool = False) -> dict[str, Any]:
    """List compute providers (Colab GPU/TPU, AutoDL Cloud GPUs, and local SSH nodes)."""
    data = await _api_request("GET", "/api/providers")
    if probe_ssh:
        hosts = await _api_request("GET", "/api/providers/ssh-hosts?force=1", timeout=20.0)
        data["ssh_hosts"] = hosts.get("hosts", [])
    return data


@mcp.tool()
async def sibox_list_profiles() -> dict[str, Any]:
    """List all 7 pluggable workload profiles with recommended accelerators, ports, and parameters."""
    return await _api_request("GET", "/api/profiles")


@mcp.tool()
async def sibox_launch_profile(
    profile_id: str,
    provider: str = "colab",
    accelerator: str = "",
    params: Optional[dict[str, Any]] = None,
    auto_grab: bool = True,
    mount_drive: bool = False,
    input_local_path: str = "",
    conflict_strategy: str = "ask",
) -> dict[str, Any]:
    """Allocate/connect to Colab, AutoDL, or an SSH GPU node, bootstrap a profile, and open multi-port SSH tunnel."""
    settings = await _api_request("GET", "/api/settings")
    prov_data = await _api_request("GET", "/api/providers")
    profiles_data = await _api_request("GET", "/api/profiles")
    prof = next((p for p in profiles_data.get("profiles", []) if p["id"] == profile_id), None)
    if not prof:
        raise RuntimeError(f"Unknown Sibox profile: {profile_id}")

    chosen_accel = accelerator.strip()
    if not chosen_accel:
        if provider == "ssh_host":
            ssh_prov = next((x for x in prov_data.get("providers", []) if x["id"] == "ssh_host"), {})
            hosts = ssh_prov.get("meta", {}).get("detected_hosts", [])
            if not hosts:
                raise RuntimeError("No SSH host found in ~/.ssh/config")
            chosen_accel = hosts[0]
        elif provider == "autodl":
            chosen_accel = "RTX-4090"
        else:
            chosen_accel = prof.get("recommended_gpu", "G4")

    max_budget_cu = float(settings.get("mcp_max_budget_cu", 0.0) or 0.0)
    if provider == "colab" and max_budget_cu > 0:
        acc_spec = next((a for a in prov_data.get("accelerators", []) if a["id"] == chosen_accel.upper()), None)
        if acc_spec and float(acc_spec.get("rate_cu_hr", 0.0)) > max_budget_cu:
            raise RuntimeError(
                f"Blocked by MCP guardrail: {chosen_accel} rate ({acc_spec['rate_cu_hr']} CU/hr) exceeds mcp_max_budget_cu ({max_budget_cu})"
            )

    max_budget_cny = float(settings.get("mcp_max_budget_cny", 0.0) or 0.0)
    if provider == "autodl" and max_budget_cny > 0:
        acc_spec = next(
            (a for a in prov_data.get("autodl_accelerators", []) if a["id"].upper() == chosen_accel.upper()),
            None,
        )
        if acc_spec and float(acc_spec.get("rate_cny_hr", 0.0)) > max_budget_cny:
            raise RuntimeError(
                f"Blocked by MCP guardrail: AutoDL {chosen_accel} rate (¥{acc_spec['rate_cny_hr']}/hr) exceeds mcp_max_budget_cny (¥{max_budget_cny}/hr)"
            )

    return await _api_request(
        "POST",
        "/api/runtime/start",
        json_body={
            "profile_id": profile_id,
            "provider_id": provider,
            "accelerator": chosen_accel,
            "params": params or {},
            "auto_grab": auto_grab,
            "mount_drive": mount_drive,
            "input_local_path": input_local_path,
            "source_tag": "mcp",
            "conflict_strategy": conflict_strategy,
        },
        timeout=30.0,
    )


@mcp.tool()
async def sibox_submit_batch_job(
    profile_id: str,
    provider: str = "colab",
    accelerator: str = "",
    params: Optional[dict[str, Any]] = None,
    input_local_path: str = "",
    auto_stop: bool = True,
) -> dict[str, Any]:
    """Queue an unattended headless batch job (grab -> push inputs -> run -> sync artifacts -> auto-stop)."""
    profiles_data = await _api_request("GET", "/api/profiles")
    prof = next((p for p in profiles_data.get("profiles", []) if p["id"] == profile_id), None)
    if not prof:
        raise RuntimeError(f"Unknown Sibox profile: {profile_id}")

    chosen_accel = accelerator.strip() or ("RTX-4090" if provider == "autodl" else prof.get("recommended_gpu", "G4"))
    return await _api_request(
        "POST",
        "/api/jobs",
        json_body={
            "profile_id": profile_id,
            "provider_id": provider,
            "accelerator": chosen_accel,
            "params": params or {},
            "input_local_path": input_local_path,
            "auto_stop": auto_stop,
        },
        timeout=20.0,
    )


@mcp.tool()
async def sibox_job_status(job_id: str = "") -> dict[str, Any]:
    """Query headless batch jobs queue, or filter for a single job_id."""
    data = await _api_request("GET", "/api/jobs")
    if job_id.strip():
        job = next((j for j in data.get("jobs", []) if j["id"] == job_id.strip()), None)
        return {"job": job, "stats": data.get("stats", {})}
    return data


@mcp.tool()
async def sibox_sync_artifacts(
    direction: str = "pull",
    local_path: str = "",
    profile_id: str = "",
) -> dict[str, Any]:
    """Bidirectionally sync artifacts via rsync/tar ('pull' remote outputs or 'push' a local path)."""
    if direction == "push":
        if not local_path.strip():
            raise RuntimeError("local_path is required when direction='push'")
        return await _api_request(
            "POST",
            "/api/sync/push-path",
            json_body={"local_path": local_path.strip(), "profile_id": profile_id.strip() or None},
            timeout=300.0,
        )
    return await _api_request("POST", "/api/sync/now", timeout=300.0)


@mcp.tool()
async def sibox_list_artifacts(modality: str = "all") -> dict[str, Any]:
    """List synced local artifacts filtered by modality (all|video|image|audio|3d|weights|docs)."""
    return await _api_request("GET", f"/api/artifacts?modality={modality}")


@mcp.tool()
async def sibox_stop_runtime(
    sync_first: bool = True,
    release_instance: bool = False,
    session_id: Optional[str] = None,
    stop_all: bool = False,
) -> dict[str, Any]:
    """Safely sync artifacts, close SSH tunnel, and stop/power-off Colab/AutoDL (set release_instance=True to release AutoDL)."""
    return await _api_request(
        "POST",
        "/api/runtime/stop",
        json_body={
            "sync_first": sync_first,
            "release_instance": release_instance,
            "session_id": session_id,
            "stop_all": stop_all,
        },
        timeout=180.0,
    )


@mcp.tool()
async def sibox_remote_exec(command: str, timeout: int = 60) -> dict[str, Any]:
    """Execute a shell command on the active Colab, AutoDL, or SSH GPU node over the ControlMaster tunnel."""
    return await _api_request(
        "POST",
        "/api/runtime/exec",
        json_body={"command": command, "timeout": timeout, "source_tag": "mcp"},
        timeout=float(max(15, timeout + 10)),
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
