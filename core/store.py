"""SQLite (WAL mode) persistent state machine for Sibox sessions, ledger, and batch jobs."""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any, Optional

from .config import DATA_DIR


class SiboxStore:
    """Thread-safe SQLite store backing sessions, dual-currency ledger, and batch jobs."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path or (DATA_DIR / "sibox.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS kv_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS ledger_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    date TEXT NOT NULL,
                    provider_id TEXT NOT NULL DEFAULT 'colab',
                    session_name TEXT NOT NULL,
                    profile_id TEXT NOT NULL,
                    profile_name TEXT NOT NULL,
                    accelerator TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL,
                    amount REAL NOT NULL,
                    currency TEXT NOT NULL DEFAULT 'CU',
                    cu_spent REAL NOT NULL DEFAULT 0.0,
                    mode TEXT NOT NULL DEFAULT 'interactive'
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS batch_jobs (
                    id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS artifact_meta (
                    rel_path TEXT PRIMARY KEY,
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    notes TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL DEFAULT '',
                    seed TEXT NOT NULL DEFAULT '',
                    provider_id TEXT NOT NULL DEFAULT '',
                    accelerator TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL
                )
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def get_meta(self, key: str) -> Optional[Any]:
        with self._lock:
            row = self._conn.execute("SELECT value FROM kv_meta WHERE key = ?", (key,)).fetchone()
            if not row:
                return None
            try:
                return json.loads(row["value"])
            except Exception:
                return None

    def set_meta(self, key: str, value: Any) -> None:
        encoded = json.dumps(value, ensure_ascii=False)
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO kv_meta(key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, encoded, now),
            )
            self._conn.commit()

    def delete_meta(self, key: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM kv_meta WHERE key = ?", (key,))
            self._conn.commit()

    def get_active_session(self) -> Optional[dict[str, Any]]:
        val = self.get_meta("active_session")
        return val if isinstance(val, dict) else None

    def set_active_session(self, data: dict[str, Any]) -> None:
        self.set_meta("active_session", data)

    def clear_active_session(self) -> None:
        self.delete_meta("active_session")

    def insert_ledger(self, entry: dict[str, Any]) -> None:
        amount = float(entry.get("amount") if entry.get("amount") is not None else entry.get("cu_spent", 0.0))
        currency = str(entry.get("currency") or "CU")
        cu_spent = float(entry.get("cu_spent") or (amount if currency == "CU" else 0.0))
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO ledger_entries(
                    ts, date, provider_id, session_name, profile_id, profile_name,
                    accelerator, duration_sec, amount, currency, cu_spent, mode
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(entry.get("ts") or ""),
                    str(entry.get("date") or ""),
                    str(entry.get("provider_id") or "colab"),
                    str(entry.get("session_name") or ""),
                    str(entry.get("profile_id") or ""),
                    str(entry.get("profile_name") or ""),
                    str(entry.get("accelerator") or ""),
                    int(entry.get("duration_sec") or 0),
                    amount,
                    currency,
                    cu_spent,
                    str(entry.get("mode") or "interactive"),
                ),
            )
            self._conn.commit()

    def list_ledger(self, limit: int = 500) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT ts, date, provider_id, session_name, profile_id, profile_name,
                       accelerator, duration_sec, amount, currency, cu_spent, mode
                FROM ledger_entries
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_job(self, job: dict[str, Any]) -> None:
        job_id = str(job["id"])
        encoded = json.dumps(job, ensure_ascii=False)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO batch_jobs(id, payload_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    payload_json = excluded.payload_json,
                    status = excluded.status,
                    updated_at = excluded.updated_at
                """,
                (
                    job_id,
                    encoded,
                    str(job.get("status") or "queued"),
                    str(job.get("created_at") or ""),
                    time.time(),
                ),
            )
            self._conn.commit()

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM batch_jobs WHERE id = ?", (job_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT payload_json FROM batch_jobs ORDER BY created_at DESC, updated_at DESC"
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                try:
                    out.append(json.loads(r["payload_json"]))
                except Exception:
                    continue
            return out

    def list_artifact_meta(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT rel_path, tags_json, notes, prompt, seed, provider_id, accelerator, updated_at
                FROM artifact_meta
                """
            ).fetchall()
            result: dict[str, dict[str, Any]] = {}
            for r in rows:
                try:
                    tags = json.loads(r["tags_json"])
                    if not isinstance(tags, list):
                        tags = []
                except Exception:
                    tags = []
                result[str(r["rel_path"])] = {
                    "rel_path": str(r["rel_path"]),
                    "tags": [str(t).strip() for t in tags if str(t).strip()],
                    "notes": str(r["notes"] or ""),
                    "prompt": str(r["prompt"] or ""),
                    "seed": str(r["seed"] or ""),
                    "provider_id": str(r["provider_id"] or ""),
                    "accelerator": str(r["accelerator"] or ""),
                    "updated_at": float(r["updated_at"] or 0.0),
                }
            return result

    def upsert_artifact_meta(
        self,
        rel_path: str,
        *,
        tags: Optional[list[str]] = None,
        notes: str = "",
        prompt: str = "",
        seed: str = "",
        provider_id: str = "",
        accelerator: str = "",
    ) -> dict[str, Any]:
        clean_tags = list(dict.fromkeys(str(t).strip() for t in (tags or []) if str(t).strip()))
        now = time.time()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO artifact_meta(
                    rel_path, tags_json, notes, prompt, seed, provider_id, accelerator, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(rel_path) DO UPDATE SET
                    tags_json = excluded.tags_json,
                    notes = excluded.notes,
                    prompt = excluded.prompt,
                    seed = excluded.seed,
                    provider_id = excluded.provider_id,
                    accelerator = excluded.accelerator,
                    updated_at = excluded.updated_at
                """,
                (
                    rel_path,
                    json.dumps(clean_tags, ensure_ascii=False),
                    notes.strip(),
                    prompt.strip(),
                    seed.strip(),
                    provider_id.strip(),
                    accelerator.strip(),
                    now,
                ),
            )
            self._conn.commit()
        return {
            "rel_path": rel_path,
            "tags": clean_tags,
            "notes": notes.strip(),
            "prompt": prompt.strip(),
            "seed": seed.strip(),
            "provider_id": provider_id.strip(),
            "accelerator": accelerator.strip(),
            "updated_at": now,
        }

    def delete_artifact_meta(self, rel_path: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM artifact_meta WHERE rel_path = ?", (rel_path,))
            self._conn.commit()
            return cur.rowcount > 0

    def migrate_legacy_files(self, data_dir: Optional[Path] = None) -> dict[str, int]:
        """Import legacy ledger.jsonl and jobs.json idempotently when SQLite tables are empty."""
        base = data_dir or DATA_DIR
        imported = {"ledger": 0, "jobs": 0}
        with self._lock:
            ledger_cnt = self._conn.execute("SELECT COUNT(*) FROM ledger_entries").fetchone()[0]
            legacy_ledger = base / "ledger.jsonl"
            if ledger_cnt == 0 and legacy_ledger.is_file():
                for line in legacy_ledger.read_text(encoding="utf-8", errors="ignore").splitlines():
                    s = line.strip()
                    if not s:
                        continue
                    try:
                        item = json.loads(s)
                        item.setdefault("provider_id", "colab")
                        item.setdefault("currency", "CU")
                        item.setdefault("amount", float(item.get("cu_spent", 0.0)))
                        self.insert_ledger(item)
                        imported["ledger"] += 1
                    except Exception:
                        continue

            jobs_cnt = self._conn.execute("SELECT COUNT(*) FROM batch_jobs").fetchone()[0]
            legacy_jobs = base / "jobs.json"
            if jobs_cnt == 0 and legacy_jobs.is_file():
                try:
                    raw = json.loads(legacy_jobs.read_text(encoding="utf-8", errors="ignore"))
                    if isinstance(raw, list):
                        for item in raw:
                            if isinstance(item, dict) and item.get("id"):
                                self.upsert_job(item)
                                imported["jobs"] += 1
                except Exception:
                    pass
        return imported
