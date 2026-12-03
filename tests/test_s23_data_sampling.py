from __future__ import annotations

import unittest

from scripts.s23.sampling import assign_roles, stratified_select


def row(qid: str, repo: str, *, files: int, changed: int, f2p: int) -> dict:
    return {"case_id": qid, "repo": repo, "gold_file_count": files,
            "gold_changed_lines": changed, "f2p_count": f2p,
            "historical_overlap": False, "complete_repair_fields": True}


class SamplingTests(unittest.TestCase):
    def test_selection_is_deterministic_and_disjoint(self):
        rows = [row(f"{repo}-{i}", repo, files=1 + i % 3, changed=2 + i * 7, f2p=1 + i % 4)
                for repo in ("a/repo", "b/repo", "c/repo") for i in range(30)]
        final, reserve, audit = stratified_select(rows, 20, reserve_count=10, seed=17)
        self.assertEqual(len(final), 20)
        self.assertEqual(len(reserve), 10)
        self.assertFalse({r["case_id"] for r in final} & {r["case_id"] for r in reserve})
        self.assertEqual(len({r["repo"] for r in final}), 3)
        again, reserve2, _ = stratified_select(rows, 20, reserve_count=10, seed=17)
        self.assertEqual([r["case_id"] for r in final], [r["case_id"] for r in again])
        self.assertEqual([r["case_id"] for r in reserve], [r["case_id"] for r in reserve2])
        self.assertEqual(audit["requested_final"], 20)

    def test_development_excludes_final_and_history(self):
        rows = [row(f"a-{i}", "a/repo", files=1, changed=i + 1, f2p=1) for i in range(10)]
        final, _, _ = stratified_select(rows, 4, reserve_count=2, seed=3)
        roles = assign_roles(rows, final, {"a-9"}, dev_count=3)
        self.assertFalse({r["case_id"] for r in roles["development"]} & {r["case_id"] for r in final})
        self.assertNotIn("a-9", {r["case_id"] for r in roles["development"]})


if __name__ == "__main__":
    unittest.main()
