"""Render file+function+relationship evidence with exact context accounting."""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from scripts.s23.hybrid import EvidenceRecord

APPROX_CHARS_PER_TOKEN = 4
TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|\S")


def estimate_tokens(text: str) -> int:
    """Conservative proxy for code/English tokenizer context budgeting.

    Counting only lexical tokens badly understates punctuation-heavy code. This
    character-based estimate remains deterministic and deliberately conservative;
    it is never reported as API usage.
    """
    return max(1, (len(text) + 2) // 3 + text.count("\n") // 8)


@dataclass
class LedgerItem:
    evidence_key: str
    path: str
    function_id: str | None
    line_start: int | None
    line_end: int | None
    source: str
    estimated_tokens: int
    retained: bool
    reason: str


@dataclass
class ContextLedger:
    attempt: int
    token_budget: int
    items: list[LedgerItem] = field(default_factory=list)
    omitted: list[dict] = field(default_factory=list)
    delivered_keys: list[str] = field(default_factory=list)
    duplicate_keys: list[str] = field(default_factory=list)

    @property
    def estimated_tokens(self) -> int:
        return sum(item.estimated_tokens for item in self.items if item.retained)

    @property
    def delivered_tokens(self) -> int:
        return self.estimated_tokens

    def to_dict(self) -> dict:
        data = asdict(self)
        data["estimated_tokens"] = self.estimated_tokens
        data["delivered_tokens"] = self.delivered_tokens
        data["repeated_evidence"] = len(self.duplicate_keys)
        data["token_estimation"] = "deterministic_conservative_proxy"
        return data


def evidence_key(item: EvidenceRecord) -> str:
    return item.function_id or f"file:{item.path}:{item.start_line}:{item.end_line}"


def render_item(item: EvidenceRecord, snippet_chars: int | None = None) -> str:
    lines = [f"### {item.path}"]
    lines.append(f"- Evidence ID: `{evidence_key(item)}`")
    if item.qualified_name:
        lines.append(f"- Function: `{item.qualified_name}`")
        lines.append(f"- Lines: {item.start_line}-{item.end_line}")
        lines.append(f"- Signature: `{item.signature}`")
        if item.parent_class:
            lines.append(f"- Parent class: `{item.parent_class}`")
    else:
        lines.append("- File-level fallback: no function record was parsed")
    lines.append("- Module: `" + item.parent_module + "`")
    if item.relations:
        lines.append("- Relationships: " + "; ".join(item.relations[:8]))
    lines.append("- Why relevant: " + "; ".join(item.rationale))
    if item.ranks:
        lines.append("- Signal ranks: " + json.dumps(item.ranks, sort_keys=True))
    if item.snippet:
        snippet = item.snippet if snippet_chars is None else item.snippet[:snippet_chars]
        lines += ["```python", snippet, "```"]
    elif item.evidence_kind == "file_reference":
        lines.append("- File reference only; the relevant callable was not retained.")
    return "\n".join(lines)


def render_evidence(records: list[EvidenceRecord], *, budget: int, attempt: int,
                    prior_delivered: set[str] | None = None,
                    include_full_file: bool = True,
                    mandatory_keys: set[str] | None = None,
                    snippet_chars: int | None = None) -> tuple[str, ContextLedger]:
    """Pack unique evidence into a fixed budget; later rounds prefer increments."""
    prior = prior_delivered or set()
    mandatory = mandatory_keys or set()
    ledger = ContextLedger(attempt=attempt, token_budget=budget)
    chosen: list[str] = []
    seen: set[str] = set()
    ordered = sorted(records, key=lambda item: (
        evidence_key(item) not in mandatory,
        evidence_key(item) in prior,
        item.evidence_kind == "test",
        -item.final_score,
    ))
    for item in ordered:
        key = evidence_key(item)
        if key in seen:
            ledger.duplicate_keys.append(key)
            continue
        seen.add(key)
        block = render_item(item, snippet_chars=snippet_chars)
        tokens = estimate_tokens(block)
        # A caller may pin the highest-ranked primary function from each file.
        # It still counts against the budget, but a weaker function cannot crowd
        # it out through ordering or prompt prose.
        retained = ledger.estimated_tokens + tokens <= budget
        ledger.items.append(LedgerItem(
            evidence_key=key, path=item.path, function_id=item.function_id,
            line_start=item.start_line, line_end=item.end_line,
            source="new" if key not in prior else "retained",
            estimated_tokens=tokens, retained=retained,
            reason="fits context budget" if retained else "excluded by token budget",
        ))
        if retained:
            chosen.append(block)
            ledger.delivered_keys.append(key)
        else:
            ledger.omitted.append({"evidence_key": key, "estimated_tokens": tokens,
                                   "reason": "token_budget"})
    if not chosen:
        # The issue and task instructions still need a valid prompt. Do not add a fake
        # evidence entry to the ledger; report an empty delivered set honestly.
        return "(no evidence fits the configured context budget)", ledger
    return "\n\n".join(chosen), ledger


def render_repair_prompt(issue: str, evidence: str, feedback: str | None,
                         evidence_mode: str = "ir",
                         task_label: str = "S23") -> str:
    parts = ["You are fixing a real bug in the Python repository at the current working directory.",
             "", "## Issue report", issue.strip(), ""]
    if evidence_mode == "native":
        parts += ["## Code search",
                  "No external IR candidates are supplied. Use your normal repository search and read tools.", ""]
    else:
        parts += ["## File + function + relationship evidence", evidence.strip(), ""]
    if feedback:
        parts += ["## Result of your previous attempt (real test run)", feedback.strip(), ""]
    parts += ["## Task",
              "The current repository is the entire available experiment. Do not inspect parent directories, other runs, hidden test patches, or results from another arm.",
              "Do not inspect installed packages outside this repository, search the machine for Python environments or build artifacts, build the project, or run its test suite.",
              "Use the supplied evidence to identify the target function and its callers/callees.",
              "Keep the change minimal and do not reformat unrelated code. When you are done, stop."]
    return "\n".join(parts)
