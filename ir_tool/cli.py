"""Command-line smoke-test entry point."""

from __future__ import annotations

import argparse

from .retrieval import rank_documents


def main() -> None:
    parser = argparse.ArgumentParser(description="Run a tiny deterministic BM25 smoke test.")
    parser.add_argument("query", nargs="?", default="timeout connection")
    args = parser.parse_args()
    documents = {
        "a.py": "connection timeout handling and retry",
        "b.py": "render a response template",
        "c.py": "database connection pool",
    }
    for doc_id, score in rank_documents(args.query, documents):
        print(f"{doc_id}\t{score:.6f}")


if __name__ == "__main__":
    main()
