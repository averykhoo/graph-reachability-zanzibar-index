import io
import itertools
import logging
import os
import threading
import time
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from contextlib import contextmanager
from types import EllipsisType
from typing import Any, NoReturn, Protocol, TypeVar, cast
from sqlalchemy import (ARRAY, ColumnElement, Connection, CursorResult, Engine, FromClause, Row, Table, any_,
                        bindparam, cast as cast_to, column, delete, event, func, insert,
                        literal_column, select as sa_select, true, tuple_, union_all, update, String)
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import SessionTransaction
from sqlalchemy.pool import SingletonThreadPool, StaticPool
from sqlmodel import Session, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar.schema import (AdmissionRejected, ClosureFanoutExceeded,
                               PathCountExceeded,
                               validate_store_id,
                               validate_write_identifiers,
                               validate_node_identifiers)
from . import pairform
from .invariants import InvariantViolation
from .models import (DeltaOutbox, Edge, IndexEntity, IndexStore, Node, Residue,
                     ResidueRef)
from .overlay import Overlay, opened, refuse_open, write_call
from zanzibar.schema.errors import ZanzibarError

_log = logging.getLogger(__name__)
_T = TypeVar('_T')


def _set_reads() -> Any:
    from . import pairreads          # it imports ``pairsets``, which imports this module
    return pairreads

# ``AdmissionRejected`` is DEFINED in ``zanzibar.schema`` (the shared schema layer,
# which imports no backend) so that both backends can raise one rejection type; it is
# re-exported here because ``zanzibar.graphindex`` is where its raise sites mostly live, and
# because the import direction forbids the reverse (``core`` already imports
# ``zanzibar.schema``; ``zanzibar.schema`` importing ``zanzibar.graphindex`` would cycle).
# It is the mirror of ``InvariantViolation``: rejection = correct refusal (a
# ``ValueError`` subclass, for backward compatibility with every existing
# ``except ValueError`` around a write); violation = corruption (an ``AssertionError``
# subclass, which therefore never enters a ``ValueError`` handler at all). Both
# ``AdmissionRejected`` and ``WriteLockUnsafe`` derive from ``ZanzibarError``;
# ``InvariantViolation`` deliberately does not.

_FOLLOWS_SAVEPOINTS = 'zanzibar_follows_savepoints'     # ``session.info`` key: listener installed
_ROW_CLASSES = (Node, Edge, Residue, ResidueRef, IndexEntity, DeltaOutbox)


# Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md, note of 2026-12-25 on step 3a.
def _follow_savepoint_rollbacks(session: Session) -> None:
    """From now on, when a SAVEPOINT of ``session`` rolls back, forget the values its index
    objects hold; each is read again when it is next used.

    SQLAlchemy does that by itself only for objects changed through the session. Rows that a
    plain statement changed or inserted here are not among them: a ``Node`` would keep a
    ``reference_count`` that was undone, and the next write would store it. On SQLite an
    object of an undone row would also answer for the new row that gets its id. Called by
    every write, through ``ReachabilityIndex._lock_store``."""
    if not session.info.get(_FOLLOWS_SAVEPOINTS):
        session.info[_FOLLOWS_SAVEPOINTS] = True
        event.listen(session, 'after_soft_rollback', _forget_undone_values)


def _forget_undone_values(session: Session, previous: SessionTransaction) -> None:
    if previous.parent is not None:         # the root's rollback forgets everything by itself
        for held in session.identity_map.values():
            if isinstance(held, _ROW_CLASSES):
                session.expire(held)
        refuse_open(session)


# At most this many ids or key parts go into one ``IN`` list (or pair of lists): with the store
# id and the rest of the statement that stays under 999, SQLite's oldest parameter limit.
IDS_PER_STATEMENT = 900


class _HasRowId(Protocol):
    @property
    def id(self) -> int | None: ...


def persisted_id(row: _HasRowId) -> int:
    """``row.id`` typed as ``int`` (a typing helper, no runtime check).

    A table model's ``id`` is ``int | None`` only because SQLModel needs ``None``
    before the INSERT. Every ``Node`` the index hands around is either loaded from the
    database or flushed at its creation (``ReachabilityIndex.node`` flushes before
    returning), and every ``DeltaOutbox`` row a reader sees was loaded by a SELECT, so
    the id is always set where this is called."""
    # TK182 (mypy in the gate): replaces ~70 ``.id`` reads typed ``int | None``.
    return cast(int, row.id)


# --------------------------------------------------------------------------- #
# One statement for many rows. SQLite takes the ids as an ``IN`` list and the rows as an
# ``executemany``; PostgreSQL takes both as arrays, in one round trip.
# --------------------------------------------------------------------------- #

def _arrays(columns: Sequence[ColumnElement], rows: Sequence[Sequence[Any]]):
    """``rows`` as a table for PostgreSQL, one array for each of ``columns``, in their order."""
    names = [f'c{i}' for i in range(len(columns))]
    return func.unnest(*(cast_to(list(values), ARRAY(c.type)) for c, values in zip(
        columns, zip(*rows, strict=True), strict=True))).table_valued(
            *(column(n, c.type) for n, c in zip(names, columns, strict=True)),
            with_ordinality='place', name='given', joins_implicitly=True).render_derived()


def rows_by_id(session: Session, columns: Sequence[Any], key: ColumnElement,
               ids: Sequence[int], *where: Any, limit: int | None = None,
               group: bool = False, joined: FromClause | None = None) -> list[Row]:
    """``columns`` of every row whose ``key`` is one of ``ids`` and that meets ``where``, at
    most ``limit`` of them; ``group``: one row for each value of ``key``, for aggregates.
    ``joined``: the ``a.join(b, ...)`` to read from. A join of two tables is named here, not in
    ``where``, where SQLAlchemy's cartesian-product check misses it on PostgreSQL (TK-349)."""
    if not ids:
        return []
    conn, query = session.connection(), sa_select(*columns).where(*where)
    if joined is not None:
        query = query.select_from(joined)
    if group:
        query = query.group_by(key)
    if not is_sqlite(session):
        # One index probe for each id: given a list, the planner reads the whole table when it
        # expects many rows for each id (docs/tk349-seam-in-src-2026-12-25.md).
        given = _arrays([key], [(i,) for i in ids])
        one = query.where(key == given.c.c0).offset(0).lateral('found')
        return list(conn.execute(sa_select(one).select_from(given.join(one, true()))
                                 .limit(limit)))
    out: list[Row] = []
    for i in range(0, len(ids), IDS_PER_STATEMENT):
        left = None if limit is None else limit - len(out)
        if left == 0:
            break
        out += conn.execute(query.where(key.in_(ids[i:i + IDS_PER_STATEMENT])).limit(left))
    return out


def rows_of_block(session: Session, columns: Sequence[Any], one: ColumnElement,
                  other: ColumnElement, ones: Sequence[int], others: Sequence[int],
                  *where: Any) -> Iterator[Row]:
    """``columns`` of every row whose ``one`` is in ``ones`` and whose ``other`` in ``others``."""
    conn, query = session.connection(), sa_select(*columns).where(*where)
    if not is_sqlite(session):
        yield from conn.execute(query.where(
            one == any_(cast_to(list(ones), ARRAY(one.type))),
            other == any_(cast_to(list(others), ARRAY(other.type)))))
        return
    size = IDS_PER_STATEMENT // 2
    for i in range(0, len(ones), size):
        for j in range(0, len(others), size):
            yield from conn.execute(query.where(one.in_(ones[i:i + size]),
                                                other.in_(others[j:j + size])))


def insert_rows(session: Session, table: Table, names: Sequence[str],
                rows: Sequence[tuple]) -> None:
    """Insert ``rows``, the values of the columns ``names``; ids go up in their order."""
    if not rows:
        return
    if is_sqlite(session):
        session.connection().execute(insert(table), [dict(zip(names, r, strict=True))
                                                     for r in rows])
        return
    given = _arrays([table.c[n] for n in names], rows)
    session.connection().execute(insert(table).from_select(
        list(names), sa_select(*(given.c[f'c{i}'] for i in range(len(names))))
        .order_by(given.c.place)))


def update_rows(session: Session, key: ColumnElement, columns: Sequence[ColumnElement],
                rows: Sequence[tuple], *where: Any) -> None:
    """Set ``columns`` of the row with each ``key`` to the values given: ``(key, *values)``."""
    if not rows:
        return
    conn, table = session.connection(), cast(Table, cast(Any, key).table)
    if is_sqlite(session):
        names = [f'v{i}' for i in range(len(columns))]
        conn.execute(update(table).where(key == bindparam('k'), *where).values(
            {c: bindparam(n) for c, n in zip(columns, names, strict=True)}),
            [dict(zip(('k', *names), r, strict=True)) for r in rows])
        return
    given = _arrays([key, *columns], rows)
    conn.execute(update(table).where(key == given.c.c0, *where).values(
        {c: given.c[f'c{i + 1}'] for i, c in enumerate(columns)}))


def delete_rows(session: Session, table: Table, ids: Sequence[int]) -> None:
    """Delete the rows with these ids."""
    if not ids:
        return
    if is_sqlite(session):
        session.connection().execute(delete(table).where(table.c.id == bindparam('k')),
                                     [{'k': i} for i in ids])
        return
    session.connection().execute(delete(table).where(
        table.c.id == any_(cast_to(list(ids), ARRAY(table.c.id.type)))))


#: The SQL of the three keyed-row helpers below, built once for each driver, table and columns.
#: Building a statement anew for every call was about half a small write's client CPU (TK-364).
_KEYED_SQL: dict[tuple, Any] = {}


def _keyed_sql(conn: Connection, what: tuple, build: Callable[[], Any]) -> Any:
    """``build()`` as ``(SQL text, the order of its binds or None for binds by name, the
    binds it fixes itself)``, compiled once for ``what`` on this driver."""
    key = (conn.dialect.name, conn.dialect.driver, *what)
    found = _KEYED_SQL.get(key)
    if found is None:
        made = build().compile(dialect=conn.dialect)
        found = _KEYED_SQL[key] = (made.string,
                                   tuple(made.positiontup or ()) if made.positional else None,
                                   {n: v for n, v in made.params.items() if v is not None})
    return found


def _run_sql(conn: Connection, sql: tuple, binds: dict | list[dict]) -> Any:
    """Run what ``_keyed_sql`` gave with ``binds``; a list runs it once for each."""
    text, order, fixed = sql

    def one(b: dict) -> Any:
        b = {**fixed, **b}
        return b if order is None else tuple(b[n] for n in order)
    return conn.exec_driver_sql(text, [one(b) for b in binds] if isinstance(binds, list)
                                else one(binds))


def _bound_arrays(columns: Sequence[ColumnElement]):
    """``_arrays`` with the values left open: one bind ``a0``, ``a1``, ... for each column."""
    names = [f'c{i}' for i in range(len(columns))]
    return func.unnest(*(cast_to(bindparam(f'a{i}', type_=ARRAY(c.type)), ARRAY(c.type))
                         for i, c in enumerate(columns))).table_valued(
        *(column(n, c.type) for n, c in zip(names, columns, strict=True)),
        with_ordinality='place', name='given', joins_implicitly=True).render_derived()


def _array_binds(width: int, rows: Sequence[Sequence[Any]]) -> dict:
    return {f'a{i}': list(values) for i, values in zip(range(width), zip(*rows, strict=True),
                                                       strict=True)}


def rows_by_key(session: Session, columns: Sequence[Any], key: Sequence[ColumnElement],
                keys: Sequence[tuple]) -> list[Row]:
    """``columns`` of every row whose ``key`` columns, all of one table, hold one of
    ``keys``. ``keys`` are distinct, so a row comes out once; each is found by its whole key.
    Values come as the driver gives them (a binary column may be a ``memoryview``)."""
    if not keys:
        return []
    conn = session.connection()
    table = columns[0].table.name
    names, key_names = tuple(c.name for c in columns), tuple(c.name for c in key)
    if not is_sqlite(session):
        def build():                    # one index probe for each key, as in ``rows_by_id``
            given = _bound_arrays(key)
            one = sa_select(*columns).where(
                *(c == given.c[f'c{i}'] for i, c in enumerate(key))).offset(0).lateral('found')
            return sa_select(one).select_from(given.join(one, true()))
        sql = _keyed_sql(conn, ('rows', table, names, key_names), build)
        return list(_run_sql(conn, sql, _array_binds(len(key), keys)))
    # One single-key select for each key, not a row-value ``IN``: with statistics SQLite
    # searches that by a prefix of the key and reads every row under it (TK-350).
    probe = (f"select {', '.join(names)} from {table} "
             f"where {' and '.join(n + ' = ?' for n in key_names)}")
    out: list[Row] = []
    size = IDS_PER_STATEMENT // len(key)                # also under the 500 of a compound
    for i in range(0, len(keys), size):
        part = keys[i:i + size]
        out += conn.exec_driver_sql(' union all '.join([probe] * len(part)),
                                    tuple(v for k in part for v in k))
    return out


def upsert_rows(session: Session, table: Table, names: Sequence[str], key: Sequence[str],
                rows: Sequence[tuple]) -> None:
    """Insert ``rows``, the values of the columns ``names``; a row whose ``key`` columns are
    there already takes the other values instead. No two of ``rows`` share a key."""
    if not rows:
        return
    conn, sqlite = session.connection(), is_sqlite(session)

    def build():
        stmt: Any = (sqlite_insert if sqlite else postgresql_insert)(table)
        if sqlite:
            stmt = stmt.values({n: bindparam(n) for n in names})
        else:
            given = _bound_arrays([table.c[n] for n in names])
            stmt = stmt.from_select(
                list(names), sa_select(*(given.c[f'c{i}'] for i in range(len(names)))))
        return stmt.on_conflict_do_update(
            index_elements=list(key),
            set_={n: stmt.excluded[n] for n in names if n not in key})

    sql = _keyed_sql(conn, ('upsert', table.name, tuple(names), tuple(key)), build)
    _run_sql(conn, sql, [dict(zip(names, r, strict=True)) for r in rows] if sqlite
             else _array_binds(len(names), rows))


def delete_by_key(session: Session, table: Table, key: Sequence[str],
                  keys: Sequence[tuple]) -> None:
    """Delete the rows whose ``key`` columns hold one of ``keys``."""
    if not keys:
        return
    conn, sqlite = session.connection(), is_sqlite(session)

    def build():
        if sqlite:
            return delete(table).where(*(table.c[c] == bindparam(f'k{i}')
                                         for i, c in enumerate(key)))
        given = _bound_arrays([table.c[c] for c in key])
        return delete(table).where(*(table.c[c] == given.c[f'c{i}'] for i, c in enumerate(key)))

    sql = _keyed_sql(conn, ('delete', table.name, tuple(key)), build)
    _run_sql(conn, sql, [{f'k{i}': v for i, v in enumerate(k)} for k in keys] if sqlite
             else _array_binds(len(key), keys))


def reached_names(session: Session, store_id: str, sources: Sequence[int], object_type: str,
                  predicate: str) -> list[Row]:
    """``(source, node id, name)`` of the ``(object_type, predicate)`` nodes that each of
    ``sources`` reaches, as stored."""
    e, n = Edge.__table__, Node.__table__                # type: ignore[attr-defined]
    return rows_by_id(session, (e.c.subject_id, n.c.id, n.c.name), e.c.subject_id, sources,
                      e.c.store_id == store_id, e.c.indirect_edge_count > 0,
                      n.c.type == object_type, n.c.predicate == predicate,
                      joined=e.join(n, n.c.id == e.c.object_id))


def recorders(session: Session, store_id: str, ids: Sequence[int],
              except_on: Sequence[int]) -> Iterator[Row]:
    """``(node id, one object whose residue names it, one such object that still exists)`` of
    each live node in ``ids``, leaving out the objects ``except_on``. An existence probe per
    node: thousands of residues can name one."""
    n, ref = Node.__table__, ResidueRef.__table__        # type: ignore[attr-defined]
    alive = n.alias('object')
    naming = sa_select(ref.c.object_node_id).where(
        ref.c.store_id == store_id, ref.c.subject_node_id == n.c.id,
        ref.c.object_node_id.not_in(except_on)).correlate(n)
    size = IDS_PER_STATEMENT // 3
    for i in range(0, len(ids), size):
        yield from session.connection().execute(sa_select(
            n.c.id, naming.limit(1).scalar_subquery(),
            naming.where(sa_select(alive.c.id).where(
                alive.c.id == ref.c.object_node_id).correlate(ref).exists())
            .limit(1).scalar_subquery()).where(n.c.id.in_(ids[i:i + size])))


class _ThreadFlag(threading.local):
    """A boolean whose value is private to the thread that set it, default False.

    Backs the delta processor's derived-write window (ZT-P1-8e), whose whole job is
    to say "the WRITE I am doing right now is the processor's". A plain attribute
    answered that question for every thread at once, so a window opened by the
    cascade on one thread also opened it for an unrelated user write on another --
    and that window is the ONLY thing standing between a user tuple and a derived
    (processor-owned) family, i.e. the failure is an authorization-state corruption
    that commits cleanly, not an error anyone sees.

    Subclassing ``threading.local`` rather than holding one is what supplies the
    DEFAULT: an attribute never set in the current thread falls back to the class
    attribute, so a thread that never opened the window reads a CLOSED one -- which
    is the fail-closed direction at every read site."""
    on = False

# --------------------------------------------------------------------------- #
# Per-write closure fan-out cap (zero-trust review ZT-P1-6a)
# --------------------------------------------------------------------------- #

#: Ceiling on the number of closure rows ONE direct-edge addition may materialise.
#: There was no fuel counter, fan-out cap, depth limit or tuple quota anywhere in
#: this library; a single write expands |ancestors(subject)| x |descendants(object)|
#: rows (240 raw tuples in a hub topology measured 14,640 closure rows in 5.1 s) and
#: does it INSIDE ``advance_index`` while holding both the source lock and the graph
#: store lock -- so one write stalls every other writer on the store for its whole
#: duration. This is a BLAST-RADIUS bound, not an authorization policy.
#:
#: The default is chosen so it cannot refuse anything this repo has ever written:
#: instrumented over the whole suite (re-measured 2026-10-17, TK153: 906 tests reach a
#: cap comparison), the largest single-write expansion is 93 rows in ``tests/``
#: (``test_tk111_path_count_bound.py``) apart from the deliberate 440-row control in
#: ``test_reg17_closure_fanout_cap.py``, and 124 rows in ``formal/conformance/``
#: (2026-10-16); 2026-07-27 it was 44 / 124. The tests/ figure regenerates with
#: ``formal/probes/tk153_fanout_probe_plugin_2026_10_17.py``. So this leaves ~800x
#: headroom over 124 and still admits e.g. granting one 90,000-member group (the
#: 440-row control is a test of the cap itself, not a write the suite needs). An
#: operator who wants a
#: bound that actually bites should MEASURE their own topology and lower it
#: (``max_closure_fanout=`` or the env var below); the point of the default is to
#: turn "unbounded" into "bounded and visible", not to guess a workload. ``0``
#: disables the check entirely.
DEFAULT_MAX_CLOSURE_FANOUT = 100_000

#: Process-wide override for ``DEFAULT_MAX_CLOSURE_FANOUT``, so an operator can retune
#: the bound without touching every ``ReachabilityIndex`` construction site (the
#: constructor argument still wins, and is what a per-store policy should use).
MAX_CLOSURE_FANOUT_ENV = 'ZANZIBAR_MAX_CLOSURE_FANOUT'

#: Largest path count a closure row may hold (``TK111``): the int4 ceiling, because
#: ``Edge.indirect_edge_count`` is ``INTEGER`` and that is int4 on PostgreSQL, the
#: only supported server. Applied on SQLite too (int64 there) so both dialects refuse
#: the same write. Not a knob: it is a storage-width fact, not a policy.
MAX_PATH_COUNT = 2**31 - 1


def resolve_max_closure_fanout(value: int | None) -> int:
    """Constructor argument > environment > module default; ``0`` means unbounded.

    Fails LOUD on a malformed setting rather than falling back to the default: a
    typo'd env var silently restoring the unbounded behaviour is precisely the class
    of "safe by default" that is not."""
    if value is None:
        raw = os.environ.get(MAX_CLOSURE_FANOUT_ENV)
        if raw is None or raw.strip() == '':
            return DEFAULT_MAX_CLOSURE_FANOUT
        try:
            value = int(raw)
        except ValueError as e:
            raise ValueError(
                f'{MAX_CLOSURE_FANOUT_ENV}={raw!r} is not an integer (use a positive '
                f'row count, or 0 to disable the cap)') from e
    if value < 0:
        raise ValueError(
            f'max_closure_fanout must be >= 0 (0 disables the cap), got {value}')
    return value


# --------------------------------------------------------------------------- #
# Writer serialization primitives (zero-trust review ZT-P1-4)
# --------------------------------------------------------------------------- #

#: Minimum SQLite ``busy_timeout`` (ms) this library installs on a connection before
#: taking a write lock. SQLite's own busy handler IS the correct backoff for write-lock
#: contention -- it retries internally instead of failing the statement -- and its
#: default is 0 (fail immediately). A caller that already configured a HIGHER timeout
#: keeps it; nothing is ever lowered.
SQLITE_BUSY_TIMEOUT_MS = 10_000

#: Bounded statement-level retry for the residual ``SQLITE_BUSY`` that the busy handler
#: cannot absorb (e.g. a WAL write-after-read snapshot conflict, which fails instantly
#: by design). Exponential backoff; after the last attempt the error propagates so the
#: caller can retry the whole transaction on a fresh snapshot.
SQLITE_BUSY_RETRIES = 4
SQLITE_BUSY_BACKOFF = 0.01


class WriteLockUnsafe(ZanzibarError, RuntimeError):
    """The documented per-store write lock cannot actually be taken on this session's
    bind, so a write's check-then-act admission is not atomic against other writers.
    The message names the configuration fix."""
    # Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-4.


def is_sqlite(session: Session) -> bool:
    """True when this session's bind is SQLite (pysqlite renders ``FOR UPDATE`` to
    NOTHING, so the lock path has to differ -- see ``take_row_write_lock``)."""
    try:
        return session.get_bind().dialect.name == 'sqlite'
    except Exception:                                   # pragma: no cover - no bind
        return False


def rows_past(sqlite: bool, key, seq, after_key, after_seq):
    """The rows from which ``ORDER BY key, seq LIMIT 1`` tells whether ``after_key`` has a row
    past ``after_seq``: it has one exactly when that first row is its own (on PostgreSQL the
    first row can be a later key's). Each database seeks an index on (key, seq) with one of
    these forms only: PostgreSQL plans the plain comparison on the primary key ``seq`` and
    walks other keys' rows, and SQLite, where ``seq`` is the rowid, seeks a row comparison by
    ``key`` alone and walks all of that key's rows (TK-390)."""
    if sqlite:
        return (key == after_key) & (seq > after_seq)
    return tuple_(key, seq) > tuple_(after_key, after_seq)


def blob_byte(sqlite: bool, blob, offset: int):
    """The byte at ``offset`` (from 0) of a binary column, as a SQL number. Only inside a test
    that the value is long enough: past its end PostgreSQL raises an error."""
    if not sqlite:
        return func.get_byte(blob, offset)
    digits = func.hex(func.substr(blob, offset + 1, 1))         # SQLite has no ``get_byte``

    def digit(at: int):
        return func.instr(literal_column("'0123456789ABCDEF'"), func.substr(digits, at, 1)) - 1
    return digit(1) * 16 + digit(2)


def _sqlite_raw_connection(session: Session):
    """The raw ``sqlite3.Connection`` behind this session (for ``in_transaction``)."""
    return session.connection().connection.dbapi_connection


def _sqlite_busy(exc: BaseException) -> bool:
    msg = str(getattr(exc, 'orig', exc)).lower()
    return 'locked' in msg or 'busy' in msg


#: ``Connection.info`` key of that function's memo.
_BUSY_TIMEOUT_MEMO = '_zanzibar_busy_timeout_ms'


def _ensure_sqlite_busy_timeout(session: Session) -> None:
    """Raise this connection's ``busy_timeout`` to ``SQLITE_BUSY_TIMEOUT_MS`` if it is
    lower. SQLite's busy handler is the in-engine retry-with-backoff for write-lock
    contention; with the default 0 a second writer fails instantly instead of waiting
    (there was no ``SQLITE_BUSY`` handling anywhere in the library -- ZT-P1-4).

    Memoized in ``Connection.info``, whose lifetime is exactly the DBAPI connection's --
    the same scope the PRAGMA itself has -- so this costs one extra round trip per
    connection, not one per lock."""
    conn = session.connection()
    if conn.info.get(_BUSY_TIMEOUT_MEMO, 0) >= SQLITE_BUSY_TIMEOUT_MS:
        return
    current = conn.exec_driver_sql('PRAGMA busy_timeout').scalar()
    conn.info[_BUSY_TIMEOUT_MEMO] = max(int(current or 0), SQLITE_BUSY_TIMEOUT_MS)
    if current is None or int(current) < SQLITE_BUSY_TIMEOUT_MS:
        # PRAGMA takes no bound parameters; the value is a module constant int, so
        # this stays inside the project's "no user data in raw SQL" property.
        conn.exec_driver_sql(f'PRAGMA busy_timeout={int(SQLITE_BUSY_TIMEOUT_MS)}')


#: SQLSTATEs by which the server refuses the store row's lock, and what each one means.
_NO_LOCK = {'42501': f'the database role has no UPDATE privilege on {IndexStore.__tablename__}',
            '25006': 'the transaction is read only (a hot standby)',
            '55P03': 'the lock was not had within lock_timeout'}


def driver_in_transaction(raw: Any) -> bool:
    """Whether the server already holds a transaction open on this driver connection, so that
    PostgreSQL would refuse a new isolation level. False where the driver cannot say."""
    # 0 is "idle" in psycopg2 and psycopg.
    return getattr(getattr(raw, 'info', None), 'transaction_status', 0) != 0


@contextmanager
def one_state(session: Session, store_id: str) -> Iterator[str | None]:
    """For reads of several statements that no commit can tear, in the caller's own
    transaction. Yields None when that holds, else why it cannot be had.

    PostgreSQL: the store's row is locked ``FOR SHARE``, so index writers wait until the block
    ends. SQLite: a savepoint keeps one snapshot (without WAL, writers wait too). Both end by
    ``ROLLBACK TO SAVEPOINT``, which gives the lock back; nothing of the caller's is flushed,
    expired or committed. The block must only read."""
    # TK-387. Plain SAVEPOINT statements: ``begin_nested`` flushes, and expires on rollback.
    conn = session.connection()
    sqlite = is_sqlite(session)
    if not sqlite and getattr(conn.connection.driver_connection, 'autocommit', False) is True:
        yield 'the connection is in autocommit mode, where a lock ends with its statement'
        return
    conn.exec_driver_sql('SAVEPOINT zanzibar_one_state')
    try:
        why = None
        if not sqlite:
            try:
                conn.execute(sa_select(IndexStore.__table__.c.id)  # type: ignore[attr-defined]
                             .where(IndexStore.__table__.c.id == store_id)  # type: ignore[attr-defined]
                             .with_for_update(read=True))
            except DBAPIError as exc:
                why = _NO_LOCK.get(getattr(exc.orig, 'pgcode', None) or '')
                if why is None:
                    raise
                conn.exec_driver_sql('ROLLBACK TO SAVEPOINT zanzibar_one_state')
        with session.no_autoflush:          # a flush would be rolled back below
            yield why
    finally:
        conn.exec_driver_sql('ROLLBACK TO SAVEPOINT zanzibar_one_state')
        conn.exec_driver_sql('RELEASE SAVEPOINT zanzibar_one_state')


def hold_one_state(session: Session, store_id: str) -> tuple[bool, Callable[[], None]]:
    """Make every later read of the caller's transaction see one state of the store's index,
    until that transaction ends. Returns whether the store has a row, and what to call after
    the last read.

    PostgreSQL: a transaction at REPEATABLE READ or above has one state already; any other
    takes the store's row ``FOR SHARE``, so index writers wait. SQLite: a transaction is
    begun where the driver has none, and the returned call ends that one, so long as nothing
    was written since. Nothing of the caller's is flushed, committed or rolled back.
    Autocommit, and a lock the server refuses, raise ``WriteLockUnsafe``."""
    # TK-372 step S3. No savepoint around the reads (as ``one_state``): a caller may write
    # between them, and rolling back to it would undo those writes.
    conn = session.connection()
    raw: Any = conn.connection.driver_connection
    row = sa_select(IndexStore.__table__.c.id).where(  # type: ignore[attr-defined]
        IndexStore.__table__.c.id == store_id)  # type: ignore[attr-defined]
    if is_sqlite(session):
        end = _nothing_to_end
        if not raw.in_transaction:
            if raw.isolation_level is None or getattr(raw, 'autocommit', None) is True:
                raise _no_one_state('the connection is in autocommit mode', server=False)
            conn.exec_driver_sql('BEGIN')
            end = _ending_own_read(session, conn, raw)
        return conn.execute(row).first() is not None, end
    autocommit = getattr(raw, 'autocommit', False) is True
    if autocommit and not driver_in_transaction(raw):
        raise _no_one_state('the connection is in autocommit mode')
    if conn.exec_driver_sql('SHOW transaction_isolation').scalar() in (
            'repeatable read', 'serializable'):
        return conn.execute(row).first() is not None, _nothing_to_end
    conn.exec_driver_sql('SAVEPOINT zanzibar_hold')      # only to keep a refusal harmless
    try:
        found = conn.execute(row.with_for_update(read=True)).first() is not None
    except DBAPIError as exc:
        why = _NO_LOCK.get(getattr(exc.orig, 'pgcode', None) or '')
        conn.exec_driver_sql('ROLLBACK TO SAVEPOINT zanzibar_hold')
        conn.exec_driver_sql('RELEASE SAVEPOINT zanzibar_hold')
        if why is None:
            raise
        raise _no_one_state(why) from exc
    conn.exec_driver_sql('RELEASE SAVEPOINT zanzibar_hold')      # the lock stays
    return found, _nothing_to_end


def _nothing_to_end() -> None:
    pass


def _ending_own_read(session: Session, conn: Any, raw: Any) -> Callable[[], None]:
    """Ends the SQLite transaction ``hold_one_state`` has just begun, so that the session's
    later reads are not left on its snapshot. A transaction the caller has written in, or
    opened a savepoint in, is left to the caller."""
    def marks() -> tuple:
        return (session.get_transaction(), session.get_nested_transaction(), raw.total_changes,
                conn.exec_driver_sql('PRAGMA schema_version').scalar())

    held = marks()

    def end() -> None:
        if raw.in_transaction and marks() == held:
            conn.exec_driver_sql('COMMIT')
    return end


def _no_one_state(why: str, *, server: bool = True) -> WriteLockUnsafe:
    other = ', or one at REPEATABLE READ, which needs no lock' if server else ''
    return WriteLockUnsafe(
        f'the pairs cannot be read in one state of the database: {why}. Use an ordinary '
        f'transaction{other}.')


def take_row_write_lock(session: Session, lock_select, lock_update):
    """Take the per-store write lock for the rest of the transaction.

    Two arms, one contract ("no other writer can commit against this store until this
    transaction ends"):

    * **PostgreSQL** (the supported server; this arm is what any non-SQLite dialect
      gets) -- ``lock_select``, a ``SELECT ... FOR UPDATE`` on the store's lock row.
      It blocks a second writer, at ROW granularity, and releases on commit.
    * **SQLite** -- ``with_for_update()`` compiles to a PLAIN SELECT on pysqlite (no
      ``FOR UPDATE`` in the emitted statement; verified), so the documented lock was a
      silent NO-OP and, worse, pysqlite's default ``isolation_level=''`` runs SELECTs
      in autocommit, so the validating reads of a write were not even in the same
      transaction as its INSERT. We therefore issue ``lock_update`` -- a no-op UPDATE
      of the same lock row -- which takes SQLite's RESERVED (database write) lock for
      the rest of the transaction: a genuine writer serialization, and it promotes the
      connection into a real transaction so every subsequent SELECT of the check-then-
      act sequence reads inside it. Verified empirically: a second connection's write
      blocks while the lock is held, and the UPDATE takes the lock even when it
      matches zero rows (a store row that does not exist yet).

    SQLITE_BUSY: the busy timeout is floored first (SQLite's own backoff), then a
    bounded statement-level retry covers the residual; after that the error propagates
    for the caller to retry the transaction (the existing concurrency tests already
    retry ``OperationalError``)."""
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-4;
    # ``tests/test_postgres_ha.py``.
    if not is_sqlite(session):
        return session.exec(lock_select).first()
    _ensure_sqlite_busy_timeout(session)
    stmt = lock_update.execution_options(synchronize_session=False)
    for attempt in range(SQLITE_BUSY_RETRIES):
        try:
            result = session.execute(stmt)
            # An UPDATE with RETURNING is read to its end, or SQLite refuses the commit.
            return result.first() if getattr(result, 'returns_rows', True) else None
        except OperationalError as exc:
            last = attempt == SQLITE_BUSY_RETRIES - 1
            if last or not _sqlite_busy(exc) or not session.is_active:
                raise
            time.sleep(SQLITE_BUSY_BACKOFF * (2 ** attempt))


def try_row_write_lock(session: Session, lock_select, lock_update, *,
                       shared: bool = False) -> bool:
    """``take_row_write_lock`` for a caller that has something better to do than wait: ask
    for the lock once and say whether it was given. For optional work (filling a cache), never
    for a write that has to happen.

    ``lock_select`` is a plain SELECT of the row; how to lock it is added here (``shared``:
    ``FOR SHARE``). ``lock_update`` is the no-op UPDATE of the same row, with the same WHERE.

    True: the row exists and is locked until the transaction ends. False: someone else holds
    it, or there is no such row. On SQLite the statement can leave a transaction open, or the
    write lock held, after False too: end the transaction. ``shared`` is exclusive there.

    Nothing is flushed first, since a flush can wait for a lock. An error that is not "busy"
    (a read-only server or file) is raised.

    Two waits are not covered. On PostgreSQL only a lock on the ROW is skipped: a lock on the
    whole table (``ALTER TABLE``, ``LOCK TABLE``) still blocks this call, for ever unless
    ``lock_timeout`` is set. On SQLite an engine whose ``begin`` listener sends
    ``BEGIN IMMEDIATE`` takes the lock, and waits for it, before this is asked.

    A connection in autocommit mode is refused with ``WriteLockUnsafe`` once it was asked: it
    drops the lock at the end of the statement that takes it."""
    # Provenance: docs/roaring-build-plan-2026-12-23.md stage S2; pinned by
    # tests/test_roaring_seams.py.
    if not is_sqlite(session):
        with session.no_autoflush:
            given = session.execute(
                lock_select.with_for_update(read=shared, skip_locked=True)).first() is not None
        raw = session.connection().connection.driver_connection
        # Asked of the driver, after the lock: 0 is "idle" in psycopg2 and psycopg.
        if getattr(getattr(raw, 'info', None), 'transaction_status', None) == 0:
            raise WriteLockUnsafe(
                "this connection is in autocommit mode, so the row lock was released the "
                "moment it was taken. Open the engine without isolation_level='AUTOCOMMIT' "
                "and leave the driver connection's own autocommit off.")
        return given
    conn = session.connection()
    # The memo is out while the timeout is 0: if two interrupts cut both restores off, the
    # next ``_ensure_sqlite_busy_timeout`` on this pooled connection looks, and raises it
    # again. Until then a read on that connection does not wait for a lock.
    memo = conn.info.pop(_BUSY_TIMEOUT_MEMO, None)
    before = int(conn.exec_driver_sql('PRAGMA busy_timeout').scalar() or 0)

    def restore() -> None:
        if not (conn.closed or conn.invalidated):       # else the driver connection is gone
            conn.exec_driver_sql(f'PRAGMA busy_timeout={before}')
            if memo is not None:
                conn.info[_BUSY_TIMEOUT_MEMO] = memo

    try:
        try:
            conn.exec_driver_sql('PRAGMA busy_timeout=0')
            with session.no_autoflush:
                found = cast(CursorResult, session.execute(
                    lock_update.execution_options(synchronize_session=False))).rowcount > 0
        except OperationalError as exc:
            if not _sqlite_busy(exc):
                raise
            return False
        finally:
            restore()
    except BaseException:
        restore()                       # an interrupt may have cut the first one off
        raise
    assert_write_lock_effective(session)
    return found


def is_read_only(session: Session) -> bool:
    """True when the server would refuse any write in this transaction (a hot standby, or
    ``default_transaction_read_only``). Not asked on SQLite, where opening a ``Store`` takes
    the write lock anyway."""
    if is_sqlite(session):
        return False
    return session.connection().exec_driver_sql('SHOW transaction_read_only').scalar() == 'on'


def analyze_table(session: Session, table: str) -> None:
    """Let PostgreSQL count ``table`` after a bulk load; nothing on SQLite.

    Until autovacuum comes by, the planner takes a freshly filled table for an empty one, and
    a join to it can then read it in full for every row. Runs inside the open transaction and
    sees its rows. It holds a lock until the transaction ends that a second ANALYZE of the same
    table waits for (readers and writers do not), so call it last. A role that does not own
    the table gets a warning from the server, not an error."""
    if not is_sqlite(session):
        session.connection().exec_driver_sql(f'ANALYZE {table}')


#: Rows per statement of a bulk load.
BULK_ROWS = 20_000


def next_id_past(session: Session, table: str, floor: int) -> int | None:
    """Make this and every later row of ``table`` take an id above ``floor``. Returns the id to
    write the next row with, or ``None`` where the sequence was moved and gives it itself. Never
    lands an id at or below ``floor`` (TK-372)."""
    conn = session.connection()
    if is_sqlite(session):
        # The rowid follows the highest row there is, so one row written high is enough.
        last = conn.exec_driver_sql(f'select coalesce(max(id), 0) from {table}').scalar_one()
        return max(floor, last) + 1
    seq = f"pg_get_serial_sequence('{table}', 'id')"
    conn.exec_driver_sql(f'select setval({seq}, {int(floor)}) where '
                         f'coalesce(pg_sequence_last_value({seq}::regclass), 0) < {int(floor)}')
    return None


def reserve_node_ids(session: Session, count: int) -> list[tuple[int, int]]:
    """``count`` ids for new rows of ``zanzibar_node_v2``, as ascending runs ``(first, last)``.

    They come from where the table takes its own, so no id is handed out twice: not to another
    store of the database, not to a writer beside this one, not after a rebuild deleted the
    rows, not after a rollback on PostgreSQL. (A rollback on SQLite takes the ids back, together
    with everything that could have shown them to anybody.)

    On SQLite the caller must hold the write lock and insert the rows in this transaction: the
    insert is what moves the table's counter. On PostgreSQL others draw from the same sequence
    meanwhile, which only cuts a run in two."""
    # TK154 (``Node``) is the promise this keeps for a build that chooses its ids itself.
    if count <= 0:
        return []
    conn = session.connection()
    if is_sqlite(session):
        last = conn.exec_driver_sql(f'select coalesce(max(id), 0) from {Node.__tablename__}').scalar_one()
        # The counter's table is there once any table has AUTOINCREMENT. A file whose
        # ``zanzibar_node_v2`` is older than that has only the highest id, for inserts too.
        if conn.exec_driver_sql("select 1 from sqlite_master where name = 'sqlite_sequence'").first():
            last = max(last, conn.exec_driver_sql(
                f"select coalesce(max(seq), 0) from sqlite_sequence where name = '{Node.__tablename__}'"
            ).scalar_one())
        return [(last + 1, last + count)]
    runs: list[tuple[int, int]] = []
    for start in range(0, count, BULK_ROWS):
        drawn = conn.exec_driver_sql(
            f"select nextval(pg_get_serial_sequence('{Node.__tablename__}', 'id')) "
            f'from generate_series(1, {min(BULK_ROWS, count - start)})').scalars()
        for v in sorted(drawn):
            if runs and runs[-1][1] + 1 == v:
                runs[-1] = (runs[-1][0], v)
            else:
                runs.append((v, v))
    return runs


def load_rows(session: Session, table: Any, columns: tuple[str, ...],
              rows: Iterable[tuple]) -> int:
    """Append many rows to ``table`` inside the session's own transaction; how many.

    The fastest way each database offers through the connection the session already has: ``COPY
    FROM STDIN`` on PostgreSQL with psycopg2, ``executemany`` on SQLite, and one ``INSERT`` of
    many rows for any other PostgreSQL driver. ``rows`` may be a generator: ``BULK_ROWS`` of them
    are held at a time. A driver's error comes out as SQLAlchemy's, as from any statement.

    The session's listeners see none of this. A caller that writes nodes or edges tells the
    paranoia guard itself (``invariants.py::note_bulk_load``)."""
    conn = session.connection()
    names = ', '.join(columns)
    done = 0
    if is_sqlite(session):
        insert_one = (f"insert into {table.name} ({names}) "
                      f"values ({', '.join('?' * len(columns))})")
        for chunk in itertools.batched(rows, BULK_ROWS, strict=False):
            conn.exec_driver_sql(insert_one, list(chunk))
            done += len(chunk)
        return done
    cursor = conn.connection.cursor()
    try:
        copy = _copy_of(cursor)
        for chunk in itertools.batched(rows, BULK_ROWS, strict=False):
            if copy is None:
                conn.execute(insert(table), [dict(zip(columns, r, strict=True)) for r in chunk])
            else:
                command = f'copy {table.name} ({names}) from stdin'
                try:
                    copy(command, io.StringIO(''.join(map(_copy_line, chunk))))
                except Exception as exc:
                    error = conn.dialect.loaded_dbapi.Error
                    if not isinstance(exc, error):
                        raise
                    raise DBAPIError.instance(command, None, exc, error,
                                              dialect=conn.dialect) from exc
            done += len(chunk)
    finally:
        cursor.close()
    return done


def _copy_of(cursor) -> Any:
    """The driver's own ``COPY`` call: psycopg2 has it, others do not."""
    return getattr(cursor, 'copy_expert', None)


_COPY_ESCAPES = str.maketrans({'\\': r'\\', '\t': r'\t', '\n': r'\n', '\r': r'\r'})


def _copy_line(row: tuple) -> str:
    """One row in ``COPY``'s text format. Bytes go as ``bytea``'s hex form."""
    return '\t'.join([
        value.translate(_COPY_ESCAPES) if type(value) is str
        else r'\\x' + value.hex() if type(value) is bytes
        else ('t' if value else 'f') if type(value) is bool
        else r'\N' if value is None else str(value) for value in row]) + '\n'


def side_engine(session: Session) -> Engine | None:
    """The engine to open a second connection on, beside ``session``'s own. ``None`` when
    there is no second connection to have: the session is bound to a ``Connection``, or its
    pool hands every caller the same one (SQLite in memory). Closing a session on that one
    would roll the caller's transaction back."""
    bind = session.get_bind(IndexStore)
    if not isinstance(bind, Engine) or isinstance(bind.pool, (StaticPool, SingletonThreadPool)):
        return None
    return bind


@contextmanager
def side_session(session: Session) -> Iterator[Session | None]:
    """A short session of our own on ``session``'s engine, for work that must neither commit
    nor roll back anything of the caller's. ``None`` when there is no second connection
    (``side_engine``).

    The block commits what it wants kept; the rest is rolled back at the end, also when an
    interrupt ends it. It runs at READ COMMITTED whatever the engine's default is, and has no
    listeners of the caller's session. It does not see the caller's uncommitted rows, and a
    lock the caller holds blocks it, for ever on PostgreSQL: use ``try_row_write_lock``.

    It takes a connection of its own from the pool, a second one while the caller's transaction
    is open. When the pool has none free, the first statement in the block waits for the
    engine's ``pool_timeout`` (30 seconds unless set) and then raises SQLAlchemy's
    ``TimeoutError``. Threads that each hold one connection and wait here for another can use a
    small pool up between them, so size it for two per thread.

    What the caller set on its own connection (``search_path``, ``SET ROLE``, row-security
    settings) does not carry over: such settings belong on the engine."""
    engine = side_engine(session)
    if engine is None:
        yield None
        return
    if engine.dialect.name != 'sqlite':
        engine = engine.execution_options(isolation_level='READ COMMITTED')
        # This one level may stay on a pooled connection if an interrupt lands inside
        # SQLAlchemy's own set-and-undo. It is the level every session here must have.
    with Session(engine) as side:
        yield side


def store_lock_statements(store_id: str):
    """The (SELECT ... FOR UPDATE, no-op UPDATE) pair that locks one store's row."""
    return (
        select(IndexStore).where(IndexStore.id == store_id).with_for_update(),
        # no-op UPDATE (SQLite arm): same row, unchanged value -- it exists to take the
        # write lock, not to change data.
        update(IndexStore).where(col(IndexStore.id) == store_id)
        .values(description=IndexStore.description),
    )


def probe_store_write_lock(session: Session, store_id: str) -> None:
    """Open-time check: take the store write lock for real and verify it held.

    SQLite only (off it ``FOR UPDATE`` is genuine, and issuing a lock at open would
    break a legitimate read-only open against a hot standby). Call this as the FIRST
    statement of the transaction: before any read has pinned a WAL snapshot, so lock
    contention WAITS on the busy timeout (an effective ``BEGIN IMMEDIATE``) instead of
    failing instantly with SQLite's write-after-read ``SQLITE_BUSY``."""
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-4.
    if not is_sqlite(session):
        return
    take_row_write_lock(session, *store_lock_statements(store_id))
    assert_write_lock_effective(session)


def assert_write_lock_effective(session: Session) -> None:
    """Fail loudly, at open time, when this session cannot hold the write lock at all.
    Dialect-aware: a no-op off SQLite (``FOR UPDATE`` is real there).

    The check is EMPIRICAL rather than a guess at the config: the caller has just
    taken the lock, so the raw connection must now be inside a transaction. It is not
    when the connection runs in autocommit -- SQLAlchemy ``isolation_level='AUTOCOMMIT'``,
    or pysqlite ``isolation_level=None`` / ``autocommit=True`` with nothing emitting
    ``BEGIN`` -- in which case the lock was released the instant it was taken and two
    writers can both pass admission against a state their combined result invalidates.

    Both SAFE configurations pass: pysqlite's DEFAULT (``isolation_level=''``, which
    auto-begins on our lock UPDATE) and the recommended recipe
    (``isolation_level=None`` + a ``begin`` listener emitting ``BEGIN``)."""
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-4.
    if not is_sqlite(session):
        return
    raw = _sqlite_raw_connection(session)
    if getattr(raw, 'in_transaction', False):
        return
    # Provenance: zero-trust review ZT-P1-4; the recipe below is exercised by
    # tests/test_connectedstore_multi_instance.py (TK123 item 14 inlined it).
    raise WriteLockUnsafe(
        "SQLite bind: the per-store write lock did NOT hold -- this connection is in "
        "autocommit mode, so it was released the moment it was taken and a write's "
        "check-then-act admission (duplicate detection, remove-existence, cycle "
        "parity) is not atomic against another writer. "
        "Fix the engine configuration: either leave pysqlite's DEFAULT "
        "isolation_level ('') in place, or use SQLAlchemy's two-listener recipe: "
        "@event.listens_for(engine, 'connect') def _c(dbapi_conn, _rec): "
        "dbapi_conn.isolation_level = None; and @event.listens_for(engine, 'begin') "
        "def _b(conn): conn.exec_driver_sql('BEGIN'). Do NOT open the engine or "
        "session with isolation_level='AUTOCOMMIT', and do not set the sqlite3 "
        "connection's autocommit=True.")


def _pieces(subjects: list[tuple[int, int]], objects: list[tuple[int, int]], bound: int
            ) -> Iterator[tuple[list[tuple[int, int]], list[tuple[int, int]]]]:
    """A block cut into blocks of at most ``bound`` pairs, subject after subject."""
    size = max(1, bound // len(objects))
    for i in range(0, len(subjects), size):
        for j in range(0, len(objects), bound):
            yield subjects[i:i + size], objects[j:j + bound]


#: Key of ``Session.info``: ``{store id: derived relations}`` of the facades built on it.
DERIVED_FAMILIES = 'zanzibar.derived_families'


class ReachabilityIndex:
    """
    Stateful interface to interact with the transitive closure DAG.
    Operates inside a provided Session to allow multi-edge transactional batching.

    Concurrency: every write takes a per-store row lock (``SELECT ... FOR UPDATE`` on
    PostgreSQL; SQLite's database write lock) so that a whole logical write -- the check-then-act cycle test *and* the
    read-modify-write ref-count updates across the affected closure region -- is atomic
    with respect to other writers to the same store. Without it, two concurrent writers on
    a real MVCC backend (PostgreSQL at READ COMMITTED, the only supported server/level
    combination) would (a) lose ref-count increments on any shared edge and (b) be able to
    each pass the cycle check yet jointly create a cycle. The lock is per store rather
    than per edge because the rows a write touches are only discovered while walking
    the graph, and locking them one by one in that order could deadlock.
    """

    def __init__(self, session: Session, store_id: str, *,
                 max_closure_fanout: int | None = None):
        validate_store_id(store_id)  # TK127 follow-up: before any statement
        self.session = session
        self.store_id = store_id
        # Per-write closure fan-out cap (ZT-P1-6a). Resolved once, here, so the value
        # an index enforces is fixed at construction and cannot be moved under a
        # running transaction by an env change; see ``resolve_max_closure_fanout``.
        self.max_closure_fanout = resolve_max_closure_fanout(max_closure_fanout)
        # When True, direct-edge writes flag their rows Edge.derived (boolean spec
        # §4/I5). Only the delta processor's façade path sets this, around its own
        # writes into derived-public families. THREAD-SCOPED (ZT-P1-8e): this is the
        # downstream half of ``WildcardIndex.processor_writes`` -- see the property
        # below and that attribute's comment for why the window must belong to the
        # thread that opened it.
        self._writing_derived_flag = _ThreadFlag()
        #: ``(object type, relation)`` of the schema's derived relations, set by the
        #: ``WildcardIndex`` over this index; a set store refuses other writes into them (TK-388).
        #: ``None``: no facade here, ``_derived_of_store`` asks the session.
        self.derived_families: frozenset[tuple[str, str]] | None = None
        # TK112 (2026-10-03b): the fan-out cap is a SYNC-ADMISSION bound. The async apply
        # step and the non-bulk ``build_index`` replay rows that are already committed
        # truth, so they open this window and an over-cap edge is materialised with a
        # warning instead of refused. THREAD-SCOPED for the same reason as
        # ``_writing_derived_flag``. See ``fanout_cap_suspended``.
        self._fanout_cap_suspended = _ThreadFlag()
        # Identity of the SessionTransaction under which this store's FOR UPDATE lock
        # is already held (perf P12a). ``None`` = no lock taken in the current
        # transaction. See ``_lock_store``.
        self._locked_txn: tuple | None = None
        # Whether the store's pairs are compressed sets (``pairform.py``). For a read it is only
        # a guess that each statement checks; a write goes by what the locked row said.
        self.sets_form = False
        self._locked_sets = False
        # What one lookup has resolved: ``(predicate, type, name, wildcard)`` -> the node, or
        # ``None`` for "there is none". ``None`` on every index but the private copy that
        # lookup reads through (``WildcardIndex._read_once``). Reads use it and writes never do:
        # inside a write call the ``Overlay`` answers, before this is asked.
        self._node_cache: dict[tuple[str, str, str, str], Node | None] | None = None

    @property
    def _writing_derived(self) -> bool:
        """Whether THIS thread is inside the delta processor's derived-write window.

        A plain instance bool made the window shared state: with two threads on one
        index, thread A's processor write decided whether thread B's row got stamped
        ``derived``, which is an I5 (derived-exclusivity) violation that survives
        commit rather than a DB error. Reading per-thread makes an un-opened window
        read closed, which is the fail-CLOSED direction on both sites that consult it
        (a missing stamp trips I5's checker loudly; a spurious one is a grant)."""
        return self._writing_derived_flag.on

    @_writing_derived.setter
    def _writing_derived(self, value: bool) -> None:
        self._writing_derived_flag.on = bool(value)

    @contextmanager
    def fanout_cap_suspended(self):
        """Do not REFUSE over-cap additions in this thread for the duration; log them.

        For callers that replay rows already committed to the tuple log
        (``Store.catch_up``, ``zanzibar.store.build.build_index``). There the
        cap cannot refuse the write, only stall the index behind it until an operator
        raises the cap, and the data never shrinks to let it through. On those paths it
        also bounds nothing it was built for: the stall it guards against is one write
        holding the SOURCE lock, and the async apply holds only the graph store lock.
        The path-count bound (``MAX_PATH_COUNT``) is a storage-width fact and is NOT
        suspended. Re-entrant: restores whatever was in force before."""
        # Provenance (moved out of the docstring, TK123 item 14): decision and reasoning:
        # docs/tk111-stall-aware-freshness-2026-10-02.md sec 7.
        prior = self._fanout_cap_suspended.on
        self._fanout_cap_suspended.on = True
        try:
            yield
        finally:
            self._fanout_cap_suspended.on = prior

    @contextmanager
    def _write_call(self) -> Iterator[Overlay]:
        """One write: takes the store lock, then keeps everything the write reads and changes in
        an ``Overlay`` (``overlay.py``) and sends it to the database when the outermost call
        ends. Every method below that changes something runs in one; ``advance_index`` and
        ``run_cascade`` open one around all they do."""
        m = opened(self.session, self.store_id)
        if m is not None:
            yield m
            return
        self._lock_store()                      # before the first read
        with write_call(self.session, self.store_id, sets=self._locked_sets) as m:
            yield m

    def _load_nodes(self, ids: Iterable[int]) -> dict[int, Node]:
        """The live nodes with these ids, a bounded number per statement."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.load_nodes(ids)
        want = list(dict.fromkeys(ids))
        out: dict[int, Node] = {}
        for start in range(0, len(want), IDS_PER_STATEMENT):
            for n in self.session.exec(
                    select(Node).where(Node.store_id == self.store_id)
                    .where(col(Node.id).in_(want[start:start + IDS_PER_STATEMENT]))):
                out[persisted_id(n)] = n
        return out

    def _node_facts(self, ids: Iterable[int]) -> dict[int, Any]:
        """``_load_nodes`` for a reader that wants only ``id``, ``predicate``, ``type``,
        ``name`` and ``wildcard``. Outside a write these are plain rows, not ``Node`` objects:
        a large answer would leave the session's identity map large for good (TK-400)."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.load_nodes(ids)
        want = list(dict.fromkeys(ids))
        out: dict[int, Any] = {}
        columns = (col(Node.id), col(Node.predicate), col(Node.type), col(Node.name),
                   col(Node.wildcard))
        for start in range(0, len(want), IDS_PER_STATEMENT):
            part: Sequence[Any] = self.session.exec(
                select(*columns)  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                .where(Node.store_id == self.store_id)
                .where(col(Node.id).in_(want[start:start + IDS_PER_STATEMENT]))).all()
            out.update((row.id, row) for row in part)
        return out

    def _lock_store(self) -> None:
        """Serialize concurrent writers to this store for the rest of the transaction.

        A single ``add_edge`` / ``remove_edge`` mutates a data-dependent set of
        transitive-closure rows *and* performs a check-then-act cycle test; both must be
        atomic w.r.t. other writers. We take a row-level ``FOR UPDATE`` lock on the store
        row rather than locking each affected edge: the affected set is discovered while
        walking the graph, so locking it piecemeal in graph order invites deadlocks --
        serializing at store granularity is deadlock-free and matches the reality that one
        logical write already touches many rows.

        On PostgreSQL this blocks other writers to the store until this transaction
        commits/rolls back; that the block is real and row-granular is now observed, not
        assumed (``tests/test_postgres_ha.py`` holds this very ``IndexStore`` row and watches
        a writer queue on it). A missing store row simply yields no lock (harmless).

        SQLITE (ZT-P1-4, 2026-07-26): ``with_for_update()`` compiles to a plain SELECT
        on pysqlite, so this lock used to be a silent NO-OP -- the old docstring's
        "the engine already takes a database-level write lock" is only true from the
        first WRITE statement onward, which is *after* the check-then-act cycle test
        and (with pysqlite's default ``isolation_level=''``) not even in the same
        transaction as the validating SELECTs. ``take_row_write_lock`` therefore issues
        a no-op UPDATE of the store row on a SQLite bind, which takes SQLite's RESERVED
        write lock here, at lock time, and holds it until the transaction ends.

        Transaction-scoped memo (perf P12a): the lock is held for the whole transaction,
        so re-issuing the ``SELECT ... FOR UPDATE`` on a row this transaction already
        locked is a pure no-op round trip. We remember the ``SessionTransaction`` object
        under which the lock was taken and short-circuit while it is still live. Keying
        on the object *identity* (not a boolean) is what makes this rollback-safe:
        ``Session.get_transaction()`` returns a fresh ``SessionTransaction`` after every
        commit/rollback and ``None`` before autobegin, so the memo can never match into a
        retried transaction -- a retry re-takes the real lock, which is exactly the
        lost-update guard this method exists to provide.

        SAVEPOINTS (ZT-P1-7, 2026-07-26): the memo key is the ``(root, nested)`` pair,
        NOT the root alone. ``get_transaction()`` returns the ROOT ``SessionTransaction``
        even inside ``begin_nested()``, so keying on it alone was unsound: a caller could
        take the lock inside a savepoint, roll that savepoint back -- PostgreSQL RELEASES
        locks acquired inside a rolled-back savepoint -- and the next call would match the
        memo and take NO lock at all. The repo itself uses no ``begin_nested``, but the
        ``Session`` is caller-supplied, and wrapping a speculative write in a savepoint and
        rolling back on rejection is an ordinary caller pattern. Including the nested
        transaction's identity makes entering or leaving any savepoint invalidate the memo,
        so the real lock is re-taken.
        """
        txn = self.session.get_transaction()
        epoch = self.session.info.get(pairform.FORM_EPOCH, 0)
        key = (txn, self.session.get_nested_transaction(), epoch)
        if txn is not None and key == self._locked_txn:
            return
        _follow_savepoint_rollbacks(self.session)
        self._locked_sets = self.sets_form = self._lock_and_read_form()
        # Capture AFTER the select: the lock SELECT itself may have autobegun the
        # transaction, so ``get_transaction()`` was potentially None above. Store the
        # ``(root, nested)`` pair -- see the savepoint note in the docstring.
        self._locked_txn = (self.session.get_transaction(),
                            self.session.get_nested_transaction(), epoch)

    def _lock_and_read_form(self) -> bool:
        """Take the store's row lock, and say whether that row marks the set form. The row
        comes from the locking statement itself, so no writer can miss a mark made by the
        transaction it waited for."""
        _, touch = store_lock_statements(self.store_id)
        ask = select(IndexStore.description).where(IndexStore.id == self.store_id)
        returns = self.session.get_bind(IndexStore).dialect.update_returning
        row = take_row_write_lock(self.session, ask.with_for_update(),
                                  touch.returning(IndexStore.description) if returns else touch)
        if row is None and not returns:                     # SQLite before 3.35
            row = self.session.exec(ask).first()
        if row is None:
            return False
        return pairform.is_sets(self.store_id, row if isinstance(row, str) else row[0])

    def read_pairs(self, rows: Callable[[], _T], sets: Callable[[], _T]) -> _T:
        """One read of stored pairs, by the statement for the form the store is in: ``rows``
        or ``sets``, each of which raises ``_OtherForm`` when the store is in the other."""
        for _ in range(3):
            try:
                return sets() if self.sets_form else rows()
            except pairform._OtherForm:
                self.sets_form = not self.sets_form
        pairform.is_sets(self.store_id, self.session.execute(select(IndexStore.description).where(
            IndexStore.id == self.store_id)).scalar())           # the old set form: say so
        raise InvariantViolation(f'the pair form of store {self.store_id!r} keeps changing')

    def _render_node(self, node_id: int) -> str:
        """A node id as ``type:name`` / ``type:name#predicate`` for an error message.
        One read, on a refusal path only; an id with no row renders as ``node <id>``."""
        # TK123 item 13: refusals used to print raw node row ids, meaningless to a user.
        n = self._load_nodes([node_id]).get(node_id)
        if n is None:
            return f'node {node_id}'
        text = f'{n.type}:{n.name}' + ('' if n.predicate == '...' else f'#{n.predicate}')
        return text + (f' ({n.wildcard} wildcard)' if n.wildcard else '')

    def _raise_path_count(self, from_id: int, to_id: int, new: int) -> NoReturn:
        raise PathCountExceeded(
            f'path count bound exceeded: this edge would give closure row '
            f'{self._render_node(from_id)} -> {self._render_node(to_id)} '
            f'{new} distinct derivation paths, over '
            f'the storage limit of {MAX_PATH_COUNT} for store '
            f'{self.store_id!r}. The count is exact (removals decrement '
            f'it), so it cannot saturate; restructure the grant graph so '
            f'fewer parallel paths reach the same pair')

    def _raise_closure_fanout(self, fanout: int, n_anc: int, n_desc: int) -> NoReturn:
        # ClosureFanoutExceeded (an AdmissionRejected subclass), like the cycle
        # refusals: a correct refusal of THIS write, classifiable by every harness
        # that already handles rejection -- not an InvariantViolation, because
        # nothing is corrupt. The SUBCLASS matters: `zanzibar.store.apply` promotes
        # every other ValueError to InvariantViolation("corruption") on the replay
        # path, and must not do that here -- admission cannot predict this cap, so
        # a refusal during replay is a resource limit, not a parity bug.
        raise ClosureFanoutExceeded(
            f'closure fan-out cap exceeded: this write would add {fanout} '
            f'permission-closure rows ({n_anc} ancestors x {n_desc} descendants + '
            f'fringes), over the limit of {self.max_closure_fanout} for store '
            f'{self.store_id!r}. Raise the limit with the {MAX_CLOSURE_FANOUT_ENV} '
            f'environment variable (0 disables it), or split the grant -- this '
            f'write would hold the store write lock for its whole expansion')

    # ------------------------------------------------------------------ #
    # Changing edges. ``above`` / ``below`` are ``(node id, paths)`` of everything that reaches
    # an edge's subject and of everything its object reaches.
    # ------------------------------------------------------------------ #

    def _row_limit(self, m: Overlay) -> int:
        """How many rows of one side of an edge may be read before they are counted: the
        fan-out cap refuses an edge with more, and above the bound nothing is kept."""
        cap = 0 if self._fanout_cap_suspended.on else self.max_closure_fanout
        return min(cap, m.bound) if cap else m.bound

    def _prepare(self, m: Overlay, edges: Collection[tuple[int, int]]) -> None:
        """Read what changing these ``(subject id, object id)`` edges takes, for all of them
        together: the nodes, who reaches the subjects, what the objects reach, and the pairs
        between the two. Only a saving: whatever is not read here is read when it is needed."""
        subjects, objects = {s for s, _ in edges}, {o for _, o in edges}
        m.load_nodes([*subjects, *objects])
        limit = self._row_limit(m)
        if not (m.read_into(subjects, limit) and m.read_out(objects, limit)):
            return
        subjects.update(p.s for o in subjects.copy() for p in m.into(o))
        objects.update(p.o for s in objects.copy() for p in m.out(s))
        if len(subjects) * len(objects) <= m.bound:
            m.read_block(subjects, objects)

    def _closure_region_counts(self, subject_id: int, object_id: int) -> tuple[int, int]:
        """``(how many nodes reach the subject, how many the object reaches)``, from memory
        when these pairs were read, otherwise one statement and no row."""
        # TK158: a refused write must not load what it is refused for (26.86 s at a million
        # ancestors, docs/tk158-cheap-fanout-refusal-2026-10-22.md sec 1d).
        with self._write_call() as m:
            m.read_sizes((subject_id,), (object_id,))
            return m.size_into(subject_id), m.size_out(object_id)

    def _region(self, m: Overlay, subject_id: int, object_id: int, count: int
                ) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
        """``above`` and ``below`` of one edge, after the cycle guard and the fan-out cap.

        THE CAP (ZT-P1-6a) refuses an edge that would add more closure rows than this index
        allows: ``|above| * |below| + |above| + |below|``, which is exact, since the subject is
        never above itself nor the object below itself. It is asked before anything is changed,
        and before more rows are read than it allows (TK158).

        The bound is on GROWTH: an edge REMOVAL is never capped. A cap that refused removes
        would make an over-large region permanently unshrinkable. NOT "revocations are exempt"
        (TK112, 2026-10-03b): under ``but not`` a revocation is an ADD, and those ARE capped on
        the sync path, like any add. That is not a fail-open: the refusal is loud and atomic
        (the write is absent from the log, the set engine and the index alike). It is a
        SYNC-ADMISSION bound: inside ``fanout_cap_suspended`` (the async apply step and the
        non-bulk ``build_index``, which replay already-committed rows) it logs instead of
        refusing. Decision: docs/tk111-stall-aware-freshness-2026-10-02.md sec 7. Not capped
        either: ``bulk_build.py``, which never comes here."""
        cap = self.max_closure_fanout if count > 0 else 0
        counted = None
        if cap and not self._fanout_cap_suspended.on:
            limit = self._row_limit(m)
            m.read_into((subject_id,), limit)
            m.read_out((object_id,), limit)
            n_anc, n_desc = counted = self._closure_region_counts(subject_id, object_id)
            fanout = n_anc * n_desc + n_anc + n_desc
            if fanout > cap:
                if m.pair(object_id, subject_id) is not None:       # the cycle is named first
                    raise InvariantViolation('Cycle detected in backward path')
                self._raise_closure_fanout(fanout, n_anc, n_desc)
        above, below = m.paths_into(subject_id), m.paths_out(object_id)
        if counted is not None and counted != (len(above), len(below)):
            raise InvariantViolation(
                f'closure region count mismatch: count(*) gave {counted}, the loaded region '
                f'has {(len(above), len(below))}')
        # SECURITY-CRITICAL: the only cycle guard on this (bridge) path. As `raise`, not
        # `assert`: under `python -O` an assert vanishes and the expansion proceeds on a cyclic
        # graph: unbounded path counts, permanent phantom reachability, a stale ALLOW
        # (blind-audit C3; zero-trust review 2026-07-26, ZT-P1-2).
        if any(i == object_id for i, _ in above):
            raise InvariantViolation('Cycle detected in backward path')
        if any(i == subject_id for i, _ in below):
            raise InvariantViolation('Cycle detected in forward path')
        fanout = len(above) * len(below) + len(above) + len(below)
        if cap and fanout > cap:
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows (%d ancestors x %d '
                'descendants + fringes) over the limit of %d for store %r',
                fanout, len(above), len(below), cap, self.store_id)
        return above, below

    def _check_path_counts(self, m: Overlay, blocks: list[tuple[list[tuple[int, int]],
                                                               list[tuple[int, int]]]]) -> None:
        """THE PATH-COUNT BOUND (TK111): refuse, before the first change, an addition that would
        push a closure row past ``MAX_PATH_COUNT``. The blocks touch different pairs. Removals
        only shrink a count, so they do not come here."""
        blocks = [b for b in blocks if b[0] and b[1]]
        rows = sum(len(subs) * len(objs) for subs, objs in blocks)
        added = max(max(n for _, n in subs) * max(n for _, n in objs) for subs, objs in blocks)
        if rows <= m.bound:
            m.room(rows)
            for subs, objs in blocks:
                m.read_block([i for i, _ in subs], [i for i, _ in objs])
            largest = m.most_paths                  # of every pair read so far
        elif added <= MAX_PATH_COUNT:
            m.send()
            largest = max(m.largest_stored([i for i, _ in subs], [i for i, _ in objs])
                          for subs, objs in blocks)
        else:
            largest = 0
        if added + largest <= MAX_PATH_COUNT:
            return
        for subs, objs in blocks:                   # near the limit: one pair at a time
            for some, others in _pieces(subs, objs, m.bound):
                m.room(len(some) * len(others))
                m.read_block([i for i, _ in some], [i for i, _ in others])
                for s, by in some:
                    for o, to in others:
                        p = m.pair(s, o)
                        new = by * to + (0 if p is None else p.n)
                        if new > MAX_PATH_COUNT:
                            self._raise_path_count(s, o, new)

    def _change_paths(self, m: Overlay, subjects: list[tuple[int, int]],
                      objects: list[tuple[int, int]], sign: int) -> None:
        """``Overlay.change_block``, in pieces that fit the bound."""
        if subjects and objects:
            for some, others in _pieces(subjects, objects, m.bound):
                m.room(len(some) * len(others))
                m.change_block(some, others, sign)

    def _derived_of_store(self) -> frozenset[tuple[str, str]]:
        """This index's derived relations, else those of the last ``WildcardIndex`` built on
        this session for this store id, so that an index without one refuses too (TK-388)."""
        if self.derived_families is not None:
            return self.derived_families
        return self.session.info.get(DERIVED_FAMILIES, {}).get(self.store_id, frozenset())

    def _refuse_stray_family(self, m: Overlay, object_type: str, relation: str) -> None:
        """Only the delta processor writes a direct edge into a derived relation. On a set
        store, which keeps no flag for an audit to check, this refusal is what holds that
        (TK-388); on rows it is I5 (``invariants.py``) and nothing is refused here."""
        if (m.sets and not self._writing_derived
                and (object_type, relation) in self._derived_of_store()):
            raise InvariantViolation(
                f'store {self.store_id!r}: {relation!r} on {object_type} is a derived '
                f'relation, and only the delta processor writes a direct edge into it (write '
                f'the tuple through RuleSet.apply and run the cascade)')

    def _refuse_stray_edge(self, m: Overlay, object_id: int) -> None:
        """``_refuse_stray_family`` of the node an edge ends on; a wildcard node is no
        derived relation's node."""
        if m.sets and not self._writing_derived and self._derived_of_store():
            node = m.load_nodes((object_id,)).get(object_id)
            if node is not None and node.wildcard == '':
                self._refuse_stray_family(m, node.type, node.predicate)

    def _add_direct_edge_unsafe(self, subject_id: int, object_id: int, count: int) -> None:
        """One direct edge more (``count`` 1) or fewer (-1), with everything that follows from
        it: the closure rows, their flips, the ``reference_count`` of both nodes, and implicit
        nodes left without an edge. ``subject_id == object_id`` with -1 removes the node and
        all its edges.

        Each closure row holds how many paths there are. The new edge adds
        ``paths(a -> subject) * paths(object -> d)`` for every pair above and below it, and its
        own row; a removal takes the same numbers off again. Nothing is changed before the last
        refusal. The flips come in this order: the pairs across, those of the subject, those of
        the object, and the edge itself last when it is added, first when it goes."""
        if count not in (-1, 1):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')
        with self._write_call() as m:
            if subject_id == object_id:
                if count != -1:
                    # DELIBERATELY NOT AdmissionRejected: an internal-contract failure (no
                    # user write can reach it), so it must stay a bug signal.
                    raise ValueError('node-removal shortcut only supports count == -1')
                self._remove_node_unsafe(m, subject_id)
                return
            self._refuse_stray_edge(m, object_id)
            above, below = self._region(m, subject_id, object_id, count)
            this, that = [(subject_id, 1)], [(object_id, 1)]
            blocks = [(above, below), (this, below), (above, that)]
            if count > 0:
                self._check_path_counts(m, [*blocks, (this, that)])
            derived = self._writing_derived
            with m.one_change():
                if count < 0:
                    m.change_direct(subject_id, object_id, count, derived)
                for subs, objs in blocks:
                    self._change_paths(m, subs, objs, count)
                if count > 0:
                    m.change_direct(subject_id, object_id, count, derived)
                for node in m.load_nodes((subject_id, object_id)).values():
                    m.set_node(node, count)

    def _remove_node_unsafe(self, m: Overlay, node_id: int) -> None:
        """Remove a node with every edge that touches it: the paths through it, then its own
        rows, then one count off each neighbour per direct edge (blind-audit C1: without it
        every neighbour keeps an inflated ``reference_count``, which defeats the GC of bridges
        and public nodes), then the node."""
        above, below = m.paths_into(node_id), m.paths_out(node_id)
        debits = m.direct_degrees(node_id)
        neighbours = m.load_nodes(debits)
        node = m.node(node_id)
        this = [(node_id, 1)]
        with m.one_change():
            self._change_paths(m, above, below, -1)
            for subs, objs in ((this, below), (above, this)):
                if subs and objs:
                    for some, others in _pieces(subs, objs, m.bound):
                        m.room(len(some) * len(others))
                        m.clear_block([i for i, _ in some], [i for i, _ in others])
            for other_id, debit in debits.items():
                other = neighbours.get(other_id)
                if other is not None:
                    if other.reference_count < debit:
                        raise InvariantViolation('reference_count would go negative '
                                                 '(neighbour debit exceeds count)')
                    m.set_node(other, -debit)
            if node is not None:
                m.kill(node)

    # Not ``own_autoflush``: with ``create_if_missing=False`` this is the read path's node
    # lookup, and a read never flushes the caller's own rows. It needs none: its one SELECT
    # misses nothing (no row of ours is pending outside a decorated call), it flushes the node
    # it creates, and only decorated checkers query the ``implicit`` flag a promotion changes.
    def node(self, predicate: str | EllipsisType, entity_type: str, entity_name: str, *, create_if_missing: bool,
             implicit: bool | None = None, wildcard: str = '') -> Node:
        """Return the node ``(predicate, entity_type, entity_name, wildcard)``.

        Creates it (implicit unless ``implicit=False``) when ``create_if_missing`` is
        true, otherwise raises ``KeyError`` when it is absent. Passing
        ``implicit=False`` promotes an existing implicit node to explicit."""
        if predicate is Ellipsis:
            predicate = '...'

        # A wildcard node stores name='*' with wildcard in {'any','all'}; a concrete
        # node stores wildcard=''. The two facts are equivalent -- reject any attempt
        # to smuggle in an ambiguous node (spec §1.3).
        # Both raises below stay plain ValueError DELIBERATELY: they police the node
        # ENCODING contract, whose only reachable caller is this library (the façade's
        # `_resolve` routes every '*' through the wildcard branch before it gets here).
        # A hit means a caller is broken, so it must not be classified as a refusal.
        if wildcard not in {'', 'any', 'all'}:
            raise ValueError(f"wildcard must be '', 'any', or 'all', got {wildcard!r}")
        if (entity_name == '*') != (wildcard != ''):
            raise ValueError(
                f"name=='*' and a non-empty wildcard must go together, got "
                f"{entity_name=!r}, {wildcard=!r}"
            )

        key = (predicate, entity_type, entity_name, wildcard)
        m = opened(self.session, self.store_id)
        found = self._db_node(*key) if m is None else m.find([key]).get(key)
        # explicit is sticky: an implicit node can be promoted to explicit, never
        # demoted (the processor's residue anchoring depends on this)
        promote = implicit is False and found is not None and found.implicit
        if found is not None and not promote:
            return found
        if found is None and not create_if_missing:
            raise KeyError(f'Node missing: {predicate=}, {entity_type=}, {entity_name=}')
        if m is None:
            with self._write_call():                # again, under the store lock
                return self.node(predicate, entity_type, entity_name,
                                 create_if_missing=create_if_missing, implicit=implicit,
                                 wildcard=wildcard)
        if found is not None:
            m.set_node(found, implicit=False)
            return found
        # New nodes are implicit unless the caller says otherwise: ``implicit=None`` too.
        return m.create([key], implicit is not False)[0]

    def _db_node(self, predicate: str, entity_type: str, entity_name: str,
                 wildcard: str) -> Node | None:
        """The node as stored, by its identity; for use outside a write."""
        key, kept = (predicate, entity_type, entity_name, wildcard), self._node_cache
        if kept is not None and key in kept:
            return kept[key]
        found = self.session.exec(
            select(Node)
            .where(Node.store_id == self.store_id)
            .where(Node.predicate == predicate)
            .where(Node.type == entity_type)
            .where(Node.name == entity_name)
            .where(Node.wildcard == wildcard)
        ).first()
        if kept is not None:
            kept[key] = found
        return found

    def cached_concrete_node(self, predicate: str, entity_type: str,
                             name: str) -> Node | None:
        """The CONCRETE node (``wildcard == ''``) or ``None``. Never creates, never promotes."""
        key = (predicate, entity_type, name, '')
        m = opened(self.session, self.store_id)
        return self._db_node(*key) if m is None else m.find([key]).get(key)

    def resolve_node_ids(self, keys: list[tuple[str, str, str, str]]
                         ) -> dict[tuple[str, str, str, str], int]:
        """Resolve a SET of node identity tuples ``(predicate, type, name, wildcard)``
        to ids, a bounded number per statement; read-only.

        A ``check`` resolves several independent identities (subject, object, and
        their wildcard variants) before it can probe an edge; this resolves them with
        one row-value ``IN`` instead of one SELECT each. Inside a write only what the
        write has not read yet reaches SQL.

        Read-only by contract -- never creates, never flushes, never promotes
        ``implicit`` -- because the read path must not run ``node``'s creation or
        promotion branches. A missing identity is simply ABSENT from the returned dict
        (callers read that as "no such node"), never a ``KeyError``. Callers construct
        the tuples themselves, so ``node``'s encoding validation (name ``'*'`` iff a
        non-empty wildcard) does not apply here."""
        # Provenance (moved out of the docstring, TK123 item 14): perf R6-6.
        # Provenance (moved out of the docstring, TK123 item 14): N15.
        if self._node_cache is None and opened(self.session, self.store_id) is None:
            return self._stored_node_ids(keys)
        return {key: persisted_id(node) for key, node in self._resolve_nodes(keys).items()}

    def _stored_node_ids(self, keys: list[tuple[str, str, str, str]]
                         ) -> dict[tuple[str, str, str, str], int]:
        """``resolve_node_ids`` where nothing holds the nodes: the ids alone, no ``Node``
        objects, since an answer can name as many nodes as the store has (TK-400)."""
        want = list(dict.fromkeys(keys))
        out: dict[tuple[str, str, str, str], int] = {}
        columns = (col(Node.id), col(Node.predicate), col(Node.type), col(Node.name),
                   col(Node.wildcard))
        identity = tuple_(*columns[1:])
        size = IDS_PER_STATEMENT // 4                   # four parameters a key
        for start in range(0, len(want), size):
            part: Sequence[Any] = self.session.exec(
                select(*columns)  # type: ignore[call-overload]  # sqlmodel stubs overload select() for <=4 columns only
                .where(Node.store_id == self.store_id)
                .where(identity.in_(want[start:start + size]))).all()
            out.update(((row.predicate, row.type, row.name, row.wildcard), row.id)
                       for row in part)
        return out

    # Built once, so a ``check`` does not construct it again (TK-331).
    _RESOLVE_NODES = (select(Node)
                      .where(Node.store_id == bindparam('sid'))
                      .where(tuple_(col(Node.predicate), col(Node.type), col(Node.name),
                                    col(Node.wildcard)).in_(bindparam('keys', expanding=True))))

    def _resolve_nodes(self, keys) -> dict[tuple[str, str, str, str], Node]:
        """``resolve_node_ids``, with the node rows themselves."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.find(keys)
        kept = self._node_cache
        out: dict[tuple[str, str, str, str], Node] = {}
        misses = []
        for key in dict.fromkeys(keys):                 # subject and object can coincide
            if kept is None or key not in kept:
                misses.append(key)
            elif (node := kept[key]) is not None:
                out[key] = node
        size = IDS_PER_STATEMENT // 4                   # four parameters a key
        for start in range(0, len(misses), size):
            for n in self.session.exec(self._RESOLVE_NODES, params={
                    'sid': self.store_id, 'keys': misses[start:start + size]}):
                out[n.predicate, n.type, n.name, n.wildcard] = n
        if kept is not None:
            for key in misses:
                kept[key] = out.get(key)
        return out

    def _require_live_nodes(self, m: Overlay, *node_ids: int) -> None:
        """Both endpoints must still exist, read under the store lock: a stale id from a
        resolution before it, racing a concurrent ``remove_node``, would otherwise insert a
        dangling edge (blind-audit C2)."""
        live = m.load_nodes(node_ids)
        for nid in node_ids:
            if nid not in live:
                # DELIBERATELY NOT AdmissionRejected: a stale id reaching the row writer
                # is a liveness/locking failure, not a refusal of the user's write.
                raise ValueError(f'node id {nid} no longer exists (concurrent removal?)')

    def _add_edge_locked(self, subject_id: int, object_id: int) -> None:
        """Cycle pre-check + ref-counted +1 direct-edge update. Caller holds the
        store lock and has established both ids are live (resolution under the lock
        counts: every writer serializes on it, so no concurrent removal can land)."""
        if subject_id == object_id:
            # a tuple whose subject node IS its object node is the trivial cycle;
            # a real rejection, not an assert (under -O the assert would fall into
            # the node-DELETION shortcut and corrupt the store -- blind-audit C3).
            # AdmissionRejected states "a real rejection" as a TYPE (ZT-P4-7).
            raise AdmissionRejected(
                f'{subject_id=} equals {object_id=}: self-referential edge would '
                f'create a cycle')

        with self._write_call() as m:
            self._prepare(m, [(subject_id, object_id)])
            if m.pair(object_id, subject_id) is not None:
                # AdmissionRejected: the reverse-reachability pre-check -- admitting this
                # edge would close a cycle. A correct refusal of the write.
                raise AdmissionRejected(
                    f'{subject_id=} is reachable from {object_id=}, adding this edge would '
                    f'create a cycle')
            self._add_direct_edge_unsafe(subject_id, object_id, 1)

    @own_autoflush(lambda self: self.session)
    def add_edge_by_id(self, subject_id: int, object_id: int) -> None:
        """Add a direct edge between two already-resolved node ids.

        Performs the same reverse-reachability cycle pre-check as add_edge, then
        the ref-counted +1 direct-edge update. The facade uses this so it never
        re-resolves names it already resolved. Reachability flips are recorded in
        the delta outbox; drain with zanzibar.graphindex.outbox helpers.
        """
        # Provenance (moved out of the docstring, TK123 item 14): boolean spec §4.
        # Serialize the cycle check + ref-counted closure mutation against other writers
        # (held until commit): otherwise the check and the update are separate steps, so
        # concurrent adds can jointly create a cycle or lose count increments. The ids
        # may come from a PRE-lock resolution, so re-verify liveness inside the lock.
        with self._write_call() as m:
            self._require_live_nodes(m, subject_id, object_id)
            self._add_edge_locked(subject_id, object_id)

    def _paths_below(self, m: Overlay, subject_id: int, object_id: int, count: int
                     ) -> list[tuple[int, int]]:
        """``below`` for changing edges to ``object_id`` from ``subject_id`` and others that
        nothing reaches. Each edge ADDED adds one closure row per entry, so the fan-out cap is
        asked once, for one edge, before anything is changed, and no more rows are read than it
        allows. A removal is never capped."""
        cap = self.max_closure_fanout if count > 0 else 0
        if cap and not self._fanout_cap_suspended.on:
            m.read_out((object_id,), self._row_limit(m))
            if m.size_out(object_id) > cap:
                n_anc, n_desc = self._closure_region_counts(subject_id, object_id)
                self._raise_closure_fanout(n_anc * n_desc + n_anc + n_desc, n_anc, n_desc)
        below = m.paths_out(object_id)
        if cap and len(below) > cap:
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows per edge over the limit '
                'of %d for store %r', len(below), cap, self.store_id)
        return below

    def _change_edges_from_unreached(self, subject_ids: Sequence[int], object_id: int,
                                     count: int) -> None:
        """``add_edge_by_id`` (``count`` 1) or ``remove_edge_by_id`` (-1) from each of
        ``subject_ids`` to ONE object, changed as one block: the same refusals, the same final
        rows and the same outbox rows as one edge at a time. Nothing is changed before the last
        refusal.

        The caller names each subject once and has asked ``Overlay.anyone_reaches`` about them.
        So no subject has an ancestor: each edge touches only the subject's own rows on the
        object and on what the object reaches, no two edges touch the same row, and no edge can
        close a cycle.

        The fan-out cap is a bound on ONE edge, and stays that: a bound on the sum would refuse
        a set of edges that is admitted one by one."""
        # Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md section 11 (3a).
        if count not in (-1, 1):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')
        with self._write_call() as m:
            self._refuse_stray_edge(m, object_id)
            below = self._paths_below(m, subject_ids[0], object_id, count)
            self._require_live_nodes(m, *subject_ids, object_id)
            nodes, target = m.load_nodes(subject_ids), m.load_nodes((object_id,))[object_id]
            that, derived = [(object_id, 1)], self._writing_derived
            targets = [*(i for i, _ in below), object_id]
            size = max(1, m.bound // len(targets))
            pieces = [subject_ids[i:i + size] for i in range(0, len(subject_ids), size)]
            if count > 0:
                self._check_path_counts(m, [([(s, 1) for s in subject_ids], [*below, *that])])
            for some in pieces if count < 0 else ():
                if len(some) * len(targets) <= m.bound:
                    m.room(len(some) * len(targets))
                    m.read_block(some, targets)
                for s in some:
                    p = m.pair(s, object_id)
                    if p is None or p.d == 0:
                        self._raise_no_direct_edge(s, object_id)
            with m.one_change():
                for some in pieces:
                    if len(some) * len(targets) <= m.bound:
                        m.room(len(some) * len(targets))
                        m.read_block(some, targets)
                    for s in some:
                        if count < 0:
                            m.change_direct(s, object_id, count, derived)
                        self._change_paths(m, [(s, 1)], below, count)
                        if count > 0:
                            m.change_direct(s, object_id, count, derived)
                    for s in some:
                        m.set_node(nodes[s], count)
                m.set_node(target, count * len(subject_ids))

    def _raise_no_direct_edge(self, subject_id: int, object_id: int) -> NoReturn:
        raise AdmissionRejected(
            f'{subject_id=} has no direct edge to {object_id=}, cannot remove nonexistent edge')

    def _remove_edge_locked(self, subject_id: int, object_id: int) -> None:
        """Direct-edge existence check + ref-counted -1 update. Caller holds the
        store lock (same contract as ``_add_edge_locked``)."""
        if subject_id == object_id:
            # AdmissionRejected: the remove-side mirror of the self-edge cycle refusal.
            # Reachable from a user write (`remove_tuple('p','T','x','p','T','x')`
            # resolves both endpoints to the SAME node), and no such edge can ever have
            # existed -- so this is "removing what is not there", a correct refusal.
            raise AdmissionRejected(
                f'{subject_id=} equals {object_id=}: no self-referential edge can exist')

        with self._write_call() as m:
            self._prepare(m, [(subject_id, object_id)])
            p = m.pair(subject_id, object_id)
            if p is None or p.d == 0:
                # AdmissionRejected: same family as 'Non-existent edge cannot be removed'
                # (that one is the node-resolution miss; this one is the edge-row miss).
                # Validity parity with the set engine's 'non-existent tuple cannot be
                # removed'.
                self._raise_no_direct_edge(subject_id, object_id)
            self._add_direct_edge_unsafe(subject_id, object_id, -1)

    @own_autoflush(lambda self: self.session)
    def remove_edge_by_id(self, subject_id: int, object_id: int) -> None:
        """Remove a direct edge between two already-resolved node ids (ref-counted -1)."""
        with self._write_call() as m:
            self._require_live_nodes(m, subject_id, object_id)
            self._remove_edge_locked(subject_id, object_id)

    def check_reachable_by_id(self, subject_id: int, object_id: int) -> bool:
        """The edge point lookup only: is object reachable from subject?"""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.pair(subject_id, object_id) is not None
        return self.read_pairs(
            lambda: self._pair_count(Edge.indirect_edge_count, subject_id, object_id) > 0,
            lambda: _set_reads().has(self.session, self.store_id, [(subject_id, object_id)]))

    def direct_edge_exists_by_id(self, subject_id: int, object_id: int) -> bool:
        """Whether a *direct* edge row exists (used by the facade for idempotent bridges)."""
        m = opened(self.session, self.store_id)
        if m is not None:
            p = m.pair(subject_id, object_id)
            return p is not None and p.d > 0
        return self.read_pairs(
            lambda: self._pair_count(Edge.direct_edge_count, subject_id, object_id) > 0,
            lambda: _set_reads().direct_count(
                self.session, self.store_id, subject_id, object_id) > 0)

    def _pair_count(self, column: int, subject_id: int, object_id: int) -> int:
        """One count of one pair on rows; 0 when there is no row."""
        row = self.session.execute(union_all(
            select(column)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == subject_id)
            .where(Edge.object_id == object_id),
            pairform.rows_guard(self.store_id, pairform.minus_one()))).first()
        if row is None:
            return 0
        if row[0] == -1:
            raise pairform._OtherForm
        return row[0]

    def _far_ends(self, near: int, far: int, node_id: int) -> set[int]:
        """On rows: the ``far`` ids of the closure pairs whose ``near`` id is ``node_id``."""
        rows = self.session.execute(union_all(
            select(far, Edge.indirect_edge_count)
            .where(Edge.store_id == self.store_id).where(near == node_id),
            pairform.rows_guard(self.store_id, pairform.minus_one(),
                                 pairform.minus_one()))).all()
        if any(i == -1 for i, _ in rows):
            raise pairform._OtherForm
        return {i for i, paths in rows if paths > 0}

    @own_autoflush(lambda self: self.session)
    def add_edge(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str, relation: str,
                 object_type: str, object_name: str) -> None:
        """Add a direct edge from the subject node to the ``relation`` node of the
        object, creating either node if needed; refuses (``AdmissionRejected``) an
        edge that would create a cycle."""
        validate_write_identifiers(subject_predicate, subject_type, subject_name,
                                   relation, object_type, object_name)
        with self._write_call() as m:  # which locks BEFORE the resolution: a concurrent
            # remove_node in the resolve-then-mutate gap would hand us stale ids (blind-audit C2)
            if object_name != '*':                   # before a node is made
                self._refuse_stray_family(m, object_type, relation)
            _subject = self.node(subject_predicate, subject_type, subject_name,
                                 create_if_missing=True)
            _object = self.node(relation, object_type, object_name, create_if_missing=True)
            self._add_edge_locked(persisted_id(_subject), persisted_id(_object))

    @own_autoflush(lambda self: self.session)
    def remove_edge(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str, relation: str,
                    object_type: str, object_name: str) -> None:
        """Remove one direct edge added by ``add_edge`` (ref-counted -1); refuses
        (``AdmissionRejected``) an edge that does not exist."""
        validate_write_identifiers(subject_predicate, subject_type, subject_name,
                                   relation, object_type, object_name)
        with self._write_call() as m:  # which locks before the resolution (blind-audit C2)
            if object_name != '*':
                self._refuse_stray_family(m, object_type, relation)
            try:
                _subject = self.node(subject_predicate, subject_type, subject_name,
                                     create_if_missing=False)
                _object = self.node(relation, object_type, object_name, create_if_missing=False)
            except KeyError as e:
                # AdmissionRejected: an endpoint the store never saw -- removing what is
                # not there is a correct refusal (validity parity with the set engine).
                raise AdmissionRejected('Non-existent edge cannot be removed') from e
            self._remove_edge_locked(persisted_id(_subject), persisted_id(_object))

    @own_autoflush(lambda self: self.session)
    def remove_node(self, predicate: str | EllipsisType, entity_type: str, entity_name: str) -> None:
        """Delete a node and every edge that touches it, updating the closure.
        Raises ``KeyError`` when the node does not exist."""
        validate_node_identifiers(predicate, entity_type, entity_name)
        with self._write_call() as m:
            node_id = persisted_id(self.node(predicate, entity_type, entity_name,
                                             create_if_missing=False))
            self._add_direct_edge_unsafe(node_id, node_id, -1)
            # The last barrier between `remove_node` and a dangling edge row, on a table whose
            # foreign keys SQLite does not enforce. As `raise`, not `assert` (ZT-P1-2).
            if m.size_into(node_id) or m.size_out(node_id):
                raise InvariantViolation(
                    f'remove_node left a dangling edge row referencing deleted node {node_id} '
                    f'-- path-count corruption')

    def check_reachable(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str,
                        relation: str, object_type: str, object_name: str) -> bool:
        """Is the object's ``relation`` node reachable from the subject node?
        ``False`` when either node does not exist. One statement outside a write, so the
        nodes and the edge are of one moment (TK-380)."""
        if (self._node_cache is None and '*' not in (subject_name, object_name)
                and opened(self.session, self.store_id) is None):
            from . import checkreads            # it needs the pair sets, which need this module
            sp = '...' if subject_predicate is Ellipsis else subject_predicate
            keys = [(sp, subject_type, subject_name, ''),
                    (relation, object_type, object_name, '')]
            probe = ((0, 1, False),)
            return self.read_pairs(
                lambda: checkreads.any_pair(self.session, self.store_id, keys, probe, None),
                lambda: checkreads.any_pair_of_sets(
                    self.session, self.store_id, keys, probe, None))
        try:
            _subject = self.node(subject_predicate, subject_type, subject_name, create_if_missing=False)
            _object = self.node(relation, object_type, object_name, create_if_missing=False)
        except KeyError:
            return False

        return self.check_reachable_by_id(persisted_id(_subject), persisted_id(_object))

    def lookup_reachable(self, subject_id: int) -> set[int]:
        """Ids of every node reachable from node ``subject_id``."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return {p.o for p in m.out(subject_id)}
        return self.read_pairs(
            lambda: self._far_ends(Edge.subject_id, Edge.object_id, subject_id),
            lambda: set(_set_reads().objects_of(self.session, self.store_id, subject_id)))

    def lookup_reverse(self, object_id: int) -> set[int]:
        """Ids of every node that can reach node ``object_id``."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return {p.s for p in m.into(object_id)}
        return self.read_pairs(
            lambda: self._far_ends(Edge.object_id, Edge.subject_id, object_id),
            lambda: set(_set_reads().subjects_of(self.session, self.store_id, object_id)))

    def _usersets_reaching(self, object_ids: Collection[int]) -> dict[int, dict[int, Any]]:
        """The nodes other than bare names (``user:alice``, ``user:*``) that can reach each of
        these nodes, by id; each with its ``id``, ``type``, ``name``, ``predicate`` and
        ``wildcard``."""
        want = sorted(set(object_ids))
        return self.read_pairs(lambda: self._usersets_from_rows(want),
                               lambda: self._usersets_from_sets(want))

    def _usersets_from_rows(self, want: list[int]) -> dict[int, dict[int, Any]]:
        out: dict[int, dict[int, Any]] = {i: {} for i in want}
        for i in range(0, len(want), IDS_PER_STATEMENT):
            query = union_all(
                select(col(Edge.object_id), col(Node.id), col(Node.type), col(Node.name),
                       col(Node.predicate), col(Node.wildcard))  # type: ignore[call-overload]
                .select_from(Edge).join(Node, col(Node.id) == col(Edge.subject_id))
                .where(Edge.store_id == self.store_id)
                .where(col(Edge.object_id).in_(want[i:i + IDS_PER_STATEMENT]))
                .where(Edge.indirect_edge_count > 0)
                .where(Node.store_id == self.store_id)
                .where(Node.predicate != '...'),
                # Typed, or PostgreSQL refuses the union.
                pairform.rows_guard(self.store_id, pairform.minus_one(), pairform.minus_one(),
                                    *[cast_to(literal_column('null'), String)] * 4))
            for row in self.session.execute(query).all():
                if row[1] == -1:
                    raise pairform._OtherForm
                out[row[0]][row.id] = row
        return out

    def _usersets_from_sets(self, want: list[int]) -> dict[int, dict[int, Any]]:
        found = _set_reads().userset_candidates(self.session, self.store_id, want)
        nodes = self._node_facts(sorted({i for ids in found.values() for i in ids}))
        return {o: {i: nodes[i] for i in found.get(o, ())
                    if i in nodes and nodes[i].predicate != '...'} for o in want}
