"""Read-only recovery of Matplotlib coarse file ranking for the frozen D+ run."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

from scripts.s23.hybrid import bm25_ranking, is_test_record, path_ranking
from scripts.s23.stage2_3_retrieval import (
    dense_scores, function_dense, load_functions, local_path,
)

ROOT = Path("/mnt/f/IR/IR")
CASE_ID = "matplotlib__matplotlib-25775"

def main():
    manifest = json.loads((ROOT / "datasets/stage2_2/dataset_manifest.json").read_text(encoding="utf-8"))
    case = next(row for row in manifest["cases"] if row["case_id"] == CASE_ID)
    issue = local_path(case["issue_path"]).read_text(encoding="utf-8")
    records = load_functions(local_path(case["index_path"]))
    from sentence_transformers import SentenceTransformer
    model_path = str(local_path("/home/three/ir-work/models/SweRankEmbed-Small"))
    model = SentenceTransformer(model_path, trust_remote_code=True, device="cpu")
    model.max_seq_length = 256
    vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                          convert_to_numpy=True, show_progress_bar=False)[0]
    dense, dense_status = dense_scores(case, vector)
    implementation = [record for record in records if not is_test_record(record)]
    dense = {path: score for path, score in dense.items()
             if path in {record.path for record in implementation}}
    bm25 = bm25_ranking(issue, implementation)
    paths = path_ranking(issue, implementation)
    dense_order = sorted(dense.items(), key=lambda item: (-item[1], item[0]))
    record_map = {record.function_id: record for record in implementation}
    scores = {}
    for name, ranking in (("bm25", bm25), ("path", paths), ("dense", dense_order)):
        for rank, (item, raw) in enumerate(ranking, 1):
            path = item if name in ("path", "dense") else record_map[item].path
            scores[path] = scores.get(path, 0.0) + 0.25 / (60 + rank)
    fused = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    file_order = sorted(fused, key=lambda item: (fused.index(item) + 1 - 0.35 * scores.get(item[0], 0.0), item[0]))
    top = file_order[:50]
    priority = []
    file_bm25_order = []
    for function_id, _ in bm25:
        path = record_map[function_id].path
        if path not in file_bm25_order:
            file_bm25_order.append(path)
    for values in (file_bm25_order[:10], [path for path, _ in paths[:10]],
                   [path for path, _ in dense_order[:10]]):
        for path in values:
            if path not in priority:
                priority.append(path)
    file_scores = dict(fused)
    ranked = [(path, file_scores.get(path, 0.0)) for path in priority]
    ranked += [(path, score) for path, score in fused if path not in set(priority)]
    payload = {
        "audit_kind": "reconstructed coarse file ranking from frozen D+ source, index and Dense assets",
        "dense_status": dense_status,
        "fused_file_ranking": [{"rank": rank, "path": path, "score": score}
                               for rank, (path, score) in enumerate(fused, 1)],
        "priority_paths": priority,
        "ranked_files": [{"rank": rank, "path": path, "score": score}
                         for rank, (path, score) in enumerate(ranked, 1)],
    }
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
