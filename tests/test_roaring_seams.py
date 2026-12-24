"""The database seams the bitmap engine and the graph index's bitmap cache share.

``graphindex/core.py``: ``try_row_write_lock`` (asks once), ``side_session`` / ``side_engine``.
``store/source.py``: ``snapshot_read`` (one read, one database state), ``lock_source``.

SQLite: a file database with the sqlite3 driver as it comes, in WAL and in rollback-journal
mode, and in WAL mode with the ``BEGIN`` listener the docs recommend. PostgreSQL when
``ZANZIBAR_TEST_DSN`` is set. No test measures time: "never waits" is read off the connection's
own ``busy_timeout`` at the moment of the statement, and on the server off a
``lock_timeout`` that turns any wait into an error.

Sabotage evidence (2026-12-23, each alone in a copy of the tree). Counts are SQLite /
PostgreSQL 16. S1, S10, S11, S15 and S22 to S26: control ``90 passed`` / ``36 passed``. The
others were run before S22 to S26 were added: control ``79 passed`` / ``31 passed``.

    S1  READ COMMITTED on the server, no BEGIN on SQLite -> 4 / 4 failed:
          assert True is False              (the false ALLOW of the schedule)
    S2  ``snapshot_read`` yields the caller's session -> 29 / 11 failed: assert True is False
    S3  nothing refuses a write -> 15 / 4 failed:
          Failed: DID NOT RAISE any of (DBAPIError, RuntimeError)
    S4  a ``rollback()`` in the block goes unnoticed -> 3 / 1 failed: Failed: DID NOT RAISE Exception
    S5  any session without a second connection is taken as it is -> 4 / 2 failed; the URL
          alone is believed -> 1 / 1; ``cache=shared`` is not looked for -> 1 / 1:
          Failed: DID NOT RAISE UnsafeIsolationLevel
    S6  ``side_engine`` ignores the pool -> 2 / 2 failed: assert <...Session object ...> is None
    S7  ``side_session`` commits what is left -> 9 / 3 failed: assert [1, 2] == [1]
    S8  ``side_session`` at the engine's level -> green (no levels there) / 1 failed:
          AssertionError: assert 'REPEATABLE READ' == 'READ COMMITTED'
    S9  the question waits -> 3 failed (without ``wal-begin``, whose timeout is 60 s) / 5 failed:
          assert [3000] == [0]
          (psycopg2.errors.LockNotAvailable) canceling statement due to lock timeout
    S10 the timeout is not put back -> 4 / 4 failed: assert 0 == 3000
    S11 the memo stays while the timeout is 0 -> 1 / 1 failed: assert [0] == [10000]
    S12 a missing row counts as locked -> 3 / 5 failed: AssertionError: assert True is False
    S13 pending rows are flushed first -> 3 / 1 failed:
          assert IndexStore(id='pending', ...) in IdentitySet([])
    S14 ``shared`` ignored -> green (exclusive there) / 1 failed: assert False is True
    S15 autocommit is not looked at -> 1 failed / green: Failed: DID NOT RAISE WriteLockUnsafe
    S16 every ``OperationalError`` is "busy" -> 1 / 1 failed: Failed: DID NOT RAISE OperationalError
    S17 the memo ignores savepoints -> 3 failed: assert 0 == 1 / 1 failed: assert 1 == 2
    S18 the memo outlives its transaction -> 3 / 1 failed: assert 0 == 1
    S19 ``TupleSource`` takes no source lock -> 3 / 1 failed: assert 0 == 1
    S20 REPEATABLE READ accepted for writers -> 3 / 1 failed:
          assert frozenset({'R...ATABLE READ'}) == {'READ COMMITTED'}
    S21 read-only by ``PRAGMA query_only``, not undone -> 12 failed / green:
          (sqlite3.OperationalError) attempt to write a readonly database
    S22 ``snapshot_read`` does not look at autocommit: its check for SQLite out -> 1 failed /
          green, the one for PostgreSQL out -> green / 1 failed: DID NOT RAISE WriteLockUnsafe
    S23 the level set by ``execution_options`` on the pooled connection -> green (no levels
          there) / 3 failed, by ``PYTHONHASHSEED`` 0 or 1:
          AssertionError: assert (34, ['read committed', 'on']) == (34, ['read c...tted', 'off'])
          AssertionError: assert (42, ['repeat...read', 'off']) == (42, ['read c...tted', 'off'])
    S24 the level sent after the engine's own ``begin`` listener -> green / 1 failed:
          SET TRANSACTION ISOLATION LEVEL must be called before any query
    S25 the lock in autocommit on the server is believed -> green / 1 failed:
          Failed: DID NOT RAISE WriteLockUnsafe
    S26 the timeout is put back once, not again after an interrupt -> 2 / 2 failed:
          assert (17, 0) == (17, 3000)

Stage X1, the same day; control ``96 passed`` / ``40 passed``:

    S27 the question waits (``skip_locked`` out), against an engine in autocommit -> not on SQLite
          / 1 failed: canceling statement due to lock timeout
          Before that engine had a ``lock_timeout`` the test hung: killed after 25 s.
    S28 ``side_session`` yields the caller's session -> 1 / 1 failed: DID NOT RAISE TimeoutError
    S29 ``snapshot_read`` yields it -> 4 / 2 failed: DID NOT RAISE TimeoutError,
          assert [7] == [] / DID NOT RAISE DBAPIError
    S30 the guard refuses ``WITH`` as well -> 3 failed / green (the server refuses the write):
          RuntimeError: a snapshot read cannot write: "WITH q AS (SELECT 1) INSERT ...
          Then the docstring of ``snapshot_read`` says too little: correct it with the test.
    S31 the other side takes no lock (the listener sends ``BEGIN``, ``LOCK TABLE`` in ROW SHARE
          mode) -> 2 / 1 failed: DID NOT RAISE OperationalError
"""
# docs/roaring-build-plan-2026-12-23.md stage S2; docs/tk332-finish-plan-2026-12-23.md P7, D5, D6;
# docs/tk335-roaring-index-plan-2026-12-23.md 3.4.
from __future__ import annotations

import sqlite3
import sys
from contextlib import nullcontext

import pytest
from sqlalchemy import Column, Connection, Integer, MetaData, String, Table, event, insert, text
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.pool import QueuePool, SingletonThreadPool, StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import rdbms_dsn, server_engine, shared_engine
from zanzibar import InterruptedWrite
from zanzibar.graphindex import core
from zanzibar.graphindex.core import (WriteLockUnsafe, side_engine, side_session,
                                      store_lock_statements, take_row_write_lock,
                                      try_row_write_lock)
from zanzibar.graphindex.models import IndexStore
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import TupleSource, UnsafeIsolationLevel, save_schema
from zanzibar.store.source import SAFE_ISOLATION_LEVELS, lock_source, snapshot_read

SCHEMA = '''
type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [user, group#member]
'''
META = MetaData()
APP = Table('s2_app', META, Column('id', Integer, primary_key=True), Column('note', String))

SERVER = bool(rdbms_dsn())


def _sqlite(path, mode, **kwargs):
    made = create_engine(f'sqlite:///{path}', connect_args={'timeout': 3}, **kwargs)

    @event.listens_for(made, 'connect')
    def _mode(raw, _rec):
        raw.execute(f'PRAGMA journal_mode={mode}')
    SQLModel.metadata.create_all(made)
    return made


@pytest.fixture(params=['server'] if SERVER else ['wal', 'rollback', 'wal-begin'])
def engine(request, tmp_path):
    factory = {'wal': lambda p: _sqlite(p, 'WAL'), 'rollback': lambda p: _sqlite(p, 'DELETE')}
    made = shared_engine(tmp_path, 's2.db', sqlite_factory=factory.get(request.param))
    if SERVER:                              # a wait is an error, not a slow test
        @event.listens_for(made, 'connect')
        def _no_waits(raw, _rec):
            with raw.cursor() as cur:
                cur.execute("SET lock_timeout = '3s'")
            raw.commit()
        made.dispose()
    META.create_all(made)
    with Session(made) as s:
        save_schema(s, 's', SCHEMA)
        s.add_all([IndexStore(id='s'), IndexStore(id='t')])
        s.commit()
    made.mode = request.param
    yield made
    made.dispose()


def _app(session):
    return sorted(session.execute(select(APP.c.id)).scalars())


def _note(session, i):
    session.execute(insert(APP).values(id=i, note='x'))


def _groups_then_grants(s, between=lambda: None):
    """``user:u`` is a viewer of ``doc:d``, asked in two statements, as any set-at-a-time
    evaluator does: u's groups first, then who the document was given to."""
    def names(**where):
        stmt = select(RelationTuple.subject_type, RelationTuple.subject_name,
                      RelationTuple.object_name)
        for k, v in where.items():
            stmt = stmt.where(getattr(RelationTuple, k) == v)
        return s.exec(stmt).all()
    groups = {row[2] for row in names(subject_name='u', relation='member')}
    between()
    return any((t, n) == ('user', 'u') or (t == 'group' and n in groups)
               for t, n, _ in names(object_name='d', relation='viewer'))


class Writer:
    """Takes u out of g, commits, then gives g the document, commits. Access never existed."""

    def __init__(self, engine):
        self.session = Session(engine)
        self.source = TupleSource(self.session, 's')
        self.source.add('user:u', 'member', 'group:g')
        self.session.commit()
        self.answers = [self.check()]

    def check(self):
        self.source.catch_up_evaluator()
        answer = self.source.check('user:u', 'viewer', 'doc:d')
        self.session.commit()
        return answer

    def __call__(self):
        self.source.remove('user:u', 'member', 'group:g')
        self.session.commit()
        self.answers.append(self.check())
        self.source.add('group:g#member', 'viewer', 'doc:d')
        self.session.commit()
        self.answers.append(self.check())


@pytest.fixture
def writer(engine):
    w = Writer(engine)
    yield w
    w.session.close()


# --------------------------------------------------------------------------- #
# snapshot_read
# --------------------------------------------------------------------------- #

def test_the_schedule_is_a_false_allow_without_a_snapshot(engine, writer):
    """The control: the hazard is real on this database, at the level the library requires."""
    with Session(engine) as s:
        answer = _groups_then_grants(s, writer)
    assert writer.answers == [False, False, False]
    # With the ``BEGIN`` listener on SQLite the caller's own transaction is a snapshot already.
    assert answer is (engine.mode != 'wal-begin')


def test_one_read_sees_one_database_state(engine, writer):
    held = []

    def between():
        try:
            writer()
        except OperationalError as exc:     # without WAL a commit waits for the reader
            held.append(str(exc))
            writer.session.rollback()
    with Session(engine) as s:
        with snapshot_read(s) as snap:
            assert _groups_then_grants(snap, between) is False
            assert _groups_then_grants(snap) is False           # the same state, to the end
        assert bool(held) is (engine.mode == 'rollback')
        if held:
            assert 'database is locked' in held[0]
            writer()                                            # the reader is gone: it passes
        with snapshot_read(s) as snap:                          # a new read, the new state
            assert _groups_then_grants(snap) is False
            assert snap.exec(select(RelationTuple.subject_name)).all() == ['g']


def test_a_read_leaves_the_callers_transaction_alone(engine, writer):
    with Session(engine) as s:
        with snapshot_read(s) as snap:
            _groups_then_grants(snap)
        assert not s.in_transaction()                           # not even begun
        for keep in (True, False):
            _note(s, 1 + keep)
            txn = s.get_transaction()
            before = _app(s)
            with snapshot_read(s) as snap:
                assert snap is not s
                assert _app(snap) == before[:-1]                # committed rows only
            assert s.get_transaction() is txn and txn.is_active
            assert _app(s) == before
            s.commit() if not keep else s.rollback()
            assert _app(s) == ([] if keep else [1])
            s.rollback()


@pytest.mark.parametrize('error', [None, ValueError, KeyboardInterrupt])
def test_the_pooled_connection_goes_back_as_it_was(engine, error):
    """The next user of the pool gets a connection that can write, and is not in a transaction."""
    engine.dispose()
    with Session(engine) as s:
        try:
            with snapshot_read(s) as snap:
                _app(snap)
                raw = snap.connection().connection.driver_connection
                if error:
                    raise error
        except (ValueError, KeyboardInterrupt) as exc:
            assert type(exc) is error
        else:
            assert error is None
        assert s.connection().connection.driver_connection is raw   # the one it used
        _note(s, 1)
        s.commit()
        if SERVER:
            assert s.connection().get_isolation_level() == 'READ COMMITTED'
            assert s.execute(text('SHOW transaction_read_only')).scalar() == 'off'
            assert raw.readonly in (None, False)
    if not SERVER:
        assert not raw.in_transaction


@pytest.mark.parametrize('write', [
    lambda s: s.execute(insert(APP).values(id=1, note='x')),
    lambda s: s.execute(APP.update().values(note='y')),
    lambda s: s.execute(text('DELETE FROM s2_app')),
    lambda s: (s.add(IndexStore(id='new')), s.flush()),
], ids=['insert', 'update', 'text', 'orm'])
def test_a_snapshot_cannot_write(engine, write):
    with Session(engine) as s:
        with snapshot_read(s) as snap:
            with pytest.raises((DBAPIError, RuntimeError)) as e:
                write(snap)
            assert ('read-only transaction' if SERVER else 'cannot write') in str(e.value)
        assert _app(s) == []


def test_a_write_path_is_refused_on_a_snapshot(engine):
    """READ COMMITTED stays the only level a writer or a log tailer may run at."""
    assert SAFE_ISOLATION_LEVELS == {'READ COMMITTED'}
    with Session(engine) as s, snapshot_read(s) as snap:
        if SERVER:
            with pytest.raises(UnsafeIsolationLevel, match='REPEATABLE READ'):
                TupleSource(snap, 's')
        else:
            with pytest.raises(RuntimeError, match='cannot write'):
                TupleSource(snap, 's').add('user:u', 'member', 'group:g')


def test_the_block_cannot_move_to_a_second_state(engine):
    """``commit()`` in the block does not end the snapshot; after ``rollback()`` nothing is read.

    Red when first written: ``Failed: DID NOT RAISE``, the session had begun a second state."""
    def write(i):
        try:
            with Session(engine) as w:
                _note(w, i)
                w.commit()
        except OperationalError:
            assert engine.mode == 'rollback'        # held up by the reader
    with Session(engine) as s:
        with snapshot_read(s) as snap:
            assert _app(snap) == []
            snap.commit()
            write(1)
            assert _app(snap) == []
            snap.rollback()
            with pytest.raises(Exception, match='this snapshot read is over'):
                _app(snap)
        write(2)
        assert 2 in _app(s)


def test_an_engine_in_autocommit(tmp_path):
    """Refused, on both: there is no transaction to pin, and no lock outlives its statement.
    Red for the lock on PostgreSQL when first asked: both sessions were told True."""
    engine = (server_engine(clean=True, isolation_level='AUTOCOMMIT',      # a wait is an error
                            connect_args={'options': '-c lock_timeout=3s'}) if SERVER else
              _sqlite(tmp_path / 'a.db', 'WAL', isolation_level='AUTOCOMMIT'))
    with Session(engine) as s:
        s.add(IndexStore(id='s'))
        s.commit()
        with pytest.raises(WriteLockUnsafe, match='autocommit'):
            with snapshot_read(s):
                pass
        assert not s.in_transaction()
        with pytest.raises(WriteLockUnsafe, match='autocommit'):
            try_row_write_lock(s, *store_lock_statements('s'))
        s.rollback()
        with side_session(s) as side:
            if SERVER:                          # it sets its own level, so the lock is real
                assert try_row_write_lock(side, *store_lock_statements('s'))
                with side_session(s) as other:
                    assert not try_row_write_lock(other, *store_lock_statements('s'))
            else:
                with pytest.raises(WriteLockUnsafe):
                    try_row_write_lock(side, *store_lock_statements('s'))


def _begin_immediate(engine):
    event.listen(engine, 'connect', lambda raw, _rec: raw.execute('PRAGMA busy_timeout=50'))
    event.listen(engine, 'begin', lambda conn: conn.exec_driver_sql('BEGIN IMMEDIATE'))
    engine.dispose()


def test_what_still_makes_the_question_wait(tmp_path):
    """As the docstring of ``try_row_write_lock`` says: on the server a lock on the table, since
    ``SKIP LOCKED`` skips locked rows only; on SQLite a ``BEGIN IMMEDIATE`` listener."""
    engine = (server_engine(clean=True, connect_args={'options': '-c lock_timeout=1s'})
              if SERVER else _sqlite(tmp_path / 't.db', 'WAL'))
    with Session(engine) as s:
        s.add(IndexStore(id='s'))
        s.commit()
    if not SERVER:
        _begin_immediate(engine)
    with Session(engine) as s, Session(engine) as other:
        other.execute(text(
            f'LOCK TABLE {IndexStore.__tablename__} IN ACCESS EXCLUSIVE MODE' if SERVER else
            'SELECT 1'))
        with pytest.raises(OperationalError, match='lock timeout' if SERVER else 'is locked'):
            try_row_write_lock(s, *store_lock_statements('s'))
        s.rollback()
        other.rollback()
        assert try_row_write_lock(s, *store_lock_statements('s'))


def test_a_side_session_needs_a_second_pooled_connection(tmp_path):
    """As its docstring says. It takes the only one when the caller holds none."""
    small = {'pool_size': 1, 'max_overflow': 0, 'pool_timeout': 0.2}
    engine = (server_engine(clean=True, **small) if SERVER else
              _sqlite(tmp_path / 'p.db', 'WAL', **small))
    with Session(engine) as s:
        with side_session(s) as side:
            assert side.execute(text('SELECT 1')).scalar() == 1
        s.execute(text('SELECT 1'))
        with side_session(s) as side, pytest.raises(PoolTimeout, match='QueuePool limit'):
            side.execute(text('SELECT 1'))
        with pytest.raises(PoolTimeout, match='QueuePool limit'), snapshot_read(s):
            pass


def test_a_write_in_raw_text_inside_a_snapshot_read(engine):
    """As its docstring says: the server refuses it; SQLite takes it, since the first word reads,
    and rolls it back."""
    raw = text("WITH q AS (SELECT 1) INSERT INTO s2_app SELECT 7, 'x' FROM q")
    with Session(engine) as s:
        with snapshot_read(s) as snap:
            if SERVER:
                with pytest.raises(DBAPIError, match='read-only transaction'):
                    snap.execute(raw)
            else:
                snap.execute(raw)
                assert _app(snap) == [7]
        assert _app(s) == []


def test_who_waits_for_a_snapshot_read(tmp_path):
    """On the server nobody does, in either direction. On SQLite with a ``BEGIN IMMEDIATE``
    listener the read waits for a writer and a writer for the read, as its docstring says."""
    engine = (server_engine(clean=True, connect_args={'options': '-c lock_timeout=1s'})
              if SERVER else _sqlite(tmp_path / 'i.db', 'WAL'))
    META.create_all(engine)
    if not SERVER:
        _begin_immediate(engine)
    waits = nullcontext if SERVER else lambda: pytest.raises(OperationalError, match='is locked')
    with Session(engine) as reader, Session(engine) as writer:
        _note(writer, 1)
        with waits(), snapshot_read(reader) as snap:
            assert _app(snap) == []
        writer.commit()
        with snapshot_read(reader) as snap:
            assert _app(snap) == [1]
            with waits():
                _note(writer, 2)


def test_an_engine_whose_begin_listener_sends_a_query(engine):
    """Row-security settings are often sent so. PostgreSQL takes a level before the first query
    only, so the snapshot's own statement has to come before the listener's."""
    event.listen(engine, 'begin', lambda conn: conn.exec_driver_sql('SELECT 1'))
    with Session(engine) as s, snapshot_read(s) as snap:
        assert _app(snap) == []
        if SERVER:
            assert snap.execute(text('SHOW transaction_isolation')).scalar() == 'repeatable read'


def test_a_driver_in_autocommit_with_begin_in_a_listener(engine):
    """SQLite: a real transaction, so a snapshot. PostgreSQL: the level would have to go between
    that ``BEGIN`` and the first query, so this is refused, and never ignored."""
    @event.listens_for(engine, 'connect')
    def _off(raw, _rec):
        if SERVER:
            raw.autocommit = True
        else:
            raw.isolation_level = None
    if engine.mode != 'wal-begin':
        event.listen(engine, 'begin', lambda conn: conn.exec_driver_sql('BEGIN'))
    engine.dispose()
    with Session(engine) as s:
        if SERVER:
            with pytest.raises(WriteLockUnsafe), snapshot_read(s):
                pass
        else:
            with snapshot_read(s) as snap:
                assert _raw(snap).in_transaction


class CutAt:
    """One ``KeyboardInterrupt`` at the ``n``-th line run by ``files``. ``done``: it was thrown."""

    def __init__(self, n, *files):
        self.left, self.files, self.done = n, files, False

    def _line(self, frame, kind, _arg):
        if kind == 'line' and not self.done:
            self.left -= 1
            if self.left < 0:
                self.done = True
                raise KeyboardInterrupt
        return self._line

    def _call(self, frame, _kind, _arg):
        return self._line if frame.f_code.co_filename.endswith(self.files) else None

    def __enter__(self):
        self.before = sys.gettrace()
        sys.settrace(self._call)
        return self

    def __exit__(self, *_exc):
        sys.settrace(self.before)


def _every_cut(step, *files, budget=2000):
    """``step(cut)`` once per line of ``files`` it runs, until none is left to cut."""
    for n in range(budget):
        cut = CutAt(n, *files)
        try:
            step(cut)
        except KeyboardInterrupt:
            pass
        if not cut.done:
            return n
        yield n
    raise AssertionError('never ran to its end')


# SQLAlchemy throws a connection away by raising in a finalizer now and then
@pytest.mark.filterwarnings('ignore::pytest.PytestUnraisableExceptionWarning')
def test_an_interrupt_anywhere_in_a_snapshot_leaves_no_level_behind(engine):
    """The next user of the pooled connection runs at READ COMMITTED and can write.

    The cut goes in at every line of ``source.py`` and of the SQLAlchemy code that sets and
    undoes a connection's options, the two setters included. A level left behind is a stale
    ALLOW: a ``TupleSource`` already open does not look again."""
    engine.dispose()
    cuts = 0

    def step(cut):
        with Session(engine) as s, cut, snapshot_read(s) as snap:
            snap.connection()
    for n in _every_cut(step, 'store/source.py', 'engine/default.py', 'psycopg2.py',
                        '_psycopg_common.py', 'engine/characteristics.py'):
        cuts += 1
        with Session(engine) as s:
            raw = _raw(s)
            if SERVER:
                seen = [s.execute(text(f'SHOW {q}')).scalar()
                        for q in ('transaction_isolation', 'transaction_read_only')]
                assert (n, seen) == (n, ['read committed', 'off'])
                assert raw.readonly in (None, False)
            else:
                s.rollback()
                assert (n, raw.in_transaction) == (n, False)
            _note(s, n)
            s.rollback()
    assert cuts > 30


# --------------------------------------------------------------------------- #
# No second connection
# --------------------------------------------------------------------------- #

def test_in_memory_the_callers_session_is_the_snapshot():
    for pool in (None, StaticPool):
        engine = create_engine('sqlite://', **({'poolclass': pool} if pool else {}))
        META.create_all(engine)
        SQLModel.metadata.create_all(engine)
        with Session(engine) as s:
            _note(s, 1)
            txn = s.get_transaction()
            with side_session(s) as side:
                assert side is None
            with snapshot_read(s) as snap:
                assert snap is s
                assert _app(snap) == [1]
            assert s.get_transaction() is txn and txn.is_active
            s.rollback()                    # still the caller's to throw away, and only theirs
            assert _app(s) == []
        with engine.connect() as conn, Session(conn) as s, snapshot_read(s) as snap:
            assert snap is s


def test_a_shared_database_without_a_second_connection_is_refused(engine, tmp_path):
    with engine.connect() as conn, Session(conn) as s:
        _note(s, 1)
        with side_session(s) as side:
            assert side is None
        with pytest.raises(UnsafeIsolationLevel, match='second database connection'):
            with snapshot_read(s):
                pass
        assert _app(s) == [1]
    with Session(engine) as s:
        assert _app(s) == []


def test_every_way_to_share_one_sqlite_connection_is_seen(tmp_path):
    path = tmp_path / 'one.db'
    _sqlite(path, 'WAL').dispose()
    for url, kwargs in (
            (f'sqlite:///{path}', {'poolclass': StaticPool}),
            (f'sqlite:///{path}', {'poolclass': SingletonThreadPool}),
            # the URL does not say so
            ('sqlite://', {'poolclass': StaticPool, 'creator': lambda: sqlite3.connect(path)}),
            # in memory, but another thread's connection reaches it
            ('sqlite:///file:s2shared?mode=memory&cache=shared&uri=true',
             {'poolclass': SingletonThreadPool})):
        made = create_engine(url, **kwargs)
        with Session(made) as s:
            assert side_engine(s) is None, url
            with pytest.raises(UnsafeIsolationLevel):
                with snapshot_read(s):
                    pass
        made.dispose()


# --------------------------------------------------------------------------- #
# side_session
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('error', [None, ValueError, KeyboardInterrupt])
def test_a_side_session_keeps_what_it_commits_and_nothing_else(engine, error):
    with Session(engine) as s:
        assert _app(s) == []
        txn = s.get_transaction()
        if engine.mode == 'rollback':
            s.rollback()                                # its read lock would hold a commit up
            txn = None
        try:
            with side_session(s) as side:
                assert side is not s and side.get_bind().dialect is not None
                _note(side, 1)
                side.commit()
                _note(side, 2)                          # half done
                if error:
                    raise error
        except (ValueError, KeyboardInterrupt) as exc:
            assert type(exc) is error
        assert s.get_transaction() is txn
        s.rollback()
        assert _app(s) == [1]


def test_a_side_commit_does_not_carry_the_callers_interrupted_write(engine, monkeypatch):
    """The caller's half-done write stays refused; the side session's own row is stored."""
    with Session(engine) as s:
        source = TupleSource(s, 's')
        s.commit()

        def cut(*_a, **_k):
            raise KeyboardInterrupt
        with monkeypatch.context() as patch:
            patch.setattr(TupleSource, '_advance_watermark', cut)       # after the rows
            with pytest.raises(KeyboardInterrupt):
                source.add('user:u', 'member', 'group:g')
        with side_session(s) as side:
            if SERVER:                              # SQLite: the caller holds the only write lock
                _note(side, 1)
                side.commit()
            else:
                assert not try_row_write_lock(side, *store_lock_statements('s'))
        with pytest.raises(InterruptedWrite):
            s.commit()
        s.rollback()
        assert s.exec(select(RelationTuple.id)).all() == []
        assert _app(s) == ([1] if SERVER else [])


def test_a_side_session_is_read_committed_whatever_the_engine_says(tmp_path):
    if not SERVER:                          # no isolation level there: the engine, as it is
        engine = _sqlite(tmp_path / 'l.db', 'WAL')
        with Session(engine) as s, side_session(s) as side:
            assert side.get_bind() is engine
        return
    for level in ('REPEATABLE READ', 'SERIALIZABLE', 'AUTOCOMMIT'):
        engine = server_engine(isolation_level=level)
        with Session(engine) as s, side_session(s) as side:
            for _ in range(2):                      # every transaction of it
                assert side.connection().get_isolation_level() == 'READ COMMITTED'
                assert side.execute(text('SHOW transaction_isolation')).scalar() == \
                    'read committed'
                side.commit()
        with engine.connect() as c:                 # the pooled connection, as it was
            assert c.connection.driver_connection.autocommit is (level == 'AUTOCOMMIT')
            assert level == 'AUTOCOMMIT' or c.get_isolation_level() == level


# --------------------------------------------------------------------------- #
# try_row_write_lock
# --------------------------------------------------------------------------- #

class Spy:
    """Every statement of ``engine``, and the ``busy_timeout`` each no-op UPDATE ran under."""

    def __init__(self, engine):
        self.engine, self.sent, self.timeouts, self.cut = engine, [], [], None
        event.listen(engine, 'before_cursor_execute', self)

    def __call__(self, conn, _cursor, statement, *_rest):
        self.sent.append(statement)
        if statement.startswith('UPDATE'):
            self.timeouts.append(_timeout(conn.connection.driver_connection))
        if self.cut and self.cut(statement):
            self.cut = None
            raise KeyboardInterrupt

    def close(self):
        event.remove(self.engine, 'before_cursor_execute', self)


@pytest.fixture
def spy(engine):
    made = Spy(engine)
    yield made
    made.close()


@pytest.fixture
def sqlite_file(tmp_path):
    """``busy_timeout`` is SQLite's, so these tests run on it whatever the leg."""
    engine = _sqlite(tmp_path / 'busy.db', 'WAL')
    with Session(engine) as s:
        s.add(IndexStore(id='s'))
        s.commit()
    made = Spy(engine)
    yield engine, made
    made.close()
    engine.dispose()


def _timeout(raw):
    return raw.execute('PRAGMA busy_timeout').fetchone()[0]


def _raw(session):
    return session.connection().connection.driver_connection


def test_it_asks_once_and_never_waits(engine, spy):
    with Session(engine) as a, Session(engine) as b:
        assert try_row_write_lock(a, *store_lock_statements('s'))
        spy.sent.clear()
        spy.timeouts.clear()
        assert not try_row_write_lock(b, *store_lock_statements('s'))
        locks = [q for q in spy.sent if q.startswith(('UPDATE', 'SELECT'))]
        assert len(locks) == 1
        if SERVER:
            assert 'SKIP LOCKED' in locks[0]
        else:
            assert spy.timeouts == [0]
        b.rollback()
        if SERVER:                          # one row, not the database
            assert try_row_write_lock(b, *store_lock_statements('t'))
            b.rollback()
        a.commit()                          # released: the same question, the other answer
        assert try_row_write_lock(b, *store_lock_statements('s'))
        # and it is a real lock, until the transaction ends
        assert not try_row_write_lock(a, *store_lock_statements('s'))


def test_no_such_row_is_no_lock(engine):
    """The publish step locks its claim by key and token: a claim that is gone must read False."""
    with Session(engine) as s:
        assert try_row_write_lock(s, *store_lock_statements('gone')) is False


def test_shared(engine):
    """PostgreSQL: readers of one row together, a writer of it shut out. SQLite: exclusive."""
    with Session(engine) as a, Session(engine) as b, Session(engine) as c:
        ask = store_lock_statements('s')
        assert try_row_write_lock(a, *ask, shared=True)
        assert try_row_write_lock(b, *ask, shared=True) is SERVER
        assert not try_row_write_lock(c, *ask)
        a.rollback()
        b.rollback()
        c.rollback()
        assert try_row_write_lock(c, *ask)
        a.rollback()
        assert not try_row_write_lock(a, *ask, shared=True)


def test_pending_rows_are_not_flushed_by_the_question(engine):
    """A flush would wait for the lock that is being asked about, on the caller's timeout."""
    with Session(engine) as a, Session(engine) as b:
        assert try_row_write_lock(a, *store_lock_statements('s'))
        row = IndexStore(id='pending')
        b.add(row)
        assert not try_row_write_lock(b, *store_lock_statements('s'))
        assert row in b.new


def test_the_timeout_is_put_back(sqlite_file):
    """Given, refused, failed or interrupted: the pooled connection waits as it did before."""
    engine, spy = sqlite_file
    with Session(engine) as a, Session(engine) as b:
        before = _timeout(_raw(b))
        assert before >= 3000
        assert try_row_write_lock(b, *store_lock_statements('s'))
        assert _timeout(_raw(b)) == before
        b.rollback()
        assert try_row_write_lock(a, *store_lock_statements('s'))
        assert not try_row_write_lock(b, *store_lock_statements('s'))
        assert _timeout(_raw(b)) == before
        b.rollback()
        a.rollback()
        select_, _ = store_lock_statements('s')
        with pytest.raises(OperationalError, match='no such table'):
            try_row_write_lock(b, select_, Table('nope', MetaData(), Column('x', Integer))
                               .update().values(x=1))
        assert _timeout(_raw(b)) == before
        b.rollback()
        spy.cut = lambda q: q.startswith('UPDATE')
        with pytest.raises(KeyboardInterrupt):
            try_row_write_lock(b, *store_lock_statements('s'))
        b.rollback()                        # SQLAlchemy has thrown that connection away
        assert _timeout(_raw(b)) == before


@pytest.mark.parametrize('busy', [False, True])
@pytest.mark.filterwarnings('ignore::pytest.PytestUnraisableExceptionWarning')
def test_one_interrupt_anywhere_leaves_the_timeout_as_it_was(sqlite_file, busy):
    """The cut goes in at every line of ``core.py``. A timeout left at 0 would make the next
    reader on that connection fail at once with "database is locked"."""
    engine, _ = sqlite_file
    cuts = 0
    with Session(engine) as holder, Session(engine) as s:
        if busy:
            assert try_row_write_lock(holder, *store_lock_statements('s'))
        ask = store_lock_statements('s')

        def step(cut):
            with cut:
                assert try_row_write_lock(s, *ask) is not busy
        for n in _every_cut(step, 'graphindex/core.py'):
            cuts += 1
            s.rollback()
            assert (n, _timeout(_raw(s))) == (n, 3000)
            s.rollback()
    assert cuts > 20


def test_two_interrupted_restores_are_repaired_by_the_next_write(sqlite_file, monkeypatch):
    engine, spy = sqlite_file
    with Session(engine) as s:
        take_row_write_lock(s, *store_lock_statements('s'))     # fills the memo
        s.rollback()
        send = Connection.exec_driver_sql

        def cut(conn, statement, *args):            # between two statements: the connection lives
            if statement.startswith('PRAGMA busy_timeout=') and not statement.endswith('=0'):
                raise KeyboardInterrupt
            return send(conn, statement, *args)
        with monkeypatch.context() as patch:
            patch.setattr(Connection, 'exec_driver_sql', cut)
            with pytest.raises(KeyboardInterrupt):
                try_row_write_lock(s, *store_lock_statements('s'))
        assert _timeout(_raw(s)) == 0                           # both restores were cut off
        s.rollback()
        spy.timeouts.clear()
        take_row_write_lock(s, *store_lock_statements('s'))
        assert spy.timeouts == [core.SQLITE_BUSY_TIMEOUT_MS]


def test_a_snapshot_that_can_no_longer_write_is_busy(tmp_path):
    engine = _sqlite(tmp_path / 'w.db', 'WAL')
    META.create_all(engine)
    with Session(engine) as s, Session(engine) as w:
        s.connection().exec_driver_sql('BEGIN')
        assert _app(s) == []
        w.add(IndexStore(id='s'))
        w.commit()
        assert not try_row_write_lock(s, *store_lock_statements('s'))
        s.rollback()
        assert try_row_write_lock(s, *store_lock_statements('s'))


# --------------------------------------------------------------------------- #
# lock_source
# --------------------------------------------------------------------------- #

def _locks(spy):
    return [q for q in spy.sent if q.startswith('UPDATE') or 'FOR UPDATE' in q]


def test_the_source_lock_as_a_function(engine, spy):
    """One statement per transaction; a retry and a savepoint ask again."""
    with Session(engine) as s:
        memo = None
        for sent, end in ((1, s.commit), (1, s.rollback)):
            for _ in range(3):
                memo = lock_source(s, 's', memo)
            assert len(_locks(spy)) == sent
            assert memo == (s.get_transaction(), None)
            end()
            spy.sent.clear()
        # taken inside a savepoint that is then rolled back: PostgreSQL has let it go
        s.connection()
        point = s.begin_nested()
        memo = lock_source(s, 's', memo)
        point.rollback()
        spy.sent.clear()
        with Session(engine) as other:
            if SERVER:
                assert lock_source(other, 's') is not None
        lock_source(s, 's', memo)
        assert len(_locks(spy)) == (2 if SERVER else 1)


def test_both_front_doors_take_the_same_lock(engine, spy):
    """A ``TupleSource`` write and ``lock_source`` shut each other out."""
    ask = _source_row('s')
    with Session(engine) as a, Session(engine) as b:
        source = TupleSource(a, 's')
        a.rollback()
        spy.sent.clear()
        source.add('user:u', 'member', 'group:g')
        source.add('user:v', 'member', 'group:g')
        assert sum('zanzibar_schema_record' in q for q in _locks(spy)) == 1
        assert not try_row_write_lock(b, *ask)
        b.rollback()
        a.commit()
        lock_source(b, 's')
        assert not try_row_write_lock(a, *ask)


def _source_row(store_id):
    from sqlalchemy import update

    from zanzibar.store.models import SchemaRecord
    return (select(SchemaRecord).where(SchemaRecord.store_id == store_id),
            update(SchemaRecord).where(SchemaRecord.store_id == store_id)
            .values(created_at=SchemaRecord.created_at))


def test_the_pool_in_use_is_an_ordinary_one(engine):
    """The instrument: these tests really have a second connection to ask for."""
    assert isinstance(engine.pool, QueuePool)
    with Session(engine) as s:
        assert side_engine(s) is engine
