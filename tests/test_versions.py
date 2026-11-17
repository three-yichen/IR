"""Tests for base-commit version resolution."""

from __future__ import annotations

import unittest

from app import paths, versions
from app.versions import resolve_rows


class ResolveRowsTests(unittest.TestCase):
    def test_picks_newest_version_visible_at_base(self):
        rows = [
            ("r:a1:src/x.py", "src/x.py"),
            ("r:b2:src/x.py", "src/x.py"),
            ("r:c3:src/x.py", "src/x.py"),
            ("r:a1:src/y.py", "src/y.py"),
            ("r:c3:src/z.py", "src/z.py"),
        ]
        documents, stats = resolve_rows(rows, {"a1": 0, "b2": 1, "c3": 2}, "b2")
        self.assertEqual(
            documents,
            {"src/x.py": "r:b2:src/x.py", "src/y.py": "r:a1:src/y.py"},
        )
        self.assertEqual(stats["paths_at_base_commit"], 1)
        self.assertEqual(stats["paths_inherited_from_older_commits"], 1)
        self.assertEqual(stats["paths_only_archived_after_base"], 1)
        self.assertEqual(stats["corpus_paths"], 3)
        self.assertEqual(stats["base_rank"], 1)

    def test_unknown_base_commit_resolves_nothing(self):
        rows = [("r:a1:src/x.py", "src/x.py")]
        documents, stats = resolve_rows(rows, {"a1": 0}, "ffff0000")
        self.assertEqual(documents, {})
        self.assertIsNone(stats["base_rank"])
        self.assertEqual(stats["paths_only_archived_after_base"], 1)

    def test_unranked_commit_is_excluded_and_counted(self):
        rows = [
            ("r:a1:src/x.py", "src/x.py"),
            ("r:zz:src/x.py", "src/x.py"),
            ("r:zz:src/y.py", "src/y.py"),
        ]
        documents, stats = resolve_rows(rows, {"a1": 0}, "a1")
        self.assertEqual(documents, {"src/x.py": "r:a1:src/x.py"})
        self.assertEqual(stats["unranked_documents"], 2)

    def test_later_version_never_wins(self):
        rows = [
            ("r:a1:src/x.py", "src/x.py"),
            ("r:b2:src/x.py", "src/x.py"),
        ]
        documents, _ = resolve_rows(rows, {"a1": 0, "b2": 1}, "a1")
        self.assertEqual(documents, {"src/x.py": "r:a1:src/x.py"})


@unittest.skipUnless(paths.ARCHIVE.exists(), "document archive not built")
class VersionViewIntegrationTests(unittest.TestCase):
    def test_astropy_view_inherits_files_from_earlier_commits(self):
        meta = versions.ensure_view("astropy/astropy", "d16bfe05")
        self.assertGreater(meta["files"], meta["paths_at_base_commit"])
        self.assertEqual(meta["files"], meta["resolved_paths"])
        self.assertGreater(meta["paths_inherited_from_older_commits"], 0)

    def test_resolution_is_deterministic_across_calls(self):
        first = versions.resolution("astropy/astropy", "d16bfe05")
        second = versions.resolution("astropy/astropy", "d16bfe05")
        self.assertIs(first, second)
        self.assertEqual(sorted(first.documents), first.paths)


if __name__ == "__main__":
    unittest.main()
