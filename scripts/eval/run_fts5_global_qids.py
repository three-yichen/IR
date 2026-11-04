"""Run the archived FTS5 BM25 index for an explicit query list (global 58k pool)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from run_swebench_fts5 import bm25_top_k, fts_query  # noqa: E402
from scripts.locagent.structural_retrieval import load_qrels  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--queries-parquet", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--qids-file", type=Path, default=None)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args()
    if args.qids_file is not None:
        args.qids = json.loads(args.qids_file.read_text())

    import pyarrow.parquet as pq

    rows = pq.read_table(args.queries_parquet).to_pylist()
    if args.qids:
        wanted = set(args.qids)
        rows = [r for r in rows if str(r["id"]) in wanted]
    if args.query_count:
        rows = rows[: args.query_count]
    qrels = load_qrels(args.dataset_dir)

    connection = sqlite3.connect(f"file:{args.database}?mode=ro", uri=True)
    connection.execute("PRAGMA cache_size=-262144")
    records = []
    for query in rows:
        qid = str(query["id"])
        started = time.perf_counter()
        hits = bm25_top_k(connection, fts_query(str(query["text"])), max(args.top_k, 100))
        seconds = time.perf_counter() - started
        ranked = [
            {"rank": i, "doc_id": str(doc_id), "path": str(path), "score": -float(score)}
            for i, (doc_id, path, score) in enumerate(hits, start=1)
        ]
        ids = [r["doc_id"] for r in ranked]
        relevant = qrels.get(qid, set())
        metrics = evaluate_ranked(ids[: args.top_k], relevant, (1, 5, 10))
        metrics["recall_at_100"] = evaluate_ranked(ids[:100], relevant, (100,))["recall_at_100"]
        metrics["mrr_at_10"] = evaluate_ranked(ids[:10], relevant, (10,))["mrr_at_10"]
        metrics["ndcg_at_5"] = evaluate_ranked(ids[:5], relevant, (5,))["ndcg_at_5"]
        metrics["ndcg_at_10"] = evaluate_ranked(ids[:10], relevant, (10,))["ndcg_at_10"]
        records.append(
            {
                "query_id": qid,
                "method": "sqlite_fts5_bm25_global",
                "candidate_scope": "all_corpus_documents",
                "ranked_items": ranked[: args.top_k],
                "relevant_doc_ids": sorted(relevant),
                "ranks": {g: (ids.index(g) + 1 if g in ids else None) for g in sorted(relevant)},
                "metrics": metrics,
                "seconds": seconds,
            }
        )
        print(f"{qid} r@10={metrics['recall_at_10']:.3f} {seconds:.1f}s", flush=True)

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    aggregate = {
        "method": "sqlite_fts5_bm25_global",
        "queries": len(records),
        "aggregate_metrics": {k: sum(r["metrics"][k] for r in records) / len(records) for k in keys},
        "mean_seconds": sum(r["seconds"] for r in records) / len(records),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, **aggregate}, ensure_ascii=False) + "\n")
    print(json.dumps(aggregate, indent=2))


if __name__ == "__main__":
    main()
