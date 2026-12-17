from __future__ import annotations

import unittest
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.feedback.repair import add_runtime_budget, render_context
from scripts.repair.run_stage2_3_experiment import (
    is_completed_row,
    normalize_infrastructure_error, provenance,
    classify_failure, merge_evidence, order_work_by_queue, randomized_work,
    rerender_merged_evidence, run_work_item, select_pending_work,
)
from scripts.s23.stage2_3_retrieval import file_context_rows
from scripts.s23.experiment import write_json
from scripts.s23.token_usage import api_equivalent_cost
from scripts.s23.evaluate_patch_official import safe_container_run_id


class Stage23RunnerTests(unittest.TestCase):
    def test_official_container_name_normalizes_plus_labels(self):
        self.assertEqual(safe_container_run_id("case-S23-D+-a1"),
                         "case-S23-D--a1")

    def test_attempt_cost_preserves_exact_usage_and_never_imputes_missing_values(self):
        exact = api_equivalent_cost({
            "token_value_kind": "exact", "input_tokens": 1_000_000,
            "cached_input_tokens": 400_000, "output_tokens": 100_000,
        })
        self.assertAlmostEqual(exact["usd"], 3.1)
        self.assertEqual(exact["noncached_input_tokens"], 600_000)
        missing = api_equivalent_cost({
            "token_value_kind": "missing", "input_tokens": None,
            "cached_input_tokens": None, "output_tokens": None,
        })
        self.assertIsNone(missing["usd"])

    def test_manifest_lock_is_reentrant_for_nested_queue_publication(self):
        from scripts.repair.run_stage2_3_experiment import MANIFEST_LOCK
        with MANIFEST_LOCK:
            with MANIFEST_LOCK:
                self.assertTrue(True)

    def test_infrastructure_failure_remains_retryable(self):
        self.assertTrue(is_completed_row({"status": "COMPLETED"}))
        self.assertFalse(is_completed_row({"status": "INFRASTRUCTURE_ERROR"}))
        self.assertFalse(is_completed_row({"infrastructure_error": "copy timeout"}))

    def test_manifest_invalid_row_is_not_a_completed_key(self):
        rows = [{"qid": "bad", "arm": "S23-A", "infrastructure_error": "copy timeout"},
                {"qid": "good", "arm": "S23-A", "status": "COMPLETED"}]
        completed = {(row["qid"], row["arm"]) for row in rows
                     if is_completed_row(row)}
        self.assertEqual(completed, {("good", "S23-A")})

    def test_manifest_writes_are_safe_across_concurrent_arms(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "batch_queue.json"
            errors = []

            def publish(number):
                try:
                    write_json(path, {"writer": number, "items": []})
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=publish, args=(index,))
                       for index in range(24)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            self.assertIn("writer", json.loads(path.read_text()))

    def test_parallel_jobs_are_isolated_and_can_reuse_completed_arm(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            completed = root / "runs" / "case" / "S23-A" / "run.json"
            completed.parent.mkdir(parents=True)
            completed.write_text('{"qid": "case", "arm": "S23-A", "resolved": true}')
            args = type("Args", (), {
                "run_root": str(root), "resume": True, "codex_timeout": 1,
                "test_timeout": 1, "context_budget": 5000,
            })()
            row = run_work_item(({"qid": "case"}, "S23-A"), args)
        self.assertTrue(row["resolved"])

    def test_execution_order_is_randomized_and_reproducible(self):
        tasks = [{"qid": "a"}, {"qid": "b"}, {"qid": "c"}]
        arms = ["S23-A", "S23-B", "S23-C", "S23-D", "S23-E"]
        first = randomized_work(tasks, arms, 20261206)
        second = randomized_work(tasks, arms, 20261206)
        self.assertEqual(first, second)
        self.assertNotEqual(first, [(task, arm) for task in tasks for arm in arms])
        self.assertEqual(len(first), 15)

    def test_pause_boundary_selects_only_existing_work(self):
        tasks = [{"qid": "a"}, {"qid": "b"}, {"qid": "c"}]
        work = randomized_work(tasks, ["S23-A", "S23-B"], 20261206)
        queue = {"items": [
            {"ordinal": index, "qid": task["qid"], "arm": arm}
            for index, (task, arm) in enumerate(work, 1)
        ], "pause_after_ordinal": 3}
        selected = select_pending_work(work, set(), queue)
        self.assertEqual(
            [(task["qid"], arm) for task, arm in selected],
            [(item["qid"], item["arm"]) for item in queue["items"][:3]],
        )

    def test_resume_preserves_durable_queue_order(self):
        tasks = [{"qid": "a"}, {"qid": "b"}, {"qid": "c"}]
        work = randomized_work(tasks, ["S23-A", "S23-B"], 20261206)
        queue = {"items": [
            {"qid": "c", "arm": "S23-B"},
            {"qid": "a", "arm": "S23-A"},
            {"qid": "b", "arm": "S23-A"},
            {"qid": "a", "arm": "S23-B"},
            {"qid": "c", "arm": "S23-A"},
            {"qid": "b", "arm": "S23-B"},
        ]}
        ordered = order_work_by_queue(work, queue)
        self.assertEqual(
            [(task["qid"], arm) for task, arm in ordered],
            [(item["qid"], item["arm"]) for item in queue["items"]],
        )

    def test_worker_exception_is_infrastructure_not_repair_failure(self):
        row = normalize_infrastructure_error(
            RuntimeError("docker unavailable"),
            {"qid": "case", "repo": "demo/pkg", "source_tree": "/src"}, "S23-D")
        self.assertEqual(row["status"], "INFRASTRUCTURE_ERROR")
        self.assertFalse(row["resolved"])
        self.assertIn("docker unavailable", row["infrastructure_error"])
        self.assertEqual(row["attempts"], [])

    def test_provenance_records_code_and_config_fingerprints(self):
        frozen = provenance({"batch": "test"})
        self.assertRegex(frozen["code_git_sha"], r"^[0-9a-f]{40}$")
        self.assertRegex(frozen["code_diff_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(frozen["config_sha256"], r"^[0-9a-f]{64}$")

    def test_runtime_budget_is_explicit_without_changing_evidence(self):
        original = "issue\n\n## File + function + relationship evidence\nfoo"
        result = add_runtime_budget(original, 480, 600)
        self.assertIn(original, result)
        self.assertIn("8 minutes", result)
        self.assertIn("10-minute", result)
        self.assertIn("avoid exhaustive repository traversal", result)

    def test_context_ablation_uses_ranked_rows_without_optimized_prompt(self):
        retrieval = {"prompt": "optimized",
                     "ranked": [{"rank": 1, "path": "a.py", "score": 1,
                                 "snippet": "print('a')"}]}
        rendered = render_context(retrieval, context_optimized=False)
        self.assertIn("a.py", rendered)
        self.assertNotIn("optimized", rendered)

    def test_context_ablation_is_bounded_and_deduplicated(self):
        records = [type("Record", (), {
            "path": "a.py", "start_line": i, "end_line": i + 1,
            "code": "x" * 2000,
        })() for i in range(1, 4)]
        ranked = [("a.py", 3.0)] * 4 + [("b.py", 2.0)]
        rows = file_context_rows(records, ranked, max_files=1)
        self.assertEqual([row["path"] for row in rows], ["a.py"])
        self.assertLess(len(rows[0]["snippet"]), 4000)

    def test_legacy_log_name_is_used_for_failure_attribution(self):
        with TemporaryDirectory() as temp:
            out = Path(temp)
            log = out / "official" / "tests_S23-C-a1.log"
            log.parent.mkdir(parents=True)
            log.write_text("AssertionError: expected 2, got 1\n")
            classification = classify_failure(
                {"repo": "pkg"}, out, None,
                {"f2p_passed": 0, "f2p_total": 1, "p2p_regressions": []},
                {"changed_files": ["pkg/a.py"], "patch_bytes": 20},
            )
            self.assertIn("AssertionError", classification["signals"]["exception_types"])

    def test_estimate_tokens_does_not_undercount_code_punctuation(self):
        from scripts.s23.render import estimate_tokens
        self.assertGreater(estimate_tokens("x = {'a': [1, 2, 3]}\n" * 100), 300)

    def test_supplemental_evidence_is_deduplicated_and_ranked_paths_refreshed(self):
        first = {"ranked": [{"path": "a.py"}], "ranked_paths": ["a.py"]}
        second = {"ranked": [{"path": "a.py"}, {"path": "b.py"}]}
        merged = merge_evidence(first, second)
        self.assertEqual(merged["ranked_paths"], ["a.py", "b.py"])
        self.assertEqual(merged["ranked"][1]["source_round"], "supplemental")

    def test_supplemental_functions_are_merged_and_prompt_rebuilt(self):
        def fn(function_id, path, score):
            return {
                "path": path, "function_id": function_id,
                "qualified_name": function_id.rsplit(":", 1)[-1],
                "parent_class": None, "parent_module": path,
                "start_line": 1, "end_line": 2, "signature": "def f():",
                "snippet": "def f():\n    return 1", "relations": [],
                "rationale": ["test"], "signals": {}, "ranks": {},
                "final_score": score, "evidence_kind": "function",
            }
        first = {"functions": [fn("a:one", "a.py", 1.0)], "ranked": []}
        second = {"functions": [fn("b:two", "b.py", 2.0)],
                  "ranked": [{"rank": 1, "path": "b.py", "score": 1}]}
        merged = rerender_merged_evidence(
            merge_evidence(first, second), "issue", budget=5000, attempt=2)
        self.assertEqual([row["function_id"] for row in merged["functions"]],
                         ["b:two", "a:one"])
        self.assertIn("b:two", merged["prompt"])
        self.assertEqual(merged["context_ledger"]["attempt"], 2)


if __name__ == "__main__":
    unittest.main()
