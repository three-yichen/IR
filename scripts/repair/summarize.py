"""Create auditable Stage-2 tables from completed isolated runs."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.feedback.common import GOLD, read_json, write_json  # noqa: E402


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def token_pair(repair: dict) -> tuple[int | None, int | None, str]:
    usage = repair.get("usage") or {}
    inp, out = usage.get("input_tokens"), usage.get("output_tokens")
    if inp is None or out is None:
        return None, None, "missing"
    kind = usage.get("token_value_kind")
    if kind == "lower_bound" or usage.get("usage_status") == "incomplete_lower_bound":
        return int(inp), int(out), "lower_bound"
    return int(inp), int(out), "exact"


def retrieval_metrics(retrieval: dict, gold: dict) -> dict:
    ranked = list(retrieval.get("ranked_paths", []))[:10]
    gold_files = set(gold.get("gold_files", []))
    hits = [path for path in ranked if path in gold_files]
    reciprocal_rank = 0.0
    for rank, path in enumerate(ranked, start=1):
        if path in gold_files:
            reciprocal_rank = 1.0 / rank
            break
    return {
        "recall_at_10": len(hits) / len(gold_files) if gold_files else 0.0,
        "mrr_at_10": reciprocal_rank,
        "gold_hits_at_10": len(hits),
        "gold_files": len(gold_files),
        "candidate_files": len(ranked),
    }


def summarize(run_dir: Path, out_dir: Path, work_dir: Path | None = None) -> tuple[list[dict], list[dict]]:
    per_bug: list[dict] = []
    retrieval_rows: list[dict] = []
    # run_dir holds <results>/runs/<qid>.json; the per-arm retrieval records live in
    # the work tree directory (e.g. .scratch/stage2_r2/<qid>/<arm>/...).
    work = Path(work_dir) if work_dir else run_dir
    tasks_file = ROOT / "scripts/repair/tasks_all.json"
    base_trees = {task["qid"]: task.get("base_tree")
                  for task in (read_json(tasks_file) if tasks_file.exists() else [])}
    # run_experiment writes one <qid>.json per task into <results-dir>/runs/.
    # Accept either <dir>/runs/*.json or a directory that already is the runs dir.
    runs_root = run_dir / "runs"
    if not any(runs_root.glob("*.json")) and any(run_dir.glob("*.json")):
        runs_root = run_dir
    if not any(runs_root.glob("*.json")):
        print(f"warning: no run records under {runs_root}", file=sys.stderr)
    for path in sorted(runs_root.glob("*.json")):
        if path.name.endswith(".error.json"):
            continue
        arms = read_json(path)
        for arm in arms:
            qid = arm["qid"]
            gold = read_json(GOLD / f"{qid}.json")
            attempts = arm.get("attempts", [])
            first = attempts[0]["result"] if attempts else {}
            final = attempts[-1]["result"] if attempts else {}
            usage_pairs = [token_pair(item.get("repair") or {}) for item in attempts]
            if not usage_pairs or any(x[2] == "missing" for x in usage_pairs):
                token_status = "missing"
                input_sum = output_sum = None
            else:
                input_sum = sum(int(x[0]) for x in usage_pairs)
                output_sum = sum(int(x[1]) for x in usage_pairs)
                token_status = "lower_bound" if any(x[2] == "lower_bound" for x in usage_pairs) else "exact"
            repair_seconds = sum(float((item.get("repair") or {}).get("seconds") or 0) for item in attempts)
            eval_seconds = sum(float((item.get("result") or {}).get("seconds") or 0) for item in attempts)
            attributions = [item.get("attribution", {}).get("attribution", {}) for item in attempts
                            if item.get("attribution")]
            verify = arm.get("retrieval_verification") or {}
            added = []
            for entry in arm.get("decision_log") or []:
                added.extend(entry.get("added_paths") or [])
            per_bug.append({
                "qid": qid, "repo": arm["repo"], "base_commit": arm["base_commit"], "arm": arm["arm"],
                "source_git_head": arm.get("source_identity", {}).get("git_head"),
                "source_git_tree": arm.get("source_identity", {}).get("git_tree"),
                "source_tree_matches_commit": bool(
                    (arm.get("base_tree") or base_trees.get(qid))
                    and arm.get("source_identity", {}).get("git_tree")
                    == (arm.get("base_tree") or base_trees.get(qid))),
                "attempts": len(attempts), "pass_at_1": bool(first.get("resolved")),
                "final_resolved": bool(final.get("resolved")),
                "f2p_passed": final.get("f2p_passed"), "f2p_total": final.get("f2p_total"),
                "p2p_ran": final.get("p2p_ran"), "p2p_regressions": len(final.get("p2p_regressions", [])),
                "codex_calls": arm.get("codex_calls"), "retrieval_calls": arm.get("retrieval_calls"),
                "repair_seconds": round(repair_seconds, 2), "eval_seconds": round(eval_seconds, 2),
                "wall_seconds": arm.get("seconds"), "input_tokens": input_sum, "output_tokens": output_sum,
                "token_status": token_status,
                "codex_timeouts": arm.get("timeout_count"),
                "patched_before_codex_timeout": sum(
                    bool((item.get("repair") or {}).get("patch_before_timeout")) for item in attempts),
                "eval_timeouts": arm.get("eval_timeout_count"),
                "budget_exhausted": arm.get("budget_exhausted"),
                "retrieval_scope": verify.get("scope"),
                "retrieval_view_source": verify.get("view_source"),
                "retrieval_view_verified": verify.get("view_verified"),
                "retrieval_seconds": verify.get("retrieval_seconds"),
                "supplemental_added_paths": len(added),
                "first_attribution": attributions[0].get("category") if attributions else None,
                "first_confidence": attributions[0].get("confidence") if attributions else None,
            })
            initial = None
            for candidate in (work / qid / arm["arm"] / "retrieval_initial.json",
                              work / qid / "shared" / "retrieval_initial.json"):
                if candidate.exists():
                    initial = candidate
                    break
            if initial is not None:
                retrieval = read_json(initial)
                retrieval_rows.append({"qid": qid, "arm": arm["arm"], "round": "initial",
                                       **retrieval_metrics(retrieval, gold),
                                       "seconds": retrieval.get("seconds"),
                                       "scope": (retrieval.get("scope") or {}).get("scope"),
                                       "view_source": ((retrieval.get("coverage") or {}).get("view") or {}).get("source"),
                                       "view_verified": ((retrieval.get("coverage") or {}).get("view") or {}).get("verified")})
            for item in attempts:
                supplemental = work / qid / arm["arm"] / f"attempt-{item['attempt']}" / "retrieval_supplemental.json"
                if supplemental.exists():
                    retrieval = read_json(supplemental)
                    metric = retrieval_metrics(retrieval, gold)
                    metric.update({"qid": qid, "arm": arm["arm"], "round": "supplemental",
                                   "seconds": retrieval.get("seconds"),
                                   "scope": (retrieval.get("scope") or {}).get("scope"),
                                   "view_source": ((retrieval.get("coverage") or {}).get("view") or {}).get("source"),
                                   "view_verified": ((retrieval.get("coverage") or {}).get("view") or {}).get("verified")})
                    retrieval_rows.append(metric)

    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in per_bug:
        grouped[row["arm"]].append(row)
    summary = []
    for arm, rows in sorted(grouped.items()):
        token_rows = [row for row in rows if row["token_status"] != "missing"]
        summary.append({
            "arm": arm, "tasks": len(rows), "first_success": sum(bool(r["pass_at_1"]) for r in rows),
            "final_success": sum(bool(r["final_resolved"]) for r in rows),
            "valid_patches": sum(int(r.get("p2p_regressions") or 0) == 0 and bool(r["final_resolved"]) for r in rows),
            "mean_wall_seconds": round(statistics.mean(float(r["wall_seconds"] or 0) for r in rows), 2),
            "codex_calls": sum(int(r["codex_calls"] or 0) for r in rows),
            "codex_timeouts": sum(int(r.get("codex_timeouts") or 0) for r in rows),
            "patched_before_codex_timeout": sum(
                int(r.get("patched_before_codex_timeout") or 0) for r in rows),
            "retrieval_calls": sum(int(r["retrieval_calls"] or 0) for r in rows),
            "mean_repair_seconds": round(statistics.mean(float(r["repair_seconds"] or 0) for r in rows), 2),
            "mean_retrieval_seconds": round(statistics.mean(
                float(r.get("retrieval_seconds") or 0) for r in rows), 2) if any(
                r.get("retrieval_seconds") for r in rows) else None,
            "input_tokens": sum(int(r["input_tokens"]) for r in token_rows) if len(token_rows) == len(rows) else None,
            "output_tokens": sum(int(r["output_tokens"]) for r in token_rows) if len(token_rows) == len(rows) else None,
            "token_status": (("lower_bound" if any(r["token_status"] == "lower_bound"
                                                     for r in token_rows) else "exact")
                             if len(token_rows) == len(rows) else "missing"),
        })
    per_fields = list(per_bug[0].keys()) if per_bug else []
    sum_fields = list(summary[0].keys()) if summary else []
    retr_fields = list(retrieval_rows[0].keys()) if retrieval_rows else []
    write_csv(out_dir / "stage2_per_bug.csv", per_bug, per_fields)
    write_csv(out_dir / "stage2_summary.csv", summary, sum_fields)
    write_csv(out_dir / "stage2_retrieval.csv", retrieval_rows, retr_fields)
    write_json(out_dir / "stage2_summary.json", {"summary": summary, "per_bug": per_bug,
                                                  "retrieval": retrieval_rows})
    return per_bug, summary


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(ROOT / ".scratch/stage2_runs"))
    ap.add_argument("--work-dir", default=None,
                    help="work tree directory holding <qid>/<arm>/retrieval*.json")
    ap.add_argument("--out", default=str(ROOT / "results/repair"))
    args = ap.parse_args()
    per_bug, summary = summarize(Path(args.runs), Path(args.out),
                                 Path(args.work_dir) if args.work_dir else None)
    print(json.dumps({"summary": summary, "per_bug": per_bug}, indent=2))


if __name__ == "__main__":
    main()

