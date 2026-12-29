"""A read of several statements that writers keep moving is made once where none can move it
(``core.one_state``): PostgreSQL locks the store row ``FOR SHARE`` in a savepoint, SQLite keeps
one snapshot. Invariant: the caller's transaction and objects stay as they were.

Rows: TK-387. Design: docs/tk380-rebuild-span-2026-12-27.md. The server-only tests are deleted
at module end without ``ZANZIBAR_TEST_DSN``.

Sabotage (2026-12-28; ``core.py::one_state`` unless said; "server" on PostgreSQL 16):

* no ``with_for_update`` (server): ``assert (None is None and False)`` (``_busy``), and with
  ``[locked]`` ``15 of 15 reads torn under the lock``;
* released without ``ROLLBACK TO SAVEPOINT``: the statements a failing read ends with differ
  (``test_a_read_that_raises_releases``), and the block's lock stays (server);
* without ``session.no_autoflush``: ``assert [] == [4]``;
* ``session.begin_nested()`` in the block: ``assert [] == ['pending']`` (it flushes);
* SQLite without the savepoint: ``AssertionError: committed``;
* no release on an exception: ``test_a_read_that_raises_releases``;
* the refusal of the lock not caught (server): ``permission denied for table zanzibar_store``;
* autocommit not looked for (server): ``SAVEPOINT can only be used in transaction blocks``;
* ``Store.check`` / ``check_many`` without the fallback: ``_KeptMoving ... during each of 10
  attempts``;
* ``past_index`` not looked at in ``_catch_up_for_fallback`` (both): ``assert True is False``
  (``check(..., at_least=t)`` after a revoke; async, the patched refusal and ``lock_timeout``).
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import closing, contextmanager

import pytest
from sqlalchemy import Integer, String, create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlmodel import Session

from tests.dbengine import (another_engine, rdbms_dsn, rdbms_required, server_engine,
                            shared_engine)
from tests.test_tk380_rebuild_span import MOVED, SCHEMA, A, t
from zanzibar.graphindex import wildcard as wildcard_module
from zanzibar.graphindex.core import one_state
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.store import Store

pytestmark = pytest.mark.filterwarnings('ignore')

SERVER = rdbms_dsn() is not None or rdbms_required()


class _Base(DeclarativeBase):
    pass


class Note(_Base):
    """A table of the caller's own."""
    __tablename__ = 'callers_note'
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    body: Mapped[str] = mapped_column(String)


def _world(tmp_path, name='tk387.db'):
    engine = shared_engine(tmp_path, name)
    _Base.metadata.create_all(engine)
    with Session(engine) as s:
        store = Store(s, 'src', schema=SCHEMA)
        for raw in A:
            store.add_tuple(*raw)
        s.add(Note(id=1, body='as loaded'))
        s.commit()
    return engine


@pytest.fixture
def engine(tmp_path):
    built = _world(tmp_path)
    yield built
    built.dispose()


def _contended(monkeypatch):
    """Every attempt is discarded: the position differs each time it is asked."""
    moves = iter(range(10_000))
    monkeypatch.setattr(wildcard_module.WildcardIndex, '_position', lambda _self: next(moves))


def _group(store):
    return sorted(store.result_keys(store.lookup('member', 'group', 'g')))


@contextmanager
def _cannot_hold(_session, _store_id):
    yield 'held off by this test'


# --------------------------------------------------------------------------- #
# the caller's transaction and objects
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('autoflush', [False, True])
def test_the_callers_objects_and_writes_stay(engine, monkeypatch, autoflush):
    """A held and changed object, a pending one and a write of this transaction are there
    after a lookup that went the locked way, and are committed by the caller's commit."""
    with Session(engine, autoflush=autoflush) as session:
        store = Store(session, 'src')
        quiet = _group(store)
        session.commit()
        session.execute(text("insert into callers_note values (2, 'written')"))
        held = session.get(Note, 1)
        held.body = 'changed'
        session.add(Note(id=3, body='pending'))
        _contended(monkeypatch)
        went = []

        def heard(_conn, _cursor, statement, *_):
            if statement.startswith('SAVEPOINT zanzibar_one_state'):
                went.append(True)
        event.listen(engine, 'before_cursor_execute', heard)
        try:
            assert _group(store) == quiet
        finally:
            event.remove(engine, 'before_cursor_execute', heard)
        assert went, 'the lookup never went the locked way'
        assert held.body == 'changed' and not inspect(held).expired
        assert [n.body for n in session.new] == ([] if autoflush else ['pending'])
        session.commit()
    with Session(engine) as session:
        assert [(n.id, n.body) for n in session.query(Note).order_by(Note.id)] == [
            (1, 'changed'), (2, 'written'), (3, 'pending')]


def test_nothing_is_flushed_inside_the_block(engine):
    """A flush in there would be rolled back with the savepoint while the session took the row
    for stored: it must not happen."""
    with Session(engine) as session:
        with one_state(session, 'src') as why:
            assert why is None
            session.add(Note(id=4, body='made inside'))
            session.query(Note).all()                   # would autoflush
        assert [n.id for n in session.new] == [4]
        session.commit()
    with Session(engine) as session:
        assert session.get(Note, 4) is not None


def test_a_read_that_raises_releases(engine, monkeypatch):
    """The error of the locked read comes out as it is; the savepoint and the lock are gone."""
    said = []
    with Session(engine) as session:
        store = Store(session, 'src')
        _contended(monkeypatch)
        calls = iter(range(10_000))

        def fails(*_):
            if next(calls) >= wildcard_module.TRIES_BEFORE_LOCK:
                raise RuntimeError('in the locked read')
            return set()
        monkeypatch.setattr(wildcard_module.WildcardIndex, '_lookup_reverse', fails)
        event.listen(engine, 'before_cursor_execute',
                     lambda _c, _cur, statement, *_a: said.append(statement))
        with pytest.raises(RuntimeError, match='in the locked read'):
            store.widx.lookup_reverse('can_view', 'doc', '1')
        assert said[-2:] == ['ROLLBACK TO SAVEPOINT zanzibar_one_state',
                             'RELEASE SAVEPOINT zanzibar_one_state']
        if SERVER:
            _free(engine)
        assert not store.widx._guarded.on


# --------------------------------------------------------------------------- #
# Store.check does not refuse for writers
# --------------------------------------------------------------------------- #

def test_a_check_of_a_moved_userset_is_answered_by_the_set_engine(tmp_path, monkeypatch):
    """The index refuses (writers that cannot be held off); ``check`` and ``check_many``
    answer from the set engine, and do not raise."""
    built = shared_engine(tmp_path, 'tk387moved.db')
    yes, no = t('folder:f#viewer', 'a', 'page:p'), t('folder:f#base', 'a', 'page:p')
    try:
        with Session(built) as session:
            store = Store(session, 'src', schema=MOVED)
            store.add_tuple(*t('folder:f#viewer', 'a', 'page:p'))
            store.add_tuple(*t('folder:f', 'parent', 'page:p'))
            quiet = store.check_many([yes, no])
            _contended(monkeypatch)
            monkeypatch.setattr(wildcard_module, 'one_state', _cannot_hold)
            with pytest.raises(StaleLookupIds):
                store.widx.check(*no)                   # the index does refuse
            assert [store.check(*yes), store.check(*no)] == quiet
            assert store.check_many([yes, no]) == quiet
    finally:
        built.dispose()


def _revoked_behind_the_evaluator(engine, reading, *, sync):
    """A store that holds a token, then another instance revokes and applies: the index is past
    the token and this store's set engine is not."""
    other = another_engine(engine)
    session = Session(reading)
    store = Store(session, 'src', schema=MOVED, sync=sync)
    store.add_tuple('folder:f#viewer', 'a', 'page:p')
    token = store.add_tuple('folder:f', 'parent', 'page:p')
    store.catch_up()
    asked = ('folder:f#base', 'a', 'page:p')
    store.source.catch_up_evaluator()
    assert store.check(*asked, at_least=token) is True
    session.commit()
    with Session(other) as s:
        writer = Store(s, 'src', sync=sync)
        writer.remove_tuple('folder:f#viewer', 'a', 'page:p')
        writer.catch_up()
        s.commit()
    other.dispose()
    session.rollback()
    assert store.source.evaluator_watermark >= token
    return session, store, asked, token


@pytest.mark.parametrize('sync', [True, False])
def test_the_fallback_of_a_refused_read_is_as_new_as_the_index(tmp_path, monkeypatch, sync):
    """``check(at_least=t)`` answered by the set engine because the index could not be read
    does not allow what the index had already applied as revoked."""
    built = shared_engine(tmp_path, f'tk387fallback{sync}.db')
    session, store, asked, token = _revoked_behind_the_evaluator(built, built, sync=sync)
    try:
        _contended(monkeypatch)
        monkeypatch.setattr(wildcard_module, 'one_state', _cannot_hold)
        assert store.check(*asked, at_least=token) is False
        assert store.check_many([asked], at_least=token) == [False]
    finally:
        session.close()
        built.dispose()


def test_server_the_same_refused_by_a_lock_timeout(tmp_path, monkeypatch):
    """The refusal by the server itself: a writer holds the store row past ``lock_timeout``."""
    built = shared_engine(tmp_path, 'tk387timeout.db')
    reading = server_engine(built.url, connect_args={'options': '-c lock_timeout=200ms'})
    session, store, asked, token = _revoked_behind_the_evaluator(built, reading, sync=False)
    try:
        _contended(monkeypatch)
        with built.connect() as holder:
            holder.exec_driver_sql("select 1 from zanzibar_store_v2 where id = 'src' for update")
            with pytest.raises(StaleLookupIds, match='lock_timeout'):
                store.widx.check('base', 'folder', 'f', 'a', 'page', 'p')
            assert store.check(*asked, at_least=token) is False
            assert store.check_many([asked], at_least=token) == [False]
            holder.rollback()
    finally:
        session.close()
        reading.dispose()
        built.dispose()


# --------------------------------------------------------------------------- #
# SQLite: the savepoint alone is one state
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('listener', [False, True], ids=['driver', 'begin listener'])
@pytest.mark.parametrize('journal', ['delete', 'wal'])
def test_sqlite_holds_one_state(tmp_path, journal, listener):
    """A commit between two reads inside the block is not seen (WAL) or cannot be made
    (rollback journal). The commit empties the pair tables of both forms, and must empty
    something.

    SABOTAGE, 2026-12-29, ``core.one_state`` yields without its ``SAVEPOINT`` on SQLite, run of
    this test: ``2 failed, 2 passed, 7 deselected``
    (``[delete-driver]`` and ``[wal-driver]``)."""
    path = str(tmp_path / 'tk387s.db')
    writer = sqlite3.connect(path, timeout=0.2, isolation_level=None)
    writer.execute(f'pragma journal_mode={journal}')
    writer.close()
    built = create_engine(f'sqlite:///{path}')
    if listener:
        event.listen(built, 'connect', lambda c, _: setattr(c, 'isolation_level', None))
        event.listen(built, 'begin', lambda c: c.exec_driver_sql('BEGIN'))
    from sqlmodel import SQLModel
    SQLModel.metadata.create_all(built)
    with Session(built) as s:
        store = Store(s, 'src', schema=SCHEMA)
        for raw in A:
            store.add_tuple(*raw)

    def empty_the_pairs():
        with closing(sqlite3.connect(path, timeout=0.2)) as other:
            try:
                with other:
                    removed = sum(other.execute(f'delete from zanzibar_{table}_v2').rowcount
                                  for table in ('edge', 'reach_out', 'reach_in', 'reach_where'))
                    assert removed > 0, 'there was nothing to change between the two reads'
            except sqlite3.OperationalError as exc:
                return str(exc)
        return 'committed'
    try:
        with Session(built) as session:
            store = Store(session, 'src')
            session.commit()
            with one_state(session, 'src') as why:
                assert why is None
                first = _group(store)
                wrote = empty_the_pairs()
                assert first and _group(store) == first, wrote
            assert wrote == ('committed' if journal == 'wal' else 'database is locked')
    finally:
        built.dispose()


# --------------------------------------------------------------------------- #
# PostgreSQL: the lock
# --------------------------------------------------------------------------- #

def _free(engine):
    """No one holds the store row: a writer's lock is had at once."""
    with engine.connect() as other:
        other.exec_driver_sql("select 1 from zanzibar_store_v2 where id = 'src' for update nowait")
        other.rollback()


def _busy(engine):
    with engine.connect() as other:
        try:
            other.exec_driver_sql("select 1 from zanzibar_store_v2 where id = 'src' for update nowait")
        except Exception as exc:                        # noqa: BLE001 - the driver's error
            return 'could not obtain lock' in str(exc)
        finally:
            other.rollback()
    return False


def test_server_the_block_holds_off_writers_and_then_lets_go(engine):
    with Session(engine) as session:
        with one_state(session, 'src') as why:
            assert why is None and _busy(engine)
        _free(engine)                                   # the transaction is still open
        assert session.in_transaction()


def test_server_a_caller_that_holds_the_store_lock_keeps_it(engine):
    with Session(engine) as session:
        session.execute(text("select 1 from zanzibar_store_v2 where id = 'src' for update"))
        with one_state(session, 'src') as why:
            assert why is None
        assert _busy(engine), 'the block gave the caller\'s own lock away'
        session.rollback()


@pytest.mark.parametrize('case', ['privilege', 'read only', 'lock timeout', 'autocommit'])
def test_server_where_the_row_cannot_be_locked_it_says_why(engine, monkeypatch, case):
    """``StaleLookupIds`` with the reason, never the server's own error, and the transaction
    can still be used."""
    other = holder = None
    options: dict = {}
    if case == 'privilege':
        with engine.begin() as c:
            c.exec_driver_sql('drop role if exists tk387_reader')
            c.exec_driver_sql("create role tk387_reader login password 'x'")
            c.exec_driver_sql('grant usage on schema public to tk387_reader')
            c.exec_driver_sql('grant select on all tables in schema public to tk387_reader')
        url = engine.url.set(username='tk387_reader', password='x')
        other = server_engine(url.render_as_string(hide_password=False))
    elif case == 'read only':
        options = {'connect_args': {'options': '-c default_transaction_read_only=on'}}
    elif case == 'lock timeout':
        options = {'connect_args': {'options': '-c lock_timeout=200ms'}}
        holder = engine.connect()
        holder.exec_driver_sql("select 1 from zanzibar_store_v2 where id = 'src' for update")
    said = {'privilege': 'no UPDATE privilege', 'read only': 'read only',
            'lock timeout': 'lock_timeout', 'autocommit': 'autocommit'}[case]
    reads = other or (server_engine(engine.url, **options) if options else engine)
    try:
        with Session(engine) as owner:
            store = Store(owner, 'src')                 # opened where it may be
            quiet = _group(store)
        with Session(reads) as session:
            if case == 'autocommit':
                session.connection(execution_options={'isolation_level': 'AUTOCOMMIT'})
                with one_state(session, 'src') as why:
                    assert said in why
                return
            store.widx.idx.session = session
            _contended(monkeypatch)
            with pytest.raises(StaleLookupIds, match=said):
                store.widx.lookup('member', 'group', 'g')
            assert session.execute(text('select count(*) from zanzibar_node_v2')).scalar()
    finally:
        if holder is not None:
            holder.close()
        if other is not None:
            other.dispose()
            with engine.begin() as c:
                c.exec_driver_sql('drop owned by tk387_reader')
                c.exec_driver_sql('drop role tk387_reader')
    assert quiet


@pytest.mark.parametrize('locked', [True, False], ids=['locked', 'control'])
def test_server_a_writer_thread_cannot_tear_the_locked_read(engine, monkeypatch, locked):
    """A writer moves a group's grant between doc 4 and doc 2 as fast as it can; a read of two
    statements under the lock sees one of them. ``control``: the same with no lock, torn."""
    wanted = 15
    reads = another_engine(engine)
    event.listen(reads, 'after_cursor_execute', lambda *_: time.sleep(.03))
    stop, moved, errors = threading.Event(), [], []
    here, there = t('group:g#member', 'viewer', 'doc:4'), t('group:g#member', 'viewer', 'doc:2')

    def write():
        try:
            with Session(engine) as s:
                store = Store(s, 'src', paranoia=0)
                on = True
                while not stop.is_set():
                    gone, come = (here, there) if on else (there, here)
                    store.source.remove(*gone)          # one transaction, one commit
                    store.source.add(*come)
                    s.commit()
                    store.catch_up()
                    on = not on
                    moved.append(True)
        except Exception as exc:                        # noqa: BLE001 - reported below
            errors.append(exc)
    monkeypatch.setattr(wildcard_module, 'TRIES_BEFORE_LOCK', 0)
    if not locked:
        @contextmanager
        def no_lock(_session, _store_id):
            yield None
        monkeypatch.setattr(wildcard_module, 'one_state', no_lock)
    writer = threading.Thread(target=write)
    try:
        with Session(reads) as session:
            store = Store(session, 'src', paranoia=0)

            def twice():
                first = store.widx.lookup('member', 'group', 'g').node_ids
                return set(first), set(store.widx.lookup('member', 'group', 'g').node_ids)
            writer.start()
            while not moved and not errors:
                time.sleep(.01)
            torn, states = 0, []
            for _ in range(wanted):
                session.rollback()
                first, second = store.widx._at_one_moment(twice)
                torn += first != second
                states.append(len(first))
            count = len(moved)
    finally:
        stop.set()
        writer.join(60)
        reads.dispose()
    assert not errors, errors
    assert count > 3, f'the writer hardly ran: {count}'
    if locked:
        assert torn == 0, f'{torn} of {wanted} reads torn under the lock'
    else:
        assert torn > 0, 'nothing torn without the lock: this test shows nothing'


if rdbms_dsn() is None and not rdbms_required():
    del test_server_the_block_holds_off_writers_and_then_lets_go
    del test_server_a_caller_that_holds_the_store_lock_keeps_it
    del test_server_where_the_row_cannot_be_locked_it_says_why
    del test_server_a_writer_thread_cannot_tear_the_locked_read
    del test_server_the_same_refused_by_a_lock_timeout
