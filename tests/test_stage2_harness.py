from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.feedback.repair import capture_patch
from scripts.repair import run_experiment
from scripts.repair.build_source_trees import build_task


def run_git(*args: str, cwd: Path) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout


def init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    run_git("init", "-q", "-b", "main", cwd=path)
    run_git("config", "user.name", "test", cwd=path)
    run_git("config", "user.email", "test@example.com", cwd=path)


class SourceTreeBuildTests(unittest.TestCase):
    def test_materialized_tree_matches_commit_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            upstream = root / "demo__pkg.git"
            init_repo(upstream)
            (upstream / "pkg").mkdir()
            (upstream / "pkg" / "a.py").write_bytes(b"value = 1\n")
            (upstream / "crlf.txt").write_bytes(b"first\r\nsecond\r\n")
            (upstream / "notes.md").write_text("docs\n")
            (upstream / "link.py").symlink_to("pkg/a.py")
            run_git("add", "-A", "-f", cwd=upstream)
            run_git("commit", "-q", "-m", "base", cwd=upstream)
            commit = run_git("rev-parse", "HEAD", cwd=upstream).strip()
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": commit}

            row = build_task(task, root, root / "trees")

            source = root / "trees" / "demo__pkg-1"
            self.assertTrue(row["exact"])
            self.assertEqual(row["expected_tree"], row["materialized_tree"])
            self.assertEqual((source / "crlf.txt").read_bytes(), b"first\r\nsecond\r\n")
            self.assertTrue((source / "link.py").is_symlink())
            self.assertTrue(row["worktree_clean"])


class PatchCaptureTests(unittest.TestCase):
    def test_non_utf8_candidate_file_does_not_break_capture(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "ws"
            init_repo(workspace)
            (workspace / "legacy.po").write_bytes(b"msgstr \xff\xfe latin-1\n")
            (workspace / "a.py").write_text("value = 1\n")
            run_git("add", "-A", cwd=workspace)
            run_git("commit", "-q", "-m", "base", cwd=workspace)

            (workspace / "legacy.po").write_bytes(b"msgstr \xff\xfe changed\n")
            (workspace / "a.py").write_text("value = 2\n")
            with mock.patch.dict(os.environ, {"REPAIR_GIT": "git"}):
                capture = capture_patch(workspace, ["a.py", "legacy.po"])

            self.assertIn("a.py", capture["patch_paths"])
            self.assertIn("value = 2", capture["patch"])

    def test_shell_write_without_event_still_lands_in_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "ws"
            init_repo(workspace)
            (workspace / "a.py").write_text("value = 1\n")
            run_git("add", "-A", cwd=workspace)
            run_git("commit", "-q", "-m", "base", cwd=workspace)

            (workspace / "a.py").write_text("value = 2\n")
            (workspace / "new_module.py").write_text("helper = 1\n")
            with mock.patch.dict(os.environ, {"REPAIR_GIT": "git"}):
                capture = capture_patch(workspace, ["a.py"])

            self.assertEqual(capture["git_changes_without_event"], ["new_module.py"])
            self.assertEqual(capture["events_without_git_change"], [])
            self.assertIn("a.py", capture["patch_paths"])
            self.assertIn("new_module.py", capture["patch_paths"])


class ArmBudgetTests(unittest.TestCase):
    def test_second_attempt_skipped_when_budget_is_spent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}

            def fake_repair(task, source_tree, issue, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                return {"exit_code": 0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree):
                (attempt_dir / "result.json").write_text(json.dumps(
                    {"label": label, "resolved": False, "status": "failed", "f1": 0}))
                return {"exit_code": 1}

            with mock.patch.object(run_experiment, "invoke_repair", fake_repair), \
                    mock.patch.object(run_experiment, "invoke_eval", fake_eval):
                overview = run_experiment.run_arm(
                    task, "A-native", root / "unused.json", root / "runs", root / "results",
                    codex_timeout=10, test_timeout=10, arm_budget=0.0, max_attempts=2)

            self.assertEqual(len(overview["attempts"]), 1)
            self.assertTrue(overview["budget_exhausted"])
            self.assertFalse(overview["resolved"])


if __name__ == "__main__":
    unittest.main()
