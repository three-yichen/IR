"""Evaluate Stage 2.3 retrieval on the fixed development split."""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.s23.audit_gold_localization import localize, patch_hunks
from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import HybridWeights, bm25_ranking, hybrid_rank, is_test_record
from scripts.s23.render import render_evidence


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def manifest_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def local_path(value: str | Path) -> Path:
    text = str(value)
    if text.startswith("/home/"):
        return Path(text)
    if text.startswith("/mnt/f/"):
        return Path("/mnt/f") / text[len("/mnt/f/"):]
    return Path(text)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def load_functions(index: Path) -> list[FunctionRecord]:
    records = []
    for line in (index / "functions.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        row.pop("function_id", None)
        if row["kind"] in {"function", "method", "nested_function"}:
            records.append(FunctionRecord(**row))
    return records


def dense_store(case: dict) -> tuple[Path, list[str], np.ndarray]:
    dense = local_path(case["dense_path"])
    if dense.is_dir():
        ids_path, matrix_path = dense / "docs_ids.json", dense / "docs_seq256_path1.npy"
    else:
        shared = Path("/home/three/ir-work/cache/swerank")
        ids_path, matrix_path = shared / "docs_ids.json", dense
    if not ids_path.is_file() or not matrix_path.is_file():
        raise FileNotFoundError(f"Dense cache missing: {ids_path}, {matrix_path}")
    return ids_path, read_json(ids_path)["ids"], np.load(matrix_path, mmap_mode="r")


def file_dense_scores(case: dict, vector: np.ndarray) -> dict[str, float]:
    _ids_path, ids, matrix = dense_store(case)
    commit = case["base_commit"]
    rows = []
    paths = []
    for row, doc_id in enumerate(ids):
        _repo, doc_commit, path = doc_id.split(":", 2)
        if commit.startswith(doc_commit) or doc_commit.startswith(commit[:8]):
            rows.append(row)
            paths.append(path)
    if not rows:
        # Historical cases can lack version-scoped Dense rows. Their frozen
        # repair path degrades explicitly to lexical/symbol/path signals.
        return {}
    values = np.asarray(matrix[np.asarray(rows, dtype=np.int64)], dtype=np.float32)
    values = values @ vector.astype(np.float32)
    scores: dict[str, float] = {}
    for path, score in zip(paths, values):
        scores[path] = max(scores.get(path, float("-inf")), float(score))
    return scores


def function_dense_scores(records: list[FunctionRecord],
                          files: dict[str, float]) -> dict[str, float]:
    return {
        record.function_id: files[record.path]
        - 0.0001 * max(0, record.end_line - record.start_line)
        for record in records if record.path in files
    }


def first_rank(keys: list[str], targets: set[str]) -> int | None:
    for rank, key in enumerate(keys, 1):
        if key in targets:
            return rank
    return None


def recall_at(rank: int | None, k: int) -> float:
    return 1.0 if rank is not None and rank <= k else 0.0


def reciprocal_rank(rank: int | None) -> float:
    return 1.0 / rank if rank else 0.0


def score_case(case: dict, weights: HybridWeights, budget: int,
               model: object | None) -> dict:
    issue = local_path(case["issue_path"]).read_text(encoding="utf-8")
    index = manifest_path(case["index_path"])
    records = load_functions(index)
    gold = read_json(local_path(case["gold_path"]))
    hunks = patch_hunks(gold["patch"])
    localization = localize(
        [row.to_dict() for row in records], hunks, local_path(case["source_tree"]))
    gold_files = set(hunks)
    gold_functions = {
        key for hit in localization["hits"] for key in hit["function_ids"]
    }
    implementations = [record for record in records if not is_test_record(record)]
    record_by_id = {record.function_id: record for record in implementations}
    if model is None:
        dense = {}
    else:
        vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                              convert_to_numpy=True, show_progress_bar=False)[0]
        dense = file_dense_scores(case, vector)
    ranked, metadata = hybrid_rank(
        issue, records, dense_scores=function_dense_scores(records, dense),
        weights=weights)
    lexical_by_path = {}
    for function_id, score in bm25_ranking(issue, implementations):
        path = record_by_id[function_id].path
        lexical_by_path[path] = max(lexical_by_path.get(path, 0.0), score)
    file_bm25 = sorted(lexical_by_path.items(), key=lambda item: (-item[1], item[0]))
    independent_file_keys = []
    for key in ([path for path, _score in file_bm25]
                + [path for path, _score in sorted(
                    dense.items(), key=lambda item: (-item[1], item[0]))]):
        if key not in independent_file_keys:
            independent_file_keys.append(key)
    function_file_keys = []
    for item in ranked:
        if item.evidence_kind == "function" and item.path not in function_file_keys:
            function_file_keys.append(item.path)
    hybrid_file_keys = []
    for key in function_file_keys + independent_file_keys:
        if key not in hybrid_file_keys:
            hybrid_file_keys.append(key)
    evidence, ledger = render_evidence(ranked, budget=budget, attempt=1)
    file_keys = []
    for item in ranked:
        if item.evidence_kind == "function" and item.path not in file_keys:
            file_keys.append(item.path)
    function_keys = [item.function_id for item in ranked if item.function_id]
    file_rank = first_rank(file_keys, gold_files)
    independent_file_rank = first_rank(independent_file_keys, gold_files)
    hybrid_file_rank = first_rank(hybrid_file_keys, gold_files)
    function_rank = first_rank(function_keys, gold_functions)
    delivered = set(ledger.delivered_keys)
    delivered_files = {item.path for item in ranked
                       if item.function_id in delivered}
    delivered_functions = {item.function_id for item in ranked
                           if item.function_id in delivered
                           and item.evidence_kind == "function"}
    return {
        "case_id": case["case_id"],
        "group": case["group"],
        "gold_files": sorted(gold_files),
        "gold_functions": sorted(gold_functions),
        "localization_status": localization["status"],
        "dense_status": ("no_version_scoped_rows" if model is not None and not dense
                         else "disabled" if model is None else "available"),
        "file_rank": file_rank,
        "independent_file_rank": independent_file_rank,
        "hybrid_file_rank": hybrid_file_rank,
        "function_rank": function_rank,
        "file_recall_1": recall_at(hybrid_file_rank, 1),
        "file_recall_5": recall_at(hybrid_file_rank, 5),
        "file_recall_10": recall_at(hybrid_file_rank, 10),
        "function_recall_1": recall_at(function_rank, 1),
        "function_recall_5": recall_at(function_rank, 5),
        "function_recall_10": recall_at(function_rank, 10),
        "file_mrr": reciprocal_rank(hybrid_file_rank),
        "function_mrr": reciprocal_rank(function_rank),
        "gold_files_delivered": len(gold_files & delivered_files),
        "gold_file_delivery_rate": (
            len(gold_files & delivered_files) / len(gold_files) if gold_files else 0.0),
        "gold_functions_delivered": len(gold_functions & delivered_functions),
        "gold_function_delivery_rate": (
            len(gold_functions & delivered_functions) / len(gold_functions)
            if gold_functions else 0.0),
        "delivered": len(delivered),
        "estimated_tokens": ledger.estimated_tokens,
        "evidence_text": evidence,
        "ranked_functions": [item.to_dict() for item in ranked],
        "metadata": metadata,
    }


def summarize(rows: list[dict]) -> dict:
    keys = ["file_recall_1", "file_recall_5", "file_recall_10", "file_mrr",
            "function_recall_1", "function_recall_5", "function_recall_10",
            "function_mrr", "gold_file_delivery_rate",
            "gold_function_delivery_rate", "estimated_tokens"]
    return {
        "cases": len(rows),
        **{key: round(sum(row[key] for row in rows) / len(rows), 6)
           for key in keys},
        "file_localized": sum(row["hybrid_file_rank"] is not None for row in rows),
        "function_localized": sum(row["function_rank"] is not None for row in rows),
        "mean_file_candidates": round(sum(row["file_rank"] or 999 for row in rows) / len(rows), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", default="datasets/stage2_2/development/manifest.json")
    parser.add_argument("--out", default="results/stage2_3/dev_retrieval")
    parser.add_argument("--budget", type=int, default=5000)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--qids", nargs="*")
    parser.add_argument("--groups", nargs="*")
    parser.add_argument("--no-dense", action="store_true")
    args = parser.parse_args()
    manifest = read_json(ROOT / args.manifest)
    cases = manifest["cases"]
    if args.qids:
        wanted = set(args.qids)
        cases = [case for case in cases if case["case_id"] in wanted]
    if args.groups:
        wanted = set(args.groups)
        cases = [case for case in cases if case["group"] in wanted]
    if args.limit:
        cases = cases[:args.limit]
    cases = [case for case in cases if manifest_path(case["index_path"]).is_dir()
             and (args.no_dense or local_path(case["dense_path"]).exists())]
    os.environ.pop("PYTHONPATH", None)
    model = None
    if not args.no_dense:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(
            "/home/three/ir-work/models/SweRankEmbed-Small",
            trust_remote_code=True, device="cpu")
        model.max_seq_length = 256
    started = time.time()
    rows = [score_case(case, HybridWeights(), args.budget, model) for case in cases]
    summary = summarize(rows)
    payload = {"cases": rows, "summary": summary,
               "weights": asdict(HybridWeights()),
               "seconds": round(time.time() - started, 3)}
    write_json(ROOT / args.out / "evaluation.json", payload)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
