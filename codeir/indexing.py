"""Version-keyed file/function indexes for arbitrary Python Git projects."""

from __future__ import annotations

import ast
import gzip
import json
import math
import os
import pickle
import shutil
import threading
import time
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

import numpy as np

from app.text import tokenize
from codeir.config import settings
from codeir.gitrepo import GitError, GitRepository
from codeir.projects import ProjectRegistry, registry
from codeir.util import atomic_write_json, digest_bytes, digest_text, read_json, utc_stamp
from scripts.s23.code_index import ParseFailure, build_graph, import_names, parse_python

INDEX_SCHEMA = 1
MAX_FUNCTION_CODE = 24000


def _language(path: str) -> str:
    suffix = Path(path).suffix.lower()
    return {
        ".py": "python", ".pyi": "python", ".md": "markdown", ".rst": "rst",
        ".toml": "toml", ".yaml": "yaml", ".yml": "yaml", ".json": "json",
        ".sh": "shell", ".ps1": "powershell", ".sql": "sql",
    }.get(suffix, suffix.lstrip(".") or "text")


class PersistentBM25:
    """Okapi BM25 over term-frequency dictionaries, using the app's tokenizer."""

    def __init__(self, docs: list[Counter], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_len = [sum(d.values()) for d in docs]
        self.avg_len = sum(self.doc_len) / len(docs) if docs else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for index, doc in enumerate(docs):
            for term, tf in doc.items():
                self.postings[str(term)].append((index, int(tf)))
        self.n_docs = len(docs)

    def scores(self, query: Iterable[str]) -> dict[int, float]:
        out: dict[int, float] = defaultdict(float)
        for term in set(query):
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = math.log(1.0 + (self.n_docs - len(posting) + 0.5) / (len(posting) + 0.5))
            for index, tf in posting:
                length = self.doc_len[index]
                denom = tf + self.k1 * (1 - self.b + self.b * length / (self.avg_len or 1.0))
                out[index] += idf * tf * (self.k1 + 1.0) / denom
        return out

    def rank(self, query: list[str], keys: list[str], depth: int) -> list[tuple[str, float]]:
        scores = self.scores(query)
        order = sorted(range(len(keys)), key=lambda i: (-scores.get(i, 0.0), keys[i]))
        return [(keys[i], float(scores.get(i, 0.0))) for i in order[: max(1, depth)]]


@dataclass
class LoadedIndex:
    manifest: dict
    files: list[dict]
    functions: list[dict]
    graph: object
    file_bm25: PersistentBM25
    function_bm25: PersistentBM25
    dense_files: list[str]
    dense_file_vectors: np.ndarray
    dense_functions: list[str]
    dense_function_vectors: np.ndarray

    @property
    def project_id(self) -> str:
        return self.manifest["project_id"]

    @property
    def index_id(self) -> str:
        return self.manifest["index_id"]

    @property
    def revision(self) -> dict:
        return self.manifest["revision"]

    @property
    def file_map(self) -> dict[str, dict]:
        if not hasattr(self, "_file_map"):
            self._file_map = {row["path"]: row for row in self.files}
        return self._file_map

    @property
    def function_map(self) -> dict[str, dict]:
        if not hasattr(self, "_function_map"):
            self._function_map = {row["function_id"]: row for row in self.functions}
        return self._function_map


class DenseEncoder:
    _lock = threading.Lock()
    _model = None
    _model_name: str | None = None

    @classmethod
    def get(cls, model_name: str):
        with cls._lock:
            if cls._model is None or cls._model_name != model_name:
                from sentence_transformers import SentenceTransformer
                cls._model = SentenceTransformer(model_name, trust_remote_code=True, device="cpu")
                cls._model.max_seq_length = 256
                cls._model.eval()
                cls._model_name = model_name
        return cls._model


class IndexManager:
    def __init__(
        self,
        projects: ProjectRegistry | None = None,
        data_dir: Path | None = None,
        event_sink: Callable[[str, str, dict], None] | None = None,
    ) -> None:
        self.registry = projects or registry
        self.root = data_dir or settings.indexes_dir
        self.root.mkdir(parents=True, exist_ok=True)
        self.event_sink = event_sink or (lambda project_id, kind, payload: None)
        self._lock = threading.RLock()
        self._running: dict[str, threading.Thread] = {}
        self._states: dict[str, dict] = {}
        self._cache: dict[str, LoadedIndex] = {}

    def index_id(self, project_id: str, revision: dict) -> str:
        commit = (revision.get("commit") or "nocommit")[:16]
        return f"{project_id}-{revision['source_kind']}-{commit}"

    def folder(self, project_id: str, index_id: str) -> Path:
        return self.root / project_id / index_id

    def status(self, project_id: str, revision_name: str = "HEAD") -> dict:
        repo = self.registry.repository(project_id)
        revision = repo.resolve(revision_name, include_worktree_fingerprint=False)
        index_id = self.index_id(project_id, revision)
        folder = self.folder(project_id, index_id)
        state = self._states.get(index_id) or read_json(folder / "status.json", {}) or {}
        manifest = read_json(folder / "manifest.json")
        if not manifest:
            return {
                "project_id": project_id, "revision": revision, "index_id": index_id,
                "status": state.get("status", "missing"), "progress": state.get("progress", 0),
                "stage": state.get("stage", "not_indexed"), "message": state.get("message", "Index has not been built"),
                "coverage": None,
            }
        if revision["source_kind"] == "worktree":
            revision = repo.resolve(revision_name)
        stale_reason = self._stale_reason(revision, manifest)
        status = state.get("status") if state.get("index_id") == index_id else "ready"
        if status not in {"indexing", "error"} and stale_reason:
            status = "stale"
        return {
            "project_id": project_id, "revision": revision, "index_id": index_id,
            "status": status, "progress": state.get("progress", 100), "stage": state.get("stage", "ready"),
            "message": state.get("message") or stale_reason or "Index is ready",
            "built_at": manifest.get("built_at"), "coverage": manifest.get("coverage"),
            "dense": manifest.get("dense"), "stale_reason": stale_reason,
        }

    def start(
        self,
        project_id: str,
        revision_name: str = "HEAD",
        *,
        include_dense: bool = True,
        force: bool = False,
    ) -> dict:
        project = self.registry.project(project_id)
        repo: GitRepository = project["repository"]
        revision = repo.resolve(revision_name)
        index_id = self.index_id(project_id, revision)
        with self._lock:
            running = self._running.get(index_id)
            if running and running.is_alive():
                return self.status(project_id, revision_name)
            folder = self.folder(project_id, index_id)
            manifest = read_json(folder / "manifest.json")
            if (
                manifest
                and revision["source_kind"] == "commit"
                and not force
                and (not include_dense or (manifest.get("dense") or {}).get("available"))
            ):
                self._set_state(index_id, project_id, "ready", 100, "ready", "Existing commit index reused")
                return self.status(project_id, revision_name)
            self._set_state(index_id, project_id, "indexing", 0, "queued", "Index build queued")
            thread = threading.Thread(
                target=self._build,
                args=(project, revision, index_id, include_dense, force),
                name=f"codeir-index-{index_id}",
                daemon=True,
            )
            self._running[index_id] = thread
            thread.start()
        return self.status(project_id, revision_name)

    def ensure(self, project_id: str, revision_name: str = "HEAD") -> LoadedIndex:
        status = self.status(project_id, revision_name)
        if status["status"] not in {"ready", "stale"}:
            raise IndexNotReady(f"index is {status['status']}: {status.get('message', '')}")
        folder = self.folder(project_id, status["index_id"])
        return self.load(project_id, status["index_id"], folder)

    def load(self, project_id: str, index_id: str, folder: Path | None = None) -> LoadedIndex:
        with self._lock:
            cached = self._cache.get(index_id)
            if cached is not None:
                return cached
        folder = folder or self.folder(project_id, index_id)
        manifest = read_json(folder / "manifest.json")
        if not manifest:
            raise IndexNotReady("index manifest is missing")
        with gzip.open(folder / "records.json.gz", "rt", encoding="utf-8") as handle:
            records = json.load(handle)
        files = records["files"]
        functions = records["functions"]
        graph = {}
        graph_path = folder / "graph.pkl"
        if graph_path.exists():
            with graph_path.open("rb") as handle:
                graph = pickle.load(handle)
        file_bm25 = PersistentBM25([Counter(row.get("terms", {})) for row in files])
        function_bm25 = PersistentBM25([Counter(row.get("terms", {})) for row in functions])
        dense_files: list[str] = []
        dense_file_vectors = np.zeros((0, 0), dtype=np.float32)
        dense_functions: list[str] = []
        dense_function_vectors = np.zeros((0, 0), dtype=np.float32)
        dense_path = folder / "dense.npz"
        if dense_path.exists():
            payload = np.load(dense_path, allow_pickle=False)
            dense_files = payload["file_paths"].tolist()
            dense_file_vectors = payload["file_vectors"].astype(np.float32)
            dense_functions = payload["function_ids"].tolist()
            dense_function_vectors = payload["function_vectors"].astype(np.float32)
        loaded = LoadedIndex(
            manifest=manifest, files=files, functions=functions, graph=graph,
            file_bm25=file_bm25, function_bm25=function_bm25,
            dense_files=dense_files, dense_file_vectors=dense_file_vectors,
            dense_functions=dense_functions, dense_function_vectors=dense_function_vectors,
        )
        with self._lock:
            if len(self._cache) >= 4:
                self._cache.pop(next(iter(self._cache)))
            self._cache[index_id] = loaded
        return loaded

    def read_file(self, loaded: LoadedIndex, path: str) -> str:
        project = self.registry.project(loaded.project_id)
        repo: GitRepository = project["repository"]
        return repo.read_snapshot_text(loaded.revision, path, max_bytes=settings.max_file_bytes * 4)

    def invalidate(self, index_id: str) -> None:
        with self._lock:
            self._cache.pop(index_id, None)

    def _build(self, project: dict, revision: dict, index_id: str, include_dense: bool, force: bool) -> None:
        folder = self.folder(project["project_id"], index_id)
        folder.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        repo: GitRepository = project["repository"]
        try:
            self._set_state(index_id, project["project_id"], "indexing", 2, "scanning", "Scanning snapshot files")
            snapshot_files = repo.list_snapshot_files(revision)[: settings.max_index_files]
            previous = self._previous_records(folder) if not force else None
            previous_map = {row["path"]: row for row in (previous or {}).get("files", [])}
            previous_functions: dict[str, list[dict]] = defaultdict(list)
            for row in (previous or {}).get("functions", []):
                previous_functions[row["path"]].append(row)
            file_rows: list[dict] = []
            function_rows: list[dict] = []
            parse_failures: list[dict] = []
            changed_paths: list[str] = []
            unchanged: set[str] = set()
            total = max(1, len(snapshot_files))
            for position, item in enumerate(snapshot_files, 1):
                path = item["path"]
                try:
                    data = repo.read_snapshot_file(revision, path, max_bytes=settings.max_file_bytes)
                    text = data.decode("utf-8", errors="replace")
                except (GitError, FileNotFoundError, OSError) as exc:
                    parse_failures.append({"path": path, "error": f"{type(exc).__name__}: {exc}"})
                    continue
                sha = digest_bytes(data)
                old = previous_map.get(path)
                if old and old.get("sha256") == sha and old.get("functions_count", 0) == len(previous_functions.get(path, [])):
                    file_rows.append(old)
                    function_rows.extend(previous_functions.get(path, []))
                    unchanged.add(path)
                else:
                    changed_paths.append(path)
                    row, parsed, failures = _file_record(
                        project["project_id"], revision, path, sha, len(data), text, old
                    )
                    file_rows.append(row)
                    function_rows.extend(parsed)
                    parse_failures.extend(failures)
                if position % 20 == 0 or position == total:
                    progress = 5 + int(55 * position / total)
                    self._set_state(index_id, project["project_id"], "indexing", progress, "parsing", f"Indexed {position}/{total} files")
            file_rows.sort(key=lambda row: row["path"])
            function_rows.sort(key=lambda row: (row["path"], row.get("start_line") or 0, row.get("qualified_name") or ""))

            self._set_state(index_id, project["project_id"], "indexing", 64, "structure", "Building call and file graph")
            graph = build_graph_from_dicts(function_rows)
            with (folder / "graph.pkl.tmp").open("wb") as handle:
                pickle.dump(graph, handle, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(folder / "graph.pkl.tmp", folder / "graph.pkl")

            dense_manifest = {"requested": include_dense, "available": False, "coverage": 0, "model": None}
            if include_dense:
                dense_manifest = self._build_dense(
                    project["project_id"], revision, index_id, folder,
                    file_rows, function_rows, changed_paths, force,
                )
            else:
                old_manifest = read_json(folder / "manifest.json") or {}
                if (old_manifest.get("dense") or {}).get("available") and (folder / "dense.npz").exists():
                    dense_manifest = old_manifest["dense"]

            records = {"schema": INDEX_SCHEMA, "files": file_rows, "functions": function_rows}
            temporary = folder / "records.json.gz.tmp"
            with gzip.open(temporary, "wt", encoding="utf-8", compresslevel=6) as handle:
                json.dump(records, handle, ensure_ascii=False, separators=(",", ":"))
            os.replace(temporary, folder / "records.json.gz")

            source_files = [row for row in file_rows if row.get("language") == "python"]
            function_count = sum(row.get("kind") in {"function", "method", "nested_function"} for row in function_rows)
            class_count = sum(row.get("kind") == "class" for row in function_rows)
            coverage = {
                "source_files": len(file_rows), "python_files": len(source_files),
                "parsed_python_files": len(source_files) - len({x["path"] for x in parse_failures if x["path"].endswith(".py")}),
                "functions": function_count, "classes": class_count,
                "parse_failures": parse_failures[:200], "parse_failure_count": len(parse_failures),
                "truncated_at_limit": len(snapshot_files) >= settings.max_index_files,
            }
            manifest = {
                "schema": INDEX_SCHEMA, "project_id": project["project_id"],
                "project_path": project["path"], "project_name": project["name"],
                "index_id": index_id, "revision": revision, "built_at": utc_stamp(),
                "build_seconds": round(time.perf_counter() - started, 2),
                "tree_sha": repo.tree_sha(revision), "coverage": coverage,
                "dense": dense_manifest, "incremental": {
                    "changed_files": changed_paths, "reused_files": len(unchanged),
                    "previous_index": bool(previous),
                },
            }
            atomic_write_json(folder / "manifest.json", manifest)
            with self._lock:
                self._cache.pop(index_id, None)
            self._set_state(index_id, project["project_id"], "ready", 100, "ready", "Index is ready")
            self.event_sink(project["project_id"], "index.ready", {
                "project_id": project["project_id"], "index_id": index_id,
                "coverage": coverage, "dense": dense_manifest, "seconds": manifest["build_seconds"],
            })
        except BaseException as exc:
            message = f"{type(exc).__name__}: {exc}"
            self._set_state(index_id, project["project_id"], "error", 100, "error", message)
            self.event_sink(project["project_id"], "index.error", {"project_id": project["project_id"], "index_id": index_id, "error": message})
        finally:
            with self._lock:
                self._running.pop(index_id, None)

    def _build_dense(
        self, project_id: str, revision: dict, index_id: str, folder: Path,
        file_rows: list[dict], function_rows: list[dict], changed_paths: list[str], force: bool,
    ) -> dict:
        model_name = settings.resolved_dense_model()
        if not model_name:
            return {"requested": True, "available": False, "coverage": 0, "model": None,
                    "warning": "Dense assets are not configured; BM25 and structure remain available."}
        previous_file_paths: list[str] = []
        previous_file_vectors = np.zeros((0, 0), dtype=np.float32)
        previous_function_ids: list[str] = []
        previous_function_vectors = np.zeros((0, 0), dtype=np.float32)
        dense_path = folder / "dense.npz"
        if dense_path.exists() and not force:
            payload = np.load(dense_path, allow_pickle=False)
            previous_file_paths = payload["file_paths"].tolist()
            previous_file_vectors = payload["file_vectors"].astype(np.float32)
            previous_function_ids = payload["function_ids"].tolist()
            previous_function_vectors = payload["function_vectors"].astype(np.float32)
        old_file_vectors = dict(zip(previous_file_paths, previous_file_vectors)) if len(previous_file_paths) else {}
        old_function_vectors = dict(zip(previous_function_ids, previous_function_vectors)) if len(previous_function_ids) else {}
        changed = set(changed_paths)
        file_texts: list[str] = []
        file_paths: list[str] = []
        function_texts: list[str] = []
        function_ids: list[str] = []
        reusable_file_vectors: dict[str, np.ndarray] = {}
        reusable_function_vectors: dict[str, np.ndarray] = {}
        for row in file_rows:
            if row["path"] not in changed and row["path"] in old_file_vectors:
                reusable_file_vectors[row["path"]] = old_file_vectors[row["path"]]
            else:
                file_paths.append(row["path"])
                file_texts.append(row.get("dense_text") or f"File: {row['path']}")
        for row in function_rows:
            fid = row["function_id"]
            if row["path"] not in changed and fid in old_function_vectors:
                reusable_function_vectors[fid] = old_function_vectors[fid]
            else:
                function_ids.append(fid)
                text = "\n".join((
                    row.get("path", ""), row.get("qualified_name", ""), row.get("signature", ""),
                    row.get("docstring", ""), row.get("code", "")[:12000],
                ))
                function_texts.append(text)
        self._set_state(index_id, project_id, "indexing", 70, "dense", "Loading dense encoder")
        try:
            model = DenseEncoder.get(model_name)
            new_file_vectors = _encode(model, file_texts)
            self._set_state(index_id, project_id, "indexing", 82, "dense", f"Encoded {len(file_texts)} changed files")
            new_function_vectors = _encode(model, function_texts)
            self._set_state(index_id, project_id, "indexing", 94, "dense", f"Encoded {len(function_texts)} changed functions")
            all_files = [row["path"] for row in file_rows]
            file_dim = _dimension(new_file_vectors, reusable_file_vectors)
            all_file_vectors = _assemble_vectors(
                all_files, file_paths, new_file_vectors, reusable_file_vectors, file_dim,
            )
            all_functions = [row["function_id"] for row in function_rows]
            function_dim = _dimension(new_function_vectors, reusable_function_vectors)
            all_function_vectors = _assemble_vectors(
                all_functions, function_ids, new_function_vectors,
                reusable_function_vectors, function_dim,
            )
            temporary = folder / "dense.tmp.npz"
            np.savez_compressed(
                temporary, file_paths=np.asarray(all_files),
                file_vectors=all_file_vectors.astype(np.float32),
                function_ids=np.asarray(all_functions),
                function_vectors=all_function_vectors.astype(np.float32),
            )
            os.replace(temporary, dense_path)
            return {
                "requested": True, "available": bool(all_files or all_functions), "model": model_name,
                "files": len(all_files), "functions": len(all_functions),
                "coverage": round(1.0 if all_files or all_functions else 0.0, 4),
                "encoded_files": len(file_paths), "encoded_functions": len(function_ids),
                "reused_files": len(reusable_file_vectors), "reused_functions": len(reusable_function_vectors),
            }
        except BaseException as exc:
            return {
                "requested": True, "available": False, "model": model_name, "coverage": 0,
                "error": f"{type(exc).__name__}: {exc}",
                "warning": "Dense encoding failed; retrieval will use BM25 and structure.",
            }

    def _previous_records(self, folder: Path) -> dict | None:
        path = folder / "records.json.gz"
        if not path.exists():
            return None
        try:
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, json.JSONDecodeError):
            return None

    def _set_state(self, index_id: str, project_id: str, status: str, progress: int, stage: str, message: str) -> None:
        state = {
            "schema": INDEX_SCHEMA, "index_id": index_id, "project_id": project_id,
            "status": status, "progress": max(0, min(100, progress)), "stage": stage,
            "message": message, "updated_at": utc_stamp(),
        }
        with self._lock:
            self._states[index_id] = state
        folder = self.folder(project_id, index_id)
        atomic_write_json(folder / "status.json", state)
        if status == "indexing":
            self.event_sink(project_id, "index.progress", state)

    def _stale_reason(self, revision: dict, manifest: dict) -> str | None:
        stored = manifest.get("revision") or {}
        if revision["source_kind"] == "worktree":
            current = revision.get("status_fingerprint")
            if stored.get("status_fingerprint") != current:
                return "working tree changed since the index was built"
        elif stored.get("commit") != revision["commit"]:
            return "revision changed since the index was built"
        return None


def _file_record(project_id: str, revision: dict, path: str, sha: str, size: int, text: str, old: dict | None) -> tuple[dict, list[dict], list[dict]]:
    parsed: list[dict] = []
    failures: list[dict] = []
    imports: list[str] = []
    if path.endswith(".py"):
        try:
            imports = import_names(ast.parse(text, filename=path))
        except SyntaxError:
            imports = []
        records, failure = parse_python(
            text, repo=project_id, commit=revision.get("commit") or "WORKTREE", path=path,
            imports=imports,
        )
        for record in records:
            row = record.to_dict()
            row["source_kind"] = revision["source_kind"]
            row["revision_label"] = revision["requested"]
            row["terms"] = dict(Counter(tokenize("\n".join((
                row.get("path", ""), row.get("qualified_name", ""), row.get("signature", ""),
                row.get("docstring", ""), row.get("code", "")[:MAX_FUNCTION_CODE],
            )))))
            parsed.append(row)
        if failure:
            failures.append({"path": failure.path, "error": failure.error})
    tokens = dict(Counter(tokenize("\n".join((path, text[:200000])))))
    row = {
        "project_id": project_id, "path": path, "sha256": sha, "size": size,
        "language": _language(path), "line_count": text.count("\n") + (1 if text else 0),
        "terms": tokens, "token_count": sum(tokens.values()), "functions_count": len(parsed),
        "dense_text": f"File: {path}\n{text[:6000]}",
    }
    return row, parsed, failures


def build_graph_from_dicts(functions: list[dict]):
    from scripts.s23.code_index import FunctionRecord
    records = []
    for row in functions:
        values = {key: row.get(key) for key in FunctionRecord.__dataclass_fields__}
        records.append(FunctionRecord(**values))
    return build_graph(records)


def _encode(model, texts: list[str]) -> np.ndarray:
    if not texts:
        return np.zeros((0, 0), dtype=np.float32)
    vectors = model.encode(
        texts, batch_size=settings.dense_batch_size, normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    )
    return np.asarray(vectors, dtype=np.float32)


def _dimension(new_vectors: np.ndarray, reusable: dict[str, np.ndarray]) -> int:
    if new_vectors.size:
        return int(new_vectors.shape[1])
    if reusable:
        return int(next(iter(reusable.values())).shape[0])
    return 0


def _assemble_vectors(
    all_keys: list[str], new_keys: list[str], new_vectors: np.ndarray,
    reusable: dict[str, np.ndarray], dimension: int,
) -> np.ndarray:
    if not all_keys:
        return np.zeros((0, dimension), dtype=np.float32)
    new_map = {key: index for index, key in enumerate(new_keys)}
    output = np.zeros((len(all_keys), dimension), dtype=np.float32)
    for index, key in enumerate(all_keys):
        if key in reusable:
            output[index] = reusable[key]
        elif key in new_map:
            output[index] = new_vectors[new_map[key]]
    return output


class IndexNotReady(RuntimeError):
    pass


index_manager = IndexManager()
