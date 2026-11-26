"""Auto-idle protection & budget alert monitor to avoid accidental CU waste."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from .config import SiboxSettings, send_macos_notification


class IdleGuard:
    """Tracks continuous low-GPU-utilization idle seconds and warns before auto-stop."""

    def __init__(self, log_cb: Optional[Callable[[str, str], None]] = None) -> None:
        self.log_cb = log_cb
        self.idle_since: Optional[float] = None
        self.warning_started_at: Optional[float] = None
        self.warning_sent_for_session: Optional[str] = None
        self.budget_alert_sent_for_session: Optional[str] = None
        self.snoozed_until: float = 0.0

    def _log(self, msg: str) -> None:
        if self.log_cb:
            self.log_cb("guard", msg)

    def reset(self) -> None:
        self.idle_since = None
        self.warning_started_at = None
        self.warning_sent_for_session = None
        self.budget_alert_sent_for_session = None
        self.snoozed_until = 0.0

    def snooze(self, minutes: int = 20) -> dict[str, Any]:
        self.snoozed_until = time.time() + max(5, minutes) * 60
        self.idle_since = None
        self.warning_started_at = None
        self._log(f"空闲停机护栏已延后 {minutes} 分钟。")
        return {"ok": True, "snoozed_minutes": minutes}

    def evaluate(
        self,
        *,
        vm_active: bool,
        session_id: Optional[str],
        gpu_util_pct: Optional[int],
        job_busy: bool,
        estimated_cost: float,
        settings: SiboxSettings,
        billing_unit: str = "CU",
    ) -> dict[str, Any]:
        """Evaluate whether idle auto-stop countdown should trigger."""
        now = time.time()
        if not vm_active:
            self.reset()
            return {
                "enabled": settings.idle_guard_enabled,
                "idle_seconds": 0,
                "threshold_seconds": settings.idle_minutes * 60,
                "warning_active": False,
                "auto_stop_in_sec": None,
                "should_auto_stop": False,
                "budget_exceeded": False,
            }

        sid = session_id or "active"
        threshold = settings.budget_alert_cny if billing_unit == "CNY" else settings.budget_alert_cu
        budget_exceeded = threshold > 0 and estimated_cost >= threshold
        unit_label = "CNY" if billing_unit == "CNY" else "CU"
        if budget_exceeded and self.budget_alert_sent_for_session != sid:
            self.budget_alert_sent_for_session = sid
            send_macos_notification(
                "Sibox 预算提醒",
                f"当前会话估算消费已达 {estimated_cost:.2f} {unit_label}（阈值 {threshold:.0f} {unit_label}）。",
                "Basso",
            )
            self._log(
                f"警告：当前会话消耗 {estimated_cost:.2f} {unit_label} 已超过预设预算 {threshold:.0f} {unit_label}。"
            )

        if not settings.idle_guard_enabled or now < self.snoozed_until or job_busy:
            self.idle_since = None
            self.warning_started_at = None
            return {
                "enabled": settings.idle_guard_enabled,
                "idle_seconds": 0,
                "threshold_seconds": settings.idle_minutes * 60,
                "warning_active": False,
                "auto_stop_in_sec": None,
                "should_auto_stop": False,
                "budget_exceeded": budget_exceeded,
            }

        # Only count idle when GPU telemetry is confirmed low (or fallback only if util reported)
        if gpu_util_pct is not None and gpu_util_pct < settings.idle_gpu_threshold:
            if self.idle_since is None:
                self.idle_since = now
        elif gpu_util_pct is not None:
            self.idle_since = None
            self.warning_started_at = None

        idle_seconds = int(now - self.idle_since) if self.idle_since is not None else 0
        threshold_seconds = settings.idle_minutes * 60
        warning_active = False
        auto_stop_in_sec: Optional[int] = None
        should_auto_stop = False

        if idle_seconds >= threshold_seconds:
            warning_active = True
            if self.warning_started_at is None:
                self.warning_started_at = now
                if self.warning_sent_for_session != sid:
                    self.warning_sent_for_session = sid
                    send_macos_notification(
                        "Sibox 空闲自动停机倒计时",
                        f"GPU 利用率连续 {settings.idle_minutes} 分钟低于 {settings.idle_gpu_threshold}%，将在 {settings.auto_stop_grace_sec}s 后同步产物并停机。",
                        "Basso",
                    )
                    self._log(
                        f"空闲护栏触发：GPU 利用率持续 {settings.idle_minutes} 分钟低于 {settings.idle_gpu_threshold}%，"
                        f"将在 {settings.auto_stop_grace_sec} 秒后自动落盘并停机。"
                    )
            elapsed_grace = int(now - self.warning_started_at)
            auto_stop_in_sec = max(0, settings.auto_stop_grace_sec - elapsed_grace)
            if auto_stop_in_sec == 0:
                should_auto_stop = True

        return {
            "enabled": settings.idle_guard_enabled,
            "idle_seconds": idle_seconds,
            "threshold_seconds": threshold_seconds,
            "warning_active": warning_active,
            "auto_stop_in_sec": auto_stop_in_sec,
            "should_auto_stop": should_auto_stop,
            "budget_exceeded": budget_exceeded,
        }


class IdleGuardPool:
    """Manages independent IdleGuard state machines keyed by session_id."""

    def __init__(self, log_cb: Optional[Callable[[str, str], None]] = None) -> None:
        self.log_cb = log_cb
        self._guards: dict[str, IdleGuard] = {}

    def get(self, session_id: str) -> IdleGuard:
        key = session_id or "default"
        guard = self._guards.get(key)
        if guard is None:
            guard = IdleGuard(log_cb=self.log_cb)
            self._guards[key] = guard
        return guard

    def remove(self, session_id: str) -> None:
        self._guards.pop(session_id, None)

    def snooze(self, session_id: str, minutes: int = 20) -> dict[str, Any]:
        return self.get(session_id).snooze(minutes=minutes)

    def reset_all(self) -> None:
        for guard in self._guards.values():
            guard.reset()

