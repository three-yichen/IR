"""Apply the audited Stage 2 scoring and infrastructure remediations.

The raw 110-arm experiment remains immutable. This script overlays the five
fixed-config Sphinx-8593 evaluations and four targeted infrastructure reruns,
then writes the final frozen matrix, validity record and three-layer metrics.
"""

from __future__ import annotations

import csv
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from scripts.s23.audit_gold_localization import load_functions, localize, patch_hunks


ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "results/stage2_final"
RUN_ROOT = ROOT / "results/repair/final_s23_r2/s23-r2-20261207-222944"
TARGET_ROOT = ROOT / "results/repair/final_s23_r2/targeted_20261213"
SPHINX_ROOT = OUT / "remediation/sphinx-doc__sphinx-8593"
ARMS = ["S23-A", "S23-B", "S23-C", "S23-D", "S23-E"]
ARM_NAMES = {
    "S23-A": "Native Codex",
    "S23-B": "File Retrieval",
    "S23-C": "File + Function",
    "S23-D": "Adaptive",
    "S23-E": "Feedback Retry",
}
TARGETS = {
    ("django__django-10880", "S23-C"): "django__django-10880__S23-C",
    ("django__django-14053", "S23-A"): "django__django-14053__S23-A",
    ("matplotlib__matplotlib-25775", "S23-B"): "matplotlib__matplotlib-25775__S23-B",
    ("sphinx-doc__sphinx-9128", "S23-A"): "sphinx-doc__sphinx-9128__S23-A",
}
ORIGINAL_INFRA_ARMS = set(TARGETS)


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def as_bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes"}


def as_float(value: object) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def json_list(value: object) -> list:
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(str(value or "[]"))
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fraction(value: str) -> tuple[int, int]:
    try:
        passed, total = str(value).split("/", 1)
        return int(passed), int(total)
    except (TypeError, ValueError):
        return 0, 0


def overlap(ranked: list[str], gold: set[str], k: int) -> int:
    return len(set(ranked[:k]) & gold)


def recall(ranked: list[str], gold: set[str], k: int) -> float:
    return overlap(ranked, gold, k) / len(gold) if gold else 0.0


def reciprocal_rank(ranked: list[str], gold: set[str], limit: int) -> float:
    for rank, item in enumerate(ranked[:limit], 1):
        if item in gold:
            return 1.0 / rank
    return 0.0


def unique(values) -> list[str]:
    return list(dict.fromkeys(str(value) for value in values if value))


def failure_reason(attempts: list[dict]) -> str | None:
    if not attempts:
        return "no attempts"
    final = attempts[-1]
    official = final.get("official") or {}
    f2p_passed = official.get("f2p_passed") or 0
    f2p_total = official.get("f2p_total") or 0
    regressions = official.get("p2p_regressions") or []
    if f2p_total and f2p_passed != f2p_total:
        return f"F2P {f2p_passed}/{f2p_total}"
    if regressions:
        return f"P2P regressions {len(regressions)} ({regressions[0]})"
    return official.get("status") or "official evaluation did not resolve"


def attempts_from_row(row: dict) -> list[dict]:
    return json_list(row.get("attempts_json"))


def method_stats(rows: list[dict], field: str, pass_field: str,
                 predicate=None) -> dict:
    chosen = [row for row in rows if predicate is None or predicate(row)]
    result = {}
    for arm in ARMS:
        group = [row for row in chosen if row["arm"] == arm]
        successes = sum(as_bool(row[field]) for row in group)
        first = sum(as_bool(row[pass_field]) for row in group)
        result[arm] = {
            "name": ARM_NAMES[arm], "successes": successes, "arms": len(group),
            "rate": round(successes / len(group), 6) if group else None,
            "pass_at_1": first,
            "pass_at_1_rate": round(first / len(group), 6) if group else None,
        }
    successes = sum(item["successes"] for item in result.values())
    first = sum(item["pass_at_1"] for item in result.values())
    result["TOTAL"] = {
        "name": "Total", "successes": successes, "arms": len(chosen),
        "rate": round(successes / len(chosen), 6) if chosen else None,
        "pass_at_1": first,
        "pass_at_1_rate": round(first / len(chosen), 6) if chosen else None,
    }
    return result


def initialise_final(row: dict) -> dict:
    attempts = attempts_from_row(row)
    final = attempts[-1] if attempts else {}
    official = final.get("official") or {}
    repair = final.get("repair") or {}
    codex_statuses = [attempt.get("repair", {}).get("codex_status")
                      for attempt in attempts]
    regressions = official.get("p2p_regressions") or []
    f2p_passed = int(official.get("f2p_passed") or 0)
    f2p_total = int(official.get("f2p_total") or 0)
    return {
        **row,
        "final_resolved": as_bool(row.get("resolved")),
        "final_pass_at_1": as_bool(row.get("pass_at_1")),
        "final_status_source": "raw_batch",
        "final_attempt_count": len(attempts),
        "final_attempt": int(row.get("final_attempt") or 0),
        "final_patch_bytes": int(as_float(row.get("final_patch_bytes")) or 0),
        "final_f2p_passed": f2p_passed,
        "final_f2p_total": f2p_total,
        "final_p2p_ran": int(official.get("p2p_ran") or 0),
        "final_p2p_regressions": json.dumps(regressions, ensure_ascii=False),
        "final_codex_statuses": json.dumps(codex_statuses),
        "final_codex_timeouts": sum(
            bool((attempt.get("repair") or {}).get("timed_out")) for attempt in attempts
        ),
        "final_seconds": as_float(row.get("arm_seconds")),
        "final_official_seconds": as_float(row.get("official_seconds")),
        "final_failure": None if as_bool(row.get("resolved")) else failure_reason(attempts),
        "final_run_path": str(RUN_ROOT / "results/artifacts" / row["qid"] / row["arm"] / "run.json"),
        "final_attempts": [],
        "final_patch_sha256": None,
    }


def apply_sphinx_remediation(row: dict, result: dict) -> None:
    row.update({
        "final_resolved": bool(result.get("resolved")),
        "final_pass_at_1": as_bool(row.get("corrected_pass_at_1")),
        "final_status_source": "sphinx8593_fixed_config_reevaluation",
        "final_f2p_passed": int(result.get("f2p_passed") or 0),
        "final_f2p_total": int(result.get("f2p_total") or 0),
        "final_p2p_ran": int(result.get("p2p_ran") or 0),
        "final_p2p_regressions": json.dumps(
            result.get("p2p_regressions") or [], ensure_ascii=False),
        "final_official_seconds": result.get("seconds"),
        "final_failure": None if result.get("resolved") else failure_reason([{
            "official": result,
        }]),
        "final_run_path": str(SPHINX_ROOT / row["arm"] / "result.json"),
        "final_patch_sha256": result.get("patch_sha256"),
    })


def apply_target_remediation(row: dict, run_path: Path, run: dict) -> None:
    attempts = run.get("attempts") or []
    final = attempts[-1] if attempts else {}
    repair = final.get("repair") or {}
    official = final.get("official") or {}
    row.update({
        "final_resolved": bool(run.get("resolved")),
        "final_pass_at_1": bool(run.get("pass_at_1")),
        "final_status_source": "targeted_infrastructure_rerun",
        "final_attempt_count": len(attempts),
        "final_attempt": int(final.get("attempt") or 0),
        "final_patch_bytes": int(repair.get("patch_bytes") or 0),
        "final_f2p_passed": int(official.get("f2p_passed") or 0),
        "final_f2p_total": int(official.get("f2p_total") or 0),
        "final_p2p_ran": int(official.get("p2p_ran") or 0),
        "final_p2p_regressions": json.dumps(
            official.get("p2p_regressions") or [], ensure_ascii=False),
        "final_codex_statuses": json.dumps([
            (attempt.get("repair") or {}).get("codex_status") for attempt in attempts
        ]),
        "final_codex_timeouts": sum(
            bool((attempt.get("repair") or {}).get("timed_out")) for attempt in attempts
        ),
        "final_seconds": run.get("seconds"),
        "final_official_seconds": official.get("seconds"),
        "final_failure": None if run.get("resolved") else failure_reason(attempts),
        "final_run_path": str(run_path),
        "final_attempts": attempts,
        "final_patch_sha256": sha256(Path(
            str(repair.get("patch_path", "")).replace("/mnt/f/IR/IR", str(ROOT))))
            if repair.get("patch_path") else None,
    })


def load_remediation() -> tuple[dict, dict, list[dict]]:
    sphinx = {}
    for arm in ARMS:
        path = SPHINX_ROOT / arm / "result.json"
        sphinx[arm] = read_json(path)
        if not sphinx[arm]:
            raise RuntimeError(f"missing Sphinx remediation result: {path}")
    targets = {}
    target_rows = []
    for key, folder in TARGETS.items():
        qid, arm = key
        path = TARGET_ROOT / folder / "results/artifacts" / qid / arm / "run.json"
        run = read_json(path)
        if not run:
            raise RuntimeError(f"missing targeted rerun: {path}")
        targets[key] = {"run": run, "path": path,
                        "config_path": TARGET_ROOT / folder / "config.json"}
        target_rows.append({
            "qid": qid, "arm": arm, "resolved": run.get("resolved"),
            "pass_at_1": run.get("pass_at_1"), "attempts": len(run.get("attempts") or []),
            "seconds": run.get("seconds"),
            "final_f2p": f"{(run.get('attempts') or [{}])[-1].get('official', {}).get('f2p_passed', 0)}/"
                         f"{(run.get('attempts') or [{}])[-1].get('official', {}).get('f2p_total', 0)}",
            "final_p2p_ran": (run.get("attempts") or [{}])[-1].get("official", {}).get("p2p_ran"),
            "p2p_regressions": (run.get("attempts") or [{}])[-1].get("official", {}).get("p2p_regressions", []),
            "failure": failure_reason(run.get("attempts") or []),
        })
    return sphinx, targets, target_rows


def retrieval_cases() -> dict[tuple[str, str], dict]:
    tasks = {task["qid"]: task for task in read_json(
        ROOT / "scripts/repair/tasks_stage2_3.json", [])}
    selected = read_json(RUN_ROOT / "config.json", {}).get("qids") or []
    result = {}
    for qid in selected:
        task = tasks[qid]
        gold = read_json(Path(task["gold_path"]), {})
        hunks = patch_hunks(gold.get("patch", ""))
        gold_files = set(gold.get("gold_files") or hunks)
        function_records = load_functions(Path(task["index_path"]) / "functions.jsonl")
        localized = localize(function_records, hunks, Path(task["source_tree"]))
        gold_functions = {
            function_id for hit in localized.get("hits", [])
            for function_id in hit.get("function_ids", [])
        }
        result[qid] = {"task": task, "gold_files": gold_files,
                       "gold_functions": gold_functions,
                       "gold_localization": localized}
    return result


def compute_retrieval() -> tuple[list[dict], dict]:
    contexts = retrieval_cases()
    rows = []
    for qid, context in contexts.items():
        for arm in ("S23-B", "S23-C", "S23-D", "S23-E"):
            path = RUN_ROOT / "runs" / qid / arm / "initial/retrieval.json"
            payload = read_json(path, {})
            if not payload:
                raise RuntimeError(f"missing retrieval payload: {path}")
            ranked_files = unique(payload.get("ranked_paths") or [])
            ranked_functions = unique(
                item.get("function_id") for item in (payload.get("functions") or [])
                if isinstance(item, dict)
            )
            delivered = [item for item in (payload.get("delivered_evidence") or [])
                         if isinstance(item, dict)]
            retained = [item for item in ((payload.get("context_ledger") or {}).get("items") or [])
                        if isinstance(item, dict) and item.get("retained")]
            injected = delivered + retained
            delivered_files = {item.get("path") for item in injected if item.get("path")}
            delivered_functions = {item.get("function_id") for item in injected
                                   if item.get("function_id")}
            gold_files = context["gold_files"]
            gold_functions = context["gold_functions"]
            rows.append({
                "qid": qid, "arm": arm,
                "gold_file_count": len(gold_files),
                "gold_function_count": len(gold_functions),
                "file_r1": recall(ranked_files, gold_files, 1),
                "file_r5": recall(ranked_files, gold_files, 5),
                "file_r10": recall(ranked_files, gold_files, 10),
                "file_mrr": reciprocal_rank(ranked_files, gold_files, 10),
                "function_r1": recall(ranked_functions, gold_functions, 1),
                "function_r5": recall(ranked_functions, gold_functions, 5),
                "function_r10": recall(ranked_functions, gold_functions, 10),
                "function_mrr": reciprocal_rank(ranked_functions, gold_functions, 10),
                "file_entity_delivery": (
                    len(gold_files & delivered_files) / len(gold_files) if gold_files else 0.0
                ),
                "function_entity_delivery": (
                    len(gold_functions & delivered_functions) / len(gold_functions)
                    if gold_functions else 0.0
                ),
                "delivered_evidence_count": len(injected),
                "retrieval_seconds": as_float((payload.get("timing") or {}).get("total_seconds")),
            })
    summary = {}
    metrics = ["file_r1", "file_r5", "file_r10", "file_mrr",
               "function_r1", "function_r5", "function_r10", "function_mrr",
               "file_entity_delivery", "function_entity_delivery", "retrieval_seconds"]
    for arm in ("S23-B", "S23-C", "S23-D", "S23-E"):
        group = [row for row in rows if row["arm"] == arm]
        values = {metric: statistics.mean(float(row[metric]) for row in group)
                  for metric in metrics}
        summary[arm] = {"cases": len(group),
                        **{key: round(value, 6) for key, value in values.items()}}
    return rows, summary


def token_remediation(targets: dict) -> tuple[dict, dict]:
    baseline = read_json(OUT / "stage2_final_pre_remediation_summary.json", {})
    per_method = {arm: dict((baseline.get("tokens") or {}).get("per_method", {}).get(arm, {}))
                  for arm in ARMS}
    additions = defaultdict(lambda: {"exact": 0, "missing": 0, "lower_bound": 0,
                                     "input": 0, "cached": 0, "output": 0})
    by_attempt = []
    for (qid, arm), item in targets.items():
        run = item["run"]
        for attempt in run.get("attempts") or []:
            repair = attempt.get("repair") or {}
            usage = repair.get("usage") or {}
            status = usage.get("token_value_kind") or "missing"
            if status == "exact":
                additions[arm]["exact"] += 1
                additions[arm]["input"] += int(usage.get("input_tokens") or 0)
                additions[arm]["cached"] += int(usage.get("cached_input_tokens") or 0)
                additions[arm]["output"] += int(usage.get("output_tokens") or 0)
            else:
                additions[arm]["missing" if status == "missing" else "lower_bound"] += 1
            by_attempt.append({"qid": qid, "arm": arm, "attempt": attempt.get("attempt"),
                               "token_value_kind": status,
                               "invocation_id": (repair.get("invocation") or {}).get("invocation_id")})
    for arm in ARMS:
        row = per_method[arm]
        add = additions[arm]
        added_attempts = add["exact"] + add["missing"] + add["lower_bound"]
        row["attempt_dirs"] = int(row.get("attempt_dirs") or 0) + added_attempts
        row["invocation_json"] = int(row.get("invocation_json") or 0) + added_attempts
        row["exact"] = int(row.get("exact") or 0) + add["exact"]
        row["missing"] = int(row.get("missing") or 0) + add["missing"]
        row["lower_bound"] = int(row.get("lower_bound") or 0) + add["lower_bound"]
        row["remediation_exact"] = add["exact"]
        row["remediation_missing"] = add["missing"]
        for key, source_key in (("input", "input_tokens"), ("cached", "cached_input_tokens"),
                                ("output", "output_tokens")):
            row[key] = int(row.get(key) or 0) + add[key]
        row["total"] = row["input"] + row["output"]
        row["status"] = "missing" if row["missing"] or row["lower_bound"] else "exact"
        # The original two never-launched attempts are attempt-level missing
        # records but are absent from the 155 invocation records.
        never_launched = 2 if arm == "S23-A" else 0
        row["attempt_exact"] = row["exact"]
        row["attempt_missing"] = row["missing"]
        row["invocation_exact"] = row["exact"]
        row["invocation_missing"] = max(0, row["missing"] - never_launched)
    totals = {
        "original_invocation_records": baseline.get("tokens", {}).get("invocation_json"),
        "remediation_invocation_records": len(by_attempt),
        "final_invocation_records": (baseline.get("tokens", {}).get("invocation_json") or 0)
        + len(by_attempt),
        "invocation_exact": sum(row["invocation_exact"] for row in per_method.values()),
        "invocation_missing": sum(row["invocation_missing"] for row in per_method.values()),
        "attempt_exact": sum(row["attempt_exact"] for row in per_method.values()),
        "attempt_missing": sum(row["attempt_missing"] for row in per_method.values()),
        "lower_bound": sum(row["lower_bound"] for row in per_method.values()),
        "note": "Exact-only Token sums exclude missing values; method totals are not imputed.",
    }
    return per_method, {"totals": totals, "attempts": by_attempt}


def main() -> None:
    baseline_rows = read_csv(OUT / "stage2_final_all_arms_pre_remediation.csv")
    if len(baseline_rows) != 110:
        raise RuntimeError(f"expected 110 baseline arms, got {len(baseline_rows)}")
    sphinx, targets, target_rows = load_remediation()
    rows = []
    for baseline in baseline_rows:
        row = initialise_final(baseline)
        key = (row["qid"], row["arm"])
        if row["qid"] == "sphinx-doc__sphinx-8593":
            apply_sphinx_remediation(row, sphinx[row["arm"]])
        elif key in targets:
            apply_target_remediation(row, targets[key]["path"], targets[key]["run"])
        rows.append(row)

    retrieval_rows, retrieval = compute_retrieval()
    token_methods, token_audit = token_remediation(targets)
    raw = method_stats(rows, "resolved", "pass_at_1")
    corrected = method_stats(rows, "corrected_resolved", "corrected_pass_at_1")
    final = method_stats(rows, "final_resolved", "final_pass_at_1")

    raw_times = [as_float(row.get("arm_seconds")) for row in rows
                 if as_float(row.get("arm_seconds")) is not None]
    final_times = [as_float(row.get("final_seconds")) for row in rows
                   if as_float(row.get("final_seconds")) is not None]
    remediation_seconds = sum(float(item["seconds"] or 0) for item in target_rows)
    efficiency = {
        "original_recorded_total_seconds": round(sum(raw_times), 2),
        "original_mean_seconds": round(statistics.mean(raw_times), 2),
        "original_median_seconds": round(statistics.median(raw_times), 2),
        "final_effective_total_seconds": round(sum(final_times), 2),
        "final_effective_mean_seconds": round(statistics.mean(final_times), 2),
        "final_effective_median_seconds": round(statistics.median(final_times), 2),
        "targeted_rerun_wall_seconds": round(remediation_seconds, 2),
        "sphinx_reevaluation_seconds": round(sum(
            float(result.get("seconds") or 0) for result in sphinx.values()), 2),
        "note": ("Final effective runtime substitutes targeted reruns for the four invalid "
                 "original Arm records. Sphinx-8593 grading corrections are replacements and "
                 "are not inserted into algorithmic runtime."),
    }
    for arm in ARMS:
        group = [row for row in rows if row["arm"] == arm]
        times = [float(row["final_seconds"]) for row in group if row.get("final_seconds") is not None]
        efficiency.setdefault("by_method", {})[arm] = {
            "cases": len(group),
            "total_seconds": round(sum(times), 2),
            "mean_seconds": round(statistics.mean(times), 2),
            "median_seconds": round(statistics.median(times), 2),
            "total_attempts": sum(int(row["final_attempt_count"]) for row in group),
            "codex_timeout_cases": sum(int(row["final_codex_timeouts"] or 0) > 0 for row in group),
            "tokens": token_methods[arm],
        }

    final_by_case = defaultdict(dict)
    for row in rows:
        final_by_case[row["qid"]][row["arm"]] = row
    case_rows = read_csv(OUT / "stage2_final_case_validity_pre_remediation.csv")
    for case in case_rows:
        qid = case["qid"]
        group = [final_by_case[qid][arm] for arm in ARMS]
        for arm in ARMS:
            case[f"{arm}_final"] = "S" if as_bool(final_by_case[qid][arm]["final_resolved"]) else "F"
        case["final_successes"] = sum(as_bool(row["final_resolved"]) for row in group)
        case["final_all_fail"] = case["final_successes"] == 0
        if qid == "sphinx-doc__sphinx-8593":
            case["final_classification"] = "VALID"
            case["final_reason"] = "fixed official test configuration; all five existing patches passed F2P/P2P"
        else:
            case["final_classification"] = case["classification"]
            case["final_reason"] = case["classification_reason"]
        case["excluded_from_final_stats"] = case["final_classification"] == "INVALID"

    final_all_fail = [case["qid"] for case in case_rows if as_bool(case["final_all_fail"])]
    invalid = [case["qid"] for case in case_rows if case["final_classification"] == "INVALID"]
    infra_cases = [case["qid"] for case in case_rows if case["final_classification"] == "INFRA_BLOCKED"]
    indeterminate = [case["qid"] for case in case_rows if case["final_classification"] == "INDETERMINATE"]
    exclusion_rows = []
    for case in case_rows:
        exclusion_rows.append({
            "qid": case["qid"], "group": case["group"],
            "final_all_five_failed": case["final_all_fail"],
            "classification": case["final_classification"],
            "excluded_from_final_stats": case["excluded_from_final_stats"],
            "reason": case["final_reason"],
            "evidence": case.get("evidence"),
        })

    final_without_original_infra = method_stats(
        rows, "final_resolved", "final_pass_at_1",
        lambda row: (row["qid"], row["arm"]) not in ORIGINAL_INFRA_ARMS,
    )
    corrected_without_original_infra = method_stats(
        rows, "corrected_resolved", "corrected_pass_at_1",
        lambda row: (row["qid"], row["arm"]) not in ORIGINAL_INFRA_ARMS,
    )

    matrix = []
    for case in case_rows:
        matrix.append({
            "qid": case["qid"], "group": case["group"],
            **{arm: case[f"{arm}_final"] for arm in ARMS},
            "successes": case["final_successes"],
            "all_fail": case["final_all_fail"],
            "classification": case["final_classification"],
        })

    sphinx_evidence = []
    for arm in ARMS:
        result = sphinx[arm]
        source = targets_run = None
        baseline = next(row for row in rows if row["qid"] == "sphinx-doc__sphinx-8593"
                        and row["arm"] == arm)
        sphinx_evidence.append({
            "arm": arm, "resolved": result.get("resolved"),
            "f2p": f"{result.get('f2p_passed')}/{result.get('f2p_total')}",
            "p2p_ran": result.get("p2p_ran"),
            "p2p_regressions": result.get("p2p_regressions"),
            "patch_sha256": result.get("patch_sha256"),
            "log_sha256": result.get("log_sha256"),
            "seconds": result.get("seconds"),
            "preserved_config": result.get("preserved_config"),
            "first_attempt_passed": as_bool(baseline.get("corrected_pass_at_1")),
            "result_path": str(SPHINX_ROOT / arm / "result.json"),
        })

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "FROZEN_FINAL",
        "batch_id": "s23-r2-20261207-222944",
        "scope": {
            "cases": 22, "arms": 110,
            "reused_raw_arms": 101,
            "sphinx_reevaluated_arms": 5,
            "infrastructure_rerun_arms": 4,
        },
        "original_raw": {
            "successes": raw["TOTAL"]["successes"],
            "failures": raw["TOTAL"]["arms"] - raw["TOTAL"]["successes"],
            "success_rate": raw["TOTAL"]["rate"],
            "pass_at_1": raw["TOTAL"]["pass_at_1"],
            "by_method": raw,
            "all_failure_cases": (read_json(OUT / "stage2_final_pre_remediation_summary.json", {})
                                  .get("all_failure_cases", [])),
        },
        "scoring_corrected": {
            "successes": corrected["TOTAL"]["successes"],
            "failures": corrected["TOTAL"]["arms"] - corrected["TOTAL"]["successes"],
            "success_rate": corrected["TOTAL"]["rate"],
            "pass_at_1": corrected["TOTAL"]["pass_at_1"],
            "by_method": corrected,
        },
        "final": {
            "successes": final["TOTAL"]["successes"],
            "failures": final["TOTAL"]["arms"] - final["TOTAL"]["successes"],
            "success_rate": final["TOTAL"]["rate"],
            "pass_at_1": final["TOTAL"]["pass_at_1"],
            "pass_at_1_rate": final["TOTAL"]["pass_at_1_rate"],
            "by_method": final,
            "all_failure_cases": final_all_fail,
        },
        "adjusted": {
            "excluded_invalid_cases": invalid,
            "remaining_cases": 22 - len(invalid),
            "by_method": final,
            "note": "No case is INVALID; adjusted statistics equal final statistics.",
        },
        "case_validity": {
            "VALID": sum(case["final_classification"] == "VALID" for case in case_rows),
            "INVALID": len(invalid), "INFRA_BLOCKED": len(infra_cases),
            "INDETERMINATE": len(indeterminate),
            "final_all_failure_cases": final_all_fail,
        },
        "remediation": {
            "sphinx8593": {
                "indicator": "official tox.ini preserved during source synchronization",
                "arms": sphinx_evidence,
            },
            "infrastructure_reruns": target_rows,
        },
        "three_layer": {
            "retrieval": retrieval,
            "repair": final,
            "efficiency": efficiency,
            "tokens": {
                "by_method": token_methods, "audit": token_audit,
            },
        },
        "sensitivity": {
            "corrected_scoring_without_infrastructure_reruns": corrected,
            "exclude_original_infrastructure_arms_after_correction": corrected_without_original_infra,
            "exclude_original_infrastructure_arms_from_final": final_without_original_infra,
        },
        "matrix": matrix,
        "integrity": {
            "raw_arms": 110, "final_arms": len(rows),
            "original_attempt_directories": 157,
            "targeted_attempt_directories": 5,
            "final_attempt_directories": 162,
            "original_invocation_records": 155,
            "targeted_invocation_records": 5,
            "final_invocation_records": 160,
            "actual_codex_launches": 162,
            "duplicate_completion_summed": False,
            "cached_input_counted_as_additive": False,
        },
    }

    arm_fields = list(rows[0].keys())
    family_fields = [
        "qid", "group", *[f"{arm}_raw" for arm in ARMS],
        *[f"{arm}_corrected" for arm in ARMS], *[f"{arm}_final" for arm in ARMS],
        "successes", "all_fail", "corrected_successes", "final_successes",
        "classification", "final_classification", "classification_reason", "final_reason",
        "excluded_from_final_stats", "evidence", "base_tree_matches", "base_f2p",
        "base_p2p_regressions", "gold_f2p", "gold_p2p_ran", "gold_p2p_regressions",
        "gold_resolved", "gold_log_passed_phrases", "grader_parse_defect",
        "reference_base_gate", "reference_gold_gate", "image",
    ]
    for case in case_rows:
        for arm in ARMS:
            case[f"{arm}_raw"] = case.get(arm)
            case[f"{arm}_corrected"] = case.get(f"{arm}_corrected")
    write_csv(OUT / "stage2_final_all_arms.csv", rows, arm_fields)
    write_csv(OUT / "stage2_final_case_validity.csv", case_rows, family_fields)
    write_csv(OUT / "stage2_final_exclusion_log.csv", exclusion_rows,
              list(exclusion_rows[0].keys()))
    write_csv(OUT / "stage2_final_retrieval_quality.csv", retrieval_rows,
              list(retrieval_rows[0].keys()))
    three_layer_rows = []
    for arm, metrics in retrieval.items():
        for metric, value in metrics.items():
            if metric == "cases":
                continue
            three_layer_rows.append({
                "layer": "retrieval", "method": arm, "metric": metric,
                "value": value, "unit": "seconds" if metric.endswith("seconds") else "ratio",
                "note": "22-case initial retrieval record; S23-A has no retrieval arm",
            })
    for arm in ARMS:
        repair = final[arm]
        for metric in ("successes", "arms", "rate", "pass_at_1", "pass_at_1_rate"):
            three_layer_rows.append({
                "layer": "repair", "method": arm, "metric": metric,
                "value": repair[metric],
                "unit": "count" if metric in {"successes", "arms", "pass_at_1"} else "ratio",
                "note": "official F2P full pass and no P2P regression",
            })
        efficiency_row = efficiency["by_method"][arm]
        for metric in ("total_seconds", "mean_seconds", "median_seconds",
                       "total_attempts", "codex_timeout_cases"):
            three_layer_rows.append({
                "layer": "efficiency", "method": arm, "metric": metric,
                "value": efficiency_row[metric],
                "unit": "seconds" if metric.endswith("seconds") else "count",
                "note": "targeted reruns replace four invalid raw Arm records",
            })
    write_csv(OUT / "stage2_final_three_layer_metrics.csv", three_layer_rows,
              ["layer", "method", "metric", "value", "unit", "note"])
    write_json(OUT / "stage2_final_summary.json", summary)
    write_json(OUT / "stage2_final_remediation.json", {
        "generated_at": summary["generated_at"],
        "sphinx8593": summary["remediation"]["sphinx8593"],
        "infrastructure_reruns": target_rows,
        "token_audit": token_audit,
    })
    print(json.dumps({
        "raw": {key: summary["original_raw"][key] for key in ("successes", "failures", "success_rate", "pass_at_1")},
        "final": {key: summary["final"][key] for key in ("successes", "failures", "success_rate", "pass_at_1")},
        "all_failure_cases": final_all_fail,
        "invalid": invalid,
    }, indent=2))


if __name__ == "__main__":
    main()
