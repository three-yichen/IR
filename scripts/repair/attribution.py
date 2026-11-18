"""Deterministic post-failure attribution (never reads Gold or solution data)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable, Mapping

RETRIEVAL_GAP = "RETRIEVAL_GAP"
PATCH_ERROR = "PATCH_ERROR"
ENVIRONMENT_ERROR = "ENVIRONMENT_ERROR"
UNKNOWN = "UNKNOWN"
CATEGORIES = (RETRIEVAL_GAP, PATCH_ERROR, ENVIRONMENT_ERROR, UNKNOWN)

ENV_PATTERNS = (
    re.compile(r"docker: Error response from daemon", re.I),
    re.compile(r"OCI runtime error", re.I),
    re.compile(r"permission denied while trying to connect to the Docker daemon", re.I),
    re.compile(r"No space left on device", re.I),
    re.compile(r"PackageNotFoundError", re.I),
    re.compile(r"DistributionNotFound", re.I),
    re.compile(r"pip(?:_internal)?[^\n]*(?:failed|error)", re.I),
    re.compile(r"Could not find a version that satisfies the requirement", re.I),
    re.compile(r"No module named ['\"](?:pytest|django|sphinx|sympy)['\"]", re.I),
    re.compile(r"command not found: (?:docker|pytest|python)", re.I),
    re.compile(r"test setup failed", re.I),
    re.compile(r"ImportError: lib[^\n]+: cannot open shared object file", re.I),
)

BEHAVIORAL_ERRORS = ("NameError", "AttributeError", "UnboundLocalError")


@dataclass(frozen=True)
class Attribution:
    category: str
    confidence: float
    evidence: tuple[str, ...]
    suggested_action: str

    def to_dict(self) -> dict:
        return asdict(self)


def _unique(items: Iterable[str], limit: int = 10) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out[:limit]


def classify(
    failure: Mapping[str, object],
    changed_files: Iterable[str] = (),
    evidence_files: Iterable[str] = (),
    patch_bytes: int = 0,
) -> Attribution:
    """Classify one failed test run from observable logs and retrieved context.

    The function deliberately takes no Gold paths, Gold patch, or hidden test patch.
    Ambiguous observations remain ``UNKNOWN`` instead of being forced into a
    convenient category.
    """
    changed = _unique(str(x) for x in changed_files)
    evidence = _unique(str(x) for x in evidence_files)
    trace_files = _unique(str(x) for x in (failure.get("traceback_files") or []))
    errors = [str(x) for x in (failure.get("exception_types") or [])]
    messages = "\n".join(str(x) for x in (failure.get("messages") or []))
    failing = [str(x) for x in (failure.get("failing_tests") or [])]
    raw_text = "\n".join([messages, *trace_files, *errors])

    env_matches = [p.pattern for p in ENV_PATTERNS if p.search(raw_text)]
    if env_matches:
        evidence_items = _unique([messages[:240], *errors, *env_matches])
        return Attribution(
            ENVIRONMENT_ERROR,
            0.96,
            tuple(evidence_items),
            "diagnose the test environment; do not spend a retrieval round",
        )

    evidence_set, changed_set = set(evidence), set(changed)
    unseen_trace = [path for path in trace_files if path not in evidence_set]
    changed_trace = [path for path in trace_files if path in changed_set]
    behavioral = [err for err in errors if err in BEHAVIORAL_ERRORS]
    if changed and changed_trace:
        items = [f"patch changed {len(changed)} source file(s)"]
        items += [f"traceback reaches changed file: {p}" for p in changed_trace]
        if behavioral:
            items.append("behavioral failure after patch: " + ", ".join(behavioral))
        if messages:
            items.append(messages[:240])
        return Attribution(
            PATCH_ERROR,
            0.90,
            tuple(_unique(items)),
            "retain the current evidence and repair the patch; skip another retrieval",
        )

    if failing and patch_bytes <= 0 and (not evidence or unseen_trace):
        return Attribution(
            RETRIEVAL_GAP,
            0.82 if not evidence else 0.76,
            tuple(_unique([f"failing test: {failing[0]}", "no source patch was produced", *errors])),
            "extract identifiers and paths from the failure, then retrieve supplemental evidence",
        )

    if unseen_trace:
        return Attribution(
            RETRIEVAL_GAP,
            0.83 if not changed else 0.76,
            tuple(_unique([f"traceback file absent from supplied evidence: {p}" for p in unseen_trace] + errors)),
            "retrieve files and symbols reached by the failure traceback",
        )

    if changed and (changed_trace or patch_bytes > 0):
        items = [f"patch changed {len(changed)} source file(s)"]
        items += [f"traceback reaches changed file: {p}" for p in changed_trace]
        if behavioral:
            items.append("behavioral failure after patch: " + ", ".join(behavioral))
        if messages:
            items.append(messages[:240])
        return Attribution(
            PATCH_ERROR,
            0.90 if changed_trace else 0.72,
            tuple(_unique(items)),
            "retain the current evidence and repair the patch; skip another retrieval",
        )

    return Attribution(
        UNKNOWN,
        0.35,
        tuple(_unique([*errors, *(f"failing test: {x}" for x in failing[:3]), messages[:240]])),
        "inspect the failure manually or run a bounded patch-only retry",
    )

