"""Measure the effect of the official 1024-token window on a few snapshots.

Encodes only the files of the given snapshots at `--seq-len` (default 1024, the
official default) and ranks them per query, so it can be compared with the 256-token
pool run on exactly the same files.
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from scripts.locagent.structural_retrieval import load_qrels  # noqa: E402

QUERY_PREFIX = "Represent this query for searching relevant code: "


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--queries-parquet", type=Path, required=True)
    parser.add_argument("--qids", nargs="+", required=True)
    parser.add_argument("--seq-len", type=int, default=1024)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--threads", type=int, default=20)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(args.threads)
    model = SentenceTransformer(args.model_path, trust_remote_code=True, device="cpu")
    model.max_seq_length = args.seq_len
    model.eval()

    manifest = json.loads(args.manifest.read_text())
    by_query = {qid: info for info in manifest.values() for qid in info["query_ids"]}
    queries = {str(r["id"]): str(r["text"]) for r in pq.read_table(args.queries_parquet).to_pylist()}
    qrels = load_qrels(args.dataset_dir)

    records = []
    for qid in args.qids:
        info = by_query.get(qid)
        if info is None:
            print(f"skip {qid}: no snapshot")
            continue
        root = Path(info["root"])
        files = sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())
        started = time.perf_counter()
        texts = [f"# file: {f}\n{(root / f).read_text(errors='replace')}" for f in files]
        doc_vecs = model.encode(
            texts, batch_size=args.batch_size, normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False,
        ).astype(np.float32)
        encode_seconds = time.perf_counter() - started
        q_vec = model.encode(
            [QUERY_PREFIX + queries[qid]], normalize_embeddings=True, convert_to_numpy=True
        )[0].astype(np.float32)
        scores = doc_vecs @ q_vec
        order = np.argsort(-scores)
        ids = [f"{info['repo']}:{info['commit']}:{files[i]}" for i in order]
        relevant = qrels.get(qid, set())
        metrics = evaluate_ranked(ids[:10], relevant, (1, 5, 10))
        metrics["recall_at_100"] = evaluate_ranked(ids[:100], relevant, (100,))["recall_at_100"]
        records.append(
            {
                "query_id": qid,
                "seq_len": args.seq_len,
                "files": len(files),
                "encode_seconds": encode_seconds,
                "docs_per_second": len(files) / encode_seconds,
                "ranks": {g: (ids.index(g) + 1 if g in ids else None) for g in sorted(relevant)},
                "metrics": metrics,
            }
        )
        print(f"{qid} files={len(files)} r@10={metrics['recall_at_10']:.3f} {encode_seconds:.1f}s", flush=True)

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    aggregate = {
        "method": f"swerank_embed_small_cosine_seq{args.seq_len}",
        "queries": len(records),
        "aggregate_metrics": {k: sum(r["metrics"][k] for r in records) / len(records) for k in keys},
        "docs_per_second": sum(r["docs_per_second"] for r in records) / len(records),
        "peak_rss_gb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, **aggregate}, ensure_ascii=False) + "\n")
    print(json.dumps(aggregate, indent=2))


if __name__ == "__main__":
    main()
