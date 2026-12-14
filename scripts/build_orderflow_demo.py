"""Rebuild the OrderFlow demo repository from the versioned snapshots.

The case keeps three source snapshots under source/ so the target repository can be
regenerated with a clean, meaningful three-commit history. The reference answer stays
outside the target repository.

Usage:
    python scripts/build_orderflow_demo.py
    python scripts/build_orderflow_demo.py --force
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

CASE = Path(__file__).resolve().parents[1] / "test_cases" / "codeir_orderflow_demo"
REPO = CASE / "repository"
SOURCE = CASE / "source"
COMMITS = (
    ("v1.0", "v1.0: initial order, inventory and payment workflow", "2026-01-12T09:15:00+08:00"),
    ("v1.1", "v1.1: support partial dispatch and shipment delivery tracking", "2026-01-20T14:40:00+08:00"),
    ("v1.1.1", "v1.1.1: add request handlers and improve dispatch test coverage", "2026-01-27T11:05:00+08:00"),
)
GIT_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "OrderFlow Maintainers",
    "GIT_AUTHOR_EMAIL": "maintainers@orderflow.example",
    "GIT_COMMITTER_NAME": "OrderFlow Maintainers",
    "GIT_COMMITTER_EMAIL": "maintainers@orderflow.example",
}


def run(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=REPO, capture_output=True, text=True, env=env)


def git(*args: str, env: dict | None = None) -> str:
    proc = run(["git", *args], env=env)
    if proc.returncode != 0:
        raise RuntimeError("git " + " ".join(args) + " failed: " + (proc.stderr or proc.stdout))
    return proc.stdout.strip()


def replace_tree(snapshot: Path) -> None:
    for path in REPO.iterdir():
        if path.name == ".git":
            continue
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    for path in snapshot.rglob("*"):
        if path.is_dir() or any(part in {"__pycache__", ".pytest_cache"} for part in path.parts):
            continue
        target = REPO / path.relative_to(snapshot)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if not SOURCE.is_dir():
        raise SystemExit("missing source snapshots: " + str(SOURCE))
    if (REPO / ".git").exists():
        if not args.force:
            raise SystemExit("repository already has Git history; pass --force to rebuild")
        shutil.rmtree(REPO)
    REPO.mkdir(parents=True)
    git("init", "-q", "-b", "main")
    git("config", "core.autocrlf", "false")
    git("config", "user.name", "OrderFlow Maintainers")
    git("config", "user.email", "maintainers@orderflow.example")
    for name, message, date in COMMITS:
        replace_tree(SOURCE / name)
        git("add", "-A")
        env = {**GIT_ENV, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        proc = run(["git", "commit", "--no-gpg-sign", "-m", message], env=env)
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr or proc.stdout)
        print(name, git("rev-parse", "HEAD"))
    print("status", git("status", "--porcelain=v1") or "clean")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

