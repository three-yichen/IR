"""Summarize measured component costs from cached fusion rankings."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


def summarize(cache: Path, evaluation: Path) -> dict:
    records = [json.loads(line) for line in cache.read_text().splitlines() if line.strip()]
    rows = [json.loads(line) for line in evaluation.read_text().splitlines() if line.strip()]
    timing_keys = sorted({key for record in records for key in record["timing"]})
    averaged = {
        key: round(sum(record["timing"].get(key, 0.0) for record in records) / len(records), 6)
        for key in timing_keys
    }
    dense_cost = averaged.get("dense_encode_s", 0.0) + averaged.get("dense_score_s", 0.0)
    return {
        "queries": len(records),
        "candidate_depth": min(len(record["bm25"]) for record in records),
        "average_component_seconds": averaged,
        "dense_total_seconds": round(dense_cost, 6),
        "fusion_only_seconds": "included in evaluator; below timer precision in aggregate logs",
        "selective_decisions": dict(Counter(row["results"]["selective"]["decision"] for row in rows)),
        "average_method_seconds": {
            method: round(sum(row["results"][method]["cost_s"] for row in rows) / len(rows), 6)
            for method in rows[0]["results"]
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("results/fusion/cost_summary.json"))
    args = parser.parse_args()
    output = {
        "development": summarize(Path("results/fusion/base_dev.jsonl"), Path("results/fusion/dev_frozen.jsonl")),
        "new_test": summarize(Path("results/fusion/base_test.jsonl"), Path("results/fusion/test_eval.jsonl")),
        "development_peak_rss_gb": json.loads(Path("results/fusion/base_dev.meta.json").read_text())["peak_rss_gb"],
        "new_test_peak_rss_gb": json.loads(Path("results/fusion/base_test.meta.json").read_text())["peak_rss_gb"],
        "dense_documents": json.loads(Path("results/fusion/base_test.meta.json").read_text())["dense_documents"],
    }
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
