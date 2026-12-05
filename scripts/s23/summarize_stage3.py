"""Build resumable Stage 3 gate, cache, and timing artifacts."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


ROOT = Path("/mnt/f/IR/IR")
WORK = Path("/home/three/ir-work/s23")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def counts(report: dict, key: str) -> tuple[int, int]:
    value = report.get("tests_status", {}).get(key, {})
    return len(value.get("success", [])), len(value.get("failure", []))


def classify(row: dict) -> tuple[str, str]:
    required = ["source_exact", "function_index", "graph_sha256", "dense_ok",
                "official_ok", "gold_localization_ok", "retrieval_ok"]
    missing = [name for name in required if not row.get(name)]
    if not missing:
        return "PASS", ""
    # A known infrastructure failure takes precedence over an absent official
    # result, but never hides an otherwise valid completed official control.
    if row["infrastructure"] and not row["official_ok"]:
        return "BLOCKED", row["infrastructure"]
    if row["base_status"] != "PASS" or row["gold_status"] != "PASS":
        return "FAIL", "official Gold positive control did not resolve"
    return "NEEDS_REVIEW", "incomplete gates: " + ", ".join(missing)


def official_infrastructure_failure(official: dict) -> str:
    """Return a precise infrastructure label without masking case failures."""
    if not official:
        return "official Harness gate not yet completed"
    if official.get("infrastructure"):
        return official["infrastructure"]
    for label in ("base", "gold"):
        run = official.get(label) or {}
        report = run.get("report") or {}
        if run.get("timed_out"):
            return f"official {label} timed out"
        if report.get("patch_successfully_applied") is False:
            return f"official {label} patch application failed"
        if report.get("parser_error"):
            return f"official {label} parser failure: {report['parser_error']}"
    return ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", type=Path, default=ROOT / "results/eval")
    args = parser.parse_args()
    sample = read_json(ROOT / "results/s23/sample.json")
    tasks = {row["qid"]: row for row in read_json(WORK / "tasks.json")}
    rows = []
    cache_rows = []
    timing_rows = []
    for group, key in (("development", "development_candidates"),
                       ("final", "final_candidates")):
        for order, case in enumerate(sample.get(key, []), 1):
            qid = case["case_id"]
            gate = WORK / "gates" / qid
            provenance = read_json(gate / "provenance.json")
            index = read_json(gate / "index.json")
            official = read_json(gate / "official-harness.json")
            localization = read_json(gate / "gold-localization.json")
            retrieval = read_json(WORK / "retrieval" / qid / "retrieval.json")
            base = official.get("base", {}).get("report", {})
            gold = official.get("gold", {}).get("report", {})
            source = provenance.get("source", {})
            dense = index.get("dense", {})
            base_f2p_pass, base_f2p_fail = counts(base, "FAIL_TO_PASS")
            base_p2p_pass, base_p2p_fail = counts(base, "PASS_TO_PASS")
            gold_f2p_pass, gold_f2p_fail = counts(gold, "FAIL_TO_PASS")
            gold_p2p_pass, gold_p2p_fail = counts(gold, "PASS_TO_PASS")
            base_status = official.get("base_gate", "-")
            gold_status = official.get("gold_gate", "-")
            infrastructure = official_infrastructure_failure(official)
            if qid == "django__django-11885" and official and not official.get("gold"):
                infrastructure = (
                    "official image /testbed contains zero-byte files; Gold patch cannot apply"
                )
            row = {
                "case_id": qid, "group": group, "order": order,
                "repo": case.get("repo"), "difficulty": case.get("difficulty"),
                "source_exact": source.get("exact"),
                "gitlink_count": source.get("gitlink_count", 0),
                "tracked_paths": source.get("tracked_paths"),
                "expected_tree": source.get("expected_tree"),
                "materialized_tree": source.get("materialized_tree"),
                "function_index": bool((index.get("index") or {}).get("index_sha256")),
                "functions": (index.get("index") or {}).get("functions"),
                "graph_sha256": (index.get("index") or {}).get("graph_sha256"),
                "dense_coverage": dense.get("dense_path_coverage"),
                "dense_ok": float(dense.get("dense_path_coverage") or 0) >= 0.95,
                "official_ok": base_status == gold_status == "PASS",
                "gold_localization_status": localization.get("status", "-"),
                "gold_localization_ok": localization.get("status") == "PASS",
                "gold_hunks": localization.get("hunk_count"),
                "gold_localized_hunks": localization.get("localized_hunks"),
                "gold_module_level_hunks": localization.get("module_level_hunks"),
                "gold_functions": localization.get("gold_function_count"),
                "retrieval_ok": bool(
                    retrieval and retrieval.get("files") and retrieval.get("functions")
                    and (retrieval.get("context_ledger") or {}).get("delivered_keys")
                    and (retrieval.get("smoke") or {}).get("status") == "PASS"
                ),
                "base_status": base_status, "gold_status": gold_status,
                "base_f2p_pass": base_f2p_pass, "base_f2p_fail": base_f2p_fail,
                "base_p2p_pass": base_p2p_pass, "base_p2p_fail": base_p2p_fail,
                "gold_f2p_pass": gold_f2p_pass, "gold_f2p_fail": gold_f2p_fail,
                "gold_p2p_pass": gold_p2p_pass, "gold_p2p_fail": gold_p2p_fail,
                "image_id": official.get("image_id"),
                "harness": official.get("harness"),
                "infrastructure": infrastructure,
            }
            row["status"], row["reason"] = classify(row)
            rows.append(row)
            timing_rows.append({
                "case_id": qid, "group": group, "order": order,
                "source_seconds": source.get("seconds"),
                "index_seconds": (index.get("index") or {}).get("build_seconds"),
                "base_seconds": official.get("base", {}).get("seconds"),
                "gold_seconds": official.get("gold", {}).get("seconds"),
                "base_runtime_seconds": official.get("base", {}).get("runtime"),
                "gold_resolved": gold.get("resolved"),
                "status": row["status"],
            })
            task = tasks.get(qid, {})
            cache_rows.append({
                "case_id": qid, "group": group,
                "source_reused": task.get("reused"),
                "image_reused": bool(official),
                "image_id": official.get("image_id"),
                "function_index_reused": (gate / "index.json").exists(),
                "dense_cached": (WORK / "dense" / qid / "manifest.json").exists(),
                "source_tree_sha256": source.get("expected_tree"),
                "index_sha256": (index.get("index") or {}).get("index_sha256"),
                "dense_coverage": dense.get("dense_path_coverage"),
            })
    out = args.output_root
    write_csv(out / "stage3_case_gates.csv", rows, list(rows[0]))
    write_csv(out / "stage3_cache_reuse.csv", cache_rows, list(cache_rows[0]))
    write_csv(out / "stage3_build_timing.csv", timing_rows, list(timing_rows[0]))
    summary = {
        "development_pass": sum(r["group"] == "development" and r["status"] == "PASS" for r in rows),
        "development_total": sum(r["group"] == "development" for r in rows),
        "final_pass": sum(r["group"] == "final" and r["status"] == "PASS" for r in rows),
        "final_total": sum(r["group"] == "final" for r in rows),
        "blocked": sum(r["status"] == "BLOCKED" for r in rows),
        "failed": sum(r["status"] == "FAIL" for r in rows),
    }
    (out / "stage3_gate_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
