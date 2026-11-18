"""Render the experiment's markdown tables from the measured metrics JSON."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import read_json, write_json  # noqa: E402


def pct(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def status(test):
    if not test:
        return "not run"
    if test.get("resolved"):
        return "PASS"
    return f"FAIL ({test.get('f2p_passed', 0)}/{test.get('f2p_total', 1)} F2P)"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--outdir", required=True)
    args = ap.parse_args()
    rows = read_json(Path(args.metrics))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    lines = ["| task | gold files | R1 Recall@10 | R1 hunk cov. | R2-A Recall@10 | R2-A hunk cov. | R2-B Recall@10 | R2-B hunk cov. |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        def cell(key, field):
            item = (r.get(key) or {}).get("retrieval")
            return pct(item.get(field)) if item else "n/a"
        lines.append(f"| {r['qid']} | {r['gold_files']} | {cell('r1', 'recall_at_10')} | {cell('r1', 'hunk_coverage')} | "
                     f"{cell('r2a', 'recall_at_10')} | {cell('r2a', 'hunk_coverage')} | "
                     f"{cell('r2b', 'recall_at_10')} | {cell('r2b', 'hunk_coverage')} |")
    (outdir / "retrieval_table.md").write_text("\n".join(lines) + "\n")

    lines = ["| task | R1 result | R1 time (s) | R1 tokens | R2-A result | R2-A tokens | R2-B result | R2-B tokens |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        def tokens(key):
            rep = (r.get(key) or {}).get("repair")
            if not rep:
                return "n/a"
            u = rep["usage"]
            return f"{u['input_tokens'] + u['output_tokens']:,}"
        def secs(key):
            rep = (r.get(key) or {}).get("repair")
            return f"{rep['seconds']:.0f}" if rep else "n/a"
        lines.append(f"| {r['qid']} | {status((r['r1'] or {}).get('tests'))} | {secs('r1')} | {tokens('r1')} | "
                     f"{status((r.get('r2a') or {}).get('tests'))} | {tokens('r2a')} | "
                     f"{status((r.get('r2b') or {}).get('tests'))} | {tokens('r2b')} |")
    (outdir / "repair_table.md").write_text("\n".join(lines) + "\n")

    solved_r1 = sum(1 for r in rows if ((r["r1"] or {}).get("tests") or {}).get("resolved"))
    solved_a = sum(1 for r in rows if ((r.get("r2a") or {}).get("tests") or {}).get("resolved"))
    solved_b = sum(1 for r in rows if ((r.get("r2b") or {}).get("tests") or {}).get("resolved"))
    summary = {"tasks": len(rows), "resolved_r1": solved_r1, "resolved_r2a": solved_a, "resolved_r2b": solved_b}
    write_json(outdir / "summary.json", summary)
    print(summary)


if __name__ == "__main__":
    main()

