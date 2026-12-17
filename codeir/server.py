"""FastAPI product service for CodeIR."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse

from app.product_models import (
    ApplyPatchRequest,
    IndexRequest,
    RegisterProjectRequest,
    RepairRequest,
    RetryTestsRequest,
    RollbackRequest,
    SearchRequest as ProductSearchRequest,
)
from codeir import __version__
from codeir.codex import CodexRunner
from codeir.config import settings
from codeir.events import EventBus, events
from codeir.gitrepo import GitError, git_version
from codeir.indexing import IndexManager, IndexNotReady, index_manager
from codeir.patches import PatchError, PatchService, patch_service
from codeir.projects import ProjectError, ProjectRegistry, registry
from codeir.repair import CodexNotReady, RepairManager, TestRetryError, repair_manager
from codeir.search import METHOD_DESCRIPTIONS, METHOD_LABELS, METHODS, evidence_pack, search
from codeir.tasks import SearchHistoryStore, TaskError, TaskStore, search_history, task_store
from codeir.testing import run_tests
from codeir.workspace import WorkspaceError, prepare_workspace
from codeir.util import now_iso, read_json


TERMINAL_STATUSES = {"completed", "failed", "cancelled", "rejected"}


def create_app(
    *,
    projects: ProjectRegistry | None = None,
    indexes: IndexManager | None = None,
    tasks: TaskStore | None = None,
    searches: SearchHistoryStore | None = None,
    bus: EventBus | None = None,
    repairs: RepairManager | None = None,
    patches: PatchService | None = None,
) -> FastAPI:
    settings.ensure_dirs()
    project_registry = projects or registry
    buses = bus or events
    index_service = indexes or index_manager
    task_service = tasks or task_store
    search_store = searches or search_history
    patch_hold = patches or patch_service
    if repairs is None:
        repairs = RepairManager(projects=project_registry, indexes=index_service, tasks=task_service, bus=buses)
    app = FastAPI(title="CodeIR — Intelligent Code Retrieval & Repair", version=__version__)
    app.state.projects = project_registry
    app.state.indexes = index_service
    app.state.tasks = task_service
    app.state.searches = search_store
    app.state.events = buses
    app.state.repairs = repairs
    app.state.patches = patch_hold

    @app.middleware("http")
    async def local_auth(request: Request, call_next):
        if settings.api_token and request.url.path.startswith("/api"):
            if request.headers.get("x-codeir-token") != settings.api_token:
                return JSONResponse({"detail": "invalid CodeIR API token"}, status_code=401)
        return await call_next(request)

    @app.exception_handler(ProjectError)
    async def project_error(_request: Request, exc: ProjectError):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(TaskError)
    async def task_error(_request: Request, exc: TaskError):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(IndexNotReady)
    async def index_error(_request: Request, exc: IndexNotReady):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(PatchError)
    async def patch_error(_request: Request, exc: PatchError):
        return JSONResponse({"detail": str(exc), **exc.details}, status_code=exc.status)

    @app.exception_handler(GitError)
    async def git_error(_request: Request, exc: GitError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(TestRetryError)
    async def test_retry_error(_request: Request, exc: TestRetryError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.get("/", response_class=HTMLResponse)
    async def root():
        return f"""<!doctype html><html><head><meta charset="utf-8"><title>CodeIR backend</title>
        <style>body{{font:15px system-ui;max-width:760px;margin:48px auto;background:#11151c;color:#dfe7f2}}
        code{{background:#202731;padding:2px 5px;border-radius:4px}}a{{color:#7fb8ff}}</style></head><body>
        <h1>CodeIR backend</h1><p>Running version <code>{__version__}</code> on local address.</p>
        <p>Use the VS Code extension for the full workbench. API documentation: <a href="/docs">/docs</a>.</p>
        <p>Data directory: <code>{settings.data_dir}</code></p></body></html>"""

    @app.get("/api/health")
    async def health():
        return {
            "status": "ok", "service": "codeir", "version": __version__, "time": now_iso(),
            "methods": list(METHODS), "data_dir": str(settings.data_dir),
            "bind": f"{settings.host}:{settings.port}", "auth_required": bool(settings.api_token),
            "codex": {"configured": bool(settings.codex_path), "path": settings.codex_path, "model": settings.codex_model},
            "dense": {"configured": bool(settings.resolved_dense_model()), "model": settings.resolved_dense_model()},
        }

    @app.get("/api/diagnostics")
    async def diagnostics():
        codex = CodexRunner(buses).preflight()
        dense_model = settings.resolved_dense_model()
        dense_component = False
        dense_error = None
        try:
            import sentence_transformers  # noqa: F401
            import torch  # noqa: F401
            dense_component = True
        except BaseException as exc:
            dense_error = f"{type(exc).__name__}: {exc}"
        return {
            "python": os.sys.version.split()[0], "git": git_version(), "codex": codex,
            "dense": {"model": dense_model, "component_available": dense_component, "error": dense_error},
            "data_dir": str(settings.data_dir), "workspace_trust_required": settings.require_trust_header,
        }

    @app.get("/api/meta")
    async def meta():
        from scripts.s23.experiment import ARM_DEFINITIONS
        return {
            "version": __version__, "default_method": "D+", "methods": [
                {"id": method, "label": METHOD_LABELS[method], "description": METHOD_DESCRIPTIONS[method],
                 "definition": ARM_DEFINITIONS[f"S23-{method}"].__dict__}
                for method in METHODS
            ],
            "success_definitions": {
                "repaired": "A source patch exists and the configured tests passed.",
                "strict_subset_verified": "Target and regression selectors were both configured and passed.",
                "swebench_strict": "Not claimed by this product; SWE-bench grading requires its own F2P/P2P harness.",
            },
        }

    @app.post("/api/projects/register")
    async def register_project(body: RegisterProjectRequest):
        record = project_registry.register(body.path)
        return _public_project(record, index_service)

    @app.get("/api/projects")
    async def list_projects():
        return [_public_project(item, index_service, include_status=False) for item in project_registry.list()]

    @app.get("/api/projects/{project_id}")
    async def project_info(project_id: str):
        return _public_project(project_registry.project(project_id), index_service)

    @app.get("/api/projects/{project_id}/commits")
    async def project_commits(project_id: str, limit: int = Query(80, ge=1, le=300)):
        project = project_registry.project(project_id)
        return project["repository"].commits(limit)

    @app.get("/api/projects/{project_id}/file")
    async def project_file(
        project_id: str, revision: str = Query("HEAD"), path: str = Query(...),
        max_bytes: int = Query(500000, ge=1, le=5_000_000),
    ):
        project = project_registry.project(project_id)
        resolved = project["repository"].resolve(revision)
        try:
            content = project["repository"].read_snapshot_text(resolved, path, max_bytes=max_bytes)
        except FileNotFoundError:
            raise HTTPException(404, "file does not exist at this revision") from None
        return {
            "project_id": project_id, "path": path, "revision": revision,
            "source_kind": resolved["source_kind"], "commit": resolved["commit"],
            "read_only": resolved["source_kind"] == "commit", "content": content,
        }

    @app.post("/api/projects/{project_id}/index")
    async def start_index(project_id: str, body: IndexRequest):
        return index_service.start(
            project_id, body.revision, include_dense=body.include_dense, force=body.force,
        )

    @app.get("/api/projects/{project_id}/index/status")
    async def index_status(project_id: str, revision: str = Query("HEAD")):
        return index_service.status(project_id, revision)

    @app.post("/api/search")
    async def run_search(body: ProductSearchRequest):
        index = index_service.ensure(body.project_id, body.revision)
        result = search(
            index, body.query, body.method, top_k=body.top_k,
            include_functions=body.include_functions,
        )
        search_store.add(body.project_id, result)
        return result

    @app.get("/api/evidence")
    async def get_evidence(
        project_id: str, query: str, method: str = Query("D+"), revision: str = Query("HEAD"),
        context_budget_tokens: int = Query(5000, ge=500, le=50000),
    ):
        index = index_service.ensure(project_id, revision)
        result = search(index, query, method, top_k=20, include_functions=method != "B")
        return evidence_pack(result, token_budget=context_budget_tokens)

    @app.post("/api/projects/{project_id}/repair")
    async def create_repair(
        project_id: str, body: RepairRequest,
        trusted: str | None = Header(default=None, alias="x-codeir-workspace-trusted"),
    ):
        _require_trust(trusted)
        request = body.model_dump()
        request["codex_soft_timeout_seconds"] = settings.codex_soft_timeout
        request["codex_hard_timeout_seconds"] = body.codex_timeout_seconds
        return repairs.create(project_id, request)

    @app.get("/api/tasks")
    async def list_tasks(project_id: str | None = Query(None), limit: int = Query(40, ge=1, le=200)):
        return task_service.list(project_id, limit)

    @app.get("/api/tasks/{task_id}")
    async def get_task(task_id: str):
        return task_service.get(task_id)

    @app.post("/api/tasks/{task_id}/cancel")
    async def cancel_task(task_id: str):
        return repairs.cancel(task_id)

    @app.get("/api/tasks/{task_id}/events")
    async def task_events(task_id: str, after: int = Query(0, ge=0)):
        task_service.get(task_id)

        async def stream():
            cursor = after
            last_heartbeat = time.time()
            while True:
                for event in buses.read(f"task:{task_id}", cursor):
                    cursor = int(event["seq"])
                    yield f"id: {cursor}\nevent: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
                try:
                    task = task_service.get(task_id)
                except TaskError:
                    break
                if task.get("status") in TERMINAL_STATUSES and not buses.read(f"task:{task_id}", cursor):
                    break
                if time.time() - last_heartbeat > 12:
                    yield ": heartbeat\n\n"
                    last_heartbeat = time.time()
                await asyncio.sleep(0.4)

        return StreamingResponse(stream(), media_type="text/event-stream", headers={
            "Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive",
        })

    @app.get("/api/tasks/{task_id}/events/history")
    async def task_event_history(task_id: str, after: int = Query(0, ge=0)):
        task_service.get(task_id)
        return buses.read(f"task:{task_id}", after)

    @app.get("/api/tasks/{task_id}/tests")
    async def task_tests(task_id: str, attempt: int | None = Query(None, ge=1)):
        task = task_service.get(task_id)
        if attempt is None:
            attempt = max(1, len(task.get("attempts") or []))
        path = task_service.task_dir(task_id) / f"attempt-{attempt}" / "tests.json"
        result = read_json(path)
        if result is None:
            raise HTTPException(404, "test result is not available for this attempt")
        return result

    @app.get("/api/tasks/{task_id}/test-retries")
    async def task_test_retries(task_id: str):
        task = task_service.get(task_id)
        return task.get("test_retries") or []

    @app.post("/api/tasks/{task_id}/tests/retry")
    async def retry_task_tests(
        task_id: str, body: RetryTestsRequest,
        trusted: str | None = Header(default=None, alias="x-codeir-workspace-trusted"),
    ):
        _require_trust(trusted)
        return repairs.retry_tests(task_id, body.model_dump(exclude_unset=True))

    @app.get("/api/tasks/{task_id}/patch")
    async def task_patch(task_id: str):
        return patch_hold.info(task_id)

    @app.get("/api/tasks/{task_id}/patch/file")
    async def patch_file(task_id: str, path: str, side: str = Query("patched")):
        return patch_hold.file_content(task_id, path, side)

    @app.post("/api/tasks/{task_id}/patch/apply")
    async def apply_patch(
        task_id: str, body: ApplyPatchRequest,
        trusted: str | None = Header(default=None, alias="x-codeir-workspace-trusted"),
    ):
        _require_trust(trusted)
        return patch_hold.apply(
            task_id, expected_head=body.expected_head,
            allow_same_files_dirty=body.allow_same_files_dirty,
        )

    @app.post("/api/tasks/{task_id}/patch/rollback")
    async def rollback_patch(
        task_id: str, body: RollbackRequest,
        trusted: str | None = Header(default=None, alias="x-codeir-workspace-trusted"),
    ):
        _require_trust(trusted)
        return patch_hold.rollback(task_id, expected_head=body.expected_head)

    @app.post("/api/tasks/{task_id}/patch/reject")
    async def reject_patch(task_id: str):
        return patch_hold.reject(task_id)

    @app.get("/api/history")
    async def history(project_id: str | None = Query(None), limit: int = Query(40, ge=1, le=200)):
        task_rows = task_service.list(project_id, limit)
        search_rows = search_store.list(project_id, limit) if project_id else []
        combined = [_history_row(item) for item in task_rows] + search_rows
        combined.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return combined[:limit]

    @app.post("/api/test/run")
    async def test_command(
        project_id: str = Query(...), revision: str = Query("HEAD"), command: str = Query(...),
        timeout: int = Query(1200, ge=10, le=7200),
        trusted: str | None = Header(default=None, alias="x-codeir-workspace-trusted"),
    ):
        _require_trust(trusted)
        project = project_registry.project(project_id)
        revision_info = project["repository"].resolve(revision)
        output = settings.cache_dir / "tests" / f"manual-{int(time.time())}.log"
        output.parent.mkdir(parents=True, exist_ok=True)
        workspace = Path(project["path"])
        if revision_info["source_kind"] == "commit":
            workspace = output.parent / f"snapshot-{uuid.uuid4().hex[:12]}"
            try:
                prepare_workspace(Path(project["path"]), revision_info, workspace)
            except WorkspaceError as exc:
                raise HTTPException(409, f"cannot create a revision snapshot for tests: {exc}") from None
        return run_tests(workspace, command, timeout=timeout, output_path=output)

    return app


def _require_trust(value: str | None) -> None:
    if settings.require_trust_header and value != "true":
        raise HTTPException(403, "VS Code workspace trust is required for tests and repair actions")


def _public_project(project: dict, indexes: IndexManager, *, include_status: bool = True) -> dict:
    record = {key: value for key, value in project.items() if key != "repository"}
    if include_status:
        statuses = {}
        for revision in ("HEAD", "WORKTREE"):
            try:
                statuses[revision] = indexes.status(project["project_id"], revision)
            except (RuntimeError, ProjectError) as exc:
                statuses[revision] = {"status": "error", "message": str(exc)}
        record["index"] = statuses
    return record


def _history_row(task: dict) -> dict:
    """Project a task into the compact row rendered by the History panel."""
    request = task.get("request") or {}
    revision = task.get("revision") or {}
    return {
        **task, "type": "repair",
        "method": request.get("method") or "D+",
        "revision": request.get("revision") or revision.get("requested") or "HEAD",
        "commit": revision.get("commit"),
        "source_kind": revision.get("source_kind"),
        "retrieval_count": (task.get("timing") or {}).get("retrieval_count"),
        "attempt_count": len(task.get("attempts") or []),
        "timing": task.get("timing"),
    }


def _summary(task: dict) -> dict:
    return {key: task.get(key) for key in (
        "task_id", "project_id", "status", "phase", "progress", "outcome", "method", "created_at",
    )}


index_manager.event_sink = lambda project_id, kind, payload: events.emit(f"project:{project_id}", kind, payload)
app = create_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the local CodeIR backend")
    parser.add_argument("--host", default=settings.host)
    parser.add_argument("--port", type=int, default=settings.port)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    if args.host not in {"127.0.0.1", "localhost", "::1"} and not os.environ.get("CODEIR_ALLOW_NONLOCAL"):
        raise SystemExit("CodeIR refuses non-local binding without CODEIR_ALLOW_NONLOCAL=1")
    import uvicorn
    uvicorn.run("codeir.server:app", host=args.host, port=args.port, reload=args.reload)


if __name__ == "__main__":
    main()
