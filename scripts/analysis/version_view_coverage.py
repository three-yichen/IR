"""Report raw-snapshot versus version-view coverage for every indexed snapshot.

For each manifest entry this prints the files stored under the base commit, the
paths the version view reconstructs, how many of those were inherited from older
commits, and how many gold paths the view makes reachable. Gold paths come from
qrels and are used only for this coverage report, never for retrieval.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import paths, versions  # noqa: E402
from app.index import load_manifest  # noqa: E402


def load_qrels(dataset: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for part in sorted((dataset / "data").glob("*.parquet")):
        for row in pq.read_table(part).to_pylist():
            if float(row["score"]) > 0:
                out[str(row["query-id"])].add(str(row["corpus-id"]))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=paths.DATASET)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    qrels = load_qrels(args.dataset_dir)
    rows: list[dict] = []
    started = time.perf_counter()
    for key, info in sorted(load_manifest().items()):
        plan = versions.resolution(info["repo"], info["commit"])
        meta = versions.view_stats(info["repo"], info["commit"])
        for qid in info.get("query_ids", []):
            gold_paths = {doc.split(":", 2)[2] for doc in qrels.get(qid, set())}
            rows.append(
                {
                    "query_id": qid,
                    "repo": info["repo"],
                    "commit": info["commit"],
                    "raw_files": info["files"],
                    "view_files": meta["paths"],
                    "inherited": plan.stats["paths_inherited_from_older_commits"],
                    "gold_paths": len(gold_paths),
                    "gold_paths_in_view": len(gold_paths & set(plan.documents)),
                }
            )
    total = len(rows)
    covered = sum(1 for r in rows if r["gold_paths"] and r["gold_paths_in_view"] == r["gold_paths"])
    print(
        json.dumps(
            {
                "snapshots": len(load_manifest()),
                "queries": total,
                "queries_fully_covered": covered,
                "raw_files_mean": round(sum(r["raw_files"] for r in rows) / max(total, 1), 1),
                "view_files_mean": round(sum(r["view_files"] for r in rows) / max(total, 1), 1),
                "seconds": round(time.perf_counter() - started, 2),
            },
            indent=2,
        )
    )
    if args.output:
        args.output.write_text(json.dumps(rows, indent=2, ensure_ascii=False))
        print(f"wrote {len(rows)} rows -> {args.output}")


if __name__ == "__main__":
    main()
