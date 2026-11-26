"""Pluggable profile registry loading profiles/<id>/profile.yaml descriptors."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field
import yaml


class PortSpec(BaseModel):
    """Port forwarding rule exposed over Sibox's multiplexed SSH tunnel."""

    local: int
    remote: int
    label: str
    primary: bool = False
    protocol: Literal["http", "ssh", "info"] = "http"
    health_path: Optional[str] = None
    url_suffix: str = ""

    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.local}{self.url_suffix}"


class ParamOption(BaseModel):
    value: str
    label: str


class ParamFieldSpec(BaseModel):
    key: str
    env_var: str
    label: str
    type: Literal["select", "text", "boolean"] = "select"
    default: Any = ""
    options: list[ParamOption] = Field(default_factory=list)
    placeholder: str = ""


class ProfileSpec(BaseModel):
    """Declarative specification for one Sibox workload profile."""

    id: str
    order: int = 100
    name: str
    category: str
    category_badge: str
    stack: str
    summary: str
    recommended_gpu: str
    alt_gpus: list[str]
    modes: list[str] = Field(default_factory=lambda: ["交互工作台"])
    supports_batch: bool = True
    accent_bg: str = "#E8F0FE"
    accent_ink: str = "#1A73E8"
    icon: str = "cube"
    ports: list[PortSpec] = Field(default_factory=list)
    endpoint_notes: list[dict[str, str]] = Field(default_factory=list)
    params: list[ParamFieldSpec] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)
    remote_output_dir: str = "/content/sibox_outputs"
    bootstrap: str = "bootstrap.sh"
    constraints: str = "constraints.txt"
    constraints_version: str = "2026.11"
    batch_script: Optional[str] = None
    artifact_globs: list[str] = Field(default_factory=list)
    post_actions: list[str] = Field(default_factory=list)
    profile_dir: str = ""

    def primary_port(self) -> Optional[PortSpec]:
        for p in self.ports:
            if p.primary:
                return p
        return self.ports[0] if self.ports else None

    def bootstrap_path(self) -> Path:
        return Path(self.profile_dir) / self.bootstrap

    def constraints_path(self) -> Optional[Path]:
        if not self.profile_dir or not self.constraints:
            return None
        p = Path(self.profile_dir) / self.constraints
        return p if p.is_file() else None

    def constraints_locked(self) -> bool:
        return self.constraints_path() is not None

    def constraints_count(self) -> int:
        cp = self.constraints_path()
        if not cp:
            return 0
        return sum(
            1
            for ln in cp.read_text(encoding="utf-8", errors="ignore").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        )

    def batch_script_path(self) -> Optional[Path]:
        if not self.batch_script:
            return None
        return Path(self.profile_dir) / self.batch_script

    def resolve_remote_output_dir(self, remote_root: str = "/content") -> str:
        root = remote_root.rstrip("/") or "/content"
        raw = self.remote_output_dir.strip() or "/content/sibox_outputs"
        if root == "/content":
            return raw
        if raw.startswith("/content/"):
            return f"{root}/{raw[len('/content/'):]}"
        if raw == "/content":
            return root
        return f"{root}/sibox_outputs/{self.id}"

    def resolve_remote_input_dir(self, remote_root: str = "/content") -> str:
        root = remote_root.rstrip("/") or "/content"
        return f"{root}/sibox_inputs/{self.id}"

    def build_env_overrides(
        self,
        user_params: dict[str, Any],
        remote_root: str = "/content",
        is_colab: bool = True,
        smoke: bool = False,
        provider_id: Optional[str] = None,
        constraints_remote_path: Optional[str] = None,
    ) -> dict[str, str]:
        """Translate UI param dictionary into remote bootstrap environment variables."""
        root = remote_root.rstrip("/") or "/content"
        resolved_provider = provider_id or ("colab" if is_colab else "ssh_host")
        env: dict[str, str] = {
            "SIBOX_PROFILE_ID": self.id,
            "SIBOX_PROVIDER": resolved_provider,
            "SIBOX_ROOT": root,
            "SIBOX_IS_COLAB": "1" if is_colab else "0",
            "SIBOX_SMOKE": "1" if smoke else "0",
            "SIBOX_PINNED_DEPS": "1",
            "SIBOX_PID_FILE": f"{root}/.sibox_pids",
            "SIBOX_OUTPUT_DIR": self.resolve_remote_output_dir(root),
            "SIBOX_INPUT_DIR": self.resolve_remote_input_dir(root),
        }
        if constraints_remote_path:
            env["SIBOX_CONSTRAINTS_FILE"] = constraints_remote_path
        if resolved_provider == "autodl":
            cache_root = f"{root}/.cache"
            env.update(
                {
                    "HF_HOME": f"{cache_root}/huggingface",
                    "TORCH_HOME": f"{cache_root}/torch",
                    "PIP_CACHE_DIR": f"{cache_root}/pip",
                    "XDG_CACHE_HOME": cache_root,
                }
            )
        for field in self.params:
            val = user_params.get(field.key, field.default)
            if field.type == "boolean":
                env[field.env_var] = "1" if bool(val) else "0"
            elif val is not None:
                env[field.env_var] = str(val)
        return env


class ProfileRegistry:
    """Discovers and reloads profiles/*/profile.yaml descriptors dynamically."""

    def __init__(self, profiles_dir: Path) -> None:
        self.profiles_dir = profiles_dir
        self._profiles: dict[str, ProfileSpec] = {}
        self.reload()

    def reload(self) -> list[ProfileSpec]:
        loaded: dict[str, ProfileSpec] = {}
        if self.profiles_dir.is_dir():
            for child in sorted(self.profiles_dir.iterdir()):
                yaml_file = child / "profile.yaml"
                if not child.is_dir() or not yaml_file.is_file():
                    continue
                raw = yaml.safe_load(yaml_file.read_text(encoding="utf-8")) or {}
                raw.setdefault("id", child.name)
                raw["profile_dir"] = str(child.resolve())
                spec = ProfileSpec(**raw)
                loaded[spec.id] = spec
        ordered = sorted(loaded.values(), key=lambda p: (p.order, p.id))
        self._profiles = {p.id: p for p in ordered}
        return ordered

    def list(self) -> list[ProfileSpec]:
        return list(self._profiles.values())

    def get(self, profile_id: str) -> Optional[ProfileSpec]:
        return self._profiles.get(profile_id)

    def raw_yaml(self, profile_id: str) -> str:
        spec = self.get(profile_id)
        if not spec:
            raise KeyError(f"Unknown profile: {profile_id}")
        yaml_file = Path(spec.profile_dir) / "profile.yaml"
        return yaml_file.read_text(encoding="utf-8")

    def raw_constraints(self, profile_id: str) -> str:
        spec = self.get(profile_id)
        if not spec:
            raise KeyError(f"Unknown profile: {profile_id}")
        cp = spec.constraints_path()
        if not cp:
            return ""
        return cp.read_text(encoding="utf-8")
