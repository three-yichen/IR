"""Reconstruct R2 token usage from durable per-invocation records."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

from scripts.s23.token_usage import KEYS, aggregate_usage_records


def read_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict) and isinstance(record.get("usage"), dict):
            records.append(record)
    return records


def aggregate_invocation_records(records: list[dict]) -> dict:
    """Aggregate only exact invocation values; preserve mixed states as lower_bound."""
    if not records:
        return {**{key: None for key in KEYS}, "token_value_kind": "missing",
                "calls": 0, "missing_calls": 0, "lower_bound_calls": 0, "exact_calls": 0}
    kinds = {record.get("token_value_kind") for record in records}
    # A persisted zero with missing underlying fields is still a missing record.
    if any(record.get("token_value_kind") is None for record in records):
        kinds.add("missing")
    kind = "missing" if "missing" in kinds else (
        "lower_bound" if "lower_bound" in kinds else "exact")
    values = {}
    for key in KEYS:
        numbers = [record.get(key) for record in records]
        values[key] = (sum(numbers) if kind == "exact"
                       and all(number is not None for number in numbers) else None)
    return {**values, "token_value_kind": kind, "calls": len(records),
            "missing_calls": sum(row["token_value_kind"] == "missing" for row in records),
            "lower_bound_calls": sum(row["token_value_kind"] == "lower_bound" for row in records),
            "exact_calls": sum(row["token_value_kind"] == "exact" for row in records)}


def merge_attempt_usage(repair_path: Path, records: list[dict]) -> dict:
    """Use the repair record to add invocation-level timeout and wall-time fields."""
    repair = json.loads(repair_path.read_text(encoding="utf-8")) if repair_path.exists() else {}
    usage = aggregate_usage_records(records)
    return {
        **usage,
        "soft_timed_out": bool(repair.get("soft_timed_out")),
        "hard_terminated": bool(repair.get("hard_terminated")),
        "seconds": repair.get("seconds"),
        "codex_status": repair.get("codex_status"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", required=True)
    args = parser.parse_args()
    root = Path(args.run_root)
    rows = []
    for path in sorted(root.glob("runs/*/*/attempts/attempt-*/usage_events.jsonl")):
        invocation_path = path.with_name("invocation.json")
        invocation = (json.loads(invocation_path.read_text(encoding="utf-8"))
                      if invocation_path.exists() else {})
        repair_path = path.with_name("repair.json")
        records = read_records(path)
        usage = merge_attempt_usage(repair_path, records)
        live_path = path.with_name("live_usage.json")
        live = (json.loads(live_path.read_text(encoding="utf-8"))
                if live_path.exists() else {})
        rows.append({
            "qid": invocation.get("bug_id") or path.parents[5].name,
            "arm": invocation.get("arm") or path.parents[4].name,
            "round": invocation.get("round"),
            "invocation_id": invocation.get("invocation_id"),
            "soft_timed_out": usage.pop("soft_timed_out"),
            "hard_terminated": usage.pop("hard_terminated"),
            "seconds": usage.pop("seconds"),
            "codex_status": usage.pop("codex_status"),
            "record_count": len(records),
            "live_usage_status": live.get("status"),
            **usage,
        })
    out = root / "usage_by_invocation.csv"
    fields = ["qid", "arm", "round", "invocation_id", "soft_timed_out",
              "hard_terminated", "seconds", "codex_status", "record_count", "live_usage_status",
              *KEYS, "token_value_kind",
              "calls", "missing_calls", "lower_bound_calls", "exact_calls"]
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["qid"], row["arm"])].append(row)
    summaries = []
    for (qid, arm), items in sorted(groups.items()):
        summaries.append({"qid": qid, "arm": arm, **aggregate_invocation_records(items)})
    summary_path = root / "usage_by_arm.json"
    summary_path.write_text(json.dumps(summaries, indent=2) + "\n", encoding="utf-8")
    by_method = []
    method_groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        method_groups[row["arm"]].append(row)
    for arm, items in sorted(method_groups.items()):
        by_method.append({"arm": arm, **aggregate_invocation_records(items)})
    method_path = root / "usage_by_method.json"
    method_path.write_text(json.dumps(by_method, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"invocations": len(rows), "arms": len(summaries),
                      "invocation_csv": str(out), "arm_json": str(summary_path),
                      "method_json": str(method_path)}))


if __name__ == "__main__":
    main()
