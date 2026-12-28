"""What one write reads and changes of a store's pairs in the set form: ``SetWrites``, the
``pairsets.py`` counterpart of ``pairstore.py::RowPairs``. An ``Overlay`` picks one of the two
from the mark it read with the store lock (``pairform.py``).

Its changes go to all four ``zanzibar_reach_*`` tables through ``PairSets.apply``, each as the
net change of a pair, and a concrete node is in ``zanzibar_reach_family_v2`` from the statement
after its insert to the one before its delete. A raise part way leaves the tables half changed:
the overlay is then torn and the transaction refuses to commit.
"""
# TK-370 (row G7 of docs/tk334-breakdown-2026-12-26.md); what differs from the rows and why:
# docs/tk370-pair-writes-2026-12-26.md. The pins: tests/test_tk370_pair_writes.py.
from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from sqlmodel import Session

from . import core        # a module: ``core.py`` imports this one on its way
from .models import Node
from .pairfacts import SetPairs
from .pairsets import PairSets


def _concrete(nodes: Iterable[Node]) -> list[tuple[int, str, str]]:
    """``(id, type, predicate)`` of the nodes that ``zanzibar_reach_family_v2`` lists."""
    return [(core.persisted_id(n), n.type, n.predicate) for n in nodes if n.wildcard == '']


class SetWrites(SetPairs):
    """``RowPairs`` on ``zanzibar_reach_*``: the reads of ``SetPairs`` and the changes. Only
    inside a write call, which holds the store lock; the ids given are of this store."""

    def __init__(self, session: Session, store_id: str):
        super().__init__(session, store_id)
        self.writer = PairSets(session, store_id)

    def _apply(self, changes: Mapping[tuple[int, int], tuple[int, int]],
               born: Sequence[tuple[int, str, str]] = (),
               died: Sequence[tuple[int, str, str]] = ()) -> None:
        if changes or born or died:
            self.writer.apply(changes, born, died, locked=True)

    def send_stored(self, changed: Collection[Any]) -> list[tuple[int, int]]:
        """Apply the net change of every changed pair (``overlay.Pair``) the database holds.
        ``(subject, object)`` of those that went, or went and came back."""
        stored = [p for p in changed if p.n0 > 0]
        self._apply({(p.s, p.o): (p.d - p.d0, p.n - p.n0) for p in stored
                     if (p.d, p.n) != (p.d0, p.n0)})
        return [(p.s, p.o) for p in stored if p.n == 0 or p.again]

    def send_new(self, changed: Collection[Any]) -> list[tuple[int, int]]:
        """Add the changed pairs the database does not hold. ``(subject, object)`` of the pairs
        that ``RowPairs`` would insert: the new ones and those that went and came back. A
        pair's ``id`` is left alone: only ``RowPairs`` asks for it."""
        self._apply({(p.s, p.o): (p.d, p.n) for p in changed if p.n0 == 0 and p.n > 0})
        return [(p.s, p.o) for p in changed if p.n > 0 and (p.n0 == 0 or p.again)]

    def nodes_born(self, nodes: Sequence[Node]) -> None:
        """These nodes were just inserted and have no pair."""
        self._apply({}, born=_concrete(nodes))

    def nodes_died(self, nodes: Iterable[Node]) -> None:
        """These nodes are about to be deleted. A pair of one that is still stored raises."""
        self._apply({}, died=_concrete(nodes))
