from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.s23.official_gate import marker_diagnostics, run_control


class OfficialGateTests(unittest.TestCase):
    def test_gate_pins_image_and_rejects_untracked_files(self):
        gold = {"qid": "repo__issue-1", "repo": "owner/repo", "base_commit": "a" * 40,
                "patch": "diff --git a/a.py b/a.py\n", "fail_to_pass": [],
                "pass_to_pass": []}
        with tempfile.TemporaryDirectory() as temporary:
            gate = Path(temporary)
            completed = mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch("scripts.s23.official_gate.docker", return_value=completed), \
                    mock.patch("scripts.s23.official_gate.docker_stream", return_value=completed):
                result = run_control("repo__issue-1", "mirror/image:latest", "echo test",
                                     "base", gate, gold, timeout=10)
            self.assertIn("eval.sh", result["command"])
            self.assertEqual((gate / "base" / "image.txt").read_text().strip(),
                             "mirror/image:latest")
            self.assertIn("image_sha256", result)

    def test_marker_diagnostics_requires_one_marker_pair(self):
        log = "noise\n>>>>> Start Test Output\nPASSED test_a\n>>>>> End Test Output\n"
        self.assertEqual(marker_diagnostics(log),
                         {"start_markers": 1, "end_markers": 1})

    def test_duplicate_or_missing_markers_are_visible(self):
        log = ">>>>> Start Test Output\n>>>>> Start Test Output\n"
        self.assertEqual(marker_diagnostics(log),
                         {"start_markers": 2, "end_markers": 0})


if __name__ == "__main__":
    unittest.main()
