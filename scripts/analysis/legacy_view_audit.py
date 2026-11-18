"""Quantify what the pre-Git archive-inferred views would have contained.

The views themselves were rebuilt from Git trees, so the earlier state cannot be
inspected on disk. This script recomputes the archive-inferred plan (newest archived
version not newer than the base commit) and compares it with the real commit tree:
paths that do not exist in the commit, and paths whose archived content differs from
the commit's blob. Gold labels are not used.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import gitobjects, versions  # noqa: E402
from app.index import load_manifest  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PROJECT / "results/eval/legacy_view_audit.csv")
    args = parser.parse_args()

    order = versions.CommitOrder.get()
    rows = []
    for info in sorted(load_manifest().values(), key=lambda item: (item["repo"], item["commit"])):
        repo, commit = info["repo"], info["commit"]
        tree = gitobjects.ls_tree(repo, info["full_commit"])
        if tree is None:
            continue
        repo_rank = order.order.get(repo, {})
        connection = versions._connect()
        try:
            doc_rows = connection.execute(
                "SELECT doc_id, path FROM docs WHERE repo = ?", (repo,)
            ).fetchall()
        finally:
            connection.close()
        documents, _stats = versions.resolve_rows(doc_rows, repo_rank, commit)
        hashes = versions.content_index(repo)
        doc_to_sha = {doc_id: sha for sha, doc_id in hashes.items()}
        universe = set(versions.corpus_paths(repo))
        expected = {path: sha for path, (_mode, sha) in tree.items() if path in universe}
        extra = [path for path in documents if path not in expected]
        wrong = 0
        matched = 0
        missing = 0
        for path, doc_id in documents.items():
            if path not in expected:
                continue
            doc_sha = doc_to_sha.get(doc_id)
            if doc_sha == expected[path]:
                matched += 1
            else:
                wrong += 1
        for path in expected:
            if path not in documents:
                missing += 1
        rows.append(
            {
                "repo": repo,
                "commit": commit,
                "legacy_files": len(documents),
                "commit_paths": len(expected),
                "legacy_extra_paths": len(extra),
                "legacy_wrong_content": wrong,
                "legacy_correct_content": matched,
                "legacy_missing_paths": missing,
                "legacy_extra_examples": " ".join(extra[:3]),
            }
        )
        print(
            f"{repo}@{commit} legacy={len(documents)} commit={len(expected)} "
            f"extra={len(extra)} wrong={wrong} missing={missing}",
            flush=True,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    totals = {
        "snapshots": len(rows),
        "legacy_files": sum(r["legacy_files"] for r in rows),
        "legacy_extra_paths": sum(r["legacy_extra_paths"] for r in rows),
        "legacy_wrong_content": sum(r["legacy_wrong_content"] for r in rows),
        "legacy_missing_paths": sum(r["legacy_missing_paths"] for r in rows),
        "commit_paths": sum(r["commit_paths"] for r in rows),
    }
    totals["legacy_extra_share"] = round(totals["legacy_extra_paths"] / max(totals["legacy_files"], 1), 4)
    totals["legacy_wrong_share_of_files"] = round(
        totals["legacy_wrong_content"] / max(totals["legacy_files"], 1), 4
    )
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
