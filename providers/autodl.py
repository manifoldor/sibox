"""AutoDL Cloud GPU Provider backed by AutoDL Container Instance Pro OpenAPI."""

from __future__ import annotations

import asyncio
from pathlib import Path
import re
import shlex
import time
from typing import Any, Callable, Optional

import httpx

from core.config import SiboxSettings, child_env
from core.secrets import SecretStore
from core.store import SiboxStore

from .base import (
    AcceleratorSpec,
    BaseProvider,
    BillingInfo,
    ProviderCapabilities,
    ProviderInfo,
    SessionStatus,
)


AUTODL_ACCELERATORS: list[AcceleratorSpec] = [
    AcceleratorSpec(
        id="RTX-5090",
        name="RTX 5090",
        kind="GPU",
        vram="32.0 GiB VRAM",
        ram="90 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=3.20,
        currency="CNY",
        badge="新代性价比",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "5090-p"},
    ),
    AcceleratorSpec(
        id="RTX-PRO-6000",
        name="RTX PRO 6000 Blackwell",
        kind="GPU",
        vram="96.0 GiB VRAM",
        ram="180 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=5.80,
        currency="CNY",
        badge="旗舰 96G",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "pro6000-p"},
    ),
    AcceleratorSpec(
        id="RTX-4090",
        name="RTX 4090",
        kind="GPU",
        vram="24.0 GiB VRAM",
        ram="64 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=2.18,
        currency="CNY",
        badge="主流推荐",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "4090-p"},
    ),
    AcceleratorSpec(
        id="RTX-4090D",
        name="RTX 4090D",
        kind="GPU",
        vram="24.0 GiB VRAM",
        ram="64 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=1.98,
        currency="CNY",
        badge="轻量优选",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "4090d-p"},
    ),
    AcceleratorSpec(
        id="A800-80G",
        name="NVIDIA A800 80G",
        kind="GPU",
        vram="80.0 GiB HBM2e",
        ram="120 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=6.90,
        currency="CNY",
        badge="大显存微调",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "a800-p"},
    ),
    AcceleratorSpec(
        id="H800-80G",
        name="NVIDIA H800 80G",
        kind="GPU",
        vram="80.0 GiB HBM3",
        ram="180 GB RAM",
        disk="50 GB + 持久化 tmp",
        rate_cu_hr=0.0,
        rate_cny_hr=9.50,
        currency="CNY",
        badge="FP8 极速",
        supports_high_mem=False,
        extra={"gpu_spec_uuid": "h800-p"},
    ),
]

_AUTODL_MAP: dict[str, AcceleratorSpec] = {spec.id.upper(): spec for spec in AUTODL_ACCELERATORS}
_SSH_CMD_RE = re.compile(r"-p\s+(\d+)\s+(?:root@)?([A-Za-z0-9._-]+)")
_DEFAULT_PUBLIC_IMAGE = "base-image-pytorch-2.4-cu121"


def _default_ssh_identity() -> str:
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519", "id_ecdsa", "id_rsa"):
        if (ssh_dir / name).is_file():
            return f"~/.ssh/{name}"
    return "~/.ssh/id_ed25519"


def _find_ssh_pubkey() -> Optional[str]:
    ssh_dir = Path.home() / ".ssh"
    for name in ("id_ed25519.pub", "id_ecdsa.pub", "id_rsa.pub"):
        p = ssh_dir / name
        if p.is_file():
            return str(p)
    return None


class AutoDLProvider(BaseProvider):
    """Concrete AutoDL Container Instance Pro provider with CNY billing & SSH ControlMaster support."""

    def __init__(
        self,
        secret_store: SecretStore,
        settings_getter: Callable[[], SiboxSettings],
        store: Optional[SiboxStore] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        poll_interval_sec: float = 3.0,
    ) -> None:
        self.secrets = secret_store
        self._settings_getter = settings_getter
        self.store = store
        self._transport = transport
        self.poll_interval_sec = poll_interval_sec
        self._instances_cache: dict[str, dict[str, Any]] = {}
        self._last_voucher_cny: Optional[float] = None
        if self.store is not None:
            saved = self.store.get_meta("autodl_instances")
            if isinstance(saved, dict):
                self._instances_cache = dict(saved)

    def _persist_cache(self) -> None:
        if self.store is not None:
            self.store.set_meta("autodl_instances", self._instances_cache)

    def _has_token(self) -> bool:
        return bool(self.secrets.get("autodl_token"))

    def _require_token(self) -> str:
        tok = self.secrets.get("autodl_token")
        if not tok:
            raise RuntimeError("未配置 AutoDL 开发者 Token，请先在「算力与账本」存入 Keychain。")
        return tok

    def info(self) -> ProviderInfo:
        configured = self._has_token()
        return ProviderInfo(
            id="autodl",
            name="AutoDL",
            status="active",
            adapter_class="AutoDLProvider",
            subtitle="已配置" if configured else "待配 Token",
            description="按量计费 · /root/autodl-tmp 持久化缓存 · 关机保盘。",
            capabilities=ProviderCapabilities(
                ephemeral_vm=True,
                supports_billing=True,
                supports_auto_grab=False,
                supports_drivemount=False,
                supports_release=True,
            ),
            meta={
                "token_configured": configured,
                "currency": "CNY",
                "base_url": self._settings_getter().autodl_base_url,
                "remote_root": "/root/autodl-tmp/sibox",
            },
        )

    def list_accelerators(self) -> list[AcceleratorSpec]:
        return list(AUTODL_ACCELERATORS)

    def get_accelerator(self, accelerator_id: str) -> AcceleratorSpec:
        key = accelerator_id.upper().strip()
        if key not in _AUTODL_MAP:
            raise ValueError(f"Unsupported AutoDL accelerator: {accelerator_id}")
        return _AUTODL_MAP[key]

    def remote_root(self, session_name: str) -> str:
        return "/root/autodl-tmp/sibox"

    def _find_cached_instance(self, session_name: str) -> Optional[dict[str, Any]]:
        if session_name in self._instances_cache:
            return self._instances_cache[session_name]
        for rec in self._instances_cache.values():
            if rec.get("instance_uuid") == session_name or rec.get("session_name") == session_name or rec.get("instance_name") == session_name:
                return rec
        return None

    def _cache_instance(self, session_name: str, inst: dict[str, Any]) -> dict[str, Any]:
        norm = self._normalize_instance(inst)
        if session_name and not norm.get("session_name"):
            norm["session_name"] = session_name
        key = norm.get("instance_name") or norm.get("instance_uuid") or session_name
        if key:
            self._instances_cache[key] = norm
        if norm.get("instance_uuid"):
            self._instances_cache[norm["instance_uuid"]] = norm
        if session_name:
            self._instances_cache[session_name] = norm
        self._persist_cache()
        return norm

    @staticmethod
    def _normalize_instance(inst: dict[str, Any]) -> dict[str, Any]:
        uuid = str(inst.get("instance_uuid") or inst.get("uuid") or inst.get("id") or "")
        name = str(inst.get("instance_name") or inst.get("name") or uuid)
        status = str(inst.get("status") or inst.get("state") or "unknown").lower()
        proxy_host = str(inst.get("proxy_host") or inst.get("ssh_host") or "").strip()
        ssh_port = inst.get("ssh_port")
        ssh_cmd = str(inst.get("ssh_command") or "").strip()
        if (not proxy_host or not ssh_port) and ssh_cmd:
            if m := _SSH_CMD_RE.search(ssh_cmd):
                ssh_port = int(m.group(1))
                proxy_host = m.group(2)

        raw_price = inst.get("price_cny_hr")
        if raw_price is None:
            # AutoDL API often reports milli-yuan or RMB float in charge_price/price
            p_val = inst.get("charge_price") if inst.get("charge_price") is not None else inst.get("price")
            if p_val is not None:
                f_val = float(p_val)
                raw_price = round(f_val / 1000.0, 3) if f_val > 50 else round(f_val, 3)
            else:
                raw_price = 0.0

        return {
            "instance_uuid": uuid,
            "instance_name": name,
            "session_name": name,
            "status": status,
            "gpu_name": str(inst.get("gpu_name") or inst.get("gpu_spec_uuid") or inst.get("hardware") or "AutoDL GPU"),
            "region": str(inst.get("region_name") or inst.get("data_center") or inst.get("machine_alias") or "AutoDL Cloud"),
            "proxy_host": proxy_host,
            "ssh_port": int(ssh_port) if ssh_port else None,
            "price_cny_hr": float(raw_price or 0.0),
        }

    async def _api_call(
        self,
        method: str,
        path: str,
        payload: Optional[dict[str, Any]] = None,
        timeout: float = 20.0,
    ) -> Any:
        token = self._require_token()
        base_url = self._settings_getter().autodl_base_url.rstrip("/") or "https://api.autodl.com"
        headers = {
            "Authorization": token,
            "Content-Type": "application/json",
        }
        client_kwargs: dict[str, Any] = {"base_url": base_url, "timeout": timeout}
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        async with httpx.AsyncClient(**client_kwargs) as client:
            if method.upper() == "GET":
                resp = await client.request("GET", path, headers=headers, json=payload)
            else:
                resp = await client.request(method.upper(), path, headers=headers, json=payload or {})

        if resp.status_code >= 400:
            raise RuntimeError(f"AutoDL HTTP {resp.status_code}: {resp.text[:200]}")

        body = resp.json() if resp.content else {}
        if isinstance(body, dict) and "code" in body:
            code = body.get("code")
            if code not in ("Success", "0", 0, None):
                msg = body.get("msg") or body.get("message") or str(code)
                raise RuntimeError(f"AutoDL API ({code}): {msg}")
            return body.get("data")
        return body

    async def list_all_instances(self) -> list[dict[str, Any]]:
        if not self._has_token():
            return []
        data = await self._api_call(
            "POST",
            "/api/v1/dev/instance/pro/list",
            {"page_index": 1, "page_size": 50},
        )
        raw_list: list[dict[str, Any]] = []
        if isinstance(data, list):
            raw_list = data
        elif isinstance(data, dict):
            for key in ("list", "instances", "items", "records"):
                if isinstance(data.get(key), list):
                    raw_list = data[key]
                    break
        out: list[dict[str, Any]] = []
        for item in raw_list:
            if isinstance(item, dict):
                norm = self._cache_instance(str(item.get("instance_name") or item.get("instance_uuid") or ""), item)
                out.append(norm)
        return out

    async def list_active_sessions(self) -> list[SessionStatus]:
        try:
            instances = await self.list_all_instances()
        except Exception:
            return []
        sessions: list[SessionStatus] = []
        for inst in instances:
            if inst["status"] == "running":
                sessions.append(
                    SessionStatus(
                        active=True,
                        session_name=inst["session_name"],
                        session_id=inst["instance_uuid"],
                        hardware=inst["gpu_name"],
                        shape=f"{inst['region']} · {inst['proxy_host']}:{inst['ssh_port'] or ''}".strip(" ·:"),
                        vm_status="RUNNING",
                        extra=inst,
                    )
                )
        return sessions

    async def get_status(self, session_name: str) -> SessionStatus:
        if not self._has_token():
            return SessionStatus(active=False, session_name=session_name)

        cached = self._find_cached_instance(session_name)
        if not cached or not cached.get("instance_uuid"):
            await self.list_all_instances()
            cached = self._find_cached_instance(session_name)
        if not cached or not cached.get("instance_uuid"):
            return SessionStatus(active=False, session_name=session_name)

        uuid = cached["instance_uuid"]
        try:
            data = await self._api_call(
                "GET",
                "/api/v1/dev/instance/pro/snapshot",
                {"instance_uuid": uuid},
            )
            if isinstance(data, dict):
                data.setdefault("instance_uuid", uuid)
                data.setdefault("instance_name", cached.get("instance_name") or session_name)
                cached = self._cache_instance(session_name, data)
        except Exception:
            pass

        is_running = cached.get("status") == "running"
        return SessionStatus(
            active=is_running,
            session_name=cached.get("session_name") or session_name,
            session_id=uuid,
            hardware=cached.get("gpu_name"),
            shape=f"{cached.get('region', 'AutoDL')} · {cached.get('proxy_host', '')}:{cached.get('ssh_port') or ''}".strip(" ·:"),
            vm_status=str(cached.get("status") or "").upper() or None,
            extra=cached,
        )

    async def get_billing(self) -> BillingInfo:
        if not self._has_token():
            return BillingInfo(
                balance=None,
                unit="CNY",
                usage_rate=0.0,
                active_assignments=0,
                error="未配置 AutoDL 开发者 Token",
            )
        try:
            data = await self._api_call("POST", "/api/v1/dev/wallet/balance", {})
        except Exception as exc:
            return BillingInfo(
                balance=None,
                unit="CNY",
                usage_rate=0.0,
                active_assignments=0,
                error=str(exc),
            )

        assets = float((data or {}).get("assets") or 0.0)
        voucher = float((data or {}).get("voucher_balance") or 0.0)
        balance_cny = round(assets / 1000.0, 2)
        self._last_voucher_cny = round(voucher / 1000.0, 2)

        seen_uuids: set[str] = set()
        rate = 0.0
        active_cnt = 0
        for rec in self._instances_cache.values():
            uid = rec.get("instance_uuid")
            if not uid or uid in seen_uuids:
                continue
            seen_uuids.add(uid)
            if rec.get("status") == "running":
                active_cnt += 1
                rate += float(rec.get("price_cny_hr") or 0.0)

        return BillingInfo(
            balance=balance_cny,
            unit="CNY",
            usage_rate=round(rate, 2),
            active_assignments=active_cnt,
        )

    async def allocate(
        self,
        session_name: str,
        accelerator: str,
        high_mem: bool = False,
    ) -> tuple[int, str]:
        self._require_token()
        spec = self.get_accelerator(accelerator)
        settings = self._settings_getter()

        try:
            instances = await self.list_all_instances()
        except Exception as exc:
            return 1, f"查询 AutoDL 实例列表失败: {exc}"

        existing = next(
            (i for i in instances if i["instance_name"] == session_name or i["instance_uuid"] == session_name),
            None,
        )

        instance_uuid = ""
        if existing:
            instance_uuid = existing["instance_uuid"]
            if existing["status"] == "running" and existing.get("proxy_host") and existing.get("ssh_port"):
                self._cache_instance(session_name, existing)
                return 0, f"Reused running AutoDL instance {instance_uuid}"
            if existing["status"] in {"shutdown", "stopped"}:
                await self._api_call(
                    "POST",
                    "/api/v1/dev/instance/pro/power_on",
                    {"instance_uuid": instance_uuid},
                )
        else:
            image_uuid = settings.autodl_default_image_uuid.strip() or _DEFAULT_PUBLIC_IMAGE
            payload: dict[str, Any] = {
                "gpu_spec_uuid": spec.extra.get("gpu_spec_uuid", "4090-p"),
                "req_gpu_amount": 1,
                "image_uuid": image_uuid,
                "cuda_v_from": 121,
                "expand_system_disk_by_gb": int(settings.autodl_expand_disk_gb or 0),
                "instance_name": session_name,
            }
            if settings.autodl_default_region.strip():
                payload["data_center_list"] = [
                    r.strip() for r in settings.autodl_default_region.split(",") if r.strip()
                ]
            try:
                created = await self._api_call("POST", "/api/v1/dev/instance/pro/create", payload)
            except Exception as exc:
                return 1, str(exc)

            if isinstance(created, dict):
                instance_uuid = str(created.get("instance_uuid") or created.get("uuid") or "")
            elif isinstance(created, str):
                instance_uuid = created.strip()

        if not instance_uuid:
            return 1, "AutoDL create response did not include instance_uuid"

        deadline = time.monotonic() + 180.0
        last_status = "starting"
        while time.monotonic() < deadline:
            try:
                snap = await self._api_call(
                    "GET",
                    "/api/v1/dev/instance/pro/snapshot",
                    {"instance_uuid": instance_uuid},
                )
                if isinstance(snap, dict):
                    snap.setdefault("instance_uuid", instance_uuid)
                    snap.setdefault("instance_name", session_name)
                    norm = self._cache_instance(session_name, snap)
                    last_status = norm["status"]
                    if norm["status"] == "running" and norm.get("proxy_host") and norm.get("ssh_port"):
                        return 0, (
                            f"AutoDL instance {instance_uuid} ready at "
                            f"{norm['proxy_host']}:{norm['ssh_port']}"
                        )
                    if norm["status"] in {"error", "failed", "released"}:
                        return 1, f"AutoDL instance entered terminal state: {norm['status']}"
            except Exception:
                pass
            await asyncio.sleep(self.poll_interval_sec)

        return 1, f"AutoDL instance {instance_uuid} timed out waiting for running (last={last_status})"

    async def stop(self, session_name: str, release: bool = False) -> tuple[int, str]:
        if not self._has_token():
            return 1, "未配置 AutoDL 开发者 Token"

        cached = self._find_cached_instance(session_name)
        if not cached:
            await self.list_all_instances()
            cached = self._find_cached_instance(session_name)
        if not cached or not cached.get("instance_uuid"):
            return 0, f"No AutoDL instance mapped for {session_name}"

        uuid = cached["instance_uuid"]
        try:
            await self._api_call(
                "POST",
                "/api/v1/dev/instance/pro/power_off",
                {"instance_uuid": uuid},
            )
            cached["status"] = "shutdown"
            self._cache_instance(session_name, cached)
            if release:
                await self._api_call(
                    "POST",
                    "/api/v1/dev/instance/pro/release",
                    {"instance_uuid": uuid},
                )
                self._instances_cache.pop(session_name, None)
                self._instances_cache.pop(uuid, None)
                self._persist_cache()
                return 0, f"AutoDL instance {uuid} powered off and released."
            return 0, f"AutoDL instance {uuid} powered off (/root/autodl-tmp preserved)."
        except Exception as exc:
            return 1, str(exc)

    async def release_instance(self, instance_uuid: str) -> tuple[int, str]:
        """Explicit two-step power_off -> release lifecycle on an instance UUID."""
        self._require_token()
        try:
            try:
                await self._api_call(
                    "POST",
                    "/api/v1/dev/instance/pro/power_off",
                    {"instance_uuid": instance_uuid},
                )
            except Exception:
                pass
            await self._api_call(
                "POST",
                "/api/v1/dev/instance/pro/release",
                {"instance_uuid": instance_uuid},
            )
            for k in [k for k, v in self._instances_cache.items() if v.get("instance_uuid") == instance_uuid]:
                self._instances_cache.pop(k, None)
            self._persist_cache()
            return 0, f"Released AutoDL instance {instance_uuid}"
        except Exception as exc:
            return 1, str(exc)

    async def test_connection(self) -> dict[str, Any]:
        """Validate AutoDL token, wallet API, instance list, and local SSH public key."""
        pubkey = _find_ssh_pubkey()
        if not self._has_token():
            return {
                "ok": False,
                "token_configured": False,
                "ssh_pubkey": pubkey,
                "error": "尚未在 macOS Keychain 中保存 AutoDL 开发者 Token",
            }
        billing = await self.get_billing()
        if billing.error:
            return {
                "ok": False,
                "token_configured": True,
                "ssh_pubkey": pubkey,
                "error": billing.error,
            }
        instances = await self.list_all_instances()
        return {
            "ok": True,
            "token_configured": True,
            "balance_cny": billing.balance,
            "voucher_cny": self._last_voucher_cny,
            "instances_count": len(instances),
            "running_count": sum(1 for i in instances if i["status"] == "running"),
            "ssh_pubkey": pubkey,
        }

    def ssh_target(self, session_name: str) -> str:
        cached = self._find_cached_instance(session_name)
        if not cached or not cached.get("proxy_host"):
            raise RuntimeError(f"AutoDL instance {session_name} missing proxy_host")
        return f"root@{cached['proxy_host']}"

    def ssh_base_args(self, session_name: str) -> list[str]:
        cached = self._find_cached_instance(session_name)
        if not cached or not cached.get("proxy_host") or not cached.get("ssh_port"):
            raise RuntimeError(f"AutoDL instance {session_name} missing SSH host/port")
        identity = _default_ssh_identity()
        return [
            "ssh",
            "-p",
            str(cached["ssh_port"]),
            "-i",
            identity,
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "ServerAliveCountMax=3",
            f"root@{cached['proxy_host']}",
        ]

    async def upload_file(
        self,
        session_name: str,
        local_path: str,
        remote_path: str,
    ) -> tuple[int, str]:
        data = Path(local_path).read_bytes()
        parent = str(Path(remote_path).parent)
        q_parent = shlex.quote(parent)
        q_remote = shlex.quote(remote_path)
        proc = await asyncio.create_subprocess_exec(
            *self.ssh_base_args(session_name),
            f"mkdir -p {q_parent} && cat > {q_remote}",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=child_env(),
        )
        out_b, _ = await proc.communicate(input=data)
        return proc.returncode or 0, out_b.decode("utf-8", "replace").strip()
