"""Patch inspection, conflict-checked application and safe rollback."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from codeir.config import settings
from codeir.projects import ProjectRegistry, registry
from codeir.tasks import TaskStore, task_store
from codeir.util import atomic_write_json, digest_bytes, now_iso, read_json, run_command, safe_relative_path
from codeir.workspace import baseline_file, workspace_file


class PatchError(RuntimeError):
    def __init__(self, message: str, *, status: int = 409, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.details = details or {}


class PatchService:
    def __init__(self, tasks: TaskStore | None = None, projects: ProjectRegistry | None = None) -> None:
        self.tasks = tasks or task_store
        self.projects = projects or registry

    def info(self, task_id: str) -> dict:
        task = self.tasks.get(task_id)
        patch_path = self.tasks.task_dir(task_id) / "patch.diff"
        patch = patch_path.read_text(encoding="utf-8", errors="replace") if patch_path.exists() else ""
        files = (task.get("final_patch") or {}).get("files") or []
        return {
            "task_id": task_id, "present": bool(patch.strip()), "diff": patch,
            "files": files, "bytes": len(patch.encode("utf-8")), "lines": patch.count("\n"),
            "revision": task.get("revision"), "apply": task.get("apply"),
            "patch_decision": task.get("patch_decision"), "outcome": task.get("outcome"),
        }

    def file_content(self, task_id: str, path: str, side: str) -> dict:
        task = self.tasks.get(task_id)
        relative = safe_relative_path(path)
        recorded = (task.get("workspace") or {}).get("workspace")
        workspace = Path(recorded) if recorded else self.tasks.task_dir(task_id) / "workspace"
        if side == "base":
            content = baseline_file(workspace, relative)
            label = "Before repair"
        elif side == "patched":
            content = workspace_file(workspace, relative)
            label = "After CodeIR repair"
        else:
            raise PatchError("side must be base or patched", status=400)
        return {
            "task_id": task_id, "path": relative, "side": side, "label": label,
            "exists": content is not None, "content": content or "",
            "revision": task.get("revision"),
        }

    def apply(self, task_id: str, *, expected_head: str | None = None, allow_same_files_dirty: bool = False) -> dict:
        task = self.tasks.get(task_id)
        if task.get("status") != "completed":
            raise PatchError("only completed repair tasks can be applied", status=409)
        if (task.get("patch_decision") or {}).get("decision") == "rejected":
            raise PatchError("this patch was rejected", status=409)
        existing = task.get("apply") or {}
        if existing.get("status") == "applied":
            raise PatchError("patch is already applied", status=409, details={"apply": existing})
        patch_path = self.tasks.task_dir(task_id) / "patch.diff"
        patch = patch_path.read_text(encoding="utf-8", errors="replace") if patch_path.exists() else ""
        if not patch.strip():
            raise PatchError("this task has no patch to apply", status=409)
        project = self.projects.project(task["project_id"])
        root = Path(project["path"])
        git = lambda *args, timeout=120: run_command(["git", "-C", str(root), *args], timeout=timeout)
        head_result = git("rev-parse", "HEAD", timeout=30)
        current_head = head_result["stdout"].strip()
        requested_head = expected_head or task.get("revision", {}).get("commit")
        resolved_requested = _resolve_head(git, requested_head)
        if not current_head or current_head != resolved_requested:
            raise PatchError(
                "current Git HEAD differs from the patch baseline",
                details={"expected_head": resolved_requested or requested_head, "current_head": current_head},
            )
        if task.get("revision", {}).get("source_kind") == "worktree":
            current_fingerprint = project["repository"].status(
                include_hashes=True, include_untracked=True, timeout=45,
            )["fingerprint"]
            original_fingerprint = task.get("revision", {}).get("status_fingerprint")
            if original_fingerprint and current_fingerprint != original_fingerprint:
                raise PatchError(
                    "the user working tree changed after this repair task was created",
                    details={"original_status": original_fingerprint, "current_status": current_fingerprint},
                )
        files = [safe_relative_path(path) for path in (task.get("final_patch") or {}).get("files", [])]
        if not files:
            raise PatchError("patch has no affected files", status=409)
        status = git("status", "--porcelain=v1", "--", *files, timeout=60)["stdout"]
        dirty_files = [line[3:].strip() for line in status.splitlines() if len(line) >= 4 and line[:2].strip()]
        if dirty_files and not allow_same_files_dirty:
            raise PatchError(
                "affected files contain uncommitted changes; applying would overwrite user work",
                details={"dirty_files": dirty_files},
            )
        check = run_command(["git", "-C", str(root), "apply", "--check", "--binary", "--whitespace=nowarn", str(patch_path)], timeout=120)
        if check["exit_code"] != 0:
            raise PatchError("patch does not apply cleanly", details={"git": check["stderr"] or check["stdout"]})
        apply_id = uuid.uuid4().hex
        apply_dir = self.tasks.task_dir(task_id) / "applies" / apply_id
        backup_dir = apply_dir / "backup"
        records = []
        for relative in files:
            full = (root / relative).resolve()
            try:
                full.relative_to(root.resolve())
            except ValueError as exc:
                raise PatchError(f"patch path escapes project: {relative}", status=400) from exc
            existed = full.exists() and full.is_file()
            data = full.read_bytes() if existed else b""
            if existed:
                target = backup_dir / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            records.append({"path": relative, "existed": existed, "before_sha256": digest_bytes(data) if existed else None})
        applied = run_command(["git", "-C", str(root), "apply", "--binary", "--whitespace=nowarn", str(patch_path)], timeout=120)
        if applied["exit_code"] != 0:
            self._restore(root, records, backup_dir)
            raise PatchError("patch application failed", details={"git": applied["stderr"] or applied["stdout"]})
        for record in records:
            full = root / record["path"]
            record["after_sha256"] = digest_bytes(full.read_bytes()) if full.exists() and full.is_file() else None
            record["after_exists"] = full.exists()
        apply_record = {
            "apply_id": apply_id, "status": "applied", "applied_at": now_iso(),
            "head": current_head, "files": records, "backup_dir": str(backup_dir),
            "allow_same_files_dirty": allow_same_files_dirty,
        }
        atomic_write_json(apply_dir / "apply.json", apply_record)
        self.tasks.update(task_id, apply=apply_record)
        return apply_record

    def rollback(self, task_id: str, *, expected_head: str | None = None) -> dict:
        task = self.tasks.get(task_id)
        record = task.get("apply") or {}
        if record.get("status") != "applied":
            raise PatchError("patch has not been applied", status=409)
        project = self.projects.project(task["project_id"])
        root = Path(project["path"])
        head = run_command(["git", "-C", str(root), "rev-parse", "HEAD"], timeout=30)["stdout"].strip()
        requested = expected_head or record.get("head")
        resolved_requested = _resolve_head(
            lambda *args, timeout=120: run_command(["git", "-C", str(root), *args], timeout=timeout),
            requested,
        )
        if head != resolved_requested:
            raise PatchError("current Git HEAD changed since patch application", details={"expected_head": resolved_requested or requested, "current_head": head})
        for item in record.get("files") or []:
            if not item.get("after_exists"):
                if (root / item["path"]).exists():
                    raise PatchError(f"file changed since application: {item['path']}")
                continue
            full = root / item["path"]
            if not full.exists() or digest_bytes(full.read_bytes()) != item.get("after_sha256"):
                raise PatchError(f"file changed since application; refusing rollback: {item['path']}")
        self._restore(root, record.get("files") or [], Path(record["backup_dir"]))
        record = {**record, "status": "rolled_back", "rolled_back_at": now_iso()}
        atomic_write_json(Path(record["backup_dir"]).parent / "apply.json", record)
        self.tasks.update(task_id, apply=record)
        return record

    def reject(self, task_id: str, reason: str = "Rejected by user") -> dict:
        task = self.tasks.get(task_id)
        if (task.get("apply") or {}).get("status") == "applied":
            raise PatchError("applied patches must be rolled back before rejection", status=409)
        decision = {"decision": "rejected", "reason": reason, "at": now_iso()}
        self.tasks.update(task_id, patch_decision=decision)
        return decision

    @staticmethod
    def _restore(root: Path, records: list[dict], backup_dir: Path) -> None:
        for record in reversed(records):
            full = (root / record["path"]).resolve()
            try:
                full.relative_to(root.resolve())
            except ValueError:
                continue
            if record.get("existed"):
                source = backup_dir / record["path"]
                if source.exists():
                    full.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, full)
            elif full.exists():
                full.unlink()


def _resolve_head(git, value: str | None) -> str | None:
    if not value:
        return None
    result = git("rev-parse", "--verify", f"{value}^{{commit}}", timeout=30)
    return result["stdout"].strip() if result.get("exit_code") == 0 else None


patch_service = PatchService()
