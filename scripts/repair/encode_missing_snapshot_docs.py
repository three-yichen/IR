"""Incrementally append missing dense vectors for one version snapshot.

The historical corpus does not contain every file visible in every Git commit.
Rather than re-encoding the full repository archive, this tool loads the exact
files from the verified version view and appends only the document ids that the
existing DenseStore cannot resolve. Existing vector row positions are preserved.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import MODEL, WORK, read_json  # noqa: E402

SEQ_LEN = 256


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def snapshot_key(manifest: dict, qid: str) -> str:
    matches = [key for key, info in manifest.items() if qid in info.get("query_ids", [])]
    if len(matches) != 1:
        raise RuntimeError(f"expected one feedback snapshot for {qid}, found {len(matches)}")
    return matches[0]


def write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", required=True)
    ap.add_argument("--app-work", default=os.environ.get("IR_APP_WORK", "/home/three/ir-work"))
    ap.add_argument("--record", default=str(ROOT / "results/eval/stage2_2b_dense_incremental.json"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    app_work = Path(args.app_work)
    os.environ["IR_WORK"] = str(app_work)
    from app.index import SnapshotIndex  # noqa: E402

    manifest = read_json(WORK / "repos/manifest.json")
    key = snapshot_key(manifest, args.qid)
    index = SnapshotIndex(key, manifest[key], scope="version")
    missing = [(path, f"{index.repo}:{index.commit}:{path}")
               for path, doc_id in zip(index.files, index.doc_ids) if doc_id is None]
    if not missing:
        print(json.dumps({"qid": args.qid, "status": "no_missing_documents"}, ensure_ascii=False))
        return

    cache = app_work / "cache/swerank"
    ids_path = cache / "docs_ids.json"
    matrix_path = cache / "docs_seq256_path1.npy"
    payload = read_json(ids_path)
    ids = payload.get("ids", [])
    existing = set(ids)
    new_docs = [(path, doc_id) for path, doc_id in missing if doc_id not in existing]
    if len(new_docs) != len(missing):
        duplicate = sorted(path for path, doc_id in missing if doc_id in existing)
        raise RuntimeError(f"missing-view ids unexpectedly exist in cache: {duplicate[:5]}")

    summary = {
        "qid": args.qid,
        "snapshot_key": key,
        "repo": index.repo,
        "commit": index.commit,
        "scope": index.scope,
        "view_source": (index.view or {}).get("source"),
        "view_verified": (index.view or {}).get("verified"),
        "snapshot_files": len(index.files),
        "previously_embedded": len(index.files) - len(missing),
        "missing_documents": len(missing),
        "existing_cache_documents": len(ids),
        "missing_paths": [path for path, _ in missing],
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if args.dry_run:
        summary["status"] = "dry_run"
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return

    from sentence_transformers import SentenceTransformer

    old_matrix = np.load(matrix_path, mmap_mode="r")
    if old_matrix.shape[0] != len(ids):
        raise RuntimeError("dense id count and matrix row count differ before append")
    started = time.time()
    model = SentenceTransformer(MODEL, trust_remote_code=True, device="cpu")
    model.max_seq_length = SEQ_LEN
    model.eval()
    texts = [f"# file: {path}\n{index.read(path)}" for path, _ in new_docs]
    vectors = model.encode(texts, batch_size=16, normalize_embeddings=True,
                           convert_to_numpy=True, show_progress_bar=False).astype(np.float16)
    if vectors.shape != (len(new_docs), old_matrix.shape[1]):
        raise RuntimeError(f"unexpected embedding shape: {vectors.shape}")

    combined = np.concatenate((np.asarray(old_matrix, dtype=np.float16), vectors), axis=0)
    matrix_tmp = matrix_path.with_name(matrix_path.name + ".tmp.npy")
    np.save(matrix_tmp, combined, allow_pickle=False)
    # Matrix first keeps the old id table valid if the process stops at any point.
    os.replace(matrix_tmp, matrix_path)

    new_ids = ids + [doc_id for _, doc_id in new_docs]
    write_json_atomic(ids_path, {"count": len(new_ids), "ids": new_ids})
    summary.update({
        "status": "updated",
        "appended_documents": len(new_docs),
        "cache_documents_after": len(new_ids),
        "matrix_shape": list(combined.shape),
        "matrix_sha256": file_sha256(matrix_path),
        "ids_sha256": file_sha256(ids_path),
        "seconds": round(time.time() - started, 2),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    })
    record_path = Path(args.record)
    previous = read_json(record_path) if record_path.exists() else {"runs": []}
    previous.setdefault("runs", []).append(summary)
    write_json_atomic(record_path, previous)
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
