"""Audit the frozen 45-query test split against metadata, manifests and qrels.

Checks overlap with the development and exploration sets, resolves every query to
its repository and base commit, reports gold files, and states whether a snapshot
entry and a local Git tree already exist. No result-driven filtering happens here.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import gitobjects, paths  # noqa: E402
from app.index import load_manifest  # noqa: E402


def load_qrels() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for part in sorted((paths.DATASET / "data").glob("*.parquet")):
        for row in pq.read_table(part).to_pylist():
            if float(row["score"]) > 0:
                out.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", type=Path, default=PROJECT / "results/fusion/splits/test_queries.json")
    parser.add_argument("--dev", type=Path, default=PROJECT / "results/fusion/splits/dev_queries.json")
    parser.add_argument("--output", type=Path, default=PROJECT / "results/eval/test_split_audit.json")
    args = parser.parse_args()

    test_ids = json.loads(args.split.read_text())
    dev_ids = set(json.loads(args.dev.read_text())) if args.dev.exists() else set()
    explore = set()
    for name in ("qids_version_22.json", "qids_global_83.json"):
        path = PROJECT / "results/adaptive" / name
        if path.exists():
            explore |= set(json.loads(path.read_text()))

    metadata = pq.read_table(
        paths.INSTANCE_METADATA,
        columns=["instance_id", "repo", "base_commit", "created_at"],
    ).to_pylist()
    meta = {str(row["instance_id"]): row for row in metadata}
    qrels = load_qrels()
    manifest = load_manifest()
    snapshots = {}
    for key, info in manifest.items():
        for qid in info.get("query_ids", []):
            snapshots[qid] = key

    rows = []
    for qid in test_ids:
        row = meta.get(qid)
        if row is None:
            rows.append({"query_id": qid, "status": "no_metadata"})
            continue
        full = str(row["base_commit"])
        gold = qrels.get(qid, set())
        gold_paths = sorted({doc.split(":", 2)[2] for doc in gold})
        rows.append(
            {
                "query_id": qid,
                "status": "ok",
                "repo": row["repo"],
                "base_commit": full[:8],
                "full_commit": full,
                "created_at": str(row["created_at"]),
                "gold_documents": len(gold),
                "gold_paths": len(gold_paths),
                "gold_path_examples": gold_paths[:3],
                "snapshot_key": snapshots.get(qid),
                "git_tree_available": gitobjects.has_commit(row["repo"], full),
            }
        )

    summary = {
        "test_queries": len(test_ids),
        "unique_test_queries": len(set(test_ids)),
        "overlap_dev": len(set(test_ids) & dev_ids),
        "overlap_exploration": len(set(test_ids) & explore),
        "repos": dict(Counter(r["repo"] for r in rows if r["status"] == "ok")),
        "with_snapshot": sum(1 for r in rows if r.get("snapshot_key")),
        "with_git_tree": sum(1 for r in rows if r.get("git_tree_available")),
        "without_metadata": sum(1 for r in rows if r["status"] != "ok"),
        "queries_with_gold": sum(1 for r in rows if r.get("gold_documents")),
        "gold_documents_total": sum(r.get("gold_documents", 0) for r in rows),
        "gold_paths_total": sum(r.get("gold_paths", 0) for r in rows),
    }
    print(json.dumps(summary, indent=2))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"summary": summary, "queries": rows}, indent=2, ensure_ascii=False))
    for row in rows:
        if row["status"] != "ok" or not row.get("git_tree_available"):
            print("attention:", row)


if __name__ == "__main__":
    main()
