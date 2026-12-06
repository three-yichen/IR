from __future__ import annotations

import unittest
from unittest import mock
from tempfile import TemporaryDirectory
from pathlib import Path
import json

import numpy as np

from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import EvidenceRecord
from scripts.s23.render import estimate_tokens, render_evidence, render_repair_prompt
from scripts.s23.stage2_3_retrieval import dense_scores, file_evidence, primary_function_keys


def evidence(name: str, score: float, code: str) -> EvidenceRecord:
    return EvidenceRecord(path="pkg/a.py", function_id=f"r@c:pkg/a.py:{name}",
                          qualified_name=name, parent_class=None, parent_module="pkg.a",
                          start_line=1, end_line=3, signature=f"def {name}()",
                          snippet=code, relations=["calls helper"],
                          rationale=["symbol match"], signals={"bm25": 1.0},
                          ranks={"bm25": 1}, final_score=score)


class RenderTests(unittest.TestCase):
    def test_missing_version_dense_rows_degrade_to_lexical(self):
        with TemporaryDirectory() as temporary:
            dense = Path(temporary)
            (dense / "docs_ids.json").write_text(json.dumps({"ids": [
                "owner/repo:different:pkg/a.py"]}))
            np.save(dense / "docs_seq256_path1.npy", np.ones((1, 4), dtype=np.float32))
            scores, status = dense_scores(
                {"case_id": "case", "base_commit": "a" * 40,
                 "dense_path": str(dense)}, np.ones(4, dtype=np.float32))
        self.assertEqual(scores, {})
        self.assertEqual(status, "no_version_scoped_dense_rows")

    def test_file_arm_excludes_tests_and_delivers_implementation_head(self):
        def record(path: str, name: str, code: str) -> FunctionRecord:
            return FunctionRecord(
                repo="owner/repo", commit="a" * 40, path=path, name=name,
                qualified_name=name, kind="function", parent_class=None,
                parent_module=path.removesuffix(".py").replace("/", "."),
                start_line=1, end_line=2, signature=f"def {name}():",
                docstring="", code=code, calls=[], imports=[],
            )

        implementation = record(
            "pkg/target.py", "target", "def target(): return expected_value")
        test = record(
            "tests/test_target.py", "test_target",
            "def test_target(): target()  # " + "fixture " * 2000)
        text, ledger, ranked = file_evidence(
            [test, implementation], "target expected_value",
            dense={test.path: 100.0, implementation.path: 0.1}, budget=1500)
        self.assertEqual(ranked[0][0], implementation.path)
        self.assertIn("### pkg/target.py", text)
        self.assertNotIn("tests/test_target.py", text)
        self.assertIn(f"file:{implementation.path}", ledger.delivered_keys)

    def test_path_only_head_enters_file_frontier(self):
        records = [FunctionRecord(
            repo="owner/repo", commit="a" * 40, path=f"pkg/f{index}.py",
            name=f"f{index}", qualified_name=f"f{index}", kind="function",
            parent_class=None, parent_module=f"pkg.f{index}", start_line=1,
            end_line=2, signature=f"def f{index}():", docstring="",
            code="return 1", calls=[], imports=[],
        ) for index in range(60)]
        dense = {record.path: 60.0 - index for index, record in enumerate(records)}
        with mock.patch(
                "scripts.s23.stage2_3_retrieval.bm25_ranking", return_value=[]), \
                mock.patch(
                    "scripts.s23.stage2_3_retrieval.path_ranking",
                    return_value=[("pkg/f59.py", 1.0)]):
            _text, _ledger, ranked = file_evidence(
                records, "needle", dense=dense, budget=1500)
        self.assertEqual(ranked[0][0], "pkg/f59.py")
        self.assertGreater(ranked[0][1], 0.0)

    def test_file_arm_compacts_snippets_to_reach_fifth_candidate(self):
        records = [FunctionRecord(
            repo="owner/repo", commit="a" * 40, path=f"pkg/f{index}.py",
            name=f"f{index}", qualified_name=f"f{index}", kind="function",
            parent_class=None, parent_module=f"pkg.f{index}", start_line=1,
            end_line=100, signature=f"def f{index}():", docstring="",
            code="value = 1\n" * 200, calls=[], imports=[],
        ) for index in range(5)]
        dense = {record.path: 10.0 - index for index, record in enumerate(records)}
        text, ledger, _ranked = file_evidence(
            records, "unmatched", dense=dense, budget=5000)
        self.assertIn("### pkg/f4.py", text)
        self.assertIn("file:pkg/f4.py", ledger.delivered_keys)

    def test_dedup_and_budget_are_recorded(self):
        rows = [evidence("first", 1.0, "x = 1\n" * 100),
                evidence("second", .5, "y = 2\n"),
                evidence("first", .1, "duplicate")]
        text, ledger = render_evidence(rows, budget=1000, attempt=1)
        self.assertIn("first", text)
        self.assertEqual(len(ledger.duplicate_keys), 1)
        self.assertLessEqual(ledger.estimated_tokens, 1000)
        self.assertGreater(ledger.estimated_tokens, 0)

    def test_later_round_prefers_new_evidence(self):
        old = evidence("old", 2.0, "old()")
        new = evidence("new", 1.0, "new()")
        text, ledger = render_evidence([old, new], budget=100, attempt=2,
                                       prior_delivered={old.function_id})
        self.assertIn("new", text)
        self.assertEqual(ledger.items[0].source, "new")

    def test_prompt_contains_joint_evidence(self):
        text = render_repair_prompt("bug", "### a.py\n- Function: `foo`", None)
        self.assertIn("File + function + relationship evidence", text)
        self.assertIn("Function: `foo`", text)
        self.assertGreater(estimate_tokens(text), 0)

    def test_snippet_budget_keeps_identity_for_more_primary_functions(self):
        rows = [evidence(f"fn{index}", 10 - index, "value = 1\n" * 300)
                for index in range(8)]
        for index, row in enumerate(rows):
            row.path = f"pkg/{index}.py"
        keys = primary_function_keys(rows)
        _text, ledger = render_evidence(
            rows, budget=1000, attempt=1, mandatory_keys=keys, snippet_chars=200)
        self.assertGreaterEqual(len(ledger.delivered_keys), 6)

    def test_primary_function_is_pinned_and_still_counts_against_budget(self):
        first = evidence("first", 2.0, "first()")
        weak_same_file = evidence("weak", .1, "weak()")
        other = evidence("other", 100.0, "other()")
        other.path = "pkg/z.py"
        keys = primary_function_keys([weak_same_file, other, first])
        self.assertEqual(keys, {first.function_id, other.function_id})
        text, ledger = render_evidence(
            [weak_same_file, other, first], budget=1000, attempt=1,
            mandatory_keys=keys)
        self.assertLess(text.index("Function: `first`"),
                        text.index("Function: `weak`"))
        self.assertGreater(ledger.estimated_tokens, 0)
        self.assertLessEqual(ledger.estimated_tokens, 1000)


if __name__ == "__main__":
    unittest.main()
