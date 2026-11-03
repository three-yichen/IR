"""Compare the original BM25 query with simple query-cleaning variants.

The MTEB-style global retrieval protocol is unchanged: same FTS5 index, same
58,058-file candidate pool, same BM25 weights, same top-k cut. Only the query text
differs, so every variant is directly comparable to the archived baseline.

Variants
  raw             unique lowercased regex tokens, OR-joined (the archived baseline)
  clean           removes HTML comments, HTML tags, URLs, fenced-code markers and
                  issue-template sentences that carry no code terms
  clean_stop      clean + standard English stopword removal
  clean_stop_df   clean_stop + drops terms whose corpus document frequency exceeds 5%

Path-level ranks are reported next to every variant but are diagnostics only; the
headline numbers stay the commit-exact file-level metrics.
"""

from __future__ import annotations

import argparse
import json
import re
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
from run_swebench_fts5 import BM25_WEIGHTS, tokenize  # noqa: E402

COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
TAG_RE = re.compile(r"<[^>]+>")
URL_RE = re.compile(r"https?://\S+|www\.\S+")
FENCE_MARK = chr(96) * 3
FENCE_RE = re.compile(r"^[ \t]*(" + FENCE_MARK + r"|~~~).*$", re.M)
TEMPLATE_RE = re.compile(
    r"(please be sure to check out our contributing guidelines"
    r"|you do not need to remove them"
    r"|^[ \t]*###?[ \t]*(description|expected behavior|actual behavior|reproducer|steps to reproduce)[ \t]*$)",
    re.I | re.M,
)

STOPWORDS = frozenset(
    """a about above after again against all am an and any are aren't as at be because been before being below
    between both but by can cannot could couldn't did didn't do does doesn't doing don't down during each few for
    from further had hadn't has hasn't have haven't having he her here hers herself him himself his how i if in into
    is isn't it its itself just let's me more most mustn't my myself no nor not of off on once only or other ought our
    ours ourselves out over own same shan't she should shouldn't so some such than that that's the their theirs them
    themselves then there these they this those through to too under until up very was wasn't we were weren't what
    when where which while who whom why will with won't would wouldn't you your yours yourself yourselves
    also using use used would like want need see please thanks thank""".split()
)


def strip_template(text: str) -> str:
    text = COMMENT_RE.sub(" ", text)
    text = FENCE_RE.sub(" ", text)
    text = URL_RE.sub(" ", text)
    text = TAG_RE.sub(" ", text)
    text = TEMPLATE_RE.sub(" ", text)
    return text


def expression(terms: list[str]) -> str:
    return " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)


def variant_terms(text: str, variant: str, df_threshold: float, df_lookup) -> list[str]:
    if variant == "raw":
        return list(dict.fromkeys(tokenize(text)))
    cleaned = strip_template(text)
    terms = list(dict.fromkeys(tokenize(cleaned)))
    if variant == "clean":
        return terms
    terms = [term for term in terms if term not in STOPWORDS]
    if variant == "clean_stop":
        return terms
    if variant == "clean_stop_df":
        return [term for term in terms if df_lookup(term) <= df_threshold]
    raise ValueError(variant)


def path_level_rank(connection: sqlite3.Connection, expr: str, gold_paths: set[str]) -> dict[str, int | None]:
    best: dict[str, float] = {}
    for title, score in connection.execute(
        f"SELECT title, bm25(documents_fts, {BM25_WEIGHTS}) FROM documents_fts WHERE documents_fts MATCH ?",
        (expr,),
    ):
        title, score = str(title), float(score)
        if title not in best or score < best[title]:
            best[title] = score
    ordered = sorted(best.items(), key=lambda item: (item[1], item[0]))
    position = {path: rank for rank, (path, _) in enumerate(ordered, start=1)}
    return {path: position.get(path) for path in sorted(gold_paths)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--df-threshold", type=float, default=0.05)
    args = parser.parse_args()

    queries = pq.read_table(sorted((args.dataset_dir / "queries").glob("*.parquet"))).to_pylist()[
        : args.query_count
    ]
    qrels: dict[str, set[str]] = defaultdict(set)
    for row in pq.read_table(sorted((args.dataset_dir / "data").glob("*.parquet"))).to_pylist():
        if float(row["score"]) > 0:
            qrels[str(row["query-id"])].add(str(row["corpus-id"]))

    connection = sqlite3.connect(f"file:{args.database}?mode=ro", uri=True)
    connection.execute("PRAGMA cache_size=-262144")
    connection.execute("CREATE VIRTUAL TABLE temp.vocab USING fts5vocab('main','documents_fts','row')")

    def df_lookup(term: str) -> float:
        row = connection.execute("SELECT doc FROM temp.vocab WHERE term = ?", (term,)).fetchone()
        return int(row[0]) / 58058 if row else 0.0

    variants = ["raw", "clean", "clean_stop", "clean_stop_df"]
    records: list[dict[str, Any]] = []
    summary: dict[str, Any] = {"protocol": "MTEB-style global retrieval, unchanged candidate pool", "variants": {}}
    try:
        for variant in variants:
            print(f"=== variant {variant} ===", flush=True)
            rows = []
            for query in queries:
                started = time.perf_counter()
                query_id = str(query["id"])
                terms = variant_terms(str(query["text"]), variant, args.df_threshold, df_lookup)
                expr = expression(terms)
                ranked = connection.execute(
                    f"SELECT doc_id, title, bm25(documents_fts, {BM25_WEIGHTS}) AS score "
                    "FROM documents_fts WHERE documents_fts MATCH ? ORDER BY score ASC, doc_id ASC LIMIT ?",
                    (expr, args.top_k),
                ).fetchall()
                retrieve_seconds = time.perf_counter() - started
                ranked_ids = [str(row[0]) for row in ranked]
                relevant = qrels[query_id]
                metrics = evaluate_ranked(ranked_ids, relevant, (1, 5, 10))
                gold_paths = {doc.split(":", 2)[2] for doc in relevant}
                path_ranks = path_level_rank(connection, expr, gold_paths)
                path_hits = [rank for rank in path_ranks.values() if rank]
                path_metrics = {
                    f"path_recall_at_{k}": sum(1 for rank in path_ranks.values() if rank and rank <= k)
                    / len(path_ranks)
                    for k in (1, 5, 10)
                }
                path_metrics["path_mrr_at_10"] = 1.0 / min(path_hits) if path_hits else 0.0
                record = {
                    "query_id": query_id,
                    "variant": variant,
                    "query_term_count": len(terms),
                    "ranked_items": [
                        {"doc_id": str(row[0]), "path": str(row[1]), "rank": i, "score": -float(row[2])}
                        for i, row in enumerate(ranked, start=1)
                    ],
                    "relevant_doc_ids": sorted(relevant),
                    "metrics": metrics,
                    "path_diagnostics": {"gold_path_ranks": path_ranks, **path_metrics},
                    "retrieve_seconds": retrieve_seconds,
                    "total_seconds": time.perf_counter() - started,
                }
                rows.append(record)
                print(
                    f"  {query_id}: terms={len(terms)} r@10={metrics['recall_at_10']:.2f} "
                    f"mrr10={metrics['mrr_at_10']:.3f} path_mrr={path_metrics['path_mrr_at_10']:.3f} "
                    f"{record['total_seconds']:.1f}s",
                    flush=True,
                )
            keys = sorted(rows[0]["metrics"])
            summary["variants"][variant] = {
                "query_count": len(rows),
                "mean_term_count": round(sum(r["query_term_count"] for r in rows) / len(rows), 1),
                "metrics": {key: round(sum(r["metrics"][key] for r in rows) / len(rows), 4) for key in keys},
                "path_diagnostics": {
                    key: round(sum(r["path_diagnostics"][key] for r in rows) / len(rows), 4)
                    for key in ("path_recall_at_1", "path_recall_at_5", "path_recall_at_10", "path_mrr_at_10")
                },
                "retrieve_seconds_total": round(sum(r["retrieve_seconds"] for r in rows), 1),
            }
            print(json.dumps(summary["variants"][variant], indent=2), flush=True)
            records.extend(rows)
    finally:
        connection.close()

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n" for record in records),
        encoding="utf-8",
    )
    summary["dataset"] = str(args.dataset_dir)
    summary["database"] = str(args.database)
    summary["top_k"] = args.top_k
    summary["df_threshold"] = args.df_threshold
    args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(records)} records to {args.output}")


if __name__ == "__main__":
    main()
