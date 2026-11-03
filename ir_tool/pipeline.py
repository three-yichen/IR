"""Small, deterministic query-to-document retrieval pipeline."""

from __future__ import annotations

import argparse
import platform
import random
import resource
import sys
import time
from datetime import datetime, timezone
from typing import Any

from .io import read_jsonl, write_jsonl
from .metrics import mean_reciprocal_rank, ndcg_at_k, recall_at_k
from .retrieval import rank_documents
from .vector import rank_scores, reciprocal_rank_fusion, vector_scores


def _relevant_ids(row: dict[str, Any]) -> set[str]:
    if "relevant_doc_ids" in row:
        return set(row["relevant_doc_ids"])
    relevance = row.get("relevance", {})
    if isinstance(relevance, dict):
        return {doc_id for doc_id, value in relevance.items() if float(value) > 0}
    raise ValueError(f"QREL row {row.get('query_id', '<unknown>')} has no relevance labels")


def _resource_snapshot() -> dict[str, int]:
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return {"max_rss_kib": int(usage.ru_maxrss)}


def run_retrieval(
    queries: list[dict[str, Any]],
    corpus: list[dict[str, Any]],
    qrels: dict[str, dict[str, Any]],
    *,
    top_k: int,
    seed: int,
    method: str = "bm25",
) -> list[dict[str, Any]]:
    if method not in {"bm25", "vector", "hybrid"}:
        raise ValueError(f"Unsupported method {method!r}; use 'bm25', 'vector', or 'hybrid'")
    random.seed(seed)
    documents = {str(row["doc_id"]): str(row["text"]) for row in corpus}
    document_vectors = {str(row["doc_id"]): row["embedding"] for row in corpus if "embedding" in row}
    results: list[dict[str, Any]] = []
    all_rankings: list[list[str]] = []
    all_relevance: list[set[str]] = []
    started = time.perf_counter()
    for query in queries:
        query_id = str(query["query_id"])
        lexical = rank_documents(str(query["text"]), documents)
        if method == "bm25":
            ranked = lexical[:top_k]
        else:
            if "embedding" not in query or len(document_vectors) != len(documents):
                raise ValueError("vector and hybrid methods require embeddings for every query and document")
            dense = rank_scores(vector_scores(query["embedding"], document_vectors))
            ranked = dense[:top_k] if method == "vector" else reciprocal_rank_fusion(
                [doc_id for doc_id, _ in lexical], [doc_id for doc_id, _ in dense]
            )[:top_k]
        ranked_ids = [doc_id for doc_id, _ in ranked]
        relevant = _relevant_ids(qrels[query_id]) if query_id in qrels else set()
        all_rankings.append(ranked_ids)
        all_relevance.append(relevant)
        results.append(
            {
                "query_id": query_id,
                "method": method,
                "granularity": query.get("granularity", "unknown"),
                "repo": query.get("repo"),
                "base_commit": query.get("base_commit"),
                "ranked_items": [
                    {"doc_id": doc_id, "rank": rank, "score": score}
                    for rank, (doc_id, score) in enumerate(ranked, start=1)
                ],
                "relevant_doc_ids": sorted(relevant),
                "metrics": {
                    "recall_at_1": recall_at_k(ranked_ids, relevant, 1),
                    "recall_at_5": recall_at_k(ranked_ids, relevant, 5),
                    "recall_at_10": recall_at_k(ranked_ids, relevant, 10),
                    "mrr": mean_reciprocal_rank([ranked_ids], relevant),
                    "ndcg_at_5": ndcg_at_k(ranked_ids, relevant, 5),
                    "ndcg_at_10": ndcg_at_k(ranked_ids, relevant, 10),
                },
            }
        )
    elapsed = time.perf_counter() - started
    aggregate = {
        "query_id": "__aggregate__",
        "method": method,
        "metrics": {
            "query_count": len(results),
            "mean_recall_at_1": sum(recall_at_k(r, q, 1) for r, q in zip(all_rankings, all_relevance)) / max(len(results), 1),
            "mean_recall_at_5": sum(recall_at_k(r, q, 5) for r, q in zip(all_rankings, all_relevance)) / max(len(results), 1),
            "mean_recall_at_10": sum(recall_at_k(r, q, 10) for r, q in zip(all_rankings, all_relevance)) / max(len(results), 1),
            "mrr": mean_reciprocal_rank(all_rankings, all_relevance),
            "mean_ndcg_at_5": sum(ndcg_at_k(r, q, 5) for r, q in zip(all_rankings, all_relevance)) / max(len(results), 1),
            "mean_ndcg_at_10": sum(ndcg_at_k(r, q, 10) for r, q in zip(all_rankings, all_relevance)) / max(len(results), 1),
        },
        "run": {
            "started_at_utc": datetime.now(timezone.utc).isoformat(),
            "elapsed_seconds": elapsed,
            "seed": seed,
            "python": sys.version,
            "platform": platform.platform(),
            "resource": _resource_snapshot(),
        },
    }
    return results + [aggregate]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic BM25 retrieval on JSONL files.")
    parser.add_argument("--queries", required=True)
    parser.add_argument("--corpus", required=True)
    parser.add_argument("--qrels", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--method", choices=("bm25", "vector", "hybrid"), default="bm25")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    queries = read_jsonl(args.queries)
    corpus = read_jsonl(args.corpus)
    qrels = {str(row["query_id"]): row for row in read_jsonl(args.qrels)}
    write_jsonl(
        args.output,
        run_retrieval(queries, corpus, qrels, top_k=args.top_k, seed=args.seed, method=args.method),
    )


if __name__ == "__main__":
    main()
