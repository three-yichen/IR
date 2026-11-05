"""Select a deterministic, repository-balanced structure-evaluation subset.

Only instance identifiers, base commits, and corpus document counts are read.  No
query text, qrel, patch, test, or gold file field influences this selection.  The
smallest two distinct snapshots per repository are chosen to keep graph construction
inside the CPU budget.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import pyarrow.parquet as pq


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--dense-ids", type=Path, required=True)
    parser.add_argument("--split-dir", type=Path, default=Path("results/fusion/splits"))
    parser.add_argument("--output", type=Path, default=Path("results/fusion/structure_subset.json"))
    args = parser.parse_args()

    metadata = pq.read_table(
        args.metadata,
        columns=["instance_id", "repo", "base_commit"],
    ).to_pylist()
    by_query = {str(row["instance_id"]): row for row in metadata}
    ids = json.loads(args.dense_ids.read_text())["ids"]
    file_counts = Counter()
    for doc_id in ids:
        repo, commit, _path = doc_id.split(":", 2)
        file_counts[(repo, commit)] += 1

    output = {
        "selection_rule": "two smallest distinct base-commit snapshots per repository with at least 5 corpus files",
        "splits": {},
    }
    for split in ("dev", "test"):
        query_ids = json.loads((args.split_dir / f"{split}_queries.json").read_text())
        grouped: dict[str, list[dict]] = defaultdict(list)
        for qid in query_ids:
            row = by_query[qid]
            repo = str(row["repo"])
            commit = str(row["base_commit"])[:8]
            corpus_files = int(file_counts[(repo, commit)])
            if corpus_files < 5:
                continue
            grouped[repo].append(
                {
                    "query_id": qid,
                    "repo": repo,
                    "base_commit": str(row["base_commit"]),
                    "commit": commit,
                    "corpus_files": corpus_files,
                }
            )

        selected = []
        for repo, rows in sorted(grouped.items()):
            rows.sort(key=lambda row: (row["corpus_files"], row["query_id"]))
            seen_commits = set()
            for row in rows:
                if row["commit"] in seen_commits:
                    continue
                selected.append(row)
                seen_commits.add(row["commit"])
                if len(seen_commits) == 2:
                    break
        output["splits"][split] = selected

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, ensure_ascii=False))
    for split in ("dev", "test"):
        qids = [row["query_id"] for row in output["splits"][split]]
        (args.output.parent / f"structure_{split}_qids.json").write_text(json.dumps(qids, indent=2))
    print(json.dumps(output, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
