"""Version views must follow the real Git tree, not the archive proxy."""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from app import gitobjects, paths, versions
from app.search import METHODS, run

REPO = "astropy/astropy"


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


class GitVersionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="irgit-"))
        work = cls.tmp / "work"
        work.mkdir()
        git(work, "init", "-q", "-b", "main")
        git(work, "config", "user.email", "test@example.com")
        git(work, "config", "user.name", "Test")
        (work / "pkg").mkdir()
        (work / "pkg/a.py").write_text("value = 1\n")
        (work / "pkg/b.py").write_text("helper = 'b1'\n")
        (work / "pkg/old.py").write_text("obsolete = True\n")
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "one")
        cls.commit1 = git(work, "rev-parse", "HEAD")

        (work / "pkg/a.py").write_text("value = 2\n")
        git(work, "rm", "-q", "pkg/old.py")
        git(work, "mv", "pkg/b.py", "pkg/new_b.py")
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "two")
        cls.commit2 = git(work, "rev-parse", "HEAD")

        git(work, "checkout", "-q", "-b", "other", cls.commit1)
        (work / "pkg/a.py").write_text("value = 99\n")
        git(work, "add", "-A")
        git(work, "commit", "-q", "-m", "branch work")
        cls.commit3 = git(work, "rev-parse", "HEAD")
        git(work, "checkout", "-q", "main")

        cls.work = work
        cls.mirror_dir = cls.tmp / "mirror"
        cls.mirror_dir.mkdir()
        subprocess.run(
            ["git", "clone", "-q", str(work), str(cls.mirror_dir / "astropy__astropy.git")],
            check=True,
        )
        cls.archive = cls.tmp / "archive.sqlite"
        cls._write_archive()

    @classmethod
    def _write_archive(cls) -> None:
        connection = sqlite3.connect(cls.archive)
        connection.execute(
            "CREATE TABLE docs (doc_id TEXT PRIMARY KEY, repo TEXT, snapshot TEXT, path TEXT,"
            " title TEXT, text TEXT)"
        )
        rows = [
            (f"{REPO}:aaaa1111:pkg/a.py", "pkg/a.py", "value = 1\n"),
            (f"{REPO}:bbbb2222:pkg/a.py", "pkg/a.py", "value = 2\n"),
            (f"{REPO}:cccc3333:pkg/a.py", "pkg/a.py", "value = 99\n"),
            (f"{REPO}:aaaa1111:pkg/b.py", "pkg/b.py", "helper = 'b1'\n"),
            (f"{REPO}:bbbb2222:pkg/new_b.py", "pkg/new_b.py", "helper = 'b1'\n"),
            (f"{REPO}:aaaa1111:pkg/old.py", "pkg/old.py", "obsolete = True\n"),
        ]
        for doc_id, path, text in rows:
            repo, snapshot, _ = doc_id.split(":", 2)
            connection.execute(
                "INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, repo, snapshot, path, path, text),
            )
        connection.commit()
        connection.close()

    def setUp(self) -> None:
        self.patches = [
            mock.patch.object(paths, "ARCHIVE", self.archive),
            mock.patch.object(paths, "GITMIRROR", self.mirror_dir),
            mock.patch.object(paths, "VIEWS", self.tmp / "views"),
        ]
        for patch in self.patches:
            patch.start()
        versions.resolution.cache_clear()
        versions.corpus_paths.cache_clear()
        versions.content_index.cache_clear()

    def tearDown(self) -> None:
        for patch in reversed(self.patches):
            patch.stop()
        versions.resolution.cache_clear()
        versions.corpus_paths.cache_clear()
        versions.content_index.cache_clear()

    def test_git_tree_paths_win_over_archive_inference(self):
        plan = versions.resolve_git(REPO, self.commit2)
        self.assertEqual(plan.source, "git")
        self.assertEqual(sorted(plan.paths), ["pkg/a.py", "pkg/new_b.py"])
        self.assertEqual(plan.documents["pkg/a.py"], f"{REPO}:bbbb2222:pkg/a.py")

    def test_other_branch_content_is_never_selected(self):
        first = versions.resolve_git(REPO, self.commit1)
        self.assertEqual(first.documents["pkg/a.py"], f"{REPO}:aaaa1111:pkg/a.py")
        second = versions.resolve_git(REPO, self.commit2)
        self.assertNotEqual(
            second.documents["pkg/a.py"], f"{REPO}:cccc3333:pkg/a.py"
        )

    def test_deleted_and_renamed_paths_follow_the_tree(self):
        paths_at_two = set(versions.resolve_git(REPO, self.commit2).paths)
        self.assertNotIn("pkg/old.py", paths_at_two)
        self.assertNotIn("pkg/b.py", paths_at_two)
        self.assertIn("pkg/new_b.py", paths_at_two)
        paths_at_one = set(versions.resolve_git(REPO, self.commit1).paths)
        self.assertIn("pkg/old.py", paths_at_one)
        self.assertIn("pkg/b.py", paths_at_one)
        self.assertNotIn("pkg/new_b.py", paths_at_one)

    def test_files_missing_from_the_archive_are_fetched_from_git(self):
        connection = sqlite3.connect(self.archive)
        connection.execute("DELETE FROM docs WHERE doc_id = ?", (f"{REPO}:bbbb2222:pkg/a.py",))
        connection.commit()
        connection.close()
        self.addCleanup(self._restore_archive_row)
        versions.content_index.cache_clear()
        shutil.rmtree(paths.VIEWS / paths.repo_slug(REPO) / self.commit2[:8], ignore_errors=True)
        plan = versions.resolve_git(REPO, self.commit2)
        self.assertIn("pkg/a.py", plan.blobs)
        self.assertNotIn("pkg/a.py", plan.documents)
        meta = versions.ensure_view(REPO, self.commit2[:8], self.commit2)
        root = Path(meta["root"])
        self.assertEqual((root / "pkg/a.py").read_text(), "value = 2\n")
        self.assertEqual(meta["git_blobs_fetched"], 1)

    def _restore_archive_row(self) -> None:
        connection = sqlite3.connect(self.archive)
        connection.execute(
            "INSERT OR REPLACE INTO docs VALUES (?, ?, ?, ?, ?, ?)",
            (
                f"{REPO}:bbbb2222:pkg/a.py",
                REPO,
                "bbbb2222",
                "pkg/a.py",
                "pkg/a.py",
                "value = 2\n",
            ),
        )
        connection.commit()
        connection.close()
        versions.content_index.cache_clear()

    def test_unknown_commit_falls_back_to_labelled_archive_plan(self):
        plan = versions.resolution(REPO, "ffffffff", "0" * 40)
        self.assertEqual(plan.source, "archive")
        self.assertFalse(plan.verified)

    def test_view_materialises_exact_commit_content(self):
        meta = versions.ensure_view(REPO, self.commit2[:8], self.commit2)
        root = Path(meta["root"])
        self.assertTrue(meta["verified"])
        self.assertEqual((root / "pkg/a.py").read_text(), "value = 2\n")
        self.assertFalse((root / "pkg/old.py").exists())
        self.assertTrue((root / "pkg/new_b.py").exists())

    def test_every_method_reads_the_same_view(self):
        from app.index import SnapshotIndex

        info = {
            "repo": REPO,
            "commit": self.commit2[:8],
            "full_commit": self.commit2,
            "root": str(self.work),
            "files": 2,
            "query_ids": ["q"],
        }
        manifest = {self.commit2: info}

        class NoDense:
            available = False
            row = {}

            @classmethod
            def get(cls):
                return cls()

            def rows_for(self, doc_ids):
                return np.asarray([], dtype=np.int64), []

        class NoRepoPaths:
            by_repo = {}
            docs_per_commit = {}

            @classmethod
            def get(cls):
                return cls()

        with mock.patch("app.index.load_manifest", return_value=manifest), mock.patch(
            "app.search.DenseStore", NoDense
        ), mock.patch("app.index.DenseStore", NoDense), mock.patch(
            "app.index.RepoPaths", NoRepoPaths
        ):
            index = SnapshotIndex.get(self.commit2, scope="version")
            self.assertEqual(sorted(index.files), ["pkg/a.py", "pkg/new_b.py"])
            for method in METHODS:
                with self.subTest(method=method):
                    result = run(index, "value helper", method=method, top_k=2, expand=False)
                    ranked = [item["path"] for item in result["ranked"]]
                    self.assertTrue(set(ranked) <= set(index.files))


if __name__ == "__main__":
    unittest.main()
