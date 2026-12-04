from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.s23.token_usage import aggregate_usages, cost_per_success, normalize_usage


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
