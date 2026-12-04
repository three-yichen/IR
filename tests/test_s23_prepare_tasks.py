from __future__ import annotations

import unittest
import subprocess
import tempfile
import shutil
import stat
from pathlib import Path
from unittest import mock

from scripts.s23.prepare_tasks import ensure_source, ensure_source_from_image_git, gold_record


def run(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


class PrepareTaskTests(unittest.TestCase):
    def test_gold_record_preserves_authoritative_selectors_and_hashes(self):
        metadata = {
            "instance_id": "repo__issue-1", "repo": "owner/repo", "version": "1.0",
            "base_commit": "a" * 40, "environment_setup_commit": "b" * 40,
            "patch": "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-x\n+y\n",
            "test_patch": "diff --git a/test_a.py b/test_a.py\n",
            "FAIL_TO_PASS": '["test_a"]', "PASS_TO_PASS": '["test_b"]',
        }
        candidate = {"case_id": "repo__issue-1"}
        gold = gold_record(metadata, candidate)
        self.assertEqual(gold["fail_to_pass"], ["test_a"])
        self.assertEqual(gold["pass_to_pass"], ["test_b"])
        self.assertEqual(gold["gold_files"], ["a.py"])
        self.assertEqual(len(gold["gold_patch_sha256"]), 64)
        self.assertEqual(len(gold["metadata_instance_sha256"]), 64)

    def test_ensure_source_from_image_git_reuses_exact_tree_and_rebuilds_corruption(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed = root / "seed"
            seed.mkdir()
            run("init", "-q", cwd=seed)
            run("config", "user.name", "test", cwd=seed)
            run("config", "user.email", "test@example.com", cwd=seed)
            (seed / "pkg").mkdir()
            (seed / "pkg" / "module.py").write_text("def target():\n    return 1\n")
            (seed / "run.sh").write_text("#!/bin/sh\nexit 0\n")
            (seed / "run.sh").chmod(0o755)
            try:
                (seed / "module-link").symlink_to("pkg/module.py")
                has_symlink = True
            except (OSError, NotImplementedError):
                has_symlink = False
            run("add", ".", cwd=seed)
            run("commit", "-q", "-m", "base", cwd=seed)
            commit = run("rev-parse", "HEAD", cwd=seed)
            qid = "owner__repo-1"
            # An official image may supply objects from a different case in the
            # same repository. The extractor reuses that store when the base
            # commit exists and never assumes a case-id directory.
            store = root / "image-git" / "owner__repo-image"
            run("clone", "-q", "--mirror", str(seed), str(store))
            task = {"qid": qid, "repo": "owner/repo", "base_commit": commit}
            work = root / "work"
            historical = work / "results" / "historical.json"
            historical.parent.mkdir(parents=True)
            historical.write_text("preserve")

            first = ensure_source_from_image_git(task, root / "image-git", work)
            self.assertTrue(first["exact"])
            self.assertTrue(first["worktree_clean"])
            self.assertFalse(first["reused"])
            self.assertEqual(first["source_objects"], "official_swebench_image_git")
            self.assertEqual(first["materialized_tree"],
                             run("-C", str(store), "rev-parse", f"{commit}^{{tree}}"))
            self.assertEqual(run("status", "--porcelain", cwd=Path(first["source_tree"])), "")
            if has_symlink:
                self.assertTrue((Path(first["source_tree"]) / "module-link").is_symlink())

            second = ensure_source_from_image_git(task, root / "image-git", work)
            self.assertTrue(second["reused"])
            self.assertTrue(second["exact"])

            source = Path(second["source_tree"])
            (source / "pkg" / "module.py").write_text("corrupt\n")
            rebuilt = ensure_source_from_image_git(task, root / "image-git", work)
            self.assertFalse(rebuilt["reused"])
            self.assertTrue(rebuilt["exact"])
            self.assertTrue(rebuilt["worktree_clean"])
            self.assertEqual((source / "pkg" / "module.py").read_text(),
                             "def target():\n    return 1\n")
            self.assertEqual(historical.read_text(), "preserve")

    def test_ensure_source_materializes_and_repairs_a_complete_commit_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            seed = root / "seed"
            seed.mkdir()
            run("init", "-q", cwd=seed)
            run("config", "user.name", "test", cwd=seed)
            run("config", "user.email", "test@example.com", cwd=seed)
            (seed / "pkg").mkdir()
            (seed / "pkg" / "module.py").write_text("def target():\n    return 1\n")
            run("add", ".", cwd=seed)
            run("commit", "-q", "-m", "base", cwd=seed)
            commit = run("rev-parse", "HEAD", cwd=seed)
            mirror = root / "mirrors" / "owner__repo.git"
            mirror.parent.mkdir(parents=True)
            run("clone", "-q", "--bare", str(seed), str(mirror))
            task = {"qid": "owner__repo-1", "repo": "owner/repo", "base_commit": commit}
            work = root / "work"

            def extract_for_test(mirror, commit, destination):
                if destination.exists():
                    for path in destination.rglob("*"):
                        path.chmod(path.stat().st_mode | stat.S_IWRITE)
                    shutil.rmtree(destination)
                destination.mkdir(parents=True, exist_ok=True)
                run("init", "-q", cwd=destination)
                (destination / "pkg").mkdir()
                (destination / "pkg" / "module.py").write_text(
                    "def target():\n    return 1\n")
                return None

            with mock.patch("scripts.repair.build_source_trees.extract_archive",
                            side_effect=extract_for_test):
                first = ensure_source(task, root / "mirrors", work)
            self.assertTrue(first["exact"])
            self.assertFalse(first["reused"])
            self.assertEqual(first["tracked_paths"], 1)
            source = Path(first["source_tree"])
            self.assertEqual((source / "pkg" / "module.py").read_text(),
                             "def target():\n    return 1\n")

            second = ensure_source(task, root / "mirrors", work)
            self.assertTrue(second["exact"])
            self.assertTrue(second["reused"])

            (source / "pkg" / "module.py").unlink()
            with mock.patch("scripts.repair.build_source_trees.extract_archive",
                            side_effect=extract_for_test):
                repaired = ensure_source(task, root / "mirrors", work)
            self.assertTrue(repaired["exact"])
            self.assertFalse(repaired["reused"])
            self.assertEqual(run("status", "--porcelain", cwd=source), "")


if __name__ == "__main__":
    unittest.main()
