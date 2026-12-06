"""Indexes backing the search app: corpus snapshot, BM25, dense vectors, code graph.

Two scopes are supported. 'commit' is the raw exported snapshot: the files the
corpus stores under the base commit itself, which is what the historical
reproduction scripts use. 'version' rebuilds the whole tree visible at the base
commit through app.versions, adding files inherited from earlier commits; the API
uses it by default so that results never mix versions of the same path.
"""

from __future__ import annotations

import json
import os
import pickle
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from app import paths, versions
from app.text import BM25, tokenize

WORK = paths.WORK
DATASET = paths.DATASET
REPOS = paths.REPOS
GRAPHS = paths.GRAPHS
EMB_CACHE = paths.EMB_CACHE
SCOPES = ("version", "commit")


def manifest_path() -> Path:
    return REPOS / "manifest.json"


def load_manifest() -> dict[str, dict]:
    path = manifest_path()
    if not path.exists():
        raise RuntimeError(f"missing snapshot manifest: {path}")
    return json.loads(path.read_text())


def resolve_snapshot(repo: str, commit: str) -> str | None:
    """Manifest key for a repo and commit, accepting an unabbreviated commit prefix."""
    manifest = load_manifest()
    exact = [
        full
        for full, info in manifest.items()
        if info["repo"] == repo and info["commit"] == commit
    ]
    if len(exact) == 1:
        return exact[0]
    prefix = [
        full
        for full, info in manifest.items()
        if info["repo"] == repo and full.startswith(commit)
    ]
    if len(prefix) == 1:
        return prefix[0]
    if len(prefix) > 1:
        raise LookupError(f"ambiguous commit prefix {commit} for {repo}: {len(prefix)} snapshots")
    return None


class DenseStore:
    """Float16 document matrix + id map, loaded lazily and shared process-wide."""

    _instance: "DenseStore | None" = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        ids_path = EMB_CACHE / "docs_ids.json"
        matrix_path = EMB_CACHE / "docs_seq256_path1.npy"
        self.available = ids_path.exists() and matrix_path.exists()
        self.ids: list[str] = []
        self.row: dict[str, int] = {}
        self.matrix = None
        if self.available:
            self.ids = json.loads(ids_path.read_text())["ids"]
            self.row = {doc_id: i for i, doc_id in enumerate(self.ids)}
            self.matrix = np.load(matrix_path, mmap_mode="r")

    @classmethod
    def get(cls) -> "DenseStore":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
        return cls._instance

    def rows_for(self, doc_ids: list[str]) -> tuple[np.ndarray, list[int]]:
        rows, keep = [], []
        for i, doc_id in enumerate(doc_ids):
            row = self.row.get(doc_id)
            if row is not None:
                rows.append(row)
                keep.append(i)
        return np.asarray(rows, dtype=np.int64), keep


class RepoPaths:
    """Distinct corpus paths per repository (coverage only, never ranking)."""

    _instance: "RepoPaths | None" = None

    def __init__(self) -> None:
        self.by_repo: dict[str, set[str]] = defaultdict(set)
        self.docs_per_commit: Counter = Counter()
        store = DenseStore.get()
        if store.available:
            for doc_id in store.ids:
                repo, commit, path = doc_id.split(":", 2)
                self.by_repo[repo].add(path)
                self.docs_per_commit[f"{repo}:{commit}"] += 1
        else:
            for info in load_manifest().values():
                self.docs_per_commit[f"{info['repo']}:{info['commit']}"] = int(info["files"])

    @classmethod
    def get(cls) -> "RepoPaths":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance


class SnapshotIndex:
    """One repository snapshot: files, BM25, dense rows and (optional) code graph."""

    _cache: dict[tuple[str, str], "SnapshotIndex"] = {}
    _lock = threading.Lock()

    def __init__(self, key: str, info: dict, scope: str = "commit") -> None:
        if scope not in SCOPES:
            raise ValueError(f"unknown scope: {scope}")
        self.key = key
        self.info = info
        self.scope = scope
        self.repo = info["repo"]
        self.commit = info["commit"]
        self.full_commit = info["full_commit"]
        self.view: dict | None = None
        self.plan = None
        if scope == "version":
            plan = versions.resolution(self.repo, self.commit, self.full_commit)
            if plan.paths:
                self.plan = plan
                self.view = versions.ensure_view(self.repo, self.commit, self.full_commit)
                self.root = Path(self.view["root"])
            else:
                self.view = {"fallback_reason": "commit order unavailable: no path could be resolved"}
                self.scope = "commit"
                self.root = Path(info["root"])
        else:
            self.root = Path(info["root"])
        self.files: list[str] = []
        self.doc_ids: list[str | None] = []
        self._bm25: BM25 | None = None
        self.bm25_build_seconds = 0.0
        self._graph = None
        self._graph_loaded = False
        self.graph_load_seconds = 0.0
        self._build_doc_table()

    def _build_doc_table(self) -> None:
        if self.scope == "version" and self.plan is not None:
            plan = self.plan
            files = [path for path in plan.paths if (self.root / path).is_file()]
            self.files = files
            dense_store = DenseStore.get()
            dense_rows = dense_store.row if dense_store.available else {}
            doc_ids = []
            for path in files:
                doc_id = plan.documents.get(path)
                if doc_id is None:
                    exact = f"{self.repo}:{self.commit}:{path}"
                    doc_id = exact if exact in dense_rows else None
                doc_ids.append(doc_id)
            self.doc_ids = doc_ids
            return
        files = sorted(
            str(p.relative_to(self.root)).replace("\\", "/")
            for p in self.root.rglob("*")
            if p.is_file()
        )
        self.files = files
        self.doc_ids = [f"{self.repo}:{self.commit}:{f}" for f in files]

    @classmethod
    def get(cls, key: str, scope: str = "commit") -> "SnapshotIndex":
        with cls._lock:
            cache_key = (key, scope)
            if cache_key not in cls._cache:
                manifest = load_manifest()
                info = manifest.get(key)
                if info is None:
                    raise KeyError(key)
                cls._cache[cache_key] = SnapshotIndex(key, info, scope=scope)
        return cls._cache[cache_key]

    @property
    def bm25(self) -> BM25:
        if self._bm25 is None:
            started = time.perf_counter()
            # Keep the cache outside the agent-visible work tree. Otherwise Codex
            # could inspect it, and the experiment source tree would become dirty.
            cache_root = Path(os.environ.get("IR_WORK", str(WORK))) / "cache" / "bm25"
            cache_key = __import__("hashlib").sha256(
                f"{self.repo}:{self.full_commit}:{self.scope}".encode()).hexdigest()
            cache_path = cache_root / f"{cache_key}.pkl"
            fingerprint = {
                "repo": self.repo, "commit": self.commit,
                "scope": self.scope, "files": len(self.files),
                "file_list_sha256": __import__("hashlib").sha256(
                    "\n".join(self.files).encode("utf-8", "surrogateescape")).hexdigest(),
                "max_chars": 30000,
            }
            cached = None
            try:
                if cache_path.is_file():
                    with cache_path.open("rb") as handle:
                        payload = pickle.load(handle)
                    if payload.get("fingerprint") == fingerprint:
                        cached = payload.get("bm25")
            except (OSError, pickle.UnpicklingError, AttributeError):
                cached = None
            if cached is not None:
                self._bm25 = cached
            else:
                docs = [tokenize(f"{f}\n{(self.root / f).read_text(errors='replace')[:30000]}")
                        for f in self.files]
                self._bm25 = BM25(docs)
                try:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    temporary = cache_path.with_suffix(".tmp")
                    with temporary.open("wb") as handle:
                        pickle.dump({"fingerprint": fingerprint, "bm25": self._bm25},
                                    handle, protocol=pickle.HIGHEST_PROTOCOL)
                    temporary.replace(cache_path)
                except OSError:
                    pass
            self.bm25_build_seconds = time.perf_counter() - started
        return self._bm25

    def dense_rows(self) -> tuple[np.ndarray, list[int]]:
        return DenseStore.get().rows_for(self.doc_ids)

    @property
    def graph(self):
        if not self._graph_loaded:
            path = GRAPHS / f"{self.full_commit}.pkl"
            started = time.perf_counter()
            if path.exists():
                with path.open("rb") as fh:
                    self._graph = pickle.load(fh)
            self.graph_load_seconds = time.perf_counter() - started
            self._graph_loaded = True
        return self._graph

    def read(self, path: str) -> str:
        try:
            return (self.root / path).read_text(errors="replace")
        except OSError:
            return ""

    def coverage(self) -> dict:
        repo_paths = RepoPaths.get()
        present = set(self.files)
        repo_union = repo_paths.by_repo.get(self.repo, set())
        repo_union_coverage = len(present & repo_union) / len(repo_union) if repo_union else 0.0
        corpus_docs = repo_paths.docs_per_commit.get(f"{self.repo}:{self.commit}", 0)
        corpus_alignment = (len(self.files) / corpus_docs) if corpus_docs else 0.0

        graph = self.graph
        _, dense_keep = self.dense_rows()
        dense_path_coverage = len(dense_keep) / len(self.files) if self.files else 0.0
        graph_paths: set[str] = set()
        if graph is not None:
            for node, data in graph.nodes(data=True):
                if data.get("type") in ("file", "function", "class"):
                    graph_paths.add(node.split(":", 1)[0])
        graph_path_coverage = len(present & graph_paths) / len(present) if present else 0.0

        warnings: list[str] = []
        if self.scope == "commit" and not self.files:
            warnings.append(
                "raw exported snapshot has no files for this commit; use scope=version "
                "to query the Git-verified base-commit tree"
            )
        if repo_union and repo_union_coverage < 0.5:
            warnings.append(
                f"this snapshot covers {repo_union_coverage:.1%} of the {len(repo_union)} paths "
                "observed for this repository across the corpus; the corpus view itself may be partial"
            )
        if self.scope == "commit" and corpus_docs and len(self.files) != corpus_docs:
            warnings.append(
                f"exported snapshot has {len(self.files)} files but the corpus holds {corpus_docs} "
                "documents for this commit; some files are missing from the local snapshot"
            )
        if self.scope == "version" and self.view:
            view_paths = int(self.view.get("corpus_paths", 0))
            if self.view.get("source") != "git" and view_paths and len(self.files) < 0.5 * view_paths:
                warnings.append(
                    f"version view resolves {len(self.files)}/{view_paths} paths for this repository; "
                    "the commit order proxy may be incomplete"
                )
            if self.view.get("source") != "git":
                warnings.append(
                    "version view is inferred from the archive because the commit tree is unavailable; "
                    "file contents are not verified against Git"
                )
            if self.view.get("content_missing_from_archive"):
                warnings.append(
                    f"{self.view['content_missing_from_archive']} files in this commit were missing from the "
                    "archive and were read from Git; they have no dense embedding"
                )
        if self.view and self.view.get("fallback_reason"):
            warnings.append(f"version view unavailable ({self.view['fallback_reason']}); using the raw snapshot")
        if len(dense_keep) != len(self.files):
            warnings.append(
                f"dense embeddings cover {len(dense_keep)}/{len(self.files)} snapshot files; "
                "unembedded files are ranked after embedded files"
            )
        if graph is None:
            warnings.append("no code graph for this snapshot: structural expansion disabled")
        elif graph_path_coverage < 0.5:
            warnings.append(
                f"code graph covers {graph_path_coverage:.1%} of snapshot files; "
                "structural expansion may be incomplete"
            )
        if not DenseStore.get().available:
            warnings.append("dense embeddings missing: semantic retrieval disabled")
        if self.scope == "commit" and corpus_alignment and corpus_alignment < 1.0:
            warnings.append(
                f"snapshot/corpus alignment is {corpus_alignment:.1%}; results may miss indexed files"
            )

        return {
            "repo": self.repo,
            "commit": self.commit,
            "scope": self.scope,
            "view": None
            if self.view is None
            else {
                key: self.view.get(key)
                for key in (
                    "source",
                    "verified",
                    "git_files",
                    "paths_in_commit",
                    "content_matched_documents",
                    "content_missing_from_archive",
                    "corpus_paths_absent_from_commit",
                    "corpus_documents",
                    "corpus_paths",
                    "resolved_paths",
                    "paths_at_base_commit",
                    "paths_inherited_from_older_commits",
                    "paths_only_archived_after_base",
                    "base_rank",
                    "cached",
                    "build_seconds",
                )
            },
            "snapshot_files": len(self.files),
            "corpus_docs_for_commit": corpus_docs,
            "snapshot_corpus_alignment": round(corpus_alignment, 3),
            "repo_distinct_paths": len(repo_union),
            "repo_path_coverage": round(repo_union_coverage, 3),
            "dense_embedded_docs": len(dense_keep),
            "dense_path_coverage": round(dense_path_coverage, 3),
            "global_dense_docs": len(DenseStore.get().ids) if DenseStore.get().available else 0,
            "graph_available": graph is not None,
            "graph_path_coverage": round(graph_path_coverage, 3),
            "graph_nodes": graph.number_of_nodes() if graph is not None else 0,
            "graph_edges": graph.number_of_edges() if graph is not None else 0,
            "warnings": warnings,
        }

