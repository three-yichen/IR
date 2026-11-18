"""Encode the experiment's snapshots with the existing SweRankEmbed-Small model.

Writes WORK/cache/swerank in the exact layout app.index.DenseStore expects, so the
search app ranks these snapshots with the same dense retriever used in earlier
experiments. CPU only, no fine-tuning, no GPU.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import MODEL, WORK, read_json, write_json  # noqa: E402

SEQ_LEN = 256


def main() -> None:
    manifest = read_json(WORK / "repos/manifest.json")
    cache = WORK / "cache/swerank"
    cache.mkdir(parents=True, exist_ok=True)
    docs: list[tuple[str, str]] = []
    for full, info in manifest.items():
        root = Path(info["root"])
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            rel = str(path.relative_to(root)).replace("\\", "/")
            docs.append((f"{info['repo']}:{info['commit']}:{rel}", f"# file: {rel}\n{path.read_text(errors='replace')}"))
    docs.sort()
    ids = [d[0] for d in docs]
    print("documents", len(docs))

    from sentence_transformers import SentenceTransformer

    started = time.time()
    model = SentenceTransformer(MODEL, trust_remote_code=True, device="cpu")
    model.max_seq_length = SEQ_LEN
    model.eval()
    load_s = time.time() - started
    vectors = model.encode([d[1] for d in docs], batch_size=16, normalize_embeddings=True,
                           convert_to_numpy=True, show_progress_bar=False)
    elapsed = time.time() - started
    np.save(cache / "docs_seq256_path1.npy", vectors.astype(np.float16))
    write_json(cache / "docs_ids.json", {"count": len(ids), "ids": ids})
    write_json(cache / "encode_manifest.json", {"documents": len(ids), "load_seconds": round(load_s, 1),
                                                "encode_seconds": round(elapsed - load_s, 1),
                                                "sequence_length": SEQ_LEN, "model": MODEL})
    print("encoded", vectors.shape, "in", round(elapsed, 1), "s")


if __name__ == "__main__":
    main()

