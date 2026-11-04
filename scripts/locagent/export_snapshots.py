"""Export per-query base-commit repository snapshots from the Parquet corpus.

The SWEbenchCodeRetrieval corpus stores every file with `id = repo:commit:path`, so a
repository tree at a given base commit can be reconstructed exactly as the corpus saw
it. Only issue metadata (repo, base_commit) is used; patches and gold file paths are
not read here.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pyarrow.dataset as ds
import pyarrow.parquet as pq


def load_metadata(path: Path) -> dict[str, dict]:
    table = pq.read_table(path)
    cols = set(table.column_names)
    required = {"instance_id", "repo", "base_commit"}
    if not required <= cols:
        raise SystemExit(f"metadata missing columns {required - cols}; present={sorted(cols)}")
    return {str(r["instance_id"]): r for r in table.to_pylist()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--queries", type=Path, required=True, help="parquet or jsonl of query ids")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-queries", type=int, default=None)
    parser.add_argument("--qids", nargs="*", default=None)
    args = parser.parse_args()

    meta = load_metadata(args.metadata)
    if args.queries.suffix == ".jsonl":
        query_ids = [json.loads(l)["id"] for l in args.queries.read_text().splitlines() if l.strip()]
    else:
        query_ids = [str(r["id"]) for r in pq.read_table(args.queries).to_pylist()]
    if args.max_queries:
        query_ids = query_ids[: args.max_queries]
    if args.qids:
        wanted = set(args.qids)
        query_ids = [q for q in query_ids if q in wanted]

    # Corpus doc ids use the short (8-char) commit prefix, metadata stores the full hash.
    wanted: dict[tuple[str, str], dict] = {}
    for qid in query_ids:
        row = meta.get(qid)
        if row is None:
            print(f"skip {qid}: no metadata")
            continue
        full_commit = str(row["base_commit"])
        key = (str(row["repo"]), full_commit[:8])
        entry = wanted.setdefault(key, {"full_commit": full_commit, "query_ids": []})
        if qid not in entry["query_ids"]:
            entry["query_ids"].append(qid)
    print(f"queries={len(query_ids)} snapshots={len(wanted)}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    manifest_path = args.output_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
    corpus = ds.dataset(sorted((args.dataset_dir / "corpus").glob("*.parquet")), format="parquet")
    scanner = corpus.scanner(columns=["id", "title", "text"], batch_size=2048)
    for batch in scanner.to_batches():
        for doc_id, title, text in zip(
            batch.column("id").to_pylist(),
            batch.column("title").to_pylist(),
            batch.column("text").to_pylist(),
        ):
            repo, commit, path = doc_id.split(":", 2)
            key = (repo, commit[:8])
            if key not in wanted:
                continue
            info = wanted[key]
            target = args.output_dir / repo.replace("/", "__") / info["full_commit"] / path
            if target.exists():
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8", errors="replace")
            entry = manifest.setdefault(
                info["full_commit"],
                {
                    "repo": repo,
                    "commit": commit,
                    "full_commit": info["full_commit"],
                    "query_ids": info["query_ids"],
                    "root": str(args.output_dir / repo.replace("/", "__") / info["full_commit"]),
                    "files": 0,
                },
            )
            entry["files"] += 1

    out = manifest_path
    out.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"wrote {sum(v['files'] for v in manifest.values())} files across {len(manifest)} snapshots -> {out}")


if __name__ == "__main__":
    main()
