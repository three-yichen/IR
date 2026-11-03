"""Merge baseline, cleaning and control artifacts into one per-query evidence file.

Every number here is copied from an executed run; nothing is recomputed from gold
inside retrieval. The output separates what the runs confirm from what stays a
hypothesis, so the failure write-up cannot drift from the raw results.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq

CAUSES = {
    "version_crowding": "不同 Commit 的同路径代码挤占排名",
    "query_noise": "Query 过长、停用词或噪声过多",
    "semantic_gap": "自然语言与代码语义不匹配",
    "cross_file": "需要跨文件结构信息",
}


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def first_relevant_rank(record: dict, relevant: set[str]) -> int | None:
    for item in record["ranked_items"]:
        if item["doc_id"] in relevant:
            return item["rank"]
    return None


def best_path_rank(record: dict) -> int | None:
    ranks = [rank for rank in record["path_diagnostics"]["gold_path_ranks"].values() if rank]
    return min(ranks) if ranks else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--diagnostics", type=Path, required=True)
    parser.add_argument("--variants", type=Path, required=True)
    parser.add_argument("--controls", type=Path, required=True)
    parser.add_argument("--qrels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    qrels: dict[str, set[str]] = defaultdict(set)
    for row in pq.read_table(args.qrels).to_pylist():
        if float(row["score"]) > 0:
            qrels[str(row["query-id"])].add(str(row["corpus-id"]))

    baseline = {record["query_id"]: record for record in load_jsonl(args.baseline)}
    baseline.pop("__aggregate__", None)
    diagnostics = {row["query_id"]: row for row in json.loads(args.diagnostics.read_text(encoding="utf-8"))}
    variants: dict[str, dict[str, dict]] = defaultdict(dict)
    for record in load_jsonl(args.variants):
        variants[record["query_id"]][record["variant"]] = record
    controls: dict[str, dict[str, dict]] = defaultdict(dict)
    for record in load_jsonl(args.controls):
        controls[record["query_id"]][record["condition"]] = record

    evidence = []
    for query_id, base in baseline.items():
        relevant = qrels[query_id]
        gold_paths = sorted({doc.split(":", 2)[2] for doc in relevant})
        global_rank = first_relevant_rank(base, relevant)
        per_condition = {}
        for condition in ("repo", "version", "version_superset"):
            record = controls[query_id][condition]
            per_condition[condition] = {
                "rank": first_relevant_rank(record, relevant),
                "gold_path_rank": best_path_rank(record),
                "gold_path_ranks": record["path_diagnostics"]["gold_path_ranks"],
                "pool_size": record["pool_size"],
                "gold_in_pool": record["gold_in_pool_count"],
                "gold_count": record["gold_count"],
                "recall_at_10": record["metrics"]["recall_at_10"],
                "mrr_at_10": record["metrics"]["mrr_at_10"],
            }
        cleaning = {
            variant: {
                "recall_at_10": variants[query_id][variant]["metrics"]["recall_at_10"],
                "mrr_at_10": variants[query_id][variant]["metrics"]["mrr_at_10"],
                "term_count": variants[query_id][variant]["query_term_count"],
            }
            for variant in ("raw", "clean", "clean_stop", "clean_stop_df")
        }
        findings = []
        version = per_condition["version"]
        superset = per_condition["version_superset"]
        coverage = max(diagnostics[query_id]["gold_term_coverage"].values())
        lookalikes = [
            item for item in base["ranked_items"]
            if item["doc_id"].split(":", 2)[2] in gold_paths and item["doc_id"] not in relevant
        ]
        if lookalikes:
            findings.append(
                {
                    "cause": "version_crowding",
                    "status": "confirmed",
                    "subtype": "same_path_other_commit",
                    "evidence": (
                        f"{len(lookalikes)} of the top-10 slots hold the gold path at a different commit "
                        f"(best such rank {lookalikes[0]['rank']})"
                    ),
                }
            )
        if global_rank is None and version["rank"] is not None:
            findings.append(
                {
                    "cause": "version_crowding",
                    "status": "confirmed",
                    "subtype": "recovers_after_collapse",
                    "evidence": f"not in the global top-10, rank {version['rank']} once other-commit copies are collapsed",
                }
            )
        if version["gold_in_pool"] < version["gold_count"]:
            findings.append(
                {
                    "cause": "version_crowding",
                    "status": "confirmed",
                    "subtype": "mapping_gap",
                    "evidence": (
                        "the commit-ordering proxy kept only "
                        f"{version['gold_in_pool']}/{version['gold_count']} gold files in the base-commit pool; "
                        "the version_superset pool has "
                        f"{superset['gold_in_pool']}/{superset['gold_count']}"
                    ),
                }
            )
        retrieval_pool = version if version["gold_in_pool"] == version["gold_count"] else superset
        if retrieval_pool["gold_in_pool"] == retrieval_pool["gold_count"] and retrieval_pool["rank"] is None:
            findings.append(
                {
                    "cause": "semantic_gap",
                    "status": "confirmed",
                    "evidence": (
                        f"gold content sits in the {('version' if retrieval_pool is version else 'version_superset')} pool "
                        f"yet is not in its top-10; best gold path rank {retrieval_pool['gold_path_rank']}; "
                        f"issue terms cover {coverage:.2f} of the gold file"
                    ),
                }
            )
        if all(cleaning[v]["recall_at_10"] == base["metrics"]["recall_at_10"] for v in ("clean", "clean_stop")):
            findings.append(
                {
                    "cause": "query_noise",
                    "status": "refuted",
                    "evidence": (
                        f"cleaned queries ({cleaning['clean']['term_count']}/{cleaning['clean_stop']['term_count']} "
                        f"terms vs {cleaning['raw']['term_count']}) leave recall@10 unchanged"
                    ),
                }
            )
        if len(relevant) > 1:
            findings.append(
                {
                    "cause": "cross_file",
                    "status": "hypothesis",
                    "evidence": (
                        f"{len(relevant)} gold files in one module; version-aware retrieval recovers "
                        f"{sum(1 for r in version['gold_path_ranks'].values() if r and r <= 10)}/{len(relevant)} "
                        "of them, so a single-file lexical ranking leaves the rest unexplained"
                    ),
                }
            )
        residual = {
            "retrieved_in_global_top_10": global_rank is not None,
            "retrieved_in_version_top_10": version["rank"] is not None,
            "retrieved_in_superset_top_10": superset["rank"] is not None,
            "unexplained_after_version_control": version["rank"] is None,
        }
        evidence.append(
            {
                "query_id": query_id,
                "gold_count": len(relevant),
                "gold_paths": gold_paths,
                "global_baseline": {
                    "rank": global_rank,
                    "gold_path_rank": diagnostics[query_id]["gold_best_path_rank"],
                    "gold_term_coverage_max": coverage,
                    "matched_doc_share": diagnostics[query_id]["matched_doc_share"],
                },
                "controls": per_condition,
                "cleaning": cleaning,
                "findings": findings,
                "residual": residual,
            }
        )

    output = {
        "cause_taxonomy": CAUSES,
        "status_legend": {
            "confirmed": "the executed runs contain direct evidence for this cause",
            "refuted": "the executed runs show this cause does not change the outcome",
            "hypothesis": "consistent with the results but not isolated by an experiment",
        },
        "queries": evidence,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in evidence:
        print(
            f"{row['query_id']}: global={row['global_baseline']['rank']} "
            f"version={row['controls']['version']['rank']} "
            f"causes={[f['cause'] + ':' + f['status'] for f in row['findings']]}"
        )


if __name__ == "__main__":
    main()
