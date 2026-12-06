"""Produce reproducible file/function evidence for one Stage 2.3 case."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.s23.code_index import FunctionRecord  # noqa: E402
from scripts.s23.hybrid import HybridWeights, hybrid_rank  # noqa: E402


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    os.replace(temporary, path)


def load_functions(path: Path) -> list[FunctionRecord]:
    rows = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        row.pop("function_id", None)
        rows.append(FunctionRecord(**row))
    callable_rows = [row for row in rows if row.kind in ("function", "method", "nested_function")]
    if not callable_rows:
        raise RuntimeError(f"function index has no callable records: {path}")
    return callable_rows


def file_dense_scores(work: Path, qid: str, query_vector: np.ndarray) -> dict[str, float]:
    dense = work / "dense" / qid
    ids = json.loads((dense / "docs_ids.json").read_text())["ids"]
    matrix = np.load(dense / "docs_seq256_path1.npy", mmap_mode="r")
    if len(ids) == 0 or matrix.ndim != 2 or matrix.shape[0] != len(ids):
        raise RuntimeError(f"invalid Dense cache for {qid}: ids={len(ids)} shape={matrix.shape}")
    scores = np.asarray(matrix, dtype=np.float32) @ query_vector.astype(np.float32)
    output = {}
    for doc_id, score in zip(ids, scores):
        _repo, _commit, path = doc_id.split(":", 2)
        output[path] = max(output.get(path, float("-inf")), float(score))
    return output


def retrieval_smoke(result: dict, gold_files: list[str]) -> dict:
    """Check ranking, Gold placement, and actual prompt delivery independently."""
    files = result.get("files") or []
    functions = result.get("functions") or []
    ledger = result.get("context_ledger") or {}
    delivered = set(ledger.get("delivered_keys") or [])
    prompt = result.get("prompt") or ""
    file_ranks = {item.get("path"): item.get("rank") for item in files}
    delivered_paths = {item.get("path") for item in functions
                       if item.get("function_id") in delivered}
    delivered_functions = {item.get("function_id") for item in functions
                           if item.get("function_id") in delivered}
    gold_file_hits = {path: file_ranks.get(path) for path in gold_files
                      if path in file_ranks}
    gold_delivered = sorted(set(gold_files) & delivered_paths)
    injected = bool(
        delivered and prompt
        and "## File + function + relationship evidence" in prompt
        and all("### " + path in prompt for path in gold_delivered)
    )
    return {
        "status": "PASS" if files and functions and delivered and injected else "FAIL",
        "gold_file_ranks": gold_file_hits,
        "gold_files_ranked": len(gold_file_hits),
        "gold_files_delivered": gold_delivered,
        "gold_delivery_rate": round(len(gold_delivered) / len(gold_files), 6)
        if gold_files else 0.0,
        "delivered_functions": len(delivered_functions),
        "delivered_paths": len(delivered_paths),
        "prompt_contains_evidence": "## File + function + relationship evidence" in prompt,
        "evidence_injected": injected,
    }


def function_dense_scores(records: list[FunctionRecord], scores: dict[str, float]) -> dict[str, float]:
    """Assign a file score to its functions with a conservative length penalty."""
    return {record.function_id: scores.get(record.path, -1.0)
            - 0.0001 * max(0, record.end_line - record.start_line)
            for record in records}


def file_rank(records: list[FunctionRecord], scores: dict[str, float]) -> list[tuple[str, float]]:
    paths = {record.path for record in records}
    return sorted(((path, scores.get(path, float("-inf"))) for path in paths),
                  key=lambda item: (-item[1], item[0]))


def file_level_rank(records: list[FunctionRecord], query: str,
                    dense: dict[str, float]) -> list[dict]:
    from scripts.s23.hybrid import bm25_ranking, path_ranking, rrf
    by_path = defaultdict(list)
    for record in records:
        by_path[record.path].append(record.function_id)
    function_paths = {function_id: path for path, ids in by_path.items()
                      for function_id in ids}
    function_bm25 = bm25_ranking(query, records)
    path_scores = path_ranking(query, records)
    file_bm25 = []
    scores_by_path = defaultdict(list)
    for key, score in function_bm25:
        scores_by_path[function_paths[key]].append(score)
    for path in by_path:
        values = scores_by_path.get(path, [])
        if values:
            file_bm25.append((path, max(values)))
    file_bm25.sort(key=lambda item: (-item[1], item[0]))
    file_dense = sorted(dense.items(), key=lambda item: (-item[1], item[0]))
    fused = rrf([("bm25", file_bm25, 0.80), ("dense", file_dense, 0.15),
                 ("path", path_scores, 0.05)], limit=100)
    return [{"rank": index, "path": path, "score": score}
            for index, (path, score) in enumerate(fused, 1)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", required=True)
    ap.add_argument("--work-root", default="/home/three/ir-work/s23")
    ap.add_argument("--model", default="/home/three/ir-work/models/SweRankEmbed-Small")
    ap.add_argument("--out", default=None)
    ap.add_argument("--budget", type=int, default=8000)
    args = ap.parse_args()
    work = Path(args.work_root)
    out = Path(args.out) if args.out else work / "retrieval" / args.qid
    issue = (work / "issues" / f"{args.qid}.md").read_text()
    functions_path = work / "indexes" / args.qid / "functions.jsonl"
    records = load_functions(functions_path)
    os.environ.pop("PYTHONPATH", None)
    from sentence_transformers import SentenceTransformer
    from scripts.s23.render import render_evidence, render_repair_prompt

    started = time.time()
    model_started = time.time()
    model = SentenceTransformer(args.model, trust_remote_code=True, device="cpu")
    model.max_seq_length = 256
    model.eval()
    query_vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                                convert_to_numpy=True, show_progress_bar=False)[0]
    dense_started = time.time()
    dense = file_dense_scores(work, args.qid, query_vector)
    rank_started = time.time()
    function_records, metadata = hybrid_rank(
        issue, records, dense_scores=function_dense_scores(records, dense),
        weights=HybridWeights())
    evidence, ledger = render_evidence(function_records, budget=args.budget, attempt=1)
    prompt = render_repair_prompt(issue, evidence, None, evidence_mode="ir")
    functions = [item.to_dict() for item in function_records]
    files = file_level_rank(records, issue, dense)
    delivered_set = set(ledger.delivered_keys)
    evidence_by_id = {item.function_id: item for item in function_records}
    delivered = [evidence_by_id[key].to_dict() for key in ledger.delivered_keys
                 if key in evidence_by_id]
    result = {
        "schema_version": 1, "qid": args.qid, "repo": records[0].repo,
        "commit": records[0].commit, "query_sha256": hashlib.sha256(issue.encode()).hexdigest(),
        "functions": functions, "files": files,
        "delivered_evidence": delivered, "metadata": metadata,
        "prompt": prompt, "context_ledger": ledger.to_dict(),
        "provenance": {"function_index_sha256": sha256(functions_path),
                       "dense_matrix_sha256": sha256(work / "dense" / args.qid /
                                                    "docs_seq256_path1.npy"),
                       "dense_ids_sha256": sha256(work / "dense" / args.qid /
                                                 "docs_ids.json"),
                       "model": args.model, "sequence_length": 256,
                       "weights": HybridWeights().to_dict()},
        "timing": {"model_load_seconds": round(dense_started - model_started, 3),
                   "dense_seconds": round(rank_started - dense_started, 3),
                   "rank_and_render_seconds": round(time.time() - rank_started, 3),
                   "total_seconds": round(time.time() - started, 3)},
    }
    gold = json.loads((work / "gold" / f"{args.qid}.json").read_text())
    result["smoke"] = retrieval_smoke(result, gold["gold_files"])
    write_json(out / "retrieval.json", result)
    (out / "prompt.md").write_text(prompt)
    print(json.dumps({"qid": args.qid, "files": len(files),
                      "functions": len(functions),
                      "delivered": len(ledger.delivered_keys),
                      "estimated_tokens": ledger.estimated_tokens}, indent=2))


if __name__ == "__main__":
    main()
