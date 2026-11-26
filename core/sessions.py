"""Multi-session runtime registry backed by SQLite kv_meta."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import time
from typing import Any, Callable, Optional

from .store import SiboxStore


@dataclass
class RuntimeSession:
    """Normalized descriptor for an active or starting compute session."""

    session_id: str
    provider_id: str
    profile_id: str
    accelerator: str
    session_name: str
    started_at: float = field(default_factory=time.time)
    status: str = "running"
    ports: list[int] = field(default_factory=list)
    billing_unit: str = "CU"
    usage_rate: float = 0.0
    profile_ids: list[str] = field(default_factory=list)
    port_bindings: list[dict[str, Any]] = field(default_factory=list)
    hardware: Optional[str] = None
    shape: Optional[str] = None
    cloud_session_id: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.profile_ids and self.profile_id:
            self.profile_ids = [self.profile_id]
        if self.port_bindings and not self.ports:
            self.ports = [int(b["local"]) for b in self.port_bindings if "local" in b]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RuntimeSession":
        profile_id = str(raw.get("profile_id") or "comfyui")
        raw_pids = [str(p) for p in (raw.get("profile_ids") or []) if str(p).strip()]
        if not raw_pids and profile_id:
            raw_pids = [profile_id]
        raw_bindings = []
        for b in raw.get("port_bindings") or []:
            if isinstance(b, dict):
                nb = dict(b)
                hp = nb.get("health_path")
                nb["health_path"] = None if (not hp or str(hp) == "None") else str(hp)
                us = nb.get("url_suffix")
                nb["url_suffix"] = "" if (not us or str(us) == "None") else str(us)
                raw_bindings.append(nb)
        ports = [int(p) for p in (raw.get("ports") or [])]
        if not ports and raw_bindings:
            ports = [int(b["local"]) for b in raw_bindings if "local" in b]
        return cls(
            session_id=str(raw.get("session_id") or ""),
            provider_id=str(raw.get("provider_id") or "colab"),
            profile_id=profile_id,
            accelerator=str(raw.get("accelerator") or ""),
            session_name=str(raw.get("session_name") or ""),
            started_at=float(raw.get("started_at") or time.time()),
            status=str(raw.get("status") or "running"),
            ports=ports,
            billing_unit=str(raw.get("billing_unit") or "CU"),
            usage_rate=float(raw.get("usage_rate") or 0.0),
            profile_ids=raw_pids,
            port_bindings=raw_bindings,
            hardware=str(raw["hardware"]) if raw.get("hardware") else None,
            shape=str(raw["shape"]) if raw.get("shape") else None,
            cloud_session_id=str(raw["cloud_session_id"]) if raw.get("cloud_session_id") else None,
        )


def _extract_port_dict(spec: Any, profile_id: str = "") -> dict[str, Any]:
    if isinstance(spec, dict):
        hp = spec.get("health_path")
        us = spec.get("url_suffix")
        return {
            "local": int(spec["local"]),
            "remote": int(spec.get("remote", spec["local"])),
            "label": str(spec.get("label") or ""),
            "primary": bool(spec.get("primary", False)),
            "protocol": str(spec.get("protocol") or "http"),
            "health_path": None if (not hp or str(hp) == "None") else str(hp),
            "url_suffix": "" if (not us or str(us) == "None") else str(us),
            "profile_id": str(spec.get("profile_id") or profile_id),
        }
    hp = getattr(spec, "health_path", None)
    us = getattr(spec, "url_suffix", "")
    return {
        "local": int(spec.local),
        "remote": int(getattr(spec, "remote", spec.local)),
        "label": str(getattr(spec, "label", "")),
        "primary": bool(getattr(spec, "primary", False)),
        "protocol": str(getattr(spec, "protocol", "http")),
        "health_path": None if (not hp or str(hp) == "None") else str(hp),
        "url_suffix": "" if (not us or str(us) == "None") else str(us),
        "profile_id": profile_id,
    }


class SessionRegistry:
    """Persists active compute sessions across providers with port conflict detection."""

    META_KEY = "sessions_v2"

    def __init__(self, store: SiboxStore) -> None:
        self.store = store
        self._sessions: dict[str, RuntimeSession] = {}
        self._load_from_store()

    def _load_from_store(self) -> None:
        saved = self.store.get_meta(self.META_KEY)
        if isinstance(saved, dict):
            for sid, item in saved.items():
                if isinstance(item, dict) and item.get("session_name"):
                    sess = RuntimeSession.from_dict({"session_id": sid, **item})
                    if sess.status != "stopped":
                        self._sessions[sid] = sess
            return

        legacy = self.store.get_active_session()
        if isinstance(legacy, dict) and legacy.get("session_name"):
            sid = f"{legacy.get('provider_id', 'colab')}:{legacy['session_name']}"
            self._sessions[sid] = RuntimeSession(
                session_id=sid,
                provider_id=str(legacy.get("provider_id") or "colab"),
                profile_id=str(legacy.get("profile_id") or "comfyui"),
                accelerator=str(legacy.get("accelerator") or ""),
                session_name=str(legacy["session_name"]),
                started_at=float(legacy.get("started_at") or time.time()),
                status="running",
            )

    def _persist(self) -> None:
        payload = {sid: s.to_dict() for sid, s in self._sessions.items() if s.status != "stopped"}
        if payload:
            self.store.set_meta(self.META_KEY, payload)
        else:
            self.store.delete_meta(self.META_KEY)

    def register(self, session: RuntimeSession) -> RuntimeSession:
        self._sessions[session.session_id] = session
        self._persist()
        return session

    def get(self, session_id: str) -> Optional[RuntimeSession]:
        return self._sessions.get(session_id)

    def find_by_session_name(self, provider_id: str, session_name: str) -> Optional[RuntimeSession]:
        for sess in self.list_active():
            if sess.provider_id == provider_id and sess.session_name == session_name:
                return sess
        return None

    def remove(self, session_id: str) -> Optional[RuntimeSession]:
        removed = self._sessions.pop(session_id, None)
        self._persist()
        return removed

    def clear(self) -> None:
        self._sessions.clear()
        self._persist()

    def list_active(self) -> list[RuntimeSession]:
        return [s for s in self._sessions.values() if s.status != "stopped"]

    def to_dicts(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self.list_active()]

    def detect_port_conflicts(
        self,
        ports: list[int],
        *,
        exclude_session_id: Optional[str] = None,
    ) -> list[int]:
        wanted = set(int(p) for p in ports)
        conflicts: set[int] = set()
        for sid, sess in self._sessions.items():
            if sid == exclude_session_id or sess.status == "stopped":
                continue
            used = set(sess.ports)
            used.update(int(b["local"]) for b in sess.port_bindings if "local" in b)
            conflicts.update(wanted.intersection(used))
        return sorted(conflicts)

    def allocate_local_ports(
        self,
        wanted_ports: list[Any],
        *,
        exclude_session_id: Optional[str] = None,
        probe_fn: Optional[Callable[[str, int, float], bool]] = None,
        profile_id: str = "",
        existing_bindings: Optional[list[dict[str, Any]]] = None,
    ) -> list[dict[str, Any]]:
        """Assign conflict-free local ports, preserving existing bindings and deduping shared VM remotes."""
        reserved: set[int] = set()
        for sid, sess in self._sessions.items():
            if sid == exclude_session_id or sess.status == "stopped":
                continue
            reserved.update(int(p) for p in sess.ports)
            reserved.update(int(b["local"]) for b in sess.port_bindings if "local" in b)

        bindings: list[dict[str, Any]] = []
        seen_remote: set[tuple[int, str]] = set()
        for raw_b in existing_bindings or []:
            b = dict(raw_b)
            local_p = int(b["local"])
            remote_p = int(b.get("remote", local_p))
            proto = str(b.get("protocol") or "http")
            reserved.add(local_p)
            seen_remote.add((remote_p, proto))
            bindings.append(b)

        for spec in wanted_ports:
            entry = _extract_port_dict(spec, profile_id=profile_id)
            remote_key = (int(entry["remote"]), str(entry["protocol"]))
            if existing_bindings is not None and remote_key in seen_remote:
                continue

            desired_local = int(entry["local"])
            candidate = desired_local
            for _ in range(100):
                in_reserved = candidate in reserved
                in_use = bool(probe_fn and probe_fn("127.0.0.1", candidate, 0.15))
                if not in_reserved and not in_use:
                    break
                candidate += 1

            reserved.add(candidate)
            seen_remote.add(remote_key)
            entry["local"] = candidate
            entry["remapped"] = candidate != desired_local
            bindings.append(entry)

        return bindings
