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
) -> Decision:
    """Choose the next action using only attribution and explicit budgets."""
    attribution = _normalise(attribution)
    if completed_attempts >= max_attempts:
        return Decision(STOP, False, "maximum repair attempts reached")
    if supplemental_retrievals >= max_supplemental_retrievals:
        if attribution.category in (RETRIEVAL_GAP, PATCH_ERROR):
            return Decision(REVISE, False, "supplemental retrieval budget exhausted")
        return Decision(STOP, False, "retrieval budget exhausted and no safe action remains")
    if attribution.category == ENVIRONMENT_ERROR:
        return Decision(DIAGNOSE, False, "failure evidence points to the test environment")
    if attribution.category == RETRIEVAL_GAP:
        return Decision(RETRIEVE, True, "failure trace exposes code outside the supplied evidence")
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

