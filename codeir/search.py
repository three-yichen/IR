"""Product retrieval over a single immutable revision index."""

from __future__ import annotations

import time
from collections import defaultdict
from pathlib import Path

import numpy as np

from app import evidence as evidence_mod
from app.text import snippet, tokenize
from codeir.indexing import DenseEncoder, IndexManager, LoadedIndex, index_manager
from scripts.s23.experiment import ARM_DEFINITIONS
from scripts.s23.hybrid import HybridWeights, hybrid_rank, path_ranking, rrf

METHODS = ("A", "B", "C", "D", "E", "D+")
METHOD_LABELS = {
    "A": "A · Native Codex",
    "B": "B · File hybrid retrieval",
    "C": "C · File + function retrieval",
    "D": "D · Adaptive retrieval",
    "E": "E · Feedback retry",
    "D+": "D+ · Selective adaptive",
}
METHOD_DESCRIPTIONS = {
    "A": "No retrieval evidence is injected. Codex explores the repository itself.",
    "B": "Rank complete source files with BM25, dense similarity and path signals.",
    "C": "Rank functions jointly with files, symbols and code structure.",
    "D": "Route BM25/dense weights from issue evidence and retrieve again only when failure attribution requires it.",
    "E": "Use function-level initial evidence and test feedback on retry, without supplemental retrieval.",
    "D+": "Use deduplicated function evidence, concise failure feedback, and one targeted retrieval only for a high-confidence evidence gap.",
}


def _cosine(vectors: np.ndarray, query_vector: np.ndarray | None) -> np.ndarray:
    if vectors.size == 0 or query_vector is None:
        return np.zeros(vectors.shape[0], dtype=np.float32)
    return np.asarray(vectors @ query_vector, dtype=np.float32)


def _query_vector(text: str, model_name: str | None):
    if not model_name:
        return None
    try:
        model = DenseEncoder.get(model_name)
        vector = model.encode(
            ["Represent this query for searching relevant code: " + text],
            normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
        )
        return np.asarray(vector, dtype=np.float32)[0]
    except BaseException:
        return None


def _file_snippet(index: LoadedIndex, path: str, query: str) -> dict:
    row = index.file_map.get(path) or {}
    text = row.get("dense_text") or f"File: {path}"
    body = text.split("\n", 1)[1] if text.startswith("File: ") else text
    result = snippet(body, tokenize(query), width=18, max_chars=1800)
    result["start_line"] = max(1, int(result.get("start_line") or 1))
    return result


def _file_ranking(
    index: LoadedIndex, query: str, routing, dense_available: bool,
    model_name: str | None, depth: int = 300,
) -> tuple[list[tuple[str, float]], dict]:
    keys = [row["path"] for row in index.files]
    q_tokens = tokenize(query)
    bm25 = index.file_bm25.rank(q_tokens, keys, min(depth, len(keys)))
    dense: list[tuple[str, float]] = []
    if dense_available and routing.w_dense > 0:
        lookup = {path: i for i, path in enumerate(index.dense_files)}
        qvec = _query_vector(query, model_name)
        scores = _cosine(index.dense_file_vectors, qvec)
        dense = sorted(
            ((path, float(scores[lookup[path]])) for path in keys if path in lookup),
            key=lambda item: (-item[1], item[0]),
        )
    path_hits = []
    query_terms = set(q_tokens)
    for path in keys:
        path_terms = set(tokenize(path.replace("/", " ").replace("_", " "), keep_stopwords=True))
        overlap = len(query_terms & path_terms)
        if overlap:
            path_hits.append((path, float(overlap)))
    path_hits.sort(key=lambda item: (-item[1], item[0]))
    w_bm25, w_dense = routing.w_bm25, routing.w_dense if dense else 0.0
    fused = rrf([
        ("bm25", bm25, 0.65 * w_bm25),
        ("dense", dense, 0.50 * w_dense),
        ("path", path_hits, 0.10),
    ], k=60, limit=depth)
    return fused, {"bm25": bm25, "dense": dense, "path": path_hits}


def search(
    index: LoadedIndex,
    query: str,
    method: str = "D",
    *,
    top_k: int = 10,
    include_functions: bool = True,
    manager: IndexManager | None = None,
) -> dict:
    method = method.upper()
    if method not in METHODS:
        raise ValueError(f"unknown repair method: {method}")
    if len(query.strip()) < 2:
        raise ValueError("query must contain at least two characters")
    started = time.perf_counter()
    ev = evidence_mod.extract(query)
    dense_available = len(index.dense_files) > 0 or len(index.dense_functions) > 0
    route = evidence_mod.route(ev, dense_available=dense_available)
    warnings = []
    dense_status = index.manifest.get("dense") or {}
    if dense_status.get("requested") and not dense_status.get("available"):
        warnings.append(dense_status.get("warning") or dense_status.get("error") or "Dense index is unavailable; BM25 fallback is active.")
    if method == "A":
        return {
            "query": query, "method": method, "method_label": METHOD_LABELS[method],
            "method_definition": ARM_DEFINITIONS[_arm_name(method)].__dict__,
            "scope": _scope(index), "files": [], "functions": [], "ranked": [],
            "routing": route.to_dict(), "signals": evidence_mod.signals(ev),
            "dense_available": dense_available, "warnings": warnings,
            "timing": {"retrieval_ms": 0.0, "total_ms": round((time.perf_counter() - started) * 1000, 1)},
        }
    file_started = time.perf_counter()
    coarse_files, file_signals = _file_ranking(
        index, query, route, dense_available, dense_status.get("model"),
    )
    file_ms = round((time.perf_counter() - file_started) * 1000, 1)
    function_started = time.perf_counter()
    function_rows = []
    metadata: dict = {}
    if method != "B" and include_functions and index.functions:
        dense_scores = {}
        if dense_available:
            lookup = {fid: i for i, fid in enumerate(index.dense_functions)}
            qvec = _query_vector(query, dense_status.get("model"))
            scores = _cosine(index.dense_function_vectors, qvec)
            dense_scores = {fid: float(scores[lookup[fid]]) for fid in index.function_map if fid in lookup}
        if method in {"D", "D+"}:
            weights = HybridWeights(
                bm25=0.60 * route.w_bm25, dense=0.50 * route.w_dense,
                symbol=0.20, path=0.10, graph=0.10, test=0.02, rerank=0.05,
                graph_hops=1,
            )
        else:
            weights = HybridWeights()
        records, metadata = _hybrid_from_rows(
            query, index.functions, dense_scores=dense_scores, weights=weights,
            coarse_file_ranking=coarse_files,
        )
        function_rows = [row.to_dict() for row in records]
    function_ms = round((time.perf_counter() - function_started) * 1000, 1)

    file_items = []
    file_scores = dict(coarse_files)
    for function in function_rows:
        file_scores[function["path"]] = max(file_scores.get(function["path"], 0.0), float(function.get("final_score") or 0.0))
    ordered_paths = sorted(file_scores, key=lambda path: (-file_scores[path], path))[:top_k]
    bm25_rank = {path: rank for rank, (path, _) in enumerate(file_signals["bm25"], 1)}
    dense_rank = {path: rank for rank, (path, _) in enumerate(file_signals["dense"], 1)}
    for rank, path in enumerate(ordered_paths, 1):
        snip = _file_snippet(index, path, query)
        symbols = [row.get("qualified_name") for row in function_rows if row.get("path") == path and row.get("qualified_name")][:8]
        matched = [name for name, contains in (("bm25", path in bm25_rank), ("dense", path in dense_rank), ("structure", bool(symbols))) if contains]
        file_items.append({
            "rank": rank, "path": path, "score": round(file_scores[path], 8),
            "snippet": snip["text"], "start_line": snip["start_line"],
            "matched_terms": snip["matched_terms"], "symbols": symbols,
            "source": "+".join(matched) or "path",
            "bm25_rank": bm25_rank.get(path), "dense_rank": dense_rank.get(path),
            "revision": index.revision["requested"], "commit": index.revision["commit"],
            "source_kind": index.revision["source_kind"],
        })

    top_functions = []
    for rank, row in enumerate(function_rows[:top_k], 1):
        item = dict(row)
        item.update({
            "rank": rank, "file_rank": next((f["rank"] for f in file_items if f["path"] == row["path"]), None),
            "revision": index.revision["requested"], "commit": index.revision["commit"],
            "source_kind": index.revision["source_kind"],
            "matched_by": [name for name, value in (row.get("ranks") or {}).items() if value],
        })
        top_functions.append(item)
    total_ms = round((time.perf_counter() - started) * 1000, 1)
    return {
        "query": query, "method": method, "method_label": METHOD_LABELS[method],
        "method_definition": ARM_DEFINITIONS[_arm_name(method)].__dict__,
        "scope": _scope(index), "files": file_items, "functions": top_functions,
        "ranked": file_items if method == "B" else top_functions,
        "routing": route.to_dict(), "signals": evidence_mod.signals(ev),
        "dense_available": dense_available, "function_metadata": metadata,
        "warnings": warnings,
        "timing": {"retrieval_ms": round((time.perf_counter() - started) * 1000, 1),
                   "file_ms": file_ms, "function_ms": function_ms, "total_ms": total_ms},
    }


def _hybrid_from_rows(query: str, rows: list[dict], *, dense_scores: dict, weights: HybridWeights, coarse_file_ranking):
    from scripts.s23.code_index import FunctionRecord
    records = []
    for row in rows:
        values = {key: row.get(key) for key in FunctionRecord.__dataclass_fields__}
        records.append(FunctionRecord(**values))
    return hybrid_rank(
        query, records, dense_scores=dense_scores, weights=weights,
        coarse_file_ranking=coarse_file_ranking,
    )


def evidence_pack(result: dict, *, token_budget: int = 5000) -> dict:
    """Deterministically select real retrieval output for the Codex prompt."""
    if result.get("method") == "A":
        return {"prompt": "", "files": [], "functions": [], "estimated_tokens": 0,
                "token_budget": token_budget, "truncated": False,
                "note": "Native Codex mode deliberately injects no retrieval evidence."}
    lines = [
        "# CodeIR evidence pack",
        f"Revision: {result['scope'].get('revision')} ({result['scope'].get('source_kind')})",
        f"Commit: {result['scope'].get('commit')}",
        f"Method: {result['method_label']}",
        "",
        "Only the following files and functions were retrieved from the selected revision.",
    ]
    selected_files = []
    selected_functions = []
    used_chars = sum(len(line) + 1 for line in lines)
    max_chars = max(1200, int(token_budget * 3.6))
    functions = result.get("functions") or []
    if result.get("method") == "D+":
        functions = sorted(
            functions,
            key=lambda item: (-len(item.get("relations") or []), -float(item.get("final_score") or 0),
                              item.get("path") or ""),
        )
    for item in functions:
        block = [
            f"## {item['path']} :: {item.get('qualified_name')} (lines {item.get('start_line')}-{item.get('end_line')})",
            f"Signature: {item.get('signature') or '(unavailable)'}",
            "Relations: " + ", ".join((item.get("relations") or [])[:8]),
            "```python",
            str(item.get("code") or item.get("snippet") or "")[:12000],
            "```",
        ]
        text = "\n".join(block)
        if used_chars + len(text) > max_chars and selected_functions:
            break
        selected_functions.append(item)
        lines.extend(block)
        used_chars += len(text)
    function_paths = {item.get("path") for item in selected_functions}
    if result.get("method") == "B" or not selected_functions:
        for item in result.get("files") or []:
            if result.get("method") == "D+" and item.get("path") in function_paths:
                continue
            block = [
                f"## {item['path']} (around line {item.get('start_line', 1)})",
                "```", item.get("snippet") or "", "```",
            ]
            text = "\n".join(block)
            if used_chars + len(text) > max_chars and selected_files:
                break
            selected_files.append(item)
            lines.extend(block)
            used_chars += len(text)
    prompt = "\n".join(lines)
    return {
        "prompt": prompt, "files": [item["path"] for item in (selected_functions or selected_files)],
        "functions": [item.get("function_id") for item in selected_functions if item.get("function_id")],
        "evidence": {"files": selected_files, "functions": selected_functions},
        "estimated_tokens": max(1, int(len(prompt) / 3.6)), "token_budget": token_budget,
        "truncated": len(selected_functions) < len(result.get("functions") or []) or len(selected_files) < len(result.get("files") or []),
        "deduplicated_file_blocks": (len(function_paths & {
            item.get("path") for item in (result.get("files") or [])
        }) if result.get("method") == "D+" else 0),
    }


def merge_evidence_packs(first: dict, second: dict) -> dict:
    """Append only genuinely new D+ evidence under the original prompt budget."""
    existing_functions = set(first.get("functions") or [])
    existing_paths = set(first.get("files") or [])
    supplemental = []
    for item in (second.get("evidence") or {}).get("functions") or []:
        key = item.get("function_id")
        if key and key not in existing_functions:
            supplemental.append(item)
            existing_functions.add(key)
    blocks = []
    used = len(first.get("prompt") or "")
    max_chars = max(1200, int(int(first.get("token_budget") or 5000) * 3.6))
    for item in supplemental:
        block = "\n".join([
            f"## {item.get('path')} :: {item.get('qualified_name')}",
            f"Signature: {item.get('signature') or '(unavailable)'}",
            "```python", str(item.get("code") or item.get("snippet") or "")[:12000], "```",
        ])
        if used + len(block) > max_chars:
            break
        blocks.append(block)
        used += len(block)
    prompt = first.get("prompt", "").rstrip()
    if blocks:
        prompt += "\n\n# New evidence from targeted retrieval\n" + "\n\n".join(blocks)
    return {
        **first, "prompt": prompt,
        "files": list(dict.fromkeys([*existing_paths, *[item.get("path") for item in supplemental]])),
        "functions": list(existing_functions),
        "estimated_tokens": max(1, int(len(prompt) / 3.6)),
        "supplemental": bool(blocks),
        "supplemental_functions": [item.get("function_id") for item in supplemental],
    }


def supplemental_query(issue: str, failure: dict, changed: list[str]) -> str:
    from scripts.feedback.feedback import build_query_b
    return build_query_b(issue, failure, changed)


def _scope(index: LoadedIndex) -> dict:
    return {
        "project_id": index.project_id, "project_name": index.manifest.get("project_name"),
        "index_id": index.index_id, "revision": index.revision["requested"],
        "source_kind": index.revision["source_kind"], "commit": index.revision["commit"],
        "commit_short": index.revision.get("short"), "worktree_dirty": index.revision["source_kind"] == "worktree",
        "files": len(index.files), "functions": len(index.functions),
    }


def _arm_name(method: str) -> str:
    return "S23-D+" if method == "D+" else f"S23-{method}"
