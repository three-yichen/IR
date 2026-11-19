"""Verify and, where needed, repair base-commit work trees byte by byte.

The Stage-2 repair environments were produced by extracting Windows tarballs, which
silently changed some files (CRLF, missing static assets, non UTF-8 test fixtures).
This module compares every tracked path of a work tree against the real Git commit in
the local mirror using raw blob hashes (no EOL normalisation), repairs differences
from Git objects, and then re-commits the tree so the work tree, the index and HEAD
all agree with the upstream commit.

Usage:
    python -m scripts.repair.verify_source_trees --tasks ... --repair --report ...
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MIRROR = Path("/home/three/ir-work/gitmirror")


def git(args: list[str], *, cwd: Path | None = None, timeout: int = 1200,
        check: bool = True, binary: bool = False) -> subprocess.CompletedProcess:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=timeout,
                          text=not binary)
    if check and proc.returncode != 0:
        detail = proc.stderr if not binary else proc.stderr[-600:]
        raise RuntimeError(f"git {args[0] if args else ''} failed: {detail}")
    return proc


def mirror_for(repo: str, mirror_root: Path) -> Path:
    return Path(mirror_root) / (repo.replace("/", "__") + ".git")


def expected_entries(mirror: Path, commit: str) -> dict[str, tuple[str, str]]:
    output = git(["-C", str(mirror), "ls-tree", "-r", "-z", commit]).stdout
    entries: dict[str, tuple[str, str]] = {}
    for record in output.split("\0"):
        if not record.strip():
            continue
        meta, path = record.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind == "blob":
            entries[path] = (mode, sha)
    return entries


def blob_sha(payload: bytes) -> str:
    digest = hashlib.sha1()
    digest.update(b"blob %d\0" % len(payload))
    digest.update(payload)
    return digest.hexdigest()


def _hash_one(root: Path, path: str) -> tuple[str, str | None]:
    target = root / path
    try:
        if target.is_symlink():
            payload = os.readlink(target).encode("utf-8", "surrogateescape")
        else:
            payload = target.read_bytes()
    except OSError:
        return path, None
    return path, blob_sha(payload)


def worktree_hashes(root: Path, paths: list[str], workers: int = 16) -> dict[str, str]:
    """Hash work-tree bytes against Git blob ids.

    The Windows mount serves many small reads in parallel far faster than one at a
    time, so the scan fans out; malformed files are reported as missing.
    """
    hashes: dict[str, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for path, sha in pool.map(lambda item: _hash_one(root, item), paths):
            if sha is not None:
                hashes[path] = sha
    return hashes


def scan(root: Path, expected: dict[str, tuple[str, str]]) -> dict:
    on_disk: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [name for name in dirnames if name != ".git"]
        base = Path(dirpath)
        for name in filenames:
            on_disk.add((base / name).relative_to(root).as_posix())
    expected_paths = set(expected)
    present = sorted(expected_paths & on_disk)
    missing = sorted(expected_paths - on_disk)
    hashes = worktree_hashes(root, present)
    mismatch = [path for path in present if hashes.get(path) != expected[path][1]]
    extra = sorted(on_disk - expected_paths)
    return {"missing": missing, "mismatch": sorted(mismatch), "extra": extra,
            "tracked": len(expected)}


def blob_bytes(mirror: Path, sha: str) -> bytes:
    proc = git(["-C", str(mirror), "cat-file", "blob", sha], binary=True, timeout=600)
    return proc.stdout


def restore(root: Path, mirror: Path, path: str, mode: str, sha: str) -> str:
    payload = blob_bytes(mirror, sha)
    target = root / path
    if target.is_symlink() or target.exists():
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    if mode == "120000":
        try:
            target.symlink_to(payload.decode("utf-8", "surrogateescape"))
        except OSError:
            return f"symlink-failed:{path}"
    else:
        target.write_bytes(payload)
        target.chmod(0o755 if mode == "100755" else 0o644)
    return f"restored:{path}"


def index_entries(root: Path) -> dict[str, tuple[str, str]]:
    output = git(["-C", str(root), "ls-files", "-s", "-z"]).stdout
    entries: dict[str, tuple[str, str]] = {}
    for record in output.split("\0"):
        if not record.strip():
            continue
        meta, path = record.split("\t", 1)
        mode, sha, _stage = meta.split()
        entries[path] = (mode, sha)
    return entries


def align_git(root: Path, expected: dict[str, tuple[str, str]], expected_tree: str,
              commit: str) -> None:
    """Make the index and HEAD match the upstream tree.

    Content differences are staged from the work tree; executable-bit differences are
    written straight into the index because the Windows mount does not preserve them.
    """
    attributes = root / ".git" / "info" / "attributes"
    attributes.parent.mkdir(parents=True, exist_ok=True)
    attributes.write_text("* -text -crlf -filter -ident\n")
    for key, value in (("core.autocrlf", "false"), ("core.safecrlf", "false"),
                       ("core.eol", "lf"), ("user.name", "stage2-harness"),
                       ("user.email", "stage2@local")):
        git(["config", key, value], cwd=root)
    index = index_entries(root)
    content = [path for path, (mode, sha) in expected.items()
               if index.get(path, ("", ""))[1] != sha]
    if content:
        git(["add", "-f", "--", *content], cwd=root)
    index = index_entries(root)
    executable = [path for path, (mode, sha) in expected.items()
                  if mode == "100755" and index.get(path, ("", ""))[0] == "100644"]
    plain = [path for path, (mode, sha) in expected.items()
             if mode == "100644" and index.get(path, ("", ""))[0] == "100755"]
    if executable:
        git(["update-index", "--chmod=+x", "--", *executable], cwd=root)
    if plain:
        git(["update-index", "--chmod=-x", "--", *plain], cwd=root)
    head_tree = git(["rev-parse", "HEAD^{tree}"], cwd=root).stdout.strip()
    tree = git(["write-tree"], cwd=root).stdout.strip()
    if tree == expected_tree and head_tree != expected_tree:
        git(["commit", "-q", "--no-verify", "-m", f"Stage 2 base tree @ {commit}"], cwd=root)


def verify_task(task: dict, mirror_root: Path, repair: bool) -> dict:
    qid, repo, commit = task["qid"], task["repo"], task["base_commit"]
    root = Path(task["source_tree"])
    mirror = mirror_for(repo, mirror_root)
    started = time.time()
    if os.environ.get("STAGE2_EXPECTED_FROM_HEAD") == "1":
        # The sympy mirror is a tree-filtered partial clone whose missing trees would
        # need a full-history download. Its base trees were already proven identical to
        # the GitHub commit tree, so the committed tree itself is the reference.
        expected_tree = git(["-C", str(root), "rev-parse", "HEAD^{tree}"]).stdout.strip()
        expected = expected_entries(root, "HEAD")
        expected_source = "repo-head-prior-github-verification"
    else:
        expected = expected_entries(mirror, commit)
        expected_tree = git(["-C", str(mirror), "rev-parse", f"{commit}^{{tree}}"]).stdout.strip()
        expected_source = "mirror-commit-tree"
    before = scan(root, expected)
    actions: list[str] = []
    after = before
    if repair:
        for path in before["missing"] + before["mismatch"]:
            mode, sha = expected[path]
            actions.append(restore(root, mirror, path, mode, sha))
        for path in before["extra"]:
            (root / path).unlink(missing_ok=True)
            actions.append(f"removed:{path}")
        align_git(root, expected, expected_tree, commit)
        after = scan(root, expected)
    head_tree = git(["-C", str(root), "rev-parse", "HEAD^{tree}"]).stdout.strip()
    status = git(["-C", str(root), "status", "--porcelain"]).stdout.strip()
    return {
        "qid": qid,
        "repo": repo,
        "base_commit": commit,
        "source_tree": str(root),
        "expected_tree": expected_tree,
        "expected_source": expected_source,
        "head_tree": head_tree,
        "tree_matches_commit": head_tree == expected_tree,
        "tracked_paths": after["tracked"],
        "missing_before": len(before["missing"]),
        "mismatch_before": len(before["mismatch"]),
        "extra_before": len(before["extra"]),
        "missing_after": len(after["missing"]),
        "mismatch_after": len(after["mismatch"]),
        "extra_after": len(after["extra"]),
        "byte_exact": not (after["missing"] or after["mismatch"] or after["extra"]),
        "worktree_clean": not status,
        "repaired": len([a for a in actions if a.startswith("restored")]),
        "symlink_failures": len([a for a in actions if a.startswith("symlink-failed")]),
        "detail": "; ".join(actions[:10]),
        "seconds": round(time.time() - started, 2),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(ROOT / "scripts/repair/tasks_all.json"))
    ap.add_argument("--mirror", default=str(DEFAULT_MIRROR))
    ap.add_argument("--repair", action="store_true")
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--report", default=str(ROOT / "results/eval/stage2_source_trees.csv"))
    args = ap.parse_args()

    tasks = json.loads(Path(args.tasks).read_text())
    if args.qids:
        tasks = [task for task in tasks if task["qid"] in set(args.qids)]
    rows = []
    for task in tasks:
        row = verify_task(task, Path(args.mirror), args.repair)
        rows.append(row)
        print(json.dumps({k: row[k] for k in ("qid", "byte_exact", "tree_matches_commit",
                                              "missing_before", "mismatch_before", "extra_before",
                                              "repaired", "symlink_failures", "seconds")}),
              flush=True)
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    failures = [row for row in rows if not row["byte_exact"]]
    if failures:
        print(f"{len(failures)} tree(s) not byte exact", file=sys.stderr)


if __name__ == "__main__":
    main()
