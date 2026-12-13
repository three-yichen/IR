"""Real Codex CLI execution with durable events, usage and timeout handling."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Callable

from codeir.config import settings
from codeir.events import EventBus, events
from codeir.workspace import capture_patch
from scripts.s23.token_usage import aggregate_usage_records, normalize_usage


class CodexError(RuntimeError):
    pass


def _codex_path(path: Path) -> str:
    text = str(path)
    if text.startswith("/mnt/") and len(text) > 6:
        return text[5].upper() + ":" + text[6:].replace("/", "\\")
    return text


def build_prompt(issue: str, evidence_prompt: str, feedback: str | None, *, soft_timeout: int, hard_timeout: int) -> str:
    sections = [
        "You are repairing a Python project in an isolated CodeIR workspace.",
        "Make the smallest source change that fixes the reported behavior. Do not modify tests to make them pass. "
        "Do not commit, create unrelated examples, fetch the network, or edit files outside the workspace.",
        "Inspect enough context to be correct, then leave a concrete patch in the working tree.",
        "", "## Bug report", issue.strip(), "",
    ]
    if evidence_prompt.strip():
        sections.extend(["## Retrieved evidence", evidence_prompt.strip(), ""])
    if feedback:
        sections.extend(["## Previous attempt and real test feedback", feedback.strip(), ""])
    sections.extend([
        "## Runtime budget",
        f"A soft limit is {soft_timeout} seconds and the process is stopped at {hard_timeout} seconds. "
        "Reserve time to leave the best available patch in the worktree before either limit.",
    ])
    return "\n".join(sections)


class CodexRunner:
    def __init__(self, bus: EventBus | None = None) -> None:
        self.bus = bus or events

    def preflight(self) -> dict:
        executable = settings.codex_path if os.path.sep in settings.codex_path else shutil.which(settings.codex_path)
        if not executable:
            return {"available": False, "version": "Codex executable was not found", "path": settings.codex_path, "model": settings.codex_model}
        try:
            result = subprocess.run([executable, "--version"], capture_output=True, text=True, timeout=30)
            return {
                "available": result.returncode == 0,
                "version": (result.stdout or result.stderr).strip(),
                "path": executable,
                "model": settings.codex_model,
            }
        except (OSError, subprocess.TimeoutExpired) as exc:
            return {"available": False, "version": f"{type(exc).__name__}: {exc}", "path": executable, "model": settings.codex_model}

    def run(
        self,
        *,
        task_id: str,
        attempt: int,
        issue: str,
        evidence_prompt: str,
        feedback: str | None,
        workspace: Path,
        output_dir: Path,
        soft_timeout: int | None = None,
        hard_timeout: int | None = None,
        cancel_check: Callable[[], bool] | None = None,
        event_sink: Callable[[str, dict], None] | None = None,
    ) -> dict:
        soft = int(soft_timeout or settings.codex_soft_timeout)
        hard = int(hard_timeout or settings.codex_hard_timeout)
        if hard < soft:
            hard = soft
        output_dir.mkdir(parents=True, exist_ok=True)
        prompt = build_prompt(issue, evidence_prompt, feedback, soft_timeout=soft, hard_timeout=hard)
        (output_dir / "prompt.md").write_text(prompt, encoding="utf-8")
        executable = settings.codex_path if os.path.sep in settings.codex_path else shutil.which(settings.codex_path)
        if not executable:
            message = "Codex executable is not configured. Set CODEIR_CODEX or codeir.codexPath."
            self.bus.emit(f"task:{task_id}", "repair.codex.missing", {"attempt": attempt, "message": message})
            return self._missing_result(output_dir, prompt, message)
        cmd = [
            executable, "exec", "--json", "-C", _codex_path(workspace),
            "--skip-git-repo-check", "--model", settings.codex_model,
            "-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=false",
            "-c", f'model_reasoning_effort="{settings.reasoning_effort}"', "-",
        ]
        event_path = output_dir / "codex_events.jsonl"
        usage_path = output_dir / "usage_events.jsonl"
        live_path = output_dir / "live_usage.json"
        started = time.time()
        timed_out = False
        cancelled = False
        soft_recorded = False
        usage_records: list[dict] = []
        parsed_offset = 0
        with event_path.open("w", encoding="utf-8") as stdout:
            try:
                proc = subprocess.Popen(
                    cmd, stdin=subprocess.PIPE, stdout=stdout, stderr=subprocess.STDOUT,
                    text=True, start_new_session=True,
                )
                proc.stdin.write(prompt)
                proc.stdin.close()
            except OSError as exc:
                message = f"failed to start Codex: {type(exc).__name__}: {exc}"
                self.bus.emit(f"task:{task_id}", "repair.codex.failed", {"attempt": attempt, "message": message})
                return self._missing_result(output_dir, prompt, message)
            while proc.poll() is None:
                elapsed = time.time() - started
                parsed_offset, new_records = _poll_usage(event_path, parsed_offset, usage_path, live_path)
                usage_records.extend(new_records)
                if elapsed >= soft and not soft_recorded:
                    soft_recorded = True
                    self.bus.emit(f"task:{task_id}", "repair.codex.soft_timeout", {
                        "attempt": attempt, "elapsed_seconds": round(elapsed, 1),
                        "message": "Soft time budget reached; Codex continues until the hard limit.",
                    })
                if cancel_check and cancel_check():
                    cancelled = True
                    _stop_process(proc)
                    break
                if elapsed >= hard:
                    timed_out = True
                    _stop_process(proc)
                    break
                time.sleep(0.5)
            proc.wait()
        parsed_offset, new_records = _poll_usage(event_path, parsed_offset, usage_path, live_path)
        usage_records.extend(new_records)
        elapsed = round(time.time() - started, 2)
        capture = capture_patch(workspace)
        patch_path = output_dir / "patch.diff"
        patch_path.write_text(capture["patch"], encoding="utf-8")
        if usage_records:
            usage = aggregate_usage_records(usage_records)
        else:
            usage = normalize_usage(event_path)
        status = "cancelled" if cancelled else ("timeout" if timed_out else ("completed" if proc.returncode == 0 else "process_error"))
        record = {
            "attempt": attempt, "status": status, "exit_code": proc.returncode,
            "seconds": elapsed, "soft_timeout_seconds": soft, "hard_timeout_seconds": hard,
            "soft_timed_out": soft_recorded, "hard_timed_out": timed_out, "cancelled": cancelled,
            "patch_before_timeout": bool(timed_out and capture["patch"].strip()),
            "patch": capture["patch"], "patch_path": str(patch_path), "patch_files": capture["changed_files"],
            "patch_bytes": capture["patch_bytes"], "patch_lines": capture["patch_lines"],
            "git_status": capture["git_status"], "usage": usage,
            "events_path": str(event_path), "prompt_path": str(output_dir / "prompt.md"),
            "model": settings.codex_model, "reasoning_effort": settings.reasoning_effort,
        }
        (output_dir / "repair.json").write_text(json.dumps({k: v for k, v in record.items() if k != "patch"}, indent=2) + "\n", encoding="utf-8")
        (output_dir / "git_status.txt").write_text(record["git_status"], encoding="utf-8")
        if event_sink:
            event_sink("repair.codex.finished", {key: value for key, value in record.items() if key not in {"patch", "git_status"}})
        return record

    def _missing_result(self, output_dir: Path, prompt: str, message: str) -> dict:
        record = {
            "status": "codex_unavailable", "exit_code": None, "seconds": 0,
            "patch": "", "patch_files": [], "patch_bytes": 0, "patch_lines": 0,
            "error": message, "usage": {"token_value_kind": "missing", "input_tokens": None,
            "cached_input_tokens": None, "output_tokens": None, "reasoning_output_tokens": None,
            "total_tokens": None},
        }
        (output_dir / "repair.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        (output_dir / "patch.diff").write_text("", encoding="utf-8")
        return record


def _stop_process(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except BaseException:
        try:
            proc.terminate()
        except BaseException:
            pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except BaseException:
            proc.kill()


def _poll_usage(event_path: Path, offset: int, usage_path: Path, live_path: Path) -> tuple[int, list[dict]]:
    if not event_path.exists():
        return offset, []
    with event_path.open("rb") as handle:
        handle.seek(offset)
        data = handle.read()
        new_offset = handle.tell()
    records = []
    for raw in data.splitlines():
        try:
            event = json.loads(raw.decode("utf-8", errors="replace"))
        except Exception:
            continue
        if event.get("type") == "turn.completed" and isinstance(event.get("usage"), dict):
            record = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "usage": event["usage"]}
            records.append(record)
            with usage_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    if records:
        existing = []
        if usage_path.exists():
            for line in usage_path.read_text(encoding="utf-8").splitlines():
                try:
                    existing.append(json.loads(line))
                except Exception:
                    pass
        aggregate = aggregate_usage_records(existing)
        live_path.write_text(json.dumps(aggregate, indent=2) + "\n", encoding="utf-8")
    return new_offset, records
