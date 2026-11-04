"""Tokenizer, Okapi BM25 and snippet extraction shared by the app and the evaluator."""

from __future__ import annotations

import collections
import math
import re

STOPWORDS = set(
    "a an the and or of to in is are was were be been being it its this that these those for with on at by from as"
    " if then else when which who whom whose not no do does did has have had can could should would will may"
    " i you we they he she them their our your my me us but so than too very also into over under about".split()
)

TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*|\d+")
CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    out: list[str] = []
    for raw in TOKEN_RE.findall(text):
        for piece in raw.split("_"):
            for part in CAMEL_RE.findall(piece) or [piece]:
                low = part.lower()
                if len(low) < 2:
                    continue
                if not keep_stopwords and low in STOPWORDS:
                    continue
                out.append(low)
    return out


class BM25:
    """Okapi BM25 over an in-memory document list (k1=1.2, b=0.75)."""

    def __init__(self, docs: list[list[str]], k1: float = 1.2, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.doc_len = [len(d) for d in docs]
        self.avg_len = (sum(self.doc_len) / len(docs)) if docs else 0.0
        self.postings: dict[str, list[tuple[int, int]]] = collections.defaultdict(list)
        for idx, doc in enumerate(docs):
            for term, tf in collections.Counter(doc).items():
                self.postings[term].append((idx, tf))
        self.n_docs = len(docs)

    def scores(self, query: list[str]) -> dict[int, float]:
        out: dict[int, float] = collections.defaultdict(float)
        for term in set(query):
            posting = self.postings.get(term)
            if not posting:
                continue
            idf = math.log(1.0 + (self.n_docs - len(posting) + 0.5) / (len(posting) + 0.5))
            for idx, tf in posting:
                denom = tf + self.k1 * (1 - self.b + self.b * self.doc_len[idx] / self.avg_len)
                out[idx] += idf * tf * (self.k1 + 1) / denom
        return out

    def rank(self, query: list[str], paths: list[str], depth: int) -> list[tuple[str, float]]:
        scores = self.scores(query)
        order = sorted(range(len(paths)), key=lambda i: (-scores.get(i, 0.0), paths[i]))
        return [(paths[i], float(scores.get(i, 0.0))) for i in order[:depth]]

    def matched_terms(self, query: list[str], limit: int = 6) -> list[str]:
        """Query terms that exist in at least one document, ordered by query position."""
        seen: list[str] = []
        for term in query:
            if term in self.postings and term not in seen:
                seen.append(term)
        return seen[:limit]


def snippet(text: str, query: list[str], width: int = 18, max_chars: int = 1600) -> dict:
    """Return the densest window of `width` lines for the query terms.

    This is a display aid only: it never changes ranking. When nothing matches, the
    head of the file is returned so the caller still sees real source code.
    """
    lines = text.splitlines()
    if not lines:
        return {"text": "", "start_line": 0, "matched_terms": []}
    terms = {t for t in query if len(t) > 1}
    hits = [len(terms.intersection(tokenize(line))) for line in lines]
    if not any(hits):
        return {
            "text": "\n".join(lines[:width])[:max_chars],
            "start_line": 1,
            "matched_terms": [],
        }
    window = min(width, len(lines))
    current = sum(hits[:window])
    best, best_start = current, 0
    for start in range(1, len(lines) - window + 1):
        current += hits[start + window - 1] - hits[start - 1]
        if current > best:
            best, best_start = current, start
    first = max(0, best_start - 2)
    chunk = lines[first : first + window + 4]
    found: list[str] = []
    for line in chunk:
        for term in tokenize(line, keep_stopwords=True):
            if term in terms and term not in found:
                found.append(term)
    found = found[:12]
    body = "\n".join(chunk)[:max_chars]
    return {"text": body, "start_line": first + 1, "matched_terms": found}
