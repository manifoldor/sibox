"""Abstract compute provider protocol and shared Pydantic data contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class AcceleratorSpec(BaseModel):
    """Hardware tier or host exposed by a compute provider."""

    id: str
    name: str
    kind: Literal["GPU", "TPU", "CPU"] = "GPU"
    vram: str
    ram: str
    disk: str
    rate_cu_hr: float = 0.0
    rate_cny_hr: float = 0.0
    currency: str = "CU"
    badge: str = ""
    supports_high_mem: bool = True
    online: Optional[bool] = None
    extra: dict[str, Any] = Field(default_factory=dict)


class ProviderCapabilities(BaseModel):
    """Feature matrix describing lifecycle capabilities of a provider."""

    ephemeral_vm: bool = True
    supports_billing: bool = True
    supports_auto_grab: bool = True
    supports_drivemount: bool = False
    supports_release: bool = False


class ProviderInfo(BaseModel):
    """Metadata describing a compute provider and its activation state."""

    id: str
    name: str
    status: Literal["active", "reserved"] = "active"
    adapter_class: str
    subtitle: str
    description: str
    capabilities: ProviderCapabilities = Field(default_factory=ProviderCapabilities)
    meta: dict[str, Any] = Field(default_factory=dict)


class SessionStatus(BaseModel):
    """Normalized runtime state of a provider session."""

    active: bool = False
    session_name: str
    session_id: Optional[str] = None
    hardware: Optional[str] = None
    shape: Optional[str] = None
    vm_status: Optional[str] = None
    extra: dict[str, Any] = Field(default_factory=dict)


class BillingInfo(BaseModel):
    """Normalized account billing and capacity usage snapshot."""

    balance: Optional[float] = None
    unit: str = "CU"
    usage_rate: float = 0.0
    active_assignments: int = 0
    error: Optional[str] = None


class BaseProvider(ABC):
    """Unified interface enabling Sibox to support Colab, SSH GPU nodes, and Cloud backends."""

    @abstractmethod
    def info(self) -> ProviderInfo:
        """Return provider metadata and capability flags."""

    @abstractmethod
    def list_accelerators(self) -> list[AcceleratorSpec]:
        """Return accelerators offered by this provider."""

    @abstractmethod
    async def get_status(self, session_name: str) -> SessionStatus:
        """Inspect status for a named session without assuming exit code implies active."""

    @abstractmethod
    async def list_active_sessions(self) -> list[SessionStatus]:
        """List all currently active/billing sessions on this provider."""

    @abstractmethod
    async def get_billing(self) -> BillingInfo:
        """Return account compute balance, current burn rate, and active assignments."""

    @abstractmethod
    async def allocate(
        self,
        session_name: str,
        accelerator: str,
        high_mem: bool = False,
    ) -> tuple[int, str]:
        """Allocate or verify a compute node for the target session and accelerator."""

    @abstractmethod
    async def stop(self, session_name: str) -> tuple[int, str]:
        """Release the runtime or Sibox-managed workload cleanly."""

    @abstractmethod
    async def upload_file(
        self,
        session_name: str,
        local_path: str,
        remote_path: str,
    ) -> tuple[int, str]:
        """Upload a local script or asset to the target runtime."""

    @abstractmethod
    def ssh_base_args(self, session_name: str) -> list[str]:
        """Return base OpenSSH argv (including ProxyCommand if needed) up to target host."""

    def remote_root(self, session_name: str) -> str:
        """Return base working directory on the remote runtime."""
        return "/content"

    def ssh_target(self, session_name: str) -> str:
        """Return SSH user@host or alias passed at the end of ssh/rsync control commands."""
        return "root@colab-runtime"
