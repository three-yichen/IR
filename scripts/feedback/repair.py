"""Run one Codex repair attempt inside an isolated work tree.

Input to the agent: the issue text plus the retrieved candidate files (and, for the
feedback arm, real test-failure feedback). Gold patches, gold file lists and
FAIL_TO_PASS names are never placed in the prompt or the workspace. Network is
disabled for the codex process and the run is bounded by a wall-clock budget.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.feedback.common import CODEX, read_json, windows_path, write_json  # noqa: E402
from scripts.s23.token_usage import normalize_usage  # noqa: E402

MAX_CONTEXT_FILES = 10
MAX_SUPPLEMENTAL_CONTEXT_FILES = 20
EXPERIMENT_MODEL = os.environ.get("REPAIR_CODEX_MODEL", "gpt-6-sol")

CMD = "/mnt/c/Windows/system32/cmd.exe"
ROBOCOPY = "/mnt/c/Windows/system32/robocopy.exe"
GIT = "/mnt/d/Git/cmd/git.exe"


def git_bin() -> str:
    """Windows git is used on the mounted work trees; tests can override it."""
    return os.environ.get("REPAIR_GIT", GIT)


def remove_tree(path: Path) -> None:
    if not path.exists():
        return
    subprocess.run([CMD, "/c", "rmdir", "/s", "/q", windows_path(path)], capture_output=True)


def copy_tree(src: Path, dst: Path) -> None:
    remove_tree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    if str(src).startswith("/home/"):
        # Source trees may live on WSL ext4 while attempt worktrees live on the
        # Windows-visible mount. Use the native filesystem for this one-way copy.
        copied = subprocess.run(["cp", "-a", str(src).rstrip("/") + "/.", str(dst) + "/"],
                                capture_output=True, text=True, timeout=900)
        if copied.returncode != 0:
            raise RuntimeError(f"source copy failed: {copied.stderr[-1200:]}")
        subprocess.run([git_bin(), "-C", windows_path(dst), "config",
                        "core.filemode", "false"], capture_output=True)
        return
    # /SL keeps the repository's symlinks as links; without it robocopy replaces them
    # with copies of their targets and every run looks dirty before it starts.
    subprocess.run([ROBOCOPY, windows_path(src), windows_path(dst), "/E", "/SL",
                    "/XD", "__pycache__",
                    "/NFL", "/NDL", "/NJH", "/NJS", "/NP", "/R:1", "/W:1"], capture_output=True)
    # Windows mounts do not preserve executable bits; avoid mode-only false patches.
    subprocess.run([git_bin(), "-C", windows_path(dst), "config",
                    "core.filemode", "false"], capture_output=True)


def prepare_workspace(src: Path, dst: Path, apply_patch: bool,
                      previous_workspace: Path | None = None) -> None:
    """Build a fresh attempt from the exact failed worktree when available."""
    if previous_workspace is not None and previous_workspace.exists():
        copy_tree(previous_workspace, dst)
        return
    copy_tree(src, dst)


def render_context(retrieval: dict | None, max_files: int = MAX_CONTEXT_FILES,
                   context_optimized: bool = True) -> str:
    if retrieval is None:
        return ""
    if context_optimized and retrieval.get("prompt"):
        # Stage 2.3 retrieval carries jointly rendered file/function/relationship
        # evidence and an exact ledger. Inject the rendered block verbatim so a
        # correct result cannot be truncated back into a file-only list.
        return str(retrieval["prompt"])
    lines = []
    selected = retrieval["ranked"] if not context_optimized else retrieval["ranked"][:max_files]
    for item in selected:
        snippet = item.get("snippet") or ""
        lines.append("### %d. %s  (score %s)" % (item["rank"], item["path"], item["score"]))
        if snippet:
            lines.append("~~~python")
            lines.append(snippet)
            lines.append("~~~")
        lines.append("")
    return "\n".join(lines)


def verify_context_delivery(text: str, ledger: dict | None) -> tuple[list[str], bool]:
    """Return only evidence whose stable key is present in the final prompt."""
    if ledger and ledger.get("delivered_keys") and "Evidence ID:" not in text:
        # Native file retrieval uses file paths as stable evidence identities. Its
        # prompt carries the path header directly rather than synthetic IDs.
        delivered = [str(key) for key in ledger.get("delivered_keys") or []]
        injected = [key for key in delivered
                    if key in text or (key.startswith("file:") and key[5:] in text)]
        return injected, len(injected) != len(delivered)
    delivered = list((ledger or {}).get("delivered_keys") or [])
    injected = [str(key) for key in delivered if str(key) in text]
    return injected, len(injected) != len(delivered)


def prompt(issue: str, context: str, feedback: str | None, evidence_mode: str = "ir") -> str:
    parts = [
        "You are fixing a real bug in the Python repository at the current working directory.",
        "",
        "## Issue report",
        issue.strip(),
        "",
    ]
    if evidence_mode == "ir":
        parts += [
            "## File + function + relationship evidence",
            context.strip() if context.strip() else "(no candidates)",
            "",
        ]
    else:
        parts += [
            "## Code search",
            "No external IR candidates are supplied. Use your normal repository search and read tools.",
            "",
        ]
    if feedback:
        parts += ["## Result of your previous attempt (real test run)", feedback.strip(), ""]
    parts += [
        "## Task",
        "Edit the repository source so the reported bug is fixed. Work only inside this directory.",
        "Treat the current repository as the entire available experiment. Do not inspect parent",
        "directories, other run artifacts, test patches, or results from another arm.",
        "You may read any file in the repository. Do not use the network, do not look for an upstream fix,",
        "and do not run the project test suite (its dependencies are not installed here).",
        "Keep the change minimal and do not reformat unrelated code. When you are done, stop.",
    ]
    return "\n".join(parts)


def codex_usage(events_path: Path) -> dict:
    return normalize_usage(events_path)


def changed_paths_from_events(events_path: Path, workspace: Path) -> list[str]:
    """Extract modified paths from Codex's structured file-change events."""
    root = workspace.resolve()
    paths: list[str] = []
    for line in events_path.read_text(errors="replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if event.get("type") != "item.completed" or item.get("type") != "file_change":
            continue
        for change in item.get("changes") or []:
            raw = str(change.get("path") or "")
            candidates = [Path(raw)]
            if raw.startswith("/mnt/") and len(raw) > 6:
                candidates.append(Path(f"{raw[5].upper()}:\\{raw[7:].replace('/', chr(92))}"))
            relative = None
            candidate = candidates[0]
            for option in candidates:
                try:
                    relative = option.resolve().relative_to(root).as_posix()
                    candidate = option
                    break
                except (OSError, ValueError):
                    continue
            if relative is None:
                continue
            if any(part.startswith(".scratch") for part in relative.split("/")):
                continue
            if "pytest" in candidate.name.lower() and candidate.suffix == ".txt":
                continue
            if relative not in paths:
                paths.append(relative)
    return paths


def git(workspace: Path, *args: str, timeout: int = 600):
    """Run git without assuming UTF-8: some repos ship non UTF-8 fixtures.

    Decoding with ``text=True`` aborts the whole capture when a legacy encoded file
    is part of the diff, which silently loses the patch of an otherwise valid run.
    Decode as UTF-8 with replacement instead; git already labels binaries.
    """
    proc = subprocess.run([git_bin(), *args], cwd=workspace, capture_output=True,
                          timeout=timeout)
    return SimpleNamespace(
        returncode=proc.returncode,
        stdout=proc.stdout.decode("utf-8", "replace"),
        stderr=proc.stderr.decode("utf-8", "replace"),
    )


def status_paths(workspace: Path) -> tuple[list[str], str]:
    """Return (paths, raw porcelain text) for the whole work tree."""
    proc = git(workspace, "status", "--porcelain", "-z", "-uall")
    raw = proc.stdout
    paths: list[str] = []
    for record in raw.split("\0"):
        if len(record) < 4:
            continue
        path = record[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path not in paths:
            paths.append(path)
    return paths, raw.replace("\0", "\n")


def capture_patch(workspace: Path, event_paths: list[str]) -> dict:
    """Reconcile structured events, git status and the final patch.

    The structured file_change events are treated as a claim to check, not as the
    source of truth: a shell write can change files without an event, and an event
    can name a file that ended up unchanged. Git status covers both cases.
    """
    status_list, raw_status = status_paths(workspace)
    candidates = list(dict.fromkeys([*event_paths, *status_list]))
    candidates = [path for path in candidates if path and not path.startswith(".scratch")]
    if candidates:
        # Intent-to-add makes new files visible to "git diff" without staging content.
        untracked = [path for path in candidates
                     if git(workspace, "ls-files", "--error-unmatch", "--", path).returncode != 0
                     and (workspace / path).exists()]
        if untracked:
            git(workspace, "add", "-N", "--", *untracked)
    diff = git(workspace, "diff", "HEAD", "--", *candidates).stdout if candidates else ""
    present = [path for path in candidates if (workspace / path).exists()]
    return {
        "git_status_raw": raw_status,
        "git_status_paths": status_list,
        "event_paths": event_paths,
        "candidate_paths": candidates,
        "changed_files": present,
        "missing_after_run": [path for path in candidates if not (workspace / path).exists()],
        "events_without_git_change": [path for path in event_paths if path not in set(status_list)],
        "git_changes_without_event": [path for path in status_list if path not in set(event_paths)],
        "patch": diff,
        "patch_paths": sorted({line[6:] for line in diff.splitlines() if line.startswith("+++ b/")}),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", required=True)
    ap.add_argument("--source-tree", required=True, help="base tree to copy for this attempt")
    ap.add_argument("--apply-patch", default=None, help="patch from the previous attempt to apply first")
    ap.add_argument("--previous-workspace", default=None,
                    help="exact worktree from the failed attempt to revise")
    ap.add_argument("--issue-file", required=True)
    ap.add_argument("--retrieval", default=None, help="retrieval JSON; omit for native-Codex arm")
    ap.add_argument("--feedback-file", default=None)
    ap.add_argument("--label", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--workspace", default=None,
                    help="agent-visible work tree; keep this separate from run metadata")
    ap.add_argument("--context-files", type=int, default=MAX_CONTEXT_FILES,
                    help="maximum ranked evidence files injected into this attempt")
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--keep-workspace", action="store_true",
                    help="leave the attempt workspace for official test evaluation")
    ap.add_argument("--no-context-optimization", action="store_true",
                    help="S23-G ablation: pass the full ranked file context")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    workspace = Path(args.workspace) if args.workspace else out / "repo"
    workspace.parent.mkdir(parents=True, exist_ok=True)
    # A failed patch must be revised from the exact worktree and test feedback it
    # produced. Recopying the pristine source would discard that state.
    prepare_workspace(Path(args.source_tree), workspace, bool(args.apply_patch),
                      Path(args.previous_workspace) if args.previous_workspace else None)
    # When the previous workspace is available it already contains the failed
    # patch. Reapplying the same diff would duplicate hunks or fail outright.
    if args.apply_patch and not args.previous_workspace:
        applied = subprocess.run(["patch", "-p1", "--batch", "--forward", "-i", args.apply_patch,
                                  "-d", str(workspace)], capture_output=True, text=True)
        if applied.returncode != 0:
            print("failed to apply previous patch:", applied.stderr)
            raise SystemExit(4)

    retrieval = read_json(Path(args.retrieval)) if args.retrieval else None
    issue = Path(args.issue_file).read_text()
    feedback = Path(args.feedback_file).read_text() if args.feedback_file else None
    context_limit = max(0, args.context_files)
    text = prompt(issue, render_context(retrieval, context_limit,
                                       not args.no_context_optimization), feedback,
                  evidence_mode="ir" if retrieval else "native")
    if retrieval and retrieval.get("prompt"):
        # The Stage 2.3 renderer already enforces the evidence token budget and
        # produces the complete prompt. Do not wrap it in a second, different
        # prompt template that may exclude or contradict its evidence.
        text = str(retrieval["prompt"])
        text += "\n\n## Task\n" + (
            "The current repository is the entire available experiment. Do not inspect "
            "parent directories, other runs, hidden test patches, or results from another arm. "
            "Do not inspect installed packages outside this repository, search the machine for "
            "Python environments or build artifacts, build the project, or run its test suite. "
            "Use the supplied evidence to identify the target function and its callers/callees. "
            "Keep the change minimal and do not reformat unrelated code. When you are done, stop.")
        if args.no_context_optimization:
            # S23-G keeps the complete ranked file context and deliberately drops
            # the optimized function-level pack. This is a paired ablation, not a
            # second definition of the main system.
            text = prompt(issue, render_context(retrieval, context_limit, False), feedback,
                          evidence_mode="ir")
        elif feedback:
            text += "\n\n## Result of your previous attempt (real test run)\n" + feedback.strip()
        injected, delivery_error = verify_context_delivery(
            text, retrieval.get("context_ledger"))
    else:
        injected = ([item["path"] for item in retrieval["ranked"][:context_limit]]
                    if retrieval else [])
        delivery_error = False
    if retrieval and args.no_context_optimization and feedback:
        # The ablation changes context granularity, not failure feedback. Keep
        # the real test result in this arm so C and G differ only by evidence pack.
        text += "\n\n## Result of your previous attempt (real test run)\n" + feedback.strip()
    (out / "prompt.md").write_text(text)

    events = out / "codex_events.jsonl"
    started = time.time()
    cmd = [CODEX, "exec", "--json", "-C", windows_path(workspace), "--skip-git-repo-check",
           "--model", EXPERIMENT_MODEL,
           "-s", "workspace-write", "-c", "sandbox_workspace_write.network_access=false",
           "-c", 'model_reasoning_effort="medium"', "-"]
    timed_out = False
    with events.open("w", encoding="utf-8") as fh:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=fh, stderr=subprocess.STDOUT, text=True)
        try:
            proc.communicate(text, timeout=args.timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["/mnt/c/Windows/system32/taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True)
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
            timed_out = True
    elapsed = time.time() - started

    event_paths = changed_paths_from_events(events, workspace)
    capture = capture_patch(workspace, event_paths)
    diff = capture["patch"]
    patch_path = out / "patch.diff"
    patch_path.write_text(diff)
    (out / "git_status.txt").write_text(capture["git_status_raw"])
    changed = capture["changed_files"]
    usage = codex_usage(events)
    patch_before_timeout = bool(timed_out and diff.strip())
    if timed_out:
        codex_status = "timeout_with_patch" if patch_before_timeout else "timeout_without_patch"
    elif proc.returncode == 0:
        codex_status = "normal_exit"
    else:
        codex_status = "process_error"
    record = {"qid": args.qid, "label": args.label, "seconds": round(elapsed, 2), "timed_out": timed_out,
              "exit_code": proc.returncode, "codex_status": codex_status,
              "patch_before_timeout": patch_before_timeout, "usage": usage, "changed_files": changed,
              "patch_paths": capture["patch_paths"],
              "event_paths": event_paths,
              "git_status_paths": capture["git_status_paths"],
              "events_without_git_change": capture["events_without_git_change"],
              "git_changes_without_event": capture["git_changes_without_event"],
              "worktree_dirty": bool(capture["git_status_paths"]),
              "patch_bytes": len(diff), "patch_lines": diff.count("\n"), "prompt_chars": len(text),
              "evidence_mode": "ir" if retrieval else "native",
              "context_file_limit": context_limit,
              "context_files": injected,
              "context_delivery_error": delivery_error,
              "feedback_applied": bool(feedback), "model": EXPERIMENT_MODEL,
              "model_requested": EXPERIMENT_MODEL,
              "reasoning_effort": "medium", "workspace": str(workspace), "patch_path": str(patch_path)}
    write_json(out / "repair.json", record)
    print(json.dumps(record, indent=1)[:1500])


if __name__ == "__main__":
    main()
