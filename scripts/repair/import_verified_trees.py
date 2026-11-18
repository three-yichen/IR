"""Verify pinned repair checkouts against GitHub commit trees without cloning.

Only the recursive Git tree JSON is downloaded. File contents come from the
already-available SWE-bench base-commit checkouts. The script compares complete
path sets and Git blob hashes, then installs a verified tree sidecar that the
Version Scope reader can use offline.
"""

from __future__ import annotations

import argparse
import base64
import csv
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from app import gitobjects  # noqa: E402
from app.versions import corpus_paths  # noqa: E402
from scripts.feedback.common import read_json, write_json  # noqa: E402


def curl_json(url: str, destination: Path) -> dict:
    if destination.exists():
        try:
            return read_json(destination)
        except json.JSONDecodeError:
            pass
    destination.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["curl", "--http1.1", "--compressed", "-L", "--fail", "--retry", "2",
         "--max-time", "120", "-sS", url, "-o", str(destination)],
        capture_output=True, text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"GitHub metadata fetch failed for {url}: {proc.stderr[-500:]}")
    return read_json(destination)


def local_tree(source: Path) -> tuple[dict[str, str], str]:
    proc = subprocess.run(
        ["git", "-C", str(source), "ls-tree", "-r", "-z", "HEAD"],
        capture_output=True, timeout=180,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"cannot inspect source tree {source}")
    entries = {}
    for record in proc.stdout.split(b"\0"):
        if not record:
            continue
        header, _, raw_path = record.partition(b"\t")
        parts = header.split()
        if len(parts) != 3 or parts[1] != b"blob":
            continue
        entries[raw_path.decode("utf-8", errors="surrogateescape")] = parts[2].decode()
    head = subprocess.run(["git", "-C", str(source), "rev-parse", "HEAD"], capture_output=True,
                          text=True, check=True).stdout.strip()
    return entries, head


def verify_one(task: dict, metadata_dir: Path) -> tuple[dict, dict]:
    owner_repo = task["repo"]
    commit = task["base_commit"]
    base = f"https://api.github.com/repos/{owner_repo}/git"
    commit_meta = curl_json(f"{base}/commits/{commit}", metadata_dir / f"{task['qid']}-commit.json")
    tree_sha = commit_meta["tree"]["sha"]
    tree_meta = curl_json(
        f"{base}/trees/{tree_sha}?recursive=1", metadata_dir / f"{task['qid']}-tree.json"
    )
    if tree_meta.get("truncated"):
        raise RuntimeError(f"recursive tree truncated for {task['qid']}")
    official = {
        item["path"]: (str(item["mode"]), str(item["sha"]))
        for item in tree_meta.get("tree", []) if item.get("type") == "blob"
    }
    corpus = set(corpus_paths(owner_repo))
    official_indexed = set(official) & corpus
    local, local_head = local_tree(Path(task["source_tree"]))
    missing = sorted(set(official) - set(local))
    extra = sorted(set(local) - set(official))
    common = set(official) & set(local)
    mismatched = sorted(path for path in common if official[path][1] != local[path])
    source_missing_indexed = sorted(official_indexed - set(local))
    source_mismatched_indexed = sorted(path for path in official_indexed & set(local)
                                       if official[path][1] != local[path])

    # Obtain exact bytes for indexable paths that the Windows extraction changed
    # or omitted. GitHub blob responses carry base64 content; cache by Git SHA.
    blob_dir = gitobjects.mirror_path(owner_repo) / "blob-cache"
    blob_dir.mkdir(parents=True, exist_ok=True)
    for path in [*source_missing_indexed, *source_mismatched_indexed]:
        sha = official[path][1]
        if (blob_dir / sha).exists():
            continue
        payload = curl_json(
            f"{base}/blobs/{sha}", metadata_dir / f"{task['qid']}-blob-{sha}.json"
        )
        data = base64.b64decode(payload["content"].replace("\n", ""))
        if gitobjects.blob_sha(data) != sha:
            raise RuntimeError(f"GitHub blob hash mismatch for {owner_repo}@{commit}:{path}")
        (blob_dir / sha).write_bytes(data)

    unresolved_indexed = []
    for path in [*source_missing_indexed, *source_mismatched_indexed]:
        sha = official[path][1]
        cached = blob_dir / sha
        if not cached.exists() or gitobjects.blob_sha(cached.read_bytes()) != sha:
            unresolved_indexed.append(path)
    indexable_matched = len(official_indexed) - len(unresolved_indexed)
    verified = not unresolved_indexed

    row = {
        "qid": task["qid"], "repo": owner_repo, "base_commit": commit,
        "source_git_head": local_head, "tree_sha": tree_sha,
        "git_files": len(official), "source_files": len(local),
        "content_matched": len(common) - len(mismatched), "content_mismatch": len(mismatched),
        "missing_files": len(missing), "extra_files": len(extra),
        "indexable_paths": len(official_indexed),
        "indexable_content_matched": indexable_matched,
        "indexable_content_mismatch": len(unresolved_indexed),
        "indexable_missing": len(unresolved_indexed),
        "source_checkout_indexable_mismatch": len(source_mismatched_indexed),
        "source_checkout_indexable_missing": len(source_missing_indexed),
        "content_consistency": round(indexable_matched / len(official_indexed), 6) if official_indexed else 1.0,
        "completeness": round((len(official_indexed) - len(unresolved_indexed)) / len(official_indexed), 6)
        if official_indexed else 1.0,
        "full_tree_exact": verified and not missing and not extra and not mismatched,
        "status": "verified_indexable" if verified else "verified_with_indexable_differences",
        "notes": "; ".join([
            *("nonindexed_missing: " + p for p in missing[:3]),
            *("nonindexed_mismatch: " + p for p in mismatched[:3]),
            *("source_indexed_missing_exact_blob_cached: " + p for p in source_missing_indexed[:3]),
            *("source_indexed_mismatch_exact_blob_cached: " + p for p in source_mismatched_indexed[:3]),
            *("unresolved_indexed: " + p for p in unresolved_indexed[:3]),
        ]),
    }
    record = {
        "verified": verified, "tree_sha": tree_sha, "source_root": str(Path(task["source_tree"])),
        "source_git_head": local_head, "entries": {path: [mode, sha] for path, (mode, sha) in official.items()},
        "path_count": len(official), "content_matched": row["content_matched"],
        "content_mismatch": row["content_mismatch"], "missing_files": row["missing_files"],
        "extra_files": row["extra_files"], "indexable_paths": row["indexable_paths"],
        "indexable_content_matched": row["indexable_content_matched"],
        "indexable_content_mismatch": row["indexable_content_mismatch"],
        "indexable_missing": row["indexable_missing"],
    }
    return row, record


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="scripts/repair/tasks_all.json")
    ap.add_argument("--metadata-dir", default=".scratch/gitmeta")
    ap.add_argument("--output", default="results/eval/stage2_task_git_integrity.csv")
    args = ap.parse_args()
    tasks = read_json(ROOT / args.tasks)
    rows = []
    by_repo: dict[str, dict] = {}
    for task in tasks:
        row, record = verify_one(task, ROOT / args.metadata_dir)
        rows.append(row)
        by_repo.setdefault(task["repo"], {})[task["base_commit"]] = record
        print(f"{task['qid']}: {row['status']} files={row['git_files']} "
              f"matched={row['content_matched']} missing={row['missing_files']} "
              f"extra={row['extra_files']} mismatch={row['content_mismatch']}", flush=True)
    for repo, commits in by_repo.items():
        mirror = gitobjects.mirror_path(repo)
        sidecar = mirror / "verified-trees.json"
        existing = {"commits": {}}
        if sidecar.exists():
            existing = read_json(sidecar)
            existing.setdefault("commits", {})
        existing["commits"].update(commits)
        write_json(sidecar, existing)
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
