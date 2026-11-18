"""Materialise the pinned base-commit source trees used for repair and testing.

Runs on the shared /mnt/f workspace. Archive extraction and git plumbing are done
with the Windows binaries (tar.exe, git.exe) because the WSL drvfs mount is very slow
for many small files; the result is a normal git repository on disk.

Each task gets RUNS/<qid>/repo: upstream source at the SWE-bench base commit, with a
single synthetic baseline commit. No upstream history or future commits exist, and
the SWE-bench test patch is never placed in this tree.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import REPO_ROOT, RUNS, WORK, read_json, windows_path  # noqa: E402

TARBALLS = REPO_ROOT / ".scratch/tarballs"
TAR = "/mnt/c/Windows/system32/tar.exe"
GIT = "/mnt/d/Git/cmd/git.exe"
GIT_ENV = {"GIT_AUTHOR_NAME": "feedback-experiment", "GIT_AUTHOR_EMAIL": "fb@example.invalid",
           "GIT_COMMITTER_NAME": "feedback-experiment", "GIT_COMMITTER_EMAIL": "fb@example.invalid"}


def win(p: Path) -> str:
    return windows_path(Path(p))


def run(cmd: list[str], cwd: Path | None = None, env: dict | None = None, timeout: int = 1800) -> str:
    full_env = {**os.environ, **(env or {})}
    out = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                         env=full_env, timeout=timeout)
    if out.returncode != 0:
        raise RuntimeError(f"{cmd[:3]} failed ({out.returncode}): {out.stdout[-800:]} {out.stderr[-800:]}")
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
        run([TAR, "-xzf", win(tarball), "-C", win(staging)])
        roots = [p for p in staging.iterdir() if p.is_dir()]
        if len(roots) != 1:
            raise SystemExit(f"unexpected tarball layout for {qid}: {roots}")
        if repo.exists():
            shutil.rmtree(repo)
        run([TAR, "-xzf", win(tarball), "-C", win(staging)]) if False else None
        roots[0].rename(repo)
        shutil.rmtree(staging)

        run([GIT, "init", "-q"], cwd=repo)
        run([GIT, "add", "-A"], cwd=repo)
        run([GIT, "commit", "-q", "-m", f"base commit {task['base_commit']}", "--no-gpg-sign"], cwd=repo, env=GIT_ENV)
        digest = hashlib.sha256(tarball.read_bytes()).hexdigest()
        (target / "tarball.sha256").write_text(digest + "\n")
        head = run([GIT, "rev-parse", "HEAD"], cwd=repo).strip()
        print("ready", qid, "baseline", head[:8], "sha256", digest[:16])


if __name__ == "__main__":
    main()

