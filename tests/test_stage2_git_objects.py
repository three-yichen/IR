from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import gitobjects, paths


class VerifiedTreeFallbackTests(unittest.TestCase):
    def test_verified_tree_and_exact_blob_are_usable_offline(self):
        payload = b"value = 1\n"
        blob_sha = hashlib.sha1(b"blob %d\0" % len(payload) + payload).hexdigest()
        commit = "a" * 40
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            mirror = root / "repo__name.git"
            (mirror / "blob-cache").mkdir(parents=True)
            (mirror / "verified-trees.json").write_text(json.dumps({
                "commits": {commit: {
                    "verified": True,
                    "source_root": str(root / "missing-source"),
                    "entries": {"pkg/mod.py": ["100644", blob_sha]},
                }}
            }))
            (mirror / "blob-cache" / blob_sha).write_bytes(payload)
            with mock.patch.object(paths, "GITMIRROR", root):
                self.assertTrue(gitobjects.has_commit("repo/name", commit))
                self.assertEqual(gitobjects.ls_tree("repo/name", commit),
                                 {"pkg/mod.py": ("100644", blob_sha)})
                self.assertEqual(gitobjects.blob("repo/name", blob_sha), payload)


if __name__ == "__main__":
    unittest.main()
