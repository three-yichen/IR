"""Resumable Stage 2.3 repair runner using frozen evidence and official SWE-bench grading."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.feedback import build_query_b, extract, feedback_text  # noqa: E402
from scripts.repair.attribution import classify  # noqa: E402
from scripts.repair.control import RETRIEVE, decide_action, decide_fixed  # noqa: E402
from scripts.repair.profile import build_profile  # noqa: E402
from scripts.s23.experiment import ARM_DEFINITIONS, ARMS, definitions, write_json  # noqa: E402
from scripts.s23.hybrid import EvidenceRecord  # noqa: E402
from scripts.s23.render import render_evidence, render_repair_prompt  # noqa: E402
from scripts.s23.stage2_3_retrieval import primary_function_keys  # noqa: E402

PY = sys.executable
MAX_ATTEMPTS = 2
AGENT_ROOT = ROOT.parent / ".ir_agent_workspaces"
MANIFEST_LOCK = threading.Lock()


def run(args: list[str], timeout: int, env: dict[str, str] | None = None) -> dict:
    started = time.time()
    try:
        proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True,
                              timeout=timeout, env=env)
        return {"command": args, "exit_code": proc.returncode,
                "seconds": round(time.time() - started, 2),
                "stdout_tail": proc.stdout[-4000:], "stderr_tail": proc.stderr[-4000:],
                "timed_out": False}
    except subprocess.TimeoutExpired as exc:
        return {"command": args, "exit_code": None,
                "seconds": round(time.time() - started, 2),
                "stdout_tail": str(exc.stdout or "")[-4000:],
                "stderr_tail": str(exc.stderr or "")[-4000:], "timed_out": True}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def retrieve(task: dict, query: Path, method: str, out: Path, budget: int,
             attempt: int = 1) -> dict:
    # Both controls use the same frozen, version-scoped BM25/Dense/path retrieval
    # stack. This keeps the B-versus-C comparison to evidence granularity.
    args = [PY, "-m", "scripts.s23.stage2_3_retrieval", "--case-id", task["qid"],
            "--method", method, "--out", str(out), "--budget", str(budget),
            "--attempt", str(attempt)]
    if query.resolve() != Path(task["issue_path"]).resolve():
        args += ["--query-file", str(query)]
    return run(args, 900)


def repair(task: dict, source: Path, issue: Path, retrieval: Path | None, feedback: Path | None,
           previous_patch: Path | None, workspace: Path, out: Path, label: str,
           timeout: int, context_optimized: bool = True,
           previous_workspace: Path | None = None) -> dict:
    args = [PY, "-m", "scripts.feedback.repair", "--qid", task["qid"],
            "--source-tree", str(source), "--issue-file", str(issue),
            "--workspace", str(workspace), "--label", label, "--out", str(out),
            "--timeout", str(timeout), "--keep-workspace"]
    if not context_optimized:
        args.append("--no-context-optimization")
    if retrieval is not None:
        args += ["--retrieval", str(retrieval)]
    if feedback is not None:
        args += ["--feedback-file", str(feedback)]
    if previous_patch is not None:
        args += ["--apply-patch", str(previous_patch)]
    if previous_workspace is not None:
        args += ["--previous-workspace", str(previous_workspace)]
    result = run(args, timeout + 240)
    if not (out / "repair.json").exists():
        write_json(out / "runner_error.json", result)
    return result


def official(task: dict, workspace: Path, out: Path, label: str, timeout: int) -> dict:
    patch = out / "patch.diff"
    if not patch.exists() or not patch.read_text(errors="replace").strip():
        result = {"status": "empty-patch", "resolved": False, "f2p_passed": 0,
                  "f2p_total": int(task.get("f2p_count") or 0), "p2p_ran": 0,
                  "p2p_regressions": [], "timed_out": False}
        write_json(out / "official" / "result.json", result)
        return result
    official_dir = out / "official"
    if task.get("historical_base_gate") == "PASS":
        environment = dict(os.environ)
        environment["S23_EVAL_IMAGE"] = str(task["docker_image"])
        args = [PY, "-m", "scripts.feedback.evaluate", "--qid", task["qid"],
                "--tree", str(workspace), "--base-tree", task["source_tree"],
                "--label", label, "--out", str(official_dir),
                "--timeout", str(timeout)]
        process = run(args, timeout + 240, env=environment)
    else:
        args = [PY, "-m", "scripts.s23.evaluate_patch_official", "--qid", task["qid"],
                "--patch", str(patch), "--tree", str(workspace),
                "--spec", task["test_spec_path"], "--image", task["docker_image"],
                "--out", str(official_dir), "--run-id", f"{task['qid']}-{label}-{uuid.uuid4().hex[:8]}",
                "--timeout", str(timeout)]
        process = run(args, timeout + 240)
    result_path = official_dir / "result.json"
    if result_path.exists():
        result = json.loads(result_path.read_text())
    else:
        result = {"status": "infrastructure-error", "resolved": False,
                  "f2p_passed": None, "f2p_total": None, "p2p_ran": None,
                  "p2p_regressions": [], "timed_out": process["timed_out"]}
    result["process"] = process
    write_json(result_path, result)
    return result


def classify_failure(task: dict, out: Path, retrieval: Path | None, result: dict,
                     repair_record: dict) -> dict:
    official_dir = out / "official"
    log = official_dir / "tests_official.log"
    if not log.is_file():
        candidates = sorted(official_dir.glob("tests_*.log"),
                            key=lambda path: (path.stat().st_mtime, path.name))
        if candidates:
            # The legacy evaluator names logs tests_<arm>-a<attempt>.log, while
            # the official patch evaluator uses tests_official.log.
            log = candidates[-1]
    failure = extract(log.read_text(errors="replace") if log.exists() else "", task["repo"])
    evidence = []
    if retrieval and retrieval.exists():
        record = json.loads(retrieval.read_text())
        evidence = record.get("ranked_paths") or [row["path"] for row in record.get("ranked", [])]
    profile = build_profile(
        failure, changed_files=repair_record.get("changed_files", []),
        evidence_files=evidence, patch_bytes=int(repair_record.get("patch_bytes") or 0),
        p2p_regressions=result.get("p2p_regressions", []),
        f2p_passed=int(result.get("f2p_passed") or 0),
        f2p_total=int(result.get("f2p_total") or 0),
        timed_out=bool(repair_record.get("timed_out")),
    )
    return {"signals": failure, "profile": profile.to_dict(),
            "attribution": classify(failure, profile=profile).to_dict()}


def merge_evidence(first: dict, second: dict) -> dict:
    """Merge supplemental file and function evidence into a deliverable pack.

    A function is the stable evidence unit. Files remain available as references
    for the G ablation, while the normal D/F prompt is rebuilt from the merged
    function records so new evidence cannot be silently truncated out of context.
    """
    merged = json.loads(json.dumps(first))
    existing_functions = {row.get("function_id") or row.get("evidence_key")
                          for row in merged.get("functions", [])}
    for row in second.get("functions", []):
        key = row.get("function_id") or row.get("evidence_key")
        if key and key not in existing_functions:
            row = dict(row)
            row["source_round"] = "supplemental"
            merged.setdefault("functions", []).append(row)
            existing_functions.add(key)
    existing_paths = {row["path"] for row in merged.get("ranked", [])}
    for row in second.get("ranked", []):
        if row["path"] not in existing_paths:
            row = dict(row)
            row["source_round"] = "supplemental"
            merged.setdefault("ranked", []).append(row)
            existing_paths.add(row["path"])
    merged["ranked_paths"] = [row["path"] for row in merged.get("ranked", [])]
    merged["functions"] = sorted(
        merged.get("functions", []),
        key=lambda row: (-float(row.get("final_score") or 0), row.get("path", "")),
    )
    merged["ranked"] = sorted(
        merged.get("ranked", []),
        key=lambda row: (int(row.get("rank") or 10**9), row.get("path", "")),
    )
    merged["prompt"] = None
    return merged


def randomized_work(tasks: list[dict], arms: list[str], seed: int) -> list[tuple[dict, str]]:
    """Create a deterministic arm order so case position cannot favor one method."""
    work = [(task, arm) for task in tasks for arm in arms]
    random.Random(seed).shuffle(work)
    return work


def run_work_item(work: tuple[dict, str], args) -> dict:
    """Execute one isolated arm; concurrent callers share only durable manifests."""
    task, arm = work
    run_root = ROOT / args.run_root
    target = run_root / "runs" / task["qid"] / arm / "run.json"
    if args.resume and target.exists():
        return json.loads(target.read_text())
    return run_arm(task, arm, run_root / "runs", run_root / "results",
                   args.codex_timeout, args.test_timeout, args.context_budget,
                   args.resume)


def rerender_merged_evidence(merged: dict, issue: str, budget: int,
                             attempt: int) -> dict:
    """Rebuild a bounded prompt from merged function evidence."""
    records = []
    allowed = set(EvidenceRecord.__dataclass_fields__)
    for row in merged.get("functions", []):
        clean = {key: value for key, value in row.items() if key in allowed}
        records.append(EvidenceRecord(**clean))
    evidence, ledger = render_evidence(
        records, budget=budget, attempt=attempt,
        mandatory_keys=primary_function_keys(records))
    merged["prompt"] = render_repair_prompt(issue, evidence, None, evidence_mode="ir")
    merged["context_ledger"] = ledger.to_dict()
    delivered = set(ledger.delivered_keys)
    merged["delivered_evidence"] = [row for row in merged.get("functions", [])
                                    if row.get("function_id") in delivered]
    return merged


def run_arm(task: dict, arm: str, run_dir: Path, results_dir: Path, codex_timeout: int,
            test_timeout: int, budget: int, resume: bool = False) -> dict:
    definition = ARM_DEFINITIONS[arm]
    arm_dir = run_dir / task["qid"] / arm
    attempt_root = arm_dir / "attempts"
    out_dir = results_dir / "artifacts" / task["qid"] / arm
    attempt_root.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    issue = Path(task["issue_path"])
    task = {**task, "issue_text": issue.read_text(encoding="utf-8")}
    source = Path(task["source_tree"])
    initial_dir = arm_dir / "initial"
    initial_dir.mkdir(parents=True, exist_ok=True)
    if resume and (arm_dir / "run.json").exists():
        previous = json.loads((arm_dir / "run.json").read_text())
        prior_attempts = previous.get("attempts") or []
        if prior_attempts and (prior_attempts[-1].get("official") or {}).get("resolved"):
            # A successful arm is already complete. A failed arm resumes from its
            # persisted checkpoint so a new Codex invocation has real feedback.
            return previous
    retrieval_path = None
    if definition.retrieval:
        if not (initial_dir / "retrieval.json").exists() or not (initial_dir / "prompt.md").exists():
            retrieval_process = retrieve(task, issue, definition.retrieval, initial_dir, budget)
            write_json(initial_dir / "retrieval_process.json", retrieval_process)
            if retrieval_process["exit_code"] != 0:
                raise RuntimeError(f"initial retrieval failed for {task['qid']} {arm}")
        retrieval_path = initial_dir / "retrieval.json"

    attempts = []
    decisions = []
    previous_patch = None
    started = time.time()
    supplemental_count = 0
    previous_workspace = None
    checkpoint = arm_dir / "checkpoint.json"
    if resume and checkpoint.exists():
        saved = json.loads(checkpoint.read_text())
        completed = int(saved.get("completed_attempts") or 0)
        if completed:
            previous_workspace = Path(saved["last_workspace"])
            saved_retrieval = Path(saved.get("last_retrieval") or "")
            if saved_retrieval.exists():
                retrieval_path = saved_retrieval
            prior_attempt = attempt_root / f"attempt-{completed}"
            prior_patch = prior_attempt / "patch.diff"
            previous_patch = prior_patch if prior_patch.exists() else None
            if (prior_attempt / "attempt.json").exists():
                attempts.append(json.loads((prior_attempt / "attempt.json").read_text()))
        previous_run = arm_dir / "run.json"
        if previous_run.exists():
            prior = json.loads(previous_run.read_text())
            decisions = list(prior.get("decisions") or [])
    start_attempt = len(attempts) + 1
    for number in range(start_attempt, MAX_ATTEMPTS + 1):
        out = attempt_root / f"attempt-{number}"
        out.mkdir(parents=True, exist_ok=True)
        workspace = (AGENT_ROOT / task["qid"] /
                     f"{arm}-a{number}-{uuid.uuid4().hex}" / "repo").resolve()
        feedback = None
        if number > 1:
            previous_feedback = attempt_root / f"attempt-{number - 1}" / "feedback.txt"
            feedback = previous_feedback if previous_feedback.exists() else None
        repair_process = repair(task, source, issue, retrieval_path, feedback,
                                previous_patch, workspace, out,
                                f"{arm}-a{number}", codex_timeout,
                                definition.context_optimized, previous_workspace)
        repair_record = (json.loads((out / "repair.json").read_text())
                         if (out / "repair.json").exists() else {})
        result = official(task, workspace, out, f"{arm}-a{number}", test_timeout)
        attempt = {"attempt": number, "workspace": str(workspace),
                   "repair_process": repair_process, "repair": repair_record,
                   "official": result}
        attempts.append(attempt)
        write_json(out / "attempt.json", attempt)
        # A checkpoint means both the patch and its official evaluation are
        # durable. Writing it immediately after Codex would make an interrupted
        # evaluation look complete on resume.
        write_json(arm_dir / "checkpoint.json", {
            "qid": task["qid"], "arm": arm, "completed_attempts": number,
            "last_workspace": str(workspace), "last_retrieval": str(retrieval_path),
            "resolved": bool(result.get("resolved")), "updated_at": time.time(),
        })
        if repair_process.get("exit_code") != 0 and not (out / "repair.json").exists():
            attempt["infrastructure_error"] = "repair process failed before producing a patch"
            decisions.append({"attempt": number, "decision": "STOP",
                              "reason": "infrastructure error; not an algorithmic failure"})
            write_json(out / "attempt.json", attempt)
            break
        if result.get("resolved"):
            decisions.append({"attempt": number, "decision": "COMPLETE",
                              "reason": "official F2P and P2P passed"})
            break
        if number == MAX_ATTEMPTS:
            decisions.append({"attempt": number, "decision": "STOP",
                              "reason": "maximum repair attempts reached"})
            break
        classification = classify_failure(task, out, retrieval_path, result, repair_record)
        attempt["classification"] = classification
        write_json(out / "attempt.json", attempt)
        if arm in ("S23-D", "S23-G"):
            decision = decide_action(classification["attribution"], classification["profile"],
                                     number, supplemental_count, MAX_ATTEMPTS, 1)
        elif arm == "S23-F":
            decision = decide_fixed(number, supplemental_count, MAX_ATTEMPTS, 1)
        else:
            decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                        "reason": "feedback-only retry; initial evidence is retained"}
        decision = decision.to_dict() if hasattr(decision, "to_dict") else dict(decision)
        decisions.append({"attempt": number, **decision,
                          "attribution": classification["attribution"]})
        write_json(out / "decision.json", decisions[-1])
        failure = classification["signals"]
        changed = repair_record.get("changed_files", [])
        feedback_path = out / "feedback.txt"
        evidence = []
        if retrieval_path:
            record = json.loads(retrieval_path.read_text())
            evidence = record.get("ranked_paths") or [row["path"] for row in record.get("ranked", [])]
        feedback_path.write_text(feedback_text(failure, changed, evidence), encoding="utf-8")
        if decision["action"] == "STOP":
            break
        if decision.get("should_retrieve"):
            query = out / "supplemental_query.md"
            query.write_text(build_query_b(issue.read_text(), failure, changed), encoding="utf-8")
            supplement = out / "supplemental"
            supplement.mkdir(parents=True, exist_ok=True)
            process = retrieve(task, query, "function", supplement, budget, attempt=2)
            decisions[-1]["retrieval_process"] = process
            if process["exit_code"] == 0:
                merged = merge_evidence(json.loads(retrieval_path.read_text()),
                                        json.loads((supplement / "retrieval.json").read_text()))
                merged = rerender_merged_evidence(merged, issue.read_text(encoding="utf-8"),
                                                  budget, attempt=2)
                retrieval_path = out / "retrieval_merged.json"
                write_json(retrieval_path, merged)
                (out / "prompt_merged.md").write_text(merged["prompt"], encoding="utf-8")
                supplemental_count += 1
        patch = out / "patch.diff"
        previous_patch = patch if patch.exists() and patch.read_text(errors="replace").strip() else None
        previous_workspace = workspace

    for number in range(1, len(attempts) + 1):
        out = attempt_root / f"attempt-{number}"
        target = out_dir / f"attempt-{number}"
        target.mkdir(parents=True, exist_ok=True)
        for name in ("prompt.md", "patch.diff", "repair.json", "attempt.json",
                     "decision.json", "feedback.txt", "supplemental_query.md",
                     "codex_events.jsonl", "git_status.txt"):
            if (out / name).exists():
                shutil.copy2(out / name, target / name)
        if (out / "official").is_dir():
            shutil.copytree(out / "official", target / "official", dirs_exist_ok=True)
    overview = {
        "qid": task["qid"], "repo": task["repo"], "arm": arm,
        "definition": definition.__dict__, "attempts": attempts, "decisions": decisions,
        "resolved": bool(attempts and attempts[-1]["official"].get("resolved")),
        "pass_at_1": bool(attempts and attempts[0]["official"].get("resolved")),
        "seconds": round(time.time() - started, 2),
        "source": str(source), "issue_sha256": sha(issue),
        "test_spec_sha256": sha(Path(task["test_spec_path"])),
    }
    write_json(out_dir / "run.json", overview)
    write_json(arm_dir / "run.json", overview)
    write_json(arm_dir / "run.json", overview)
    return overview


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tasks", default="scripts/repair/tasks_stage2_3.json")
    parser.add_argument("--qids", nargs="*")
    parser.add_argument("--groups", nargs="*")
    parser.add_argument("--arms", nargs="*", default=list(ARMS))
    parser.add_argument("--run-root", default="results/stage2_3/experiments")
    parser.add_argument("--codex-timeout", type=int, default=600)
    parser.add_argument("--test-timeout", type=int, default=1200)
    parser.add_argument("--context-budget", type=int, default=5000)
    parser.add_argument("--seed", type=int, default=20261206,
                        help="fixed seed for randomized arm execution order")
    parser.add_argument("--jobs", type=int, default=1,
                        help="number of isolated arms to execute concurrently")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    tasks = json.loads((ROOT / args.tasks).read_text(encoding="utf-8"))
    if args.qids:
        wanted = set(args.qids)
        tasks = [task for task in tasks if task["qid"] in wanted]
    if args.groups:
        wanted = set(args.groups)
        tasks = [task for task in tasks if task["group"] in wanted]
    unknown = set(args.arms) - set(ARMS)
    if unknown:
        raise SystemExit(f"unknown arms: {sorted(unknown)}")
    run_root = ROOT / args.run_root
    results_dir = run_root / "results"
    config = {"tasks": args.tasks, "qids": [task["qid"] for task in tasks],
              "arms": args.arms, "definitions": definitions(),
              "model": "gpt-6-sol", "reasoning_effort": "medium",
              "max_attempts": MAX_ATTEMPTS, "codex_timeout": args.codex_timeout,
              "test_timeout": args.test_timeout, "context_budget": args.context_budget,
              "execution_seed": args.seed, "jobs": args.jobs}
    write_json(run_root / "config.json", config)
    previous_manifest = (json.loads((run_root / "manifest.json").read_text())
                         if args.resume and (run_root / "manifest.json").exists() else {})
    manifest = {"config_sha256": hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest(),
                "started_at": previous_manifest.get("started_at",
                    time.strftime("%Y-%m-%dT%H:%M:%S%z")), "rows": previous_manifest.get("rows", [])}
    work = randomized_work(tasks, args.arms, args.seed)
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.jobs)) as pool:
        futures = {pool.submit(run_work_item, item, args): item for item in work}
        for future in concurrent.futures.as_completed(futures):
            task, arm = futures[future]
            row = future.result()
            with MANIFEST_LOCK:
                manifest["rows"] = [existing for existing in manifest["rows"]
                                    if not (existing.get("qid") == task["qid"]
                                            and existing.get("arm") == arm)]
                manifest["rows"].append(row)
                write_json(run_root / "manifest.json", manifest)
            print(json.dumps({"qid": task["qid"], "arm": arm,
                              "resolved": row["resolved"], "seconds": row["seconds"]}), flush=True)
    manifest["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    write_json(run_root / "manifest.json", manifest)


if __name__ == "__main__":
    main()
