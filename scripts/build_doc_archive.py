"""Flatten the Parquet corpus into a local SQLite document archive.

The SWEbenchCodeRetrieval corpus stores each file once under a content-hash id
'repo:commit:path'. Version-aware views need random access to file text by doc
id, which a scan of the 1.6 GB FTS table or the Parquet files cannot provide
cheaply. This script performs that pass once and keeps a compact archive that
later runs reuse.

The build is idempotent: an existing archive with the expected row count is
kept, and --force rebuilds it.
"""

from __future__ import annotations

import argparse
import sqlite3
import time
from pathlib import Path

import pyarrow.dataset as ds


def corpus_files(dataset_dir: Path) -> list[Path]:
    return sorted((dataset_dir / "corpus").glob("*.parquet"))


def expected_rows(dataset_dir: Path) -> int:
    return sum(
        ds.dataset(path, format="parquet").count_rows() for path in corpus_files(dataset_dir)
    )


def build(dataset_dir: Path, output: Path, force: bool = False) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    total = expected_rows(dataset_dir)
    if output.exists() and not force:
        connection = sqlite3.connect(output)
        try:
            rows = connection.execute("SELECT count(*) FROM docs").fetchone()[0]
        finally:
            connection.close()
        if rows == total:
            print(f"archive up to date: {rows} documents -> {output}")
            return
    if output.exists():
        output.unlink()

    connection = sqlite3.connect(output)
    connection.executescript(
        """
        PRAGMA journal_mode=OFF;
        PRAGMA synchronous=OFF;
        CREATE TABLE docs (
            doc_id TEXT PRIMARY KEY,
            repo TEXT NOT NULL,
            snapshot TEXT NOT NULL,
            path TEXT NOT NULL,
            title TEXT,
            text TEXT
        );
        """
    )
    started = time.perf_counter()
    written = 0
    for path in corpus_files(dataset_dir):
        scanner = ds.dataset(path, format="parquet").scanner(
            columns=["id", "title", "text"], batch_size=4096
        )
        for batch in scanner.to_batches():
            rows = []
            for doc_id, title, text in zip(
                batch.column("id").to_pylist(),
                batch.column("title").to_pylist(),
                batch.column("text").to_pylist(),
            ):
                repo, commit, file_path = str(doc_id).split(":", 2)
                rows.append((str(doc_id), repo, commit, file_path, title, text))
            connection.executemany(
                "INSERT OR REPLACE INTO docs(doc_id, repo, snapshot, path, title, text) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            written += len(rows)
            print(f"  {written}/{total} documents ({time.perf_counter() - started:.1f}s)", flush=True)
    connection.executescript(
        """
        CREATE INDEX docs_repo_path ON docs(repo, path);
        CREATE INDEX docs_repo_snapshot ON docs(repo, snapshot);
        """
    )
    connection.commit()
    connection.close()
    print(f"wrote {written} documents -> {output} in {time.perf_counter() - started:.1f}s")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path("/home/three/ir-work/datasets/SWEbenchCodeRetrieval"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("/home/three/ir-work/cache/doc_archive.sqlite"),
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    build(args.dataset_dir, args.output, force=args.force)


if __name__ == "__main__":
    main()
