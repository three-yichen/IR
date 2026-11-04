"""Report corpus and query statistics for the SWEbenchCodeRetrieval dataset."""

from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path

import pyarrow.parquet as pq

WORD_RE = re.compile(r"\S+")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    corpus_paths = sorted((args.dataset_dir / "corpus").glob("*.parquet"))
    table = pq.read_table(corpus_paths, columns=["id", "title", "text"])
    ids = table.column("id").to_pylist()
    titles = table.column("title").to_pylist()
    texts = table.column("text").to_pylist()

    repos = collections.Counter()
    paths = set()
    chars = 0
    words = 0
    longest = (0, "")
    per_repo_paths = collections.defaultdict(set)
    for doc_id, title, text in zip(ids, titles, texts):
        repo = doc_id.split(":", 1)[0]
        repos[repo] += 1
        paths.add(title)
        per_repo_paths[repo].add(title)
        size = len(text)
        chars += size
        words += len(WORD_RE.findall(text))
        if size > longest[0]:
            longest = (size, doc_id)

    queries = pq.read_table(sorted((args.dataset_dir / "queries").glob("*.parquet"))).to_pylist()
    qrels = pq.read_table(sorted((args.dataset_dir / "data").glob("*.parquet"))).to_pylist()
    qrel_counts = collections.Counter(
        str(row["query-id"]) for row in qrels if float(row["score"]) > 0
    )
    query_repos = collections.Counter(str(q["id"]).split("__", 1)[0] for q in queries)
    qlens = [len(WORD_RE.findall(str(q["text"]))) for q in queries]

    summary = {
        "documents": len(ids),
        "distinct_paths": len(paths),
        "repos": dict(repos.most_common()),
        "distinct_paths_per_repo": {k: len(v) for k, v in sorted(per_repo_paths.items())},
        "total_chars": chars,
        "mean_chars": round(chars / len(ids), 1),
        "total_whitespace_words": words,
        "mean_whitespace_words": round(words / len(ids), 1),
        "longest_doc": {"doc_id": longest[1], "chars": longest[0]},
        "queries": len(queries),
        "queries_with_gold": len(qrel_counts),
        "gold_labels_total": sum(qrel_counts.values()),
        "multi_gold_queries": sum(1 for v in qrel_counts.values() if v > 1),
        "query_repos": dict(query_repos.most_common()),
        "query_words": {
            "min": min(qlens),
            "max": max(qlens),
            "mean": round(sum(qlens) / len(qlens), 1),
        },
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
