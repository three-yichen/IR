from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.s23.code_index import FunctionRecord
from scripts.s23.function_dense import function_text, score_selected


def record(path: str, name: str, code: str) -> FunctionRecord:
    return FunctionRecord(
        repo="r", commit="c", path=path, name=name, qualified_name=name,
        kind="function", signature=f"def {name}()", docstring="",
        start_line=1, end_line=2, parent_class=None, parent_module=path,
        calls=[], imports=[], code=code, content_sha256=name,
    )


class FunctionDenseTests(unittest.TestCase):
    def test_only_selected_file_functions_are_encoded(self):
        class Model:
            def __init__(self):
                self.calls = []
            def encode(self, texts, **_kwargs):
                self.calls.append(list(texts))
                return np.ones((len(texts), 4), dtype=np.float32)

        model = Model()
        selected = record("pkg/selected.py", "target", "def target(): pass")
        other = record("pkg/other.py", "other", "def other(): pass")
        with tempfile.TemporaryDirectory() as temporary:
            scores, audit = score_selected(
                model, "target bug", [selected, other], {"pkg/selected.py"},
                Path(temporary), batch_size=1,
            )
        self.assertEqual(list(scores), [selected.function_id])
        self.assertEqual(audit["selected_functions"], 1)
        self.assertEqual(audit["encoded_functions"], 1)
        self.assertEqual(len(model.calls), 2)

    def test_cache_key_includes_signature_docstring_and_calls(self):
        left = record("pkg/a.py", "target", "def target(): pass")
        right = record("pkg/a.py", "target", "def target(): pass")
        right.calls = ["helper"]
        self.assertNotEqual(function_text(left), function_text(right))

    def test_hybrid_bounds_dense_functions_and_uses_bounded_scorer(self):
        from scripts.s23.hybrid import HybridWeights, hybrid_rank

        records = [
            record(f"pkg/file_{file_index}.py", f"target_{file_index}_{function_index}",
                   "def target(): return needle")
            for file_index in range(20) for function_index in range(15)
        ]
        observed = []

        def scorer(selected_files, selected_records):
            observed.append((selected_files, selected_records))
            return {row.function_id: 1.0 for row in selected_records}, {
                "selected_functions": len(selected_records)}

        ranked, audit = hybrid_rank(
            "needle", records,
            weights=HybridWeights(dense_files=2, dense_functions_per_file=3,
                                  dense_function_limit=5),
            dense_scorer=scorer,
        )
        self.assertEqual(len(observed), 1)
        self.assertLessEqual(len(observed[0][0]), 2)
        self.assertLessEqual(len(observed[0][1]), 5)
        self.assertEqual(audit["function_dense"]["selected_functions"],
                         len(observed[0][1]))


if __name__ == "__main__":
    unittest.main()
