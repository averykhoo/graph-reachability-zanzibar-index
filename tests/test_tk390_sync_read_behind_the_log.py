"""TK-390: a ``sync=True`` store never answers from an index that is behind its log.

Something that writes the log without applying it to this store's index leaves the index
behind: a bare ``TupleSource``, a ``sync=False`` store, another version of this library with
index tables of its own. ``check`` then answers from the set engine, caught up first, and the
index-only reads raise ``LookupNotFresh``. Runs on SQLite, and on PostgreSQL with a DSN.

Red before the fix (2026-12-27, ``store/_store.py`` as of cbc00d0; SQLite and PostgreSQL):
    25 failed, 4 passed, e.g. ``test_every_read_after_a_foreign_write[bare_source-revoke]``:
    ``Failed: DID NOT RAISE LookupNotFresh``; ``test_the_fallback_catches_the_set_engine_up
    [old-check]``: ``assert True is False``. The 4 green are the two "own write" and "async"
    pins and the ``expand`` fallbacks, which caught the set engine up already.

Red on the first fix (186f4bb, before the rolled-back-write guard; SQLite, 2026-12-28): 13
failed, 30 passed: ``assert False is True`` (a rolled-back ban still in the set engine),
``AdmissionRejected: non-existent tuple cannot be removed``, ``RuntimeError: log ADD of an
already-present tuple`` (the listener) and ``assert 2200 < 10`` (the question walking the log).

Red before the third reader's fixes (78fafa9's parent src, SQLite): ``assert False``
(``outer.is_active``), ``assert None is not None`` (another session's row lost) and ``no such
table: zanzibar_tuple_log`` (a bind per table).

Planted faults (2026-12-28, each alone, then restored; failed of 70 SQLite / 71 PostgreSQL):
    question dropped from ``_fresh_enough``                                   36 / 36
    cursor compared with the set engine's watermark in memory                 34 / 34
    set engine not caught up under a token the index covers                    4 / 4
    set engine never caught up in the fallback                                29 / 29
    question asked after the index read                                       35 / 36
    (SQLite's read snapshot hides the applier from ``lookup_reverse``)
    another store's log rows counted                                           6 / 7
    no cursor row read as current                                              1 / 1
    an async store asks too                                                    1 / 1
    a stalled index behind the log raises plain ``LookupNotFresh``             1 / 1
    the noted row never looked up again                                        4 / 10
    a change of savepoint ignored                                              4 / 4
    the noted row dropped when a savepoint ends                                2 / 2
    only the row's id compared (SQLite reissues ids; PostgreSQL never)         6 / 0
    any change of transaction rebuilds                                         1 / 1
    a rebuild and an open not noted                                            2 / 2
    an open not noted                                                          1 / 1
    a rebuild not noted                                                        1 / 1
    ``check`` does not look the row up                                         2 / 2
    a read in the middle of an own write catches up                            1 / 1
    the mid-write flag never cleared                                          33 / 33
    SQLite asked with the row comparison (the test is SQLite's on both)        1 / 1
    PostgreSQL asked with the plain comparison                                 0 / 1
    a check leaves the transaction it began                                   14 / 13
    it commits it instead of closing it                                        8 / 8
    it rolls it back instead of closing it                                    10 / 10
    it ends a transaction the caller already had                              11 / 11
    a tokened check closes too                                                 4 / 4
    a shared connection not minded (both pools)                                4 / 4
    ``StaticPool`` not minded                                                  2 / 2
    ``SingletonThreadPool`` not minded                                         1 / 1
    a ``Connection``'s open transaction not watched                            1 / 1
    a ``control_fully`` transaction on a ``Connection`` not minded             1 / 1
    the pool asked of the bind, not of its engine                              1 / 1
    the session's default bind asked, not the log's                            1 / 1
    the lookup names no table                                                  1 / 1
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import event, text
from sqlalchemy.pool import SingletonThreadPool, StaticPool
from sqlmodel import Session, SQLModel, create_engine, select

from tests.dbengine import (_sqlite_file_engine, another_engine, rdbms_dsn, rdbms_required,
                            shared_engine)
from zanzibar.store import IndexStalled, LookupNotFresh, Store, TupleSource
from zanzibar.store.apply import advance_index, ensure_cursor
from zanzibar.store.models import SchemaRecord
from zanzibar.store.schema_io import open_graph_index, save_schema

SCHEMA = '''
model
  schema 1.1
type user
type doc
  relations
    define banned: [user]
    define viewer: [user]
    define can: viewer but not banned
'''
S = 'perm'
ALICE, BOB = 'user:alice', 'user:bob'
BASE = ((ALICE, 'viewer', 'doc:1'), (BOB, 'viewer', 'doc:2'))
CHANGE = (ALICE, 'viewer', 'doc:1')


# --------------------------------------------------------------------------- #
# The writers that are not this index's
# --------------------------------------------------------------------------- #

class BareSource:
    def __init__(self, session):
        self.source = TupleSource(session, S)
        self.session = session

    def write(self, op, t):
        token = getattr(self.source, op)(*t)
        self.session.commit()
        return token


class AsyncStore:
    def __init__(self, session):
        self.store = Store(session, S, sync=False)

    def write(self, op, t):
        return getattr(self.store, f'{op}_tuple')(*t)


class OtherVersion:
    """A release with index tables of its own: it writes the shared log and keeps ITS index
    and ITS cursor current, here under another index id. This store's are never touched."""

    OWN = 'perm.other-version'

    def __init__(self, session):
        self.session = session
        self.source = TupleSource(session, S)
        save_schema(session, self.OWN, SCHEMA)
        self.cursor = ensure_cursor(session, self.OWN, S)
        self.widx, self.ruleset = open_graph_index(session, self.OWN)
        from zanzibar.graphindex.processor import DeltaProcessor
        self.proc = DeltaProcessor(self.widx, self.ruleset.compiled)
        self._apply()

    def _apply(self):
        advance_index(self.session, self.cursor, self.widx, self.ruleset, self.proc)
        self.session.commit()

    def write(self, op, t):
        token = getattr(self.source, op)(*t)
        self._apply()
        return token


WRITERS = {'bare_source': BareSource, 'async_store': AsyncStore,
           'other_version': OtherVersion}


class World:
    def __init__(self, engine, reader, sessions):
        self.engine, self.reader, self._sessions = engine, reader, sessions

    def session(self):
        other = another_engine(self.engine)
        s = Session(other)
        self._sessions.append((s, other))
        return s

    def new_snapshot(self):
        """On SQLite an open transaction of the reader pins what it sees; end it, without
        ``refresh()``, which would rebuild the set engine. PostgreSQL needs nothing."""
        if self.engine.dialect.name == 'sqlite':
            self.reader.session.rollback()


@contextmanager
def world(tmp_path, base=BASE, **kwargs):
    engine = shared_engine(tmp_path, 'tk390.db')
    session = Session(engine)
    sessions = [(session, engine)]
    try:
        reader = Store(session, S, schema=SCHEMA, **kwargs)
        for t in base:
            reader.add_tuple(*t)
        yield World(engine, reader, sessions)
    finally:
        for s, e in reversed(sessions):
            s.close()
            e.dispose()


# --------------------------------------------------------------------------- #
# Every public read that answers about permissions
# --------------------------------------------------------------------------- #

def _names(store, res):
    return {name for _t, name, _p in store.result_keys(res)}


def _six(t):
    user, relation, obj = t
    return ('...', 'user', user.split(':')[1], relation, 'doc', obj.split(':')[1])


#: These answer whatever the index's lag: from the set engine. ``fn(store, **token)``.
FALLBACK = {
    'check': lambda st, **k: st.check(*CHANGE, **k),
    'check_six': lambda st, **k: st.check(*_six(CHANGE), **k),
    'check_derived': lambda st, **k: st.check(ALICE, 'can', 'doc:1', **k),
    'check_many': lambda st, **k: st.check_many([CHANGE, (ALICE, 'can', 'doc:1')], **k)[0],
    'expand': lambda st, **k: ('user', 'alice', '...') in st.expand('viewer', 'doc:1', **k),
}

#: These have the index only. Each says whether alice may see doc:1.
INDEX_ONLY = {
    'lookup': lambda st, **k: '1' in _names(st, st.lookup(ALICE, **k)),
    'lookup_type': lambda st, **k: '1' in _names(
        st, st.lookup(ALICE, object_type='doc', **k)),
    'lookup_relation': lambda st, **k: '1' in _names(
        st, st.lookup(ALICE, object_type='doc', relation='can', **k)),
    'lookup_reverse': lambda st, **k: 'alice' in _names(
        st, st.lookup_reverse('viewer', 'doc:1', **k)),
    'lookup_reverse_filtered': lambda st, **k: 'alice' in _names(
        st, st.lookup_reverse('can', 'doc:1', subject_type='user', **k)),
    'lookup_bitmap': lambda st, **k: len(st.lookup_bitmap(
        ALICE, object_type='doc', relation='viewer', **k).bitmap()) > 0,
    'lookup_reverse_bitmap': lambda st, **k: len(st.lookup_reverse_bitmap(
        'viewer', 'doc:1', subject_type='user', **k).bitmap()) > 0,
}


@pytest.mark.parametrize('change', ['revoke', 'grant'])
@pytest.mark.parametrize('writer', list(WRITERS))
def test_every_read_after_a_foreign_write(tmp_path, writer, change):
    """Each read is asked with no token, with a token the index DOES cover (an older write:
    the case a cursor comparison passes) and with the foreign write's own token."""
    base = BASE if change == 'revoke' else BASE[1:]
    with world(tmp_path, base) as w:
        reader = w.reader
        old = reader.watermark()
        before, after = (change == 'revoke'), (change == 'grant')
        for name, read in {**FALLBACK, **INDEX_ONLY}.items():      # warm: all index-served
            assert read(reader) is before, name
        foreign = WRITERS[writer](w.session())
        token = foreign.write('remove' if change == 'revoke' else 'add', CHANGE)
        w.new_snapshot()
        assert reader.lag() == 1 and not reader.index_stalled
        tokens = ({}, {'at_least': old}, {'at_least': token})
        # index-only first, so that no fallback has brought the set engine along yet
        for name, read in INDEX_ONLY.items():
            for k in tokens:
                with pytest.raises(LookupNotFresh) as refused:
                    read(reader, **k)
                assert type(refused.value) is LookupNotFresh, (name, k)
        for name, read in FALLBACK.items():
            for k in tokens:
                assert read(reader, **k) is after, (name, k)
        assert reader.catch_up() == 1
        for name, read in {**FALLBACK, **INDEX_ONLY}.items():
            assert read(reader) is after, name


@pytest.mark.parametrize('name', list(FALLBACK))
@pytest.mark.parametrize('token', ['none', 'old'])
def test_the_fallback_catches_the_set_engine_up(tmp_path, name, token):
    """Each fallback as the FIRST read after the foreign revoke: the reader's own set engine
    has not seen the row either, and under an older token it does not have to."""
    with world(tmp_path) as w:
        k = {} if token == 'none' else {'at_least': w.reader.watermark()}
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        assert w.reader.source.evaluator_lag() == 1
        assert FALLBACK[name](w.reader, **k) is False


def test_the_readers_own_write_applies_the_backlog(tmp_path):
    with world(tmp_path) as w:
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        w.reader.add_tuple(BOB, 'viewer', 'doc:3')
        assert w.reader.lag() == 0
        assert INDEX_ONLY['lookup_type'](w.reader) is False


def test_another_stores_rows_do_not_put_this_one_behind(tmp_path):
    """Log ids are shared by every store of the database."""
    with world(tmp_path) as w:
        for other in ('perm0', 'perm~'):                # one sorting before, one after
            st = Store(w.session(), other, schema=SCHEMA, sync=False)
            st.add_tuple(*CHANGE)
        w.new_snapshot()
        assert w.reader._at_log_head()
        assert INDEX_ONLY['lookup'](w.reader) is True


def test_an_index_nobody_built_yet_is_not_served(tmp_path):
    """A log written before the first ``Store``: the open makes a cursor at 0."""
    engine = shared_engine(tmp_path, 'tk390.db')
    with Session(engine) as s:
        save_schema(s, S, SCHEMA)
        s.commit()
        source = TupleSource(s, S)
        source.add(*CHANGE)
        s.commit()
        st = Store(s, S)
        assert st.check(*CHANGE) is True
        with pytest.raises(LookupNotFresh):
            st.lookup(ALICE)
        st.catch_up()
        assert INDEX_ONLY['lookup'](st) is True
        # no cursor row at all reads as behind, never as current
        s.execute(text('DELETE FROM zanzibar_index_cursor_v2'))
        assert st._at_log_head() is False
        s.rollback()
    engine.dispose()


def test_a_stalled_index_behind_the_log_says_stalled(tmp_path):
    with world(tmp_path) as w:
        old = w.reader.watermark()
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        w.reader.session.execute(text(
            "UPDATE zanzibar_index_cursor_v2 SET stalled_after = applied_log_id, "
            "stall_error = 'planted'"))
        w.reader.session.commit()
        for k in ({}, {'at_least': old}):
            with pytest.raises(IndexStalled, match='planted'):
                w.reader.lookup(ALICE, **k)
            assert w.reader.check(*CHANGE, **k) is False


def test_a_read_inside_an_open_write_transaction_and_under_paranoia(tmp_path):
    """The log row this session has flushed and not committed counts: ``check`` answers from
    the set engine with it, commits nothing, and after the rollback the index answers."""
    with world(tmp_path, paranoia='full') as w:
        reader = w.reader
        inner = TupleSource(reader.session, S)
        inner.remove(*CHANGE)
        assert reader.check(*CHANGE) is False
        with pytest.raises(LookupNotFresh):
            reader.lookup(ALICE)
        reader.session.rollback()
        assert reader.check(*CHANGE) is True
        with reader.session.begin_nested():
            assert reader.check(*CHANGE) is True
            assert INDEX_ONLY['lookup'](reader) is True


# --------------------------------------------------------------------------- #
# The fallback read a write of this session's that is then rolled back
# --------------------------------------------------------------------------- #

BLOCK = (ALICE, 'banned', 'doc:1')


@pytest.mark.parametrize('scope', ['transaction', 'savepoint'])
@pytest.mark.parametrize('op, t', [('add', (BOB, 'viewer', 'doc:1')), ('add', BLOCK),
                                   ('remove', CHANGE)])
def test_a_rolled_back_write_leaves_the_set_engine(tmp_path, scope, op, t):
    """Without ``TupleSource._drop_undone_tail`` the row stays in memory: a never committed grant
    is allowed at the next fallback, and the same write made again is a "duplicate" (or "not
    stored") that changes nothing, so a retried block is lost for good."""
    with world(tmp_path) as w:
        reader, inner = w.reader, TupleSource(w.reader.session, S)
        begun = reader.session if scope == 'transaction' else reader.session.begin_nested()
        getattr(inner, op)(*t)
        assert reader.check(*t) is (op == 'add')            # its own transaction's view
        begun.rollback()
        if scope == 'savepoint':
            inner.add(BOB, 'viewer', 'doc:9')               # behind again, same transaction
            assert reader.check(*t) is (op == 'remove')
            reader.session.commit()
        else:
            BareSource(w.session()).write('add', (BOB, 'viewer', 'doc:9'))
            w.new_snapshot()
            # SQLite gives the rolled-back log id out again: this is the row's new content
            assert reader.check(BOB, 'viewer', 'doc:9') is True
            assert reader.check(*t) is (op == 'remove')
        getattr(reader, f'{op}_tuple')(*t)                  # made again, and it counts
        assert reader.check(*t) is (op == 'add')
        assert Store(w.session(), S).check(*t) is (op == 'add')


@pytest.mark.parametrize('op, t', [('add', BLOCK), ('remove', CHANGE)])
def test_the_write_made_again_at_once_counts(tmp_path, op, t):
    """No read between the rollback and the retry."""
    with world(tmp_path) as w:
        getattr(TupleSource(w.reader.session, S), op)(*t)
        assert w.reader.check(*t) is (op == 'add')
        w.reader.session.rollback()
        getattr(w.reader, f'{op}_tuple')(*t)
        assert w.reader.check(*t) is (op == 'add')
        assert w.reader.check(ALICE, 'can', 'doc:1') is False


@pytest.mark.parametrize('inner_end', ['commit', 'rollback'])
def test_a_savepoint_ends_and_then_the_whole_transaction_is_rolled_back(tmp_path, inner_end):
    """The rows stay watched after the savepoint is over, and after a rebuild that read them."""
    with world(tmp_path) as w:
        reader, inner = w.reader, TupleSource(w.reader.session, S)
        inner.add(BOB, 'viewer', 'doc:1')
        with_savepoint = reader.session.begin_nested()
        inner.add(BOB, 'viewer', 'doc:3')
        assert reader.check(BOB, 'viewer', 'doc:3') is True
        getattr(with_savepoint, inner_end)()
        assert reader.check(BOB, 'viewer', 'doc:3') is (inner_end == 'commit')
        assert reader.check(BOB, 'viewer', 'doc:1') is True
        reader.session.rollback()
        assert ('user', 'bob', '...') not in reader.expand('viewer', 'doc:1').keys
        assert ('user', 'bob', '...') not in reader.expand('viewer', 'doc:3').keys


def test_a_session_listener_reads_during_the_stores_own_write(tmp_path):
    """``check`` and ``expand`` answer with the write in them. A lookup asked while the row is
    logged and not yet applied is refused; the listener gets ``LookupNotFresh``."""
    with world(tmp_path) as w:
        seen, lookups = [], []

        def listen(*_):
            seen.append((w.reader.check(BOB, 'viewer', 'doc:1'),
                         len(w.reader.expand('viewer', 'doc:1').keys)))
            try:
                lookups.append(INDEX_ONLY['lookup'](w.reader))
            except LookupNotFresh:
                lookups.append(None)
        event.listen(w.reader.session, 'after_flush_postexec', listen)
        w.reader.add_tuple(BOB, 'viewer', 'doc:1')
        event.remove(w.reader.session, 'after_flush_postexec', listen)
        assert seen and set(seen) == {(True, 3)}       # alice, bob, doc:1#viewer itself
        assert None in lookups and w.reader.source._mid_write is False
        assert INDEX_ONLY['lookup'](w.reader) is True


def test_a_source_opened_in_the_middle_of_a_write_that_is_rolled_back(tmp_path):
    """Its first load read the uncommitted row. Left there, the same write made again through
    it was a "duplicate" that stored nothing."""
    with world(tmp_path) as w:
        TupleSource(w.reader.session, S).add(*BLOCK)
        late = TupleSource(w.reader.session, S)
        assert late.check(ALICE, 'can', 'doc:1') is False
        w.reader.session.rollback()
        assert late.check(ALICE, 'can', 'doc:1') is True
        late.add(*BLOCK)
        late.session.commit()
        assert TupleSource(w.session(), S).check(ALICE, 'can', 'doc:1') is False


def test_committed_writes_of_others_never_cost_a_rebuild(tmp_path, monkeypatch):
    with world(tmp_path) as w:
        foreign, inner = BareSource(w.session()), TupleSource(w.reader.session, S)
        rebuilt = []
        monkeypatch.setattr(w.reader.source, 'refresh_evaluator', lambda: rebuilt.append(1))
        for i in range(3):
            foreign.write('add', (BOB, 'viewer', f'doc:f{i}'))
            w.new_snapshot()
            assert w.reader.check(BOB, 'viewer', f'doc:f{i}') is True
            w.reader.add_tuple(BOB, 'viewer', f'doc:o{i}')
            inner.add(BOB, 'viewer', f'doc:s{i}')
            with w.reader.session.begin_nested():
                assert w.reader.check(BOB, 'viewer', f'doc:s{i}') is True
            w.reader.session.commit()
            assert ('user', 'bob', '...') in w.reader.expand('viewer', f'doc:s{i}').keys
            w.reader.session.rollback()
        assert not rebuilt


# --------------------------------------------------------------------------- #
# A bare check that found no transaction open leaves none open; a tokened one leaves its own
# --------------------------------------------------------------------------- #

def _state(source, way):
    """Bring ``source`` to a session with no transaction, a check of it still owing a lookup."""
    if way == 'commit':
        source.session.commit()
    else:                                               # ``rollback``: and it must rebuild
        source.add(*BLOCK)
        source.catch_up_evaluator()
        inner = TupleSource(source.session, S)
        inner.add(ALICE, 'viewer', 'doc:7')
        source.catch_up_evaluator()
        source.session.rollback()


CHECKS = {
    'check': lambda src: src.check(ALICE, 'can', 'doc:1'),
    'check_many': lambda src: src.check_many([(ALICE, 'can', 'doc:1')])[0],
}

TOKENED = {
    'check': lambda src: src.check(ALICE, 'can', 'doc:1', at_least=1),
    'check_many': lambda src: src.check_many([(ALICE, 'can', 'doc:1')], at_least=1)[0],
}


@pytest.mark.parametrize('autoflush', [True, False])
@pytest.mark.parametrize('way', ['commit', 'rollback'])
@pytest.mark.parametrize('check', list(CHECKS))
def test_a_check_leaves_no_transaction_open(tmp_path, check, way, autoflush):
    with world(tmp_path) as w:
        session = w.session()
        session.autoflush = autoflush
        source = TupleSource(session, S)
        _state(source, way)
        assert not session.in_transaction()
        fired = []
        for name in ('before_commit', 'after_commit', 'after_rollback', 'after_soft_rollback',
                     'before_flush'):
            event.listen(session, name, lambda *_, name=name: fired.append(name))
        for _ in range(2):                              # the second owes no lookup
            assert CHECKS[check](source) is True
            assert not session.in_transaction() and not fired, fired
        with session.begin():                           # was: "already begun"
            assert CHECKS[check](source) is True


@pytest.mark.parametrize('way', ['commit', 'rollback'])
@pytest.mark.parametrize('check', list(TOKENED))
def test_a_tokened_check_leaves_its_transaction_open(tmp_path, check, way):
    """As before TK-390: a caller pins its snapshot with one."""
    with world(tmp_path) as w:
        source = TupleSource(w.session(), S)
        _state(source, way)
        for _ in range(2):
            assert TOKENED[check](source) is True
            assert source.session.in_transaction()
            source.session.commit()


def test_a_write_after_a_check_and_another_writers_commit(tmp_path):
    """SQLite WAL with real ``BEGIN``: a snapshot left open made this "database is locked"."""
    with world(tmp_path) as w:
        source = TupleSource(w.session(), S)
        source.session.commit()
        assert source.check(ALICE, 'can', 'doc:1') is True
        BareSource(w.session()).write('add', (BOB, 'viewer', 'doc:9'))
        source.add(*BLOCK)
        source.session.commit()
        assert source.check(ALICE, 'can', 'doc:1') is False


@pytest.mark.parametrize('autoflush', [True, False])
@pytest.mark.parametrize('way', ['commit', 'rollback'])
def test_a_check_neither_writes_nor_loses_pending_objects(tmp_path, way, autoflush):
    """New, changed and deleted objects of the caller's stay uncommitted, then save."""
    def rows(session):
        return {r.store_id: r.schema_text for r in session.exec(select(SchemaRecord))
                if r.store_id.startswith('mine')}

    with world(tmp_path) as w:
        session = w.session()
        session.add(SchemaRecord(store_id='mine-changed', schema_text='old'))
        session.add(SchemaRecord(store_id='mine-deleted', schema_text='old'))
        session.commit()
        session.autoflush = autoflush
        source = TupleSource(session, S)
        _state(source, way)
        changed = session.get(SchemaRecord, 'mine-changed')
        changed.schema_text = 'new'
        session.delete(session.get(SchemaRecord, 'mine-deleted'))
        session.add(SchemaRecord(store_id='mine-new', schema_text='new'))
        assert source.check(ALICE, 'can', 'doc:1') is True
        assert session.in_transaction()                 # the caller's own, left alone
        before = {'mine-changed': 'old', 'mine-deleted': 'old'}
        assert rows(w.session()) == before
        session.commit()
        assert rows(w.session()) == {'mine-changed': 'new', 'mine-new': 'new'}


@pytest.mark.parametrize('end', ['commit', 'rollback'])
def test_a_check_leaves_an_outer_transaction_alone(tmp_path, end):
    """A session bound to a ``Connection``: the caller's transaction on it survives, and what
    the session committed into it can still be rolled back."""
    with world(tmp_path) as w, w.engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn)
        source = TupleSource(session, S)
        TupleSource(session, S).add(*BLOCK)
        source.catch_up_evaluator()
        session.commit()                                # into the outer transaction
        assert not session.in_transaction()
        assert source.check(ALICE, 'can', 'doc:1') is False
        assert outer.is_active and not session.in_transaction()
        getattr(outer, end)()
        blocked = end == 'commit'
        assert source.check(ALICE, 'can', 'doc:1') is not blocked
        assert TupleSource(w.session(), S).check(ALICE, 'can', 'doc:1') is not blocked


@pytest.mark.parametrize('pool', [StaticPool, SingletonThreadPool])
@pytest.mark.parametrize('others', [False, True])
def test_a_check_on_a_shared_connection(others, pool):
    """One connection for several sessions (SQLite in memory): the check ends the transaction
    it began, and never one another session has written in."""
    engine = create_engine('sqlite://', poolclass=pool,
                           connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session, Session(engine) as other:
        Store(session, S, schema=SCHEMA).add_tuple(*CHANGE)
        source = TupleSource(session, S)
        session.commit()
        if others:
            other.add(SchemaRecord(store_id='mine', schema_text='x'))
            other.flush()
        assert source.check(*CHANGE) is True
        if others:
            other.commit()
            assert other.get(SchemaRecord, 'mine') is not None
        else:
            assert not session.in_transaction()
    engine.dispose()


def test_a_check_never_ends_a_transaction_begun_on_a_connection(tmp_path):
    """``control_fully``: the session would end the caller's transaction with its own."""
    with world(tmp_path) as w, w.engine.connect() as conn:
        session = Session(bind=conn, join_transaction_mode='control_fully')
        source = TupleSource(session, S)
        session.commit()
        outer = conn.begin()
        conn.execute(SchemaRecord.__table__.insert().values(store_id='mine', schema_text='x'))
        assert source.check(ALICE, 'can', 'doc:1') is True
        assert outer.is_active
        outer.commit()
        assert w.session().get(SchemaRecord, 'mine') is not None


def test_a_check_on_a_shared_connection_bound_as_a_connection():
    engine = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    with engine.connect() as conn, Session(bind=conn) as session, Session(engine) as other:
        Store(session, S, schema=SCHEMA).add_tuple(*CHANGE)
        source = TupleSource(session, S)
        session.commit()
        other.add(SchemaRecord(store_id='mine', schema_text='x'))
        other.flush()
        assert source.check(*CHANGE) is True
        other.commit()
        assert other.get(SchemaRecord, 'mine') is not None
    engine.dispose()


def test_a_source_on_a_session_with_a_bind_per_table(tmp_path):
    """The package's tables on one database, the session's default bind another."""
    default = create_engine('sqlite://')
    with world(tmp_path) as w, Session(default, binds={SQLModel: w.engine}) as session:
        source = TupleSource(session, S)
        session.commit()
        assert source.check(ALICE, 'can', 'doc:1') is True
        assert not session.in_transaction()
        source.add(*BLOCK)
        session.commit()
        assert source.check(ALICE, 'can', 'doc:1') is False
    default.dispose()


def test_a_bind_per_table_is_followed_into_its_connections_transaction(tmp_path):
    """The note is kept by what the LOG's bind has open, not the session's default bind."""
    default = create_engine('sqlite://')
    with world(tmp_path) as w, w.engine.connect() as conn:
        outer = conn.begin()
        with Session(default, binds={SQLModel: conn}) as session:
            source = TupleSource(session, S)
            TupleSource(session, S).add(*BLOCK)
            source.catch_up_evaluator()
            session.commit()                            # into the outer transaction
            assert source.check(ALICE, 'can', 'doc:1') is False
            outer.rollback()
            assert source.check(ALICE, 'can', 'doc:1') is True
    default.dispose()


# --------------------------------------------------------------------------- #
# The order: the question first, then the index
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('method, read', [('check', FALLBACK['check']),
                                          ('lookup_reverse', INDEX_ONLY['lookup_reverse'])])
def test_a_catch_up_during_the_call_cannot_vouch_for_an_older_read(
        tmp_path, monkeypatch, method, read):
    """The revoke is committed before the call, and another instance applies it right after
    the index is read. Asked AFTER the read, the question would pass a stale ALLOW."""
    with world(tmp_path) as w:
        applier = Store(w.session(), S)
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        real = getattr(w.reader.widx, method)

        def then_applied(*args):
            res = real(*args)
            applier.catch_up()
            return res
        monkeypatch.setattr(w.reader.widx, method, then_applied)
        try:
            assert read(w.reader) is False
        except LookupNotFresh:
            assert method == 'lookup_reverse'


def test_a_write_between_the_question_and_the_read_answers_as_of_the_question(
        tmp_path, monkeypatch):
    with world(tmp_path) as w:
        foreign = BareSource(w.session())
        real = w.reader.widx.check

        def written_first(*args):
            foreign.write('remove', CHANGE)
            return real(*args)
        monkeypatch.setattr(w.reader.widx, 'check', written_first)
        assert w.reader.check(*CHANGE) is True          # true when the call began
        monkeypatch.undo()
        w.new_snapshot()
        assert w.reader.check(*CHANGE) is False


# --------------------------------------------------------------------------- #
# Cost: one statement more on a current index, and none for an async store
# --------------------------------------------------------------------------- #

@contextmanager
def heard(engine):
    seen: list[str] = []

    def listen(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)
    event.listen(engine, 'before_cursor_execute', listen)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', listen)


def _is_question(statement):
    return 'IS NOT (SELECT' in statement or 'IS DISTINCT FROM (SELECT' in statement


#: statements of one read on a current index, the question among them; a check is one statement
#: besides it, and ``lookup_reverse`` reads the position before and after (TK-380)
PINNED = {'check': 2, 'check_derived': 2, 'lookup_reverse': 10, 'lookup_relation': 3}


@pytest.mark.parametrize('name', list(PINNED))
def test_a_current_index_costs_one_statement_more(tmp_path, name):
    read = {**FALLBACK, **INDEX_ONLY}[name]
    with world(tmp_path) as w:
        read(w.reader)
        with heard(w.engine) as seen:
            read(w.reader)
        asked = [q for q in seen if _is_question(q)]
        assert len(asked) == 1 and _is_question(seen[0]), seen
        assert len(seen) == PINNED[name], seen


def test_the_question_does_not_grow_with_the_stores_own_log(tmp_path):
    """SQLite counts its steps: the row comparison alone walked every log row of the store."""
    engine = _sqlite_file_engine(tmp_path / 'long.db')          # on the server leg too
    with Session(engine) as session:
        reader = Store(session, S, schema=SCHEMA)
        conn = session.connection()
        conn.exec_driver_sql(
            "WITH RECURSIVE c(g) AS (SELECT 1 UNION ALL SELECT g + 1 FROM c WHERE g < 20000) "
            "INSERT INTO zanzibar_tuple_log (store_id, op, subject_predicate, subject_type, "
            "subject_name, relation, object_type, object_name, created_at) "
            f"SELECT '{S}', 'ADD', '...', 'user', 'u', 'viewer', 'doc', 'd', 0 FROM c")
        conn.exec_driver_sql('UPDATE zanzibar_index_cursor_v2 SET applied_log_id = '
                             '(SELECT max(id) FROM zanzibar_tuple_log)')
        steps = []
        raw = conn.connection.driver_connection
        raw.set_progress_handler(lambda: steps.append(1), 100)
        try:
            assert reader._at_log_head()
        finally:
            raw.set_progress_handler(None, 0)
        assert len(steps) < 10
    engine.dispose()


def test_postgresql_seeks_the_log_by_store_and_id(tmp_path):
    """The plain comparison is planned on the primary key, ``store_id`` a filter: it walks other
    stores' rows."""
    with world(tmp_path) as w:
        conn = w.reader.session.connection()
        conn.exec_driver_sql(
            "INSERT INTO zanzibar_tuple_log (store_id, op, subject_predicate, subject_type, "
            "subject_name, relation, object_type, object_name, created_at) "
            "SELECT 'other', 'ADD', '...', 'user', 'u', 'viewer', 'doc', 'd', 0 "
            "FROM generate_series(1, 20000)")
        conn.exec_driver_sql('ANALYZE zanzibar_tuple_log, zanzibar_index_cursor_v2')
        asked = []

        def listen(c, cursor, statement, parameters, context, executemany):
            asked.append((statement, parameters))
        event.listen(conn, 'before_cursor_execute', listen)
        assert w.reader._at_log_head()
        event.remove(conn, 'before_cursor_execute', listen)
        ((statement, parameters),) = asked
        plan = '\n'.join(r[0] for r in conn.exec_driver_sql(
            'EXPLAIN ' + statement, parameters))
        assert 'ix_zanzibar_tuple_log_store_id_id' in plan and 'ROW(' in plan, plan
        assert 'zanzibar_tuple_log_pkey' not in plan, plan


def test_an_async_store_does_not_ask(tmp_path):
    """Its reads are bounded-stale by contract."""
    with world(tmp_path) as w:
        lagging = Store(w.session(), S, sync=False)
        lagging.check(*CHANGE)
        BareSource(w.session()).write('remove', CHANGE)
        w.new_snapshot()
        lagging.session.commit()
        lagging.check(*CHANGE)
        with heard(lagging.session.get_bind()) as seen:
            assert lagging.check(*CHANGE) is True
            assert INDEX_ONLY['lookup_reverse'](lagging) is True
        assert not [q for q in seen if _is_question(q)], seen


if rdbms_dsn() is None and not rdbms_required():
    del test_postgresql_seeks_the_log_by_store_and_id
