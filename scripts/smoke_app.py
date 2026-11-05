"""Smoke test: run the app backend on a real query without HTTP."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.index import SnapshotIndex, load_manifest
from app.search import run


def main() -> None:
    qid = sys.argv[1] if len(sys.argv) > 1 else "astropy__astropy-13398"
    queries = {str(r["id"]): str(r["text"]) for r in pq.read_table(
        "/home/three/ir-work/datasets/SWEbenchCodeRetrieval/queries/queries-00000-of-00001.parquet"
    ).to_pylist()}
    manifest = load_manifest()
    key = next(full for full, info in manifest.items() if qid in info["query_ids"])
    index = SnapshotIndex.get(key)
    print("snapshot", index.repo, index.commit, len(index.files), "files")
    for method in ("bm25", "dense", "fuse", "adaptive", "protected", "confidence", "selective"):
        result = run(index, queries[qid], method=method, top_k=5, expand_budget=5)
        print(f"\n== {method} ({result['strategy']['routing']['strategy']}) {result['timing']}")
        for item in result["ranked"]:
            print(f"  {item['rank']}. {item['path']}")
        print("  expanded:", [(e["path"], e["via"], e["hops"]) for e in result["expanded"][:3]])
        print("  coverage warnings:", result["coverage"]["warnings"])


if __name__ == "__main__":
    main()
