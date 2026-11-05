"""Audit every query's usage, repository, qrels size and snapshot availability."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path

import pyarrow.parquet as pq


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", type=Path, required=True)
    parser.add_argument("--qrels-dir", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--used", type=Path, nargs="+", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    queries = {str(r["id"]): str(r["text"]) for r in pq.read_table(args.queries).to_pylist()}
    meta = {str(r["instance_id"]): r for r in pq.read_table(args.metadata).to_pylist()}
    manifest = json.loads(args.manifest.read_text())
    by_query = {qid: key for key, info in manifest.items() for qid in info["query_ids"]}
    qrels: dict[str, set[str]] = collections.defaultdict(set)
    for path in sorted(args.qrels_dir.glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            if float(row["score"]) > 0:
                qrels[str(row["query-id"])].add(str(row["corpus-id"]))

    used_sets: dict[str, set[str]] = {}
    for path in args.used:
        used_sets[path.stem] = {str(x) for x in json.loads(path.read_text(encoding="utf-8-sig"))}
    union = set().union(*used_sets.values()) if used_sets else set()

    rows = []
    for qid, text in sorted(queries.items()):
        info = meta.get(qid, {})
        repo = str(info.get("repo", qid.rsplit("-", 1)[0].replace("__", "/")))
        base = str(info.get("base_commit", ""))
        key = by_query.get(qid)
        used_in = sorted(name for name, ids in used_sets.items() if qid in ids)
        rows.append(
            {
                "query_id": qid,
                "repo": repo,
                "base_commit": base,
                "qrels": len(qrels.get(qid, set())),
                "used": bool(used_in),
                "used_in": used_in,
                "snapshot_exported": key is not None,
                "snapshot_key": key,
                "snapshot_files": manifest.get(key, {}).get("files") if key else None,
                "text_chars": len(text),
            }
        )

    report = {
        "queries_total": len(rows),
        "queries_used": sum(r["used"] for r in rows),
        "queries_unused": sum(not r["used"] for r in rows),
        "used_sets": {name: len(ids) for name, ids in used_sets.items()},
        "used_set_overlaps": {
            f"{a}|{b}": len(used_sets[a] & used_sets[b])
            for i, a in enumerate(sorted(used_sets))
            for b in sorted(used_sets)[i + 1 :]
        },
        "qrels_total": sum(r["qrels"] for r in rows),
        "multi_gold_queries": sum(r["qrels"] > 1 for r in rows),
        "per_repo": {},
    }
    for repo in sorted({r["repo"] for r in rows}):
        subset = [r for r in rows if r["repo"] == repo]
        report["per_repo"][repo] = {
            "total": len(subset),
            "used": sum(r["used"] for r in subset),
            "unused": sum(not r["used"] for r in subset),
            "qrels": sum(r["qrels"] for r in subset),
            "multi_gold": sum(r["qrels"] > 1 for r in subset),
            "snapshots": len({r["base_commit"] for r in subset if r["base_commit"]}),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"summary": report, "queries": rows}, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
