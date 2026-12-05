from __future__ import annotations

import unittest
from unittest import mock

from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import graph_ranking
from scripts.s23.retrieve import file_level_rank, retrieval_smoke


class RetrievalSmokeTests(unittest.TestCase):
    def test_smoke_requires_actual_prompt_delivery(self):
        result = {
            "files": [{"path": "pkg/a.py", "rank": 1}],
            "functions": [{"path": "pkg/a.py", "function_id": "fn"}],
            "context_ledger": {"delivered_keys": ["fn"]},
            "prompt": "## File + function + relationship evidence\n### pkg/a.py",
        }
        report = retrieval_smoke(result, ["pkg/a.py"])
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["evidence_injected"])

    def test_ranked_but_omitted_evidence_fails_delivery(self):
        result = {
            "files": [{"path": "pkg/a.py", "rank": 1}],
            "functions": [{"path": "pkg/a.py", "function_id": "fn"}],
            "context_ledger": {"delivered_keys": []},
            "prompt": "## File + function + relationship evidence",
        }
        report = retrieval_smoke(result, ["pkg/a.py"])
        self.assertEqual(report["status"], "FAIL")
        self.assertFalse(report["evidence_injected"])

    def test_file_ranking_does_not_rescan_candidates_for_each_path(self):
        records = [FunctionRecord(
            repo="owner/repo", commit="a" * 40, path=f"pkg/m{i}.py",
            name=f"f{i}", qualified_name=f"f{i}", kind="function", parent_class=None,
            parent_module=f"pkg.m{i}", start_line=1, end_line=2,
            signature=f"f{i}()", docstring="", code="return 1",
            calls=[], imports=[],
        ) for i in range(300)]
        with mock.patch("scripts.s23.hybrid.bm25_ranking", return_value=[]):
            result = file_level_rank(records, "missing", {})
        self.assertEqual(result, [])

    def test_graph_links_a_called_symbol_to_its_definition(self):
        caller = FunctionRecord(
            repo="owner/repo", commit="a" * 40, path="pkg/caller.py", name="caller",
            qualified_name="caller", kind="function", parent_class=None,
            parent_module="pkg.caller", start_line=1, end_line=2,
            signature="caller()", docstring="", code="return target()", calls=["target"],
        )
        target = FunctionRecord(
            repo="owner/repo", commit="a" * 40, path="pkg/target.py", name="target",
            qualified_name="target", kind="function", parent_class=None,
            parent_module="pkg.target", start_line=1, end_line=2,
            signature="target()", docstring="", code="return 1", calls=[],
        )
        scores = dict(graph_ranking([caller.function_id], [caller, target]))
        self.assertEqual(scores[target.function_id], 1.0)


if __name__ == "__main__":
    unittest.main()
