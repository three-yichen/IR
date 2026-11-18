"""FastAPI server for the evidence-aware code search prototype."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app import evidence as ev_mod
from app import versions
from app.index import DATASET, GRAPHS, SCOPES, SnapshotIndex, load_manifest, resolve_snapshot
from app.search import FUSION_CONFIG, METHODS
from app.search import run as run_search

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="Evidence-Aware Code Search", version="0.3")
QUERY_FILE = DATASET / "queries/queries-00000-of-00001.parquet"


class SearchRequest(BaseModel):
    repo: str
    commit: str
    query: str = Field(min_length=3)
    method: str = "adaptive"
    scope: Literal["version", "commit"] = "version"
    top_k: int = Field(default=10, ge=1, le=50)
    expand: bool = True
    expand_budget: int = Field(default=10, ge=0, le=50)
    hops: int = Field(default=1, ge=1, le=3)
    layout: str = "two_tier"
    expansion_policy: Literal["all", "supported", "relevant", "ranked_conditioned"] = "ranked_conditioned"


def _key(repo: str, commit: str) -> str:
    try:
        key = resolve_snapshot(repo, commit)
    except LookupError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    if key is None:
        raise HTTPException(status_code=404, detail=f"snapshot not indexed: {repo}@{commit}")
    return key


@lru_cache(maxsize=1)
def _query_texts() -> dict[str, str]:
    if not QUERY_FILE.exists():
        return {}
    import pyarrow.parquet as pq

    return {str(r["id"]): str(r["text"]) for r in pq.read_table(QUERY_FILE).to_pylist()}


@app.get("/", response_class=FileResponse)
def home() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "route_version": ev_mod.ROUTE_VERSION, "fusion_version": "fusion-v1"}


@app.get("/api/params")
def params() -> dict:
    return {
        "route_version": ev_mod.ROUTE_VERSION,
        "fusion_version": "fusion-v1",
        "fusion_config": FUSION_CONFIG.to_dict(),
        "methods": ev_mod.METHOD_LABELS,
        "scopes": list(SCOPES),
        "fixed_weights": {k: {"bm25": v[0], "dense": v[1]} for k, v in ev_mod.FIXED_WEIGHTS.items()},
        "rules": [
            {
                "id": "R1",
                "strategy": "lexical-first",
                "weights": {"bm25": 0.7, "dense": 0.3},
                "condition": ">=3 code symbols, traceback+symbol, or path+2 symbols",
            },
            {
                "id": "R2",
                "strategy": "semantic-first",
                "weights": {"bm25": 0.3, "dense": 0.7},
                "condition": "<=1 code symbol, no paths/errors, >=300 words",
            },
            {
                "id": "R3",
                "strategy": "hedged-fusion",
                "weights": {"bm25": 0.5, "dense": 0.5},
                "condition": "mixed or weak evidence (default)",
            },
        ],
    }


@app.get("/api/repos")
def repos() -> list[dict]:
    out = []
    for full, info in load_manifest().items():
        try:
            view = versions.view_stats(info["repo"], info["commit"], info["full_commit"])
        except RuntimeError as exc:  # archive not built yet
            view = {"error": str(exc)}
        out.append(
            {
                "repo": info["repo"],
                "commit": info["commit"],
                "full_commit": full,
                "files": info["files"],
                "version_files": view.get("resolved_paths"),
                "version_paths": view.get("paths"),
                "version_source": view.get("source"),
                "version_inherited": view.get("paths_inherited_from_older_commits"),
                "version_cached": versions.view_exists(info["repo"], info["commit"]),
                "graph": (GRAPHS / f"{full}.pkl").exists(),
                "sample_queries": info.get("query_ids", [])[:5],
            }
        )
    return sorted(out, key=lambda r: (r["repo"], r["commit"]))


@app.get("/api/sample")
def sample(repo: str = Query(...), commit: str = Query(...)) -> dict:
    key = _key(repo, commit)
    qids = load_manifest()[key].get("query_ids", [])
    texts = _query_texts()
    for qid in qids:
        if qid in texts:
            return {"query_id": qid, "text": texts[qid]}
    raise HTTPException(status_code=404, detail="no example issue text available for this snapshot")


@app.post("/api/search")
def search(req: SearchRequest) -> dict:
    key = _key(req.repo, req.commit)
    if req.method not in METHODS:
        raise HTTPException(status_code=400, detail=f"unknown method {req.method}")
    try:
        index = SnapshotIndex.get(key, scope=req.scope)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    try:
        return run_search(
            index,
            req.query,
            method=req.method,
            top_k=req.top_k,
            expand=req.expand,
            expand_budget=req.expand_budget,
            hops=req.hops,
            layout=req.layout,
            expansion_policy=req.expansion_policy,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="snapshot not indexed") from None


@app.post("/api/compare")
def compare(req: SearchRequest) -> dict:
    key = _key(req.repo, req.commit)
    try:
        index = SnapshotIndex.get(key, scope=req.scope)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None
    results = {
        method: run_search(
            index,
            req.query,
            method=method,
            top_k=req.top_k,
            expand=req.expand,
            expand_budget=req.expand_budget,
            hops=req.hops,
            expansion_policy=req.expansion_policy,
        )
        for method in METHODS
    }
    adaptive_paths = [item["path"] for item in results["adaptive"]["ranked"]]
    rrf_paths = [item["path"] for item in results["fuse"]["ranked"]]
    for method, result in results.items():
        paths = [item["path"] for item in result["ranked"]]
        result["overlap_with_adaptive"] = round(
            len(set(paths) & set(adaptive_paths)) / max(len(adaptive_paths), 1), 3
        )
        result["overlap_with_rrf"] = round(
            len(set(paths) & set(rrf_paths)) / max(len(rrf_paths), 1), 3
        )
    return {
        "scope": {
            "repo": index.repo,
            "commit": index.commit,
            "files": len(index.files),
            "scope": index.scope,
        },
        "results": results,
    }

