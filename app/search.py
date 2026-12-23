"""Retrieval methods, training-free evidence fusion and two-tier output."""

from __future__ import annotations

import threading
import time
import os

import numpy as np

from app import evidence as ev_mod
from app.fusion import (
    FusionConfig,
    confidence_fusion,
    protected_fusion,
    selective_bm25_early_exit,
    selective_fusion,
)
from app.graph import expand_files
from app.index import DenseStore, SnapshotIndex
from app.text import snippet, tokenize

QUERY_PREFIX = "Represent this query for searching relevant code: "
RRF_K = 60
METHODS = ("bm25", "dense", "fuse", "adaptive", "protected", "confidence", "selective")
EXPANSION_POLICIES = ("all", "supported", "relevant", "ranked_conditioned")
FUSION_CONFIG = FusionConfig()


class Encoder:
    _lock = threading.Lock()
    _model = None
    load_seconds = 0.0

    @classmethod
    def get(cls):
        if cls._model is None:
            with cls._lock:
                if cls._model is None:
                    from sentence_transformers import SentenceTransformer

                    started = time.perf_counter()
                    model = SentenceTransformer(
                        os.environ.get("SWERANK_MODEL", "Salesforce/SweRankEmbed-Small"),
                        trust_remote_code=True,
                        device="cpu",
                    )
                    model.max_seq_length = 256
                    model.eval()
                    cls._model = model
                    cls.load_seconds = time.perf_counter() - started
        return cls._model

    @classmethod
    def is_loaded(cls) -> bool:
        return cls._model is not None

    @classmethod
    def encode_query(cls, text: str) -> np.ndarray:
        vec = cls.get().encode([QUERY_PREFIX + text], normalize_embeddings=True, convert_to_numpy=True)
        return vec[0].astype(np.float32)


def _cosine_rows(index: SnapshotIndex, qvec: np.ndarray) -> list[tuple[str, float]]:
    rows, keep = index.dense_rows()
    if len(keep) == 0:
        return [(path, -1e9) for path in index.files]
    matrix = DenseStore.get().matrix
    scores = np.asarray(matrix[rows], dtype=np.float32) @ qvec
    pairs = [(index.files[keep[i]], float(scores[i])) for i in range(len(keep))]
    pairs.sort(key=lambda kv: (-kv[1], kv[0]))
    embedded = {path for path, _ in pairs}
    pairs.extend((path, -1e9) for path in index.files if path not in embedded)
    return pairs


def _rrf(lists: list[tuple[list[tuple[str, float]], float]], k: int = RRF_K) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking, weight in lists:
        if weight <= 0:
            continue
        for rank, (path, _score) in enumerate(ranking, start=1):
            scores[path] = scores.get(path, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))


def _ms(started: float, ended: float) -> float:
    return round((ended - started) * 1000, 1)


def run(
    index: SnapshotIndex,
    query: str,
    method: str = "adaptive",
    top_k: int = 10,
    expand: bool = True,
    expand_budget: int = 10,
    hops: int = 1,
    candidate_depth: int = 200,
    layout: str = "two_tier",
    expansion_policy: str = "ranked_conditioned",
) -> dict:
    if method not in METHODS:
        raise ValueError(f"unknown retrieval method: {method}")
    if layout not in ("two_tier", "flat"):
        raise ValueError(f"unknown layout: {layout}")
    if expansion_policy not in EXPANSION_POLICIES:
        raise ValueError(f"unknown expansion policy: {expansion_policy}")
    top_k = max(1, int(top_k))
    expand_budget = max(0, int(expand_budget))

    t0 = time.perf_counter()
    ev = ev_mod.extract(query)
    dense_available = DenseStore.get().available
    routing = ev_mod.route(ev, dense_available=dense_available)
    if method == "adaptive":
        w_bm25, w_dense = routing.w_bm25, routing.w_dense
        routing_payload = routing.to_dict()
    else:
        w_bm25, w_dense = ev_mod.FIXED_WEIGHTS[method]
        routing_payload = {
            "rule": "fixed",
            "strategy": "fixed-fusion" if method == "fuse" else "fixed-" + method,
            "w_bm25": w_bm25,
            "w_dense": w_dense,
            "reason": "fixed strategy without query-dependent routing",
            "version": ev_mod.ROUTE_VERSION,
        }
    t_evidence = time.perf_counter()

    q_tokens = tokenize(query)
    bm25_rank: list[tuple[str, float]] = []
    dense_rank: list[tuple[str, float]] = []
    bm25_was_loaded = getattr(index, "_bm25", None) is not None
    if w_bm25 > 0:
        depth = min(candidate_depth, len(index.files))
        bm25_rank = index.bm25.rank(q_tokens, index.files, depth)
    t_bm25 = time.perf_counter()
    bm25_build_seconds = 0.0 if bm25_was_loaded else float(getattr(index, "bm25_build_seconds", 0.0))
    bm25_query_seconds = max(0.0, (t_bm25 - t_evidence) - bm25_build_seconds)

    fusion_result = None
    if method == "selective":
        fusion_result = selective_bm25_early_exit(
            bm25_rank,
            ev.to_dict(),
            top_k=top_k,
            config=FUSION_CONFIG,
        )
        if fusion_result is not None:
            w_bm25, w_dense = 1.0, 0.0

    encoder_loaded = Encoder.is_loaded()
    needs_dense = w_dense > 0 and dense_available
    encoder_load_seconds = 0.0
    if needs_dense:
        if not encoder_loaded:
            load_started = time.perf_counter()
            Encoder.get()
            encoder_load_seconds = time.perf_counter() - load_started
        qvec = Encoder.encode_query(query)
        dense_rank = _cosine_rows(index, qvec)[:candidate_depth]
    t_dense = time.perf_counter()

    if method == "bm25":
        fused = bm25_rank
    elif method == "dense":
        fused = dense_rank
    elif method == "selective":
        if fusion_result is None:
            if not dense_available:
                fused = bm25_rank
            else:
                fusion_result = selective_fusion(
                    bm25_rank,
                    dense_rank,
                    ev.to_dict(),
                    top_k=top_k,
                    config=FUSION_CONFIG,
                )
                fused = fusion_result.ranking
        else:
            fused = fusion_result.ranking
    else:
        if not dense_available:
            w_bm25, w_dense = 1.0, 0.0
            fused = bm25_rank
            routing_payload = {
                **routing_payload,
                "strategy": "lexical-fallback",
                "w_bm25": 1.0,
                "w_dense": 0.0,
                "reason": routing_payload.get("reason", "") + "; dense index unavailable, falling back to BM25",
            }
        elif method == "protected":
            fusion_result = protected_fusion(
                bm25_rank,
                dense_rank,
                top_k=top_k,
                protect=FUSION_CONFIG.protect,
            )
            fused = fusion_result.ranking
        elif method == "confidence":
            fusion_result = confidence_fusion(
                bm25_rank,
                dense_rank,
                ev.to_dict(),
                config=FUSION_CONFIG,
            )
            fused = fusion_result.ranking
        else:
            fused = _rrf([(bm25_rank, w_bm25), (dense_rank, w_dense)])
    t_fuse = time.perf_counter()

    if fusion_result is not None:
        w_bm25 = float(fusion_result.weights["bm25"])
        w_dense = float(fusion_result.weights["dense"])
        routing_payload = {
            "rule": fusion_result.decision,
            "strategy": fusion_result.strategy,
            "w_bm25": w_bm25,
            "w_dense": w_dense,
            "reason": fusion_result.reason,
            "version": "fusion-v1",
            "decision": fusion_result.decision,
            "needs_dense": fusion_result.needs_dense,
            "diagnostics": fusion_result.diagnostics,
        }

    if layout == "flat":
        ranked_pairs = fused[: top_k + expand_budget]
    else:
        ranked_pairs = fused[:top_k]
    top = ranked_pairs

    expanded: list[dict] = []
    expansion_status = "disabled"
    graph_was_loaded = bool(getattr(index, "_graph_loaded", False))
    expansion_attempted = expand and layout == "two_tier" and expand_budget > 0
    if expansion_attempted:
        graph_candidates = expand_files(
            index.graph,
            [p for p, _ in fused[:top_k]],
            hops=hops,
            max_results=max(expand_budget * 4, 20),
        )
        b_top = bm25_rank[0][0] if bm25_rank else None
        d_top = dense_rank[0][0] if dense_rank else None
        condition_met = ev.code_identifiers <= 1 or b_top is None or d_top is None or b_top != d_top
        if expansion_policy == "ranked_conditioned" and not condition_met:
            graph_candidates = []
            expansion_status = "skipped: ranked head is agreed and the issue has exact code anchors"
        elif expansion_policy in ("supported", "relevant", "ranked_conditioned"):
            graph_candidates = [item for item in graph_candidates if item["support"] >= 2]
            expansion_status = "expanded: minimum graph support 2"
            if expansion_policy in ("relevant", "ranked_conditioned"):
                query_terms = set(q_tokens)
                kept = []
                for item in graph_candidates:
                    candidate_terms = set(tokenize(item["path"]) + tokenize(index.read(item["path"])))
                    overlap = len(query_terms & candidate_terms)
                    if overlap >= 1:
                        item["query_overlap"] = overlap
                        kept.append(item)
                graph_candidates = kept
                expansion_status += "; minimum query overlap 1"
        else:
            expansion_status = "expanded: unconstrained graph policy"
        expanded = graph_candidates[:expand_budget]
    t_expand = time.perf_counter()

    b_rank = {path: rank for rank, (path, _score) in enumerate(bm25_rank, start=1)}
    d_rank = {path: rank for rank, (path, _score) in enumerate(dense_rank, start=1)}
    b_score = dict(bm25_rank)
    d_score = dict(dense_rank)
    ranked_items = []
    for rank, (path, score) in enumerate(top, start=1):
        snip = snippet(index.read(path), q_tokens)
        in_bm25, in_dense = path in b_rank, path in d_rank
        ranked_items.append(
            {
                "rank": rank,
                "path": path,
                "score": round(float(score), 6),
                "snippet": snip["text"],
                "snippet_start_line": snip["start_line"],
                "matched_terms": snip["matched_terms"],
                "evidence": {
                    "bm25_rank": b_rank.get(path),
                    "bm25_score": round(float(b_score.get(path, 0.0)), 4),
                    "dense_rank": d_rank.get(path),
                    "dense_score": round(float(d_score.get(path, 0.0)), 4),
                    "matched_by": "+".join(n for n, ok in (("bm25", in_bm25), ("dense", in_dense)) if ok) or "none",
                },
            }
        )
    for item in expanded:
        item["snippet"] = snippet(index.read(item["path"]), q_tokens)["text"]
    t_render = time.perf_counter()

    coverage = index.coverage()
    t_coverage = time.perf_counter()

    dense_query_seconds = max(0.0, (t_dense - t_bm25) - encoder_load_seconds)
    graph_load_seconds = (
        float(getattr(index, "graph_load_seconds", 0.0))
        if not graph_was_loaded and bool(getattr(index, "_graph_loaded", False))
        else 0.0
    )
    expansion_seconds = max(0.0, (t_expand - t_fuse) - (graph_load_seconds if expansion_attempted else 0.0))
    coverage_seconds = max(0.0, (t_coverage - t_render) - (graph_load_seconds if not expansion_attempted else 0.0))
    timing = {
        "evidence_ms": _ms(t0, t_evidence),
        "bm25_index_ms": round(bm25_build_seconds * 1000, 1),
        "bm25_ms": round(bm25_query_seconds * 1000, 1),
        "dense_encoder_ms": round(encoder_load_seconds * 1000, 1),
        "dense_ms": round(dense_query_seconds * 1000, 1),
        "fuse_ms": _ms(t_dense, t_fuse),
        "graph_load_ms": round(graph_load_seconds * 1000, 1),
        "expand_ms": round(expansion_seconds * 1000, 1),
        "render_ms": _ms(t_expand, t_render),
        "coverage_ms": round(coverage_seconds * 1000, 1),
        "total_ms": _ms(t0, t_coverage),
    }

    return {
        "query": query,
        "method": method,
        "method_label": ev_mod.METHOD_LABELS[method],
        "layout": layout,
        "scope": {
            "repo": index.repo,
            "commit": index.commit,
            "full_commit": index.full_commit,
            "files": len(index.files),
            "scope": getattr(index, "scope", "commit"),
        },
        "strategy": {
            "requested": method,
            "effective_weights": {"bm25": w_bm25, "dense": w_dense},
            "routing": routing_payload,
            "evidence": ev.to_dict(),
            "signals": ev_mod.signals(ev),
            "dense_available": dense_available,
            "decision": routing_payload.get("decision", method),
            "needs_dense": needs_dense,
            "fusion_config": FUSION_CONFIG.to_dict() if method in ("protected", "confidence", "selective") else None,
            "expansion": {
                "policy": expansion_policy,
                "status": expansion_status,
                "budget": expand_budget,
                "hops": hops,
            },
        },
        "ranked": ranked_items,
        "expanded": expanded,
        "coverage": coverage,
        "timing": timing,
        "cost": {
            "bm25_documents": len(index.files) if w_bm25 > 0 else 0,
            "dense_documents": len(index.dense_rows()[1]) if w_dense > 0 and dense_available else 0,
            "ranked_candidates": len(top),
            "expanded_candidates": len(expanded),
            "graph_nodes_scanned": coverage["graph_nodes"] if expanded else 0,
        },
    }

