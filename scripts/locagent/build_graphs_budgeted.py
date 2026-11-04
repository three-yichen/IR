"""Build LocAgent graphs for held-out snapshots with a per-snapshot wall-clock cap."""

from __future__ import annotations

import argparse
import json
import pickle
import signal
import sys
import time
import traceback
from pathlib import Path


class Timeout(Exception):
    pass


def _alarm(_signum, _frame):
    raise Timeout()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locagent-src", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--graph-dir", type=Path, required=True)
    parser.add_argument("--qids-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()

    sys.path.insert(0, str(args.locagent_src))
    from dependency_graph.build_graph import build_graph  # noqa: E402

    manifest = json.loads(args.manifest.read_text())
    wanted_qids = set(json.loads(args.qids_file.read_text()))
    items = [(key, info) for key, info in manifest.items() if wanted_qids.intersection(info["query_ids"])]
    args.graph_dir.mkdir(parents=True, exist_ok=True)
    results = {}
    if args.output.exists():
        results = json.loads(args.output.read_text())

    signal.signal(signal.SIGALRM, _alarm)
    for index, (key, info) in enumerate(items, start=1):
        target = args.graph_dir / f"{key}.pkl"
        if target.exists():
            print(f"[{index}/{len(items)}] {key[:8]} exists", flush=True)
            continue
        started = time.perf_counter()
        status = "ok"
        stats = {}
        try:
            signal.alarm(args.timeout)
            graph = build_graph(info["root"])
            signal.alarm(0)
            with target.open("wb") as fh:
                pickle.dump(graph, fh)
            stats = {
                "nodes": graph.number_of_nodes(),
                "edges": graph.number_of_edges(),
            }
        except Timeout:
            signal.alarm(0)
            status = f"timeout>{args.timeout}s"
        except Exception as exc:  # noqa: BLE001
            signal.alarm(0)
            status = f"error: {type(exc).__name__}: {exc}"
            stats = {"traceback": traceback.format_exc()[-1200:]}
        elapsed = time.perf_counter() - started
        results[key] = {
            "repo": info["repo"],
            "query_ids": info["query_ids"],
            "snapshot_files": info["files"],
            "status": status,
            "seconds": round(elapsed, 1),
            **stats,
        }
        print(f"[{index}/{len(items)}] {key[:8]} {status} files={info['files']} seconds={elapsed:.1f}", flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(results, indent=2))

    print(f"wrote {args.output}", flush=True)


if __name__ == "__main__":
    main()

