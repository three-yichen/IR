"""Unified evaluation of every search-app method on SWEbenchCodeRetrieval.

The app and the evaluator share one code path: each query goes through
app.search.run with the same arguments the HTTP API uses. Gold paths are read only
after the ranking exists, and are compared at path level because a base-commit view
holds exactly one version of each path; a corpus document id would reward or punish
an inherited copy for the commit prefix it happens to carry.

Two scopes are reported side by side:

  version  the reconstructed base-commit tree (app.versions)
  commit   the raw exported snapshot, i.e. only the files stored under the base
           commit, matching the historical protocol

Usage:

    python scripts/eval/evaluate_app_methods.py \
        --qids results/adaptive/qids_version_22.json \
        --scopes version,commit \
        --output results/eval/app_methods_22.jsonl \
        --summary results/eval/app_methods_22.summary.json
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app.index import DATASET, SnapshotIndex, load_manifest  # noqa: E402
from app.search import METHODS  # noqa: E402
from app.search import run as run_search  # noqa: E402
from ir_tool.evaluation import evaluate_ranked  # noqa: E402

METRICS = ("recall_at_1", "recall_at_5", "recall_at_10", "mrr_at_10", "ndcg_at_10")


def load_queries() -> dict[str, str]:
    table = pq.read_table(DATASET / "queries/queries-00000-of-00001.parquet")
    return {str(row["id"]): str(row["text"]) for row in table.to_pylist()}


def load_qrels() -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for part in sorted((DATASET / "data").glob("*.parquet")):
        for row in pq.read_table(part).to_pylist():
            if float(row["score"]) > 0:
                out[str(row["query-id"])].add(str(row["corpus-id"]))
    return out


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--qids", type=Path, default=PROJECT / "results/adaptive/qids_version_22.json")
    parser.add_argument("--methods", default=",".join(METHODS))
    parser.add_argument("--scopes", default="version,commit")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--expand-budget", type=int, default=10)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument(
        "--all-snapshots",
        action="store_true",
        help="evaluate every query that has an indexed snapshot instead of --qids",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    methods = [m for m in args.methods.split(",") if m]
    scopes = [s for s in args.scopes.split(",") if s]
    for method in methods:
        if method not in METHODS:
            raise SystemExit(f"unknown method {method}")

    query_ids = json.loads(args.qids.read_text())
    if args.limit:
        query_ids = query_ids[: args.limit]
    texts = load_queries()
    qrels = load_qrels()
    manifest = load_manifest()
    by_query = {qid: key for key, info in manifest.items() for qid in info.get("query_ids", [])}
    if args.all_snapshots:
        query_ids = sorted(by_query)
        if args.limit:
            query_ids = query_ids[: args.limit]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    records: list[dict] = []
    with args.output.open("w", encoding="utf-8") as fh:
        for scope in scopes:
            for qid in query_ids:
                key = by_query.get(qid)
                if key is None or qid not in texts:
                    print(f"skip {qid}: no snapshot or query text", flush=True)
                    continue
                gold = qrels.get(qid, set())
                gold_paths = sorted({doc.split(":", 2)[2] for doc in gold})
                index = SnapshotIndex.get(key, scope=scope)
                present = set(index.files) & set(gold_paths)
                dense_files = len(index.dense_rows()[1])
                view = getattr(index, "view", None) or {}
                for method in methods:
                    started = time.perf_counter()
                    result = run_search(
                        index,
                        texts[qid],
                        method=method,
                        top_k=args.top_k,
                        expand=True,
                        expand_budget=args.expand_budget,
                    )
                    seconds = time.perf_counter() - started
                    ranked = [item["path"] for item in result["ranked"]]
                    expanded = [item["path"] for item in result["expanded"]]
                    metrics = evaluate_ranked(ranked, gold_paths, (1, 5, 10))
                    first_gold = next(
                        (rank for rank, path in enumerate(ranked, start=1) if path in set(gold_paths)),
                        None,
                    )
                    two_tier = set(ranked) | set(expanded)
                    record = {
                        "query_id": qid,
                        "repo": index.repo,
                        "commit": index.commit,
                        "scope": scope,
                        "method": method,
                        "method_label": result["method_label"],
                        "strategy": result["strategy"]["routing"]["strategy"],
                        "files_in_scope": len(index.files),
                        "dense_files": dense_files,
                        "view_source": view.get("source"),
                        "view_verified": bool(view.get("verified")),
                        "gold_paths": len(gold_paths),
                        "gold_paths_in_scope": len(present),
                        "gold_in_two_tier": len(two_tier & set(gold_paths)),
                        "all_gold_in_topk": len(set(ranked) & set(gold_paths)) == len(gold_paths),
                        "first_gold_rank": first_gold,
                        "metrics": {k: round(float(v), 4) for k, v in metrics.items()},
                        "ranked_top": ranked,
                        "expanded": expanded,
                        "seconds": round(seconds, 3),
                        "total_ms": result["timing"]["total_ms"],
                    }
                    records.append(record)
                    fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                    fh.flush()

    summary: dict = {
        "queries": len(query_ids),
        "top_k": args.top_k,
        "expand_budget": args.expand_budget,
        "conditions": {},
    }
    for scope in scopes:
        for method in methods:
            subset = [r for r in records if r["scope"] == scope and r["method"] == method]
            if not subset:
                continue
            block = {key: mean([r["metrics"][key] for r in subset]) for key in METRICS}
            block["gold_paths_in_scope"] = mean(
                [r["gold_paths_in_scope"] / max(r["gold_paths"], 1) for r in subset]
            )
            block["two_tier_coverage"] = mean(
                [r["gold_in_two_tier"] / max(r["gold_paths"], 1) for r in subset]
            )
            block["all_gold_acc_at_k"] = mean(
                [1.0 if r["all_gold_in_topk"] else 0.0 for r in subset]
            )
            block["dense_coverage"] = mean(
                [r["dense_files"] / max(r["files_in_scope"], 1) for r in subset]
            )
            block["median_seconds"] = round(statistics.median([r["seconds"] for r in subset]), 3)
            block["queries"] = len(subset)
            summary["conditions"][f"{scope}/{method}"] = block
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    args.summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
