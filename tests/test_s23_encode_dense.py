from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.s23.encode_dense import (encode_missing, load_documents,
                                      manifest_reusable_for_tree, reusable_manifest,
                                      shared_rows_for_task)


class EncodeDenseTests(unittest.TestCase):
    def test_load_documents_uses_full_tree_and_rejects_empty_input(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "pkg").mkdir()
            (root / "pkg" / "module.py").write_text("def f(): pass\n")
            task = {"qid": "repo-1", "repo": "owner/repo", "base_commit": "abc"}
            docs = load_documents(root, task)
            self.assertEqual(docs[0][0], "owner/repo:abc:pkg/module.py")
            self.assertIn("def f(): pass", docs[0][1])

            empty = root / "empty"
            empty.mkdir()
            with self.assertRaisesRegex(RuntimeError, "no regular files"):
                load_documents(empty, task)

    def test_manifest_must_match_task_and_document_count(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest.json"
            path.write_text('{"qid":"repo-1","repo":"owner/repo","commit":"abc",'
                            '"documents":2,"shape":[2,768]}')
            task = {"qid": "repo-1", "repo": "owner/repo", "base_commit": "abc"}
            self.assertTrue(reusable_manifest(path, task, 2))
            self.assertFalse(reusable_manifest(path, task, 3))
            task["base_commit"] = "def"
            self.assertFalse(reusable_manifest(path, task))

    def test_missing_documents_are_encoded_in_order(self):
        class Model:
            def encode(self, texts, **_kwargs):
                return np.asarray([[float(text[0])] for text in texts], dtype=np.float32)

        result = encode_missing(Model(), [("id1", "1 first"), ("id2", "2 second")], 1)
        self.assertEqual(result.dtype, np.float16)
        self.assertEqual(result[:, 0].tolist(), [1.0, 2.0])

    def test_shared_cache_abbreviated_commit_is_scoped_to_full_commit(self):
        task = {"repo": "owner/repo", "base_commit": "abcdef123456"}
        rows = shared_rows_for_task([
            "owner/repo:abcdef12:pkg/a.py",
            "owner/repo:abcdef13:pkg/b.py",
            "other/repo:abcdef12:pkg/c.py",
        ], task)
        self.assertEqual(rows, {"owner/repo:abcdef123456:pkg/a.py": 0})

    def test_manifest_cache_must_match_materialized_tree(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "manifest.json"
            path.write_text('{"qid":"repo-1","repo":"owner/repo","commit":"abc",'
                            '"documents":1,"shape":[1,768],"source_tree":"tree-a"}')
            task = {"qid": "repo-1", "repo": "owner/repo", "base_commit": "abc",
                    "expected_tree": "tree-a"}
            self.assertTrue(manifest_reusable_for_tree(path, task, 1))
            task["expected_tree"] = "tree-b"
            self.assertFalse(manifest_reusable_for_tree(path, task, 1))


if __name__ == "__main__":
    unittest.main()
