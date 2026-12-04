from __future__ import annotations

import unittest

from scripts.s23.prepare_tasks import gold_record


class PrepareTaskTests(unittest.TestCase):
    def test_gold_record_preserves_authoritative_selectors_and_hashes(self):
        metadata = {
            "instance_id": "repo__issue-1", "repo": "owner/repo", "version": "1.0",
            "base_commit": "a" * 40, "environment_setup_commit": "b" * 40,
            "patch": "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n",
            "test_patch": "diff --git a/test_a.py b/test_a.py\n",
            "FAIL_TO_PASS": '["test_a"]', "PASS_TO_PASS": '["test_b"]',
        }
        candidate = {"case_id": "repo__issue-1"}
        gold = gold_record(metadata, candidate)
        self.assertEqual(gold["fail_to_pass"], ["test_a"])
        self.assertEqual(gold["pass_to_pass"], ["test_b"])
        self.assertEqual(gold["gold_files"], ["a.py"])
        self.assertEqual(len(gold["gold_patch_sha256"]), 64)
        self.assertEqual(len(gold["metadata_instance_sha256"]), 64)


if __name__ == "__main__":
    unittest.main()
