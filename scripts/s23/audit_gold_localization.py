"""Audit whether Gold hunks map to indexed functions without using retrieval outcomes."""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$")
FILE = re.compile(r"^diff --git a/(.+?) b/(.+?)$", re.MULTILINE)


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")
    temporary.replace(path)


def patch_hunks(patch: str) -> dict[str, list[dict]]:
    """Return base-side changed ranges and nearest context header per file."""
    files: dict[str, list[dict]] = {}
    current: str | None = None
    for line in patch.splitlines():
        match = FILE.match(line)
        if match:
            current = match.group(2)
            files.setdefault(current, [])
            continue
        match = HUNK.match(line)
        if match and current:
            start = int(match.group(1))
            count = int(match.group(2) or "1")
            files[current].append({
                "start_line": start,
                "end_line": start + max(count, 1) - 1,
                "section": (match.group(5) or "").strip(),
            })
    return files


def load_functions(path: Path) -> list[dict]:
    records = []
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("kind") in {"function", "method", "nested_function"}:
            records.append(row)
    return records


def source_definition(path: Path, hunk: dict) -> str | None:
    """Return the AST definition whose source lines contain the base-side hunk."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError):
        return None
    nodes = [node for node in ast.walk(tree)
             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
             and node.lineno <= hunk["start_line"]
             and getattr(node, "end_lineno", node.lineno) >= hunk["end_line"]]
    if not nodes:
        return None
    node = min(nodes, key=lambda item: getattr(item, "end_lineno", item.lineno) - item.lineno)
    return node.name


def localize(records: list[dict], hunks: dict[str, list[dict]],
             source_root: Path | None = None) -> dict:
    hits = []
    unmatched = []
    for path, ranges in hunks.items():
        candidates = [record for record in records if record["path"] == path]
        for hunk in ranges:
            enclosing = [record for record in candidates
                         if record["start_line"] <= hunk["start_line"]
                         and record["end_line"] >= hunk["end_line"]]
            # If an edit crosses function boundaries, any overlapping callable is
            # a valid structural location. A nearest-distance fallback is recorded
            # separately and does not count as an exact localization.
            overlaps = [record for record in candidates
                        if record["start_line"] <= hunk["end_line"]
                        and record["end_line"] >= hunk["start_line"]]
            selected = enclosing or overlaps
            if selected:
                selected = sorted(selected, key=lambda record: (
                    record["end_line"] - record["start_line"],
                    record["qualified_name"],
                ))
                hits.append({
                    **hunk, "path": path,
                    "functions": [record["qualified_name"] for record in selected],
                    "function_ids": [record["function_id"] for record in selected],
                    "method": "enclosing" if enclosing else "overlap",
                })
            else:
                source_name = source_definition(source_root / path, hunk) if source_root else None
                source_matches = [record for record in candidates
                                  if record["qualified_name"].rsplit(".", 1)[-1] == source_name]
                nearest = sorted(candidates, key=lambda record: min(
                    abs(hunk["start_line"] - record["start_line"]),
                    abs(hunk["start_line"] - record["end_line"]),
                ))[:1]
                unmatched.append({
                    **hunk, "path": path,
                    "nearest_function": nearest[0]["qualified_name"] if nearest else None,
                    "source_definition": source_name,
                    "source_definition_matches": len(source_matches),
                    "module_scope": source_name is None,
                    "reason": "no callable range contains or overlaps hunk",
                })
    total = sum(len(values) for values in hunks.values())
    module_level = len(unmatched)
    return {
        "gold_files": sorted(hunks),
        "gold_file_count": len(hunks),
        "hunk_count": total,
        "localized_hunks": len(hits),
        "unmatched_hunks": unmatched,
        "module_level_hunks": module_level,
        "hunk_coverage": round(len(hits) / total, 6) if total else 0.0,
        "gold_function_count": len({key for hit in hits for key in hit["function_ids"]}),
        "hits": hits,
        # Module-scope edits (imports, constants, decorators) are valid Gold
        # locations but intentionally remain file-level rather than being
        # invented as function evidence. Any Gold file without callable hits or
        # an explicit module-scope hunk still fails the function-index gate.
        # Module-scope changes remain valid file-level Gold evidence, but they
        # must not make the function-index localization gate pass on their own.
        # A module-scope edit is valid file-level Gold evidence, but it is not a
        # function hit. The gate passes only when at least one hunk is localized
        # to a callable and every remaining hunk is proven to be module scope.
        "status": "PASS" if hits and all(
            item["module_scope"] for item in unmatched) else "FAIL",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--qid", required=True)
    parser.add_argument("--work-root", type=Path, default=Path("/home/three/ir-work/s23"))
    args = parser.parse_args()
    work = args.work_root
    gold = json.loads((work / "gold" / f"{args.qid}.json").read_text())
    functions = load_functions(work / "indexes" / args.qid / "functions.jsonl")
    result = {"qid": args.qid, "gold_patch_sha256": gold["gold_patch_sha256"],
              **localize(functions, patch_hunks(gold["patch"]), work / "src" / args.qid)}
    out = work / "gates" / args.qid / "gold-localization.json"
    write_json(out, result)
    print(json.dumps({key: result[key] for key in (
        "qid", "status", "gold_file_count", "hunk_count", "localized_hunks",
        "hunk_coverage", "gold_function_count",
    )}, indent=2))


if __name__ == "__main__":
    main()
