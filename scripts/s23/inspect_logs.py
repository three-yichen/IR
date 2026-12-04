"""Re-parse preserved SWE-bench logs without modifying their source artifacts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, "/home/three/ir-work/venvs/swebench_legacy/lib/python3.12/site-packages")

from swebench.harness.grading import get_logs_eval  # noqa: E402

from scripts.s23.official_gate import Spec  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qids", nargs="+", required=True)
    parser.add_argument("--work-root", default="/home/three/ir-work/s23")
    args = parser.parse_args()
    work = Path(args.work_root)
    for qid in args.qids:
        gold = json.loads((work / "gold" / f"{qid}.json").read_text())
        spec = Spec(gold)
        for log_path in sorted((work / "gates" / qid).glob("*/tests.log")):
            try:
                status, found = get_logs_eval(spec, str(log_path))
                f2p = [status.get(test) for test in gold["fail_to_pass"]]
                p2p = [status.get(test) for test in gold["pass_to_pass"]]
                print(json.dumps({
                    "qid": qid, "attempt": log_path.parent.name, "found": found,
                    "statuses": len(status), "f2p": f2p,
                    "p2p_pass": sum(x == "PASSED" for x in p2p),
                    "p2p_total": len(p2p),
                }))
            except Exception as exc:  # noqa: BLE001
                print(json.dumps({"qid": qid, "attempt": log_path.parent.name,
                                  "parser_error": f"{type(exc).__name__}: {exc}"}))


if __name__ == "__main__":
    main()
