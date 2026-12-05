"""Function-aware hybrid retrieval over file, symbol and structural signals."""

from __future__ import annotations

import ast
import hashlib
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field

from app.text import BM25, tokenize
from scripts.s23.code_index import FunctionRecord

RRF_K = 60
CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
PATH_PARTS = re.compile(r"[^/]+")


@dataclass(frozen=True)
class HybridWeights:
    bm25: float = 0.30
    dense: float = 0.25
    symbol: float = 0.20
    path: float = 0.10
    graph: float = 0.10
    rerank: float = 0.05
    rrf_k: int = RRF_K
    file_candidates: int = 50
    function_candidates: int = 20
    graph_hops: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class EvidenceRecord:
    path: str
    function_id: str | None
    qualified_name: str | None
    parent_class: str | None
    parent_module: str
    start_line: int | None
    end_line: int | None
    signature: str
    snippet: str
    relations: list[str] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)
    signals: dict[str, float] = field(default_factory=dict)
    ranks: dict[str, int | None] = field(default_factory=dict)
    final_score: float = 0.0
    evidence_kind: str = "function"

    def to_dict(self) -> dict:
        return asdict(self)


def stable_rank(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def dedupe_ranked(pairs: list[tuple[str, float]], limit: int | None = None) -> list[tuple[str, float]]:
    seen = set()
    out = []
    for item, score in pairs:
        if item in seen:
            continue
        seen.add(item)
        out.append((item, float(score)))
        if limit and len(out) >= limit:
            break
    return out


def rrf(lists: list[tuple[str, list[tuple[str, float]], float]], *, k: int = RRF_K,
        limit: int | None = None) -> list[tuple[str, float]]:
    scores: dict[str, float] = defaultdict(float)
    for _name, ranking, weight in lists:
        for rank, (item, _raw) in enumerate(dedupe_ranked(ranking), start=1):
            scores[item] += weight / (k + rank)
    order = sorted(scores.items(), key=lambda item: (-item[1], stable_rank(item[0])))
    return order[:limit] if limit else order


def path_tokens(path: str) -> list[str]:
    return tokenize(" ".join(PATH_PARTS.findall(path)))


def _balanced_path_score(query: str, path: str) -> float:
    """Score a whole file path so one generic basename cannot hide the module."""
    q = set(query_symbols(query))
    whole = set(tokenize(path.replace("/", " ").replace("_", " "), keep_stopwords=True))
    parts = set(path_tokens(path))
    basename = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    basename_tokens = set(tokenize(basename, keep_stopwords=True))
    return (3.0 * len(q & whole) + 1.5 * len(q & parts)
            + 0.5 * len(q & basename_tokens))


def query_symbols(query: str) -> list[str]:
    tokens = tokenize(query, keep_stopwords=True)
    out = []
    for token in tokens:
        if token.lower() in {"self", "none", "true", "false", "the", "and", "with"}:
            continue
        if token not in out:
            out.append(token)
    return out


def symbol_ranking(query: str, records: list[FunctionRecord]) -> list[tuple[str, float]]:
    q = set(query_symbols(query))
    scores = []
    for record in records:
        name = set(tokenize(record.qualified_name, keep_stopwords=True))
        calls = set(tokenize(" ".join(record.calls), keep_stopwords=True))
        overlap = len(q & name) * 3 + len(q & calls) * 2
        if overlap:
            scores.append((record.function_id, float(overlap)))
    return sorted(scores, key=lambda item: (-item[1], item[0]))


def path_ranking(query: str, records: list[FunctionRecord]) -> list[tuple[str, float]]:
    files: dict[str, float] = defaultdict(float)
    for record in records:
        files[record.path] = _balanced_path_score(query, record.path)
    if not any(files.values()):
        return []
    return sorted(((path, score) for path, score in files.items() if score > 0),
                  key=lambda item: (-item[1], item[0]))


def bm25_ranking(query: str, records: list[FunctionRecord]) -> list[tuple[str, float]]:
    if not records:
        return []
    texts = ["\n".join((record.path, record.qualified_name, record.signature,
                         record.docstring, record.code)) for record in records]
    index = BM25([tokenize(text) for text in texts])
    scores = index.scores(tokenize(query))
    return sorted(((records[i].function_id, float(score)) for i, score in scores.items()),
                  key=lambda item: (-item[1], item[0]))


def graph_ranking(seeds: list[str], records: list[FunctionRecord], *,
                  hops: int = 1) -> list[tuple[str, float]]:
    by_call: dict[str, list[str]] = defaultdict(list)
    by_called_symbol: dict[str, list[str]] = defaultdict(list)
    by_path: dict[str, list[str]] = defaultdict(list)
    for record in records:
        by_path[record.path].append(record.function_id)
        for call in record.calls:
            by_call[call].append(record.function_id)
        by_called_symbol[record.name].append(record.function_id)
    scores: dict[str, float] = defaultdict(float)
    record_map = {record.function_id: record for record in records}
    frontier = [(seed, 0) for seed in seeds if seed in record_map]
    visited = set()
    while frontier:
        node, level = frontier.pop()
        if node in visited or level >= hops:
            continue
        visited.add(node)
        record = record_map.get(node)
        if not record:
            continue
        for call in record.calls:
            for target in set(by_call.get(call, []) + by_called_symbol.get(call, [])):
                scores[target] += 1.0 / (level + 1)
                frontier.append((target, level + 1))
        for target in by_path.get(record.path, []):
            if target != node:
                scores[target] += 0.25 / (level + 1)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def normalize_ranking(ranking: list[tuple[str, float]], limit: int) -> list[tuple[str, float]]:
    ranked = dedupe_ranked(ranking, limit)
    if not ranked:
        return []
    top = ranked[0][1]
    bottom = ranked[-1][1]
    span = top - bottom
    if span <= 0:
        return [(key, 1.0) for key, _ in ranked]
    return [(key, (score - bottom) / span) for key, score in ranked]


def function_path(function_id: str, record_map: dict[str, FunctionRecord]) -> str:
    record = record_map.get(function_id)
    if record is None:
        raise KeyError(f"unknown function id: {function_id}")
    return record.path


def hybrid_rank(query: str, records: list[FunctionRecord], *, dense_scores: dict[str, float] | None = None,
                weights: HybridWeights | None = None) -> tuple[list[EvidenceRecord], dict]:
    weights = weights or HybridWeights()
    record_map = {record.function_id: record for record in records}
    dense = [(key, score) for key, score in (dense_scores or {}).items()
             if key in record_map]
    rankings = {
        "bm25": bm25_ranking(query, records),
        "dense": sorted(dense, key=lambda item: (-item[1], item[0])),
        "symbol": symbol_ranking(query, records),
        "path": path_ranking(query, records),
    }
    file_scores: dict[str, float] = defaultdict(float)
    for name, ranking in rankings.items():
        for rank, (item, _score) in enumerate(ranking, start=1):
            path = item if name == "path" else function_path(item, record_map)
            file_scores[path] += 0.25 / (RRF_K + rank)
    file_order = sorted(file_scores.items(), key=lambda item: (-item[1], item[0]))
    # A file must never crowd out every function from another file merely because
    # several matching symbols share it. Keep a small function-level reserve from the
    # remaining file candidates, preserving the coarse-to-fine stage boundary.
    file_top = [path for path, _ in file_order[:weights.file_candidates]]
    function_seed = [item for item, _ in rankings["symbol"][:weights.function_candidates]]
    function_seed += [item for item, _ in rankings["bm25"][:weights.function_candidates]]
    for function_id in function_seed:
        path = function_path(function_id, record_map)
        if path not in file_top:
            file_top.append(path)
    file_top_set = set(file_top)
    eligible = [record for record in records if record.path in file_top_set]
    seed_ids = [item for item, _ in rankings["bm25"][:10] + rankings["symbol"][:10]]
    rankings["graph"] = graph_ranking(seed_ids, records, hops=weights.graph_hops)
    path_function_scores = [(r.function_id, s) for r in eligible
                            for p, s in rankings["path"] if p == r.path]
    fused = rrf([
        ("bm25", rankings["bm25"], weights.bm25),
        ("dense", rankings["dense"], weights.dense),
        ("symbol", rankings["symbol"], weights.symbol),
        ("path", path_function_scores, weights.path),
        ("graph", rankings["graph"], weights.graph),
    ], k=weights.rrf_k, limit=weights.function_candidates)
    output = []
    rank_maps = {name: {item: rank for rank, (item, _) in enumerate(values, 1)}
                 for name, values in rankings.items()}
    for rank, (function_id, score) in enumerate(fused, start=1):
        record = record_map[function_id]
        rationale = []
        if function_id in rank_maps["symbol"]:
            rationale.append("symbol name or call matches the issue")
        if record.path in rank_maps["path"]:
            rationale.append("module/path terms match the issue")
        if function_id in rank_maps["graph"]:
            rationale.append("reached through invocation or co-location graph expansion")
        output.append(EvidenceRecord(
            path=record.path, function_id=function_id, qualified_name=record.qualified_name,
            parent_class=record.parent_class, parent_module=record.parent_module,
            start_line=record.start_line, end_line=record.end_line, signature=record.signature,
            snippet=record.code[:2400], relations=[f"calls {call}" for call in record.calls[:8]],
            rationale=rationale or ["lexical or semantic relevance to the issue"],
            signals={name: round(next((s for item, s in values if item == function_id), 0.0), 6)
                     for name, values in rankings.items()},
            ranks={name: rank_maps[name].get(function_id) for name in rankings},
            final_score=round(score, 8),
        ))
    # File fallback is explicit: parsed files always retain a file-level candidate.
    files_with_functions = {record.path for record in records}
    file_only = [path for path in file_top if path not in files_with_functions]
    for path in file_only:
        output.append(EvidenceRecord(path=path, function_id=None, qualified_name=None,
                                     parent_class=None, parent_module=path, start_line=None,
                                     end_line=None, signature="", snippet="",
                                     rationale=["file-level fallback; no parsed function"],
                                     signals={}, ranks={}, evidence_kind="file_fallback"))
    metadata = {"weights": weights.to_dict(), "files_considered": len(file_top),
                "functions_considered": len(records), "signal_candidates":
                {name: len(values) for name, values in rankings.items()}}
    return output, metadata
