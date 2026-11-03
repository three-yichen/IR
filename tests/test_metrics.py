import unittest

from ir_tool.metrics import mean_reciprocal_rank, ndcg_at_k, recall_at_k


class MetricsTest(unittest.TestCase):
    def test_recall_at_k_supports_multiple_relevant_documents(self):
        self.assertAlmostEqual(recall_at_k(["b", "a", "c"], {"a", "c"}, 2), 0.5)

    def test_mrr_uses_first_relevant_rank(self):
        self.assertAlmostEqual(mean_reciprocal_rank([["x", "gold"]], {"gold"}), 0.5)

    def test_ndcg_binary_relevance(self):
        self.assertAlmostEqual(ndcg_at_k(["gold", "noise"], {"gold"}, 2), 1.0)


if __name__ == "__main__":
    unittest.main()
