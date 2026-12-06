from __future__ import annotations

import unittest

from scripts.s23.hybrid import EvidenceRecord
from scripts.s23.render import estimate_tokens, render_evidence, render_repair_prompt
from scripts.s23.stage2_3_retrieval import primary_function_keys


def evidence(name: str, score: float, code: str) -> EvidenceRecord:
    return EvidenceRecord(path="pkg/a.py", function_id=f"r@c:pkg/a.py:{name}",
                          qualified_name=name, parent_class=None, parent_module="pkg.a",
                          start_line=1, end_line=3, signature=f"def {name}()",
                          snippet=code, relations=["calls helper"],
                          rationale=["symbol match"], signals={"bm25": 1.0},
                          ranks={"bm25": 1}, final_score=score)


class RenderTests(unittest.TestCase):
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
