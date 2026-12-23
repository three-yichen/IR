from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from codeir.config import DEFAULT_DENSE_MODEL, Settings


ROOT = Path(__file__).resolve().parents[1]


def test_dense_model_default_is_portable_and_can_be_disabled():
    assert Settings(dense_model="").resolved_dense_model() == DEFAULT_DENSE_MODEL
    assert Settings(dense_model="Salesforce/SweRankEmbed-Small").resolved_dense_model() == DEFAULT_DENSE_MODEL
    assert Settings(dense_model="off").resolved_dense_model() is None


def test_runtime_bootstrap_check_is_machine_readable():
    proc = subprocess.run(
        [sys.executable, str(ROOT / "codeir" / "bootstrap.py"), "--check"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    payload = json.loads(proc.stdout)
    assert proc.returncode == 0
    assert payload["core_ready"] is True
    assert payload["ready"] is True


def test_orderflow_bundle_contains_three_revisions(tmp_path: Path):
    bundle = ROOT / "examples" / "orderflow-demo.bundle"
    target = tmp_path / "orderflow"
    proc = subprocess.run(
        ["git", "clone", "--quiet", str(bundle), str(target)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    log = subprocess.run(
        ["git", "-C", str(target), "log", "--format=%H", "--reverse"],
        capture_output=True, text=True, check=True,
    ).stdout.splitlines()
    assert log == [
        "a35e1efc1e69c4abf62b79495e8df31753c915c4",
        "1d34a3300b5087e86d4da0fb5a9973ae4cef6eab",
        "33317b4846f1ac854bf8298dc7083311945a0b7d",
    ]
