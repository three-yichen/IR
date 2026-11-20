"""Bounded iteration decisions shared by selective repair runs."""

from __future__ import annotations

from collections.abc import Mapping

from dataclasses import asdict, dataclass

from scripts.repair.attribution import (
    ENVIRONMENT_ERROR,
    PATCH_ERROR,
    RETRIEVAL_GAP,
    UNKNOWN,
    Attribution,
)
from scripts.repair.profile import FailureProfile

RETRIEVE = "RETRIEVE_SUPPLEMENTAL_EVIDENCE"
REVISE = "REVISE_PATCH"
DIAGNOSE = "DIAGNOSE_ENVIRONMENT"
STOP = "STOP"


@dataclass(frozen=True)
class Decision:
    action: str
    should_retrieve: bool
    reason: str

    def to_dict(self) -> dict:
        return asdict(self)


def _normalise(attribution: Attribution | Mapping) -> Attribution:
    """Accept either the dataclass or the dict form written into run records."""
    if isinstance(attribution, Mapping):
        return Attribution(
            category=attribution.get("category") or UNKNOWN,
            confidence=float(attribution.get("confidence") or 0.0),
            evidence=tuple(attribution.get("evidence") or ()),
            suggested_action=attribution.get("suggested_action") or "",
        )
    return attribution


def decide_selective(
    attribution: Attribution,
    completed_attempts: int,
    supplemental_retrievals: int,
    max_attempts: int = 2,
    max_supplemental_retrievals: int = 1,
    profile: FailureProfile | Mapping | None = None,
) -> Decision:
    """Backward-compatible entry point for the selective policy."""
    return decide_action(attribution, profile, completed_attempts, supplemental_retrievals,
                         max_attempts, max_supplemental_retrievals)


def decide_action(
    attribution: Attribution | Mapping,
    profile: FailureProfile | Mapping | None,
    completed_attempts: int,
    supplemental_retrievals: int,
    max_attempts: int = 2,
    max_supplemental_retrievals: int = 1,
) -> Decision:
    """Choose an action while keeping the failure category as separate evidence."""
    attribution = _normalise(attribution)
    if completed_attempts >= max_attempts:
        return Decision(STOP, False, "maximum repair attempts reached")
    if attribution.category == ENVIRONMENT_ERROR:
        return Decision(DIAGNOSE, False, "failure evidence points to the test environment")
    if supplemental_retrievals >= max_supplemental_retrievals:
        if attribution.category in (RETRIEVAL_GAP, PATCH_ERROR):
            return Decision(REVISE, False, "supplemental retrieval budget exhausted")
        return Decision(STOP, False, "retrieval budget exhausted and no safe action remains")
    if isinstance(profile, Mapping):
        test_only = bool(profile.get("test_changes")) and bool(
            profile.get("no_substantive_patch"))
        retryable_worktree = bool(profile.get("no_substantive_patch")) and not test_only
    elif isinstance(profile, FailureProfile):
        test_only = profile.no_substantive_patch and bool(profile.test_changes)
        retryable_worktree = profile.no_substantive_patch and not test_only
    else:
        test_only = False
        retryable_worktree = False
    if test_only:
        return Decision(REVISE, False, "the patch changed tests; repair product source instead")
    if retryable_worktree:
        return Decision(RETRIEVE, True,
                        "no substantive source patch exists; use the remaining retrieval budget")
    if attribution.category == RETRIEVAL_GAP:
        if attribution.confidence >= 0.50:
            return Decision(RETRIEVE, True,
                            "failure evidence supports one bounded supplemental retrieval")
        return Decision(REVISE, False, "low-confidence retrieval signal; retry the patch")
    if attribution.category == PATCH_ERROR:
        return Decision(REVISE, False, "relevant evidence is present; fix the previous patch")
    return Decision(REVISE, False, "uncertain attribution uses a bounded patch-only retry")


def decide_fixed(
    completed_attempts: int,
    supplemental_retrievals: int,
    max_attempts: int = 2,
    max_supplemental_retrievals: int = 1,
) -> Decision:
    """The fixed control unconditionally permits one second retrieval."""
    if completed_attempts >= max_attempts:
        return Decision(STOP, False, "maximum repair attempts reached")
    if supplemental_retrievals >= max_supplemental_retrievals:
        return Decision(REVISE, False, "fixed retrieval budget exhausted")
    return Decision(RETRIEVE, True, "fixed policy performs one supplemental retrieval after failure")

