from __future__ import annotations

import unittest

from scripts.s23.summarize_stage3 import classify, official_infrastructure_failure


class Stage3SummaryTests(unittest.TestCase):
    def test_official_pass_is_not_a_full_case_pass(self):
        row = {"source_exact": True, "function_index": True, "graph_sha256": "x",
               "dense_ok": False, "official_ok": True,
               "gold_localization_ok": True, "retrieval_ok": True,
               "base_status": "PASS", "gold_status": "PASS", "infrastructure": ""}
        status, reason = classify(row)
        self.assertEqual(status, "NEEDS_REVIEW")
        self.assertIn("dense_ok", reason)

    def test_all_required_gates_are_required_for_pass(self):
        row = {"source_exact": True, "function_index": True, "graph_sha256": "x",
               "dense_ok": True, "official_ok": True,
               "gold_localization_ok": True, "retrieval_ok": True,
               "base_status": "PASS", "gold_status": "PASS", "infrastructure": ""}
        self.assertEqual(classify(row), ("PASS", ""))

    def test_patch_apply_failure_is_infrastructure(self):
        official = {"base": {"report": {}},
                    "gold": {"report": {"patch_successfully_applied": False}}}
        self.assertIn("patch application failed", official_infrastructure_failure(official))


if __name__ == "__main__":
    unittest.main()
