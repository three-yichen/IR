"""Deterministic lexical retrieval for CPU smoke tests."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Iterable, Mapping, Sequence

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?")


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def bm25_scores(query: str, documents: Mapping[str, str], *, k1: float = 1.2, b: float = 0.75) -> dict[str, float]:
    query_terms = tokenize(query)
    tokenized = {doc_id: tokenize(text) for doc_id, text in documents.items()}
    lengths = {doc_id: len(tokens) for doc_id, tokens in tokenized.items()}
    average_length = sum(lengths.values()) / max(len(lengths), 1)
    document_frequency = Counter(
        term for tokens in tokenized.values() for term in set(tokens)
    )
    document_count = len(tokenized)
    scores: dict[str, float] = {}
    for doc_id, tokens in tokenized.items():
        term_frequency = Counter(tokens)
        score = 0.0
        for term in query_terms:
            if term not in term_frequency:
                continue
            frequency = document_frequency[term]
            idf = math.log(1.0 + (document_count - frequency + 0.5) / (frequency + 0.5))
            denominator = term_frequency[term] + k1 * (1 - b + b * lengths[doc_id] / max(average_length, 1e-12))
            score += idf * term_frequency[term] * (k1 + 1) / denominator
        scores[doc_id] = score
    return scores


def rank_documents(query: str, documents: Mapping[str, str]) -> list[tuple[str, float]]:
    scores = bm25_scores(query, documents)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))
