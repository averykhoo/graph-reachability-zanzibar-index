"""TK-344 (2026-12-23): two promises the 0.1.4 upgrade note makes, on SQLite and PostgreSQL.

1. ``rebuild_index``, ``build_index`` and ``Store.adopt`` refuse a connection in autocommit
   mode with ``WriteLockUnsafe`` before they change anything. ``rebuild_index`` empties the
   index first; on autocommit nothing can bring it back when the build then fails, and on
   PostgreSQL the default build always failed there (0.1.3: 6 closure rows -> 0).
2. A ``Store`` write that was cut off, rolled back and retried is stored. On 0.1.0 to 0.1.3
   the retry was dropped when the write ended in something that is not an ``Exception``
   (``KeyboardInterrupt``, ``SystemExit``), or when the database could not be reached for
   the Store's own recovery either.

Sabotage evidence (2026-12-23, each alone, reverted; control ``44 passed`` on both databases):

    S1 ``refuse_autocommit`` deleted from ``rebuild_index`` -> ``6 failed, 38 passed``:
         SQLite:     assert ('NoneType', ...tore.id = ?']) == ('WriteLockUnsafe', 6, [])
         PostgreSQL: At index 0 diff: 'ProgrammingError' != 'WriteLockUnsafe'
    S2 deleted from ``build_index`` -> ``6 failed, 38 passed``:
         assert ('NoneType', ...S (?, ?, ?)']) == ('WriteLockUnsafe', 0, [])
    S3 ``assert_read_isolation`` deleted from ``Store.adopt`` (the build inside still refuses,
         too late) -> ``6 failed, 38 passed``:
         At index 2 diff: ['INSERT INTO zanzibar_schema_record (store_id, ...
    S4 ``rebuild_index`` refuses after its DELETEs -> ``6 failed, 38 passed``:
         At index 1 diff: 0 != 6
    S5 ``autocommits`` ignores an open transaction -> SQLite ``6 failed, 38 passed`` (the
         BEGIN-listener tests):
         zanzibar.graphindex.core.WriteLockUnsafe: this connection is in autocommit mode, ...
         (PostgreSQL ``44 passed``: psycopg2 begins by itself, so nothing to ignore there)
    This file against the released 0.1.3 -> ``30 failed, 14 passed`` on both: all 18 autocommit
    tests, and the 12 cut-off writes that ended in KeyboardInterrupt, SystemExit or an
    unreachable server:
         AssertionError: the retried block was dropped: the blocked user is ALLOWED
    (``connection lost, server up`` and ``ordinary failure`` pass there: never affected.)
"""
from __future__ import annotations

import warnings

import pytest
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import shared_engine
from zanzibar import Store, WriteLockUnsafe
from zanzibar.graphindex import Node, stored_pairs
from zanzibar.setengine import RelationTuple, SetEngine
from zanzibar.store import (IndexCursor, SchemaRecord, TupleSource, build_index,
                            rebuild_index, save_schema)

SCHEMA = '''type user
type doc
  relations
    define banned: [user]
    define viewer: [user] but not banned
'''
USERS = ('user:x', 'user:y', 'user:z')


@pytest.fixture
def plain(tmp_path):
    """``create_engine(url)`` and nothing else, as a user writes it: the server when
    ``ZANZIBAR_TEST_DSN`` is set (wiped first), else a SQLite file."""
    wiped = shared_engine(tmp_path, 'wiped.db')
    wiped.dispose()
    url = wiped.url if wiped.dialect.name != 'sqlite' else f'sqlite:///{tmp_path / "plain.db"}'
    engine = create_engine(url)
    SQLModel.metadata.create_all(engine)
    yield engine
    engine.dispose()


# --------------------------------------------------------------------------- #
# 1. autocommit
# --------------------------------------------------------------------------- #

def _prepare(engine, call):
    """What each call starts from: an index in service, a source with no index, or bare
    ``SetEngine`` rows with no schema record."""
    with Session(engine) as s:
        if call == 'rebuild':
            store = Store(s, 'x', schema=SCHEMA)
            for u in USERS:
                store.add_tuple(u, 'viewer', 'doc:1')
        elif call == 'build':
            save_schema(s, 'x', SCHEMA)
            s.commit()
            source = TupleSource(s, 'x')
            for u in USERS:
                source.add(u, 'viewer', 'doc:1')
            s.commit()
        else:
            engine_ = SetEngine(s, 'x', SCHEMA)
            for u in USERS:
                engine_.add_tuple('...', *u.split(':'), 'viewer', 'doc', '1')
            s.commit()


def _call(session, call, bulk):
    if call == 'rebuild':
        rebuild_index(session, 'x', bulk=bulk)
    elif call == 'build':
        build_index(session, 'x', bulk=bulk)
    else:
        Store.adopt(session, 'x', schema=SCHEMA, bulk=bulk)


def _rows(engine):
    """Every stored row of the tables the three calls write, primary keys included, and every
    pair the index holds (``stored_pairs``: node ids, counts and mark, no key of its own)."""
    with Session(engine) as s:
        rows = {m.__name__: sorted(repr(r.model_dump()) for r in s.exec(select(m)).all())
                for m in (Node, IndexCursor, SchemaRecord, RelationTuple)}
        rows['pairs'] = sorted(stored_pairs(s, 'x'))
        return rows


def _auto_engine(plain):
    return Session(create_engine(plain.url, isolation_level='AUTOCOMMIT'))


def _auto_connection(plain):
    return Session(plain.connect().execution_options(isolation_level='AUTOCOMMIT'))


def _auto_driver(plain):
    """Set on the driver's own connection, where SQLAlchemy does not know about it."""
    engine = create_engine(plain.url)

    @event.listens_for(engine, 'connect')
    def _on(dbapi, _rec):
        if engine.dialect.name == 'sqlite':
            dbapi.isolation_level = None
        else:
            dbapi.autocommit = True
    return Session(engine)


CALLS = ['rebuild', 'build', 'adopt']


@pytest.mark.parametrize('how', [_auto_engine, _auto_connection, _auto_driver])
@pytest.mark.parametrize('bulk', [True, False])
@pytest.mark.parametrize('call', CALLS)
def test_autocommit_is_refused_before_anything_changes(plain, call, bulk, how):
    _prepare(plain, call)
    before = _rows(plain)
    assert bool(before['pairs']) is (call == 'rebuild')      # the instrument
    with how(plain) as s:
        writes = []

        @event.listens_for(s.get_bind(), 'before_cursor_execute')
        def _note(_conn, _cur, statement, *_a):
            if statement.lstrip()[:6].upper() in ('INSERT', 'UPDATE', 'DELETE'):
                writes.append(statement)
        refused = None
        try:
            _call(s, call, bulk)
        except Exception as exc:                            # noqa: BLE001 - reported below
            refused = exc
    after = _rows(plain)
    assert (type(refused).__name__, len(after['pairs']), writes[:1]) == \
        ('WriteLockUnsafe', len(before['pairs']), [])
    assert isinstance(refused, WriteLockUnsafe) and 'rollback() undoes nothing' in str(refused)
    assert after == before
    with Session(plain) as s:                               # and the remedy works
        _call(s, call, bulk)
        assert Store(s, 'x').check(USERS[0], 'viewer', 'doc:1') is True


@pytest.mark.parametrize('bulk', [True, False])
@pytest.mark.parametrize('call', CALLS)
def test_a_begin_listener_is_a_real_transaction(plain, call, bulk):
    """``isolation_level=None`` plus ``BEGIN`` is SQLAlchemy's own recipe for SQLite."""
    if plain.dialect.name != 'sqlite':
        event.listen(plain, 'begin', lambda conn: None)     # psycopg2 begins by itself
    else:
        plain.dispose()
        event.listen(plain, 'connect',
                     lambda dbapi, _rec: setattr(dbapi, 'isolation_level', None))
        event.listen(plain, 'begin', lambda conn: conn.exec_driver_sql('BEGIN'))
    _prepare(plain, call)
    with Session(plain) as s:
        _call(s, call, bulk)
        assert Store(s, 'x').check(USERS[0], 'viewer', 'doc:1') is True


# --------------------------------------------------------------------------- #
# 2. a Store write that was cut off
# --------------------------------------------------------------------------- #

class _Down:
    """The database: a cut at one point, and optionally unreachable from then on."""

    def __init__(self, engine, exc, where, stays_down):
        self.exc, self.where, self.stays_down = exc, where, stays_down
        self.armed = self.down = False
        event.listen(engine, 'commit', self._commit)
        event.listen(engine, 'before_cursor_execute', self._statement)

    def _cut(self):
        self.armed, self.down = False, self.stays_down
        raise self.exc

    def _commit(self, _conn):
        if self.armed and self.where == 'commit':
            self._cut()

    def _statement(self, _conn, _cur, statement, *_a):
        if self.down:
            raise OperationalError(statement, None, Exception('server is down'))
        if self.armed and statement.startswith(self.where):
            self._cut()


CUTS = {
    'KeyboardInterrupt': (KeyboardInterrupt(), False),
    'SystemExit': (SystemExit(), False),
    'connection lost, server unreachable': (
        OperationalError('COMMIT', None, Exception('server closed the connection')), True),
    # these two were never lost, on 0.1.3 either
    'connection lost, server up': (
        OperationalError('COMMIT', None, Exception('server closed the connection')), False),
    'ordinary failure': (RuntimeError('boom'), False),
}


@pytest.mark.parametrize('where', ['commit', 'INSERT INTO zanzibar_tuple_log'])
@pytest.mark.parametrize('sync', [True, False], ids=['sync', 'async'])
@pytest.mark.parametrize('cut', list(CUTS))
def test_a_retried_block_is_stored_after_a_cut_off_store_write(plain, cut, sync, where):
    exc, stays_down = CUTS[cut]
    session = Session(plain)
    store = Store(session, 'x', schema=SCHEMA, sync=sync)
    store.add_tuple('user:bob', 'viewer', 'doc:1')
    db = _Down(plain, exc, where, stays_down)
    db.armed = True
    with pytest.raises(type(exc)):
        store.add_tuple('user:bob', 'banned', 'doc:1')
    assert db.armed is False                                # the instrument: it was cut
    db.down = False
    session.rollback()
    store.add_tuple('user:bob', 'banned', 'doc:1')          # returns a token either way
    session.close()
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        reopened = Store(Session(plain), 'x', sync=sync)
    if not sync:
        reopened.catch_up()
    allowed = reopened.check('user:bob', 'viewer', 'doc:1')
    reopened.session.close()
    assert allowed is False, 'the retried block was dropped: the blocked user is ALLOWED'
