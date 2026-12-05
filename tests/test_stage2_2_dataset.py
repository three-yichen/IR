import csv
import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class Stage22DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(
            (ROOT / "datasets/stage2_2/dataset_manifest.json").read_text(encoding="utf-8")
        )

    def test_frozen_counts_and_disjoint_split(self):
        cases = self.manifest["cases"]
        development = {case["case_id"] for case in cases
                        if case["group"] in {"development", "development_history"}}
        final = {case["case_id"] for case in cases if case["group"] == "final_test"}
        self.assertEqual((len(development), len(final)), (22, 5))
        self.assertEqual(len(development | final), 27)
        self.assertFalse(development & final)
        self.assertEqual(sum(case["group"] == "development" for case in cases), 13)
        self.assertEqual(sum(case["group"] == "development_history" for case in cases), 9)

    def test_manifest_group_views_match_total(self):
        development = json.loads(
            (ROOT / "datasets/stage2_2/development/manifest.json").read_text(encoding="utf-8")
        )
        final = json.loads(
            (ROOT / "datasets/stage2_2/final_test/manifest.json").read_text(encoding="utf-8")
        )
        self.assertEqual(len(development["cases"]), 22)
        self.assertEqual(len(final["cases"]), 5)
        self.assertEqual({case["case_id"] for case in development["cases"]}
                         | {case["case_id"] for case in final["cases"]},
                         {case["case_id"] for case in self.manifest["cases"]})

    def test_every_case_has_traceable_gate_and_selectors(self):
        for case in self.manifest["cases"]:
            self.assertTrue(case["gold_patch_sha256"])
            self.assertTrue(case["test_patch_sha256"])
            self.assertGreaterEqual(case["f2p_count"], 1)
            self.assertGreaterEqual(case["p2p_count"], 0)
            if case["verification_basis"] == "official_swebench_harness":
                self.assertEqual((case["official_base_gate"], case["official_gold_gate"]),
                                 ("PASS", "PASS"))
            else:
                self.assertEqual(case["verification_basis"], "historical_task_gate")
                self.assertEqual((case["historical_base_gate"], case["historical_gold_gate"]),
                                 ("PASS", "PASS"))

    def test_historical_results_are_preserved_separately(self):
        historical = [case for case in self.manifest["cases"]
                      if case["group"] == "development_history"]
        self.assertEqual(len(historical), 9)
        self.assertTrue(all(case["legacy_results"] for case in historical))
        self.assertTrue(all(case["case_status"] == "ADMITTED_HISTORY" for case in historical))

    def test_cleanup_manifest_has_exact_paths_and_honest_size_status(self):
        with (ROOT / "results/repair/stage2_2_cleanup_manifest.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = list(csv.DictReader(handle))
        case_assets = [row for row in rows if row["kind"] == "case_asset"]
        self.assertEqual(len(case_assets), 81)
        self.assertEqual(len({row["path"] for row in case_assets}), 81)
        self.assertTrue(all(row["status"] == "done" for row in rows))
        self.assertFalse(any("<case_id>" in row["path"] for row in rows))
        self.assertTrue(all(
            row["size_bytes"] == ""
            and row["size_measurement"] == "not_captured_before_deletion"
            for row in case_assets
        ))


if __name__ == "__main__":
    unittest.main()
