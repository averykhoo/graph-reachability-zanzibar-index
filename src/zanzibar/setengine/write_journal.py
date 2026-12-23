"""The write journal: a rolled-back transaction takes the set engine's memory back with it.

A ``SetEngine`` write stages a ``RelationTuple`` row on the session AND changes the
engine's in-memory state. The database undoes the row on a rollback; nothing used to undo
the memory. A rolled-back write then stayed in memory, so the retried ``add_tuple``
answered "duplicate" and stored nothing: a retried BLOCK (the ``but not`` side) denied on
the live engine and ALLOWED on every engine opened from the rows.

How it works. Each engine keeps, in order, its own writes made in the open transaction,
each with the innermost ``SessionTransaction`` it was made in. When a transaction or
savepoint ends without having committed, the entries made inside it (or inside a savepoint
released into it) are undone newest first, in memory only, through the engine's own
``_apply_add`` / ``_apply_remove``. A root commit empties the journal. The cost is one list
append per write, and an undo costs only the writes it undoes. No SQL, ever.

"Ended without having committed" is the one signal used, because it is the one SQLAlchemy
gives for every way a transaction can die: ``rollback()``, ``close()`` / ``reset()`` /
``invalidate()`` on the session, ``close()`` on a savepoint, an outer rollback over an open
savepoint. ``after_soft_rollback`` fires for the first and the last only. ``after_commit``
fires on a savepoint RELEASE too, which must keep the entries: a later outer rollback still
undoes those writes. The exception is the ``sqlite3`` driver's default transaction mode: a
savepoint opened before any write there IS the database transaction, so its release commits
for good and an outer rollback undoes nothing. The driver says so (``in_transaction``), and
the entries are then dropped as committed.

The bound. After a FAILED flush SQLAlchemy keeps the transaction open but unusable until
the caller rolls back, and the memory follows at that rollback, not before. The journal
holds only what ITS engine wrote: a second engine that was opened, rebuilt or caught up on
the same session in the middle of the transaction read the uncommitted rows, and is not
told when they are rolled back (rebuild it). Nor does it see a rollback issued on the raw
``Connection`` under the ``Session``.
"""
# Provenance: TK-341. The event orders are PROBED on SQLAlchemy 2.0.51 and 2.1.10 and
# re-asserted, scenario by scenario, by tests/test_tk341_rollback.py.
from __future__ import annotations

from typing import TYPE_CHECKING, Any, NamedTuple
from weakref import WeakSet

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

from .models import RelationTuple

if TYPE_CHECKING:  # pragma: no cover
    from .engine import SetEngine

#: ``session.info`` key: the ``WeakSet`` of engines that journaled a write on this session.
#: Its presence also means the listeners are installed.
ENGINES_KEY = 'zanzibar_setengine_journals'
#: ``session.info`` key: the transaction whose ``after_commit`` just fired, until it ends.
_COMMITTED_KEY = 'zanzibar_setengine_committed'
#: ``session.info`` key: the ``sqlite3`` connection behind a write made in a savepoint, until
#: the root transaction ends. Absent on every other database.
_SQLITE_KEY = 'zanzibar_setengine_sqlite'


class JournalEntry(NamedTuple):
    """One write: ``op`` is ``'ADD'`` or ``'REMOVE'``; ``mark`` is the writer's own
    bookkeeping value from just before it (``TupleSource``: its watermark)."""
    txn: SessionTransaction
    op: str
    septuple: tuple[str, str, str, str, str, str]
    mark: Any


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


def record_write(engine: 'SetEngine', op: str,
                 septuple: tuple[str, str, str, str, str, str], mark: Any) -> None:
    """Journal one write of ``engine``. Call it once the session holds the row change and
    BEFORE the in-memory change, so no in-memory change is ever unjournaled."""
    session = engine.session
    txn = _innermost(session)
    # ``session.add`` / ``session.delete`` begin the transaction, so there is one. An entry
    # without it could never be undone.
    assert txn is not None, 'set engine write outside a transaction'
    if txn.nested:
        # ``close()`` on a savepoint drops what was flushed in it and KEEPS what was still
        # pending, which the root then commits. Flushed, the row shares the savepoint's fate.
        session.flush()
        conn = session.connection(bind_arguments={'mapper': RelationTuple})
        if conn.dialect.name == 'sqlite':
            session.info[_SQLITE_KEY] = conn.connection.dbapi_connection
    engines = session.info.get(ENGINES_KEY)
    if engines is None:
        engines = session.info[ENGINES_KEY] = WeakSet()
        # insert=True: note the commit even if another after_commit listener raises.
        event.listen(session, 'after_commit', _after_commit, insert=True)
        event.listen(session, 'after_transaction_end', _after_transaction_end)
    engines.add(engine)
    engine._journal.append(JournalEntry(txn, op, septuple, mark))


def _after_commit(session: Session) -> None:
    session.info[_COMMITTED_KEY] = _innermost(session)


def _after_transaction_end(session: Session, transaction: SessionTransaction) -> None:
    info = session.info
    committed = info.get(_COMMITTED_KEY) is transaction
    if committed:
        del info[_COMMITTED_KEY]
    durable = committed and (transaction.parent is None
                             or not getattr(info.get(_SQLITE_KEY), 'in_transaction', True))
    if transaction.parent is None:
        info.pop(_SQLITE_KEY, None)
    for engine in list(info.get(ENGINES_KEY, ())):
        if not committed:
            undo(engine, transaction)
        elif durable:
            engine._journal.clear()


def undo(engine: 'SetEngine', transaction: SessionTransaction) -> None:
    """Take back, in memory, ``engine``'s writes made inside ``transaction``.

    Those entries are always the journal's TAIL: a write is journaled against the innermost
    open transaction, so nothing written after ``transaction`` began and before it ended
    lies outside it. Each touched tuple is put back to its state before the write (absent
    before an ADD, present before a REMOVE), whatever its state is now."""
    journal = engine._journal
    mark = None
    while journal and _descends_from(journal[-1].txn, transaction):
        entry = journal.pop()
        if entry.mark is not None:
            mark = entry.mark                   # ends as the EARLIEST undone write's
        present = engine._tuple_present(*entry.septuple)
        if entry.op == 'ADD' and present:
            engine._apply_remove(*entry.septuple)
        elif entry.op == 'REMOVE' and not present:
            engine._apply_add(*entry.septuple)
    if mark is not None and engine._on_undone is not None:
        engine._on_undone(mark)
