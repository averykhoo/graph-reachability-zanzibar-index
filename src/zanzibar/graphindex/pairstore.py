"""The statements on the graph index's stored pairs (who reaches what): every one a write makes
(``RowPairs``), the public plain read (``stored_pairs``), and the reads that audits and
referees make.

One place, so that a change of storage form changes no caller. Each answer is what the database
HOLDS: a write corrects it by the changes that wait in its ``Overlay``, or sends them first. A
read that leaves a pair out lets a store allow what was taken away.
"""
# TK-365, TK-366; plan: docs/tk334-breakdown-2026-12-26.md, rows G2 and G3. The interface and
# what stays outside: docs/tk366-pair-path-2026-12-26.md. The pins: tests/test_tk365_pairstore.py,
# tests/test_tk366_pair_path.py.
from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Sequence
from typing import Any, NamedTuple, cast

from sqlalchemy import func, inspect, literal, select as sa_select, tuple_, union_all
from sqlmodel import Session, col, select

from . import core
from .models import Edge, IndexStore, Node

_edge: Any = Edge.__table__                      # type: ignore[attr-defined]
_PAIR = (_edge.c.id, _edge.c.subject_id, _edge.c.object_id, _edge.c.direct_edge_count,
         _edge.c.indirect_edge_count, _edge.c.derived)
_UNKNOWN = -1                                    # the id of a row this write has inserted

class StoredPair(NamedTuple):
    """One stored pair: ``subject_id`` reaches ``object_id`` (node ids), with the counts of
    direct tuples and of derivation paths, and whether the ``and`` / ``but not`` processor
    wrote the direct edge."""
    subject_id: int
    object_id: int
    direct_edge_count: int
    indirect_edge_count: int
    derived: bool | None     # ``None``: the set form keeps no flag


#: Rows that ``stored_pairs`` asks for in one statement: pair rows on rows; on sets, nodes and
#: then their ``reach_in`` rows (a row holds up to 65,536 pairs).
PAGE_PAIRS = 2000
PAGE_NODES = 500
PAGE_SET_ROWS = 100


def stored_pairs(session: Session, store_id: str) -> Iterator[StoredPair]:
    """Every pair the graph index of ``store_id`` holds, as ``StoredPair`` rows: for code that
    keeps its own copy of the index, or looks into it. Nothing for an unknown store.

    ``subject_id`` and ``object_id`` are ``Node`` ids. ``direct_edge_count`` counts the direct
    edges between the two, ``indirect_edge_count`` all the paths, the direct ones included.
    ``derived`` says that the ``and`` / ``but not`` processor wrote the direct edge; it is
    ``None`` where the store keeps its pairs as compressed sets, which hold no such mark.

    A plain read, not an audit: rows come as stored (``check_invariants`` checks them). No
    order is promised. A page at a time is held in memory, not the whole store.

    All of it is ONE state of the database, read in the caller's session and transaction. The
    transaction, or the savepoint the read began in, must stay open to the last pair: a commit
    or rollback before that raises ``WriteLockUnsafe``.

    **On a session a ``Store`` uses, commit or roll back right after.** On PostgreSQL the
    writers wait until then. On SQLite, where this read began the transaction, it ends it
    after the last pair, unless something was written meanwhile; a read left unfinished, or
    in a transaction already begun, keeps the ``Store``'s checks on the old state, which can
    allow what has been revoked. So on SQLite, to read more of the same state afterwards,
    begin the transaction yourself first, and read ``outbox_watermark`` before the pairs.

    **To copy a store, use a session of its own, at REPEATABLE READ on PostgreSQL**, and end it
    when the copy is done. No lock is taken then, so writers carry on, also on a hot standby,
    and ``outbox_watermark`` read in the same transaction is of the same snapshot. On SQLite
    only in WAL mode can a writer commit while the pairs are read; without it writers wait,
    and may get "database is locked". Do not
    give such a session to a ``Store``, which takes READ COMMITTED only.

    At READ COMMITTED on PostgreSQL the store's index writers wait, from the first pair until
    the transaction ends. That is for a small store, or to see what this transaction has
    written. Do not read first and write later in the same transaction: with another writer
    at work, one of the two then gets an error (a deadlock on PostgreSQL, a locked database on
    SQLite). A connection in autocommit mode raises ``WriteLockUnsafe``."""
    # TK-372 step S3: the reader that stays when the rows form goes (step S10).
    from . import pairform                      # here: it imports this module on its way
    found, end = core.hold_one_state(session, store_id)
    if not found:
        end()
        return
    held = session.get_transaction(), session.get_nested_transaction()

    def still_held() -> None:
        now = session.get_transaction()
        if now is not held[0] or (held[1] is not None and not held[1].is_active):
            raise core.WriteLockUnsafe(
                'the transaction ended while the pairs were read, so the rest would be of '
                'another state of the database. Read every pair before you commit or roll back.')

    mark = session.exec(select(IndexStore.description).where(IndexStore.id == store_id)).first()
    pages = _set_pages if pairform.is_sets(store_id, mark) else _row_pages
    for page in pages(session, store_id):
        yield from page
        still_held()                            # before the next statement, not after
    end()                                       # only after the last pair


def _row_pages(session: Session, store_id: str) -> Iterator[Iterator[StoredPair]]:
    """``stored_pairs`` of a store on rows, by ``(subject, object)``, the unique key."""
    query = (select(Edge.subject_id, Edge.object_id, Edge.direct_edge_count,  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                    Edge.indirect_edge_count, Edge.derived)
             .where(Edge.store_id == store_id)
             .order_by(Edge.subject_id, Edge.object_id).limit(PAGE_PAIRS))
    after = None
    while True:
        more = (query if after is None else
                query.where(tuple_(col(Edge.subject_id), col(Edge.object_id)) > tuple_(*after)))
        rows = session.exec(more).all()
        yield (StoredPair(*row) for row in rows)
        if len(rows) < PAGE_PAIRS:
            return
        after = rows[-1][0], rows[-1][1]


def _set_pages(session: Session, store_id: str) -> Iterator[Iterator[StoredPair]]:
    """``stored_pairs`` of a set store: the store's nodes a page at a time, and of each page
    its ``reach_in`` rows a page at a time, by ``(object, chunk)``, their key."""
    from .models import ReachIn
    from .pairsets import LAYOUT, decode_in    # here: it imports this module's importers
    reach: Any = ReachIn.__table__              # type: ignore[attr-defined]

    def pairs(rows: Sequence[Any]) -> Iterator[StoredPair]:
        for object_id, chunk, body in rows:
            row = decode_in(body, LAYOUT)
            base = chunk << LAYOUT.in_bits
            for x in row.members:
                direct, paths = row.get(x)
                yield StoredPair(base + x, object_id, direct, paths, None)

    nodes = select(Node.id).where(Node.store_id == store_id).order_by(col(Node.id))
    last_node = None
    while True:
        some = nodes if last_node is None else nodes.where(col(Node.id) > last_node)
        ids = session.exec(some.limit(PAGE_NODES)).all()
        if not ids:
            return
        query = (sa_select(reach.c.object_id, reach.c.chunk, reach.c.body)
                 .where(reach.c.object_id.in_(ids))
                 .order_by(reach.c.object_id, reach.c.chunk).limit(PAGE_SET_ROWS))
        after = None
        while True:
            more = (query if after is None else
                    query.where(tuple_(reach.c.object_id, reach.c.chunk) > tuple_(*after)))
            rows = session.connection().execute(more).all()
            if rows:
                yield pairs(rows)
            if len(rows) < PAGE_SET_ROWS:
                break
            after = rows[-1][0], rows[-1][1]
        last_node = ids[-1]


def iter_pairs(session: Session, store_id: str) -> Iterator[StoredPair]:
    """Every pair of the store, in no promised order (it reads the whole store). No
    server-side cursor: a session in AUTOCOMMIT, which audits may use, has none.

    A store on rows is read by one statement, after its form is asked. A store in the set form
    is read by several and CHECKED on the way (``pairaudit.py``): take every pair. A store whose
    tables hold the other form than its mark says raises ``InvariantViolation``."""
    from . import pairaudit, pairform           # here: both import this module on their way
    from .invariants import InvariantViolation
    # The connection: a pending row is left for the read below to flush.
    marked = session.connection().execute(
        pairform.rows_guard(store_id, pairform.minus_one())).first() is not None
    if marked:
        session.flush()
        if session.connection().execute(
                sa_select(_edge.c.id).where(_edge.c.store_id == store_id).limit(1)).first():
            raise InvariantViolation(f'store {store_id!r} is marked as keeping its pairs as '
                                     f'sets and has rows in zanzibar_edge_v2')
        for s, o, direct, paths in pairaudit.audited_pairs(session, store_id):
            yield StoredPair(s, o, direct, paths, None)
        return
    table = _set_table_with_rows(session, store_id)
    if table is not None:
        raise InvariantViolation(f'store {store_id!r} is not marked as keeping its pairs as '
                                 f'sets and has rows in {table}')
    query = (select(Edge.subject_id, Edge.object_id, Edge.direct_edge_count,  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                    Edge.indirect_edge_count, Edge.derived)
             .where(Edge.store_id == store_id))
    # ``session.exec``, not the connection: a session with autoflush on flushes its pending rows.
    for row in session.exec(query):
        yield StoredPair(*row)


def _set_table_with_rows(session: Session, store_id: str) -> str | None:
    """A pair table that holds a row of the store, by its family rows or its node ids; ``None``
    without one. A database that was never given these tables holds no such row."""
    from .models import (ReachFamily, ReachIn, ReachOut, ReachWhere, ResidueBySubject,
                         ResidueStar)
    conn = session.connection()
    there = set(inspect(conn).get_table_names())
    node: Any = Node.__table__                  # type: ignore[attr-defined]
    models: tuple[tuple[Any, str], ...] = ((ReachFamily, 'store_id'), (ReachIn, 'object_id'),
                                           (ReachOut, 'subject_id'), (ReachWhere, 'subject_id'),
                                           (ResidueStar, 'store_id'),
                                           (ResidueBySubject, 'subject_id'))
    for model, key in models:
        table = model.__table__
        if table.name not in there:
            continue
        if key == 'store_id':
            query = sa_select(table.c.store_id).where(table.c.store_id == store_id)
        else:
            query = (sa_select(node.c.id)
                     .select_from(node.join(table, table.c[key] == node.c.id))
                     .where(node.c.store_id == store_id))
        if conn.execute(query.limit(1)).first() is not None:
            return table.name
    return None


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


def direct_pairs_of_sets(session: Session, store_id: str, ids: Sequence[int],
                         others: Sequence[int]) -> set[tuple[int, int]] | None:
    """``direct_pairs_between`` of a store that keeps its pairs as compressed sets; ``None``
    for any other store. ``ids`` and ``others`` are nodes of the store, without repeats."""
    from . import pairform                     # here: both import this module on their way
    from .pairfacts import SetPairs
    if session.execute(pairform.rows_guard(store_id, pairform.minus_one())).first() is None:
        return None
    reader = SetPairs(session, store_id)
    return {(s, o) for some, rest in ((ids, others), (others, ids))
            for _, s, o, d, _, _ in reader.block(some, rest) if d > 0}


class RowPairs:
    """What one write reads and changes of a store's pairs, as rows of ``zanzibar_edge_v2``.

    A pair row is ``(key, subject_id, object_id, direct count, path count, derived)``. ``key``
    is never ``None`` for a stored pair and gives pairs an order, oldest first. The reads do
    NOT return in that order unless they say so: the caller sorts. Id arguments are collections without repeats. The ``send_*`` and ``nodes_*``
    methods are told, in the order an ``Overlay`` sends: ``send_stored``, ``nodes_died``,
    ``send_new``; ``nodes_born`` as soon as the nodes are inserted."""

    def __init__(self, session: Session, store_id: str):
        self.session, self.store_id = session, store_id

    def _by_id(self, columns: tuple, key: Any, ids: Iterable[int], *more: Any,
               limit: int | None = None) -> list:
        return core.rows_by_id(self.session, columns, key, sorted(ids),
                               _edge.c.store_id == self.store_id, *more, limit=limit)

    # -- pair rows --

    def into(self, objects: Collection[int], limit: int | None = None) -> list:
        """The pairs that end on one of ``objects``, at most ``limit`` of them."""
        return self._by_id(_PAIR, _edge.c.object_id, objects, limit=limit)

    def out_of(self, subjects: Collection[int], limit: int | None = None) -> list:
        """The pairs that start at one of ``subjects``, at most ``limit`` of them."""
        return self._by_id(_PAIR, _edge.c.subject_id, subjects, limit=limit)

    def direct_into(self, objects: Collection[int]) -> list:
        """The pairs with a direct edge that end on one of ``objects``."""
        return self._by_id(_PAIR, _edge.c.object_id, objects, _edge.c.direct_edge_count > 0)

    def block(self, subjects: Collection[int], objects: Collection[int]) -> Iterator[Any]:
        """The pairs of ``subjects`` x ``objects``."""
        yield from core.rows_of_block(
            self.session, _PAIR, _edge.c.subject_id, _edge.c.object_id, sorted(subjects),
            sorted(objects), _edge.c.store_id == self.store_id)

    # -- what can be asked without keeping rows --

    def paths_into(self, o: int) -> list[tuple[int, int]]:
        """``(subject, paths)`` of every pair that ends on ``o``, the oldest first."""
        return [(s, n) for s, n in self.session.connection().execute(
            sa_select(_edge.c.subject_id, _edge.c.indirect_edge_count)
            .where(_edge.c.store_id == self.store_id, _edge.c.object_id == o)
            .order_by(_edge.c.id))]

    def paths_out_of(self, s: int) -> list[tuple[int, int]]:
        """``(object, paths)`` of every pair that starts at ``s``, by object id."""
        return [(o, n) for o, n in self.session.connection().execute(
            sa_select(_edge.c.object_id, _edge.c.indirect_edge_count)
            .where(_edge.c.store_id == self.store_id, _edge.c.subject_id == s)
            .order_by(_edge.c.object_id))]

    def direct_touching(self, node_id: int) -> Iterable[Any]:
        """``(subject, object, direct count)`` of the direct edges at either end of a node,
        the oldest first."""
        return self.session.connection().execute(
            sa_select(*_PAIR[1:4]).where(
                _edge.c.store_id == self.store_id, _edge.c.direct_edge_count > 0,
                (_edge.c.subject_id == node_id) | (_edge.c.object_id == node_id))
            .order_by(_edge.c.id))

    def sizes(self, objects: Sequence[int], subjects: Sequence[int]
              ) -> Iterator[tuple[int, int, int]]:
        """``(0, object, pairs that end on it)`` and ``(1, subject, pairs that start at it)``;
        a node without a pair is left out. Both arguments ascend."""
        n = func.count()
        size = core.IDS_PER_STATEMENT // 2
        for i in range(0, max(len(objects), len(subjects)), size):
            parts = [sa_select(literal(side).label('side'), key, n)
                     .where(_edge.c.store_id == self.store_id, key.in_(ids[i:i + size]))
                     .group_by(key)
                     for side, key, ids in ((0, _edge.c.object_id, objects),
                                            (1, _edge.c.subject_id, subjects))
                     if ids[i:i + size]]
            for side, node_id, many in self.session.connection().execute(
                    union_all(*parts) if len(parts) > 1 else parts[0]):
                yield side, node_id, many

    def direct_sums_out(self, subjects: Collection[int]) -> list:
        """``(subject, sum of the direct counts of its pairs)``, for those with one."""
        return core.rows_by_id(
            self.session, (_edge.c.subject_id, func.sum(_edge.c.direct_edge_count)),
            _edge.c.subject_id, sorted(subjects), _edge.c.store_id == self.store_id,
            _edge.c.direct_edge_count > 0, group=True)

    def direct_counts_into(self, objects: Collection[int]) -> list:
        """``(object, direct pairs that end on it)``, for those with one."""
        return core.rows_by_id(
            self.session, (_edge.c.object_id, func.count()), _edge.c.object_id,
            sorted(objects), _edge.c.store_id == self.store_id,
            _edge.c.direct_edge_count > 0, group=True)

    def largest_paths(self, subjects: list[int], objects: list[int]) -> int:
        """The largest path count of a pair of ``subjects`` x ``objects``; 0 without one."""
        size, most = core.IDS_PER_STATEMENT // 2, 0
        for i in range(0, len(subjects), size):
            for j in range(0, len(objects), size):
                most = max(most, self.session.connection().execute(
                    sa_select(func.max(_edge.c.indirect_edge_count))
                    .where(_edge.c.store_id == self.store_id)
                    .where(_edge.c.subject_id.in_(subjects[i:i + size]))
                    .where(_edge.c.object_id.in_(objects[j:j + size]))).scalar() or 0)
        return most

    def reached(self, sources: Collection[int], object_type: str, predicate: str) -> list:
        """``(source, node id, name)`` of the ``(object_type, predicate)`` nodes that each of
        ``sources`` reaches."""
        return core.reached_names(self.session, self.store_id, sorted(sources), object_type,
                                  predicate)

    # -- changes --

    def send_stored(self, changed: Iterable[Any]) -> list[tuple[int, int]]:
        """Of the changed pairs (``overlay.Pair``) the database has a row for: delete those
        that went or went and came back, write the counts of the rest. ``(subject, object)``
        of the deleted rows."""
        stored = [p for p in changed if p.n0 > 0]
        dead = [(cast(int, p.id), p.s, p.o) for p in stored if p.n == 0 or p.again]
        kept = [p for p in stored
                if p.n > 0 and not p.again and (p.d, p.n, p.v) != (p.d0, p.n0, p.v0)]
        lost = {(s, o) for i, s, o in dead if i == _UNKNOWN} | {
            (p.s, p.o) for p in kept if p.id == _UNKNOWN}
        ids: dict[tuple[int, int], int] = {}
        if lost:                                         # rows this write inserted: read their ids
            size = core.IDS_PER_STATEMENT // 2
            some = sorted(lost)
            for i in range(0, len(some), size):
                for row_id, s, o in self.session.connection().execute(
                        sa_select(*_PAIR[:3]).where(_edge.c.store_id == self.store_id).where(
                            tuple_(_edge.c.subject_id, _edge.c.object_id).in_(some[i:i + size]))):
                    ids[s, o] = row_id
        for p in kept:
            if p.id == _UNKNOWN:
                p.id = ids[p.s, p.o]
        dead_ids = [ids[s, o] if i == _UNKNOWN else i for i, s, o in dead]
        core.delete_rows(self.session, _edge, dead_ids)
        core.update_rows(self.session, _edge.c.id,
                         (_edge.c.direct_edge_count, _edge.c.indirect_edge_count,
                          _edge.c.derived), [(p.id, p.d, p.n, p.v) for p in kept])
        self._expire(dead_ids, gone=True)
        self._expire((cast(int, p.id) for p in kept), gone=False)
        return [(s, o) for _, s, o in dead]

    def send_new(self, changed: Collection[Any]) -> list[tuple[int, int]]:
        """Insert the changed pairs that have no row, the oldest first, and give each pair the
        ``id`` of what the database then holds (``None``: nothing). ``(subject, object)`` of
        the inserted rows."""
        new = sorted((p for p in changed if p.n > 0 and (p.n0 == 0 or p.again)),
                     key=lambda p: p.at)
        core.insert_rows(self.session, _edge, ('store_id', 'subject_id', 'object_id',
                                               'direct_edge_count', 'indirect_edge_count',
                                               'derived'),
                         [(self.store_id, p.s, p.o, p.d, p.n, p.v) for p in new])
        for p in changed:
            p.id = None if p.n == 0 else _UNKNOWN if p.n0 == 0 or p.again else p.id
        return [(p.s, p.o) for p in new]

    def _expire(self, ids: Iterable[int], *, gone: bool) -> None:
        """The session's own objects of rows we changed: read again when next used, or let go."""
        held = self.session.identity_map
        for i in ids:
            obj = held.get((Edge, (i,), None))
            if obj is not None:
                (self.session.expunge if gone else self.session.expire)(obj)

    # -- nodes --

    def nodes_born(self, nodes: Sequence[Node]) -> None:
        """These nodes were just inserted and have no pair. Rows keep nothing by node."""

    def nodes_died(self, nodes: Iterable[Node]) -> None:
        """These nodes are about to be deleted; no pair of theirs is stored. Rows keep
        nothing by node."""
