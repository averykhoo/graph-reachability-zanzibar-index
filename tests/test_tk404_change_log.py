"""The change log (``zanzibar_delta_outbox_v2``) is a per-store setting, off unless
``set_change_log`` turned it on. This module runs as shipped (``CHANGE_LOG = False``): a new
database has no log table and everything answers as the oracle does without one; each switch
leaves the ``SNAPSHOT`` row that stops a follower; and a writer or a build in flight meets a
switch safely. On SQLite files, and on PostgreSQL where a DSN is set.

Sabotages (SQLite, 29 tests), each seen red:

* rows sent whatever the setting (``Overlay._send_flips``): 23 failed,
  ``OperationalError: no such table: zanzibar_delta_outbox_v2``;
* no marker on the first switch-on: 5 failed, ``assert [] == ['SNAPSHOT']``;
* no marker on switch-off: 2 failed, ``assert [] == ['SNAPSHOT']`` and ``assert 10 > 10``;
* no marker on switch-on of an emptied index that had the log before: 1 failed,
  ``assert [] == ['SNAPSHOT']``;
* the guard not comparing flips with what the cascade heard: 2 failed,
  ``Failed: DID NOT RAISE InvariantViolation``;
* the setting kept across transactions: 5 failed, ``assert 'ADDED' in []``;
* ``change_log`` mapped on ``IndexStore``: 1 failed, ``assert False is True`` (an ORM merge
  switched the log off).
"""
# TK-404 step 3, docs/tk404-change-log-off-plan-2026-12-30.md (DEC-49).

from __future__ import annotations

import threading

import pytest
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.exc import DBAPIError
from sqlmodel import Session, SQLModel

from tests.dbengine import another_engine, rdbms_dsn, rdbms_required, shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import (IndexStore, ReachabilityIndex, change_log_metadata,
                                 prune_outbox)
from zanzibar.graphindex import invariants
from zanzibar.graphindex.invariants import (InvariantViolation, check_invariants,
                                            install_paranoia)
from zanzibar.graphindex.models import OUTBOX_SNAPSHOT
from zanzibar.graphindex.outbox import drain_deltas, outbox_rows, outbox_watermark
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.schema import parse_openfga_schema
from zanzibar.graphindex.core import WriteLockUnsafe
from zanzibar.schema.errors import SnapshotRequired
from zanzibar.store import (Store, TupleSource, build_index, rebuild_index, save_schema,
                            set_change_log)
from zanzibar.store import build
from zanzibar.store.models import SchemaRecord
from zanzibar.store.schema_io import missing_tables

#: Read by ``tests/conftest.py``: this module gets what a user gets.
CHANGE_LOG = False

LOG = 'zanzibar_delta_outbox_v2'

SCHEMA = '''
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, group#member]
type doc
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define shared: [user, user:*, group#member] or viewer from parent
    define viewer: shared but not banned
    define editor: viewer and shared
'''

#: ``(op, user, relation, object)``. Grants, a wildcard, a TTU, bans that take derived
#: access away and give it back, and removals.
OPS = [
    ('add', 'user:a', 'member', 'group:g'),
    ('add', 'group:g#member', 'shared', 'doc:d'),
    ('add', 'user:b', 'viewer', 'folder:f'),
    ('add', 'folder:f', 'parent', 'doc:d'),
    ('add', 'user:*', 'shared', 'doc:e'),
    ('add', 'user:a', 'banned', 'doc:d'),
    ('add', 'group:g#member', 'banned', 'doc:e'),
    ('remove', 'user:a', 'banned', 'doc:d'),
    ('add', 'user:b', 'banned', 'doc:d'),
    ('remove', 'group:g#member', 'shared', 'doc:d'),
    ('add', 'user:b', 'member', 'group:g'),
    ('remove', 'group:g#member', 'banned', 'doc:e'),
]


def _tuple(user: str, relation: str, obj: str) -> OracleTuple:
    head, _, predicate = user.partition('#')
    s_type, s_name = head.split(':')
    o_type, o_name = obj.split(':')
    return OracleTuple(predicate or '...', s_type, s_name, relation, o_type, o_name)


def _grid():
    for who in ('a', 'b', 'nobody'):
        for doc in ('d', 'e'):
            for relation in ('shared', 'banned', 'viewer', 'editor'):
                yield ('...', 'user', who, relation, 'doc', doc)


def _expected(present) -> dict:
    oracle = Oracle(SCHEMA, list(present))
    return {q: oracle.check(*q) for q in _grid()}


def _answers(store: Store) -> dict:
    return {q: store.check(*q) for q in _grid()}


def _lookups(store: Store) -> list:
    out = []
    for res in ([store.lookup(f'user:{u}') for u in ('a', 'b')]
                + [store.lookup_reverse(r, 'doc', d)
                   for r in ('viewer', 'editor') for d in ('d', 'e')]):
        out.append((sorted(store.result_keys(res)), sorted(map(str, res.markers)),
                    sorted(store.excluded_keys(res))))
    return out


def _apply(store: Store, present: set, op, user, relation, obj) -> None:
    (store.add_tuple if op == 'add' else store.remove_tuple)(user, relation, obj)
    (present.add if op == 'add' else present.discard)(_tuple(user, relation, obj))


def _tables(engine) -> set[str]:
    return set(inspect(engine).get_table_names())


def _flag(engine, store_id: str) -> bool:
    table = IndexStore.__table__                          # type: ignore[attr-defined]
    with engine.connect() as conn:
        return conn.execute(select(table.c.change_log).where(table.c.id == store_id)).scalar()


def _actions(session: Session, store_id: str, after: int = 0) -> list[str]:
    """Every row of the store above ``after``, read past the refusal of the public readers."""
    log = change_log_metadata.tables[LOG]
    got = [r[0] for r in session.connection().execute(
        select(log.c.action).where(log.c.store_id == store_id, log.c.id > after)
        .order_by(log.c.id))]
    session.commit()
    return got


def _watermark(session: Session, store_id: str = 's') -> int:
    wm = outbox_watermark(session, store_id)
    session.commit()
    return wm


@pytest.fixture
def engine(tmp_path):
    engine = shared_engine(tmp_path, 'log.db')
    yield engine
    engine.dispose()


# ---------------------------------------------------------------------------
# The shipped default
# ---------------------------------------------------------------------------

def test_a_new_database_has_no_log_table(engine):
    assert LOG not in _tables(engine)
    assert list(change_log_metadata.tables) == [LOG]
    assert LOG not in SQLModel.metadata.tables
    with Session(engine) as session:
        assert missing_tables(session) == []


@pytest.mark.parametrize('paranoia', ['off', 'residue', 'full', 'fixpoint'])
@pytest.mark.parametrize('sync', [True, False], ids=['sync', 'async'])
def test_everything_answers_without_a_log_table(engine, sync, paranoia):
    present: set = set()
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, sync=sync, paranoia=paranoia)
        for op in OPS:
            _apply(store, present, *op)
            if not sync:
                store.catch_up()
            assert _answers(store) == _expected(present), op
        before = _lookups(store)
        session.commit()
        for bulk in (True, False):
            rebuild_index(session, 's', bulk=bulk)
            assert _answers(store) == _expected(present), bulk
            assert _lookups(store) == before, bulk
            session.commit()
        for bulk, index in ((True, 'x'), (False, 'y')):
            _cursor, widx, _rules = build_index(session, 's', index_store_id=index, bulk=bulk)
            assert {q: widx.check(*q) for q in _grid()} == _expected(present), bulk
            session.commit()
    assert LOG not in _tables(engine)


@pytest.mark.parametrize('reader', [
    lambda s: outbox_watermark(s, 's'), lambda s: outbox_rows(s, 's'),
    lambda s: drain_deltas(s, 's'), lambda s: prune_outbox(s, 's', 100),
], ids=['watermark', 'rows', 'drain', 'prune'])
def test_a_reader_of_a_log_that_was_never_on_gets_the_databases_error(engine, reader):
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA).add_tuple('user:a', 'shared', 'doc:d')
        with pytest.raises(DBAPIError, match=LOG):
            reader(session)


def test_an_orm_write_of_the_store_row_keeps_the_setting(engine):
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA)
        set_change_log(session, 's', True)
        session.merge(IndexStore(id='s', description='renamed'))
        session.commit()
        assert _flag(engine, 's') is True


if rdbms_dsn() is not None or rdbms_required():
    def test_a_role_without_rights_on_the_log_writes_a_store_that_has_it_off(engine):
        with Session(engine) as session:
            Store(session, 'logged', schema=SCHEMA)
            Store(session, 's', schema=SCHEMA)
            set_change_log(session, 'logged', True)          # the table exists
        with engine.begin() as conn:
            conn.exec_driver_sql('DROP ROLE IF EXISTS zanzibar_no_log')
            conn.exec_driver_sql('CREATE ROLE zanzibar_no_log')
            conn.exec_driver_sql('GRANT ALL ON SCHEMA public TO zanzibar_no_log')
            conn.exec_driver_sql(
                'GRANT ALL ON ALL TABLES IN SCHEMA public TO zanzibar_no_log')
            conn.exec_driver_sql(
                'GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO zanzibar_no_log')
            conn.exec_driver_sql(f'REVOKE ALL ON {LOG} FROM zanzibar_no_log')
        limited = another_engine(engine)

        @event.listens_for(limited, 'connect')
        def _as_the_role(dbapi, _record):
            with dbapi.cursor() as cursor:
                cursor.execute('SET ROLE zanzibar_no_log')
            dbapi.commit()

        try:
            present: set = set()
            with Session(limited) as session:
                store = Store(session, 's', paranoia='full')
                for op in OPS:
                    _apply(store, present, *op)
                assert _answers(store) == _expected(present)
                session.commit()
                rebuild_index(session, 's')
                with pytest.raises(DBAPIError, match='permission denied'):
                    outbox_watermark(session, 'logged')
        finally:
            limited.dispose()
            with engine.begin() as conn:
                conn.exec_driver_sql('DROP OWNED BY zanzibar_no_log')
                conn.exec_driver_sql('DROP ROLE zanzibar_no_log')


# ---------------------------------------------------------------------------
# The checker with the log off
# ---------------------------------------------------------------------------

def test_the_full_tier_needs_no_log(engine):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('user:a', 'shared', 'doc:d')
        info = parse_openfga_schema(SCHEMA).schema_info
        check_invariants(session, 's', info)                # I10 is not checked
        session.commit()


@pytest.mark.parametrize('on', [False, True], ids=['log-off', 'log-on'])
@pytest.mark.parametrize('lost', ['all', 'the newest'])
def test_a_flip_the_cascade_is_not_told_of_fails_the_commit(engine, monkeypatch, lost, on):
    """The pairs the cascade's memory took in are what the full tier holds against the pairs
    the write changed. With the log on the rows are all there, so only this check sees it."""
    real = Overlay._feed

    def feed(self: Overlay) -> None:
        if lost == 'the newest' and len(self.flips) > self.fed:
            keep = self.flips.pop()
            real(self)
            self.flips.append(keep)
            self.fed = len(self.flips)
        else:
            self.fed = len(self.flips)

    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('group:g#member', 'shared', 'doc:d')
        session.commit()
        if on:
            set_change_log(session, 's', True)
        monkeypatch.setattr(Overlay, '_feed', feed)
        with pytest.raises(InvariantViolation,
                           match='closure flip not reported to the cascade'):
            store.add_tuple('user:a', 'member', 'group:g')


# ---------------------------------------------------------------------------
# Switching
# ---------------------------------------------------------------------------

def test_the_switches_and_what_a_follower_is_told(engine):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA)
        store.add_tuple('user:a', 'shared', 'doc:d')

        set_change_log(session, 's', False)                  # off already: nothing at all
        assert LOG not in _tables(engine)

        set_change_log(session, 's', True)                   # first on, of a full index
        assert LOG in _tables(engine) and _flag(engine, 's') is True
        assert _actions(session, 's') == [OUTBOX_SNAPSHOT]
        with pytest.raises(SnapshotRequired):
            drain_deltas(session, 's')
        session.rollback()
        first = _watermark(session)

        store.add_tuple('user:b', 'shared', 'doc:d')
        assert drain_deltas(session, 's', first)             # a follower gets the changes
        set_change_log(session, 's', True)                   # on already: nothing
        assert OUTBOX_SNAPSHOT not in _actions(session, 's', first)
        held = _watermark(session)

        set_change_log(session, 's', False)
        assert _flag(engine, 's') is False
        assert _actions(session, 's', held) == [OUTBOX_SNAPSHOT]
        with pytest.raises(SnapshotRequired):
            outbox_rows(session, 's', held)
        session.rollback()
        off = _watermark(session)
        store.add_tuple('user:a', 'banned', 'doc:d')
        assert _actions(session, 's', off) == []             # no more rows
        assert drain_deltas(session, 's', off) == []
        session.commit()

        set_change_log(session, 's', True)
        assert _actions(session, 's', off) == [OUTBOX_SNAPSHOT]
        with pytest.raises(SnapshotRequired):
            drain_deltas(session, 's', held)
        session.rollback()
        assert prune_outbox(session, 's', _watermark(session)) > 0
        session.commit()
        assert _actions(session, 's') == [OUTBOX_SNAPSHOT]   # kept for a reader at 0


def test_a_first_switch_of_an_empty_index_writes_no_row_a_later_one_does(engine):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA)
        set_change_log(session, 's', True)
        assert drain_deltas(session, 's') == []
        session.commit()
        store.add_tuple('user:a', 'shared', 'doc:d')
        store.remove_tuple('user:a', 'shared', 'doc:d')      # empty again, but followed
        held = _watermark(session)
        set_change_log(session, 's', False)
        off = _watermark(session)
        assert off > held
        set_change_log(session, 's', True)
        assert _actions(session, 's', off) == [OUTBOX_SNAPSHOT]


def test_a_rebuild_keeps_the_setting(engine):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA)
        store.add_tuple('user:a', 'shared', 'doc:d')
        set_change_log(session, 's', True)
        for bulk in (True, False):
            held = _watermark(session)
            rebuild_index(session, 's', bulk=bulk)
            assert _flag(engine, 's') is True
            assert OUTBOX_SNAPSHOT in _actions(session, 's', held), bulk
        wm = _watermark(session)
        store.add_tuple('user:b', 'shared', 'doc:d')
        assert drain_deltas(session, 's', wm)


def test_the_marker_goes_above_the_head_of_a_0_1_outbox(engine):
    with engine.begin() as conn:
        conn.exec_driver_sql('create table zanzibar_delta_outbox (id integer primary key)')
        conn.exec_driver_sql('insert into zanzibar_delta_outbox values (500)')
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA)                   # an empty index
        set_change_log(session, 's', True)
        with pytest.raises(SnapshotRequired) as refused:
            drain_deltas(session, 's', 500)
        assert refused.value.built_at > 500


def test_an_index_that_does_not_exist_and_bad_arguments_are_refused(engine):
    with Session(engine) as session:
        with pytest.raises(ValueError, match='no graph index'):
            set_change_log(session, 's', True)
        with pytest.raises((TypeError, ValueError)):
            set_change_log(session, 's', 1)                  # type: ignore[arg-type]
        with pytest.raises((TypeError, ValueError)):
            set_change_log(None, 's', True)                  # type: ignore[arg-type]
        session.add(IndexStore(id='pending'))
        with pytest.raises(ValueError, match='clean session'):
            set_change_log(session, 'pending', True)
    assert LOG not in _tables(engine)


@pytest.mark.parametrize('sync', [True, False], ids=['sync', 'async'])
def test_a_writer_that_lives_on_follows_a_switch_made_elsewhere(engine, sync):
    """One ``Store`` on its own session, as another process has it; the switches are made
    through a second engine."""
    other = another_engine(engine)
    try:
        with Session(engine) as session, Session(other) as admin:
            store = Store(session, 's', schema=SCHEMA, sync=sync)

            def write(user: str) -> list[str]:
                after = _watermark(admin) if LOG in _tables(engine) else 0
                admin.commit()
                store.add_tuple(user, 'shared', 'doc:d')
                if not sync:
                    store.catch_up()
                session.commit()
                return _actions(admin, 's', after) if LOG in _tables(engine) else []

            assert write('user:u1') == []
            set_change_log(admin, 's', True)
            assert 'ADDED' in write('user:u2')
            set_change_log(admin, 's', False)
            assert write('user:u3') == []
            set_change_log(admin, 's', True)
            assert 'ADDED' in write('user:u4')
    finally:
        other.dispose()


def test_one_index_object_reads_the_setting_again_in_the_next_transaction(engine):
    """The setting comes back from the statement that takes the store lock, and is good as
    long as that lock is: not after a commit, a rollback or a rolled back savepoint."""
    other = another_engine(engine)
    try:
        with Session(engine) as session, Session(other) as admin:
            Store(admin, 's', schema=SCHEMA)
            idx = ReachabilityIndex(session, store_id='s')
            assert idx.change_log_locked() is False
            session.rollback()
            set_change_log(admin, 's', True)
            assert idx.change_log_locked() is True
            session.commit()
            set_change_log(admin, 's', False)
            savepoint = session.begin_nested()
            assert idx.change_log_locked() is False
            savepoint.rollback()
            session.rollback()
            set_change_log(admin, 's', True)
            assert idx.change_log_locked() is True
    finally:
        other.dispose()


# ---------------------------------------------------------------------------
# A switch against a writer or a build in flight
# ---------------------------------------------------------------------------

def _held_until(session: Session, reached: threading.Event, go: threading.Event) -> None:
    """``session``'s next commit says so and waits, with everything it locked still held."""
    @event.listens_for(session, 'before_commit', once=True)
    def _wait(_session):
        reached.set()
        assert go.wait(60)


def _race(first, second) -> None:
    """``first(session hook)`` stops at its commit; ``second`` is started and must wait for
    it; then both finish."""
    reached, go, done = threading.Event(), threading.Event(), threading.Event()
    failed: list = []

    def run(body, finished=None):
        try:
            body()
        except BaseException as exc:                        # re-raised below
            failed.append(exc)
        finally:
            if finished is not None:
                finished.set()

    one = threading.Thread(target=run, args=(lambda: first(reached, go),))
    two = threading.Thread(target=run, args=(second, done))
    one.start()
    try:
        assert reached.wait(60), failed
        two.start()
        assert not done.wait(1.0), f'the second did not wait: {failed}'
    finally:
        go.set()
        one.join(60)
        if two.ident is not None:
            two.join(60)
    assert not failed, failed
    assert not one.is_alive() and not two.is_alive()


#: A rebuild reads before it locks, so on SQLite it gets "database is locked" behind any
#: writer and does not wait; it takes part on PostgreSQL only.
_WRITERS = ['sync write', 'catch_up'] + (['rebuild'] if rdbms_dsn() or rdbms_required() else [])


@pytest.mark.parametrize('how', _WRITERS)
def test_a_writer_waiting_behind_a_switch_writes_its_rows(engine, tmp_path, how):
    other = another_engine(engine)
    try:
        with Session(engine) as session, Session(other) as writer:
            Store(session, 's', schema=SCHEMA).add_tuple('user:a', 'shared', 'doc:d')
            store = Store(writer, 's', sync=how != 'catch_up')
            if how == 'catch_up':
                store.add_tuple('user:b', 'shared', 'doc:d')     # logged, not applied
            writer.commit()

            def switch(reached, go):
                _held_until(session, reached, go)
                set_change_log(session, 's', True)

            def write():
                if how == 'sync write':
                    store.add_tuple('user:b', 'shared', 'doc:d')
                elif how == 'catch_up':
                    assert store.catch_up() == 1
                else:
                    rebuild_index(writer, 's')
                writer.commit()

            _race(switch, write)
            after = _actions(session, 's')
            assert after[0] == OUTBOX_SNAPSHOT and len(after) > 1, after
            assert set(after[1:]) == ({OUTBOX_SNAPSHOT} if how == 'rebuild' else {'ADDED'})
    finally:
        other.dispose()


@pytest.mark.parametrize('how', ['write', 'rebuild' if rdbms_dsn() or rdbms_required() else 'build'])
def test_a_switch_waits_for_the_writer_or_build_in_flight(engine, how):
    """What is committed before the switch is not listed, so the marker comes after it."""
    other = another_engine(engine)
    try:
        with Session(engine) as session, Session(other) as writer:
            store = Store(writer, 's', schema=SCHEMA)
            store.add_tuple('user:a', 'shared', 'doc:d')
            if how == 'build':          # SQLite, one writer: a first build is waited for too
                save_schema(writer, 'src', SCHEMA)
                TupleSource(writer, 'src').add('...', 'user', 'a', 'shared', 'doc', 'd')
                writer.commit()
            target = 'src' if how == 'build' else 's'

            def work(reached, go):
                _held_until(writer, reached, go)
                if how == 'write':
                    store.add_tuple('user:b', 'shared', 'doc:d')
                elif how == 'rebuild':
                    rebuild_index(writer, 's')
                else:
                    build_index(writer, 'src')

            _race(work, lambda: set_change_log(session, target, True))
            assert _flag(engine, target) is True
            after = _actions(session, target)
            assert after and set(after) == {OUTBOX_SNAPSHOT}, after
    finally:
        other.dispose()


# ---------------------------------------------------------------------------
# What the full tier holds the cascade's memory to
# ---------------------------------------------------------------------------

def _guarded(session):
    """An index driven by hand, with no source tuples, under a full-tier guard."""
    rules = parse_openfga_schema(SCHEMA)
    session.add(IndexStore(id='g'))
    session.commit()
    install_paranoia(session, 'g', rules.schema_info, level='full')
    widx = WildcardIndex(ReachabilityIndex(session, store_id='g'), rules.schema_info)
    return widx, DeltaProcessor(widx, rules.compiled)


_MEMBER = ('...', 'user', 'a', 'member', 'group', 'g')


def _lose_reports(monkeypatch) -> None:
    monkeypatch.setattr(Overlay, '_feed', lambda self: setattr(self, 'fed', len(self.flips)))


def test_a_flip_back_that_is_not_reported_fails_the_commit(engine, monkeypatch):
    """The pair ends as it began, so it has no net change; the cascade was told only that it
    came. A ban lifted and put back this way would stay lifted."""
    with Session(engine) as session:
        widx, proc = _guarded(session)
        widx.add_tuple(*_MEMBER)
        proc.run_cascade()
        _lose_reports(monkeypatch)
        widx.remove_tuple(*_MEMBER)
        proc.run_cascade()
        with pytest.raises(InvariantViolation, match='last reported added=True'):
            session.commit()


@pytest.mark.parametrize('end', ['commit', 'rollback'])
def test_what_one_transaction_reported_does_not_count_for_the_next(engine, monkeypatch, end):
    with Session(engine) as session:
        widx, proc = _guarded(session)
        widx.add_tuple(*_MEMBER)
        proc.run_cascade()
        getattr(session, end)()
        if end == 'commit':
            widx.remove_tuple(*_MEMBER)
            proc.run_cascade()
            session.commit()
        _lose_reports(monkeypatch)
        widx.add_tuple(*_MEMBER)
        with pytest.raises(InvariantViolation, match='not reported to the cascade'):
            proc.run_cascade()
            session.commit()


@pytest.mark.parametrize('how', ['savepoint released', 'savepoint rolled back',
                                 'cascade inside, rolled back', 'two cascades',
                                 'a rebuild over a write made by hand'])
def test_an_honest_transaction_passes_the_full_tier(engine, how):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('group:g#member', 'shared', 'doc:d')
        session.commit()
        widx = store.widx
        proc = DeltaProcessor(widx, parse_openfga_schema(SCHEMA).compiled)

        def add(*t):
            widx.add_tuple(*t)

        add('...', 'user', 'a', 'member', 'group', 'g')
        if how == 'savepoint released':
            with session.begin_nested():
                add('...', 'user', 'b', 'member', 'group', 'g')
        elif how == 'savepoint rolled back':
            savepoint = session.begin_nested()
            add('...', 'user', 'b', 'member', 'group', 'g')
            widx.remove_tuple('...', 'user', 'a', 'member', 'group', 'g')
            savepoint.rollback()
        elif how == 'cascade inside, rolled back':
            savepoint = session.begin_nested()
            add('...', 'user', 'b', 'member', 'group', 'g')
            proc.run_cascade()
            savepoint.rollback()
        elif how == 'two cascades':
            proc.run_cascade()
            widx.remove_tuple('...', 'user', 'a', 'member', 'group', 'g')
        proc.run_cascade()
        if how.startswith('a rebuild'):
            rebuild_index(session, 's')                 # commits, and drops the hand write
        session.commit()


def test_an_incremental_build_passes_the_full_tier(engine):
    """Its backfill reports nothing to a cascade, and owes nothing."""
    with Session(engine) as session:
        save_schema(session, 's', SCHEMA)
        TupleSource(session, 's').add('...', 'user', 'a', 'shared', 'doc', 'd')
        session.commit()
        install_paranoia(session, 's', parse_openfga_schema(SCHEMA).schema_info, level='full')
        assert build_index(session, 's', bulk=False).constructor == 'incremental'


def test_a_switch_raises_what_the_guard_finds_after_its_commit(engine, monkeypatch):
    with Session(engine) as session:
        store = Store(session, 's', schema=SCHEMA, paranoia='full')
        store.add_tuple('user:a', 'shared', 'doc:d')
        real = invariants.check_invariants

        def check(seen, *args, **kwargs):
            if seen is not session:                     # the check after the commit
                raise InvariantViolation('planted')
            real(seen, *args, **kwargs)

        monkeypatch.setattr(invariants, 'check_invariants', check)
        with pytest.raises(InvariantViolation, match='planted'):
            set_change_log(session, 's', True)
        assert _flag(engine, 's') is True               # it had committed


def test_a_switch_refuses_an_autocommit_session(engine):
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA)
    auto = create_engine(engine.url, isolation_level='AUTOCOMMIT')
    try:
        with Session(auto) as session:
            with pytest.raises(WriteLockUnsafe):
                set_change_log(session, 's', True)
    finally:
        auto.dispose()
    assert _flag(engine, 's') is False
    assert 'zanzibar_delta_outbox_v2' not in _tables(engine)


def test_a_switch_that_fails_leaves_no_table(engine, monkeypatch):
    with Session(engine) as session:
        Store(session, 's', schema=SCHEMA).add_tuple('user:a', 'shared', 'doc:d')

        def fail(*args, **kwargs):
            raise RuntimeError('planted')

        monkeypatch.setattr(build, 'write_snapshot_marker', fail)
        with pytest.raises(RuntimeError, match='planted'):
            set_change_log(session, 's', True)
        assert _flag(engine, 's') is False
        assert 'zanzibar_delta_outbox_v2' not in _tables(engine)


def test_an_index_without_the_source_tables_can_have_its_log_on(engine):
    with Session(engine) as session:
        _guarded(session)
        SchemaRecord.__table__.drop(session.connection())     # type: ignore[attr-defined]
        session.commit()
        set_change_log(session, 'g', True)
        assert _flag(engine, 'g') is True


if rdbms_dsn() is not None or rdbms_required():
    def test_two_stores_can_make_the_table_at_the_same_time(engine):
        """The second waits for the first one's CREATE TABLE and then has its table."""
        other = another_engine(engine)
        try:
            with Session(engine) as one, Session(other) as two:
                Store(one, 's', schema=SCHEMA)
                Store(one, 't', schema=SCHEMA)

                def first(reached, go):
                    _held_until(one, reached, go)
                    set_change_log(one, 's', True)

                _race(first, lambda: set_change_log(two, 't', True))
                assert _flag(engine, 's') is True and _flag(engine, 't') is True
        finally:
            other.dispose()

    def test_a_switch_during_a_first_build_finds_no_index_yet(engine):
        """The index's row is not committed, so there is nothing to switch, or to wait for."""
        other = another_engine(engine)
        try:
            with Session(engine) as session, Session(other) as writer:
                save_schema(writer, 's', SCHEMA)
                writer.commit()
                refused: list = []

                @event.listens_for(writer, 'before_commit', once=True)
                def _switch(_session):
                    with pytest.raises(ValueError, match='has no graph index') as got:
                        set_change_log(session, 's', True)
                    refused.append(got.value)

                build_index(writer, 's')
                assert refused
                set_change_log(session, 's', True)
                assert _flag(engine, 's') is True
        finally:
            other.dispose()
