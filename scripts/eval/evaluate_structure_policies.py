"""Evaluate ranked-only, flat, and graph-expanded two-tier candidate budgets."""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from app.graph import expand_files  # noqa: E402
from app.index import SnapshotIndex, load_manifest  # noqa: E402
from app.search import run  # noqa: E402
from app.text import tokenize  # noqa: E402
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


def metric(ids: list[str], relevant: set[str], k: int) -> dict:
    k = max(1, int(k))
    values = evaluate_ranked(ids[:k], relevant, (10, k))
    return {
        "recall": round(float(values[f"recall_at_{k}"]), 4),
        "hit": round(float(values[f"hit_at_{k}"]), 4),
        "mrr_at_10": round(float(values["mrr_at_10"]), 4),
        "ndcg_at_10": round(float(values["ndcg_at_10"]), 4),
    }


def relevance_score(index: SnapshotIndex, path: str, query_terms: set[str]) -> int:
    title_terms = set(tokenize(path))
    body_terms = set(tokenize(index.read(path)))
    return len(query_terms & (title_terms | body_terms))


def choose_expanded(
    index: SnapshotIndex,
    seed_paths: list[str],
    query: str,
    policy: str,
    budget: int,
    top_disagree: bool,
    code_symbols: int,
) -> tuple[list[dict], str]:
    if policy == "none" or budget <= 0:
        return [], "disabled"
    if policy.startswith("ranked_conditioned") and not (code_symbols <= 1 or top_disagree):
        return [], "skipped: confident ranked head and exact anchors present"
    raw = expand_files(index.graph, seed_paths, hops=1, max_results=max(budget * 4, 20))
    if policy.startswith("supported"):
        raw = [item for item in raw if item["support"] >= 2]
    elif policy.startswith("relevant") or policy.startswith("ranked_conditioned"):
        terms = set(tokenize(query))
        raw = [item for item in raw if item["support"] >= 2 and relevance_score(index, item["path"], terms) >= 1]
    return raw[:budget], "expanded"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--subset", type=Path, default=Path("results/fusion/structure_subset.json"))
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--base-method", choices=("fuse", "confidence"), default="confidence")
    parser.add_argument(
        "--conditions",
        nargs="+",
        default=[
            "none@0", "all@5", "all@10", "supported@5", "supported@10",
            "relevant@5", "relevant@10", "ranked_conditioned@5", "ranked_conditioned@10", "flat_top20",
        ],
    )
    args = parser.parse_args()

    subset = json.loads(args.subset.read_text())["splits"][args.split]
    wanted = {row["query_id"] for row in subset}
    manifest = load_manifest()
    snapshot_by_query = {
        qid: key for key, info in manifest.items() for qid in info.get("query_ids", []) if qid in wanted
    }
    import pyarrow.parquet as pq

    total_queries = {
        str(row["id"]): str(row["text"])
        for row in pq.read_table(args.dataset_dir / "queries/queries-00000-of-00001.parquet").to_pylist()
    }
    qrels = load_qrels(args.dataset_dir)
    policies = [
        ("none", 0),
        ("all", 5),
        ("all", 10),
        ("supported", 5),
        ("supported", 10),
        ("relevant", 5),
        ("relevant", 10),
        ("ranked_conditioned", 5),
        ("ranked_conditioned", 10),
    ]
    wanted_conditions = set(args.conditions)
    policies = [(policy, budget) for policy, budget in policies if f"{policy}@{budget}" in wanted_conditions]
    rows = []
    for number, item in enumerate(subset, start=1):
        qid = item["query_id"]
        key = snapshot_by_query[qid]
        index = SnapshotIndex.get(key)
        query = total_queries[qid]
        relevant = qrels.get(qid, set())
        started = time.perf_counter()
        base = run(index, query, method=args.base_method, top_k=20, expand=False)
        base_seconds = time.perf_counter() - started
        ranked20 = [item["path"] for item in base["ranked"]]
        ranked10 = ranked20[:10]
        commit_tag = f"{index.repo}:{index.commit}"
        rank_ids = [f"{commit_tag}:{path}" for path in ranked10]
        # Exact disagreement uses the component ranks when both retrievers scored the head.
        first = base["ranked"][0]["evidence"] if base["ranked"] else {}
        top_disagree = first.get("bm25_rank") != first.get("dense_rank")
        code_symbols = int(base["strategy"]["evidence"].get("code_identifiers", 0))
        policy_rows = []
        for policy, budget in policies:
            expand_started = time.perf_counter()
            expanded, decision = choose_expanded(
                index,
                ranked10,
                query,
                policy,
                budget,
                top_disagree,
                code_symbols,
            )
            expand_seconds = time.perf_counter() - expand_started
            expanded_paths = [item["path"] for item in expanded]
            candidates = list(dict.fromkeys(ranked10 + expanded_paths))
            candidate_ids = [f"{commit_tag}:{path}" for path in candidates]
            expanded_ids = [f"{commit_tag}:{path}" for path in expanded_paths]
            gold_expanded = [doc_id for doc_id in expanded_ids if doc_id in relevant]
            policy_rows.append(
                {
                    "policy": policy,
                    "budget": budget,
                    "decision": decision,
                    "ranked_count": len(ranked10),
                    "expanded_count": len(expanded_paths),
                    "candidate_count": len(candidates),
                    "ranked_metrics": metric(rank_ids, relevant, 10),
                    "coverage": metric(candidate_ids, relevant, len(candidates)),
                    "expanded_precision": round(len(gold_expanded) / len(expanded_paths), 4) if expanded_paths else 0.0,
                    "gold_added": [doc_id for doc_id in gold_expanded if doc_id not in set(rank_ids)],
                    "base_seconds": round(base_seconds, 4),
                    "expand_seconds": round(expand_seconds, 6),
                }
            )
        if "flat_top20" in wanted_conditions:
            flat_ids = [f"{commit_tag}:{path}" for path in ranked20]
            policy_rows.append(
                {
                    "policy": "flat_top20",
                    "budget": 20,
                    "decision": "single tier",
                    "ranked_count": len(ranked20),
                    "expanded_count": 0,
                    "candidate_count": len(ranked20),
                    "ranked_metrics": metric(rank_ids, relevant, 10),
                    "coverage": metric(flat_ids, relevant, len(flat_ids)),
                    "expanded_precision": 0.0,
                    "gold_added": [],
                    "base_seconds": round(base_seconds, 4),
                    "expand_seconds": 0.0,
                }
            )
        rows.append(
            {
                "query_id": qid,
                "repo": item["repo"],
                "commit": item["commit"],
                "snapshot_files": len(index.files),
                "relevant": sorted(relevant),
                "base_method": args.base_method,
                "policies": policy_rows,
            }
        )
        print(f"[{number}/{len(subset)}] {qid} {len(index.files)} files", flush=True)

    grouped: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for row in rows:
        for policy in row["policies"]:
            grouped[(policy["policy"], policy["budget"])].append(policy)
    summary = {
        "split": args.split,
        "queries": len(rows),
        "base_method": args.base_method,
        "conditions": {},
    }
    for (policy, budget), values in sorted(grouped.items()):
        expanded = sum(value["expanded_count"] for value in values)
        added = sum(len(value["gold_added"]) for value in values)
        summary["conditions"][f"{policy}@{budget}"] = {
            "mean_candidates": round(sum(value["candidate_count"] for value in values) / len(values), 2),
            "mean_expanded": round(expanded / len(values), 2),
            "coverage": round(sum(value["coverage"]["recall"] for value in values) / len(values), 4),
            "hit": round(sum(value["coverage"]["hit"] for value in values) / len(values), 4),
            "expanded_precision": round(sum(value["expanded_precision"] * value["expanded_count"] for value in values) / max(expanded, 1), 4),
            "gold_added": added,
            "mean_expand_seconds": round(sum(value["expand_seconds"] for value in values) / len(values), 6),
            "mean_total_seconds": round(sum(value["base_seconds"] + value["expand_seconds"] for value in values) / len(values), 4),
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps({"summary": summary, "queries": rows}, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
