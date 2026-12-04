from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.s23.encode_dense import load_documents, reusable_manifest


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


if __name__ == "__main__":
    unittest.main()
