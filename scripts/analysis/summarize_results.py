"""Aggregate method result JSONLs into a comparable table (per method, per query set)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

KEYS = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]


def load(path: Path) -> list[dict]:
    rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    return [r for r in rows if not r.get("aggregate")]


def label(path: Path, row: dict) -> str:
    for key in ("variant", "method"):
        if row.get(key):
            return str(row[key])
    return path.stem


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--qids", nargs="*", default=None, help="restrict to these query ids")
    args = parser.parse_args()

    wanted = set(args.qids) if args.qids else None
    table = []
    for path in args.results:
        rows = load(path)
        if wanted is not None:
            rows = [r for r in rows if r["query_id"] in wanted]
        if not rows:
            continue
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(label(path, row), []).append(row)
        for name, group in groups.items():
            entry = {
                "file": path.name,
                "variant": name,
                "queries": len(group),
                "pool": sorted({r.get("pool", r.get("candidate_files")) for r in group})[:3],
                "metrics": {
                    k: sum(r["metrics"].get(k, 0.0) for r in group) / len(group) for k in KEYS
                },
            }
            table.append(entry)

    lines = [
        "| variant | n | R@1 | R@5 | R@10 | Hit@10 | MRR@10 | nDCG@10 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for e in table:
        m = e["metrics"]
        lines.append(
            f"| {e['variant']} | {e['queries']} | {m['recall_at_1']:.3f} | {m['recall_at_5']:.3f} | "
            f"{m['recall_at_10']:.3f} | {m['hit_at_10']:.3f} | {m['mrr_at_10']:.3f} | {m['ndcg_at_10']:.3f} |"
        )
    print("\n".join(lines))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(table, indent=2) + "\n\n" + "\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
