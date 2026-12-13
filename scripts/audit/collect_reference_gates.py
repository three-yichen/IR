"""Collect pre-existing Base/Gold gate records for the Stage 2.3 R2 cases."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path("/mnt/f/IR/IR")
S23 = Path("/home/three/ir-work/s23")
OUT = ROOT / "results/stage2_final/verify/reference_gates.json"
DEV = ["pydata__xarray-6992", "sphinx-doc__sphinx-8593"]
HISTORY = ["django__django-12851", "sphinx-doc__sphinx-9128", "sphinx-doc__sphinx-7501"]


def main() -> None:
    records = {}
    for qid in DEV:
        path = S23 / "gates" / qid / "official-harness.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        records[qid] = {
            "source": str(path),
            "harness": data.get("harness"),
            "image": data.get("image"),
            "base_gate": data.get("base_gate"),
            "gold_gate": data.get("gold_gate"),
            "base": {
                "resolved": (data.get("base") or {}).get("report", {}).get("resolved"),
                "tests_status": (data.get("base") or {}).get("report", {}).get("tests_status"),
                "log_path": (data.get("base") or {}).get("log_path"),
            },
            "gold": {
                "resolved": (data.get("gold") or {}).get("report", {}).get("resolved"),
                "tests_status": (data.get("gold") or {}).get("report", {}).get("tests_status"),
                "log_path": (data.get("gold") or {}).get("log_path"),
            },
        }
    gates = json.loads((ROOT / "results/eval/stage2_2b_task_gates.json").read_text())
    for record in gates:
        if record.get("qid") not in HISTORY:
            continue
        records[record["qid"]] = {
            "source": str(ROOT / "results/eval/stage2_2b_task_gates.json"),
            "harness": "scripts.feedback.evaluate",
            "base_gate": record.get("docker_base"),
            "gold_gate": record.get("docker_gold"),
            "base": record.get("docker_base_result"),
            "gold": record.get("docker_gold_result"),
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(records, indent=2))
    print(json.dumps({qid: (r["base_gate"], r["gold_gate"]) for qid, r in records.items()}, indent=1))


if __name__ == "__main__":
    main()
