"""The write journal: a rolled-back transaction takes the set engine's memory back with it.

A ``SetEngine`` write stages a ``RelationTuple`` row on the session AND changes the
engine's in-memory state. The database undoes the row on a rollback; nothing used to undo
the memory. A rolled-back write then stayed in memory, so the retried ``add_tuple``
answered "duplicate" and stored nothing: a retried BLOCK (the ``but not`` side) denied on
the live engine and ALLOWED on every engine opened from the rows.

How it works. Each engine keeps, in order, its own writes made in the open transaction,
each with the innermost ``SessionTransaction`` it was made in. When a transaction or
savepoint ends without having committed, the entries made inside it (or inside a savepoint
released into it) are undone newest first, in memory only. A root commit empties the
journal. The cost is one list append per write, and an undo costs only the writes it undoes.
No SQL, ever. If an undo itself fails, the rollback still completes, and the engine refuses
every read and write (``SetEngineStateLost``) until it is rebuilt from the rows.

"Ended without having committed" is the one signal used, because it is the one SQLAlchemy
gives for every way a transaction can die: ``rollback()``, ``close()`` / ``reset()`` /
``invalidate()`` on the session, ``close()`` on a savepoint, an outer rollback over an open
savepoint. ``after_soft_rollback`` fires for the first and the last only. ``after_commit``
fires on a savepoint RELEASE too, which must keep the entries: a later outer rollback still
undoes those writes. The exception is the ``sqlite3`` driver's default transaction mode: a
savepoint opened before any write there IS the database transaction, so its release commits
for good and an outer rollback undoes nothing. The driver says so (``in_transaction``), and
the entries are then dropped as committed.

A write on a connection in AUTOCOMMIT is durable once sent, and no rollback undoes it. It is
sent at once and not journaled. (``TupleSource`` and ``Store`` refuse such a connection.)

The bound. After a FAILED flush SQLAlchemy keeps the transaction open but unusable until
the caller rolls back, and the memory follows at that rollback, not before. A tuple removed
and added again, unflushed, in a savepoint that is then ``close()``d is both stored and
pending (its flush will fail as a duplicate), which the undo cannot represent: the engine
refuses until rebuilt. The journal
holds only what ITS engine wrote: a second engine that was opened, rebuilt or caught up on
the same session in the middle of the transaction read the uncommitted rows, and is not
told when they are rolled back (rebuild it). A row the caller EXPUNGES before it was flushed
(``session.expunge``, or ``close()`` once the ``SessionTransaction`` object itself was closed) is
never stored, and stays in memory: rebuild the engine. Nor does it see what happens to the
``Connection`` under the ``Session``: a rollback issued on it directly, or a session JOINED
to a transaction begun outside it (``Session(bind=connection)``). There, except with
``join_transaction_mode="control_fully"``, ``session.commit()`` commits nothing, yet it
empties the journal here; when the outer transaction is then rolled back (by its owner, or
by a later ``session.rollback()``), rebuild the engine.
"""
# Provenance: TK-341. The event orders are PROBED on SQLAlchemy 2.0.51 and 2.1.10 and
# re-asserted, scenario by scenario, by tests/test_tk341_rollback.py.
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, NamedTuple
from weakref import WeakSet, ref

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, SessionTransaction

from .models import RelationTuple

if TYPE_CHECKING:  # pragma: no cover
    from .engine import SetEngine

_log = logging.getLogger(__name__)

Septuple = tuple[str, str, str, str, str, str]

#: ``session.info`` key: the ``WeakSet`` of engines that journaled a write on this session.
#: Its presence also means the listeners are installed.
ENGINES_KEY = 'zanzibar_setengine_journals'
#: ``session.info`` key: the transaction whose ``after_commit`` just fired, until it ends.
_COMMITTED_KEY = 'zanzibar_setengine_committed'
#: ``session.info`` key: the driver connection of the open root transaction.
_RAW_KEY = 'zanzibar_setengine_driver_connection'


class JournalEntry(NamedTuple):
    """One write: ``op`` is ``'ADD'`` or ``'REMOVE'``; ``mark`` is the writer's own
    bookkeeping value from just before it (``TupleSource``: its watermark); ``row`` the row
    of an ADD, held weakly: only the session's hold on it matters (is it still pending)."""
    txn: SessionTransaction | None
    op: str
    septuple: Septuple
    mark: Any
    row: ref[RelationTuple] | None


def _innermost(session: Session) -> SessionTransaction | None:
    return session.get_nested_transaction() or session.get_transaction()


def _descends_from(txn: SessionTransaction | None, ancestor: SessionTransaction) -> bool:
    # An ended transaction keeps its ``parent``, so a released savepoint still descends
    # from the transaction it was released into.
    while txn is not None:
        if txn is ancestor:
            return True
        txn = txn.parent
    return False


def driver_connection(session: Session) -> Any:
    """The driver's own connection under ``session``, begun as SQLAlchemy would begin it (so
    an engine whose ``begin`` listener sends ``BEGIN`` has sent it)."""
    conn = session.connection(bind_arguments={'mapper': RelationTuple})
    return conn.connection.driver_connection


def in_database_transaction(raw: Any) -> bool | None:
    """Whether the database has a transaction open on driver connection ``raw``, as the
    driver itself tracks it (no round trip). ``None``: this driver does not say."""
    state = getattr(raw, 'in_transaction', None)                    # sqlite3, aiosqlite
    if isinstance(state, bool):
        return state
    status = getattr(getattr(raw, 'info', None), 'transaction_status', None)
    return None if status is None else int(status) != 0             # psycopg2 / 3: 0 = IDLE


def autocommits(raw: Any) -> bool:
    """Whether a write sent on ``raw`` now would commit by itself: autocommit is on and no
    transaction was begun explicitly (``isolation_level=None`` plus a ``BEGIN`` listener is
    a real transaction)."""
    if in_database_transaction(raw):
        return False
    # ``is True``: sqlite3's ``autocommit`` is -1 in its default mode, where its
    # ``isolation_level`` decides. Only there does ``None`` mean autocommit: psycopg2 has the
    # attribute too, and says ``None`` for "the server's default".
    return (getattr(raw, 'autocommit', False) is True
            or (hasattr(raw, 'in_transaction')
                and getattr(raw, 'isolation_level', '') is None))


def record_write(engine: 'SetEngine', op: str, septuple: Septuple, mark: Any,
                 row: RelationTuple | None = None) -> None:
    """Journal one write of ``engine``. Call it once the session holds the row change and
    BEFORE the in-memory change, so no in-memory change is ever unjournaled. ``row`` is the
    pending row of an ADD."""
    session = engine.session
    txn = _innermost(session)
    # ``session.add`` / ``session.delete`` begin the transaction, so there is one. An entry
    # without it could never be undone.
    assert txn is not None, 'set engine write outside a transaction'
    info = session.info
    engines = info.get(ENGINES_KEY)
    if engines is None:
        engines = info[ENGINES_KEY] = WeakSet()
        # insert=True: note the commit even if another after_commit listener raises.
        event.listen(session, 'after_commit', _after_commit, insert=True)
        event.listen(session, 'after_transaction_end', _after_transaction_end)
    raw = info.get(_RAW_KEY)
    if raw is None:
        raw = info[_RAW_KEY] = driver_connection(session)
    if not txn.nested and autocommits(raw):
        # Durable the moment it is sent, so no rollback may take it out of memory. (Inside a
        # savepoint it is not: the SAVEPOINT, sent at the latest with the row, is a
        # transaction.)
        session.flush()
        return
    engines.add(engine)
    engine._journal.append(JournalEntry(txn, op, septuple, mark,
                                        None if row is None else ref(row)))


def missed_the_end(engine: 'SetEngine') -> bool:
    """Whether ``engine`` holds writes of a root transaction that is over: an interrupt cut
    ``rollback()`` or ``commit()`` off before the hook below ran (TK-347)."""
    txn = engine._journal[-1].txn
    if txn is None:                             # pending, for the session's next transaction
        return False
    while txn.parent is not None:
        txn = txn.parent
    return txn is not engine.session.get_transaction()


def _after_commit(session: Session) -> None:
    session.info[_COMMITTED_KEY] = _innermost(session)


def _after_transaction_end(session: Session, transaction: SessionTransaction) -> None:
    info = session.info
    committed = info.get(_COMMITTED_KEY) is transaction
    if committed:
        del info[_COMMITTED_KEY]
    durable = committed and (transaction.parent is None
                             or in_database_transaction(info.get(_RAW_KEY)) is False)
    if transaction.parent is None:
        info.pop(_RAW_KEY, None)
    interrupt = None                                    # KeyboardInterrupt and the like
    for engine in list(info.get(ENGINES_KEY, ())):
        if durable:
            engine._journal.clear()
        elif not committed:
            if interrupt is not None:
                engine._discard_state()                 # leaves ``undo`` only its journal
            try:
                undo(engine, transaction)
            except BaseException as exc:
                # The memory is wrong now, so drop it. Raising an ordinary error here would
                # make ``session.rollback()`` raise, masking the one the caller is rolling
                # back for.
                engine._discard_state()
                if isinstance(exc, Exception):
                    _log.exception('set engine %r: undoing a rolled-back write failed; it '
                                   'refuses every use until it is rebuilt', engine.store_id)
                else:
                    interrupt = exc
    if interrupt is not None:
        raise interrupt


def undo(engine: 'SetEngine', transaction: SessionTransaction) -> None:
    """Take back, in memory, ``engine``'s writes made inside ``transaction``.

    Those entries are always the journal's TAIL: a write is journaled against the innermost
    open transaction, so nothing written after ``transaction`` began and before it ended
    lies outside it. The end of a ROOT transaction takes all of it. The inverse goes through
    ``SetEngine.apply_logged``, which raises on a tuple that is not where the write left it."""
    journal = engine._journal
    cut = len(journal)
    root = transaction.parent is None
    while cut and (root or _descends_from(journal[cut - 1].txn, transaction)):
        cut -= 1
    tail = journal[cut:]
    del journal[cut:]
    dead = []
    for entry in tail:
        row = None if entry.row is None else entry.row()
        if row is not None and inspect(row).pending:
            # ``close()`` on a ``SessionTransaction`` KEEPS a row that was not flushed yet,
            # and the enclosing transaction then writes it: the write now belongs to that
            # one, or (``None``) to the session's next root transaction.
            journal.append(entry._replace(txn=transaction.parent))
        else:
            dead.append(entry)
    if engine._state_lost:                      # nothing in memory to undo from
        return
    for entry in reversed(dead):
        engine.apply_logged('REMOVE' if entry.op == 'ADD' else 'ADD', *entry.septuple)
    # The mark from before the FIRST undone write.
    marks = [entry.mark for entry in dead if entry.mark is not None]
    owner = engine._owner()
    if marks and owner is not None:
        owner._on_writes_undone(marks[0])
