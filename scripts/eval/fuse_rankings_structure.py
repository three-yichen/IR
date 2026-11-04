"""Fuse any base ranking (BM25 or dense) with LocAgent graph expansion.

Base ranking: a JSONL produced by `run_pool_bm25.py` or the dense pool run, with one
line per query containing `query_id`, `ranked_items` (rank, path, score) and
`candidate_files`.

Graph signal per query: expand from the entities of the top-S base-ranked files
through imports/invokes (both directions, `--hops`), then add decay**hop to the file
weights. Final score = normalised base score + beta * structural weight.
"""

from __future__ import annotations

import argparse
import collections
import json
import pickle
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ir_tool.evaluation import evaluate_ranked  # noqa: E402
from scripts.eval.fuse_bm25_structure import file_entities  # noqa: E402
from scripts.locagent.structural_retrieval import expand, load_qrels  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--base-results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed-files", type=int, default=5)
    parser.add_argument("--hops", type=int, default=1)
    parser.add_argument("--decay", type=float, default=0.5)
    parser.add_argument("--betas", nargs="*", type=float, default=[0.0, 0.25, 0.5, 1.0])
    args = parser.parse_args()
    sys.path.insert(0, str(args.locagent_src))

    manifest = json.loads((args.repos_dir / "manifest.json").read_text())
    by_query = {qid: commit for commit, info in manifest.items() for qid in info["query_ids"]}
    qrels = load_qrels(args.dataset_dir)
    base_records = [json.loads(l) for l in args.base_results.read_text().splitlines() if l.strip()]
    base_records = [r for r in base_records if not r.get("aggregate")]

    graph_cache: dict[str, object] = {}
    per_beta: dict[float, list[dict]] = {b: [] for b in args.betas}
    for record in base_records:
        qid = record["query_id"]
        commit = by_query.get(qid)
        if commit is None:
            continue
        if commit not in graph_cache:
            with (args.graph_dir / f"{commit}.pkl").open("rb") as fh:
                graph_cache[commit] = pickle.load(fh)
        graph = graph_cache[commit]
        ents = file_entities(graph)

        ranked = record["ranked_items"]
        paths = [item["path"] for item in ranked]
        scores = [float(item.get("score", 0.0)) for item in ranked]
        lo, hi = (min(scores), max(scores)) if scores else (0.0, 1.0)
        span = (hi - lo) or 1.0
        base = {p: (s - lo) / span for p, s in zip(paths, scores)}

        seed_files = paths[: args.seed_files]
        seed_entities = [nid for f in seed_files for nid in ents.get(f, [])]
        struct_weight: dict[str, float] = collections.defaultdict(float)
        if seed_entities:
            hop_map = expand(graph, seed_entities, args.hops, "both", ["imports", "invokes"])
            for nid, hop in hop_map.items():
                if hop == 0:
                    continue
                struct_weight[nid.split(":", 1)[0]] += args.decay ** hop

        all_files = set(base) | set(struct_weight)
        relevant = qrels.get(qid, set())
        commit_tag = f"{manifest[commit]['repo']}:{manifest[commit]['commit']}"
        for beta in args.betas:
            combined = {f: base.get(f, 0.0) + beta * struct_weight.get(f, 0.0) for f in all_files}
            ordered = sorted(all_files, key=lambda f: (-combined[f], f))
            ids = [f"{commit_tag}:{f}" for f in ordered]
            metrics = evaluate_ranked(ids[:10], relevant, (1, 5, 10))
            per_beta[beta].append(
                {
                    "query_id": qid,
                    "beta": beta,
                    "base_method": record.get("method", "unknown"),
                    "pool": len(all_files),
                    "ranks": {g: (ids.index(g) + 1 if g in ids else None) for g in sorted(relevant)},
                    "metrics": {**metrics, "recall_at_100": evaluate_ranked(ids[:100], relevant, (100,))["recall_at_100"]},
                    "ranked_top10": ids[:10],
                }
            )
        print(f"{qid} base={record.get('method')} pool={len(all_files)} struct_files={len(struct_weight)}", flush=True)

    keys = ["recall_at_1", "recall_at_5", "recall_at_10", "hit_at_1", "hit_at_5", "hit_at_10", "mrr_at_10", "ndcg_at_5", "ndcg_at_10", "recall_at_100"]
    summary = {}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as fh:
        for beta, records in per_beta.items():
            if not records:
                continue
            summary[str(beta)] = {
                "queries": len(records),
                "aggregate_metrics": {k: sum(r["metrics"][k] for r in records) / len(records) for k in keys},
            }
            for r in records:
                fh.write(json.dumps({**r, "variant": f"base+struct_beta{beta}"}, ensure_ascii=False) + "\n")
        fh.write(json.dumps({"aggregate": True, "summary": summary}, ensure_ascii=False) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
