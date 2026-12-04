from __future__ import annotations

import unittest

from scripts.s23.official_gate import marker_diagnostics


class OfficialGateTests(unittest.TestCase):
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
