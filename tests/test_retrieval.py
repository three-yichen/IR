import unittest

from ir_tool.retrieval import rank_documents


class RetrievalTest(unittest.TestCase):
    def test_exact_terms_rank_matching_document_first(self):
        documents = {"a.py": "timeout retry", "b.py": "template rendering"}
        self.assertEqual(rank_documents("timeout", documents)[0][0], "a.py")


if __name__ == "__main__":
    unittest.main()
