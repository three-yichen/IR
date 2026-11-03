"""Offline diagnostics for the FTS5 BM25 run: gold rank, path-level ranking, term overlap.

Read-only. It never feeds gold labels back into retrieval; it only measures the ranking
that the retrieval stage already produced.

Three questions per query:

1. How deep is the gold file in the commit-exact ranking (one bounded count query per gold)?
2. If duplicate snapshots of one path are collapsed, does the gold path surface in the top 10?
3. How much of the issue vocabulary actually occurs in the gold file versus in the retrieved files?
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?")
BM25 = "bm25(documents_fts, 0.0, 1.0, 1.0)"


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def path_of(doc_id: str) -> str:
    return doc_id.split(":", 2)[2]


def load_results(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return records[:-1], records[-1]


def gold_rank(connection: sqlite3.Connection, expression: str, gold: str) -> dict[str, Any]:
    row = connection.execute(
        f"SELECT {BM25} FROM documents_fts WHERE documents_fts MATCH ? AND doc_id = ?",
        (expression, gold),
    ).fetchone()
    if row is None:
        return {"doc_id": gold, "rank": None, "score": None, "lexically_matched": False}
    score = float(row[0])
    better = connection.execute(
        f"SELECT count(*) FROM documents_fts WHERE documents_fts MATCH ? "
        f"AND ({BM25} < ? OR ({BM25} = ? AND doc_id < ?))",
        (expression, score, score, gold),
    ).fetchone()[0]
    return {
        "doc_id": gold,
        "rank": int(better) + 1,
        "score": score,
        "lexically_matched": True,
        "unit": "commit-exact global rank over all matched corpus documents",
    }


def path_ranking(connection: sqlite3.Connection, expression: str, limit: int = 50) -> list[tuple[str, float]]:
    # FTS5 auxiliary functions cannot be aggregated inside SQL, so the per-path minimum is
    # taken in Python from a single scan of the matched rows.
    best: dict[str, float] = {}
    for title, score in connection.execute(
        f"SELECT title, {BM25} FROM documents_fts WHERE documents_fts MATCH ?", (expression,)
    ):
        title = str(title)
        score = float(score)
        if title not in best or score < best[title]:
            best[title] = score
    ordered = sorted(best.items(), key=lambda item: (item[1], item[0]))
    return ordered[:limit]


def term_overlap(query_terms: set[str], text: str) -> float:
    if not query_terms:
        return 0.0
    return len(query_terms & set(tokenize(text))) / len(query_terms)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--qrels", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    per_query, _ = load_results(args.results)
    qrels: dict[str, list[str]] = defaultdict(list)
    for row in pq.read_table(args.qrels).to_pylist():
        if float(row["score"]) > 0:
            qrels[str(row["query-id"])].append(str(row["corpus-id"]))

    connection = sqlite3.connect(f"file:{args.database}?mode=ro", uri=True)
    connection.execute("PRAGMA cache_size=-262144")
    diagnostics: list[dict[str, Any]] = []
    try:
        for item in per_query:
            started = time.perf_counter()
            query_id = item["query_id"]
            expression = " OR ".join(
                '"' + term.replace('"', '""') + '"' for term in dict.fromkeys(tokenize(item["query_text"]))
            )
            matched_docs = connection.execute(
                "SELECT count(*) FROM documents_fts WHERE documents_fts MATCH ?", (expression,)
            ).fetchone()[0]
            gold_docs = qrels[query_id]
            gold_paths = {path_of(doc) for doc in gold_docs}
            ranks = [gold_rank(connection, expression, doc) for doc in gold_docs]
            paths = path_ranking(connection, expression)
            path_order = [path for path, _ in paths]
            path_ranks = {path: path_order.index(path) + 1 if path in path_order else None for path in gold_paths}

            query_terms = set(tokenize(item["query_text"]))
            gold_coverage = {}
            for doc in gold_docs:
                text = connection.execute(
                    "SELECT text FROM documents_fts WHERE doc_id = ?", (doc,)
                ).fetchone()
                gold_coverage[doc] = round(term_overlap(query_terms, text[0] if text else ""), 4)
            top10_coverage = [
                round(term_overlap(query_terms, row[0]), 4)
                for row in connection.execute(
                    f"SELECT text FROM documents_fts WHERE documents_fts MATCH ? ORDER BY {BM25} ASC LIMIT 10",
                    (expression,),
                ).fetchall()
            ]
            top10_paths = [path_of(entry["doc_id"]) for entry in item["ranked_items"]]
            diagnostics.append(
                {
                    "query_id": query_id,
                    "matched_docs": matched_docs,
                    "matched_doc_share": round(matched_docs / item["candidate_count"], 4),
                    "query_unique_terms": len(query_terms),
                    "gold_docs": ranks,
                    "gold_best_commit_exact_rank": min(
                        (r["rank"] for r in ranks if r["rank"] is not None), default=None
                    ),
                    "gold_path_ranks_deduplicated": path_ranks,
                    "gold_best_path_rank": min((r for r in path_ranks.values() if r), default=None),
                    "top10_distinct_paths": len(set(top10_paths)),
                    "top10_same_repo_as_gold": sum(
                        1 for entry in item["ranked_items"] if entry["doc_id"].split(":")[0] == gold_docs[0].split(":")[0]
                    ),
                    "top10_duplicate_path_count": len(top10_paths) - len(set(top10_paths)),
                    "gold_term_coverage": gold_coverage,
                    "top10_term_coverage_mean": round(sum(top10_coverage) / len(top10_coverage), 4),
                    "elapsed_seconds": round(time.perf_counter() - started, 2),
                }
            )
            print(
                f"{query_id}: matched={matched_docs} gold_rank={diagnostics[-1]['gold_best_commit_exact_rank']} "
                f"gold_path_rank={diagnostics[-1]['gold_best_path_rank']} "
                f"top10_dup_paths={diagnostics[-1]['top10_duplicate_path_count']} "
                f"gold_cov={gold_coverage} top10_cov={diagnostics[-1]['top10_term_coverage_mean']}",
                flush=True,
            )
    finally:
        connection.close()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(diagnostics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()
