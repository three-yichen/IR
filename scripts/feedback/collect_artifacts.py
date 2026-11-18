"""Copy the per-task experiment artifacts into the repository.

Large third-party source trees stay outside the repository; patches, prompts, codex
event logs, test logs and result records are copied under results/feedback/<qid>/.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import RESULTS, RUNS, WORK, read_json  # noqa: E402

KEEP = [
    "retrieval.json", "patch.diff", "repair.json", "prompt.md", "result.json",
    "tests_r1.log", "tests_baseline.log", "tests_r2a.log", "tests_r2b.log",
    "test_patch.diff", "codex_events.jsonl", "feedback.txt", "query.md",
]


def main() -> None:
    sel = read_json(WORK / "selection.json")
    for task in sel["selected"]:
        qid = task["qid"]
        src = RUNS / qid
        dst = RESULTS / qid
        dst.mkdir(parents=True, exist_ok=True)
        for label in ("baseline", "r1", "r2a", "r2b"):
            d = src / label
            if not d.exists():
                continue
            target = dst / label
            target.mkdir(parents=True, exist_ok=True)
            for name in KEEP:
                f = d / name
                if f.exists():
                    shutil.copyfile(f, target / name)
        for extra in ("r2_feedback.json", "r2_seeds.txt"):
            f = src / extra
            if f.exists():
                shutil.copyfile(f, dst / extra)
        print("copied", qid)


if __name__ == "__main__":
    main()

