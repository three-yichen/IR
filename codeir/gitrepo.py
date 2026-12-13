"""Git repository discovery and exact revision reads."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from codeir.util import run_command, safe_relative_path

SOURCE_SUFFIXES = {
    ".py", ".pyi", ".toml", ".cfg", ".ini", ".json", ".yaml", ".yml",
    ".md", ".rst", ".txt", ".sh", ".ps1", ".sql",
}

EXCLUDED_ROOT_DIRS = {
    ".codeir", ".git", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    ".scratch", ".tox", ".venv", "build", "coverage", "dist", "htmlcov",
    "node_modules", "results", "venv",
}
EXCLUDED_PATH_PARTS = {"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
MAX_FINGERPRINT_BYTES = 2 * 1024 * 1024


class GitError(RuntimeError):
    pass


@dataclass(frozen=True)
class GitResult:
    returncode: int
    stdout: str
    stderr: str


class GitRepository:
    def __init__(self, root: Path | str) -> None:
        discovered = self.discover(root)
        self.root = discovered

    @staticmethod
    def discover(path: Path | str) -> Path:
        candidate = Path(path).expanduser()
        if candidate.is_file():
            candidate = candidate.parent
        if not candidate.exists():
            raise GitError(f"workspace path does not exist: {candidate}")
        result = _git(["rev-parse", "--show-toplevel"], cwd=candidate, check=False)
        if result.returncode != 0:
            raise GitError(f"not a Git repository: {candidate}")
        return Path(result.stdout.strip()).resolve()

    def run(self, args: list[str], *, check: bool = True, timeout: int = 120, binary: bool = False) -> GitResult:
        return _git(args, cwd=self.root, check=check, timeout=timeout, binary=binary)

    def info(self) -> dict:
        head_result = self.run(["rev-parse", "HEAD"], check=False)
        head = head_result.stdout.strip() if head_result.returncode == 0 else None
        branch_result = self.run(["symbolic-ref", "--short", "-q", "HEAD"], check=False)
        branch = branch_result.stdout.strip() if branch_result.returncode == 0 else "DETACHED"
        subject = ""
        committed_at = ""
        if head:
            log = self.run(["show", "-s", "--format=%s%n%cI", "HEAD"], check=False)
            lines = log.stdout.splitlines()
            subject = lines[0] if lines else ""
            committed_at = lines[1] if len(lines) > 1 else ""
        status = self.status(include_hashes=False, include_untracked=True, untracked_directories=True, timeout=8)
        remote = self.run(["config", "--get", "remote.origin.url"], check=False).stdout.strip()
        name = self.root.name
        if remote:
            name = remote.rsplit("/", 1)[-1].removesuffix(".git") or name
        branches = [line.strip().removeprefix("* ") for line in self.run(["branch", "--format=%(refname:short)"], check=False).stdout.splitlines() if line.strip()]
        return {
            "name": name,
            "path": str(self.root),
            "is_git": True,
            "branch": branch,
            "head": head,
            "head_short": head[:12] if head else None,
            "subject": subject,
            "committed_at": committed_at,
            "remote": remote,
            "dirty": bool(status["entries"]),
            "dirty_count": len(status["entries"]),
            "dirty_files": status["entries"][:200],
            "branches": branches,
            "status_fingerprint": status["fingerprint"],
            "status_scan_complete": status.get("complete", True),
        }

    def commits(self, limit: int = 80) -> list[dict]:
        fmt = "%H%x1f%h%x1f%an%x1f%cI%x1f%s"
        result = self.run(["log", "--all", f"--max-count={max(1, min(limit, 500))}", f"--format={fmt}"], check=False)
        rows = []
        for line in result.stdout.splitlines():
            parts = line.split("\x1f", 4)
            if len(parts) == 5:
                rows.append({
                    "commit": parts[0], "short": parts[1], "author": parts[2],
                    "committed_at": parts[3], "subject": parts[4],
                })
        return rows

    def resolve(self, revision: str, *, include_worktree_fingerprint: bool = True) -> dict:
        requested = (revision or "HEAD").strip()
        if requested == "WORKTREE":
            head_result = self.run(["rev-parse", "--verify", "HEAD^{commit}"], check=False)
            head = head_result.stdout.strip() if head_result.returncode == 0 else ""
            if not head:
                raise GitError("WORKTREE indexing requires at least one commit")
            status = self.status(include_hashes=True, include_untracked=True, timeout=20) if include_worktree_fingerprint else None
            return {
                "requested": requested, "source_kind": "worktree", "commit": head,
                "short": head[:12], "subject": "Current working tree",
                "working_tree": True,
                "status_fingerprint": status["fingerprint"] if status else None,
            }
        result = self.run(["rev-parse", "--verify", f"{requested}^{{commit}}"], check=False)
        if result.returncode != 0:
            raise GitError(f"unknown Git revision: {requested}")
        commit = result.stdout.strip()
        subject = self.run(["show", "-s", "--format=%s", commit], check=False).stdout.strip()
        return {
            "requested": requested, "source_kind": "commit", "commit": commit,
            "short": commit[:12], "subject": subject, "working_tree": False,
            "status_fingerprint": None,
        }

    def status(
        self, *, include_hashes: bool = False, include_untracked: bool = True,
        untracked_directories: bool = False, timeout: int = 30,
    ) -> dict:
        entries = []
        errors = []
        try:
            tracked = self.run(
                ["status", "--porcelain=v1", "--untracked-files=no"],
                check=False, timeout=timeout,
            ).stdout
        except GitError as exc:
            tracked = ""
            errors.append(str(exc))
        for raw in tracked.splitlines():
            if len(raw) < 4:
                continue
            path = raw[3:].replace("\\", "/")
            content_sha = None
            if include_hashes and _should_fingerprint_path(path):
                full = (self.root / path).resolve()
                try:
                    full.relative_to(self.root)
                    if full.is_file() and not full.is_symlink() and full.stat().st_size <= MAX_FINGERPRINT_BYTES:
                        from codeir.util import digest_file
                        content_sha = digest_file(full)
                except (OSError, ValueError):
                    content_sha = None
            entries.append({"status": raw[:2], "path": path, "sha256": content_sha})
        if include_untracked:
            args = ["ls-files", "--others", "--exclude-standard", "-z"]
            if untracked_directories:
                args.insert(-1, "--directory")
            try:
                result = self.run(args, check=False, timeout=timeout, binary=True)
                raw_untracked = result.stdout if isinstance(result.stdout, bytes) else result.stdout.encode()
                for raw in raw_untracked.decode("utf-8", errors="replace").split("\0"):
                    if not raw:
                        continue
                    if untracked_directories:
                        relevant = _is_relevant_path(raw.rstrip("/"))
                    else:
                        relevant = _is_source_path(raw)
                    if not relevant:
                        continue
                    path = raw.replace("\\", "/")
                    content_sha = None
                    if include_hashes and not path.endswith("/") and _should_fingerprint_path(path):
                        full = (self.root / path).resolve()
                        try:
                            full.relative_to(self.root)
                            if full.is_file() and not full.is_symlink() and full.stat().st_size <= MAX_FINGERPRINT_BYTES:
                                from codeir.util import digest_file
                                content_sha = digest_file(full)
                        except (OSError, ValueError):
                            content_sha = None
                    entries.append({"status": "??", "path": path, "sha256": content_sha})
            except GitError as exc:
                errors.append(str(exc))
        entries.sort(key=lambda item: (item["path"], item["status"]))
        payload = "\n".join(f"{item['status']} {item['path']} {item.get('sha256') or '-'}" for item in entries)
        from codeir.util import digest_text
        return {
            "entries": entries, "fingerprint": digest_text(payload),
            "complete": not errors, "errors": errors,
        }

    def list_snapshot_files(self, revision: dict) -> list[dict]:
        if revision["source_kind"] == "worktree":
            return self._list_worktree_files()
        result = self.run(["ls-tree", "-r", "-z", revision["commit"]], binary=True)
        raw = result.stdout if isinstance(result.stdout, str) else result.stdout.decode("utf-8", errors="replace")
        records = []
        for item in raw.split("\0"):
            if not item or "\t" not in item:
                continue
            meta, path = item.split("\t", 1)
            mode, kind, sha = meta.split(" ", 2)
            if kind != "blob" or not _is_source_path(path):
                continue
            records.append({"path": path, "mode": mode, "blob": sha})
        return records

    def _list_worktree_files(self) -> list[dict]:
        result = self.run(["ls-files", "-co", "--exclude-standard", "-z"], binary=True)
        raw = result.stdout if isinstance(result.stdout, str) else result.stdout.decode("utf-8", errors="replace")
        out = []
        for path in sorted({x for x in raw.split("\0") if x and _is_source_path(x)}):
            full = (self.root / path).resolve()
            try:
                full.relative_to(self.root)
            except ValueError:
                continue
            if full.is_file() and not full.is_symlink():
                out.append({"path": path, "mode": "100755" if os.access(full, os.X_OK) else "100644", "blob": None})
        return out

    def read_snapshot_file(self, revision: dict, path: str, max_bytes: int | None = None) -> bytes:
        path = safe_relative_path(path)
        if revision["source_kind"] == "worktree":
            full = (self.root / path).resolve()
            try:
                full.relative_to(self.root)
            except ValueError as exc:
                raise GitError("file path escapes repository") from exc
            if not full.is_file():
                raise FileNotFoundError(path)
            data = full.read_bytes()
        else:
            result = self.run(["show", f"{revision['commit']}:{path}"], check=False, binary=True)
            if result.returncode != 0:
                raise FileNotFoundError(path)
            data = result.stdout if isinstance(result.stdout, bytes) else result.stdout.encode()
        if max_bytes is not None and len(data) > max_bytes:
            raise GitError(f"file exceeds configured size limit: {path}")
        return data

    def read_snapshot_text(self, revision: dict, path: str, max_bytes: int | None = None) -> str:
        data = self.read_snapshot_file(revision, path, max_bytes=max_bytes)
        if b"\0" in data[:4096]:
            raise GitError(f"file is binary: {path}")
        return data.decode("utf-8", errors="replace")

    def tree_sha(self, revision: dict) -> str:
        if revision["source_kind"] == "worktree":
            return f"worktree:{revision['status_fingerprint']}"
        return self.run(["rev-parse", f"{revision['commit']}^{{tree}}"], check=False).stdout.strip()


def _is_source_path(path: str) -> bool:
    if not _is_relevant_path(path):
        return False
    suffix = Path(path).suffix.lower()
    if suffix not in SOURCE_SUFFIXES:
        return False
    return True


def _is_relevant_path(path: str) -> bool:
    normalized = path.replace("\\", "/").strip("/")
    if not normalized:
        return False
    parts = normalized.split("/")
    if parts[0] in EXCLUDED_ROOT_DIRS:
        return False
    return not any(part in EXCLUDED_PATH_PARTS for part in parts)


def _should_fingerprint_path(path: str) -> bool:
    return not path.endswith("/") and _is_source_path(path)


def _git(
    args: list[str],
    *,
    cwd: Path,
    check: bool = True,
    timeout: int = 120,
    binary: bool = False,
) -> GitResult:
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
    try:
        proc = subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, timeout=timeout, env=env, text=not binary
        )
        stdout = proc.stdout if binary else proc.stdout
        stderr = proc.stderr if binary else proc.stderr
        if check and proc.returncode != 0:
            stderr_text = stderr.decode("utf-8", errors="replace") if isinstance(stderr, bytes) else stderr
            raise GitError(stderr_text.strip() or f"git {' '.join(args)} failed")
        return GitResult(proc.returncode, stdout, stderr)
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git command timed out: {' '.join(args)}") from exc
    except FileNotFoundError as exc:
        raise GitError("git executable was not found") from exc


def git_version() -> dict:
    result = run_command(["git", "--version"], timeout=20)
    return {"available": result["exit_code"] == 0, "version": result["stdout"].strip()}
