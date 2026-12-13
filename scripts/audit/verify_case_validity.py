"""Re-run limited Base/Gold controls for the Stage 2.3 R2 all-failure cases.

The audit is deliberately small: it re-executes only the two official controls
for cases where all five S23 arms failed.  Base uses the pristine base tree;
Gold applies the dataset gold patch to an identical copy.  Development cases
run through the pinned SWE-bench TestSpec used by the R2 arms.  Historical
cases run through scripts.feedback.evaluate with the same pinned image and
test command that produced their R2 arm results.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path

ROOT = Path("/mnt/f/IR/IR")
TASKS = ROOT / "scripts/repair/tasks_stage2_3.json"
OUT = ROOT / "results/stage2_final/verify"
PY = "/home/three/ir-work/venvs/swerank/bin/python"
S23_GOLD = Path("/home/three/ir-work/s23/gold")
HISTORY_GOLD = Path("/home/three/ir-work/feedback/gold")

ALL_FAIL_QIDS = [
    "pydata__xarray-6992",
    "sphinx-doc__sphinx-8593",
    "django__django-12851",
    "sphinx-doc__sphinx-9128",
    "sphinx-doc__sphinx-7501",
]


def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    print("+", " ".join(str(c) for c in cmd), flush=True)
    return subprocess.run([str(c) for c in cmd], text=True, capture_output=True, **kwargs)


def load_tasks() -> dict[str, dict]:
    return {task["qid"]: task for task in json.loads(TASKS.read_text())}


def arm_source(qid: str) -> Path:
    run_json = (ROOT / "results/repair/final_s23_r2/s23-r2-20261207-222944"
                / "results/artifacts" / qid / "S23-A/run.json")
    return Path(json.loads(run_json.read_text())["source"])


def git_tree(path: Path) -> str:
    proc = run(["git", "-C", path, "rev-parse", "HEAD^{tree}"])
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-2000:])
    return proc.stdout.strip()


def materialize_base(qid: str, source: Path, dest: Path) -> dict:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    started = time.time()
    proc = subprocess.Popen(
        ["git", "-C", str(source), "archive", "HEAD"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    with tarfile.open(fileobj=proc.stdout, mode="r|") as archive:
        try:
            archive.extractall(dest, filter="fully_trusted")
        except TypeError:  # Python < 3.12 has no extraction filter argument
            archive.extractall(dest)
    stderr = proc.stderr.read().decode("utf-8", "replace")
    if proc.wait() != 0:
        raise RuntimeError(f"git archive failed: {stderr[-2000:]}")
    return {"qid": qid, "source": str(source), "dest": str(dest),
            "head_tree": git_tree(source), "seconds": round(time.time() - started, 2)}


def write_gold_patch(qid: str, group: str) -> tuple[Path, dict]:
    path = (S23_GOLD if group != "development_history" else HISTORY_GOLD) / f"{qid}.json"
    gold = json.loads(path.read_text())
    patch = OUT / "patches" / f"{qid}.diff"
    patch.parent.mkdir(parents=True, exist_ok=True)
    patch.write_text(gold["patch"])
    return patch, gold


def prepare_gold_tree(qid: str, base: Path, patch: Path) -> dict:
    gold = OUT / "trees" / f"{qid}-gold"
    if gold.exists():
        shutil.rmtree(gold)
    shutil.copytree(base, gold, symlinks=True)
    applied = run(["patch", "-p1", "--batch", "--forward", "-i", patch, "-d", gold])
    return {"qid": qid, "tree": str(gold), "applied": applied.returncode == 0,
            "stdout": applied.stdout[-2000:], "stderr": applied.stderr[-2000:]}


def run_dev(qid: str, task: dict, tree: Path, patch: Path, label: str, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    proc = run([PY, "-m", "scripts.s23.evaluate_patch_official",
                "--qid", qid, "--patch", patch, "--tree", tree,
                "--spec", task["test_spec_path"], "--image", task["docker_image"],
                "--out", out, "--run-id", f"audit-{qid}-{label}", "--timeout", "1200"],
               cwd=ROOT)
    result_path = out / "result.json"
    result = json.loads(result_path.read_text()) if result_path.exists() else {}
    return {"process": {"returncode": proc.returncode, "stdout": proc.stdout[-2000:],
                        "stderr": proc.stderr[-2000:]}, "result": result}


def run_history(qid: str, task: dict, tree: Path, base: Path, label: str, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, S23_EVAL_IMAGE=task["docker_image"])
    proc = run([PY, "-m", "scripts.feedback.evaluate", "--qid", qid,
                "--tree", tree, "--base-tree", base, "--label", f"audit-{label}",
                "--out", out, "--timeout", "1200"], cwd=ROOT, env=env)
    result_path = out / "result.json"
    result = json.loads(result_path.read_text()) if result_path.exists() else {}
    return {"process": {"returncode": proc.returncode, "stdout": proc.stdout[-2000:],
                        "stderr": proc.stderr[-2000:]}, "result": result}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qids", nargs="*", default=ALL_FAIL_QIDS)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    tasks = load_tasks()
    OUT.mkdir(parents=True, exist_ok=True)
    evidence_path = OUT / "case_validity_evidence.json"
    evidence = json.loads(evidence_path.read_text()) if evidence_path.exists() else {}
    for qid in args.qids:
        task = tasks[qid]
        source = arm_source(qid)
        base = OUT / "trees" / f"{qid}-base"
        record = {"qid": qid, "group": task["group"], "source": str(source),
                  "base_commit": task["base_commit"], "declared_base_tree": task["base_tree"],
                  "docker_image": task["docker_image"]}
        if args.force or not base.exists():
            record["materialize"] = materialize_base(qid, source, base)
        else:
            record["materialize"] = {"cached": True}
        record["base_tree_matches"] = record["materialize"].get("head_tree") == task["base_tree"]
        patch, gold_json = write_gold_patch(qid, task["group"])
        record["gold_patch_path"] = str(patch)
        record["gold_files"] = gold_json.get("gold_files")
        record["fail_to_pass"] = gold_json.get("fail_to_pass")
        record["pass_to_pass_count"] = len(gold_json.get("pass_to_pass") or [])
        gold_tree = OUT / "trees" / f"{qid}-gold"
        if args.force or not gold_tree.exists():
            record["gold_apply"] = prepare_gold_tree(qid, base, patch)
        else:
            record["gold_apply"] = {"cached": True}
        history = task["group"] == "development_history"
        empty = OUT / "patches" / "empty.diff"
        empty.parent.mkdir(parents=True, exist_ok=True)
        empty.write_text("")
        base_out = OUT / qid / "base"
        if args.force or not (base_out / "result.json").exists():
            record["base_run"] = (
                run_history(qid, task, base, base, "base", base_out)
                if history else run_dev(qid, task, base, empty, "base", base_out)
            )
        gold_out = OUT / qid / "gold"
        if args.force or not (gold_out / "result.json").exists():
            record["gold_run"] = (
                run_history(qid, task, gold_tree, base, "gold", gold_out)
                if history else run_dev(qid, task, gold_tree, patch, "gold", gold_out)
            )
        evidence[qid] = record
        evidence_path.write_text(json.dumps(evidence, indent=2))
        print(json.dumps({"qid": qid, "base_tree_matches": record["base_tree_matches"],
                          "gold_applied": record["gold_apply"].get("applied", True)}), flush=True)


if __name__ == "__main__":
    main()
