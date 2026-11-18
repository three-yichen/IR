"""Materialise the experiment's task list, issue texts and gold records.

Runs once. Gold records are written under WORK/gold and are never read by the
retrieval or repair stages; they feed evaluation and metrics only.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pyarrow.parquet as pq  # noqa: E402

from scripts.feedback.common import GOLD, METADATA, REPO_ROOT, RESULTS, WORK, write_json  # noqa: E402


def main() -> None:
    selection_src = REPO_ROOT / ".scratch/exp/selection.json"
    sel = json.loads(selection_src.read_text())
    meta = {r["instance_id"]: r for r in pq.read_table(METADATA).to_pylist()}

    WORK.mkdir(parents=True, exist_ok=True)
    shutil.copy(selection_src, WORK / "selection.json")
    GOLD.mkdir(parents=True, exist_ok=True)
    issues = WORK / "issues"
    issues.mkdir(exist_ok=True)

    public = []
    for task in sel["selected"]:
        qid = task["qid"]
        row = meta[qid]
        gold_files = [ln.split(" ", 1)[1][2:] for ln in row["patch"].splitlines() if ln.startswith("--- a/")]
        record = {
            "qid": qid,
            "repo": row["repo"],
            "version": row["version"],
            "base_commit": row["base_commit"],
            "patch": row["patch"],
            "test_patch": row["test_patch"],
            "fail_to_pass": json.loads(row["FAIL_TO_PASS"]),
            "pass_to_pass": json.loads(row["PASS_TO_PASS"]),
            "gold_files": sorted(set(gold_files)),
        }
        write_json(GOLD / f"{qid}.json", record)
        (issues / f"{qid}.md").write_text(row["problem_statement"])
        public.append({k: record[k] for k in ("qid", "repo", "version", "base_commit", "gold_files")}
                      | {"n_fail_to_pass": len(record["fail_to_pass"]), "n_pass_to_pass": len(record["pass_to_pass"]),
                         "issue_chars": len(row["problem_statement"])})
        print("prepared", qid)

    write_json(RESULTS / "selection.json", {**sel, "tasks": public, "selection_script": "scripts/feedback/select_tasks.py"})
    print("wrote", RESULTS / "selection.json")


if __name__ == "__main__":
    main()

