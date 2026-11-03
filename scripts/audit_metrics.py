"""Recompute every metric in an archived result file and check it against the stored values.

The audit does not touch retrieval: it re-scores the ranked lists that the run already
produced, using ir_tool.evaluation, and reports any difference. Hit@K, which the archived
runs did not store, is derived here from the same ranked lists.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402

STORED_MAP = {
    "recall_at_1": "recall_at_1",
    "recall_at_5": "recall_at_5",
    "recall_at_10": "recall_at_10",
    "mrr_at_10": "mrr_at_10",
    "ndcg_at_5": "ndcg_at_5",
    "ndcg_at_10": "ndcg_at_10",
}
AUDITED_METRICS = (
    "recall_at_1",
    "recall_at_5",
    "recall_at_10",
    "hit_at_1",
    "hit_at_5",
    "hit_at_10",
    "mrr_at_10",
    "ndcg_at_5",
    "ndcg_at_10",
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    records = [json.loads(line) for line in args.results.read_text(encoding="utf-8").splitlines() if line.strip()]
    per_query, stored_aggregate = records[:-1], records[-1]

    rows = []
    max_delta = 0.0
    mismatches = []
    for record in per_query:
        ranked = [item["doc_id"] for item in sorted(record["ranked_items"], key=lambda item: item["rank"])]
        relevant = record["relevant_doc_ids"]
        recomputed = evaluate_ranked(ranked, relevant, ks=(1, 5, 10))
        deltas = {}
        for stored_key, audited_key in STORED_MAP.items():
            delta = abs(record["metrics"][stored_key] - recomputed[audited_key])
            deltas[stored_key] = delta
            max_delta = max(max_delta, delta)
            if delta > 1e-9:
                mismatches.append(
                    {"query_id": record["query_id"], "metric": stored_key, "stored": record["metrics"][stored_key],
                     "recomputed": recomputed[audited_key]}
                )
        rows.append(
            {
                "query_id": record["query_id"],
                "granularity": record.get("granularity"),
                "gold_count": len(relevant),
                "ranking_length": len(ranked),
                "ranked_ids": ranked,
                "relevant_doc_ids": relevant,
                "stored_metrics": record["metrics"],
                "recomputed": {key: recomputed[key] for key in AUDITED_METRICS},
                "abs_delta": {key: round(value, 12) for key, value in deltas.items()},
                "multi_gold_note": (
                    f"recall denominator = {len(set(relevant))} gold files" if len(relevant) > 1 else None
                ),
            }
        )

    means = {key: sum(row["recomputed"][key] for row in rows) / len(rows) for key in AUDITED_METRICS}
    stored_means = {
        key: sum(row["stored_metrics"][key] for row in rows) / len(rows) for key in STORED_MAP
    }
    report = {
        "results_file": str(args.results),
        "query_count": len(rows),
        "audited_metrics": list(AUDITED_METRICS),
        "stored_metric_keys": sorted(STORED_MAP),
        "definition_audit": {
            "recall_at_k": "|relevant ∩ top-k| / |relevant|; denominator is the full gold count, not the retrieved count",
            "hit_at_k": "1 if any gold document appears in the top-k, else 0; averaged over queries",
            "mrr_at_k": "1 / rank of the first gold document within the top-k; 0 when no gold is inside the cut",
            "ndcg_at_k": "DCG@k / IDCG@k; IDCG uses min(k, |gold|) ideal positions; binary gains (all qrel scores are 1)",
            "multi_gold": "gold sets are deduplicated before scoring; queries with several gold files keep their full denominator",
        },
        "per_query": rows,
        "recomputed_means": means,
        "stored_means": stored_means,
        "max_abs_delta": max_delta,
        "mismatches": mismatches,
        "aggregate_record_matches": all(
            abs(stored_aggregate["metrics"][f"mean_{key}"] - stored_means[key]) < 1e-9 for key in STORED_MAP
        ),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"queries audited: {len(rows)}")
    print(f"max |stored - recomputed| = {max_delta:.3e}; mismatches = {len(mismatches)}")
    print(f"aggregate record consistent with per-query means: {report['aggregate_record_matches']}")
    print("recomputed means:")
    for key in AUDITED_METRICS:
        print(f"  {key:14} {means[key]:.4f}")


if __name__ == "__main__":
    main()
