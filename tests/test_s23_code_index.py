from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.s23.code_index import build_graph, build_index, parse_python, write_index


SOURCE = '''import os

class Runner:
    """A runner."""
    def execute(self, value):
        def helper(x):
            return validate(x)
        return helper(value)

def validate(value):
    return value + 1
'''


class CodeIndexTests(unittest.TestCase):
    def test_extracts_methods_nested_functions_and_calls(self):
        records, failure = parse_python(SOURCE, repo="r", commit="c", path="pkg/a.py",
                                        imports=["os"])
        self.assertIsNone(failure)
        by_name = {row.qualified_name: row for row in records}
        self.assertEqual(by_name["Runner.execute"].kind, "method")
        self.assertEqual(by_name["Runner.execute.helper"].kind, "nested_function")
        self.assertEqual(by_name["validate"].kind, "function")
        self.assertIn("validate", by_name["Runner.execute.helper"].calls)
        self.assertEqual(by_name["Runner.execute"].start_line, 5)

    def test_parse_failure_keeps_file_fallback_and_graph(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text(SOURCE)
            (root / "broken.py").write_text("def nope(:\n")
            records, manifest = build_index(root, repo="r", commit="c")
        self.assertEqual(len(records), 4)
        self.assertEqual(manifest["parse_failures"][0]["path"], "broken.py")
        self.assertGreater(manifest["graph_edges"], 0)
        self.assertEqual(len(manifest["index_sha256"]), 64)

    def test_written_graph_is_loadable_and_hashed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            root.mkdir()
            (root / "a.py").write_text(SOURCE)
            output = Path(tmp) / "index"
            manifest = write_index(root, output, repo="r", commit="c")
            self.assertTrue((output / "graph.pkl").exists())
            self.assertEqual(len(manifest["graph_sha256"]), 64)

    def test_graph_nodes_do_not_conflate_same_class_name_across_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text("class Same:\n    def one(self):\n        pass\n")
            (root / "b.py").write_text("class Same:\n    def two(self):\n        pass\n")
            records, manifest = build_index(root, repo="r", commit="c")
            graph = build_graph(records)
        same_nodes = [node for node, data in graph.nodes(data=True)
                      if data.get("type") == "class" and data.get("qualified_name") == "Same"
                      and node.endswith(":a.py:Same") or node.endswith(":b.py:Same")]
        self.assertEqual(len(same_nodes), 2)
        self.assertEqual(manifest["graph_nodes"], len(graph))


if __name__ == "__main__":
    unittest.main()
