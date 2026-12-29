"""The source-of-truth write path.

``TupleSource`` owns a tuple store: every write is validated up front (charset,
type restrictions, wildcard shapes, and -- for index-compilable schemas -- the graph
backend's cycle parity via the set engine's flow graph), then lands the ``RelationTuple``
mutation and the ``TupleLog`` append in the SAME transaction. Rejected writes
leave no row anywhere; a rolled-back transaction discards tuple and log together, and
the in-memory set engine and its watermark go back with them.

Validity at admission is what keeps the log replayable: it contains only
index-appliable ops, so a rejection during index apply is a corruption signal, never
an op rejection.

Write ops return the log id -- the freshness token: an index whose
cursor is >= the token reflects this write. Duplicate adds are idempotent no-ops
(raw tuples are a SET) and return the current watermark, which trivially satisfies
the token contract.

Tokens are STORE-LOCAL: the token domain is this store's own
``TupleLog`` id sequence, so a token minted against one store means nothing to
another (log ids are per-database autoincrements, not a global clock). Comparing or
carrying tokens across stores is a category error; multi-store consistency needs an
external ordering.

Multi-instance discipline: several ``TupleSource`` instances may write the same
store, but each instance's evaluator is instance-LOCAL in-memory state -- so every
write runs a per-store critical section: ``_lock_source`` (a ``FOR UPDATE`` lock on
the store's ``SchemaRecord`` row) then ``catch_up_evaluator`` (tail the committed log
into the evaluator). Under the lock no new commit can appear, so admission
(duplicate detection, remove-existence, cycle parity) validates against the CURRENT
store state, not a stale local cache; and because the log append now happens inside
the critical section, log ids commit in id order per store -- ``id > watermark``
tailing (this evaluator's tailer and ``advance_index``'s cursor alike) can never
skip a row. A single-writer deployment degrades to one uncontended lock plus one empty
indexed SELECT per write. (On a SQLite bind that lock is a no-op UPDATE of the same row
rather than ``FOR UPDATE``, which pysqlite renders to nothing; see ``_lock_source``.)
"""
# Provenance (moved out of the docstring, TK123 item 14): blind-audit X6.
# Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-4.
# Provenance (moved out of the docstring, TK123 item 14): connected-store spec §2.3/§2.4/§4.
# Provenance (moved out of the docstring, TK123 item 14): spec §2.4; spec §2.5.

from __future__ import annotations

from zanzibar._autoflush import own_autoflush
from zanzibar.schema.argcheck import require_instance, require_int, require_session

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, overload
from weakref import ref

from sqlalchemy import Connection, event, select as _sa_select, update
from sqlalchemy.orm import SessionTransaction
from sqlalchemy.pool import SingletonThreadPool, StaticPool
from sqlmodel import Session, col, select

from zanzibar.graphindex.core import (WriteLockUnsafe, driver_in_transaction, is_sqlite, side_engine,
                                      take_row_write_lock)
from zanzibar.schema import RuleSet, validate_store_id
from zanzibar.schema.errors import ZanzibarError
from zanzibar.schema.errors import reject_ellipsis_predicate
from zanzibar.schema.tuplestr import check_many_args, tuple_args
from zanzibar.setengine import SetEngine
from zanzibar.setengine.setops import SetOps, DEFAULT_SETOPS, require_setops
from zanzibar.setengine.write_journal import (autocommits, driver_connection,
                                            in_database_transaction)

from .models import SchemaRecord, TupleLog
from .schema_io import StoreNotFound, open_set_engine


class StaleRead(ZanzibarError, RuntimeError):
    """A read carrying an ``at_least`` token could not be satisfied: the index lags
    the token AND the write is not visible in this session's read snapshot. Start a
    fresh snapshot (``refresh()``) and retry. The subclass ``ForeignToken`` is the
    exception: a token from another store, which no retry can satisfy."""


class ForeignToken(StaleRead):
    """A read was passed an ``at_least`` token that ANOTHER store's write returned.

    A token is a ``TupleLog`` id, and ids count up across every store in the database,
    so a token says nothing about this store's log. Every tokened read (``check``,
    ``lookup``, ``lookup_reverse``, ``expand``, ``TupleSource.check``) looks up the
    token's log row once by primary key and refuses it here when the row belongs to
    a different store, whether the token is above or below this store's cursor.

    NOT retryable: refreshing or catching up cannot change which store wrote the row.
    Pass the token returned by one of THIS store's writes. It subclasses ``StaleRead``
    so an existing ``except StaleRead`` still catches it; it is deliberately not a
    ``LookupNotFresh`` (that one means "the index lags; catch up and retry"). The
    attributes ``token``, ``issued_by`` and ``store_id`` carry the three facts."""
    # Provenance: TK166 (docs/tk166-foreign-token-2026-10-23.md); found by the TK151
    # docs pass, docs/tk151-repros-2026-10-20/README.md B4 + B5.
    token: int
    issued_by: str
    store_id: str


class WatermarkGap(ZanzibarError, RuntimeError):
    """A watermark/cursor advance would have SKIPPED committed log rows -- refused instead of proceeding.

    Both watermarks ("the evaluator reflects the log through here" and the index
    cursor's "reflects the source through N") used to advance straight to the newest
    id they had seen, ASSUMING the catch-up that preceded them was complete. Against a
    real MVCC server it need not be, in two distinct ways:

    * **Out-of-order commit, at the SUPPORTED level.** PostgreSQL assigns a log id at
      INSERT and publishes it at COMMIT, so a LOWER id can become visible after a
      higher one; a catch-up that ran in between saw a hole.
    * **A pinned read snapshot**, under any level above READ COMMITTED: an earlier read
      in the transaction fixes the view and a concurrent commit stays invisible for good.
      That one is fenced off at construction instead (``assert_read_isolation``), because
      the contiguity check itself reads through the same blind snapshot.

    Either way the catch-up tails nothing, the watermark jumps past those rows, and they
    are never applied AGAIN, permanently. The freshness token then certifies the
    resulting stale answer, because it compares >= against the bogus watermark. So the
    advance is now contiguity-checked and this is raised on a detected gap.

    RETRYABLE, and distinct from ``StaleRead`` on purpose -- nothing is corrupt; the
    reader/writer merely acted on a stale snapshot. Roll back to start a fresh one
    (``Store.refresh()`` / ``TupleSource.refresh_evaluator()``) and retry the
    operation; a fresh snapshot sees the missing rows and applies them normally."""
    # Provenance (moved out of the docstring, TK123 item 14): reproduced in
    # tests/test_postgres_ha.py::test_log_gap_finds_a_row_committed_out_of_id_order.
    # Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-5.


#: Optimistic attempts at a self-consistent (watermark, rebuild) pair before
#: ``_consistent_rebuild`` stops guessing and takes the shared source lock. Three,
#: because each attempt is one indexed LIMIT-1 SELECT plus a full rebuild: retrying is
#: cheap enough to be the common path and expensive enough that spinning on a hot store
#: is worse than blocking for one write. See ``_consistent_rebuild``.
SNAPSHOT_ATTEMPTS = 3


class UnsafeIsolationLevel(ZanzibarError, RuntimeError):
    """This session's bind runs at an isolation level under which a committed log row
    can stay invisible for the lifetime of a transaction, so log tailing / the cursor
    advance cannot be trusted; or a read that must see one database state was asked for on a
    session that cannot give it one. The message names the fix."""
    # Provenance (moved out of the docstring, TK123 item 14): zero-trust review ZT-P1-5.


#: Isolation levels the log-tailing design is safe under. Exactly one.
#:
#: ``READ COMMITTED`` -- each STATEMENT sees the newest commit, so a catch-up inside a
#: long transaction really does reach the head. That per-statement freshness is the
#: whole premise of log tailing; every other level pins a snapshot somewhere.
#:
#: ``SERIALIZABLE`` WAS accepted here and was REMOVED on 2026-07-27, the first day this
#: code met a real PostgreSQL server. The justification it carried -- "PostgreSQL aborts
#: with a serialization failure rather than letting it act on a stale view, and MySQL
#: promotes every plain SELECT to a locking read" -- was half about a database this
#: project does not support, and false about the one it does. Measured: PostgreSQL SSI
#: does NOT abort on this pattern (a plain log read is not a dangerous SSI structure,
#: and ``SELECT ... FOR UPDATE`` against a row another transaction only LOCK-modified
#: raises no conflict), so a SERIALIZABLE bind reproduces the entire ZT-P1-5 scenario
#: this guard exists to prevent: a committed REMOVE stays invisible, the watermark jumps
#: past it, and ``check(..., at_least=token)`` then certifies the revoked grant as
#: ALLOWED, permanently. Reproduction:
#: ``tests/test_postgres_ha.py::test_serializable_bind_is_refused``.
#:
#: ``REPEATABLE READ`` is rejected for the same reason, one step more obviously: the
#: read view is pinned at the first read. ``READ UNCOMMITTED`` is rejected because it
#: makes admission validate against uncommitted state.
SAFE_ISOLATION_LEVELS = frozenset({'READ COMMITTED'})


def refuse_autocommit(session: Session) -> None:
    """Raise ``WriteLockUnsafe`` when the session's database connection is in autocommit
    mode (every database). Setting the driver to autocommit and sending ``BEGIN`` from a
    ``begin`` listener is a real transaction, and passes."""
    _refuse_autocommit(driver_connection(session))


def _refuse_autocommit(raw: Any) -> None:
    if autocommits(raw):
        # Provenance: TK-341. ``Store`` refused this on SQLite only (ZT-P1-4), and
        # ``TupleSource`` not at all.
        raise WriteLockUnsafe(
            "this connection is in autocommit mode, so every statement commits by itself: "
            "the store's write lock is released the moment it is taken, a tuple and its log "
            "row can be stored one without the other, and rollback() undoes nothing. Instead, "
            "open the engine without isolation_level='AUTOCOMMIT' and leave the driver "
            "connection's own autocommit off. On SQLite, either keep the sqlite3 default "
            "isolation_level ('') or, if you set the connection's isolation_level to None, "
            "also send BEGIN yourself: @event.listens_for(engine, 'begin') "
            "def _b(conn): conn.exec_driver_sql('BEGIN').")


def assert_read_isolation(session: Session) -> None:
    """Refuse to open against a bind whose read snapshot can hide a committed log row, or
    that is in autocommit mode (``WriteLockUnsafe``; every database).
    The isolation check is dialect-aware, and deliberately silent where the question does
    not apply:

    * **SQLite** -- not applicable. There is no server-side isolation level to pin; a
      pinned WAL read snapshot cannot silently hide a row from a writer either, because
      the write fails loudly with ``SQLITE_BUSY`` instead. Checking would be a false
      alarm (pysqlite reports ``SERIALIZABLE`` regardless of configuration).
    * **A dialect that cannot report its level** -- skipped rather than guessed at."""
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-5.
    refuse_autocommit(session)
    if is_sqlite(session):
        return
    try:
        level = session.connection().get_isolation_level()
    except (NotImplementedError, AttributeError):        # pragma: no cover - dialect
        return
    if level is None or level.upper() in SAFE_ISOLATION_LEVELS:
        return
    # Provenance: zero-trust review ZT-P1-5; the SERIALIZABLE claim is pinned by
    # tests/test_postgres_ha.py::test_serializable_bind_is_refused.
    raise UnsafeIsolationLevel(
        f'isolation level {level!r} is unsafe for this store: a committed tuple-log '
        f'row can stay invisible for the whole transaction, so a catch-up silently '
        f'stops short and the watermark advance would skip it permanently -- while '
        f'at_least tokens keep certifying the stale answers. Open the engine with READ COMMITTED -- '
        f'create_engine(url, isolation_level="READ COMMITTED") -- which is the only '
        f'level this design is safe under. SERIALIZABLE is NOT an alternative: on '
        f'PostgreSQL it pins a snapshot without aborting on this access pattern, and '
        f'reproduces exactly the hazard named above.')


@contextmanager
def snapshot_read(session: Session) -> Iterator[Session]:
    """One read, however many statements, in ONE database state.

    Without it a read of several statements can answer from a state that never existed: a
    revoke and a later grant that commit between two of them give an ALLOW that was true
    neither before nor after. Neither READ COMMITTED on PostgreSQL nor the sqlite3 driver,
    which runs a SELECT outside any transaction, prevents that.

    Yields a session of our own on ``session``'s engine: ``REPEATABLE READ, READ ONLY`` on
    PostgreSQL, an explicit ``BEGIN`` on SQLite. The state is fixed by the first statement.
    Writes are refused, and nothing is ever committed. On PostgreSQL an engine whose pool
    listener leaves a transaction open with a query is refused with ``UnsafeIsolationLevel``:
    committing it would drop what the listener set for that transaction, and the read could
    then see fewer rows. On SQLite the refusal goes by how the
    statement starts, so raw text such as ``WITH ... INSERT`` or ``PRAGMA user_version = 1``
    gets past it: it holds the write lock until the block ends, and is then rolled back. A
    PRAGMA that sets the connection (``cache_size``) outlives the block.

    ``session`` is not touched: its transaction stays as it was, and its uncommitted writes are
    NOT seen. While that transaction is open, the two hold two pooled connections. As in
    ``side_session``, settings made on the caller's own connection do not carry over.

    On a SQLite file without WAL a writer's commit waits for the read to end. On an engine
    whose ``begin`` listener sends ``BEGIN IMMEDIATE`` this read takes SQLite's write lock: it
    waits for the writer before it (``database is locked`` once the busy timeout is over), and
    holds up the next one.

    SQLite in memory has one connection and no other writer, so ``session`` itself is yielded
    there. (A shared-cache memory database does have others. That is seen in the engine's URL
    only: do not open one through ``creator``.) Any other session with no second connection
    (``side_engine``) is refused with ``UnsafeIsolationLevel``, and a connection in autocommit
    mode with ``WriteLockUnsafe``.

    Never tail the log or advance a watermark in here: judge the lag, and catch up elsewhere.
    ``assert_read_isolation`` refuses this session on PostgreSQL."""
    # Provenance: docs/tk332-finish-plan-2026-12-23.md D5 (the schedule is its P7), pinned by
    # tests/test_roaring_seams.py. ``Session(bind=conn)`` inside our own ``conn.begin()``: a
    # ``commit()`` in the block cannot end the snapshot. A ``rollback()`` does, and the next
    # statement would then read a second state, so ``guard`` refuses it.
    engine = side_engine(session)
    if engine is None:
        if not _private_memory(session):
            raise UnsafeIsolationLevel(
                'a read of several statements needs a second database connection, to see one '
                'state of the database: open the Session on an Engine with an ordinary pool, '
                'not on a Connection, a StaticPool or a SingletonThreadPool.')
        yield session
        return
    sqlite = engine.dialect.name == 'sqlite'
    with engine.connect() as conn:
        if not sqlite:
            # For this transaction only. ``execution_options(isolation_level=...)`` sets the
            # pooled driver connection, and an interrupt before SQLAlchemy has noted the undo
            # would leave its next user at REPEATABLE READ: a stale ALLOW. A listener on the
            # Connection runs before the engine's own, one of which may send a query, and
            # after a query PostgreSQL refuses the level.
            @event.listens_for(conn, 'begin')
            def pin(_conn: Any) -> None:
                _refuse_autocommit(conn.connection.driver_connection)
                if driver_in_transaction(conn.connection.driver_connection):
                    raise UnsafeIsolationLevel(
                        'a pool listener of this engine (connect or checkout) ran a query and '
                        'left its transaction open, so this read cannot be given one state of '
                        'the database. Commit at the end of that listener, or set what is for '
                        'one transaction only (SET LOCAL) in a "begin" event listener of the '
                        'engine.')
                conn.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        snapshot = conn.begin()                             # closing ``conn`` rolls it back
        with Session(bind=conn) as side:
            refuse_autocommit(side)
            if sqlite:
                if not driver_connection(side).in_transaction:      # no ``begin`` listener
                    conn.exec_driver_sql('BEGIN')

            # On this Connection object. ``PRAGMA query_only`` would outlive the read on the
            # pooled connection if an interrupt cut the cleanup off.
            @event.listens_for(conn, 'before_cursor_execute')
            def guard(_conn: Any, _cursor: Any, statement: str, _parameters: Any,
                      context: Any, _executemany: bool) -> None:
                if not snapshot.is_active:
                    raise RuntimeError('this snapshot read is over: its block rolled it back')
                if sqlite and (context.isinsert or context.isupdate or context.isdelete
                               or not statement.lstrip().upper().startswith(
                                   ('SELECT', 'WITH', 'VALUES', 'PRAGMA'))):
                    raise RuntimeError(f'a snapshot read cannot write: {statement[:80]!r}')

            yield side


def _private_memory(session: Session) -> bool:
    """Whether the database is SQLite in memory, with ``session``'s connection its only one."""
    if not is_sqlite(session):
        return False
    conn = session.connection()
    main_file = conn.exec_driver_sql('PRAGMA database_list').first()
    return (main_file is None or not main_file[2]) and 'cache=shared' not in str(conn.engine.url)


_LOG_COLUMNS: Any = tuple(TupleLog.__table__.c)     # type: ignore[attr-defined]  # ``id`` first


def log_gap(session: Session, store_id: str, after_id: int, head_id: int,
            applied_ids) -> int | None:
    """The lowest COMMITTED log id in ``(after_id, head_id]`` for the store that is not
    in ``applied_ids`` -- i.e. a row that advancing a watermark to ``head_id`` would
    skip permanently. ``None`` when the advance is contiguous.

    Two properties make this both sound and nearly free:

    * **Free in the common case.** The half-open interval holds exactly
      ``head_id - after_id`` ids; if the caller applied that many, there is no room for
      an unapplied one and no query is issued. That is the single-store steady state
      (log ids are contiguous), including the sync write path's one-row batch.
    * **A LOCKING read** (``FOR SHARE``; shared, not exclusive -- we only need to read,
      not reserve). On SQLite it renders to a plain SELECT, which is fine: SQLite cannot
      silently hide a committed row from a writer, it fails the write loudly with
      SQLITE_BUSY instead.

    WHAT THE LOCKING READ DOES **NOT** BUY YOU (corrected 2026-07-27, measured against a
    real PostgreSQL). This comment used to argue that ``FOR SHARE`` is what makes the
    check sound, because "InnoDB serves locking reads from the LATEST committed
    version". That is an InnoDB property, and this project does not support MySQL. On
    PostgreSQL a locking read under a PINNED snapshot (REPEATABLE READ / SERIALIZABLE)
    is served from the TRANSACTION SNAPSHOT like any other read: measured, ``FOR SHARE``
    returned ``[]`` for a row committed after the snapshot, and ``log_gap`` returned
    ``None`` -- blind to exactly the row it exists to find.

    So the real guarantee is upstream: ``assert_read_isolation`` admits READ COMMITTED
    and nothing else, and under READ COMMITTED every statement -- locking or not -- sees
    the newest commit. The gap check is sound BECAUSE of that gate, not because of the
    lock hint. Weakening ``SAFE_ISOLATION_LEVELS`` therefore silently disarms this
    function too; the two must be read together."""
    # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-5;
    # ``tests/test_postgres_ha.py::test_log_gap_locking_read_surfaces_a_snapshot_hidden_row``.
    if head_id - after_id == len(applied_ids):
        return None
    stmt = (select(TupleLog.id)
            .where(TupleLog.store_id == store_id)
            .where(col(TupleLog.id) > after_id)
            .where(col(TupleLog.id) <= head_id)
            .order_by(col(TupleLog.id))
            .with_for_update(read=True))
    seen = set(applied_ids)
    for row_id in session.exec(stmt).all():
        if row_id not in seen:
            return row_id
    return None


def log_watermark(session: Session, store_id: str) -> int:
    """Highest log id for the store (0 if empty) -- the cursor/token domain."""
    row = session.exec(
        select(TupleLog.id)
        .where(TupleLog.store_id == store_id)
        .order_by(col(TupleLog.id).desc())
        .limit(1)
    ).first()
    return row or 0


def log_rows(session: Session, store_id: str, after_id: int = 0,
             limit: int | None = None) -> list[Any]:
    """Log rows with id > after_id, in cursor order (optionally capped for batching).
    Plain rows with the names of ``TupleLog``, not ORM objects: a long tail would leave the
    session's identity map large for good (TK-400)."""
    stmt = (select(*(getattr(TupleLog, c.key) for c in _LOG_COLUMNS))
            .where(TupleLog.store_id == store_id)
            .where(col(TupleLog.id) > after_id)
            .order_by(col(TupleLog.id)))
    if limit is not None:
        stmt = stmt.limit(limit)
    return list(session.exec(stmt).all())


def validate_token(at_least) -> None:
    """``at_least`` is ``None`` or a freshness token: a non-negative ``int`` (a ``bool``
    is refused although it is an ``int``)."""
    # TK123 item 11: a str/float/bool token used to reach a SQL comparison or a silent
    # ``<`` and either crash deep in the read path or be accepted as 0/1.
    if at_least is None:
        return
    if type(at_least) is bool or not isinstance(at_least, int):
        raise TypeError(f'at_least must be None or an int token returned by a write, '
                        f'got {at_least!r}')
    if at_least < 0:
        raise ValueError(f'at_least must be >= 0, got {at_least}')


def refuse_foreign_token(session: Session, store_id: str, at_least: int | None) -> None:
    """Raise ``ForeignToken`` when the ``at_least`` token's log row belongs to another
    store. One primary-key lookup, run on EVERY tokened read before any freshness test:
    the freshness tests only compare ids, so without it a foreign token at or
    below this store's cursor was accepted silently. A token that names no visible row
    keeps the freshness path's behaviour (``token_diagnosis`` explains it there)."""
    if at_least is None:
        return
    owner = session.exec(select(TupleLog.store_id).where(TupleLog.id == at_least)).first()
    if owner is None or owner == store_id:
        return
    # The message LEADS with the cause and gives no refresh/catch_up/retry advice: none
    # of those can help (B5 in docs/tk151-repros-2026-10-20/README.md).
    err = ForeignToken(
        f'Token {at_least} was returned by a write to store {owner!r}, not '
        f'{store_id!r}: tokens are per-store, so pass this store a token returned by '
        f'one of its own writes.')
    err.token, err.issued_by, err.store_id = at_least, owner, store_id
    raise err


def token_diagnosis(session: Session, store_id: str, token: int) -> str:
    """Why a freshness token cannot be satisfied, when the log says more than "not
    yet": the token is past the newest log id this session can see. Empty string
    otherwise. A token that belongs to ANOTHER store raises ``ForeignToken`` instead.
    Called on the refusal path only.

    It never says "never issued": a session pinned on an older snapshot (a SQLite WAL
    reader, say) legitimately cannot see a token another session just got."""
    from sqlalchemy import func
    # TK166 review: every tokened read already ran refuse_foreign_token, but under
    # PostgreSQL READ COMMITTED each statement takes a fresh snapshot, so a foreign row
    # invisible then may be visible now. Raise ForeignToken (cause first, no retry
    # advice) instead of appending the cause to a retry message.
    refuse_foreign_token(session, store_id, token)
    head = session.exec(select(func.max(TupleLog.id))).one() or 0
    if token > head:
        return (f' Token {token} is past the newest log id this session can see '
                f'({head}): it was not issued yet, or it was committed after this '
                f"session's read snapshot began; refresh() and retry.")
    return ''


def _require_clean_session(session: Session, surface: str) -> None:
    """Refuse a ``Session`` that carries pending ORM changes.

    ``Store`` (open, every write, ``refresh``), ``build_index`` and ``rebuild_index``
    own their transaction: they commit on success and roll back on failure, so a
    caller's pending rows would be committed with them, or silently discarded.

    It sees ORM-pending objects only (``session.new`` / ``dirty`` / ``deleted``). A
    statement the caller already executed in the open transaction (``session.execute``
    of raw SQL, or a flushed object) is invisible to it."""
    # TK123 item 10: Store did not check at all, so a caller's pending row rode along
    # into the store's commit (or was dropped by its rollback).
    require_session(surface, session)  # TK179 G5: a non-Session was an AttributeError
    if session.new or session.dirty or session.deleted:
        raise ValueError(
            f'{surface} owns the transaction (commit on success, rollback on '
            f'failure): call it on a clean session, not one with pending changes '
            f'(commit or roll back your own changes first)')


#: ``(root, savepoint)`` transaction a lock was taken in.
LockMemo = tuple[SessionTransaction | None, SessionTransaction | None]


def lock_source(session: Session, store_id: str, held: LockMemo | None = None) -> LockMemo:
    """Serialize the writers of this store until the transaction ends. Returns the memo: pass
    the last one back as ``held``, and a lock this transaction still has is not asked for again.

    A write is a check-then-act: duplicate detection, remove-existence and cycle parity are
    only sound if no other instance can commit between the catch-up and this write's commit.
    The lock is on the store's ``SchemaRecord`` row (every ``TupleSource`` store has one), so
    writers of different stores do not wait for each other.

    LOCK ORDER: this lock first, then any other of the store (the graph index's ``IndexStore``
    row, taken inside ``advance_index``; the bitmap view's row). One order everywhere, so no
    deadlock. A row that is being INSERTED is a lock too, on its key: whoever makes a graph
    index takes this lock, then makes the ``IndexCursor`` row, then the ``IndexStore`` row.

    On PostgreSQL the row lock blocks other writers of the store. On SQLite, where
    ``with_for_update()`` renders to nothing, a no-op UPDATE of the same row takes the
    database's write lock and puts the validating SELECTs that follow in one transaction with
    the log append.

    The memo is the ``(root, savepoint)`` pair of transaction OBJECTS. A retry has a new root,
    so it takes the lock again. A savepoint is part of the key because ``get_transaction()``
    returns the root inside ``begin_nested()`` too, while PostgreSQL releases a lock when the
    savepoint it was taken in is rolled back."""
    # Provenance: ZT-P1-4 (SQLite), ZT-P1-7 (savepoints), perf P12a (the memo); against a live
    # server, tests/test_postgres_ha.py
    # ``::test_for_update_source_lock_really_blocks_a_second_writer`` and
    # ``::test_lock_ordering_source_lock_is_held_before_the_store_lock``.
    txn = session.get_transaction()
    if txn is not None and held == (txn, session.get_nested_transaction()):
        assert held is not None
        return held
    take_row_write_lock(
        session,
        select(SchemaRecord).where(SchemaRecord.store_id == store_id).with_for_update(),
        # no-op UPDATE (SQLite arm): the store's schema row is write-once, so
        # re-writing ``created_at`` with its own value changes nothing; the point
        # is the RESERVED lock the statement takes. (``schema_text`` is deliberately
        # not the column touched -- no need to rewrite a large value per write.)
        update(SchemaRecord).where(col(SchemaRecord.store_id) == store_id)
        .values(created_at=SchemaRecord.created_at),
    )
    # Read AFTER the select, which may itself have begun the transaction.
    return session.get_transaction(), session.get_nested_transaction()


class TupleSource:
    """Source-of-truth writes for one tuple store (the Zanzibar half)."""

    @own_autoflush(stages=False)
    def __init__(self, session: Session, store_id: str, *, ops: SetOps = DEFAULT_SETOPS,
                 ruleset=None):
        # The isolation gate belongs HERE, not only in Store (added
        # 2026-07-27). ``TupleSource`` is exported from ``src/zanzibar/store/__init__``
        # and is a complete write path -- lock, catch up, validate, append -- so a
        # caller using it directly used to get no isolation check at all, and every
        # mechanism ZT-P1-5 added (contiguous watermark advance, ``log_gap``, the
        # freshness tokens) silently ran on a pinned snapshot. The reproduced
        # SERIALIZABLE escalation ran entirely through this constructor, never
        # touching ``Store``. Cheap and idempotent: a no-op on SQLite, and
        # ``Store`` calling it too costs one extra dialect check.
        validate_store_id(store_id)  # TK127 follow-up: before any statement
        require_session('TupleSource', session)     # TK179: before any statement
        require_setops(ops)
        require_instance('TupleSource', 'ruleset', ruleset, RuleSet, optional=True,
                         what='None or the RuleSet compiled from this schema')
        assert_read_isolation(session)
        self.session = session
        self.store_id = store_id
        # the set engine is the online evaluator AND the admission validator
        # (restrictions + wildcard gating + cycle parity with the graph backend).
        # Its state is IN-MEMORY, rebuilt from RelationTuple: it is only as fresh as its
        # last catch-up/rebuild plus this instance's own writes. evaluator_watermark
        # tracks exactly that ("the evaluator reflects the log through here"), so
        # freshness-token fallbacks can catch up O(delta) on demand
        # (``catch_up_evaluator``) instead of trusting a stale cache.
        # ``ruleset`` skips recompiling a schema the caller already compiled.
        #
        # The watermark read and the rebuild must be ATOMIC with respect to other
        # instances' commits -- see ``_consistent_rebuild``. Attempt 1 constructs the
        # engine (``SetEngine.__init__`` rebuilds); any retry re-runs ``rebuild()`` on
        # the engine we already have, which is the same replay for a fraction of the
        # setup cost (no reparse, no recompile).
        self._engine: SetEngine | None = None
        #: Attempts the last ``_consistent_rebuild`` needed (1 = uncontended;
        #: SNAPSHOT_ATTEMPTS + 1 = it had to take the lock). Observable so a test can
        #: assert the race was really constructed, and so an operator can see
        #: open-time contention rather than infer it.
        self.snapshot_attempts = 0

        def _open_or_rebuild() -> None:
            if self._engine is None:
                self._engine = open_set_engine(session, store_id, ops=ops,
                                               ruleset=ruleset)
            else:
                self._engine.rebuild()

        try:
            self.evaluator_watermark = self._consistent_rebuild(_open_or_rebuild)
        except StoreNotFound:
            # TK123 item 12: release whatever the open took (a FOR SHARE row lock on
            # PostgreSQL) before reporting that the store does not exist.
            session.rollback()
            raise
        # ZT-P1-8a: from here on this engine is LOG-GOVERNED -- direct
        # ``add_tuple``/``remove_tuple`` on it are refused, because they would mutate
        # the source of truth with no ``TupleLog`` row and nothing downstream (index
        # cursor, replica tailers, ``at_least`` tokens, ``lag()``) would ever notice.
        # ``add``/``remove`` below go through the ``_*_direct`` bodies instead, and
        # append the log row themselves.
        self.engine.log_governed = True
        # The row flushed by the most recent ``_append``, until ``pop_pending_rows``
        # drains it (perf P12b). Under the sync schedule the caller drains this
        # immediately after each write and hands it to ``advance_index`` as a
        # log-read hint, so it never spans a transaction boundary. The duplicate-add
        # path appends nothing (natural empty hint). A single slot, not a list: one
        # write appends exactly one row, and overwriting keeps the buffer bounded
        # even for a direct ``TupleSource`` user that never pops.
        self._pending_row: TupleLog | None = None
        # Transaction-scoped lock memo (mirrors ReachabilityIndex._lock_store, P12a):
        # the SessionTransaction under which _lock_source last took the SchemaRecord row
        # lock. Object identity, not a boolean, so the memo can never match into a
        # retried transaction. Deliberately NOT set by ``_lock_source_shared``: a
        # FOR SHARE lock does not satisfy a later ``_lock_source``, which needs
        # FOR UPDATE.
        self._locked_txn: LockMemo | None = None
        # TK158 / TK-341: whether a rollback has taken the most recent ``add`` / ``remove``
        # back out of the engine, for ``undo_last_admission``.
        self._last_write_undone = False
        # TK-390: the newest log row read into the engine, and the transaction it was read in,
        # until that row is known to be committed. See ``_drop_undone_tail``.
        self._tail: tuple[LockMemo, tuple[Any, ...]] | None = None
        # TK-390: ``add`` / ``remove`` has changed the engine and not yet moved the watermark.
        self._mid_write = False
        # Weak: the engine must not keep its source alive.
        self.engine._owner = ref(self)
        self._watch_newest()                    # the load read what this session has pending

    def _on_writes_undone(self, watermark: int) -> None:
        """The engine has taken this instance's rolled-back writes out of memory:
        ``watermark`` is the evaluator watermark from just before the first of them.

        Restoring it is sound: ``catch_up_evaluator`` had reached it under the store's
        writer lock, so every row at or below it is committed and applied, and rows other
        writers commit after the rollback sit above it and are tailed by the next
        catch-up."""
        self.evaluator_watermark = watermark
        self._pending_row = None
        self._last_write_undone = True

    def _on_state_lost(self) -> None:
        """The engine dropped its in-memory state: it reflects no log row, so no token may be
        satisfied from it, nor a log id the database issues again be taken for one applied."""
        self.evaluator_watermark = 0
        self._pending_row = None                # it was rolled back: never hand it to the index
        self._last_write_undone = False         # ``undo_last_admission`` must rebuild

    def _drop_undone_tail(self) -> None:
        """Rebuild the engine if a row it tailed was rolled back since.

        Another ``TupleSource`` on this session may write, be tailed here, and be rolled back:
        its row would stay in memory, answer checks, and make a retried write a "duplicate"
        that stores nothing. Uncommitted rows are the newest of the store's log (their writer
        holds its lock), so the newest row tailed stands for all. One lookup by primary key,
        only after rows were tailed and the transaction or savepoint has changed since."""
        if self._tail is None:
            return
        (root, savepoint), row = self._tail
        now = self.session.get_transaction(), self.session.get_nested_transaction()
        if now[0] is not None and now == (root, savepoint):
            return
        if self._stored_log_row(row[0]) != row:
            self.refresh_evaluator()                    # sets ``_tail`` anew
        elif now[0] is root or self._in_a_connections_transaction():
            self._tail = now, row                       # it can still be rolled back: watch on
        else:
            self._tail = None                           # it outlived its transaction: committed

    @contextmanager
    def _no_transaction_left(self, reads: bool) -> Iterator[None]:
        """For a bare check on a session with no transaction open: if it ``reads``, it leaves
        none open (TK-390). The transaction is closed, not committed or rolled back: nothing
        is written, no commit listener runs, and a session with a change pending already has
        a transaction, so there is nothing of the caller's to lose."""
        if not reads or self.session.in_transaction():
            yield
            return
        # Then ending ours would roll it back.
        theirs = self._shared_connection_is_busy() or (
            self.session.join_transaction_mode == 'control_fully'
            and self._in_a_connections_transaction())
        txn = self.session.begin()
        try:
            yield
        finally:
            if not theirs:
                txn.close()

    def _shared_connection_is_busy(self) -> bool:
        """These two pools lend one connection to several sessions (SQLite in memory). Whether
        it is in a database transaction now, before ours begins: then it is another's."""
        pool = self._log_bind().engine.pool     # ``engine``: the bind may be a ``Connection``
        if isinstance(pool, StaticPool):        # its ``connect`` would roll back on return
            return bool(in_database_transaction(pool.connection.dbapi_connection))
        if isinstance(pool, SingletonThreadPool):   # counted: a return while lent does nothing
            lent = pool.connect()
            try:
                return bool(in_database_transaction(lent.dbapi_connection))
            finally:
                lent.close()
        return False

    def _in_a_connections_transaction(self) -> bool:
        # A session bound to a ``Connection``: its commit may leave the caller's still open.
        bind = self._log_bind()
        return isinstance(bind, Connection) and bind.in_transaction()

    def _log_bind(self) -> Any:
        return self.session.get_bind(TupleLog)  # a session can have a bind per table

    def _watch_newest(self) -> None:
        """After a full load: note the row at the watermark, which the load may have read
        uncommitted (see ``_drop_undone_tail``)."""
        self._tail = None
        row = self._stored_log_row(self.evaluator_watermark)
        if row is not None:
            self._tail = ((self.session.get_transaction(),
                           self.session.get_nested_transaction()), row)

    def _stored_log_row(self, log_id: int) -> tuple[Any, ...] | None:
        # On the connection, so that nothing of the caller's is flushed. All of the row: SQLite
        # gives the id of a rolled-back row out again.
        found = self.session.connection(bind_arguments={'mapper': TupleLog}).execute(
            _sa_select(*_LOG_COLUMNS).where(_LOG_COLUMNS[0] == log_id)).first()
        return None if found is None else tuple(found)

    @property
    def engine(self) -> SetEngine:
        """The set engine, READ-ONLY.

        Kept as a public attribute because reads through it are legitimate and used
        (``check``/``expand``/``lookup`` against always-fresh in-memory state), but a
        property so it cannot be swapped for a different engine behind this instance's
        watermark bookkeeping. The write half of the hazard is closed on the engine
        itself: it is marked ``log_governed``, so ``engine.add_tuple(...)`` raises
        ``UnloggedWriteRefused`` rather than silently writing ``RelationTuple`` with no log
        row. Both halves are needed -- privacy alone would not have helped, since a
        rename cannot stop a caller that already holds the object."""
        # Provenance (moved out of the docstring, TK123 item 14): ZT-P1-8a.
        assert self._engine is not None
        return self._engine

    # ------------------------------------------------------------------ #
    # Opening / refreshing: (watermark, rebuild) has to be ONE atomic pair
    # ------------------------------------------------------------------ #

    def _lock_source_shared(self) -> None:
        """Block writers on this store for the rest of the transaction WITHOUT
        becoming one -- the terminating fallback of ``_consistent_rebuild``.

        A SHARED (``FOR SHARE``) lock on the same ``SchemaRecord`` row ``_lock_source``
        takes exclusively. That is exactly the mutual exclusion an OPENER needs and no
        more: writers acquire ``FOR UPDATE`` and so block on us, while other openers
        (also shared) proceed concurrently. Taking the writers' exclusive lock here
        would be wrong twice over -- a read-only replica opening an instance is not a
        writer, and it would serialize every concurrent open on a busy store behind
        one another for no benefit.

        On SQLite ``take_row_write_lock`` ignores the SELECT arm and issues the no-op
        UPDATE instead, i.e. the SQLite fallback IS exclusive. That asymmetry is
        accepted rather than papered over: SQLite has one database-level write lock and
        no shared-row concept, the fallback is only reached after
        ``SNAPSHOT_ATTEMPTS`` failures, and SQLite's single-writer model makes reaching
        it very unlikely in the first place.

        DEADLOCK NOTE: this instance may later upgrade to ``FOR UPDATE`` on its first
        write, and two instances that both fell back and then both wrote could
        deadlock on the upgrade. PostgreSQL detects that and aborts one with a
        retryable error; the alternative (take the exclusive lock up front) trades a
        rare, detected, retryable abort for guaranteed serialization of every
        contended open, which is the worse deal."""
        take_row_write_lock(
            self.session,
            select(SchemaRecord).where(SchemaRecord.store_id == self.store_id)
            .with_for_update(read=True),
            # SQLite arm: same no-op UPDATE ``_lock_source`` uses (the store's schema
            # row is write-once, so re-writing ``created_at`` with its own value
            # changes nothing; the point is the RESERVED lock).
            update(SchemaRecord).where(col(SchemaRecord.store_id) == self.store_id)
            .values(created_at=SchemaRecord.created_at),
        )

    def _consistent_rebuild(self, rebuild) -> int:
        """Rebuild the in-memory evaluator and return a watermark that is TRUE of the
        state it just built. Returns the watermark; does not assign it.

        THE WINDOW (2026-07-27, found by the PostgreSQL leg). "Read the watermark, then
        rebuild from ``RelationTuple``" is two statements. Under SQLite-WAL both run in one
        pinned read snapshot, so the pair is atomic by accident. At PostgreSQL READ
        COMMITTED -- the ONLY level ``assert_read_isolation`` admits, precisely because
        every statement must re-snapshot -- a write committed BETWEEN them lands in the
        rebuild but not in the watermark. The instance is then born with its evaluator
        AHEAD of its own watermark, and the next ``catch_up_evaluator()`` replays that
        row into ``apply_logged``, whose strict-replay guard raises ``RuntimeError``
        ("log ADD of an already-present tuple ... watermark corruption") -- permanently,
        for every later write on that instance, since ``add``/``remove`` catch up first.

        WHY NOT JUST READ THE WATERMARK AFTER THE REBUILD. Because that swaps a loud
        failure for a silent one: rows committed in the gap would be counted as applied
        while the rebuild never saw them, and the ``at_least`` machinery would then
        certify stale answers off a watermark that is a lie. The ordering is not the
        bug; the non-atomicity is.

        THE FIX -- optimistic, then pessimistic. Read ``wm1``, rebuild, read ``wm2``.
        ``log_watermark`` is the store's max log id, and a commit changes it iff it
        appended a log row (a duplicate add appends nothing AND changes no tuple), so
        ``wm2 == wm1`` proves no commit landed across the rebuild and the pair is
        consistent. Otherwise retry: a retry is one more rebuild, and it starts from a
        watermark that already covers everything the previous rebuild could have seen.
        After ``SNAPSHOT_ATTEMPTS`` losses -- possible under a sustained write stream,
        which is exactly when spinning is worst -- take the shared source lock so
        writers stop, and do the pair once under it. That terminates.

        NOTE the retry can fire spuriously (a commit landing between the rebuild and
        ``wm2`` is harmless -- the rebuild simply predates it). Costing a rebuild to
        avoid distinguishing them is the right trade: false retries are cheap and the
        alternative is another window to reason about.

        Both openers use this: ``__init__`` and ``refresh_evaluator`` had the identical
        shape, and ``refresh_evaluator`` sits on ``Store._write``'s error
        path -- so the constructor race could also be entered by any failed write."""
        for attempt in range(1, SNAPSHOT_ATTEMPTS + 1):
            wm = log_watermark(self.session, self.store_id)
            rebuild()
            self.snapshot_attempts = attempt
            if log_watermark(self.session, self.store_id) == wm:
                return wm
        self._lock_source_shared()
        wm = log_watermark(self.session, self.store_id)
        rebuild()
        self.snapshot_attempts = SNAPSHOT_ATTEMPTS + 1
        return wm

    # ------------------------------------------------------------------ #
    # Writes (lock -> catch up -> validate -> RelationTuple -> log append; one txn)
    # ------------------------------------------------------------------ #

    def _lock_source(self) -> None:
        """``lock_source`` on this store, with this instance's memo."""
        self._locked_txn = lock_source(self.session, self.store_id, self._locked_txn)

    @overload
    def add(self, user: str, relation: str, object: str) -> int: ...
    @overload
    def add(self, subject_predicate: str, subject_type: str, subject_name: str,
            relation: str, object_type: str, object_name: str) -> int: ...

    @own_autoflush(lambda self: self.session)
    def add(self, *args, **kwargs) -> int:
        """Add a raw tuple; returns the freshness token (log id).

        Two call forms, as on ``Store.add_tuple``: ``add("user:alice", "viewer",
        "doc:d1")`` (OpenFGA ``user, relation, object``) or ``add("...", "user",
        "alice", "viewer", "doc", "d1")`` (``subject_predicate, subject_type,
        subject_name, relation, object_type, object_name``).

        Idempotent on duplicates (raw tuples are a set): no state change, no log
        row, current watermark returned."""
        (subject_predicate, s_type, s_name,
         relation, o_type, o_name) = tuple_args('add', args, kwargs)
        reject_ellipsis_predicate(subject_predicate, 'add', write=True)  # TK123 item 9
        # The multi-instance critical section: lock, then catch the evaluator up to
        # the committed head (under the lock no new commit can appear), so admission
        # below validates against CURRENT store state and the log append lands
        # inside the critical section (log ids commit in id order per store).
        # Catch-up never re-applies this session's own flushed-but-uncommitted
        # rows: their ids are already <= evaluator_watermark (advanced via
        # ``_advance_watermark`` below). Rows it DOES apply were committed by other
        # writers, so a later rollback of this transaction, which undoes only this
        # instance's own writes, leaves the evaluator truthful.
        self._lock_source()
        self.catch_up_evaluator()
        s_pred = subject_predicate
        # ``_add_tuple_direct``, not ``add_tuple``: this instance marked the engine
        # log-governed, so the public method now refuses (ZT-P1-8a). WE are the
        # sanctioned writer -- the ``_append`` two lines down is the log row that
        # earns the bypass, in this same transaction.
        self._last_write_undone = False
        self._mid_write = True
        try:
            if not self.engine._add_tuple_direct(s_pred, s_type, s_name,
                                                 relation, o_type, o_name,
                                                 mark=self.evaluator_watermark):
                # duplicate: idempotent no-op, no log row; the current watermark
                # trivially satisfies the token contract
                return log_watermark(self.session, self.store_id)
            token = self._append('ADD', s_pred, s_type, s_name, relation, o_type, o_name)
            self._advance_watermark(token)
        finally:
            self._mid_write = False
        return token

    @overload
    def remove(self, user: str, relation: str, object: str) -> int: ...
    @overload
    def remove(self, subject_predicate: str, subject_type: str, subject_name: str,
               relation: str, object_type: str, object_name: str) -> int: ...

    @own_autoflush(lambda self: self.session)
    def remove(self, *args, **kwargs) -> int:
        """Remove a raw tuple; returns the freshness token (log id). Same two call
        forms as ``add``. Raises ``AdmissionRejected`` (a ``ValueError``; logs nothing)
        if the tuple is not present."""
        (subject_predicate, s_type, s_name,
         relation, o_type, o_name) = tuple_args('remove', args, kwargs)
        reject_ellipsis_predicate(subject_predicate, 'remove', write=True)  # TK123 item 9
        # Same multi-instance critical section as ``add`` (see there).
        self._lock_source()
        self.catch_up_evaluator()
        s_pred = subject_predicate
        # ``_remove_tuple_direct``: see the note in ``add`` (ZT-P1-8a).
        self._last_write_undone = False
        self._mid_write = True
        try:
            self.engine._remove_tuple_direct(s_pred, s_type, s_name,
                                             relation, o_type, o_name,
                                             mark=self.evaluator_watermark)
            token = self._append('REMOVE', s_pred, s_type, s_name, relation, o_type, o_name)
            self._advance_watermark(token)
        finally:
            self._mid_write = False
        return token

    def _advance_watermark(self, token: int) -> None:
        """Advance the evaluator watermark to this write's own token -- ASSIGNMENT, and
        only across a verified-contiguous stretch (ZT-P1-5).

        Was ``max(self.evaluator_watermark, token)``, which assumed the catch-up above
        had really tailed everything below ``token``. Under a pinned read snapshot it
        has not (see ``WatermarkGap``), and the jump then buries those rows forever
        while ``at_least`` keeps certifying the answers. The only row this instance
        applied in ``(watermark, token]`` is its OWN append, so any other committed row
        in that interval is a row about to be skipped -- refuse instead."""
        if token <= self.evaluator_watermark:
            # Cannot happen for a real append (log ids are monotone and the lock keeps
            # them in commit order), and if it somehow does, the watermark must not
            # move BACKWARDS -- keep the stronger claim.
            return
        gap = log_gap(self.session, self.store_id, self.evaluator_watermark,
                      token, (token,))
        if gap is not None:
            raise WatermarkGap(
                f'set engine watermark {self.evaluator_watermark} -> {token} would skip '
                f'committed log row {gap} for store {self.store_id!r}: this session\'s '
                f'read snapshot predates it, so the catch-up could not see it. Roll '
                f'back to start a fresh snapshot, call refresh() (Store) or '
                f'refresh_evaluator() (TupleSource), and retry.')
        self.evaluator_watermark = token

    def _append(self, op: str, s_pred: str, s_type: str, s_name: str,
                relation: str, o_type: str, o_name: str) -> int:
        row = TupleLog(store_id=self.store_id, op=op,
                         subject_predicate=s_pred, subject_type=s_type,
                         subject_name=s_name, relation=relation,
                         object_type=o_type, object_name=o_name)
        self.session.add(row)
        self.session.flush()            # autoincrement id now; still uncommitted
        assert row.id is not None
        # Stash the flushed row for the sync fast path (perf P12b): the caller drains
        # it via ``pop_pending_rows`` before the transaction ends.
        self._pending_row = row
        return row.id

    def pop_pending_rows(self) -> list[TupleLog]:
        """Internal: used by ``Store``'s sync write path. Return the log row(s) flushed
        since the last pop and reset the buffer.

        ``Store`` drains this right after a successful append, to apply exactly those
        rows to the index without reading them back; its failure paths drain and
        discard it, so no row survives into a later transaction."""
        # Provenance (moved out of the docstring, TK123 item 14): perf P12b.
        row, self._pending_row = self._pending_row, None
        return [] if row is None else [row]

    # ------------------------------------------------------------------ #
    # Reads (the always-fresh set engine)
    # ------------------------------------------------------------------ #

    @overload
    def check(self, user: str, relation: str, object: str, *,
              at_least: int | None = None) -> bool: ...
    @overload
    def check(self, subject_predicate: str, subject_type: str, subject_name: str,
              relation: str, object_type: str, object_name: str, *,
              at_least: int | None = None) -> bool: ...

    def check(self, *args, at_least: int | None = None, **kwargs) -> bool:
        """Evaluate a check against the set engine, in either call form
        (``check("user:alice", "viewer", "doc:d1")`` or six parts, as on
        ``Store.check``). ``at_least`` (``None`` or a non-negative ``int`` token)
        demands the set engine reflect the log through that token first (catch up
        O(delta) on demand; ``StaleRead`` if the token is not visible in this
        session's snapshot -- rollback/refresh and retry)."""
        q = tuple_args('check', args, kwargs)
        validate_token(at_least)
        self._reach(at_least)
        return self.engine.check(*q)

    def _reach(self, at_least: int | None) -> None:
        """Make the set engine fit to answer a check: no rolled-back row in it, and the log
        applied through ``at_least``."""
        # A tokened check leaves its transaction open: the caller's pinned snapshot (TK-315).
        with self._no_transaction_left(at_least is None and self._tail is not None):
            refuse_foreign_token(self.session, self.store_id, at_least)      # TK166
            if not self._mid_write:
                self._drop_undone_tail()
            if at_least is not None and self.evaluator_watermark < at_least:
                self.catch_up_evaluator()
                if self.evaluator_watermark < at_least:
                    raise StaleRead(
                        f'token {at_least} is not visible in this session snapshot '
                        f'(set engine at log id {self.evaluator_watermark}); rollback to '
                        f'start a fresh read transaction, call refresh_evaluator(), and retry.'
                        + token_diagnosis(self.session, self.store_id, at_least))

    def check_many(self, requests, *, at_least: int | None = None) -> list[bool]:
        """``[self.check(*r, at_least=at_least) for r in requests]`` with ONE token and one
        catch-up for the whole batch: every request is parsed (shape, arity, part types) before any is
        answered, so a malformed one raises first; an undeclared type or relation, and an
        ``Ellipsis`` subject predicate (``reject_ellipsis_predicate``), are refused per element
        by ``check`` as that request is reached, after the token step (a read has no side
        effect, and nothing is returned). The token is validated and refused as foreign once,
        the evaluator is caught up once."""
        qs = check_many_args('check_many', requests)
        validate_token(at_least)
        self._reach(at_least)
        return [self.engine.check(*q) for q in qs]

    def catch_up_evaluator(self, batch: int | None = None) -> int:
        """Tail committed log rows past the set engine's watermark into the in-memory
        set engine (``SetEngine.apply_logged`` per row, watermark advanced to each
        applied row's id); loops until the log read comes back empty. Returns the
        number of rows applied. O(delta) where ``refresh_evaluator`` is O(store) --
        the incremental refresh. ``batch`` caps rows per log query (``None`` = one
        drain query).

        Visibility: the rows tailed are this SESSION's read snapshot -- a long-lived
        read session must ``rollback()`` first to advance its snapshot. Gap-freedom
        relies on the per-store writer lock: every log append happens while it is held,
        so log ids commit in id order per store and ``id > watermark`` tailing never
        skips a row. A rollback of this instance's OWN uncommitted writes takes them out of
        the set engine and restores the watermark, so nothing is owed after it.
        Rows another ``TupleSource`` wrote on this same session and has not committed are
        tailed like any other; if they are then rolled back, the next call of this method (every
        write and every ``Store`` read of the set engine makes one) or of ``check`` rebuilds.

        ``apply_logged``'s ``RuntimeError`` propagates: a presence mismatch during
        trusted replay means the watermark is corrupt, and the loud failure is the
        point -- recovery is ``refresh_evaluator()``."""
        require_int('catch_up_evaluator', 'batch', batch, minimum=1, optional=True)  # TK179
        # Provenance (moved out of the docstring, TK123 item 14): blind-audit X2.
        total = 0
        # A session listener reading in the middle of this instance's own write: ``add`` has just
        # caught up, under the lock, and the one row past the watermark is in memory already.
        if self._mid_write:
            return total
        self._drop_undone_tail()
        while True:
            rows = log_rows(self.session, self.store_id,
                            self.evaluator_watermark, limit=batch)
            if not rows:
                return total
            # Before the first row is applied, so that an interrupt leaves it noted.
            self._tail = ((self.session.get_transaction(), self.session.get_nested_transaction()),
                          tuple(getattr(rows[-1], c.key) for c in _LOG_COLUMNS))
            for row in rows:
                assert row.id is not None
                try:
                    self.engine.apply_logged(
                        row.op, row.subject_predicate, row.subject_type,
                        row.subject_name, row.relation, row.object_type, row.object_name)
                    self.evaluator_watermark = row.id
                except Exception:
                    raise
                except BaseException:       # is the row in or not? (TK-347)
                    self.engine._changing = True
                    raise
            total += len(rows)

    def evaluator_lag(self) -> int:
        """Log rows the set engine has not yet applied (0 = fully caught up). A COUNT
        query -- never materializes rows (ids are globally monotonic across stores,
        so counting, not id-subtraction, is also what makes the number meaningful)."""
        from sqlalchemy import func
        return self.session.exec(
            select(func.count())
            .select_from(TupleLog)
            .where(TupleLog.store_id == self.store_id)
            .where(col(TupleLog.id) > self.evaluator_watermark)
        ).one()

    @own_autoflush(lambda self: self.session, stages=False)
    def undo_last_admission(self) -> None:
        """Make sure the write the most recent ``add`` / ``remove`` admitted is out of the
        in-memory set engine, after the caller has ROLLED BACK that write.

        The rollback itself already did that (``SetEngine`` journals its writes) and put
        the watermark back, at a cost independent of the store's size, so normally there
        is nothing left to do. If no such undo ran for that write (it was a duplicate add,
        or the transaction was not rolled back), this rebuilds with ``refresh_evaluator``
        instead of assuming."""
        # Provenance: TK158 (docs/tk158-cheap-fanout-refusal-2026-10-22.md, D2); TK-341
        # moved the undo itself into ``setengine/write_journal.py``.
        undone, self._last_write_undone = self._last_write_undone, False
        if not undone:
            self.refresh_evaluator()

    @own_autoflush(lambda self: self.session, stages=False)
    def refresh_evaluator(self) -> None:
        """Rebuild the in-memory set engine from the current RelationTuple snapshot and
        RESET its watermark to it. Not needed after rolling back your own write, and
        harmless there."""
        # Provenance (moved out of the docstring, TK169): the watermark/rebuild pair goes
        # through ``_consistent_rebuild`` (2026-07-27). It used to be a bare
        # read-then-rebuild, whose comment called reading the watermark first
        # "conservative: rows committed in between are included in the rebuild but not
        # claimed" -- that is precisely BACKWARDS. A row in the rebuild but not in the
        # watermark leaves the evaluator AHEAD of its watermark, and the next catch-up
        # replays it into ``apply_logged``'s strict guard and bricks the instance. Live
        # on PostgreSQL READ COMMITTED, and this method sits on ``Store._write``'s error
        # path, so any failed write could enter it.
        try:
            self.evaluator_watermark = self._consistent_rebuild(self.engine.rebuild)
            self._watch_newest()
        except Exception:
            raise
        except BaseException:               # rebuilt, but the watermark is the old one (TK-347)
            self.engine._changing = True
            raise

    def watermark(self) -> int:
        """The newest freshness token in this store's tuple log (0 for an empty log),
        as far as this session can see. The set engine's own position is
        ``evaluator_watermark``."""
        return log_watermark(self.session, self.store_id)
