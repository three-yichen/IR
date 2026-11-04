"""Join per-query evidence features with per-method ranks and metrics."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load_rows(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("aggregate"):
            continue
        out[row["query_id"]] = row
    return out


def first_rank(row: dict) -> int | None:
    ranks = [v for v in (row.get("ranks") or {}).values() if v is not None]
    return min(ranks) if ranks else None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--method", action="append", required=True, help="name=path")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    evidence = {json.loads(l)["query_id"]: json.loads(l) for l in args.evidence.read_text().splitlines() if l.strip()}
    methods = {}
    for spec in args.method:
        name, path = spec.split("=", 1)
        methods[name] = load_rows(Path(path))

    qids = sorted(set().union(*[set(m) for m in methods.values()]))
    rows = []
    for qid in qids:
        base = {"query_id": qid, **{k: v for k, v in evidence.get(qid, {}).items() if k != "query_id"}}
        for name, table in methods.items():
            row = table.get(qid)
            base[f"{name}_rank"] = first_rank(row) if row else None
            base[f"{name}_r10"] = row["metrics"]["recall_at_10"] if row else None
            base[f"{name}_mrr"] = row["metrics"]["mrr_at_10"] if row else None
        rows.append(base)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    header = ["query", "words", "bt_ident", "err_kw", "traceback", "code_fences"] + [f"{n} rank" for n in methods]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for r in rows:
        cells = [
            r["query_id"].replace("_", "\\_"),
            str(r.get("words")),
            str(r.get("backticked_identifiers")),
            str(r.get("error_keywords")),
            str(r.get("has_traceback")),
            str(r.get("code_fences")),
        ] + [str(r.get(f"{n}_rank") if r.get(f"{n}_rank") is not None else "-") for n in methods]
        print("| " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
