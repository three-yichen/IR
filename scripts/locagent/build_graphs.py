"""Build LocAgent's official repository graphs for exported snapshots.

Uses `dependency_graph.build_graph.build_graph` from gersteinlab/LocAgent at commit
4935b557 (v2.3 graph format) unchanged. Requires only networkx + matplotlib; no LLM,
no GPU, no tree-sitter.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import pickle
import shutil
import sys
import time
import traceback
from pathlib import Path

import networkx as nx


def normalize_root_prefix(graph, root_name: str):
    """Store repository-relative node ids regardless of the build directory."""
    prefix = root_name.rstrip("/") + "/"
    mapping = {}
    for node in graph.nodes:
        if isinstance(node, str) and node.startswith(prefix):
            mapping[node] = node[len(prefix):]
    return nx.relabel_nodes(graph, mapping, copy=True) if mapping else graph


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--repos-dir", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--only", nargs="*", default=None, help="commit hashes to build")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--source-copy-root", type=Path, default=None,
                        help="copy each source tree to fast local storage before graph construction")
    parser.add_argument("--force", action="store_true")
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
        if args.source_copy_root:
            slug = str(info["repo"]).replace("/", "__")
            destination = args.source_copy_root / slug / commit
            marker = destination / ".graph-source.json"
            if not marker.exists():
                temporary = destination.with_name(destination.name + ".tmp")
                if temporary.exists():
                    raise RuntimeError(f"incomplete graph source exists: {temporary}")
                temporary.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(root, temporary, symlinks=True,
                                ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
                (temporary / ".graph-source.json").write_text(json.dumps({
                    "repo": info["repo"], "commit": commit, "source_root": str(root)
                }, indent=2))
                if destination.exists():
                    previous = destination.with_name(destination.name + ".previous")
                    if previous.exists():
                        raise RuntimeError(f"graph source backup exists: {previous}")
                    destination.replace(previous)
                temporary.replace(destination)
            else:
                recorded = json.loads(marker.read_text())
                if recorded.get("commit") != commit:
                    raise RuntimeError(f"graph source commit mismatch: {destination}")
            root = destination
        pickle_path = args.graph_dir / f"{commit}.pkl"
        if pickle_path.exists() and not args.force:
            with pickle_path.open("rb") as fh:
                graph = pickle.load(fh)
            results[commit] = {
                "repo": info["repo"], "query_ids": info["query_ids"],
                "snapshot_files": info["files"], "status": "cached",
                "nodes": graph.number_of_nodes(), "edges": graph.number_of_edges(),
                "graph_build_seconds": 0.0, "graph_path": str(pickle_path),
            }
            print(commit[:8], "cached", results[commit]["nodes"], results[commit]["edges"], flush=True)
            continue
        py_files = sum(1 for _ in root.rglob("*.py"))
        started = time.perf_counter()
        status = "ok"
        stats: dict = {}
        try:
            graph = normalize_root_prefix(build_graph(str(root)), root.name)
            elapsed = time.perf_counter() - started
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
