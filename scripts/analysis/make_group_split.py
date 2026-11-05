"""Build repository-grouped development and test splits from unused queries."""

from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261105)
    parser.add_argument("--per-repo", type=int, default=8)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    audit = json.loads(args.audit.read_text())
    rows = audit["queries"]
    unused = collections.defaultdict(list)
    for row in rows:
        if not row["used"]:
            unused[row["repo"]].append(row["query_id"])
    counts = {repo: len(ids) for repo, ids in unused.items()}
    ordered = sorted(counts, key=lambda repo: (-counts[repo], repo))
    rng = random.Random(args.seed)
    groups = {"dev": [], "test": []}
    first = "dev" if rng.random() < 0.5 else "test"
    second = "test" if first == "dev" else "dev"
    assignment = {}
    for index, repo in enumerate(ordered):
        group = first if index % 2 == 0 else second
        assignment[repo] = group
        ids = sorted(unused[repo])
        picked = sorted(rng.sample(ids, min(args.per_repo, len(ids))))
        groups[group].extend(picked)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for group, ids in groups.items():
        (args.output_dir / f"{group}_queries.json").write_text(json.dumps(sorted(ids), indent=2) + "\n")
    manifest = {
        "seed": args.seed,
        "per_repo_cap": args.per_repo,
        "unused_total": sum(counts.values()),
        "group_assignment": assignment,
        "group_sizes": {group: len(ids) for group, ids in groups.items()},
        "repo_counts_unused": counts,
        "repo_counts_sampled": {
            group: dict(collections.Counter(qid.rsplit("-", 1)[0] for qid in ids))
            for group, ids in groups.items()
        },
        "policy": "whole repositories assigned to one group; per-repo query caps sampled with the same seed",
    }
    (args.output_dir / "split_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
