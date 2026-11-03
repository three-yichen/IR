"""Tests for the retrieval metrics, including multi-gold and edge cases."""

import itertools
import math
import unittest

from ir_tool.evaluation import (
    evaluate_ranked,
    first_relevant_rank,
    hit_at_k,
    mrr_at_k,
    ndcg_at_k,
    recall_at_k,
)


def reference_metrics(ranked, relevant, k, gains=None):
    """Deliberately naive re-implementation used to cross-check the module."""
    relevant = set(relevant)
    gains = dict(gains or {})
    top = list(ranked)[:k]
    hit = [doc for doc in top if doc in relevant]
    recall = len(hit) / len(relevant) if relevant else 0.0
    hit_flag = 1.0 if hit else 0.0
    first = None
    for position, doc in enumerate(top, start=1):
        if doc in relevant:
            first = position
            break
    mrr = 1.0 / first if first else 0.0
    dcg = 0.0
    for position, doc in enumerate(top, start=1):
        if doc in relevant:
            dcg += gains.get(doc, 1.0) / math.log2(position + 1)
    ideal = sorted((gains.get(doc, 1.0) for doc in relevant), reverse=True)[:k]
    idcg = sum(gain / math.log2(position + 1) for position, gain in enumerate(ideal, start=1))
    ndcg = dcg / idcg if idcg else 0.0
    return recall, hit_flag, mrr, ndcg


class MultiGoldTest(unittest.TestCase):
    def test_three_gold_documents_two_retrieved(self):
        ranked = ["g1", "noise", "g2", "noise2"]
        relevant = ["g1", "g2", "g3"]
        self.assertAlmostEqual(recall_at_k(ranked, relevant, 4), 2 / 3)
        self.assertAlmostEqual(hit_at_k(ranked, relevant, 4), 1.0)
        self.assertAlmostEqual(mrr_at_k(ranked, relevant, 4), 1.0)
        dcg = 1.0 + 1.0 / math.log2(4)
        idcg = 1.0 + 1.0 / math.log2(3) + 1.0 / math.log2(4)
        self.assertAlmostEqual(ndcg_at_k(ranked, relevant, 4), dcg / idcg)

    def test_recall_denominator_is_total_gold_count(self):
        ranked = ["noise", "g1"]
        relevant = ["g1", "g2", "g3"]
        self.assertAlmostEqual(recall_at_k(ranked, relevant, 2), 1 / 3)

    def test_ndcg_ideal_uses_all_gold_documents(self):
        # Three gold files, one retrieved at rank 2; IDCG@5 must assume three hits.
        ranked = ["noise", "g1"]
        relevant = ["g1", "g2", "g3"]
        dcg = 1.0 / math.log2(3)
        idcg = 1.0 + 1.0 / math.log2(3) + 1.0 / math.log2(4)
        self.assertAlmostEqual(ndcg_at_k(ranked, relevant, 5), dcg / idcg)

    def test_duplicate_gold_ids_are_counted_once(self):
        self.assertAlmostEqual(recall_at_k(["a"], ["a", "a"], 1), 1.0)

    def test_graded_gains_widen_the_ideal(self):
        self.assertAlmostEqual(ndcg_at_k(["x", "a"], ["a"], 2, {"a": 2.0}), 2.0 / math.log2(3) / 2.0)


class EdgeCaseTest(unittest.TestCase):
    def test_empty_relevant_set_returns_zero(self):
        self.assertEqual(recall_at_k(["a"], [], 10), 0.0)
        self.assertEqual(hit_at_k(["a"], [], 10), 0.0)
        self.assertEqual(mrr_at_k(["a"], [], 10), 0.0)
        self.assertEqual(ndcg_at_k(["a"], [], 10), 0.0)

    def test_k_larger_than_ranking(self):
        self.assertEqual(recall_at_k(["a"], ["a"], 10), 1.0)
        self.assertEqual(hit_at_k(["a"], ["a"], 10), 1.0)

    def test_relevant_below_k_is_not_credited(self):
        ranked = [f"d{i}" for i in range(10)] + ["gold"]
        self.assertEqual(mrr_at_k(ranked, ["gold"], 10), 0.0)
        self.assertEqual(recall_at_k(ranked, ["gold"], 10), 0.0)
        self.assertEqual(mrr_at_k(ranked, ["gold"], 11), 1 / 11)

    def test_first_relevant_rank(self):
        self.assertIsNone(first_relevant_rank(["a", "b"], ["c"]))
        self.assertEqual(first_relevant_rank(["a", "b"], ["b"]), 2)

    def test_evaluate_ranked_reports_all_families(self):
        metrics = evaluate_ranked(["g", "x"], ["g"], (1, 5))
        self.assertEqual(
            set(metrics),
            {
                "recall_at_1",
                "hit_at_1",
                "mrr_at_1",
                "ndcg_at_1",
                "recall_at_5",
                "hit_at_5",
                "mrr_at_5",
                "ndcg_at_5",
            },
        )


class ReferenceCrossCheckTest(unittest.TestCase):
    def test_module_matches_naive_reference_on_all_small_cases(self):
        docs = ["a", "b", "c", "d"]
        relevant_sets = [{"a"}, {"a", "c"}, {"a", "b", "d"}, {"c", "d"}]
        for ranked in itertools.permutations(docs, 4):
            for relevant in relevant_sets:
                for k in (1, 2, 3, 4):
                    expected = reference_metrics(list(ranked), relevant, k)
                    self.assertAlmostEqual(recall_at_k(list(ranked), list(relevant), k), expected[0])
                    self.assertAlmostEqual(hit_at_k(list(ranked), list(relevant), k), expected[1])
                    self.assertAlmostEqual(mrr_at_k(list(ranked), list(relevant), k), expected[2])
                    self.assertAlmostEqual(ndcg_at_k(list(ranked), list(relevant), k), expected[3])


if __name__ == "__main__":
    unittest.main()
