"""Dual-currency (CU + CNY) consumption ledger and 7-day trend aggregation."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, model_validator

from .config import DATA_DIR
from .store import SiboxStore


class LedgerEntry(BaseModel):
    ts: str
    date: str
    provider_id: str = "colab"
    session_name: str
    profile_id: str
    profile_name: str
    accelerator: str
    duration_sec: int
    cu_spent: float = 0.0
    amount: Optional[float] = None
    currency: str = "CU"
    mode: str = "interactive"

    @model_validator(mode="after")
    def _normalize_amounts(self) -> "LedgerEntry":
        if self.amount is None:
            self.amount = round(float(self.cu_spent), 4)
        else:
            self.amount = round(float(self.amount), 4)
        if self.currency == "CU" and self.cu_spent == 0.0 and self.amount:
            self.cu_spent = self.amount
        return self


class CostLedger:
    """SQLite-backed (with optional JSONL mode) cost ledger tracking CU & CNY spend."""

    def __init__(
        self,
        path: Optional[Path] = None,
        store: Optional[SiboxStore] = None,
    ) -> None:
        self.store = store
        self.path = path
        if self.store is None and self.path is None:
            self.store = SiboxStore()
        elif self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        else:
            # Keep default path reference for compatibility when store is provided
            self.path = DATA_DIR / "ledger.jsonl"

    def record(self, entry: LedgerEntry) -> None:
        if self.store is not None:
            self.store.insert_ledger(entry.model_dump())
            return
        assert self.path is not None
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(entry.model_dump_json() + "\n")

    def list_entries(self, limit: int = 50) -> list[LedgerEntry]:
        if self.store is not None:
            rows = self.store.list_ledger(limit=limit)
            return [LedgerEntry(**r) for r in rows]

        assert self.path is not None
        if not self.path.is_file():
            return []
        entries: list[LedgerEntry] = []
        for line in self.path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                entries.append(LedgerEntry(**json.loads(s)))
            except Exception:
                continue
        entries.reverse()
        return entries[:limit]

    def summary(self) -> dict[str, Any]:
        entries = self.list_entries(limit=500)
        today = datetime.now().date()
        cu_by_date: dict[str, float] = {}
        cny_by_date: dict[str, float] = {}
        for e in entries:
            amt = float(e.amount if e.amount is not None else e.cu_spent)
            if e.currency == "CNY":
                cny_by_date[e.date] = round(cny_by_date.get(e.date, 0.0) + amt, 2)
            else:
                cu_by_date[e.date] = round(cu_by_date.get(e.date, 0.0) + float(e.cu_spent or amt), 2)

        weekdays = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
        weekly: list[dict[str, Any]] = []
        for offset in range(6, -1, -1):
            d = today - timedelta(days=offset)
            iso = d.isoformat()
            label = "今日" if offset == 0 else weekdays[d.weekday()]
            weekly.append(
                {
                    "date": iso,
                    "day_label": label,
                    "cu": round(cu_by_date.get(iso, 0.0), 2),
                    "cny": round(cny_by_date.get(iso, 0.0), 2),
                    "is_today": offset == 0,
                }
            )

        total_7d = round(sum(x["cu"] for x in weekly), 2)
        total_7d_cny = round(sum(x["cny"] for x in weekly), 2)
        return {
            "weekly": weekly,
            "total_7d": total_7d,
            "total_7d_cny": total_7d_cny,
            "recent": [e.model_dump() for e in entries[:20]],
        }
