"""Populate bare partial Git mirrors for the indexed snapshots.

Verifying a base-commit view needs the real tree of that commit. Full history
clones are too large for the available time and bandwidth, so this script
creates one bare repository per project and shallow-fetches only the commits
listed in the snapshot manifest, with blob filtering so only commit and tree
objects travel over the network.

Running the script again only fetches commits that are still missing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app import paths  # noqa: E402


def run_git(
    mirror: Path, *args: str, timeout: int = 600, lazy: bool = False
) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    if not lazy:
        env["GIT_NO_LAZY_FETCH"] = "1"
    return subprocess.run(
        ["git", "-C", str(mirror), *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def has_commit(mirror: Path, commit: str) -> bool:
    return run_git(mirror, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0


def ensure_mirror(repo: str) -> Path:
    mirror = paths.GITMIRROR / f"{paths.repo_slug(repo)}.git"
    if not mirror.exists():
        mirror.parent.mkdir(parents=True, exist_ok=True)
        run_git(mirror.parent, "init", "--bare", "-q", str(mirror))
        remote = f"https://github.com/{repo}.git"
        run_git(mirror, "remote", "add", "origin", remote)
    return mirror


def fetch(repo: str, commits: list[str], chunk: int = 8) -> dict:
    mirror = ensure_mirror(repo)
    missing = [commit for commit in commits if not has_commit(mirror, commit)]
    result = {"repo": repo, "requested": len(commits), "already_present": len(commits) - len(missing), "fetched": 0, "failed": []}
    started = time.perf_counter()
    for start in range(0, len(missing), chunk):
        batch = missing[start : start + chunk]
        attempt = run_git(
            mirror,
            "fetch",
            "--depth=1",
            "--filter=blob:none",
            "origin",
            *batch,
            lazy=True,
        )
        if attempt.returncode != 0:
            for commit in batch:
                single = run_git(
                    mirror,
                    "fetch",
                    "--depth=1",
                    "--filter=blob:none",
                    "origin",
                    commit,
                    lazy=True,
                )
                if single.returncode == 0:
                    result["fetched"] += 1
                else:
                    result["failed"].append(commit)
        else:
            result["fetched"] += len(batch)
        print(
            f"  {repo}: {min(start + chunk, len(missing))}/{len(missing)} commits "
            f"({time.perf_counter() - started:.1f}s)",
            flush=True,
        )
    result["seconds"] = round(time.perf_counter() - started, 1)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=paths.REPOS / "manifest.json")
    parser.add_argument("--repos", default=None, help="comma separated repository filter")
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text())
    wanted = set(args.repos.split(",")) if args.repos else None
    grouped: dict[str, list[str]] = defaultdict(list)
    for info in manifest.values():
        if wanted and info["repo"] not in wanted:
            continue
        grouped[info["repo"]].append(info["full_commit"])

    results = []
    for repo, commits in sorted(grouped.items()):
        print(f"=== {repo}: {len(commits)} commits ===", flush=True)
        results.append(fetch(repo, sorted(set(commits))))

    text = json.dumps(results, indent=2)
    print(text)
    if args.output:
        args.output.write_text(text)


if __name__ == "__main__":
    main()
