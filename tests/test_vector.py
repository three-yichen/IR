import unittest

from ir_tool.vector import cosine_similarity, reciprocal_rank_fusion, vector_scores


class VectorTest(unittest.TestCase):
    def test_cosine_similarity(self):
        self.assertAlmostEqual(cosine_similarity([1, 0], [1, 0]), 1.0)
        self.assertAlmostEqual(cosine_similarity([1, 0], [0, 1]), 0.0)

    def test_vector_scores_rank_similar_document(self):
        scores = vector_scores([1, 0], {"a": [1, 0], "b": [0, 1]})
        self.assertGreater(scores["a"], scores["b"])

    def test_reciprocal_rank_fusion_prefers_consensus(self):
        ranking = reciprocal_rank_fusion(["a", "b"], ["b", "a"])
        self.assertEqual({item[0] for item in ranking}, {"a", "b"})
        self.assertAlmostEqual(ranking[0][1], ranking[1][1])


if __name__ == "__main__":
    unittest.main()
