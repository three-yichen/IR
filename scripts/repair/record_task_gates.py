"""Record task gates from source trees, retrieval payloads and graph results."""

from __future__ import annotations

import argparse
import csv
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="scripts/repair/tasks_stage2_1.json")
    ap.add_argument("--gates", default="results/eval/stage2_1_task_gates.json")
    ap.add_argument("--candidates", default="results/repair/stage2_1_candidates.json")
    ap.add_argument("--retrieval-root", default="results/eval/stage2_1_index")
    ap.add_argument("--graph-results", default="results/eval/stage2_1_first_graphs.json")
    ap.add_argument("--csv", default="results/eval/stage2_1_task_gates.csv")
    args = ap.parse_args()
    gates = json.loads((ROOT / args.gates).read_text())
    tasks = {item["qid"]: item for item in json.loads((ROOT / args.tasks).read_text())}
    graphs = json.loads((ROOT / args.graph_results).read_text()) if (ROOT / args.graph_results).exists() else {}
    for row in gates:
        task = tasks.get(row["qid"])
        if not task:
            continue
        tree = subprocess.run(["git", "-C", task["source_tree"], "rev-parse", "HEAD^{tree}"],
                              capture_output=True, text=True).stdout.strip()
        row["materialized_tree"] = tree
        row["git_tree"] = "PASS" if tree == task["base_tree"] else "FAIL"
        row["snapshot"] = row["git_tree"]
        retrieval = ROOT / args.retrieval_root / row["qid"] / "retrieval.json"
        if retrieval.exists():
            payload = json.loads(retrieval.read_text())
            scope = payload.get("scope") or {}
            view = (payload.get("coverage") or {}).get("view") or {}
            coverage = payload.get("coverage") or {}
            index_ok = (scope.get("scope") == "version" and scope.get("full_commit") == task["base_commit"]
                        and view.get("source") == "git" and view.get("verified") is True
                        and float(coverage.get("dense_path_coverage") or 0) >= 0.95)
            row["index"] = "PASS" if index_ok else "FAIL"
            row["index_result"] = {"scope": scope, "view_source": view.get("source"),
                                   "view_verified": view.get("verified"),
                                   "snapshot_files": payload.get("snapshot_files"),
                                   "dense_path_coverage": coverage.get("dense_path_coverage"),
                                   "graph_available": coverage.get("graph_available"),
                                   "graph_path_coverage": coverage.get("graph_path_coverage"),
                                   "seconds": payload.get("seconds")}
        graph = graphs.get(task["base_commit"]) or {}
        row["graph"] = "PASS" if str(graph.get("status")) == "ok" else "FAIL"
        row["graph_result"] = {key: graph.get(key) for key in ("status", "nodes", "edges", "seconds")}
        row["formal_ready"] = all(row.get(key) == "PASS" for key in (
            "git_tree", "snapshot", "index", "graph", "docker_base", "docker_gold"))
    (ROOT / args.gates).write_text(json.dumps(gates, indent=2, ensure_ascii=False) + "\n")
    with (ROOT / args.csv).open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["order", "qid", "repo", "base_commit", "base_tree",
                                                "materialized_tree", "git_tree", "snapshot", "index",
                                                "graph", "docker_base", "docker_gold", "formal_ready"])
        writer.writeheader()
        writer.writerows([{key: row.get(key) for key in writer.fieldnames} for row in gates])
    candidates = json.loads((ROOT / args.candidates).read_text())
    by_qid = {row["qid"]: row for row in gates}
    for candidate in candidates["candidates"]:
        row = by_qid.get(candidate["qid"])
        if not row:
            continue
        candidate["validation"].update({
            "snapshot_exported": row["snapshot"] == "PASS",
            "graph_ready": row["graph"] == "PASS",
            "test_image_validated": row["docker_base"] == "PASS" and row["docker_gold"] == "PASS",
            "version_retrieval_validated": row["index"] == "PASS",
            "f2p_p2p_baseline_validated": row["docker_base"] == "PASS" and row["docker_gold"] == "PASS",
            "formal_ready": row["formal_ready"],
        })
    (ROOT / args.candidates).write_text(json.dumps(candidates, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
