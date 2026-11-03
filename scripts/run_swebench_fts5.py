"""Build an all-document SQLite FTS5 index and run BM25 top-k over real SWE-bench Retrieval bug reports.

Stages, each logged with an unbuffered, flushed line so a redirected log shows progress live:

1. index    -- transactional batch build of the FTS5 table (no FTS5 optimize step).
2. retrieve -- one BM25 top-k query per bug report; gold labels are not read here.
3. evaluate -- offline scoring of the returned top-k lists against gold file labels.

BM25 convention: SQLite FTS5 returns negative scores where more negative is better,
so a correct relevance ranking is ORDER BY bm25(...) ASC. The direction is asserted by
verify_bm25_ordering on the real index before retrieval continues.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import resource
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import pyarrow.dataset as ds
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ir_tool.evaluation import evaluate_ranked, ndcg_at_k, recall_at_k  # noqa: E402

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?")
BM25_WEIGHTS = "0.0, 1.0, 1.0"  # doc_id (unindexed), title/path, body text

_log_sink: Callable[[str], None] | None = None


def set_log_sink(handle) -> None:
    global _log_sink
    if handle is None:
        _log_sink = None
        return

    def write(line: str) -> None:
        handle.write(line + "\n")
        handle.flush()

    _log_sink = write


def log(stage: str, message: str) -> None:
    line = f"{datetime.now().strftime('%H:%M:%S')} [{stage:>8}] {message}"
    print(line, flush=True)
    if _log_sink is not None:
        _log_sink(line)


def tokenize(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


def fts_query(text: str) -> str:
    # FTS5 OR preserves lexical recall. Quotes make identifiers literal and stop
    # operators/punctuation from issue prose being read as query syntax.
    unique_terms = list(dict.fromkeys(tokenize(text)))
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in unique_terms)


def connect(database: Path) -> sqlite3.Connection:
    # Autocommit mode: build transactions are opened and closed explicitly per batch.
    return sqlite3.connect(database, isolation_level=None)


def build_index(
    dataset_dir: Path,
    database: Path,
    *,
    rebuild: bool,
    batch_size: int,
    max_docs: int | None,
) -> dict[str, Any]:
    corpus_paths = sorted((dataset_dir / "corpus").glob("*.parquet"))
    if not corpus_paths:
        raise SystemExit(f"No corpus Parquet files under {dataset_dir / 'corpus'}")
    total_available = sum(pq.ParquetFile(path).metadata.num_rows for path in corpus_paths)
    expected_rows = total_available if max_docs is None else min(total_available, max_docs)
    database.parent.mkdir(parents=True, exist_ok=True)
    log(
        "index",
        f"database={database} corpus_files={len(corpus_paths)} "
        f"corpus_rows_available={total_available} target_rows={expected_rows}",
    )

    connection = connect(database)
    try:
        existing = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='documents_fts'"
        ).fetchone()
        if existing and not rebuild:
            actual_rows = connection.execute("SELECT count(*) FROM documents_fts").fetchone()[0]
            if actual_rows != expected_rows:
                raise RuntimeError(
                    f"Existing index has {actual_rows} rows; expected {expected_rows}. Use --rebuild."
                )
            log("index", f"reusing existing index with {actual_rows} rows (no rebuild requested)")
            return {"reused": True, "expected_rows": expected_rows, "indexed_rows": actual_rows}

        for pragma in (
            "PRAGMA journal_mode=OFF",  # index is rebuildable; skip rollback journal overhead
            "PRAGMA synchronous=OFF",
            "PRAGMA cache_size=-262144",  # 256 MiB page cache
            "PRAGMA temp_store=MEMORY",
        ):
            connection.execute(pragma)

        if existing:
            log("index", "dropping previous documents_fts table")
            connection.execute("DROP TABLE documents_fts")
        started = time.perf_counter()
        connection.execute(
            "CREATE VIRTUAL TABLE documents_fts USING fts5(doc_id UNINDEXED, title, text, "
            "tokenize='unicode61 remove_diacritics 2 tokenchars ''_''')"
        )
        log(
            "index",
            f"created documents_fts; inserting in batches of {batch_size} rows (one transaction per batch)",
        )

        scanner = ds.dataset(corpus_paths, format="parquet").scanner(
            columns=["id", "title", "text"], batch_size=batch_size
        )
        inserted = 0
        batches = 0
        last_report = started
        stop = False
        for batch in scanner.to_batches():
            ids = batch.column("id").to_pylist()
            titles = batch.column("title").to_pylist()
            texts = batch.column("text").to_pylist()
            if max_docs is not None and inserted + len(ids) > max_docs:
                keep = max_docs - inserted
                ids, titles, texts = ids[:keep], titles[:keep], texts[:keep]
                stop = True
            connection.execute("BEGIN")
            connection.executemany(
                "INSERT INTO documents_fts(doc_id, title, text) VALUES (?, ?, ?)",
                zip(ids, titles, texts),
            )
            connection.execute("COMMIT")
            inserted += len(ids)
            batches += 1
            now = time.perf_counter()
            if now - last_report >= 5.0:
                rate = inserted / (now - started)
                log(
                    "index",
                    f"{inserted}/{expected_rows} docs ({100.0 * inserted / expected_rows:.1f}%), "
                    f"{rate:,.0f} docs/s, {now - started:.1f}s",
                )
                last_report = now
            if stop:
                break

        elapsed = time.perf_counter() - started
        actual_rows = connection.execute("SELECT count(*) FROM documents_fts").fetchone()[0]
        if actual_rows != expected_rows:
            raise RuntimeError(f"Indexed {actual_rows} rows; expected {expected_rows}")
        log(
            "index",
            f"index built: {actual_rows} docs in {batches} batches, {elapsed:.1f}s "
            f"({actual_rows / elapsed:,.0f} docs/s); FTS5 optimize step skipped",
        )
        log("index", f"database size: {database.stat().st_size / 1e9:.3f} GB")
        return {
            "reused": False,
            "expected_rows": expected_rows,
            "indexed_rows": actual_rows,
            "batch_size": batch_size,
            "batches": batches,
            "corpus_rows_available": total_available,
            "optimize_run": False,
        }
    finally:
        connection.close()


def verify_bm25_ordering(
    connection: sqlite3.Connection, match_expression: str, sample: int = 200
) -> dict[str, Any]:
    """Check on the real index that bm25 scores are non-positive and ascending order = best first."""
    rows = connection.execute(
        f"SELECT doc_id, bm25(documents_fts, {BM25_WEIGHTS}) AS score FROM documents_fts "
        "WHERE documents_fts MATCH ? ORDER BY score ASC LIMIT ?",
        (match_expression, sample),
    ).fetchall()
    if not rows:
        raise RuntimeError("BM25 ordering check returned no rows; query and index do not line up")
    scores = [float(row[1]) for row in rows]
    non_positive = all(score <= 0.0 for score in scores)
    monotonic = all(a <= b for a, b in zip(scores, scores[1:]))
    best = rows[0]
    worst = connection.execute(
        f"SELECT doc_id, bm25(documents_fts, {BM25_WEIGHTS}) AS score FROM documents_fts "
        "WHERE documents_fts MATCH ? ORDER BY score DESC LIMIT 1",
        (match_expression,),
    ).fetchone()
    if not (non_positive and monotonic) or float(worst[1]) < float(best[1]):
        raise RuntimeError(
            "BM25 ascending-order check failed: "
            f"non_positive={non_positive} monotonic={monotonic} best={best} worst={worst}"
        )
    return {
        "checked_rows": len(rows),
        "all_scores_non_positive": non_positive,
        "ascending_scores_monotonic": monotonic,
        "best_doc": str(best[0]),
        "best_score": float(best[1]),
        "worst_doc": str(worst[0]),
        "worst_score": float(worst[1]),
        "ordering": "ORDER BY bm25(...) ASC returns the most relevant document first",
    }


def bm25_top_k(
    connection: sqlite3.Connection, match_expression: str, k: int
) -> list[tuple[str, str, float]]:
    return connection.execute(
        f"SELECT doc_id, title, bm25(documents_fts, {BM25_WEIGHTS}) AS score "
        "FROM documents_fts WHERE documents_fts MATCH ? ORDER BY score ASC, doc_id ASC LIMIT ?",
        (match_expression, k),
    ).fetchall()


def locate_relevant(
    connection: sqlite3.Connection, match_expression: str, depth: int, relevant: set[str]
) -> dict[str, Any]:
    """Diagnostic only: one bounded top-N scan; no per-gold global rank counting."""
    ids = [str(row[0]) for row in bm25_top_k(connection, match_expression, depth)]
    ranks = {doc_id: rank for rank, doc_id in enumerate(ids, start=1)}
    return {
        "diagnostic_depth": depth,
        "docs_in_window": len(ids),
        "window_truncated": len(ids) >= depth,
        "gold_ranks_in_window": {gold: ranks.get(gold) for gold in sorted(relevant)},
    }


def select_queries(dataset_dir: Path, count: int) -> list[dict[str, Any]]:
    query_paths = sorted((dataset_dir / "queries").glob("*.parquet"))
    if not query_paths:
        raise SystemExit(f"No query Parquet files under {dataset_dir / 'queries'}")
    return pq.read_table(query_paths).to_pylist()[:count]


def load_qrels(dataset_dir: Path) -> dict[str, set[str]]:
    qrel_paths = sorted((dataset_dir / "data").glob("*.parquet"))
    if not qrel_paths:
        raise SystemExit(f"No qrel Parquet files under {dataset_dir / 'data'}")
    qrels: dict[str, set[str]] = defaultdict(set)
    for row in pq.read_table(qrel_paths).to_pylist():
        if float(row["score"]) > 0:
            qrels[str(row["query-id"])].add(str(row["corpus-id"]))
    return qrels


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--diagnostic-depth", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=2048)
    parser.add_argument("--tmp-dir", type=Path, default=None, help="temp spill directory (SQLITE_TMPDIR)")
    parser.add_argument("--log-file", type=Path, default=None, help="append flushed log lines here")
    parser.add_argument("--max-docs", type=int, default=None, help="smoke build: index only the first N docs")
    parser.add_argument("--rebuild", action="store_true")
    args = parser.parse_args()

    if args.tmp_dir is not None:
        args.tmp_dir.mkdir(parents=True, exist_ok=True)
        os.environ["SQLITE_TMPDIR"] = str(args.tmp_dir)
    handle = None
    if args.log_file is not None:
        args.log_file.parent.mkdir(parents=True, exist_ok=True)
        handle = args.log_file.open("a", encoding="utf-8")
    set_log_sink(handle)

    started_at = datetime.now(timezone.utc).isoformat()
    overall_started = time.perf_counter()

    index_started = time.perf_counter()
    index = build_index(
        args.dataset_dir,
        args.database,
        rebuild=args.rebuild,
        batch_size=args.batch_size,
        max_docs=args.max_docs,
    )
    index["elapsed_seconds"] = time.perf_counter() - index_started
    log("index", f"stage finished in {index['elapsed_seconds']:.1f}s")

    queries = select_queries(args.dataset_dir, args.query_count)
    qrels = load_qrels(args.dataset_dir)
    log(
        "retrieve",
        f"queries={len(queries)} top_k={args.top_k} candidate_docs={index['indexed_rows']} "
        "candidate scope=all corpus files; gold labels are withheld from retrieval",
    )

    results: list[dict[str, Any]] = []
    connection = connect(args.database)
    connection.execute("PRAGMA cache_size=-262144")
    connection.execute("PRAGMA temp_store=FILE")
    try:
        ordering = verify_bm25_ordering(connection, fts_query(str(queries[0]["text"])))
        log(
            "retrieve",
            f"BM25 direction check passed on {ordering['checked_rows']} rows "
            f"(best={ordering['best_score']:.4f}, worst={ordering['worst_score']:.4f})",
        )

        for position, query in enumerate(queries, start=1):
            query_started = time.perf_counter()
            query_id = str(query["id"])
            query_text = str(query["text"])
            match_expression = fts_query(query_text)
            rows = bm25_top_k(connection, match_expression, args.top_k)
            retrieve_seconds = time.perf_counter() - query_started
            ranked_items = [
                {
                    "doc_id": str(row[0]),
                    "path": str(row[1]),
                    "rank": rank,
                    "score": -float(row[2]),
                    "sqlite_bm25_raw": float(row[2]),
                }
                for rank, row in enumerate(rows, start=1)
            ]
            ranked_ids = [item["doc_id"] for item in ranked_items]
            log(
                "retrieve",
                f"{position}/{len(queries)} {query_id}: {len(ranked_items)} hits in {retrieve_seconds:.2f}s",
            )

            # Evaluation stage: gold labels enter only from here on.
            relevant = qrels[query_id]
            diagnostics = locate_relevant(
                connection, match_expression, max(args.diagnostic_depth, args.top_k), relevant
            )
            first_relevant_rank = next(
                (rank for rank in range(1, len(ranked_ids) + 1) if ranked_ids[rank - 1] in relevant),
                None,
            )
            scores = evaluate_ranked(ranked_ids, relevant, (1, 5, 10))
            in_window = [
                rank for rank in diagnostics["gold_ranks_in_window"].values() if rank is not None
            ]
            if first_relevant_rank is not None:
                category = "retrieved_in_top_k"
            elif in_window:
                category = "ranked_below_top_k"
            else:
                category = "absent_from_diagnostic_window"

            results.append(
                {
                    "query_id": query_id,
                    "query_text": query_text,
                    "method": "sqlite_fts5_bm25",
                    "granularity": "file",
                    "candidate_scope": "all_corpus_documents",
                    "candidate_count": index["indexed_rows"],
                    "query_term_count": len(tokenize(query_text)),
                    "query_unique_term_count": len(set(tokenize(query_text))),
                    "ranked_items": ranked_items,
                    "relevant_doc_ids": sorted(relevant),
                    "first_relevant_rank_in_top_k": first_relevant_rank,
                    "diagnostics": {**diagnostics, "category": category},
                    "metrics": {
                        "recall_at_1": scores["recall_at_1"],
                        "recall_at_5": scores["recall_at_5"],
                        "recall_at_10": scores["recall_at_10"],
                        "hit_at_1": scores["hit_at_1"],
                        "hit_at_5": scores["hit_at_5"],
                        "hit_at_10": scores["hit_at_10"],
                        "mrr_at_10": scores["mrr_at_10"],
                        "ndcg_at_5": scores["ndcg_at_5"],
                        "ndcg_at_10": scores["ndcg_at_10"],
                    },
                    "retrieve_seconds": retrieve_seconds,
                    "elapsed_seconds": time.perf_counter() - query_started,
                }
            )
    finally:
        connection.close()

    log("evaluate", f"scoring {len(results)} queries at k in (1, 5, 10); binary file-level relevance")
    metric_keys = (
        "recall_at_1",
        "recall_at_5",
        "recall_at_10",
        "hit_at_1",
        "hit_at_5",
        "hit_at_10",
        "mrr_at_10",
        "ndcg_at_5",
        "ndcg_at_10",
    )
    aggregate_metrics = {
        f"mean_{key}": sum(item["metrics"][key] for item in results) / len(results) for key in metric_keys
    }
    categories: dict[str, int] = defaultdict(int)
    for item in results:
        categories[item["diagnostics"]["category"]] += 1
    aggregate = {
        "query_id": "__aggregate__",
        "method": "sqlite_fts5_bm25",
        "metrics": {"query_count": len(results), **aggregate_metrics},
        "diagnostic_categories": dict(categories),
        "index": {**index, "database": str(args.database), "fts5_enabled": True},
        "run": {
            "started_at_utc": started_at,
            "elapsed_seconds": time.perf_counter() - overall_started,
            "index_seconds": index["elapsed_seconds"],
            "retrieval_seconds_total": sum(item["retrieve_seconds"] for item in results),
            "python": sys.version,
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.platform(),
            "max_rss_mib": int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss) // 1024,
            "selection": f"first {args.query_count} rows in query Parquet order",
            "top_k": args.top_k,
            "query_operator": "OR over unique lowercased regex tokens",
            "bm25_weights": BM25_WEIGHTS,
            "gold_used_for_retrieval": False,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as sink:
        for item in [*results, aggregate]:
            sink.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
    log("evaluate", f"wrote {len(results) + 1} JSONL records to {args.output}")
    for key in metric_keys:
        log("evaluate", f"mean_{key} = {aggregate_metrics[f'mean_{key}']:.4f}")
    log("evaluate", f"total wall time {aggregate['run']['elapsed_seconds']:.1f}s")
    if handle is not None:
        handle.close()


if __name__ == "__main__":
    main()
