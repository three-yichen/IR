"""Generate frozen Stage 2.3 file or function evidence from a public issue."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import (HybridWeights, bm25_ranking, hybrid_rank,
                                is_test_record, path_ranking, rrf)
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


def primary_function_keys(records: list) -> set[str]:
    """Pin the best function from each file before lower-ranked snippets."""
    keys: set[str] = set()
    seen_paths: set[str] = set()
    for item in sorted(records, key=lambda row: -row.final_score):
        if item.evidence_kind != "function" or item.path in seen_paths:
            continue
        seen_paths.add(item.path)
        if item.function_id:
            keys.add(item.function_id)
    return keys


def dense_scores(case: dict, vector: np.ndarray) -> tuple[dict[str, float], str | None]:
    dense = local_path(case["dense_path"])
    ids_path = (dense / "docs_ids.json" if dense.is_dir() else Path(
        "/home/three/ir-work/cache/swerank/docs_ids.json"))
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
        # Historical Stage 2.1 assets may lack version-scoped Dense vectors.
        # This degrades only the semantic signal; lexical, symbol and path
        # retrieval remain available and the missing signal is recorded below.
        return {}, "no_version_scoped_dense_rows"
    rows = np.fromiter((row for row, _path in eligible), dtype=np.int64)
    values = np.asarray(matrix[rows], dtype=np.float32) @ vector.astype(np.float32)
    output: dict[str, float] = {}
    for (_row, path), score in zip(eligible, values):
        output[path] = max(output.get(path, float("-inf")), float(score))
    return output, None


def function_dense(records: list[FunctionRecord],
                   dense: dict[str, float]) -> dict[str, float]:
    return {record.function_id: dense[record.path] - 0.0001 * max(
        0, record.end_line - record.start_line)
        for record in records if record.path in dense}


def failure_path_hints(query: str, records: list[FunctionRecord]) -> list[tuple[str, float]]:
    """Rank repository files named by public traceback paths in the query.

    This signal uses only issue text. It is especially important for user reports
    whose traceback points into an installed-package prefix such as
    ``site-packages/xarray/core/common.py``: the matching repository suffix is a
    direct path anchor and should survive unrelated prose.
    """
    known = {record.path for record in records}
    scores: dict[str, float] = {}
    for raw in re.findall(r"[\w./\\-]+\.py", query):
        normalized = raw.replace("\\", "/")
        matches = [path for path in known
                   if normalized == path or normalized.endswith("/" + path)]
        if not matches and "/site-packages/" in normalized:
            package_path = normalized.split("/site-packages/", 1)[1]
            matches = [path for path in known
                       if path == package_path or path.endswith("/" + package_path)]
        if len(matches) == 1:
            scores[matches[0]] = scores.get(matches[0], 0.0) + 3.0
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def file_evidence(records: list[FunctionRecord], query: str,
                  dense: dict[str, float], budget: int):
    # The file-level IR arm must retrieve implementation code. Public test files
    # are useful as a separate signal, but their fixtures must not consume the
    # small context budget ahead of the implementation that Codex may edit.
    implementation_records = [record for record in records
                              if not is_test_record(record)]
    by_path = defaultdict(list)
    for record in implementation_records:
        by_path[record.path].append(record)
    record_map = {record.function_id: record for record in implementation_records}
    lexical = bm25_ranking(query, implementation_records)
    path_heads = path_ranking(query, implementation_records)
    implementation_paths = set(by_path)
    implementation_dense = {candidate: score for candidate, score in dense.items()
                            if candidate in implementation_paths}
    scores: dict[str, float] = defaultdict(float)
    for rank, (function_id, _score) in enumerate(lexical, 1):
        scores[record_map[function_id].path] += 0.8 / (60 + rank)
    for rank, (candidate, _score) in enumerate(path_heads, 1):
        scores[candidate] += 0.05 / (60 + rank)
    for rank, (candidate, _score) in enumerate(
            sorted(implementation_dense.items(), key=lambda item: (-item[1], item[0])), 1):
        scores[candidate] += 0.15 / (60 + rank)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:50]
    # Keep independent lexical and semantic heads. A correct file can be
    # displaced from a narrow fused list by many partially matching files; these
    # tails remain available to the coarse-to-fine function stage without Gold.
    dense_order = sorted(implementation_dense.items(),
                         key=lambda item: (-item[1], item[0]))[:50]
    lexical_by_path: dict[str, float] = {}
    for function_id, score in lexical:
        lexical_path = record_map[function_id].path
        lexical_by_path[lexical_path] = max(
            lexical_by_path.get(lexical_path, 0.0), score)
    lexical_order = sorted(lexical_by_path.items(),
                           key=lambda item: (-item[1], item[0]))[:50]
    seen = {path for path, _score in ranked}
    for path, _score in dense_order + lexical_order:
        if path not in seen:
            ranked.append((path, 0.0))
            seen.add(path)
    # Preserve independent lexical, semantic and path frontiers before packing.
    # A narrow fused list can otherwise hide a useful file that was strong in
    # only one retrieval signal.
    file_bm25_order = []
    for function_id, _score in lexical:
        path_value = record_map[function_id].path
        if path_value not in file_bm25_order:
            file_bm25_order.append(path_value)
    priority = []
    path_order = [path_value for path_value, _score in path_heads[:10]]
    dense_order_priority = [candidate for candidate, _score in
                            sorted(implementation_dense.items(),
                                   key=lambda item: (-item[1], item[0]))[:10]]
    for values in (file_bm25_order[:10], path_order, dense_order_priority):
        for path_value in values:
            if path_value not in priority:
                priority.append(path_value)
    ranked_by_path = dict(ranked)
    # Path-only heads may name a file with no lexical or semantic contribution;
    # such a file has fused score zero and still belongs in the coarse frontier.
    ranked = [(path_value, ranked_by_path.get(path_value, 0.0))
              for path_value in priority]
    ranked += [(path_value, score) for path_value, score in ranked_by_path.items()
               if path_value not in set(priority)]
    ledger = ContextLedger(attempt=1, token_budget=budget)
    blocks = []
    query_terms = set(query.lower().split())
    for path_value, score in ranked:
        members = sorted(
            by_path.get(path_value, []),
            key=lambda row: (-len(query_terms & set(row.code.lower().split())),
                             row.start_line),
        )
        # File-level evidence is a coarse pointer. Keep two compact callable
        # snippets so the head can expose several files rather than spending the
        # whole budget on a single long module.
        snippets = "\n\n".join(
            f"# lines {row.start_line}-{row.end_line}\n{row.code[:600]}"
            for row in members[:2]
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


def file_context_rows(records: list[FunctionRecord],
                      ranked_files: list[tuple[str, float]],
                      max_files: int = 10) -> list[dict]:
    """Build the file-level context used by the S23-G ablation.

    The normal function arm delivers a small, optimized evidence pack. The
    no-context-optimization arm deliberately retains ranked file context so the
    two arms measure the value of function-level packing rather than receiving
    the same prompt under different labels.
    """
    by_path: dict[str, list[FunctionRecord]] = defaultdict(list)
    for record in records:
        by_path[record.path].append(record)
    rows = []
    unique_files = list(dict.fromkeys(path for path, _score in ranked_files))
    for rank, path in enumerate(unique_files[:max_files], 1):
        score = next(score for candidate, score in ranked_files if candidate == path)
        members = sorted(by_path.get(path, []), key=lambda row: row.start_line)
        snippet = "\n\n".join(
            f"# lines {row.start_line}-{row.end_line}\n{row.code[:1200]}"
            for row in members[:3]
        )
        rows.append({"rank": rank, "path": path, "score": score,
                     "snippet": snippet})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--query-file", default=None,
                        help="optional targeted query for a supplemental round")
    parser.add_argument("--manifest", default="datasets/stage2_2/dataset_manifest.json")
    parser.add_argument("--method", choices=("file", "function"), default="function")
    parser.add_argument("--no-dense", action="store_true",
                        help="lexical/symbol/path diagnostic without semantic vectors")
    parser.add_argument("--out", required=True)
    parser.add_argument("--budget", type=int, default=5000)
    parser.add_argument("--attempt", type=int, default=1)
    args = parser.parse_args()
    manifest = read_json(ROOT / args.manifest)
    case = next(row for row in manifest["cases"] if row["case_id"] == args.case_id)
    issue_path = Path(args.query_file) if args.query_file else local_path(case["issue_path"])
    issue = issue_path.read_text(encoding="utf-8")
    index = local_path(case["index_path"])
    records = load_functions(index)
    started = time.time()
    model_path = str(local_path("/home/three/ir-work/models/SweRankEmbed-Small"))
    if args.no_dense:
        model = None
        dense = {}
        dense_status = "disabled"
    else:
        os.environ.pop("PYTHONPATH", None)
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(model_path, trust_remote_code=True, device="cpu")
        model.max_seq_length = 256
        vector = model.encode([issue], batch_size=1, normalize_embeddings=True,
                              convert_to_numpy=True, show_progress_bar=False)[0]
        dense, dense_status = dense_scores(case, vector)
    if args.method == "file":
        evidence, ledger, ranked_files = file_evidence(records, issue, dense, args.budget)
        functions = []
        metadata = {"method": "file_rrf"}
    else:
        # Development evaluation found that bounded function embeddings did not
        # improve localization over the version-scoped file Dense head. Keep the
        # latter as the frozen semantic signal; the former remains available in
        # the retrieval research script as an auditable negative ablation.
        dense_by_function = function_dense(records, dense)
        functions, metadata = hybrid_rank(
            issue, records, dense_scores=dense_by_function,
            weights=HybridWeights())
        metadata["function_dense"] = {
            "mode": "file_proxy",
            "reason": "bounded function embeddings did not improve dev localization",
        }
        if dense_status:
            metadata["function_dense"]["status"] = dense_status
        evidence, ledger = render_evidence(
            functions, budget=args.budget, attempt=args.attempt,
            mandatory_keys=primary_function_keys(functions), snippet_chars=600)
        ranked_files = list(dict.fromkeys(
            (item.path, item.final_score) for item in functions))
    # Keep a file-only control genuinely file-level: no function snippets or
    # hidden Gold paths are inserted into the rendered prompt.
    if args.method == "file":
        # `file_evidence` records opaque file keys. Add Evidence IDs to the prompt
        # so the repair-side delivery check can verify actual injection.
        blocks = evidence.split("\n\n") if evidence.startswith("### ") else []
        evidence = "\n\n".join(
            f"- Evidence ID: `{item.evidence_key}`\n" + block
            for item, block in zip([row for row in ledger.items if row.retained], blocks))
    prompt = render_repair_prompt(issue, evidence, None, evidence_mode="ir")
    delivered = set(ledger.delivered_keys)
    if args.method == "file":
        functions = []
        ranked_context = [
            {"rank": rank, "path": path, "score": score, "snippet": ""}
            for rank, (path, score) in enumerate(ranked_files, 1)
        ]
        delivered_evidence = []
    else:
        ranked_context = file_context_rows(records, ranked_files)
        delivered_evidence = [item.to_dict() for item in functions
                              if item.function_id in delivered]
    payload = {
        "schema_version": 1, "qid": args.case_id, "method": args.method,
        "issue_sha256": hashlib.sha256(issue.encode()).hexdigest(),
        "prompt": prompt, "context_ledger": ledger.to_dict(),
        "functions": [item.to_dict() for item in functions],
        "ranked": ranked_context,
        "ranked_files": [{"rank": rank, "path": path, "score": score}
                         for rank, (path, score) in enumerate(ranked_files, 1)],
        "ranked_paths": list(dict.fromkeys(path for path, _score in ranked_files)),
        "delivered_evidence": delivered_evidence,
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
