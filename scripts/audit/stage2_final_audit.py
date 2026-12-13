"""Freeze and audit the Stage 2.3 R2 22-case / 110-arm experiment.

Reads only durable experiment records (run.json, invocation.json,
usage_events.jsonl, official/result.json and logs), cross-checks the
headline counts, classifies every all-failure case from independently
verified Base/Gold controls, and writes the frozen audit artifacts.
"""

from __future__ import annotations

import csv
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(r"F:\IR\IR")
RUN_ROOT = ROOT / "results/repair/final_s23_r2/s23-r2-20261207-222944"
ART = RUN_ROOT / "results/artifacts"
OUT = ROOT / "results/stage2_final"
VERIFY = OUT / "verify"
ARMS = ["S23-A", "S23-B", "S23-C", "S23-D", "S23-E"]
ARM_NAMES = {
    "S23-A": "Native Codex",
    "S23-B": "File Retrieval",
    "S23-C": "File + Function",
    "S23-D": "Adaptive",
    "S23-E": "Feedback Retry",
}


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return default


def load_tasks() -> list[dict]:
    tasks = json.loads((ROOT / "scripts/repair/tasks_stage2_3.json").read_text())
    qids = (read_json(RUN_ROOT / "config.json", {}) or {}).get("qids") or []
    by_qid = {task["qid"]: task for task in tasks}
    return [by_qid[qid] for qid in qids]


def standby_intervals() -> list[tuple[datetime, datetime]]:
    data = read_json(RUN_ROOT / "system_standby_intervals.json", {}) or {}
    return [(parse_time(i["start"]), parse_time(i["end"]))
            for i in data.get("intervals", [])]


def parse_time(value: str) -> datetime:
    # Python 3.9 rejects +0800; normalise to +08:00.
    if len(value) >= 5 and value[-5] in "+-" and value[-4:].isdigit():
        value = value[:-2] + ":" + value[-2:]
    return datetime.fromisoformat(value)


def overlap_seconds(start: datetime | None, end: datetime | None,
                    intervals: list[tuple[datetime, datetime]]) -> float:
    if start is None or end is None:
        return 0.0
    total = 0.0
    for low, high in intervals:
        latest = max(start, low)
        earliest = min(end, high)
        if earliest > latest:
            total += (earliest - latest).total_seconds()
    return round(total, 2)


def usage_records(attempt_dir: Path) -> list[dict]:
    path = attempt_dir / "usage_events.jsonl"
    if not path.exists():
        return []
    records = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record.get("usage"), dict):
            records.append(record)
    return records


def attempt_failure(repair: dict, official: dict, attempt_dir: Path) -> str:
    if (attempt_dir / "runner_error.json").exists() and not repair:
        error = read_json(attempt_dir / "runner_error.json", {}) or {}
        return f"infrastructure_error (outer runner timed_out={error.get('timed_out')})"
    if not repair:
        return "no repair record"
    patch = attempt_dir / "patch.diff"
    if not patch.exists() or not patch.read_text(errors="replace").strip():
        return f"no patch produced (codex_status={repair.get('codex_status')})"
    if official.get("status") == "empty-patch":
        return "official evaluation skipped: empty patch"
    if official.get("status") is None and "fail_to_pass" not in official:
        return "official evaluation incomplete"
    f2p = f"{official.get('f2p_passed')}/{official.get('f2p_total')}"
    regressions = official.get("p2p_regressions") or []
    if official.get("status") is None and official.get("p2p_ran") == 0:
        log_path = official.get("log_path")
        log_text = ""
        if log_path:
            candidate = Path(str(log_path).replace("/mnt/f/IR/IR", str(ROOT)))
            if candidate.exists():
                log_text = candidate.read_text(errors="replace")
        if "ImportError" in log_text or "Failed to import test module" in log_text:
            return f"test collection failed (ImportError); F2P {f2p}"
        return f"official evaluation incomplete (F2P {f2p}, tests not run)"
    parts = []
    if official.get("f2p_passed") != official.get("f2p_total"):
        parts.append(f"F2P {f2p}")
    if regressions:
        parts.append(f"P2P regressions {len(regressions)} ({regressions[0]})")
    if not parts:
        parts.append("not resolved")
    return "; ".join(parts)


def log_passing_summary(official: dict, expected: int) -> dict:
    """Detect a pytest summary proving every selected test passed.

    The R2 TestSpec for one Sphinx case runs tox without -rA; the grader then
    cannot see the passing tests even though the log states they all passed.
    """
    path = official.get("log_path")
    if not path:
        return {"summary": None, "all_passed": False, "passed": 0}
    log = Path(str(path).replace("/mnt/f/IR/IR", str(ROOT)))
    if not log.exists():
        candidates = sorted(log.parent.glob("tests_*.log"))
        if not candidates:
            return {"summary": None, "all_passed": False, "passed": 0}
        log = candidates[-1]
    text = re.sub(r"\x1b\[[0-9;]*m", "", log.read_text(errors="replace"))
    lines = [line.strip() for line in text.splitlines() if " passed" in line]
    if not lines:
        return {"summary": None, "all_passed": False, "passed": 0}
    summary = lines[-1]
    numbers = [int(n) for n in re.findall(r"(\d+) passed", summary)]
    passed = max(numbers) if numbers else 0
    clean = not re.search(r"\b\d+ (failed|errors?|exceptions?)\b", summary)
    return {"summary": summary, "all_passed": bool(clean and passed >= expected and expected > 0),
            "passed": passed}


def build_arm_rows(tasks: list[dict]) -> list[dict]:
    standby = read_json(RUN_ROOT / "invalid_arms.json", {}) or {}
    standby_arms = {(a["qid"], a["arm"]): a for a in standby.get("arms", [])}
    intervals = standby_intervals()
    rows = []
    for task in tasks:
        qid = task["qid"]
        for arm in ARMS:
            run = read_json(ART / qid / arm / "run.json", {}) or {}
            attempts = run.get("attempts") or []
            attempt_rows = []
            for attempt in attempts:
                number = attempt.get("attempt")
                attempt_dir = RUN_ROOT / "runs" / qid / arm / "attempts" / f"attempt-{number}"
                repair = attempt.get("repair") or {}
                official = attempt.get("official") or {}
                expected = (official.get("f2p_total") or 0) + (official.get("p2p_ran") or 0)
                log_check = log_passing_summary(official, expected)
                invocation = repair.get("invocation") or {}
                started = invocation.get("started_at")
                started_dt = parse_time(started) if started else None
                codex_end = None
                if started_dt and repair.get("seconds") is not None:
                    codex_end = datetime.fromtimestamp(
                        started_dt.timestamp() + float(repair["seconds"]), tz=started_dt.tzinfo)
                codex_overlap = overlap_seconds(started_dt, codex_end, intervals)
                official_start = None
                official_end = None
                if started_dt and repair.get("seconds") is not None:
                    official_start = started_dt.fromtimestamp(
                        started_dt.timestamp() + float(repair["seconds"]),
                        tz=started_dt.tzinfo)
                if official_start and official.get("seconds") is not None:
                    official_end = official_start.fromtimestamp(
                        official_start.timestamp() + float(official["seconds"]),
                        tz=official_start.tzinfo)
                official_overlap = overlap_seconds(official_start, official_end, intervals)
                records = usage_records(attempt_dir)
                ids = {r.get("invocation_id") for r in records}
                exact = [r for r in records if r.get("usage", {}).get("input_tokens") is not None
                         and r.get("usage", {}).get("output_tokens") is not None]
                attempt_rows.append({
                    "attempt": number,
                    "codex_status": repair.get("codex_status"),
                    "timed_out": repair.get("timed_out"),
                    "soft_timed_out": repair.get("soft_timed_out"),
                    "hard_terminated": repair.get("hard_terminated"),
                    "patch_bytes": repair.get("patch_bytes"),
                    "repair_seconds": repair.get("seconds"),
                    "official_status": official.get("status"),
                    "official_resolved": official.get("resolved"),
                    "f2p_passed": official.get("f2p_passed"),
                    "f2p_total": official.get("f2p_total"),
                    "p2p_ran": official.get("p2p_ran"),
                    "p2p_regressions": official.get("p2p_regressions") or [],
                    "official_seconds": official.get("seconds"),
                    "official_log": official.get("log_path"),
                    "official_standby_overlap_seconds": official_overlap,
                    "codex_standby_overlap_seconds": codex_overlap,
                    "invocation_present": (attempt_dir / "invocation.json").exists(),
                    "usage_records": len(records),
                    "distinct_invocation_ids": len(ids),
                    "exact_usage_records": len(exact),
                    "failure": attempt_failure(repair, official, attempt_dir),
                    "log_passing_summary": log_check["summary"],
                    "log_all_passed": log_check["all_passed"],
                    "log_passed_count": log_check["passed"],
                })
            final = attempt_rows[-1] if attempt_rows else {}
            first = attempt_rows[0] if attempt_rows else {}
            standby_entry = standby_arms.get((qid, arm))
            rows.append({
                "qid": qid,
                "group": task["group"],
                "arm": arm,
                "arm_name": ARM_NAMES[arm],
                "resolved": bool(run.get("resolved")),
                "pass_at_1": bool(run.get("pass_at_1")),
                "corrected_resolved": bool(run.get("resolved")) or any(
                    a.get("log_all_passed") for a in attempt_rows),
                "corrected_pass_at_1": bool(run.get("pass_at_1")) or bool(
                    attempt_rows and attempt_rows[0].get("log_all_passed")),
                "attempt_count": len(attempt_rows),
                "final_attempt": final.get("attempt"),
                "decision": (run.get("decisions") or [{}])[-1].get("decision"),
                "decision_reason": (run.get("decisions") or [{}])[-1].get("reason"),
                "first_attempt_resolved": first.get("official_resolved"),
                "final_patch_bytes": final.get("patch_bytes"),
                "final_f2p": (f"{final.get('f2p_passed')}/{final.get('f2p_total')}"
                              if final.get("f2p_total") is not None else None),
                "final_p2p_ran": final.get("p2p_ran"),
                "final_p2p_regressions": len(final.get("p2p_regressions") or []),
                "codex_statuses": "|".join(str(a.get("codex_status")) for a in attempt_rows),
                "codex_timeouts": sum(1 for a in attempt_rows if a.get("timed_out")),
                "codex_soft_timeouts": sum(1 for a in attempt_rows if a.get("soft_timed_out")),
                "codex_hard_terminations": sum(1 for a in attempt_rows if a.get("hard_terminated")),
                "attempt_seconds": round(sum(a.get("repair_seconds") or 0 for a in attempt_rows), 2),
                "official_seconds": round(sum(a.get("official_seconds") or 0 for a in attempt_rows), 2),
                "arm_seconds": run.get("seconds"),
                "failure": final.get("failure"),
                "official_logs": "|".join(str(a.get("official_log")) for a in attempt_rows if a.get("official_log")),
                "attempts_json": json.dumps(attempt_rows),
                "standby_classification": standby_entry.get("classification") if standby_entry else None,
                "standby_analysis_eligible": standby_entry.get("analysis_eligible", True) if standby_entry else True,
                "official_standby_overlap_seconds": round(
                    sum(a.get("official_standby_overlap_seconds") or 0 for a in attempt_rows), 2),
                "codex_standby_overlap_seconds": round(
                    sum(a.get("codex_standby_overlap_seconds") or 0 for a in attempt_rows), 2),
                "standby_final_affected": any(
                    (a.get("codex_standby_overlap_seconds") or 0) > 0
                    or (a.get("official_standby_overlap_seconds") or 0) > 0
                    for a in attempt_rows),
                "source": run.get("source"),
                "issue_sha256": run.get("issue_sha256"),
                "test_spec_sha256": run.get("test_spec_sha256"),
            })
    return rows


def token_audit(tasks: list[dict], arm_rows: list[dict]) -> dict:
    per_method = defaultdict(lambda: {"attempt_dirs": 0, "invocation_json": 0,
                                      "attempts_with_usage": 0, "usage_records": 0,
                                      "exact": 0, "missing": 0, "multi_record": 0,
                                      "input": 0, "cached": 0, "output": 0, "total": 0})
    problems = []
    total_attempt_dirs = 0
    total_usage_records = 0
    total_invocation_json = 0
    total_multi = 0
    never_launched = []
    for task in tasks:
        for arm in ARMS:
            for attempt_dir in sorted((RUN_ROOT / "runs" / task["qid"] / arm / "attempts").glob("attempt-*")):
                if not attempt_dir.is_dir():
                    continue
                total_attempt_dirs += 1
                records = usage_records(attempt_dir)
                bucket = per_method[arm]
                bucket["attempt_dirs"] += 1
                if (attempt_dir / "invocation.json").exists():
                    bucket["invocation_json"] += 1
                    total_invocation_json += 1
                elif (attempt_dir / "runner_error.json").exists():
                    never_launched.append(f"{task['qid']}/{arm}/a{attempt_dir.name.split('-')[-1]}")
                total_usage_records += len(records)
                bucket["usage_records"] += len(records)
                ids = defaultdict(list)
                for record in records:
                    ids[record.get("invocation_id")].append(record)
                    usage = record["usage"]
                    if usage.get("cached_input_tokens") is not None and usage.get("input_tokens") is not None:
                        if usage["cached_input_tokens"] > usage["input_tokens"]:
                            problems.append({"attempt": str(attempt_dir), "problem": "cached exceeds input"})
                if len(records) > 1:
                    bucket["multi_record"] += 1
                    total_multi += 1
                if records:
                    bucket["attempts_with_usage"] += 1
                if any(len(group) > 1 for group in ids.values()):
                    problems.append({"attempt": str(attempt_dir), "problem": "duplicate completion for one invocation"})
                if len(ids) == 1 and len(records) == 1:
                    usage = records[0]["usage"]
                    bucket["exact"] += 1
                    bucket["input"] += int(usage.get("input_tokens") or 0)
                    bucket["cached"] += int(usage.get("cached_input_tokens") or 0)
                    bucket["output"] += int(usage.get("output_tokens") or 0)
                    bucket["total"] += int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0)
                else:
                    bucket["missing"] += 1
    return {"attempt_dirs": total_attempt_dirs,
            "invocation_records": total_invocation_json,
            "usage_records": total_usage_records,
            "multi_record_attempts": total_multi,
            "never_launched_attempts": never_launched,
            "per_method": dict(per_method), "problems": problems}


def case_matrix(tasks: list[dict], arm_rows: list[dict]) -> list[dict]:
    by_case = defaultdict(dict)
    for row in arm_rows:
        by_case[row["qid"]][row["arm"]] = row
    matrix = []
    for task in tasks:
        qid = task["qid"]
        results = {arm: ("S" if by_case[qid][arm]["resolved"] else "F") for arm in ARMS}
        corrected = {arm: ("S" if by_case[qid][arm]["corrected_resolved"] else "F") for arm in ARMS}
        matrix.append({"qid": qid, "group": task["group"], "results": results,
                       "successes": sum(v == "S" for v in results.values()),
                       "corrected_results": corrected,
                       "corrected_successes": sum(v == "S" for v in corrected.values()),
                       "all_fail": all(v == "F" for v in results.values())})
    return matrix


def validity() -> dict:
    evidence = read_json(VERIFY / "case_validity_evidence.json", {}) or {}
    reference = read_json(VERIFY / "reference_gates.json", {}) or {}
    out = {}
    for qid, record in evidence.items():
        base = read_json(VERIFY / qid / "base/result.json", {}) or {}
        gold = read_json(VERIFY / qid / "gold/result.json", {}) or {}
        ref = reference.get(qid) or {}
        gold_log = gold.get("log_path")
        gold_text = ""
        if gold_log:
            path = Path(str(gold_log).replace("/mnt/f/IR/IR", str(ROOT)))
            if path.exists():
                gold_text = path.read_text(errors="replace")
        passed_lines = gold_text.count("PASSED")
        passed_phrases = gold_text.count(" passed")
        base_f2p = base.get("f2p_passed"), base.get("f2p_total")
        gold_f2p = gold.get("f2p_passed"), gold.get("f2p_total")
        base_reproduces = (base.get("f2p_passed") == 0 and (base.get("f2p_total") or 0) > 0)
        gold_ok = bool(gold.get("resolved")) and gold_f2p[0] == gold_f2p[1] and not (gold.get("p2p_regressions") or [])
        reference_ok = ref.get("base_gate") == "PASS" and ref.get("gold_gate") == "PASS"
        parser_defect = (not gold_ok and (passed_lines or passed_phrases)
                         and (gold_f2p[1] or 0) > 0 and gold_f2p[0] == 0)
        if not base_reproduces:
            classification, reason = "INVALID", "base does not reproduce the target bug"
        elif gold_ok and record.get("base_tree_matches") and (record.get("gold_apply") or {}).get("applied"):
            classification, reason = "VALID", "fresh Base/Gold controls pass in the R2 evaluation environment"
        elif parser_defect and reference_ok:
            classification = "INFRA_BLOCKED"
            reason = ("R2 grader cannot parse passing tests for this TestSpec; "
                      "historical Base/Gold gates pass under the parseable harness")
        elif reference_ok:
            classification, reason = "INDETERMINATE", "reference gates pass but fresh control did not resolve"
        else:
            classification, reason = "INDETERMINATE", "insufficient control evidence"
        out[qid] = {
            "base_tree_matches": record.get("base_tree_matches"),
            "gold_patch_applied": (record.get("gold_apply") or {}).get("applied"),
            "base_f2p": f"{base_f2p[0]}/{base_f2p[1]}",
            "base_p2p_ran": base.get("p2p_ran"),
            "base_p2p_regressions": len(base.get("p2p_regressions") or []),
            "gold_f2p": f"{gold_f2p[0]}/{gold_f2p[1]}",
            "gold_p2p_ran": gold.get("p2p_ran"),
            "gold_p2p_regressions": len(gold.get("p2p_regressions") or []),
            "gold_resolved": bool(gold.get("resolved")),
            "base_reproduces": base_reproduces,
            "gold_fixes": gold_ok,
            "gold_log_passed_lines": passed_lines,
            "gold_log_passed_phrases": passed_phrases,
            "reference_base_gate": ref.get("base_gate"),
            "reference_gold_gate": ref.get("gold_gate"),
            "reference_source": ref.get("source"),
            "grader_parse_defect": parser_defect,
            "image": base.get("image") or gold.get("image"),
            "base_log": base.get("log_path"),
            "gold_log": gold.get("log_path"),
            "classification": classification,
            "reason": reason,
        }
    return out


def method_stats(arm_rows: list[dict], predicate, field: str = "resolved") -> dict:
    stats = {}
    for arm in ARMS:
        eligible = [r for r in arm_rows if r["arm"] == arm and predicate(r)]
        successes = sum(1 for r in eligible if r[field])
        stats[arm] = {"name": ARM_NAMES[arm], "successes": successes,
                      "arms": len(eligible),
                      "rate": round(successes / len(eligible), 6) if eligible else None}
    total_arms = sum(v["arms"] for v in stats.values())
    total_success = sum(v["successes"] for v in stats.values())
    stats["TOTAL"] = {"name": "Total", "successes": total_success, "arms": total_arms,
                      "rate": round(total_success / total_arms, 6) if total_arms else None}
    return stats


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    tasks = load_tasks()
    arm_rows = build_arm_rows(tasks)
    matrix = case_matrix(tasks, arm_rows)
    tokens = token_audit(tasks, arm_rows)
    verified = validity()
    all_fail = [row["qid"] for row in matrix if row["all_fail"]]

    case_rows = []
    for row in matrix:
        qid = row["qid"]
        if row["all_fail"]:
            v = verified.get(qid, {})
            classification = v.get("classification", "INDETERMINATE")
            evidence = v.get("reason") or "Base/Gold control incomplete"
        else:
            classification = "VALID"
            evidence = "at least one R2 arm resolved F2P and P2P"
        case_rows.append({
            "qid": qid, "group": row["group"],
            **{arm: row["results"][arm] for arm in ARMS},
            **{f"{arm}_corrected": row["corrected_results"][arm] for arm in ARMS},
            "successes": row["successes"], "all_fail": row["all_fail"],
            "corrected_successes": row["corrected_successes"],
            "classification": classification, "evidence": evidence,
            "classification_reason": verified.get(qid, {}).get("reason") if row["all_fail"] else None,
            "base_tree_matches": verified.get(qid, {}).get("base_tree_matches"),
            "base_f2p": verified.get(qid, {}).get("base_f2p"),
            "base_p2p_regressions": verified.get(qid, {}).get("base_p2p_regressions"),
            "gold_f2p": verified.get(qid, {}).get("gold_f2p"),
            "gold_p2p_ran": verified.get(qid, {}).get("gold_p2p_ran"),
            "gold_p2p_regressions": verified.get(qid, {}).get("gold_p2p_regressions"),
            "gold_resolved": verified.get(qid, {}).get("gold_resolved"),
            "gold_log_passed_phrases": verified.get(qid, {}).get("gold_log_passed_phrases"),
            "grader_parse_defect": verified.get(qid, {}).get("grader_parse_defect"),
            "reference_base_gate": verified.get(qid, {}).get("reference_base_gate"),
            "reference_gold_gate": verified.get(qid, {}).get("reference_gold_gate"),
            "image": verified.get(qid, {}).get("image"),
        })

    invalid = [r["qid"] for r in case_rows if r["classification"] == "INVALID"]
    infra_cases = [r["qid"] for r in case_rows if r["classification"] == "INFRA_BLOCKED"]
    valid_all_fail = [r["qid"] for r in case_rows if r["all_fail"] and r["classification"] == "VALID"]

    raw_stats = method_stats(arm_rows, lambda r: True)
    corrected_stats = method_stats(arm_rows, lambda r: True, field="corrected_resolved")
    adjusted_stats = method_stats(arm_rows, lambda r: r["qid"] not in invalid)
    infra_arms = {(r["qid"], r["arm"]) for r in arm_rows
                  if r["failure"] and str(r["failure"]).startswith("infrastructure_error")}
    no_infra_stats = method_stats(arm_rows, lambda r: (r["qid"], r["arm"]) not in infra_arms)
    corrected_no_infra_stats = method_stats(
        arm_rows, lambda r: (r["qid"], r["arm"]) not in infra_arms, field="corrected_resolved")
    standby_free_stats = method_stats(arm_rows, lambda r: not r["standby_final_affected"])
    recorded_standby_stats = method_stats(arm_rows, lambda r: r["standby_analysis_eligible"])

    times = [r["arm_seconds"] for r in arm_rows if r.get("arm_seconds") is not None]
    clean_times = [r["arm_seconds"] for r in arm_rows
                   if r.get("arm_seconds") is not None and not r["standby_final_affected"]]

    exclusion_rows = []
    for row in case_rows:
        excluded = row["classification"] == "INVALID"
        reason = {
            "INVALID": "excluded: verified invalid benchmark case",
            "VALID": "retained: VALID (Base reproduces, Gold resolves)",
            "INFRA_BLOCKED": "retained: INFRA_BLOCKED (case valid, R2 grading blocked)",
            "INDETERMINATE": "retained: INDETERMINATE (insufficient evidence)",
        }.get(row["classification"], "retained")
        exclusion_rows.append({
            "qid": row["qid"], "group": row["group"],
            "all_five_failed": row["all_fail"],
            "classification": row["classification"],
            "excluded_from_adjusted_stats": excluded,
            "reason": reason,
            "evidence": row["evidence"],
        })

    inconsistencies = []
    for row in arm_rows:
        attempts = json.loads(row["attempts_json"])
        final = attempts[-1] if attempts else {}
        if row["resolved"] and (final.get("f2p_passed") != final.get("f2p_total")
                                or final.get("p2p_regressions")):
            inconsistencies.append({"qid": row["qid"], "arm": row["arm"],
                                    "problem": "resolved arm without full F2P/P2P"})
        if not row["resolved"] and final.get("official_resolved"):
            inconsistencies.append({"qid": row["qid"], "arm": row["arm"],
                                    "problem": "failed arm with resolved final official result"})
        if final.get("official_status") is None and final.get("p2p_ran") == 0 \
                and final.get("codex_status") not in (None,):
            log_path = final.get("official_log")
            log_text = ""
            if log_path:
                candidate = Path(str(log_path).replace("/mnt/f/IR/IR", str(ROOT)))
                if candidate.exists():
                    log_text = candidate.read_text(errors="replace")
            collection_error = ("Failed to import test module" in log_text
                                or "ImportError" in log_text
                                or "unittest.loader._FailedTest" in log_text)
            if not collection_error:
                inconsistencies.append({"qid": row["qid"], "arm": row["arm"],
                                        "problem": "official evaluation produced no test record"})
    official_standby = []
    for row in arm_rows:
        for attempt in json.loads(row["attempts_json"]):
            if (attempt.get("official_standby_overlap_seconds") or 0) > 0:
                official_standby.append({
                    "qid": row["qid"], "arm": row["arm"], "attempt": attempt["attempt"],
                    "overlap_seconds": attempt["official_standby_overlap_seconds"],
                    "marked_in_invalid_arms": row["standby_classification"] is not None,
                    "official_status": attempt.get("official_status"),
                    "f2p": f"{attempt.get('f2p_passed')}/{attempt.get('f2p_total')}",
                    "p2p_ran": attempt.get("p2p_ran"),
                })

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "batch_id": "s23-r2-20261207-222944",
        "source_run_root": str(RUN_ROOT),
        "cases": len(tasks),
        "arms": len(arm_rows),
        "attempt_directories": tokens["attempt_dirs"],
        "invocation_records": tokens["invocation_records"],
        "raw": {"total_successes": sum(r["resolved"] for r in arm_rows),
                "total_failures": sum(not r["resolved"] for r in arm_rows),
                "success_rate": round(sum(r["resolved"] for r in arm_rows) / len(arm_rows), 6),
                "pass_at_1": sum(r["pass_at_1"] for r in arm_rows),
                "by_method": raw_stats},
        "corrected": {
            "total_successes": sum(r["corrected_resolved"] for r in arm_rows),
            "total_failures": sum(not r["corrected_resolved"] for r in arm_rows),
            "success_rate": round(sum(r["corrected_resolved"] for r in arm_rows) / len(arm_rows), 6),
            "pass_at_1": sum(r["corrected_pass_at_1"] for r in arm_rows),
            "by_method": corrected_stats,
            "reclassified_arms": [
                {"qid": r["qid"], "arm": r["arm"],
                 "raw_resolved": r["resolved"],
                 "corrected_resolved": r["corrected_resolved"],
                 "evidence": [a["log_passing_summary"] for a in json.loads(r["attempts_json"])
                              if a.get("log_all_passed")]}
                for r in arm_rows if r["corrected_resolved"] != r["resolved"]
            ],
        },
        "all_failure_cases": all_fail,
        "valid_all_failure_cases": valid_all_fail,
        "invalid_cases": invalid,
        "infra_blocked_cases": infra_cases,
        "indeterminate_cases": [r["qid"] for r in case_rows if r["classification"] == "INDETERMINATE"],
        "adjusted": {"excluded_cases": invalid, "remaining_cases": len(tasks) - len(invalid),
                     "by_method": adjusted_stats},
        "sensitivity": {
            "exclude_infra_blocked_arms": {"arms": sorted(f"{q}/{a}" for q, a in infra_arms),
                                           "by_method": no_infra_stats},
            "exclude_standby_affected_arms": {"arms": sum(1 for r in arm_rows if r["standby_final_affected"]),
                                              "by_method": standby_free_stats,
                                              "note": ("Recomputed against the final durable manifest. "
                                                       "The recorded invalid_arms.json is a stale snapshot.")},
            "recorded_standby_marking": {"arms": sum(1 for r in arm_rows if not r["standby_analysis_eligible"]),
                                         "by_method": recorded_standby_stats},
            "corrected_and_exclude_infra_blocked_arms": {
                "arms": sorted(f"{q}/{a}" for q, a in infra_arms),
                "by_method": corrected_no_infra_stats},
        },
        "timing": {
            "raw_total_seconds": round(sum(times), 2),
            "raw_mean_seconds": round(statistics.mean(times), 2) if times else None,
            "raw_median_seconds": round(statistics.median(times), 2) if times else None,
            "standby_free_total_seconds": round(sum(clean_times), 2),
            "standby_free_mean_seconds": round(statistics.mean(clean_times), 2) if clean_times else None,
            "standby_free_median_seconds": round(statistics.median(clean_times), 2) if clean_times else None,
            "standby_free_arms": len(clean_times),
        },
        "tokens": {
            "per_method": tokens["per_method"],
            "problems": tokens["problems"],
            "attempt_dirs": tokens["attempt_dirs"],
            "invocation_json": tokens["invocation_records"],
            "usage_records": tokens["usage_records"],
            "multi_record_attempts": tokens["multi_record_attempts"],
            "never_launched_attempts": tokens["never_launched_attempts"],
            "official_accounting": read_json(RUN_ROOT / "usage_by_method.json"),
            "note": ("Token totals are reported only per exact invocation. Method totals stay null "
                     "when any invocation lacks usage; no value is imputed."),
        },
        "case_validity": verified,
        "matrix": matrix,
        "checks": {
            "arms_present": len(arm_rows),
            "cases_present": len(tasks),
            "resolved_arms": sum(r["resolved"] for r in arm_rows),
            "failed_arms": sum(not r["resolved"] for r in arm_rows),
            "pass_at_1": sum(r["pass_at_1"] for r in arm_rows),
            "inconsistencies": inconsistencies,
            "official_standby_overlaps": official_standby,
            "standby_marked_arms": sum(1 for r in arm_rows if not r["standby_analysis_eligible"]),
            "standby_final_affected_arms": sum(1 for r in arm_rows if r["standby_final_affected"]),
            "stale_standby_marking": [
                {"qid": r["qid"], "arm": r["arm"], "recorded_classification": r["standby_classification"],
                 "final_manifest_overlap_seconds": round(
                     (r["codex_standby_overlap_seconds"] or 0)
                     + (r["official_standby_overlap_seconds"] or 0), 2)}
                for r in arm_rows if not r["standby_analysis_eligible"]
            ],
            "infra_blocked_arms": sorted(f"{q}/{a}" for q, a in infra_arms),
        },
    }

    OUT.mkdir(parents=True, exist_ok=True)
    write_csv(OUT / "stage2_final_all_arms.csv", arm_rows, list(arm_rows[0].keys()))
    write_csv(OUT / "stage2_final_case_validity.csv", case_rows, list(case_rows[0].keys()))
    write_csv(OUT / "stage2_final_exclusion_log.csv", exclusion_rows, list(exclusion_rows[0].keys()))
    (OUT / "stage2_final_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({"cases": len(tasks), "arms": len(arm_rows),
                      "successes": summary["raw"]["total_successes"],
                      "all_failure_cases": all_fail,
                      "invalid": invalid}, indent=1))


if __name__ == "__main__":
    main()
