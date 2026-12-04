"""Encode Stage 2.3 version-scoped documents without changing the shared cache."""

from __future__ import annotations

import argparse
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work-root", default="/home/three/ir-work/s23")
    ap.add_argument("--tasks", default="/home/three/ir-work/s23/tasks.json")
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    work = Path(args.work_root)
    tasks = json.loads(Path(args.tasks).read_text())
    if args.qids:
        wanted = set(args.qids)
        tasks = [task for task in tasks if task["qid"] in wanted]
        unknown = wanted - {task["qid"] for task in tasks}
        if unknown:
            raise SystemExit(f"unknown prepared qids: {sorted(unknown)}")
    from sentence_transformers import SentenceTransformer

    started = time.time()
    model = SentenceTransformer(MODEL, trust_remote_code=True, device="cpu")
    model.max_seq_length = SEQ_LEN
    model.eval()
    load_seconds = time.time() - started
    for task in tasks:
        qid = task["qid"]
        root = Path(task["source_tree"])
        output = work / "dense" / qid
        ids_path = output / "docs_ids.json"
        matrix_path = output / "docs_seq256_path1.npy"
        if not args.force and ids_path.exists() and matrix_path.exists():
            print(json.dumps({"qid": qid, "status": "reused"}), flush=True)
            continue
        docs = []
        for path in sorted(root.rglob("*")):
            if not path.is_file() or ".git" in path.parts:
                continue
            rel = path.relative_to(root).as_posix()
            text = path.read_text(encoding="utf-8", errors="replace")
            docs.append((f"{task['repo']}:{task['base_commit']}:{rel}",
                         f"# file: {rel}\n{text}"))
        docs.sort()
        total_docs = len(docs)
        done_docs = 0
        progress_path = output / "progress.json"
        def progress(status: str) -> None:
            write_json(progress_path, {"qid": qid, "status": status,
                                      "documents_done": done_docs, "documents_total": total_docs,
                                      "updated_epoch": time.time()})
        progress("encoding")
        batch_started = time.time()
        batches = []
        for start in range(0, total_docs, args.batch_size):
            batch = docs[start:start + args.batch_size]
            vectors = model.encode([doc[1] for doc in batch], batch_size=args.batch_size,
                                   normalize_embeddings=True, convert_to_numpy=True,
                                   show_progress_bar=False)
            batches.append(vectors.astype(np.float16))
            done_docs += len(batch)
            if start == 0 or done_docs == total_docs or done_docs % (args.batch_size * 16) == 0:
                progress("encoding")
        matrix = np.concatenate(batches, axis=0) if batches else np.empty((0, 768), dtype=np.float16)
        output.mkdir(parents=True, exist_ok=True)
        temporary = output / "docs_seq256_path1.tmp.npy"
        np.save(temporary, matrix, allow_pickle=False)
        os.replace(temporary, matrix_path)
        ids = [doc[0] for doc in docs]
        write_json(ids_path, {"count": len(ids), "ids": ids})
        manifest = {
            "qid": qid, "repo": task["repo"], "commit": task["base_commit"],
            "documents": len(docs), "shape": list(matrix.shape), "dtype": str(matrix.dtype),
            "model": MODEL, "sequence_length": SEQ_LEN, "batch_size": args.batch_size,
            "model_load_seconds": round(load_seconds, 3),
            "encode_seconds": round(time.time() - batch_started, 3),
            "ids_sha256": hashlib.sha256(ids_path.read_bytes()).hexdigest(),
            "matrix_sha256": hashlib.sha256(matrix_path.read_bytes()).hexdigest(),
        }
        write_json(output / "manifest.json", manifest)
        progress("complete")
        print(json.dumps(manifest, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
