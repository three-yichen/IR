from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.s23.audit_standby import audit


class StandbyAuditTests(unittest.TestCase):
    def test_overlapping_timeout_is_marked_invalid(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            row = {
                "qid": "case", "arm": "S23-A", "attempts": [{
                    "attempt": 1,
                    "repair": {
                        "invocation": {"started_at": "2026-12-08T17:09:14+0800",
                                       "invocation_id": "inv"},
                        "seconds": 5677.5, "timed_out": True,
                        "hard_terminated": True, "codex_status": "timeout_with_patch",
                    },
                    "official": {"resolved": True},
                }],
            }
            (root / "manifest.json").write_text(json.dumps({"rows": [row]}))
            intervals = Path(temporary) / "intervals.json"
            intervals.write_text(json.dumps({"intervals": [{
                "start": "2026-12-08T17:14:23+0800",
                "end": "2026-12-08T18:38:58+0800", "reason": "standby",
            }]}))
            calls, arms = audit(root, intervals)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["classification"], "INVALID_OUTCOME_AND_TIMING")
        self.assertFalse(arms[0]["analysis_eligible"])


if __name__ == "__main__":
    unittest.main()
