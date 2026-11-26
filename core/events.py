"""In-memory bounded log buffer, secret redaction, and async SSE event fan-out."""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import datetime
import logging
from typing import Any, Callable, Optional

from .security import redact_text


def _now_ts() -> str:
    return datetime.now().strftime("%H:%M:%S")


class EventBus:
    """Thread/task-safe bounded log ring buffer and SSE subscriber fan-out."""

    def __init__(
        self,
        *,
        maxlen: int = 1500,
        file_logger: Optional[logging.Logger] = None,
        secrets_provider: Optional[Callable[[], list[str]]] = None,
    ) -> None:
        self.logs: deque[dict[str, Any]] = deque(maxlen=maxlen)
        self.log_seq: int = 0
        self.subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._file_logger = file_logger
        self._secrets_provider = secrets_provider or (lambda: [])

    def subscribe(self, maxsize: int = 300) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=maxsize)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self.subscribers.discard(q)

    def broadcast(self, event: dict[str, Any]) -> None:
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in list(self.subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self.subscribers.discard(q)

    def append_log(self, source: str, line: str) -> Optional[dict[str, Any]]:
        raw_text = line.rstrip("\r\n")
        if not raw_text:
            return None
        extra = self._secrets_provider() if self._secrets_provider else []
        text = redact_text(raw_text, extra_secrets=extra)
        self.log_seq += 1
        src = source.upper()
        item = {
            "type": "log",
            "seq": self.log_seq,
            "ts": _now_ts(),
            "source": src,
            "line": text,
        }
        self.logs.append(item)
        if self._file_logger is not None:
            self._file_logger.info("[%s] %s", src, text)
        self.broadcast(item)
        return item

    def clear_logs(self) -> None:
        self.logs.clear()
        self.append_log("sibox", "日志视图已清空。")
