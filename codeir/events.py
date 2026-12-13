"""Durable JSONL event streams used by task progress and SSE."""

from __future__ import annotations

import threading
from pathlib import Path

from codeir.config import settings
from codeir.util import append_jsonl, read_json, utc_stamp


class EventBus:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (settings.data_dir / "events")
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._counters: dict[str, int] = {}

    def _path(self, channel: str) -> Path:
        safe = channel.replace("/", "_").replace("\\", "_")
        return self.root / f"{safe}.jsonl"

    def _next(self, channel: str) -> int:
        with self._lock:
            if channel not in self._counters:
                events = self.read(channel, after=0)
                self._counters[channel] = int(events[-1]["seq"]) if events else 0
            self._counters[channel] += 1
            return self._counters[channel]

    def emit(self, channel: str, kind: str, payload: dict | None = None) -> dict:
        event = {
            "seq": self._next(channel), "channel": channel, "type": kind,
            "timestamp": utc_stamp(), "payload": payload or {},
        }
        append_jsonl(self._path(channel), event)
        return event

    def read(self, channel: str, after: int = 0) -> list[dict]:
        path = self._path(channel)
        if not path.exists():
            return []
        output = []
        try:
            with path.open("r", encoding="utf-8") as handle:
                for line in handle:
                    try:
                        import json
                        event = json.loads(line)
                    except Exception:
                        continue
                    if int(event.get("seq") or 0) > after:
                        output.append(event)
        except OSError:
            return []
        return output


events = EventBus()
