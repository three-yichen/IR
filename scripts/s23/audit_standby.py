"""Mark experiment calls affected by host Modern Standby without altering results."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timedelta
from pathlib import Path


def parse_time(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")


def overlap_seconds(start: datetime, end: datetime,
                    interval_start: datetime, interval_end: datetime) -> float:
    return max(0.0, (min(end, interval_end) - max(start, interval_start)).total_seconds())


def audit(run_root: Path, intervals_path: Path) -> tuple[list[dict], list[dict]]:
    manifest = json.loads((run_root / "manifest.json").read_text(encoding="utf-8"))
    intervals = json.loads(intervals_path.read_text(encoding="utf-8"))["intervals"]
    calls: list[dict] = []
    arms: dict[tuple[str, str], dict] = {}
    for row in manifest.get("rows", []):
        for attempt in row.get("attempts") or []:
            repair = attempt.get("repair") or {}
            invocation = repair.get("invocation") or {}
            started_at = invocation.get("started_at")
            seconds = repair.get("seconds")
            if not started_at or not isinstance(seconds, (int, float)):
                continue
            start = parse_time(started_at)
            end = start + timedelta(seconds=float(seconds))
            hits = []
            for interval in intervals:
                interval_start = parse_time(interval["start"])
                interval_end = parse_time(interval["end"])
                overlap = overlap_seconds(start, end, interval_start, interval_end)
                if overlap > 0:
                    hits.append({**interval, "overlap_seconds": round(overlap, 3)})
            if not hits:
                continue
            timed_out = bool(repair.get("timed_out") or repair.get("hard_terminated"))
            official = attempt.get("official") or {}
            classification = ("INVALID_OUTCOME_AND_TIMING" if timed_out
                              or not repair or not official
                              else "INVALID_TIMING")
            call = {
                "qid": row.get("qid"), "arm": row.get("arm"),
                "attempt": attempt.get("attempt"),
                "invocation_id": invocation.get("invocation_id"),
                "started_at": start.isoformat(), "ended_at": end.isoformat(),
                "elapsed_seconds": seconds, "codex_status": repair.get("codex_status"),
                "timed_out": timed_out, "official_resolved": official.get("resolved"),
                "classification": classification,
                "standby_intervals": hits,
                "total_overlap_seconds": round(sum(h["overlap_seconds"] for h in hits), 3),
            }
            calls.append(call)
            key = (str(row.get("qid")), str(row.get("arm")))
            arm = arms.setdefault(key, {
                "qid": key[0], "arm": key[1], "classification": classification,
                "analysis_eligible": False, "affected_attempts": [],
            })
            if classification == "INVALID_OUTCOME_AND_TIMING":
                arm["classification"] = classification
            arm["affected_attempts"].append(attempt.get("attempt"))
    return calls, sorted(arms.values(), key=lambda x: (x["qid"], x["arm"]))


def write_outputs(run_root: Path, calls: list[dict], arms: list[dict]) -> None:
    (run_root / "system_standby_affected_calls.json").write_text(
        json.dumps(calls, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (run_root / "invalid_arms.json").write_text(
        json.dumps({"reason": "SYSTEM_STANDBY", "arms": arms},
                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    call_fields = ["qid", "arm", "attempt", "invocation_id", "started_at", "ended_at",
                   "elapsed_seconds", "codex_status", "timed_out", "official_resolved",
                   "classification", "total_overlap_seconds"]
    with (run_root / "system_standby_affected_calls.csv").open(
            "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=call_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(calls)
    with (run_root / "system_standby_affected_arms.csv").open(
            "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "qid", "arm", "classification", "analysis_eligible", "affected_attempts"],
            extrasaction="ignore")
        writer.writeheader()
        for arm in arms:
            writer.writerow({**arm, "affected_attempts": ";".join(
                str(n) for n in arm["affected_attempts"])})


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--intervals", required=True)
    args = parser.parse_args()
    run_root = Path(args.run_root)
    calls, arms = audit(run_root, Path(args.intervals))
    write_outputs(run_root, calls, arms)
    print(json.dumps({"affected_calls": len(calls), "affected_arms": len(arms)}))


if __name__ == "__main__":
    main()
