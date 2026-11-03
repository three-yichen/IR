"""Audit local SWEbenchCodeRetrieval Parquet metadata and qrel references."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.dataset as ds
import pyarrow.parquet as pq


def _schema_fields(schema: pa.Schema) -> list[dict[str, str]]:
    return [{"name": field.name, "type": str(field.type)} for field in schema]


def _metadata(paths: list[Path]) -> dict[str, Any]:
    files: list[dict[str, Any]] = []
    schemas: dict[str, list[dict[str, str]]] = {}
    for path in paths:
        parquet_file = pq.ParquetFile(path)
        fields = _schema_fields(parquet_file.schema_arrow)
        files.append(
            {
                "path": str(path),
                "rows": parquet_file.metadata.num_rows,
                "row_groups": parquet_file.metadata.num_row_groups,
                "fields": fields,
            }
        )
        schemas[str(path)] = fields
    return {
        "file_count": len(files),
        "row_count": sum(item["rows"] for item in files),
        "files": files,
        "schemas_identical": len({json.dumps(value, sort_keys=True) for value in schemas.values()}) == 1,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    corpus_paths = sorted((args.dataset_dir / "corpus").glob("*.parquet"))
    query_paths = sorted((args.dataset_dir / "queries").glob("*.parquet"))
    qrel_paths = sorted((args.dataset_dir / "data").glob("*.parquet"))
    if not corpus_paths or not query_paths or not qrel_paths:
        raise SystemExit("Expected Parquet files under corpus/, queries/, and data/")

    corpus_metadata = _metadata(corpus_paths)
    query_metadata = _metadata(query_paths)
    qrel_metadata = _metadata(qrel_paths)

    corpus_ids: set[str] = set()
    corpus_id_duplicates = 0
    corpus_id_field = "id"
    for batch in ds.dataset(corpus_paths, format="parquet").scanner(columns=[corpus_id_field]).to_batches():
        for raw_id in batch.column(corpus_id_field).to_pylist():
            doc_id = str(raw_id)
            if doc_id in corpus_ids:
                corpus_id_duplicates += 1
            corpus_ids.add(doc_id)

    query_table = pq.read_table(query_paths)
    qrel_table = pq.read_table(qrel_paths)
    query_id_field = "id" if "id" in query_table.column_names else "query-id"
    qrel_query_field = "query-id"
    qrel_corpus_field = "corpus-id"
    query_ids = [str(value) for value in query_table[query_id_field].to_pylist()]
    qrel_query_ids = [str(value) for value in qrel_table[qrel_query_field].to_pylist()]
    qrel_corpus_ids = [str(value) for value in qrel_table[qrel_corpus_field].to_pylist()]

    query_id_set = set(query_ids)
    missing_query_refs = sorted(set(qrel_query_ids) - query_id_set)
    missing_corpus_refs = sorted(set(qrel_corpus_ids) - corpus_ids)
    qrels_per_query = Counter(qrel_query_ids)

    report = {
        "dataset_dir": str(args.dataset_dir),
        "pyarrow_version": pa.__version__,
        "corpus": corpus_metadata,
        "queries": query_metadata,
        "qrels": qrel_metadata,
        "consistency": {
            "corpus_unique_id_count": len(corpus_ids),
            "corpus_duplicate_id_count": corpus_id_duplicates,
            "query_unique_id_count": len(query_id_set),
            "query_duplicate_id_count": len(query_ids) - len(query_id_set),
            "qrel_unique_query_count": len(set(qrel_query_ids)),
            "qrel_unique_corpus_count": len(set(qrel_corpus_ids)),
            "qrel_pair_duplicate_count": len(qrel_query_ids) - len(set(zip(qrel_query_ids, qrel_corpus_ids))),
            "qrels_per_query_min": min(qrels_per_query.values(), default=0),
            "qrels_per_query_max": max(qrels_per_query.values(), default=0),
            "missing_query_reference_count": len(missing_query_refs),
            "missing_query_reference_examples": missing_query_refs[:10],
            "missing_corpus_reference_count": len(missing_corpus_refs),
            "missing_corpus_reference_examples": missing_corpus_refs[:10],
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
