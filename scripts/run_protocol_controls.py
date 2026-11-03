"""Version-aware retrieval controls that use only repo and base-commit metadata.

Gold patches, gold paths and qrels never enter candidate construction: the pools are
built from the instance id (repo), the published SWE-bench base_commit, and the corpus.

Three candidate pools per instance, all scored with the same BM25 weights and query
text as the global baseline:

  repo              every file the corpus stores for that repository (all commits)
  version           one document per path: the newest commit snapshot that is not
                    newer than the base commit, using creation time of the instances
                    that reference a commit as the ordering proxy
  version_superset  every commit snapshot not newer than the base commit, for every
                    path (tolerates an incorrect ordering proxy)

The corpus is content-hash deduplicated (58,058 documents = 58,058 distinct
(repo, path, content) triples), so a file that did not change between two commits is
stored once, under a single commit id. The version pool performs that missing mapping
by carrying the last stored version forward to later base commits; version_superset
shows what happens when the mapping cannot be resolved.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from run_swebench_fts5 import BM25_WEIGHTS, fts_query  # noqa: E402


def load_instance_metadata(path: Path) -> dict[str, dict[str, Any]]:
    rows = pq.read_table(path).to_pylist()
    return {row["instance_id"]: row for row in rows}


def commit_order(metadata: dict[str, dict[str, Any]]) -> dict[str, dict[str, int]]:
    earliest: dict[tuple[str, str], str] = {}
    for row in metadata.values():
        key = (row["repo"], row["base_commit"][:8])
        created = str(row["created_at"])
        if key not in earliest or created < earliest[key]:
            earliest[key] = created
    per_repo: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for (repo, commit), created in earliest.items():
        per_repo[repo].append((created, commit))
    order: dict[str, dict[str, int]] = {}
    for repo, entries in per_repo.items():
        order[repo] = {commit: index for index, (_, commit) in enumerate(sorted(entries))}
    return order


def build_pool(condition: str, docs: list[tuple[str, str, str]], base: str, order: dict[str, int]) -> list[str]:
    if condition == "repo":
        return [doc_id for _, _, doc_id in docs]
    base_index = order.get(base)
    if base_index is None:
        raise RuntimeError(f"base commit {base} missing from ordering")
    usable = [(order[commit], path, doc_id) for commit, path, doc_id in docs if order.get(commit, 10**9) <= base_index]
    if condition == "version":
        best: dict[str, tuple[int, str]] = {}
        for rank, path, doc_id in usable:
            if path not in best or rank > best[path][0]:
                best[path] = (rank, doc_id)
        return [doc_id for _, doc_id in best.values()]
    if condition == "version_superset":
        return [doc_id for _, _, doc_id in usable]
    raise ValueError(condition)


def scratch_index(rows: list[tuple[str, str, str]]):
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE VIRTUAL TABLE documents_fts USING fts5(doc_id UNINDEXED, title, text, "
        "tokenize='unicode61 remove_diacritics 2 tokenchars ''_''')"
    )
    connection.executemany("INSERT INTO documents_fts(doc_id, title, text) VALUES (?, ?, ?)", rows)
    return connection


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--instance-metadata", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument(
        "--conditions", default=None, help="comma separated subset of repo,version,version_superset"
    )
    args = parser.parse_args()

    conditions = (args.conditions or "repo,version,version_superset").split(",")
    queries = pq.read_table(sorted((args.dataset_dir / "queries").glob("*.parquet"))).to_pylist()[
        : args.query_count
    ]
    qrels: dict[str, set[str]] = defaultdict(set)
    for row in pq.read_table(sorted((args.dataset_dir / "data").glob("*.parquet"))).to_pylist():
        if float(row["score"]) > 0:
            qrels[str(row["query-id"])].add(str(row["corpus-id"]))

    metadata = load_instance_metadata(args.instance_metadata)
    order = commit_order(metadata)

    global_connection = sqlite3.connect(f"file:{args.database}?mode=ro", uri=True)
    repo_docs: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for doc_id, title, text in global_connection.execute(
        "SELECT doc_id, title, text FROM documents_fts"
    ):
        repo, commit, path = doc_id.split(":", 2)
        repo_docs[repo].append((commit, path, doc_id, text))
    global_connection.close()

    records: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "protocol": "collection-restricted BM25; pools built from repo + published base_commit only",
        "gold_used_for_candidate_selection": False,
        "conditions": {},
    }
    for condition in conditions:
        print(f"=== condition {condition} ===", flush=True)
        rows = []
        for query in queries:
            started = time.perf_counter()
            query_id = str(query["id"])
            meta = metadata.get(query_id)
            if meta is None:
                print(f"  {query_id}: no instance metadata, skipped", flush=True)
                continue
            repo, base = meta["repo"], meta["base_commit"][:8]
            docs = repo_docs[repo]
            pool_ids = build_pool(condition, [(c, p, d) for c, p, d, _ in docs], base, order[repo])
            pool_set = set(pool_ids)
            pool_rows = [(doc_id, path, text) for commit, path, doc_id, text in docs if doc_id in pool_set]
            scratch = scratch_index(pool_rows)
            try:
                expr = fts_query(str(query["text"]))
                ranked = scratch.execute(
                    f"SELECT doc_id, title, bm25(documents_fts, {BM25_WEIGHTS}) AS score "
                    "FROM documents_fts WHERE documents_fts MATCH ? ORDER BY score ASC, doc_id ASC LIMIT ?",
                    (expr, args.top_k),
                ).fetchall()
                matched_docs = scratch.execute(
                    "SELECT count(*) FROM documents_fts WHERE documents_fts MATCH ?", (expr,)
                ).fetchone()[0]
                path_best: dict[str, float] = {}
                for title, score in scratch.execute(
                    f"SELECT title, bm25(documents_fts, {BM25_WEIGHTS}) FROM documents_fts "
                    "WHERE documents_fts MATCH ?",
                    (expr,),
                ):
                    title, score = str(title), float(score)
                    if title not in path_best or score < path_best[title]:
                        path_best[title] = score
            finally:
                scratch.close()
            ranked_ids = [str(row[0]) for row in ranked]
            relevant = qrels[query_id]
            metrics = evaluate_ranked(ranked_ids, relevant, (1, 5, 10))
            gold_paths = {doc.split(":", 2)[2] for doc in relevant}
            path_order = sorted(path_best.items(), key=lambda item: (item[1], item[0]))
            path_position = {path: rank for rank, (path, _) in enumerate(path_order, start=1)}
            gold_path_ranks = {path: path_position.get(path) for path in sorted(gold_paths)}
            gold_path_hits = [rank for rank in gold_path_ranks.values() if rank]
            path_metrics = {
                f"path_recall_at_{k}": sum(1 for rank in gold_path_ranks.values() if rank and rank <= k)
                / len(gold_path_ranks)
                for k in (1, 5, 10)
            }
            path_metrics["path_mrr_at_10"] = 1.0 / min(gold_path_hits) if gold_path_hits else 0.0
            record = {
                "query_id": query_id,
                "condition": condition,
                "repo": repo,
                "base_commit": base,
                "pool_size": len(pool_rows),
                "matched_docs": matched_docs,
                "gold_in_pool": sorted(relevant & pool_set),
                "gold_in_pool_count": len(relevant & pool_set),
                "gold_count": len(relevant),
                "ranked_items": [
                    {"doc_id": str(row[0]), "path": str(row[1]), "rank": i, "score": -float(row[2])}
                    for i, row in enumerate(ranked, start=1)
                ],
                "metrics": metrics,
                "path_diagnostics": {"gold_path_ranks": gold_path_ranks, **path_metrics},
                "seconds": round(time.perf_counter() - started, 3),
            }
            rows.append(record)
            print(
                f"  {query_id}: pool={len(pool_rows)} gold_in_pool={record['gold_in_pool_count']}/{len(relevant)} "
                f"r@1={metrics['recall_at_1']:.2f} r@10={metrics['recall_at_10']:.2f} "
                f"mrr10={metrics['mrr_at_10']:.3f} path_mrr={path_metrics['path_mrr_at_10']:.3f} "
                f"{record['seconds']:.1f}s",
                flush=True,
            )
        keys = sorted(rows[0]["metrics"]) if rows else []
        summary["conditions"][condition] = {
            "query_count": len(rows),
            "mean_pool_size": round(sum(r["pool_size"] for r in rows) / len(rows), 1) if rows else 0,
            "gold_in_pool_total": f"{sum(r['gold_in_pool_count'] for r in rows)}/{sum(r['gold_count'] for r in rows)}",
            "metrics": {key: round(sum(r["metrics"][key] for r in rows) / len(rows), 4) for key in keys},
            "path_diagnostics": {
                key: round(sum(r["path_diagnostics"][key] for r in rows) / len(rows), 4)
                for key in ("path_recall_at_1", "path_recall_at_5", "path_recall_at_10", "path_mrr_at_10")
            },
        }
        print(json.dumps(summary["conditions"][condition], indent=2), flush=True)
        records.extend(rows)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
    summary["metadata_note"] = (
        "base_commit from the public SWE-bench test split; commit ordering uses the earliest "
        "instance creation time per commit, an approximation of git ancestry"
    )
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} records to {args.output}")


if __name__ == "__main__":
    main()
