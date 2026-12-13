"""Persistent repair task and search history storage."""

from __future__ import annotations

import threading
import uuid
from pathlib import Path

from codeir.config import settings
from codeir.util import append_jsonl, atomic_write_json, read_json, utc_stamp


TERMINAL = {"completed", "failed", "cancelled", "rejected"}


class TaskError(RuntimeError):
    pass


class TaskStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or settings.jobs_dir
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def create(self, project_id: str, request: dict, revision: dict) -> dict:
        task_id = uuid.uuid4().hex
        task = {
            "schema": 1, "task_id": task_id, "project_id": project_id,
            "kind": "repair", "status": "queued", "phase": "queued", "progress": 0,
            "created_at": utc_stamp(), "updated_at": utc_stamp(), "revision": revision,
            "request": request, "attempts": [], "error": None, "cancel_requested": False,
        }
        folder = self.task_dir(task_id)
        folder.mkdir(parents=True, exist_ok=True)
        atomic_write_json(folder / "task.json", task)
        return task

    def task_dir(self, task_id: str) -> Path:
        if not task_id or any(ch not in "0123456789abcdef" for ch in task_id):
            raise TaskError("invalid task id")
        return self.root / task_id

    def get(self, task_id: str) -> dict:
        task = read_json(self.task_dir(task_id) / "task.json")
        if not task:
            raise TaskError(f"unknown task: {task_id}")
        return task

    def update(self, task_id: str, **changes) -> dict:
        with self._lock:
            task = self.get(task_id)
            task.update(changes)
            task["updated_at"] = utc_stamp()
            atomic_write_json(self.task_dir(task_id) / "task.json", task)
            return task

    def save(self, task: dict) -> dict:
        task = dict(task)
        task["updated_at"] = utc_stamp()
        with self._lock:
            atomic_write_json(self.task_dir(task["task_id"]) / "task.json", task)
        return task

    def list(self, project_id: str | None = None, limit: int = 40) -> list[dict]:
        tasks = []
        for folder in self.root.iterdir() if self.root.exists() else []:
            if not folder.is_dir():
                continue
            task = read_json(folder / "task.json")
            if not task:
                continue
            if project_id and task.get("project_id") != project_id:
                continue
            tasks.append(task)
        tasks.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return tasks[: max(1, limit)]


class SearchHistoryStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (settings.data_dir / "search_history")
        self.root.mkdir(parents=True, exist_ok=True)

    def add(self, project_id: str, result: dict) -> dict:
        record = {
            "search_id": uuid.uuid4().hex, "type": "search", "project_id": project_id,
            "created_at": utc_stamp(), "query": result.get("query"),
            "method": result.get("method"), "revision": result.get("scope", {}).get("revision"),
            "commit": result.get("scope", {}).get("commit"),
            "source_kind": result.get("scope", {}).get("source_kind"),
            "file_count": len(result.get("files") or []),
            "function_count": len(result.get("functions") or []),
            "timing": result.get("timing"),
        }
        append_jsonl(self.root / f"{project_id}.jsonl", record)
        return record

    def list(self, project_id: str, limit: int = 40) -> list[dict]:
        import json
        path = self.root / f"{project_id}.jsonl"
        if not path.exists():
            return []
        rows = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    continue
        return list(reversed(rows[-max(1, limit):]))


task_store = TaskStore()
search_history = SearchHistoryStore()
