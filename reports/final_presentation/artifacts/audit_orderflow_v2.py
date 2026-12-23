"""Read-only decomposition of frozen OrderFlow retrieval; never invokes Codex."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from codeir import search as search_mod
from codeir.indexing import IndexManager
from codeir.projects import ProjectRegistry
from scripts.s23 import hybrid

ROOT = Path("/mnt/f/IR/IR")
JOB = Path("/home/three/.codeir/jobs/d76d061531bb402fbca2f16c574b849e")

def capture_score(query, records, *, dense_scores=None, weights=None,
                  coarse_file_ranking=None):
    calls = []
    original_rrf = hybrid.rrf
    def recording_rrf(lists, *, k=60, limit=None):
        result = original_rrf(lists, k=k, limit=limit)
        calls.append({
            "k": k, "limit": limit,
            "lists": [{"name": name, "weight": weight, "length": len(values),
                       "head": [{"id": item, "raw_score": raw}
                                for item, raw in values[:60]]}
                      for name, values, weight in lists],
            "fused": [{"id": item, "score": score}
                      for item, score in result[:60]],
        })
        return result
    hybrid.rrf = recording_rrf
    try:
        output, metadata = hybrid.hybrid_rank(
            query, records, dense_scores=dense_scores, weights=weights,
            coarse_file_ranking=coarse_file_ranking,
        )
    finally:
        hybrid.rrf = original_rrf
    return output, metadata, calls

def decompose(output, metadata, calls, top_k):
    function_calls = [call for call in calls
                      if [entry["name"] for entry in call["lists"]] ==
                      ["bm25", "dense", "symbol", "path", "graph", "test"]]
    if len(function_calls) != 1:
        raise RuntimeError(f"expected one function fusion, got {len(function_calls)}")
    fusion = function_calls[0]
    rank_maps = {entry["name"]: {item["id"]: rank
                                for rank, item in enumerate(entry["head"], 1)}
                 for entry in fusion["lists"]}
    weight_map = {entry["name"]: entry["weight"] for entry in fusion["lists"]}
    coarse_values = [item.rsplit(":", 1)[0] for item in (metadata.get("coarse_file_order") or [])]
    coarse_map = {path: rank for rank, path in enumerate(coarse_values, 1)}
    coarse_size = len(coarse_values)
    rows = []
    for rank, item in enumerate(output[:top_k], 1):
        function_id = item.function_id
        components = {}
        for name in ("bm25", "dense", "symbol", "path", "graph", "test"):
            signal_rank = rank_maps[name].get(function_id)
            weight = weight_map[name]
            components[name] = {
                "rank": signal_rank, "weight": weight,
                "rrf_addend": weight / (fusion["k"] + signal_rank)
                if signal_rank else 0.0,
            }
        base = sum(value["rrf_addend"] for value in components.values())
        agreement = sum(function_id in rank_maps[name]
                        for name in ("bm25", "dense", "symbol", "path", "graph", "test"))
        rerank_factor = 1.0 + 0.05 * agreement / 6
        coarse_rank = coarse_map.get(item.path)
        # Frozen hybrid_rank retains the function-id sequence as coarse ranking.
        coarse_factor = 1.0 + 0.15 / (60 + coarse_size + 1)
        computed = base * rerank_factor * coarse_factor
        rows.append({
            "rank": rank, "path": item.path, "function_id": function_id,
            "qualified_name": item.qualified_name,
            "historical_final_score": item.final_score,
            "signals": item.signals, "historical_ranks": item.ranks,
            "components": components, "base_rrf": base,
            "agreement_actual": agreement, "rerank_factor": rerank_factor,
            "coarse_file_rank": coarse_rank,
            "coarse_file_factor": coarse_factor, "reported_file_factor": (1.0 + 0.15 / (60 + coarse_rank) if coarse_rank is not None else 1.0),
            "computed_final_score": computed,
            "delta": computed - item.final_score,
        })
    return {"function_fusion": fusion, "weights": weight_map,
            "coarse_file_order": coarse_values, "rows": rows}

def main():
    projects = ProjectRegistry(ROOT / ".scratch/codeir-final-repro/projects")
    record = projects.register(str(ROOT / "test_cases/codeir_orderflow_demo/repository"))
    manager = IndexManager(projects=projects, data_dir=Path("/home/three/.codeir/indexes"))
    revision = manager.registry.repository(record["project_id"]).resolve(
        "HEAD", include_worktree_fingerprint=False)
    index_id = manager.index_id(record["project_id"], revision)
    loaded = manager.load(record["project_id"], index_id)
    task = json.loads((JOB / "task.json").read_text(encoding="utf-8"))
    query = task["request"]["issue"]

    file_calls = []
    original_rrf = hybrid.rrf
    def file_recording_rrf(lists, *, k=60, limit=None):
        result = original_rrf(lists, k=k, limit=limit)
        file_calls.append({
            "k": k, "limit": limit,
            "lists": [{"name": name, "weight": weight, "length": len(values),
                       "head": [{"id": item, "raw_score": raw}
                                for item, raw in values[:60]]}
                      for name, values, weight in lists],
            "fused": [{"id": item, "score": score} for item, score in result],
        })
        return result
    hybrid.rrf = file_recording_rrf
    try:
        result = search_mod.search(loaded, query, method="D+", top_k=10)
    finally:
        hybrid.rrf = original_rrf
    if len(file_calls) != 1:
        raise RuntimeError(f"expected one coarse file fusion, got {len(file_calls)}")

    from scripts.s23.code_index import FunctionRecord
    records = [FunctionRecord(**{key: row.get(key)
                                 for key in FunctionRecord.__dataclass_fields__})
               for row in loaded.functions]
    dense_scores = {}
    if loaded.dense_functions:
        lookup = {fid: i for i, fid in enumerate(loaded.dense_functions)}
        qvec = search_mod._query_vector(
            query, (loaded.manifest.get("dense") or {}).get("model"))
        values = search_mod._cosine(loaded.dense_function_vectors, qvec)
        dense_scores = {fid: float(values[lookup[fid]])
                        for fid in loaded.function_map if fid in lookup}
    route = result["routing"]
    weights = hybrid.HybridWeights(
        bm25=0.60 * route["w_bm25"], dense=0.50 * route["w_dense"],
        symbol=0.20, path=0.10, graph=0.10, test=0.02,
        rerank=0.05, graph_hops=1)
    coarse = [(item["id"], item["score"]) for item in file_calls[0]["fused"]]
    output, metadata, calls = capture_score(
        query, records, dense_scores=dense_scores, weights=weights,
        coarse_file_ranking=coarse)
    metadata["coarse_file_order"] = [item["id"] for item in file_calls[0]["fused"]]
    payload = {
        "audit_kind": "frozen pure retrieval replay; no Codex or repair invocation",
        "query": query, "index_id": index_id, "scope": result["scope"],
        "routing": result["routing"], "signals": result["signals"],
        "metadata": result["function_metadata"],
        "coarse_file_fusion": file_calls[0], "files": result["files"],
        "functions": result["functions"],
        "decomposition": decompose(output, metadata, calls, 10),
    }
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
