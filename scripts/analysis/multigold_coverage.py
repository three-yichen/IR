"""Recall over multi-gold (multi-file) queries only, per method."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", nargs="+", type=Path)
    args = parser.parse_args()

    print("| method | multi-gold queries | mean R@10 | mean R@100 | per-query R@10 |")
    print("|---|---:|---:|---:|---|")
    for path in args.results:
        rows = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
        rows = [r for r in rows if not r.get("aggregate") and len(r.get("relevant_doc_ids", [])) > 1]
        if not rows:
            continue
        name = rows[0].get("variant") or rows[0].get("method")
        r10 = sum(r["metrics"]["recall_at_10"] for r in rows) / len(rows)
        r100 = sum(r["metrics"].get("recall_at_100", 0.0) for r in rows) / len(rows)
        detail = ", ".join(f"{r['query_id'].split('__')[-1]}={r['metrics']['recall_at_10']:.2f}" for r in rows)
        print(f"| {name} | {len(rows)} | {r10:.3f} | {r100:.3f} | {detail} |")


if __name__ == "__main__":
    main()
