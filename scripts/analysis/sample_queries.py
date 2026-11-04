"""Stratified query sampling across repositories (for extended comparisons)."""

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
    parser.add_argument("--per-repo", type=int, default=8)
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    rows = pq.read_table(args.queries_parquet).to_pylist()
    by_repo: dict[str, list[str]] = collections.defaultdict(list)
    for row in rows:
        by_repo[str(row["id"]).rsplit("-", 1)[0]].append(str(row["id"]))
    rng = random.Random(args.seed)
    picked: list[str] = []
    for repo, ids in sorted(by_repo.items()):
        ids = sorted(ids)
        picked.extend(rng.sample(ids, min(args.per_repo, len(ids))))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(picked, indent=2))
    print(len(picked), "queries from", len(by_repo), "repos")
    print(json.dumps({k: len(v) for k, v in sorted(by_repo.items())}, indent=2))


if __name__ == "__main__":
    main()
