"""TK-394: an interrupt anywhere in the post-commit check's read, or in ``snapshot_read``,
leaves the pooled connection at READ COMMITTED; and what a pool listener set for a transaction is
never committed away (PostgreSQL only).

The interrupt is planted at each Python line, in turn, of the functions that open, use and
close the side session (SQLAlchemy's connection code among them), then the next user of the
pool is asked its level. A stale level there reads an old state: a stale ALLOW.

SABOTAGE (2026-12-28): ``_read_one_state`` put back to
``session.connection(execution_options={'isolation_level': 'REPEATABLE READ'})`` -> ``1 failed, 2 passed``:
``AssertionError: 6 of 530 interrupt points: [59, 60, 61, 62, 63, 64]``. ``snapshot_read`` in the same form:
``6 of 668 interrupt points: [63, 64, 65, 66, 67, 68]``. The level sent after ``conn.begin()`` in place of the
``begin`` listener: the third test fails with ``psycopg2.errors.ActiveSqlTransaction``.

Engines whose pool listeners query (same date): ``conn.connection.commit()`` ahead of the post-commit
read's ``SET`` -> both ``..._keeps_what_a_pool_listener_set_...`` cases fail; the same two fail without
``core.one_state``; the commit in place of ``snapshot_read``'s refusal -> both ``..._refuses_...``
cases fail (``2 failed, 8 passed`` each). As shipped: ``10 passed``.
"""
from __future__ import annotations

import sys
import warnings

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, text

from tests.dbengine import rdbms_dsn, rdbms_required, server_engine
from zanzibar import Store, UnsafeIsolationLevel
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
    with _read_one_state(engine, 's') as side:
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


def _listening(moment: str, statement: str, **engine_args):
    """An engine whose ``moment`` listener runs ``statement`` and leaves its transaction open."""
    engine = server_engine(clean=True, **engine_args)

    @event.listens_for(engine, moment)
    def _query(dbapi_connection, *_):
        dbapi_connection.cursor().execute(statement)

    engine.dispose()
    return engine


#: For the transaction only, as row-level security is often fed.
LOCAL = "SELECT set_config('app.tenant', '7', true)"
SCHEMA = """
model
  schema 1.1
type user
type doc
  relations
    define viewer: [user]
"""


@pytest.mark.parametrize('moment', ['connect', 'checkout'])
def test_the_post_commit_read_keeps_what_a_pool_listener_set_and_holds_writers_off(moment):
    engine = _listening(moment, LOCAL)
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA)
    engine.dispose()                                # so that ``connect`` runs again
    other = server_engine()
    with _read_one_state(engine, 's') as side:
        assert side.exec(text("SELECT current_setting('app.tenant', true)")).scalar_one() == '7'
        with other.connect() as writer, pytest.raises(OperationalError, match='could not obtain'):
            writer.exec_driver_sql("SELECT 1 FROM zanzibar_store_v2 WHERE id = 's' FOR UPDATE NOWAIT")
    engine.dispose()
    other.dispose()


@pytest.mark.parametrize('moment', ['connect', 'checkout'])
def test_a_write_at_full_passes_on_an_engine_whose_pool_listener_queries(moment):
    engine = _listening(moment, LOCAL, pool_size=1, max_overflow=3)
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        for user in ('user:a', 'user:b'):
            engine.dispose()
            store.add_tuple(user, 'viewer', 'doc:1')
        assert store.check('user:b', 'viewer', 'doc:1')
    engine.dispose()


@pytest.mark.parametrize('moment', ['connect', 'checkout'])
def test_snapshot_read_refuses_an_engine_whose_pool_listener_leaves_a_transaction(moment):
    engine = _listening(moment, LOCAL)
    with pytest.raises(UnsafeIsolationLevel, match='left its transaction open'):
        _snapshot(engine)
    engine.dispose()


def test_snapshot_read_keeps_what_a_begin_listener_sets():
    engine = server_engine(clean=True)

    @event.listens_for(engine, 'begin')
    def _query(connection):
        connection.exec_driver_sql(LOCAL)

    with Session(engine) as session, snapshot_read(session) as side:
        assert side.exec(text("SELECT current_setting('app.tenant', true)")).scalar_one() == '7'
        assert side.exec(text('SHOW transaction_isolation')).scalar_one() == 'repeatable read'
    engine.dispose()


if rdbms_dsn() is None and not rdbms_required():
    del test_no_interrupt_leaves_the_level_on_the_pooled_connection
    del test_the_post_commit_read_takes_the_level_on_an_engine_that_queries_at_begin
    del test_the_post_commit_read_keeps_what_a_pool_listener_set_and_holds_writers_off
    del test_a_write_at_full_passes_on_an_engine_whose_pool_listener_queries
    del test_snapshot_read_refuses_an_engine_whose_pool_listener_leaves_a_transaction
    del test_snapshot_read_keeps_what_a_begin_listener_sets
