"""Test whether LocAgent graph expansion adds value on top of BM25 file ranking.

Protocol: identical snapshot pool per query (same files, same tokenisation). The BM25
ranking stays the base signal; graph-derived file weights are added with weight beta.
Gold labels are used only at evaluation time.
"""

from __future__ import annotations

import argparse
import collections
import json
import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from scripts.locagent.structural_retrieval import (  # noqa: E402
    BM25,
    expand,
    list_snapshot_files,
    load_qrels,
    load_queries,
    tokenize,
)


def file_entities(graph) -> dict[str, list[str]]:
    out: dict[str, list[str]] = collections.defaultdict(list)
    for nid, data in graph.nodes(data=True):
        if data.get("type") in ("function", "class"):
            out[nid.split(":", 1)[0]].append(nid)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-files", type=int, default=5)
    parser.add_argument("--hops", type=int, default=1)
    parser.add_argument("--decay", type=float, default=0.5)
    parser.add_argument("--betas", nargs="*", type=float, default=[0.0, 0.25, 0.5, 1.0])
    parser.add_argument("--query-count", type=int, default=10)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--depth", type=int, default=100)
    args = parser.parse_args()

    sys.path.insert(0, str(args.locagent_src))

    manifest = json.loads((args.repos_dir / "manifest.json").read_text())
    by_query = {qid: commit for commit, info in manifest.items() for qid in info["query_ids"]}
    queries = load_queries(args.dataset_dir, args.qids, args.query_count)
    qrels = load_qrels(args.dataset_dir)

    index_cache: dict[str, tuple[list[str], BM25]] = {}
    graph_cache: dict[str, object] = {}
    per_beta: dict[float, list[dict]] = {b: [] for b in args.betas}
    for query in queries:
        qid = str(query["id"])
        commit = by_query.get(qid)
        if commit is None:
            continue
        started = time.perf_counter()
        root = Path(manifest[commit]["root"])
        if commit not in index_cache:
            files = list_snapshot_files(root)
            docs = [tokenize(f"{f}\n{(root / f).read_text(errors='replace')}") for f in files]
            index_cache[commit] = (files, BM25(docs))
        files, index = index_cache[commit]
        if commit not in graph_cache:
            with (args.graph_dir / f"{commit}.pkl").open("rb") as fh:
                graph_cache[commit] = pickle.load(fh)
        graph = graph_cache[commit]

        scores = index.scores(tokenize(str(query["text"])))
        order = sorted(range(len(files)), key=lambda i: (-scores.get(i, 0.0), files[i]))
        max_score = max([scores.get(i, 0.0) for i in order[: args.depth]] or [1.0]) or 1.0
        bm25_norm = {files[i]: scores.get(i, 0.0) / max_score for i in range(len(files))}

        ents = file_entities(graph)
        seed_files = [files[i] for i in order[: args.seed_files]]
        seed_entities = [nid for f in seed_files for nid in ents.get(f, [])]
        struct_weight: dict[str, float] = collections.defaultdict(float)
        if seed_entities:
            hop_map = expand(graph, seed_entities, args.hops, "both", ["imports", "invokes"])
            for nid, hop in hop_map.items():
                if hop == 0:
                    continue
                struct_weight[nid.split(":", 1)[0]] += args.decay ** hop

        struct_seconds = time.perf_counter() - started
        relevant = qrels.get(qid, set())
        commit_tag = f"{manifest[commit]['repo']}:{manifest[commit]['commit']}"
        for beta in args.betas:
            combined = {f: bm25_norm.get(f, 0.0) + beta * struct_weight.get(f, 0.0) for f in files}
            ranked = sorted(files, key=lambda f: (-combined[f], f))
            ids = [f"{commit_tag}:{f}" for f in ranked]
            metrics = evaluate_ranked(ids[:10], relevant, (1, 5, 10))
            per_beta[beta].append(
                {
                    "query_id": qid,
                    "beta": beta,
                    "pool": len(files),
                    "seed_files": seed_files,
                    "expanded_files": len(struct_weight),
                    "ranks": {g: (ids.index(g) + 1 if g in ids else None) for g in sorted(relevant)},
                    "metrics": {
                        **metrics,
                        "recall_at_100": evaluate_ranked(ids[:100], relevant, (100,))["recall_at_100"],
                    },
                    "ranked_top10": ids[:10],
                    "seconds": struct_seconds,
                }
            )
        print(f"{qid} pool={len(files)} expanded_files={len(struct_weight)}", flush=True)

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    summary = {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for beta, records in per_beta.items():
            agg = {k: sum(r["metrics"][k] for r in records) / len(records) for k in keys}
            summary[str(beta)] = {"queries": len(records), "aggregate_metrics": agg}
            for r in records:
                fh.write(json.dumps({**r, "variant": f"bm25+struct_beta{beta}"}, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, "summary": summary}, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
