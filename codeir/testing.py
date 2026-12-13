"""User-configured test execution and observable result classification."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

from codeir.util import redact, tail, utc_stamp

SUMMARY_RE = re.compile(r"(?P<count>\d+)\s+(?P<kind>passed|failed|errors?|skipped|xfailed|xpassed|warnings?)\b", re.I)
FAIL_LINE = re.compile(r"^(?:FAILED|ERROR)\s+([^\s]+)(?:\s+-\s+(.*))?$", re.M)
TRACE_FILE = re.compile(r'File "([^"]+)", line \d+')
TRACE_FRAME = re.compile(r'^\s*File "([^"]+)", line (\d+), in (\S+)')
EXCEPTION = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*(?:Error|Exception|Warning))\b")


def run_tests(
    workspace: Path,
    command: str | None,
    *,
    target_tests: list[str] | None = None,
    regression_tests: list[str] | None = None,
    timeout: int = 1200,
    output_path: Path,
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
    rendered = command.replace("{targets}", _quote_join(target_tests))
    rendered = rendered.replace("{regression}", _quote_join(regression_tests))
    rendered = rendered.replace("{workspace}", shlex.quote(str(workspace)))
    _clear_bytecode_cache(workspace)
    shell = os.environ.get("CODEIR_TEST_SHELL", "powershell" if os.name == "nt" else "/bin/bash")
    args = [shell, "-NoProfile", "-Command", rendered] if os.name == "nt" or shell.lower().endswith("powershell") else [shell, "-lc", rendered]
    started = time.time()
    timed_out = False
    cancelled = False
    with output_path.open("w", encoding="utf-8") as log:
        try:
            proc = subprocess.Popen(
                args, cwd=workspace, stdout=log, stderr=subprocess.STDOUT, text=True,
                start_new_session=True,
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


def _quote_join(values: list[str]) -> str:
    return " ".join(shlex.quote(value) for value in values)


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
