"""Shared paths and IO for the failure-feedback retrieval experiment.

Isolation rule enforced here: query/issue text and repository snapshots are safe to
use for retrieval and repair; gold patches, gold file lists and FAIL_TO_PASS test
names live only under WORK/gold and are read by scripts/feedback/metrics.py and
scripts/feedback/evaluate.py. Retrieval and repair never import gold_api.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO_ROOT = Path("/mnt/f/IR/IR")
WORK = Path(os.environ.get("FEEDBACK_WORK", "/home/three/ir-work/feedback"))
RUNS = Path(os.environ.get("FEEDBACK_RUNS", str(REPO_ROOT / ".scratch/fb_runs")))
RESULTS = REPO_ROOT / "results/feedback"
GOLD = WORK / "gold"
DATASET = Path("/home/three/ir-work/datasets/SWEbenchCodeRetrieval")
METADATA = Path("/home/three/ir-work/datasets/swebench_metadata/swebench-test.parquet")
LOCAGENT_SRC = Path("/home/three/ir-work/src/LocAgent")
MODEL = "/home/three/ir-work/models/SweRankEmbed-Small"
CODEX = "/mnt/f/Tools/codex-bin/codex.exe"

# Windows-visible form of a path under /mnt/f, used when handing a work tree to codex.exe
def windows_path(p: Path) -> str:
    s = str(p)
    if s.startswith("/mnt/") and len(s) > 6:
        drive = s[5].upper()
        return drive + ":" + s[6:].replace("/", "\\")
    raise ValueError(f"cannot convert {p} to a Windows path")


def read_json(path: Path):
    return json.loads(Path(path).read_text())


def write_json(path: Path, payload) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def selection() -> dict:
    return read_json(WORK / "selection.json")


def task_dir(qid: str, *parts: str) -> Path:
    d = RUNS / qid
    for part in parts:
        d = d / part
    return d


def docker(args: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    cmd = ["docker", *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)

