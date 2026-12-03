"""Run fair A/B/C/D Codex repair experiments with isolated work trees."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import WORK, read_json, write_json  # noqa: E402
from scripts.feedback.feedback import build_query_b, extract, feedback_text  # noqa: E402
from scripts.repair.attribution import classify  # noqa: E402
from scripts.repair.control import RETRIEVE, decide_action, decide_fixed  # noqa: E402
from scripts.repair.profile import build_profile  # noqa: E402

PY = sys.executable
PROTOCOL_VERSION = "2.2-context-injection"
B_BLIND_ARM = "B-rrf-blind-retry"
E_ARM = "E-feedback-retry"
ARMS = ("A-native", B_BLIND_ARM, "C-fixed-second", "D-selective", E_ARM)
LEGACY_ARMS = ("B-rrf-once",)
SUPPORTED_ARMS = (*ARMS, *LEGACY_ARMS)
MAX_ATTEMPTS = 2
MAX_SUPPLEMENTAL = 1
INITIAL_CONTEXT_FILES = 10
SUPPLEMENTAL_CONTEXT_FILES = 20
AGENT_WORKSPACES = ROOT.parent / ".ir_agent_workspaces"
PROVENANCE_EXCLUDED_ROOTS = {".scratch", "results", "reports"}


def _git(args: list[str]) -> str:
    proc = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
    return proc.stdout


def is_provenance_source_path(relative: str) -> bool:
    """Return whether an untracked path can affect experiment execution."""
    parts = Path(relative).parts
    return bool(parts) and parts[0] not in PROVENANCE_EXCLUDED_ROOTS


def code_provenance(config: dict) -> dict:
    """Freeze the code and configuration that produced a run.

    The work tree carries uncommitted stage-2 code, so the commit SHA alone does not
    identify the experiment. Hash the diff (tracked + untracked text) as well, and
    hash the configuration so a re-run can be proven identical or not.
    """
    head = _git(["rev-parse", "HEAD"]).strip()
    diff = _git(["diff", "HEAD"])
    digest = hashlib.sha256(diff.encode("utf-8", "surrogateescape"))
    all_untracked = [line for line in _git(["ls-files", "--others", "--exclude-standard"]).splitlines()
                     if line.strip()]
    untracked = [rel for rel in all_untracked if is_provenance_source_path(rel)]
    for rel in sorted(untracked):
        path = ROOT / rel
        if not path.is_file():
            continue
        digest.update(rel.encode("utf-8", "surrogateescape"))
        digest.update(path.read_bytes())
    config_bytes = json.dumps(config, sort_keys=True, default=str).encode("utf-8")
    return {
        "code_git_sha": head,
        "code_diff_sha256": digest.hexdigest(),
        "code_untracked_files": len(all_untracked),
        "code_untracked_source_files": len(untracked),
        "config": config,
        "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
    }


def command(args: list[str], *, cwd: Path = ROOT, timeout: int = 900) -> dict:
    started = time.time()
    try:
        proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        return {
            "command": args,
            "exit_code": proc.returncode,
            "seconds": round(time.time() - started, 2),
            "stdout_tail": proc.stdout[-3000:],
            "stderr_tail": proc.stderr[-3000:],
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as exc:
        return {
            "command": args,
            "exit_code": None,
            "seconds": round(time.time() - started, 2),
            "stdout_tail": str(exc.stdout or "")[-3000:],
            "stderr_tail": str(exc.stderr or "")[-3000:],
            "timed_out": True,
        }


def git_value(source: Path, expression: str) -> str | None:
    try:
        proc = subprocess.run(["git", "-C", str(source), "rev-parse", expression],
                              capture_output=True, text=True, timeout=60, check=True)
        return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def source_identity(source: Path) -> dict:
    return {
        "path": str(source),
        "git_head": git_value(source, "HEAD"),
        "git_tree": git_value(source, "HEAD^{tree}"),
    }


def invoke_retrieval(task: dict, query_file: Path, label: str, out: Path) -> dict:
    args = [PY, "-m", "scripts.feedback.run_retrieval", "--qid", task["qid"],
            "--query-file", str(query_file), "--method", "fuse", "--top-k", "10",
            "--expand-budget", "10", "--hops", "1", "--depth", "200", "--scope", "version",
            "--policy", "ranked_conditioned", "--label", label, "--out", str(out)]
    result = command(args, timeout=180)
    if result["exit_code"] != 0 or not out.exists():
        raise RuntimeError(f"RRF retrieval failed for {task['qid']} {label}: {result}")
    return result


def invoke_repair(task: dict, source: Path, issue: Path, attempt_dir: Path, label: str,
                  retrieval: Path | None, feedback: Path | None,
                  previous_patch: Path | None, timeout: int,
                  workspace: Path | None = None,
                  context_files: int = INITIAL_CONTEXT_FILES) -> dict:
    args = [PY, "-m", "scripts.feedback.repair", "--qid", task["qid"],
            "--source-tree", str(source), "--issue-file", str(issue),
            "--label", label, "--out", str(attempt_dir), "--timeout", str(timeout),
            "--context-files", str(context_files)]
    if workspace is not None:
        args += ["--workspace", str(workspace)]
    if retrieval is not None:
        args += ["--retrieval", str(retrieval)]
    if feedback is not None:
        args += ["--feedback-file", str(feedback)]
    if previous_patch is not None:
        args += ["--apply-patch", str(previous_patch)]
    result = command(args, timeout=timeout + 180)
    if not (attempt_dir / "repair.json").exists():
        write_json(attempt_dir / "runner_error.json", result)
    return result


def invoke_eval(task: dict, attempt_dir: Path, label: str, timeout: int, base_tree: Path,
                tree: Path | None = None) -> dict:
    args = [PY, "-m", "scripts.feedback.evaluate", "--qid", task["qid"],
            "--tree", str(tree or attempt_dir / "repo"), "--base-tree", str(base_tree), "--label", label,
            "--out", str(attempt_dir), "--timeout", str(timeout)]
    result = command(args, timeout=timeout + 120)
    if not (attempt_dir / "result.json").exists():
        write_json(attempt_dir / "eval_error.json", result)
    return result


def merge_retrievals(first: dict, second: dict) -> dict:
    merged = json.loads(json.dumps(first))
    existing = {item["path"] for item in merged.get("ranked", [])}
    added = []
    for item in second.get("ranked", []):
        path = item["path"]
        if path in existing:
            continue
        existing.add(path)
        copy = dict(item)
        copy["source_round"] = second.get("label", "supplemental")
        added.append(path)
        merged["ranked"].append(copy)
    for rank, item in enumerate(merged["ranked"], start=1):
        item["rank"] = rank
    merged["ranked"] = merged["ranked"][:20]
    merged["ranked_paths"] = [item["path"] for item in merged["ranked"]]
    merged["expanded"] = list(merged.get("expanded", [])) + list(second.get("expanded", []))
    merged["expanded_paths"] = list(dict.fromkeys(merged.get("expanded_paths", []) +
                                                  second.get("expanded_paths", [])))
    merged["added_supplemental_paths"] = added
    return merged


def read_result(attempt_dir: Path, default_label: str) -> dict:
    result_path = attempt_dir / "result.json"
    if not result_path.exists():
        return {"label": default_label, "status": "environment-error",
                "resolved": False, "timed_out": False, "exit_code": None}
    result = read_json(result_path)
    result.setdefault("resolved", False)
    return result


def classify_attempt(task: dict, attempt_dir: Path, retrieval_path: Path | None) -> dict:
    repair = read_json(attempt_dir / "repair.json") if (attempt_dir / "repair.json").exists() else {}
    logs = list(attempt_dir.glob("tests_*.log"))
    log_text = logs[0].read_text(errors="replace") if logs else ""
    evidence = []
    if retrieval_path and retrieval_path.exists():
        evidence = read_json(retrieval_path).get("ranked_paths", [])
    failure = extract(log_text, task["repo"])
    result = read_json(attempt_dir / "result.json") if (attempt_dir / "result.json").exists() else {}
    profile = build_profile(
        failure,
        changed_files=repair.get("changed_files", []),
        evidence_files=evidence,
        patch_bytes=int(repair.get("patch_bytes") or 0),
        p2p_regressions=result.get("p2p_regressions", []),
        f2p_passed=int(result.get("f2p_passed") or 0),
        f2p_total=int(result.get("f2p_total") or 0),
        timed_out=bool(repair.get("timed_out")),
    )
    attribution = classify(
        failure,
        profile=profile,
    )
    return {"signals": failure, "attribution": attribution.to_dict(),
            "profile": profile.to_dict()}


def artifact(attempt_dir: Path, outputs: Path) -> dict:
    copies = {}
    for name in ("prompt.md", "patch.diff", "repair.json", "result.json", "codex_events.jsonl",
                 "git_status.txt", "query_supplemental.md", "retrieval.json",
                 "retrieval_supplemental.json", "retrieval_merged.json", "feedback.txt"):
        src = attempt_dir / name
        if src.exists():
            dst = outputs / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src, dst)
                copies[name] = str(dst)
            except OSError:
                continue
    logs = list(attempt_dir.glob("tests_*.log"))
    if logs:
        dst = outputs / logs[0].name
        shutil.copy2(logs[0], dst)
        copies[logs[0].name] = str(dst)
    return copies


def scope_verification(retrieval_path: Path | None) -> dict:
    if retrieval_path is None or not retrieval_path.exists():
        return {"applied": False}
    record = read_json(retrieval_path)
    coverage = record.get("coverage") or {}
    view = coverage.get("view") or {}
    return {
        "applied": True,
        "requested_scope": record.get("requested_scope"),
        "scope": (record.get("scope") or {}).get("scope"),
        "snapshot_files": (record.get("scope") or {}).get("files"),
        "view_source": view.get("source"),
        "view_verified": view.get("verified"),
        "dense_path_coverage": coverage.get("dense_path_coverage"),
        "graph_available": coverage.get("graph_available"),
        "graph_path_coverage": coverage.get("graph_path_coverage"),
        "retrieval_seconds": record.get("seconds"),
        "ranked_paths": len(record.get("ranked_paths") or []),
        "query_chars": record.get("query_chars"),
    }


def run_arm(task: dict, arm: str, shared_retrieval: Path, runs: Path, results: Path,
            codex_timeout: int, test_timeout: int, arm_budget: float = 2400.0,
            max_attempts: int = MAX_ATTEMPTS, provenance: dict | None = None,
            agent_workspaces: Path | None = None) -> dict:
    qid = task["qid"]
    arm_dir = runs / qid / arm
    out_dir = results / "artifacts" / qid / arm
    arm_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    source = Path(task["source_tree"])
    issue = WORK / "issues" / task["issue"]
    agent_workspaces = (agent_workspaces or AGENT_WORKSPACES).resolve()
    initial = None
    if arm != "A-native":
        initial = arm_dir / "retrieval_initial.json"
        shutil.copy2(shared_retrieval, initial)

    decision_log = []
    attempts = []
    current_retrieval = initial
    previous_patch = None
    overview = {"qid": qid, "repo": task["repo"], "base_commit": task["base_commit"],
                "base_tree": task.get("base_tree"),
                "arm": arm, "max_attempts": max_attempts, "codex_timeout": codex_timeout,
                "arm_budget_seconds": arm_budget,
                "test_timeout": test_timeout, "source_identity": source_identity(source),
                "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "provenance": provenance or {}}
    run_started = time.time()

    budget_exhausted = False
    for attempt_no in range(1, max_attempts + 1):
        spent = time.time() - run_started
        if attempt_no > 1 and spent >= arm_budget:
            budget_exhausted = True
            decision_log.append({"attempt": attempt_no - 1, "action": "STOP", "should_retrieve": False,
                                 "reason": f"arm wall budget exhausted after {spent:.0f}s"})
            break
        attempt_dir = arm_dir / f"attempt-{attempt_no}"
        attempt_dir.mkdir(parents=True, exist_ok=True)
        workspace = (agent_workspaces / qid / f"{arm}-a{attempt_no}-{uuid.uuid4().hex}" /
                     "repo").resolve()
        try:
            workspace.relative_to(runs.resolve())
        except ValueError:
            pass
        else:
            raise RuntimeError("agent workspace must not be nested under run metadata")
        if current_retrieval is not None and not (attempt_dir / "retrieval.json").exists():
            shutil.copy2(current_retrieval, attempt_dir / "retrieval.json")
        label = f"{arm}-a{attempt_no}".replace("/", "-")
        # Stage 2.1 B is the blind-retry control: it retains the initial RRF
        # evidence and previous patch but does not receive the test-failure report.
        # E uses the same initial evidence and receives that report. The legacy
        # B-rrf-once label keeps its historical Stage-2 behavior (feedback retry).
        feedback_for_attempt = feedback_path if attempt_no > 1 and arm != B_BLIND_ARM else None
        context_files = (SUPPLEMENTAL_CONTEXT_FILES if attempt_no > 1 and current_retrieval is not None
                         and current_retrieval != initial else INITIAL_CONTEXT_FILES)
        repair_process = invoke_repair(task, source, issue, attempt_dir, label,
                                       current_retrieval, None if attempt_no == 1 else feedback_for_attempt,
                                       None if attempt_no == 1 else previous_patch, codex_timeout,
                                       workspace=workspace, context_files=context_files)
        eval_process = invoke_eval(task, attempt_dir, label, test_timeout, source, tree=workspace)
        result = read_result(attempt_dir, label)
        repair = read_json(attempt_dir / "repair.json") if (attempt_dir / "repair.json").exists() else {}
        attempt = {
            "attempt": attempt_no,
            "label": label,
            "repair_process": repair_process,
            "eval_process": eval_process,
            "repair": repair,
            "result": result,
            "agent_workspace": str(workspace),
            "context_file_limit": context_files,
        }
        attempts.append(attempt)
        if result.get("resolved"):
            decision_log.append({"attempt": attempt_no, "decision": "COMPLETE",
                                 "reason": "all configured tests passed"})
            break
        if attempt_no >= max_attempts:
            decision_log.append({"attempt": attempt_no, "decision": "STOP",
                                 "reason": "maximum repair attempts reached"})
            break

        classification = classify_attempt(task, attempt_dir, current_retrieval)
        attempt["attribution"] = classification
        if arm == "C-fixed-second":
            decision = decide_fixed(attempt_no, 0, max_attempts, MAX_SUPPLEMENTAL)
        elif arm == "D-selective":
            decision = decide_action(classification["attribution"], classification["profile"],
                                     attempt_no, 0, max_attempts, MAX_SUPPLEMENTAL)
        elif arm == "A-native":
            decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                        "reason": "native Codex retry without injected IR evidence"}
        elif arm == B_BLIND_ARM:
            decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                        "reason": "blind retry with initial RRF and no failure feedback"}
        elif arm == E_ARM:
            decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                        "reason": "matched feedback-only retry; keep the initial RRF evidence"}
        else:
            decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                        "reason": "one-RRF arm never injects another external retrieval"}
        decision = decision.to_dict() if hasattr(decision, "to_dict") else dict(decision)
        decision_log.append({"attempt": attempt_no, **decision, "attribution": classification["attribution"]})
        if decision["action"] in ("STOP", "DIAGNOSE_ENVIRONMENT"):
            break

        failure = classification["signals"]
        changed = repair.get("changed_files", [])
        evidence_paths = []
        if current_retrieval is not None:
            evidence_paths = read_json(current_retrieval).get("ranked_paths", [])
        feedback_path = attempt_dir / "feedback.txt"
        feedback_path.write_text(feedback_text(failure, changed, evidence_paths))

        if decision["should_retrieve"]:
            query_path = attempt_dir / "query_supplemental.md"
            query_path.write_text(build_query_b(issue.read_text(), failure, changed))
            supplemental_path = attempt_dir / "retrieval_supplemental.json"
            retrieval_process = invoke_retrieval(task, query_path, f"{arm}-a2", supplemental_path)
            first = read_json(current_retrieval) if current_retrieval else {"ranked": [], "ranked_paths": []}
            merged = merge_retrievals(first, read_json(supplemental_path))
            current_retrieval = attempt_dir / "retrieval_merged.json"
            write_json(current_retrieval, merged)
            decision_log[-1]["retrieval_process"] = retrieval_process
            decision_log[-1]["added_paths"] = merged.get("added_supplemental_paths", [])
        previous_patch = attempt_dir / "patch.diff"
        if not previous_patch.exists() or not previous_patch.read_text(errors="replace").strip():
            previous_patch = None

    overview.update({
        "seconds": round(time.time() - run_started, 2),
        "attempts": attempts,
        "decision_log": decision_log,
        "budget_exhausted": budget_exhausted,
        "pass_at_1": bool(attempts and attempts[0]["result"].get("resolved")),
        "resolved": bool(attempts and attempts[-1]["result"].get("resolved")),
        "codex_calls": len(attempts),
        "timeout_count": sum(1 for item in attempts if item.get("repair", {}).get("timed_out")),
        "eval_timeout_count": sum(1 for item in attempts if item.get("result", {}).get("timed_out")),
        "retrieval_calls": 0 if arm == "A-native" else (1 + sum(
            1 for item in decision_log if item.get("decision", item.get("action")) == RETRIEVE)),
        "retrieval_verification": scope_verification(initial),
        "supplemental_retrieval_verification": [scope_verification(
            arm_dir / f"attempt-{item['attempt']}" / "retrieval_supplemental.json")
            for item in attempts
            if (arm_dir / f"attempt-{item['attempt']}" / "retrieval_supplemental.json").exists()],
        "usage": [item.get("repair", {}).get("usage") for item in attempts],
        "workspace_isolation": {"root": str(agent_workspaces), "unique_per_attempt": True},
    })
    overview["artifacts"] = {f"attempt-{item['attempt']}": artifact(
        arm_dir / f"attempt-{item['attempt']}", out_dir / f"attempt-{item['attempt']}"
    ) for item in attempts}
    write_json(out_dir / "run.json", overview)
    return overview


def run_task(task: dict, runs: Path, results: Path, codex_timeout: int, test_timeout: int,
             arm_budget: float = 2400.0, max_attempts: int = MAX_ATTEMPTS,
             provenance: dict | None = None, arms: tuple[str, ...] = ARMS,
             agent_workspaces: Path | None = None) -> list[dict]:
    qid = task["qid"]
    source = Path(task["source_tree"])
    issue = WORK / "issues" / task["issue"]
    if not source.exists() or not issue.exists():
        raise RuntimeError(f"missing reusable source/issue for {qid}: {source}, {issue}")
    shared_dir = runs / qid / "shared"
    shared_dir.mkdir(parents=True, exist_ok=True)
    shared = shared_dir / "retrieval_initial.json"
    retrieval_process = invoke_retrieval(task, issue, "shared-rrf-initial", shared)
    write_json(shared_dir / "retrieval_process.json", retrieval_process)
    write_json(shared_dir / "retrieval_verification.json", scope_verification(shared))
    rows: list[dict] = []
    # Write after every arm so an interrupted batch still leaves readable rows.
    for arm in arms:
        rows.append(run_arm(task, arm, shared, runs, results, codex_timeout, test_timeout,
                            arm_budget, max_attempts, provenance, agent_workspaces))
        run_path = results / "runs" / f"{qid}.json"
        previous = read_json(run_path) if run_path.exists() else []
        current = {row["arm"] for row in rows}
        merged = [row for row in previous if row.get("arm") not in current] + rows
        write_json(run_path, merged)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="scripts/repair/tasks_pilot.json")
    ap.add_argument("--qids", nargs="*")
    ap.add_argument("--runs-dir", default=str(ROOT / ".scratch/stage2_runs"))
    ap.add_argument("--results-dir", default=str(ROOT / "results/repair"))
    ap.add_argument("--agent-workspaces", default=str(AGENT_WORKSPACES),
                    help="unique agent-visible worktrees; must remain outside run metadata")
    ap.add_argument("--codex-timeout", type=int, default=600)
    ap.add_argument("--test-timeout", type=int, default=900)
    ap.add_argument("--arm-budget", type=float, default=2400.0,
                    help="wall-clock seconds allowed per bug-method pair (identical for all arms)")
    ap.add_argument("--max-attempts", type=int, default=MAX_ATTEMPTS)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--arms", nargs="*", default=None,
        help="subset of arms to run (default: frozen A/B/C/D/E)")
    args = ap.parse_args()
    arms = tuple(args.arms) if args.arms else ARMS
    unknown = [arm for arm in arms if arm not in SUPPORTED_ARMS]
    if unknown:
        raise SystemExit(f"unknown arms: {unknown}")
    tasks = read_json(ROOT / args.tasks)
    if args.qids:
        tasks = [task for task in tasks if task["qid"] in set(args.qids)]
    if not tasks:
        raise SystemExit("no tasks selected")
    runs = Path(args.runs_dir).resolve()
    results = Path(args.results_dir).resolve()
    agent_workspaces = Path(args.agent_workspaces).resolve()
    runs.mkdir(parents=True, exist_ok=True)
    results.mkdir(parents=True, exist_ok=True)
    agent_workspaces.mkdir(parents=True, exist_ok=True)
    started = time.time()
    tasks_file = ROOT / args.tasks
    config = {
        "protocol_version": PROTOCOL_VERSION,
        "tasks_file": str(tasks_file),
        "tasks_sha256": hashlib.sha256(tasks_file.read_bytes()).hexdigest(),
        "qids": [task["qid"] for task in tasks],
        "arms": list(arms),
        "arm_definitions": {
            "A-native": "no initial IR; failure feedback retry",
            B_BLIND_ARM: "initial RRF; no failure feedback; blind retry",
            "C-fixed-second": "initial RRF; failure feedback; fixed supplemental retrieval",
            "D-selective": "initial RRF; failure feedback; evidence-driven supplemental retrieval",
            E_ARM: "initial RRF; failure feedback; retry without supplemental retrieval",
        },
        "model": "gpt-6-sol",
        "reasoning_effort": "medium",
        "codex_timeout": args.codex_timeout,
        "test_timeout": args.test_timeout,
        "arm_budget": args.arm_budget,
        "max_attempts": args.max_attempts,
        "max_supplemental_retrievals": MAX_SUPPLEMENTAL,
        "initial_context_files": INITIAL_CONTEXT_FILES,
        "supplemental_context_files": SUPPLEMENTAL_CONTEXT_FILES,
        "retrieval_scope": "version",
        "retrieval_method": "fuse",
        "retrieval_top_k": 10,
        "retrieval_expand_budget": 10,
        "retrieval_hops": 1,
        "retrieval_depth": 200,
        "retrieval_app_work": os.environ.get("IR_APP_WORK", "/home/three/ir-work"),
        "runs_dir": str(runs),
        "results_dir": str(results),
        "agent_workspaces": str(agent_workspaces),
    }
    provenance = code_provenance(config)
    write_json(results / "provenance.json", provenance)
    print("provenance: " + json.dumps({k: provenance[k] for k in
                                       ("code_git_sha", "code_diff_sha256", "config_sha256")}),
          flush=True)
    all_rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        future_map = {pool.submit(run_task, task, runs, results, args.codex_timeout,
                                  args.test_timeout, args.arm_budget,
                                  args.max_attempts, provenance, arms, agent_workspaces): task for task in tasks}
        for future in concurrent.futures.as_completed(future_map):
            task = future_map[future]
            try:
                rows = future.result()
                all_rows.extend(rows)
                write_json(results / "runs" / f"{task['qid']}.json", rows)
                print(f"{task['qid']}: " + ", ".join(
                    f"{row['arm']}={'PASS' if row['resolved'] else 'FAIL'}" for row in rows), flush=True)
            except Exception as exc:  # preserve a structured incomplete task
                write_json(results / "runs" / f"{task['qid']}.error.json", {
                    "qid": task["qid"], "error": repr(exc), "seconds": round(time.time() - started, 2)
                })
                print(f"{task['qid']}: ERROR {exc}", flush=True)
    write_json(results / "run_manifest.json", {
        "tasks": len(tasks), "arms": list(arms), "codex_timeout": args.codex_timeout,
        "test_timeout": args.test_timeout, "arm_budget": args.arm_budget,
        "max_attempts": args.max_attempts, "started_at": started,
        "seconds": round(time.time() - started, 2), "rows": len(all_rows),
        "provenance": provenance,
    })


if __name__ == "__main__":
    main()

