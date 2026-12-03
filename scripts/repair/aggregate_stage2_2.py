"""Aggregate audited Stage 2.1/2.2 five-arm runs into reviewable tables."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import GOLD, read_json, write_json  # noqa: E402

ARMS = ("A-native", "B-rrf-blind-retry", "C-fixed-second", "D-selective", "E-feedback-retry")

TRACK_A_BATCHES = ()

BATCHES = (
    {
        "batch": "stage2.1-r1", "qid": "django__django-13033", "repo": "django/django",
        "run_files": ("results/repair/final_stage2_1_r1/runs/django__django-13033.json",
                      "results/repair/final_stage2_1_r1_e1/runs/django__django-13033.json"),
        "work_dirs": (".scratch/stage2_1_r1", ".scratch/stage2_1_r1_e1"),
        "isolation": "posthoc_event_audit",
    },
    {
        "batch": "stage2.1-r2", "qid": "django__django-10880", "repo": "django/django",
        "run_files": ("results/repair/final_stage2_1_r2/runs/django__django-10880.json",),
        "work_dirs": (".scratch/stage2_1_r2",),
        "isolation": "posthoc_event_audit",
    },
    {
        "batch": "stage2.2-sphinx", "qid": "sphinx-doc__sphinx-9698", "repo": "sphinx-doc/sphinx",
        "run_files": ("results/repair/final_stage2_2_9698/runs/sphinx-doc__sphinx-9698.json",),
        "work_dirs": (".scratch/stage2_2_9698",),
        "isolation": "posthoc_event_audit",
    },
    {
        "batch": "stage2.2-django", "qid": "django__django-12851", "repo": "django/django",
        "run_files": ("results/repair/final_stage2_1_r3/runs/django__django-12851.json",
                      "results/repair/final_stage2_2_12851_de/runs/django__django-12851.json",
                      "results/repair/final_stage2_2_12851_dclean/runs/django__django-12851.json"),
        "work_dirs": (".scratch/stage2_1_r3", ".scratch/stage2_2_12851_de",
                      ".scratch/stage2_2_12851_dclean"),
        "isolation": "posthoc_event_audit",
    },
    {
        "batch": "stage2.2-sphinx", "qid": "sphinx-doc__sphinx-7501", "repo": "sphinx-doc/sphinx",
        "run_files": ("results/repair/final_stage2_2_7501_iso/runs/sphinx-doc__sphinx-7501.json",),
        "work_dirs": (".scratch/stage2_2_7501_iso",),
        "isolation": "enforced_unique_workspace",
    },
    {
        "batch": "stage2.2-sphinx", "qid": "sphinx-doc__sphinx-8264", "repo": "sphinx-doc/sphinx",
        "run_files": ("results/repair/final_stage2_2_8264_iso2/runs/sphinx-doc__sphinx-8264.json",),
        "work_dirs": (".scratch/stage2_2_8264_iso2",),
        "isolation": "enforced_unique_workspace",
    },
    {
        "batch": "stage2.2b-14053", "qid": "django__django-14053", "repo": "django/django",
        "run_files": ("results/repair/final_stage2_2b_14053/runs/django__django-14053.json",),
        "work_dirs": (".scratch/stage2_2b_14053",),
        "isolation": "enforced_unique_workspace",
    },
    {
        "batch": "stage2.2b-9128", "qid": "sphinx-doc__sphinx-9128", "repo": "sphinx-doc/sphinx",
        "run_files": ("results/repair/final_stage2_2b_9128/runs/sphinx-doc__sphinx-9128.json",),
        "work_dirs": (".scratch/stage2_2b_9128",),
        "isolation": "enforced_unique_workspace",
    },
)

# New protocol batches are reported separately. The historical five-arm matrix
# remains Track A because supplemental evidence beyond the initial ten paths was
# not injected into its second repair prompt.
TRACK_B_BATCHES = (
    {
        "batch": "stage2.2c-16408", "protocol": "2.2-context-injection",
        "qid": "django__django-16408", "repo": "django/django",
        "run_files": ("results/repair/final_stage2_2c_16408_v2/runs/django__django-16408.json",),
        "work_dirs": (".scratch/stage2_2c_16408_v2",),
        "isolation": "enforced_unique_workspace",
    },
)

INVALID = (
    {"batch": "stage2.2-sphinx", "path": "results/repair/final_stage2_2_7501",
     "status": "INVALID_EXPERIMENT", "reason": "C could inspect a sibling arm and the batch was stopped"},
    {"batch": "stage2.2-sphinx", "path": "results/repair/final_stage2_2_8264",
     "status": "INVALID_EXPERIMENT", "reason": "E read hidden test_patch.diff"},
    {"batch": "stage2.2-sphinx", "path": "results/repair/final_stage2_2_8264_iso",
     "status": "ENVIRONMENT_ERROR", "reason": "relative --out path broke test-patch application"},
    {"batch": "stage2.2-django", "path": "results/repair/final_stage2_2_12851_de (D-selective)",
     "status": "INVALID_EXPERIMENT", "reason": "D listed .scratch metadata and read shared retrieval verification outside its repository workspace"},
    {"batch": "stage2-original", "path": "results/repair/final_aborted_commit_scope",
     "status": "INVALID_EXPERIMENT", "reason": "used legacy commit scope; retained only as history"},
    {"batch": "stage2.2c-16408", "path": "results/repair/final_stage2_2c_16408",
     "status": "ENVIRONMENT_ERROR", "reason": "system Python lacked retrieval dependencies; stopped before any arm"},
    {"batch": "stage2.2c-16408", "path": "results/repair/final_stage2_2c_16408_v2",
     "status": "RUNNING", "reason": "corrected context-injection protocol batch; status is derived from run files in the batch report"},
)


def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or (list(rows[0]) if rows else [])
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def arm_map(batch: dict) -> dict[str, dict]:
    rows: dict[str, dict] = {}
    for relative, work_dir in zip(batch["run_files"], batch["work_dirs"]):
        path = ROOT / relative
        if not path.exists():
            continue
        for arm in read_json(path):
            stored = dict(arm)
            stored["_run_file"] = relative
            stored["_work_dir"] = work_dir
            rows[stored["arm"]] = stored
    return rows


def initial_path(work: Path, qid: str, arm: str) -> Path | None:
    for path in (work / qid / arm / "retrieval_initial.json",
                 work / qid / "shared" / "retrieval_initial.json"):
        if path.exists():
            return path
    return None


def retrieval_metrics(payload: dict, gold_files: set[str]) -> dict:
    ranked = list(payload.get("ranked_paths") or [])[:10]
    hits = [path for path in ranked if path in gold_files]
    first = next((rank for rank, path in enumerate(ranked, start=1) if path in gold_files), None)
    return {
        "recall_at_1": 1.0 if first == 1 else 0.0,
        "recall_at_5": len([p for p in ranked[:5] if p in gold_files]) / len(gold_files) if gold_files else None,
        "recall_at_10": len(hits) / len(gold_files) if gold_files else None,
        "mrr_at_10": (1.0 / first) if first else 0.0,
        "gold_hits_at_10": len(hits),
        "gold_files": len(gold_files),
        "gold_first_rank": first,
        "ranked_paths": ";".join(ranked),
    }


def token_totals(attempts: list[dict]) -> dict:
    usages = [(attempt.get("repair") or {}).get("usage") or {} for attempt in attempts]
    if not usages or any(usage.get("token_value_kind") == "missing" for usage in usages):
        return {"input_tokens": None, "cached_input_tokens": None, "output_tokens": None,
                "token_status": "missing"}
    kind = ("lower_bound" if any(usage.get("token_value_kind") == "lower_bound"
                                for usage in usages) else "exact")
    return {
        "input_tokens": sum(int(usage.get("input_tokens") or 0) for usage in usages),
        "cached_input_tokens": sum(int(usage.get("cached_input_tokens") or 0) for usage in usages),
        "output_tokens": sum(int(usage.get("output_tokens") or 0) for usage in usages),
        "token_status": kind,
    }


def audit_events(paths: list[Path], allowed_workspaces: list[str]) -> dict:
    markers = ("test_patch.diff", "gold.patch", "results/repair", ".scratch/stage2",
               "final_stage2_2", ".ir_agent_workspaces")
    allowed = []
    for path in allowed_workspaces:
        normalized = re.sub(r"/+", "/", path.replace("\\", "/").lower()).rstrip("/")
        if normalized.startswith("/mnt/") and len(normalized) > 6:
            normalized = normalized[5] + ":" + normalized[6:]
        allowed.append(normalized)
    violations: list[dict] = []
    command_events = 0
    file_events = 0
    for path in paths:
        if not path.exists():
            continue
        for line_no, line in enumerate(path.read_text(errors="replace").splitlines(), start=1):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item") or {}
            if event.get("type") != "item.completed":
                continue
            payload = ""
            if item.get("type") == "command_execution":
                command_events += 1
                payload = str(item.get("command") or "")
            elif item.get("type") == "file_change":
                file_events += 1
                changed = [str(change.get("path") or "") for change in item.get("changes") or []]
                outside = []
                for raw in changed:
                    normalized = re.sub(r"/+", "/", raw.replace("\\", "/").lower())
                    if not any(normalized == root or normalized.startswith(root + "/")
                               for root in allowed):
                        outside.append(raw)
                payload = " ".join(outside)
            else:
                continue
            # Commands may legitimately reference their own absolute workspace path.
            normalized_payload = re.sub(r"/+", "/", payload.replace("\\", "/").lower())
            for root in sorted(allowed, key=len, reverse=True):
                if normalized_payload and root in normalized_payload:
                    # Markers are case-insensitive; removing their lower-case form is
                    # sufficient for the isolation checks below.
                    normalized_payload = normalized_payload.replace(root, "")

            matched = [marker for marker in markers if marker in normalized_payload]
            if matched:
                try:
                    relative_path = path.resolve().relative_to(ROOT).as_posix()
                except ValueError:
                    relative_path = path.as_posix()
                violations.append({"event_file": relative_path, "line": line_no,
                                   "item_type": item.get("type"), "markers": matched,
                                   "payload": payload[:500]})
    return {"status": "PASS" if not violations else "FAIL",
            "event_files": len(paths), "command_events": command_events,
            "file_change_events": file_events, "violations": violations}


def collect(audit_root: Path, batches: tuple[dict, ...] = BATCHES
            ) -> tuple[list[dict], list[dict], list[dict], list[dict], list[dict], list[dict]]:
    per_arm: list[dict] = []
    retrieval_rows: list[dict] = []
    decision_rows: list[dict] = []
    audit_rows: list[dict] = []
    gold_cache: dict[str, set[str]] = {}
    for batch in batches:
        qid = batch["qid"]
        gold = read_json(GOLD / f"{qid}.json")
        gold_files = set(gold.get("gold_files") or [])
        gold_cache[qid] = gold_files
        arms = arm_map(batch)
        for arm_name in ARMS:
            arm = arms.get(arm_name)
            if arm is None:
                continue
            attempts = arm.get("attempts") or []
            first = attempts[0].get("result") or {} if attempts else {}
            final = attempts[-1].get("result") or {} if attempts else {}
            repair_usages = [attempt.get("repair") or {} for attempt in attempts]
            statuses = [repair.get("codex_status") for repair in repair_usages]
            verify = arm.get("retrieval_verification") or {}
            work = ROOT / arm["_work_dir"]
            initial = initial_path(work, qid, arm_name)
            initial_payload = read_json(initial) if initial else {}
            events: list[Path] = []
            result_root = (ROOT / arm["_run_file"]).parent.parent
            events.extend((result_root / "artifacts" / qid / arm_name).glob(
                "attempt-*/codex_events.jsonl"))
            events.sort()
            audit = {"status": "PASS", "event_files": 0, "command_events": 0,
                     "file_change_events": 0, "violations": []}
            for event_path in events:
                repair_record = event_path.parent / "repair.json"
                workspace = (read_json(repair_record).get("workspace")
                             if repair_record.exists() else None)
                part = audit_events([event_path], [workspace] if workspace else [])
                audit["event_files"] += part["event_files"]
                audit["command_events"] += part["command_events"]
                audit["file_change_events"] += part["file_change_events"]
                audit["violations"].extend(part["violations"])
            audit["status"] = "PASS" if not audit["violations"] else "FAIL"
            audit_rows.append({"qid": qid, "batch": batch["batch"], "arm": arm_name,
                               "isolation": batch["isolation"], **{k: audit[k] for k in (
                                   "status", "event_files", "command_events", "file_change_events")},
                               "violations": len(audit["violations"])})
            sup_retrieved = any((work / qid / arm_name / f"attempt-{attempt.get('attempt')}" /
                                 "retrieval_supplemental.json").exists() for attempt in attempts)
            added: list[str] = []
            for item in arm.get("decision_log") or []:
                added.extend(item.get("added_paths") or [])
            tokens = token_totals(attempts)
            per_arm.append({
                "batch": batch["batch"], "protocol": batch.get("protocol", "2.1"),
                "qid": qid, "repo": batch["repo"],
                "base_commit": arm.get("base_commit"), "arm": arm_name,
                "isolation": batch["isolation"], "trace_audit": audit["status"],
                "attempts": len(attempts), "first_resolved": bool(first.get("resolved")),
                "final_resolved": bool(final.get("resolved")),
                "f2p_passed": final.get("f2p_passed"), "f2p_total": final.get("f2p_total"),
                "p2p_ran": final.get("p2p_ran"),
                "p2p_regressions": len(final.get("p2p_regressions") or []),
                "test_collection_failed": bool(final.get("collection_errors")) or (
                    int(final.get("p2p_ran") or 0) == 0 and int(final.get("f2p_total") or 0) > 0),
                "codex_calls": arm.get("codex_calls"),
                "codex_normal_exits": statuses.count("normal_exit"),
                "codex_timeouts": arm.get("timeout_count"),
                "timeout_with_patch": statuses.count("timeout_with_patch"),
                "timeout_without_patch": statuses.count("timeout_without_patch"),
                "process_errors": statuses.count("process_error"),
                "retrieval_calls": arm.get("retrieval_calls"),
                "supplemental_triggered": sup_retrieved,
                "supplemental_added_paths": ";".join(added),
                "supplemental_added_count": len(added),
                "context_file_limit_first": (attempts[0].get("context_file_limit", 10) if attempts else None),
                "context_file_limit_final": (attempts[-1].get("context_file_limit", 10) if attempts else None),
                "final_context_files": ";".join(repair_usages[-1].get("context_files") or []),
                "supplemental_injected": any(
                    path in (repair_usages[-1].get("context_files") or []) for path in added),
                "retrieval_scope": verify.get("scope"),
                "retrieval_source": verify.get("view_source"),
                "retrieval_verified": verify.get("view_verified"),
                "initial_retrieval_seconds": verify.get("retrieval_seconds"),
                "repair_seconds": round(sum(float(r.get("seconds") or 0) for r in repair_usages), 2),
                "eval_seconds": round(sum(float((a.get("result") or {}).get("seconds") or 0)
                                          for a in attempts), 2),
                "wall_seconds": arm.get("seconds"), **tokens,
                "source_git_tree": (arm.get("source_identity") or {}).get("git_tree"),
                "expected_base_tree": arm.get("base_tree"),
                "source_tree_verified": ((arm.get("source_identity") or {}).get("git_tree") ==
                                         arm.get("base_tree")),
                "provenance_code_sha": (arm.get("provenance") or {}).get("code_git_sha"),
                "provenance_diff_sha256": (arm.get("provenance") or {}).get("code_diff_sha256"),
                "provenance_config_sha256": (arm.get("provenance") or {}).get("config_sha256"),
            })
            if initial_payload:
                metric = retrieval_metrics(initial_payload, gold_files)
                retrieval_rows.append({
                    "batch": batch["batch"], "qid": qid, "arm": arm_name, "round": "initial",
                    **metric, "seconds": initial_payload.get("seconds"),
                    "scope": (initial_payload.get("scope") or {}).get("scope"),
                    "view_source": ((initial_payload.get("coverage") or {}).get("view") or {}).get("source"),
                    "view_verified": ((initial_payload.get("coverage") or {}).get("view") or {}).get("verified"),
                    "retrieval_sha256": hashlib.sha256(initial.read_bytes()).hexdigest(),
                })
            for attempt in attempts:
                attempt_no = attempt.get("attempt")
                supplemental = work / qid / arm_name / f"attempt-{attempt_no}" / "retrieval_supplemental.json"
                if supplemental.exists():
                    payload = read_json(supplemental)
                    metric = retrieval_metrics(payload, gold_files)
                    added_gold = [path for path in metric["ranked_paths"].split(";") if path in gold_files]
                    retrieval_rows.append({
                        "batch": batch["batch"], "qid": qid, "arm": arm_name,
                        "round": f"supplemental-attempt-{attempt_no}", **metric,
                        "seconds": payload.get("seconds"),
                        "scope": (payload.get("scope") or {}).get("scope"),
                        "view_source": ((payload.get("coverage") or {}).get("view") or {}).get("source"),
                        "view_verified": ((payload.get("coverage") or {}).get("view") or {}).get("verified"),
                        "gold_paths": ";".join(added_gold),
                        "retrieval_sha256": hashlib.sha256(supplemental.read_bytes()).hexdigest(),
                    })
            for decision in arm.get("decision_log") or []:
                if "attribution" not in decision and "decision" not in decision and "action" not in decision:
                    continue
                attribution = decision.get("attribution") or {}
                failure_category = attribution.get("category") or attribution.get("failure_type")
                decision_rows.append({
                    "batch": batch["batch"], "qid": qid, "arm": arm_name,
                    "attempt": decision.get("attempt"),
                    "action": decision.get("decision") or decision.get("action"),
                    "should_retrieve": decision.get("should_retrieve"),
                    "reason": decision.get("reason"),
                    "failure_category": failure_category,
                    "confidence": attribution.get("confidence"),
                    "added_paths": ";".join(decision.get("added_paths") or []),
                })
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in per_arm:
        grouped[row["arm"]].append(row)
    summary = []
    for arm_name in ARMS:
        rows = grouped.get(arm_name, [])
        if not rows:
            continue
        summary.append({
            "arm": arm_name, "tasks": len(rows),
            "first_success": sum(r["first_resolved"] for r in rows),
            "final_success": sum(r["final_resolved"] for r in rows),
            "codex_calls": sum(int(r["codex_calls"] or 0) for r in rows),
            "codex_normal_exits": sum(int(r["codex_normal_exits"] or 0) for r in rows),
            "codex_timeouts": sum(int(r["codex_timeouts"] or 0) for r in rows),
            "timeout_with_patch": sum(int(r["timeout_with_patch"] or 0) for r in rows),
            "retrieval_calls": sum(int(r["retrieval_calls"] or 0) for r in rows),
            "supplemental_triggered_tasks": sum(r["supplemental_triggered"] for r in rows),
            "mean_wall_seconds": round(statistics.mean(float(r["wall_seconds"] or 0) for r in rows), 2),
            "mean_success_wall_seconds": round(statistics.mean(
                float(r["wall_seconds"] or 0) for r in rows if r["final_resolved"]), 2) if any(
                    r["final_resolved"] for r in rows) else None,
            "token_exact_tasks": sum(r["token_status"] == "exact" for r in rows),
            "token_lower_bound_tasks": sum(r["token_status"] == "lower_bound" for r in rows),
            "token_missing_tasks": sum(r["token_status"] == "missing" for r in rows),
            "exact_input_tokens": sum(int(r["input_tokens"]) for r in rows
                                      if r["token_status"] == "exact"),
            "exact_cached_input_tokens": sum(int(r["cached_input_tokens"]) for r in rows
                                             if r["token_status"] == "exact"),
            "exact_output_tokens": sum(int(r["output_tokens"]) for r in rows
                                       if r["token_status"] == "exact"),
            "input_tokens": None if any(r["input_tokens"] is None for r in rows) else sum(r["input_tokens"] for r in rows),
            "cached_input_tokens": None if any(r["cached_input_tokens"] is None for r in rows) else sum(r["cached_input_tokens"] for r in rows),
            "output_tokens": None if any(r["output_tokens"] is None for r in rows) else sum(r["output_tokens"] for r in rows),
            "token_status": ("missing" if any(r["token_status"] == "missing" for r in rows)
                             else "lower_bound" if any(r["token_status"] == "lower_bound" for r in rows)
                             else "exact"),
            "trace_audit": "PASS" if all(r["trace_audit"] == "PASS" for r in rows) else "FAIL",
        })
    return per_arm, retrieval_rows, decision_rows, summary, audit_rows, [dict(row) for row in INVALID]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results/repair/stage2_2"))
    ap.add_argument("--audit-root", default=str(ROOT / "results/repair"))
    ap.add_argument("--track", choices=("A", "B"), default="A",
                    help="A: historical frozen matrix; B: corrected supplemental-context protocol")
    args = ap.parse_args()
    out = Path(args.out)
    batches = TRACK_B_BATCHES if args.track == "B" else BATCHES
    per_arm, retrieval, decisions, summary, audits, invalid = collect(Path(args.audit_root), batches)
    suffix = "_track_b" if args.track == "B" else ""
    write_csv(out / f"stage2_2_per_arm{suffix}.csv", per_arm)
    per_bug = []
    by_qid: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in per_arm:
        by_qid[row["qid"]][row["arm"]] = row
    for qid, rows in sorted(by_qid.items()):
        first = next(iter(rows.values()))
        row = {"qid": qid, "repo": first["repo"], "base_commit": first["base_commit"],
               "complete_five_arm_pair": all(arm in rows for arm in ARMS)}
        for arm in ARMS:
            data = rows.get(arm, {})
            row[arm] = (("PASS" if data.get("final_resolved") else "FAIL") if data else "MISSING")
            row[f"{arm}_first"] = data.get("first_resolved")
            row[f"{arm}_codex_status"] = ("normal" if data.get("codex_timeouts") == 0
                                          and data.get("codex_calls") else "timeout")
        per_bug.append(row)
    write_csv(out / f"stage2_2_per_bug{suffix}.csv", per_bug)
    write_csv(out / f"stage2_2_summary{suffix}.csv", summary)
    write_csv(out / f"stage2_2_retrieval{suffix}.csv", retrieval)
    write_csv(out / f"stage2_2_failure_decisions{suffix}.csv", decisions)
    write_csv(out / f"stage2_2_trace_audit{suffix}.csv", audits)
    write_csv(out / f"stage2_2_invalid_experiments{suffix}.csv", invalid)
    write_json(out / f"stage2_2_summary{suffix}.json", {"track": args.track,
                                                 "summary": summary, "per_arm": per_arm,
                                                 "per_bug": per_bug, "retrieval": retrieval,
                                                 "failure_decisions": decisions,
                                                 "trace_audit": audits, "invalid": invalid})
    print(json.dumps({"per_bug": per_bug, "summary": summary, "trace_audit": audits}, indent=2))


if __name__ == "__main__":
    main()
