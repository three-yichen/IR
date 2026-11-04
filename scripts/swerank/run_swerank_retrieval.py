"""Reproduce the official SweRankEmbed retriever on the SWEbenchCodeRetrieval corpus.

The official repository (SalesforceAIResearch/SweRank, commit recorded in
SWERANK_REPRODUCTION.md) ships `src/eval_beir_sbert_canonical.py`, which:

* loads `SentenceTransformer(model, trust_remote_code=True)`,
* sets `max_seq_length=args.sequence_length` (default 1024),
* prefixes queries with "Represent this query for searching relevant code: ",
* scores with `score_function="dot"` on `normalize_embeddings=True` output (cosine).

This script keeps those elements and replaces the per-instance BEIR corpus with the
58,058-file global corpus used by the BM25 baseline, so both methods are ranked over
exactly the same candidate set and evaluated with the same metric code.

Stages
------
1. encode-docs : resumable, disk-backed (npy memmap, float16) document embeddings.
2. retrieve    : query encoding + exact cosine top-k over the memmap.
3. evaluate    : offline metrics, gold labels read only after ranking is written.

Gold labels never enter encoding, indexing or ranking.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pyarrow.dataset as ds
import pyarrow.parquet as pq
import torch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402

QUERY_PREFIX = "Represent this query for searching relevant code: "


def log(stage: str, message: str, handle=None) -> None:
    line = f"{datetime.now().strftime('%H:%M:%S')} [{stage:>9}] {message}"
    print(line, flush=True)
    if handle is not None:
        handle.write(line + "\n")
        handle.flush()


def max_rss_gb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0 / 1024.0


def corpus_paths(dataset_dir: Path) -> list[Path]:
    paths = sorted((dataset_dir / "corpus").glob("*.parquet"))
    if not paths:
        raise SystemExit(f"No corpus parquet under {dataset_dir / 'corpus'}")
    return paths


def iter_corpus(dataset_dir: Path, batch_size: int) -> Iterable[tuple[list[str], list[str], list[str]]]:
    scanner = ds.dataset(corpus_paths(dataset_dir), format="parquet").scanner(
        columns=["id", "title", "text"], batch_size=batch_size
    )
    for batch in scanner.to_batches():
        yield (
            batch.column("id").to_pylist(),
            batch.column("title").to_pylist(),
            batch.column("text").to_pylist(),
        )


def doc_input(path: str, text: str, with_path: bool) -> str:
    if with_path:
        return f"# file: {path}\n{text}"
    return text


def load_model(model_path: str, seq_len: int, threads: int, dtype: str):
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(threads)
    model = SentenceTransformer(model_path, trust_remote_code=True, device="cpu")
    model.max_seq_length = seq_len
    if dtype == "bfloat16":
        model = model.to(torch.bfloat16)
    model.eval()
    return model


def encode_docs(args: argparse.Namespace, handle) -> dict[str, Any]:
    cache = Path(args.cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    tag = f"seq{args.seq_len}_path{int(args.with_path)}"
    emb_path = cache / f"docs_{tag}.npy"
    ids_path = cache / f"docs_ids.json"
    prog_path = cache / f"docs_{tag}.progress.json"

    total = sum(pq.ParquetFile(p).metadata.num_rows for p in corpus_paths(Path(args.dataset_dir)))
    if args.max_docs is not None:
        total = min(total, args.max_docs)

    if ids_path.exists() and json.loads(ids_path.read_text())["count"] == total:
        doc_ids = json.loads(ids_path.read_text())["ids"]
    else:
        doc_ids = []
        for ids, _, _ in iter_corpus(Path(args.dataset_dir), 4096):
            doc_ids.extend(ids)
        doc_ids = doc_ids[:total]
        ids_path.write_text(json.dumps({"count": len(doc_ids), "ids": doc_ids}))

    dim = 768
    if emb_path.exists():
        emb = np.load(emb_path, mmap_mode="r+")
        if emb.shape != (total, dim):
            raise SystemExit(f"{emb_path} has shape {emb.shape}, expected {(total, dim)}")
    else:
        emb = np.lib.format.open_memmap(emb_path, mode="w+", dtype=np.float16, shape=(total, dim))
    start_index = 0
    if prog_path.exists():
        start_index = int(json.loads(prog_path.read_text())["next_index"])
    if start_index >= total:
        log("encode-docs", f"cache complete: {total} docs at {emb_path}", handle)
        return {"embedded_docs": total, "cache": str(emb_path), "resumed_from": start_index}

    log(
        "encode-docs",
        f"model={args.model_path} docs={total} start_index={start_index} seq_len={args.seq_len} "
        f"batch={args.batch_size} dtype={args.dtype} threads={args.threads} path_prefix={args.with_path}",
        handle,
    )
    model = load_model(args.model_path, args.seq_len, args.threads, args.dtype)

    cursor = 0
    started = time.perf_counter()
    done_at_start = start_index
    last_log = started
    for ids, titles, texts in iter_corpus(Path(args.dataset_dir), 512):
        n = len(ids)
        if cursor + n <= start_index:
            cursor += n
            continue
        local_start = max(0, start_index - cursor)
        for offset in range(local_start, n, args.batch_size):
            stop = min(n, offset + args.batch_size)
            batch_inputs = [
                doc_input(titles[i], texts[i], args.with_path)
                for i in range(offset, stop)
            ]
            vectors = model.encode(
                batch_inputs,
                batch_size=args.batch_size,
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False,
            )
            global_start = cursor + offset
            emb[global_start : global_start + len(vectors)] = vectors.astype(np.float16)
            prog_path.write_text(json.dumps({"next_index": global_start + len(vectors)}))
            done = global_start + len(vectors)
            now = time.perf_counter()
            if now - last_log >= 15.0:
                rate = (done - done_at_start) / max(now - started, 1e-9)
                eta = (total - done) / max(rate, 1e-9)
                log(
                    "encode-docs",
                    f"{done}/{total} ({100.0 * done / total:.1f}%) {rate:.2f} docs/s "
                    f"eta {eta / 60:.1f} min rss {max_rss_gb():.2f} GB",
                    handle,
                )
                last_log = now
        cursor += n
        if cursor >= total:
            break
    emb.flush()
    elapsed = time.perf_counter() - started
    log(
        "encode-docs",
        f"done {total} docs in {elapsed:.1f}s ({(total - done_at_start) / elapsed:.2f} docs/s) "
        f"rss {max_rss_gb():.2f} GB",
        handle,
    )
    return {
        "embedded_docs": total,
        "cache": str(emb_path),
        "resumed_from": start_index,
        "encode_seconds": elapsed,
        "docs_per_second": (total - done_at_start) / elapsed,
        "peak_rss_gb": max_rss_gb(),
    }


def load_queries(dataset_dir: Path, count: int, qids: list[str] | None) -> list[dict[str, Any]]:
    rows = pq.read_table(sorted((dataset_dir / "queries").glob("*.parquet"))).to_pylist()
    if qids:
        wanted = set(qids)
        rows = [r for r in rows if str(r["id"]) in wanted]
    return rows[:count] if count else rows


def load_qrels(dataset_dir: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for row in pq.read_table(sorted((dataset_dir / "data").glob("*.parquet"))).to_pylist():
        if float(row["score"]) > 0:
            out.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    return out


def retrieve(args: argparse.Namespace, handle, doc_meta: dict[str, Any]) -> dict[str, Any]:
    cache = Path(args.cache_dir)
    tag = f"seq{args.seq_len}_path{int(args.with_path)}"
    emb_path = cache / f"docs_{tag}.npy"
    doc_ids: list[str] = json.loads((cache / "docs_ids.json").read_text())["ids"]
    titles = {
        str(r["id"]): str(r["title"])
        for r in pq.read_table(corpus_paths(Path(args.dataset_dir)), columns=["id", "title"]).to_pylist()
    }
    emb = np.load(emb_path, mmap_mode="r")
    if len(doc_ids) != emb.shape[0]:
        raise SystemExit(f"doc id count {len(doc_ids)} != embedding rows {emb.shape[0]}")

    model = load_model(args.model_path, args.seq_len, args.threads, args.dtype)
    queries = load_queries(Path(args.dataset_dir), args.query_count, args.qids)
    pool_by_query: dict[str, set[str]] = {}
    if args.pool_manifest:
        manifest = json.loads(args.pool_manifest.read_text())
        for info in manifest.values():
            root = Path(info["root"])
            files = sorted(
                str(p.relative_to(root)).replace("\\", "/") for p in root.rglob("*") if p.is_file()
            )
            pool_ids = {f"{info['repo']}:{info['commit']}:{f}" for f in files}
            for qid in info["query_ids"]:
                pool_by_query[str(qid)] = pool_ids
    id_to_row = {d: i for i, d in enumerate(doc_ids)} if pool_by_query else {}
    log(
        "retrieve",
        f"queries={len(queries)} candidate_docs={len(doc_ids)} top_k={args.top_k} "
        f"pool={'repo_snapshot' if args.pool_manifest else 'global'}",
        handle,
    )

    q_started = time.perf_counter()
    q_vectors = model.encode(
        [QUERY_PREFIX + str(q["text"]) for q in queries],
        batch_size=args.query_batch_size,
        normalize_embeddings=True,
        convert_to_numpy=True,
        show_progress_bar=False,
    ).astype(np.float32)
    query_encode_seconds = time.perf_counter() - q_started
    log("retrieve", f"query encoding {query_encode_seconds:.2f}s for {len(queries)} queries", handle)

    qrels = load_qrels(Path(args.dataset_dir))
    depth = max(args.top_k, args.diagnostic_depth)
    records: list[dict[str, Any]] = []
    search_total = 0.0
    chunk = 16384
    for position, query in enumerate(queries, start=1):
        qid = str(query["id"])
        started = time.perf_counter()
        qv = q_vectors[position - 1]
        best_scores = np.full(depth, -np.inf, dtype=np.float32)
        best_idx = np.full(depth, -1, dtype=np.int64)
        pool_rows: np.ndarray | None = None
        if pool_by_query:
            allowed = pool_by_query.get(qid, set())
            rows = np.array(sorted(id_to_row[d] for d in allowed if d in id_to_row), dtype=np.int64)
            pool_rows = rows
            scores = np.asarray(emb[rows], dtype=np.float32) @ qv
            if scores.size:
                take = min(depth, scores.size)
                cand = np.argpartition(-scores, take - 1)[:take]
                order = cand[np.argsort(-scores[cand])]
                best_scores = scores[order]
                best_idx = rows[order]
        for start in (range(0, len(doc_ids), chunk) if pool_rows is None else []):
            block = np.asarray(emb[start : start + chunk], dtype=np.float32)
            scores = block @ qv
            if scores.size == 0:
                continue
            take = min(depth, scores.size)
            cand = np.argpartition(-scores, take - 1)[:take]
            cand_scores = scores[cand]
            merged_scores = np.concatenate([best_scores, cand_scores])
            merged_idx = np.concatenate([best_idx, cand + start])
            order = np.argsort(-merged_scores)[:depth]
            best_scores = merged_scores[order]
            best_idx = merged_idx[order]
        search_seconds = time.perf_counter() - started
        search_total += search_seconds

        ranked = [
            {
                "rank": rank,
                "doc_id": doc_ids[int(idx)],
                "path": titles.get(doc_ids[int(idx)], ""),
                "score": float(score),
            }
            for rank, (idx, score) in enumerate(zip(best_idx, best_scores), start=1)
            if idx >= 0
        ]
        ranked_ids = [item["doc_id"] for item in ranked]
        top_k_ids = ranked_ids[: args.top_k]
        relevant = qrels.get(qid, set())
        metrics = evaluate_ranked(top_k_ids, relevant, (1, 5, 10))
        metrics["recall_at_100"] = evaluate_ranked(ranked_ids[:100], relevant, (100,))["recall_at_100"]
        first_rank = next(
            (r for r, d in enumerate(top_k_ids, start=1) if d in relevant), None
        )
        gold_ranks = {
            gold: (ranked_ids.index(gold) + 1 if gold in ranked_ids else None)
            for gold in sorted(relevant)
        }
        records.append(
            {
                "query_id": qid,
                "query_text": str(query["text"]),
                "method": "swerank_embed_small_cosine",
                "model_path": args.model_path,
                "granularity": "file",
                "candidate_scope": "repo_snapshot_at_base_commit"
                if pool_by_query
                else "all_corpus_documents",
                "candidate_count": len(doc_ids),
                "seq_len": args.seq_len,
                "with_path_prefix": args.with_path,
                "ranked_items": ranked[: args.top_k],
                "relevant_doc_ids": sorted(relevant),
                "first_relevant_rank_in_top_k": first_rank,
                "ranks": gold_ranks,
                "metrics": {
                    "recall_at_1": metrics["recall_at_1"],
                    "recall_at_5": metrics["recall_at_5"],
                    "recall_at_10": metrics["recall_at_10"],
                    "hit_at_1": metrics["hit_at_1"],
                    "hit_at_5": metrics["hit_at_5"],
                    "hit_at_10": metrics["hit_at_10"],
                    "mrr_at_10": metrics["mrr_at_10"],
                    "ndcg_at_5": metrics["ndcg_at_5"],
                    "ndcg_at_10": metrics["ndcg_at_10"],
                    "recall_at_100": metrics["recall_at_100"],
                },
                "search_seconds": search_seconds,
            }
        )
        log(
            "retrieve",
            f"{position}/{len(queries)} {qid} top_k={len(top_k_ids)} search {search_seconds:.3f}s "
            f"r@10={metrics['recall_at_10']:.3f}",
            handle,
        )

    keys = [
        "recall_at_1",
        "recall_at_5",
        "recall_at_10",
        "hit_at_1",
        "hit_at_5",
        "hit_at_10",
        "mrr_at_10",
        "ndcg_at_5",
        "ndcg_at_10",
        "recall_at_100",
    ]
    aggregate = {
        "queries": len(records),
        "method": "swerank_embed_small_cosine",
        "candidate_count": len(doc_ids),
        "top_k": args.top_k,
        "seq_len": args.seq_len,
        "aggregate_metrics": {
            k: float(np.mean([r["metrics"][k] for r in records])) if records else 0.0 for k in keys
        },
        "timing": {
            "doc_encode_seconds": doc_meta.get("encode_seconds"),
            "query_encode_seconds": query_encode_seconds,
            "mean_search_seconds": search_total / max(len(records), 1),
            "query_encode_mean_seconds": query_encode_seconds / max(len(records), 1),
        },
        "peak_rss_gb": max_rss_gb(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    return {"records": records, "aggregate": aggregate}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--model-path", required=True)
    parser.add_argument("--cache-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--log-file", type=Path, default=None)
    parser.add_argument("--stage", choices=["encode", "search", "all"], default="all")
    parser.add_argument("--seq-len", type=int, default=1024)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--query-batch-size", type=int, default=8)
    parser.add_argument("--threads", type=int, default=20)
    parser.add_argument("--dtype", choices=["float32", "bfloat16"], default="float32")
    parser.add_argument("--no-path-prefix", dest="with_path", action="store_false")
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--qids-file", type=Path, default=None, help="JSON list of query ids")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--diagnostic-depth", type=int, default=100)
    parser.add_argument("--max-docs", type=int, default=None)
    parser.add_argument(
        "--pool-manifest",
        type=Path,
        default=None,
        help="restrict each query to its repo snapshot (manifest.json from export_snapshots.py)",
    )
    args = parser.parse_args()
    if args.qids_file is not None:
        args.qids = json.loads(args.qids_file.read_text())

    handle = None
    if args.log_file is not None:
        args.log_file.parent.mkdir(parents=True, exist_ok=True)
        handle = args.log_file.open("a", encoding="utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)

    doc_meta: dict[str, Any] = {}
    if args.stage in ("encode", "all"):
        doc_meta = encode_docs(args, handle)
        if args.stage == "encode":
            return
    result = retrieve(args, handle, doc_meta)
    with args.output.open("w", encoding="utf-8") as fh:
        for record in result["records"]:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, **result["aggregate"]}, ensure_ascii=False) + "\n")
    log("evaluate", json.dumps(result["aggregate"]["aggregate_metrics"]), handle)


if __name__ == "__main__":
    main()
