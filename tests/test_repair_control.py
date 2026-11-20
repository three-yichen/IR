from __future__ import annotations

import unittest
import tempfile
from pathlib import Path

from scripts.repair.attribution import (
    ENVIRONMENT_ERROR,
    PATCH_ERROR,
    RETRIEVAL_GAP,
    UNKNOWN,
    classify,
)
from scripts.repair.control import DIAGNOSE, RETRIEVE, REVISE, STOP, decide_fixed, decide_selective
from scripts.repair.run_experiment import merge_retrievals
from scripts.feedback.repair import changed_paths_from_events, prompt


class AttributionTests(unittest.TestCase):
    def test_selective_policy_accepts_dict_attribution(self):
        decision = decide_selective(
            {"category": RETRIEVAL_GAP, "confidence": 0.6, "evidence": ["x"],
             "suggested_action": "retrieve"},
            completed_attempts=1,
            supplemental_retrievals=0,
        )
        self.assertEqual(decision.action, RETRIEVE)
        self.assertTrue(decision.should_retrieve)

    def test_environment_failure_is_not_reported_as_search_gap(self):
        result = classify(
            {"exception_types": ["ModuleNotFoundError"], "messages": ["No module named 'pytest'"],
             "traceback_files": [], "failing_tests": ["tests/test_x.py::test_y"]},
            changed_files=["pkg/x.py"], patch_bytes=20,
        )
        self.assertEqual(result.category, ENVIRONMENT_ERROR)
        self.assertFalse(decide_selective(result, 1, 0).should_retrieve)

    def test_traceback_outside_evidence_is_retrieval_gap(self):
        result = classify(
            {"exception_types": ["NameError"], "messages": ["NameError: helper is not defined"],
             "traceback_files": ["pkg/missing.py"], "failing_tests": ["test_case"]},
            changed_files=["pkg/other.py"], evidence_files=["pkg/other.py"], patch_bytes=50,
        )
        self.assertEqual(result.category, RETRIEVAL_GAP)
        self.assertEqual(decide_selective(result, 1, 0).action, RETRIEVE)

    def test_failure_in_changed_file_is_patch_error(self):
        result = classify(
            {"exception_types": ["AssertionError"], "messages": ["expected 2, got 1"],
             "traceback_files": ["pkg/x.py"], "failing_tests": ["test_case"]},
            changed_files=["pkg/x.py"], evidence_files=["pkg/x.py"], patch_bytes=70,
        )
        self.assertEqual(result.category, PATCH_ERROR)
        self.assertEqual(decide_selective(result, 1, 0).action, REVISE)

    def test_patch_trace_takes_precedence_over_unseen_library_frames(self):
        result = classify(
            {"exception_types": ["ValueError"], "messages": ["bad branch selection"],
             "traceback_files": ["pkg/changed.py", "vendor/library.py"],
             "failing_tests": ["test_case"]},
            changed_files=["pkg/changed.py"], evidence_files=["pkg/changed.py"], patch_bytes=70,
        )
        self.assertEqual(result.category, PATCH_ERROR)

    def test_empty_evidence_stays_unknown(self):
        result = classify({}, changed_files=[], evidence_files=[], patch_bytes=0)
        self.assertEqual(result.category, UNKNOWN)

    def test_budgets_terminate_the_state_machine(self):
        result = classify({"failing_tests": ["x"]}, patch_bytes=0)
        self.assertEqual(decide_selective(result, 2, 1).action, STOP)
        self.assertFalse(decide_fixed(2, 1).should_retrieve)
        self.assertEqual(decide_selective(
            classify({"messages": ["docker: Error response from daemon: boom"]}), 1, 0
        ).action, DIAGNOSE)

    def test_supplemental_evidence_is_deduplicated(self):
        first = {"ranked": [{"rank": 1, "path": "pkg/a.py", "score": 1, "snippet": "a"}],
                 "ranked_paths": ["pkg/a.py"], "expanded": [], "expanded_paths": []}
        second = {"label": "a2", "ranked": [
            {"rank": 1, "path": "pkg/a.py", "score": 2, "snippet": "a"},
            {"rank": 2, "path": "pkg/b.py", "score": 1, "snippet": "b"},
        ], "ranked_paths": ["pkg/a.py", "pkg/b.py"], "expanded": [], "expanded_paths": []}
        merged = merge_retrievals(first, second)
        self.assertEqual(merged["ranked_paths"], ["pkg/a.py", "pkg/b.py"])
        self.assertEqual(merged["added_supplemental_paths"], ["pkg/b.py"])

    def test_native_prompt_preserves_codex_search_and_hides_ir_context(self):
        text = prompt("bug", "", None, evidence_mode="native")
        self.assertIn("normal repository search", text)
        self.assertNotIn("Retrieved candidate files", text)

    def test_patch_paths_come_from_structured_file_change_events(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            (workspace / "pkg").mkdir()
            (workspace / "pkg/mod.py").write_text("x = 1\n")
            events = workspace / "events.jsonl"
            events.write_text(
                '{"type":"item.completed","item":{"type":"file_change","changes":['
                '{"path":"' + str(workspace / "pkg/mod.py").replace(chr(92), chr(92) * 2) + '"}]}}\n'
            )
            self.assertEqual(changed_paths_from_events(events, workspace), ["pkg/mod.py"])


if __name__ == "__main__":
    unittest.main()

