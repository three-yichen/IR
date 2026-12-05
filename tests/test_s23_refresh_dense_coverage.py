from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.s23.prepare_tasks import refresh_dense_coverage


class RefreshDenseCoverageTests(unittest.TestCase):
    def test_refreshes_only_dense_fingerprint(self):
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            source = work / "src" / "repo__case-1"
            source.mkdir(parents=True)
            (source / "a.py").write_text("x = 1\n")
            gate = work / "gates" / "repo__case-1"
            gate.mkdir(parents=True)
            provenance = {"source": {"source_tree": str(source), "repo": "owner/repo",
                                     "base_commit": "a" * 40}}
            (gate / "provenance.json").write_text(json.dumps(provenance))
            (gate / "index.json").write_text(json.dumps({
                "index": {"index_sha256": "unchanged"},
                "dense": {"dense_path_coverage": 0.0},
            }))
            expected = {"paths": 1, "dense_exact_ids": 1, "dense_path_coverage": 1.0}
            with mock.patch("scripts.s23.prepare_tasks.index_dense_coverage",
                            return_value=expected):
                self.assertEqual(refresh_dense_coverage(work, "repo__case-1"), expected)
            payload = json.loads((gate / "index.json").read_text())
            self.assertEqual(payload["index"], {"index_sha256": "unchanged"})
            self.assertEqual(payload["dense"], expected)


if __name__ == "__main__":
    unittest.main()
