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
    test: float = 0.02
    rerank: float = 0.05
    rrf_k: int = RRF_K
    file_candidates: int = 50
    function_candidates: int = 20
    dense_files: int = 12
    dense_functions_per_file: int = 12
    dense_function_limit: int = 96
    test_candidates: int = 3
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
    callers: dict[str, list[str]] = defaultdict(list)
    by_path: dict[str, list[str]] = defaultdict(list)
    for record in records:
        by_path[record.path].append(record.function_id)
        for call in record.calls:
            by_call[call].append(record.function_id)
            callers[call].append(record.function_id)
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
        for caller in callers.get(record.name, []):
            if caller != node:
                scores[caller] += 0.75 / (level + 1)
                frontier.append((caller, level + 1))
        for call in record.calls:
            for target in set(by_call.get(call, []) + by_called_symbol.get(call, [])):
                scores[target] += 1.0 / (level + 1)
                frontier.append((target, level + 1))
        for target in by_path.get(record.path, []):
            if target != node:
                scores[target] += 0.25 / (level + 1)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def test_ranking(query: str, records: list[FunctionRecord]) -> list[tuple[str, float]]:
    """Rank test and API usage records without using hidden test selectors."""
    q = set(query_symbols(query))
    scores = []
    for record in records:
        test_like = (
            "/tests/" in "/" + record.path
            or record.path.startswith("test_")
            or "/test_" in "/" + record.path
            or record.name.startswith("test_")
        )
        if not test_like:
            continue
        text_tokens = set(tokenize(
            " ".join((record.path, record.name, record.qualified_name,
                      record.signature, record.docstring, record.code)),
            keep_stopwords=True,
        ))
        overlap = len(q & text_tokens)
        if overlap:
            scores.append((record.function_id, float(overlap)))
    return sorted(scores, key=lambda item: (-item[1], item[0]))


def is_test_record(record: FunctionRecord) -> bool:
    return (
        "/tests/" in "/" + record.path
        or record.path.startswith("test_")
        or "/test_" in "/" + record.path
        or record.name.startswith("test_")
    )


def test_usage_ranking(tests: list[tuple[str, float]],
                       records: list[FunctionRecord],
                       test_records: list[FunctionRecord] | None = None
                       ) -> list[tuple[str, float]]:
    """Translate public test/API usage into implementation candidates."""
    test_map = {record.function_id: record
                for record in (test_records or records) if is_test_record(record)}
    implementations = [record for record in records if not is_test_record(record)]
    by_name = defaultdict(list)
    by_owner = defaultdict(list)
    for record in implementations:
        by_name[record.name].append(record)
        if record.parent_class:
            by_owner[record.parent_class].append(record)
    scores = defaultdict(float)
    for rank, (test_id, _raw) in enumerate(tests, 1):
        test = test_map.get(test_id)
        if test is None:
            continue
        for call in test.calls:
            for target in list(by_name.get(call, [])) + by_owner.get(call, []):
                if not is_test_record(target):
                    scores[target.function_id] += 1.0 / (rank + 10)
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
                weights: HybridWeights | None = None,
                dense_scorer: object | None = None,
                coarse_file_ranking: list[tuple[str, float]] | None = None
                ) -> tuple[list[EvidenceRecord], dict]:
    weights = weights or HybridWeights()
    record_map = {record.function_id: record for record in records}
    implementation_records = [record for record in records if not is_test_record(record)]
    test_records = [record for record in records if is_test_record(record)]
    if coarse_file_ranking is not None:
        file_order = list(coarse_file_ranking)
    else:
        file_order = []
    if dense_scorer is not None and dense_scores is None:
        coarse_rankings = {
            "bm25": bm25_ranking(query, implementation_records),
            "symbol": symbol_ranking(query, implementation_records),
            "path": path_ranking(query, implementation_records),
        }
        coarse_files: dict[str, float] = defaultdict(float)
        for name, ranking in coarse_rankings.items():
            for rank, (item, _score) in enumerate(ranking, start=1):
                path = item if name == "path" else function_path(item, record_map)
                coarse_files[path] += 0.25 / (RRF_K + rank)
        if not file_order:
            file_order = sorted(coarse_files.items(), key=lambda item: (-item[1], item[0]))
        selected_files = {path for path, _score in file_order[:weights.dense_files]}
        # Dense reranking is the expensive stage. Keep the coarse file breadth, but
        # encode only a bounded lexical/symbol neighborhood inside each file.
        bm25_by_path: dict[str, list[str]] = defaultdict(list)
        symbol_by_path: dict[str, list[str]] = defaultdict(list)
        path_by_path: dict[str, list[str]] = defaultdict(list)
        for function_id, _score in coarse_rankings["bm25"]:
            bm25_by_path[record_map[function_id].path].append(function_id)
        for function_id, _score in coarse_rankings["symbol"]:
            symbol_by_path[record_map[function_id].path].append(function_id)
        for function_id in implementation_records:
            path_by_path[function_id.path].append(function_id.function_id)
        dense_ids: list[str] = []
        for path, _score in file_order[:weights.file_candidates]:
            # Dense uses a smaller set of the best files, but the final candidate
            # pool retains the full coarse file top-k. These are distinct stages.
            if path not in selected_files:
                continue
            seeds = list(dict.fromkeys(
                bm25_by_path[path] + symbol_by_path[path] + path_by_path[path]))
            for function_id in seeds[:weights.dense_functions_per_file]:
                if function_id not in dense_ids:
                    dense_ids.append(function_id)
            if len(dense_ids) >= weights.dense_function_limit:
                break
        selected_ids = set(dense_ids[:weights.dense_function_limit])
        dense_records = [record_map[function_id] for function_id in selected_ids]
        dense_scores, dense_audit = dense_scorer(selected_files, dense_records)
        dense_audit = {**dense_audit, "dense_files": len(selected_files),
                       "dense_function_limit": weights.dense_function_limit,
                       "dense_functions_per_file": weights.dense_functions_per_file}
    else:
        dense_audit = {}
    dense = [(key, score) for key, score in (dense_scores or {}).items()
             if key in record_map and not is_test_record(record_map[key])]
    public_tests = test_ranking(query, test_records)[:weights.test_candidates]
    rankings = {
        "bm25": bm25_ranking(query, implementation_records),
        "dense": sorted(dense, key=lambda item: (-item[1], item[0])),
        "symbol": symbol_ranking(query, implementation_records),
        "path": path_ranking(query, implementation_records),
        "test": test_usage_ranking(public_tests, implementation_records, test_records),
    }
    file_scores: dict[str, float] = defaultdict(float)
    for name, ranking in rankings.items():
        for rank, (item, _score) in enumerate(ranking, start=1):
            path = item if name == "path" else function_path(item, record_map)
            file_scores[path] += 0.25 / (RRF_K + rank)
    if coarse_file_ranking is not None:
        # Preserve the coarse stage as a rank prior. The final ordering may also
        # reflect function agreement; raw scores from incomparable retrievers are
        # never added together.
        coarse_position = {path: rank for rank, (path, _score)
                           in enumerate(coarse_file_ranking, 1)}
        file_order = sorted(coarse_file_ranking, key=lambda item: (
            coarse_position[item[0]] - 0.35 * file_scores.get(item[0], 0.0),
            item[0]))
    else:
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
    eligible = [record for record in implementation_records if record.path in file_top_set]
    seed_ids = [item for item, _ in rankings["bm25"][:10] + rankings["symbol"][:10]]
    rankings["graph"] = graph_ranking(seed_ids, implementation_records,
                                      hops=weights.graph_hops)
    path_function_scores = [(r.function_id, s) for r in eligible
                            for p, s in rankings["path"] if p == r.path]
    fused = rrf([
        ("bm25", rankings["bm25"], weights.bm25),
        ("dense", rankings["dense"], weights.dense),
        ("symbol", rankings["symbol"], weights.symbol),
        ("path", path_function_scores, weights.path),
        ("graph", rankings["graph"], weights.graph),
        ("test", rankings["test"], weights.test),
    ], k=weights.rrf_k, limit=weights.function_candidates)
    output = []
    rank_maps = {name: {item: rank for rank, (item, _) in enumerate(values, 1)}
                 for name, values in rankings.items()}
    coarse_rank = ({path: rank for rank, (path, _score) in enumerate(coarse_file_ranking, 1)}
                   if coarse_file_ranking is not None else {})
    for rank, (function_id, score) in enumerate(fused, start=1):
        record = record_map[function_id]
        rationale = []
        if function_id in rank_maps["symbol"]:
            rationale.append("symbol name or call matches the issue")
        if record.path in rank_maps["path"]:
            rationale.append("module/path terms match the issue")
        if function_id in rank_maps["graph"]:
            rationale.append("reached through invocation or co-location graph expansion")
        if function_id in rank_maps["test"]:
            rationale.append("test or API usage shares issue symbols")
        agreement = sum(function_id in rank_maps[name]
                        for name in ("bm25", "dense", "symbol", "path", "graph", "test"))
        score *= 1.0 + weights.rerank * agreement / max(1, len(rankings))
        if coarse_rank:
            score *= 1.0 + 0.15 / (RRF_K + coarse_rank.get(record.path, len(coarse_rank) + 1))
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
    output.sort(key=lambda item: (-item.final_score, item.path, item.qualified_name or ""))
    retained = output[:weights.function_candidates]
    omitted = output[weights.function_candidates:]
    output = retained
    test_map = {record.function_id: record for record in test_records}
    for rank, (test_id, raw_score) in enumerate(public_tests[:2], 1):
        record = test_map[test_id]
        output.append(EvidenceRecord(
            path=record.path, function_id=record.function_id,
            qualified_name=record.qualified_name, parent_class=record.parent_class,
            parent_module=record.parent_module, start_line=record.start_line,
            end_line=record.end_line, signature=record.signature,
            snippet=record.code[:1800],
            relations=[f"calls {call}" for call in record.calls[:8]],
            rationale=["public test or API usage provides compatibility evidence"],
            signals={"test": raw_score}, ranks={"test": rank},
            final_score=min((item.final_score for item in output), default=0.0) * 0.5,
            evidence_kind="test",
        ))
    # File fallback and omitted-function path references preserve the coarse file
    # result without silently discarding a file whose functions lost the top-20 cut.
    files_with_functions = {record.path for record in records}
    file_only = [path for path in file_top if path not in files_with_functions]
    for path in file_only:
        output.append(EvidenceRecord(path=path, function_id=None, qualified_name=None,
                                     parent_class=None, parent_module=path, start_line=None,
                                     end_line=None, signature="", snippet="",
                                     rationale=["file-level fallback; no parsed function"],
                                     signals={}, ranks={}, evidence_kind="file_fallback"))
    retained_paths = {item.path for item in output if item.evidence_kind == "function"}
    for path in file_top[:10]:
        if path not in retained_paths:
            output.append(EvidenceRecord(
                path=path, function_id=None, qualified_name=None,
                parent_class=None, parent_module=path, start_line=None,
                end_line=None, signature="", snippet="",
                rationale=["file-level candidate retained after function reranking"],
                signals={}, ranks={}, final_score=0.0,
                evidence_kind="file_reference"))
    metadata = {"weights": weights.to_dict(), "files_considered": len(file_top),
                "coarse_file_ranking": bool(coarse_file_ranking),
                "functions_considered": len(records), "signal_candidates":
                {name: len(values) for name, values in rankings.items()},
                "function_dense": dense_audit}
    return output, metadata
