"""Add manifest entries for a query list that has no exported snapshot yet.

Version views do not need the exported snapshot files: they are built from the Git
tree. What they do need is a manifest entry mapping a query to its repository and
base commit. This script adds such entries from the public SWE-bench metadata,
leaving existing entries untouched, and creates empty roots so the legacy commit
scope fails loudly instead of silently reading the wrong tree.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app import paths  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qids", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, default=paths.REPOS / "manifest.json")
    parser.add_argument("--metadata", type=Path, default=paths.INSTANCE_METADATA)
    args = parser.parse_args()

    qids = json.loads(args.qids.read_text())
    rows = pq.read_table(args.metadata, columns=["instance_id", "repo", "base_commit"]).to_pylist()
    meta = {str(row["instance_id"]): row for row in rows}
    manifest = json.loads(args.manifest.read_text()) if args.manifest.exists() else {}
    by_commit: dict[tuple[str, str], str] = {}
    for key, info in manifest.items():
        by_commit[(info["repo"], info["commit"])] = key

    added = 0
    attached = 0
    missing = []
    for qid in qids:
        row = meta.get(qid)
        if row is None:
            missing.append(qid)
            continue
        repo = str(row["repo"])
        full = str(row["base_commit"])
        short = full[:8]
        key = by_commit.get((repo, short))
        if key is None:
            root = paths.REPOS / paths.repo_slug(repo) / full
            root.mkdir(parents=True, exist_ok=True)
            key = full
            manifest[key] = {
                "repo": repo,
                "commit": short,
                "full_commit": full,
                "query_ids": [qid],
                "root": str(root),
                "files": 0,
                "source": "metadata_only",
            }
            by_commit[(repo, short)] = key
            added += 1
        elif qid not in manifest[key]["query_ids"]:
            manifest[key]["query_ids"].append(qid)
            attached += 1

    args.manifest.write_text(json.dumps(dict(sorted(manifest.items())), indent=2, ensure_ascii=False))
    print(
        json.dumps(
            {
                "queries": len(qids),
                "manifest_entries": len(manifest),
                "added_entries": added,
                "attached_to_existing": attached,
                "missing_metadata": missing,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
