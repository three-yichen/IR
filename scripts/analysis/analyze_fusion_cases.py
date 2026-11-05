"""Describe queries where Fixed RRF loses a hit that one retriever finds."""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import fields
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app import evidence as ev_mod  # noqa: E402
from app.fusion import FusionConfig, confidence_fusion, protected_fusion, rrf_fusion, selective_fusion  # noqa: E402
from app.search import _rrf  # noqa: E402


def load_qrels(dataset_dir: Path) -> dict[str, set[str]]:
    import pyarrow.parquet as pq

    qrels_dir = dataset_dir / "data" if (dataset_dir / "data").exists() else dataset_dir
    out: dict[str, set[str]] = defaultdict(set)
    for path in sorted(qrels_dir.glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            if float(row["score"]) > 0:
                out[str(row["query-id"])].add(str(row["corpus-id"]))
    return out


def first_rank(ranking: list[str], relevant: set[str]) -> tuple[int | None, str | None]:
    for rank, doc_id in enumerate(ranking, start=1):
        if doc_id in relevant:
            return rank, doc_id
    return None, None


def new_cases(cache: Path, evaluation: Path, qrels: dict[str, set[str]], config: FusionConfig) -> list[dict]:
    records = {row["query_id"]: row for row in map(json.loads, cache.read_text().splitlines())}
    evaluated = list(map(json.loads, evaluation.read_text().splitlines()))
    cases = []
    for row in evaluated:
        relevant = qrels.get(row["query_id"], set())
        if not relevant or row["results"]["rrf"]["metrics"]["recall_at_10"] > 0:
            continue
        b_hit, b_gold = first_rank(row["results"]["bm25"]["top10"], relevant)
        d_hit, d_gold = first_rank(row["results"]["dense"]["top10"], relevant)
        if b_hit is None and d_hit is None:
            continue
        record = records[row["query_id"]]
        bm25, dense = record["bm25"], record["dense"]
        evidence_fields = {field.name for field in fields(ev_mod.Evidence)}
        ev = ev_mod.Evidence(
            **{key: value for key, value in record["evidence"].items() if key in evidence_fields}
        )
        route = ev_mod.route(ev)
        rankings = {
            "bm25": [doc_id for doc_id, _ in bm25],
            "dense": [doc_id for doc_id, _ in dense],
            "rrf": [doc_id for doc_id, _ in rrf_fusion(bm25, dense).ranking],
            "route_v2": [doc_id for doc_id, _ in _rrf([(bm25, route.w_bm25), (dense, route.w_dense)])],
            "protected": [doc_id for doc_id, _ in protected_fusion(bm25, dense, top_k=200, protect=config.protect).ranking],
            "confidence": [doc_id for doc_id, _ in confidence_fusion(bm25, dense, record["evidence"], config).ranking],
            "selective": [doc_id for doc_id, _ in selective_fusion(bm25, dense, record["evidence"], top_k=200, config=config).ranking],
        }
        ranks = {method: first_rank(ranking, relevant)[0] for method, ranking in rankings.items()}
        cases.append(
            {
                "query_id": row["query_id"],
                "repo": row["repo"],
                "pool": "global-200 cache",
                "evidence": record["evidence"],
                "route": route.to_dict(),
                "relevant": sorted(relevant),
                "single_hit": {"bm25": b_hit is not None, "dense": d_hit is not None, "gold": b_gold or d_gold},
                "first_relevant_rank": ranks,
                "selective_decision": row["results"]["selective"]["decision"],
                "rrf_lost_within_200": ranks["rrf"] is not None,
            }
        )
    return cases


def old_locked_cases(path: Path, qrels: dict[str, set[str]]) -> list[dict]:
    cases = []
    for row in map(json.loads, path.read_text().splitlines()):
        relevant = qrels.get(row["query_id"], set())
        conditions = row["conditions"]
        if not relevant or conditions["fuse"]["metrics"]["recall_at_10"] > 0:
            continue
        b_hit, _ = first_rank(conditions["bm25"]["top10"], relevant)
        d_hit, _ = first_rank(conditions["dense"]["top10"], relevant)
        if b_hit is None and d_hit is None:
            continue
        cases.append(
            {
                "query_id": row["query_id"],
                "repo": row.get("repo"),
                "pool": "old locked global-41 (evaluated only after freeze)",
                "evidence": row["evidence"],
                "route": row["routing"],
                "single_hit": {
                    "bm25_rank": b_hit,
                    "dense_rank": d_hit,
                    "adaptive_recall10": conditions["adaptive"]["metrics"]["recall_at_10"],
                },
            }
        )
    return cases


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/fusion/failure_cases.json"))
    args = parser.parse_args()
    qrels = load_qrels(args.dataset_dir)
    config = FusionConfig(**json.loads(Path("results/fusion/frozen_config.json").read_text()))
    out = {
        "development": new_cases(
            Path("results/fusion/base_dev.jsonl"),
            Path("results/fusion/dev_frozen.jsonl"),
            qrels,
            config,
        ),
        "new_test": new_cases(
            Path("results/fusion/base_test.jsonl"),
            Path("results/fusion/test_eval.jsonl"),
            qrels,
            config,
        ),
        "old_locked_41": old_locked_cases(Path("results/adaptive/global_heldout_41.jsonl"), qrels),
    }
    args.output.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    print(json.dumps({key: len(value) for key, value in out.items()}, indent=2))
    for split, cases in out.items():
        print(f"\n[{split}]")
        for case in cases:
            print(case["query_id"], case["route"].get("rule"), case["first_relevant_rank"] if "first_relevant_rank" in case else case["single_hit"])


if __name__ == "__main__":
    main()
