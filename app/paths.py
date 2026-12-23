"""Filesystem locations shared by the app, the evaluators and the test helpers."""

from __future__ import annotations

import os
from pathlib import Path

WORK = Path(os.environ.get("IR_WORK", "~/.ir-work")).expanduser()
DATASET = WORK / "datasets/SWEbenchCodeRetrieval"
REPOS = WORK / "repos"
GRAPHS = WORK / "graphs"
EMB_CACHE = WORK / "cache/swerank"
ARCHIVE = WORK / "cache/doc_archive.sqlite"
VIEWS = WORK / "views"
GITMIRROR = WORK / "gitmirror"
INSTANCE_METADATA = WORK / "datasets/swebench_metadata/swebench-test.parquet"


def repo_slug(repo: str) -> str:
    return repo.replace("/", "__")
