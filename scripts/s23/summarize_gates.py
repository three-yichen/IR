from __future__ import annotations

import json
from pathlib import Path


def main() -> None:
    root = Path("/mnt/f/IR/IR")
    sample = json.loads((root / "results/s23/sample.json").read_text())
    results_path = Path("/home/three/ir-work/s23/gates/official_results.json")
    results = json.loads(results_path.read_text()) if results_path.exists() else {}
    all_ids = [
        case["case_id"]
        for group in ("development_candidates", "final_candidates", "reserve_candidates")
        for case in sample[group]
    ]
    rank = {qid: index for index, qid in enumerate(all_ids, 1)}
    passed = sorted(
        (
            case_id,
            row.get("base_status"),
            row.get("gold_status"),
            row.get("formal_ready"),
        )
        for case_id, row in results.items()
        if row.get("formal_ready") is True
    )
    print("formal pass count", len(passed))
    for row in passed:
        print("PASS", row[0])
    for group in ("development_candidates", "final_candidates"):
        print(group)
        for order, case in enumerate(sample[group], 1):
            qid = case["case_id"]
            row = results.get(qid, {})
            print(order, qid, row.get("base_status", "-"), row.get("gold_status", "-"),
                  row.get("formal_ready", False))


if __name__ == "__main__":
    main()
