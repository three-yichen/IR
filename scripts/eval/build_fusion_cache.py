"""Cache BM25 and dense top-N rankings for fusion development/evaluation."""

from __future__ import annotations

import argparse
import json
import resource
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "scripts"))

from app import evidence as ev_mod  # noqa: E402
from app.index import DATASET, WORK, DenseStore  # noqa: E402
from app.search import Encoder  # noqa: E402
from run_swebench_fts5 import bm25_top_k, fts_query  # noqa: E402

QUERIES = DATASET / "queries/queries-00000-of-00001.parquet"
FTS5 = WORK / "results/swebench_fts5.sqlite"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qids-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--depth", type=int, default=200)
    args = parser.parse_args()

    qids = set(json.loads(args.qids_file.read_text(encoding="utf-8-sig")))
    queries = sorted(
        (r for r in pq.read_table(QUERIES).to_pylist() if str(r["id"]) in qids),
        key=lambda r: str(r["id"]),
    )
    store = DenseStore.get()
    if not store.available or not FTS5.exists():
        raise SystemExit("missing dense matrix or FTS5 index")
    matrix, ids = store.matrix, store.ids
    conn = sqlite3.connect(f"file:{FTS5}?mode=ro", uri=True)
    conn.execute("PRAGMA cache_size=-262144")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for query in queries:
            qid = str(query["id"])
            text = str(query["text"])
            ev = ev_mod.extract(text)
            t0 = time.perf_counter()
            hits = bm25_top_k(conn, fts_query(text), args.depth)
            bm25 = [(str(doc_id), -float(score)) for doc_id, _path, score in hits]
            t_bm25 = time.perf_counter()
            loaded = Encoder.is_loaded()
            qvec = Encoder.encode_query(text)
            t_encode = time.perf_counter()
            scores = np.empty(len(ids), dtype=np.float32)
            for start in range(0, len(ids), 16384):
                block = np.asarray(matrix[start : start + 16384], dtype=np.float32) @ qvec
                scores[start : start + len(block)] = block
            k = min(args.depth, len(ids))
            top = np.argpartition(-scores, k - 1)[:k]
            top = top[np.argsort(-scores[top])]
            dense = [(ids[i], float(scores[i])) for i in top]
            t_dense = time.perf_counter()
            record = {
                "query_id": qid,
                "repo": str(query.get("repo", qid.rsplit("-", 1)[0])),
                "evidence": ev.to_dict(),
                "bm25": bm25,
                "dense": dense,
                "timing": {
                    "bm25_s": round(t_bm25 - t0, 4),
                    "dense_encode_s": round(t_encode - t_bm25, 4),
                    "encoder_load_s": round(Encoder.load_seconds, 4) if not loaded else 0.0,
                    "dense_score_s": round(t_dense - t_encode, 4),
                    "total_s": round(t_dense - t0, 4),
                },
            }
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            print(
                f"{qid} bm25={record['timing']['bm25_s']:.2f}s "
                f"dense={record['timing']['dense_score_s']:.2f}s",
                flush=True,
            )
    meta = {
        "queries": len(queries),
        "depth": args.depth,
        "dense_documents": len(ids),
        "peak_rss_gb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024, 3),
    }
    args.output.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
