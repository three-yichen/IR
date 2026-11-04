"""Build a stratified test split from queries never used in exploration."""

from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

import pyarrow.parquet as pq


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries-parquet", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--exploration", type=Path, nargs="+", required=True)
    parser.add_argument("--per-repo", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20261104)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    used: set[str] = set()
    manifest = json.loads(args.manifest.read_text())
    for info in manifest.values():
        used.update(info["query_ids"])
    for path in args.exploration:
        used.update(json.loads(path.read_text()))

    rows = pq.read_table(args.queries_parquet).to_pylist()
    by_repo: dict[str, list[str]] = collections.defaultdict(list)
    for row in rows:
        qid = str(row["id"])
        if qid in used:
            continue
        by_repo[qid.rsplit("-", 1)[0]].append(qid)

    rng = random.Random(args.seed)
    picked: list[str] = []
    for repo, ids in sorted(by_repo.items()):
        ids = sorted(ids)
        picked.extend(rng.sample(ids, min(args.per_repo, len(ids))))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(sorted(picked), indent=2))
    print(f"excluded={len(used)} remaining={sum(len(v) for v in by_repo.values())} picked={len(picked)}")
    print(json.dumps({k: len(v) for k, v in sorted(by_repo.items())}, indent=2))


if __name__ == "__main__":
    main()
