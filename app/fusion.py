"""Training-free fusion algorithms over two ranked lists.

All functions consume already-computed BM25 and dense rankings. They never read
gold labels. Scores are used only for internal confidence statistics; final order
is computed from rank positions so the two retrievers' scales never have to be
calibrated against each other.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

RRF_K = 60


@dataclass
class FusionConfig:
    # Defaults are the development-selected values frozen on 2026-11-05.
    protect: int = 1
    confidence_strength: float = 0.10
    confidence_lexical_gain: float = 0.0
    confidence_min_weight: float = 0.20
    confidence_max_weight: float = 0.80
    selective_bm25_confidence: float = 0.35
    selective_dense_confidence: float = 0.40
    selective_dense_margin: float = 0.05

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class FusionResult:
    ranking: list[tuple[str, float]]
    strategy: str
    reason: str
    weights: dict[str, float]
    decision: str
    needs_dense: bool
    diagnostics: dict[str, Any] = field(default_factory=dict)


def _dedupe(pairs: list[tuple[str, float]]) -> list[tuple[str, float]]:
    seen: dict[str, float] = {}
    for doc_id, score in pairs:
        if doc_id not in seen:
            seen[doc_id] = float(score)
    return list(seen.items())


def _rrf(
    bm25: list[tuple[str, float]],
    dense: list[tuple[str, float]],
    w_bm25: float,
    w_dense: float,
    rrf_k: int = RRF_K,
) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    if w_bm25 > 0:
        for rank, (doc_id, _) in enumerate(bm25, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + w_bm25 / (rrf_k + rank)
    if w_dense > 0:
        for rank, (doc_id, _) in enumerate(dense, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + w_dense / (rrf_k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def rrf_fusion(bm25: list[tuple[str, float]], dense: list[tuple[str, float]], rrf_k: int = RRF_K) -> FusionResult:
    ranking = _rrf(bm25, dense, 0.5, 0.5, rrf_k)
    return FusionResult(
        ranking=ranking,
        strategy="fixed-rrf",
        reason="equal-weight reciprocal rank fusion",
        weights={"bm25": 0.5, "dense": 0.5},
        decision="fusion",
        needs_dense=True,
    )


def protected_fusion(
    bm25: list[tuple[str, float]],
    dense: list[tuple[str, float]],
    top_k: int = 10,
    protect: int = 2,
    rrf_k: int = RRF_K,
) -> FusionResult:
    """Keep the RRF head and reserve tail slots for candidates it would drop.

    A high-ranked BM25 or dense candidate that RRF pushes outside the top-k is
    inserted at the bottom of the top-k, replacing the weakest RRF slot. This
    preserves consensus ordering at the head while preventing complete loss of a
    retriever's own head.
    """
    bm25, dense = _dedupe(bm25), _dedupe(dense)
    rrf = _rrf(bm25, dense, 0.5, 0.5, rrf_k)
    base = [doc_id for doc_id, _ in rrf[:top_k]]
    bmap = {doc_id: rank for rank, (doc_id, _) in enumerate(bm25, start=1)}
    dmap = {doc_id: rank for rank, (doc_id, _) in enumerate(dense, start=1)}
    protected = list(dict.fromkeys([doc_id for doc_id, _ in bm25[:protect]] + [doc_id for doc_id, _ in dense[:protect]]))
    protected.sort(
        key=lambda doc_id: (
            min(bmap.get(doc_id, 10**9), dmap.get(doc_id, 10**9)),
            max(bmap.get(doc_id, 10**9), dmap.get(doc_id, 10**9)),
            doc_id,
        )
    )
    base_set = set(base)
    missing = [doc_id for doc_id in protected if doc_id not in base_set]
    slots = min(len(missing), top_k)
    final_ids = list(dict.fromkeys(base[: top_k - slots] + missing[:slots]))
    score_map = {doc_id: score for doc_id, score in rrf}
    ranking = [(doc_id, score_map.get(doc_id, 0.0)) for doc_id in final_ids]
    return FusionResult(
        ranking=ranking,
        strategy="protected-fusion",
        reason=(
            f"kept RRF head and reserved {slots} tail slots for candidates "
            f"from each retriever's top {protect}"
        ),
        weights={"bm25": 0.5, "dense": 0.5},
        decision="fusion",
        needs_dense=True,
        diagnostics={
            "protect": protect,
            "protected": protected,
            "inserted": missing[:slots],
            "reserved_slots": slots,
            "replaced": base[top_k - slots :],
        },
    )


def confidence_stats(ranking: list[tuple[str, float]], depth: int = 20) -> dict[str, float]:
    """Scale-free head dominance from one ranked list."""
    scores = np.asarray([score for _, score in ranking[:depth]], dtype=np.float64)
    if len(scores) < 3:
        return {"gap": 0.0, "mass": 0.0, "confidence": 0.0}
    span = abs(scores[0] - scores[-1]) + 1e-12
    gap = float(np.clip((scores[0] - scores[1]) / span, 0.0, 1.0))
    top_n = min(5, len(scores))
    rest = scores[top_n:]
    if len(rest) == 0:
        mass = 0.0
    else:
        mass = float(np.clip((float(scores[:top_n].mean()) - float(rest.mean())) / span, 0.0, 1.0))
    return {"gap": round(gap, 4), "mass": round(mass, 4), "confidence": round(0.65 * gap + 0.35 * mass, 4)}


def confidence_fusion(
    bm25: list[tuple[str, float]],
    dense: list[tuple[str, float]],
    query_evidence: dict[str, Any] | None = None,
    config: FusionConfig | None = None,
    rrf_k: int = RRF_K,
) -> FusionResult:
    config = config or FusionConfig()
    bstats = confidence_stats(bm25)
    dstats = confidence_stats(dense)
    evidence = query_evidence or {}
    code_symbols = float(evidence.get("code_identifiers", 0))
    lexical_prior = min(code_symbols, 3.0) / 3.0
    difference = bstats["confidence"] - dstats["confidence"]
    raw = 0.5 + config.confidence_strength * difference + config.confidence_lexical_gain * lexical_prior
    w_bm25 = float(np.clip(raw, config.confidence_min_weight, config.confidence_max_weight))
    w_dense = 1.0 - w_bm25
    ranking = _rrf(bm25, dense, w_bm25, w_dense, rrf_k)
    return FusionResult(
        ranking=ranking,
        strategy="confidence-fusion",
        reason=(
            "dynamic weights from scale-free head dominance "
            f"(BM25 conf={bstats['confidence']:.3f}, dense conf={dstats['confidence']:.3f})"
            + (
                f"; code-symbol prior adds {config.confidence_lexical_gain * lexical_prior:.3f} weight"
                if config.confidence_lexical_gain
                else ""
            )
        ),
        weights={"bm25": round(w_bm25, 4), "dense": round(w_dense, 4)},
        decision="fusion",
        needs_dense=True,
        diagnostics={"bm25_confidence": bstats, "dense_confidence": dstats, "raw_weight": round(raw, 4)},
    )


def selective_fusion(
    bm25: list[tuple[str, float]],
    dense: list[tuple[str, float]],
    query_evidence: dict[str, Any] | None = None,
    top_k: int = 10,
    config: FusionConfig | None = None,
    rrf_k: int = RRF_K,
) -> FusionResult:
    """Choose BM25, dense, or balanced RRF from internal confidence."""
    config = config or FusionConfig()
    evidence = query_evidence or {}
    early = selective_bm25_early_exit(bm25, query_evidence, top_k=top_k, config=config)
    if early is not None:
        return early
    if not dense:
        raise ValueError("dense rankings are required when the BM25 early-exit condition is false")
    bstats = confidence_stats(bm25)
    dstats = confidence_stats(dense)
    bconf, dconf = bstats["confidence"], dstats["confidence"]
    code_symbols = int(evidence.get("code_identifiers", 0))
    if (
        code_symbols <= 1
        and dconf >= config.selective_dense_confidence
        and dconf - bconf >= config.selective_dense_margin
    ):
        return FusionResult(
            ranking=_dedupe(dense)[:top_k],
            strategy="selective-dense",
            reason=(
                "dense has a dominant head and the issue lacks exact code anchors "
                f"(conf={dconf:.3f}, margin={dconf - bconf:.3f})"
            ),
            weights={"bm25": 0.0, "dense": 1.0},
            decision="dense",
            needs_dense=True,
            diagnostics={"bm25_confidence": bstats, "dense_confidence": dstats},
        )
    fused = rrf_fusion(bm25, dense, rrf_k=rrf_k)
    fused.ranking = fused.ranking[:top_k]
    fused.strategy = "selective-rrf"
    fused.reason = "neither retriever is confidently dominant; using balanced RRF"
    fused.diagnostics.update({"bm25_confidence": bstats, "dense_confidence": dstats})
    return fused


def selective_bm25_early_exit(
    bm25: list[tuple[str, float]],
    query_evidence: dict[str, Any] | None = None,
    top_k: int = 10,
    config: FusionConfig | None = None,
) -> FusionResult | None:
    """Return a BM25-only result before dense work when observable evidence is strong."""
    config = config or FusionConfig()
    evidence = query_evidence or {}
    bstats = confidence_stats(bm25)
    bconf = bstats["confidence"]
    code_symbols = int(evidence.get("code_identifiers", 0))
    has_executable_anchor = bool(evidence.get("has_traceback")) or bool(evidence.get("mentioned_paths"))
    lexical_evidence = code_symbols >= 2 or (has_executable_anchor and code_symbols >= 1)
    if lexical_evidence and bconf >= config.selective_bm25_confidence:
        return FusionResult(
            ranking=_dedupe(bm25)[:top_k],
            strategy="selective-bm25",
            reason=(
                "BM25 head confidence and exact code anchors allow an early exit "
                f"(conf={bconf:.3f})"
            ),
            weights={"bm25": 1.0, "dense": 0.0},
            decision="bm25",
            needs_dense=False,
            diagnostics={"bm25_confidence": bstats, "dense_confidence": {}},
        )
    return None
