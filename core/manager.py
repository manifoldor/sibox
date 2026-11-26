"""Central Sibox runtime coordinator tying Colab/SSH providers, profiles, tunnels, rsync, jobs, and telemetry together."""

from __future__ import annotations

import asyncio
from datetime import datetime
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import time
from typing import Any, Optional

from providers import (
    AutoDLProvider,
    BaseProvider,
    ColabProvider,
    SSHHostProvider,
)

from .artifacts import scan_artifacts
from .colab_auth import ColabAuthManager
from .config import (
    ARTIFACTS_DIR,
    BASE_DIR,
    DATA_DIR,
    PROFILES_DIR,
    STAGING_DIR,
    SettingsStore,
    child_env,
    get_storage_paths,
    resolve_confined,
    send_macos_notification,
)
from .diagnostics import setup_file_logger
from .errors import ConflictError, NotFoundError, ValidationError
from .events import EventBus
from .idle_guard import IdleGuard, IdleGuardPool
from .job_runner import BatchJob, JobRunner
from .ledger import CostLedger, LedgerEntry
from .profiles import PortSpec, ProfileRegistry, ProfileSpec
from .relay import (
    check_comfy_readiness,
    concat_videos,
    extract_last_frame,
    upscale_video_remote,
)
from .secrets import SecretStore
from .security import check_exec_safety
from .sessions import RuntimeSession, SessionRegistry
from .store import SiboxStore
from .sync_manager import SyncManager
from .telemetry import probe_remote_hardware
from .toolchain import ToolchainDoctor
from .tunnel import TunnelManager, TunnelPool, probe_port_open


_ARIA2_RE = re.compile(
    r"\[#[0-9a-f]+\s+\S+\((\d+)%\).*?DL:([^\s\]]+)(?:\s+ETA:([^\s\]]+))?"
)
_STAGE_RE = re.compile(r"===\s*\[(\d+)/(\d+)\]\s*(.+?)\s*===")
_DOWNLOADING_RE = re.compile(r"^Downloading -> (.+)$")


class SiboxManager:
    """Orchestrates interactive & batch workloads across Google Colab, AutoDL, and SSH GPU nodes."""

    def __init__(
        self,
        store: Optional[SiboxStore] = None,
        secrets: Optional[SecretStore] = None,
        autodl_provider: Optional[AutoDLProvider] = None,
    ) -> None:
        self.store = store or SiboxStore()
        self.store.migrate_legacy_files(DATA_DIR)
        self.secrets = secrets or SecretStore()
        self.file_logger = setup_file_logger()

        self.registry = ProfileRegistry(PROFILES_DIR)
        self.settings_store = SettingsStore()
        self.ledger = CostLedger(store=self.store)

        self.colab = ColabProvider()
        self.colab_auth = ColabAuthManager()
        self.ssh_host = SSHHostProvider(hosts_meta_path=DATA_DIR / "ssh_hosts.json")
        self.autodl = autodl_provider or AutoDLProvider(
            secret_store=self.secrets,
            settings_getter=lambda: self.settings_store.settings,
            store=self.store,
        )
        self.providers: dict[str, BaseProvider] = {
            "colab": self.colab,
            "autodl": self.autodl,
            "ssh_host": self.ssh_host,
        }
        self.active_provider_id = "colab"

        self.events = EventBus(
            maxlen=1500,
            file_logger=self.file_logger,
            secrets_provider=self.secrets.known_secret_values,
        )
        self.sessions = SessionRegistry(self.store)
        self.toolchain_doctor = ToolchainDoctor(
            base_dir=BASE_DIR,
            db_path=self.store.db_path,
            inspect_colab_fn=lambda: self.colab_auth.inspect(self.colab.colab_bin, check_live=False),
            has_secret_fn=lambda k: bool(self.secrets.get(k)),
            is_keychain_fn=lambda: self.secrets.backend == "macos-keychain",
            ssh_hosts_fn=self.ssh_host.detected_hosts,
        )

        self.tunnel_pool = TunnelPool(log_cb=self.append_log)
        self.sync_manager = SyncManager(log_cb=self.append_log)
        self.idle_guard_pool = IdleGuardPool(log_cb=self.append_log)
        self.job_runner = JobRunner(store=self.store)

        self.active_session_id: str = "colab:sibox-comfyui"
        self.active_profile_id: str = "comfyui"
        self.active_accelerator: str = "G4"
        self.session_name: str = "sibox-comfyui"
        self.session_started_at: Optional[float] = None
        self.deploying_meta: Optional[dict[str, Any]] = None
        self.last_progress: dict[str, Any] = self._empty_progress()
        self._session_hw: dict[str, dict[str, Any]] = {}
        self._session_last_sync_at: dict[str, float] = {}

        saved_sessions = self.sessions.list_active()
        if saved_sessions:
            first = saved_sessions[0]
            self.active_session_id = first.session_id
            self.active_provider_id = first.provider_id
            if self.registry.get(first.profile_id):
                self.active_profile_id = first.profile_id
            if first.accelerator:
                self.active_accelerator = first.accelerator
            self.session_name = first.session_name
            self.session_started_at = first.started_at

        self.cached_status: dict[str, Any] = {
            "vm_active": False,
            "session_name": self.session_name,
            "session_id": None,
            "hardware": None,
            "shape": None,
            "vm_status": None,
            "active_sessions": [],
            "balance": None,
            "billing_unit": "CU",
            "autodl_balance": None,
            "autodl_configured": bool(self.secrets.get("autodl_token")),
            "usage_rate": 0.0,
            "active_assignments": 0,
            "last_checked_at": 0.0,
            "error": None,
        }
        self.cached_hw: dict[str, Any] = {
            "available": False,
            "gpu_name": None,
            "vram_used_gib": None,
            "vram_total_gib": None,
            "gpu_util_pct": None,
            "disk_total_gb": None,
            "disk_used_gb": None,
            "disk_free_gb": None,
        }
        self.cached_ports: list[dict[str, Any]] = []

        self.runtime_task: Optional[asyncio.Task[Any]] = None
        self.runtime_proc: Optional[asyncio.subprocess.Process] = None
        self.runtime_kind: Optional[str] = None
        self.runtime_cancel_requested = False
        self._runtime_lock = asyncio.Lock()
        self._status_lock = asyncio.Lock()
        self._monitor_task: Optional[asyncio.Task[Any]] = None
        self._reattach_task: Optional[asyncio.Task[Any]] = None
        self._manual_tunnel_stopped: set[str] = set()

        self.append_log("sibox", "Sibox 控制引擎已就绪（0 开机，待命中）。")

    @staticmethod
    def _empty_progress() -> dict[str, Any]:
        return {
            "stage": "idle",
            "stage_num": 0,
            "total_stages": 5,
            "attempt": 0,
            "max_attempts": 0,
            "current_file": "",
            "percent": 0,
            "speed": "",
            "eta": "",
            "message": "",
        }

    @property
    def tunnel(self) -> TunnelManager:
        return self.tunnel_pool.get(self.active_session_id)

    @property
    def idle_guard(self) -> IdleGuard:
        return self.idle_guard_pool.get(self.active_session_id)

    @staticmethod
    def _empty_hw() -> dict[str, Any]:
        return {
            "available": False,
            "gpu_name": None,
            "vram_used_gib": None,
            "vram_total_gib": None,
            "gpu_util_pct": None,
            "disk_total_gb": None,
            "disk_used_gb": None,
            "disk_free_gb": None,
        }

    @property
    def logs(self):
        return self.events.logs

    @property
    def subscribers(self):
        return self.events.subscribers

    @property
    def cached_toolchain(self) -> Optional[dict[str, Any]]:
        return self.toolchain_doctor.cached

    @cached_toolchain.setter
    def cached_toolchain(self, value: Optional[dict[str, Any]]) -> None:
        self.toolchain_doctor.cached = value

    @property
    def cached_toolchain_at(self) -> float:
        return self.toolchain_doctor.cached_at

    @cached_toolchain_at.setter
    def cached_toolchain_at(self, value: float) -> None:
        self.toolchain_doctor.cached_at = value

    def active_provider(self) -> BaseProvider:
        return self.providers[self.active_provider_id]

    def get_provider(self, provider_id: str) -> BaseProvider:
        if provider_id not in self.providers:
            raise ValidationError(f"未知算力提供方: {provider_id}")
        prov = self.providers[provider_id]
        if prov.info().status == "reserved":
            raise ValidationError(f"{prov.info().name} 尚未启用（接口预留）")
        return prov

    def select_provider(self, provider_id: str) -> dict[str, Any]:
        prov = self.get_provider(provider_id)
        if self.runtime_busy() or self.cached_status.get("vm_active"):
            raise ConflictError("当前有活跃运行任务，请先停机或释放服务后再切换默认后端")
        self.active_provider_id = provider_id
        self.cached_status["last_checked_at"] = 0.0
        self.append_log("sibox", f"已切换算力提供方：{prov.info().name}")
        return {"ok": True, "provider_id": provider_id, "provider": prov.info().model_dump()}

    async def list_ssh_hosts(self, force: bool = False) -> list[dict[str, Any]]:
        return await self.ssh_host.probe_all_hosts(force=force)

    def current_profile(self) -> ProfileSpec:
        return self.registry.get(self.active_profile_id) or self.registry.list()[0]

    def _infer_profile_id(self, session_name: str, fallback: str = "comfyui") -> str:
        if session_name.startswith("sibox-"):
            raw = session_name[len("sibox-") :]
            if self.registry.get(raw):
                return raw
            stripped = re.sub(r"-\d+$", "", raw)
            if self.registry.get(stripped):
                return stripped
        return fallback if self.registry.get(fallback) else self.registry.list()[0].id

    def _session_port_specs(self, sess: Optional[RuntimeSession]) -> list[PortSpec]:
        if sess and sess.port_bindings:
            specs: list[PortSpec] = []
            for b in sess.port_bindings:
                hp = b.get("health_path")
                us = b.get("url_suffix")
                specs.append(
                    PortSpec(
                        local=int(b["local"]),
                        remote=int(b.get("remote", b["local"])),
                        label=str(b.get("label") or f":{b['local']}"),
                        primary=bool(b.get("primary", False)),
                        protocol=str(b.get("protocol") or "http"),
                        health_path=None if (not hp or str(hp) == "None") else str(hp),
                        url_suffix="" if (not us or str(us) == "None") else str(us),
                    )
                )
            return specs
        prof = self.registry.get(sess.profile_id) if sess else self.current_profile()
        return list((prof or self.current_profile()).ports)

    def _focus_session(self, sess: RuntimeSession) -> None:
        self.active_session_id = sess.session_id
        self.active_provider_id = sess.provider_id
        if self.registry.get(sess.profile_id):
            self.active_profile_id = sess.profile_id
        if sess.accelerator:
            self.active_accelerator = sess.accelerator
        self.session_name = sess.session_name
        self.session_started_at = sess.started_at
        self.cached_hw = dict(self._session_hw.get(sess.session_id) or self._empty_hw())
        self.store.set_active_session(
            {
                "provider_id": sess.provider_id,
                "profile_id": sess.profile_id,
                "accelerator": sess.accelerator,
                "session_name": sess.session_name,
                "started_at": sess.started_at,
            }
        )

    def select_session(self, session_id: str) -> dict[str, Any]:
        sess = self.sessions.get(session_id)
        if not sess:
            raise NotFoundError(f"运行会话不存在或已停止: {session_id}")
        self._focus_session(sess)
        self.cached_status["last_checked_at"] = 0.0
        self.append_log("sibox", f"工作台焦点已切换至：{sess.profile_id} ({sess.session_name})")
        self._broadcast({"type": "state_dirty"})
        return {"ok": True, "session_id": sess.session_id, "session": sess.to_dict()}

    def find_session_for_profile(self, profile_id: str) -> Optional[RuntimeSession]:
        focused = self.sessions.get(self.active_session_id)
        if focused and (focused.profile_id == profile_id or profile_id in (focused.profile_ids or [])):
            return focused
        for sess in self.sessions.list_active():
            if sess.profile_id == profile_id or profile_id in (sess.profile_ids or []):
                return sess
        return None

    def _resolve_comfy_url(self) -> str:
        sess = self.find_session_for_profile("comfyui")
        if sess and sess.port_bindings:
            for b in sess.port_bindings:
                if int(b.get("remote", 0)) == 8188 or (b.get("profile_id") == "comfyui" and b.get("primary")):
                    return f"http://127.0.0.1:{int(b['local'])}"
        return "http://127.0.0.1:8188"

    async def _sync_session_profiles(
        self,
        sess: RuntimeSession,
        tunnel_mgr: TunnelManager,
    ) -> dict[str, Any]:
        prov = self.get_provider(sess.provider_id)
        pids = list(dict.fromkeys([*(sess.profile_ids or []), sess.profile_id]))
        total_files = 0
        last_transport = "rsync"
        last_dir = ""
        errors: list[str] = []
        synced_profiles: list[str] = []
        for pid in pids:
            prof = self.registry.get(pid)
            if not prof:
                continue
            res = await self.sync_manager.sync_profile(
                prov,
                tunnel_mgr,
                sess.session_name,
                prof,
                remote_output_dir=prof.resolve_remote_output_dir(prov.remote_root(sess.session_name)),
                hf_sync=self.settings_store.settings.hf_sync_enabled,
                hf_repo_id=self.settings_store.settings.hf_repo_id,
            )
            last_transport = str(res.get("transport") or last_transport)
            last_dir = str(res.get("local_dir") or last_dir)
            if res.get("ok"):
                total_files += int(res.get("files") or 0)
                synced_profiles.append(prof.id)
            elif res.get("error"):
                errors.append(f"{prof.id}: {res['error']}")

        self._session_last_sync_at[sess.session_id] = time.time()
        if errors and not synced_profiles:
            return {
                "ok": False,
                "transport": last_transport,
                "files": total_files,
                "profiles_synced": synced_profiles,
                "local_dir": last_dir,
                "error": "; ".join(errors),
            }
        return {
            "ok": True,
            "transport": last_transport,
            "files": total_files,
            "profiles_synced": synced_profiles,
            "local_dir": last_dir,
            "error": "; ".join(errors) if errors else None,
        }

    def _broadcast(self, event: dict[str, Any]) -> None:
        self.events.broadcast(event)

    def append_log(self, source: str, line: str) -> None:
        self.events.append_log(source, line)

    def clear_logs(self) -> None:
        self.events.clear_logs()

    def _emit_progress(self) -> None:
        self._broadcast({"type": "progress", "progress": dict(self.last_progress)})

    def _parse_remote_line(self, line: str, is_cr: bool) -> bool:
        if m := _ARIA2_RE.search(line):
            self.last_progress["stage"] = "weights"
            self.last_progress["stage_num"] = 3
            self.last_progress["percent"] = int(m.group(1))
            self.last_progress["speed"] = m.group(2)
            self.last_progress["eta"] = m.group(3) or ""
            self._emit_progress()
            return not is_cr

        if m := _STAGE_RE.search(line):
            num = int(m.group(1))
            tot = int(m.group(2))
            desc = m.group(3)
            self.last_progress["stage"] = (
                "weights" if "weight" in desc.lower() or "model" in desc.lower() else "bootstrapping"
            )
            self.last_progress["stage_num"] = max(2, min(3, num + 1))
            self.last_progress["total_stages"] = 5
            self.last_progress["message"] = f"[{num}/{tot}] {desc}"
            self._emit_progress()
            return True

        if m := _DOWNLOADING_RE.match(line.strip()):
            self.last_progress["current_file"] = Path(m.group(1).strip()).name
            self.last_progress["percent"] = 0
            self.last_progress["message"] = f"正在拉取 {self.last_progress['current_file']}"
            self._emit_progress()
            return True

        return not is_cr

    async def _read_stream(
        self,
        stream: asyncio.StreamReader,
        source: str,
        parse_progress: bool = False,
    ) -> None:
        buf = b""
        while True:
            chunk = await stream.read(2048)
            if not chunk:
                if buf:
                    txt = buf.decode("utf-8", errors="replace").strip()
                    if txt:
                        if parse_progress:
                            self._parse_remote_line(txt, False)
                        self.append_log(source, txt)
                break
            buf += chunk
            while True:
                idx_n = buf.find(b"\n")
                idx_r = buf.find(b"\r")
                cands = [i for i in (idx_n, idx_r) if i != -1]
                if not cands:
                    break
                idx = min(cands)
                is_cr = buf[idx : idx + 1] == b"\r" and buf[idx + 1 : idx + 2] != b"\n"
                raw = buf[:idx]
                skip = 2 if buf[idx : idx + 2] == b"\r\n" else 1
                buf = buf[idx + skip :]
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                keep = self._parse_remote_line(line, is_cr) if parse_progress else True
                if keep:
                    self.append_log(source, line)

    async def _kill_proc_group(self, proc: Optional[asyncio.subprocess.Process]) -> None:
        if proc is None or proc.returncode is not None:
            return
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()

    def probe_toolchain(self, force: bool = False) -> dict[str, Any]:
        return self.toolchain_doctor.probe(force=force)

    def _infer_colab_accelerator(self, raw: str) -> str:
        text = str(raw or "").strip().upper()
        if not text:
            return ""
        try:
            return self.colab.get_accelerator(text).id
        except ValueError:
            pass
        for spec in self.colab.list_accelerators():
            if spec.id in text or spec.name.upper() in text:
                return spec.id
        if "PRO 6000" in text or "BLACKWELL" in text:
            return "G4"
        if "V6E" in text:
            return "V6E1"
        if "V5E" in text:
            return "V5E1"
        if "V2" in text and "TPU" in text:
            return "V28"
        for cand in ("H100", "A100", "L4", "T4", "G4"):
            if cand in text:
                return cand
        return ""

    def _resolve_session_rate(
        self,
        provider_id: str,
        accelerator: str,
        *,
        extra: Optional[dict[str, Any]] = None,
        fallback_rate: float = 0.0,
        single_session: bool = True,
    ) -> float:
        if provider_id == "ssh_host":
            return 0.0
        if provider_id == "autodl":
            if extra and extra.get("price_cny_hr"):
                try:
                    return float(extra["price_cny_hr"])
                except (TypeError, ValueError):
                    pass
            try:
                spec = self.autodl.get_accelerator(accelerator)
                if spec.rate_cny_hr > 0:
                    return float(spec.rate_cny_hr)
            except Exception:
                pass
            return float(fallback_rate) if (single_session and fallback_rate > 0) else 0.0
        if provider_id == "colab":
            inferred = self._infer_colab_accelerator(accelerator)
            if inferred:
                try:
                    return float(self.colab.get_accelerator(inferred).rate_cu_hr)
                except ValueError:
                    pass
            return float(fallback_rate) if (single_session and fallback_rate > 0) else 0.0
        return float(fallback_rate) if (single_session and fallback_rate > 0) else 0.0

    async def refresh_cloud_status(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        if not force and (now - self.cached_status["last_checked_at"]) < 15.0:
            return self.cached_status

        async with self._status_lock:
            now = time.time()
            if not force and (now - self.cached_status["last_checked_at"]) < 15.0:
                return self.cached_status

            prov = self.active_provider()
            sessions = await prov.list_active_sessions()
            autodl_configured = bool(self.secrets.get("autodl_token"))

            if self.active_provider_id == "autodl":
                billing = await self.autodl.get_billing()
                billing_unit = "CNY"
                autodl_balance = billing.balance
            else:
                billing = await self.colab.get_billing()
                billing_unit = "CU"
                autodl_balance = None

            deploy_sid = (
                str(self.deploying_meta.get("session_id") or "")
                if (self.runtime_busy() and self.deploying_meta)
                else ""
            )

            # Reconcile untracked live cloud sessions without clobbering deploying/focused metadata
            live_names = {s.session_name: s for s in sessions if s.active}
            single_live = len(live_names) <= 1
            for sname, cs in live_names.items():
                sid = f"{self.active_provider_id}:{sname}"
                if sid == deploy_sid:
                    continue
                existing_sess = self.sessions.get(sid)
                if existing_sess is None:
                    inferred_pid = self._infer_profile_id(sname, self.active_profile_id)
                    prof = self.registry.get(inferred_pid) or self.current_profile()
                    bindings = self.sessions.allocate_local_ports(
                        prof.ports,
                        exclude_session_id=sid,
                        profile_id=prof.id,
                    )
                    if self.active_provider_id == "colab":
                        accel_guess = (
                            self._infer_colab_accelerator(cs.hardware or "")
                            or self.active_accelerator
                            or "G4"
                        )
                    elif self.active_provider_id == "ssh_host":
                        accel_guess = cs.hardware or self.active_accelerator or sname
                    else:
                        accel_guess = cs.hardware or self.active_accelerator or "RTX-4090"
                    per_sess_rate = self._resolve_session_rate(
                        self.active_provider_id,
                        accel_guess,
                        extra=cs.extra,
                        fallback_rate=float(billing.usage_rate or 0.0),
                        single_session=single_live,
                    )
                    self.sessions.register(
                        RuntimeSession(
                            session_id=sid,
                            provider_id=self.active_provider_id,
                            profile_id=prof.id,
                            accelerator=accel_guess,
                            session_name=sname,
                            started_at=self.session_started_at or time.time(),
                            status="running",
                            ports=[int(b["local"]) for b in bindings],
                            port_bindings=bindings,
                            profile_ids=[prof.id],
                            billing_unit=billing_unit,
                            usage_rate=per_sess_rate,
                            hardware=cs.hardware,
                            shape=cs.shape,
                            cloud_session_id=cs.session_id,
                        )
                    )
                else:
                    changed = False
                    if cs.hardware and existing_sess.hardware != cs.hardware:
                        existing_sess.hardware = cs.hardware
                        changed = True
                    if cs.shape and existing_sess.shape != cs.shape:
                        existing_sess.shape = cs.shape
                        changed = True
                    rate_accel = existing_sess.accelerator or cs.hardware or ""
                    per_sess_rate = self._resolve_session_rate(
                        self.active_provider_id,
                        rate_accel,
                        extra=cs.extra,
                        fallback_rate=float(billing.usage_rate or 0.0),
                        single_session=single_live,
                    )
                    if per_sess_rate > 0 and abs(existing_sess.usage_rate - per_sess_rate) > 1e-6:
                        existing_sess.usage_rate = per_sess_rate
                        changed = True
                    if changed:
                        self.sessions.register(existing_sess)

            if self.active_provider_id in {"colab", "autodl"} and billing.error is None:
                for reg_sess in list(self.sessions.list_active()):
                    if (
                        reg_sess.provider_id == self.active_provider_id
                        and reg_sess.session_name not in live_names
                        and reg_sess.session_id != deploy_sid
                    ):
                        self.sessions.remove(reg_sess.session_id)
                        await self.tunnel_pool.stop_session(reg_sess.session_id)
                        self.idle_guard_pool.remove(reg_sess.session_id)
                        self._session_hw.pop(reg_sess.session_id, None)
                        self._session_last_sync_at.pop(reg_sess.session_id, None)
                        self._manual_tunnel_stopped.discard(reg_sess.session_id)

            # Cross-provider reconciliation for background non-focused cloud sessions
            active_other_providers = {
                s.provider_id
                for s in self.sessions.list_active()
                if s.provider_id in {"colab", "autodl"} and s.provider_id != self.active_provider_id
            }
            for other_pid in active_other_providers:
                if other_pid == "autodl" and not autodl_configured:
                    continue
                other_prov = self.get_provider(other_pid)
                try:
                    other_live_list = await other_prov.list_active_sessions()
                    other_billing = (
                        await self.autodl.get_billing()
                        if other_pid == "autodl"
                        else await self.colab.get_billing()
                    )
                except Exception:
                    continue

                other_live = {s.session_name: s for s in other_live_list if s.active}
                other_single = len(other_live) <= 1
                for reg_sess in list(self.sessions.list_active()):
                    if reg_sess.provider_id != other_pid or reg_sess.session_id == deploy_sid:
                        continue
                    live_cs = other_live.get(reg_sess.session_name)
                    if live_cs is not None:
                        changed = False
                        if live_cs.hardware and reg_sess.hardware != live_cs.hardware:
                            reg_sess.hardware = live_cs.hardware
                            changed = True
                        if live_cs.shape and reg_sess.shape != live_cs.shape:
                            reg_sess.shape = live_cs.shape
                            changed = True
                        per_rate = self._resolve_session_rate(
                            other_pid,
                            reg_sess.accelerator or live_cs.hardware or "",
                            extra=live_cs.extra,
                            fallback_rate=float(other_billing.usage_rate or 0.0),
                            single_session=other_single,
                        )
                        if per_rate > 0 and abs(reg_sess.usage_rate - per_rate) > 1e-6:
                            reg_sess.usage_rate = per_rate
                            changed = True
                        if changed:
                            self.sessions.register(reg_sess)
                    elif other_billing.error is None:
                        self.sessions.remove(reg_sess.session_id)
                        await self.tunnel_pool.stop_session(reg_sess.session_id)
                        self.idle_guard_pool.remove(reg_sess.session_id)
                        self._session_hw.pop(reg_sess.session_id, None)
                        self._session_last_sync_at.pop(reg_sess.session_id, None)
                        self._manual_tunnel_stopped.discard(reg_sess.session_id)
                        self.append_log(
                            "sibox",
                            f"检测到跨平台实例 {reg_sess.session_name} ({other_pid}) 已在远端停止/被回收，已自动清理本地会话记录。",
                        )

            target = next((s for s in sessions if s.session_name == self.session_name), None)
            if not target and sessions:
                target = sessions[0]
                self.session_name = target.session_name

            vm_active = bool(target and target.active)
            matched_sess: Optional[RuntimeSession] = None
            if vm_active and target is not None:
                matched_sess = self.sessions.get(f"{self.active_provider_id}:{target.session_name}")
                if matched_sess is not None:
                    self.active_session_id = matched_sess.session_id
                    if self.registry.get(matched_sess.profile_id):
                        self.active_profile_id = matched_sess.profile_id
                    if matched_sess.accelerator:
                        self.active_accelerator = matched_sess.accelerator
                if self.session_started_at is None:
                    self.session_started_at = matched_sess.started_at if matched_sess else time.time()
            else:
                self.session_started_at = None
                self.cached_hw["available"] = False
                self.cached_hw["gpu_util_pct"] = None
                self.idle_guard.reset()

            usage_rate = 0.0
            if self.active_provider_id == "colab":
                if matched_sess is not None and matched_sess.usage_rate > 0:
                    usage_rate = float(matched_sess.usage_rate)
                elif vm_active:
                    usage_rate = self._resolve_session_rate(
                        "colab",
                        (target.hardware if target else "") or self.active_accelerator,
                        fallback_rate=float(billing.usage_rate or 0.0),
                        single_session=single_live,
                    )
            elif self.active_provider_id == "autodl":
                if target and target.extra.get("price_cny_hr"):
                    usage_rate = float(target.extra["price_cny_hr"])
                elif matched_sess is not None and matched_sess.usage_rate > 0:
                    usage_rate = float(matched_sess.usage_rate)
                elif billing.usage_rate:
                    usage_rate = float(billing.usage_rate)
                elif vm_active:
                    usage_rate = self._resolve_session_rate("autodl", self.active_accelerator)

            self.cached_status = {
                "vm_active": vm_active,
                "session_name": self.session_name,
                "session_id": target.session_id if target else None,
                "hardware": target.hardware if target else None,
                "shape": target.shape if target else None,
                "vm_status": target.vm_status if target else ("RUNNING" if vm_active else None),
                "active_sessions": [s.model_dump() for s in sessions],
                "balance": billing.balance,
                "billing_unit": billing_unit,
                "autodl_balance": autodl_balance,
                "autodl_configured": autodl_configured,
                "usage_rate": usage_rate,
                "total_usage_rate": float(billing.usage_rate or 0.0),
                "active_assignments": billing.active_assignments,
                "last_checked_at": time.time(),
                "error": billing.error,
            }
            return self.cached_status

    def count_staged_files(self, profile_id: str) -> int:
        pdir = STAGING_DIR / profile_id
        if not pdir.is_dir():
            return 0
        return sum(1 for p in pdir.rglob("*") if p.is_file() and not p.name.startswith("."))

    async def get_status(self, force: bool = False) -> dict[str, Any]:
        cloud = await self.refresh_cloud_status(force=force)
        focused_sess = self.sessions.get(self.active_session_id)
        profile = (
            self.registry.get(focused_sess.profile_id)
            if (focused_sess and self.registry.get(focused_sess.profile_id))
            else self.current_profile()
        )
        focused_tunnel = self.tunnel
        specs = self._session_port_specs(focused_sess)
        ports_status = await focused_tunnel.probe_ports(specs)
        if focused_sess and focused_sess.port_bindings:
            for item, b in zip(ports_status, focused_sess.port_bindings):
                item["remapped"] = bool(b.get("remapped", False))
                item["profile_id"] = str(b.get("profile_id") or focused_sess.profile_id)
        self.cached_ports = ports_status

        tunnel_alive = focused_tunnel.is_process_running() or any(p["tcp_open"] for p in ports_status)
        uptime_sec = (
            int(time.time() - self.session_started_at)
            if (cloud["vm_active"] and self.session_started_at)
            else 0
        )
        rate = float(
            (focused_sess.usage_rate if focused_sess and focused_sess.usage_rate > 0 else 0.0)
            or cloud.get("usage_rate")
            or 0.0
        )
        est_cost = round((uptime_sec / 3600.0) * rate, 3)
        billing_unit = str(cloud.get("billing_unit") or "CU")

        settings = self.settings_store.settings
        prov_info = self.active_provider().info()
        guard_state = self.idle_guard.evaluate(
            vm_active=bool(cloud["vm_active"]),
            session_id=cloud.get("session_id"),
            gpu_util_pct=self.cached_hw.get("gpu_util_pct"),
            job_busy=self.runtime_busy() or bool(self.job_runner.active_job_id),
            estimated_cost=est_cost,
            settings=settings,
            billing_unit=billing_unit,
        )

        toolchain = await asyncio.to_thread(self.probe_toolchain, False)
        now_ts = time.time()
        sessions_payload: list[dict[str, Any]] = []
        for s in self.sessions.list_active():
            d = s.to_dict()
            t_mgr = self.tunnel_pool.get_if_exists(s.session_id)
            d["is_focused"] = s.session_id == self.active_session_id
            d["uptime_seconds"] = max(0, int(now_ts - s.started_at)) if s.started_at else 0
            d["tunnel_active"] = bool(t_mgr and t_mgr.is_process_running())
            sessions_payload.append(d)

        return {
            "provider_id": self.active_provider_id,
            "provider_capabilities": prov_info.capabilities.model_dump(),
            "active_session_id": self.active_session_id,
            "active_profile_id": self.active_profile_id,
            "active_accelerator": self.active_accelerator,
            "cloud": cloud,
            "hardware": self.cached_hw,
            "tunnel": {
                "active": tunnel_alive,
                "managed": focused_tunnel.is_process_running(),
                "ports": ports_status,
                "skipped_ports": focused_tunnel.skipped_ports,
            },
            "sync": {
                "last_sync_str": self.sync_manager.last_sync_str,
                "last_transport": self.sync_manager.last_transport,
                "last_push_str": self.sync_manager.last_push_str,
                "last_file_count": self.sync_manager.last_file_count,
                "staged_files": self.count_staged_files(profile.id),
                "last_error": self.sync_manager.last_error,
                "interval_minutes": settings.sync_interval_minutes,
            },
            "idle_guard": guard_state,
            "runtime_busy": self.runtime_busy(),
            "runtime_kind": self.runtime_kind if self.runtime_busy() else None,
            "deploying": dict(self.deploying_meta) if (self.runtime_busy() and self.deploying_meta) else None,
            "progress": self.last_progress,
            "billing": {
                "uptime_seconds": uptime_sec,
                "estimated_cost": est_cost,
                "balance": cloud.get("balance"),
                "billing_unit": billing_unit,
                "usage_rate": rate,
                "budget_alert_cu": settings.budget_alert_cu,
                "budget_alert_cny": settings.budget_alert_cny,
            },
            "autodl_configured": bool(self.secrets.get("autodl_token")),
            "secrets_status": self.secrets.status(),
            "storage_paths": get_storage_paths(),
            "toolchain": toolchain,
            "jobs_stats": self.job_runner.stats(),
            "sessions": sessions_payload,
        }

    def runtime_busy(self) -> bool:
        return self.runtime_task is not None and not self.runtime_task.done()

    def _validate_target(self, provider_id: str, accelerator: str) -> str:
        raw = accelerator.strip()
        if provider_id == "colab":
            acc = raw.upper()
            self.colab.get_accelerator(acc)
            return acc
        if provider_id == "autodl":
            spec = self.autodl.get_accelerator(raw)
            return spec.id
        if provider_id == "ssh_host":
            hosts = self.ssh_host.detected_hosts()
            if not raw or raw not in hosts:
                raise ValidationError(f"未知或未授权 SSH 节点: {accelerator}")
            return raw
        raise ValidationError(f"不支持的提供方: {provider_id}")

    async def start_interactive(
        self,
        *,
        profile_id: str,
        accelerator: str,
        params: dict[str, Any],
        provider_id: Optional[str] = None,
        auto_grab: bool = True,
        interval_sec: int = 60,
        max_attempts: int = 60,
        high_mem: bool = False,
        hf_token: str = "",
        mount_drive: bool = False,
        input_local_path: str = "",
        smoke: bool = False,
        source_tag: str = "ui",
        conflict_strategy: str = "ask",
        target_session_id: Optional[str] = None,
    ) -> dict[str, Any]:
        profile = self.registry.get(profile_id)
        if not profile:
            raise NotFoundError(f"未知场景: {profile_id}")

        strategy = (conflict_strategy or "ask").strip().lower()
        if strategy not in {"ask", "replace", "parallel", "reuse"}:
            raise ValidationError(f"不支持的启动冲突策略: {conflict_strategy}")

        chosen_provider_id = (provider_id or self.active_provider_id).strip()
        self.get_provider(chosen_provider_id)
        accel = self._validate_target(chosen_provider_id, accelerator)
        tag = "[MCP] " if source_tag == "mcp" else ""

        async with self._runtime_lock:
            if self.runtime_busy():
                raise ConflictError(f"当前已有运行任务正在执行 ({self.runtime_kind})")

            active_sessions = self.sessions.list_active()
            if not active_sessions and self.cached_status.get("vm_active"):
                await self.refresh_cloud_status(force=False)
                active_sessions = self.sessions.list_active()

            current_sess: Optional[RuntimeSession] = (
                (self.sessions.get(target_session_id) if target_session_id else None)
                or self.sessions.get(self.active_session_id)
                or (active_sessions[0] if active_sessions else None)
            )

            def _unique_session_name(pid: str, prof_slug: str) -> str:
                base = f"sibox-{prof_slug}"
                existing = {s.session_name for s in self.sessions.list_active() if s.provider_id == pid}
                if base not in existing:
                    return base
                idx = 2
                while f"{base}-{idx}" in existing:
                    idx += 1
                return f"{base}-{idx}"

            effective_strategy = "fresh"
            if current_sess is not None:
                effective_strategy = strategy
                if strategy == "ask":
                    raise ConflictError(
                        f"当前已有运行中实例 {current_sess.profile_id} ({current_sess.provider_id}:{current_sess.accelerator})，"
                        "请指定处理策略：replace（安全切换）、parallel（并行新开）或 reuse（同机复用）"
                    )
                if strategy == "reuse":
                    if (
                        current_sess.provider_id != chosen_provider_id
                        or current_sess.accelerator.upper() != accel.upper()
                    ):
                        raise ValidationError(
                            "同机复用仅支持相同算力后端与硬件规格，跨规格请使用「安全切换」或「并行新开」"
                        )
                    target_sname = current_sess.session_name
                elif strategy == "parallel":
                    if chosen_provider_id == "ssh_host":
                        if any(
                            s.provider_id == "ssh_host" and s.session_name == accel
                            for s in active_sessions
                        ):
                            raise ValidationError(
                                "同一台 SSH 节点不可并行创建重复会话，请选择「同机复用」或切换其他 SSH 节点"
                            )
                        target_sname = accel
                    else:
                        target_sname = _unique_session_name(chosen_provider_id, profile.id)
                else:  # replace
                    target_sname = accel if chosen_provider_id == "ssh_host" else f"sibox-{profile.id}"
            else:
                target_sname = accel if chosen_provider_id == "ssh_host" else f"sibox-{profile.id}"

            target_sid = f"{chosen_provider_id}:{target_sname}"
            self.deploying_meta = {
                "profile_id": profile.id,
                "provider_id": chosen_provider_id,
                "accelerator": accel,
                "session_name": target_sname,
                "session_id": target_sid,
                "conflict_strategy": effective_strategy,
                "target_session_id": current_sess.session_id if current_sess else None,
            }
            self.runtime_kind = "deploy"
            self.runtime_cancel_requested = False
            self.last_progress = self._empty_progress()
            self.last_progress["stage"] = "grabbing"
            self.last_progress["stage_num"] = 1
            self.last_progress["max_attempts"] = (
                max_attempts if (chosen_provider_id == "colab" and auto_grab and effective_strategy != "reuse") else 1
            )
            self.last_progress["message"] = f"{tag}准备启动 {profile.name} ({accel})..."
            self._emit_progress()

            async def _flow() -> None:
                local_prov_id = chosen_provider_id
                prov = self.get_provider(local_prov_id)
                local_accel = accel
                local_sname = target_sname
                local_started_at: Optional[float] = None
                allocated_fresh_vm = False
                settings = self.settings_store.settings
                try:
                    # Handle conflict strategy pre-step
                    if current_sess is not None and effective_strategy == "replace":
                        self.append_log(
                            "sibox",
                            f"{tag}安全切换：先同步并停止旧实例 {current_sess.profile_id} ({current_sess.session_name})...",
                        )
                        self.last_progress["message"] = f"安全切换：同步并停止 {current_sess.session_name}..."
                        self._emit_progress()
                        await self.stop_runtime(
                            sync_first=True,
                            session_id=current_sess.session_id,
                            _skip_cancel_busy=True,
                        )

                    if current_sess is not None and effective_strategy == "reuse":
                        self.append_log(
                            "sibox",
                            f"{tag}同机复用：在在线实例 {local_sname} ({local_prov_id}:{local_accel}) 叠加部署 {profile.name}...",
                        )
                        self.last_progress["message"] = f"复用在线实例 {local_sname}，准备部署 {profile.name}..."
                        self._emit_progress()
                        local_started_at = current_sess.started_at
                    else:
                        # Stage 1: Allocate or probe SSH host / AutoDL instance
                        st = await prov.get_status(local_sname)
                        if st.active and local_prov_id in {"colab", "autodl"}:
                            self.append_log("grab", f"{tag}复用已开机云端会话 {local_sname} ({st.hardware})")
                        elif local_prov_id == "ssh_host":
                            self.append_log("ssh", f"{tag}正在探测并准备 SSH 节点 {local_accel} ($HOME/sibox)...")
                            rc, out = await prov.allocate(local_sname, local_accel)
                            if rc != 0:
                                raise RuntimeError(f"SSH 节点 {local_accel} 准备失败: {out}")
                            self.append_log("ssh", f"SSH 节点 {local_accel} 就绪 ({prov.remote_root(local_sname)})")
                        elif local_prov_id == "autodl":
                            self.last_progress["attempt"] = 1
                            self.last_progress["message"] = f"{tag}正在创建或唤醒 AutoDL {local_accel} 容器实例..."
                            self._emit_progress()
                            self.append_log("grab", f"{tag}申请 AutoDL {local_accel} 实例 ({local_sname})...")
                            rc, out = await prov.allocate(local_sname, local_accel, high_mem=high_mem)
                            if rc != 0:
                                raise RuntimeError(f"AutoDL {local_accel} 开机失败: {out}")
                            allocated_fresh_vm = True
                            self.append_log("grab", out)
                        else:
                            attempts = max_attempts if auto_grab else 1
                            attempt = 1
                            while True:
                                if self.runtime_cancel_requested:
                                    raise asyncio.CancelledError()
                                self.last_progress["attempt"] = attempt
                                self.last_progress["message"] = f"{tag}第 {attempt} 次申请 {local_accel} 算力..."
                                self._emit_progress()
                                self.append_log("grab", f"{tag}尝试 colab new -s {local_sname} ({local_accel}) [第 {attempt} 轮]...")
                                rc, out = await prov.allocate(local_sname, local_accel, high_mem=high_mem)
                                for line in out.splitlines()[-4:]:
                                    if line.strip():
                                        self.append_log("grab", line)
                                if rc == 0:
                                    allocated_fresh_vm = True
                                    self.append_log("grab", f"成功分配 {local_accel} -> {local_sname}")
                                    break
                                # Smart fallback to AutoDL or SSH node after threshold attempts if configured
                                if auto_grab and attempt >= settings.fallback_after_attempts:
                                    if settings.fallback_provider == "autodl" and self.secrets.get("autodl_token"):
                                        fb_gpu = settings.fallback_autodl_gpu or "RTX-4090"
                                        fb_sname = _unique_session_name("autodl", profile.id)
                                        self.append_log("grab", f"Colab 连续 {attempt} 次 503，触发容错回退至 AutoDL {fb_gpu}...")
                                        rc_fb, out_fb = await self.autodl.allocate(fb_sname, fb_gpu)
                                        if rc_fb == 0:
                                            prov = self.autodl
                                            local_prov_id = "autodl"
                                            local_accel = fb_gpu
                                            local_sname = fb_sname
                                            allocated_fresh_vm = True
                                            if self.deploying_meta:
                                                self.deploying_meta["provider_id"] = "autodl"
                                                self.deploying_meta["accelerator"] = fb_gpu
                                                self.deploying_meta["session_name"] = fb_sname
                                                self.deploying_meta["session_id"] = f"autodl:{fb_sname}"
                                            break
                                        self.append_log("grab", f"AutoDL 回退失败：{out_fb}")
                                    elif (
                                        settings.fallback_ssh_host.strip()
                                        and settings.fallback_ssh_host.strip() in self.ssh_host.detected_hosts()
                                    ):
                                        fb_host = settings.fallback_ssh_host.strip()
                                        self.append_log("grab", f"Colab 连续 {attempt} 次 503，触发容错回退至 SSH 节点 {fb_host}...")
                                        rc_fb, out_fb = await self.ssh_host.allocate(fb_host, fb_host)
                                        if rc_fb == 0:
                                            prov = self.ssh_host
                                            local_prov_id = "ssh_host"
                                            local_accel = fb_host
                                            local_sname = fb_host
                                            if self.deploying_meta:
                                                self.deploying_meta["provider_id"] = "ssh_host"
                                                self.deploying_meta["accelerator"] = fb_host
                                                self.deploying_meta["session_name"] = fb_host
                                                self.deploying_meta["session_id"] = f"ssh_host:{fb_host}"
                                            break
                                        self.append_log("grab", f"回退节点 {fb_host} 不可达：{out_fb}")

                                if attempts > 0 and attempt >= attempts:
                                    raise RuntimeError(f"达到最大抢卡轮数 ({attempts}) 仍未获取到 {local_accel}")
                                self.append_log("grab", f"暂未命中 ({local_accel})，静默等待 {interval_sec}s 后重试...")
                                self.last_progress["message"] = f"资源暂满 (503)，等待 {interval_sec}s 后第 {attempt + 1} 次重抢..."
                                self._emit_progress()
                                for _ in range(interval_sec):
                                    if self.runtime_cancel_requested:
                                        raise asyncio.CancelledError()
                                    await asyncio.sleep(1)
                                attempt += 1

                        local_started_at = time.time()

                    local_sid = f"{local_prov_id}:{local_sname}"
                    tunnel_mgr = self.tunnel_pool.get(local_sid)
                    is_colab = local_prov_id == "colab"
                    remote_root = prov.remote_root(local_sname)

                    if is_colab and mount_drive and effective_strategy != "reuse":
                        self.append_log("sibox", "正在挂载 Google Drive -> /content/drive ...")
                        rc_dm, out_dm = await self.colab.mount_drive(local_sname)
                        if rc_dm != 0:
                            self.append_log("sibox", f"Google Drive 挂载警告：{out_dm}")

                    if is_colab and profile.id == "remote-dev":
                        self.colab.ensure_ssh_alias("sibox-colab", local_sname)
                        self.append_log("ssh", f"已更新 ~/.ssh/config 托管节点 sibox-colab -> {local_sname}")

                    # Optional bidirectional rsync push of staged files / input_local_path
                    if input_local_path.strip():
                        p_in = Path(input_local_path.strip()).expanduser()
                        if p_in.exists():
                            await self.sync_manager.push_inputs(prov, tunnel_mgr, local_sname, profile, p_in)
                    elif self.count_staged_files(profile.id) > 0:
                        await self.sync_manager.push_inputs(
                            prov,
                            tunnel_mgr,
                            local_sname,
                            profile,
                            STAGING_DIR / profile.id,
                        )

                    # Stage 2 & 3: Upload & run bootstrap.sh
                    self.last_progress["stage"] = "bootstrapping"
                    self.last_progress["stage_num"] = 2
                    self.last_progress["message"] = f"{tag}上传并初始化 {profile.name} 环境..."
                    self._emit_progress()

                    boot_path = profile.bootstrap_path()
                    remote_boot = f"{remote_root.rstrip('/')}/sibox_bootstrap_{profile.id}.sh"
                    rc_up, out_up = await prov.upload_file(local_sname, str(boot_path), remote_boot)
                    if rc_up != 0:
                        raise RuntimeError(f"上传 bootstrap.sh 失败: {out_up}")

                    remote_constraints: Optional[str] = None
                    c_path = profile.constraints_path()
                    if c_path:
                        remote_constraints = f"{remote_root.rstrip('/')}/sibox_constraints_{profile.id}.txt"
                        rc_c, out_c = await prov.upload_file(local_sname, str(c_path), remote_constraints)
                        if rc_c != 0:
                            self.append_log("sibox", f"上传 constraints.txt 警告（将回退默认安装）：{out_c}")
                            remote_constraints = None

                    env_map = profile.build_env_overrides(
                        params,
                        remote_root=remote_root,
                        is_colab=is_colab,
                        smoke=smoke,
                        provider_id=local_prov_id,
                        constraints_remote_path=remote_constraints,
                    )
                    effective_hf = hf_token.strip() or (self.secrets.get("hf_token") or "").strip()
                    if effective_hf:
                        env_map["HF_TOKEN"] = effective_hf
                    env_exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in env_map.items())
                    turbo_prefix = (
                        "[ -f /etc/network_turbo ] && source /etc/network_turbo >/dev/null 2>&1 || true; "
                        if (local_prov_id == "autodl" and settings.autodl_enable_turbo)
                        else ""
                    )
                    ssh_cmd = [
                        *prov.ssh_base_args(local_sname),
                        f"{turbo_prefix}env {env_exports} bash {shlex.quote(remote_boot)}",
                    ]
                    proc = await asyncio.create_subprocess_exec(
                        *ssh_cmd,
                        stdin=asyncio.subprocess.DEVNULL,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.STDOUT,
                        start_new_session=True,
                        env=child_env(),
                    )
                    self.runtime_proc = proc
                    if proc.stdout:
                        await self._read_stream(proc.stdout, profile.id, parse_progress=True)
                    rc_boot = await proc.wait()
                    self.runtime_proc = None
                    if rc_boot != 0:
                        raise RuntimeError(f"远端部署脚本退出码 {rc_boot}，请检查日志并确认是否需要停机/释放")

                    # Stage 4: Open Single-SSH ControlMaster multi-port tunnel with auto port remap
                    self.last_progress["stage"] = "tunneling"
                    self.last_progress["stage_num"] = 4
                    self.last_progress["message"] = "正在建立单 SSH 多端口复用隧道..."
                    self._emit_progress()

                    existing_bindings = (
                        current_sess.port_bindings
                        if (current_sess is not None and effective_strategy == "reuse")
                        else None
                    )
                    bindings = await asyncio.to_thread(
                        self.sessions.allocate_local_ports,
                        profile.ports,
                        exclude_session_id=local_sid,
                        probe_fn=probe_port_open,
                        profile_id=profile.id,
                        existing_bindings=existing_bindings,
                    )
                    for b in bindings:
                        if b.get("remapped") and b.get("profile_id") == profile.id:
                            self.append_log(
                                "tunnel",
                                f"端口自动避让：远端 :{b['remote']} ({b['label']}) 映射至本地 :{b['local']}",
                            )
                    tunnel_specs = [
                        PortSpec(
                            local=int(b["local"]),
                            remote=int(b["remote"]),
                            label=str(b["label"]),
                            primary=bool(b.get("primary", False)),
                            protocol=str(b.get("protocol") or "http"),
                            health_path=None if (not b.get("health_path") or str(b.get("health_path")) == "None") else str(b["health_path"]),
                            url_suffix="" if (not b.get("url_suffix") or str(b.get("url_suffix")) == "None") else str(b["url_suffix"]),
                        )
                        for b in bindings
                    ]
                    t_res = await tunnel_mgr.start(prov, local_sname, tunnel_specs)
                    if not t_res.get("ok"):
                        self.append_log("tunnel", f"隧道提示：{t_res.get('message')}")
                    await asyncio.sleep(1.2)

                    # Stage 5: Commit session state atomically on success
                    self.last_progress["stage"] = "ready"
                    self.last_progress["stage_num"] = 5
                    self.last_progress["percent"] = 100
                    self.last_progress["message"] = f"{profile.name} 已就绪"
                    self._emit_progress()

                    merged_pids = (
                        list(dict.fromkeys([*(current_sess.profile_ids or [current_sess.profile_id]), profile.id]))
                        if (current_sess is not None and effective_strategy == "reuse")
                        else [profile.id]
                    )
                    new_sess = RuntimeSession(
                        session_id=local_sid,
                        provider_id=local_prov_id,
                        profile_id=profile.id,
                        accelerator=local_accel,
                        session_name=local_sname,
                        started_at=float(local_started_at or time.time()),
                        status="running",
                        ports=[int(b["local"]) for b in bindings],
                        port_bindings=bindings,
                        profile_ids=merged_pids,
                        billing_unit="CNY" if local_prov_id == "autodl" else ("CU" if local_prov_id == "colab" else "SSH"),
                        usage_rate=self._resolve_session_rate(local_prov_id, local_accel),
                    )
                    self._manual_tunnel_stopped.discard(local_sid)
                    self.sessions.register(new_sess)
                    self._focus_session(new_sess)
                    send_macos_notification(
                        "Sibox 工作站就绪",
                        f"{profile.name} ({local_accel}) 多端口隧道已打通",
                        "Glass",
                    )
                    await self.refresh_cloud_status(force=True)
                except asyncio.CancelledError:
                    if allocated_fresh_vm and local_prov_id in {"colab", "autodl"}:
                        self.append_log(
                            "sibox",
                            f"检测到部署取消且已新分配云端实例 {local_sname} ({local_prov_id})，正在自动停机以避免空转计费...",
                        )
                        try:
                            await self.tunnel_pool.stop_session(f"{local_prov_id}:{local_sname}")
                        except Exception:
                            pass
                        try:
                            if local_prov_id == "autodl":
                                await self.autodl.stop(local_sname, release=False)
                            else:
                                await prov.stop(local_sname)
                        except Exception as stop_exc:
                            self.append_log("error", f"自动停机新分配实例 {local_sname} 警告：{stop_exc}")
                    self.append_log("sibox", "部署任务已被用户中止，现有运行会话保持不变。")
                    self.last_progress["stage"] = "cancelled"
                    self.last_progress["message"] = "已中止"
                    self._emit_progress()
                except Exception as exc:
                    self.append_log("error", str(exc))
                    self.last_progress["stage"] = "error"
                    self.last_progress["message"] = str(exc)
                    self._emit_progress()
                    send_macos_notification("Sibox 部署告警", str(exc)[:120], "Basso")
                finally:
                    self.deploying_meta = None
                    self.runtime_kind = None
                    self._broadcast({"type": "state_dirty"})

            self.runtime_task = asyncio.create_task(_flow())
            return {
                "ok": True,
                "provider_id": chosen_provider_id,
                "profile_id": profile.id,
                "accelerator": accel,
                "session_name": target_sname,
                "session_id": target_sid,
                "conflict_strategy": effective_strategy,
            }

    async def cancel_runtime(self) -> dict[str, Any]:
        if not self.runtime_busy():
            return {"ok": False, "message": "当前没有进行中的部署任务"}
        self.runtime_cancel_requested = True
        await self._kill_proc_group(self.runtime_proc)
        if self.runtime_task:
            self.runtime_task.cancel()
            try:
                await self.runtime_task
            except asyncio.CancelledError:
                pass
        return {"ok": True, "message": "已中止部署任务"}

    async def stop_runtime(
        self,
        sync_first: bool = True,
        release_instance: bool = False,
        session_id: Optional[str] = None,
        stop_all: bool = False,
        _skip_cancel_busy: bool = False,
    ) -> dict[str, Any]:
        deploy_sid = (self.deploying_meta or {}).get("session_id")
        if (
            not _skip_cancel_busy
            and self.runtime_busy()
            and (stop_all or session_id is None or session_id == deploy_sid)
        ):
            await self.cancel_runtime()

        all_active = self.sessions.list_active()
        targets: list[RuntimeSession] = []
        if stop_all:
            targets = list(all_active)
        elif session_id:
            sess = self.sessions.get(session_id)
            if not sess:
                raise NotFoundError(f"运行会话不存在或已停止: {session_id}")
            targets = [sess]
        else:
            focused = self.sessions.get(self.active_session_id) or (all_active[0] if all_active else None)
            if focused is not None:
                targets = [focused]

        stopped_names: list[str] = []
        total_cu = 0.0
        total_cost = 0.0
        last_currency = "CU"

        if targets:
            for sess in targets:
                prov = self.get_provider(sess.provider_id)
                prov_id = sess.provider_id
                is_billed_cloud = prov_id in {"colab", "autodl"}
                profile = self.registry.get(sess.profile_id) or self.current_profile()
                t_mgr = self.tunnel_pool.get(sess.session_id)

                if sync_first:
                    await self._sync_session_profiles(sess, t_mgr)

                await self.tunnel_pool.stop_session(sess.session_id)

                if prov_id == "autodl":
                    rc, out = await self.autodl.stop(sess.session_name, release=release_instance)
                else:
                    rc, out = await prov.stop(sess.session_name)
                stopped_names.append(sess.session_name)
                self.append_log("sibox", f"停止/释放会话 {sess.session_name} ({prov_id}) (rc={rc}) {out.strip()}")

                duration_sec = int(time.time() - sess.started_at) if sess.started_at else 0
                rate = float(sess.usage_rate or 0.0)
                if is_billed_cloud and rate <= 0.0:
                    rate = self._resolve_session_rate(
                        prov_id,
                        sess.accelerator,
                        fallback_rate=float(self.cached_status.get("usage_rate") or 0.0),
                        single_session=(len(targets) <= 1),
                    )
                cost_spent = round((duration_sec / 3600.0) * rate, 3) if is_billed_cloud else 0.0
                currency = "CNY" if prov_id == "autodl" else ("CU" if prov_id == "colab" else "SSH")
                last_currency = currency
                total_cost = round(total_cost + cost_spent, 3)
                if currency == "CU":
                    total_cu = round(total_cu + cost_spent, 3)

                if is_billed_cloud and duration_sec > 0:
                    self.ledger.record(
                        LedgerEntry(
                            ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            date=datetime.now().date().isoformat(),
                            provider_id=prov_id,
                            session_name=sess.session_name,
                            profile_id=profile.id,
                            profile_name=profile.name,
                            accelerator=sess.accelerator,
                            duration_sec=duration_sec,
                            cu_spent=cost_spent if currency == "CU" else 0.0,
                            amount=cost_spent,
                            currency=currency,
                            mode="interactive",
                        )
                    )

                self.sessions.remove(sess.session_id)
                self.idle_guard_pool.remove(sess.session_id)
                self._session_hw.pop(sess.session_id, None)
                self._session_last_sync_at.pop(sess.session_id, None)
                self._manual_tunnel_stopped.discard(sess.session_id)

            remaining = self.sessions.list_active()
            if remaining:
                self._focus_session(remaining[0])
            else:
                self.store.clear_active_session()
                self.session_started_at = None
                self.idle_guard_pool.reset_all()
                self.last_progress = self._empty_progress()
        else:
            # Legacy fallback when session wasn't tracked in SessionRegistry
            cloud = await self.refresh_cloud_status(force=True)
            prov = self.active_provider()
            prov_id = prov.info().id
            profile = self.current_profile()
            is_billed_cloud = prov_id in {"colab", "autodl"}
            last_currency = "CNY" if prov_id == "autodl" else ("CU" if prov_id == "colab" else "SSH")

            if sync_first and cloud["vm_active"]:
                await self.sync_manager.sync_profile(
                    prov,
                    self.tunnel,
                    self.session_name,
                    profile,
                    remote_output_dir=profile.resolve_remote_output_dir(prov.remote_root(self.session_name)),
                    hf_sync=self.settings_store.settings.hf_sync_enabled,
                    hf_repo_id=self.settings_store.settings.hf_repo_id,
                )

            await self.tunnel_pool.stop_session(self.active_session_id)
            duration_sec = int(time.time() - self.session_started_at) if self.session_started_at else 0
            rate = float(cloud.get("usage_rate") or 0.0) if is_billed_cloud else 0.0
            cost_spent = round((duration_sec / 3600.0) * rate, 3)
            total_cost = cost_spent
            if last_currency == "CU":
                total_cu = cost_spent

            if cloud["vm_active"] and self.session_name:
                if prov_id == "autodl":
                    rc, out = await self.autodl.stop(self.session_name, release=release_instance)
                else:
                    rc, out = await prov.stop(self.session_name)
                stopped_names.append(self.session_name)
                self.append_log("sibox", f"停止/释放会话 {self.session_name} (rc={rc}) {out.strip()}")

            if is_billed_cloud and cloud["vm_active"] and duration_sec > 0:
                self.ledger.record(
                    LedgerEntry(
                        ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        date=datetime.now().date().isoformat(),
                        provider_id=prov_id,
                        session_name=self.session_name,
                        profile_id=profile.id,
                        profile_name=profile.name,
                        accelerator=self.active_accelerator,
                        duration_sec=duration_sec,
                        cu_spent=cost_spent if last_currency == "CU" else 0.0,
                        amount=cost_spent,
                        currency=last_currency,
                        mode="interactive",
                    )
                )
            self.store.clear_active_session()
            self.session_started_at = None
            self.idle_guard.reset()
            self.last_progress = self._empty_progress()

        self.cached_status["last_checked_at"] = 0.0
        await self.refresh_cloud_status(force=True)
        self._emit_progress()
        self._broadcast({"type": "state_dirty"})
        return {
            "ok": True,
            "stopped": stopped_names,
            "cu_spent": total_cu,
            "cost_spent": total_cost,
            "currency": last_currency,
        }

    async def reattach_active_session(self) -> dict[str, Any]:
        """Restore persisted multi-session entries and re-open dedicated ControlMaster tunnels."""
        candidates = list(self.sessions.list_active())
        saved = self.store.get_active_session()
        if saved and saved.get("session_name"):
            legacy_pid = str(saved.get("provider_id") or "")
            legacy_sname = str(saved.get("session_name") or "")
            legacy_sid = f"{legacy_pid}:{legacy_sname}"
            if legacy_pid in self.providers and not self.sessions.get(legacy_sid):
                prof_id = str(saved.get("profile_id") or "comfyui")
                prof = self.registry.get(prof_id) or self.current_profile()
                bindings = self.sessions.allocate_local_ports(
                    prof.ports,
                    exclude_session_id=legacy_sid,
                    profile_id=prof.id,
                )
                candidates.append(
                    RuntimeSession(
                        session_id=legacy_sid,
                        provider_id=legacy_pid,
                        profile_id=prof.id,
                        accelerator=str(saved.get("accelerator") or ""),
                        session_name=legacy_sname,
                        started_at=float(saved.get("started_at") or time.time()),
                        status="running",
                        ports=[int(b["local"]) for b in bindings],
                        port_bindings=bindings,
                        profile_ids=[prof.id],
                        billing_unit="CNY" if legacy_pid == "autodl" else ("CU" if legacy_pid == "colab" else "SSH"),
                    )
                )

        if not candidates:
            return {"reattached": False, "reason": "no_saved_session"}

        reattached_sessions: list[RuntimeSession] = []
        for sess in candidates:
            prov = self.providers.get(sess.provider_id)
            if not prov or not sess.session_name:
                self.sessions.remove(sess.session_id)
                continue

            st = await prov.get_status(sess.session_name)
            t_mgr = self.tunnel_pool.get(sess.session_id)
            if not st.active and sess.provider_id == "ssh_host":
                probe = await self.ssh_host.probe_host(sess.session_name)
                if probe.get("online"):
                    root_dir = self.ssh_host.remote_root(sess.session_name)
                    rc_pid, out_pid = await t_mgr.exec_remote(
                        self.ssh_host,
                        sess.session_name,
                        f"test -s {shlex.quote(root_dir + '/.sibox_pids')} && echo ALIVE || echo EMPTY",
                        timeout=6.0,
                    )
                    if rc_pid == 0 and "ALIVE" in out_pid:
                        await self.ssh_host.allocate(sess.session_name, sess.accelerator or sess.session_name)
                        st = await self.ssh_host.get_status(sess.session_name)

            if not st.active:
                self.sessions.remove(sess.session_id)
                self.append_log("sibox", f"检测到历史会话 {sess.session_name} ({sess.provider_id}) 已停止，已自动清理挂起状态。")
                continue

            inferred_pid = self._infer_profile_id(sess.session_name, sess.profile_id)
            if self.registry.get(sess.profile_id):
                prof = self.registry.get(sess.profile_id)
            else:
                prof = self.registry.get(inferred_pid) or self.current_profile()
                sess.profile_id = prof.id

            if not sess.port_bindings:
                sess.port_bindings = self.sessions.allocate_local_ports(
                    prof.ports,
                    exclude_session_id=sess.session_id,
                    profile_id=prof.id,
                )
                sess.ports = [int(b["local"]) for b in sess.port_bindings]

            self.sessions.register(sess)
            self._manual_tunnel_stopped.discard(sess.session_id)
            target = prov.ssh_target(sess.session_name)
            if not await t_mgr.is_control_alive(sess.session_name, ssh_target=target):
                try:
                    await t_mgr.start(prov, sess.session_name, self._session_port_specs(sess))
                except Exception as exc:
                    self.append_log("tunnel", f"重连隧道提示 ({sess.session_name})：{exc}")
            reattached_sessions.append(sess)

        if not reattached_sessions:
            self.store.clear_active_session()
            return {"reattached": False, "reason": "remote_inactive"}

        primary = reattached_sessions[0]
        self._focus_session(primary)
        await self.refresh_cloud_status(force=True)
        self.append_log(
            "sibox",
            f"已从 SQLite 恢复并重新接管运行中会话：{primary.session_name} ({primary.provider_id}:{primary.accelerator})"
            + (f" 等共 {len(reattached_sessions)} 个实例" if len(reattached_sessions) > 1 else ""),
        )
        self._broadcast({"type": "state_dirty"})
        return {
            "reattached": True,
            "provider_id": primary.provider_id,
            "session_name": primary.session_name,
            "count": len(reattached_sessions),
        }

    async def start_tunnel_only(self) -> dict[str, Any]:
        if self.active_session_id:
            self._manual_tunnel_stopped.discard(self.active_session_id)
        focused_sess = self.sessions.get(self.active_session_id)
        specs = self._session_port_specs(focused_sess)
        res = await self.tunnel.start(self.active_provider(), self.session_name, specs)
        self._broadcast({"type": "state_dirty"})
        return res

    async def stop_tunnel_only(self) -> dict[str, Any]:
        if self.active_session_id:
            self._manual_tunnel_stopped.add(self.active_session_id)
        closed = await self.tunnel.stop()
        self._broadcast({"type": "state_dirty"})
        return {"ok": True, "closed": closed}

    async def sync_now(self) -> dict[str, Any]:
        cloud = await self.refresh_cloud_status(force=False)
        focused = self.sessions.get(self.active_session_id)
        if not cloud["vm_active"] and focused is None:
            return {"ok": False, "error": "当前无运行中的云端或 SSH 实例"}
        if focused is not None:
            res = await self._sync_session_profiles(focused, self.tunnel_pool.get(focused.session_id))
            self._broadcast({"type": "state_dirty"})
            return res
        prov = self.active_provider()
        profile = self.current_profile()
        res = await self.sync_manager.sync_profile(
            prov,
            self.tunnel,
            self.session_name,
            profile,
            remote_output_dir=profile.resolve_remote_output_dir(prov.remote_root(self.session_name)),
            hf_sync=self.settings_store.settings.hf_sync_enabled,
            hf_repo_id=self.settings_store.settings.hf_repo_id,
        )
        self._broadcast({"type": "state_dirty"})
        return res

    async def push_local_path(self, local_path: str, profile_id: Optional[str] = None) -> dict[str, Any]:
        p_in = Path(local_path).expanduser().resolve()
        if not p_in.exists():
            raise NotFoundError(f"本地路径不存在: {local_path}")
        profile = self.registry.get(profile_id) if profile_id else self.current_profile()
        if not profile:
            raise NotFoundError("未知场景")
        cloud = await self.refresh_cloud_status(force=False)
        if not cloud["vm_active"]:
            return {"ok": False, "error": "当前未连接任何运行节点；如需开机时自动带入，请放入暂存目录或在启动抽屉填写本地路径。"}
        res = await self.sync_manager.push_inputs(
            self.active_provider(),
            self.tunnel,
            self.session_name,
            profile,
            p_in,
        )
        self._broadcast({"type": "state_dirty"})
        return res

    async def remote_exec(self, command: str, timeout: int = 60, source_tag: str = "ui") -> dict[str, Any]:
        block_reason = check_exec_safety(
            command,
            provider_id=self.active_provider_id,
            block_dangerous=self.settings_store.settings.mcp_block_dangerous_exec,
        )
        if block_reason:
            raise ValidationError(block_reason)

        cloud = await self.refresh_cloud_status(force=False)
        if not cloud["vm_active"]:
            raise ValidationError("当前无运行中的实例，无法执行远端命令")
        rc, out = await self.tunnel.exec_remote(
            self.active_provider(),
            self.session_name,
            command,
            timeout=float(max(5, timeout)),
        )
        prefix = "[MCP] " if source_tag == "mcp" else ""
        self.append_log("exec", f"{prefix}$ {command} -> rc={rc}")
        return {"ok": rc == 0, "returncode": rc, "output": out}

    async def _execute_batch_job(self, job: BatchJob, cancel_event: asyncio.Event) -> None:
        """Execute a headless batch job end-to-end across Colab, AutoDL, or SSH host."""
        profile = self.registry.get(job.profile_id)
        if not profile:
            raise RuntimeError(f"Profile not found: {job.profile_id}")

        prov = self.get_provider(job.provider_id)
        prov_id = prov.info().id
        is_colab = prov_id == "colab"
        is_autodl = prov_id == "autodl"
        accel = self._validate_target(job.provider_id, job.accelerator)
        job_session = accel if prov_id == "ssh_host" else f"sibox-job-{job.id.lower()}"
        rate_hr = (
            self.colab.get_accelerator(accel).rate_cu_hr
            if is_colab
            else (self.autodl.get_accelerator(accel).rate_cny_hr if is_autodl else 0.0)
        )
        currency = "CU" if is_colab else ("CNY" if is_autodl else "SSH")

        self.append_log("job", f"[{job.id}] 开始执行批处理：{job.profile_name} ({job.provider_id}:{accel})")
        job.status = "grabbing"
        job.started_at = time.time()
        job.stage_note = f"正在连接 {accel}" if prov_id == "ssh_host" else f"正在申请 {accel}"
        self.job_runner.save(job)

        settings = self.settings_store.settings
        if not is_colab:
            rc, out = await prov.allocate(job_session, accel)
            if rc != 0:
                raise RuntimeError(f"{prov.info().name} ({accel}) 初始化失败: {out}")
        else:
            attempt = 1
            while True:
                if cancel_event.is_set():
                    job.status = "cancelled"
                    job.stage_note = "已取消"
                    self.job_runner.save(job)
                    return
                rc, out = await prov.allocate(job_session, accel)
                if rc == 0:
                    self.append_log("job", f"[{job.id}] 命中算力 {accel}")
                    break
                if settings.grab_max_attempts > 0 and attempt >= settings.grab_max_attempts:
                    raise RuntimeError(f"批处理申请 {accel} 超时")
                job.stage_note = f"遇 503 等待重抢 (第 {attempt} 次)"
                self.job_runner.save(job)
                for _ in range(settings.grab_interval_sec):
                    if cancel_event.is_set():
                        job.status = "cancelled"
                        job.stage_note = "已取消"
                        self.job_runner.save(job)
                        return
                    await asyncio.sleep(1)
                attempt += 1

        job_tunnel = TunnelManager(log_cb=self.append_log)
        job_pid_file: Optional[str] = None
        try:
            remote_root = prov.remote_root(job_session)
            if prov_id == "ssh_host":
                job_pid_file = f"{remote_root.rstrip('/')}/.sibox_job_{job.id.lower()}.pids"
            if job.input_local_path.strip():
                p_in = Path(job.input_local_path.strip()).expanduser()
                if p_in.exists():
                    await self.sync_manager.push_inputs(prov, job_tunnel, job_session, profile, p_in)
            elif self.count_staged_files(profile.id) > 0:
                await self.sync_manager.push_inputs(prov, job_tunnel, job_session, profile, STAGING_DIR / profile.id)

            job.status = "running"
            job.progress = 20
            job.stage_note = "初始化环境与运行批处理脚本"
            self.job_runner.save(job)

            boot_path = profile.bootstrap_path()
            batch_path = profile.batch_script_path()
            remote_constraints: Optional[str] = None
            c_path = profile.constraints_path()
            if c_path:
                remote_constraints = f"{remote_root.rstrip('/')}/sibox_constraints_{profile.id}.txt"
                rc_c, _ = await prov.upload_file(job_session, str(c_path), remote_constraints)
                if rc_c != 0:
                    remote_constraints = None

            env_map = profile.build_env_overrides(
                job.params,
                remote_root=remote_root,
                is_colab=is_colab,
                smoke=job.smoke,
                provider_id=prov_id,
                constraints_remote_path=remote_constraints,
            )
            if job_pid_file:
                env_map["SIBOX_PID_FILE"] = job_pid_file
            effective_hf = (self.secrets.get("hf_token") or "").strip()
            if effective_hf:
                env_map["HF_TOKEN"] = effective_hf
            env_exports = " ".join(f"{k}={shlex.quote(v)}" for k, v in env_map.items())

            r_boot = f"{remote_root.rstrip('/')}/sibox_job_boot_{job.id.lower()}.sh"
            await prov.upload_file(job_session, str(boot_path), r_boot)
            cmd_parts = [f"env {env_exports} bash {shlex.quote(r_boot)}"]
            if batch_path and batch_path.is_file():
                r_batch = f"{remote_root.rstrip('/')}/sibox_job_batch_{job.id.lower()}.sh"
                await prov.upload_file(job_session, str(batch_path), r_batch)
                cmd_parts.append(f"env {env_exports} bash {shlex.quote(r_batch)}")

            turbo_prefix = (
                "[ -f /etc/network_turbo ] && source /etc/network_turbo >/dev/null 2>&1 || true; "
                if (is_autodl and settings.autodl_enable_turbo)
                else ""
            )
            ssh_cmd = [*prov.ssh_base_args(job_session), turbo_prefix + " && ".join(cmd_parts)]
            proc = await asyncio.create_subprocess_exec(
                *ssh_cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
                env=child_env(),
            )
            read_task = (
                asyncio.create_task(self._read_stream(proc.stdout, f"job:{job.id}", parse_progress=False))
                if proc.stdout
                else None
            )
            wait_task = asyncio.create_task(proc.wait())
            cancel_task = asyncio.create_task(cancel_event.wait())
            await asyncio.wait({wait_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED)
            if cancel_event.is_set() and proc.returncode is None:
                await self._kill_proc_group(proc)
            if not wait_task.done():
                await wait_task
            if not cancel_task.done():
                cancel_task.cancel()
            if read_task is not None:
                await read_task
            rc_run = proc.returncode or 0
            if cancel_event.is_set():
                job.status = "cancelled"
                job.stage_note = "已取消"
                self.job_runner.save(job)
                return
            if rc_run != 0:
                raise RuntimeError(f"批处理脚本退出码 {rc_run}")

            job.status = "syncing"
            job.progress = 90
            job.stage_note = "正在拉回最终产物与 Checkpoint (rsync)"
            self.job_runner.save(job)

            sync_res = await self.sync_manager.sync_profile(
                prov,
                job_tunnel,
                job_session,
                profile,
                remote_output_dir=profile.resolve_remote_output_dir(remote_root),
                subdir=job.id,
                hf_sync=settings.hf_sync_enabled,
                hf_repo_id=settings.hf_repo_id,
            )
            job.sync_note = f"已拉回 ({sync_res.get('transport', 'rsync')}) {sync_res.get('files', 0)} 个文件至 artifacts/{profile.id}/{job.id}"
            job.progress = 100
            job.status = "done"
            job.finished_at = time.time()
            dur = int(job.finished_at - (job.started_at or job.finished_at))
            cost_val = round((dur / 3600.0) * rate_hr, 2) if (is_colab or is_autodl) else 0.0
            job.cu_cost = cost_val if is_colab else 0.0
            job.cost_amount = cost_val
            job.cost_currency = currency
            job.stage_note = "已完成并安全关机" if job.auto_stop else "已完成（保留实例）"
            self.job_runner.save(job)

            if is_colab or is_autodl:
                self.ledger.record(
                    LedgerEntry(
                        ts=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        date=datetime.now().date().isoformat(),
                        provider_id=prov_id,
                        session_name=job_session,
                        profile_id=profile.id,
                        profile_name=profile.name,
                        accelerator=accel,
                        duration_sec=dur,
                        cu_spent=cost_val if is_colab else 0.0,
                        amount=cost_val,
                        currency=currency,
                        mode="batch",
                    )
                )
            send_macos_notification("Sibox 批处理完成", f"{job.id} ({profile.name}) 产物已拉回本地", "Glass")
        finally:
            await job_tunnel.stop()
            if job.auto_stop:
                if prov_id == "ssh_host" and job_pid_file:
                    await self.ssh_host.stop_pid_file(accel, job_pid_file)
                    self.append_log("job", f"[{job.id}] 已按隔离 PID 文件释放 SSH 批处理进程 ({job_pid_file})")
                elif is_autodl:
                    await self.autodl.stop(job_session, release=False)
                    self.append_log("job", f"[{job.id}] 清理策略已执行：已停止/释放 {job_session}")
                else:
                    await prov.stop(job_session)
                    self.append_log("job", f"[{job.id}] 清理策略已执行：已停止/释放 {job_session}")
            self._broadcast({"type": "state_dirty"})

    async def _reconcile_session_tunnel(self, sess: RuntimeSession) -> bool:
        """Check whether a session's ControlMaster tunnel is alive and auto-heal unexpected drops."""
        prov = self.get_provider(sess.provider_id)
        target = prov.ssh_target(sess.session_name)
        t_mgr = self.tunnel_pool.get(sess.session_id)
        ctrl_alive = await t_mgr.is_control_alive(sess.session_name, ssh_target=target)
        if not ctrl_alive and sess.session_id not in self._manual_tunnel_stopped:
            self.append_log("tunnel", f"检测到会话 {sess.session_name} SSH 复用隧道意外断开，正在自动重连...")
            try:
                res = await t_mgr.start(prov, sess.session_name, self._session_port_specs(sess))
                ctrl_alive = bool(res.get("ok")) or await t_mgr.is_control_alive(
                    sess.session_name, ssh_target=target
                )
                if ctrl_alive:
                    self.append_log("tunnel", f"会话 {sess.session_name} SSH 复用隧道已自动重连。")
                    self._broadcast({"type": "state_dirty"})
                else:
                    self.append_log("tunnel", f"会话 {sess.session_name} 自动重连未完成：{res.get('message', '')}")
            except Exception as exc:
                self.append_log("tunnel", f"会话 {sess.session_name} 隧道自动重连异常：{exc}")
        return ctrl_alive

    async def _monitor_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(25)
                await self.refresh_cloud_status(force=False)
                active_sessions = list(self.sessions.list_active())
                if not active_sessions:
                    continue

                settings = self.settings_store.settings
                deploy_sid = (self.deploying_meta or {}).get("session_id") if self.runtime_busy() else None

                for sess in active_sessions:
                    if sess.session_id == deploy_sid:
                        continue
                    prov = self.get_provider(sess.provider_id)
                    t_mgr = self.tunnel_pool.get(sess.session_id)
                    ctrl_alive = await self._reconcile_session_tunnel(sess)
                    if ctrl_alive:
                        hw = await probe_remote_hardware(prov, t_mgr, sess.session_name)
                        self._session_hw[sess.session_id] = hw
                        if sess.session_id == self.active_session_id:
                            self.cached_hw = dict(hw)

                        if settings.sync_enabled:
                            last_at = self._session_last_sync_at.get(sess.session_id, 0.0)
                            if (time.time() - last_at) >= settings.sync_interval_minutes * 60:
                                await self._sync_session_profiles(sess, t_mgr)

                    if sess.provider_id in {"colab", "autodl"}:
                        uptime_sec = int(time.time() - sess.started_at) if sess.started_at else 0
                        rate = float(sess.usage_rate or (self.cached_status.get("usage_rate") if sess.session_id == self.active_session_id else 0.0) or 0.0)
                        est_cost = round((uptime_sec / 3600.0) * rate, 3)
                        sess_hw = self._session_hw.get(sess.session_id) or {}
                        guard = self.idle_guard_pool.get(sess.session_id).evaluate(
                            vm_active=True,
                            session_id=sess.cloud_session_id or sess.session_name,
                            gpu_util_pct=sess_hw.get("gpu_util_pct"),
                            job_busy=self.runtime_busy() or bool(self.job_runner.active_job_id),
                            estimated_cost=est_cost,
                            settings=settings,
                            billing_unit=sess.billing_unit,
                        )
                        if guard["should_auto_stop"]:
                            self.append_log("guard", f"会话 {sess.session_name} 空闲自动停机倒计时归零，执行同步并停机！")
                            await self.stop_runtime(sync_first=True, session_id=sess.session_id)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.append_log("monitor", f"后台守护巡检异常：{exc}")

    def start_background_tasks(self) -> None:
        self.job_runner.start_loop(self._execute_batch_job)
        if not self._monitor_task or self._monitor_task.done():
            self._monitor_task = asyncio.create_task(self._monitor_loop())
        if not self._reattach_task or self._reattach_task.done():
            self._reattach_task = asyncio.create_task(self.reattach_active_session())

    async def stop_background_tasks(self) -> None:
        await self.job_runner.stop_loop()
        for t in (self._monitor_task, self._reattach_task):
            if t and not t.done():
                t.cancel()
                try:
                    await t
                except asyncio.CancelledError:
                    pass
        try:
            await self.tunnel_pool.stop_all()
        except Exception:
            pass

    def list_artifacts(
        self,
        modality: str = "all",
        query: str = "",
        tag: str = "",
    ) -> list[dict[str, Any]]:
        meta_map = self.store.list_artifact_meta()
        return scan_artifacts(
            self.registry,
            modality_filter=modality,
            query=query,
            tag=tag,
            meta_map=meta_map,
        )

    def update_artifact_meta(
        self,
        rel_path: str,
        *,
        tags: Optional[list[str]] = None,
        notes: str = "",
        prompt: str = "",
        seed: str = "",
    ) -> dict[str, Any]:
        target = resolve_confined(ARTIFACTS_DIR, rel_path)
        if not target.is_file():
            raise NotFoundError(f"产物不存在: {rel_path}")
        norm_rel = target.relative_to(ARTIFACTS_DIR).as_posix()
        return self.store.upsert_artifact_meta(
            norm_rel,
            tags=tags,
            notes=notes,
            prompt=prompt,
            seed=seed,
            provider_id=self.active_provider_id,
            accelerator=self.active_accelerator,
        )

    def delete_artifact(self, rel_path: str) -> dict[str, Any]:
        target = resolve_confined(ARTIFACTS_DIR, rel_path)
        if not target.is_file():
            raise NotFoundError(f"产物不存在: {rel_path}")
        norm_rel = target.relative_to(ARTIFACTS_DIR).as_posix()
        target.unlink()
        self.store.delete_artifact_meta(norm_rel)
        self.append_log("sibox", f"已移除本地产物：{norm_rel}")
        return {"ok": True, "deleted": norm_rel}

    async def run_comfy_check(self) -> dict[str, Any]:
        return await asyncio.to_thread(check_comfy_readiness, self._resolve_comfy_url())

    async def run_last_frame(self, video_path: Path, out_path: Path) -> Path:
        return await asyncio.to_thread(extract_last_frame, video_path, out_path)

    async def run_concat(self, clips: list[Path], out_path: Path, crossfade: float) -> Path:
        return await asyncio.to_thread(concat_videos, clips, out_path, crossfade)

    async def run_upscale(self, in_video: Path, out_video: Path, batch: int, model: str) -> Path:
        def _cb(done: int, total: int, msg: str) -> None:
            self.last_progress["stage"] = "upscaling"
            self.last_progress["percent"] = int(done * 100 / max(1, total))
            self.last_progress["message"] = msg
            self._emit_progress()
            self.append_log("upscale", msg)

        return await asyncio.to_thread(
            upscale_video_remote,
            in_video,
            out_video,
            base_url=self._resolve_comfy_url(),
            batch_size=batch,
            model_name=model,
            progress_cb=_cb,
        )

    def _invalidate_colab_caches(self) -> None:
        self.toolchain_doctor.invalidate()
        self.cached_status["last_checked_at"] = 0.0

    def get_colab_auth_status(self, check_live: bool = False) -> dict[str, Any]:
        return self.colab_auth.inspect(self.colab.colab_bin, check_live=check_live)

    def start_colab_oauth(self) -> dict[str, Any]:
        res = self.colab_auth.start_oauth(self.colab.colab_bin)
        self.append_log("colab", "已生成 Google Colab OAuth2 授权链接，等待粘贴授权码…")
        return res

    def complete_colab_oauth(self, flow_id: str, code: str) -> dict[str, Any]:
        res = self.colab_auth.complete_oauth(flow_id, code, colab_bin=self.colab.colab_bin)
        self._invalidate_colab_caches()
        self.append_log("colab", "Google Colab OAuth2 授权成功，凭证已写入本机钥匙串。")
        return res

    def logout_colab_auth(self) -> dict[str, Any]:
        colab_active = any(s.provider_id == "colab" for s in self.sessions.list_active()) or (
            self.runtime_busy() and (self.deploying_meta or {}).get("provider_id") == "colab"
        )
        if colab_active:
            raise ConflictError("当前有正在运行的 Google Colab 实例，请先同步并停机后再退出或切换账号。")
        res = self.colab_auth.logout(self.colab.colab_bin)
        self._invalidate_colab_caches()
        self.append_log("colab", "已清除本机 Google Colab 授权凭证。")
        return res

    def install_colab_cli(self) -> dict[str, Any]:
        res = self.colab_auth.install_cli()
        self.colab.refresh_bin()
        self._invalidate_colab_caches()
        self.append_log("colab", "已通过 uv 安装 google-colab-cli。")
        return res
