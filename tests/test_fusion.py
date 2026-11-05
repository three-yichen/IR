"""Training-free fusion rule tests."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from app.fusion import (
    FusionConfig,
    confidence_fusion,
    protected_fusion,
    rrf_fusion,
    selective_bm25_early_exit,
    selective_fusion,
)


class FusionTests(unittest.TestCase):
    def setUp(self):
        self.bm25 = [("a", 20.0), ("b", 12.0), ("c", 8.0), ("d", 2.0), ("e", 0.0)]
        self.dense = [("b", 0.9), ("a", 0.8), ("f", 0.7), ("g", 0.6), ("h", 0.5)]

    def test_protected_fusion_does_not_displace_rrf_head(self):
        base = rrf_fusion(self.bm25, self.dense).ranking
        result = protected_fusion(self.bm25, self.dense, top_k=5, protect=2)
        self.assertEqual([item[0] for item in result.ranking[:2]], [item[0] for item in base[:2]])
        self.assertLessEqual(len(result.ranking), 5)

    def test_confidence_weights_are_bounded_and_observable(self):
        config = FusionConfig(confidence_strength=0.1, confidence_lexical_gain=0.0)
        result = confidence_fusion(
            self.bm25,
            self.dense,
            {"code_identifiers": 3, "has_traceback": False},
            config=config,
        )
        self.assertGreaterEqual(result.weights["bm25"], config.confidence_min_weight)
        self.assertLessEqual(result.weights["bm25"], config.confidence_max_weight)
        self.assertAlmostEqual(sum(result.weights.values()), 1.0)
        self.assertIn("bm25_confidence", result.diagnostics)
        self.assertIn("dense_confidence", result.diagnostics)

    def test_selective_bm25_early_exit_avoids_dense(self):
        ranking = [(f"doc{i}", 100.0 - i * i) for i in range(20)]
        result = selective_bm25_early_exit(
            ranking,
            {"code_identifiers": 2, "has_traceback": False, "mentioned_paths": []},
            config=FusionConfig(selective_bm25_confidence=0.005),
        )
        self.assertIsNotNone(result)
        self.assertFalse(result.needs_dense)
        self.assertEqual(result.decision, "bm25")

    def test_selective_falls_back_to_fixed_rrf(self):
        result = selective_fusion(
            self.bm25,
            self.dense,
            {"code_identifiers": 0},
            config=FusionConfig(
                selective_bm25_confidence=0.99,
                selective_dense_confidence=0.99,
                selective_dense_margin=0.99,
            ),
        )
        self.assertEqual(result.strategy, "selective-rrf")
        self.assertTrue(result.needs_dense)

    def test_code_defaults_match_frozen_artifact(self):
        path = Path(__file__).resolve().parents[1] / "results/fusion/frozen_config.json"
        frozen = json.loads(path.read_text())
        self.assertEqual(FusionConfig().to_dict(), frozen)


if __name__ == "__main__":
    unittest.main()
