"""Build LocAgent code graphs for the verified test-split views.

The original 79 graphs were built from exported snapshots, which only held the
files stored at the base commit. For the independent test split this script builds
graphs from the Git-verified version views instead, so structural expansion sees
the same file set as BM25 and dense retrieval.

Graphs are written to GRAPHS/<full_commit>.pkl, the location SnapshotIndex reads.
Existing graphs are kept unless --force is given. No LLM, GPU or network access is
involved.
"""

from __future__ import annotations

import argparse
import collections
import json
import pickle
import signal
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app import paths, versions  # noqa: E402
from app.index import load_manifest  # noqa: E402


class GraphTimeout(Exception):
    pass


def _alarm(_signum, _frame):
    raise GraphTimeout()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--qids", type=Path, default=PROJECT / "results/fusion/splits/test_queries.json")
    parser.add_argument("--locagent-src", type=Path, default=paths.WORK / "src/LocAgent")
    parser.add_argument("--output", type=Path, default=PROJECT / "results/eval/test_graph_build.json")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=120, help="wall-clock cap per snapshot")
    args = parser.parse_args()

    sys.path.insert(0, str(args.locagent_src))
    from dependency_graph.build_graph import build_graph  # noqa: E402
    signal.signal(signal.SIGALRM, _alarm)

    wanted = set(json.loads(args.qids.read_text()))
    manifest = load_manifest()
    entries = [
        info
        for info in manifest.values()
        if wanted & set(info.get("query_ids", []))
    ]
    if args.limit:
        entries = entries[: args.limit]
    paths.GRAPHS.mkdir(parents=True, exist_ok=True)

    results = {}
    for index, info in enumerate(entries, start=1):
        target = paths.GRAPHS / f"{info['full_commit']}.pkl"
        root = versions.ensure_view(info["repo"], info["commit"], info["full_commit"])["root"]
        if target.exists() and not args.force:
            results[info["full_commit"]] = {
                "repo": info["repo"],
                "status": "cached",
                "graph_path": str(target),
            }
            print(f"[{index}/{len(entries)}] {info['commit']} cached", flush=True)
            continue
        started = time.perf_counter()
        try:
            signal.alarm(args.timeout)
            graph = build_graph(root)
            signal.alarm(0)
            with target.open("wb") as fh:
                pickle.dump(graph, fh)
            node_types = collections.Counter(d["type"] for _, d in graph.nodes(data=True))
            edge_types = collections.Counter(d["type"] for _, _, d in graph.edges(data=True))
            results[info["full_commit"]] = {
                "repo": info["repo"],
                "query_ids": info["query_ids"],
                "status": "ok",
                "nodes": graph.number_of_nodes(),
                "edges": graph.number_of_edges(),
                "node_types": dict(node_types),
                "edge_types": dict(edge_types),
                "seconds": round(time.perf_counter() - started, 1),
                "graph_path": str(target),
            }
            print(
                f"[{index}/{len(entries)}] {info['commit']} {graph.number_of_nodes()} nodes "
                f"{graph.number_of_edges()} edges in {time.perf_counter() - started:.1f}s",
                flush=True,
            )
        except GraphTimeout:
            signal.alarm(0)
            results[info["full_commit"]] = {
                "repo": info["repo"],
                "status": f"timeout>{args.timeout}s",
                "seconds": round(time.perf_counter() - started, 1),
            }
            print(f"[{index}/{len(entries)}] {info['commit']} TIMEOUT", flush=True)
        except Exception as exc:  # noqa: BLE001
            signal.alarm(0)
            results[info["full_commit"]] = {
                "repo": info["repo"],
                "status": f"error: {type(exc).__name__}: {exc}",
                "seconds": round(time.perf_counter() - started, 1),
            }
            print(f"[{index}/{len(entries)}] {info['commit']} ERROR {exc}", flush=True)
    args.output.write_text(json.dumps(results, indent=2))
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
