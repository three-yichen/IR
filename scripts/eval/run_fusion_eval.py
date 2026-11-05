"""Evaluate fixed and new fusion methods on cached global rankings."""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from dataclasses import fields
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import evidence as ev_mod  # noqa: E402
from app.fusion import (  # noqa: E402
    FusionConfig,
    confidence_fusion,
    protected_fusion,
    rrf_fusion,
    selective_fusion,
)
from ir_tool.evaluation import evaluate_ranked  # noqa: E402

METHODS = ("bm25", "dense", "rrf", "route_v2", "protected", "confidence", "selective")
METRICS = ("recall_at_1", "recall_at_5", "recall_at_10", "hit_at_10", "mrr_at_10", "ndcg_at_10")


def load_cache(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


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


def metric_block(ranked: list[str], relevant: set[str]) -> dict:
    values = evaluate_ranked(ranked[:100], relevant, (1, 5, 10, 100))
    return {
        "recall_at_1": round(float(values["recall_at_1"]), 4),
        "recall_at_5": round(float(values["recall_at_5"]), 4),
        "recall_at_10": round(float(values["recall_at_10"]), 4),
        "hit_at_10": round(float(values["hit_at_10"]), 4),
        "mrr_at_10": round(float(values["mrr_at_10"]), 4),
        "ndcg_at_10": round(float(values["ndcg_at_10"]), 4),
        "recall_at_100": round(float(values["recall_at_100"]), 4),
    }


def route_v2(record: dict, config: FusionConfig) -> tuple[list[str], dict]:
    ev = evidence_object(record["evidence"])
    routing = ev_mod.route(ev)
    from app.search import _rrf

    ranking = _rrf([(record["bm25"], routing.w_bm25), (record["dense"], routing.w_dense)])
    return [doc_id for doc_id, _ in ranking], routing.to_dict()


def query_eval(record: dict, relevant: set[str], config: FusionConfig) -> dict:
    bm25, dense = record["bm25"], record["dense"]
    outputs = {
        "bm25": ([doc_id for doc_id, _ in bm25], {"needs_dense": False}),
        "dense": ([doc_id for doc_id, _ in dense], {"needs_dense": True}),
    }
    fixed = rrf_fusion(bm25, dense)
    outputs["rrf"] = ([doc_id for doc_id, _ in fixed.ranking], fixed.__dict__)
    route_ranking, route_meta = route_v2(record, config)
    outputs["route_v2"] = (route_ranking, {"needs_dense": True, "routing": route_meta})
    protected = protected_fusion(bm25, dense, top_k=10, protect=config.protect)
    outputs["protected"] = ([doc_id for doc_id, _ in protected.ranking], protected.__dict__)
    confidence = confidence_fusion(bm25, dense, record["evidence"], config)
    outputs["confidence"] = ([doc_id for doc_id, _ in confidence.ranking], confidence.__dict__)
    selective = selective_fusion(bm25, dense, record["evidence"], top_k=10, config=config)
    outputs["selective"] = ([doc_id for doc_id, _ in selective.ranking], selective.__dict__)

    timing = record["timing"]
    dense_cost = timing["dense_encode_s"] + timing["dense_score_s"]
    results = {}
    for method, (ranking, meta) in outputs.items():
        if method == "bm25":
            cost = timing["bm25_s"]
        elif method == "dense":
            cost = dense_cost
        elif method == "selective":
            cost = timing["bm25_s"] + (dense_cost if meta.get("needs_dense") else 0.0)
        else:
            cost = timing["bm25_s"] + dense_cost
        results[method] = {
            "metrics": metric_block(ranking[:10], relevant),
            "top10": ranking[:10],
            "cost_s": round(cost, 4),
            "decision": meta.get("decision", method),
            "needs_dense": bool(meta.get("needs_dense", method != "bm25")),
        }
    union = set(outputs["bm25"][0][:10]) | set(outputs["dense"][0][:10])
    union_recall = len(union & relevant) / len(relevant) if relevant else 0.0
    return {
        "query_id": record["query_id"],
        "repo": record.get("repo"),
        "route": outputs["route_v2"][1]["routing"]["rule"],
        "results": results,
        "candidate_union_diagnostic": {
            "candidate_count": len(union),
            "union_recall_without_ranking": round(union_recall, 4),
        },
        "timing": timing,
    }


def bootstrap(values: list[float], draws: int = 5000, seed: int = 20261105) -> dict:
    if not values:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = random.Random(seed)
    n = len(values)
    samples = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(draws))
    return {
        "mean": round(sum(values) / n, 4),
        "lo": round(samples[124], 4),
        "hi": round(samples[4874], 4),
    }


def summarize(rows: list[dict], output: Path, method_subset: tuple[str, ...] = METHODS) -> dict:
    summary = {
        "queries": len(rows),
        "conditions": {
            method: {
                key: round(sum(row["results"][method]["metrics"][key] for row in rows) / len(rows), 4)
                for key in (*METRICS, "recall_at_100")
            }
            | {"cost_s": round(sum(row["results"][method]["cost_s"] for row in rows) / len(rows), 4)}
            for method in method_subset
        },
        "candidate_union_diagnostic": {
            "mean_candidates": round(sum(row["candidate_union_diagnostic"]["candidate_count"] for row in rows) / len(rows), 2),
            "union_recall_without_ranking": round(sum(row["candidate_union_diagnostic"]["union_recall_without_ranking"] for row in rows) / len(rows), 4),
            "note": "Diagnostic only: the union of two Top-10 lists may contain up to 20 candidates. This is set coverage without ranking and is not a Top-10 result.",
        },
        "per_repo": {},
        "lost_rrf": {},
        "paired_vs_rrf": {},
    }
    by_repo: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_repo[row["repo"]].append(row)
    summary["per_repo"] = {
        repo: {
            "queries": len(subset),
            **{
                method: round(sum(row["results"][method]["metrics"]["recall_at_10"] for row in subset) / len(subset), 4)
                for method in method_subset
            },
        }
        for repo, subset in sorted(by_repo.items())
    }
    lost = [
        row for row in rows
        if row["results"]["rrf"]["metrics"]["recall_at_10"] == 0
        and (row["results"]["bm25"]["metrics"]["recall_at_10"] > 0 or row["results"]["dense"]["metrics"]["recall_at_10"] > 0)
    ]
    summary["lost_rrf"] = {
        "count": len(lost),
        "query_ids": [row["query_id"] for row in lost],
        "recovered": {
            method: sum(row["results"][method]["metrics"]["recall_at_10"] > 0 for row in lost)
            for method in method_subset
        },
    }
    for method in method_subset:
        if method in ("bm25", "dense", "rrf"):
            continue
        for key in ("recall_at_10", "mrr_at_10"):
            summary["paired_vs_rrf"][f"{method}|{key}"] = bootstrap([
                row["results"][method]["metrics"][key] - row["results"]["rrf"]["metrics"][key]
                for row in rows
            ])
    summary["decisions"] = dict(Counter(row["results"]["selective"]["decision"] for row in rows))
    output.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--qrels-dir", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--methods", nargs="+", default=list(METHODS))
    args = parser.parse_args()

    config = FusionConfig(**json.loads(args.config.read_text())) if args.config else FusionConfig()
    qrels = load_qrels(args.qrels_dir)
    records = load_cache(args.cache)
    rows = []
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for record in records:
            row = query_eval(record, qrels.get(record["query_id"], set()), config)
            rows.append(row)
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            print(
                row["query_id"],
                "rrf", row["results"]["rrf"]["metrics"]["recall_at_10"],
                "prot", row["results"]["protected"]["metrics"]["recall_at_10"],
                "conf", row["results"]["confidence"]["metrics"]["recall_at_10"],
                "sel", row["results"]["selective"]["metrics"]["recall_at_10"],
                row["results"]["selective"]["decision"],
                flush=True,
            )
    summary = summarize(rows, args.output, tuple(args.methods))
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
