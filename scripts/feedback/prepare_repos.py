"""Extract the pinned base-commit source trees used for repair and testing.

Each task gets RUNS/<qid>/repo: the upstream source at the SWE-bench base commit,
re-initialised as a single-commit git repository. No upstream history, branches or
future commits are available to the repair agent, and the SWE-bench test patch is
never placed in this tree.
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import REPO_ROOT, RUNS, WORK, read_json  # noqa: E402

TARBALLS = REPO_ROOT / ".scratch/tarballs"
GIT_ENV = {"GIT_AUTHOR_NAME": "feedback-experiment", "GIT_AUTHOR_EMAIL": "fb@example.invalid",
           "GIT_COMMITTER_NAME": "feedback-experiment", "GIT_COMMITTER_EMAIL": "fb@example.invalid"}


def run(cmd: list[str], cwd: Path, env: dict | None = None) -> str:
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True,
                         env={**__import__("os").environ, **(env or {})}, check=True)
    return out.stdout


def main() -> None:
    sel = read_json(WORK / "selection.json")
    for task in sel["selected"]:
        qid = task["qid"]
        target = RUNS / qid
        repo = target / "repo"
        if (repo / ".git").exists():
            print("exists", qid)
            continue
        tarball = TARBALLS / f"{qid}.tar.gz"
        if not tarball.exists():
            print("skip: missing tarball", tarball)
            continue
        target.mkdir(parents=True, exist_ok=True)
        staging = target / "_extract"
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir()
        with tarfile.open(tarball) as tf:
            tf.extractall(staging)
        roots = [p for p in staging.iterdir() if p.is_dir()]
        if len(roots) != 1:
            raise SystemExit(f"unexpected tarball layout for {qid}: {roots}")
        if repo.exists():
            shutil.rmtree(repo)
        roots[0].rename(repo)
        shutil.rmtree(staging)

        init = subprocess.run(["git", "init", "-q"], cwd=repo, capture_output=True, text=True)
        if init.returncode != 0:
            raise SystemExit(init.stderr)
        run(["git", "add", "-A"], repo)
        run(["git", "commit", "-q", "-m", f"base commit {task['base_commit']}", "--no-gpg-sign"], repo, GIT_ENV)
        digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
        (target / "tarball.sha256").write_text(digest + "\n")
        files = sum(1 for p in repo.rglob("*") if p.is_file() and ".git" not in p.parts)
        print("ready", qid, "files", files, "sha256", digest[:16])


if __name__ == "__main__":
    main()

