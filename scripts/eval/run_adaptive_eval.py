"""Run A/B/C/D retrieval and two-tier ablations on real queries.

Scopes are kept separate: version means the query's own base-commit snapshot;
global means all 58,058 corpus documents. Gold labels are used only by the
evaluator after rankings exist. Routing thresholds are never fitted here.
"""

from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "scripts"))

from app import evidence as ev_mod  # noqa: E402
from app.graph import expand_files  # noqa: E402
from app.index import DATASET, WORK, DenseStore, SnapshotIndex, load_manifest  # noqa: E402
from app.search import Encoder, _cosine_rows, _rrf  # noqa: E402
from app.text import tokenize  # noqa: E402
from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from run_swebench_fts5 import bm25_top_k, fts_query  # noqa: E402

QUERIES = DATASET / "queries/queries-00000-of-00001.parquet"
FTS5 = WORK / "results/swebench_fts5.sqlite"
CONDITIONS = ("bm25", "dense", "fuse", "adaptive")
KEYS = (
    "recall_at_1", "recall_at_5", "recall_at_10", "recall_at_20",
    "mrr_at_10", "ndcg_at_10", "recall_at_100",
)


def load_qrels() -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for path in sorted((DATASET / "data").glob("*.parquet")):
        for row in pq.read_table(path).to_pylist():
            if float(row["score"]) > 0:
                out[str(row["query-id"])].add(str(row["corpus-id"]))
    return out


def metric_block(ranked: list[str], relevant: set[str]) -> dict:
    m = evaluate_ranked(ranked[:100], relevant, (1, 5, 10, 20, 100))
    return {key: round(float(m.get(key, 0.0)), 4) for key in KEYS}


def mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 4) if values else 0.0


def bootstrap(values: list[float], seed: int = 20261104, draws: int = 5000) -> dict:
    if not values:
        return {"mean": 0.0, "lo": 0.0, "hi": 0.0}
    rng = random.Random(seed)
    n = len(values)
    samples = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(draws))
    return {
        "mean": round(sum(values) / n, 4),
        "lo": round(samples[int(0.025 * draws)], 4),
        "hi": round(samples[int(0.975 * draws) - 1], 4),
    }


def path_coverage(gold: set[str], available_paths: set[str], paths: set[str]) -> dict:
    all_paths = {g.split(":", 2)[-1] for g in gold}
    reachable = all_paths & available_paths
    return {
        "all_gold": round(len(all_paths & paths) / len(all_paths), 4) if all_paths else 0.0,
        "attainable": round(len(reachable & paths) / len(reachable), 4) if reachable else 0.0,
        "attainable_gold_files": len(reachable),
        "all_gold_files": len(all_paths),
    }


def version_run(queries: list[dict], qrels: dict, output: Path, top_k: int, budget: int, depth: int) -> None:
    manifest = load_manifest()
    by_query = {qid: key for key, info in manifest.items() for qid in info["query_ids"]}
    rows: list[dict] = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fh:
        for query in queries:
            qid = str(query["id"])
            key = by_query.get(qid)
            if key is None:
                print("skip", qid, "no snapshot", flush=True)
                continue
            index = SnapshotIndex.get(key)
            text = str(query["text"])
            ev = ev_mod.extract(text)
            routing = ev_mod.route(ev, dense_available=DenseStore.get().available)
            relevant = qrels.get(qid, set())

            t0 = time.perf_counter()
            before = index.bm25_build_seconds
            bm25_paths = index.bm25.rank(tokenize(text), index.files, min(depth, len(index.files)))
            bm25_build = index.bm25_build_seconds - before
            t_bm25 = time.perf_counter()
            loaded = Encoder.is_loaded()
            qvec = Encoder.encode_query(text)
            t_encode = time.perf_counter()
            dense_paths = _cosine_rows(index, qvec)[:depth]
            t_dense = time.perf_counter()
            fuse_paths = _rrf([(bm25_paths, 0.5), (dense_paths, 0.5)])
            adaptive_paths = _rrf([(bm25_paths, routing.w_bm25), (dense_paths, routing.w_dense)])
            t_fuse = time.perf_counter()

            def doc_ids(pairs):
                return [f"{index.repo}:{index.commit}:{path}" for path, _ in pairs]

            rankings = {
                "bm25": doc_ids(bm25_paths),
                "dense": doc_ids(dense_paths),
                "fuse": doc_ids(fuse_paths),
                "adaptive": doc_ids(adaptive_paths),
            }
            t_expand = time.perf_counter()
            adaptive_expanded = expand_files(
                index.graph, [p for p, _ in adaptive_paths[:top_k]], hops=1, max_results=budget
            )
            fuse_expanded = expand_files(
                index.graph, [p for p, _ in fuse_paths[:top_k]], hops=1, max_results=budget
            )
            t_expanded = time.perf_counter()

            available_paths = set(index.files)
            adaptive_top = [p for p, _ in adaptive_paths[:top_k]]
            fuse_top = [p for p, _ in fuse_paths[:top_k]]
            adaptive_flat = [p for p, _ in adaptive_paths[: top_k + budget]]
            fuse_flat = [p for p, _ in fuse_paths[: top_k + budget]]
            adaptive_two = set(adaptive_top) | {item["path"] for item in adaptive_expanded}
            fuse_two = set(fuse_top) | {item["path"] for item in fuse_expanded}

            record = {
                "query_id": qid,
                "scope": "version",
                "repo": index.repo,
                "snapshot_files": len(index.files),
                "evidence": ev.to_dict(),
                "routing": routing.to_dict(),
                "conditions": {
                    method: {"metrics": metric_block(rankings[method], relevant), "top10": rankings[method][:10]}
                    for method in CONDITIONS
                },
                "ablations": {
                    "adaptive_ranked10": {
                        "paths": adaptive_top, "candidate_budget": top_k,
                        **path_coverage(relevant, available_paths, set(adaptive_top)),
                    },
                    "adaptive_flat20": {
                        "paths": adaptive_flat, "candidate_budget": top_k + budget,
                        **path_coverage(relevant, available_paths, set(adaptive_flat)),
                    },
                    "adaptive_two_tier": {
                        "paths": sorted(adaptive_two),
                        "expanded": [item["path"] for item in adaptive_expanded],
                        "candidate_budget": top_k + budget,
                        **path_coverage(relevant, available_paths, adaptive_two),
                    },
                    "fuse_flat20": {
                        "paths": fuse_flat, "candidate_budget": top_k + budget,
                        **path_coverage(relevant, available_paths, set(fuse_flat)),
                    },
                    "fuse_two_tier": {
                        "paths": sorted(fuse_two),
                        "expanded": [item["path"] for item in fuse_expanded],
                        "candidate_budget": top_k + budget,
                        **path_coverage(relevant, available_paths, fuse_two),
                    },
                },
                "timing": {
                    "bm25_index_s": round(bm25_build, 3),
                    "bm25_query_s": round(t_bm25 - t0, 3),
                    "dense_encode_s": round(t_encode - t_bm25, 3),
                    "encoder_load_s": round(Encoder.load_seconds, 3) if not loaded else 0.0,
                    "dense_score_s": round(t_dense - t_encode, 3),
                    "fuse_s": round(t_fuse - t_dense, 3),
                    "expand_s": round(t_expanded - t_expand, 3),
                    "total_s": round(t_expanded - t0, 3),
                },
                "coverage": index.coverage(),
            }
            rows.append(record)
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            m = record["conditions"]
            print(
                f"{qid} route={routing.rule} files={len(index.files)} "
                f"R10 bm25={m['bm25']['metrics']['recall_at_10']:.2f} "
                f"fuse={m['fuse']['metrics']['recall_at_10']:.2f} "
                f"adapt={m['adaptive']['metrics']['recall_at_10']:.2f} "
                f"two-tier={record['ablations']['adaptive_two_tier']['attainable']:.2f}",
                flush=True,
            )
    summarize(rows, output, "version")


def global_run(queries: list[dict], qrels: dict, output: Path, top_k: int, depth: int) -> None:
    store = DenseStore.get()
    if not store.available or not FTS5.exists():
        raise SystemExit("global evaluation needs dense embeddings and the FTS5 index")
    matrix, ids = store.matrix, store.ids
    conn = sqlite3.connect(f"file:{FTS5}?mode=ro", uri=True)
    conn.execute("PRAGMA cache_size=-262144")
    rows: list[dict] = []
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as fh:
        for query in queries:
            qid = str(query["id"])
            text = str(query["text"])
            ev = ev_mod.extract(text)
            routing = ev_mod.route(ev, dense_available=True)
            relevant = qrels.get(qid, set())
            t0 = time.perf_counter()
            hits = bm25_top_k(conn, fts_query(text), depth)
            bm25_pairs = [(str(doc_id), -float(score)) for doc_id, _path, score in hits]
            t_bm25 = time.perf_counter()
            loaded = Encoder.is_loaded()
            qvec = Encoder.encode_query(text)
            t_encode = time.perf_counter()
            scores = np.empty(len(ids), dtype=np.float32)
            for start in range(0, len(ids), 16384):
                block = np.asarray(matrix[start : start + 16384], dtype=np.float32) @ qvec
                scores[start : start + len(block)] = block
            k = min(depth, len(ids))
            top = np.argpartition(-scores, k - 1)[:k]
            top = top[np.argsort(-scores[top])]
            dense_pairs = [(ids[i], float(scores[i])) for i in top]
            t_dense = time.perf_counter()
            fuse_pairs = _rrf([(bm25_pairs, 0.5), (dense_pairs, 0.5)])
            adaptive_pairs = _rrf([(bm25_pairs, routing.w_bm25), (dense_pairs, routing.w_dense)])
            t_fuse = time.perf_counter()
            rankings = {
                "bm25": [d for d, _ in bm25_pairs],
                "dense": [d for d, _ in dense_pairs],
                "fuse": [d for d, _ in fuse_pairs],
                "adaptive": [d for d, _ in adaptive_pairs],
            }
            record = {
                "query_id": qid,
                "scope": "global",
                "repo": qid.rsplit("-", 1)[0],
                "evidence": ev.to_dict(),
                "routing": routing.to_dict(),
                "conditions": {
                    method: {"metrics": metric_block(rankings[method], relevant), "top10": rankings[method][:10]}
                    for method in CONDITIONS
                },
                "ablations": {
                    "note": "global pool has no single-repository graph; expansion is evaluated in version scope",
                    "adaptive_flat20": {
                        "candidate_budget": top_k + 10,
                        "attainable": metric_block(rankings["adaptive"][: top_k + 10], relevant)["recall_at_20"],
                    },
                },
                "timing": {
                    "bm25_s": round(t_bm25 - t0, 3),
                    "dense_encode_s": round(t_encode - t_bm25, 3),
                    "encoder_load_s": round(Encoder.load_seconds, 3) if not loaded else 0.0,
                    "dense_score_s": round(t_dense - t_encode, 3),
                    "fuse_s": round(t_fuse - t_dense, 3),
                    "total_s": round(t_fuse - t0, 3),
                },
            }
            rows.append(record)
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            m = record["conditions"]
            print(
                f"{qid} route={routing.rule} "
                f"R10 bm25={m['bm25']['metrics']['recall_at_10']:.2f} "
                f"dense={m['dense']['metrics']['recall_at_10']:.2f} "
                f"fuse={m['fuse']['metrics']['recall_at_10']:.2f} "
                f"adapt={m['adaptive']['metrics']['recall_at_10']:.2f}",
                flush=True,
            )
    summarize(rows, output, "global")


def summarize(rows: list[dict], output: Path, scope: str) -> None:
    if not rows:
        return
    summary = {"scope": scope, "queries": len(rows), "route_version": ev_mod.ROUTE_VERSION}
    summary["routing_counts"] = dict(Counter(r["routing"]["rule"] for r in rows))
    summary["conditions"] = {
        method: {key: mean([r["conditions"][method]["metrics"][key] for r in rows]) for key in KEYS}
        for method in CONDITIONS
    }
    if scope == "version":
        names = ("adaptive_ranked10", "adaptive_flat20", "adaptive_two_tier", "fuse_flat20", "fuse_two_tier")
        summary["ablations"] = {
            name: {
                "coverage_all_gold": mean([r["ablations"][name]["all_gold"] for r in rows]),
                "coverage_attainable": mean([r["ablations"][name]["attainable"] for r in rows]),
                "candidate_budget": rows[0]["ablations"][name].get("candidate_budget", 10),
            }
            for name in names
        }
        summary["routing_delta_recall10"] = round(
            summary["conditions"]["adaptive"]["recall_at_10"]
            - summary["conditions"]["fuse"]["recall_at_10"], 4
        )
        summary["structure_delta_attainable"] = round(
            summary["ablations"]["adaptive_two_tier"]["coverage_attainable"]
            - summary["ablations"]["adaptive_flat20"]["coverage_attainable"], 4
        )
        summary["paired_adaptive_minus_fuse"] = {
            "recall_at_10": bootstrap([
                r["conditions"]["adaptive"]["metrics"]["recall_at_10"]
                - r["conditions"]["fuse"]["metrics"]["recall_at_10"] for r in rows
            ]),
            "mrr_at_10": bootstrap([
                r["conditions"]["adaptive"]["metrics"]["mrr_at_10"]
                - r["conditions"]["fuse"]["metrics"]["mrr_at_10"] for r in rows
            ]),
        }
    else:
        summary["ablations"] = {"note": "expansion unavailable in global pool"}
        by_repo: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_repo[r["repo"]].append(r)
        summary["per_repo_recall_at_10"] = {
            repo: {"queries": len(subset), **{
                method: mean([s["conditions"][method]["metrics"]["recall_at_10"] for s in subset])
                for method in CONDITIONS
            }}
            for repo, subset in sorted(by_repo.items())
        }
    summary["latency_seconds"] = {
        key: mean([r["timing"].get(key, 0.0) for r in rows]) for key in rows[0]["timing"]
    }
    summary["route_definitions"] = {
        "R1": ">=3 code symbols, or traceback+symbol, or path+2 symbols -> BM25 0.70 / dense 0.30",
        "R2": "<=1 code symbol, no paths/errors, >=300 words -> BM25 0.30 / dense 0.70",
        "R3": "mixed or weak evidence (default) -> BM25 0.50 / dense 0.50",
    }
    output.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False))
    print(json.dumps(summary, indent=2), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", choices=["version", "global"], required=True)
    parser.add_argument("--qids-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--expand-budget", type=int, default=10)
    parser.add_argument("--candidate-depth", type=int, default=200)
    args = parser.parse_args()
    qids = set(json.loads(args.qids_file.read_text(encoding="utf-8-sig")))
    queries = sorted((r for r in pq.read_table(QUERIES).to_pylist() if str(r["id"]) in qids), key=lambda r: str(r["id"]))
    qrels = load_qrels()
    if args.scope == "version":
        version_run(queries, qrels, args.output, args.top_k, args.expand_budget, args.candidate_depth)
    else:
        global_run(queries, qrels, args.output, args.top_k, args.candidate_depth)


if __name__ == "__main__":
    main()

