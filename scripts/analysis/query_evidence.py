"""Describe each query by observable issue-text evidence (no gold labels used)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pyarrow.parquet as pq

BACKTICK_RE = re.compile(r"`([^`]{1,80})`")
PATH_RE = re.compile(r"\b[\w/.-]+\.py\b")
ERROR_RE = re.compile(r"(Traceback|Error|Exception|Warning|AttributeError|TypeError|ValueError|KeyError|IndexError|ImportError|AssertionError)\b")
CODE_FENCE_RE = re.compile(r"```")


def features(text: str) -> dict:
    tokens = text.split()
    backticks = BACKTICK_RE.findall(text)
    return {
        "chars": len(text),
        "words": len(tokens),
        "backticked_spans": len(backticks),
        "backticked_identifiers": sum(1 for b in backticks if re.fullmatch(r"[\w.\[\]()]+", b.strip())),
        "mentions_py_path": len(set(PATH_RE.findall(text))),
        "error_keywords": len(ERROR_RE.findall(text)),
        "has_traceback": bool(re.search(r"Traceback \(most recent call last\)", text)),
        "code_fences": text.count("```") // 2,
        "question_marks": text.count("?"),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries-parquet", type=Path, required=True)
    parser.add_argument("--qids", nargs="*", default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    rows = pq.read_table(args.queries_parquet).to_pylist()
    wanted = set(args.qids) if args.qids else None
    out = []
    for row in rows:
        qid = str(row["id"])
        if wanted and qid not in wanted:
            continue
        out.append({"query_id": qid, **features(str(row["text"]))})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(json.dumps(r) for r in out) + "\n")
    print(f"wrote {len(out)} rows -> {args.output}")


if __name__ == "__main__":
    main()
