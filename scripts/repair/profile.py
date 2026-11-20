"""Observable facts about one failed repair attempt, used by attribution v2.

The profile only looks at material the harness already owns: the patch it captured,
the files the retriever supplied, and the test log. Gold patches and gold file lists
are never inputs.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable, Mapping

# Paths that are scratch output rather than a source edit. Agents in earlier rounds
# wrote reproduction projects next to the checkout; counting those as "the patch
# changed source" was the main source of misattribution.
NOISE_DIRS = (".tmp", "_tmp", ".scratch", "_scratch", "tmp_", "_pytest", "pytest_")
NOISE_SUFFIXES = (".txt", ".log", ".jsonl", ".pickle", ".doctree", ".pyc", ".diff")


@dataclass(frozen=True)
class FailureProfile:
    patch_bytes: int = 0
    changed_files: tuple[str, ...] = ()
    substantive_changes: tuple[str, ...] = ()
    noise_changes: tuple[str, ...] = ()
    test_changes: tuple[str, ...] = ()
    evidence_files: tuple[str, ...] = ()
    evidence_overlap: tuple[str, ...] = ()
    unseen_trace: tuple[str, ...] = ()
    changed_in_trace: tuple[str, ...] = ()
    failing_tests: tuple[str, ...] = ()
    p2p_regressions: tuple[str, ...] = ()
    f2p_passed: int = 0
    f2p_total: int = 0
    new_identifiers: tuple[str, ...] = ()
    timed_out: bool = False

    @property
    def empty_patch(self) -> bool:
        return self.patch_bytes <= 0 and not self.changed_files

    @property
    def scratch_only(self) -> bool:
        return not self.substantive_changes and bool(self.noise_changes)

    @property
    def no_substantive_patch(self) -> bool:
        return not self.substantive_changes

    @property
    def f2p_regressed(self) -> bool:
        return self.f2p_total > 0 and self.f2p_passed < self.f2p_total

    def to_dict(self) -> dict:
        data = asdict(self)
        data.update({"empty_patch": self.empty_patch, "scratch_only": self.scratch_only,
                     "no_substantive_patch": self.no_substantive_patch,
                     "f2p_regressed": self.f2p_regressed})
        return data


def is_noise_path(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    if not parts:
        return True
    head = parts[0]
    if head.startswith(".") or head.startswith("_"):
        return True
    if head in {"tmp", "temp", "out", "build", "dist"}:
        return True
    if any(part.startswith(NOISE_DIRS) for part in parts[:-1]):
        return True
    return path.endswith(NOISE_SUFFIXES)


def test_file_paths(failing_tests: Iterable[str]) -> tuple[str, ...]:
    """Repo-relative test files implied by FAIL_TO_PASS style ids."""
    out: list[str] = []
    for item in failing_tests:
        text = str(item)
        match = re.match(r"^(?:FAILED\s+|ERROR\s+)?([\w./-]+\.py)(?:::.*)?$", text.strip())
        if match:
            path = match.group(1)
            if path not in out:
                out.append(path)
    return tuple(out)


def is_test_path(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    return ("tests" in parts[:-1] or "test" in parts[:-1]
            or name.startswith("test_") or name.endswith("_test.py"))


IDENTIFIER = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]{3,})\b")


def identifiers_in_messages(messages: Iterable[str], limit: int = 8) -> tuple[str, ...]:
    """Names that appear in the failure text and could guide a second search."""
    stop = {"assert", "because", "expected", "actual", "error", "failed", "test", "tests",
            "self", "none", "true", "false", "list", "dict", "which", "where"}
    out: list[str] = []
    for item in messages:
        for name in IDENTIFIER.findall(str(item)):
            low = name.lower()
            if low in stop or len(name) < 4:
                continue
            if name not in out:
                out.append(name)
    return tuple(out[:limit])


def build_profile(failure: Mapping[str, object], changed_files: Iterable[str] = (),
                  evidence_files: Iterable[str] = (), patch_bytes: int = 0,
                  p2p_regressions: Iterable[str] = (), f2p_passed: int = 0,
                  f2p_total: int = 0, timed_out: bool = False) -> FailureProfile:
    changed = tuple(dict.fromkeys(str(p) for p in changed_files if p))
    evidence = tuple(dict.fromkeys(str(p) for p in evidence_files if p))
    tests = test_file_paths(failure.get("failing_tests") or [])
    noise = tuple(p for p in changed if is_noise_path(p))
    test_changes = tuple(p for p in changed if p in tests or is_test_path(p))
    substantive = tuple(p for p in changed if p not in noise and p not in test_changes)
    trace = tuple(dict.fromkeys(str(p) for p in (failure.get("traceback_files") or [])))
    return FailureProfile(
        patch_bytes=int(patch_bytes or 0),
        changed_files=changed,
        substantive_changes=substantive,
        noise_changes=noise,
        test_changes=test_changes,
        evidence_files=evidence,
        evidence_overlap=tuple(p for p in substantive if p in set(evidence)),
        unseen_trace=tuple(p for p in trace if p not in set(evidence)),
        changed_in_trace=tuple(p for p in trace if p in set(changed)),
        failing_tests=tuple(str(x) for x in (failure.get("failing_tests") or [])),
        p2p_regressions=tuple(str(x) for x in p2p_regressions if x),
        f2p_passed=int(f2p_passed or 0),
        f2p_total=int(f2p_total or 0),
        new_identifiers=identifiers_in_messages(failure.get("messages") or []),
        timed_out=bool(timed_out),
    )
