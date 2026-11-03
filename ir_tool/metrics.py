"""Ranking metrics with explicit multi-relevance semantics."""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence


def _relevance_at(rank: int, ranked_ids: Sequence[str], relevance: Mapping[str, float] | set[str]) -> float:
    item_id = ranked_ids[rank]
    if isinstance(relevance, set):
        return 1.0 if item_id in relevance else 0.0
    return float(relevance.get(item_id, 0.0))


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> float:
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    return len(set(ranked_ids[:k]) & relevant) / len(relevant)


def mean_reciprocal_rank(
    rankings: Iterable[Sequence[str]],
    relevant_ids: Iterable[str] | Sequence[Iterable[str]],
) -> float:
    ranking_list = list(rankings)
    if isinstance(relevant_ids, Sequence) and relevant_ids and not isinstance(relevant_ids, (str, bytes)):
        first_item = next(iter(relevant_ids), None)
        if isinstance(first_item, (set, frozenset, list, tuple)):
            relevance_sets = [set(items) for items in relevant_ids]
        else:
            relevance_sets = [set(relevant_ids) for _ in ranking_list]
    else:
        relevance_sets = [set(relevant_ids) for _ in ranking_list]
    reciprocal_ranks = []
    for ranking, relevant in zip(ranking_list, relevance_sets):
        reciprocal_ranks.append(next((1.0 / (index + 1) for index, item in enumerate(ranking) if item in relevant), 0.0))
    return sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevance: Mapping[str, float] | set[str], k: int) -> float:
    gains = [_relevance_at(index, ranked_ids, relevance) for index in range(min(k, len(ranked_ids)))]
    dcg = sum((2**gain - 1) / math.log2(index + 2) for index, gain in enumerate(gains))
    if isinstance(relevance, set):
        ideal = [1.0] * min(len(relevance), k)
    else:
        ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2**gain - 1) / math.log2(index + 2) for index, gain in enumerate(ideal))
    return dcg / idcg if idcg else 0.0
