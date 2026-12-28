"""TK-394: an interrupt anywhere in the post-commit check's read, or in ``snapshot_read``,
leaves the pooled connection at READ COMMITTED (PostgreSQL only).

The interrupt is planted at each Python line, in turn, of the functions that open, use and
close the side session (SQLAlchemy's connection code among them), then the next user of the
pool is asked its level. A stale level there reads an old state: a stale ALLOW.

SABOTAGE (2026-12-28): ``_read_one_state`` put back to
``session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})`` -> ``1 failed, 2 passed``:
``AssertionError: 6 of 530 interrupt points: [59, 60, 61, 62, 63, 64]``. ``snapshot_read`` in the same form:
``6 of 668 interrupt points: [63, 64, 65, 66, 67, 68]``. The level sent after ``conn.begin()`` in place of the
``begin`` listener: the third test fails with ``psycopg2.errors.ActiveSqlTransaction``. As shipped: ``3 passed``.
"""
from __future__ import annotations

import sys
import warnings

import pytest
from sqlalchemy import event
from sqlmodel import Session, text

from tests.dbengine import rdbms_dsn, rdbms_required, server_engine
from zanzibar.graphindex.invariants import _read_one_state
from zanzibar.store.source import snapshot_read

#: Where an interrupt can change what is left on the connection.
TRACED = ('sqlalchemy/engine/base.py', 'sqlalchemy/engine/default.py',
          'sqlalchemy/engine/characteristics.py', 'zanzibar/graphindex/invariants.py',
          'zanzibar/store/source.py')


class Interrupt(BaseException):
    """What ``KeyboardInterrupt`` is, without stopping pytest if it gets out."""


def _level(connection) -> str:
    return connection.exec_driver_sql('SHOW transaction_isolation').scalar()


def _post_commit(engine) -> str:
    with _read_one_state(engine) as side:
        side.exec(text('SELECT 1'))
        return side.exec(text('SHOW transaction_isolation')).scalar_one()


def _snapshot(engine) -> str:
    with Session(engine) as session, snapshot_read(session) as side:
        side.exec(text('SELECT 1'))
        return side.exec(text('SHOW transaction_isolation')).scalar_one()


def _interrupted_at(n: int, read, engine) -> bool:
    """Run ``read`` and raise at the ``n``-th traced line. False once ``n`` is past the end."""
    seen = 0

    def trace(frame, happened, _arg):
        nonlocal seen
        if not frame.f_code.co_filename.replace('\\', '/').endswith(TRACED):
            return None
        if happened == 'line':
            seen += 1
            if seen == n:
                raise Interrupt
        return trace

    before = sys.gettrace()
    sys.settrace(trace)
    try:
        read(engine)
    except BaseException:
        if seen < n:                # not ours: the read itself failed
            raise
        # ours, or what SQLAlchemy's cleanup raised over the half-made state it left
    finally:
        sys.settrace(before)
    return seen >= n


@pytest.mark.parametrize('read', [_post_commit, _snapshot], ids=['post_commit', 'snapshot_read'])
def test_no_interrupt_leaves_the_level_on_the_pooled_connection(read, monkeypatch):
    # An interrupt can land in a finaliser, where Python can only report it: that is ours too.
    monkeypatch.setattr(sys, 'unraisablehook', lambda _unraisable: None)
    engine = server_engine(clean=True, pool_size=1, max_overflow=3, pool_timeout=1)
    assert read(engine) == 'repeatable read'
    bad, n = [], 0
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')             # a connection the interrupt orphaned
        while True:
            engine.dispose()
            with engine.connect() as connection:    # so that the read reuses a pooled one
                assert _level(connection) == 'read committed'
            n += 1
            if not _interrupted_at(n, read, engine):
                break
            with engine.connect() as connection:
                if _level(connection) != 'read committed':
                    bad.append(n)
    engine.dispose()
    print(f'interrupt points: {n - 1}')
    assert n > 100, n                               # the sweep reached into the code
    assert not bad, f'{len(bad)} of {n - 1} interrupt points: {bad}'


def test_the_post_commit_read_takes_the_level_on_an_engine_that_queries_at_begin():
    engine = server_engine(clean=True)

    @event.listens_for(engine, 'begin')
    def _query(connection):
        connection.exec_driver_sql('SELECT 1')

    assert _post_commit(engine) == 'repeatable read'
    engine.dispose()


if rdbms_dsn() is None and not rdbms_required():
    del test_no_interrupt_leaves_the_level_on_the_pooled_connection
    del test_the_post_commit_read_takes_the_level_on_an_engine_that_queries_at_begin
