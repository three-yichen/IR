"""Observable evidence extraction and the frozen routing table.

Everything here reads only the issue text. Gold file labels, patches and test output
are never consulted, so routing can run before retrieval and can be logged as a
decision. The thresholds below were fixed before the held-out run; see
``ROUTE_VERSION`` in the strategy payload returned by the API.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

ROUTE_VERSION = "route-v2"

BACKTICK_RE = re.compile(r"`([^`]{1,160})`")
PATH_RE = re.compile(
    r"\b[\w.-]+(?:/[\w.-]+)+\.(?:py|pyx|rst|txt|cfg|ini|toml|yaml|yml|json|md)\b"
    r"|\b[\w-]+\.(?:py|pyx)\b"
)
ERROR_RE = re.compile(
    r"\b(AttributeError|TypeError|ValueError|KeyError|IndexError|ImportError|ModuleNotFoundError|"
    r"AssertionError|RuntimeError|NotImplementedError|NameError|SyntaxError|Warning|Error|"
    r"Exception|Traceback)\b"
)
TRACEBACK_RE = re.compile(r'Traceback \(most recent call last\)|File "[^"]+", line \d+')
IDENT_RE = re.compile(r"^[A-Za-z_][\w.]*(?:\(\))?$")


@dataclass
class Evidence:
    chars: int
    words: int
    backticked_spans: int
    backticked_identifiers: int
    code_identifiers: int = 0
    mentioned_paths: list[str] = field(default_factory=list)
    error_keywords: int = 0
    has_traceback: bool = False
    code_fences: int = 0
    exact_anchors: int = 0

    @property
    def anchor_density(self) -> float:
        return round(self.exact_anchors / max(self.words, 1) * 100, 3)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["mentioned_paths"] = data["mentioned_paths"][:5]
        data["anchor_density"] = self.anchor_density
        return data


@dataclass
class Routing:
    rule: str
    strategy: str
    w_bm25: float
    w_dense: float
    reason: str
    version: str = ROUTE_VERSION

    def to_dict(self) -> dict:
        return asdict(self)


def extract(text: str) -> Evidence:
    backticks = [b.strip() for b in BACKTICK_RE.findall(text)]
    identifiers = [b for b in backticks if IDENT_RE.match(b) and not b.endswith((".py", ".rst"))]
    code_identifiers = [b for b in identifiers if is_code_identifier(b)]
    paths = sorted({p.strip(".,;:()") for p in PATH_RE.findall(text)})
    errors = ERROR_RE.findall(text)
    traceback = bool(TRACEBACK_RE.search(text))
    words = len(text.split())
    anchors = (
        (2 if traceback else 0)
        + min(len(paths), 3) * 2
        + min(len(code_identifiers), 5)
        + (1 if errors else 0)
    )
    return Evidence(
        chars=len(text),
        words=words,
        backticked_spans=len(backticks),
        backticked_identifiers=len(identifiers),
        code_identifiers=len(code_identifiers),
        mentioned_paths=paths,
        error_keywords=len(errors),
        has_traceback=traceback,
        code_fences=text.count("```") // 2,
        exact_anchors=anchors,
    )


def is_code_identifier(span: str) -> bool:
    """True for backticked spans that carry symbol-like syntax.

    Generic prose such as a backticked English noun is not treated as a code anchor.
    Underscores, dots, call syntax, camelCase and ALL_CAPS constants are the observable
    cues used here.
    """
    if not IDENT_RE.match(span):
        return False
    if "_" in span or "." in span or "(" in span or ")" in span:
        return True
    if re.search(r"[a-z][A-Z]", span):
        return True
    return span.isupper() and len(span) >= 2


def route(ev: Evidence, dense_available: bool = True) -> Routing:
    """Frozen routing table.

    R1 lexical-first: strong, syntax-bearing code anchors (three or more code symbols,
    a traceback with a symbol, or a path plus two symbols) tilt the fusion toward BM25.
    R2 semantic-first: a very long behaviour description (>=300 words) with no paths,
    errors or symbols. Dense similarity dominates.
    R3 hedged fusion: everything else keeps the 0.5/0.5 default so one weak signal does
    not dominate.
    """
    if (
        ev.code_identifiers >= 3
        or (ev.has_traceback and ev.code_identifiers >= 1)
        or (ev.mentioned_paths and ev.code_identifiers >= 2)
    ):
        routing = Routing(
            rule="R1",
            strategy="lexical-first",
            w_bm25=0.7,
            w_dense=0.3,
            reason=(
                "strong code anchors "
                f"(code_symbols={ev.code_identifiers}, traceback={ev.has_traceback}, "
                f"paths={len(ev.mentioned_paths)})"
            ),
        )
    elif (
        ev.code_identifiers <= 1
        and not ev.mentioned_paths
        and ev.error_keywords == 0
        and not ev.has_traceback
        and ev.words >= 300
    ):
        routing = Routing(
            rule="R2",
            strategy="semantic-first",
            w_bm25=0.3,
            w_dense=0.7,
            reason=(
                "behaviour description without code anchors "
                f"(code_symbols={ev.code_identifiers}, words={ev.words})"
            ),
        )
    else:
        routing = Routing(
            rule="R3",
            strategy="hedged-fusion",
            w_bm25=0.5,
            w_dense=0.5,
            reason=(
                "mixed or weak evidence, keeping balanced fusion "
                f"(code_symbols={ev.code_identifiers}, "
                f"error_keywords={ev.error_keywords}, words={ev.words})"
            ),
        )
    if not dense_available and routing.w_dense > 0:
        routing = Routing(
            rule=routing.rule,
            strategy="lexical-fallback",
            w_bm25=1.0,
            w_dense=0.0,
            reason=routing.reason + "; dense embeddings unavailable, falling back to BM25",
        )
    return routing


def signals(ev: Evidence) -> list[dict]:
    """Compact signal list used by the web UI."""
    return [
        {"name": "traceback", "value": ev.has_traceback, "detail": "traceback / File line"},
        {"name": "file paths", "value": len(ev.mentioned_paths), "detail": ", ".join(ev.mentioned_paths[:2])},
        {"name": "code symbols", "value": ev.code_identifiers, "detail": "syntax-bearing backticks"},
        {"name": "error keywords", "value": ev.error_keywords, "detail": "exception names"},
        {"name": "words", "value": ev.words, "detail": f"{ev.exact_anchors} exact anchors"},
    ]


FIXED_WEIGHTS = {
    "bm25": (1.0, 0.0),
    "dense": (0.0, 1.0),
    "fuse": (0.5, 0.5),
    "protected": (0.5, 0.5),
    "confidence": (0.5, 0.5),
    "selective": (0.5, 0.5),
}

METHOD_LABELS = {
    "bm25": "A. fixed BM25",
    "dense": "B. fixed SWERank dense",
    "fuse": "C. fixed BM25+dense fusion (RRF 0.5/0.5)",
    "adaptive": "D. adaptive evidence routing",
    "protected": "E. protected head fusion",
    "confidence": "F. confidence-weighted fusion",
    "selective": "G. selective fusion",
}

