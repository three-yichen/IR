"""Asynchronous repair lifecycle: retrieval, Codex, tests, attribution and retry."""

from __future__ import annotations

import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from codeir.codex import CodexRunner
from codeir.config import settings
from codeir.events import EventBus, events
from codeir.indexing import IndexManager, IndexNotReady, index_manager
from codeir.projects import ProjectRegistry, registry
from codeir.search import evidence_pack, merge_evidence_packs, search, supplemental_query
from codeir.tasks import TaskStore, task_store
from codeir.testing import preflight_test_environment, run_tests
from codeir.util import atomic_write_json, now_iso, read_json, run_command
from codeir.workspace import WorkspaceError, prepare_workspace
from scripts.feedback.feedback import concise_feedback_text, feedback_text
from scripts.repair.attribution import classify
from scripts.repair.control import RETRIEVE, decide_action, decide_d_plus
from scripts.repair.profile import build_profile
from scripts.s23.experiment import ARM_DEFINITIONS
from scripts.s23.token_usage import aggregate_usages, api_equivalent_cost


class RepairManager:
    def __init__(
        self,
        *,
        projects: ProjectRegistry | None = None,
        indexes: IndexManager | None = None,
        tasks: TaskStore | None = None,
        bus: EventBus | None = None,
        codex: CodexRunner | None = None,
    ) -> None:
        self.projects = projects or registry
        self.indexes = indexes or index_manager
        self.tasks = tasks or task_store
        self.bus = bus or events
        self.codex = codex or CodexRunner(self.bus)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="codeir-repair")
        self._cancelled: set[str] = set()
        self._lock = threading.RLock()

    def create(self, project_id: str, request: dict) -> dict:
        project = self.projects.project(project_id)
        revision = project["repository"].resolve(request.get("revision", "HEAD"))
        task = self.tasks.create(project_id, request, revision)
        method = str(request.get("method", "D+")).upper()
        if method in {"A", "B", "C", "D", "E", "D+"}:
            task = self.tasks.update(task["task_id"], method_definition=ARM_DEFINITIONS[f"S23-{method}"].__dict__)
        self.bus.emit(f"task:{task['task_id']}", "task.created", {
            "task_id": task["task_id"], "project_id": project_id,
            "method": request.get("method", "D+"), "revision": revision,
        })
        self.pool.submit(self._run, task["task_id"])
        return task

    def cancel(self, task_id: str) -> dict:
        task = self.tasks.get(task_id)
        if task["status"] in {"completed", "failed", "cancelled", "rejected"}:
            return task
        with self._lock:
            self._cancelled.add(task_id)
        task = self.tasks.update(task_id, cancel_requested=True)
        self.bus.emit(f"task:{task_id}", "task.cancel_requested", {"task_id": task_id})
        return task

    def retry_tests(self, task_id: str, changes: dict) -> dict:
        """Re-run an existing patch without invoking Codex or retrieval again."""
        task = self.tasks.get(task_id)
        if task.get("status") not in {"completed", "failed"}:
            raise TestRetryError("tests can only be retried after a task has finished", status=409)
        if task.get("retry_requested_at"):
            raise TestRetryError("a test retry is already running", status=409)
        patch_file = self.tasks.task_dir(task_id) / "patch.diff"
        if not patch_file.exists() or not patch_file.read_text(encoding="utf-8", errors="replace").strip():
            raise TestRetryError("this task has no patch to verify")
        request = dict(task.get("request") or {})
        for key in ("test_command", "test_python_path", "target_tests", "regression_tests"):
            if key in changes:
                request[key] = changes[key]
        if "test_timeout_seconds" in changes:
            request["test_timeout_seconds"] = changes["test_timeout_seconds"]
        retry_id = uuid.uuid4().hex
        retries = list(task.get("test_retries") or [])
        retry_record = {
            "retry_id": retry_id, "status": "queued", "created_at": now_iso(),
            "request": {
                key: request.get(key) for key in (
                    "test_command", "test_python_path", "target_tests",
                    "regression_tests", "test_timeout_seconds",
                )
            },
            "test_command": request.get("test_command"),
            "test_python_path": request.get("test_python_path"),
        }
        retries.append(retry_record)
        updated = self.tasks.update(
            task_id, request=request, status="queued", phase="testing_retry", progress=98,
            message="Retrying tests against the existing patch", test_retries=retries,
            retry_requested_at=now_iso(), cancel_requested=False,
        )
        self.bus.emit(f"task:{task_id}", "repair.tests.retry_requested", {
            "retry_id": retry_id, "test_command": request.get("test_command"),
            "test_python_path": request.get("test_python_path"),
        })
        self.pool.submit(self._retry_tests, task_id, retry_id)
        return updated

    def _cancelled_now(self, task_id: str) -> bool:
        with self._lock:
            if task_id in self._cancelled:
                return True
        try:
            return bool(self.tasks.get(task_id).get("cancel_requested"))
        except Exception:
            return True

    def _phase(self, task_id: str, phase: str, progress: int, message: str, **payload) -> None:
        self.tasks.update(task_id, phase=phase, progress=progress, message=message)
        self.bus.emit(f"task:{task_id}", f"repair.{phase}", {"phase": phase, "progress": progress, "message": message, **payload})

    def _run(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        task_dir = self.tasks.task_dir(task_id)
        started = time.perf_counter()
        try:
            request = task["request"]
            method = str(request.get("method", "D+")).upper()
            revision_name = request.get("revision", "HEAD")
            project = self.projects.project(task["project_id"])
            self._phase(task_id, "preparing", 2, "Resolving revision and index")
            index = self._ensure_index(task_id, task["project_id"], revision_name)
            if self._cancelled_now(task_id):
                return self._cancel(task, task_dir, started)

            self._phase(task_id, "retrieval", 12, "Retrieving revision-scoped evidence")
            retrieval_started = time.perf_counter()
            if method == "A":
                result = search(index, request["issue"], "A", top_k=int(request.get("top_k", 10)))
            else:
                result = search(
                    index, request["issue"], method, top_k=int(request.get("top_k", 10)),
                    include_functions=method != "B",
                )
            retrieval_seconds = round(time.perf_counter() - retrieval_started, 3)
            retrieval_total_seconds = retrieval_seconds if method != "A" else 0.0
            pack = evidence_pack(result, token_budget=int(request.get("context_budget_tokens", 5000)))
            atomic_write_json(task_dir / "retrieval.json", result)
            atomic_write_json(task_dir / "evidence_pack.json", pack)
            self.bus.emit(f"task:{task_id}", "repair.retrieval.finished", {
                "method": method, "files": len(result.get("files") or []),
                "functions": len(result.get("functions") or []), "seconds": retrieval_seconds,
                "estimated_tokens": pack["estimated_tokens"],
            })
            task = self.tasks.update(
                task_id, initial_retrieval={
                    "method": method, "files": len(result.get("files") or []),
                    "functions": len(result.get("functions") or []), "seconds": retrieval_seconds,
                    "estimated_tokens": pack["estimated_tokens"], "evidence_files": pack["files"][:20],
                },
            )
            if self._cancelled_now(task_id):
                return self._cancel(task, task_dir, started)

            self._phase(task_id, "isolating", 20, "Creating isolated Git workspace")
            workspace = self._workspace_path(task_id, task_dir)
            workspace_info = prepare_workspace(project["path"], task["revision"], workspace)
            task = self.tasks.update(task_id, workspace=workspace_info)
            self.bus.emit(f"task:{task_id}", "repair.workspace.ready", workspace_info)

            self._phase(task_id, "preflight", 22, "Checking Python and pytest before Codex")
            test_preflight = preflight_test_environment(
                workspace, request.get("test_command"),
                target_tests=request.get("target_tests") or [],
                regression_tests=request.get("regression_tests") or [],
                python_path=request.get("test_python_path"),
                timeout=int(request.get("test_timeout_seconds", 1200)),
            )
            atomic_write_json(task_dir / "test_preflight.json", test_preflight)
            self.bus.emit(f"task:{task_id}", "repair.test_preflight", {
                "status": test_preflight.get("status"), "available": test_preflight.get("available"),
                "python_path": test_preflight.get("path"), "source": test_preflight.get("source"),
                "python_version": test_preflight.get("python_version"),
                "pytest_version": test_preflight.get("pytest_version"),
                "message": test_preflight.get("message") or test_preflight.get("error"),
            })
            task = self.tasks.update(task_id, test_preflight=test_preflight)
            if not test_preflight.get("available"):
                raise TestEnvironmentNotReady(
                    test_preflight.get("error") or test_preflight.get("collect_output")
                    or "Python test environment is unavailable"
                )

            preflight = self.codex.preflight()
            if not preflight.get("available"):
                raise CodexNotReady(preflight.get("version") or "Codex executable is unavailable")

            current_pack = pack
            feedback = None
            supplemental_count = 0
            attempts = []
            max_attempts = int(request.get("max_attempts", 2))
            previous_failure = None
            for attempt_no in range(1, max_attempts + 1):
                if self._cancelled_now(task_id):
                    return self._cancel(task, task_dir, started)
                attempt_dir = task_dir / f"attempt-{attempt_no}"
                attempt_dir.mkdir(parents=True, exist_ok=True)
                progress = 25 + int(50 * (attempt_no - 1) / max(1, max_attempts))
                self._phase(task_id, "codex", progress, f"Codex repair attempt {attempt_no}/{max_attempts}", attempt=attempt_no)
                codex_started = time.perf_counter()
                codex_result = self.codex.run(
                    task_id=task_id, attempt=attempt_no, issue=request["issue"],
                    evidence_prompt=current_pack["prompt"], feedback=feedback,
                    workspace=workspace, output_dir=attempt_dir,
                    soft_timeout=int(request.get("codex_soft_timeout_seconds", settings.codex_soft_timeout)),
                    hard_timeout=int(request.get("codex_timeout_seconds", settings.codex_hard_timeout)),
                    cancel_check=lambda: self._cancelled_now(task_id),
                    event_sink=lambda kind, payload: self.bus.emit(f"task:{task_id}", kind, {"attempt": attempt_no, **payload}),
                    optimized_prompt=method == "D+",
                )
                codex_seconds = round(time.perf_counter() - codex_started, 3)
                if codex_result.get("status") == "cancelled" or self._cancelled_now(task_id):
                    attempts.append(_attempt_summary(attempt_no, codex_result, None, None))
                    self.tasks.update(task_id, attempts=attempts)
                    return self._cancel(task, task_dir, started)
                if codex_result.get("status") == "codex_unavailable":
                    raise CodexNotReady(codex_result.get("error") or "Codex executable is unavailable")

                self._phase(task_id, "testing", min(90, progress + 8), f"Running tests after attempt {attempt_no}", attempt=attempt_no)
                test_started = time.perf_counter()
                test_result = run_tests(
                    workspace, request.get("test_command"),
                    target_tests=request.get("target_tests") or [],
                    regression_tests=request.get("regression_tests") or [],
                    timeout=int(request.get("test_timeout_seconds", 1200)),
                    output_path=attempt_dir / "tests.log",
                    python_path=request.get("test_python_path"),
                    cancel_check=lambda: self._cancelled_now(task_id),
                )
                test_seconds = round(time.perf_counter() - test_started, 3)
                atomic_write_json(attempt_dir / "tests.json", test_result)
                self.bus.emit(f"task:{task_id}", "repair.tests.finished", {
                    "attempt": attempt_no, "status": test_result.get("status"),
                    "tests_total": test_result.get("tests_total"), "tests_passed": test_result.get("tests_passed"),
                    "tests_failed": test_result.get("tests_failed"), "seconds": test_seconds,
                })
                if test_result.get("status") == "cancelled" or self._cancelled_now(task_id):
                    attempts.append(_attempt_summary(attempt_no, codex_result, test_result, None))
                    self.tasks.update(task_id, attempts=attempts)
                    return self._cancel(task, task_dir, started)

                passed = test_result.get("status") == "passed"
                patch_present = bool(codex_result.get("patch") or "")
                outcome = _attempt_outcome(codex_result, test_result, passed, patch_present)
                attribution = None
                decision = None
                if passed:
                    decision = {"action": "COMPLETE", "should_retrieve": False, "reason": "configured tests passed"}
                elif test_result.get("status") in {"not_executed", "environment_error", "timeout"}:
                    decision = {"action": "STOP", "should_retrieve": False, "reason": f"test status is {test_result.get('status')}"}
                elif attempt_no >= max_attempts:
                    decision = {"action": "STOP", "should_retrieve": False, "reason": "maximum repair attempts reached"}
                else:
                    failure = test_result.get("failure_signals") or {}
                    p2p_regressions = _matching_regressions(
                        test_result.get("failing_tests") or [], request.get("regression_tests") or []
                    )
                    profile = build_profile(
                        failure, changed_files=codex_result.get("patch_files") or [],
                        evidence_files=current_pack.get("files") or [], patch_bytes=codex_result.get("patch_bytes") or 0,
                        p2p_regressions=p2p_regressions, timed_out=bool(codex_result.get("hard_timed_out")),
                    )
                    attribution = classify(failure, profile=profile, p2p_regressions=p2p_regressions)
                    if method == "D+":
                        decision_obj = decide_d_plus(
                            attribution, profile, attempt_no, supplemental_count,
                            max_attempts, 1,
                        )
                        decision = decision_obj.to_dict()
                    elif method == "D":
                        decision_obj = decide_action(attribution, profile, attempt_no, supplemental_count, max_attempts, 1)
                        decision = decision_obj.to_dict()
                    else:
                        decision = {"action": "REVISE_PATCH", "should_retrieve": False,
                                    "reason": "feedback-only retry; initial evidence is retained"}
                    feedback = (
                        concise_feedback_text(failure, codex_result.get("patch_files") or [])
                        if method == "D+" else feedback_text(
                            failure, codex_result.get("patch_files") or [],
                            current_pack.get("files") or [],
                        )
                    )
                    (attempt_dir / "feedback.txt").write_text(feedback, encoding="utf-8")
                attempt_summary = _attempt_summary(attempt_no, codex_result, test_result, decision)
                attempt_summary.update({"outcome": outcome, "attribution": attribution.to_dict() if attribution else None})
                attempts.append(attempt_summary)
                task = self.tasks.update(task_id, attempts=attempts, latest_outcome=outcome)
                if decision:
                    atomic_write_json(attempt_dir / "decision.json", decision)
                    self.bus.emit(f"task:{task_id}", "repair.decision", {
                        "attempt": attempt_no, "decision": decision,
                        "attribution": attribution.to_dict() if attribution else None,
                    })
                if passed or decision.get("action") != "REVISE_PATCH" and not decision.get("should_retrieve"):
                    if decision.get("action") == RETRIEVE:
                        pass
                    else:
                        return self._finish(task_id, task_dir, attempts, started, outcome, retrieval_total_seconds, supplemental_count)
                if decision.get("should_retrieve"):
                    query = supplemental_query(request["issue"], test_result.get("failure_signals") or {},
                                               codex_result.get("patch_files") or [])
                    self._phase(task_id, "retrieval", min(95, progress + 10), "Adaptive system requested supplemental retrieval")
                    supplement = search(
                        index, query, "C" if method == "D" else "D+",
                        top_k=int(request.get("top_k", 10)), include_functions=True,
                    )
                    supplement_pack = evidence_pack(supplement, token_budget=int(request.get("context_budget_tokens", 5000)))
                    current_pack = (merge_evidence_packs(current_pack, supplement_pack)
                                    if method == "D+" else _merge_packs(current_pack, supplement_pack))
                    supplemental_count += 1
                    retrieval_total_seconds += float(supplement.get("timing", {}).get("total_ms", 0.0)) / 1000.0
                    atomic_write_json(attempt_dir / "supplemental_query.md", {"query": query})
                    atomic_write_json(attempt_dir / "supplemental_retrieval.json", supplement)
                    self.bus.emit(f"task:{task_id}", "repair.retrieval.supplemental", {
                        "attempt": attempt_no, "files": len(supplement.get("files") or []),
                        "functions": len(supplement.get("functions") or []),
                    })
            return self._finish(
                task_id, task_dir, attempts, started,
                attempts[-1].get("outcome", "failed"), retrieval_total_seconds, supplemental_count,
            )
        except CodexNotReady as exc:
            self._fail(task_id, task_dir, "codex_unavailable", str(exc), started)
        except TestEnvironmentNotReady as exc:
            self._fail(task_id, task_dir, "environment_error", str(exc), started)
        except TaskCancelled:
            self._cancel(task, task_dir, started)
        except IndexNotReady as exc:
            self._fail(task_id, task_dir, "index_error", str(exc), started)
        except BaseException as exc:
            self._fail(task_id, task_dir, "error", f"{type(exc).__name__}: {exc}", started,
                       detail=traceback.format_exc(limit=8))

    def _retry_tests(self, task_id: str, retry_id: str) -> None:
        task = self.tasks.get(task_id)
        task_dir = self.tasks.task_dir(task_id)
        started = time.perf_counter()
        try:
            request = task.get("request") or {}
            patch_file = task_dir / "patch.diff"
            patch = patch_file.read_text(encoding="utf-8", errors="replace") if patch_file.exists() else ""
            if not patch.strip():
                raise TestRetryError("this task has no patch to verify")
            workspace = self._retry_workspace(task, task_dir)
            self._phase(task_id, "preflight", 98, "Checking the corrected test environment")
            preflight = preflight_test_environment(
                workspace, request.get("test_command"),
                target_tests=request.get("target_tests") or [],
                regression_tests=request.get("regression_tests") or [],
                python_path=request.get("test_python_path"),
                timeout=int(request.get("test_timeout_seconds", 1200)),
            )
            atomic_write_json(task_dir / "test_preflight.json", preflight)
            self.tasks.update(task_id, test_preflight=preflight)
            self.bus.emit(f"task:{task_id}", "repair.test_preflight", {
                "retry_id": retry_id, "status": preflight.get("status"),
                "available": preflight.get("available"), "python_path": preflight.get("path"),
                "source": preflight.get("source"), "message": preflight.get("message") or preflight.get("error"),
            })
            if not preflight.get("available"):
                raise TestEnvironmentNotReady(
                    preflight.get("error") or preflight.get("collect_output") or "test environment is unavailable"
                )
            self._phase(task_id, "testing", 99, "Retrying tests against the existing patch")
            retry_dir = task_dir / "test-retries" / retry_id
            retry_dir.mkdir(parents=True, exist_ok=True)
            test_result = run_tests(
                workspace, request.get("test_command"),
                target_tests=request.get("target_tests") or [],
                regression_tests=request.get("regression_tests") or [],
                timeout=int(request.get("test_timeout_seconds", 1200)),
                output_path=retry_dir / "tests.log",
                python_path=request.get("test_python_path"),
                cancel_check=lambda: self._cancelled_now(task_id),
            )
            test_result["retry_id"] = retry_id
            atomic_write_json(retry_dir / "tests.json", test_result)
            self.bus.emit(f"task:{task_id}", "repair.tests.retry_finished", {
                "retry_id": retry_id, "status": test_result.get("status"),
                "tests_total": test_result.get("tests_total"),
                "tests_passed": test_result.get("tests_passed"),
                "tests_failed": test_result.get("tests_failed"),
                "python_path": test_result.get("python_path"),
                "python_source": test_result.get("python_source"),
            })
            task = self.tasks.get(task_id)
            retries = list(task.get("test_retries") or [])
            for item in retries:
                if item.get("retry_id") == retry_id:
                    item.update({
                        "status": test_result.get("status"), "finished_at": now_iso(),
                        "tests_total": test_result.get("tests_total"),
                        "tests_passed": test_result.get("tests_passed"),
                        "tests_failed": test_result.get("tests_failed"),
                        "seconds": test_result.get("seconds"),
                        "python_path": test_result.get("python_path"),
                        "python_source": test_result.get("python_source"),
                        "test_result": test_result,
                    })
            passed = test_result.get("status") == "passed"
            if test_result.get("status") == "cancelled":
                return self._cancel(task, task_dir, started)
            status = test_result.get("status")
            if passed:
                outcome = "repaired"
            elif status == "environment_error":
                outcome = "environment_error"
            elif status == "timeout":
                outcome = "test_timeout"
            elif status == "not_executed":
                outcome = "patch_generated_unverified"
            else:
                outcome = "tests_failed"
            self.tasks.update(
                task_id, status="completed", phase="completed", progress=100,
                outcome=outcome, latest_outcome=outcome, message=_outcome_message(outcome),
                finished_at=now_iso(), test_retries=retries,
                latest_test=test_result, retry_requested_at=None,
                error=None, error_detail=None,
            )
            self.bus.emit(f"task:{task_id}", "task.completed", {
                "task_id": task_id, "outcome": outcome, "retry_id": retry_id,
                "patch": task.get("final_patch"),
            })
        except TestEnvironmentNotReady as exc:
            self._retry_failed(task_id, retry_id, "environment_error", str(exc), started)
        except TestRetryError as exc:
            self._retry_failed(task_id, retry_id, "error", str(exc), started)
        except BaseException as exc:
            self._retry_failed(task_id, retry_id, "error", f"{type(exc).__name__}: {exc}", started)

    def _retry_workspace(self, task: dict, task_dir: Path) -> Path:
        recorded = (task.get("workspace") or {}).get("workspace")
        workspace = Path(recorded) if recorded else self._workspace_path(task["task_id"], task_dir)
        if workspace.exists():
            shutil.rmtree(workspace)
        project = self.projects.project(task["project_id"])
        prepare_workspace(project["path"], task["revision"], workspace)
        patch_file = task_dir / "patch.diff"
        apply = run_command(
            ["git", "-C", str(workspace), "apply", "--binary", "--whitespace=nowarn", str(patch_file)],
            timeout=180,
        )
        if apply["exit_code"] != 0:
            raise TestRetryError(apply["stderr"] or "existing patch no longer applies to its baseline")
        return workspace

    def _retry_failed(self, task_id: str, retry_id: str, outcome: str, message: str, started: float) -> None:
        task = self.tasks.get(task_id)
        retries = list(task.get("test_retries") or [])
        for item in retries:
            if item.get("retry_id") == retry_id:
                item.update({
                    "status": outcome, "finished_at": now_iso(), "error": message,
                    "seconds": round(time.perf_counter() - started, 2),
                    "test_result": {
                        "status": outcome, "executed": False, "error": message,
                        "retry_id": retry_id,
                    },
                })
        self.tasks.update(
            task_id, status="completed", phase="completed", progress=100,
            outcome=outcome, latest_outcome=outcome, message=_outcome_message(outcome), test_retries=retries,
            finished_at=now_iso(), retry_requested_at=None, latest_test_error=message,
        )
        self.bus.emit(f"task:{task_id}", "repair.tests.retry_failed", {
            "retry_id": retry_id, "status": outcome, "message": message,
        })

    def _workspace_path(self, task_id: str, task_dir: Path) -> Path:
        """Pick a workspace root the Codex process itself can operate in.

        A native Codex build runs in the task directory. A Windows codex.exe needs a
        Windows-visible path; WSL-only directories and UNC shares make its shell helper
        fail, so the isolated workspace moves to the Windows work root.
        """
        local = task_dir / "workspace"
        uses_windows = getattr(self.codex, "uses_windows_path_mode", None)
        if not callable(uses_windows) or not uses_windows() or local.as_posix().startswith("/mnt/"):
            return local
        root = settings.resolved_windows_work_root()
        if root is None:
            raise WorkspaceError(
                "Codex is a Windows executable but the CodeIR data directory is on the Linux "
                "filesystem. Set CODEIR_WINDOWS_WORK_ROOT to a Windows-visible path such as "
                "/mnt/c/Users/<you>/AppData/Local/CodeIR/jobs, or use a Linux Codex build."
            )
        return root / task_id / "workspace"

    def _ensure_index(self, task_id: str, project_id: str, revision: str):
        try:
            return self.indexes.ensure(project_id, revision)
        except IndexNotReady:
            self._phase(task_id, "indexing", 5, "Building the selected revision index")
            self.indexes.start(project_id, revision, include_dense=True, force=False)
            deadline = time.time() + 60 * 60
            while time.time() < deadline:
                if self._cancelled_now(task_id):
                    raise TaskCancelled()
                status = self.indexes.status(project_id, revision)
                self.tasks.update(task_id, phase="indexing", progress=max(5, int(status.get("progress", 0) * 0.08)), message=status.get("message"))
                self.bus.emit(f"task:{task_id}", "repair.index.progress", {
                    "progress": status.get("progress"), "stage": status.get("stage"), "message": status.get("message"),
                })
                if status["status"] == "ready":
                    return self.indexes.ensure(project_id, revision)
                if status["status"] == "stale":
                    self.indexes.start(project_id, revision, include_dense=True, force=True)
                if status["status"] == "error":
                    raise IndexNotReady(status.get("message") or "index build failed")
                time.sleep(0.75)
            raise IndexNotReady("index build exceeded the one-hour service limit")

    def _finish(
        self, task_id: str, task_dir: Path, attempts: list[dict], started: float, outcome: str,
        retrieval_seconds: float = 0.0, supplemental_retrievals: int = 0,
    ) -> None:
        latest = attempts[-1] if attempts else {}
        patch = ""
        patch_file = task_dir / "patch.diff"
        attempt_patch = Path(latest.get("patch_path", "")) if latest.get("patch_path") else None
        if attempt_patch and attempt_patch.exists():
            patch = attempt_patch.read_text(encoding="utf-8", errors="replace")
            patch_file.write_text(patch, encoding="utf-8")
        else:
            patch_file.write_text("", encoding="utf-8")
        total_seconds = round(time.perf_counter() - started, 2)
        task_state = self.tasks.get(task_id)
        timing = {
            "total_seconds": total_seconds,
            "retrieval_seconds": round(retrieval_seconds, 3),
            "codex_seconds": sum(float(item.get("codex_seconds") or 0) for item in attempts),
            "test_seconds": sum(float(item.get("test_seconds") or 0) for item in attempts),
            "retrieval_count": (0 if task_state.get("request", {}).get("method") == "A" else 1) + supplemental_retrievals,
        }
        usage = aggregate_usages([item.get("usage") or {} for item in attempts])
        timing["usage"] = usage
        timing["cost"] = api_equivalent_cost(usage)
        task = self.tasks.update(
            task_id, status="completed", phase="completed", progress=100,
            outcome=outcome, message=_outcome_message(outcome), finished_at=now_iso(),
            attempts=attempts, final_patch={
                "path": str(patch_file), "bytes": len(patch.encode("utf-8")),
                "lines": patch.count("\n"), "files": latest.get("patch_files") or [],
                "present": bool(patch.strip()),
            }, timing=timing,
        )
        self.bus.emit(f"task:{task_id}", "task.completed", {
            "task_id": task_id, "outcome": outcome, "timing": timing,
            "patch": task["final_patch"],
        })

    def _cancel(self, task: dict, task_dir: Path, started: float) -> None:
        task_id = task["task_id"]
        self.tasks.update(
            task_id, status="cancelled", phase="cancelled", progress=100,
            outcome="cancelled", message="Cancelled by user", finished_at=now_iso(),
            retry_requested_at=None,
            timing={"total_seconds": round(time.perf_counter() - started, 2)},
        )
        self.bus.emit(f"task:{task_id}", "task.cancelled", {"task_id": task_id})

    def _fail(self, task_id: str, task_dir: Path, outcome: str, message: str, started: float, detail: str | None = None) -> None:
        self.tasks.update(
            task_id, status="failed", phase="failed", progress=100, outcome=outcome,
            error=message, error_detail=detail, message=message, finished_at=now_iso(),
            timing={"total_seconds": round(time.perf_counter() - started, 2)},
        )
        self.bus.emit(f"task:{task_id}", "task.failed", {
            "task_id": task_id, "outcome": outcome, "error": message,
        })


def _attempt_summary(attempt: int, codex_result: dict, test_result: dict | None, decision: dict | None) -> dict:
    usage = codex_result.get("usage") or {}
    return {
        "attempt": attempt, "codex_status": codex_result.get("status"),
        "codex_seconds": codex_result.get("seconds"), "hard_timed_out": codex_result.get("hard_timed_out", False),
        "soft_timed_out": codex_result.get("soft_timed_out", False),
        "patch_path": codex_result.get("patch_path"), "patch_files": codex_result.get("patch_files") or [],
        "patch_bytes": codex_result.get("patch_bytes", 0), "patch_lines": codex_result.get("patch_lines", 0),
        "usage": usage, "cost": codex_result.get("cost") or api_equivalent_cost(usage),
        "prompt_chars": codex_result.get("prompt_chars"),
        "test_status": (test_result or {}).get("status"),
        "test_seconds": (test_result or {}).get("seconds"),
        "tests_total": (test_result or {}).get("tests_total"),
        "tests_passed": (test_result or {}).get("tests_passed"),
        "tests_failed": (test_result or {}).get("tests_failed"),
        "strict_subset_verified": (test_result or {}).get("strict_subset_verified", False),
        "failing_tests": (test_result or {}).get("failing_tests") or [],
        "decision": decision,
    }


def _attempt_outcome(codex_result: dict, test_result: dict, passed: bool, patch_present: bool) -> str:
    status = test_result.get("status")
    if status == "cancelled":
        return "cancelled"
    if passed and patch_present:
        return "repaired"
    if passed and not patch_present:
        return "tests_passed_without_patch"
    if status == "environment_error":
        return "environment_error"
    if status == "timeout":
        return "test_timeout"
    if status == "not_executed":
        return "patch_generated_unverified" if patch_present else "codex_completed_without_patch"
    if patch_present and codex_result.get("hard_timed_out"):
        return "timeout_with_patch"
    if patch_present:
        return "tests_failed"
    if codex_result.get("hard_timed_out"):
        return "timeout_without_patch"
    return "failed_no_patch"


def _outcome_message(outcome: str) -> str:
    return {
        "repaired": "Patch generated and the configured tests passed.",
        "tests_passed_without_patch": "Configured tests passed without a source patch; no repair is claimed.",
        "patch_generated_unverified": "Patch generated; no test command was configured, so it remains unverified.",
        "environment_error": "The test environment failed before a valid repair verdict was reached.",
        "test_timeout": "The configured tests timed out.",
        "timeout_with_patch": "Codex timed out after producing a patch; inspect the actual test result.",
        "timeout_without_patch": "Codex timed out without producing a patch.",
        "tests_failed": "The generated patch did not pass the configured tests.",
        "failed_no_patch": "Codex completed without producing a source patch.",
        "codex_completed_without_patch": "Codex completed without a patch and tests were not executed.",
    }.get(outcome, outcome)


def _matching_regressions(failing: list[str], regression: list[str]) -> list[str]:
    return [item for item in failing if any(selector in item or item in selector for selector in regression)]


def _merge_packs(first: dict, second: dict) -> dict:
    prompt = first.get("prompt", "").rstrip() + "\n\n# Supplemental evidence after failure attribution\n" + second.get("prompt", "")
    files = list(dict.fromkeys((first.get("files") or []) + (second.get("files") or [])))
    functions = list(dict.fromkeys((first.get("functions") or []) + (second.get("functions") or [])))
    return {
        **first, "prompt": prompt, "files": files, "functions": functions,
        "estimated_tokens": int(len(prompt) / 3.6), "supplemental": True,
    }


class CodexNotReady(RuntimeError):
    pass


class TestEnvironmentNotReady(RuntimeError):
    pass


class TestRetryError(RuntimeError):
    def __init__(self, message: str, *, status: int = 409):
        super().__init__(message)
        self.status = status


class TaskCancelled(RuntimeError):
    pass


repair_manager = RepairManager()
