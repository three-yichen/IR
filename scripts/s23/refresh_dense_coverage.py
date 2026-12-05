"""Refresh persisted Dense coverage from existing version-scoped caches."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.s23.prepare_tasks import refresh_dense_coverage


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=Path, default=Path("results/s23/sample.json"))
    parser.add_argument("--work-root", type=Path,
                        default=Path("/home/three/ir-work/s23"))
    parser.add_argument("--groups", nargs="+",
                        choices=("development", "final", "reserve"),
                        default=("development", "final"))
    parser.add_argument("--qids", nargs="*")
    args = parser.parse_args()

    sample = json.loads(args.sample.read_text())
    wanted = set(args.qids or [])
    rows = []
    for group in args.groups:
        for case in sample[f"{group}_candidates"]:
            qid = case["case_id"]
            if wanted and qid not in wanted:
                continue
            gate = args.work_root / "gates" / qid
            if not (gate / "index.json").exists():
                continue
            coverage = refresh_dense_coverage(args.work_root, qid)
            rows.append({"qid": qid, "group": group, **coverage})
            print(json.dumps(rows[-1], sort_keys=True), flush=True)
    unknown = wanted - {row["qid"] for row in rows}
    if unknown:
        raise SystemExit(f"unknown or unprepared qids: {sorted(unknown)}")


if __name__ == "__main__":
    main()
