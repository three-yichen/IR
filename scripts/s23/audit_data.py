"""Audit the Stage 2.3 candidate pool without modifying source data."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq


DIFF_PATH = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_list(value: str) -> list[str]:
    try:
        parsed = json.loads(value or "[]")
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def patch_stats(patch: str) -> dict:
    files = list(dict.fromkeys(match.group(2) for match in DIFF_PATH.finditer(patch or "")))
    added = sum(1 for line in (patch or "").splitlines() if line.startswith("+") and not line.startswith("+++"))
    removed = sum(1 for line in (patch or "").splitlines() if line.startswith("-") and not line.startswith("---"))
    hunks = sum(1 for line in (patch or "").splitlines() if line.startswith("@@"))
    return {"files": files, "file_count": len(files), "added_lines": added,
            "removed_lines": removed, "changed_lines": added + removed, "hunks": hunks}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--history", nargs="*", default=[])
    args = parser.parse_args()

    query_path = args.dataset_dir / "queries/queries-00000-of-00001.parquet"
    qrel_path = args.dataset_dir / "data/test-00000-of-00001.parquet"
    corpus_paths = sorted((args.dataset_dir / "corpus").glob("*.parquet"))
    queries = pq.read_table(query_path).to_pylist()
    qrels = pq.read_table(qrel_path).to_pylist()
    metadata = pq.read_table(args.metadata).to_pylist()
    metadata_by_id = {row["instance_id"]: row for row in metadata}
    query_ids = [row["id"] for row in queries]
    qrel_by_query: dict[str, list[str]] = {}
    for row in qrels:
        qrel_by_query.setdefault(str(row["query-id"]), []).append(str(row["corpus-id"]))
    history = set(args.history)

    candidates = []
    reasons = Counter()
    for query in queries:
        qid = str(query["id"])
        row = metadata_by_id.get(qid)
        qrel_ids = qrel_by_query.get(qid, [])
        if row is None:
            reasons["missing_authoritative_metadata"] += 1
            continue
        stats = patch_stats(row.get("patch", ""))
        f2p = parse_list(row.get("FAIL_TO_PASS", ""))
        p2p = parse_list(row.get("PASS_TO_PASS", ""))
        missing = [key for key, present in {
            "repo": bool(row.get("repo")),
            "issue_id": bool(row.get("instance_id")),
            "base_commit": bool(row.get("base_commit")),
            "problem_statement": bool(row.get("problem_statement")),
            "gold_patch": bool(row.get("patch")),
            "test_patch": bool(row.get("test_patch")),
            "fail_to_pass": bool(f2p),
            "pass_to_pass": bool(p2p),
            "qrels": bool(qrel_ids),
        }.items() if not present]
        if missing:
            reasons["missing_" + "_".join(missing)] += 1
        candidates.append({
            "case_id": qid,
            "query_id": qid,
            "repo": row["repo"],
            "issue_id": qid,
            "version": row.get("version"),
            "base_commit": row["base_commit"],
            "environment_setup_commit": row.get("environment_setup_commit"),
            "created_at": row.get("created_at"),
            "gold_files": stats["files"],
            "gold_file_count": stats["file_count"],
            "gold_added_lines": stats["added_lines"],
            "gold_removed_lines": stats["removed_lines"],
            "gold_changed_lines": stats["changed_lines"],
            "gold_hunks": stats["hunks"],
            "f2p_count": len(f2p),
            "p2p_count": len(p2p),
            "qrel_count": len(qrel_ids),
            "qrel_corpus_ids": qrel_ids,
            "complete_repair_fields": not missing,
            "missing_fields": missing,
            "historical_overlap": qid in history,
            "problem_statement_chars": len(row.get("problem_statement") or ""),
            "patch_chars": len(row.get("patch") or ""),
            "test_patch_chars": len(row.get("test_patch") or ""),
        })

    output = {
        "schema_version": 1,
        "sources": {
            "queries": {"path": str(query_path), "rows": len(queries), "sha256": sha256(query_path)},
            "qrels": {"path": str(qrel_path), "rows": len(qrels), "sha256": sha256(qrel_path)},
            "metadata": {"path": str(args.metadata), "rows": len(metadata), "sha256": sha256(args.metadata)},
            "corpus": [{"path": str(path), "rows": pq.ParquetFile(path).metadata.num_rows,
                        "sha256": sha256(path)} for path in corpus_paths],
        },
        "counts": {
            "retrieval_queries": len(queries),
            "unique_retrieval_query_ids": len(set(query_ids)),
            "qrel_rows": len(qrels),
            "qrel_unique_queries": len(qrel_by_query),
            "authoritative_metadata_rows": len(metadata),
            "unique_authoritative_metadata_ids": len(metadata_by_id),
            "query_ids_found_in_metadata": sum(qid in metadata_by_id for qid in query_ids),
            "complete_repair_candidates": sum(row["complete_repair_fields"] for row in candidates),
            "historical_overlap": sum(row["historical_overlap"] for row in candidates),
            "eligible_after_history_exclusion": sum(
                row["complete_repair_fields"] and not row["historical_overlap"] for row in candidates),
            "repositories": len({row["repo"] for row in candidates}),
        },
        "repository_counts": dict(sorted(Counter(row["repo"] for row in candidates).items())),
        "version_counts": dict(sorted(Counter(str(row["version"]) for row in candidates).items())),
        "gold_file_count_distribution": dict(sorted(Counter(row["gold_file_count"] for row in candidates).items())),
        "f2p_count_distribution": dict(sorted(Counter(row["f2p_count"] for row in candidates).items())),
        "missing_reasons": dict(reasons),
        "candidates": candidates,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in output.items() if key != "candidates"}, indent=2))


if __name__ == "__main__":
    main()
