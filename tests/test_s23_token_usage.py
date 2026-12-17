from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.s23.token_usage import aggregate_usage_records, aggregate_usages, cost_per_success, normalize_usage
from scripts.s23.summarize_r2_usage import aggregate_invocation_records, main
from scripts.s23.summarize_d_plus import aggregate_attempt_records


class TokenUsageTests(unittest.TestCase):
    def test_missing_completion_remains_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            path.write_text('{"type":"turn.started"}\n')
            usage = normalize_usage(path)
        self.assertEqual(usage["token_value_kind"], "missing")
        self.assertIsNone(usage["input_tokens"])
        self.assertEqual(aggregate_usages([usage])["total_tokens"], None)

    def test_exact_usage_and_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            path.write_text(
                '{"type":"turn.started"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":10,"reasoning_output_tokens":3}}\n')
            usage = normalize_usage(path)
        self.assertEqual(usage["token_value_kind"], "exact")
        self.assertEqual(usage["total_tokens"], 110)
        self.assertEqual(cost_per_success(aggregate_usages([usage]), 1)["total_tokens"], 110.0)

    def test_r2_usage_summary_is_rebuildable_from_raw_records(self):
        import contextlib
        import io
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt = root / "runs" / "case" / "S23-A" / "attempts" / "attempt-1"
            attempt.mkdir(parents=True)
            (attempt / "invocation.json").write_text(json.dumps({
                "bug_id": "case", "arm": "S23-A", "round": 1,
                "invocation_id": "inv-1"}))
            (attempt / "usage_events.jsonl").write_text(json.dumps({
                "usage": {"input_tokens": 10, "cached_input_tokens": 2,
                          "output_tokens": 3, "reasoning_output_tokens": 0}}) + "\n")
            (attempt / "repair.json").write_text(json.dumps({
                "soft_timed_out": False, "hard_terminated": False}))
            (attempt / "live_usage.json").write_text(json.dumps({"status": "usage_received"}))
            import sys
            old = sys.argv
            try:
                sys.argv = ["summarize_r2_usage", "--run-root", str(root)]
                with contextlib.redirect_stdout(io.StringIO()):
                    main()
            finally:
                sys.argv = old
            rows = (root / "usage_by_invocation.csv").read_text().splitlines()
            self.assertEqual(len(rows), 2)
            self.assertIn("exact", rows[1])

    def test_arm_aggregation_never_reports_partial_totals_as_exact(self):
        exact = {"input_tokens": 10, "cached_input_tokens": 2,
                 "output_tokens": 3, "reasoning_output_tokens": 0,
                 "total_tokens": 13, "token_value_kind": "exact"}
        missing = {"input_tokens": None, "cached_input_tokens": None,
                   "output_tokens": None, "reasoning_output_tokens": None,
                   "total_tokens": None, "token_value_kind": "missing"}
        result = aggregate_invocation_records([exact, missing])
        self.assertEqual(result["token_value_kind"], "missing")
        self.assertIsNone(result["input_tokens"])

    def test_exact_attempt_subtotal_ignores_missing_calls_in_the_same_case(self):
        row = {
            "token_value_kind": "missing", "input_tokens": None,
            "cached_input_tokens": None, "output_tokens": None,
            "total_tokens": None, "exact_calls": 1, "lower_bound_calls": 0,
            "missing_calls": 1, "exact_usage_subtotal": {
                "input_tokens": 100, "cached_input_tokens": 20,
                "output_tokens": 10, "total_tokens": 110,
                "api_equivalent_cost_usd": 0.000351,
                "calls": 1,
            },
            "retrieval_seconds": 0, "retrieval_calls": 0,
            "codex_seconds": 0, "test_seconds": 0, "total_seconds": 0,
            "attempts": 2, "timeouts": 0, "resolved": False, "pass_at_1": False,
        }
        aggregate = aggregate_attempt_records([row])
        self.assertEqual(aggregate["token_value_kind"], "missing")
        self.assertEqual(aggregate["exact_recorded_subtotal"]["total_tokens"], 110)
        self.assertEqual(aggregate["exact_recorded_subtotal"]["calls"], 1)

    def test_invocation_without_usage_is_preserved_as_missing(self):
        import contextlib
        import io
        import json
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt = root / "runs" / "case" / "S23-A" / "attempts" / "attempt-1"
            attempt.mkdir(parents=True)
            (attempt / "invocation.json").write_text(json.dumps({
                "bug_id": "case", "arm": "S23-A", "round": 1,
                "invocation_id": "inv-missing"}))
            old = sys.argv
            try:
                sys.argv = ["summarize_r2_usage", "--run-root", str(root)]
                with contextlib.redirect_stdout(io.StringIO()):
                    main()
            finally:
                sys.argv = old
            rows = (root / "usage_by_invocation.csv").read_text().splitlines()
            self.assertEqual(len(rows), 2)
            self.assertIn("inv-missing", rows[1])
            self.assertIn("missing", rows[1])

    def test_persisted_single_usage_record_is_exact(self):
        records = [{"usage": {"input_tokens": 100, "cached_input_tokens": 20,
                              "output_tokens": 10, "reasoning_output_tokens": 0}}]
        usage = aggregate_usage_records(records)
        self.assertEqual(usage["token_value_kind"], "exact")
        self.assertEqual(usage["total_tokens"], 110)

    def test_multiple_persisted_usage_records_remain_missing(self):
        record = {"usage": {"input_tokens": 100, "cached_input_tokens": 20,
                            "output_tokens": 10, "reasoning_output_tokens": 0}}
        usage = aggregate_usage_records([record, record])
        self.assertEqual(usage["token_value_kind"], "missing")
        self.assertEqual(usage["reason"], "ambiguous_multiple_usage_records")
        self.assertIsNone(usage["input_tokens"])

    def test_duplicate_completion_is_not_double_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.jsonl"
            path.write_text(
                '{"type":"turn.started"}\n'
                '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":10,"reasoning_output_tokens":0}}\n'
                '{"type":"turn.completed","usage":{"input_tokens":100,"cached_input_tokens":20,"output_tokens":10,"reasoning_output_tokens":0}}\n')
            usage = normalize_usage(path)
        self.assertEqual(usage["usage_status"], "ambiguous_duplicate_turn_completed")
        self.assertEqual(usage["token_value_kind"], "missing")
        self.assertIsNone(usage["input_tokens"])


if __name__ == "__main__":
    unittest.main()
