"""Focused tests for the SQLite FTS5 BM25 direction and the script's query helpers."""

import importlib.util
import sqlite3
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_swebench_fts5.py"
SPEC = importlib.util.spec_from_file_location("run_swebench_fts5", SCRIPT)
fts5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fts5)


def build_memory_index(rows):
    connection = sqlite3.connect(":memory:")
    connection.execute(
        "CREATE VIRTUAL TABLE documents_fts USING fts5(doc_id UNINDEXED, title, text, "
        "tokenize='unicode61 remove_diacritics 2 tokenchars ''_''')"
    )
    connection.executemany(
        "INSERT INTO documents_fts(doc_id, title, text) VALUES (?, ?, ?)", rows
    )
    return connection


class Fts5Bm25DirectionTest(unittest.TestCase):
    def setUp(self):
        filler = " ".join(f"filler{i}" for i in range(200))
        self.connection = build_memory_index(
            [
                ("doc_a", "a.py", "timeout timeout timeout retry"),
                ("doc_b", "b.py", f"timeout retry {filler}"),
                ("doc_c", "c.py", "template rendering only"),
            ]
        )
        self.match = fts5.fts_query("timeout retry")

    def tearDown(self):
        self.connection.close()

    def scores(self):
        return self.connection.execute(
            "SELECT doc_id, bm25(documents_fts, 0.0, 1.0, 1.0) AS score FROM documents_fts "
            "WHERE documents_fts MATCH ? ORDER BY score ASC",
            (self.match,),
        ).fetchall()

    def test_bm25_scores_are_negative(self):
        self.assertTrue(all(score <= 0.0 for _, score in self.scores()))

    def test_ascending_order_puts_strongest_match_first(self):
        ranked = self.scores()
        self.assertEqual(ranked[0][0], "doc_a")
        self.assertLess(ranked[0][1], ranked[1][1])
        self.assertEqual({row[0] for row in ranked}, {"doc_a", "doc_b"})

    def test_descending_order_would_invert_relevance(self):
        descending = self.connection.execute(
            "SELECT doc_id, bm25(documents_fts, 0.0, 1.0, 1.0) AS score FROM documents_fts "
            "WHERE documents_fts MATCH ? ORDER BY score DESC LIMIT 1",
            (self.match,),
        ).fetchone()
        self.assertEqual(descending[0], "doc_b")

    def test_unmatched_document_is_not_returned(self):
        self.assertNotIn("doc_c", [row[0] for row in self.scores()])

    def test_tie_breaks_by_doc_id(self):
        connection = build_memory_index(
            [("doc_z", "z.py", "alpha beta"), ("doc_m", "m.py", "alpha beta")]
        )
        try:
            ranked = connection.execute(
                "SELECT doc_id FROM documents_fts WHERE documents_fts MATCH ? "
                "ORDER BY bm25(documents_fts, 0.0, 1.0, 1.0) ASC, doc_id ASC",
                (fts5.fts_query("alpha"),),
            ).fetchall()
        finally:
            connection.close()
        self.assertEqual([row[0] for row in ranked], ["doc_m", "doc_z"])


class QueryHelperTest(unittest.TestCase):
    def test_fts_query_quotes_literal_identifiers(self):
        self.assertEqual(fts5.fts_query("Float Value"), '"float" OR "value"')

    def test_fts_query_deduplicates_terms(self):
        self.assertEqual(fts5.fts_query("retry retry RETRY"), '"retry"')

    def test_fts_query_handles_issue_punctuation(self):
        expression = fts5.fts_query("TypeError: 'NoneType' object-is not subscriptable")
        self.assertNotIn(":", expression)
        self.assertIn('"typeerror"', expression)
        self.assertIn('"nonetype"', expression)

    def test_metrics_use_binary_file_relevance(self):
        self.assertAlmostEqual(fts5.recall_at_k(["a", "b"], {"b", "c"}, 2), 0.5)
        self.assertAlmostEqual(fts5.ndcg_at_k(["b", "x"], {"b"}, 2), 1.0)


if __name__ == "__main__":
    unittest.main()
