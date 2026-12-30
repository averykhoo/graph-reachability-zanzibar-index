"""The reads of the graph index's stored pairs (who reaches what) that are not part of a
check, a lookup or a write: the public plain read (``stored_pairs``), and the reads that audits
and referees make. Also the refusal of a database that keeps a row for each pair.

Each answer is what the database HOLDS. A read that leaves a pair out lets a store allow what
was taken away.
"""
# TK-365, TK-366; plan: docs/tk334-breakdown-2026-12-26.md, rows G2 and G3. The pins:
# tests/test_tk365_pairstore.py, tests/test_tk366_pair_path.py.
from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any, NamedTuple

from sqlalchemy import inspect, select as sa_select, text, tuple_
from sqlmodel import Session, col, select

from . import core
from .models import Node, ReachIn


class StoredPair(NamedTuple):
    """One stored pair: ``subject_id`` reaches ``object_id`` (node ids), with the counts of
    direct tuples and of derivation paths."""
    subject_id: int
    object_id: int
    direct_edge_count: int
    indirect_edge_count: int


#: Tables in which unreleased builds of this version kept a row for each pair, and the reverse
#: index over residues as rows. No release wrote them.
_ROW_FORM_TABLES = ('zanzibar_edge_v2', 'zanzibar_residue_ref_v2')


def refuse_row_form(session: Session, store_id: str) -> None:
    """Raise ``InvariantViolation`` when a row table still holds rows of ``store_id``: nothing
    reads them, so the store would answer as if it held no pair. Reads only. A raw
    ``WildcardIndex`` or ``advance_index`` is not guarded: on such a database it can give a
    wrong ALLOW."""
    # TK-372 step S10: why the refusal, and no migration.
    held = row_form_tables(session, store_id)
    if held:
        from .invariants import InvariantViolation   # here: it imports this module
        raise InvariantViolation(
            f'store {store_id!r} was indexed by an unreleased build of zanzibar that kept a row '
            f'for each pair (rows in {", ".join(held)}). This version does not read them. '
            f'rebuild_index deletes them and builds the index again from the stored tuples')


def row_form_tables(session: Session, store_id: str) -> list[str]:
    """Those of the row tables that are in the database and hold a row of the store."""
    conn = session.connection()
    insp = inspect(conn)
    return [t for t in _ROW_FORM_TABLES if insp.has_table(t) and conn.execute(
        text(f'select 1 from {t} where store_id = :s limit 1'), {'s': store_id}).first()]


def delete_row_form(session: Session, store_id: str) -> None:
    """Delete the store's rows of the row tables, in the caller's transaction. For a rebuild,
    before it deletes the nodes that those rows point at."""
    for table in row_form_tables(session, store_id):
        session.connection().execute(text(f'delete from {table} where store_id = :s'),
                                     {'s': store_id})


#: What ``stored_pairs`` asks for in one statement: nodes, and then their ``reach_in`` rows
#: (a row holds up to 65,536 pairs).
PAGE_NODES = 500
PAGE_SET_ROWS = 100

def stored_pairs(session: Session, store_id: str) -> Iterator[StoredPair]:
    """Every pair the graph index of ``store_id`` holds, as ``StoredPair`` rows: for code that
    keeps its own copy of the index, or looks into it. Nothing for an unknown store.

    ``subject_id`` and ``object_id`` are ``Node`` ids. ``direct_edge_count`` counts the direct
    edges between the two, ``indirect_edge_count`` all the paths, the direct ones included.

    A plain read, not an audit: rows come as stored (``check_invariants`` checks them). No
    order is promised. A page at a time is held in memory, not the whole store.

    All of it is ONE state of the database, read in the caller's session and transaction. The
    transaction, or the savepoint the read began in, must stay open to the last pair: a commit
    or rollback before that raises ``WriteLockUnsafe``.

    **After reading, commit or roll back.** The reader never ends your transaction, and until
    you do, later reads of the session see the same old state on SQLite (and at REPEATABLE
    READ), and on PostgreSQL at READ COMMITTED the store's writers wait. So never read on a
    ``Store``'s own session and carry on: that ``Store`` answers from the old state until
    then, and can allow what has been revoked.

    **To copy a store, use a session of its own, at REPEATABLE READ on PostgreSQL**, and end it
    when the copy is done. No lock is taken then, so writers carry on, also on a hot standby,
    and ``outbox_watermark`` read in the same transaction (for a follower of the change log,
    which is off unless ``zanzibar.store.set_change_log`` turned it on) is of the same
    snapshot. On SQLite
    only in WAL mode can a writer commit while the pairs are read; without it writers wait,
    and may get "database is locked". Do not
    give such a session to a ``Store``, which takes READ COMMITTED only.

    At READ COMMITTED on PostgreSQL the store's index writers wait, from the first pair until
    the transaction ends. That is for a small store, or to see what this transaction has
    written. Do not read first and write later in the same transaction: with another writer
    at work, one of the two then gets an error (a deadlock on PostgreSQL, a locked database on
    SQLite). A connection in autocommit mode raises ``WriteLockUnsafe``."""
    if not core.hold_one_state(session, store_id):
        return
    held = session.get_transaction(), session.get_nested_transaction()

    def still_held() -> None:
        now = session.get_transaction()
        if now is not held[0] or (held[1] is not None and not held[1].is_active):
            raise core.WriteLockUnsafe(
                'the transaction ended while the pairs were read, so the rest would be of '
                'another state of the database. Read every pair before you commit or roll back.')

    refuse_row_form(session, store_id)
    for page in _pages(session, store_id):
        yield from page
        still_held()                            # before the next statement, not after


def _pages(session: Session, store_id: str) -> Iterator[Iterator[StoredPair]]:
    """``stored_pairs``: the store's nodes a page at a time, and of each page its
    ``reach_in`` rows a page at a time, by ``(object, chunk)``, their key."""
    from .pairsets import LAYOUT, decode_in    # here: it imports this module's importers
    reach: Any = ReachIn.__table__              # type: ignore[attr-defined]

    def pairs(rows: Sequence[Any]) -> Iterator[StoredPair]:
        for object_id, chunk, body in rows:
            row = decode_in(body, LAYOUT)
            base = chunk << LAYOUT.in_bits
            for x in row.members:
                direct, paths = row.get(x)
                yield StoredPair(base + x, object_id, direct, paths)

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

    Read by several statements and CHECKED on the way (``pairaudit.py``): take every pair."""
    from . import pairaudit                     # here: it imports this module on its way
    session.flush()
    for s, o, direct, paths in pairaudit.audited_pairs(session, store_id):
        yield StoredPair(s, o, direct, paths)


def direct_pairs_between(session: Session, store_id: str, ids: Sequence[int],
                         others: Sequence[int]) -> set[tuple[int, int]]:
    """The DIRECT ``(subject_id, object_id)`` pairs that join one of ``ids`` with one of
    ``others``, either way round. Reads only the pairs of those ids, which are nodes of the
    store, without repeats."""
    from .pairfacts import SetPairs             # here: it imports this module on its way
    if not others:
        return set()
    reader = SetPairs(session, store_id)
    return {(s, o) for some, rest in ((ids, others), (others, ids))
            for _, s, o, d, _ in reader.block(some, rest) if d > 0}
