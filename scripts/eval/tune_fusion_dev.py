"""Tune fusion parameters on the repository-grouped development set only."""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, fields
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import evidence as ev_mod  # noqa: E402
from app.fusion import (  # noqa: E402
    FusionConfig,
    confidence_fusion,
    confidence_stats,
    protected_fusion,
    rrf_fusion,
    selective_fusion,
)
from ir_tool.evaluation import evaluate_ranked  # noqa: E402


def load_qrels(dataset_dir: Path) -> dict[str, set[str]]:
    import pyarrow.parquet as pq

    qrels_dir = dataset_dir / "data" if (dataset_dir / "data").exists() else dataset_dir
    out: dict[str, set[str]] = defaultdict(set)
    for path in sorted(qrels_dir.glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            if float(row["score"]) > 0:
                out[str(row["query-id"])].add(str(row["corpus-id"]))
    return out


def evidence_object(raw: dict) -> ev_mod.Evidence:
    names = {field.name for field in fields(ev_mod.Evidence)}
    return ev_mod.Evidence(**{key: value for key, value in raw.items() if key in names})


def metric_block(ranking: list[str], relevant: set[str]) -> dict:
    values = evaluate_ranked(ranking[:100], relevant, (1, 5, 10, 100))
    return {
        "recall_at_1": values["recall_at_1"],
        "recall_at_5": values["recall_at_5"],
        "recall_at_10": values["recall_at_10"],
        "hit_at_10": values["hit_at_10"],
        "mrr_at_10": values["mrr_at_10"],
        "ndcg_at_10": values["ndcg_at_10"],
        "recall_at_100": values["recall_at_100"],
    }


def averages(rows: list[dict]) -> dict:
    keys = ("recall_at_1", "recall_at_5", "recall_at_10", "hit_at_10", "mrr_at_10", "ndcg_at_10")
    return {key: round(sum(row[key] for row in rows) / len(rows), 4) for key in keys}


def objective(metrics: dict, cost: float) -> tuple:
    return (
        metrics["recall_at_10"],
        metrics["hit_at_10"],
        metrics["mrr_at_10"],
        metrics["ndcg_at_10"],
        metrics["recall_at_5"],
        metrics["recall_at_1"],
        -cost,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--qrels-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    qrels = load_qrels(args.qrels_dir)
    records = [json.loads(line) for line in args.cache.read_text().splitlines() if line.strip()]
    prepared = []
    for record in records:
        bm25, dense = record["bm25"], record["dense"]
        relevant = qrels.get(record["query_id"], set())
        ev = evidence_object(record["evidence"])
        routing = ev_mod.route(ev)
        from app.search import _rrf

        route_ranking = _rrf([(bm25, routing.w_bm25), (dense, routing.w_dense)])
        rrf_ranking = rrf_fusion(bm25, dense).ranking
        prepared.append(
            {
                "record": record,
                "relevant": relevant,
                "bm25_ids": [doc_id for doc_id, _ in bm25],
                "dense_ids": [doc_id for doc_id, _ in dense],
                "route_ids": [doc_id for doc_id, _ in route_ranking],
                "rrf_ids": [doc_id for doc_id, _ in rrf_ranking],
                "bstats": confidence_stats(bm25),
                "dstats": confidence_stats(dense),
                "evidence": ev,
                "dense_cost": record["timing"]["dense_encode_s"] + record["timing"]["dense_score_s"],
                "bm25_cost": record["timing"]["bm25_s"],
            }
        )

    baseline_rows = []
    for item in prepared:
        baseline_rows.append(
            {
                "bm25": metric_block(item["bm25_ids"], item["relevant"]),
                "dense": metric_block(item["dense_ids"], item["relevant"]),
                "rrf": metric_block(item["rrf_ids"], item["relevant"]),
                "route_v2": metric_block(item["route_ids"], item["relevant"]),
            }
        )
    baselines = {method: averages([row[method] for row in baseline_rows]) for method in ("bm25", "dense", "rrf", "route_v2")}

    protected_trials = []
    protected_rankings: dict[int, list[list[str]]] = {}
    for protect in range(1, 11):
        rankings = [
            [doc_id for doc_id, _ in protected_fusion(item["record"]["bm25"], item["record"]["dense"], protect=protect).ranking[:10]]
            for item in prepared
        ]
        protected_rankings[protect] = rankings
        rows = [metric_block(ranking, item["relevant"]) for ranking, item in zip(rankings, prepared)]
        metrics = averages(rows)
        cost = sum(item["bm25_cost"] + item["dense_cost"] for item in prepared) / len(prepared)
        protected_trials.append({"protect": protect, "metrics": metrics, "cost_s": round(cost, 4)})
    protected_trials.sort(key=lambda trial: objective(trial["metrics"], trial["cost_s"]), reverse=True)
    best_protect = protected_trials[0]["protect"]

    confidence_trials = []
    for strength, lexical_gain in itertools.product((0.10, 0.20, 0.30, 0.45, 0.60), (0.0, 0.10, 0.20)):
        config = FusionConfig(
            protect=best_protect,
            confidence_strength=strength,
            confidence_lexical_gain=lexical_gain,
        )
        rows = []
        for item in prepared:
            result = confidence_fusion(item["record"]["bm25"], item["record"]["dense"], item["record"]["evidence"], config)
            rows.append(metric_block([doc_id for doc_id, _ in result.ranking[:10]], item["relevant"]))
        metrics = averages(rows)
        cost = sum(item["bm25_cost"] + item["dense_cost"] for item in prepared) / len(prepared)
        confidence_trials.append(
            {"strength": strength, "lexical_gain": lexical_gain, "metrics": metrics, "cost_s": round(cost, 4)}
        )
    confidence_trials.sort(key=lambda trial: objective(trial["metrics"], trial["cost_s"]), reverse=True)
    best_confidence = confidence_trials[0]

    selective_trials = []
    decisions_by_config = {}
    for bconf, dconf, dmargin in itertools.product(
        (0.35, 0.45, 0.55, 0.65, 0.75),
        (0.40, 0.50, 0.60, 0.70),
        (0.05, 0.10, 0.20),
    ):
        config = FusionConfig(
            protect=best_protect,
            selective_bm25_confidence=bconf,
            selective_dense_confidence=dconf,
            selective_dense_margin=dmargin,
        )
        rows = []
        decisions = Counter()
        costs = []
        for item, protected_ranking in zip(prepared, protected_rankings[best_protect]):
            result = selective_fusion(
                item["record"]["bm25"], item["record"]["dense"], item["record"]["evidence"], config=config
            )
            decisions[result.decision] += 1
            cost = item["bm25_cost"] + (item["dense_cost"] if result.needs_dense else 0.0)
            costs.append(cost)
            rows.append(metric_block([doc_id for doc_id, _ in result.ranking[:10]], item["relevant"]))
        metrics = averages(rows)
        trial = {
            "bm25_confidence": bconf,
            "dense_confidence": dconf,
            "dense_margin": dmargin,
            "metrics": metrics,
            "cost_s": round(sum(costs) / len(costs), 4),
            "decisions": dict(decisions),
        }
        selective_trials.append(trial)
        decisions_by_config[(bconf, dconf, dmargin)] = dict(decisions)
    selective_trials.sort(key=lambda trial: objective(trial["metrics"], trial["cost_s"]), reverse=True)
    best_selective = selective_trials[0]

    chosen = FusionConfig(
        protect=best_protect,
        confidence_strength=best_confidence["strength"],
        confidence_lexical_gain=best_confidence["lexical_gain"],
        selective_bm25_confidence=best_selective["bm25_confidence"],
        selective_dense_confidence=best_selective["dense_confidence"],
        selective_dense_margin=best_selective["dense_margin"],
    )
    report = {
        "development_queries": len(prepared),
        "baselines": baselines,
        "protected": {"trials": protected_trials, "best": best_protect},
        "confidence": {"trials_top10": confidence_trials[:10], "best": best_confidence},
        "selective": {"trials_top10": selective_trials[:10], "best": best_selective},
        "chosen_config": chosen.to_dict(),
        "selection_rule": "lexicographic: Recall@10, Hit@10, MRR@10, nDCG@10, Recall@5, Recall@1, lower cost",
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
