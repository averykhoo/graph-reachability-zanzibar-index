"""The numbers behind ``Store.lookup_bitmap``: one integer per entity name of a graph index.

``GRAPH_ID_MAP`` names the two tables. Their contract is ``zanzibar.bitmap_lookup.IdMapTable``'s:
within one generation a name keeps its number, and no number goes to a second name. It is kept
like this:

* A name gets its number in the transaction that creates its first node: the write itself, or
  the ``catch_up`` that applies it. A rollback takes both back.
* No row is deleted when the name's last tuple goes.
* ``build_index`` and ``rebuild_index`` delete all rows of the index and number the names
  afresh, under a new random generation, in the build's own transaction.

A database made before these tables existed needs ``SQLModel.metadata.create_all(engine)`` once
(``Store`` raises ``TablesNotCreated`` until then). The next ``Store`` open numbers the names
that have no number, so names written later by an older version of the library, which knows no
map, are caught by the open after that. Until then such a name is listed in ``unmapped`` where it
is allowed, and refused with a ``ValueError`` where it would have to be excluded. It is never
shown to someone who may not see it.

Someone who drives ``WildcardIndex`` without a ``Store`` calls ``open_id_map`` once.
"""
# Provenance: docs/roaring-build-plan-2026-12-23.md stage G1 and its map contract; the single
# insert is overlay.py::Overlay._name_entities. Pinned by tests/test_tk318_lookup_bitmap.py.
from __future__ import annotations

import secrets
from array import array
from typing import Any, cast

from pyroaring import BitMap
from sqlalchemy import CursorResult, String, bindparam, delete, func, insert, literal, select, text
from sqlmodel import Session

from zanzibar._autoflush import own_autoflush
from zanzibar.bitmap_lookup import IdMapTable

from . import pairreads
from .core import ReachabilityIndex, analyze_table, is_read_only
from .models import IndexEntity, IndexGeneration, Node

_ENTITY: Any = IndexEntity.__table__            # type: ignore[attr-defined]
_GENERATION: Any = IndexGeneration.__table__    # type: ignore[attr-defined]
_NODE: Any = Node.__table__                     # type: ignore[attr-defined]

GRAPH_ID_MAP = IdMapTable(_ENTITY, _GENERATION)


def _nodes_without_a_number(store_id: str) -> Any:
    named = select(literal(1)).where(
        _ENTITY.c.store_id == store_id, _ENTITY.c.type == _NODE.c.type,
        _ENTITY.c.name == _NODE.c.name).correlate(_NODE).exists()
    return select(_NODE.c.type, _NODE.c.name).where(
        _NODE.c.store_id == store_id, _NODE.c.wildcard == '', ~named)


@own_autoflush(lambda idx: idx.session)
def open_id_map(idx: ReachabilityIndex) -> None:
    """Make sure the index has a generation and every name in it a number. The caller commits.

    Costs one statement when nothing is missing. On a read-only connection what is missing
    stays missing."""
    generation, gap = idx.session.execute(select(
        select(_GENERATION.c.generation).where(
            _GENERATION.c.store_id == idx.store_id).scalar_subquery(),
        _nodes_without_a_number(idx.store_id).exists())).one()
    if (generation is None or gap) and not is_read_only(idx.session):
        complete_id_map(idx)


def complete_id_map(idx: ReachabilityIndex, *, bulk_loaded: bool = False) -> None:
    """Start a generation if there is none, then number every name that has none."""
    idx._lock_store()
    session, store_id = idx.session, idx.store_id
    if session.execute(select(_GENERATION.c.store_id).where(
            _GENERATION.c.store_id == store_id)).first() is None:
        _new_generation(idx)
    new = _nodes_without_a_number(store_id).distinct().subquery()
    last = select(func.max(_ENTITY.c.ordinal)).where(
        _ENTITY.c.store_id == store_id, _ENTITY.c.type == new.c.type
        ).correlate(new).scalar_subquery()
    place = func.row_number().over(partition_by=new.c.type, order_by=new.c.name)   # from 1
    added = cast(CursorResult, session.execute(insert(_ENTITY).from_select(
        ['store_id', 'type', 'name', 'ordinal'],
        select(literal(store_id, String), new.c.type, new.c.name,
               func.coalesce(last, -1) + place)))).rowcount
    if added or bulk_loaded:
        analyze_table(session, _ENTITY.name)


def restart_id_map(idx: ReachabilityIndex) -> None:
    """Forget every number of the index and start a new generation, for a build that is about
    to load the names again."""
    idx._lock_store()
    for table in (_ENTITY, _GENERATION):
        idx.session.execute(delete(table).where(table.c.store_id == idx.store_id))
    _new_generation(idx)


def _new_generation(idx: ReachabilityIndex) -> None:
    # Random, not counted: after a restored backup a count could name another numbering.
    idx.session.execute(insert(_GENERATION).values(
        store_id=idx.store_id, generation=secrets.randbits(63)))


def numbers_of(session: Session, store_id: str, ids: BitMap, type_: str, predicate: str
               ) -> tuple[int | None, array[int], list[str], int]:
    """``(generation, ordinals, names without one, ids gone)`` of the concrete
    ``(type_, predicate)`` node ids ``ids``, by one join that names only what has no ordinal.

    Each statement reads a node, its ordinal and the generation at one moment, and a node keeps
    its name for life and its id is never reused, so ids read by an earlier statement are
    numbered truly or counted as gone (TK-381). ``generation`` is None when nothing was
    read, or when two statements saw two generations."""
    if not ids:
        return None, array('I'), [], 0
    columns = ('select g.generation, n.id, e.ordinal, '
               f'case when e.ordinal is null then n.name end from {_NODE.name} as n '
               f'cross join {_GENERATION.name} as g left join {_ENTITY.name} as e on '
               'e.store_id = :store and e.type = :t and e.name = n.name '
               'where g.store_id = :store and ')
    values = dict(store=store_id, t=type_, p=predicate)
    ordinals = array('I')
    nameless: list[str] = []
    generations: set[int] = set()
    found = 0

    def take(generation: int, ordinal: int | None, name: str | None) -> None:
        nonlocal found
        found += 1
        generations.add(generation)
        if ordinal is None:
            nameless.append(cast(str, name))
        else:
            ordinals.append(ordinal)

    # Row by row: an answer may be most of a large relation.
    if pairreads.is_dense(session, store_id, ids, type_, predicate):
        for generation, id_, ordinal, name in session.execute(text(
                columns + "n.store_id = :store and n.predicate = :p and n.type = :t and "
                "n.wildcard = ''"), values):
            if id_ in ids:
                take(generation, ordinal, name)
    else:
        # ``|| ''`` keeps SQLite on the primary key: the ids lead, the store is only checked.
        query = text(columns + "n.id in :ids and n.store_id || '' = :store"
                     ).bindparams(bindparam('ids', expanding=True))
        wanted = list(ids)
        for at in range(0, len(wanted), pairreads.IDS_PER_STATEMENT):
            for generation, _, ordinal, name in session.execute(query, dict(
                    values, ids=wanted[at:at + pairreads.IDS_PER_STATEMENT])):
                take(generation, ordinal, name)
    gone = len(ids) - found
    return (generations.pop() if len(generations) == 1 else None), ordinals, nameless, gone
