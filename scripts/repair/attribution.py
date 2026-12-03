"""Deterministic post-failure attribution (never reads Gold or solution data)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Iterable, Mapping

from scripts.repair.profile import FailureProfile, build_profile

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
    *,
    profile: FailureProfile | None = None,
    p2p_regressions: Iterable[str] = (),
    f2p_passed: int = 0,
    f2p_total: int = 0,
    timed_out: bool = False,
) -> Attribution:
    """Classify one failed test run from observable logs and retrieved context.

    The function deliberately takes no Gold paths, Gold patch, or hidden test patch.
    Ambiguous observations remain ``UNKNOWN`` instead of being forced into a
    convenient category.
    """
    if profile is None:
        profile = build_profile(
            failure, changed_files=changed_files, evidence_files=evidence_files,
            patch_bytes=patch_bytes, p2p_regressions=p2p_regressions,
            f2p_passed=f2p_passed, f2p_total=f2p_total, timed_out=timed_out,
        )
    # A supplied profile is the authoritative snapshot of the attempt. The
    # keyword defaults remain for direct calls, but must not erase patch evidence
    # already recorded in the profile.
    effective_patch_bytes = int(profile.patch_bytes)
    changed = list(profile.changed_files)
    evidence = list(profile.evidence_files)
    trace_files = list(profile.unseen_trace) + list(profile.changed_in_trace)
    errors = [str(x) for x in (failure.get("exception_types") or [])]
    messages = "\n".join(str(x) for x in (failure.get("messages") or []))
    failing = list(profile.failing_tests)
    raw_text = "\n".join([messages, *trace_files, *errors])

    # A P2P regression after a source edit is direct evidence of a faulty patch.
    if profile.p2p_regressions and profile.substantive_changes:
        return Attribution(
            PATCH_ERROR,
            0.93,
            tuple(_unique([
                f"patch changed {len(profile.substantive_changes)} source file(s)",
                "P2P regression: " + ", ".join(profile.p2p_regressions[:3]),
                messages[:240],
            ])),
            "revise the patch; the edit introduced a regression",
        )

    env_matches = [p.pattern for p in ENV_PATTERNS if p.search(raw_text)]
    if env_matches:
        evidence_items = _unique([messages[:240], *errors, *env_matches])
        return Attribution(
            ENVIRONMENT_ERROR,
            0.96,
            tuple(evidence_items),
            "diagnose the test environment; do not spend a retrieval round",
        )

    unseen_trace = list(profile.unseen_trace)
    changed_trace = list(profile.changed_in_trace)
    behavioral = [err for err in errors if err in BEHAVIORAL_ERRORS]

    if (failing or profile.f2p_regressed) and profile.no_substantive_patch:
        failing_label = (failing[0] if failing
                         else f"F2P {profile.f2p_passed}/{profile.f2p_total} passed")
        if profile.empty_patch:
            return Attribution(
                RETRIEVAL_GAP,
                0.85,
                tuple(_unique([f"failing test: {failing_label}",
                               "no source patch was produced", *errors])),
                "retrieve supplemental evidence before retrying",
            )
        if profile.scratch_only:
            return Attribution(
                RETRIEVAL_GAP,
                0.78,
                tuple(_unique([f"failing test: {failing_label}",
                               f"{len(profile.noise_changes)} scratch/output paths changed",
                               "no substantive source file was changed", *errors])),
                "discard the scratch-only edit and retrieve relevant source evidence",
            )
        if profile.test_changes:
            return Attribution(
                PATCH_ERROR,
                0.70,
                tuple(_unique([f"failing test: {failing_label}",
                               "the patch changed tests, which evaluation restores",
                               *profile.test_changes[:3]])),
                "repair product source instead of tests",
            )

    if profile.substantive_changes and changed_trace:
        items = [f"patch changed {len(profile.substantive_changes)} source file(s)"]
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

    if failing and effective_patch_bytes <= 0 and (not evidence or unseen_trace):
        return Attribution(
            RETRIEVAL_GAP,
            0.82 if not evidence else 0.76,
            tuple(_unique([f"failing test: {failing[0]}", "no source patch was produced", *errors])),
            "extract identifiers and paths from the failure, then retrieve supplemental evidence",
        )

    if unseen_trace:
        return Attribution(
            RETRIEVAL_GAP,
            0.83 if not profile.substantive_changes else 0.76,
            tuple(_unique([f"traceback file absent from supplied evidence: {p}" for p in unseen_trace] + errors)),
            "retrieve files and symbols reached by the failure traceback",
        )

    if profile.substantive_changes:
        if evidence and not profile.evidence_overlap:
            return Attribution(
                RETRIEVAL_GAP,
                0.62,
                tuple(_unique([
                    "source patch does not overlap supplied retrieval evidence",
                    "changed: " + ", ".join(profile.substantive_changes[:3]),
                    "retrieved: " + ", ".join(evidence[:3]),
                    messages[:240],
                ])),
                "consider one bounded supplemental retrieval",
            )
        items = [f"patch changed {len(profile.substantive_changes)} source file(s)"]
        if profile.evidence_overlap:
            items.append("patch overlaps supplied evidence: " + ", ".join(profile.evidence_overlap[:3]))
        if messages:
            items.append(messages[:240])
        return Attribution(
            PATCH_ERROR,
            0.85 if profile.evidence_overlap else 0.70,
            tuple(_unique(items)),
            "retain the current evidence and repair the patch; skip another retrieval",
        )

    return Attribution(
        UNKNOWN,
        0.35,
        tuple(_unique([*errors, *(f"failing test: {x}" for x in failing[:3]), messages[:240]])),
        "inspect the failure manually or run a bounded patch-only retry",
    )

