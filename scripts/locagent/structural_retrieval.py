"""Lightweight structural retrieval on LocAgent's official repository graph.

What is reproduced from LocAgent (commit 4935b557):
  * the graph itself (`dependency_graph.build_graph`), node types
    directory/file/class/function and edges contains/imports/invokes/inherits;
  * entity search as BM25 over entity ids (`build_module_retriever_from_graph`);
  * graph expansion with `RepoDependencySearcher` hop semantics used by
    `traverse_graph_structure` (direction, hop limit, ignore test files).

What is NOT reproduced: the LLM agent loop (azure/gpt-4o, codeact/function calling),
llama-index's exact BM25 tokenizer/stemmer, and the agent's query rewriting. Every
number here is therefore reported as a structural baseline, never as "LocAgent".
"""

from __future__ import annotations

import argparse
import collections
import json
import math
import pickle
import re
import sys
import time
from pathlib import Path
from typing import Iterable

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402

STOPWORDS = set(
    "a an the and or of to in is are was were be been being it its this that these those for with on at by from as"
    " if then else when which who whom whose not no do does did has have had can could should would will may"
    " i you we they he she them their our your my me us but so than too very also into over under about".split()
)

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d+")
CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    out: list[str] = []
    for raw in TOKEN_RE.findall(text):
        for piece in raw.split("_"):
            for part in CAMEL_RE.findall(piece) or [piece]:
                low = part.lower()
                if len(low) < 2:
                    continue
                if not keep_stopwords and low in STOPWORDS:
                    continue
                out.append(low)
    return out


class BM25:
    """Okapi BM25 over an in-memory document list (k1=1.2, b=0.75, as in llama-index)."""

    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_len = [len(d) for d in docs]
        self.avg_len = (sum(self.doc_len) / len(docs)) if docs else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)
        for idx, doc in enumerate(docs):
            counts = collections.Counter(doc)
            for term, tf in counts.items():
                self.postings[term].append((idx, tf))
        self.n_docs = len(docs)

    def scores(self, query: Iterable[str]) -> dict[int, float]:
        out: dict[int, float] = collections.defaultdict(float)
        for term in set(query):
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = math.log(1.0 + (self.n_docs - len(posting) + 0.5) / (len(posting) + 0.5))
            for idx, tf in posting:
                denom = tf + self.k1 * (1 - self.b + self.b * self.doc_len[idx] / self.avg_len)
                out[idx] += idf * tf * (self.k1 + 1) / denom
        return out


def load_qrels(dataset_dir: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for row in pq.read_table(sorted((dataset_dir / "data").glob("*.parquet"))).to_pylist():
        if float(row["score"]) > 0:
            out.setdefault(str(row["query-id"]), set()).add(str(row["corpus-id"]))
    return out


def load_queries(dataset_dir: Path, ids: list[str] | None, count: int | None) -> list[dict]:
    rows = pq.read_table(sorted((dataset_dir / "queries").glob("*.parquet"))).to_pylist()
    if ids:
        wanted = set(ids)
        rows = [r for r in rows if str(r["id"]) in wanted]
    return rows[:count] if count else rows


def file_of(nid: str) -> str:
    return nid.split(":", 1)[0]


def is_test_path(path: str) -> bool:
    parts = re.split(r" |_|/", path.lower())
    return any(p.startswith("test") for p in parts)


def build_entity_index(graph, text_mode: str) -> tuple[list[str], BM25]:
    nids: list[str] = []
    docs: list[list[str]] = []
    for nid, data in graph.nodes(data=True):
        if data.get("type") == "directory":
            continue
        if is_test_path(file_of(nid)):
            continue
        nids.append(nid)
        if text_mode == "nid":
            text = nid
        else:
            code = data.get("code", "") or ""
            text = f"{nid}\n{code[:2000]}"
        docs.append(tokenize(text))
    return nids, BM25(docs)


def expand(
    graph,
    seeds: list[str],
    hops: int,
    direction: str,
    edge_types: list[str] | None = None,
) -> dict[str, int]:
    """BFS matching LocAgent's traverse_graph_structure hop/direction semantics."""
    from dependency_graph.traverse_graph import RepoDependencySearcher

    searcher = RepoDependencySearcher(graph)
    best: dict[str, int] = {}
    frontier = [(nid, 0) for nid in seeds]
    visited: set[str] = set()
    while frontier:
        nid, level = frontier.pop()
        if nid in visited:
            continue
        visited.add(nid)
        best[nid] = min(best.get(nid, 99), abs(level))
        if abs(level) >= hops:
            continue
        if level >= 0 and direction in ("downstream", "both"):
            nodes, _ = searcher.get_neighbors(
                nid, "forward", etype_filter=edge_types, ignore_test_file=True
            )
            frontier.extend((n, level + 1) for n in nodes)
        if level <= 0 and direction in ("upstream", "both"):
            nodes, _ = searcher.get_neighbors(
                nid, "backward", etype_filter=edge_types, ignore_test_file=True
            )
            frontier.extend((n, level - 1) for n in nodes)
    return best


def rank_files_from_entities(
    entity_scores: dict[str, float], hop_map: dict[str, int], decay: float
) -> list[tuple[str, float]]:
    per_file: dict[str, float] = collections.defaultdict(float)
    for nid, score in entity_scores.items():
        hop = hop_map.get(nid, 0)
        per_file[file_of(nid)] += score * (decay ** hop)
    return sorted(per_file.items(), key=lambda kv: (-kv[1], kv[0]))


def list_snapshot_files(root: Path) -> list[str]:
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-mode", choices=["nid", "code"], default="nid")
    parser.add_argument("--seeds", type=int, default=10)
    parser.add_argument("--hops", type=int, default=0)
    parser.add_argument("--direction", choices=["downstream", "upstream", "both"], default="both")
    parser.add_argument(
        "--edge-types",
        nargs="*",
        default=None,
        help="restrict traversal to these edge types (contains/imports/invokes/inherits)",
    )
    parser.add_argument("--decay", type=float, default=0.5)
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--diagnostic-depth", type=int, default=100)
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--variant", default=None)
    args = parser.parse_args()

    sys.path.insert(0, str(args.locagent_src))
    manifest = json.loads((args.repos_dir / "manifest.json").read_text())
    by_query = {
        qid: commit for commit, info in manifest.items() for qid in info["query_ids"]
    }
    queries = load_queries(args.dataset_dir, args.qids, args.query_count)
    qrels = load_qrels(args.dataset_dir)
    edge_tag = "all" if not args.edge_types else "-".join(args.edge_types)
    variant = args.variant or (
        f"seed-{args.seed_mode}_k{args.seeds}_hop{args.hops}_{args.direction}_{edge_tag}"
    )

    graph_cache: dict[str, object] = {}
    index_cache: dict[str, tuple[list[str], BM25]] = {}
    pool_cache: dict[str, list[str]] = {}
    records = []
    for position, query in enumerate(queries, start=1):
        qid = str(query["id"])
        commit = by_query.get(qid)
        if commit is None:
            print(f"skip {qid}: no snapshot")
            continue
        started = time.perf_counter()
        if commit not in graph_cache:
            graph_path = args.graph_dir / f"{commit}.pkl"
            if not graph_path.exists():
                print(f"skip {qid}: graph not built ({commit[:8]})")
                continue
            with graph_path.open("rb") as fh:
                graph_cache[commit] = pickle.load(fh)
        graph = graph_cache[commit]
        if (commit, args.seed_mode) not in index_cache:
            index_cache[(commit, args.seed_mode)] = build_entity_index(graph, args.seed_mode)
        nids, index = index_cache[(commit, args.seed_mode)]
        seed_started = time.perf_counter()
        scores = index.scores(tokenize(str(query["text"])))
        seed_seconds = time.perf_counter() - seed_started
        ranked_idx = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[: args.seeds]
        seed_nids = [nids[i] for i, _ in ranked_idx]
        seed_scores = {nids[i]: score for i, score in ranked_idx}

        expand_started = time.perf_counter()
        if args.hops > 0 and seed_nids:
            hop_map = expand(graph, seed_nids, args.hops, args.direction, args.edge_types)
            entity_scores = {nid: seed_scores.get(nid, 0.0) for nid in hop_map}
            for nid in seed_nids:
                entity_scores[nid] = max(entity_scores.get(nid, 0.0), seed_scores[nid])
        else:
            hop_map = {nid: 0 for nid in seed_nids}
            entity_scores = dict(seed_scores)
        expand_seconds = time.perf_counter() - expand_started

        ranked_files = rank_files_from_entities(entity_scores, hop_map, args.decay)
        # Rank the complete snapshot: files the structural pass never touched keep score 0.
        if commit not in pool_cache:
            pool_cache[commit] = list_snapshot_files(Path(manifest[commit]["root"]))
        scored_paths = {path for path, _ in ranked_files}
        ranked_files = ranked_files + [(p, 0.0) for p in pool_cache[commit] if p not in scored_paths]
        ranked_ids = [f"{manifest[commit]['repo']}:{manifest[commit]['commit']}:{path}" for path, _ in ranked_files]
        ranked_items = [
            {"rank": rank, "doc_id": doc_id, "path": path, "score": score}
            for rank, ((path, score), doc_id) in enumerate(zip(ranked_files, ranked_ids), start=1)
        ][: args.diagnostic_depth]
        relevant = qrels.get(qid, set())
        top_k = [item["doc_id"] for item in ranked_items[: args.top_k]]
        metrics = evaluate_ranked(top_k, relevant, (1, 5, 10))
        deep = [r["doc_id"] for r in ranked_items]
        metrics["recall_at_100"] = evaluate_ranked(deep, relevant, (100,))["recall_at_100"]
        gold_ranks = {g: (deep.index(g) + 1 if g in deep else None) for g in sorted(relevant)}
        records.append(
            {
                "query_id": qid,
                "variant": variant,
                "method": "locagent_graph_structural_baseline",
                "commit": commit,
                "candidate_scope": "repo_snapshot_at_base_commit",
                "candidate_files": len(ranked_files),
                "seed_mode": args.seed_mode,
                "seeds": args.seeds,
                "hops": args.hops,
                "direction": args.direction,
                "edge_types": args.edge_types,
                "seed_nodes": seed_nids,
                "expanded_nodes": len(entity_scores),
                "ranked_items": ranked_items[: args.top_k],
                "relevant_doc_ids": sorted(relevant),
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
                "seed_seconds": seed_seconds,
                "expand_seconds": expand_seconds,
                "total_seconds": time.perf_counter() - started,
            }
        )
        print(
            f"{position}/{len(queries)} {qid} seeds={len(seed_nids)} files={len(ranked_files)} "
            f"r@10={metrics['recall_at_10']:.3f} seeds_s={seed_seconds:.2f}",
            flush=True,
        )

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    aggregate = {
        "variant": variant,
        "queries": len(records),
        "aggregate_metrics": {
            k: (sum(r["metrics"][k] for r in records) / len(records)) if records else 0.0 for k in keys
        },
        "mean_total_seconds": (sum(r["total_seconds"] for r in records) / len(records)) if records else 0.0,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for record in records:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, **aggregate}, ensure_ascii=False) + "\n")
    print(json.dumps(aggregate, indent=2))


if __name__ == "__main__":
    main()
