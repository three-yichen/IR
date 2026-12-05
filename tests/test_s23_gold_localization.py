from __future__ import annotations

import unittest

from scripts.s23.audit_gold_localization import localize, patch_hunks


class GoldLocalizationTests(unittest.TestCase):
    def test_hunk_is_mapped_to_enclosing_function(self):
        patch = """diff --git a/pkg/a.py b/pkg/a.py
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -12,4 +12,5 @@ def target(value):
 x = 1
+y = 2
 return x
"""
        functions = [
            {"path": "pkg/a.py", "function_id": "r@c:pkg/a.py:target",
             "qualified_name": "target", "kind": "function", "start_line": 10,
             "end_line": 20},
            {"path": "pkg/a.py", "function_id": "r@c:pkg/a.py:other",
             "qualified_name": "other", "kind": "function", "start_line": 30,
             "end_line": 40},
        ]
        result = localize(functions, patch_hunks(patch))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["hits"][0]["functions"], ["target"])
        self.assertEqual(result["hunk_coverage"], 1.0)

    def test_module_level_only_patch_does_not_pass_function_gate(self):
        patch = """diff --git a/pkg/a.py b/pkg/a.py
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1,1 +1,1 @@
-VALUE = 1
+VALUE = 2
"""
        functions = [{"path": "pkg/a.py", "function_id": "r@c:pkg/a.py:f",
                      "qualified_name": "f", "kind": "function",
                      "start_line": 10, "end_line": 20}]
        result = localize(functions, patch_hunks(patch))
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["localized_hunks"], 0)
        self.assertEqual(result["unmatched_hunks"][0]["nearest_function"], "f")

    def test_function_hit_plus_verified_module_scope_hunk_passes(self):
        patch = """diff --git a/pkg/a.py b/pkg/a.py
--- a/pkg/a.py
+++ b/pkg/a.py
@@ -1 +1 @@
-VALUE = 1
+VALUE = 2
@@ -12,2 +12,3 @@ def target(value):
 x = 1
+y = 2
"""
        functions = [{"path": "pkg/a.py", "function_id": "r@c:pkg/a.py:target",
                      "qualified_name": "target", "kind": "function",
                      "start_line": 10, "end_line": 20}]
        result = localize(functions, patch_hunks(patch))
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["localized_hunks"], 1)
        self.assertTrue(result["unmatched_hunks"][0]["module_scope"])


if __name__ == "__main__":
    unittest.main()
