"""Reconstruct the repository tree visible at a base commit.

The corpus deduplicates files by content hash. A document id therefore carries the
commit where that content was stored, not every commit where the file is visible.
Exporting a snapshot by filtering on the commit prefix returns only the files that
changed at that commit (873 of 1,038 astropy paths, 7 of them for one instance).

Resolving a base commit means picking, for every path, the newest archived version
that is not newer than the base commit. Commit order comes from the earliest
creation time of the public SWE-bench instances that reference each commit, the same
proxy used by the version-aware controls in PROTOCOL_CONTROLS.md. Issue text, gold
paths and patches are never read here.

The resolved tree is materialised once into a view directory so that the indexer
and the structural expander can read ordinary files, and so repeated runs are cheap.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app import paths

SCHEMA = 1


def _connect() -> sqlite3.Connection:
    if not paths.ARCHIVE.exists():
        raise RuntimeError(
            f"missing document archive {paths.ARCHIVE}; run scripts/build_doc_archive.py"
        )
    return sqlite3.connect(
        f"file:{paths.ARCHIVE}?mode=ro", uri=True, check_same_thread=False
    )


class CommitOrder:
    """Per-repository commit order derived from instance creation times."""

    _instance: "CommitOrder | None" = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self.available = paths.INSTANCE_METADATA.exists()
        self.order: dict[str, dict[str, int]] = {}
        self.source = str(paths.INSTANCE_METADATA)
        if not self.available:
            return
        import pyarrow.parquet as pq

        table = pq.read_table(
            paths.INSTANCE_METADATA,
            columns=["repo", "base_commit", "created_at"],
        )
        earliest: dict[tuple[str, str], str] = {}
        for repo, commit, created in zip(
            table.column("repo").to_pylist(),
            table.column("base_commit").to_pylist(),
            table.column("created_at").to_pylist(),
        ):
            key = (str(repo), str(commit)[:8])
            stamp = str(created)
            if key not in earliest or stamp < earliest[key]:
                earliest[key] = stamp
        per_repo: dict[str, list[tuple[str, str]]] = {}
        for (repo, commit), stamp in earliest.items():
            per_repo.setdefault(repo, []).append((stamp, commit))
        for repo, entries in per_repo.items():
            entries.sort()
            self.order[repo] = {commit: index for index, (_, commit) in enumerate(entries)}

    @classmethod
    def get(cls) -> "CommitOrder":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
        return cls._instance

    def rank(self, repo: str, commit: str) -> int | None:
        return self.order.get(repo, {}).get(commit[:8])


@dataclass
class ViewPlan:
    repo: str
    base_commit: str
    base_rank: int | None
    documents: dict[str, str]
    stats: dict

    @property
    def paths(self) -> list[str]:
        return sorted(self.documents)

    def to_dict(self) -> dict:
        return {
            "repo": self.repo,
            "base_commit": self.base_commit,
            "base_rank": self.base_rank,
            **self.stats,
        }


def resolve_rows(
    rows: list[tuple[str, str]], repo_rank: dict[str, int], base_commit: str
) -> tuple[dict[str, str], dict]:
    """Pure resolution of (doc_id, path) rows into one document per path."""
    base = base_commit[:8]
    base_rank = repo_rank.get(base)
    usable: dict[str, tuple[int, str]] = {}
    newer_paths: set[str] = set()
    unranked = 0
    known_paths: set[str] = set()
    for doc_id, path in rows:
        commit = str(doc_id).split(":", 2)[1]
        rank = repo_rank.get(commit)
        known_paths.add(path)
        if rank is None:
            unranked += 1
            continue
        if base_rank is None or rank > base_rank:
            newer_paths.add(path)
            continue
        current = usable.get(path)
        if current is None or rank > current[0]:
            usable[path] = (rank, doc_id)

    documents = {path: doc_id for path, (_, doc_id) in usable.items()}
    own = sum(1 for doc_id in documents.values() if str(doc_id).split(":", 2)[1] == base)
    stats = {
        "corpus_paths": len(known_paths),
        "resolved_paths": len(documents),
        "paths_at_base_commit": own,
        "paths_inherited_from_older_commits": len(documents) - own,
        "paths_only_archived_after_base": len(newer_paths - set(documents)),
        "unranked_documents": unranked,
        "base_rank": base_rank,
    }
    return documents, stats


@lru_cache(maxsize=256)
def resolution(repo: str, base_commit: str) -> ViewPlan:
    """Map every path visible at base_commit to the archived version to read."""
    order = CommitOrder.get()
    base = base_commit[:8]
    repo_rank = order.order.get(repo, {})
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT doc_id, path FROM docs WHERE repo = ?", (repo,)
        ).fetchall()
    finally:
        connection.close()
    documents, stats = resolve_rows(rows, repo_rank, base)
    stats["corpus_documents"] = len(rows)
    stats["commit_order_available"] = order.available
    return ViewPlan(
        repo=repo,
        base_commit=base,
        base_rank=stats["base_rank"],
        documents=documents,
        stats=stats,
    )


_materialise_lock = threading.Lock()


def _read_texts(doc_ids: list[str]) -> dict[str, str]:
    connection = _connect()
    out: dict[str, str] = {}
    try:
        for start in range(0, len(doc_ids), 400):
            chunk = doc_ids[start : start + 400]
            marks = ",".join("?" * len(chunk))
            for doc_id, text in connection.execute(
                f"SELECT doc_id, text FROM docs WHERE doc_id IN ({marks})", chunk
            ):
                out[str(doc_id)] = text if text is not None else ""
    finally:
        connection.close()
    return out


def ensure_view(repo: str, base_commit: str) -> dict:
    """Materialise the resolved tree and return its root plus resolution stats."""
    plan = resolution(repo, base_commit)
    target = paths.VIEWS / paths.repo_slug(repo) / plan.base_commit
    meta_path = target / "view.json"
    with _materialise_lock:
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())
            if meta.get("schema") == SCHEMA:
                meta["root"] = str(target)
                meta["cached"] = True
                return meta
        started = time.perf_counter()
        target.mkdir(parents=True, exist_ok=True)
        texts = _read_texts(sorted(plan.documents.values()))
        written = 0
        for path, doc_id in plan.documents.items():
            text = texts.get(doc_id)
            if text is None:
                continue
            destination = target / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(text, encoding="utf-8", errors="replace")
            written += 1
        meta = {
            "schema": SCHEMA,
            "repo": repo,
            "base_commit": plan.base_commit,
            "base_rank": plan.base_rank,
            "files": written,
            "root": str(target),
            "cached": False,
            "build_seconds": round(time.perf_counter() - started, 2),
            **plan.stats,
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
        return meta


def view_exists(repo: str, base_commit: str) -> bool:
    plan = resolution(repo, base_commit)
    return (paths.VIEWS / paths.repo_slug(repo) / plan.base_commit / "view.json").exists()


def view_stats(repo: str, base_commit: str) -> dict:
    """Resolution stats without materialising the files."""
    plan = resolution(repo, base_commit)
    return {"paths": plan.stats["resolved_paths"], **plan.stats}
