"""Vector ranking and rank-fusion primitives for precomputed embeddings."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Vector dimensions must match")
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def vector_scores(query_vector: Sequence[float], document_vectors: Mapping[str, Sequence[float]]) -> dict[str, float]:
    return {
        doc_id: cosine_similarity(query_vector, document_vector)
        for doc_id, document_vector in document_vectors.items()
    }


def rank_scores(scores: Mapping[str, float]) -> list[tuple[str, float]]:
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def reciprocal_rank_fusion(*rankings: Sequence[str], k: int = 60) -> list[tuple[str, float]]:
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (k + rank)
    return rank_scores(fused)
