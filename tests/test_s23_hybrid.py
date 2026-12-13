from __future__ import annotations

import unittest

from scripts.s23.code_index import FunctionRecord
from scripts.s23.hybrid import HybridWeights, hybrid_rank, path_ranking, test_usage_ranking as rank_test_usage


def record(path: str, name: str, code: str, calls: list[str] | None = None) -> FunctionRecord:
    return FunctionRecord(repo="r", commit="c", path=path, name=name.split(".")[-1],
                          qualified_name=name, kind="function", signature=f"def {name}()",
                          docstring="", start_line=1, end_line=2, parent_class=None,
                          parent_module=path, calls=calls or [], code=code,
                          content_sha256=str(hash(code)))


class HybridTests(unittest.TestCase):
    def test_symbol_and_graph_contribute_without_raw_score_addition(self):
        records = [
            record("pkg/parser.py", "parse_order", "def parse_order(): return normalize(x)", ["normalize"]),
            record("pkg/normalize.py", "normalize", "def normalize(value): return value"),
            record("pkg/unrelated.py", "render", "def render(): pass"),
        ]
        ranked, audit = hybrid_rank("parse_order fails", records,
                                    dense_scores={records[2].function_id: 10.0})
        self.assertEqual(ranked[0].qualified_name, "parse_order")
        self.assertIn("calls normalize", ranked[0].relations)
        self.assertEqual(audit["weights"]["rrf_k"], 60)
        self.assertNotIn("raw", audit["weights"])

    def test_deterministic_ties(self):
        records = [record("a.py", "same", "def same(): pass"), record("b.py", "same", "def same(): pass")]
        first, _ = hybrid_rank("same", records)
        second, _ = hybrid_rank("same", list(reversed(records)))
        self.assertEqual([r.function_id for r in first], [r.function_id for r in second])

    def test_signal_ranks_are_retained(self):
        records = [record("a.py", "needle", "def needle(): return helper()", ["helper"]),
                   record("a.py", "helper", "def helper(): pass")]
        ranked, _ = hybrid_rank("needle", records)
        self.assertIn("bm25", ranked[0].ranks)
        self.assertIn("graph", ranked[0].ranks)
        self.assertEqual(ranked[0].function_id, "r@c:a.py:needle")

    def test_file_path_match_does_not_duplicate_identical_functions(self):
        records = [
            record("lib/matplotlib/figure.py", "same", "def same(): pass"),
            record("lib/matplotlib/figure.py", "same", "def same(): pass"),
            record("lib/matplotlib/axes.py", "other", "def other(): pass"),
        ]
        ranked, metadata = hybrid_rank("matplotlib figure", records)
        paths = [item.path for item in ranked]
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(metadata["files_considered"], 2)
        self.assertEqual(path_ranking("matplotlib figure", records)[0][0],
                         "lib/matplotlib/figure.py")

    def test_public_test_usage_ranks_implementation_not_test(self):
        test = record("tests/test_api.py", "test_calls_target",
                      "def test_calls_target(): target()", ["target"])
        target = record("pkg/api.py", "target", "def target(): return 1")
        unrelated = record("pkg/other.py", "other", "def other(): return 2")
        ranking = rank_test_usage(
            [(test.function_id, 2.0)], [test, target, unrelated])
        self.assertEqual(ranking[0][0], target.function_id)
        self.assertNotIn(test.function_id, dict(ranking))

    def test_test_evidence_does_not_take_primary_candidate_slots(self):
        target = record("pkg/api.py", "target", "def target(): return 1")
        test = record("tests/test_api.py", "test_target",
                      "def test_target(): target()", ["target"])
        ranked, _ = hybrid_rank("target", [test, target])
        self.assertEqual(ranked[0].function_id, target.function_id)
        self.assertEqual([item.evidence_kind for item in ranked].count("function"), 1)
        self.assertEqual(ranked[-1].evidence_kind, "test")


if __name__ == "__main__":
    unittest.main()
