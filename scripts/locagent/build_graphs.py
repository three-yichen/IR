"""Build LocAgent's official repository graphs for exported snapshots.

Uses `dependency_graph.build_graph.build_graph` from gersteinlab/LocAgent at commit
4935b557 (v2.3 graph format) unchanged. Requires only networkx + matplotlib; no LLM,
no GPU, no tree-sitter.
"""

from __future__ import annotations

import argparse
import collections
import json
import pickle
import sys
import time
import traceback
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--only", nargs="*", default=None, help="commit hashes to build")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    sys.path.insert(0, str(args.locagent_src))
    from dependency_graph.build_graph import build_graph  # noqa: E402

    manifest = json.loads((args.repos_dir / "manifest.json").read_text())
    args.graph_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    items = list(manifest.items())
    if args.only:
        wanted = set(args.only)
        items = [(c, v) for c, v in items if c in wanted or c[:8] in wanted]
    if args.limit:
        items = items[: args.limit]

    for commit, info in items:
        root = Path(info["root"])
        py_files = sum(1 for _ in root.rglob("*.py"))
        started = time.perf_counter()
        status = "ok"
        stats: dict = {}
        try:
            graph = build_graph(str(root))
            elapsed = time.perf_counter() - started
            pickle_path = args.graph_dir / f"{commit}.pkl"
            with pickle_path.open("wb") as fh:
                pickle.dump(graph, fh)
            node_types = collections.Counter(d["type"] for _, d in graph.nodes(data=True))
            edge_types = collections.Counter(d["type"] for _, _, d in graph.edges(data=True))
            stats = {
                "nodes": graph.number_of_nodes(),
                "edges": graph.number_of_edges(),
                "node_types": dict(node_types),
                "edge_types": dict(edge_types),
                "graph_build_seconds": elapsed,
                "graph_path": str(pickle_path),
            }
        except Exception as exc:  # noqa: BLE001
            status = f"error: {type(exc).__name__}: {exc}"
            stats = {"traceback": traceback.format_exc()[-2000:]}
        results[commit] = {
            "repo": info["repo"],
            "query_ids": info["query_ids"],
            "snapshot_files": info["files"],
            "snapshot_py_files": py_files,
            "status": status,
            **stats,
        }
        print(commit[:8], status, stats.get("nodes"), stats.get("edges"), flush=True)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(results, indent=2))
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
