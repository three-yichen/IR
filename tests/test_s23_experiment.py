from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from scripts.s23.experiment import ARMS, ARM_DEFINITIONS
from scripts.repair.run_stage2_3_experiment import official


class ExperimentTests(unittest.TestCase):
    def test_historical_case_uses_its_pinned_evaluation_image(self):
        task = {"qid": "historical__case-1", "historical_base_gate": "PASS",
                "source_tree": "/tmp/source", "test_spec_path": "/tmp/spec",
                "docker_image": "fb-sphinx39:latest"}
        with TemporaryDirectory() as temporary:
            out = Path(temporary)
            (out / "patch.diff").write_text("patch")
            with mock.patch("scripts.repair.run_stage2_3_experiment.run",
                            return_value={"exit_code": 0, "timed_out": False}) as execute:
                official(task, out, out, "label", 10)
        self.assertEqual(execute.call_args.kwargs["env"]["S23_EVAL_IMAGE"],
                         "fb-sphinx39:latest")

    def test_frozen_arm_names_and_main_contrasts(self):
        self.assertEqual(ARMS, ("S23-A", "S23-B", "S23-C", "S23-D", "S23-E",
                                "S23-F", "S23-G", "S23-D+"))
        self.assertIsNone(ARM_DEFINITIONS["S23-A"].retrieval)
        self.assertEqual(ARM_DEFINITIONS["S23-B"].retrieval, "file")
        self.assertEqual(ARM_DEFINITIONS["S23-C"].retrieval, "function")
        self.assertEqual(ARM_DEFINITIONS["S23-D"].supplemental_retrieval, "adaptive")
        self.assertEqual(ARM_DEFINITIONS["S23-E"].supplemental_retrieval, "never")
        self.assertEqual(ARM_DEFINITIONS["S23-F"].supplemental_retrieval, "fixed")
        self.assertFalse(ARM_DEFINITIONS["S23-G"].context_optimized)
        self.assertEqual(ARM_DEFINITIONS["S23-D+"].retrieval, "function")
        self.assertEqual(ARM_DEFINITIONS["S23-D+"].supplemental_retrieval, "selective")
