"""Verify version views against the real Git trees of their base commits.

For every snapshot in the manifest this compares the materialised view with
git ls-tree -r of the base commit:

  expected files   corpus paths that exist in the commit tree (the indexable set)
  content match    view file bytes whose Git blob hash equals the commit's blob
  extra files      view paths that are not in the commit at all
  missing files    commit paths that the view does not contain

Only commits present in the local mirror are verified; everything else is reported
as unverified and excluded from content statistics.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app import gitobjects, paths, versions  # noqa: E402
from app.index import load_manifest  # noqa: E402


def blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def load_gold_paths(dataset: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for part in sorted((dataset / "data").glob("*.parquet")):
        for row in pq.read_table(part).to_pylist():
            if float(row["score"]) > 0:
                qid = str(row["query-id"])
                out.setdefault(qid, set()).add(str(row["corpus-id"]).split(":", 2)[2])
    return out


def view_files(root: Path) -> list[str]:
    if not root.exists():
        return []
    return sorted(
        str(p.relative_to(root)).replace("\\", "/")
        for p in root.rglob("*")
        if p.is_file() and p.name != "view.json"
    )


def verify_snapshot(
    repo: str, info: dict, gold: set[str], rebuild: bool
) -> dict:
    tree = None
    if gitobjects.has_commit(repo, info["full_commit"]):
        tree = gitobjects.ls_tree(repo, info["full_commit"])
    if rebuild:
        meta = versions.ensure_view(repo, info["commit"], info["full_commit"])
        root = Path(meta["root"])
    else:
        root = paths.VIEWS / paths.repo_slug(repo) / info["commit"]
    present = view_files(root)
    row = {
        "repo": repo,
        "commit": info["commit"],
        "full_commit": info["full_commit"],
        "queries": " ".join(info.get("query_ids", [])),
        "git_available": tree is not None,
        "git_files": len(tree) if tree else 0,
        "corpus_paths": len(versions.corpus_paths(repo)),
        "expected_files": 0,
        "view_files": len(present),
        "content_matched": 0,
        "content_mismatch": 0,
        "missing_files": 0,
        "extra_files": 0,
        "gold_paths": len(gold),
        "gold_paths_in_view": len(gold & set(present)),
        "content_consistency": "",
        "completeness": "",
        "status": "unverified_no_git",
        "notes": "",
    }
    if tree is None:
        row["notes"] = "commit tree not present in local mirror"
        return row

    universe = set(versions.corpus_paths(repo))
    expected = {path: sha for path, (_mode, sha) in tree.items() if path in universe}
    present_set = set(present)
    common = [path for path in present if path in expected]
    matched = 0
    for path in common:
        try:
            data = (root / path).read_bytes()
        except OSError:
            continue
        if blob_sha(data) == expected[path]:
            matched += 1
    missing = sorted(set(expected) - present_set)
    extra = sorted(present_set - set(tree))
    row.update(
        {
            "expected_files": len(expected),
            "content_matched": matched,
            "content_mismatch": len(common) - matched,
            "missing_files": len(missing),
            "extra_files": len(extra),
            "content_consistency": round(matched / len(common), 4) if common else "",
            "completeness": round(len(common) / len(expected), 4) if expected else "",
            "status": "verified"
            if matched == len(common) and not missing and not extra
            else "verified_with_differences",
            "notes": "extra: " + " ".join(extra[:3]) if extra else "",
        }
    )
    if row["content_mismatch"]:
        mismatched = [
            path
            for path in common
            if blob_sha((root / path).read_bytes()) != expected[path]
        ]
        row["notes"] = (row["notes"] + " mismatch: " + " ".join(mismatched[:3])).strip()
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PROJECT / "results/eval/version_integrity.csv")
    parser.add_argument("--summary", type=Path, default=None)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--repos", default=None)
    args = parser.parse_args()

    manifest = load_manifest()
    gold = load_gold_paths(paths.DATASET)
    wanted = set(args.repos.split(",")) if args.repos else None
    entries = [
        (info["repo"], info)
        for info in sorted(manifest.values(), key=lambda item: (item["repo"], item["commit"]))
        if not wanted or info["repo"] in wanted
    ]
    if args.limit:
        entries = entries[: args.limit]

    started = time.perf_counter()
    rows = []
    for index, (repo, info) in enumerate(entries, start=1):
        gold_paths = set()
        for qid in info.get("query_ids", []):
            gold_paths |= gold.get(qid, set())
        row = verify_snapshot(repo, info, gold_paths, args.rebuild)
        rows.append(row)
        print(
            f"[{index}/{len(entries)}] {repo}@{info['commit']} {row['status']} "
            f"view={row['view_files']} expected={row['expected_files']} "
            f"matched={row['content_matched']} extra={row['extra_files']} "
            f"missing={row['missing_files']}",
            flush=True,
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    verified = [r for r in rows if r["git_available"]]
    common = sum(r["view_files"] - r["extra_files"] for r in verified)
    matched = sum(r["content_matched"] for r in verified)
    summary = {
        "snapshots_total": len(rows),
        "snapshots_verified": len(verified),
        "snapshots_unverified": len(rows) - len(verified),
        "files_compared": common,
        "content_matched": matched,
        "content_mismatch": sum(r["content_mismatch"] for r in verified),
        "missing_files": sum(r["missing_files"] for r in verified),
        "extra_files": sum(r["extra_files"] for r in verified),
        "content_consistency": round(matched / common, 4) if common else None,
        "mean_completeness": round(
            sum(float(r["completeness"] or 0) for r in verified) / len(verified), 4
        )
        if verified
        else None,
        "gold_paths": sum(r["gold_paths"] for r in rows),
        "gold_paths_in_view": sum(r["gold_paths_in_view"] for r in rows),
        "seconds": round(time.perf_counter() - started, 1),
    }
    text = json.dumps(summary, indent=2)
    print(text)
    if args.summary:
        args.summary.write_text(text)


if __name__ == "__main__":
    main()
