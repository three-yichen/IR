#!/usr/bin/env python3
"""Lightweight end-to-end smoke client for the running CodeIR product backend."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


def request(base: str, method: str, path: str, body: dict | None = None, *, trusted: bool = False):
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if trusted:
        headers["X-CodeIR-Workspace-Trusted"] = "true"
    req = urllib.request.Request(base.rstrip("/") + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {path}: {detail}") from None


def git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError(proc.stderr)
    return proc.stdout.strip()


def create_repo(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q")
    git(root, "config", "user.email", "codeir-smoke@example.com")
    git(root, "config", "user.name", "CodeIR Smoke")
    package = root / "sample_app"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "math_utils.py").write_text(
        "def add(left: int, right: int) -> int:\n    return left - right\n\n"
        "def divide(left: int, right: int) -> float:\n    return left / right\n",
        encoding="utf-8",
    )
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_math_utils.py").write_text(
        "from sample_app.math_utils import add, divide\n\n"
        "def test_add():\n    assert add(2, 3) == 5\n\n"
        "def test_divide():\n    assert divide(9, 3) == 3\n",
        encoding="utf-8",
    )
    git(root, "add", "-A")
    git(root, "commit", "-qm", "CodeIR smoke baseline")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--work-root", default=".scratch/codeir-smoke")
    parser.add_argument("--real-codex", action="store_true")
    parser.add_argument("--dense", action="store_true")
    args = parser.parse_args()
    health = request(args.base_url, "GET", "/api/health")
    print(json.dumps({"health": health["status"], "version": health["version"]}, indent=2))
    repo = Path(args.work_root).resolve() / uuid.uuid4().hex
    create_repo(repo)
    project = request(args.base_url, "POST", "/api/projects/register", {"path": str(repo)})
    project_id = project["project_id"]
    head = project["head"]
    print(json.dumps({"project_id": project_id, "head": head[:12], "repo": str(repo)}, indent=2))
    index = request(args.base_url, "POST", f"/api/projects/{project_id}/index", {
        "revision": "HEAD", "include_dense": args.dense, "force": False,
    })
    deadline = time.time() + 900
    while time.time() < deadline:
        index = request(args.base_url, "GET", f"/api/projects/{project_id}/index/status?revision=HEAD")
        print(f"index: {index['status']} {index.get('progress', 0)}% {index.get('stage', '')}")
        if index["status"] == "ready":
            break
        if index["status"] == "error":
            raise RuntimeError(index.get("message"))
        time.sleep(0.75)
    else:
        raise RuntimeError("index build timed out")
    search = request(args.base_url, "POST", "/api/search", {
        "project_id": project_id, "query": "`add` subtracts its arguments instead of adding them",
        "method": "C", "revision": "HEAD", "top_k": 6, "include_functions": True,
        "context_budget_tokens": 1600,
    })
    names = [item.get("qualified_name") for item in search.get("functions", [])]
    print(json.dumps({"files": len(search.get("files", [])), "functions": names[:8]}, indent=2))
    if "add" not in names:
        raise RuntimeError("function-level retrieval did not return add")
    if not args.real_codex:
        print("smoke passed without invoking Codex")
        return 0
    task = request(args.base_url, "POST", f"/api/projects/{project_id}/repair", {
        "issue": "add(2, 3) returns -1. The add function subtracts instead of adding its two arguments.",
        "method": "D", "revision": "HEAD", "test_command": f"{sys.executable} -m pytest -q",
        "target_tests": ["tests/test_math_utils.py::test_add"],
        "regression_tests": ["tests/test_math_utils.py::test_divide"],
        "max_attempts": 2, "codex_timeout_seconds": 600, "test_timeout_seconds": 300,
        "context_budget_tokens": 2400,
    }, trusted=True)
    task_id = task["task_id"]
    print(json.dumps({"task_id": task_id, "status": task["status"]}, indent=2))
    deadline = time.time() + 1500
    last = None
    while time.time() < deadline:
        task = request(args.base_url, "GET", f"/api/tasks/{task_id}")
        marker = (task["status"], task.get("phase"), task.get("progress"), task.get("message"))
        if marker != last:
            print("task:", *marker)
            last = marker
        if task["status"] in {"completed", "failed", "cancelled", "rejected"}:
            break
        time.sleep(1)
    patch = request(args.base_url, "GET", f"/api/tasks/{task_id}/patch")
    print(json.dumps({
        "status": task["status"], "outcome": task.get("outcome"),
        "attempts": len(task.get("attempts") or []), "patch": patch.get("present"),
        "files": patch.get("files"), "timing": task.get("timing"),
    }, indent=2))
    if task["status"] != "completed" or task.get("outcome") != "repaired" or not patch.get("present"):
        raise RuntimeError("real Codex smoke did not reach repaired with a patch")
    print("real Codex smoke passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
