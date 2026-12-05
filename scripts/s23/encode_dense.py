"""Encode Stage 2.3 version-scoped documents without changing the shared cache."""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np

MODEL = "/home/three/ir-work/models/SweRankEmbed-Small"
SEQ_LEN = 256


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def load_documents(root: Path, task: dict) -> list[tuple[str, str]]:
    """Return every regular source file, or fail instead of caching an empty corpus."""
    if not root.is_dir():
        raise RuntimeError(f"source tree does not exist for {task['qid']}: {root}")
    docs = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        docs.append((f"{task['repo']}:{task['base_commit']}:{rel}",
                     f"# file: {rel}\n{text}"))
    docs.sort()
    if not docs:
        raise RuntimeError(f"source tree has no regular files for {task['qid']}: {root}")
    return docs


def document_key(repo: str, commit: str, relative_path: str) -> str:
    """Build the historical cache id while accepting abbreviated commit prefixes."""
    return f"{repo}:{commit}:{relative_path}"


def shared_rows_for_task(ids: list[str], task: dict) -> dict[str, int]:
    """Match a full commit against shared ids whose commit is its exact prefix."""
    repo = task["repo"]
    commit = task["base_commit"]
    prefix = f"{repo}:"
    result = {}
    for row, doc_id in enumerate(ids):
        if not doc_id.startswith(prefix):
            continue
        _repo, shared_commit, path = doc_id.split(":", 2)
        if commit.startswith(shared_commit):
            result[document_key(repo, commit, path)] = row
    return result


def load_shared_documents(shared_root: Path, task: dict) -> dict[str, tuple[str, str]]:
    """Load verified shared vectors keyed by this task's full commit."""
    ids_path = shared_root / "docs_ids.json"
    matrix_path = shared_root / "docs_seq256_path1.npy"
    if not ids_path.is_file() or not matrix_path.is_file():
        return {}
    payload = json.loads(ids_path.read_text())
    ids = payload.get("ids", [])
    matrix = np.load(matrix_path, mmap_mode="r")
    if len(ids) != matrix.shape[0]:
        raise RuntimeError(f"shared Dense cache ids={len(ids)} shape={matrix.shape}")
    rows = shared_rows_for_task(ids, task)
    return {doc_id: (doc_id, row) for doc_id, row in rows.items()}


def encode_missing(model: object, docs: list[tuple[str, str]], batch_size: int,
                   progress: object | None = None,
                   batches_out: list[np.ndarray] | None = None,
                   max_chars: int = 30000,
                   encode_batch_size: int = 32) -> np.ndarray:
    """Encode only missing documents, preserving deterministic document order."""
    batches = []
    done = 0
    batch_size = max(1, batch_size)
    for start in range(0, len(docs), batch_size):
        batch = docs[start:start + batch_size]
        vectors = model.encode([doc[1][:max_chars] for doc in batch],
                               batch_size=min(encode_batch_size, len(batch)),
                               normalize_embeddings=True, convert_to_numpy=True,
                               show_progress_bar=False)
        batches.append(vectors.astype(np.float16))
        if batches_out is not None:
            batches_out.append(batches[-1])
        done += len(batch)
        if progress is not None:
            progress(done, batches)
    return np.concatenate(batches, axis=0) if batches else np.empty((0, 768), dtype=np.float16)


def reusable_partial(output: Path, missing_docs: list[tuple[str, str]]) -> tuple[int, np.ndarray | None]:
    """Return a prefix count only when partial ids exactly match the pending list."""
    ids_path = output / "missing_ids.partial.json"
    matrix_path = output / "missing_vectors.partial.npy"
    if not ids_path.is_file() or not matrix_path.is_file():
        return 0, None
    try:
        ids = json.loads(ids_path.read_text())["ids"]
        matrix = np.load(matrix_path, mmap_mode="r")
    except (OSError, KeyError, ValueError, json.JSONDecodeError):
        return 0, None
    expected = [doc_id for doc_id, _ in missing_docs]
    if ids != expected or matrix.ndim != 2 or matrix.shape[0] > len(expected):
        return 0, None
    return matrix.shape[0], matrix


def reusable_manifest(path: Path, task: dict, expected_documents: int | None = None) -> bool:
    if not path.is_file():
        return False
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if manifest.get("qid") != task["qid"] or manifest.get("repo") != task["repo"] \
            or manifest.get("commit") != task["base_commit"]:
        return False
    documents = manifest.get("documents")
    shape = manifest.get("shape")
    if not isinstance(documents, int) or documents <= 0:
        return False
    if expected_documents is not None and documents != expected_documents:
        return False
    return isinstance(shape, list) and len(shape) == 2 and shape[0] == documents and shape[1] > 0


def manifest_reusable_for_tree(path: Path, task: dict,
                               expected_documents: int) -> bool:
    """Reject caches created for a different materialized source tree."""
    if not reusable_manifest(path, task, expected_documents):
        return False
    manifest = json.loads(path.read_text(encoding="utf-8"))
    expected_tree = task.get("expected_tree")
    return not expected_tree or manifest.get("source_tree") == expected_tree


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-root", default="/home/three/ir-work/s23")
    ap.add_argument("--tasks", default="/home/three/ir-work/s23/tasks.json")
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--encode-batch-size", type=int, default=32)
    ap.add_argument("--max-chars", type=int, default=30000)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--shared-root", default="/home/three/ir-work/cache/swerank")
    ap.add_argument("--max-documents", type=int, default=100000,
                    help="safety bound against accidentally loading a full corpus")
    args = ap.parse_args()
    work = Path(args.work_root)
    tasks = json.loads(Path(args.tasks).read_text())
    if args.qids:
        wanted = set(args.qids)
        tasks = [task for task in tasks if task["qid"] in wanted]
        unknown = wanted - {task["qid"] for task in tasks}
        if unknown:
            raise SystemExit(f"unknown prepared qids: {sorted(unknown)}")
    # This runtime contains an older pinned SWE-bench site directory on PYTHONPATH.
    # Never let it shadow the encoder environment's compatible huggingface-hub.
    os.environ.pop("PYTHONPATH", None)
    from sentence_transformers import SentenceTransformer

    started = time.time()
    model = SentenceTransformer(MODEL, trust_remote_code=True, device="cpu")
    model.max_seq_length = SEQ_LEN
    model.encode_kwargs = {"batch_size": max(1, args.encode_batch_size)}
    # Bound per-batch padding and memory. The model still receives the full
    # configured 256-token window for each document.
    model.eval()
    load_seconds = time.time() - started
    shared_ids = json.loads((Path(args.shared_root) / "docs_ids.json").read_text())["ids"]
    shared_matrix = np.load(Path(args.shared_root) / "docs_seq256_path1.npy", mmap_mode="r")
    for task in tasks:
        qid = task["qid"]
        root = Path(task["source_tree"])
        output = work / "dense" / qid
        ids_path = output / "docs_ids.json"
        matrix_path = output / "docs_seq256_path1.npy"
        manifest_path = output / "manifest.json"
        if not args.force and ids_path.exists() and matrix_path.exists() \
                and manifest_reusable_for_tree(
                    manifest_path, task, sum(1 for path in root.rglob("*")
                                             if path.is_file() and ".git" not in path.parts)):
            print(json.dumps({"qid": qid, "status": "reused"}), flush=True)
            continue
        docs = load_documents(root, task)
        if not docs:
            raise ValueError(f"case {qid} has no Dense documents")
        if len(docs) > args.max_documents:
            raise ValueError(f"case {qid} has {len(docs)} documents, exceeding "
                             f"--max-documents={args.max_documents}")
        wanted = {doc_id for doc_id, _ in docs}
        rows = shared_rows_for_task(shared_ids, task)
        reused = [index for doc_id, index in rows.items() if doc_id in wanted]
        missing_docs = [(doc_id, text) for doc_id, text in docs
                        if doc_id not in {shared_ids[i] for i in reused}]
        partial_count, partial_matrix = reusable_partial(output, missing_docs)
        if partial_count:
            missing_docs = missing_docs[partial_count:]
        total_docs = len(docs)
        done_docs = 0
        progress_path = output / "progress.json"
        def progress(status: str) -> None:
            write_json(progress_path, {"qid": qid, "status": status,
                                      "documents_done": done_docs, "documents_total": total_docs,
                                      "updated_epoch": time.time()})
        progress("encoding")
        batch_started = time.time()
        def persist_partial(batches: list[np.ndarray]) -> None:
            output.mkdir(parents=True, exist_ok=True)
            np.save(output / "missing_vectors.partial.npy",
                    np.concatenate(batches, axis=0), allow_pickle=False)
            write_json(output / "missing_ids.partial.json", {
                "count": sum(len(batch) for batch in batches),
                "ids": [doc_id for doc_id, _ in docs if doc_id not in {
                    shared_ids[i] for i in reused}],
            })

        def advance(done: int, encoded: list[np.ndarray]) -> None:
            nonlocal done_docs
            done_docs = done
            if encoded:
                current = (np.concatenate([np.asarray(partial_matrix, dtype=np.float16),
                                           np.concatenate(encoded, axis=0)], axis=0)
                           if partial_count else np.concatenate(encoded, axis=0))
                output.mkdir(parents=True, exist_ok=True)
                np.save(output / "missing_vectors.partial.npy", current, allow_pickle=False)
                write_json(output / "missing_ids.partial.json", {
                    "count": current.shape[0],
                    "ids": [doc_id for doc_id, _ in docs if doc_id not in {
                        shared_ids[i] for i in reused}],
                })
            if done == len(missing_docs) or done % (args.batch_size * 16) == 0:
                progress("encoding")

        # Persist each encoded batch so a WSL/session interruption does not
        # discard completed vectors. The final matrix is written atomically.
        partial_batches: list[np.ndarray] = []
        new_matrix = encode_missing(model, missing_docs, args.batch_size, advance,
                                    partial_batches, args.max_chars, args.encode_batch_size)
        all_new = (np.concatenate([np.asarray(partial_matrix, dtype=np.float16), new_matrix],
                                  axis=0) if partial_count else new_matrix)
        if partial_batches or partial_count:
            output.mkdir(parents=True, exist_ok=True)
            np.save(output / "missing_vectors.partial.npy", all_new, allow_pickle=False)
            write_json(output / "missing_ids.partial.json", {
                "count": all_new.shape[0],
                "ids": [doc_id for doc_id, _ in docs if doc_id not in {
                    shared_ids[i] for i in reused}],
            })
        by_id = {doc_id: vector for doc_id, vector in zip(
            [doc_id for doc_id, _ in docs if doc_id not in {
                shared_ids[i] for i in reused}], all_new)}
        for row in reused:
            by_id[shared_ids[row]] = np.asarray(shared_matrix[row], dtype=np.float16)
        matrix = np.empty((len(docs), by_id[docs[0][0]].shape[0]), dtype=np.float16)
        for row, (doc_id, _text) in enumerate(docs):
            matrix[row] = by_id[doc_id]
        del by_id, all_new, new_matrix
        gc.collect()
        output.mkdir(parents=True, exist_ok=True)
        temporary = output / "docs_seq256_path1.tmp.npy"
        np.save(temporary, matrix, allow_pickle=False)
        os.replace(temporary, matrix_path)
        ids = [doc[0] for doc in docs]
        write_json(ids_path, {"count": len(ids), "ids": ids})
        manifest = {
            "qid": qid, "repo": task["repo"], "commit": task["base_commit"],
            "source_tree": task.get("expected_tree"),
            "documents": len(docs), "shape": list(matrix.shape), "dtype": str(matrix.dtype),
            "shared_reused_documents": len(reused),
            "newly_encoded_documents": len(missing_docs),
            "model": MODEL, "sequence_length": SEQ_LEN, "batch_size": args.batch_size,
            "model_load_seconds": round(load_seconds, 3),
            "encode_seconds": round(time.time() - batch_started, 3),
            "ids_sha256": hashlib.sha256(ids_path.read_bytes()).hexdigest(),
            "matrix_sha256": hashlib.sha256(matrix_path.read_bytes()).hexdigest(),
        }
        write_json(manifest_path, manifest)
        progress("complete")
        print(json.dumps(manifest, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
