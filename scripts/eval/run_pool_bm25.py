"""BM25 over exactly the per-query repository snapshot used by the structural runs.

Purpose: give SWERank, LocAgent-style structural search and BM25 the identical
candidate set (the files of the issue's repo at its base commit) and identical
tokenisation, so Recall/Hit/MRR/nDCG are directly comparable.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from scripts.locagent.structural_retrieval import BM25, list_snapshot_files, load_qrels, load_queries, tokenize  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args()

    manifest = json.loads((args.repos_dir / "manifest.json").read_text())
    by_query = {qid: commit for commit, info in manifest.items() for qid in info["query_ids"]}
    queries = load_queries(args.dataset_dir, args.qids, args.query_count)
    qrels = load_qrels(args.dataset_dir)

    cache: dict[str, tuple[list[str], BM25]] = {}
    records = []
    for query in queries:
        qid = str(query["id"])
        commit = by_query.get(qid)
        if commit is None:
            continue
        started = time.perf_counter()
        if commit not in cache:
            root = Path(manifest[commit]["root"])
            files = list_snapshot_files(root)
            docs = [tokenize(f"{f}\n{(root / f).read_text(errors='replace')}") for f in files]
            cache[commit] = (files, BM25(docs))
        files, index = cache[commit]
        scores = index.scores(tokenize(str(query["text"])))
        order = sorted(range(len(files)), key=lambda i: (-scores.get(i, 0.0), files[i]))
        ranked = [
            {
                "rank": rank,
                "doc_id": f"{manifest[commit]['repo']}:{manifest[commit]['commit']}:{files[i]}",
                "path": files[i],
                "score": scores.get(i, 0.0),
            }
            for rank, i in enumerate(order, start=1)
        ]
        relevant = qrels.get(qid, set())
        ids = [r["doc_id"] for r in ranked]
        metrics = evaluate_ranked(ids[: args.top_k], relevant, (1, 5, 10))
        metrics["recall_at_100"] = evaluate_ranked(ids[:100], relevant, (100,))["recall_at_100"]
        records.append(
            {
                "query_id": qid,
                "method": "bm25_pool_restricted",
                "candidate_scope": "repo_snapshot_at_base_commit",
                "candidate_files": len(files),
                "ranked_items": ranked[: args.top_k],
                "relevant_doc_ids": sorted(relevant),
                "ranks": {g: (ids.index(g) + 1 if g in ids else None) for g in sorted(relevant)},
                "metrics": {**metrics, "mrr_at_10": evaluate_ranked(ids[:10], relevant, (10,))["mrr_at_10"],
                            "ndcg_at_10": evaluate_ranked(ids[:10], relevant, (10,))["ndcg_at_10"],
                            "ndcg_at_5": evaluate_ranked(ids[:5], relevant, (5,))["ndcg_at_5"],
                            "hit_at_1": evaluate_ranked(ids[:1], relevant, (1,))["hit_at_1"],
                            "hit_at_5": evaluate_ranked(ids[:5], relevant, (5,))["hit_at_5"],
                            "hit_at_10": evaluate_ranked(ids[:10], relevant, (10,))["hit_at_10"]},
                "seconds": time.perf_counter() - started,
            }
        )
        print(f"{qid} pool={len(files)} r@10={metrics['recall_at_10']:.3f}", flush=True)

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    aggregate = {
        "method": "bm25_pool_restricted",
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
