from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.s23.code_index import build_index, parse_python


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


if __name__ == "__main__":
    unittest.main()
