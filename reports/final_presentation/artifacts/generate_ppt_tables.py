"""Generate presentation tables from persisted evidence.

This script performs file parsing and arithmetic only. It never imports CodeIR,
invokes Codex, runs retrieval, or executes tests.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
ORDER = ROOT / ".scratch/orderflow_evidence_pack.json"
MATPLOTLIB = ROOT / (
    "results/repair/d_plus/dplus-20261217/runs/"
    "matplotlib__matplotlib-25775/S23-D+/initial/retrieval_d_plus.json"
)
MATPLOTLIB_RESULT = ROOT / (
    "results/repair/d_plus/dplus-20261217/runs/"
    "matplotlib__matplotlib-25775/S23-D+/attempts/attempt-2/official/result.json"
)


def write_csv(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rrf(rank: int | None, weight: float, k: int = 60) -> float:
    return weight / (k + rank) if rank else 0.0


def main() -> None:
    order_pack = json.loads(ORDER.read_text(encoding="utf-8"))
    order_rows = []
    for rank, row in enumerate(order_pack["evidence"]["functions"], 1):
        ranks = row["ranks"]
        components = {
            name: rrf(ranks.get(name), weight)
            for name, weight in {
                "bm25": 0.30, "dense": 0.25, "symbol": 0.20,
                "path": 0.10, "graph": 0.10, "test": 0.02,
            }.items()
        }
        order_rows.append({
            "rank": rank,
            "file": row["path"],
            "function": row["qualified_name"],
            "historical_final_score": row["final_score"],
            "bm25_raw": row["signals"]["bm25"],
            "dense_raw": row["signals"]["dense"],
            "bm25_rank": ranks["bm25"],
            "dense_rank": ranks["dense"],
            "symbol_rank": ranks["symbol"],
            "path_rank": ranks.get("path"),
            "graph_rank": ranks["graph"],
            "test_rank": ranks["test"],
            "bm25_rrf": components["bm25"],
            "dense_rrf": components["dense"],
            "symbol_rrf": components["symbol"],
            "path_rrf": components["path"],
            "graph_rrf": components["graph"],
            "test_rrf": components["test"],
        })
    write_csv(
        "orderflow_functions_top10.csv",
        list(order_rows[0]),
        order_rows,
    )

    order_file_records = json.loads(
        (ROOT / ".scratch/orderflow_retrieval.json").read_text(encoding="utf-8")
    )["files"]
    order_files = [
        {
            "rank": row["rank"],
            "file": row["path"],
            "historical_final_score": row["score"],
            "bm25_rank": row["bm25_rank"],
            "dense_rank": row["dense_rank"],
        }
        for row in order_file_records
    ]
    write_csv(
        "orderflow_files_top10.csv",
        list(order_files[0]),
        order_files,
    )

    matplotlib = json.loads(MATPLOTLIB.read_text(encoding="utf-8"))
    function_rows = []
    for rank, row in enumerate(matplotlib["functions"][:10], 1):
        ranks = row["ranks"]
        function_rows.append({
            "rank": rank,
            "file": row["path"],
            "function": row["qualified_name"],
            "historical_final_score": row["final_score"],
            "bm25_raw": row["signals"]["bm25"],
            "dense_raw": row["signals"]["dense"],
            "bm25_rank": ranks["bm25"],
            "dense_rank": ranks["dense"],
            "symbol_rank": ranks["symbol"],
            "path_rank_logged": ranks.get("path"),
            "graph_rank": ranks["graph"],
            "test_rank": ranks["test"],
        })
    write_csv(
        "matplotlib_functions_top10.csv",
        list(function_rows[0]),
        function_rows,
    )

    seen = set()
    unique_files = []
    for path in matplotlib["ranked_paths"]:
        if path not in seen:
            seen.add(path)
            unique_files.append({
                "rank": len(unique_files) + 1,
                "file": path,
            })
    write_csv(
        "matplotlib_unique_ranked_paths.csv",
        ["rank", "file"],
        unique_files,
    )

    order_arms = [
        ("A", "a404074da32c441f887cd205c12e5e73", 0.0, 557.26, 2.01, 569.71, 13, 1936, 0, 944, 549550, 513525, 19011, 568561),
        ("B", "63c933599563462fbc97c8d02e374efb", 0.316, 534.49, 5.78, 638.34, 13, 1857, 2372, 9511, 356201, 324208, 17102, 373303),
        ("C", "2761332bc9fb4a49977fe250b58a3e8b", 0.293, 450.12, 1.76, 460.32, 13, 1823, 2206, 8911, 669829, 586867, 17051, 686880),
        ("D", "90bd5a7081bc42d993131b6155fe4521", 0.249, 470.15, 1.51, 481.05, 13, 1843, 2204, 8904, 518918, 475407, 11673, 530591),
        ("E", "ad59e1fb39f345fa9adf1808493f1f80", 0.555, 418.58, 1.76, 429.80, 13, 2039, 2203, 8900, 451245, 414092, 16997, 468242),
        ("D+", "d76d061531bb402fbca2f16c574b849e", 0.187, 396.59, 1.51, 408.29, 13, 1697, 2204, 9170, 483121, 434735, 15898, 499019),
    ]
    arm_rows = []
    for (arm, job, retrieval, codex, test, total, tests, patch_bytes,
         evidence_tokens, prompt_chars, input_tokens, cached, output,
         total_tokens) in order_arms:
        usd = (
            (input_tokens - cached) / 1e6 * 2.5
            + cached / 1e6 * 0.25
            + output / 1e6 * 15
        )
        arm_rows.append({
            "arm": arm, "job_id": job, "retrieval_seconds": retrieval,
            "codex_seconds": codex, "test_seconds": test,
            "total_seconds": total, "tests_passed": tests,
            "patch_bytes": patch_bytes,
            "evidence_tokens": evidence_tokens,
            "prompt_chars": prompt_chars,
            "input_tokens": input_tokens,
            "cached_input_tokens": cached,
            "output_tokens": output,
            "total_tokens": total_tokens,
            "usd_calculated": f"{usd:.8f}",
            "cost_source": "persisted exact" if arm == "D+" else "calculated from exact tokens",
        })
    write_csv(
        "orderflow_arms.csv",
        list(arm_rows[0]),
        arm_rows,
    )

    official = json.loads(MATPLOTLIB_RESULT.read_text(encoding="utf-8"))
    matplotlib_files = json.loads(
        (ROOT / ".scratch/audit_matplotlib_files.json").read_text(encoding="utf-8")
    )
    fused_files = [
        {
            "rank": row["rank"],
            "file": row["path"],
            "score": row["score"],
        }
        for row in matplotlib_files["fused_file_ranking"]
    ]
    write_csv(
        "matplotlib_reconstructed_file_fusion.csv",
        ["rank", "file", "score"],
        fused_files,
    )
    priority_paths = matplotlib_files["priority_paths"]
    priority_rows = [
        {
            "priority_rank": rank,
            "file": path,
            "reconstructed_fused_rank": next(
                row["rank"] for row in fused_files if row["file"] == path
            ),
        }
        for rank, path in enumerate(priority_paths, 1)
    ]
    write_csv(
        "matplotlib_coarse_priority_paths.csv",
        ["priority_rank", "file", "reconstructed_fused_rank"],
        priority_rows,
    )

    summary = {
        "orderflow": {
            "job_id": "d76d061531bb402fbca2f16c574b849e",
            "attempts": 1,
            "evidence_tokens": order_pack["estimated_tokens"],
            "evidence_budget": order_pack["token_budget"],
            "deduplicated_file_blocks": order_pack["deduplicated_file_blocks"],
            "function_items": len(order_pack["evidence"]["functions"]),
            "file_items": len(order_pack["evidence"]["files"]),
        },
        "matplotlib": {
            "attempts": 2,
            "evidence_tokens": matplotlib["context_ledger"]["estimated_tokens"],
            "evidence_budget": matplotlib["context_ledger"]["token_budget"],
            "retained": sum(item["retained"] for item in matplotlib["context_ledger"]["items"]),
            "omitted": len(matplotlib["context_ledger"]["omitted"]),
            "official_f2p": f'{official["f2p_passed"]}/{official["f2p_total"]}',
            "official_p2p_ran": official["p2p_ran"],
            "official_p2p_regressions": len(official["p2p_regressions"]),
        },
        "evidence_hashes": {
            "orderflow_prompt_sha256": sha256(OUT / "orderflow_prompt.md"),
            "orderflow_patch_sha256": sha256(OUT / "orderflow_patch.diff"),
            "matplotlib_prompt1_sha256": sha256(OUT / "matplotlib_attempt1_prompt.md"),
            "matplotlib_prompt2_sha256": sha256(OUT / "matplotlib_attempt2_prompt.md"),
            "matplotlib_persisted_patch_sha256": sha256(OUT / "matplotlib_attempt2_persisted.patch.diff"),
            "matplotlib_workspace_source_sha256": sha256(OUT / "matplotlib_workspace_source.diff"),
            "matplotlib_workspace_text_sha256": sha256(OUT / "matplotlib_workspace_text.diff"),
            "matplotlib_official_log_sha256": sha256(OUT / "matplotlib_tests_official.log"),
        },
        "matplotlib_file_audit": {
            "coarse_file_ranking_used": matplotlib["metadata"]["coarse_file_ranking"],
            "backend_cairo_reconstructed_fused_rank": next(
                row["rank"] for row in fused_files
                if row["file"] == "lib/matplotlib/backends/backend_cairo.py"
            ),
            "backend_agg_reconstructed_fused_rank": next(
                row["rank"] for row in fused_files
                if row["file"] == "lib/matplotlib/backends/backend_agg.py"
            ),
            "text_reconstructed_fused_rank": next(
                row["rank"] for row in fused_files
                if row["file"] == "lib/matplotlib/text.py"
            ),
        },
    }
    method_metrics = []
    with (ROOT / "results/stage2_final/stage2_final_three_layer_metrics.csv").open(
        encoding="utf-8"
    ) as handle:
        for row in csv.DictReader(handle):
            if row["method"] not in {"S23-A", "S23-B", "S23-C", "S23-D", "S23-E"}:
                continue
            if row["metric"] in {
                "successes", "pass_at_1", "file_r10", "file_mrr",
                "function_r10", "function_mrr", "retrieval_seconds",
            }:
                method_metrics.append(row)
    write_csv(
        "stage2_method_comparison.csv",
        ["layer", "method", "metric", "value", "unit", "note"],
        method_metrics,
    )
    (OUT / "ppt_metrics.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
