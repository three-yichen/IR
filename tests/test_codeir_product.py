from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from codeir.events import EventBus
from codeir.gitrepo import GitRepository
from codeir.indexing import IndexManager
from codeir.patches import PatchError, PatchService
from codeir.projects import ProjectRegistry
from codeir.repair import RepairManager
from codeir.search import evidence_pack, merge_evidence_packs, search
from scripts.s23.token_usage import api_equivalent_cost
from codeir.tasks import SearchHistoryStore, TaskStore
from codeir.server import create_app
from codeir.workspace import capture_patch, prepare_workspace


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


@pytest.fixture()
def project(tmp_path: Path) -> dict:
    root = tmp_path / "sample-project"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test User")
    (root / "sample").mkdir()
    (root / "sample" / "__init__.py").write_text("", encoding="utf-8")
    (root / "sample" / "calculator.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef divide(a, b):\n    return a / b\n", encoding="utf-8"
    )
    (root / "tests").mkdir()
    (root / "tests" / "test_calculator.py").write_text(
        "from sample.calculator import add, divide\n\ndef test_divide():\n    assert divide(6, 2) == 3\n\ndef test_add():\n    assert add(2, 3) == 5\n", encoding="utf-8"
    )
    git(root, "add", "-A")
    git(root, "commit", "-qm", "working calculator")
    correct_commit = git(root, "rev-parse", "HEAD")
    (root / "sample" / "calculator.py").write_text(
        "def add(a, b):\n    return a - b\n\ndef divide(a, b):\n    return a / b\n", encoding="utf-8"
    )
    git(root, "add", "-A")
    git(root, "commit", "-qm", "introduce add bug")
    head_commit = git(root, "rev-parse", "HEAD")
    return {"root": root, "correct": correct_commit, "head": head_commit}


def test_version_keyed_index_and_search(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    assert record["project_id"]
    manager = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    first = manager.start(record["project_id"], project["correct"], include_dense=False)
    assert first["status"] in {"indexing", "ready"}
    _wait(manager, record["project_id"], project["correct"])
    current = manager.start(record["project_id"], project["head"], include_dense=False)
    _wait(manager, record["project_id"], project["head"])

    old_index = manager.ensure(record["project_id"], project["correct"])
    new_index = manager.ensure(record["project_id"], project["head"])
    old = search(old_index, "addition returns wrong result in add", "C", top_k=5)
    new = search(new_index, "addition returns wrong result in add", "C", top_k=5)
    assert old["scope"]["commit"] == project["correct"]
    assert new["scope"]["commit"] == project["head"]
    old_text = old_index.manifest["coverage"]
    assert old["files"] and new["files"]
    old_func = next(item for item in old["functions"] if item.get("qualified_name") == "add")
    new_func = next(item for item in new["functions"] if item.get("qualified_name") == "add")
    assert "a + b" in old_func["snippet"]
    assert "a - b" in new_func["snippet"]
    assert old_text["python_files"] >= 2
    pack = evidence_pack(new, token_budget=1200)
    assert "a - b" in pack["prompt"]
    assert pack["files"]


def test_d_plus_is_default_and_deduplicates_file_blocks(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    manager = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    manager.start(record["project_id"], project["head"], include_dense=False)
    _wait(manager, record["project_id"], project["head"])
    index = manager.ensure(record["project_id"], project["head"])
    result = search(index, "addition returns wrong result in add", "D+", top_k=5)
    assert result["method_label"].startswith("D+")
    pack = evidence_pack(result, token_budget=1600)
    assert pack["files"]
    assert all(not path.startswith("## ") for path in pack["files"])
    merged = merge_evidence_packs(pack, pack)
    assert merged["prompt"] == pack["prompt"]


def test_api_equivalent_cost_uses_non_cached_input_and_preserves_missing():
    usage = {"token_value_kind": "exact", "input_tokens": 1_000_000,
             "cached_input_tokens": 800_000, "output_tokens": 10_000}
    cost = api_equivalent_cost(usage)
    assert cost["noncached_input_tokens"] == 200_000
    assert cost["usd"] == 0.85
    missing = api_equivalent_cost({"token_value_kind": "missing", "input_tokens": None,
                                   "cached_input_tokens": None, "output_tokens": None})
    assert missing["usd"] is None


def test_worktree_is_explicit_and_stale(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    manager = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    path = project["root"] / "sample" / "calculator.py"
    path.write_text(path.read_text() + "\n# local uncommitted edit\n", encoding="utf-8")
    manager.start(record["project_id"], "WORKTREE", include_dense=False)
    _wait(manager, record["project_id"], "WORKTREE")
    index = manager.ensure(record["project_id"], "WORKTREE")
    result = search(index, "local uncommitted edit calculator", "B", top_k=5)
    assert result["scope"]["source_kind"] == "worktree"
    assert result["scope"]["worktree_dirty"] is True
    path.write_text(path.read_text() + "# second edit\n", encoding="utf-8")
    status = manager.status(record["project_id"], "WORKTREE")
    assert status["status"] == "stale"
    manager.start(record["project_id"], "WORKTREE", include_dense=False)
    _wait(manager, record["project_id"], "WORKTREE")
    rebuilt = manager.ensure(record["project_id"], "WORKTREE")
    assert rebuilt.manifest["incremental"]["changed_files"] == ["sample/calculator.py"]
    assert rebuilt.manifest["incremental"]["reused_files"] >= 2


def test_missing_worktree_status_skips_content_hashing(project: dict, tmp_path: Path, monkeypatch):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    manager = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    original_status = GitRepository.status

    def status_without_hash(self, *args, **kwargs):
        assert not kwargs.get("include_hashes"), "missing indexes do not need a worktree content scan"
        return original_status(self, *args, **kwargs)

    monkeypatch.setattr(GitRepository, "status", status_without_hash)
    status = manager.status(record["project_id"], "WORKTREE")
    assert status["status"] == "missing"


def test_patch_apply_and_rollback_block_dirty(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    tasks = TaskStore(tmp_path / "tasks")
    service = PatchService(tasks=tasks, projects=projects)
    project_repo = projects.project(record["project_id"])
    revision = project_repo["repository"].resolve("HEAD")
    task = tasks.create(record["project_id"], {"issue": "fix add"}, revision)
    workspace = tasks.task_dir(task["task_id"]) / "workspace"
    prepare_workspace(project["root"], revision, workspace)
    file = workspace / "sample" / "calculator.py"
    file.write_text(file.read_text().replace("return a - b", "return a + b"), encoding="utf-8")
    diff = subprocess.run(["git", "-C", str(workspace), "diff", "--binary"], capture_output=True, text=True).stdout
    (tasks.task_dir(task["task_id"]) / "patch.diff").write_text(diff, encoding="utf-8")
    tasks.update(task["task_id"], status="completed", outcome="repaired",
                 final_patch={"files": ["sample/calculator.py"]})
    target = project["root"] / "sample" / "calculator.py"
    target.write_text(target.read_text() + "\n# user work\n", encoding="utf-8")
    with pytest.raises(PatchError, match="uncommitted"):
        service.apply(task["task_id"])
    applied = service.apply(task["task_id"], allow_same_files_dirty=True, expected_head=project["head"])
    assert applied["status"] == "applied"
    assert "return a + b" in target.read_text()
    rolled = service.rollback(task["task_id"], expected_head=project["head"])
    assert rolled["status"] == "rolled_back"
    assert "return a - b" in target.read_text()
    assert "# user work" in target.read_text()


def test_search_history_persists(tmp_path: Path):
    store = SearchHistoryStore(tmp_path / "searches")
    store.add("project", {
        "query": "bug", "method": "D", "scope": {"revision": "HEAD", "commit": "abc", "source_kind": "commit"},
        "files": [{"path": "a.py"}], "functions": [], "timing": {"total_ms": 1},
    })
    rows = store.list("project")
    assert rows[0]["query"] == "bug"
    assert rows[0]["file_count"] == 1


def test_adaptive_repair_loop_uses_real_failure_feedback(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    bus = EventBus(tmp_path / "events")
    manager = IndexManager(projects=projects, data_dir=tmp_path / "indexes", event_sink=lambda p, k, v: bus.emit(f"project:{p}", k, v))
    manager.start(record["project_id"], project["head"], include_dense=False)
    _wait(manager, record["project_id"], project["head"])
    tasks = TaskStore(tmp_path / "tasks")
    codex = RetryCodex()
    repairs = RepairManager(projects=projects, indexes=manager, tasks=tasks, bus=bus, codex=codex)
    request = {
        "issue": "The add function subtracts numbers instead of adding them.",
        "method": "D", "revision": project["head"], "top_k": 6,
        "test_command": f"{shlex.quote(sys.executable)} -m pytest -q",
        "target_tests": ["tests/test_calculator.py::test_add"],
        "regression_tests": ["tests/test_calculator.py::test_divide"],
        "max_attempts": 2, "codex_timeout_seconds": 120, "test_timeout_seconds": 120,
        "context_budget_tokens": 1600,
    }
    task = repairs.create(record["project_id"], request)
    final = _wait_task(tasks, task["task_id"])
    assert final["status"] == "completed", final
    assert final["outcome"] == "repaired", json.dumps(final, indent=2)
    assert codex.calls == 2
    assert codex.feedback_seen
    assert final["attempts"][0]["decision"]["should_retrieve"] is True
    assert final["attempts"][1]["test_status"] == "passed"
    assert final["attempts"][1]["strict_subset_verified"] is True
    assert final["final_patch"]["present"] is True
    events = bus.read(f"task:{task['task_id']}")
    assert any(event["type"] == "repair.retrieval.supplemental" for event in events)


def test_fastapi_product_endpoints(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    indexes = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    tasks = TaskStore(tmp_path / "tasks")
    searches = SearchHistoryStore(tmp_path / "searches")
    bus = EventBus(tmp_path / "events")
    patches = PatchService(tasks=tasks, projects=projects)
    repairs = RepairManager(projects=projects, indexes=indexes, tasks=tasks, bus=bus, codex=RetryCodex())
    app = create_app(projects=projects, indexes=indexes, tasks=tasks, searches=searches,
                     bus=bus, repairs=repairs, patches=patches)
    client = TestClient(app)
    registered = client.post("/api/projects/register", json={"path": str(project["root"])})
    assert registered.status_code == 200, registered.text
    project_id = registered.json()["project_id"]
    started = client.post(f"/api/projects/{project_id}/index", json={
        "revision": project["head"], "include_dense": False, "force": False,
    })
    assert started.status_code == 200, started.text
    _wait(indexes, project_id, project["head"])
    searched = client.post("/api/search", json={
        "project_id": project_id, "query": "add returns wrong result",
        "method": "C", "revision": project["head"], "top_k": 5,
        "include_functions": True, "context_budget_tokens": 1500,
    })
    assert searched.status_code == 200, searched.text
    assert searched.json()["functions"]
    historical = client.get(f"/api/projects/{project_id}/file", params={
        "revision": project["correct"], "path": "sample/calculator.py",
    })
    assert "return a + b" in historical.json()["content"]
    history = client.get("/api/history", params={"project_id": project_id})
    assert history.status_code == 200 and history.json()[0]["type"] == "search"
    denied = client.post(f"/api/projects/{project_id}/repair", json={
        "issue": "fix addition", "method": "D", "revision": project["head"],
        "test_command": "python -m pytest -q", "target_tests": [], "regression_tests": [],
    })
    assert denied.status_code == 403


def test_repair_cancellation(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    bus = EventBus(tmp_path / "events")
    indexes = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    indexes.start(record["project_id"], project["head"], include_dense=False)
    _wait(indexes, record["project_id"], project["head"])
    tasks = TaskStore(tmp_path / "tasks")
    repairs = RepairManager(projects=projects, indexes=indexes, tasks=tasks, bus=bus, codex=SlowCodex())
    task = repairs.create(record["project_id"], {
        "issue": "Fix the addition behavior.", "method": "C", "revision": project["head"],
        "max_attempts": 1, "test_command": None, "codex_timeout_seconds": 120,
    })
    deadline = time.time() + 10
    while time.time() < deadline and tasks.get(task["task_id"]).get("phase") != "codex":
        time.sleep(0.05)
    repairs.cancel(task["task_id"])
    final = _wait_task(tasks, task["task_id"])
    assert final["status"] == "cancelled"
    assert final["outcome"] == "cancelled"


class RetryCodex:
    def __init__(self) -> None:
        self.calls = 0
        self.feedback_seen = False

    def preflight(self):
        return {"available": True, "version": "fake-codex-for-test"}

    def run(self, **kwargs):
        self.calls += 1
        self.feedback_seen = self.feedback_seen or bool(kwargs.get("feedback"))
        workspace = kwargs["workspace"]
        output_dir = kwargs["output_dir"]
        output_dir.mkdir(parents=True, exist_ok=True)
        if kwargs["attempt"] == 2:
            path = workspace / "sample" / "calculator.py"
            path.write_text(path.read_text().replace("return a - b", "return a + b"), encoding="utf-8")
        capture = capture_patch(workspace)
        (output_dir / "patch.diff").write_text(capture["patch"], encoding="utf-8")
        (output_dir / "prompt.md").write_text("test prompt", encoding="utf-8")
        return {
            "attempt": kwargs["attempt"], "status": "completed", "exit_code": 0,
            "seconds": 0.01, "patch": capture["patch"], "patch_path": str(output_dir / "patch.diff"),
            "patch_files": capture["changed_files"], "patch_bytes": capture["patch_bytes"],
            "patch_lines": capture["patch_lines"], "hard_timed_out": False, "soft_timed_out": False,
            "usage": {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 10,
                      "reasoning_output_tokens": 3, "total_tokens": 110, "token_value_kind": "exact"},
            "git_status": capture["git_status"],
        }


class SlowCodex:
    def preflight(self):
        return {"available": True, "version": "slow-fake"}

    def run(self, **kwargs):
        while not kwargs.get("cancel_check")():
            time.sleep(0.05)
        return {
            "attempt": kwargs["attempt"], "status": "cancelled", "exit_code": None,
            "seconds": 0.1, "patch": "", "patch_path": None, "patch_files": [],
            "patch_bytes": 0, "patch_lines": 0, "cancelled": True,
            "hard_timed_out": False, "soft_timed_out": False,
            "usage": {"token_value_kind": "missing"},
        }


def _wait_task(tasks: TaskStore, task_id: str, timeout: float = 30) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        task = tasks.get(task_id)
        if task.get("status") in {"completed", "failed", "cancelled", "rejected"}:
            return task
        time.sleep(0.05)
    raise AssertionError("repair task timed out")


def _wait(manager: IndexManager, project_id: str, revision: str, timeout: float = 30) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = manager.status(project_id, revision)
        if status["status"] in {"ready", "stale"}:
            return
        if status["status"] == "error":
            raise AssertionError(status)
        time.sleep(0.05)
    raise AssertionError("index timed out")


def test_codex_executable_path_translation(monkeypatch):
    from types import SimpleNamespace

    from codeir.codex import backend_path_for_executable, is_windows_executable

    assert is_windows_executable('/usr/local/bin/codex') is False
    assert is_windows_executable('/mnt/f/Tools/codex-bin/codex.exe') is True
    assert is_windows_executable(r'C:\Tools\codex.exe') is True
    assert backend_path_for_executable('/home/u/ws', '/usr/local/bin/codex') == '/home/u/ws'
    assert backend_path_for_executable('/mnt/d/work/ws', '/mnt/f/Tools/codex-bin/codex.exe') == r'D:\work\ws'
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0, stdout=r'\\wsl.localhost\Ubuntu\home\u\ws' + '\n')

    monkeypatch.setattr('codeir.codex.subprocess.run', fake_run)
    translated = backend_path_for_executable('/home/u/ws', '/mnt/f/Tools/codex-bin/codex.exe')
    assert translated == r'\\wsl.localhost\Ubuntu\home\u\ws'
    assert calls and calls[0][:2] == ['wslpath', '-w']


def test_windows_codex_relocates_repair_workspace(project: dict, tmp_path: Path, monkeypatch):
    from types import SimpleNamespace

    from codeir.workspace import WorkspaceError

    projects = ProjectRegistry(tmp_path / 'registry')
    tasks = TaskStore(tmp_path / 'tasks')
    window_root = tmp_path / 'winjobs'
    monkeypatch.setattr(
        'codeir.repair.settings',
        SimpleNamespace(resolved_windows_work_root=lambda: window_root),
    )
    windows_manager = RepairManager(
        projects=projects, tasks=tasks,
        codex=SimpleNamespace(uses_windows_path_mode=lambda: True),
    )
    task_id = 'a' * 32
    task_dir = tasks.root / task_id
    assert windows_manager._workspace_path(task_id, task_dir) == window_root / task_id / 'workspace'
    linux_manager = RepairManager(
        projects=projects, tasks=tasks,
        codex=SimpleNamespace(uses_windows_path_mode=lambda: False),
    )
    assert linux_manager._workspace_path(task_id, task_dir) == task_dir / 'workspace'
    monkeypatch.setattr(
        'codeir.repair.settings',
        SimpleNamespace(resolved_windows_work_root=lambda: None),
    )
    with pytest.raises(WorkspaceError):
        windows_manager._workspace_path(task_id, task_dir)


def test_patch_file_content_reads_recorded_workspace(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / 'registry')
    record = projects.register(str(project['root']))
    repository = projects.project(record['project_id'])['repository']
    revision = repository.resolve(project['head'])
    workspace = tmp_path / 'elsewhere' / 'workspace'
    prepare_workspace(project['root'], revision, workspace)
    tasks = TaskStore(tmp_path / 'tasks')
    task = tasks.create(record['project_id'], {'issue': 'add returns wrong value'}, revision)
    tasks.update(task['task_id'], workspace={'workspace': str(workspace), 'isolated': True})
    (workspace / 'sample' / 'calculator.py').write_text(
        'def add(a, b):\n    return a + b\n\ndef divide(a, b):\n    return a / b\n',
        encoding='utf-8',
    )
    service = PatchService(tasks=tasks, projects=projects)
    patched = service.file_content(task['task_id'], 'sample/calculator.py', 'patched')
    base = service.file_content(task['task_id'], 'sample/calculator.py', 'base')
    assert patched['exists'] and 'a + b' in patched['content']
    assert base['exists'] and 'a - b' in base['content']


def test_history_rows_expose_repair_stats(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / 'registry')
    record = projects.register(str(project['root']))
    repository = projects.project(record['project_id'])['repository']
    revision = repository.resolve(project['head'])
    tasks = TaskStore(tmp_path / 'tasks')
    task = tasks.create(
        record['project_id'],
        {'issue': 'cancellation restores too much stock', 'method': 'D', 'revision': project['head']},
        revision,
    )
    tasks.update(
        task['task_id'], outcome='repaired', status='completed',
        attempts=[{'attempt': 1, 'usage': {'token_value_kind': 'exact', 'total_tokens': 120}}],
        timing={'total_seconds': 12.5, 'retrieval_count': 2},
    )
    app = create_app(
        projects=projects,
        indexes=IndexManager(projects=projects, data_dir=tmp_path / 'indexes'),
        tasks=tasks,
        searches=SearchHistoryStore(tmp_path / 'searches'),
    )
    client = TestClient(app)
    rows = client.get(f"/api/history?project_id={record['project_id']}").json()
    row = next(item for item in rows if item.get('task_id') == task['task_id'])
    assert row['type'] == 'repair'
    assert row['method'] == 'D'
    assert row['revision'] == project['head']
    assert row['commit'] == project['head']
    assert row['retrieval_count'] == 2
    assert row['attempt_count'] == 1
    assert row['timing']['total_seconds'] == 12.5


def test_manual_test_endpoint_runs_worktree_and_commit(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / 'registry')
    record = projects.register(str(project['root']))
    app = create_app(
        projects=projects,
        indexes=IndexManager(projects=projects, data_dir=tmp_path / 'indexes'),
        tasks=TaskStore(tmp_path / 'tasks'),
        searches=SearchHistoryStore(tmp_path / 'searches'),
    )
    client = TestClient(app)
    command = f"{shlex.quote(sys.executable)} -m pytest -q"
    for revision in ('WORKTREE', 'HEAD'):
        response = client.post(
            "/api/test/run",
            params={'project_id': record['project_id'], 'revision': revision, 'command': command},
            headers={'X-CodeIR-Workspace-Trusted': 'true'},
        )
        assert response.status_code == 200, response.text
        result = response.json()
        assert result['executed'] is True
        assert result['tests_total'] >= 2
        assert result['status'] == 'failed'
        assert result['tests_failed'] >= 1


def test_python_path_translation_windows_wsl(monkeypatch):
    from types import SimpleNamespace

    from codeir import testing as testing_module

    posix_host = SimpleNamespace(name="posix", sep="/", altsep=None, path=os.path, environ=os.environ)
    monkeypatch.setattr(testing_module, "os", posix_host)
    workspace = Path("/tmp/codeir-ws")
    assert testing_module.backend_python_path(r"C:\Python\python.exe", workspace) == "/mnt/c/Python/python.exe"
    assert testing_module.backend_python_path("/mnt/d/venvs/ir/bin/python", workspace) == "/mnt/d/venvs/ir/bin/python"
    assert testing_module.backend_python_path(".venv/bin/python", workspace) == "/tmp/codeir-ws/.venv/bin/python"

    windows_host = SimpleNamespace(name="nt", sep="\\", altsep="/", path=os.path, environ=os.environ)
    monkeypatch.setattr(testing_module, "os", windows_host)
    assert testing_module.backend_python_path("/mnt/d/venvs/ir/bin/python", Path(r"C:\ws")) == r"D:\venvs\ir\bin\python"
    assert testing_module.backend_python_path(r"C:\Python\python.exe", Path(r"C:\ws")) == r"C:\Python\python.exe"


def test_python_selection_prefers_project_and_backend_config(project: dict, tmp_path: Path, monkeypatch):
    from types import SimpleNamespace

    from codeir import testing as testing_module

    workspace = tmp_path / "ws"
    workspace.mkdir()
    config = workspace / ".codeir.json"
    config.write_text(json.dumps({"test_python_path": sys.executable}), encoding="utf-8")
    selected = testing_module.resolve_test_python(workspace)
    assert selected["available"] is True
    assert selected["path"] == sys.executable
    assert selected["source"] == "project configuration"
    config.unlink()

    (workspace / "pyproject.toml").write_text(
        f"[tool.codeir]\npython_path = {json.dumps(sys.executable)}\n", encoding="utf-8",
    )
    selected = testing_module.resolve_test_python(workspace)
    assert selected["available"] is True
    assert selected["path"] == sys.executable
    assert selected["source"] == "project configuration"
    (workspace / "pyproject.toml").unlink()

    venv_python = workspace / (".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python")
    venv_python.parent.mkdir(parents=True)
    venv_python.write_text("placeholder", encoding="utf-8")
    backend_python = str(tmp_path / "backend-venv" / "python")
    calls = []

    def fake_validate(path, *, require_pytest):
        calls.append((path, require_pytest))
        if Path(path) == venv_python:
            return {
                "available": False, "path": path,
                "error": "pytest is not installed in this Python environment",
            }
        return {
            "available": True, "path": path, "error": None,
            "python_version": "3.12.0", "pytest_version": "9.2.0",
        }

    monkeypatch.setattr(testing_module, "_validate_python", fake_validate)
    monkeypatch.setattr(testing_module, "settings", SimpleNamespace(test_python_path=backend_python))
    selected = testing_module.resolve_test_python(workspace)
    assert selected["available"] is True
    assert selected["path"] == backend_python
    assert selected["source"] == "backend configuration"
    assert calls[0] == (str(venv_python), True)


def test_preflight_validates_python_and_collects_tests(project: dict, tmp_path: Path):
    from codeir.testing import preflight_test_environment

    ready = preflight_test_environment(
        project["root"], "{python} -m pytest -q",
        target_tests=["tests/test_calculator.py::test_add"],
        regression_tests=["tests/test_calculator.py::test_divide"],
    )
    assert ready["available"] is True
    assert ready["status"] == "ready"
    assert ready["path"] == sys.executable
    assert ready["collect_exit_code"] == 0
    assert "2 tests collected" in str(ready.get("collect_output") or "")

    missing = preflight_test_environment(
        project["root"], "{python} -m pytest -q",
        python_path=str(tmp_path / "no-such-python"),
    )
    assert missing["available"] is False
    assert missing["status"] == "environment_error"
    assert "no-such-python" in str(missing.get("error") or "")


def test_preflight_blocks_codex_before_patch_generation(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    bus = EventBus(tmp_path / "events")
    indexes = IndexManager(projects=projects, data_dir=tmp_path / "indexes")
    indexes.start(record["project_id"], project["head"], include_dense=False)
    _wait(indexes, record["project_id"], project["head"])
    tasks = TaskStore(tmp_path / "tasks")
    codex = RetryCodex()
    repairs = RepairManager(projects=projects, indexes=indexes, tasks=tasks, bus=bus, codex=codex)
    task = repairs.create(record["project_id"], {
        "issue": "The add function subtracts numbers instead of adding them.",
        "method": "C", "revision": project["head"], "top_k": 6,
        "test_command": "{python} -m pytest -q {targets} {regression}",
        "test_python_path": str(tmp_path / "missing-python"),
        "target_tests": ["tests/test_calculator.py::test_add"],
        "regression_tests": ["tests/test_calculator.py::test_divide"],
        "max_attempts": 1, "codex_timeout_seconds": 120, "test_timeout_seconds": 120,
        "context_budget_tokens": 1600,
    })
    final = _wait_task(tasks, task["task_id"])
    assert codex.calls == 0
    assert final["status"] == "failed"
    assert final["outcome"] == "environment_error"
    assert final["test_preflight"]["status"] == "environment_error"
    assert (tasks.task_dir(task["task_id"]) / "test_preflight.json").exists()
    events = bus.read(f"task:{task['task_id']}")
    assert any(event["type"] == "repair.test_preflight" for event in events)


def test_retry_tests_reuses_patch_without_codex(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    repository = projects.project(record["project_id"])["repository"]
    revision = repository.resolve(project["head"])
    tasks = TaskStore(tmp_path / "tasks")
    bus = EventBus(tmp_path / "events")
    codex = RetryCodex()
    repairs = RepairManager(projects=projects, tasks=tasks, bus=bus, codex=codex)
    task = tasks.create(record["project_id"], {
        "issue": "The add function subtracts numbers instead of adding them.",
        "method": "C", "revision": project["head"], "top_k": 6,
        "test_command": "{python} -m pytest -q {targets} {regression}",
        "target_tests": ["tests/test_calculator.py::test_add"],
        "regression_tests": ["tests/test_calculator.py::test_divide"],
        "test_timeout_seconds": 120,
    }, revision)
    task_dir = tasks.task_dir(task["task_id"])
    scratch = tmp_path / "scratch"
    prepare_workspace(project["root"], revision, scratch)
    file = scratch / "sample" / "calculator.py"
    file.write_text(file.read_text().replace("return a - b", "return a + b"), encoding="utf-8")
    patch = capture_patch(scratch)
    patch_path = task_dir / "patch.diff"
    patch_path.write_text(patch["patch"], encoding="utf-8")
    tasks.update(
        task["task_id"], status="completed", outcome="environment_error", phase="completed",
        final_patch={"path": str(patch_path), "present": True, "lines": patch["patch_lines"],
                     "bytes": patch["patch_bytes"], "files": patch["changed_files"]},
    )

    app = create_app(projects=projects, tasks=tasks, repairs=repairs, bus=bus)
    client = TestClient(app)
    denied = client.post(f"/api/tasks/{task['task_id']}/tests/retry", json={})
    assert denied.status_code == 403
    response = client.post(
        f"/api/tasks/{task['task_id']}/tests/retry",
        headers={"X-CodeIR-Workspace-Trusted": "true"},
        json={"test_python_path": sys.executable},
    )
    assert response.status_code == 200, response.text
    final = _wait_task(tasks, task["task_id"])
    assert codex.calls == 0
    assert final["status"] == "completed", json.dumps(final, indent=2)
    assert final["outcome"] == "repaired"
    assert final["latest_test"]["status"] == "passed"
    assert final["latest_test"]["tests_total"] >= 2
    assert final["latest_test"]["python_path"] == sys.executable
    assert len(final["test_retries"]) == 1 and final["test_retries"][0]["status"] == "passed"
    assert patch_path.read_text(encoding="utf-8") == patch["patch"]
    listed = client.get(f"/api/tasks/{task['task_id']}/test-retries").json()
    assert len(listed) == 1 and listed[0]["status"] == "passed"


def test_capture_patch_normalizes_crlf_to_baseline_lf(project: dict, tmp_path: Path):
    projects = ProjectRegistry(tmp_path / "registry")
    record = projects.register(str(project["root"]))
    revision = projects.project(record["project_id"])["repository"].resolve(project["head"])
    workspace = tmp_path / "crlf-workspace"
    prepare_workspace(project["root"], revision, workspace)
    path = workspace / "sample" / "calculator.py"
    content = path.read_text(encoding="utf-8").replace("return a - b", "return a + b")
    path.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))
    assert b"\r\n" in path.read_bytes()

    capture = capture_patch(workspace)
    assert "\r" not in capture["patch"]
    assert capture["patch_lines"] < 14
    assert "-    return a - b" in capture["patch"]
    assert "+    return a + b" in capture["patch"]
    assert "-def add(a, b):" not in capture["patch"]
    assert b"\r\n" not in path.read_bytes()
    assert capture["changed_files"] == ["sample/calculator.py"]
