"""Normalize Codex token events without ever substituting zero for missing usage."""

from __future__ import annotations

import json
from pathlib import Path

KEYS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens",
        "output_tokens", "reasoning_output_tokens", "total_tokens")


def api_equivalent_cost(usage: dict) -> dict:
    """Compute API-equivalent cost without imputing missing usage.

    Codex input totals include cached input, so the non-cached component is
    ``input - cached``. This is a price equivalence, not a provider bill.
    """
    kind = usage.get("token_value_kind") or "missing"
    input_tokens = usage.get("input_tokens")
    cached = usage.get("cached_input_tokens")
    output = usage.get("output_tokens")
    if kind == "missing" or None in (input_tokens, cached, output):
        return {"token_value_kind": "missing", "usd": None,
                "input_tokens": input_tokens, "cached_input_tokens": cached,
                "output_tokens": output}
    input_count = int(input_tokens)
    cached_count = int(cached)
    output_count = int(output)
    noncached = max(0, input_count - cached_count)
    usd = (noncached * 2.5 + cached_count * 0.25 + output_count * 15.0) / 1_000_000
    return {
        "token_value_kind": kind, "usd": round(usd, 9),
        "noncached_input_tokens": noncached, "cached_input_tokens": cached_count,
        "output_tokens": output_count,
        "pricing_per_million": {"noncached_input": 2.5, "cached_input": 0.25,
                                "output": 15.0},
    }


def normalize_usage(events_path: Path) -> dict:
    totals = {key: 0 for key in KEYS}
    observed = {key: False for key in KEYS}
    turns = 0
    starts = 0
    tool_calls = 0
    raw_events = 0
    parse_errors = 0
    for line in events_path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            parse_errors += 1
            continue
        raw_events += 1
        kind = event.get("type")
        if kind == "turn.started":
            starts += 1
        if kind == "turn.completed":
            turns += 1
            usage = event.get("usage") or {}
            for key in KEYS:
                if usage.get(key) is not None:
                    totals[key] += int(usage[key])
                    observed[key] = True
        item = event.get("item") or {}
        if kind == "item.completed" and item.get("type") in (
                "command_execution", "file_change", "mcp_tool_call", "web_search"):
            tool_calls += 1
    core = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")
    if turns > starts:
        # Repeated completion records may be cumulative rather than per-turn.
        # Summing them could silently double-count tokens, so report missing.
        status = "ambiguous_duplicate_turn_completed"
        kind = "missing"
        values = {key: None for key in KEYS}
    elif starts > turns:
        status = "incomplete_lower_bound" if turns > 0 and all(observed[key] for key in core) else "missing_turn_completed"
        kind = "lower_bound" if status == "incomplete_lower_bound" else "missing"
        values = {key: totals[key] if observed[key] else None for key in KEYS}
    elif turns == 0:
        status = "missing_turn_completed" if starts else "missing"
        kind = "missing"
        values = {key: None for key in KEYS}
    elif not all(observed[key] for key in core):
        status = "incomplete_lower_bound" if observed["input_tokens"] and observed["output_tokens"] else "missing"
        kind = "lower_bound" if status.startswith("incomplete") else "missing"
        values = {key: totals[key] if observed[key] else None for key in KEYS}
    else:
        status = "complete"
        kind = "exact"
        values = dict(totals)
        if not observed["total_tokens"] and values["input_tokens"] is not None and values["output_tokens"] is not None:
            # Codex reports input/output separately. Preserve that provenance while
            # providing the comparable total used in efficiency analysis.
            values["total_tokens"] = values["input_tokens"] + values["output_tokens"]
    return {**values, "turns": turns, "turn_started": starts, "tool_calls": tool_calls,
            "usage_status": status, "token_value_kind": kind,
            "raw_events": raw_events, "json_parse_errors": parse_errors,
            "event_path": str(events_path)}


def aggregate_usage_records(records: list[dict]) -> dict:
    """Aggregate persisted per-completion records without double counting."""
    if not records:
        return {
            **{key: None for key in KEYS},
            "token_value_kind": "missing",
            "calls": 0,
            "missing_calls": 0,
            "lower_bound_calls": 0,
            "exact_calls": 0,
        }
    # Multiple completion records in one invocation are treated conservatively.
    # They may be cumulative snapshots, so adding them would silently inflate cost.
    if len(records) > 1:
        return {
            **{key: None for key in KEYS},
            "token_value_kind": "missing",
            "calls": len(records),
            "missing_calls": len(records),
            "lower_bound_calls": 0,
            "exact_calls": 0,
            "reason": "ambiguous_multiple_usage_records",
        }
    usage = records[0].get("usage") or {}
    values = {key: (int(usage[key]) if usage.get(key) is not None else None) for key in KEYS}
    observed = ("input_tokens", "cached_input_tokens", "output_tokens",
                "reasoning_output_tokens")
    kind = "exact" if all(values[key] is not None for key in observed) else "lower_bound"
    if values["total_tokens"] is None and values["input_tokens"] is not None and values["output_tokens"] is not None:
        values["total_tokens"] = values["input_tokens"] + values["output_tokens"]
    return {
        **values,
        "token_value_kind": kind,
        "calls": 1,
        "missing_calls": 0,
        "lower_bound_calls": int(kind == "lower_bound"),
        "exact_calls": int(kind == "exact"),
    }


def aggregate_usages(usages: list[dict]) -> dict:
    kinds = {usage.get("token_value_kind") for usage in usages}
    if not usages or "missing" in kinds:
        kind = "missing"
    elif "lower_bound" in kinds:
        kind = "lower_bound"
    else:
        kind = "exact"
    sums = {}
    for key in KEYS:
        values = [usage.get(key) for usage in usages]
        sums[key] = sum(v for v in values if v is not None) if all(v is not None for v in values) else None
    return {**sums, "token_value_kind": kind, "calls": len(usages),
            "missing_calls": sum(usage.get("token_value_kind") == "missing" for usage in usages),
            "lower_bound_calls": sum(usage.get("token_value_kind") == "lower_bound" for usage in usages),
            "exact_calls": sum(usage.get("token_value_kind") == "exact" for usage in usages)}


def cost_per_success(aggregate: dict, successes: int) -> dict:
    if successes <= 0 or aggregate.get("token_value_kind") == "missing" or aggregate.get("total_tokens") is None:
        return {"token_value_kind": "missing", "total_tokens": None,
                "input_tokens": None, "successes": successes}
    return {"token_value_kind": aggregate["token_value_kind"],
            "total_tokens": round(aggregate["total_tokens"] / successes, 2),
            "input_tokens": (round(aggregate["input_tokens"] / successes, 2)
                             if aggregate.get("input_tokens") is not None else None),
            "successes": successes}
