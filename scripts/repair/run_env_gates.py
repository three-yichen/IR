"""Run real Docker base and isolated Gold positive-control gates for tasks."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import GOLD, RUNS, read_json, write_json  # noqa: E402
from scripts.feedback.evaluate import command as test_command
from scripts.feedback.evaluate import copy_tree  # noqa: E402


def selector_error(qid: str) -> str | None:
    """Reject tasks whose metadata cannot select any real tests."""
    gold = read_json(GOLD / f"{qid}.json")
    try:
        _command, selector = test_command(gold)
    except Exception as exc:  # noqa: BLE001
        return f"test command construction failed: {type(exc).__name__}: {exc}"
    return None if selector.strip() else (
        "test selector is empty; metadata F2P entries do not map to runnable test modules or files")


def evaluate(qid: str, tree: Path, base: Path, label: str, out: Path, timeout: int) -> dict:
    cmd = [sys.executable, str(ROOT / "scripts/feedback/evaluate.py"), "--qid", qid,
           "--tree", str(tree), "--base-tree", str(base), "--label", label,
           "--out", str(out), "--timeout", str(timeout)]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout + 180)
    result_path = out / "result.json"
    result = read_json(result_path) if result_path.exists() else {}
    return {"exit_code": proc.returncode, "stdout_tail": proc.stdout[-1500:],
            "stderr_tail": proc.stderr[-1500:], "result": result}


def validate_official_environment(task: dict, gold: dict, timeout: int, out: Path) -> dict:
    """Prove the pinned image can import the mounted target repository."""
    from scripts.feedback.evaluate import resolve_image

    out.mkdir(parents=True, exist_ok=True)
    image, resolution = resolve_image(gold)
    package_by_repo = {
        "astropy/astropy": "astropy", "django/django": "django",
        "matplotlib/matplotlib": "matplotlib", "mwaskom/seaborn": "seaborn",
        "pallets/flask": "flask", "psf/requests": "requests",
        "pydata/xarray": "xarray", "pylint-dev/pylint": "pylint",
        "pytest-dev/pytest": "pytest", "scikit-learn/scikit-learn": "sklearn",
        "sphinx-doc/sphinx": "sphinx", "sympy/sympy": "sympy",
    }
    package = package_by_repo.get(gold["repo"])
    if not package:
        return {"status": "NEEDS_REVIEW", "image": image, "resolution": resolution,
                "error": f"no import target registered for {gold['repo']}"}
    check = (
        "import importlib, os, sys; "
        f"m = importlib.import_module({package!r}); "
        "print('cwd=' + os.getcwd()); print('python=' + sys.version.replace(chr(10), ' ')); "
        "print('module=' + getattr(m, '__file__', '<namespace>')); "
        "assert os.path.realpath(getattr(m, '__file__', os.getcwd())).startswith('/repo')"
    )
    command = ["docker", "run", "--rm", "--network", "none",
               "-v", f"{Path(task['source_tree'])}:/repo", "-w", "/repo",
               "-e", "PYTHONPATH=/repo", image, "python", "-c", check]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=min(timeout, 300))
    stdout_path = out / "environment.stdout.log"
    stderr_path = out / "environment.stderr.log"
    stdout_path.write_text(proc.stdout)
    stderr_path.write_text(proc.stderr)
    result = {"status": "PASS" if proc.returncode == 0 else "FAIL",
              "image": image, "package": package, "resolution": resolution,
              "command": command, "exit_code": proc.returncode,
              "stdout_sha256": __import__("hashlib").sha256(proc.stdout.encode()).hexdigest(),
              "stderr_sha256": __import__("hashlib").sha256(proc.stderr.encode()).hexdigest(),
              "stdout_path": str(stdout_path), "stderr_path": str(stderr_path),
              "stdout_tail": proc.stdout[-1000:], "stderr_tail": proc.stderr[-1000:]}
    write_json(out / "environment.json", result)
    return result


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default=str(ROOT / "scripts/repair/tasks_stage2_1.json"))
    ap.add_argument("--gates", default=str(ROOT / "results/eval/stage2_1_task_gates.json"))
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--test-timeout", type=int, default=900)
    ap.add_argument("--gate-root", default=str(ROOT / ".scratch/stage2_1_gates"))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    tasks = {item["qid"]: item for item in read_json(Path(args.tasks))}
    gates_path = Path(args.gates)
    gates = read_json(gates_path)
    gate_by_qid = {row["qid"]: row for row in gates}
    wanted = args.qids or [row["qid"] for row in gates]
    for qid in wanted:
        task = tasks[qid]
        row = gate_by_qid[qid]
        gate_root = Path(args.gate_root) / qid
        base_out = gate_root / "base"
        gold = read_json(GOLD / f"{qid}.json")
        environment = validate_official_environment(
            task, gold, args.test_timeout, gate_root / "environment")
        row["docker_environment"] = environment
        if environment["status"] != "PASS":
            row["docker_base"] = "NEEDS_REVIEW"
            row["docker_gold"] = "NOT_RUN"
            row["formal_ready"] = False
            write_json(gates_path, [gate_by_qid[key] for key in wanted if key in gate_by_qid] +
                       [entry for key, entry in gate_by_qid.items() if key not in wanted])
            print(qid, "environment", "FAIL", environment, flush=True)
            continue
        selector_problem = selector_error(qid)
        if selector_problem:
            row["docker_base"] = "FAIL"
            row["docker_gold"] = "NOT_RUN"
            row["formal_ready"] = False
            row["docker_base_error"] = selector_problem
            write_json(gates_path, [gate_by_qid[key] for key in wanted if key in gate_by_qid] +
                       [entry for key, entry in gate_by_qid.items() if key not in wanted])
            print(qid, "base", "FAIL", selector_problem, flush=True)
            continue
        if args.force or row.get("docker_base") != "PASS":
            base = evaluate(qid, Path(task["source_tree"]), Path(task["source_tree"]),
                            "stage2_1_gate_base", base_out, args.test_timeout)
            result = base.get("result") or {}
            passed = (base["exit_code"] == 0 and result.get("f2p_total", 0) > 0
                      and not result.get("resolved_f2p")
                      and not result.get("p2p_regressions"))
            row["docker_base"] = "PASS" if passed else "FAIL"
            row["docker_base_result"] = {k: result.get(k) for k in (
                "exit_code", "timed_out", "resolved", "resolved_f2p", "f2p_passed",
                "f2p_total", "p2p_ran", "p2p_regressions", "seconds")}
            row["docker_base_error"] = "" if passed else (base["stderr_tail"] or base["stdout_tail"])
            write_json(gates_path, [gate_by_qid[key] for key in wanted if key in gate_by_qid] +
                       [entry for key, entry in gate_by_qid.items() if key not in wanted])
            print(qid, "base", row["docker_base"], row["docker_base_result"], flush=True)
        if row.get("docker_base") != "PASS":
            row["formal_ready"] = False
            continue
        gold_tree = gate_root / "gold-tree"
        gold_marker = gold_tree / ".stage2_1_gold_applied"
        if args.force or not gold_marker.exists():
            copy_tree(Path(task["source_tree"]), gold_tree)
            gold = read_json(GOLD / f"{qid}.json")
            patch = gate_root / "gold.patch"
            patch.write_text(gold["patch"])
            subprocess.run(["patch", "-p1", "--batch", "--forward", "-i", str(patch),
                            "-d", str(gold_tree)], check=True, capture_output=True, text=True)
            gold_marker.write_text("isolated positive control; never enters the repair workspace\n")
        if args.force or row.get("docker_gold") != "PASS":
            gold_out = gate_root / "gold"
            gold_eval = evaluate(qid, gold_tree, Path(task["source_tree"]),
                                 "stage2_1_gate_gold", gold_out, args.test_timeout)
            result = gold_eval.get("result") or {}
            passed = (gold_eval["exit_code"] == 0 and result.get("resolved") is True
                      and not result.get("p2p_regressions"))
            row["docker_gold"] = "PASS" if passed else "FAIL"
            row["docker_gold_result"] = {k: result.get(k) for k in (
                "exit_code", "timed_out", "resolved", "resolved_f2p", "f2p_passed",
                "f2p_total", "p2p_ran", "p2p_regressions", "seconds")}
            row["docker_gold_error"] = "" if passed else (gold_eval["stderr_tail"] or gold_eval["stdout_tail"])
            print(qid, "gold", row["docker_gold"], row["docker_gold_result"], flush=True)
        row["formal_ready"] = bool(row.get("git_tree") == "PASS" and row.get("snapshot") == "PASS"
                                   and row.get("index") == "PASS" and row.get("graph") == "PASS"
                                   and row.get("docker_base") == "PASS" and row.get("docker_gold") == "PASS")
        write_json(gates_path, [gate_by_qid[key] for key in wanted if key in gate_by_qid] +
                   [entry for key, entry in gate_by_qid.items() if key not in wanted])


if __name__ == "__main__":
    main()
