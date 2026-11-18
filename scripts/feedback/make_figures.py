"""Proposal figures built only from the experiment's measured outputs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import read_json, write_json  # noqa: E402

SHORT = {
    "django__django-14311": "django autoreload",
    "django__django-16315": "django bulk_create",
    "django__django-16560": "django constraints",
    "sphinx-doc__sphinx-9229": "sphinx autodoc",
    "sympy__sympy-23262": "sympy lambdify",
    "sympy__sympy-24213": "sympy units",
}


def fig_retrieval(rows: list[dict], out: Path) -> None:
    labels = [SHORT.get(r["qid"], r["qid"].split("-")[-1]) for r in rows]
    series = []
    for key, name in (("r1", "first retrieval"), ("r2a", "second, no feedback"), ("r2b", "second, failure feedback")):
        series.append((name, [((r.get(key) or {}).get("retrieval") or {}).get("hunk_coverage", 0.0) for r in rows]))

    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    x = range(len(rows))
    width = 0.26
    colors = ["#4C78A8", "#F58518", "#54A24B"]
    for i, (name, vals) in enumerate(series):
        axes[0].bar([x + (i - 1) * width for x in x], vals, width, label=name, color=colors[i])
    axes[0].set_ylabel("gold-hunk context coverage in top-10")
    axes[0].set_ylim(0, 1.05)
    axes[0].set_title("Context coverage of the retrieved code regions")
    axes[0].set_xticks(list(x))
    axes[0].set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
    axes[0].legend(fontsize=7, frameon=False)
    axes[0].grid(axis="y", alpha=0.25)

    recall = [((r.get("r1") or {}).get("retrieval") or {}).get("recall_at_10", 0.0) for r in rows]
    axes[1].bar(list(x), recall, 0.5, color="#4C78A8")
    axes[1].set_ylim(0, 1.05)
    axes[1].set_ylabel("file-level Recall@10")
    axes[1].set_title("File-level recall is already saturated")
    axes[1].set_xticks(list(x))
    axes[1].set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
    axes[1].grid(axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def box(ax, x, y, w, h, text, color="#EAF1FB"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.02",
                                linewidth=1.0, edgecolor="#4C78A8", facecolor=color))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=8, wrap=True)


def arrow(ax, x1, y1, x2, y2):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=12,
                                 linewidth=1.0, color="#555555"))


def fig_case(rows: list[dict], qid: str, out: Path) -> None:
    row = next(r for r in rows if r["qid"] == qid)
    r1 = row["r1"]
    tests = r1["tests"] or {}
    r2b = (row.get("r2b") or {})
    retrieval_b = r2b.get("retrieval") or {}
    tests_b = r2b.get("tests") or {}
    repair = r1["repair"] or {}
    fig, ax = plt.subplots(figsize=(11, 4.2))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)
    ax.axis("off")
    box(ax, 0.1, 3.2, 1.8, 1.2, "issue text\n(%d chars)" % retrieval_b.get("query_chars", 0) if False else
        "issue text\nfrom bug report")
    box(ax, 2.3, 3.2, 1.9, 1.2, "retrieval 1\nadaptive fusion\n%d candidate files" % (r1["retrieval"]["files_ranked"]))
    box(ax, 4.5, 3.2, 1.8, 1.2, "codex repair 1\n%d s, %d files" % (repair.get("seconds", 0), len(repair.get("changed_files", []))))
    box(ax, 6.6, 3.2, 1.6, 1.2, "real tests\n%d/%d F2P pass" % (tests.get("f2p_passed", 0), tests.get("f2p_total", 0)), "#FDECEC")
    box(ax, 8.5, 3.2, 1.4, 1.2, "failure\nfeedback", "#FDECEC")
    box(ax, 8.5, 1.2, 1.4, 1.2, "query 2\n+ seeds")
    box(ax, 6.6, 1.2, 1.6, 1.2, "retrieval 2\n%s" % ("gold rank %s" % sorted(retrieval_b.get("hit_ranks", {}).values()) if retrieval_b else "n/a"))
    box(ax, 4.5, 1.2, 1.8, 1.2, "codex repair 2\n%s" % ("F2P %d/%d" % (tests_b.get("f2p_passed", 0), tests_b.get("f2p_total", 0))))
    box(ax, 2.3, 1.2, 1.9, 1.2, "test outcome\n%s" % ("resolved" if tests_b.get("resolved") else "not resolved"),
        "#E8F5E9" if tests_b.get("resolved") else "#FDECEC")
    for (x1, y1), (x2, y2) in [((1.9, 3.8), (2.3, 3.8)), ((4.2, 3.8), (4.5, 3.8)), ((6.3, 3.8), (6.6, 3.8)),
                               ((8.2, 3.8), (8.5, 3.8)), ((9.2, 3.2), (9.2, 2.4)), ((8.5, 1.8), (8.2, 1.8)),
                               ((6.6, 1.8), (6.3, 1.8)), ((4.5, 1.8), (4.2, 1.8))]:
        arrow(ax, x1, y1, x2, y2)
    ax.text(5, 4.7, "%s: retrieval and repair trace" % qid, ha="center", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=200)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--metrics", required=True)
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--case", default=None, help="qid used in the process figure")
    args = ap.parse_args()
    rows = read_json(Path(args.metrics))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    fig_retrieval(rows, outdir / "fig1_retrieval_rounds.png")
    case = args.case or rows[0]["qid"]
    fig_case(rows, case, outdir / "fig2_case_trace.png")
    print("wrote", outdir / "fig1_retrieval_rounds.png", outdir / "fig2_case_trace.png", "case:", case)


if __name__ == "__main__":
    main()

