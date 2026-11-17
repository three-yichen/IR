"""Summarise records written by scripts/eval/evaluate_app_methods.py.

Works on partial files too, so an interrupted run can still be reported.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path

METRICS = ("recall_at_1", "recall_at_5", "recall_at_10", "mrr_at_10", "ndcg_at_10")


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    grouped: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for line in args.records.read_text().splitlines():
        if line.strip():
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            grouped[(record["scope"], record["method"])].append(record)

    summary: dict = {"conditions": {}}
    for (scope, method), subset in sorted(grouped.items()):
        block = {key: mean([r["metrics"][key] for r in subset]) for key in METRICS}
        block["gold_paths_in_scope"] = mean(
            [r["gold_paths_in_scope"] / max(r["gold_paths"], 1) for r in subset]
        )
        block["two_tier_coverage"] = mean(
            [r["gold_in_two_tier"] / max(r["gold_paths"], 1) for r in subset]
        )
        block["median_seconds"] = round(statistics.median([r["seconds"] for r in subset]), 3)
        block["queries"] = len({r["query_id"] for r in subset})
        summary["conditions"][f"{scope}/{method}"] = block

    text = json.dumps(summary, indent=2, ensure_ascii=False)
    if args.output:
        args.output.write_text(text)
    print(text)


if __name__ == "__main__":
    main()
