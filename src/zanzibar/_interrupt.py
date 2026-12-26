"""A write that did not finish is never committed half done.

An interrupt is an exception that is not an ``Exception``: ``KeyboardInterrupt``,
``SystemExit``, ``asyncio.CancelledError``, or what a signal handler raises. It can land
between any two rows a write stages, and code that catches ``Exception`` never sees it. The
rows then wait in the session's open transaction, and whoever commits next stores half a write.

How it works. A call that stages rows puts a ``Mark`` in ``session.info`` BEFORE its first row
and takes it out AFTER its last. While a mark stands, a ``before_commit`` listener refuses the
session's commit with ``InterruptedWrite``. So nothing has to run at the moment of the
interrupt for the half write to be safe: a second interrupt inside the cleanup changes nothing.
A mark dies with its transaction (rollback or close), and one made inside a savepoint with that
savepoint's rollback. The cost is a few dict operations per call. No SQL, ever.

An ordinary ``Exception`` is the other case. Out of most caller-owned calls it leaves no mark:
a caller may go on after a refusal, and must roll back after any other error, as always. A
refused edge of a raw graph index write stores no edge, but can leave the node rows it made
for it. Two
calls can raise one with work half done that running them again does not finish:
``DeltaProcessor`` (the residue bumps live only in memory) and ``advance_index`` (rows applied,
cursor not moved). Both run under ``refusing_after_a_change``: once something was changed, the
same refusal stands until a rollback. So it does after ``WildcardIndex.add_tuple`` refuses an
edge on size (``IndexResourceLimit``): the edge can be one of several that one tuple stands
for, and the others are already staged (TK-357).

Two kinds of caller:

* The transaction is the CALLER's (``TupleSource``, ``SetEngine``, the graph index classes,
  ``DeltaProcessor``, ``advance_index``, ``save_schema``): ``run_marked``, applied by
  ``own_autoflush``. After an interrupt every commit, and every further write through these, is
  refused until the caller rolls back.
* The transaction is OURS (``Store``, ``build_index``, ``rebuild_index``): ``run_owned``.
  ``commit_owned`` declares the write whole just before its commit. An interrupt rolls back at
  once; if that is cut off too, the next such call on the session finds the mark and does it
  first (``settle``). A ``Store`` also remembers the mark itself, and reads the truth back from
  the database before it answers anything (``Store._recover``).

The bound. It sees ``Session.commit()`` only, not a commit issued on the ``Connection``: on a
session joined to a transaction begun outside it, roll THAT back after an interrupt. An
interrupt inside the caller's OWN ``session.commit()`` can come after the database committed
and before SQLAlchemy noted it; ``session.rollback()`` then reports a rollback that did not
happen, and the memory of a ``SetEngine`` follows it: rebuild it (a ``TupleSource`` reads the
write back from the log at its next write or tokened read). A SECOND interrupt, while the first
one unwinds, can also
skip the ``finally`` that closes a per-batch cache of the graph index classes: a ``Store``
resets them, someone who drives those classes by hand must make new ones.
"""
# TK-347; census and decision: docs/tk347-interrupted-write-2026-12-23.md.
# TK-357 (ordinary exceptions): docs/tk357-cut-cascade-2026-12-26.md.
from __future__ import annotations

import gc
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

from zanzibar.schema.errors import InterruptedWrite

#: ``session.info`` key: the ``Mark`` of the write under way, or of one that was cut off.
MARK_KEY = 'zanzibar_write_mark'
#: ``session.info`` key: the listeners are installed.
_INSTALLED_KEY = 'zanzibar_write_guard'
#: ``session.info`` key: an interrupted transaction was abandoned since the last ``settle``.
_ABANDONED_KEY = 'zanzibar_write_abandoned'


class Mark:
    """One write under way. ``root`` / ``innermost`` are the transactions it began in (None
    until the session begins one); an ``owned`` one moves on to the next root transaction.
    ``broken``: the call is over and did not finish. ``complete``: every row is staged, so its
    own commit may pass."""
    __slots__ = ('name', 'owned', 'root', 'innermost', 'broken', 'complete')

    def __init__(self, name: str, owned: bool, session: Session):
        self.name = name
        self.owned = owned
        self.root: SessionTransaction | None = session.get_transaction()
        self.innermost = session.get_nested_transaction() or self.root
        self.broken = False
        self.complete = False


def _install(session: Session) -> None:
    # insert=True: before the paranoia guard's before_commit, which flushes.
    event.listen(session, 'before_commit', _before_commit, insert=True)
    event.listen(session, 'after_transaction_create', _after_transaction_create)
    event.listen(session, 'after_soft_rollback', _after_soft_rollback)
    session.info[_INSTALLED_KEY] = True         # last: a second copy of a listener is harmless


def _after_transaction_create(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        mark = session.info.get(MARK_KEY)
        if mark is not None and not mark.broken and (mark.owned or mark.root is None):
            mark.root = mark.innermost = transaction
            mark.complete = False


def _after_soft_rollback(session: Session, previous: SessionTransaction) -> None:
    # A savepoint rollback takes a mark made inside it along; ``standing`` sees to the root.
    mark = session.info.get(MARK_KEY)
    txn = mark.innermost if mark is not None and mark.innermost is not mark.root else None
    while txn is not None:
        if txn is previous:
            del session.info[MARK_KEY]
            return
        txn = txn.parent


def _before_commit(session: Session) -> None:
    if session.in_nested_transaction():             # a savepoint release commits nothing
        return
    mark = standing(session)
    if mark is not None and not mark.complete:
        raise InterruptedWrite(mark.name)


def standing(session: Session) -> Mark | None:
    """The mark on ``session``, unless the transaction it was made in is over."""
    mark = session.info.get(MARK_KEY)
    if mark is None:
        return None
    # Asked, not told by an event: an interrupt inside ``rollback()`` can skip the event. Cut off
    # before any transaction began, there is nothing to roll back and nothing staged.
    txn = session.get_transaction()
    if mark.broken:
        over = txn is None or txn is not mark.root
    else:
        over = not mark.owned and mark.root is not None and txn is not mark.root
    if over:
        session.info.pop(MARK_KEY, None)
        return None
    return mark


def _put(session: Session, mark: Mark) -> None:
    if _INSTALLED_KEY not in session.info:
        _install(session)
    session.info[MARK_KEY] = mark


def _end(session: Session, mark: Mark) -> None:
    if session.info.get(MARK_KEY) is mark:
        del session.info[MARK_KEY]


def _hidden_interrupt(exc: BaseException | None,
                      handling: BaseException | None) -> BaseException | None:
    """The interrupt that ``exc`` replaced on its way out: cut off inside a flush, SQLAlchemy
    can raise its own ``ResourceClosedError`` from the cleanup. ``handling`` is what the caller
    was handling already, which is not ours to raise."""
    seen: list[BaseException] = []
    while exc is not None and exc is not handling and not any(exc is s for s in seen):
        if not isinstance(exc, Exception):
            return exc
        seen.append(exc)
        exc = exc.__context__
    return None


def run_marked(session: Session, name: str, fn: Callable[..., Any],
               args: tuple, kwargs: dict) -> Any:
    """Call ``fn`` under a mark. The caller owns the transaction."""
    outer = standing(session) if MARK_KEY in session.info else None
    if outer is not None:
        if outer.broken:
            raise InterruptedWrite(outer.name)
        return fn(*args, **kwargs)                  # part of a larger write
    mark = Mark(name, False, session)
    _put(session, mark)
    handling = sys.exc_info()[1]
    try:
        result = fn(*args, **kwargs)
    except Exception as exc:
        hidden = _hidden_interrupt(exc, handling)
        if hidden is not None:
            mark.broken = True
            raise hidden from None
        if not mark.broken:                         # ``poison`` leaves it standing
            _end(session, mark)
        raise
    except BaseException:
        mark.broken = True
        raise
    _end(session, mark)
    return result


def poison(session: Session, name: str) -> None:
    """From now on ``session``'s commit is refused, until it is rolled back: rows of a write
    that was given up may be in its transaction."""
    mark = standing(session)
    if mark is None:
        mark = Mark(name, False, session)
        _put(session, mark)
    mark.broken = True


def poison_unless_owned(session: Session, name: str) -> None:
    """``poison``, except in a transaction we own: its owner rolls it back."""
    mark = standing(session)
    if mark is None or not mark.owned:
        poison(session, name)


@contextmanager
def refusing_after_a_change(session: Session, name: str,
                            changed: Callable[[], bool]) -> Iterator[None]:
    """``poison_unless_owned`` if the block raises and ``changed()`` says work was staged or
    memory dropped."""
    try:
        yield
    except BaseException:
        if changed():
            poison_unless_owned(session, name)
        raise


def run_owned(session: Session, name: str, fn: Callable[..., Any], args: tuple, kwargs: dict,
              keep: Callable[[Mark], None] | None = None) -> Any:
    """Call ``fn``, which commits (through ``commit_owned``) or rolls back by itself, under a
    mark. ``keep`` is given the mark before anything is staged."""
    settle(session)
    mark = Mark(name, True, session)
    if keep is not None:
        keep(mark)
    _put(session, mark)
    handling = sys.exc_info()[1]
    try:
        result = fn(*args, **kwargs)
    except Exception as exc:            # ``fn`` has rolled back
        hidden = _hidden_interrupt(exc, handling)
        if hidden is not None:
            mark.broken = True
            abandon_quietly(session, hidden)
            raise hidden from None
        _end(session, mark)
        raise
    except BaseException as interrupt:
        mark.broken = True              # first: nothing can come between
        abandon_quietly(session, interrupt)
        raise
    _end(session, mark)
    return result


def commit_owned(session: Session) -> None:
    """The commit of a ``run_owned`` call, every row being staged."""
    mark = session.info.get(MARK_KEY)
    if mark is not None:
        mark.complete = True
    session.commit()


def settle(session: Session) -> None:
    """Before a call that owns its transaction: throw away what an interrupted one left.
    Someone else's transaction is refused, not rolled back."""
    mark = standing(session)
    if mark is not None:
        if not mark.owned:
            raise InterruptedWrite(mark.name)
        abandon(session)
    if session.info.pop(_ABANDONED_KEY, False):
        # A connection can still hold the write lock: SQLAlchemy closes one that was cut off in
        # the middle of a statement, but SQLite keeps it until the statement's cursor is freed
        # too, and an interrupted ``rollback()`` can lose its connection. What is left of
        # either sits in the reference cycles of the traceback.
        gc.collect()


def ours(rows: Any) -> list[Any]:
    return [r for r in rows if getattr(type(r), '__tablename__', '').startswith('zanzibar_')]


def abandon(session: Session) -> None:
    """Roll ``session`` back, whatever state an interrupt left it in."""
    session.info[_ABANDONED_KEY] = True
    try:
        session.rollback()
    except Exception:
        # Cut off after the COMMIT but before SQLAlchemy noted it, for one: ``rollback()``
        # then refuses. ``close()`` works from every state.
        session.close()
    session.info.pop(MARK_KEY, None)


def abandon_quietly(session: Session, interrupt: BaseException) -> None:
    """``abandon`` while ``interrupt`` is on its way to the caller: an error here must not
    replace it. The mark (or the owner's own record) stands, so the next call tries again."""
    try:
        abandon(session)
    except Exception as late:
        interrupt.add_note(f'zanzibar: rolling back the interrupted write also failed '
                           f'({type(late).__name__}: {late}); the next call tries again')
