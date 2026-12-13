"""Persistent project registry for user-selected Git workspaces."""

from __future__ import annotations

import threading
from pathlib import Path

from codeir.config import settings
from codeir.gitrepo import GitRepository
from codeir.util import atomic_write_json, digest_text, read_json


class ProjectError(RuntimeError):
    pass


class ProjectRegistry:
    def __init__(self, data_dir: Path | None = None) -> None:
        self.data_dir = data_dir or settings.projects_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.data_dir / "projects.json"
        self._lock = threading.RLock()

    def _records(self) -> dict[str, dict]:
        return read_json(self.path, {"projects": {}}) or {"projects": {}}

    def register(self, path: str) -> dict:
        repo = GitRepository(path)
        root = str(repo.root)
        project_id = digest_text(root)[:16]
        info = repo.info()
        record = {"project_id": project_id, "path": root, "name": info["name"], "registered_at": info.get("committed_at")}
        with self._lock:
            payload = self._records()
            payload.setdefault("projects", {})[project_id] = record
            atomic_write_json(self.path, payload)
        return {**record, "repository": repo, **info}

    def repository(self, project_id: str) -> GitRepository:
        record = self._records().get("projects", {}).get(project_id)
        if not record:
            raise ProjectError(f"unknown project: {project_id}")
        root = Path(record["path"])
        if not root.exists():
            raise ProjectError(f"registered project no longer exists: {root}")
        return GitRepository(root)

    def project(self, project_id: str) -> dict:
        record = self._records().get("projects", {}).get(project_id)
        if not record:
            raise ProjectError(f"unknown project: {project_id}")
        root = Path(record["path"])
        if not root.exists():
            raise ProjectError(f"registered project no longer exists: {root}")
        repo = GitRepository(root)
        return {**record, "repository": repo, **repo.info()}

    def list(self) -> list[dict]:
        output = []
        for project_id in sorted(self._records().get("projects", {})):
            try:
                record = self.project(project_id)
                record.pop("repository", None)
                output.append(record)
            except (ProjectError, RuntimeError):
                continue
        return output


registry = ProjectRegistry()
