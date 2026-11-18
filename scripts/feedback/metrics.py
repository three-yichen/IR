"""Offline evaluation of the retrieval rounds (file level and hunk level).

Reads only: retrieval records, test results, repair records and the gold patches
(gold is confined to this offline stage).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import GOLD, RUNS, WORK, read_json, write_json  # noqa: E402


def parse_hunks(patch: str) -> dict[str, list[tuple[int, int]]]:
    hunks: dict[str, list[tuple[int, int]]] = {}
    current = None
    for line in patch.splitlines():
        m = re.match(r"^\+\+\+ b/(.+)$", line)
        if m:
            current = m.group(1)
            hunks.setdefault(current, [])
            continue
        m = re.match(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@", line)
        if m and current:
            start = int(m.group(1))
            count = int(m.group(2)) if m.group(2) else 1
            hunks[current].append((start, start + max(count, 1) - 1))
    return hunks


def load_attempt(qid: str, label: str) -> dict | None:
    base = RUNS / qid / label
    retr = base / "retrieval.json"
    res = base / "result.json"
    rep = base / "repair.json"
    out = {"label": label}
    out["retrieval"] = read_json(retr) if retr.exists() else None
    out["tests"] = read_json(res) if res.exists() else None
    out["repair"] = read_json(rep) if rep.exists() else None
    return out


def score(retrieval: dict | None, gold: dict) -> dict | None:
    if not retrieval:
        return None
    ranked = retrieval["ranked_paths"]
    gold_files = gold["gold_files"]
    hits = [f for f in gold_files if f in ranked]
    hunks = parse_hunks(gold["patch"])
    covered, total = 0, 0
    per_hunk = []
    snippet_by_path = {}
    for item in retrieval["ranked"]:
        text = item.get("snippet") or ""
        start = item.get("snippet_start_line") or 1
        snippet_by_path[item["path"]] = (start, start + max(len(text.splitlines()), 1) - 1)
    for path, ranges in hunks.items():
        for (a, b) in ranges:
            total += 1
            span = snippet_by_path.get(path)
            ok = bool(span and not (b < span[0] or a > span[1]))
            covered += int(ok)
            per_hunk.append({"file": path, "lines": [a, b], "covered": ok, "rank": ranked.index(path) + 1 if path in ranked else None})
    return {
        "recall_at_10": len(hits) / len(gold_files) if gold_files else 0.0,
        "gold_hits": len(hits), "gold_total": len(gold_files),
        "hit_ranks": {f: ranked.index(f) + 1 for f in hits},
        "hunk_coverage": covered / total if total else 0.0,
        "hunks_covered": covered, "hunks_total": total, "per_hunk": per_hunk,
        "files_ranked": len(ranked),
        "expanded_count": len(retrieval.get("expanded_paths", [])),
        "seconds": retrieval.get("seconds"),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    sel = read_json(WORK / "selection.json")
    rows = []
    for task in sel["selected"]:
        qid = task["qid"]
        gold = read_json(GOLD / f"{qid}.json")
        row = {"qid": qid, "repo": gold["repo"], "version": gold["version"],
               "gold_files": len(gold["gold_files"]), "multi_file": len(gold["gold_files"]) > 1}
        r1 = load_attempt(qid, "r1")
        row["r1"] = {**({"retrieval": score(r1["retrieval"], gold)} if r1["retrieval"] else {}),
                     "tests": r1["tests"], "repair": r1["repair"]}
        for label in ("r2a", "r2b"):
            attempt = load_attempt(qid, label)
            if attempt["retrieval"]:
                row[label] = {"retrieval": score(attempt["retrieval"], gold),
                              "tests": attempt["tests"], "repair": attempt["repair"]}
        rows.append(row)
    write_json(Path(args.out), rows)
    for row in rows:
        r1 = row["r1"].get("retrieval") or {}
        print(f"{row['qid']:<26} r1 recall={r1.get('recall_at_10')} hunk={r1.get('hunk_coverage')} "
              f"tests={'PASS' if (row['r1']['tests'] or {}).get('resolved') else 'FAIL'} "
              f"f2p={((row['r1']['tests'] or {}).get('f2p_passed'), (row['r1']['tests'] or {}).get('f2p_total'))}")


if __name__ == "__main__":
    main()

