"""Unit tests for evidence routing, snippets, graph expansion and search payloads."""

from __future__ import annotations

import unittest
from unittest import mock

import networkx as nx
import numpy as np

from app import evidence
from app.graph import expand_files
from app.search import METHODS, run
from app.text import BM25, snippet, tokenize


class EvidenceTests(unittest.TestCase):
    def test_generic_backticks_are_not_code_symbols(self):
        text = "The " + chr(96) + "column" + chr(96) + " is copied and the " + chr(96) + "value" + chr(96) + " is lost."
        ev = evidence.extract(text)
        self.assertEqual(ev.backticked_identifiers, 2)
        self.assertEqual(ev.code_identifiers, 0)
        self.assertEqual(evidence.route(ev).rule, "R3")

    def test_lexical_route_needs_strong_symbols(self):
        text = "Traceback in Quantity.__array_ufunc__() with NotImplemented and astropy.units.Quantity."
        ev = evidence.extract(text)
        self.assertFalse(ev.has_traceback)
        routing = evidence.route(ev)
        self.assertEqual(routing.rule, "R3")
        text2 = "Traceback (most recent call last): " + chr(96) + "Quantity.__array_ufunc__()" + chr(96)
        ev2 = evidence.extract(text2)
        routing2 = evidence.route(ev2)
        self.assertEqual(routing2.rule, "R1")
        self.assertEqual((routing2.w_bm25, routing2.w_dense), (0.7, 0.3))

    def test_semantic_route_for_long_anchor_free_issue(self):
        text = " ".join(["behaviour"] * 320)
        ev = evidence.extract(text)
        routing = evidence.route(ev)
        self.assertEqual(routing.rule, "R2")
        self.assertEqual((routing.w_bm25, routing.w_dense), (0.3, 0.7))

    def test_dense_fallback(self):
        ev = evidence.extract("The behaviour changes when selecting a column.")
        routing = evidence.route(ev, dense_available=False)
        self.assertEqual(routing.strategy, "lexical-fallback")
        self.assertEqual(routing.w_dense, 0.0)


class SnippetTests(unittest.TestCase):
    def test_snippet_finds_matching_window(self):
        text = "\n".join(["padding"] * 50 + ["def parse_column(value):", "    return transform(value)"] + ["tail"] * 50)
        out = snippet(text, tokenize("parse column transform"))
        self.assertIn("parse_column", out["text"])
        self.assertGreater(out["start_line"], 20)


class GraphTests(unittest.TestCase):
    def setUp(self):
        graph = nx.MultiDiGraph()
        graph.add_node("a.py:func_a", type="function")
        graph.add_node("a.py:Cls", type="class")
        graph.add_node("b.py:func_b", type="function")
        graph.add_node("tests/test_a.py:test_x", type="function")
        graph.add_edge("a.py:func_a", "b.py:func_b", type="invokes", key=0)
        graph.add_edge("b.py:func_b", "tests/test_a.py:test_x", type="imports", key=0)
        self.graph = graph

    def test_expansion_reports_relation_and_filters_tests(self):
        out = expand_files(self.graph, ["a.py"], hops=1, max_results=10)
        paths = [item["path"] for item in out]
        self.assertIn("b.py", paths)
        self.assertEqual(out[0]["seed"], "a.py")
        self.assertEqual(out[0]["via"], "invokes")
        self.assertIn("a.py", out[0]["relation"])
        self.assertNotIn("tests/test_a.py", paths)


class FakeIndex:
    repo = "demo/repo"
    commit = "abc12345"
    full_commit = "abc12345" + "0" * 32
    files = ["docs.py", "parser.py", "writer.py"]
    scope = "version"
    bm25_build_seconds = 0.01
    graph = None
    graph_load_seconds = 0.0

    def __init__(self):
        self._bm25 = BM25([tokenize("unused"), tokenize("parse column"), tokenize("write file")])

    @property
    def bm25(self):
        return self._bm25

    def dense_rows(self):
        return np.asarray([0, 1, 2], dtype=np.int64), [0, 1, 2]

    def read(self, path):
        return {
            "docs.py": "documentation only\n",
            "parser.py": "def parse_column(value):\n    return value\n",
            "writer.py": "def write_file(path):\n    pass\n",
        }[path]

    def coverage(self):
        return {"graph_nodes": 0, "warnings": []}


class SearchPayloadTests(unittest.TestCase):
    def test_bm25_payload_has_ranked_snippet_and_policy(self):
        result = run(FakeIndex(), "parse column", method="bm25", top_k=2, expand=False)
        self.assertEqual(result["method"], "bm25")
        self.assertEqual(len(result["ranked"]), 2)
        self.assertEqual(result["ranked"][0]["path"], "parser.py")
        self.assertTrue(result["ranked"][0]["snippet"])
        self.assertEqual(result["strategy"]["routing"]["rule"], "fixed")
        self.assertIn("total_ms", result["timing"])
        self.assertEqual(result["scope"]["scope"], "version")

    def test_every_method_returns_the_same_payload_contract(self):
        class FakeStore:
            available = True
            matrix = np.asarray(
                [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], dtype=np.float32
            )

            @classmethod
            def get(cls):
                return cls()

        class FakeEncoder:
            @classmethod
            def is_loaded(cls):
                return True

            @classmethod
            def encode_query(cls, text):
                return np.asarray([1.0, 0.0, 0.0], dtype=np.float32)

        required = {
            "query",
            "method",
            "method_label",
            "layout",
            "scope",
            "strategy",
            "ranked",
            "expanded",
            "coverage",
            "timing",
            "cost",
        }
        with mock.patch("app.search.DenseStore", FakeStore), mock.patch(
            "app.search.Encoder", FakeEncoder
        ):
            for method in METHODS:
                with self.subTest(method=method):
                    result = run(FakeIndex(), "parse column", method=method, top_k=2, expand=False)
                    self.assertLessEqual(required, set(result))
                    self.assertEqual(result["method"], method)
                    self.assertEqual(len(result["ranked"]), 2)
                    self.assertEqual(result["ranked"][0]["path"], "parser.py")
                    for item in result["ranked"]:
                        self.assertIn("snippet", item)
                        self.assertIn("evidence", item)
                    self.assertIn("w_bm25", result["strategy"]["routing"])
                    self.assertIn("w_dense", result["strategy"]["routing"])


if __name__ == "__main__":
    unittest.main()

