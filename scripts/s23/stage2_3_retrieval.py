"""Generate frozen Stage 2.3 file or function evidence from a public issue."""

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

from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import HybridWeights, bm25_ranking, hybrid_rank, path_ranking
from scripts.s23.render import (ContextLedger, LedgerItem, estimate_tokens,
                                render_evidence, render_repair_prompt)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def local_path(value: str | Path) -> Path:
    text = str(value)
    if text.startswith("/home/"):
        if Path("/home").exists():
            return Path(text)
        return Path(r"\\wsl.localhost\Ubuntu") / text.lstrip("/")
    if text.startswith("/mnt/f/"):
        return Path("F:/") / text[len("/mnt/f/"):]
    return Path(text)


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_functions(index: Path) -> list[FunctionRecord]:
    records = []
    for line in (index / "functions.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        row.pop("function_id", None)
        if row["kind"] in ("function", "method", "nested_function"):
            records.append(FunctionRecord(**row))
    if not records:
        raise RuntimeError(f"no callable records in {index}")
    return records


def dense_scores(case: dict, vector: np.ndarray) -> dict[str, float]:
    dense = local_path(case["dense_path"])
    ids_path = dense / "docs_ids.json" if dense.is_dir() else Path(
        "/home/three/ir-work/cache/swerank/docs_ids.json")
    matrix_path = dense / "docs_seq256_path1.npy" if dense.is_dir() else dense
    ids = read_json(ids_path)["ids"]
    matrix = np.load(matrix_path, mmap_mode="r")
    if len(ids) != matrix.shape[0]:
        raise RuntimeError(f"Dense ids/shape mismatch for {case['case_id']}")
    commit = case["base_commit"]
    eligible = []
    for row, doc_id in enumerate(ids):
        _repo, doc_commit, path = doc_id.split(":", 2)
        if commit.startswith(doc_commit) or doc_commit.startswith(commit[:8]):
            eligible.append((row, path))
    if not eligible:
        raise RuntimeError(f"no Dense rows for {case['case_id']} at {commit}")
    rows = np.fromiter((row for row, _path in eligible), dtype=np.int64)
    values = np.asarray(matrix[rows], dtype=np.float32) @ vector.astype(np.float32)
    output: dict[str, float] = {}
    for (_row, path), score in zip(eligible, values):
        output[path] = max(output.get(path, float("-inf")), float(score))
    return output


def function_dense(records: list[FunctionRecord],
                   dense: dict[str, float]) -> dict[str, float]:
    return {record.function_id: dense[record.path] - 0.0001 * max(
        0, record.end_line - record.start_line)
        for record in records if record.path in dense}


def file_evidence(records: list[FunctionRecord], query: str,
                  dense: dict[str, float], budget: int):
    by_path = defaultdict(list)
    for record in records:
        by_path[record.path].append(record)
    record_map = {record.function_id: record for record in records}
    lexical = bm25_ranking(query, records)
    path = path_ranking(query, records)
    scores: dict[str, float] = defaultdict(float)
    for rank, (function_id, _score) in enumerate(lexical, 1):
        scores[record_map[function_id].path] += 0.6 / (60 + rank)
    for rank, (candidate, _score) in enumerate(path, 1):
        scores[candidate] += 0.15 / (60 + rank)
    for rank, (candidate, _score) in enumerate(
            sorted(dense.items(), key=lambda item: (-item[1], item[0])), 1):
        scores[candidate] += 0.25 / (60 + rank)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:50]
    ledger = ContextLedger(attempt=1, token_budget=budget)
    blocks = []
    query_terms = set(query.lower().split())
    for path_value, score in ranked:
        members = sorted(
            by_path.get(path_value, []),
            key=lambda row: (-len(query_terms & set(row.code.lower().split())),
                             row.start_line),
        )
        snippets = "\n\n".join(
            f"# lines {row.start_line}-{row.end_line}\n{row.code[:1200]}"
            for row in members[:3]
        )
        block = f"### {path_value}\n- File-level RRF score: {score:.8f}\n"
        if snippets:
            block += "\u0060\u0060\u0060python\n" + snippets + "\n\u0060\u0060\u0060"
        tokens = estimate_tokens(block)
        retained = ledger.estimated_tokens + tokens <= budget
        key = f"file:{path_value}"
        ledger.items.append(LedgerItem(
            evidence_key=key, path=path_value, function_id=None,
            line_start=None, line_end=None, source="new",
            estimated_tokens=tokens, retained=retained,
            reason="fits context budget" if retained else "excluded by token budget",
        ))
        if retained:
            blocks.append(block)
            ledger.delivered_keys.append(key)
        else:
            ledger.omitted.append({"evidence_key": key, "estimated_tokens": tokens,
                                   "reason": "token_budget"})
    return "\n\n".join(blocks) or "(no evidence fits the configured context budget)", ledger, ranked


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--manifest", default="datasets/stage2_2/dataset_manifest.json")
    parser.add_argument("--method", choices=("file", "function"), default="function")
    parser.add_argument("--out", required=True)
    parser.add_argument("--budget", type=int, default=5000)
    parser.add_argument("--attempt", type=int, default=1)
    args = parser.parse_args()
    manifest = read_json(ROOT / args.manifest)
    case = next(row for row in manifest["cases"] if row["case_id"] == args.case_id)
    issue = local_path(case["issue_path"]).read_text(encoding="utf-8")
    index = local_path(case["index_path"])
    records = load_functions(index)
    started = time.time()
    os.environ.pop("PYTHONPATH", None)
    from sentence_transformers import SentenceTransformer
    model_path = str(local_path("/home/three/ir-work/models/SweRankEmbed-Small"))
    model = SentenceTransformer(model_path, trust_remote_code=True, device="cpu")
    model.max_seq_length = 256
    vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                          convert_to_numpy=True, show_progress_bar=False)[0]
    dense = dense_scores(case, vector)
    if args.method == "file":
        evidence, ledger, ranked_files = file_evidence(records, issue, dense, args.budget)
        functions = []
        metadata = {"method": "file_rrf"}
    else:
        functions, metadata = hybrid_rank(
            issue, records, dense_scores=function_dense(records, dense),
            weights=HybridWeights())
        evidence, ledger = render_evidence(
            functions, budget=args.budget, attempt=args.attempt)
        ranked_files = [(item.path, item.final_score) for item in functions]
    prompt = render_repair_prompt(issue, evidence, None, evidence_mode="ir")
    delivered = set(ledger.delivered_keys)
    payload = {
        "schema_version": 1, "qid": args.case_id, "method": args.method,
        "issue_sha256": hashlib.sha256(issue.encode()).hexdigest(),
        "prompt": prompt, "context_ledger": ledger.to_dict(),
        "functions": [item.to_dict() for item in functions],
        "ranked_files": [{"rank": rank, "path": path, "score": score}
                         for rank, (path, score) in enumerate(ranked_files, 1)],
        "delivered_evidence": [item.to_dict() for item in functions
                               if item.function_id in delivered],
        "metadata": metadata,
        "provenance": {
            "manifest_sha256": sha256(ROOT / args.manifest),
            "function_index_sha256": sha256(index / "functions.jsonl"),
            "dense_matrix_sha256": sha256(
                local_path(case["dense_path"]) / "docs_seq256_path1.npy"
                if local_path(case["dense_path"]).is_dir()
                else local_path(case["dense_path"])),
            "model": model_path, "sequence_length": 256,
        },
        "timing": {"total_seconds": round(time.time() - started, 3)},
    }
    out = ROOT / args.out
    write_json(out / "retrieval.json", payload)
    (out / "prompt.md").write_text(prompt, encoding="utf-8")
    print(json.dumps({"qid": args.case_id, "method": args.method,
                      "delivered": len(ledger.delivered_keys),
                      "estimated_tokens": ledger.estimated_tokens,
                      "seconds": payload["timing"]["total_seconds"]}))


if __name__ == "__main__":
    main()
