"""Encode only coarse-retrieved functions and score them by cosine similarity."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from scripts.s23.code_index import FunctionRecord

MODEL = "/home/three/ir-work/models/SweRankEmbed-Small"
SEQ_LEN = 256
MAX_CHARS = 6000


def function_text(record: FunctionRecord) -> str:
    return "\n".join((
        f"file: {record.path}",
        f"symbol: {record.qualified_name}",
        f"signature: {record.signature}",
        f"docstring: {record.docstring[:1200]}",
        f"calls: {', '.join(record.calls[:30])}",
        record.code[:MAX_CHARS],
    ))


def function_key(record: FunctionRecord) -> str:
    payload = function_text(record).encode("utf-8", "surrogateescape")
    return hashlib.sha256(payload).hexdigest()


def cache_path(root: Path, record: FunctionRecord) -> Path:
    return root / record.content_sha256[:2] / f"{function_key(record)}.npy"


def score_selected(model: object, query: str, records: list[FunctionRecord],
                   selected_paths: set[str], cache_root: Path,
                   batch_size: int = 16) -> tuple[dict[str, float], dict]:
    """Encode the query once and only functions in file-level candidates."""
    selected = [record for record in records
                if record.path in selected_paths and not record.path.endswith("__init__.py")]
    if not selected:
        return {}, {"selected_functions": 0, "cache_hits": 0, "encoded_functions": 0}
    query_vector = model.encode(
        [query], batch_size=1, normalize_embeddings=True,
        convert_to_numpy=True, show_progress_bar=False,
    )[0].astype(np.float32)
    vectors: dict[int, np.ndarray] = {}
    pending: list[tuple[int, FunctionRecord, Path]] = []
    for index, record in enumerate(selected):
        path = cache_path(cache_root, record)
        if path.is_file():
            value = np.load(path, mmap_mode="r")
            if value.shape == query_vector.shape:
                vectors[index] = np.asarray(value, dtype=np.float32)
                continue
        pending.append((index, record, path))
    cache_hits = len(vectors)
    for start in range(0, len(pending), batch_size):
        batch = pending[start:start + batch_size]
        values = model.encode(
            [function_text(record) for _index, record, _path in batch],
            batch_size=min(batch_size, len(batch)), normalize_embeddings=True,
            convert_to_numpy=True, show_progress_bar=False,
        ).astype(np.float32)
        for (index, _record, path), value in zip(batch, values):
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + ".tmp.npy")
            np.save(temporary, value, allow_pickle=False)
            os.replace(temporary, path)
            vectors[index] = value
    scores = {
        record.function_id: float(np.dot(query_vector, vectors[index]))
        for index, record in enumerate(selected)
    }
    return scores, {
        "selected_functions": len(selected),
        "cache_hits": cache_hits,
        "encoded_functions": len(pending),
        "model": MODEL,
        "sequence_length": SEQ_LEN,
        "max_chars": MAX_CHARS,
    }


def function_dense_from_files(records: list[FunctionRecord],
                              files: dict[str, float]) -> dict[str, float]:
    """Compatibility fallback when a model or cache is unavailable."""
    return {
        record.function_id: files[record.path]
        - 0.0001 * max(0, record.end_line - record.start_line)
        for record in records if record.path in files
    }
