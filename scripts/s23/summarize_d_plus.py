"""Summarize the six-case D+ retest without imputing missing usage."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from scripts.s23.token_usage import aggregate_usages, api_equivalent_cost


ROOT = Path(__file__).resolve().parents[2]


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def retrieval_seconds(run_dir: Path, run: dict) -> dict:
    values = []
    initial = run_dir / "initial" / "retrieval_process.json"
    if initial.exists():
        values.append(float(read_json(initial).get("seconds") or 0))
    for decision in run.get("decisions") or []:
        process = decision.get("retrieval_process")
        if process:
            values.append(float(process.get("seconds") or 0))
    return {"retrieval_seconds": round(sum(values), 2), "retrieval_calls": len(values)}


def evidence_summary(run_dir: Path, method: str) -> dict:
    path = run_dir / "initial" / (
        "retrieval_d_plus.json" if method == "D+" else "retrieval.json")
    if not path.exists():
        return {"estimated_evidence_tokens": None, "delivered_evidence": None,
                "file_reference_evidence": None, "prompt_chars": None}
    retrieval = read_json(path)
    ledger = retrieval.get("context_ledger") or {}
    items = ledger.get("items") or []
    retained = [item for item in items if item.get("retained")]
    return {
        "estimated_evidence_tokens": ledger.get("estimated_tokens"),
        "delivered_evidence": len(retained),
        "file_reference_evidence": sum(
            str(item.get("evidence_key", "")).startswith("file:") for item in retained),
        "prompt_chars": len(retrieval.get("prompt") or ""),
        "duplicate_evidence": len(ledger.get("duplicate_keys") or []),
    }


def exact_usage_subtotal(usages: list[dict]) -> dict:
    """Sum only exact attempt records, never a case value polluted by missing calls."""
    exact = [usage for usage in usages if usage.get("token_value_kind") == "exact"]
    return {
        "input_tokens": sum(int(usage["input_tokens"]) for usage in exact),
        "cached_input_tokens": sum(int(usage["cached_input_tokens"]) for usage in exact),
        "output_tokens": sum(int(usage["output_tokens"]) for usage in exact),
        "total_tokens": sum(int(usage["total_tokens"]) for usage in exact),
        "api_equivalent_cost_usd": round(
            sum(api_equivalent_cost(usage)["usd"] for usage in exact), 9),
        "calls": len(exact),
    }


def official_summary(attempt: dict | None) -> dict:
    official = (attempt or {}).get("official") or {}
    return {
        "f2p_passed": official.get("f2p_passed"),
        "f2p_total": official.get("f2p_total"),
        "p2p_ran": official.get("p2p_ran"),
        "p2p_regressions": official.get("p2p_regressions") or [],
    }


def summarize_method(run_root: Path, qid: str, method: str) -> dict:
    arm = "S23-D+" if method == "D+" else "S23-D"
    run_dir = run_root / "runs" / qid / arm
    run = read_json(run_dir / "run.json")
    attempts = run.get("attempts") or []
    usages = [(attempt.get("repair") or {}).get("usage") or {} for attempt in attempts]
    aggregate = aggregate_usages(usages)
    costs = [api_equivalent_cost(usage) for usage in usages]
    exact_costs = [cost for cost in costs if cost.get("token_value_kind") == "exact"]
    exact_subtotal = exact_usage_subtotal(usages)
    test_seconds = sum(float((attempt.get("official") or {}).get("process", {}).get(
        "seconds") or 0) for attempt in attempts)
    codex_seconds = sum(float((attempt.get("repair") or {}).get("seconds") or 0)
                        for attempt in attempts)
    timing = retrieval_seconds(run_dir, run)
    attributions = [
        (((attempt.get("classification") or {}).get("attribution") or {}).get("category"))
        for attempt in attempts if attempt.get("classification")
    ]
    decisions = [
        {"attempt": decision.get("attempt"),
         "action": decision.get("action") or decision.get("decision"),
         "reason": decision.get("reason")}
        for decision in run.get("decisions") or []
    ]
    return {
        "qid": qid, "method": method, "resolved": bool(run.get("resolved")),
        "pass_at_1": bool(run.get("pass_at_1")), "attempts": len(attempts),
        "timeouts": sum(bool((attempt.get("repair") or {}).get("timed_out"))
                        for attempt in attempts),
        "codex_statuses": [(attempt.get("repair") or {}).get("codex_status")
                           for attempt in attempts],
        "input_tokens": aggregate.get("input_tokens"),
        "cached_input_tokens": aggregate.get("cached_input_tokens"),
        "output_tokens": aggregate.get("output_tokens"),
        "total_tokens": aggregate.get("total_tokens"),
        "token_value_kind": aggregate.get("token_value_kind"),
        "exact_calls": aggregate.get("exact_calls"),
        "lower_bound_calls": aggregate.get("lower_bound_calls"),
        "missing_calls": aggregate.get("missing_calls"),
        "api_equivalent_cost_usd": (round(sum(cost["usd"] for cost in exact_costs), 9)
                                    if len(exact_costs) == len(costs) else None),
        "exact_cost_subtotal_usd": round(sum(cost["usd"] for cost in exact_costs), 9),
        "exact_usage_subtotal": exact_subtotal,
        "final": official_summary(attempts[-1] if attempts else None),
        "first_round": official_summary(attempts[0] if attempts else None),
        **timing, "codex_seconds": round(codex_seconds, 2),
        "test_seconds": round(test_seconds, 2),
        "total_seconds": float(run.get("seconds") or 0),
        "attributions": attributions, "decisions": decisions,
        **evidence_summary(run_dir, method),
    }


def aggregate_attempt_records(rows: list[dict]) -> dict:
    usages = []
    exact_recorded = {"input_tokens": 0, "cached_input_tokens": 0,
                      "output_tokens": 0, "total_tokens": 0,
                      "api_equivalent_cost_usd": 0.0, "calls": 0}
    for row in rows:
        # Per-case aggregates preserve exact-only information; never turn a missing
        # attempt into zero in the formal aggregate.
        usages.append({
            "token_value_kind": row["token_value_kind"],
            "input_tokens": row["input_tokens"],
            "cached_input_tokens": row["cached_input_tokens"],
            "output_tokens": row["output_tokens"],
            "total_tokens": row["total_tokens"],
        })
        exact = row["exact_usage_subtotal"]
        for key in ("input_tokens", "cached_input_tokens", "output_tokens",
                    "total_tokens", "api_equivalent_cost_usd", "calls"):
            exact_recorded[key] += exact[key]
    aggregate = aggregate_usages(usages)
    return {
        **aggregate,
        "attempt_usage_counts": {
            "exact": sum(row["exact_calls"] for row in rows),
            "lower_bound": sum(row["lower_bound_calls"] for row in rows),
            "missing": sum(row["missing_calls"] for row in rows),
        },
        "api_equivalent_cost_usd": None,
        "exact_recorded_subtotal": {
            **exact_recorded,
            "api_equivalent_cost_usd": round(
                exact_recorded["api_equivalent_cost_usd"], 9),
            "note": "partial coverage; not a complete six-case total",
        },
        "retrieval_seconds": round(sum(row["retrieval_seconds"] for row in rows), 2),
        "retrieval_calls": sum(row["retrieval_calls"] for row in rows),
        "codex_seconds": round(sum(row["codex_seconds"] for row in rows), 2),
        "test_seconds": round(sum(row["test_seconds"] for row in rows), 2),
        "total_seconds": round(sum(row["total_seconds"] for row in rows), 2),
        "attempts": sum(row["attempts"] for row in rows),
        "timeouts": sum(row["timeouts"] for row in rows),
        "successes": sum(row["resolved"] for row in rows),
        "pass_at_1": sum(row["pass_at_1"] for row in rows),
    }


def fmt(value: object) -> str:
    if value is None:
        return "missing"
    if isinstance(value, bool):
        return "S" if value else "F"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value)


def tests_text(item: dict) -> str:
    f2p_passed, f2p_total = item["f2p_passed"], item["f2p_total"]
    p2p_ran = item["p2p_ran"]
    if f2p_passed is None and f2p_total is None and p2p_ran is None:
        return "missing"
    return (f"F2P {fmt(f2p_passed)}/{fmt(f2p_total)}; "
            f"P2P ran {fmt(p2p_ran)}; regressions {len(item['p2p_regressions'])}")


def markdown(summary: dict) -> str:
    rows = summary["cases"]
    lines = [
        "# S23-D+ 六案例定向复测", "",
        "状态：**FROZEN / COMPLETE**。配置为 `d-plus-v1`，只复测原 D 最终失败的 6 个案例；"
        "原 110 Arm 与历史记录未改写。", "",
        "## 结果", "",
        "| 案例 | D 最终/首轮 | D+ 最终/首轮 | D 轮次/超时 | D+ 轮次/超时 |",
        "|---|---|---|---|---|",
    ]
    for row in rows:
        d, p = row["D"], row["D+"]
        lines.append(
            f"| `{row['qid']}` | {fmt(d['resolved'])}/{fmt(d['pass_at_1'])} | "
            f"{fmt(p['resolved'])}/{fmt(p['pass_at_1'])} | "
            f"{d['attempts']}/{d['timeouts']} | {p['attempts']}/{p['timeouts']} |")
    lines += [
        "", "D+ 在 6 个原失败案例中新增修复成功 **1** 个（`matplotlib-25775`，第二轮成功），"
        "首轮新增成功 **0** 个。独立实际结果是 **1/6 = 16.67%**。"
        "若仅作为情景假设，保留原 D 的 16 个成功，则潜在总体为 **17/22 = 77.27%**；"
        "这不是 D+ 完整 22 案例的独立实验。", "",
        f"复测于 2026-12-17 执行，冻结配置 SHA-256 为 `{summary['config_sha256']}`。"
        "6 个 Arm 的队列最终为 `FINISHED`。`xarray-6992` 第一轮补丁的首次容器调用因 D+ 名称中的 "
        "`+` 被 Docker 拒绝；该原始错误保留在 `infrastructure_attempts.json`，随后仅用已保存补丁重跑官方评测，"
        "未增加 Codex 调用。恢复评测最终仍为 F2P 0/12，官方结果记录 945 个 P2P 条目；"
        "首轮恢复日志同时显示导入阶段 `SyntaxError`，因此不能把 945 解释为全部 P2P 通过。", "",
        "## Token、费用与时间", "",
        "| 口径 | D | D+ |", "|---|---:|---:|",
        f"| Token 状态 | {summary['aggregate']['D']['token_value_kind']} | "
        f"{summary['aggregate']['D+']['token_value_kind']} |",
        f"| exact / lower_bound / missing 调用 | "
        f"{summary['aggregate']['D']['attempt_usage_counts']['exact']} / "
        f"{summary['aggregate']['D']['attempt_usage_counts']['lower_bound']} / "
        f"{summary['aggregate']['D']['attempt_usage_counts']['missing']} | "
        f"{summary['aggregate']['D+']['attempt_usage_counts']['exact']} / "
        f"{summary['aggregate']['D+']['attempt_usage_counts']['lower_bound']} / "
        f"{summary['aggregate']['D+']['attempt_usage_counts']['missing']} |",
        f"| 有完整 Usage 的案例 | "
        f"{sum(row['D']['token_value_kind'] == 'exact' for row in rows)}/6 | "
        f"{sum(row['D+']['token_value_kind'] == 'exact' for row in rows)}/6 |",
        f"| 检索耗时 (s) | {summary['aggregate']['D']['retrieval_seconds']:.2f} | "
        f"{summary['aggregate']['D+']['retrieval_seconds']:.2f} |",
        f"| Codex 耗时 (s) | {summary['aggregate']['D']['codex_seconds']:.2f} | "
        f"{summary['aggregate']['D+']['codex_seconds']:.2f} |",
        f"| 测试耗时 (s) | {summary['aggregate']['D']['test_seconds']:.2f} | "
        f"{summary['aggregate']['D+']['test_seconds']:.2f} |",
        f"| 总耗时 (s) | {summary['aggregate']['D']['total_seconds']:.2f} | "
        f"{summary['aggregate']['D+']['total_seconds']:.2f} |", "",
        f"D 的 exact 调用小计（部分覆盖）：{summary['aggregate']['D']['exact_recorded_subtotal']['total_tokens']} Token，"
        f"${summary['aggregate']['D']['exact_recorded_subtotal']['api_equivalent_cost_usd']:.6f}。"
        f"D+ 的 exact 调用小计（部分覆盖）：{summary['aggregate']['D+']['exact_recorded_subtotal']['total_tokens']} Token，"
        f"${summary['aggregate']['D+']['exact_recorded_subtotal']['api_equivalent_cost_usd']:.6f}。"
        "这些是小计，不能作为完整 6 案例总额。",
        "由于两种方法都包含 `missing` Usage，不能声称 6 案例的精确 Token 或费用收益。"
        "下表只展示每个案例完整记录的 Token；包含 `missing` 的案例显示为 missing。", "",
        "| 案例 | D input/cached/output/total | D+ input/cached/output/total | D 费用 | D+ 费用 |",
        "|---|---|---|---:|---:|",
    ]
    for row in rows:
        d, p = row["D"], row["D+"]
        def tokens(item):
            if item["token_value_kind"] != "exact":
                return "missing"
            return (f"{item['input_tokens']}/{item['cached_input_tokens']}/"
                    f"{item['output_tokens']}/{item['total_tokens']}")
        lines.append(
            f"| `{row['qid']}` | {tokens(d)} | {tokens(p)} | "
            f"{fmt(d['api_equivalent_cost_usd'])} | "
            f"{fmt(p['api_equivalent_cost_usd'])} |")
    lines += [
        "", "### 逐案例官方测试与耗时", "",
        "| 案例 | D 首轮 | D 最终 | D+ 首轮 | D+ 最终 | D 检索/Codex/测试/总秒 | D+ 检索/Codex/测试/总秒 |",
        "|---|---|---|---|---|---:|---:|",
    ]
    for row in rows:
        d, p = row["D"], row["D+"]
        def timing(item):
            return (f"{item['retrieval_seconds']:.2f}/{item['codex_seconds']:.2f}/"
                    f"{item['test_seconds']:.2f}/{item['total_seconds']:.2f}")
        lines.append(
            f"| `{row['qid']}` | {tests_text(d['first_round'])} | {tests_text(d['final'])} | "
            f"{tests_text(p['first_round'])} | {tests_text(p['final'])} | "
            f"{timing(d)} | {timing(p)} |")
    exact_rows = summary["all_exact_case_comparisons"]
    lines += ["", "### 两边 Usage 都完整的可比案例", ""]
    if exact_rows:
        lines += ["| 案例 | D total Token / USD | D+ total Token / USD |", "|---|---:|---:|"]
        for row in exact_rows:
            d, p = row["D"], row["D+"]
            lines.append(
                f"| `{row['qid']}` | {d['total_tokens']} / "
                f"{d['api_equivalent_cost_usd']:.6f} | {p['total_tokens']} / "
                f"{p['api_equivalent_cost_usd']:.6f} |")
        lines += ["", "这些案例可作精确配对比较；它们不能外推为 6 案例总成本。"]
        for row in exact_rows:
            d, p = row["D"], row["D+"]
            token_change = (p["total_tokens"] / d["total_tokens"] - 1) * 100
            cost_change = (p["api_equivalent_cost_usd"] / d["api_equivalent_cost_usd"] - 1) * 100
            lines.append(
                f"`{row['qid']}` 的 D+ Token 变化 {token_change:.2f}%，API 等价成本变化 {cost_change:.2f}%。")
    else:
        lines.append("无。")
    lines += [
        "", "## 证据与失败归因", "",
        "| 案例 | D 证据估计 Token/条目 | D+ 证据估计 Token/条目 | D 归因 | D+ 归因 | D+ 决策 |",
        "|---|---:|---:|---|---|---|",
    ]
    for row in rows:
        d, p = row["D"], row["D+"]
        lines.append(
            f"| `{row['qid']}` | {fmt(d['estimated_evidence_tokens'])}/"
            f"{fmt(d['delivered_evidence'])} | {fmt(p['estimated_evidence_tokens'])}/"
            f"{fmt(p['delivered_evidence'])} | {', '.join(filter(None, d['attributions'])) or '-'} | "
            f"{', '.join(filter(None, p['attributions'])) or '-'} | "
            f"{'; '.join(str(x['action']) + ': ' + str(x['reason']) for x in p['decisions'])} |")
    lines += [
        "", "D+ 保留了初始函数检索，去掉了与函数正文重复的文件级代码，并在失败后优先使用精简测试反馈。"
        "高置信证据缺口才允许一次定向补充检索；本轮 6 个案例在第二轮的策略均为补丁修订，没有重复检索。",
        "这些案例的 D+ 初始 Prompt 字符数并未下降，说明新增行为约束与现有约 5000 Token 的函数证据已接近预算上限；"
        "上下文去重收益不能由本组 Prompt 长度单独证明。",
        "", "## 未解决", "",
        "`xarray-6992` 仍为 F2P 0/12，且首轮恢复日志包含导入 `SyntaxError`；"
        "`django-16408`、`django-12851`、`sphinx-9128` 和 `sphinx-7501` 仍未修复。"
        "`matplotlib-25775` 两次调用都记录硬超时，但第二轮在终止前保存了可成功评测的补丁；"
        "`django-16408` 与 `sphinx-7501` 两次均超时且无补丁。D+ 只新增修复了 `matplotlib-25775`，"
        f"且总耗时增加 {summary['aggregate']['D+']['total_seconds'] - summary['aggregate']['D']['total_seconds']:.2f} 秒"
        f"（{(summary['aggregate']['D+']['total_seconds'] / summary['aggregate']['D']['total_seconds'] - 1) * 100:.2f}%）。",
        "", "## 原始证据", "",
        f"- D 历史记录：`{summary['sources']['D']}`",
        f"- D+ 冻结记录：`{summary['sources']['D+']}`",
        "- `provenance.json` 保留正式实验启动时的代码与配置指纹。"
        "实验后为恢复 `xarray-6992` 的官方评测，仅修正 Docker 容器名对 `+` 的归一化；"
        "原始 provenance 未被静默改写，恢复过程保存在逐次 `infrastructure_attempts.json`。",
        "- 每次调用独立保存 Prompt、Patch、事件、Usage、官方测试结果与恢复历史。", "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--d-run-root", default=(
        "results/repair/final_s23_r2/s23-r2-20261207-222944"))
    parser.add_argument("--d-plus-run-root", default=(
        "results/repair/d_plus/dplus-20261217"))
    parser.add_argument("--out-dir", default="results/repair/d_plus/summary")
    args = parser.parse_args()
    d_root, plus_root = ROOT / args.d_run_root, ROOT / args.d_plus_run_root
    config = read_json(plus_root / "config.json")
    qids = config["qids"]
    rows = []
    for qid in qids:
        rows.append({"qid": qid, "D": summarize_method(d_root, qid, "D"),
                     "D+": summarize_method(plus_root, qid, "D+")})
    aggregate = {
        method: aggregate_attempt_records([row[method] for row in rows])
        for method in ("D", "D+")
    }
    exact_cases = [row for row in rows if all(
        row[method]["token_value_kind"] == "exact" for method in ("D", "D+"))]
    summary = {
        "status": "COMPLETE", "scope": "six original S23-D failures only",
        "qids": qids, "config": config.get("d_plus"),
        "config_sha256": read_json(plus_root / "provenance.json").get("config_sha256"),
        "pricing_per_million": {"noncached_input": 2.5,
                                "cached_input": 0.25, "output": 15.0},
        "cases": rows, "aggregate": aggregate,
        "all_exact_case_comparisons": exact_cases,
        "actual_d_plus": {"successes": sum(row["D+"]["resolved"] for row in rows),
                          "cases": len(rows),
                          "new_successes": sum(row["D+"]["resolved"] and not row["D"]["resolved"]
                                               for row in rows),
                          "first_round_new_successes": sum(
                              row["D+"]["pass_at_1"] and not row["D"]["pass_at_1"]
                              for row in rows)},
        "potential_total_if_original_16_still_pass": {
            "successes": 16 + sum(row["D+"]["resolved"] and not row["D"]["resolved"]
                                  for row in rows), "cases": 22,
            "note": "scenario only; the original 16 were not rerun"},
        "sources": {"D": args.d_run_root, "D+": args.d_plus_run_root},
    }
    potential = summary["potential_total_if_original_16_still_pass"]
    potential["rate"] = potential["successes"] / potential["cases"]
    out = ROOT / args.out_dir
    write_json(out / "d_plus_summary.json", summary)
    csv_fields = ["qid", "method", "resolved", "pass_at_1", "attempts", "timeouts",
                  "input_tokens", "cached_input_tokens", "output_tokens", "total_tokens",
                  "token_value_kind", "api_equivalent_cost_usd", "retrieval_seconds",
                  "codex_seconds", "test_seconds", "total_seconds",
                  "estimated_evidence_tokens", "delivered_evidence",
                  "file_reference_evidence", "attributions", "decisions",
                  "first_round", "final"]
    with (out / "d_plus_cases.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=csv_fields)
        writer.writeheader()
        for row in rows:
            for method in ("D", "D+"):
                item = row[method]
                writer.writerow({key: (json.dumps(item[key], ensure_ascii=False)
                                       if isinstance(item[key], (list, dict)) else item[key])
                                 for key in csv_fields})
    report = ROOT / "reports" / "d_plus_report.md"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(markdown(summary), encoding="utf-8")


if __name__ == "__main__":
    main()
