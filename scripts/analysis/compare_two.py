"""Compare two per-query result files: fixed / broken / both-fail, plus per-repo R@10."""

from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path


def load(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("aggregate") or str(row.get("query_id", "")).startswith("__"):
            continue
        out[row["query_id"]] = row
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", type=Path, required=True)
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--label-a", default="A")
    parser.add_argument("--label-b", default="B")
    args = parser.parse_args()

    a = load(args.a)
    b = load(args.b)
    common = sorted(set(a) & set(b))
    fixed = [q for q in common if a[q]["metrics"]["recall_at_10"] == 0 and b[q]["metrics"]["recall_at_10"] > 0]
    broken = [q for q in common if a[q]["metrics"]["recall_at_10"] > 0 and b[q]["metrics"]["recall_at_10"] == 0]
    both_fail = [q for q in common if a[q]["metrics"]["recall_at_10"] == 0 and b[q]["metrics"]["recall_at_10"] == 0]
    both_ok = [q for q in common if a[q]["metrics"]["recall_at_10"] > 0 and b[q]["metrics"]["recall_at_10"] > 0]
    print(f"common={len(common)} both_ok={len(both_ok)} fixed_by_{args.label_b}={len(fixed)} broken_by_{args.label_b}={len(broken)} both_fail={len(both_fail)}")
    print("fixed:", fixed)
    print("broken:", broken)

    per_repo = collections.defaultdict(lambda: {"n": 0, "a": 0.0, "b": 0.0})
    for q in common:
        repo = q.rsplit("-", 1)[0]
        per_repo[repo]["n"] += 1
        per_repo[repo]["a"] += a[q]["metrics"]["recall_at_10"]
        per_repo[repo]["b"] += b[q]["metrics"]["recall_at_10"]
    print(f"\n| repo | n | {args.label_a} R@10 | {args.label_b} R@10 |")
    print("|---|---:|---:|---:|")
    for repo, s in sorted(per_repo.items()):
        print(f"| {repo} | {s['n']} | {s['a'] / s['n']:.3f} | {s['b'] / s['n']:.3f} |")


if __name__ == "__main__":
    main()
