from __future__ import annotations

import unittest
import tempfile
from pathlib import Path

from scripts.repair.attribution import (
    ENVIRONMENT_ERROR,
    PATCH_ERROR,
    RETRIEVAL_GAP,
    UNKNOWN,
    classify,
)
from scripts.repair.control import (
    DIAGNOSE, RETRIEVE, REVISE, STOP, decide_action, decide_d_plus, decide_fixed,
    decide_selective,
)
from scripts.feedback.feedback import concise_feedback_text
from scripts.repair.profile import build_profile
from scripts.repair.run_experiment import (
    classify_attempt,
    is_provenance_source_path,
    merge_retrievals,
)
from scripts.repair.summarize import token_pair
from scripts.feedback.repair import (
    InvocationRecorder,
    changed_paths_from_events, codex_usage, prompt, render_context, verify_context_delivery,
)
from scripts.feedback.evaluate import command as evaluation_command
from scripts.feedback.evaluate import parse as evaluation_parse


class AttributionTests(unittest.TestCase):
    def test_profile_patch_bytes_are_not_erased_by_default_arguments(self):
        failure = {
            "exception_types": ["ImportError"],
            "messages": ["cannot import name 'RequiredNode'"],
            "failing_tests": ["test_import (unittest.loader._FailedTest)"],
        }
        profile = build_profile(
            failure,
            changed_files=["pkg/source.py"],
            evidence_files=["pkg/source.py"],
            patch_bytes=300,
            timed_out=True,
        )
        result = classify(failure, profile=profile)
        self.assertEqual(result.category, PATCH_ERROR)
        self.assertNotIn("no source patch was produced", result.evidence)

    def test_django_docstring_f2p_uses_test_patch_selector_and_unique_method(self):
        gold = {
            "repo": "django/django",
            "fail_to_pass": ["post_processing behaves correctly."],
            "pass_to_pass": [],
            "test_patch": (
                "diff --git a/tests/staticfiles_tests/test_storage.py "
                "b/tests/staticfiles_tests/test_storage.py\n"
                "--- a/tests/staticfiles_tests/test_storage.py\n"
                "+++ b/tests/staticfiles_tests/test_storage.py\n"
                "@@ -203,2 +203,3 @@ def test_post_processing(self):\n"
            ),
        }
        cmd, selector = evaluation_command(gold)
        self.assertEqual(selector, "staticfiles_tests.test_storage")
        self.assertIn(selector, cmd)
        parsed = evaluation_parse(
            cmd,
            "test_post_processing (staticfiles_tests.test_storage.StorageTests)\n"
            "post_processing behaves correctly. ... ok\n",
            gold,
        )
        self.assertTrue(parsed["resolved"])

    def test_django_docstrings_do_not_cross_match_similar_tests(self):
        gold = {
            "repo": "django/django",
            "fail_to_pass": ["post_processing behaves correctly."],
            "pass_to_pass": ["post_processing indicates the origin of the error when it fails."],
            "test_patch": "--- a/tests/staticfiles_tests/test_storage.py\n",
        }
        stdout = (
            "test_post_processing (staticfiles_tests.test_storage.StorageTests)\n"
            "post_processing behaves correctly. ... FAIL\n"
            "test_post_processing_failure (staticfiles_tests.test_storage.StorageTests)\n"
            "post_processing indicates the origin of the error when it fails. ... ok\n"
        )
        parsed = evaluation_parse(["python"], stdout, gold)
        self.assertIn(parsed["fail_to_pass"][gold["fail_to_pass"][0]], ("fail", "failed"))
        self.assertTrue(all(value == "passed" for value in parsed["pass_to_pass_ran"].values()))

    def test_provenance_excludes_generated_results_but_keeps_source(self):
        self.assertFalse(is_provenance_source_path("results/repair/run.json"))
        self.assertFalse(is_provenance_source_path("reports/stage2.md"))
        self.assertFalse(is_provenance_source_path(".scratch/run/state.json"))
        self.assertTrue(is_provenance_source_path("scripts/repair/new_runner.py"))

    def test_scratch_only_patch_is_not_reported_as_a_source_edit(self):
        for changed in (["_tmp_proj/repro.py"], [".pytest_cache/v/cache/nodeids"]):
            result = classify(
                {"exception_types": ["AssertionError"],
                 "messages": ["expected alias output"], "traceback_files": [],
                 "failing_tests": ["tests/test_ext.py::test_alias"]},
                changed_files=changed, evidence_files=["pkg/relevant.py"], patch_bytes=400,
            )
            self.assertEqual(result.category, RETRIEVAL_GAP)
            self.assertGreaterEqual(result.confidence, 0.75)

    def test_empty_patch_with_existing_evidence_requests_retrieval(self):
        failure = {"exception_types": ["AssertionError"], "messages": ["wrong output"],
                   "traceback_files": [], "failing_tests": ["x"]}
        result = classify(failure, evidence_files=["pkg/a.py"], patch_bytes=0)
        self.assertEqual(result.category, RETRIEVAL_GAP)
        profile = build_profile(failure, evidence_files=["pkg/a.py"])
        decision = decide_action(result, profile, 1, 0)
        self.assertEqual(decision.action, RETRIEVE)

    def test_d_plus_prefers_patch_retry_for_empty_or_low_confidence_gap(self):
        failure = {"exception_types": ["AssertionError"], "messages": ["wrong output"],
                   "traceback_files": [], "failing_tests": ["tests/test_x.py::test_y"]}
        empty = build_profile(failure, evidence_files=["pkg/a.py"], patch_bytes=0)
        attribution = classify(failure, profile=empty)
        decision = decide_d_plus(attribution, empty, 1, 0)
        self.assertEqual(decision.action, REVISE)
        self.assertFalse(decision.should_retrieve)

        low_gap = classify(
            failure, changed_files=["pkg/unexpected.py"],
            evidence_files=["pkg/retrieved.py"], patch_bytes=50,
        )
        profile = build_profile(
            failure, changed_files=["pkg/unexpected.py"],
            evidence_files=["pkg/retrieved.py"], patch_bytes=50,
        )
        self.assertEqual(decide_d_plus(low_gap, profile, 1, 0).action, REVISE)

    def test_d_plus_allows_one_targeted_retrieval_for_strong_gap(self):
        failure = {"messages": ["wrong output"], "traceback_files": ["pkg/missing.py"],
                   "failing_tests": ["tests/test_x.py::test_y"]}
        profile = build_profile(
            failure, changed_files=["pkg/changed.py"],
            evidence_files=["pkg/changed.py"], patch_bytes=70,
        )
        attribution = classify(failure, profile=profile)
        self.assertEqual(attribution.category, RETRIEVAL_GAP)
        self.assertGreaterEqual(attribution.confidence, 0.76)
        self.assertEqual(decide_d_plus(attribution, profile, 1, 0).action, RETRIEVE)

    def test_concise_feedback_omits_repeated_traceback_context(self):
        feedback = concise_feedback_text({
            "failing_tests": ["test_one", "test_two"],
            "messages": ["AssertionError: expected 2"],
            "traceback_frames": [{"file": "pkg/a.py", "line": 7, "function": "target"}],
        }, ["pkg/a.py"])
        self.assertIn("test_one", feedback)
        self.assertIn("pkg/a.py:7", feedback)
        self.assertLess(len(feedback), 600)

    def test_test_only_patch_is_a_patch_error_even_with_unknown_text(self):
        failure = {"messages": ["wrong behavior"], "traceback_files": [],
                   "failing_tests": ["tests/test_pkg.py::test_case"]}
        result = classify(
            failure, changed_files=["tests/test_pkg.py"], patch_bytes=20,
        )
        self.assertEqual(result.category, PATCH_ERROR)
        profile = build_profile(failure, changed_files=["tests/test_pkg.py"], patch_bytes=20)
        self.assertEqual(decide_action(result, profile, 1, 0).action, REVISE)

    def test_p2p_regression_after_source_edit_is_strong_patch_evidence(self):
        failure = {"exception_types": ["ModuleNotFoundError"],
                   "messages": ["No module named 'scipy'"],
                   "traceback_files": [], "failing_tests": ["x"]}
        result = classify(
            failure, changed_files=["pkg/lambdify.py"], evidence_files=["pkg/lambdify.py"],
            patch_bytes=300, p2p_regressions=["test_integral"], f2p_passed=1, f2p_total=1,
        )
        self.assertEqual(result.category, PATCH_ERROR)
        self.assertGreaterEqual(result.confidence, 0.90)

    def test_substantive_patch_outside_evidence_is_low_confidence_retrieval_gap(self):
        failure = {"messages": ["wrong output"], "traceback_files": [],
                   "failing_tests": ["x"]}
        result = classify(
            failure, changed_files=["pkg/unexpected.py"],
            evidence_files=["pkg/retrieved.py"], patch_bytes=50,
        )
        self.assertEqual(result.category, RETRIEVAL_GAP)
        self.assertEqual(result.category, "RETRIEVAL_GAP")
        profile = build_profile(
            failure, changed_files=["pkg/unexpected.py"],
            evidence_files=["pkg/retrieved.py"], patch_bytes=50,
        )
        self.assertEqual(decide_action(result, profile, 1, 0).action, RETRIEVE)

    def test_action_and_category_are_separate(self):
        failure = {"messages": ["wrong output"], "traceback_files": [],
                   "failing_tests": ["x"]}
        result = classify(failure, patch_bytes=0)
        empty = build_profile(failure, patch_bytes=0)
        test_only = build_profile(failure, changed_files=["tests/test_x.py"], patch_bytes=30)
        self.assertEqual(result.category, "RETRIEVAL_GAP")
        self.assertEqual(decide_action(result, empty, 1, 0).action, RETRIEVE)
        self.assertEqual(decide_action(result, test_only, 1, 0).action, REVISE)

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "results/repair/final_r3c/artifacts").exists(),
        "real R3c trajectories are not available",
    )
    def test_real_sphinx_trajectories_replay_as_retrieval_gap(self):
        project = Path(__file__).resolve().parents[1]
        task = {"repo": "sphinx-doc/sphinx"}
        roots = {
            "A-native": project / "results/repair/final_r3c/artifacts",
            "B-rrf-once": project / "results/repair/final_r3c/artifacts",
            "C-fixed-second": project / "results/repair/final_r3c/artifacts",
            "D-selective": project / "results/repair/final_r3d/artifacts",
        }
        for arm, root in roots.items():
            attempt = root / "sphinx-doc__sphinx-9229" / arm / "attempt-1"
            classification = classify_attempt(task, attempt, attempt / "retrieval.json")
            self.assertEqual(classification["attribution"]["category"], RETRIEVAL_GAP,
                             msg=arm)
            decision = decide_action(classification["attribution"], classification["profile"], 1, 0)
            self.assertEqual(decision.action, RETRIEVE, msg=arm)

    @unittest.skipUnless(
        (Path(__file__).resolve().parents[1] / "results/repair/final_r3d/artifacts").exists(),
        "real R3d trajectories are not available",
    )
    def test_real_sympy_regression_replays_as_patch_error(self):
        root = Path(__file__).resolve().parents[1] / "results/repair/final_r3d/artifacts"
        attempt = root / "sympy__sympy-23262" / "A-native" / "attempt-1"
        classification = classify_attempt(
            {"repo": "sympy/sympy"}, attempt, attempt / "retrieval.json")
        self.assertEqual(classification["attribution"]["category"], PATCH_ERROR)
        decision = decide_action(classification["attribution"], classification["profile"], 1, 0)
        self.assertEqual(decision.action, REVISE)

    def test_selective_policy_accepts_dict_attribution(self):
        decision = decide_selective(
            {"category": RETRIEVAL_GAP, "confidence": 0.6, "evidence": ["x"],
             "suggested_action": "retrieve"},
            completed_attempts=1,
            supplemental_retrievals=0,
        )
        self.assertEqual(decision.action, RETRIEVE)
        self.assertTrue(decision.should_retrieve)

    def test_environment_failure_is_not_reported_as_search_gap(self):
        result = classify(
            {"exception_types": ["ModuleNotFoundError"], "messages": ["No module named 'pytest'"],
             "traceback_files": [], "failing_tests": ["tests/test_x.py::test_y"]},
            changed_files=["pkg/x.py"], patch_bytes=20,
        )
        self.assertEqual(result.category, ENVIRONMENT_ERROR)
        self.assertFalse(decide_selective(result, 1, 0).should_retrieve)

    def test_traceback_outside_evidence_is_retrieval_gap(self):
        result = classify(
            {"exception_types": ["NameError"], "messages": ["NameError: helper is not defined"],
             "traceback_files": ["pkg/missing.py"], "failing_tests": ["test_case"]},
            changed_files=["pkg/other.py"], evidence_files=["pkg/other.py"], patch_bytes=50,
        )
        self.assertEqual(result.category, RETRIEVAL_GAP)
        self.assertEqual(decide_selective(result, 1, 0).action, RETRIEVE)

    def test_failure_in_changed_file_is_patch_error(self):
        result = classify(
            {"exception_types": ["AssertionError"], "messages": ["expected 2, got 1"],
             "traceback_files": ["pkg/x.py"], "failing_tests": ["test_case"]},
            changed_files=["pkg/x.py"], evidence_files=["pkg/x.py"], patch_bytes=70,
        )
        self.assertEqual(result.category, PATCH_ERROR)
        self.assertEqual(decide_selective(result, 1, 0).action, REVISE)

    def test_patch_trace_takes_precedence_over_unseen_library_frames(self):
        result = classify(
            {"exception_types": ["ValueError"], "messages": ["bad branch selection"],
             "traceback_files": ["pkg/changed.py", "vendor/library.py"],
             "failing_tests": ["test_case"]},
            changed_files=["pkg/changed.py"], evidence_files=["pkg/changed.py"], patch_bytes=70,
        )
        self.assertEqual(result.category, PATCH_ERROR)

    def test_empty_evidence_stays_unknown(self):
        result = classify({}, changed_files=[], evidence_files=[], patch_bytes=0)
        self.assertEqual(result.category, UNKNOWN)

    def test_budgets_terminate_the_state_machine(self):
        result = classify({"failing_tests": ["x"]}, patch_bytes=0)
        self.assertEqual(decide_selective(result, 2, 1).action, STOP)
        self.assertFalse(decide_fixed(2, 1).should_retrieve)
        self.assertEqual(decide_selective(
            classify({"messages": ["docker: Error response from daemon: boom"]}), 1, 0
        ).action, DIAGNOSE)

    def test_supplemental_evidence_is_deduplicated(self):
        first = {"ranked": [{"rank": 1, "path": "pkg/a.py", "score": 1, "snippet": "a"}],
                 "ranked_paths": ["pkg/a.py"], "expanded": [], "expanded_paths": []}
        second = {"label": "a2", "ranked": [
            {"rank": 1, "path": "pkg/a.py", "score": 2, "snippet": "a"},
            {"rank": 2, "path": "pkg/b.py", "score": 1, "snippet": "b"},
        ], "ranked_paths": ["pkg/a.py", "pkg/b.py"], "expanded": [], "expanded_paths": []}
        merged = merge_retrievals(first, second)
        self.assertEqual(merged["ranked_paths"], ["pkg/a.py", "pkg/b.py"])
        self.assertEqual(merged["added_supplemental_paths"], ["pkg/b.py"])

    def test_supplemental_rank_eleven_reaches_second_context(self):
        first = {"ranked": [{"rank": i, "path": f"pkg/initial_{i}.py",
                              "score": 1, "snippet": f"initial {i}"}
                            for i in range(1, 11)],
                 "ranked_paths": [f"pkg/initial_{i}.py" for i in range(1, 11)],
                 "expanded": [], "expanded_paths": []}
        second = {"label": "supplemental", "ranked": [
                      {"rank": 1, "path": "pkg/new.py", "score": 0.5,
                       "snippet": "new evidence"}],
                  "ranked_paths": ["pkg/new.py"], "expanded": [], "expanded_paths": []}
        merged = merge_retrievals(first, second)
        self.assertEqual(merged["ranked_paths"][10], "pkg/new.py")
        self.assertNotIn("pkg/new.py", render_context(merged, 10))
        self.assertIn("pkg/new.py", render_context(merged, 20))

    def test_native_prompt_preserves_codex_search_and_hides_ir_context(self):
        text = prompt("bug", "", None, evidence_mode="native")
        self.assertIn("normal repository search", text)
        self.assertNotIn("Retrieved candidate files", text)

    def test_stop_request_after_soft_deadline_does_not_shorten_hard_deadline(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            recorder = InvocationRecorder(
                out, {"invocation_id": "inv", "started_at": "now"}, 0, 2)
            recorder.started_monotonic -= 2
            proc = type("Proc", (), {"pid": 1, "poll": lambda self: None})()
            recorder.check_timeouts(proc)
            self.assertTrue(recorder._stop_request_recorded)
            self.assertFalse(getattr(recorder, "stop_requested", False))
            events = (out / "invocation_events.jsonl").read_text()
            self.assertIn("STOP_REQUESTED", events)

    def test_s23_context_delivery_checks_keys_are_actually_in_prompt(self):
        injected, error = verify_context_delivery(
            "evidence for r@c:pkg/a.py:target",
            {"delivered_keys": ["r@c:pkg/a.py:target", "r@c:pkg/b.py:missing"]},
        )
        self.assertEqual(injected, ["r@c:pkg/a.py:target"])
        self.assertTrue(error)

    def test_s23_rendered_prompt_is_injected_without_file_limit_truncation(self):
        retrieval = {
            "prompt": "## File + function + relationship evidence\nFunction: `target`",
            "context_ledger": {"delivered_keys": ["r@c:pkg/a.py:target"]},
            "ranked": [],
        }
        context = render_context(retrieval, 0)
        self.assertEqual(context, retrieval["prompt"])
        self.assertIn("Function: `target`", context)

    def test_patch_paths_come_from_structured_file_change_events(self):
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp)
            (workspace / "pkg").mkdir()
            (workspace / "pkg/mod.py").write_text("x = 1\n")
            events = workspace / "events.jsonl"
            events.write_text(
                '{"type":"item.completed","item":{"type":"file_change","changes":['
                '{"path":"' + str(workspace / "pkg/mod.py").replace(chr(92), chr(92) * 2) + '"}]}}\n'
            )
            self.assertEqual(changed_paths_from_events(events, workspace), ["pkg/mod.py"])

    def test_codex_usage_is_exact_only_when_all_turns_complete(self):
        with tempfile.TemporaryDirectory() as temp:
            events = Path(temp) / "events.jsonl"
            events.write_text(
                '{"type":"turn.started"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":100,'
                '"cached_input_tokens":80,"cache_write_input_tokens":3,'
                '"output_tokens":20,"reasoning_output_tokens":5}}\n',
                encoding="utf-8",
            )
            usage = codex_usage(events)
            self.assertEqual(usage["input_tokens"], 100)
            self.assertEqual(usage["cached_input_tokens"], 80)
            self.assertEqual(usage["cache_write_input_tokens"], 3)
            self.assertEqual(usage["token_value_kind"], "exact")

    def test_unfinished_codex_turn_never_reports_zero_usage(self):
        with tempfile.TemporaryDirectory() as temp:
            events = Path(temp) / "events.jsonl"
            events.write_text(
                '{"type":"turn.started"}\n'
                '{"type":"item.completed","item":{"type":"command_execution"}}\n',
                encoding="utf-8",
            )
            usage = codex_usage(events)
            self.assertIsNone(usage["input_tokens"])
            self.assertIsNone(usage["output_tokens"])
            self.assertEqual(usage["token_value_kind"], "missing")

    def test_completed_usage_followed_by_unfinished_turn_is_a_lower_bound(self):
        with tempfile.TemporaryDirectory() as temp:
            events = Path(temp) / "events.jsonl"
            events.write_text(
                '{"type":"turn.started"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":7,'
                '"cached_input_tokens":2,"output_tokens":3,"reasoning_output_tokens":0}}\n'
                '{"type":"turn.started"}\n',
                encoding="utf-8",
            )
            usage = codex_usage(events)
            self.assertEqual(usage["input_tokens"], 7)
            self.assertEqual(usage["token_value_kind"], "lower_bound")

    def test_duplicate_turn_completed_usage_is_not_summed_as_exact(self):
        with tempfile.TemporaryDirectory() as temp:
            events = Path(temp) / "events.jsonl"
            completed = ('{"type":"turn.completed","usage":{"input_tokens":7,'
                         '"cached_input_tokens":2,"output_tokens":3,"reasoning_output_tokens":0}}\n')
            events.write_text('{"type":"turn.started"}\n' + completed + completed,
                              encoding="utf-8")
            usage = codex_usage(events)
            self.assertIsNone(usage["input_tokens"])
            self.assertEqual(usage["usage_status"], "ambiguous_duplicate_turn_completed")
            self.assertEqual(usage["token_value_kind"], "missing")

    def test_summary_preserves_exact_lower_bound_and_missing_token_states(self):
        self.assertEqual(token_pair({"usage": {"input_tokens": 2, "output_tokens": 1,
                                                "token_value_kind": "exact"}}),
                         (2, 1, "exact"))
        self.assertEqual(token_pair({"usage": {"input_tokens": 2, "output_tokens": 1,
                                                "token_value_kind": "lower_bound"}}),
                         (2, 1, "lower_bound"))
        self.assertEqual(token_pair({"usage": {"input_tokens": None, "output_tokens": None}}),
                         (None, None, "missing"))


if __name__ == "__main__":
    unittest.main()

