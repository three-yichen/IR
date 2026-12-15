"""Isolated Git workspaces and reliable patch capture."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from codeir.gitrepo import GitRepository
from codeir.util import run_command, safe_relative_path


class WorkspaceError(RuntimeError):
    pass


def prepare_workspace(project_root: Path, revision: dict, destination: Path) -> dict:
    if destination.exists():
        shutil.rmtree(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    clone = run_command([
        "git", "clone", "--shared", "--no-checkout", str(project_root), str(destination),
    ], timeout=300)
    if clone["exit_code"] != 0:
        raise WorkspaceError(clone["stderr"] or "failed to create isolated clone")
    checkout_ref = revision["commit"] if revision["source_kind"] == "commit" else "HEAD"
    checkout = run_command(["git", "-C", str(destination), "checkout", "--detach", checkout_ref], timeout=300)
    if checkout["exit_code"] != 0:
        raise WorkspaceError(checkout["stderr"] or "failed to checkout revision")
    run_command(["git", "-C", str(destination), "config", "core.filemode", "false"], timeout=30)
    copied_dirty = 0
    if revision["source_kind"] == "worktree":
        copied_dirty = _overlay_working_tree(project_root, destination)
        config = [
            ["git", "-C", str(destination), "config", "user.email", "codeir@local"],
            ["git", "-C", str(destination), "config", "user.name", "CodeIR"],
            ["git", "-C", str(destination), "add", "-A"],
            ["git", "-C", str(destination), "commit", "--no-gpg-sign", "-m", "CodeIR working-tree baseline"],
        ]
        for args in config:
            result = run_command(args, timeout=180)
            combined = (result["stderr"] + "\n" + result["stdout"]).lower()
            if result["exit_code"] != 0 and "nothing to commit" not in combined and "nothing added to commit" not in combined:
                raise WorkspaceError(result["stderr"] or f"workspace setup failed: {args}")
    baseline = run_command(["git", "-C", str(destination), "rev-parse", "HEAD"], timeout=30)
    return {
        "workspace": str(destination), "baseline_commit": baseline["stdout"].strip(),
        "isolated": True, "copied_working_tree_files": copied_dirty,
    }


def _overlay_working_tree(source: Path, destination: Path) -> int:
    repo = GitRepository(source)
    status = repo.status()["entries"]
    copied = 0
    for entry in status:
        path = entry["path"]
        try:
            relative = safe_relative_path(path)
        except ValueError:
            continue
        src = (source / relative).resolve()
        dst = (destination / relative).resolve()
        try:
            src.relative_to(source.resolve())
            dst.relative_to(destination.resolve())
        except ValueError:
            continue
        code = entry["status"]
        if code == "D " or " D" in code:
            if dst.exists():
                dst.unlink()
            continue
        if src.is_file() and not src.is_symlink():
            if src.stat().st_size > 8 * 1024 * 1024:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            copied += 1
        elif src.is_dir():
            for child in src.rglob("*"):
                if not child.is_file() or child.is_symlink():
                    continue
                rel_child = child.relative_to(source)
                if any(part in {".git", ".codeir", "__pycache__", ".pytest_cache", "node_modules"} for part in rel_child.parts):
                    continue
                target = destination / rel_child
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(child, target)
                copied += 1
    return copied


_PATCH_EXCLUDES = (
    "**/__pycache__/**", "**/*.pyc", ".pytest_cache/**", ".codeir/**",
    "**/.coverage", "**/coverage.xml", "**/test-results.xml", "**/*.log",
)


def capture_patch(workspace: Path) -> dict:
    _normalize_patch_line_endings(workspace)
    add_intent = run_command(["git", "-C", str(workspace), "add", "-N", "-A"], timeout=180)
    if add_intent["exit_code"] != 0:
        raise WorkspaceError(add_intent["stderr"] or "failed to prepare patch capture")
    pathspec = [".", *[f":(exclude){item}" for item in _PATCH_EXCLUDES]]
    diff = run_command([
        "git", "-C", str(workspace), "diff", "--binary", "--no-ext-diff", "--no-color", *pathspec,
    ], timeout=300)
    names = run_command([
        "git", "-C", str(workspace), "diff", "--name-only", "--no-ext-diff", *pathspec,
    ], timeout=120)
    status = run_command(["git", "-C", str(workspace), "status", "--porcelain=v1"], timeout=120)
    if diff["exit_code"] != 0:
        raise WorkspaceError(diff["stderr"] or "failed to capture patch")
    changed = [line.strip() for line in names["stdout"].splitlines() if line.strip()]
    return {
        "patch": diff["stdout"], "changed_files": changed,
        "patch_bytes": len(diff["stdout"].encode("utf-8")),
        "patch_lines": diff["stdout"].count("\n"),
        "git_status": status["stdout"], "generated_excludes": list(_PATCH_EXCLUDES),
    }


def workspace_file(workspace: Path, path: str) -> str | None:
    relative = safe_relative_path(path)
    full = (workspace / relative).resolve()
    try:
        full.relative_to(workspace.resolve())
    except ValueError:
        raise WorkspaceError("path escapes workspace")
    if not full.exists() or not full.is_file():
        return None
    if full.stat().st_size > 8 * 1024 * 1024 or b"\0" in full.read_bytes()[:4096]:
        return None
    return full.read_text(encoding="utf-8", errors="replace")


def baseline_file(workspace: Path, path: str) -> str | None:
    relative = safe_relative_path(path)
    result = subprocess.run(
        ["git", "-C", str(workspace), "show", f"HEAD:{relative}"],
        capture_output=True, timeout=60,
    )
    if result.returncode != 0:
        return None
    if b"\0" in result.stdout[:4096]:
        return None
    return result.stdout.decode("utf-8", errors="replace")


def _normalize_patch_line_endings(workspace: Path) -> None:
    """Keep generated text edits in the repository's existing line format."""
    tracked = run_command(["git", "-C", str(workspace), "diff", "--name-only"], timeout=120)
    untracked = run_command([
        "git", "-C", str(workspace), "ls-files", "--others", "--exclude-standard",
    ], timeout=120)
    if tracked["exit_code"] != 0 or untracked["exit_code"] != 0:
        return
    paths = {
        line.strip() for line in (tracked["stdout"] + "\n" + untracked["stdout"]).splitlines()
        if line.strip()
    }
    root = workspace.resolve()
    for relative_text in paths:
        try:
            relative = safe_relative_path(relative_text)
        except ValueError:
            continue
        path = (root / relative).resolve()
        try:
            path.relative_to(root)
        except ValueError:
            continue
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 8 * 1024 * 1024:
            continue
        current = path.read_bytes()
        if b"\0" in current[:4096]:
            continue
        baseline = subprocess.run(
            ["git", "-C", str(workspace), "show", f"HEAD:{relative}"],
            capture_output=True, timeout=60,
        )
        baseline_bytes = baseline.stdout if baseline.returncode == 0 else b""
        if b"\0" in baseline_bytes[:4096]:
            continue
        crlf = baseline_bytes.count(b"\r\n")
        lf = baseline_bytes.count(b"\n") - crlf
        ending = b"\r\n" if crlf > lf else b"\n"
        # Do not reinterpret lone CR bytes in source. Only CRLF is an
        # unambiguous cross-platform line ending rewrite.
        normalized = current.replace(b"\r\n", b"\n")
        if ending == b"\r\n":
            normalized = normalized.replace(b"\n", b"\r\n")
        if normalized != current:
            path.write_bytes(normalized)
