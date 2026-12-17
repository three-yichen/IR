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


def decide_d_plus(
    attribution: Attribution | Mapping,
    profile: FailureProfile | Mapping | None,
    completed_attempts: int,
    supplemental_retrievals: int,
    max_attempts: int = 2,
    max_supplemental_retrievals: int = 1,
) -> Decision:
    """D+ retries from concise test feedback unless evidence is demonstrably missing.

    D's original policy treated every substantive edit outside its initial candidate
    list as a retrieval gap. In the frozen experiment that sent unrelated generated
    edits into another full retrieval. D+ keeps the existing classifier, but requires
    stronger retrieval evidence or an empty source patch before spending that budget.
    """
    attribution = _normalise(attribution)
    if completed_attempts >= max_attempts:
        return Decision(STOP, False, "maximum repair attempts reached")
    if attribution.category == ENVIRONMENT_ERROR:
        return Decision(DIAGNOSE, False, "failure evidence points to the test environment")
    if supplemental_retrievals >= max_supplemental_retrievals:
        return Decision(REVISE, False, "supplemental retrieval budget exhausted")

    if isinstance(profile, Mapping):
        test_only = bool(profile.get("test_changes")) and bool(
            profile.get("no_substantive_patch"))
        no_source = bool(profile.get("no_substantive_patch"))
        source_patch = bool(profile.get("substantive_changes"))
    elif isinstance(profile, FailureProfile):
        test_only = profile.no_substantive_patch and bool(profile.test_changes)
        no_source = profile.no_substantive_patch
        source_patch = bool(profile.substantive_changes)
    else:
        test_only = no_source = source_patch = False

    if test_only:
        return Decision(REVISE, False, "repair product source instead of tests")
    # A missing source patch is the strongest observable retrieval-gap signal.
    # Keep the retry patch-only when the previous invocation timed out, since a
    # second full retrieval would consume the short remaining correction window.
    if no_source:
        return Decision(REVISE, False, "no source patch; retry from concise failure feedback")
    if attribution.category == RETRIEVAL_GAP and attribution.confidence >= 0.75:
        return Decision(RETRIEVE, True,
                        "high-confidence missing evidence justifies one targeted retrieval")
    if attribution.category == RETRIEVAL_GAP:
        return Decision(REVISE, False,
                        "patch-only retry; current evidence is retained")
    if attribution.category == PATCH_ERROR:
        return Decision(REVISE, False, "relevant evidence is present; fix the previous patch")
    return Decision(REVISE, False, "uncertain attribution uses a patch-only retry")

