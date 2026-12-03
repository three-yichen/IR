"""Outcome-blind, deterministic Stage 2.3 case allocation."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


def difficulty(row: dict) -> str:
    changed = int(row.get("gold_changed_lines") or 0)
    files = int(row.get("gold_file_count") or 0)
    f2p = int(row.get("f2p_count") or 0)
    score = files + f2p + math.ceil(changed / 20)
    return "hard" if score >= 7 else "medium" if score >= 4 else "easy"


def stratum(row: dict) -> tuple[str, str]:
    return str(row["repo"]), difficulty(row)


def _stable_key(row: dict, seed: int) -> str:
    return hashlib.sha256(f"{seed}:{row['case_id']}".encode()).hexdigest()


def stratified_select(rows: list[dict], final_count: int, *, reserve_count: int = 30,
                      seed: int = 20261203) -> tuple[list[dict], list[dict], dict]:
    """Select final candidates and reserves using a repo x complexity schedule."""
    eligible = [dict(row) for row in rows if row.get("complete_repair_fields")
                and not row.get("historical_overlap")]
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in eligible:
        row["difficulty"] = difficulty(row)
        groups[stratum(row)].append(row)
    for group in groups.values():
        group.sort(key=lambda row: _stable_key(row, seed))
    repositories = sorted({row["repo"] for row in eligible})
    # Quotas never depend on labels or experimental outcomes. Round robin across
    # repositories and complexity strata gives every repository a chance to enter
    # the final set before any repository receives a second slot.
    keys = sorted(groups, key=lambda key: hashlib.sha256(f"{seed}:{key[0]}:{key[1]}".encode()).hexdigest())
    selected: list[dict] = []
    repo_counts: Counter = Counter()
    group_offsets = Counter()
    while len(selected) < final_count:
        progressed = False
        for repo in sorted(repositories, key=lambda name: (repo_counts[name], name)):
            choices = [key for key in keys if key[0] == repo and group_offsets[key] < len(groups[key])]
            choices.sort(key=lambda key: (group_offsets[key], _stable_key(
                {"case_id": key[1]}, seed)))
            for key in choices:
                row = groups[key][group_offsets[key]]
                group_offsets[key] += 1
                selected.append(row)
                repo_counts[repo] += 1
                progressed = True
                break
            if len(selected) >= final_count:
                break
        if not progressed:
            break
    selected_ids = {row["case_id"] for row in selected}
    remaining = [row for row in eligible if row["case_id"] not in selected_ids]
    if reserve_count:
        reserve_rows, _, _ = stratified_select(remaining, reserve_count, reserve_count=0, seed=seed + 1)
    else:
        reserve_rows = []
    audit = {
        "seed": seed,
        "requested_final": final_count,
        "selected_final": len(selected),
        "requested_reserve": reserve_count,
        "selected_reserve": len(reserve_rows),
        "eligible": len(eligible),
        "repo_counts": dict(sorted(repo_counts.items())),
        "difficulty_counts": dict(sorted(Counter(row["difficulty"] for row in selected).items())),
        "gold_file_count_distribution": dict(sorted(Counter(row["gold_file_count"] for row in selected).items())),
        "selection_uses_outcomes": False,
    }
    return selected, reserve_rows, audit


def assign_roles(rows: list[dict], final: list[dict], history: set[str], *,
                 dev_count: int = 15, seed: int = 20261203) -> dict:
    final_ids = {row["case_id"] for row in final}
    final_ids = {row["case_id"] for row in final}
    remaining = [dict(row) for row in rows if row.get("complete_repair_fields")
                 and row["case_id"] not in final_ids and row["case_id"] not in history]
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in remaining:
        row["difficulty"] = difficulty(row)
        groups[(row["repo"], row["difficulty"])].append(row)
    for group in groups.values():
        group.sort(key=lambda row: _stable_key(row, seed + 2))
    keys = sorted(groups, key=lambda key: hashlib.sha256(
        f"{seed}:development:{key[0]}:{key[1]}".encode()).hexdigest())
    development: list[dict] = []
    offsets: Counter = Counter()
    # The first pass samples one case from each available repo/type stratum. Later
    # passes fill gaps from the precomputed hash order; no outcome field is consulted.
    while len(development) < dev_count:
        progressed = False
        for repo in sorted({key[0] for key in keys}, key=lambda name: (
                sum(row["repo"] == name for row in development), name)):
            choices = [key for key in keys if key[0] == repo and offsets[key] < len(groups[key])]
            choices.sort(key=lambda key: (offsets[key], keys.index(key)))
            if not choices or len(development) >= dev_count:
                continue
            key = choices[0]
            development.append(groups[key][offsets[key]])
            offsets[key] += 1
            progressed = True
            if len(development) >= dev_count:
                break
        if not progressed:
            break
    audit = {
        "seed": seed + 2,
        "requested": dev_count,
        "selected": len(development),
        "eligible": len(remaining),
        "repo_counts": dict(sorted(Counter(row["repo"] for row in development).items())),
        "difficulty_counts": dict(sorted(Counter(row["difficulty"] for row in development).items())),
        "selection_uses_outcomes": False,
    }
    return {"development": development, "audit": audit}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audit", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--final", type=int, default=30)
    ap.add_argument("--reserve", type=int, default=30)
    ap.add_argument("--dev", type=int, default=15)
    ap.add_argument("--seed", type=int, default=20261203)
    ap.add_argument("--history", nargs="*", default=[])
    args = ap.parse_args()
    audit = json.loads(args.audit.read_text())
    rows = audit["candidates"]
    final, reserve, selection_audit = stratified_select(
        rows, args.final, reserve_count=args.reserve, seed=args.seed)
    roles = assign_roles(rows, final, set(args.history), dev_count=args.dev, seed=args.seed)
    development = roles["development"]
    payload = {
        "schema_version": 1,
        "status": "SAMPLED_BEFORE_QUALITY_GATES",
        "source_audit": str(args.audit),
        "selection_audit": selection_audit,
        "development_audit": roles["audit"],
        "excluded_history": sorted(args.history),
        "final_candidates": final,
        "reserve_candidates": reserve,
        "development_candidates": development,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "sample.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({key: value for key, value in payload.items()
                      if key not in ("final_candidates", "reserve_candidates", "development_candidates")},
                     indent=2))


if __name__ == "__main__":
    main()
