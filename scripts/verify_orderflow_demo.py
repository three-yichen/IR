"""Verify the OrderFlow demo: Git history, Base failures and Gold success.

Usage:
    python scripts/verify_orderflow_demo.py

The script never edits the demo repository. It copies the project to a temporary
directory, applies the reference patch there, and runs pytest.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


CASE_ROOT = Path(__file__).resolve().parents[1] / "test_cases" / "codeir_orderflow_demo"
REPO = CASE_ROOT / "repository"
PATCH = CASE_ROOT / "reference" / "gold.patch"
PASSED = re.compile(r"(\d+) passed")
FAILED = re.compile(r"(\d+) failed")


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True)


def pytest_counts(root: Path) -> tuple[int, int, str]:
    proc = run([sys.executable, "-m", "pytest", "-q"], root)
    text = proc.stdout + proc.stderr
    tail = text.strip().splitlines()[-1] if text.strip() else ""
    passed = PASSED.search(tail)
    failed = FAILED.search(tail)
    if not passed:
        raise RuntimeError("could not parse pytest summary:\n" + text[-4000:])
    return int(passed.group(1)), int(failed.group(1)) if failed else 0, text


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    git = run(["git", "-C", str(REPO), "log", "--format=%H%x09%s", "--reverse"], Path.cwd())
    if git.returncode != 0:
        raise SystemExit("repository is not a Git checkout: " + git.stderr)
    commits = [line.split("\t", 1) for line in git.stdout.splitlines() if line]
    status = run(["git", "-C", str(REPO), "status", "--porcelain=v1"], Path.cwd())
    passed, failed, output = pytest_counts(REPO)
    with tempfile.TemporaryDirectory(prefix="orderflow-gold-") as temporary:
        copy = Path(temporary) / "repository"
        shutil.copytree(REPO, copy)
        applied = run(["git", "-C", str(copy), "apply", "--binary", str(PATCH)], Path.cwd())
        if applied.returncode != 0:
            raise SystemExit("gold patch failed to apply: " + applied.stderr)
        gold_passed, gold_failed, _ = pytest_counts(copy)
    report = {
        "commits": [{"commit": commit, "subject": subject} for commit, subject in commits],
        "clean_worktree": not status.stdout.strip(),
        "base": {"passed": passed, "failed": failed},
        "gold": {"passed": gold_passed, "failed": gold_failed},
        "ok": (
            len(commits) >= 3 and not status.stdout.strip()
            and failed == 2 and passed == 11
            and gold_failed == 0 and gold_passed == 13
        ),
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"commits: {len(commits)}")
        for commit, subject in commits:
            print(f"  {commit[:10]} {subject}")
        print(f"clean worktree: {report['clean_worktree']}")
        print(f"base: {passed} passed, {failed} failed")
        print(f"gold: {gold_passed} passed, {gold_failed} failed")
        print("result: " + ("PASS" if report["ok"] else "FAIL"))
        if not report["ok"]:
            print(output[-3000:])
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

