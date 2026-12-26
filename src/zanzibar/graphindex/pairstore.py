"""The reads of the graph index's stored pairs (who reaches what) that audits and referees make.

One place, so that a change of storage form changes no reader. A read that leaves a pair out
makes a check pass over a store that still allows, so these are pinned against a closure
computed apart from the storage.
"""
# TK-365; plan: docs/tk334-breakdown-2026-12-26.md, row G2. The pin:
# tests/test_tk365_pairstore.py.
from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import NamedTuple

from sqlmodel import Session, col, select

from .models import Edge

class StoredPair(NamedTuple):
    """One stored pair: ``subject_id`` reaches ``object_id`` (node ids), with the counts of
    direct tuples and of derivation paths, and whether the ``and`` / ``but not`` processor
    wrote the direct edge."""
    subject_id: int
    object_id: int
    direct_edge_count: int
    indirect_edge_count: int
    derived: bool


def iter_pairs(session: Session, store_id: str) -> Iterator[StoredPair]:
    """Every pair of the store, in no promised order, by one statement (it reads the whole
    store). No server-side cursor: a session in AUTOCOMMIT, which audits may use, has none."""
    query = (select(Edge.subject_id, Edge.object_id, Edge.direct_edge_count,  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                    Edge.indirect_edge_count, Edge.derived)
             .where(Edge.store_id == store_id))
    # ``session.exec``, not the connection: a session with autoflush on flushes its pending rows.
    for row in session.exec(query):
        yield StoredPair(*row)


def direct_pairs_between(session: Session, store_id: str, ids: Sequence[int],
                         others: Sequence[int]) -> set[tuple[int, int]]:
    """The DIRECT ``(subject_id, object_id)`` pairs that join one of ``ids`` with one of
    ``others``, either way round. Reads only the pairs of those ids."""
    found: set[tuple[int, int]] = set()
    if not others:
        return found
    # Chunked: SQLite's default bound-parameter limit is 999.
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        for s, o in session.exec(
                select(Edge.subject_id, Edge.object_id)
                .where(Edge.store_id == store_id)
                .where(Edge.direct_edge_count > 0)
                .where((col(Edge.subject_id).in_(chunk) & col(Edge.object_id).in_(others))
                       | (col(Edge.object_id).in_(chunk) & col(Edge.subject_id).in_(others)))):
            found.add((s, o))
    return found
