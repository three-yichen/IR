"""Summarise per-query adaptive, fusion and two-tier differences from result JSONL."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--show", type=int, default=12)
    args = parser.parse_args()

    rows = [json.loads(line) for line in args.input.read_text().splitlines() if line.strip()]
    wins, losses, ties = [], [], []
    structure_gain, structure_loss = [], []
    for row in rows:
        m = row["conditions"]
        delta = round(m["adaptive"]["metrics"]["recall_at_10"] - m["fuse"]["metrics"]["recall_at_10"], 4)
        entry = {
            "query_id": row["query_id"],
            "route": row["routing"]["rule"],
            "delta_recall10": delta,
            "delta_mrr10": round(m["adaptive"]["metrics"]["mrr_at_10"] - m["fuse"]["metrics"]["mrr_at_10"], 4),
        }
        if delta > 0:
            wins.append(entry)
        elif delta < 0:
            losses.append(entry)
        else:
            ties.append(entry)
        if row["scope"] == "version":
            flat = row["ablations"]["adaptive_flat20"]["attainable"]
            two = row["ablations"]["adaptive_two_tier"]["attainable"]
            diff = round(two - flat, 4)
            item = {"query_id": row["query_id"], "route": row["routing"]["rule"], "delta_coverage20": diff,
                    "expanded": row["ablations"]["adaptive_two_tier"]["expanded"]}
            if diff > 0:
                structure_gain.append(item)
            elif diff < 0:
                structure_loss.append(item)

    out = {
        "queries": len(rows),
        "adaptive_vs_fusion": {
            "wins": len(wins),
            "losses": len(losses),
            "ties": len(ties),
            "win_cases": sorted(wins, key=lambda r: -r["delta_recall10"])[: args.show],
            "loss_cases": sorted(losses, key=lambda r: r["delta_recall10"])[: args.show],
        },
        "two_tier_vs_flat20": {
            "gain_cases": structure_gain[: args.show],
            "loss_cases": structure_loss[: args.show],
        } if rows and rows[0]["scope"] == "version" else {"note": "not applicable"},
    }
    text = json.dumps(out, indent=2, ensure_ascii=False)
    print(text)
    if args.output:
        args.output.write_text(text + "\n")


if __name__ == "__main__":
    main()

