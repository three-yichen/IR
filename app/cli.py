"""Command line entry point (also used for smoke tests and evaluation)."""

from __future__ import annotations

import argparse
import json

from app.index import SCOPES, SnapshotIndex, resolve_snapshot
from app.search import EXPANSION_POLICIES, METHODS
from app.search import run as run_search


def resolve(repo: str, commit: str) -> str:
    try:
        key = resolve_snapshot(repo, commit)
    except LookupError as exc:
        raise SystemExit(str(exc)) from None
    if key is None:
        raise SystemExit(f"snapshot not indexed: {repo}@{commit}")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description="Query one indexed repository snapshot.")
    parser.add_argument("--repo", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--query", required=True)
    parser.add_argument("--method", default="adaptive", choices=list(METHODS))
    parser.add_argument(
        "--scope",
        default="version",
        choices=list(SCOPES),
        help="version rebuilds the base-commit tree; commit reads the raw exported snapshot",
    )
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--expand-budget", type=int, default=10)
    parser.add_argument("--hops", type=int, default=1)
    parser.add_argument("--no-expand", action="store_true")
    parser.add_argument("--layout", default="two_tier", choices=["two_tier", "flat"])
    parser.add_argument("--expansion-policy", default="ranked_conditioned", choices=list(EXPANSION_POLICIES))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    index = SnapshotIndex.get(resolve(args.repo, args.commit), scope=args.scope)
    result = run_search(
        index,
        args.query,
        method=args.method,
        top_k=args.top_k,
        expand=not args.no_expand,
        expand_budget=args.expand_budget,
        hops=args.hops,
        layout=args.layout,
        expansion_policy=args.expansion_policy,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    routing = result["strategy"]["routing"]
    print(f"scope={result['scope']}  method={result['method']}")
    print(f"strategy={routing['strategy']} ({routing['reason']})")
    for item in result["ranked"]:
        print(f"  {item['rank']:>2}. {item['path']}  score={item['score']}")
    if result["expanded"]:
        print("expanded:")
        for item in result["expanded"]:
            print(f"  - {item['path']}  {item['relation']}  hops={item['hops']}")
    print(f"timing={result['timing']}")
    for warning in result["coverage"]["warnings"]:
        print(f"warning: {warning}")


if __name__ == "__main__":
    main()

