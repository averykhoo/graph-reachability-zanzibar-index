"""A ``check`` read by ONE statement: the node ids are looked up by scalar subqueries of the
statement that reads the pairs and the residue, so at READ COMMITTED the whole answer is of one
moment. Keep it one statement: an id read by an earlier one may be gone, or excluded since.
"""
# TK-380; why one statement and not a build number: docs/tk380-rebuild-span-2026-12-27.md.
from __future__ import annotations

import functools
import json
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (Integer, LargeBinary, String, and_, bindparam, cast, literal_column, null,
                        union_all)
from sqlalchemy import select as _select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col

from . import pairsets
from .models import Node, Residue

#: A node's identity, as ``ReachabilityIndex.resolve_node_ids`` takes it.
Key = tuple[str, str, str, str]          # predicate, type, name, wildcard
#: ``(subject key, object key, only when the subject entity is witnessed)``, as key numbers.
Probe = tuple[int, int, bool]


def _node(i: int) -> Any:
    """The id of key ``i``'s node in the asking store; NULL when there is none."""
    return _select(col(Node.id)).where(
        col(Node.store_id) == bindparam('store'), col(Node.predicate) == bindparam(f'p{i}'),
        col(Node.type) == bindparam(f't{i}'), col(Node.name) == bindparam(f'n{i}'),
        col(Node.wildcard) == bindparam(f'w{i}')).scalar_subquery()


def _witnessed() -> Any:
    """``WildcardIndex._entity_has_witness`` as a condition: the entity has a node that is not a
    bridge-only crossing middle (which has its two bridges and nothing else)."""
    n: Any = aliased(Node)
    middle = and_(n.implicit, n.predicate.in_(bindparam('crossable', expanding=True)),
                  n.reference_count == 2)
    return _select(n.id).where(
        n.store_id == bindparam('store'), n.type == bindparam('wt'), n.name == bindparam('wn'),
        n.wildcard == '', ~middle).exists()


def _values(store_id: str, keys: Sequence[Key]) -> dict[str, Any]:
    values: dict[str, Any] = {'store': store_id, 'chunk_size': 1 << pairsets.LAYOUT.out_bits}
    for i, (predicate, type_, name, wildcard) in enumerate(keys):
        values.update({f'p{i}': predicate, f't{i}': type_, f'n{i}': name, f'w{i}': wildcard})
    return values


def _nothing(type_: Any) -> Any:
    return cast(null(), type_)          # typed, or PostgreSQL refuses the union


def _set_branch(kind: int, s: int, o: int, witnessed: bool) -> Any:
    """``(kind, object id, the chunk of the subject's reach that would hold it)``."""
    out = pairsets._OUT
    object_id = _node(o)
    size = bindparam('chunk_size', type_=Integer)     # the layout may change between calls
    branch = _select(literal_column(str(kind)), object_id, _nothing(String), _nothing(String),
                     _nothing(String), out.c.body).where(
        out.c.subject_id == _node(s), out.c.chunk == object_id.op('/')(size))
    return branch.where(_witnessed()) if witnessed else branch


@functools.lru_cache(maxsize=256)
def _probe_statement(probes: tuple[Probe, ...]) -> Any:
    return union_all(*[_set_branch(0, *probe) for probe in probes])


def _holds(object_id: int, body: bytes) -> bool:
    low = (1 << pairsets.LAYOUT.out_bits) - 1
    return bool(pairsets.decode_bits(body, pairsets.LAYOUT) >> (object_id & low) & 1)


def any_pair(session: Session, store_id: str, keys: Sequence[Key], probes: tuple[Probe, ...],
             witness: dict[str, Any] | None) -> bool:
    """Whether any probe has a pair. ``witness`` binds ``wt``, ``wn`` and ``crossable`` for
    the probes that ask for it."""
    rows = session.execute(_probe_statement(probes),
                           dict(_values(store_id, keys), **(witness or {}))).all()
    return any(_holds(row[1], row[5]) for row in rows)


# --------------------------------------------------------------------------- #
# A derived relation's stored answer: keys 0 (the subject) and 1 (the object)
# --------------------------------------------------------------------------- #

def _residue_branch(subject: bool) -> Any:
    """``(1, subject id, stars, neg, upos)`` of the object's residue."""
    return _select(
        literal_column('1'), _node(0) if subject else _nothing(Integer), col(Residue.stars),
        col(Residue.neg), col(Residue.upos), _nothing(LargeBinary)
    ).where(col(Residue.store_id) == bindparam('store'), col(Residue.object_node_id) == _node(1))


@functools.lru_cache(maxsize=None)
def _derived_statement(subject: bool, edge: bool) -> Any:
    branches = [_residue_branch(subject)]
    if edge:
        branches.append(_set_branch(0, 0, 1, False))
    return union_all(*branches)


def derived(session: Session, store_id: str, keys: Sequence[Key], subject: bool, edge: bool
            ) -> tuple[bool, int | None, set[tuple[str, str]], list[int], list[int]]:
    """``(edge, subject id, stars, neg, upos)`` of a derived relation on the object ``keys[1]``
    for the subject ``keys[0]``. ``subject`` False: no node is looked up for it (a ``'*'``
    name). ``edge``: whether to probe the derived edge too."""
    rows = session.execute(_derived_statement(subject, edge), _values(store_id, keys)).all()
    found, subject_id = False, None
    stars: set[tuple[str, str]] = set()
    neg: list[int] = []
    upos: list[int] = []
    for row in rows:
        if row[0] == 1:
            subject_id = row[1]
            stars = {(t, p) for t, p in json.loads(row[2])}
            neg, upos = json.loads(row[3]), json.loads(row[4])
        elif row[0] == 0:
            found = found or _holds(row[1], row[5])
    return found, subject_id, stars, neg, upos
