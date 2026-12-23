"""Run the package's own operations with autoflush on, whatever the caller's session says.

A write to the graph index stages rows and then reads the same tables back, several times over.
On a ``Session(autoflush=False)`` those reads miss the staged rows, and the index is then
computed, and committed, from out-of-date state: wrong denies and stale ALLOWs.

``own_autoflush`` goes on every public entry point that writes, applies, builds, reconciles,
verifies or prunes. Nothing the package staged is left pending when such a call returns, so
the pure reads (``check``, ``lookup``) need no decorator, and never flush a caller's own
half-built rows on a session that asked for no autoflush.

A decorated call that queries does flush the caller's pending rows, as on any session with
autoflush on: opening a ``TupleSource`` or an engine over a half-built row raises that row's
error. Flush or finish the row first.
"""
# TK-342; census and decision: docs/tk342-autoflush-2026-12-23.md. The guard against an entry
# point that forgets the decorator: tests/test_tk342_autoflush_off.py.

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any, TypeVar, cast

from sqlalchemy.orm import Session

from zanzibar._interrupt import run_marked, run_owned

F = TypeVar('F', bound=Callable[..., Any])


def _our_pending_rows(session: Any) -> dict[int, Any]:
    """The rows of ``zanzibar_*`` tables pending on ``session``, by ``id()``. The values keep
    them alive, so an id cannot be used again while the dict is held."""
    return {id(row): row for rows in (session.new, session.dirty, session.deleted)
            for row in rows
            if getattr(type(row), '__tablename__', '').startswith('zanzibar_')}


def _settle(session: Any, before: dict[int, Any]) -> None:
    """Flush, if the call left a row of ours pending that was not pending before it (one the
    caller staged stays theirs: ``Store`` refuses a session with pending rows, and a refusal
    must not send them)."""
    if _our_pending_rows(session).keys() - before.keys():
        session.flush()


def own_autoflush(get_session: Callable[[Any], Any] | None = None, *,
                  settle: bool = True, stages: bool = True,
                  owns: bool = False) -> Callable[[F], F]:
    """Decorator: run the function with its session's ``autoflush`` on, then restore the
    caller's value, on an exception too.

    ``get_session`` maps ``self`` to the session; without it the session is the argument
    named ``session``. ``settle``: before restoring, flush the rows of ours the call left
    pending (also when it raised), so that a later read of ours cannot miss them.

    With autoflush already on, a nested call included, it changes no setting.

    ``stages``: the call stages rows in a transaction the CALLER commits, so an interrupt
    inside it must make that commit refuse (``_interrupt.run_marked``). False for a call that
    stages nothing. ``owns``: the call commits its transaction itself (``run_owned``). ``Store``'s
    methods pass neither and call ``run_owned`` through ``Store._own``."""
    def decorate(fn: F) -> F:
        position = -1
        if get_session is None:
            position = list(inspect.signature(fn).parameters).index('session')
        call: Callable[..., Any] = fn
        if stages or owns:
            def call(*args: Any, **kwargs: Any) -> Any:
                session = _session_of(args, kwargs)
                if not isinstance(session, Session):        # which ``fn`` itself refuses
                    return fn(*args, **kwargs)
                run = run_owned if owns else run_marked
                return run(session, fn.__qualname__.removesuffix('.__init__'), fn, args, kwargs)

        def _session_of(args: tuple, kwargs: dict) -> Any:
            if get_session is not None:
                return get_session(args[0])
            return args[position] if position < len(args) else kwargs.get('session')

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            session = _session_of(args, kwargs)
            # No such attribute: not a session, which the function itself refuses.
            caller_value = getattr(session, 'autoflush', True)
            if caller_value:
                return call(*args, **kwargs)
            session = cast(Any, session)
            before = _our_pending_rows(session) if settle else {}
            session.autoflush = True
            try:
                try:
                    result = call(*args, **kwargs)
                except Exception as exc:
                    try:
                        if settle:
                            _settle(session, before)
                    except Exception as late:
                        # The session now refuses use until it is rolled back, as after any
                        # failed flush; the caller needs the first error.
                        exc.add_note(f'zanzibar: flushing the rows this call left pending '
                                     f'also failed: {type(late).__name__}: {late}')
                    raise
                if settle:
                    _settle(session, before)
                return result
            finally:
                session.autoflush = caller_value

        cast(Any, wrapper).__zanzibar_own_autoflush__ = True
        return cast(F, wrapper)
    return decorate
