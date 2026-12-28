"""An in-memory referee for the graph index's stored pairs and their counts.

It keeps the multiset of DIRECT edges and computes the closure from it outright on each ask,
never by updating. For a pair ``(s, o)``: the direct count is how many times the edge ``s -> o``
is there; the path count is the number of ALL paths from ``s`` to ``o``, the direct ones
included, an edge that is there ``d`` times being ``d`` different edges. A pair is in the closure
when that number is above 0. Imports nothing from the package; nodes are any hashable values.

Row: TK-372 (step S4). Notes: docs/tk372-count-referee-2026-12-27.md.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from graphlib import TopologicalSorter


def closure(direct: Mapping[tuple, int]) -> dict[tuple, tuple[int, int]]:
    """``{(s, o): (direct count, path count)}``; a cycle raises ``graphlib.CycleError``."""
    into: dict = {}
    for (s, o), d in direct.items():
        if d > 0:
            into.setdefault(o, {})[s] = d
    paths: dict = {}                    # object -> {subject: paths}, filled sources first
    for o in TopologicalSorter(into).static_order():
        total: Counter = Counter()
        for middle, d in into.get(o, {}).items():
            total[middle] += d
            for s, n in paths[middle].items():
                total[s] += n * d
        paths[o] = total
    return {(s, o): (into[o].get(s, 0), n) for o, total in paths.items()
            for s, n in total.items()}


def check(stored: Mapping[tuple, tuple[int, int]], references: Mapping | None = None) -> None:
    """``stored`` must be the closure of its own direct counts. ``references``, when given, is
    ``{node: count}`` for every node and must be the number of direct edges at each: the one
    check here of a direct count against something a store keeps apart from its pairs."""
    want = closure({pair: d for pair, (d, _) in stored.items()})
    wrong = {p: (stored.get(p), want.get(p)) for p in {*stored, *want}
             if stored.get(p) != want.get(p)}
    assert not wrong, ('referee: pair -> (stored, computed)', dict(sorted(wrong.items())[:5]))
    if references is None:
        return
    degree: Counter = Counter()
    for (s, o), (d, _) in stored.items():
        degree[s] += d
        degree[o] += d
    assert set(degree) <= set(references), ('referee: pairs of unknown nodes',)
    wrong = {n: (c, degree[n]) for n, c in references.items() if c != degree[n]}
    assert not wrong, ('referee: node -> (reference count, direct edges)',
                       dict(sorted(wrong.items())[:5]))


class DirectEdges:
    """The direct edges a history has written: a multiset."""

    def __init__(self):
        self.edges: Counter = Counter()

    def add(self, s, o) -> None:
        self.edges[s, o] += 1

    def remove(self, s, o) -> None:
        assert self.edges[s, o] > 0, (s, o)
        self.edges[s, o] -= 1
        if not self.edges[s, o]:
            del self.edges[s, o]

    def remove_node(self, node) -> None:
        for pair in [p for p in self.edges if node in p]:
            del self.edges[pair]

    def nodes(self) -> set:
        return {n for pair in self.edges for n in pair}

    def pairs(self) -> dict[tuple, tuple[int, int]]:
        return closure(self.edges)


class RefereePairs:
    """The reads of ``RowPairs`` and ``SetPairs``, by the same names, over ``{(subject id,
    object id): (direct count, path count)}``; ``nodes``: ``{id: (type, predicate, name)}``,
    asked by ``reached`` alone. A pair row has ``None`` for its key and ``False`` for
    ``derived``."""

    def __init__(self, pairs: Mapping[tuple[int, int], tuple[int, int]],
                 nodes: Mapping[int, tuple[str, str, str]] | None = None):
        self.pairs, self.nodes = dict(pairs), dict(nodes or {})

    def _rows(self, keep, limit=None) -> list:
        rows = [(None, s, o, d, n, False) for (s, o), (d, n) in sorted(self.pairs.items())
                if keep(s, o, d)]
        return rows if limit is None else rows[:limit]

    def into(self, objects, limit=None):
        return self._rows(lambda s, o, d: o in set(objects), limit)

    def out_of(self, subjects, limit=None):
        return self._rows(lambda s, o, d: s in set(subjects), limit)

    def direct_into(self, objects):
        return self._rows(lambda s, o, d: o in set(objects) and d > 0)

    def block(self, subjects, objects):
        return self._rows(lambda s, o, d: s in set(subjects) and o in set(objects))

    def paths_into(self, o):
        return [(r[1], r[4]) for r in self.into([o])]

    def paths_out_of(self, s):
        return [(r[2], r[4]) for r in self.out_of([s])]

    def direct_touching(self, node_id):
        return [r[1:4] for r in self._rows(lambda s, o, d: d > 0 and node_id in (s, o))]

    def sizes(self, objects, subjects):
        for side, ids, end in ((0, objects, 1), (1, subjects, 0)):
            held = Counter(pair[end] for pair in self.pairs)
            yield from ((side, i, held[i]) for i in ids if held[i])

    def direct_sums_out(self, subjects):
        held: Counter = Counter()
        for (s, _), (d, _n) in self.pairs.items():
            held[s] += d
        return [(s, held[s]) for s in subjects if held[s]]

    def direct_counts_into(self, objects):
        held = Counter(o for (_, o), (d, _n) in self.pairs.items() if d)
        return [(o, held[o]) for o in objects if held[o]]

    def largest_paths(self, subjects, objects):
        return max((r[4] for r in self.block(subjects, objects)), default=0)

    def reached(self, sources, object_type, predicate):
        return [(s, o, self.nodes[o][2]) for _, s, o, *_ in self.out_of(sources)
                if self.nodes[o][:2] == (object_type, predicate)]
