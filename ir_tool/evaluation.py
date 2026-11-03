"""Retrieval metrics for file-level evaluation.

Conventions follow the standard IR definitions used by MTEB-style retrieval
evaluation, specialised to binary (qrels score == 1) relevance:

- recall_at_k  = |relevant & top-k| / |relevant|
- hit_at_k     = 1 if any relevant document is in the top-k, else 0
- mrr_at_k     = 1 / rank of the first relevant document within the top-k
- ndcg_at_k    = DCG@k / IDCG@k with gain 1 for relevant documents

Inputs are rank-ordered, unique document ids. Graded gains are supported through
the gains argument; ndcg_at_k falls back to gain 1 for every relevant id.
"""

from __future__ import annotations

import math
from typing import Mapping, Sequence


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int) -> float:
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    return len(set(ranked_ids[:k]) & relevant) / len(relevant)


def hit_at_k(ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int) -> float:
    return 1.0 if set(ranked_ids[:k]) & set(relevant_ids) else 0.0


def first_relevant_rank(
    ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int | None = None
) -> int | None:
    relevant = set(relevant_ids)
    limit = len(ranked_ids) if k is None else min(k, len(ranked_ids))
    for rank, doc_id in enumerate(ranked_ids[:limit], start=1):
        if doc_id in relevant:
            return rank
    return None


def mrr_at_k(ranked_ids: Sequence[str], relevant_ids: Sequence[str], k: int) -> float:
    rank = first_relevant_rank(ranked_ids, relevant_ids, k)
    return 1.0 / rank if rank is not None else 0.0


def _dcg(gains: Sequence[float]) -> float:
    return sum(gain / math.log2(position + 1) for position, gain in enumerate(gains, start=1))


def ndcg_at_k(
    ranked_ids: Sequence[str],
    relevant_ids: Sequence[str],
    k: int,
    gains: Mapping[str, float] | None = None,
) -> float:
    gain_map = {doc_id: 1.0 for doc_id in set(relevant_ids)}
    if gains is not None:
        for doc_id, gain in gains.items():
            if doc_id in gain_map:
                gain_map[doc_id] = float(gain)
    ideal = sorted(gain_map.values(), reverse=True)[:k]
    idcg = _dcg(ideal)
    if idcg == 0.0:
        return 0.0
    observed = [gain_map.get(doc_id, 0.0) for doc_id in ranked_ids[:k]]
    return _dcg(observed) / idcg


def evaluate_ranked(
    ranked_ids: Sequence[str],
    relevant_ids: Sequence[str],
    ks: Sequence[int] = (1, 5, 10),
    gains: Mapping[str, float] | None = None,
) -> dict[str, float]:
    metrics: dict[str, float] = {}
    for k in ks:
        metrics[f"recall_at_{k}"] = recall_at_k(ranked_ids, relevant_ids, k)
        metrics[f"hit_at_{k}"] = hit_at_k(ranked_ids, relevant_ids, k)
        metrics[f"mrr_at_{k}"] = mrr_at_k(ranked_ids, relevant_ids, k)
        metrics[f"ndcg_at_{k}"] = ndcg_at_k(ranked_ids, relevant_ids, k, gains)
    return metrics
