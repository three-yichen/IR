"""Structural checks for the frozen Stage 2 final audit artifacts."""

from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(r"F:\IR\IR")
OUT = ROOT / "results/stage2_final"


def read_csv(name: str) -> list[dict]:
    with (OUT / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    arms = read_csv("stage2_final_all_arms.csv")
    cases = read_csv("stage2_final_case_validity.csv")
    exclusions = read_csv("stage2_final_exclusion_log.csv")
    summary = json.loads((OUT / "stage2_final_summary.json").read_text())
    report = ROOT / "reports/stage2_final_audit.md"
    checks = {
        "arm_rows": len(arms),
        "case_rows": len(cases),
        "exclusion_rows": len(exclusions),
        "successes": sum(row["resolved"] == "True" for row in arms),
        "failures": sum(row["resolved"] == "False" for row in arms),
        "all_failure_cases": summary["all_failure_cases"],
        "classifications": {row["qid"]: row["classification"]
                            for row in cases if row["all_fail"] == "True"},
        "invalid_cases": summary["invalid_cases"],
        "corrected_successes": summary["corrected"]["total_successes"],
        "report_exists": report.exists(),
        "report_bytes": report.stat().st_size if report.exists() else 0,
    }
    assert checks["arm_rows"] == 110
    assert checks["case_rows"] == 22
    assert checks["exclusion_rows"] == 22
    assert checks["successes"] == 70 and checks["failures"] == 40
    assert len(checks["all_failure_cases"]) == 5
    assert checks["report_exists"] and checks["report_bytes"] > 10000
    print(json.dumps(checks, indent=1))


if __name__ == "__main__":
    main()
