"""Turn per-query evaluation records into method tables and paired comparisons.

Reads the JSONL written by scripts/eval/evaluate_app_methods.py and produces:

  - one row per method with aggregate metrics, coverage and bootstrap intervals
    against fixed RRF;
  - one row per (query, method) with first-gold rank and the ranked paths;
  - a JSON summary with per-repository breakdowns.

All comparisons are paired on identical queries, commits and candidate sets.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

METRICS = ("recall_at_1", "recall_at_5", "recall_at_10", "mrr_at_10", "ndcg_at_10")
ORDER = ("bm25", "dense", "fuse", "adaptive", "protected", "confidence", "selective")


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def paired_bootstrap(diffs: list[float], seed: int = 20261118, draws: int = 5000) -> dict:
    if not diffs:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = random.Random(seed)
    n = len(diffs)
    samples = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(draws))
    return {
        "mean": round(sum(diffs) / n, 4),
        "lo": round(samples[int(0.025 * draws)], 4),
        "hi": round(samples[int(0.975 * draws) - 1], 4),
    }


def first_gold_rank(ranked: list[str], gold: set[str]) -> int | None:
    for index, path in enumerate(ranked, start=1):
        if path in gold:
            return index
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("--methods-csv", type=Path, required=True)
    parser.add_argument("--per-query-csv", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    args = parser.parse_args()

    records = [json.loads(line) for line in args.records.read_text().splitlines() if line.strip()]
    by_method: dict[str, dict[str, dict]] = defaultdict(dict)
    for record in records:
        by_method[record["method"]][record["query_id"]] = record
    query_rows = []
    for method, per_query in by_method.items():
        for query_id, record in per_query.items():
            ranked = record.get("ranked_top", [])
            gold_count = record.get("gold_paths", 0)
            query_rows.append(
                {
                    "query_id": query_id,
                    "repo": record["repo"],
                    "commit": record["commit"],
                    "scope": record["scope"],
                    "method": method,
                    "gold_paths": gold_count,
                    "gold_paths_in_scope": record.get("gold_paths_in_scope"),
                    "recall_at_1": record["metrics"]["recall_at_1"],
                    "recall_at_5": record["metrics"]["recall_at_5"],
                    "recall_at_10": record["metrics"]["recall_at_10"],
                    "mrr_at_10": record["metrics"]["mrr_at_10"],
                    "ndcg_at_10": record["metrics"]["ndcg_at_10"],
                    "hit_at_10": 1.0 if record["metrics"]["recall_at_10"] > 0 else 0.0,
                    "all_gold_in_topk": bool(record.get("all_gold_in_topk")),
                    "first_gold_rank": record.get("first_gold_rank"),
                    "files_in_scope": record.get("files_in_scope"),
                    "dense_files": record.get("dense_files"),
                    "view_source": record.get("view_source"),
                    "seconds": record.get("seconds"),
                    "ranked_top10": "|".join(ranked[:10]),
                }
            )

    args.per_query_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.per_query_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(query_rows[0]))
        writer.writeheader()
        writer.writerows(sorted(query_rows, key=lambda r: (r["method"], r["query_id"])))

    rrf = by_method.get("fuse", {})
    method_rows = []
    for method in ORDER:
        per_query = by_method.get(method)
        if not per_query:
            continue
        common = sorted(set(per_query) & set(rrf)) if method != "fuse" else sorted(per_query)
        values = {key: [per_query[query_id]["metrics"][key] for query_id in common] for key in METRICS}
        row = {
            "method": method,
            "method_label": next(iter(per_query.values()))["method_label"],
            "queries": len(common),
            "recall_at_1": mean(values["recall_at_1"]),
            "recall_at_5": mean(values["recall_at_5"]),
            "recall_at_10": mean(values["recall_at_10"]),
            "mrr_at_10": mean(values["mrr_at_10"]),
            "ndcg_at_10": mean(values["ndcg_at_10"]),
            "all_gold_acc_at_10": mean(
                [1.0 if per_query[q].get("all_gold_in_topk") else 0.0 for q in common]
            ),
            "gold_path_coverage": mean(
                [
                    per_query[q]["gold_paths_in_scope"] / max(per_query[q]["gold_paths"], 1)
                    for q in common
                ]
            ),
            "dense_coverage": mean(
                [per_query[q]["dense_files"] / max(per_query[q]["files_in_scope"], 1) for q in common]
            ),
            "two_tier_coverage": mean(
                [
                    per_query[q]["gold_in_two_tier"] / max(per_query[q]["gold_paths"], 1)
                    for q in common
                ]
            ),
            "median_seconds": round(statistics.median([per_query[q]["seconds"] for q in common]), 3),
            "mean_seconds": round(sum(per_query[q]["seconds"] for q in common) / len(common), 3),
        }
        if method == "fuse":
            row.update(
                {
                    "delta_recall10_vs_rrf": 0.0,
                    "delta_recall10_lo": 0.0,
                    "delta_recall10_hi": 0.0,
                    "delta_mrr_vs_rrf": 0.0,
                    "delta_mrr_lo": 0.0,
                    "delta_mrr_hi": 0.0,
                }
            )
        else:
            recall_diffs = [
                per_query[q]["metrics"]["recall_at_10"] - rrf[q]["metrics"]["recall_at_10"]
                for q in common
                if q in rrf
            ]
            mrr_diffs = [
                per_query[q]["metrics"]["mrr_at_10"] - rrf[q]["metrics"]["mrr_at_10"]
                for q in common
                if q in rrf
            ]
            recall_ci = paired_bootstrap(recall_diffs)
            mrr_ci = paired_bootstrap(mrr_diffs)
            row.update(
                {
                    "delta_recall10_vs_rrf": recall_ci["mean"],
                    "delta_recall10_lo": recall_ci["lo"],
                    "delta_recall10_hi": recall_ci["hi"],
                    "delta_mrr_vs_rrf": mrr_ci["mean"],
                    "delta_mrr_lo": mrr_ci["lo"],
                    "delta_mrr_hi": mrr_ci["hi"],
                }
            )
        method_rows.append(row)

    args.methods_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.methods_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(method_rows[0]))
        writer.writeheader()
        writer.writerows(method_rows)

    per_repo: dict[str, dict] = {}
    for method in ORDER:
        per_query = by_method.get(method)
        if not per_query:
            continue
        for repo in sorted({r["repo"] for r in per_query.values()}):
            subset = [r for r in per_query.values() if r["repo"] == repo]
            per_repo.setdefault(repo, {})[method] = {
                "queries": len(subset),
                "recall_at_10": mean([r["metrics"]["recall_at_10"] for r in subset]),
                "mrr_at_10": mean([r["metrics"]["mrr_at_10"] for r in subset]),
            }

    protected = by_method.get("protected", {})
    gains = []
    losses = []
    for query_id in sorted(set(protected) & set(rrf)):
        delta = protected[query_id]["metrics"]["recall_at_10"] - rrf[query_id]["metrics"]["recall_at_10"]
        delta_mrr = protected[query_id]["metrics"]["mrr_at_10"] - rrf[query_id]["metrics"]["mrr_at_10"]
        if delta > 0:
            gains.append({"query_id": query_id, "delta_recall10": round(delta, 4), "delta_mrr": round(delta_mrr, 4)})
        elif delta < 0:
            losses.append({"query_id": query_id, "delta_recall10": round(delta, 4), "delta_mrr": round(delta_mrr, 4)})

    summary = {
        "queries": len({r["query_id"] for r in records}),
        "methods": method_rows,
        "per_repo": per_repo,
        "protected_vs_rrf": {
            "recall10_gains": gains,
            "recall10_losses": losses,
            "tied_queries": len(set(protected) & set(rrf)) - len(gains) - len(losses),
        },
    }
    args.summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps({row["method"]: row["recall_at_10"] for row in method_rows}, indent=2))


if __name__ == "__main__":
    main()
