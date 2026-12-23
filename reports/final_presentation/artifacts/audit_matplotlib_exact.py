"""Read-only exact replay for Matplotlib using the frozen index and Dense assets."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from scripts.s23.hybrid import HybridWeights, bm25_ranking, is_test_record, path_ranking, rrf, symbol_ranking
from scripts.s23.stage2_3_retrieval import dense_scores, function_dense, load_functions, local_path

ROOT = Path("/mnt/f/IR/IR")
HIST = ROOT / "results/repair/d_plus/dplus-20261217/runs/matplotlib__matplotlib-25775/S23-D+/initial/retrieval_d_plus.json"

def main():
    manifest = json.loads((ROOT / "datasets/stage2_2/dataset_manifest.json").read_text(encoding="utf-8"))
    case = next(row for row in manifest["cases"] if row["case_id"] == "matplotlib__matplotlib-25775")
    issue = local_path(case["issue_path"]).read_text(encoding="utf-8")
    records = load_functions(local_path(case["index_path"]))
    from sentence_transformers import SentenceTransformer
    model_path = str(local_path("/home/three/ir-work/models/SweRankEmbed-Small"))
    model = SentenceTransformer(model_path, trust_remote_code=True, device="cpu")
    model.max_seq_length = 256
    vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                          convert_to_numpy=True, show_progress_bar=False)[0]
    dense, dense_status = dense_scores(case, vector)
    dense_by_function = function_dense(records, dense)
    weights = HybridWeights()
    implementation = [record for record in records if not is_test_record(record)]
    rankings = {
        "bm25": bm25_ranking(issue, implementation),
        "dense": sorted(((key, value) for key, value in dense_by_function.items()
                         if key in {record.function_id for record in implementation}),
                        key=lambda item: (-item[1], item[0])),
        "symbol": symbol_ranking(issue, implementation),
        "path": path_ranking(issue, implementation),
        "test": [],
    }
    record_map = {record.function_id: record for record in implementation}
    # The frozen implementation derives graph seeds from top-10 BM25 + symbol.
    from scripts.s23.hybrid import graph_ranking
    seeds = [item for item, _ in rankings["bm25"][:10] + rankings["symbol"][:10]]
    rankings["graph"] = graph_ranking(seeds, implementation, hops=weights.graph_hops)
    # File candidate stage. A coarse prior is absent for Matplotlib.
    file_scores = {}
    for name, ranking in rankings.items():
        for rank, (item, _raw) in enumerate(ranking, 1):
            path = item if name == "path" else record_map[item].path
            file_scores[path] = file_scores.get(path, 0.0) + 0.25 / (60 + rank)
    file_order = sorted(file_scores.items(), key=lambda item: (-item[1], item[0]))
    file_top = [path for path, _ in file_order[:weights.file_candidates]]
    function_seed = [item for item, _ in rankings["symbol"][:weights.function_candidates]]
    function_seed += [item for item, _ in rankings["bm25"][:weights.function_candidates]]
    for fid in function_seed:
        path = record_map[fid].path
        if path not in file_top:
            file_top.append(path)
    file_top_set = set(file_top)
    eligible = [record for record in implementation if record.path in file_top_set]
    path_function_scores = [(record.function_id, score) for record in eligible
                            for path, score in rankings["path"] if path == record.path]
    rankings["path"] = path_function_scores
    fused = rrf([
        ("bm25", rankings["bm25"], weights.bm25),
        ("dense", rankings["dense"], weights.dense),
        ("symbol", rankings["symbol"], weights.symbol),
        ("path", rankings["path"], weights.path),
        ("graph", rankings["graph"], weights.graph),
        ("test", [], weights.test),
    ], k=weights.rrf_k, limit=weights.function_candidates)
    rank_maps = {name: {item: rank for rank, (item, _) in enumerate(values, 1)}
                 for name, values in rankings.items()}
    output = []
    historical = json.loads(HIST.read_text(encoding="utf-8"))
    for rank, (fid, base) in enumerate(fused[:10], 1):
        agreement = sum(fid in rank_maps[name]
                        for name in ("bm25", "dense", "symbol", "path", "graph"))
        score = base * (1 + weights.rerank * agreement / 6)
        components = {}
        for name in ("bm25", "dense", "symbol", "path", "graph"):
            signal_rank = rank_maps[name].get(fid)
            components[name] = {
                "rank": signal_rank,
                "rrf_addend": weights.__dict__[name] / (weights.rrf_k + signal_rank)
                if signal_rank else 0.0,
            }
        record = record_map[fid]
        output.append({
            "rank": rank, "function_id": fid, "qualified_name": record.qualified_name,
            "path": record.path, "historical_final_score": historical["functions"][rank - 1]["final_score"],
            "base_rrf": base, "agreement_actual": agreement,
            "computed_final_score": score, "delta": score - historical["functions"][rank - 1]["final_score"],
            "components": components,
        })
    json.dump({"audit_kind": "frozen pure retrieval replay", "dense_status": dense_status,
               "rows": output}, sys.stdout, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
