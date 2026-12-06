from __future__ import annotations

import unittest

from scripts.s23.experiment import ARMS, ARM_DEFINITIONS


class ExperimentTests(unittest.TestCase):
    def test_frozen_arm_names_and_main_contrasts(self):
        self.assertEqual(ARMS, ("S23-A", "S23-B", "S23-C", "S23-D", "S23-E",
                                "S23-F", "S23-G"))
        self.assertIsNone(ARM_DEFINITIONS["S23-A"].retrieval)
        self.assertEqual(ARM_DEFINITIONS["S23-B"].retrieval, "file")
        self.assertEqual(ARM_DEFINITIONS["S23-C"].retrieval, "function")
        self.assertEqual(ARM_DEFINITIONS["S23-D"].supplemental_retrieval, "adaptive")
        self.assertEqual(ARM_DEFINITIONS["S23-E"].supplemental_retrieval, "never")
        self.assertEqual(ARM_DEFINITIONS["S23-F"].supplemental_retrieval, "fixed")
        self.assertFalse(ARM_DEFINITIONS["S23-G"].context_optimized)
