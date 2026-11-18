"""Read commit trees and blobs from the local partial Git mirrors.

The mirrors are bare repositories populated by scripts/gitify_mirrors.py with
shallow, blob-filtered fetches: every indexed base commit is present as a commit
and tree, while file contents stay on the server until requested. Tree lookups are
therefore cheap and exact, which is what the version views need.
"""

from __future__ import annotations

import os
import json
import subprocess
from pathlib import Path

from app import paths


def _git(
    mirror: Path, *args: str, timeout: int = 120, lazy: bool = False
) -> subprocess.CompletedProcess:
    # GIT_NO_LAZY_FETCH keeps read-only lookups offline: a missing object must fail
    # fast instead of triggering a promisor fetch on every call.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if not lazy:
        env["GIT_NO_LAZY_FETCH"] = "1"
    return subprocess.run(
        ["git", "-C", str(mirror), *args],
        capture_output=True,
        timeout=timeout,
        env=env,
    )


def mirror_path(repo: str) -> Path:
    return paths.GITMIRROR / f"{paths.repo_slug(repo)}.git"


def available(repo: str) -> bool:
    return mirror_path(repo).exists()


def has_commit(repo: str, full_commit: str) -> bool:
    mirror = mirror_path(repo)
    if not mirror.exists():
        return False
    if _git(mirror, "cat-file", "-e", f"{full_commit}^{{commit}}").returncode == 0:
        return True
    record = _verified_tree_records(repo).get(full_commit)
    return bool(record and record.get("verified"))


def _verified_tree_records(repo: str) -> dict[str, dict]:
    path = mirror_path(repo) / "verified-trees.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return payload.get("commits", {})


def ls_tree(repo: str, full_commit: str) -> dict[str, tuple[str, str]] | None:
    """Map path -> (mode, blob sha) for every regular file in the commit."""
    mirror = mirror_path(repo)
    if not mirror.exists():
        return None
    result = _git(mirror, "ls-tree", "-r", "-z", full_commit)
    if result.returncode != 0:
        verified = _verified_tree_records(repo).get(full_commit)
        if not verified or not verified.get("verified"):
            return None
        return {path: (str(mode), str(sha)) for path, (mode, sha) in verified["entries"].items()}
    tree: dict[str, tuple[str, str]] = {}
    for record in result.stdout.split(b"\0"):
        if not record:
            continue
        header, _, raw_path = record.partition(b"\t")
        parts = header.split()
        if len(parts) != 3:
            continue
        mode, kind, sha = parts
        if kind != b"blob" or mode == b"120000":  # skip symlinks and submodules
            continue
        tree[raw_path.decode("utf-8", errors="surrogateescape")] = (
            mode.decode(),
            sha.decode(),
        )
    return tree


def blob(repo: str, sha: str, timeout: int = 180) -> bytes | None:
    """Fetch and return one blob; the partial clone downloads it on demand."""
    mirror = mirror_path(repo)
    if not mirror.exists():
        return None
    cached = mirror / "blob-cache" / sha
    if cached.exists():
        return cached.read_bytes()
    result = _git(mirror, "cat-file", "blob", sha, timeout=timeout, lazy=True)
    if result.returncode == 0:
        return result.stdout
    records = _verified_tree_records(repo)
    roots = {
        str(record["source_root"])
        for record in records.values()
        if record.get("verified") and record.get("source_root")
    }
    for root in roots:
        fallback = _git(Path(root), "cat-file", "blob", sha, timeout=timeout)
        if fallback.returncode == 0:
            return fallback.stdout
    return None


def blob_sha(data: bytes) -> str:
    import hashlib

    header = f"blob {len(data)}\0".encode()
    return hashlib.sha1(header + data).hexdigest()
