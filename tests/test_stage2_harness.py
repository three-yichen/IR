from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.feedback.repair import capture_patch, prompt
from scripts.repair import run_env_gates, run_experiment
from scripts.repair.build_source_trees import blob_sha, build_task, repair_path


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
        try:
            (upstream / "link.py").symlink_to("pkg/a.py")
        except OSError:
            self.skipTest("symbolic links are unavailable on this Windows host")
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

    def test_matching_materialized_file_needs_no_promisor_fetch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            destination = root / "tree"
            destination.mkdir()
            payload = b"value = 1\n"
            (destination / "a.py").write_bytes(payload)
            with mock.patch("scripts.repair.build_source_trees.blob_bytes") as fetched:
                repaired = repair_path(root / "missing.git", destination, "a.py",
                                       "100644", blob_sha(payload), None)
            self.assertEqual(repaired, "a.py")
            fetched.assert_not_called()


class TaskSelectorTests(unittest.TestCase):
    def test_empty_selector_is_rejected_before_docker(self):
        with mock.patch.object(run_env_gates, "read_json", return_value={}), \
                mock.patch.object(run_env_gates, "test_command", return_value=(["python"], "")):
            error = run_env_gates.selector_error("demo")
        self.assertIn("selector is empty", error)

    def test_real_selector_is_accepted(self):
        with mock.patch.object(run_env_gates, "read_json", return_value={}), \
                mock.patch.object(run_env_gates, "test_command",
                                  return_value=(["python"], "aggregation.tests")):
            self.assertIsNone(run_env_gates.selector_error("demo"))


class PatchCaptureTests(unittest.TestCase):
    def test_prompt_requires_single_repository_isolation(self):
        text = prompt("broken", "candidate", None, evidence_mode="native")
        self.assertIn("Do not inspect parent", text)
        self.assertIn("test patches, or results from another arm", text)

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

    def test_generated_pytest_tree_is_excluded_from_candidate_patch(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "ws"
            init_repo(workspace)
            (workspace / "source.py").write_text("value = 1\n")
            run_git("add", "-A", cwd=workspace)
            run_git("commit", "-q", "-m", "base", cwd=workspace)

            (workspace / "source.py").write_text("value = 2\n")
            generated = workspace / ".pytest-tmp" / "root" / "fixture.txt"
            generated.parent.mkdir(parents=True)
            generated.write_text("generated\n")
            with mock.patch.dict(os.environ, {"REPAIR_GIT": "git"}):
                capture = capture_patch(workspace, ["source.py"])

            self.assertEqual(capture["patch_paths"], ["source.py"])
            self.assertEqual(capture["excluded_generated_paths"], [".pytest-tmp/root/fixture.txt"])


class ArmBudgetTests(unittest.TestCase):
    def test_each_attempt_uses_a_unique_workspace_outside_run_metadata(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            (root / "issues").mkdir()
            (root / "issues" / "demo.md").write_text("something is broken\n")
            initial = root / "retrieval_initial.json"
            initial.write_text(json.dumps({"ranked": [], "ranked_paths": []}))
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}
            seen = []

            def fake_repair(task, source_tree, issue, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout, workspace=None, context_files=10):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                seen.append(workspace)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                (attempt_dir / "patch.diff").write_text("--- a/a.py\n+++ b/a.py\n")
                return {"exit_code": 0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree, tree=None):
                (attempt_dir / "result.json").write_text(json.dumps(
                    {"label": label, "resolved": False, "p2p_regressions": [],
                     "f2p_passed": 0, "f2p_total": 1}))
                return {"exit_code": 1}

            classification = {"signals": {"repo": "demo/pkg", "failing_tests": ["t1"],
                                           "exception_types": [], "messages": [],
                                           "traceback_frames": [], "traceback_files": [],
                                           "has_feedback": True},
                              "attribution": {"category": "PATCH_ERROR", "confidence": 0.8,
                                              "evidence": [], "suggested_action": ""},
                              "profile": {"no_substantive_patch": False, "test_changes": []}}
            isolated = root / "agent_workspaces"
            with mock.patch.object(run_experiment, "invoke_repair", fake_repair), \
                    mock.patch.object(run_experiment, "invoke_eval", fake_eval), \
                    mock.patch.object(run_experiment, "WORK", root), \
                    mock.patch.object(run_experiment, "classify_attempt", lambda *a, **k: classification):
                overview = run_experiment.run_arm(
                    task, run_experiment.E_ARM, initial, root / "runs", root / "results",
                    codex_timeout=10, test_timeout=10, arm_budget=2400.0, max_attempts=2,
                    agent_workspaces=isolated)

            self.assertEqual(len(seen), 2)
            self.assertEqual(len(set(seen)), 2)
            self.assertTrue(all(path.is_relative_to(isolated) for path in seen))
            self.assertTrue(all(not path.is_relative_to(root / "runs") for path in seen))
            self.assertTrue(overview["workspace_isolation"]["unique_per_attempt"])

    def test_blind_retry_arm_does_not_receive_failure_feedback(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            (root / "issues").mkdir()
            (root / "issues" / "demo.md").write_text("something is broken\n")
            initial = root / "retrieval_initial.json"
            initial.write_text(json.dumps({"ranked": [{"path": "a.py"}], "ranked_paths": ["a.py"]}))
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}
            feedback_seen = []

            def fake_repair(task, source_tree, issue_path, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout, workspace=None, context_files=10):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                feedback_seen.append(feedback)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                (attempt_dir / "patch.diff").write_text("--- a/a.py\n+++ b/a.py\n")
                return {"exit_code": 0, "seconds": 1.0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree, tree=None):
                (attempt_dir / "result.json").write_text(json.dumps(
                    {"label": label, "resolved": False, "p2p_regressions": [],
                     "f2p_passed": 0, "f2p_total": 1}))
                return {"exit_code": 1}

            classification = {"signals": {"repo": "demo/pkg", "failing_tests": ["t1"],
                                           "exception_types": [], "messages": [],
                                           "traceback_frames": [], "traceback_files": [],
                                           "has_feedback": True},
                              "attribution": {"category": "RETRIEVAL_GAP", "confidence": 0.8,
                                              "evidence": [], "suggested_action": ""},
                              "profile": {"no_substantive_patch": False, "test_changes": []}}
            with mock.patch.object(run_experiment, "invoke_repair", fake_repair), \
                    mock.patch.object(run_experiment, "invoke_eval", fake_eval), \
                    mock.patch.object(run_experiment, "WORK", root), \
                    mock.patch.object(run_experiment, "classify_attempt", lambda *a, **k: classification):
                run_experiment.run_arm(
                    task, run_experiment.B_BLIND_ARM, initial, root / "runs", root / "results",
                    codex_timeout=10, test_timeout=10, arm_budget=2400.0, max_attempts=2)

            self.assertIsNone(feedback_seen[0])
            self.assertIsNone(feedback_seen[1])

    def test_feedback_retry_arm_receives_feedback_without_second_retrieval(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            (root / "issues").mkdir()
            (root / "issues" / "demo.md").write_text("something is broken\n")
            initial = root / "retrieval_initial.json"
            initial.write_text(json.dumps({"ranked": [{"path": "a.py"}], "ranked_paths": ["a.py"]}))
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}
            feedback_seen = []
            retrieval_calls = []

            def fake_repair(task, source_tree, issue_path, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout, workspace=None, context_files=10):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                feedback_seen.append(feedback)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                (attempt_dir / "patch.diff").write_text("--- a/a.py\n+++ b/a.py\n")
                return {"exit_code": 0, "seconds": 1.0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree, tree=None):
                resolved = label.endswith("a2")
                (attempt_dir / "result.json").write_text(json.dumps(
                    {"label": label, "resolved": resolved, "p2p_regressions": [],
                     "f2p_passed": 1 if resolved else 0, "f2p_total": 1}))
                return {"exit_code": 0 if resolved else 1}

            def fake_retrieval(*args):
                retrieval_calls.append(args)
                return {"exit_code": 0}

            classification = {"signals": {"repo": "demo/pkg", "failing_tests": ["t1"],
                                           "exception_types": [], "messages": [],
                                           "traceback_frames": [], "traceback_files": [],
                                           "has_feedback": True},
                              "attribution": {"category": "RETRIEVAL_GAP", "confidence": 0.8,
                                              "evidence": [], "suggested_action": ""},
                              "profile": {"no_substantive_patch": False, "test_changes": []}}
            with mock.patch.object(run_experiment, "invoke_repair", fake_repair), \
                    mock.patch.object(run_experiment, "invoke_eval", fake_eval), \
                    mock.patch.object(run_experiment, "invoke_retrieval", fake_retrieval), \
                    mock.patch.object(run_experiment, "WORK", root), \
                    mock.patch.object(run_experiment, "classify_attempt", lambda *a, **k: classification):
                overview = run_experiment.run_arm(
                    task, run_experiment.E_ARM, initial, root / "runs", root / "results",
                    codex_timeout=10, test_timeout=10, arm_budget=2400.0, max_attempts=2)

            self.assertTrue(overview["resolved"])
            self.assertEqual(overview["retrieval_calls"], 1)
            self.assertEqual(retrieval_calls, [])
            self.assertIsNone(feedback_seen[0])
            self.assertIsNotNone(feedback_seen[1])
            self.assertEqual(overview["decision_log"][0]["action"], "REVISE_PATCH")

    def test_fixed_second_arm_retrieves_after_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            (root / "issues").mkdir()
            (root / "issues" / "demo.md").write_text("something is broken\n")
            issue = root / "issue.md"
            issue.write_text("something is broken\n")
            initial = root / "retrieval_initial.json"
            initial.write_text(json.dumps({"ranked": [], "ranked_paths": []}))
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}

            def fake_repair(task, source_tree, issue_path, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout, workspace=None, context_files=10):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                (attempt_dir / "patch.diff").write_text("--- a/a.py\n+++ b/a.py\n")
                return {"exit_code": 0, "seconds": 1.0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree, tree=None):
                resolved = label.endswith("a2")
                (attempt_dir / "result.json").write_text(json.dumps(
                    {"label": label, "resolved": resolved, "fail_to_pass": {}, "p2p_regressions": []}))
                return {"exit_code": 0 if resolved else 1}

            def fake_retrieval(task, query_file, label, out):
                out.write_text(json.dumps({"ranked": [{"path": "b.py"}], "ranked_paths": ["b.py"],
                                           "label": label}))
                return {"exit_code": 0}

            classification = {"signals": {"repo": "demo/pkg", "failing_tests": ["t1"],
                                           "exception_types": [], "messages": [],
                                           "traceback_frames": [], "traceback_files": [],
                                           "has_feedback": True},
                              "attribution": {"category": "RETRIEVAL_GAP", "confidence": 0.6,
                                              "evidence": [], "suggested_action": ""}}

            with mock.patch.object(run_experiment, "invoke_repair", fake_repair), \
                    mock.patch.object(run_experiment, "invoke_eval", fake_eval), \
                    mock.patch.object(run_experiment, "invoke_retrieval", fake_retrieval), \
                    mock.patch.object(run_experiment, "WORK", root), \
                    mock.patch.object(run_experiment, "classify_attempt", lambda *a, **k: classification):
                overview = run_experiment.run_arm(
                    task, "C-fixed-second", initial, root / "runs", root / "results",
                    codex_timeout=10, test_timeout=10, arm_budget=2400.0, max_attempts=2)

            self.assertEqual(len(overview["attempts"]), 2)
            self.assertTrue(overview["resolved"])
            self.assertFalse(overview["pass_at_1"])
            self.assertEqual(overview["retrieval_calls"], 2)
            self.assertEqual(overview["decision_log"][0]["action"], "RETRIEVE_SUPPLEMENTAL_EVIDENCE")

    def test_second_attempt_skipped_when_budget_is_spent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "source"
            source.mkdir()
            task = {"qid": "demo__pkg-1", "repo": "demo/pkg", "base_commit": "0" * 40,
                    "source_tree": str(source), "issue": "demo.md"}

            def fake_repair(task, source_tree, issue, attempt_dir, label, retrieval, feedback,
                            previous_patch, timeout, workspace=None, context_files=10):
                attempt_dir.mkdir(parents=True, exist_ok=True)
                (attempt_dir / "repair.json").write_text(json.dumps({"changed_files": ["a.py"]}))
                return {"exit_code": 0}

            def fake_eval(task, attempt_dir, label, timeout, base_tree, tree=None):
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
