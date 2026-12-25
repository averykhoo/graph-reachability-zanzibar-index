import io
import itertools
import logging
import os
import threading
import time
from collections.abc import Collection, Iterable, Iterator, Sequence
from contextlib import contextmanager
from enum import Enum
from types import EllipsisType
from typing import Any, Final, NoReturn, Protocol, cast
from sqlalchemy import (CursorResult, Engine, Integer, Row, String, delete, event, func, insert,
                        literal, literal_column, select as sa_select, tuple_, update)
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.orm import SessionTransaction
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.util import identity_key
from sqlalchemy.pool import SingletonThreadPool, StaticPool
from sqlmodel import Session, col, select

from zanzibar._autoflush import own_autoflush
from zanzibar.graphindex.multiset import MultiSet
from zanzibar.schema import (AdmissionRejected, ClosureFanoutExceeded,
                               PathCountExceeded,
                               validate_store_id,
                               validate_write_identifiers,
                               validate_node_identifiers)
from .invariants import InvariantViolation, note_edge_flips
from .models import (DeltaOutbox, Edge, IndexEntity, IndexStore, Node, Residue,
                     ResidueRef)
from zanzibar.schema.errors import ZanzibarError

_log = logging.getLogger(__name__)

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

# Per-batch node-resolution cache sentinels (perf N15). ``_UNCACHED`` distinguishes
# "key absent from the cache" (do the DB lookup) from ``_MISSING`` ("known-absent this
# batch" -- a negative cache entry). Both are private module singletons, members of a
# one-off enum only so the checker can narrow ``entry is _MISSING`` (TK182); they are
# compared by identity exactly as the former bare ``object()`` sentinels were.
class _CacheSentinel(Enum):
    UNCACHED = 'uncached'
    MISSING = 'missing'


_UNCACHED: Final = _CacheSentinel.UNCACHED
_MISSING: Final = _CacheSentinel.MISSING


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


# At most this many ids or key parts go into one ``IN`` list (or pair of lists): with the store
# id and the rest of the statement that stays under 999, SQLite's oldest parameter limit.
IDS_PER_STATEMENT = 900

# At most about this many closure rows of one batch of edges are held in memory at a time.
EDGE_ROWS_PER_BATCH = 20_000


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


def take_row_write_lock(session: Session, lock_select, lock_update) -> None:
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
        session.exec(lock_select).first()
        return
    _ensure_sqlite_busy_timeout(session)
    stmt = lock_update.execution_options(synchronize_session=False)
    for attempt in range(SQLITE_BUSY_RETRIES):
        try:
            session.execute(stmt)
            return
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


def reserve_node_ids(session: Session, count: int) -> list[tuple[int, int]]:
    """``count`` ids for new rows of ``zanzibar_node``, as ascending runs ``(first, last)``.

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
        last = conn.exec_driver_sql('select coalesce(max(id), 0) from zanzibar_node').scalar_one()
        # The counter's table is there once any table has AUTOINCREMENT. A file whose
        # ``zanzibar_node`` is older than that has only the highest id, for inserts too.
        if conn.exec_driver_sql("select 1 from sqlite_master where name = 'sqlite_sequence'").first():
            last = max(last, conn.exec_driver_sql(
                "select coalesce(max(seq), 0) from sqlite_sequence where name = 'zanzibar_node'"
            ).scalar_one())
        return [(last + 1, last + count)]
    runs: list[tuple[int, int]] = []
    for start in range(0, count, BULK_ROWS):
        drawn = conn.exec_driver_sql(
            "select nextval(pg_get_serial_sequence('zanzibar_node', 'id')) "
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
    """One row in ``COPY``'s text format."""
    return '\t'.join([
        value.translate(_COPY_ESCAPES) if type(value) is str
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
        # TK112 (2026-10-03b): the fan-out cap is a SYNC-ADMISSION bound. The async apply
        # step and the non-bulk ``build_index`` replay rows that are already committed
        # truth, so they open this window and an over-cap edge is materialised with a
        # warning instead of refused. THREAD-SCOPED for the same reason as
        # ``_writing_derived_flag``. See ``fanout_cap_suspended``.
        self._fanout_cap_suspended = _ThreadFlag()
        # Identity of the SessionTransaction under which this store's FOR UPDATE lock
        # is already held (perf P12a). ``None`` = no lock taken in the current
        # transaction. See ``_lock_store``.
        self._locked_txn: tuple[SessionTransaction | None, SessionTransaction | None] | None = None
        # Outbox emit buffer (perf N16): ``_emit`` denormalizes endpoint identities
        # eagerly (while the nodes are alive) but stages the row as a plain dict here
        # instead of ``session.add``-ing an ORM instance. ``_flush_outbox`` drains the
        # whole buffer in ONE ``insert(DeltaOutbox), [rows]`` (SQLAlchemy
        # insertmanyvalues -> a single INSERT statement) at the end of every
        # ``_add_direct_edge_unsafe`` -- the sole driver of ``_emit`` and a call during
        # which nothing reads the outbox -- so the emitted ids stay monotone in
        # emission order (SQLite/Postgres autoincrement is monotone in list order,
        # empirically verified) and every outbox reader (cascade frontier drain,
        # ``outbox_watermark``, the paranoia delta verifier) still observes a fully
        # materialized stream. The row dicts are byte-identical to the old ORM path.
        self._outbox_buffer: list[dict] = []
        # Per-batch node-resolution cache (perf N15): ``(predicate, type, name,
        # wildcard) -> Node | _MISSING``. ``None`` outside a write batch, so every
        # ``node`` / ``cached_concrete_node`` resolution behaves exactly as pre-N15
        # (no memoization). Installed only for the bounded duration of one write batch
        # via ``_node_cache_scope`` (an ``advance_index`` apply-loop + cascade, or a
        # standalone ``run_cascade``), and on the private copy one lookup reads through
        # (``WildcardIndex._read_once``); the five Node delete sites evict through
        # ``_evict_node`` and the sole creation choke point (``node``) overwrites the
        # negative entry, so a stale hit can never resurrect a dead node. Keyed by the
        # IMMUTABLE identity tuple (only ``implicit`` / ``reference_count`` mutate), so
        # it is immune to the SQLite rowid reuse that sank every id-based cache
        # (blind-audit W2 -- that hazard was cross-session; this cache never survives a
        # commit/rollback, see ``_node_cache_scope``).
        self._node_cache: dict[tuple[str, str, str, str], Node | _CacheSentinel] | None = None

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
    def _node_cache_scope(self):
        """Install the per-batch node-resolution cache for one write batch (perf N15).

        Reentrant, mirroring the processor's ``_residue_cache_scope`` (perf P3): a
        nested entry shares the outer cache and only the OUTERMOST installs/tears down,
        so ``advance_index`` can wrap its whole batch while the ``run_cascade`` it calls
        just no-ops its own scope. A standalone ``run_cascade`` (e.g. the test-matrix
        GraphBackend) is the outermost and installs its own.

        The cache MUST NOT survive a commit/rollback: callers commit AFTER the scope
        closes (``advance_index`` / GraphBackend both commit past ``run_cascade``), so
        the paranoia checker (fires on ``before_commit``) always reads TRUE state with
        the cache already torn down, and no cross-transaction entry is ever served."""
        outer = self._node_cache is None
        if outer:
            self._node_cache = {}
        try:
            yield
        finally:
            if outer:
                self._node_cache = None

    def _evict_node(self, node: Node) -> None:
        """Evict a node from the per-batch cache immediately before deleting its row
        (perf N15). The row is removed in this transaction, so a later same-batch
        resolution must miss -- we record ``_MISSING`` rather than dropping the key, so
        repeated probes for the now-dead identity stay cheap. Keyed by the node's
        immutable identity, so a subsequent re-creation of the same identity through
        ``node`` re-populates the entry. No-op when no batch cache is installed. MUST be
        called at every Node ``session.delete`` site (three in
        ``_add_direct_edge_unsafe_impl``; ``DeltaProcessor._gc_subject_node`` /
        ``_gc_public_node``)."""
        cache = self._node_cache
        if cache is not None:
            cache[(node.predicate, node.type, node.name, node.wildcard)] = _MISSING

    def _emit(self, subject_id: int, object_id: int, action: str,
              node_map: dict[int, Node] | None = None) -> None:
        """Record a reachability flip in the outbox (boolean spec §4: deltas are rows
        inserted inside the writing transaction, never in-memory lists). Endpoint
        identities are denormalized at emission -- the nodes are alive here, but
        implicit-node GC may delete them before the cascade reads the row.

        The row is staged in ``self._outbox_buffer`` and bulk-inserted by
        ``_flush_outbox`` at the end of the driving ``_add_direct_edge_unsafe`` (perf
        N16); the endpoint-identity capture below is UNCHANGED and still happens here,
        eagerly, so a later implicit-node GC can never strip the denormalized columns.

        ``node_map`` is an optional ``{id: Node}`` region snapshot hoisted by the
        caller (perf P7b) to collapse the per-emit ``session.get`` round trips. It is
        a pure optimization: a miss falls back to ``session.get``, so the emitted
        identity is byte-identical to the unhoisted path. Endpoint node identity
        (type/name/predicate) is never mutated by edge/refcount updates, and the
        batch expansion deletes no nodes, so a snapshot taken at the driving call
        site stays valid for every emit it feeds."""
        def _resolve(nid: int) -> Node | None:
            if node_map is not None:
                hit = node_map.get(nid)
                if hit is not None:
                    return hit
            return self.session.get(Node, nid)

        s = _resolve(subject_id)
        o = _resolve(object_id)
        self._outbox_buffer.append(dict(
            store_id=self.store_id, subject_node_id=subject_id, object_node_id=object_id,
            action=action,
            subject_type=s.type if s else '', subject_name=s.name if s else '',
            subject_predicate=s.predicate if s else '',
            object_type=o.type if o else '', object_name=o.name if o else '',
            object_predicate=o.predicate if o else ''))

    def _flush_outbox(self) -> None:
        """Bulk-insert the buffered outbox rows in one statement, then reset the buffer
        (perf N16). Called at the end of ``_add_direct_edge_unsafe`` -- the sole emit
        driver -- so the buffer is empty whenever control leaves that method and no
        outbox reader (all of which run BETWEEN write ops or at commit) can observe a
        starved stream. ``session.execute(insert(...), rows)`` runs synchronously and
        assigns autoincrement ids monotone in list order, i.e. in emission order, which
        the cascade's ``id > watermark`` frontier drain and the §8.3 delta verifier
        both depend on. A Core insert (not ORM ``add``) does not populate the identity
        map, which is irrelevant: outbox rows are append-only and every reader
        re-SELECTs them fresh."""
        if not self._outbox_buffer:
            return
        rows, self._outbox_buffer = self._outbox_buffer, []
        self.session.execute(insert(DeltaOutbox), rows)

    def _load_nodes(self, ids) -> dict[int, Node]:
        """Batch-load nodes by id in chunked ``IN`` queries (perf P7b). Used to hoist
        a region snapshot for ``_emit``; a returned instance is identical to what
        ``session.get`` would hand back per id (SQLAlchemy identity map), so passing
        this map into ``_emit`` never changes the denormalized endpoint identity."""
        want = [i for i in dict.fromkeys(ids) if i is not None]
        out: dict[int, Node] = {}
        for start in range(0, len(want), IDS_PER_STATEMENT):
            rows = self.session.exec(
                select(Node).where(Node.store_id == self.store_id)
                .where(col(Node.id).in_(want[start:start + IDS_PER_STATEMENT]))
            ).all()
            for n in rows:
                out[persisted_id(n)] = n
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
        key = (txn, self.session.get_nested_transaction())
        if txn is not None and key == self._locked_txn:
            return
        _follow_savepoint_rollbacks(self.session)
        take_row_write_lock(self.session, *store_lock_statements(self.store_id))
        # Capture AFTER the select: the lock SELECT itself may have autobegun the
        # transaction, so ``get_transaction()`` was potentially None above. Store the
        # ``(root, nested)`` pair -- see the savepoint note in the docstring.
        self._locked_txn = (self.session.get_transaction(),
                            self.session.get_nested_transaction())

    def _add_db_edges_unsafe(
            self,
            subject_id: int | None,
            object_id: int | None,
            direct_count: int | None,
            indirect_count: int | None
    ) -> None:

        if not (subject_id is not None or object_id is not None):
            raise InvariantViolation('edge write needs at least one live endpoint id')
        if not (subject_id != object_id):
            raise InvariantViolation('edge write endpoints coincide (trivial cycle); admission must reject this before here')
        if not (direct_count != 0 or indirect_count != 0):
            raise InvariantViolation('edge write with both counts zero is a no-op that must not reach the row writer')

        _select = select(Edge).where(Edge.store_id == self.store_id)
        if subject_id is not None:
            _select = _select.where(Edge.subject_id == subject_id)
        if object_id is not None:
            _select = _select.where(Edge.object_id == object_id)

        triples = self.session.exec(_select).all()

        # Handle Brand New Edges
        if not triples:
            if not direct_count and not indirect_count:
                return
            if subject_id is None or object_id is None:
                return

            if not ((indirect_count or 0) >= (direct_count or 0)):
                raise InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
            if not ((indirect_count or 0) > 0):
                raise InvariantViolation('I1 violated: zero-reachability row would be persisted (indirect_edge_count == 0)')

            edge = Edge(
                store_id=self.store_id,
                subject_id=subject_id,
                object_id=object_id,
                direct_edge_count=direct_count or 0,
                indirect_edge_count=indirect_count or 0,
                derived=bool(self._writing_derived and (direct_count or 0) > 0),
            )
            self.session.add(edge)
            self._emit(subject_id, object_id, "ADDED")
            return

        # Handle Updates to Existing Edges
        for triple in triples:
            old_indirect = triple.indirect_edge_count

            direct_will_be_zero = False
            if direct_count is None:
                direct_will_be_zero = True
                new_direct = 0
            else:
                new_direct = triple.direct_edge_count + direct_count
                if new_direct == 0:
                    direct_will_be_zero = True

            indirect_will_be_zero = False
            if indirect_count is None:
                indirect_will_be_zero = True
                new_indirect = 0
            else:
                new_indirect = triple.indirect_edge_count + indirect_count
                if new_indirect == 0:
                    indirect_will_be_zero = True

            # If both fall to zero, delete entirely
            if direct_will_be_zero and indirect_will_be_zero:
                self.session.delete(triple)
                self._emit(triple.subject_id, triple.object_id, "REMOVED")
                continue

            triple.direct_edge_count = new_direct
            triple.indirect_edge_count = new_indirect

            if not (triple.indirect_edge_count >= triple.direct_edge_count):
                raise InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
            if not (triple.indirect_edge_count > 0):
                raise InvariantViolation('I1 violated: zero-reachability row would be persisted (indirect_edge_count == 0)')

            # Derived flag follows the direct edge (boolean spec I5): set when the
            # processor writes the direct edge, cleared when the direct count retires
            # (a surviving indirect-only row is closure state, not a derived grant).
            if direct_will_be_zero:
                triple.derived = False
            elif self._writing_derived and (direct_count or 0) > 0:
                triple.derived = True

            self.session.add(triple)

            if old_indirect == 0 and new_indirect > 0:
                self._emit(triple.subject_id, triple.object_id, "ADDED")

    def _render_node(self, node_id: int) -> str:
        """A node id as ``type:name`` / ``type:name#predicate`` for an error message.
        One read, on a refusal path only; an id with no row renders as ``node <id>``."""
        # TK123 item 13: refusals used to print raw node row ids, meaningless to a user.
        with self.session.no_autoflush:
            n = self.session.get(Node, node_id)
        if n is None:
            return f'node {node_id}'
        text = f'{n.type}:{n.name}' + ('' if n.predicate == '...' else f'#{n.predicate}')
        return text + (f' ({n.wildcard} wildcard)' if n.wildcard else '')

    def _add_indirect_edges_batch_unsafe(
            self, deltas: list[tuple[int, int, int]],
            node_map: dict[int, Node] | None = None,
            direct_pair: tuple[int, int] | None = None
    ) -> None:
        """Batched, indirect-only form of ``_add_db_edges_unsafe`` for the
        O(ancestors x descendants) closure region emitted by the expansion loops.

        Each entry is a CONCRETE ``(from_id, to_id, indirect_delta)`` with an
        implicit ``direct_count == 0`` -- the expansion loops only touch indirect
        path counts (the direct edge is applied separately: subtracted first on
        removal, added last on addition). Because those loops enumerate
        ancestors x descendants plus the subject/object fringes -- and subject is
        never an ancestor, object never a descendant, and there are no self-edges
        -- every emitted pair is DISTINCT. So one region ``SELECT`` (chunked
        row-value ``IN``), in-memory increments, and a single flush reproduce the
        per-pair ``_add_db_edges_unsafe`` EXACTLY: identical final ref counts,
        identical delete-when-both-zero, the ``derived`` flag untouched (never a
        derived grant with ``direct_count == 0``), and one outbox action per pair
        in loop order (each distinct pair flips at most once, so the *final*
        per-pair action ``verify_outbox_deltas`` keys off is preserved). This
        collapses the N+1 point-``SELECT`` round trip (perf handoff P2); the
        ref-count math below is a faithful copy of ``_add_db_edges_unsafe``
        specialised to ``direct_count == 0`` concrete endpoints.
        """
        if not deltas and direct_pair is None:
            return

        # One region read, chunked so the row-value IN never exceeds the driver's
        # bind-parameter cap (2 params/pair; ~400 pairs stays well under SQLite's
        # 999 default). Load the WHOLE region before any mutation, so no chunk's
        # autoflush can observe an increment applied for an earlier chunk (moot for
        # distinct pairs, but keeps the batch read a pure snapshot).
        existing: dict[tuple[int, int], Edge] = {}
        _CHUNK = 400
        # TK111: on an ADDITION the direct edge's own row rides the same region read
        # (it is never one of `deltas`), so the path-count check below covers it too.
        checks = deltas if direct_pair is None else [*deltas, (*direct_pair, 1)]
        for start in range(0, len(checks), _CHUNK):
            pairs = [(f, t) for (f, t, _d) in checks[start:start + _CHUNK]]
            rows = self.session.exec(
                select(Edge).where(Edge.store_id == self.store_id)
                .where(tuple_(col(Edge.subject_id), col(Edge.object_id)).in_(pairs))
            ).all()
            for r in rows:
                existing[(r.subject_id, r.object_id)] = r

        # PATH-COUNT BOUND (TK111): refuse, BEFORE the first mutation, an addition that
        # would push any closure row past MAX_PATH_COUNT. Same no-partial-state position
        # as the fan-out cap: everything above is a read. Only positive deltas can grow
        # a count, and removals only shrink, so a removal is never refused here.
        for from_id, to_id, delta in checks:
            if delta > 0:
                row = existing.get((from_id, to_id))
                new = (row.indirect_edge_count if row is not None else 0) + delta
                if new > MAX_PATH_COUNT:
                    self._raise_path_count(from_id, to_id, new)

        fresh: list[dict] = []
        dead: list[Edge] = []
        for from_id, to_id, indirect_delta in deltas:
            triple = existing.get((from_id, to_id))

            # Brand-new edge (mirrors the `if not triples` arm of _add_db_edges_unsafe).
            if triple is None:
                if not indirect_delta:
                    continue
                if not (indirect_delta > 0):
                    raise InvariantViolation('pure-indirect delta for a brand-new edge must be positive')
                fresh.append(self._edge_row(from_id, to_id, 0, indirect_delta))
                self._emit(from_id, to_id, "ADDED", node_map)
                continue

            # Update existing edge. With direct_count == 0, new_direct == old_direct,
            # so direct_will_be_zero iff the direct count was already zero.
            old_indirect = triple.indirect_edge_count
            new_indirect = old_indirect + indirect_delta

            # If both fall to zero, delete entirely (direct is zero here iff it was).
            if triple.direct_edge_count == 0 and new_indirect == 0:
                dead.append(triple)
                self._emit(triple.subject_id, triple.object_id, "REMOVED", node_map)
                continue

            triple.indirect_edge_count = new_indirect

            if not (triple.indirect_edge_count >= triple.direct_edge_count):
                raise InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
            if not (triple.indirect_edge_count > 0):
                raise InvariantViolation('I1 violated: zero-reachability row would be persisted (indirect_edge_count == 0)')

            # Derived flag follows the direct edge (boolean spec I5): a surviving
            # indirect-only row is closure state, not a derived grant. With
            # direct_count == 0 the "set" branch is unreachable; the clear branch
            # mirrors _add_db_edges_unsafe's `if direct_will_be_zero`.
            if triple.direct_edge_count == 0:
                triple.derived = False

            self.session.add(triple)

            if old_indirect == 0 and new_indirect > 0:
                self._emit(triple.subject_id, triple.object_id, "ADDED", node_map)
        self._delete_edges([(persisted_id(e), e.subject_id, e.object_id) for e in dead])
        self._insert_edges(fresh)

    def _raise_path_count(self, from_id: int, to_id: int, new: int) -> None:
        raise PathCountExceeded(
            f'path count bound exceeded: this edge would give closure row '
            f'{self._render_node(from_id)} -> {self._render_node(to_id)} '
            f'{new} distinct derivation paths, over '
            f'the storage limit of {MAX_PATH_COUNT} for store '
            f'{self.store_id!r}. The count is exact (removals decrement '
            f'it), so it cannot saturate; restructure the grant graph so '
            f'fewer parallel paths reach the same pair')

    def _edge_row(self, subject_id: int, object_id: int, direct: int, indirect: int) -> dict:
        """A new ``Edge`` row for ``_insert_edges``. The derived flag marks a DIRECT edge the
        processor writes (boolean spec I5), never a pure closure row."""
        return dict(store_id=self.store_id, subject_id=subject_id, object_id=object_id,
                    direct_edge_count=direct, indirect_edge_count=indirect,
                    derived=bool(self._writing_derived and direct > 0))

    def _insert_edges(self, rows: list[dict]) -> None:
        """Insert new ``Edge`` rows together. The paranoia guard reads a flush of ``Edge``
        objects by itself; this is not one, so the pairs are reported to it."""
        if rows:
            self.session.execute(insert(Edge), rows)
            note_edge_flips(self.session, self.store_id,
                            [(r['subject_id'], r['object_id']) for r in rows], was_present=False)

    def _delete_edges(self, rows: list[tuple[int, int, int]]) -> None:
        """Delete ``Edge`` rows ``(id, subject id, object id)`` together, the mirror of
        ``_insert_edges``."""
        for i in range(0, len(rows), IDS_PER_STATEMENT):
            self.session.execute(
                delete(Edge).where(col(Edge.id).in_([r[0] for r in rows[i:i + IDS_PER_STATEMENT]]))
                .execution_options(synchronize_session=False))
        self._forget_edges(r[0] for r in rows)
        note_edge_flips(self.session, self.store_id, [(s, o) for _, s, o in rows],
                        was_present=True)

    def _add_direct_edge_unsafe(self, subject_id: int, object_id: int, count: int) -> None:
        """N16 outbox-drain boundary: this is the SOLE driver of ``_emit`` (every
        ``_add_db_edges_unsafe`` / ``_add_indirect_edges_batch_unsafe`` call originates
        here) and nothing reads the outbox for its duration, so draining the emit buffer
        exactly once at its end keeps outbox ids monotone in emission order while
        collapsing the per-row INSERTs into one statement. The ``finally`` is a leak
        guard: on any error path the buffered rows were never inserted and belong to a
        transaction the caller rolls back, so we drop them -- mirroring how the old
        ``session.add`` path relied on rollback to discard pending outbox rows, so a
        reused index instance never bleeds them into a later successful transaction."""
        try:
            self._add_direct_edge_unsafe_impl(subject_id, object_id, count)
            self._flush_outbox()
        finally:
            self._outbox_buffer = []

    def _closure_region_counts(self, subject_id: int, object_id: int) -> tuple[int, int]:
        """TK158: ``(|A|, |D|)`` for adding ``subject -> object`` as two indexed
        ``count(*)`` queries, without loading a row. A = the ``Edge`` rows whose object
        is ``subject_id`` (``ix_zanzibar_edge_store_object``), D = the rows whose
        subject is ``object_id`` (the unique key's index). Equal to the ``len`` of the
        MultiSets ``_add_direct_edge_unsafe_impl`` loads (asserted there)."""
        n_anc = self.session.exec(
            select(func.count()).select_from(Edge)
            .where(Edge.store_id == self.store_id).where(Edge.object_id == subject_id)
        ).one()
        n_desc = self.session.exec(
            select(func.count()).select_from(Edge)
            .where(Edge.store_id == self.store_id).where(Edge.subject_id == object_id)
        ).one()
        return int(n_anc), int(n_desc)

    def _reverse_edge_present(self, subject_id: int, object_id: int) -> bool:
        """TK158: does the reverse row ``object -> subject`` exist? It is the one row
        both in-impl cycle probes read (``reachable_before_subject[object_id]`` and
        ``reachable_after_object[subject_id]``), as a one-row point lookup."""
        return self.session.exec(
            select(Edge.subject_id)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == object_id)
            .where(Edge.object_id == subject_id)
            .where(Edge.indirect_edge_count > 0)
        ).first() is not None

    def _raise_closure_fanout(self, fanout: int, n_anc: int, n_desc: int) -> None:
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

    def _add_direct_edge_unsafe_impl(self, subject_id: int, object_id: int, count: int) -> None:
        if not (count in {-1, 1}):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')

        # Remove direct edge first to preserve invariant on subtraction
        if subject_id != object_id and count < 0:
            self._add_db_edges_unsafe(subject_id, object_id, count, count)

        # Node removal shortcut: unsets direct edge counts globally
        if subject_id == object_id:
            if count != -1:
                # DELIBERATELY NOT AdmissionRejected: an internal-contract failure (no
                # user write can reach it), so it must stay a bug signal.
                raise ValueError('node-removal shortcut only supports count == -1')
            # Blind-audit C1: the shortcut retires every incident direct edge by
            # count math, so the neighbours' reference_counts (incremented per direct
            # edge on add) must be decremented FIRST -- and the same implicit-GC rule
            # applied -- or every neighbour of a removed node keeps an inflated count
            # forever, defeating bridge GC (wildcard §7.3) and _gc_public_node.
            incident = self.session.exec(
                select(Edge).where(Edge.store_id == self.store_id)
                .where((Edge.subject_id == subject_id) | (Edge.object_id == subject_id))
                .where(Edge.direct_edge_count > 0)
            ).all()
            neighbour_debits: dict[int, int] = {}
            for e in incident:
                other = e.object_id if e.subject_id == subject_id else e.subject_id
                if other != subject_id:
                    neighbour_debits[other] = neighbour_debits.get(other, 0) + e.direct_edge_count
            self._add_db_edges_unsafe(subject_id, None, None, 0)
            self._add_db_edges_unsafe(None, object_id, None, 0)
            # Debits are APPLIED at the tail (with the logical node deletion): the
            # expansion loops below retire the surviving indirect counts and emit
            # REMOVED deltas, and _emit denormalizes endpoint identities from live
            # node rows (I10) -- GC-ing a neighbour here would strip them.

        # TK158 (2026-10-22): COUNT the closure region before LOADING it. On a capped
        # addition the two indexed counts below decide the refusal, so a refused write
        # never materialises |A| + |D| ORM rows (26.86 s at |A| = 1M on SQLite, where
        # the count took 0.180 s: docs/tk158-cheap-fanout-refusal-2026-10-22.md
        # sec 1d). count(*) is EXACTLY len() of the MultiSets loaded below: the unique
        # constraint on (store, subject, object) makes each row one distinct key, and
        # I1 (no zero-count row) means MultiSet never drops one -- asserted at runtime
        # after the loads of every admitted capped write.
        # NOT taken while the cap is suspended (replay: `Store.catch_up`, the non-bulk
        # `build_index`): there the cap can only warn, the loaded lengths below serve
        # the warning, and the two queries would be pure overhead on every replayed
        # add (TK158 FIX 2026-10-22: 9.4% of a 1700-row catch_up).
        region_counts: tuple[int, int] | None = None
        if count > 0 and self.max_closure_fanout and not self._fanout_cap_suspended.on:
            region_counts = self._closure_region_counts(subject_id, object_id)
            c_anc, c_desc = region_counts
            c_fanout = c_anc * c_desc + c_anc + c_desc
            if c_fanout > self.max_closure_fanout:
                # Error PRECEDENCE is kept: the cycle guard below fires before the cap
                # on the old load-then-count path, so check the one row it reads (the
                # reverse edge object -> subject; both of its probes read that same
                # row) before refusing on size.
                if self._reverse_edge_present(subject_id, object_id):
                    raise InvariantViolation("Cycle detected in backward path")
                self._raise_closure_fanout(c_fanout, c_anc, c_desc)

        # Build local reachability map based on current DB state
        reachable_before_subject = MultiSet()
        reachable_after_object = MultiSet()

        triples_from = self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id).where(Edge.object_id == subject_id)
        ).all()
        for triple in triples_from:
            reachable_before_subject[triple.subject_id] = triple.indirect_edge_count

        triples_to = self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id).where(Edge.subject_id == object_id)
        ).all()
        for triple in triples_to:
            reachable_after_object[triple.object_id] = triple.indirect_edge_count

        # SECURITY-CRITICAL: the only cycle guard on this (batch/bridge expansion)
        # path. As `raise`, not `assert` -- under `python -O` an assert here vanishes
        # and the expansion loops below proceed on a cyclic graph, producing unbounded
        # path counts, hence permanent phantom reachability, hence a stale ALLOW.
        # Same reasoning as the self-edge rejection in `_add_edge_locked`
        # (blind-audit C3); hardened by the zero-trust review 2026-07-26 (ZT-P1-2).
        if reachable_before_subject[object_id] != 0:
            raise InvariantViolation("Cycle detected in backward path")
        if reachable_after_object[subject_id] != 0:
            raise InvariantViolation("Cycle detected in forward path")

        # BLAST-RADIUS BOUND (ZT-P1-6a): refuse an addition whose closure region is
        # larger than this index's cap, BEFORE materialising any of it.
        #
        # TK158 (2026-10-22): on the sync path the refusal now happens BEFORE the loads
        # above, from `_closure_region_counts` (two indexed count(*) queries); this
        # block re-derives the same numbers from the loaded region, asserts they agree,
        # and serves the suspended (replay) branch. Everything said below about the
        # arithmetic and about WHERE the refusal sits holds for both sites.
        #
        # Counted, not built: the three loops below emit exactly |A|x|D| + |D| + |A|
        # distinct pairs (subject is never an ancestor, object never a descendant, no
        # self-edges -- the same fact the batch writer's correctness rests on), so the
        # arithmetic is exact and costs nothing.
        #
        # WHERE it sits is the whole no-partial-state argument: on the addition path
        # (`count > 0`) every statement above this point is a read -- the direct-edge
        # decrement at the top runs only for `count < 0`, and the node-removal shortcut
        # only for `subject_id == object_id`. So this raise leaves the transaction
        # exactly as it found it, the same contract as the two cycle rejections just
        # above, and the caller's rollback (this layer never commits) discards the
        # node rows an `add_edge` may have created during resolution.
        #
        # The bound is on GROWTH: an edge REMOVAL is never capped. A cap that refused
        # removes would make an over-large region permanently unshrinkable -- a strictly
        # worse denial of service than the one this guard exists to bound, and the only
        # way back would be raising the cap. It would also fire AFTER the direct-edge
        # decrement above, i.e. on partial state.
        #
        # NOT "revocations are exempt" (TK112, 2026-10-03b). Under `but not` a
        # revocation is an ADD -- a ban, a member added to a banned group, a grant
        # restored by an un-ban -- and those ARE capped on the sync path, like any add.
        # That is not a fail-open: the refusal is loud and atomic (the write is absent
        # from the log, the set engine and the index alike, and both backends agree).
        # The cap is a SYNC-ADMISSION bound: inside `fanout_cap_suspended` (the async
        # apply step and the non-bulk `build_index`, which replay already-committed
        # rows) it logs instead of refusing. Decision:
        # docs/tk111-stall-aware-freshness-2026-10-02.md sec 7.
        #
        # NOT capped either: `bulk_build.py`, which constructs the closure in memory and
        # never reaches this method. That is an offline, single-writer bootstrap holding
        # nobody up, so bounding it would only add a way to fail an import.
        n_anc = len(reachable_before_subject)
        n_desc = len(reachable_after_object)
        if region_counts is not None and region_counts != (n_anc, n_desc):
            # TK158: the refusal above trusted the counts; they must equal the loads.
            raise InvariantViolation(
                f'closure region count mismatch: count(*) gave {region_counts}, the '
                f'loaded region has ({n_anc}, {n_desc}): a zero-count closure row or a '
                f'duplicate edge key is stored')
        fanout = n_anc * n_desc + n_anc + n_desc
        if (count > 0 and self.max_closure_fanout and fanout > self.max_closure_fanout
                and self._fanout_cap_suspended.on):
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows (%d ancestors x %d '
                'descendants + fringes) over the limit of %d for store %r',
                fanout, n_anc, n_desc, self.max_closure_fanout, self.store_id)
        elif count > 0 and self.max_closure_fanout and fanout > self.max_closure_fanout:
            # Why ClosureFanoutExceeded and not InvariantViolation: see
            # `_raise_closure_fanout`. TK158: unreachable while the counts above agree with the loads (the
            # count block refuses first); kept so the refusal never depends on it.
            self._raise_closure_fanout(fanout, n_anc, n_desc)

        # Expand transitive paths. The three loops enumerate DISTINCT concrete
        # pairs (subject is never an ancestor, object never a descendant, no
        # self-edges), each with a pure-indirect delta -- so gathering them and
        # applying the closure region in one batched pass reproduces the per-pair
        # _add_db_edges_unsafe EXACTLY while collapsing its N+1 SELECT round trip
        # (perf handoff P2). The append order below is the original loop order, so
        # the emitted outbox rows keep their order too.
        indirect_deltas: list[tuple[int, int, int]] = []
        for from_node_id, from_count in reachable_before_subject.items():
            for to_node_id, to_count in reachable_after_object.items():
                indirect_deltas.append((from_node_id, to_node_id, from_count * to_count * count))

        for to_node_id, path_count in reachable_after_object.items():
            indirect_deltas.append((subject_id, to_node_id, path_count * count))

        for from_node_id, path_count in reachable_before_subject.items():
            indirect_deltas.append((from_node_id, object_id, path_count * count))

        # Hoist the region's {id: node} snapshot ONCE (perf P7b): every pair the
        # batch emits has its endpoints in A (reachable_before_subject) ∪ D
        # (reachable_after_object) ∪ {subject, object}, so one IN-query replaces the
        # per-emit session.get round trips. The batch mutates only edges (no node is
        # deleted until the tail, after this call), so the snapshot stays valid for
        # every emit; a miss falls back to session.get, keeping it byte-identical.
        region_ids: set[int] = {subject_id, object_id}
        region_ids.update(k for k, _ in reachable_before_subject.items())
        region_ids.update(k for k, _ in reachable_after_object.items())
        node_map = self._load_nodes(region_ids)

        self._add_indirect_edges_batch_unsafe(
            indirect_deltas, node_map,
            direct_pair=(subject_id, object_id) if count > 0 and subject_id != object_id else None)

        # Add the direct edge last to preserve invariants on addition
        if subject_id != object_id and count > 0:
            self._add_db_edges_unsafe(subject_id, object_id, count, count)

        # Handle logical Node deletion
        if subject_id == object_id:
            # Blind-audit C1: apply the neighbour refcount debits computed in the
            # shortcut (one per retired incident direct edge) with the same
            # implicit-GC rule as remove_edge -- otherwise every neighbour of a
            # removed node keeps an inflated count forever, defeating bridge GC
            # (wildcard §7.3) and _gc_public_node. Done here, after the expansion
            # loops, so every REMOVED delta was emitted while its endpoints lived.
            # One IN-query hoists the neighbours + the subject node in place of the
            # per-neighbour point SELECTs (debits differ per neighbour, so they are
            # applied in Python, not a single UPDATE); by-id fetch, so identical rows.
            nodes = self._load_nodes(list(neighbour_debits.keys()) + [subject_id])
            for other_id, debit in neighbour_debits.items():
                _n = nodes.get(other_id)
                if _n is None:
                    continue
                if not (_n.reference_count - debit >= 0):
                    raise InvariantViolation('reference_count would go negative (neighbour debit exceeds count)')
                if _n.reference_count - debit == 0 and _n.implicit:
                    self._evict_node(_n)            # N15: evict before delete
                    self.session.delete(_n)
                else:
                    _n.reference_count -= debit
                    self.session.add(_n)
            _node = nodes.get(subject_id)
            if _node:
                self._evict_node(_node)             # N15: evict before delete
                self.session.delete(_node)
        else:
            for node_id in (subject_id, object_id):
                _node = self.session.exec(
                    select(Node).where(Node.store_id == self.store_id).where(Node.id == node_id)).first()
                if _node:
                    if not (_node.reference_count + count >= 0):
                        raise InvariantViolation('reference_count would go negative')
                    if _node.reference_count + count == 0 and _node.implicit:
                        self._evict_node(_node)     # N15: evict before delete
                        self.session.delete(_node)
                    else:
                        _node.reference_count += count
                        self.session.add(_node)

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

        # Per-batch resolution cache (perf N15). Serve/record positive and negative
        # (``_MISSING``) hits keyed by the identity tuple; ``None`` cache => the
        # unmemoized pre-N15 path. Negative caching is what collapses the boolean
        # cascade's repeated probes for absent nodes (ghost subjects etc.).
        cache = self._node_cache
        key = (predicate, entity_type, entity_name, wildcard)
        if cache is not None:
            entry = cache.get(key, _UNCACHED)
            if entry is _UNCACHED:
                found = self._db_node(predicate, entity_type, entity_name, wildcard)
                cache[key] = found if found is not None else _MISSING
            else:
                found = None if entry is _MISSING else entry
        else:
            found = self._db_node(predicate, entity_type, entity_name, wildcard)

        if found is not None:
            # explicit is sticky: an implicit node can be promoted to explicit, never
            # demoted (the processor's residue anchoring depends on this)
            if implicit is False and found.implicit:
                found.implicit = False
                self.session.add(found)
            return found

        if not create_if_missing:
            raise KeyError(f'Node missing: {predicate=}, {entity_type=}, {entity_name=}')

        # Default new nodes to implicit. Passing implicit=None straight through relies on
        # SQLModel coercing it back to the column default (True); make that explicit so
        # the implicit-GC predicate (`_node.implicit`) can never see a NULL/None and skip
        # collection. Only affects creation -- the found-node branch above is untouched.
        if implicit is None:
            implicit = True

        _node = Node(store_id=self.store_id, predicate=predicate, type=entity_type, name=entity_name,
                       wildcard=wildcard, implicit=implicit)
        # TK175: the same identity may be PENDING DELETE in this session -- the delta
        # processor's `_gc_public_node` collected ``doc:d1#r1``, then a self-parent ``from``
        # chain re-interns it in the same cascade. The unit of work emits a mapper's INSERTs
        # before its DELETEs, so flush the delete first or the INSERT hits the UNIQUE key.
        if self.session.deleted:
            self.session.flush()
        if wildcard == '':
            # Before the node: cut off in between, the name has a number and no node, which
            # is what a removed name looks like.
            self._name_entity(entity_type, entity_name)
        self.session.add(_node)
        self.session.flush()  # flush to get auto-increment id immediately without committing transaction
        # Creation-site invalidation (perf N15): this is the SOLE node-creation choke
        # point on the batch path, so overwriting the (possibly ``_MISSING``) entry here
        # is what keeps a negative cache honest -- a subsequent resolution of the same
        # identity sees the freshly created node.
        if cache is not None:
            cache[key] = _node
        return _node

    def _name_entity(self, entity_type: str, name: str) -> None:
        """Give ``entity_type:name`` its ordinal (``IndexEntity``), in the transaction that
        creates the name's first node. Every name an answer can hold has a node, and ``node``
        is where nodes are made (a bulk build fills the table afterwards, ``id_map``), so every
        such name has an ordinal. Rows are never deleted, so ``max + 1`` was never used."""
        self._lock_store()      # held by every write already; two writers may not both count
        t = IndexEntity.__table__  # type: ignore[attr-defined]
        named = select(literal(1)).where(t.c.store_id == self.store_id, t.c.type == entity_type,
                                         t.c.name == name).exists()
        last = select(func.max(t.c.ordinal)).where(
            t.c.store_id == self.store_id, t.c.type == entity_type).scalar_subquery()
        self.session.execute(insert(t).from_select(
            ['store_id', 'type', 'name', 'ordinal'],
            select(literal(self.store_id, String), literal(entity_type, String),
                   literal(name, String), func.coalesce(last, literal(-1, Integer)) + 1)
            .where(~named)))

    def _db_node(self, predicate: str, entity_type: str, entity_name: str,
                 wildcard: str) -> Node | None:
        """The raw ``Node`` identity SELECT shared by ``node`` and
        ``cached_concrete_node`` (perf N15). No caching, no interning."""
        return self.session.exec(
            select(Node)
            .where(Node.store_id == self.store_id)
            .where(Node.predicate == predicate)
            .where(Node.type == entity_type)
            .where(Node.name == entity_name)
            .where(Node.wildcard == wildcard)
        ).first()

    def cached_concrete_node(self, predicate: str, entity_type: str,
                             name: str) -> Node | None:
        """Read-only, cache-aware resolution of a CONCRETE node (``wildcard == ''``);
        returns the node or ``None``, never creates, never promotes implicit->explicit.
        Shares ``node``'s per-batch cache, so a concrete resolved, created,
        or evicted through the ``node`` choke point stays coherent with this read path.
        Outside a batch (cache ``None``) it is a single point SELECT."""
        # Provenance (moved out of the docstring, TK123 item 14): pre-N15.
        # Provenance (moved out of the docstring, TK123 item 14): perf N15.
        cache = self._node_cache
        key = (predicate, entity_type, name, '')
        if cache is not None:
            entry = cache.get(key, _UNCACHED)
            if entry is not _UNCACHED:
                return None if entry is _MISSING else entry
        row = self._db_node(predicate, entity_type, name, '')
        if cache is not None:
            cache[key] = row if row is not None else _MISSING
        return row

    def resolve_node_ids(self, keys: list[tuple[str, str, str, str]]
                         ) -> dict[tuple[str, str, str, str], int]:
        """Resolve a SET of node identity tuples ``(predicate, type, name, wildcard)``
        to ids, a bounded number per statement; read-only.

        A ``check`` resolves several independent identities (subject, object, and
        their wildcard variants) before it can probe an edge; this resolves them with
        one row-value ``IN`` instead of one SELECT each. It serves and populates the
        same per-batch node cache as ``node`` / ``cached_concrete_node``, so only
        genuine cache misses reach SQL.

        Read-only by contract -- never creates, never flushes, never promotes
        ``implicit`` -- because the read path must not run ``node``'s creation or
        promotion branches. A missing identity is simply ABSENT from the returned dict
        (callers read that as "no such node"), never a ``KeyError``. Callers construct
        the tuples themselves, so ``node``'s encoding validation (name ``'*'`` iff a
        non-empty wildcard) does not apply here."""
        # Provenance (moved out of the docstring, TK123 item 14): perf R6-6.
        # Provenance (moved out of the docstring, TK123 item 14): N15.
        return {key: persisted_id(node) for key, node in self._resolve_nodes(keys).items()}

    def _resolve_nodes(self, keys) -> dict[tuple[str, str, str, str], Node]:
        """``resolve_node_ids``, with the node rows themselves."""
        cache = self._node_cache
        out: dict[tuple[str, str, str, str], Node] = {}
        misses: list[tuple[str, str, str, str]] = []
        for key in dict.fromkeys(keys):     # dedupe (subject and object can coincide)
            if cache is not None:
                entry = cache.get(key, _UNCACHED)
                if entry is not _UNCACHED:
                    if entry is not _MISSING:
                        out[key] = entry
                    continue
            misses.append(key)
        _CHUNK = IDS_PER_STATEMENT // 4                 # four parameters a key
        for start in range(0, len(misses), _CHUNK):
            chunk = misses[start:start + _CHUNK]
            rows = self.session.exec(
                select(Node)
                .where(Node.store_id == self.store_id)
                .where(tuple_(col(Node.predicate), col(Node.type),
                              col(Node.name), col(Node.wildcard)).in_(chunk))
            ).all()
            found = {(n.predicate, n.type, n.name, n.wildcard): n for n in rows}
            for key in chunk:
                node = found.get(key)
                if node is not None:
                    out[key] = node
                # negative entries too: same honesty contract as ``cached_concrete_node``
                # (``node``'s creation choke point overwrites them)
                if cache is not None:
                    cache[key] = node if node is not None else _MISSING
        return out

    def _remember_nodes(self, nodes) -> None:
        """Put rows just read by id into the per-batch cache, so that the writes that follow
        do not look each of them up by name. No-op when no batch cache is installed."""
        cache = self._node_cache
        if cache is not None:
            for n in nodes:
                cache.setdefault((n.predicate, n.type, n.name, n.wildcard), n)

    def _require_live_nodes(self, *node_ids: int) -> None:
        """Both endpoints must still exist (checked INSIDE the store lock): a stale
        id from a pre-lock resolution racing a concurrent remove_node would otherwise
        insert a dangling edge -- and SQLite rowid reuse could later turn it into a
        phantom permission on an unrelated node (blind-audit C2). Cache-blind by
        contract: this is a liveness check, so it hits the DB directly (never the
        N15 node cache) -- one IN-query for both endpoints, not a SELECT per id."""
        live = set(self.session.exec(
            select(Node.id).where(Node.store_id == self.store_id)
            .where(col(Node.id).in_(list(dict.fromkeys(node_ids))))
        ).all())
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

        triple = self.session.exec(
            select(Edge)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == object_id)
            .where(Edge.object_id == subject_id)
        ).first()

        if triple is not None and triple.indirect_edge_count > 0:
            # AdmissionRejected: the reverse-reachability pre-check -- admitting this
            # edge would close a cycle. A correct refusal of the write.
            raise AdmissionRejected(
                f'{subject_id=} is reachable from {object_id=}, adding this edge would create a cycle')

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
        self._lock_store()
        self._require_live_nodes(subject_id, object_id)
        self._add_edge_locked(subject_id, object_id)

    def _any_reached(self, node_ids: Sequence[int]) -> bool:
        """Whether a closure row ends on any of these nodes."""
        return any(
            self.session.exec(
                select(Edge.id).where(Edge.store_id == self.store_id)
                .where(col(Edge.object_id).in_(node_ids[i:i + IDS_PER_STATEMENT])).limit(1)
            ).first() is not None
            for i in range(0, len(node_ids), IDS_PER_STATEMENT))

    def _paths_below(self, subject_id: int, object_id: int, count: int) -> dict[int, int]:
        """``{node: path count}`` of everything ``object_id`` reaches, for changing edges to it
        from ``subject_id`` and others that nothing reaches. Each edge ADDED adds one closure
        row per entry, so the fan-out cap is asked once, for one edge, before anything is
        written, and no more rows are loaded than it allows. A removal is never capped."""
        cap = self.max_closure_fanout if count > 0 else 0
        refuse = bool(cap) and not self._fanout_cap_suspended.on
        rows = select(Edge.object_id, Edge.indirect_edge_count).where(
            Edge.store_id == self.store_id).where(Edge.subject_id == object_id)
        below = {o: n for o, n in self.session.exec(rows.limit(cap + 1) if refuse else rows)}
        if cap and len(below) > cap:
            if refuse:
                n_anc, n_desc = self._closure_region_counts(subject_id, object_id)
                self._raise_closure_fanout(n_anc * n_desc + n_anc + n_desc, n_anc, n_desc)
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows per edge over the limit '
                'of %d for store %r', len(below), cap, self.store_id)
        if min(below.values(), default=1) < 1:
            raise InvariantViolation('a zero-count closure row is stored')
        return below

    def _change_edges_from_unreached(self, subject_ids: Sequence[int], object_id: int,
                                     count: int) -> None:
        """``add_edge_by_id`` (``count`` 1) or ``remove_edge_by_id`` (-1) from each of
        ``subject_ids`` to ONE object, written together: the same refusals, the same final rows
        and the same outbox rows as one edge at a time.

        The caller holds the store lock, names each subject once, and has asked
        ``_any_reached`` about them. So no subject has an ancestor: each edge touches only the
        subject's own rows on the object and on what the object reaches, no two edges touch the
        same row, and no edge can close a cycle.

        The fan-out cap is a bound on ONE edge, and stays that: a bound on the sum would refuse
        a set of edges that is admitted one by one."""
        # Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md section 11 (3a).
        if count not in (-1, 1):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')
        below = self._paths_below(subject_ids[0], object_id, count)
        nodes = self._load_nodes([object_id, *below])
        size = min(IDS_PER_STATEMENT // 2, max(1, EDGE_ROWS_PER_BATCH // (len(below) + 1)))
        try:
            for i in range(0, len(subject_ids), size):
                self._change_edges_piece(subject_ids[i:i + size], object_id, below, nodes, count)
        finally:
            self._outbox_buffer = []            # as in ``_add_direct_edge_unsafe``
        self._count_edges({object_id: nodes[object_id]}, count * len(subject_ids))

    def _change_edges_piece(self, subject_ids: Sequence[int], object_id: int,
                            below: dict[int, int], nodes: dict[int, Node], count: int) -> None:
        """One bounded piece of ``_change_edges_from_unreached``."""
        subjects = self._load_nodes(subject_ids)
        for nid in (*subject_ids, object_id):
            if nid not in subjects and nid not in nodes:
                raise ValueError(f'node id {nid} no longer exists (concurrent removal?)')
        nodes = {**nodes, **subjects}
        stored = self._stored_edges(subject_ids, [object_id, *below])
        # (target, direct, paths) of one subject, in the order one edge at a time writes them:
        # the direct edge comes last when it is added, first when it goes
        own, rest = (object_id, count, count), [(t, 0, n * count) for t, n in below.items()]
        targets = [*rest, own] if count > 0 else [own, *rest]
        for s in subject_ids:                           # every refusal before the first write
            if count < 0 and ((s, object_id) not in stored
                              or stored[s, object_id].direct_edge_count == 0):
                self._raise_no_direct_edge(s, object_id)
            for t, _d, n in targets:
                new = n + (stored[s, t].indirect_edge_count if (s, t) in stored else 0)
                if count > 0 and new > MAX_PATH_COUNT:          # a removal only shrinks a count
                    self._raise_path_count(s, t, new)

        fresh: list[dict] = []
        dead: list[tuple[int, int, int]] = []
        kept: dict[tuple[int, int, bool], list[int]] = {}
        for s in subject_ids:
            for t, d, n in targets:
                row = stored.get((s, t))
                if row is None:
                    if n < 0:
                        raise InvariantViolation(f'no closure row to take a path from: {s} -> {t}')
                    fresh.append(self._edge_row(s, t, d, n))
                    self._emit(s, t, 'ADDED', nodes)
                    continue
                direct, paths = row.direct_edge_count + d, row.indirect_edge_count + n
                if direct == paths == 0:
                    dead.append((row.id, s, t))
                    self._emit(s, t, 'REMOVED', nodes)
                    continue
                if not (paths >= direct >= 0 and paths > 0):
                    raise InvariantViolation(
                        f'the counts of closure row {s} -> {t} would be {direct} direct edges '
                        f'and {paths} paths')
                derived = direct > 0 and (row.derived or bool(self._writing_derived and d > 0))
                kept.setdefault((d, n, derived), []).append(row.id)
        self._delete_edges(dead)
        self._change_edge_counts(kept)
        self._insert_edges(fresh)
        self._flush_outbox()
        self._count_edges(subjects, count)

    def _stored_edges(self, subject_ids: Sequence[int], object_ids: Sequence[int]
                      ) -> dict[tuple[int, int], Row]:
        """The ``Edge`` rows between two sets of nodes, as plain rows, not objects."""
        out: dict[tuple[int, int], Row] = {}
        size = IDS_PER_STATEMENT // 2
        for i in range(0, len(subject_ids), size):
            for j in range(0, len(object_ids), size):
                for row in self.session.execute(
                        sa_select(col(Edge.id), col(Edge.subject_id), col(Edge.object_id),
                                  col(Edge.direct_edge_count), col(Edge.indirect_edge_count),
                                  col(Edge.derived))
                        .where(col(Edge.store_id) == self.store_id)
                        .where(col(Edge.subject_id).in_(subject_ids[i:i + size]))
                        .where(col(Edge.object_id).in_(object_ids[j:j + size]))):
                    out[row.subject_id, row.object_id] = row
        return out

    def _change_edge_counts(self, changes: dict[tuple[int, int, bool], list[int]]) -> None:
        """``{(direct, paths, derived): edge ids}``: add the two numbers to the counts of these
        rows and set the flag. One statement per piece of each group."""
        for (direct, paths, derived), ids in changes.items():
            for i in range(0, len(ids), IDS_PER_STATEMENT):
                self.session.execute(
                    update(Edge).where(col(Edge.id).in_(ids[i:i + IDS_PER_STATEMENT]))
                    .values(direct_edge_count=Edge.direct_edge_count + direct,
                            indirect_edge_count=Edge.indirect_edge_count + paths,
                            derived=derived)
                    .execution_options(synchronize_session=False))
            self._forget_edges(ids)

    def _forget_edges(self, ids: Iterable[int]) -> None:
        """Drop the session's objects of ``Edge`` rows that a statement just changed: a later
        read would get the object with its old counts, not the row."""
        for i in ids:
            held = self.session.identity_map.get(identity_key(Edge, i))
            if held is not None:
                self.session.expunge(held)

    def _count_edges(self, nodes: dict[int, Node], count: int) -> None:
        """``count`` more (or fewer) direct edges on each of ``nodes``: ``reference_count`` of
        the rows, and of the objects the session holds. An implicit node without an edge goes."""
        left = []
        for i, n in nodes.items():
            if n.reference_count + count < 0:
                raise InvariantViolation('reference_count would go negative')
            if n.reference_count + count == 0 and n.implicit:
                self._evict_node(n)                 # N15: evict before delete
                self.session.delete(n)
            else:
                left.append(i)
        for i in range(0, len(left), IDS_PER_STATEMENT):
            self.session.execute(
                update(Node).where(col(Node.id).in_(left[i:i + IDS_PER_STATEMENT]))
                .values(reference_count=Node.reference_count + count)
                .execution_options(synchronize_session=False))
        for i in left:
            set_committed_value(nodes[i], 'reference_count', nodes[i].reference_count + count)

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

        triple = self.session.exec(
            select(Edge)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == subject_id)
            .where(Edge.object_id == object_id)
        ).first()

        if triple is None or triple.direct_edge_count == 0:
            # AdmissionRejected: same family as 'Non-existent edge cannot be removed'
            # (that one is the node-resolution miss; this one is the edge-row miss).
            # Validity parity with the set engine's 'non-existent tuple cannot be
            # removed'.
            self._raise_no_direct_edge(subject_id, object_id)

        self._add_direct_edge_unsafe(subject_id, object_id, -1)

    @own_autoflush(lambda self: self.session)
    def remove_edge_by_id(self, subject_id: int, object_id: int) -> None:
        """Remove a direct edge between two already-resolved node ids (ref-counted -1)."""
        self._lock_store()   # serialize the ref-counted closure mutation (held until commit)
        self._require_live_nodes(subject_id, object_id)
        self._remove_edge_locked(subject_id, object_id)

    def check_reachable_by_id(self, subject_id: int, object_id: int) -> bool:
        """The edge point lookup only: is object reachable from subject?"""
        triple = self.session.exec(
            select(Edge)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == subject_id)
            .where(Edge.object_id == object_id)
        ).first()

        return triple is not None and triple.indirect_edge_count > 0

    def direct_edge_exists_by_id(self, subject_id: int, object_id: int) -> bool:
        """Whether a *direct* edge row exists (used by the facade for idempotent bridges)."""
        triple = self.session.exec(
            select(Edge)
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == subject_id)
            .where(Edge.object_id == object_id)
        ).first()

        return triple is not None and triple.direct_edge_count > 0

    @own_autoflush(lambda self: self.session)
    def add_edge(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str, relation: str,
                 object_type: str, object_name: str) -> None:
        """Add a direct edge from the subject node to the ``relation`` node of the
        object, creating either node if needed; refuses (``AdmissionRejected``) an
        edge that would create a cycle."""
        validate_write_identifiers(subject_predicate, subject_type, subject_name,
                                   relation, object_type, object_name)
        self._lock_store()   # lock BEFORE resolution: a concurrent remove_node in the
        # resolve-then-mutate gap would hand us stale ids (blind-audit C2)
        _subject = self.node(subject_predicate, subject_type, subject_name, create_if_missing=True)
        _object = self.node(relation, object_type, object_name, create_if_missing=True)
        # resolved under the lock: live by construction, no re-verification round trip
        self._add_edge_locked(persisted_id(_subject), persisted_id(_object))

    @own_autoflush(lambda self: self.session)
    def remove_edge(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str, relation: str,
                    object_type: str, object_name: str) -> None:
        """Remove one direct edge added by ``add_edge`` (ref-counted -1); refuses
        (``AdmissionRejected``) an edge that does not exist."""
        validate_write_identifiers(subject_predicate, subject_type, subject_name,
                                   relation, object_type, object_name)
        self._lock_store()   # lock before resolution (blind-audit C2)
        try:
            _subject = self.node(subject_predicate, subject_type, subject_name, create_if_missing=False)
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
        self._lock_store()   # serialize node deletion + its closure fixups (held until commit)
        _node = self.node(predicate, entity_type, entity_name, create_if_missing=False)
        node_id = persisted_id(_node)
        self._add_direct_edge_unsafe(node_id, node_id, -1)
        # Post-condition (defense in depth): the counting math must have retired every
        # edge row touching the node before the node row itself was deleted -- a
        # leftover here would be a dangling reference (SQLite does not enforce FKs by
        # default). Cheap targeted check; a hit means corrupted counts, so fail loudly
        # inside the transaction rather than persist ghosts.
        leftover = self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id)
            .where((Edge.subject_id == node_id) | (Edge.object_id == node_id))
            .limit(1)
        ).first()
        # As `raise`, not `assert`: this is the last barrier between `remove_node` and a
        # dangling edge row, on a table with no enforced foreign keys -- and SQLite
        # rowid reuse can later repoint that row at an unrelated principal
        # (zero-trust review 2026-07-26, ZT-P1-2).
        if leftover is not None:
            raise InvariantViolation(
                f'remove_node left a dangling edge row {leftover} referencing deleted '
                f'node {node_id} -- path-count corruption')

    def check_reachable(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str,
                        relation: str, object_type: str, object_name: str) -> bool:
        """Is the object's ``relation`` node reachable from the subject node?
        ``False`` when either node does not exist."""
        try:
            _subject = self.node(subject_predicate, subject_type, subject_name, create_if_missing=False)
            _object = self.node(relation, object_type, object_name, create_if_missing=False)
        except KeyError:
            return False

        return self.check_reachable_by_id(persisted_id(_subject), persisted_id(_object))

    def _closure_rows(self, object_ids: Iterable[int], subject_ids: Iterable[int] | None
                      ) -> Iterator[tuple[int, int, int]]:
        """``(object id, subject id, direct count)`` of every closure row on ``object_ids``,
        from any subject or only from ``subject_ids``. The ids go out in bounded chunks."""
        objects = sorted(object_ids)
        subjects = None if subject_ids is None else sorted(subject_ids)
        n_objects, n_subjects = IDS_PER_STATEMENT // 3, IDS_PER_STATEMENT // 2
        for i in range(0, len(objects), n_objects):
            on_these = (select(Edge.object_id, Edge.subject_id, Edge.direct_edge_count)
                        .where(Edge.store_id == self.store_id)
                        .where(Edge.indirect_edge_count > 0)
                        .where(col(Edge.object_id).in_(objects[i:i + n_objects])))
            if subjects is None:
                yield from self.session.exec(on_these).all()
                continue
            for j in range(0, len(subjects), n_subjects):
                yield from self.session.exec(on_these.where(
                    col(Edge.subject_id).in_(subjects[j:j + n_subjects]))).all()

    def lookup_reachable(self, subject_id: int) -> set[int]:
        """Ids of every node reachable from node ``subject_id``."""
        triples = self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id).where(Edge.subject_id == subject_id)
        ).all()
        return {t.object_id for t in triples if t.indirect_edge_count > 0}

    def lookup_reverse(self, object_id: int) -> set[int]:
        """Ids of every node that can reach node ``object_id``."""
        triples = self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id).where(Edge.object_id == object_id)
        ).all()
        return {t.subject_id for t in triples if t.indirect_edge_count > 0}

    def _usersets_reaching(self, object_ids: Collection[int]) -> dict[int, dict[int, Node]]:
        """The nodes other than bare names (``user:alice``, ``user:*``) that can reach each of
        these nodes, by id."""
        out: dict[int, dict[int, Node]] = {i: {} for i in object_ids}
        want = sorted(out)
        for i in range(0, len(want), IDS_PER_STATEMENT):
            for object_id, node in self.session.exec(
                    select(Edge.object_id, Node).join(Node, col(Node.id) == col(Edge.subject_id))
                    .where(Edge.store_id == self.store_id)
                    .where(col(Edge.object_id).in_(want[i:i + IDS_PER_STATEMENT]))
                    .where(Edge.indirect_edge_count > 0)
                    .where(Node.store_id == self.store_id)
                    .where(Node.predicate != '...')).all():
                out[object_id][persisted_id(node)] = node
        return out
