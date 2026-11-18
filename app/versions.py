"""Reconstruct the repository tree visible at a base commit.

Two sources are supported, in priority order:

1. git - if the commit is present in the local partial mirror, its tree is the
   ground truth. Paths come from git ls-tree, and every path is matched to archived
   content by Git blob hash, so a file is only used when its bytes are identical to
   the commit's bytes. Branch mixing, deleted files and renames cannot leak in.
2. archive - otherwise the old inference is kept: for each path take the newest
   archived version whose commit proxy rank is not newer than the base commit. This
   is an approximation and is labelled as such in every payload; it is never counted
   as verified content.

The corpus is content-hash deduplicated and stores each file once under the commit
where that content was first stored, which is why the archive alone cannot answer
"what did this commit contain".

Resolved trees are materialised into a view directory so the indexer and the
structural expander can read ordinary files, and so repeated runs are cheap.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from app import gitobjects, paths

SCHEMA = 2


def _connect() -> sqlite3.Connection:
    if not paths.ARCHIVE.exists():
        raise RuntimeError(
            f"missing document archive {paths.ARCHIVE}; run scripts/build_doc_archive.py"
        )
    return sqlite3.connect(
        f"file:{paths.ARCHIVE}?mode=ro", uri=True, check_same_thread=False
    )


class CommitOrder:
    """Per-repository commit order derived from instance creation times.

    Only used by the archive fallback; it is not a Git ancestry proof.
    """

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
    source: str
    documents: dict[str, str] = field(default_factory=dict)
    blobs: dict[str, str] = field(default_factory=dict)
    base_rank: int | None = None
    stats: dict = field(default_factory=dict)

    @property
    def paths(self) -> list[str]:
        return sorted(set(self.documents) | set(self.blobs))

    @property
    def verified(self) -> bool:
        return self.source == "git"

    def to_dict(self) -> dict:
        return {
            "repo": self.repo,
            "base_commit": self.base_commit,
            "source": self.source,
            "base_rank": self.base_rank,
            **self.stats,
        }


@lru_cache(maxsize=64)
def corpus_paths(repo: str) -> tuple[str, ...]:
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT DISTINCT path FROM docs WHERE repo = ?", (repo,)
        ).fetchall()
    finally:
        connection.close()
    return tuple(sorted(str(row[0]) for row in rows))


@lru_cache(maxsize=64)
def content_index(repo: str) -> dict[str, str]:
    """Git blob sha -> archived document id, for every doc of one repository."""
    connection = _connect()
    index: dict[str, str] = {}
    try:
        cursor = connection.execute("SELECT doc_id, text FROM docs WHERE repo = ?", (repo,))
        for doc_id, text in cursor:
            data = (text or "").encode("utf-8", errors="replace")
            header = b"blob %d\0" % len(data)
            index[hashlib.sha1(header + data).hexdigest()] = str(doc_id)
    finally:
        connection.close()
    return index


def resolve_git(repo: str, full_commit: str) -> ViewPlan | None:
    """Exact plan from the commit tree, or None when the commit is not available."""
    tree = gitobjects.ls_tree(repo, full_commit)
    if tree is None:
        return None
    universe = set(corpus_paths(repo))
    hashes = content_index(repo)
    documents: dict[str, str] = {}
    blobs: dict[str, str] = {}
    for path, (_mode, sha) in tree.items():
        if path not in universe:
            continue
        doc_id = hashes.get(sha)
        if doc_id is None:
            blobs[path] = sha
        else:
            documents[path] = doc_id
    stats = {
        "git_files": len(tree),
        "corpus_paths": len(universe),
        "paths_in_commit": len(documents) + len(blobs),
        "content_matched_documents": len(documents),
        "content_missing_from_archive": len(blobs),
        "corpus_paths_absent_from_commit": len(universe - set(tree)),
        "commit_order_available": True,
    }
    return ViewPlan(
        repo=repo,
        base_commit=full_commit[:8],
        source="git",
        documents=documents,
        blobs=blobs,
        base_rank=None,
        stats=stats,
    )


def resolve_rows(
    rows: list[tuple[str, str]], repo_rank: dict[str, int], base_commit: str
) -> tuple[dict[str, str], dict]:
    """Pure resolution of (doc_id, path) rows into one document per path.

    Archive fallback only: commit order is a proxy and membership is not proven.
    """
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
def resolution(repo: str, base_commit: str, full_commit: str | None = None) -> ViewPlan:
    """Choose the best available plan: exact Git tree, else archive inference."""
    revisions = [full_commit] if full_commit else []
    revisions.append(base_commit)
    for revision in revisions:
        plan = resolve_git(repo, revision)
        if plan is not None:
            return plan
    order = CommitOrder.get()
    repo_rank = order.order.get(repo, {})
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT doc_id, path FROM docs WHERE repo = ?", (repo,)
        ).fetchall()
    finally:
        connection.close()
    documents, stats = resolve_rows(rows, repo_rank, base_commit)
    stats["corpus_documents"] = len(rows)
    stats["commit_order_available"] = order.available
    return ViewPlan(
        repo=repo,
        base_commit=base_commit[:8],
        source="archive",
        documents=documents,
        base_rank=stats["base_rank"],
        stats=stats,
    )


_materialise_lock = threading.Lock()


def _read_texts(doc_ids: list[str]) -> dict[str, str]:
    if not doc_ids:
        return {}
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


def _view_root(repo: str, base_commit: str) -> Path:
    return paths.VIEWS / paths.repo_slug(repo) / base_commit[:8]


def ensure_view(repo: str, base_commit: str, full_commit: str | None = None) -> dict:
    """Materialise the resolved tree and return its root plus resolution stats."""
    plan = resolution(repo, base_commit, full_commit)
    target = _view_root(repo, base_commit)
    meta_path = target / "view.json"
    with _materialise_lock:
        if meta_path.exists():
            meta = json.loads(meta_path.read_text())
            if meta.get("schema") == SCHEMA and meta.get("source") == plan.source:
                meta["root"] = str(target)
                meta["cached"] = True
                return meta
        started = time.perf_counter()
        if target.exists():
            shutil.rmtree(target)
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
        fetched = 0
        for path, sha in plan.blobs.items():
            data = gitobjects.blob(repo, sha)
            if data is None:
                continue
            destination = target / path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
            fetched += 1
        meta = {
            "schema": SCHEMA,
            "repo": repo,
            "base_commit": plan.base_commit,
            "source": plan.source,
            "verified": plan.verified,
            "files": written + fetched,
            "archive_documents": written,
            "git_blobs_fetched": fetched,
            "root": str(target),
            "cached": False,
            "build_seconds": round(time.perf_counter() - started, 2),
            **plan.stats,
        }
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
        return meta


def view_exists(repo: str, base_commit: str) -> bool:
    return (_view_root(repo, base_commit) / "view.json").exists()


def view_stats(repo: str, base_commit: str, full_commit: str | None = None) -> dict:
    """Resolution stats without materialising the files."""
    plan = resolution(repo, base_commit, full_commit)
    return {"paths": len(plan.paths), "source": plan.source, **plan.stats}
