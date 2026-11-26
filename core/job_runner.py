"""Headless batch job queue & 'grab -> run -> sync -> auto-stop' executor."""

from __future__ import annotations

import asyncio
from datetime import datetime
import json
from pathlib import Path
import time
from typing import Any, Awaitable, Callable, Literal, Optional
import uuid

from pydantic import BaseModel, Field

from .store import SiboxStore


class BatchJob(BaseModel):
    id: str
    profile_id: str
    profile_name: str
    provider_id: str = "colab"
    accelerator: str
    params: dict[str, Any] = Field(default_factory=dict)
    input_local_path: str = ""
    smoke: bool = False
    auto_stop: bool = True
    sync_interval_minutes: int = 10
    status: Literal["queued", "grabbing", "running", "syncing", "done", "failed", "cancelled"] = "queued"
    progress: int = 0
    stage_note: str = "排队等待执行"
    sync_note: str = "尚未同步"
    cu_cost: float = 0.0
    cost_amount: float = 0.0
    cost_currency: str = "CU"
    tmux_session: str = ""
    instance_uuid: str = ""
    created_at: str
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: Optional[str] = None


class JobRunner:
    """SQLite-backed (with optional JSON path mode) headless job queue with sequential execution."""

    def __init__(
        self,
        path: Optional[Path] = None,
        store: Optional[SiboxStore] = None,
    ) -> None:
        self.store = store
        self.path = path
        if self.store is None and self.path is None:
            self.store = SiboxStore()
        self.jobs: list[BatchJob] = self._load()
        self.active_job_id: Optional[str] = None
        self.cancel_event = asyncio.Event()
        self._notify_event = asyncio.Event()
        self._runner_task: Optional[asyncio.Task[Any]] = None

    def _load(self) -> list[BatchJob]:
        raw_items: list[dict[str, Any]] = []
        if self.store is not None:
            raw_items = self.store.list_jobs()
        elif self.path is not None and self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    raw_items = loaded
            except Exception:
                return []

        jobs: list[BatchJob] = []
        dirty = False
        for item in raw_items:
            try:
                j = BatchJob(**item)
            except Exception:
                continue
            if j.status in {"grabbing", "running", "syncing"}:
                j.status = "failed"
                j.stage_note = "本地控制台重启中断"
                dirty = True
                if self.store is not None:
                    self.store.upsert_job(j.model_dump())
            jobs.append(j)
        if dirty and self.store is None and self.path is not None:
            self.jobs = jobs
            self.save()
        return jobs

    def save(self, job: Optional[BatchJob] = None) -> None:
        if self.store is not None:
            if job is not None:
                self.store.upsert_job(job.model_dump())
            else:
                for j in self.jobs:
                    self.store.upsert_job(j.model_dump())
            return

        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = [j.model_dump() for j in self.jobs]
            self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def enqueue(
        self,
        *,
        profile_id: str,
        profile_name: str,
        provider_id: str = "colab",
        accelerator: str,
        params: dict[str, Any],
        input_local_path: str = "",
        smoke: bool = False,
        auto_stop: bool = True,
        sync_interval_minutes: int = 10,
    ) -> BatchJob:
        short = uuid.uuid4().hex[:4].upper()
        currency = "CNY" if provider_id == "autodl" else ("SSH" if provider_id == "ssh_host" else "CU")
        job = BatchJob(
            id=f"JOB-{short}",
            profile_id=profile_id,
            profile_name=profile_name,
            provider_id=provider_id,
            accelerator=accelerator,
            params=params,
            input_local_path=input_local_path,
            smoke=smoke,
            auto_stop=auto_stop,
            sync_interval_minutes=sync_interval_minutes,
            cost_currency=currency,
            created_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        )
        self.jobs.insert(0, job)
        self.save(job)
        self._notify_event.set()
        return job

    def list_jobs(self) -> list[BatchJob]:
        return list(self.jobs)

    def get(self, job_id: str) -> Optional[BatchJob]:
        return next((j for j in self.jobs if j.id == job_id), None)

    def cancel(self, job_id: str) -> bool:
        job = self.get(job_id)
        if not job:
            return False
        if job.status == "queued":
            job.status = "cancelled"
            job.stage_note = "已从队列取消"
            job.finished_at = time.time()
            self.save(job)
            return True
        if self.active_job_id == job_id and job.status in {"grabbing", "running", "syncing"}:
            self.cancel_event.set()
            job.stage_note = "正在中止..."
            self.save(job)
            return True
        return False

    def delete(self, job_id: str) -> bool:
        job = self.get(job_id)
        if not job or self.active_job_id == job_id:
            return False
        self.jobs = [j for j in self.jobs if j.id != job_id]
        if self.store is not None:
            self.store.delete_job(job_id)
        else:
            self.save()
        return True

    def stats(self) -> dict[str, Any]:
        running = sum(1 for j in self.jobs if j.status in {"grabbing", "running", "syncing"})
        queued = sum(1 for j in self.jobs if j.status == "queued")
        done = sum(1 for j in self.jobs if j.status == "done")
        auto_done = sum(1 for j in self.jobs if j.status == "done" and j.auto_stop)
        return {
            "running": running,
            "queued": queued,
            "done": done,
            "estimated_saved_cu": round(auto_done * 2.5, 1),
        }

    def start_loop(self, executor: Callable[[BatchJob, asyncio.Event], Awaitable[None]]) -> None:
        if self._runner_task and not self._runner_task.done():
            return

        async def _loop() -> None:
            while True:
                next_job = next((j for j in reversed(self.jobs) if j.status == "queued"), None)
                if next_job is None:
                    self._notify_event.clear()
                    try:
                        await asyncio.wait_for(self._notify_event.wait(), timeout=5.0)
                    except asyncio.TimeoutError:
                        pass
                    continue

                self.active_job_id = next_job.id
                self.cancel_event.clear()
                try:
                    await executor(next_job, self.cancel_event)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    next_job.status = "failed"
                    next_job.error = str(exc)
                    next_job.stage_note = f"执行失败：{exc}"
                    next_job.finished_at = time.time()
                    self.save(next_job)
                finally:
                    self.active_job_id = None

        self._runner_task = asyncio.create_task(_loop())

    async def stop_loop(self) -> None:
        if self._runner_task and not self._runner_task.done():
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass
