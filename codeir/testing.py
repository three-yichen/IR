"""User-configured test execution and observable result classification."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path, PureWindowsPath
from typing import Callable

from codeir.config import settings
from codeir.util import redact, tail, utc_stamp

SUMMARY_RE = re.compile(r"(?P<count>\d+)\s+(?P<kind>passed|failed|errors?|skipped|xfailed|xpassed|warnings?)\b", re.I)
FAIL_LINE = re.compile(r"^(?:FAILED|ERROR)\s+([^\s]+)(?:\s+-\s+(.*))?$", re.M)
TRACE_FILE = re.compile(r'File "([^"]+)", line \d+')
TRACE_FRAME = re.compile(r'^\s*File "([^"]+)", line (\d+), in (\S+)')
EXCEPTION = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning))\b")
WINDOWS_DRIVE = re.compile(r"^([A-Za-z]):[\\/](.*)$")
MOUNTED_DRIVE = re.compile(r"^/mnt/([A-Za-z])/(.*)$")


def run_tests(
    workspace: Path,
    command: str | None,
    *,
    target_tests: list[str] | None = None,
    regression_tests: list[str] | None = None,
    timeout: int = 1200,
    output_path: Path,
    python_path: str | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> dict:
    if not command or not command.strip():
        result = {
            "status": "not_executed", "executed": False, "command": None,
            "reason": "No test command was configured.", "started_at": utc_stamp(),
            "strict_swebench_success": False, "strict_subset_verified": False,
        }
        output_path.write_text("", encoding="utf-8")
        return result
    target_tests = target_tests or []
    regression_tests = regression_tests or []
    shell = os.environ.get("CODEIR_TEST_SHELL", "powershell" if os.name == "nt" else "/bin/bash")
    selection = resolve_test_python(
        workspace, explicit=python_path,
        require_pytest=bool(re.search(r"\bpytest\b", command, re.I)),
    )
    if not selection["available"]:
        message = selection["error"]
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(message + "\n", encoding="utf-8")
        return {
            "status": "environment_error", "executed": False, "command": command,
            "exit_code": None, "seconds": 0, "output": message, "error": message,
            "python_path": selection.get("path"), "python_source": selection.get("source"),
            "strict_swebench_success": False, "strict_subset_verified": False,
        }
    rendered = command.replace("{python}", _shell_quote(selection["path"], shell))
    rendered = rendered.replace("{targets}", _shell_join(target_tests, shell))
    rendered = rendered.replace("{regression}", _shell_join(regression_tests, shell))
    rendered = rendered.replace("{workspace}", _shell_quote(str(workspace), shell))
    rendered = _replace_python_command(rendered, selection["path"], shell)
    _clear_bytecode_cache(workspace)
    args = [shell, "-NoProfile", "-Command", rendered] if os.name == "nt" or shell.lower().endswith("powershell") else [shell, "-lc", rendered]
    env = dict(os.environ)
    executable_dir = str(Path(selection["path"]).parent)
    env["PATH"] = executable_dir + os.pathsep + env.get("PATH", "")
    started = time.time()
    timed_out = False
    cancelled = False
    with output_path.open("w", encoding="utf-8") as log:
        try:
            proc = subprocess.Popen(
                args, cwd=workspace, stdout=log, stderr=subprocess.STDOUT, text=True,
                start_new_session=True, env=env,
            )
        except OSError as exc:
            return {
                "status": "environment_error", "executed": False, "command": rendered,
                "exit_code": None, "seconds": 0, "output": "", "error": f"{type(exc).__name__}: {exc}",
                "strict_swebench_success": False, "strict_subset_verified": False,
            }
        while proc.poll() is None:
            if cancel_check and cancel_check():
                cancelled = True
                _terminate(proc)
                break
            if time.time() - started >= timeout:
                timed_out = True
                _terminate(proc)
                break
            time.sleep(0.25)
        proc.wait()
    elapsed = round(time.time() - started, 2)
    output = redact(output_path.read_text(encoding="utf-8", errors="replace"))
    parsed = parse_test_output(output, proc.returncode, timed_out, cancelled)
    environment_error = _looks_like_environment_error(output)
    status = (
        "cancelled" if cancelled else "timeout" if timed_out else
        "environment_error" if environment_error and proc.returncode != 0 else
        "passed" if proc.returncode == 0 else "failed"
    )
    selector_count = len(set(target_tests + regression_tests))
    test_runner_detected = bool(re.search(r"\b(pytest|unittest|nose|tox)\b", rendered, re.I))
    observed_tests = int(parsed.get("tests_total") or 0)
    strict_subset = bool(
        status == "passed" and target_tests and regression_tests and test_runner_detected
        and observed_tests >= selector_count
    )
    return {
        "status": status, "executed": True, "command": rendered,
        "target_tests": target_tests, "regression_tests": regression_tests,
        "exit_code": proc.returncode, "seconds": elapsed,
        "timed_out": timed_out, "cancelled": cancelled,
        "output": tail(output, 60000), "log_path": str(output_path),
        "python_path": selection["path"], "python_source": selection["source"],
        "python_version": selection.get("python_version"),
        "pytest_version": selection.get("pytest_version"),
        **parsed,
        "strict_swebench_success": False,
        "strict_subset_verified": strict_subset,
        "success_definition": (
            "Configured target and regression selectors completed successfully; "
            "this is not SWE-bench F2P/P2P grading unless supplied by the user."
        ),
    }


def parse_test_output(output: str, exit_code: int, timed_out: bool, cancelled: bool) -> dict:
    counts = {"passed": 0, "failed": 0, "errors": 0, "skipped": 0, "xfailed": 0, "xpassed": 0, "warnings": 0}
    for match in SUMMARY_RE.finditer(output):
        kind = match.group("kind").lower()
        kind = "errors" if kind.startswith("error") else "warnings" if kind.startswith("warning") else kind
        counts[kind] = max(counts.get(kind, 0), int(match.group("count")))
    failing = []
    for match in FAIL_LINE.finditer(output):
        label = match.group(1)
        if label not in failing:
            failing.append(label)
    trace = []
    for path in TRACE_FILE.findall(output):
        if path not in trace:
            trace.append(path)
    frames = []
    for raw in output.splitlines():
        match = TRACE_FRAME.match(raw)
        if match:
            frames.append({"file": match.group(1), "line": int(match.group(2)), "function": match.group(3)})
    exceptions = []
    for name in EXCEPTION.findall(output):
        if name not in exceptions:
            exceptions.append(name)
    total = counts["passed"] + counts["failed"] + counts["errors"] + counts["skipped"]
    return {
        "tests_total": total if total else None,
        "tests_passed": counts["passed"], "tests_failed": counts["failed"] + counts["errors"],
        "tests_skipped": counts["skipped"], "warnings": counts["warnings"],
        "failing_tests": failing[:80], "traceback_files": trace[:80],
        "exception_types": exceptions[:30],
        "failure_signals": {
            "failing_tests": failing[:80], "traceback_files": trace[:80],
            "traceback_frames": frames[-25:], "exception_types": exceptions[:30],
            "messages": [tail(output, 5000)],
        },
    }


def _shell_join(values: list[str], shell: str) -> str:
    return " ".join(_shell_quote(value, shell) for value in values)


def _shell_quote(value: str, shell: str) -> str:
    if shell.lower().endswith(("powershell", "pwsh")):
        return "'" + value.replace("'", "''") + "'"
    return shlex.quote(value)


def _replace_python_command(command: str, executable: str, shell: str) -> str:
    """Resolve a bare Python command to the validated interpreter."""
    quoted = _shell_quote(executable, shell)
    command_prefix = re.compile(r"(^|[;&|(\n]\s*)(?:python(?:3(?:\.\d+)?)?|py)(?=\s|$)", re.M)
    return command_prefix.sub(
        lambda match: match.group(1) + quoted,
        command,
    )


def resolve_test_python(
    workspace: Path,
    *,
    explicit: str | None = None,
    require_pytest: bool = True,
) -> dict:
    """Select and validate a project or backend Python environment."""
    candidates: list[tuple[str, str, bool]] = []
    if explicit:
        candidates.append((explicit, "request", True))
    project = _project_python(workspace)
    if project:
        candidates.append((project, "project configuration", True))
    for relative in (
        ".venv/bin/python", ".venv/Scripts/python.exe",
        "venv/bin/python", "venv/Scripts/python.exe",
    ):
        path = workspace / relative
        if path.exists():
            candidates.append((str(path), "project virtual environment", False))
    if settings.test_python_path:
        candidates.append((settings.test_python_path, "backend configuration", True))
    candidates.append((sys.executable, "backend process", False))
    for command in ("python", "python3"):
        found = shutil.which(command)
        if found:
            candidates.append((found, "PATH", False))

    seen: set[str] = set()
    failures: list[str] = []
    for raw, source, strict in candidates:
        path = backend_python_path(raw, workspace)
        key = os.path.normcase(os.path.normpath(path)) if path else ""
        if not path or key in seen:
            continue
        seen.add(key)
        checked = _validate_python(path, require_pytest=require_pytest)
        if checked["available"]:
            return {**checked, "source": source}
        failures.append(f"{source}: {raw}: {checked['error']}")
        if strict and source in {"request", "project configuration"}:
            break
    return {
        "available": False, "path": None, "source": None,
        "error": "No usable Python test environment was found. " + " | ".join(failures[-5:]),
    }


def preflight_test_environment(
    workspace: Path,
    command: str | None,
    *,
    target_tests: list[str] | None = None,
    regression_tests: list[str] | None = None,
    python_path: str | None = None,
    timeout: int = 120,
) -> dict:
    """Validate Python, pytest, imports and collection before Codex runs."""
    if not command or not command.strip():
        return {
            "available": True, "skipped": True, "status": "not_executed",
            "message": "No test command was configured.",
        }
    pytest_command = bool(re.search(r"\bpytest\b", command, re.I))
    selection = resolve_test_python(workspace, explicit=python_path, require_pytest=pytest_command)
    if not selection["available"]:
        return {**selection, "status": "environment_error", "skipped": False}
    if not pytest_command:
        return {
            **selection, "available": True, "skipped": False,
            "status": "ready", "message": "Python environment is available.",
        }
    selectors = list(dict.fromkeys((target_tests or []) + (regression_tests or [])))
    collect_args = [selection["path"], "-m", "pytest", "--collect-only", "-q", *selectors]
    try:
        proc = subprocess.run(
            collect_args, cwd=workspace, capture_output=True, text=True,
            timeout=max(10, min(timeout, 300)),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            **selection, "available": False, "status": "environment_error",
            "error": f"pytest collection failed: {type(exc).__name__}: {exc}",
            "collect_output": tail(str(exc), 12000),
        }
    output = redact((proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else ""))
    available = proc.returncode == 0
    return {
        **selection, "available": available,
        "status": "ready" if available else "environment_error",
        "collect_exit_code": proc.returncode, "collect_output": tail(output, 12000),
        "message": (
            f"Python and pytest are ready; collected {_collected_count(output)} tests."
            if available else "pytest could not collect the configured tests."
        ),
        "error": None if available else "pytest collection failed; see collect_output.",
    }


def backend_python_path(raw: str, workspace: Path | None = None) -> str:
    """Translate a configured Python path into the backend filesystem."""
    value = os.path.expanduser(str(raw).strip().strip('"').strip("'"))
    if not value:
        return ""
    drive = WINDOWS_DRIVE.match(value)
    if drive:
        if os.name != "nt":
            return f"/mnt/{drive.group(1).lower()}/{drive.group(2).replace(chr(92), '/')}"
        return str(PureWindowsPath(value))
    mounted = MOUNTED_DRIVE.match(value.replace("\\", "/"))
    if os.name == "nt" and mounted:
        return f"{mounted.group(1).upper()}:\\{mounted.group(2).replace('/', chr(92))}"
    if os.sep in value or (os.altsep and os.altsep in value):
        path = Path(value)
        if not path.is_absolute() and workspace is not None:
            path = workspace / path
        return str(path)
    return shutil.which(value) or value


def _validate_python(path: str, *, require_pytest: bool) -> dict:
    executable = Path(path)
    if not executable.is_file():
        return {"available": False, "path": path, "error": "executable does not exist"}
    probe = (
        "import sys; print(sys.version.split()[0]); import pytest; print(pytest.__version__)"
        if require_pytest else
        "import sys; print(sys.version.split()[0]); print('')"
    )
    try:
        proc = subprocess.run([path, "-c", probe], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"available": False, "path": path, "error": f"{type(exc).__name__}: {exc}"}
    lines = (proc.stdout or "").splitlines()
    if proc.returncode != 0:
        error = (proc.stderr or proc.stdout or "Python validation failed").strip()
        if require_pytest and "pytest" in error.lower() and "module" in error.lower():
            error = "pytest is not installed in this Python environment"
        return {"available": False, "path": path, "error": error}
    return {
        "available": True, "path": path, "error": None,
        "python_version": lines[0] if lines else None,
        "pytest_version": lines[1] if require_pytest and len(lines) > 1 else None,
    }


def _project_python(workspace: Path) -> str | None:
    config = workspace / ".codeir.json"
    if config.exists():
        try:
            import json
            data = json.loads(config.read_text(encoding="utf-8"))
            test = data.get("test") if isinstance(data, dict) else None
            value = (
                data.get("test_python_path") or data.get("python_path") or data.get("python")
                if isinstance(data, dict) else None
            )
            if not value and isinstance(test, dict):
                value = test.get("python_path") or test.get("python")
            if isinstance(value, str) and value.strip():
                return value.strip()
        except (OSError, ValueError, TypeError):
            pass
    pyproject = workspace / "pyproject.toml"
    if pyproject.exists():
        try:
            import tomllib
        except ModuleNotFoundError:
            try:
                import tomli as tomllib  # type: ignore[no-redef]
            except ModuleNotFoundError:
                tomllib = None  # type: ignore[assignment]
        if tomllib is None:
            return None
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
            tool = data.get("tool", {}).get("codeir", {})
            test = tool.get("test", {}) if isinstance(tool, dict) else {}
            value = (
                test.get("python_path") if isinstance(test, dict) else None
            ) or (tool.get("python_path") if isinstance(tool, dict) else None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        except (OSError, ValueError, TypeError):
            pass
    return None


def _collected_count(output: str) -> int:
    match = re.search(r"\b(\d+)\s+tests?\s+collected\b", output, re.I)
    if match:
        return int(match.group(1))
    return len([line for line in output.splitlines() if "::" in line])


def _looks_like_environment_error(output: str) -> bool:
    patterns = (
        "No module named", "ModuleNotFoundError", "command not found", "Permission denied",
        "No space left on device", "Could not find a version that satisfies",
        "test setup failed", "cannot open shared object file",
    )
    return any(pattern.lower() in output.lower() for pattern in patterns)


def _terminate(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except BaseException:
        proc.terminate()
    try:
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except BaseException:
            proc.kill()


def _clear_bytecode_cache(workspace: Path) -> None:
    """Avoid stale same-size source edits being hidden by timestamp-based .pyc checks."""
    for cache in workspace.rglob("__pycache__"):
        if cache.is_dir():
            shutil.rmtree(cache, ignore_errors=True)
