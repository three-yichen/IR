"""Structure expansion over the LocAgent code graph.

The graph stores one node per file, function and class as ``path:entity``. Expansion
walks imports/invocation edges from the entities of the top-ranked files and returns
neighbouring files with the relation that produced them. Separator strings are
ASCII-only so the payload stays stable across platforms.
"""

from __future__ import annotations

import collections
import re


def _is_test_path(path: str) -> bool:
    return any(part.startswith("test") for part in re.split(r" |_|/", path.lower()))


def file_entities(graph) -> dict[str, list[str]]:
    out: dict[str, list[str]] = collections.defaultdict(list)
    for nid, data in graph.nodes(data=True):
        if data.get("type") in ("function", "class"):
            out[nid.split(":", 1)[0]].append(nid)
    return out


def _file_of(nid: str) -> str:
    return nid.split(":", 1)[0]


def expand_files(
    graph,
    seed_files: list[str],
    hops: int = 1,
    edge_types: tuple[str, ...] = ("imports", "invokes"),
    max_results: int = 10,
) -> list[dict]:
    """BFS from the entities of the seed files, mirroring LocAgent hop semantics."""
    if graph is None or not seed_files:
        return []
    ents = file_entities(graph)
    seed_set = set(seed_files)
    weights: dict[str, float] = collections.defaultdict(float)
    support: dict[str, list[str]] = collections.defaultdict(list)
    best: dict[str, dict] = {}
    frontier = [(nid, 0, seed) for seed in seed_files for nid in ents.get(seed, [])]
    visited: set[str] = set()
    while frontier:
        nid, level, seed = frontier.pop()
        if nid in visited or level >= hops:
            continue
        visited.add(nid)
        for direction in ("forward", "backward"):
            neighbours = graph.successors(nid) if direction == "forward" else graph.predecessors(nid)
            for neigh in neighbours:
                data = graph.get_edge_data(nid, neigh) if direction == "forward" else graph.get_edge_data(neigh, nid)
                if not data:
                    continue
                for edge in data.values():
                    etype = edge.get("type")
                    if etype not in edge_types:
                        continue
                    path = _file_of(neigh)
                    if path in seed_set or _is_test_path(path):
                        continue
                    hop = level + 1
                    weights[path] += 1.0 / hop
                    arrow = "-[%s]->" % etype if direction == "forward" else "<-[%s]-" % etype
                    relation = "%s %s %s" % (_file_of(nid), arrow, path)
                    if len(support[path]) < 4:
                        support[path].append(relation)
                    best.setdefault(
                        path,
                        {
                            "hops": hop,
                            "via": etype,
                            "direction": direction,
                            "from": _file_of(nid),
                            "seed": seed,
                            "anchor": nid,
                            "relation": relation,
                        },
                    )
                    frontier.append((neigh, hop, seed))
    ordered = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[:max_results]
    out = []
    for path, weight in ordered:
        entry = dict(best[path])
        entry.update(
            {
                "path": path,
                "score": round(weight, 3),
                "support": len(support[path]),
                "relations": support[path],
            }
        )
        out.append(entry)
    return out

