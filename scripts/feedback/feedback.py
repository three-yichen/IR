"""Turn a real failing test run into retrieval feedback.

Reads the test log produced by scripts/feedback/evaluate.py (never the gold patch) and
extracts: failing test ids, exception types and messages, traceback frames mapped to
repository paths, and the files the first repair attempt touched. Those signals build
the feedback-augmented query and the structural seeds for the second round.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

FAIL_PATTERNS = [
    re.compile(r"^(\w+) \((\S+)\) \.\.\. (FAIL|ERROR)$"),
    re.compile(r"^(FAILED|ERROR) (\S+?)(?: - (.*))?$"),
]
EXC_RE = re.compile(r"^([A-Za-z_.]*(?:Error|Exception|Failure))(?::\s*(.*))?$")
FRAME_RE = re.compile(r'^\s*File "([^"]+)", line (\d+), in (\S+)')
DJANGO_TEST_RE = re.compile(r"^(?:FAIL|ERROR): (\w+) \((\S+)\)")


def repo_relative(path: str, repo_root_hint: str = "/repo") -> str | None:
    p = path.replace("\\", "/")
    for marker in (repo_root_hint + "/", "/repo/", "repo/"):
        idx = p.find(marker)
        if idx >= 0:
            return p[idx + len(marker):]
    return None


def extract(log: str, repo: str) -> dict:
    failing: list[str] = []
    exceptions: list[str] = []
    messages: list[str] = []
    frames: list[dict] = []
    files: list[str] = []
    for raw in log.splitlines():
        line = raw.rstrip()
        for pat in FAIL_PATTERNS:
            m = pat.match(line.strip())
            if m:
                if m.lastindex == 3:
                    failing.append(f"{m.group(1)} ({m.group(2)})")
                else:
                    failing.append(m.group(2).split("::")[-1] if "::" in m.group(2) else m.group(2))
        m = DJANGO_TEST_RE.match(line.strip())
        if m:
            failing.append(f"{m.group(1)} ({m.group(2)})")
        m = FRAME_RE.match(line)
        if m:
            rel = repo_relative(m.group(1))
            frames.append({"file": rel or m.group(1), "line": int(m.group(2)), "function": m.group(3)})
            if rel and rel not in files and (rel.endswith(".py")):
                files.append(rel)
            continue
        m = EXC_RE.match(line.strip())
        if m and not line.startswith(" "):
            if m.group(1) not in ("AssertionError", "Error", "Exception") or True:
                if m.group(1) not in exceptions:
                    exceptions.append(m.group(1))
                if m.group(2) and len(messages) < 8:
                    messages.append(f"{m.group(1)}: {m.group(2)[:300]}")
    failing = list(dict.fromkeys(failing))
    return {
        "repo": repo,
        "failing_tests": failing[:12],
        "exception_types": exceptions[:8],
        "messages": messages,
        "traceback_frames": frames[-25:],
        "traceback_files": [f for f in files if not f.startswith("tests/")][:10],
        "has_feedback": bool(exceptions or failing),
    }


def feedback_text(struct: dict, rank1_changed: list[str], rank1_paths: list[str]) -> str:
    lines = ["The automated test suite was run against your patch and did not pass."]
    if struct["failing_tests"]:
        lines.append("Failing tests:")
        lines += [f"- {t}" for t in struct["failing_tests"]]
    if struct["messages"]:
        lines.append("")
        lines.append("Failure messages:")
        lines += [f"- {m}" for m in struct["messages"]]
    if struct["traceback_frames"]:
        lines.append("")
        lines.append("Relevant traceback frames (repo path:line in function):")
        seen = set()
        for fr in struct["traceback_frames"]:
            key = (fr["file"], fr["function"])
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"- {fr['file']}:{fr['line']} in {fr['function']}")
    if struct["traceback_files"]:
        lines.append("")
        lines.append("Repository files that appear in the traceback but were not in your change set:")
        lines += [f"- {p}" for p in struct["traceback_files"] if p not in rank1_changed]
    if rank1_changed:
        lines.append("")
        lines.append("Files your previous attempt changed: " + ", ".join(rank1_changed))
    return "\n".join(lines)


def concise_feedback_text(struct: dict, rank1_changed: list[str]) -> str:
    """Keep the actionable test signals without replaying the full traceback."""
    lines = []
    if struct.get("failing_tests"):
        lines.append("Failing tests: " + ", ".join(struct["failing_tests"][:6]))
    if struct.get("messages"):
        lines.append("Failure messages: " + " | ".join(struct["messages"][:3]))
    frames = struct.get("traceback_frames") or []
    compact_frames = []
    for frame in frames[-5:]:
        label = f"{frame['file']}:{frame['line']} in {frame['function']}"
        if label not in compact_frames:
            compact_frames.append(label)
    if compact_frames:
        lines.append("Traceback: " + " | ".join(compact_frames))
    if rank1_changed:
        lines.append("Previous patch files: " + ", ".join(rank1_changed[:8]))
    lines.append("Revise only the source patch and retain the supplied evidence.")
    return "\n".join(lines)


def identifiers(struct: dict) -> list[str]:
    ids: list[str] = []
    for fr in struct["traceback_frames"]:
        name = fr["function"]
        if name not in ids and len(name) > 2 and not name.startswith("<"):
            ids.append(name)
    for msg in struct["messages"]:
        for token in re.findall(r"[A-Za-z_][A-Za-z0-9_]{3,}", msg):
            if token not in ids:
                ids.append(token)
    for path in struct["traceback_files"]:
        stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        if stem not in ids and len(stem) > 3:
            ids.append(stem)
    return ids[:24]


def build_query_b(issue: str, struct: dict, rank1_changed: list[str]) -> str:
    ids = identifiers(struct)
    blocks = [issue.strip(), "", "Failure feedback from the failing test run:"]
    if struct["exception_types"] or struct["failing_tests"]:
        blocks.append("Error signals: " + ", ".join(struct["exception_types"] + struct["failing_tests"][:4]))
    if struct["messages"]:
        blocks.append("Messages: " + " | ".join(struct["messages"][:3]))
    if struct["traceback_files"]:
        blocks.append("Code paths in the traceback: " + ", ".join(struct["traceback_files"]))
    if ids:
        blocks.append("Identifiers in the failure path: " + ", ".join(ids))
    if rank1_changed:
        blocks.append("Already modified (fix was insufficient): " + ", ".join(rank1_changed))
    return "\n".join([b for b in blocks if b])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--log", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--issue-file", required=True)
    ap.add_argument("--rank1-changed", default="", help="comma separated repo paths changed by attempt 1")
    ap.add_argument("--rank1-paths", default="", help="comma separated paths returned by retrieval 1")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    log = Path(args.log).read_text(errors="replace")
    struct = extract(log, args.repo)
    changed = [c for c in args.rank1_changed.split(",") if c]
    rank1_paths = [c for c in args.rank1_paths.split(",") if c]
    payload = {
        "signals": struct,
        "feedback_text": feedback_text(struct, changed, rank1_paths),
        "query_b": build_query_b(Path(args.issue_file).read_text(), struct, changed),
        "identifiers": identifiers(struct),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(json.dumps({k: payload[k] for k in ("identifiers",)}, indent=1)[:800])
    print(payload["feedback_text"][:1500])


if __name__ == "__main__":
    main()

