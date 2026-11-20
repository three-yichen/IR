"""Materialize byte-exact base-commit working trees for the Stage-2 repair matrix.

Windows tarball extraction produced trees that differed from the upstream commit
(missing static files, CRLF conversions, non UTF-8 fixtures). Those trees cannot be
used for a repair experiment because the agent would see code that never existed in
the commit under study. This module rebuilds every task tree from the local Git
mirror instead:

    git archive <base_commit> | tar -x    (raw blob bytes, no EOL conversion)
    git init + "git add -A -f" + commit

and then proves the result by comparing the tree id of the created commit with the
tree id of the real base commit. Identical ids mean every tracked path, including
symlinks and test fixtures, has exactly the committed bytes.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MIRROR = Path("/home/three/ir-work/gitmirror")


def mirror_for(repo: str, mirror_root: Path) -> Path:
    return Path(mirror_root) / (repo.replace("/", "__") + ".git")


def git(args: list[str], *, cwd: Path | None = None, timeout: int = 3600,
        check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                          timeout=timeout)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr[-800:]}")
    return proc


def tree_entries(repo_or_dir: Path, revision: str) -> dict[str, tuple[str, str]]:
    output = git(["-C", str(repo_or_dir), "ls-tree", "-r", "-z", revision]).stdout
    entries: dict[str, tuple[str, str]] = {}
    for record in output.split("\0"):
        if not record.strip():
            continue
        meta, path = record.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind != "blob":
            continue
        entries[path] = (mode, sha)
    return entries


def blob_bytes(mirror: Path, sha: str) -> bytes:
    proc = subprocess.run(["git", "-C", str(mirror), "cat-file", "blob", sha],
                          capture_output=True, timeout=600)
    if proc.returncode != 0:
        raise RuntimeError(f"cannot read blob {sha}: {proc.stderr[-400:]!r}")
    return proc.stdout


def extract_archive(mirror: Path, commit: str, dst: Path) -> None:
    if dst.exists():
        shutil.rmtree(dst, ignore_errors=True)
    dst.mkdir(parents=True, exist_ok=True)
    git_error = ""
    if os.environ.get("IR_PREFER_CODELOAD") != "1":
        pipeline = "git -C %s archive %s | tar -x -C %s" % (
            shlex.quote(str(mirror)), shlex.quote(commit), shlex.quote(str(dst)))
        proc = subprocess.run(["bash", "-lc", pipeline], capture_output=True, text=True,
                              timeout=3600)
        if proc.returncode == 0:
            return
        git_error = proc.stderr[-800:]
    # Partial mirrors deliberately omit blobs. GitHub's lazy object endpoint can
    # fail independently of the repository, so use the pinned codeload archive as
    # a byte source. build_task still proves the result against the mirror tree and
    # repairs any archive omissions before accepting it.
    remote = git(["-C", str(mirror), "config", "--get", "remote.origin.url"],
                 check=False).stdout.strip()
    match = re.search(r"github[.]com[/:]([^/]+)/([^/]+?)(?:[.]git)?$", remote)
    if not match:
        raise RuntimeError(f"archive extraction failed: {git_error}")
    owner, repo = match.groups()
    cache = mirror.parent / f"{owner}__{repo}-{commit}.tar.gz"
    if not cache.exists():
        downloaded = subprocess.run(
            ["curl", "--http1.1", "-L", "--fail", "--retry", "5", "--max-time", "600",
             "-sS", f"https://codeload.github.com/{owner}/{repo}/tar.gz/{commit}", "-o", str(cache)],
            capture_output=True, text=True, timeout=660,
        )
        if downloaded.returncode != 0:
            raise RuntimeError(f"Git and GitHub archive extraction failed: {downloaded.stderr[-800:]}")
    extracted = subprocess.run(
        ["tar", "-x", "-z", "-f", str(cache), "--strip-components=1", "-C", str(dst)],
        capture_output=True, text=True, timeout=600,
    )
    if extracted.returncode != 0:
        raise RuntimeError(f"GitHub archive extraction failed: {extracted.stderr[-800:]}")


def repair_path(mirror: Path, dst: Path, path: str, mode: str, sha: str) -> str:
    """Recreate one path from the exact blob stored in the mirror."""
    blob = blob_bytes(mirror, sha)
    target = dst / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink() or target.exists():
        target.unlink()
    if mode == "120000":
        target.symlink_to(blob.decode("utf-8", "surrogateescape"))
    else:
        target.write_bytes(blob)
        target.chmod(0o755 if mode == "100755" else 0o644)
    return path


def commit_tree(dst: Path, qid: str, commit: str) -> None:
    git(["init", "-q", "-b", "stage2-base"], cwd=dst)
    for key, value in (("core.autocrlf", "false"), ("core.safecrlf", "false"),
                       ("core.eol", "lf"), ("core.symlinks", "true"), ("core.filemode", "true"),
                       ("gc.auto", "0"),
                       ("user.name", "stage2-harness"),
                       ("user.email", "stage2@local")):
        git(["config", key, value], cwd=dst)
    attributes = dst / ".git" / "info" / "attributes"
    attributes.parent.mkdir(parents=True, exist_ok=True)
    # Disable every conversion so the index stores the bytes the agent will edit.
    attributes.write_text("* -text -crlf -filter -ident\n")
    git(["add", "-A", "-f"], cwd=dst)
    git(["commit", "-q", "--no-verify", "-m", f"Stage 2 base tree for {qid} @ {commit}"], cwd=dst)


def build_task(task: dict, mirror_root: Path, out_root: Path) -> dict:
    qid, repo, commit = task["qid"], task["repo"], task["base_commit"]
    mirror = mirror_for(repo, mirror_root)
    dst = Path(out_root) / qid
    started = time.time()
    if not mirror.exists():
        raise RuntimeError(f"missing mirror for {repo}: {mirror}")
    git(["-C", str(mirror), "cat-file", "-e", f"{commit}^{{commit}}"])
    expected_tree = git(["-C", str(mirror), "rev-parse", f"{commit}^{{tree}}"]).stdout.strip()
    expected = tree_entries(mirror, commit)

    extract_archive(mirror, commit, dst)
    commit_tree(dst, qid, commit)
    actual_tree = git(["-C", str(dst), "rev-parse", "HEAD^{tree}"]).stdout.strip()
    actual = tree_entries(dst, "HEAD")

    repaired: list[str] = []
    if actual_tree != expected_tree:
        differing = sorted(path for path in set(expected) | set(actual)
                           if expected.get(path) != actual.get(path))
        for path in differing:
            if path not in expected:
                continue
            mode, sha = expected[path]
            repaired.append(repair_path(mirror, dst, path, mode, sha))
        git(["add", "-A", "-f"], cwd=dst)
        git(["commit", "-q", "--amend", "--no-verify", "-m",
             f"Stage 2 base tree for {qid} @ {commit}"], cwd=dst)
        actual_tree = git(["-C", str(dst), "rev-parse", "HEAD^{tree}"]).stdout.strip()
        actual = tree_entries(dst, "HEAD")

    differing = sorted(path for path in set(expected) | set(actual)
                       if expected.get(path) != actual.get(path))
    status = git(["-C", str(dst), "status", "--porcelain"], cwd=dst).stdout.strip()
    symlinks_expected = sum(1 for mode, _ in expected.values() if mode == "120000")
    return {
        "qid": qid,
        "repo": repo,
        "base_commit": commit,
        "source_tree": str(dst),
        "expected_tree": expected_tree,
        "materialized_tree": actual_tree,
        "exact": actual_tree == expected_tree,
        "tracked_paths": len(expected),
        "materialized_paths": len(actual),
        "symlinks": symlinks_expected,
        "repaired_paths": len(repaired),
        "differing_paths": len(differing),
        "diff_sample": "; ".join(differing[:8]),
        "worktree_clean": not status,
        "git_status": status[:500],
        "seconds": round(time.time() - started, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(ROOT / "scripts/repair/tasks_all.json"))
    ap.add_argument("--mirror", default=str(DEFAULT_MIRROR))
    ap.add_argument("--out", default=str(ROOT / ".scratch/stage2_src"))
    ap.add_argument("--report", default=str(ROOT / "results/eval/stage2_source_trees.csv"))
    ap.add_argument("--qids", nargs="*")
    args = ap.parse_args()

    tasks = json.loads(Path(args.tasks).read_text())
    if args.qids:
        tasks = [task for task in tasks if task["qid"] in set(args.qids)]
    rows = []
    for task in tasks:
        row = build_task(task, Path(args.mirror), Path(args.out))
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("qid", "exact", "expected_tree", "materialized_tree",
                                              "tracked_paths", "repaired_paths", "seconds")}),
              flush=True)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    failures = [row for row in rows if not row["exact"]]
    if failures:
        print(f"{len(failures)} tree(s) still differ from the base commit", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
