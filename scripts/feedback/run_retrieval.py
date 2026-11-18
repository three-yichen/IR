"""Run one retrieval round for one task and persist the ranked list.

The retriever only sees the query string (issue text, optionally augmented with real
test-failure feedback) and the repository snapshot. Gold files are not loaded here.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import WORK, read_json, write_json  # noqa: E402

# FEEDBACK_WORK stores repair tasks and exported snapshots. IR_WORK points at the
# broader index/cache root used by the search application. Keep them independent:
# setting IR_WORK to the feedback directory makes the Git-verified views unavailable.
APP_WORK = Path(os.environ.get("IR_APP_WORK", "/home/three/ir-work"))
os.environ["IR_WORK"] = str(APP_WORK)

from app.graph import expand_files  # noqa: E402
from app.index import SnapshotIndex  # noqa: E402
from app.search import run as run_search  # noqa: E402


def snapshot_key(manifest: dict, qid: str) -> str:
    for key, info in manifest.items():
        if qid in info["query_ids"]:
            return key
    raise SystemExit(f"no snapshot for {qid}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", required=True)
    ap.add_argument("--query-file", required=True)
    ap.add_argument("--method", default="adaptive")
    ap.add_argument("--top-k", type=int, default=10)
    ap.add_argument("--expand-budget", type=int, default=10)
    ap.add_argument("--hops", type=int, default=1)
    ap.add_argument("--depth", type=int, default=200)
    ap.add_argument("--scope", choices=("version", "commit"), default="version",
                    help="version uses the Git-verified base-commit tree (default)")
    ap.add_argument("--policy", default="ranked_conditioned")
    ap.add_argument("--extra-seeds", nargs="*", default=None,
                    help="repo-relative files used as additional structural seeds (feedback group)")
    ap.add_argument("--seeds-file", default=None, help="file with one repo-relative path per line")
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    manifest = read_json(WORK / "repos/manifest.json")
    key = snapshot_key(manifest, args.qid)
    # Repair tasks live in the feedback manifest, which is intentionally separate
    # from the application's frozen evaluation manifest. Instantiate from that
    # public repo/commit entry while resolving the version view through the global
    # Git-verified archive.
    index = SnapshotIndex(key, manifest[key], scope=args.scope)
    query = Path(args.query_file).read_text()
    started = time.time()
    result = run_search(index, query, method=args.method, top_k=args.top_k, expand=True,
                        expand_budget=args.expand_budget, hops=args.hops, candidate_depth=args.depth,
                        layout="two_tier", expansion_policy=args.policy)
    seconds = time.time() - started

    seeds = list(args.extra_seeds or [])
    if args.seeds_file:
        seeds += [ln.strip() for ln in Path(args.seeds_file).read_text().splitlines() if ln.strip()]
    seeded = []
    if seeds:
        index.graph  # load
        relations = expand_files(index.graph, [s for s in seeds if s in set(index.files)],
                                 hops=args.hops, max_results=args.expand_budget)
        ranked_paths = {item["path"] for item in result["ranked"]}
        for item in relations:
            if item["path"] not in ranked_paths:
                item["snippet"] = ""
                seeded.append(item)

    record = {
        "qid": args.qid, "label": args.label, "method": args.method, "policy": args.policy,
        "requested_scope": args.scope,
        "top_k": args.top_k, "expand_budget": args.expand_budget, "hops": args.hops, "depth": args.depth,
        "query": query, "query_chars": len(query), "seconds": round(seconds, 2),
        "scope": result["scope"], "strategy": result["strategy"], "timing": result["timing"],
        "cost": result["cost"], "coverage": result["coverage"],
        "ranked": [{k: item[k] for k in ("rank", "path", "score", "evidence", "snippet", "snippet_start_line")}
                   for item in result["ranked"]],
        "ranked_paths": [item["path"] for item in result["ranked"]],
        "expanded": [{k: item[k] for k in ("path", "hops", "via", "relation", "seed", "score", "support", "query_overlap")
                      if k in item} for item in result["expanded"]],
        "expanded_paths": [item["path"] for item in result["expanded"]],
        "feedback_seeds": [s for s in seeds if s in set(index.files)],
        "seeded_expansion": [{k: item[k] for k in ("path", "hops", "via", "relation", "seed", "score", "support")}
                             for item in seeded],
        "seeded_paths": [item["path"] for item in seeded],
        "snapshot_files": len(index.files),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    write_json(out, record)
    print(json.dumps({"qid": args.qid, "label": args.label, "seconds": record["seconds"],
                      "strategy": result["strategy"]["routing"]["strategy"],
                      "files": len(index.files), "ranked": record["ranked_paths"][:10],
                      "expanded": record["expanded_paths"][:6]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()

