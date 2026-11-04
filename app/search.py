"""Retrieval methods (A/B/C/D), evidence routing and two-tier output."""

from __future__ import annotations

import threading
import time

import numpy as np

from app import evidence as ev_mod
from app.graph import expand_files
from app.index import DenseStore, SnapshotIndex
from app.text import snippet, tokenize

QUERY_PREFIX = "Represent this query for searching relevant code: "
RRF_K = 60
METHODS = ("bm25", "dense", "fuse", "adaptive")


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
                        "/home/three/ir-work/models/SweRankEmbed-Small",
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
) -> dict:
    if method not in METHODS:
        raise ValueError(f"unknown retrieval method: {method}")
    if layout not in ("two_tier", "flat"):
        raise ValueError(f"unknown layout: {layout}")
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
    if w_bm25 > 0:
        depth = min(candidate_depth, len(index.files))
        bm25_rank = index.bm25.rank(q_tokens, index.files, depth)
    t_bm25 = time.perf_counter()

    encoder_loaded = Encoder.is_loaded()
    if w_dense > 0 and dense_available:
        qvec = Encoder.encode_query(query)
        dense_rank = _cosine_rows(index, qvec)[:candidate_depth]
    t_dense = time.perf_counter()

    if method == "bm25":
        fused = bm25_rank
    elif method == "dense":
        fused = dense_rank
    else:
        fused = _rrf([(bm25_rank, w_bm25), (dense_rank, w_dense)])
    t_fuse = time.perf_counter()

    if layout == "flat":
        ranked_pairs = fused[: top_k + expand_budget]
    else:
        ranked_pairs = fused[:top_k]
    top = ranked_pairs

    expanded: list[dict] = []
    if expand and layout == "two_tier" and expand_budget > 0:
        expanded = expand_files(index.graph, [p for p, _ in fused[:top_k]], hops=hops, max_results=expand_budget)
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

    used_model_load = (not encoder_loaded) and (w_dense > 0 and dense_available)
    timing = {
        "evidence_ms": _ms(t0, t_evidence),
        "bm25_index_ms": round(index.bm25_build_seconds * 1000, 1),
        "bm25_ms": _ms(t_evidence, t_bm25),
        "dense_encoder_ms": round(Encoder.load_seconds * 1000, 1) if used_model_load else 0.0,
        "dense_ms": _ms(t_bm25, t_dense),
        "fuse_ms": _ms(t_dense, t_fuse),
        "graph_load_ms": round(index.graph_load_seconds * 1000, 1),
        "expand_ms": _ms(t_fuse, t_expand),
        "render_ms": _ms(t_expand, t_render),
        "coverage_ms": _ms(t_render, t_coverage),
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
        },
        "strategy": {
            "requested": method,
            "effective_weights": {"bm25": w_bm25, "dense": w_dense},
            "routing": routing_payload,
            "evidence": ev.to_dict(),
            "signals": ev_mod.signals(ev),
            "dense_available": dense_available,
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

