"""``BitmapStore`` with many instances: one database, and nothing else, in common.

* processes that write the same store agree with its log, with each other and with the oracle;
* a reader beside writers, or beside a rebuild, never sees an ALLOW that no committed state gives;
* a ``catch_up`` worker, a writer and a rebuild wait for each other, always in one order;
* a graph ``Store`` and a ``BitmapStore`` on one id: the one writes, the other follows or refuses;
* whoever makes a graph index for the id takes the locks in that same order;
* ``verify`` does not call a view wrong because somebody writes meanwhile;
* a replica that may only read answers everything, and a build holds a batch of rows at a time.

Every instance has an engine of its own. SQLite in WAL mode, and PostgreSQL when
``ZANZIBAR_TEST_DSN`` is set. The schedules stop one instance right after a named statement, start
the other, and go on once that one is through or waits for a lock. Nothing here measures time.

Sabotage evidence (2026-12-24, each alone in a copy of the tree). Counts are failed tests on
SQLite / PostgreSQL 16, of 32; control ``32 passed`` / ``32 passed``. ``-``: green there, because
SQLite has one lock, the database, and a session of ``tests/dbengine.py`` always has a snapshot.

    a  the view's lock is not taken -> 3 / 5: At index 0 diff: ('RuntimeError', 'the bitmap view is
         out of step with the log: ADD changes nothing. Rebuild it with build_bitmap_view') != 0
    b  a rebuild does not take it -> - / 2:
         assert True is False  where True = check(*('...', 'user', 'z', 'viewer', 'doc', 'secret'))
         (the false ALLOW of a row that outlived the rebuild), and the other way round
         (psycopg2.errors.DeadlockDetected) deadlock detected
    c  a rebuild takes the view's lock before the source's -> - / 2:
         (psycopg2.errors.DeadlockDetected) deadlock detected
    d  a first ``Store`` open makes the index's row before it takes the source lock (as before this
       module) -> - / 9: (psycopg2.errors.DeadlockDetected) deadlock detected; with two opens:
         (psycopg2.errors.UniqueViolation) duplicate key ... "zanzibar_store_pkey"
    e  ``build_index`` makes its cursor last (as before) -> - / 1:
         (psycopg2.errors.DeadlockDetected) deadlock detected
    f  ``ensure_cursor`` does not look again once it has the lock -> - / 5:
         (psycopg2.errors.UniqueViolation) duplicate key ... "zanzibar_index_cursor_unique"
    g  ``verify`` audits a view that is behind (as before) -> 3 / 3: InvariantViolation:
         5 bitmap-store invariant violation(s): BI1: the fingerprint of the view is bf2e3d1d1fa9...
    h  ``verify`` tries once -> 3 / 3: LookupNotFresh: verify() found no moment at which ...
    i  ``lag`` counts every store's log -> 1 / 1: assert [9, 9] == [3, 6]
    j  ``one_tuple_of_each_kind`` takes a ``*`` subject for a name -> 2 / 2: Extra items in the
         right set: ('...', 'user', '*', 'viewer', 'doc', 'd');  the same for the object -> 2 / 2
    k  an ``IntegrityError`` counts as a failure of the moment -> 1 / 1:
         LookupNotFresh: ... could not catch up just now; retry: IntegrityError: ...
    l  a read has no snapshot -> - / 3:
         assert not True  +  where True = any([False, False, True, False])
    m  a write does not look for a graph index -> 1 / 1: DID NOT RAISE GraphIndexOwnsWrites
    n  a read never notices that the view is behind -> 6 / 6: DID NOT RAISE IndexStalled
    o  a build without ``yield_per`` -> 1 / 1: assert 12007 <= 5000;  SQLite, which hands
         rows out one by one, is red by the lower bound only: assert 100 < 9
    p  a write takes no lock at all -> 7 / 8, the processes among them:
         (sqlite3.OperationalError) database is locked;  BI4: mentions of doc:e is 3, recount is 2

Added when the bitmap lookups, the pages and the grouped build were merged in (same day; the tests
named, on SQLite / PostgreSQL 16; control ``45 passed`` / ``45 passed``):

    q  a write looks for a graph index BEFORE it takes the lock ->
       test_a_write_looks_for_a_graph_index_once_it_has_the_lock, 6 / 6: the write goes in beside
         the index, AssertionError: 2;  on SQLite (sqlite3.OperationalError) database is locked
    r  ``lookup_page`` is served from a view behind the log -> test_the_first_read_after_a_
       revocation_has_it, 1 / 1: assert True is False;  the two bitmap lookups -> 2 / 2
    s  a page does not look at the cursor's generation -> test_rebuilds_under_readers, 1 / 1:
         assert ['d', 'd'] == ['d', 'e']
    c  again, with ``group_by``: - / 2, the same deadlock
"""
# TK-332; docs/tk332-finish-plan-2026-12-23.md D6 and build step 6.
from __future__ import annotations

import multiprocessing
import random
import sqlite3
import threading
import time
import zlib
from concurrent.futures import ProcessPoolExecutor

import pytest
from sqlalchemy import event, func, insert, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlmodel import Session, create_engine

from tests.dbengine import another_engine, rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_read_isolation import (AST, G_VIEWS_D, SCHEMA, U_BLOCKED, U_IN_G,
                                              U_VIEWS_D, X_VIEWS_D, _tuples)
from zanzibar import (AdmissionRejected, BitmapIds, GraphIndexOwnsWrites, IndexStalled,
                      LookupNotFresh, StaleCursor, StaleLookupIds, join_allowed)
from zanzibar.bitmapengine import BitmapView, BmEntity, BmStore
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, TupleSource, bitmap as bitmap_mod, build_index, save_schema
from zanzibar.store.apply import ensure_cursor
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.models import SchemaRecord, TupleLog

SERVER = bool(rdbms_dsn())
OK = U_VIEWS_D[:3] + ('ok', 'doc', 'd')
LOG, TUPLE, VIEW = TupleLog.__table__, RelationTuple.__table__, BmStore.__table__
ENTITY = BmEntity.__table__
PARTS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type',
         'object_name')


def user(name, relation, doc):
    return '...', 'user', name, relation, 'doc', doc


def number(name):
    return zlib.crc32(name.encode())


IDS = BitmapIds('crc', lambda names: {n: number(n) for n in names})     # any process's own ids


@pytest.fixture
def db(tmp_path):
    made = shared_engine(tmp_path, 'e6.db')
    yield made
    made.dispose()


@pytest.fixture
def instance(db):
    """``instance()``: a session on an engine of its own, as another process has it."""
    made = []

    def new(**server_kwargs):
        made.append(another_engine(db, **server_kwargs))
        made.append(Session(made[-1]))
        return made[-1]
    yield new
    for one in reversed(made):
        one.close() if isinstance(one, Session) else one.dispose()


def right(db, store_id='s'):
    """The view has the whole log, passes its audit, and answers as the oracle does."""
    with Session(db) as s:
        head, watermark = s.execute(select(
            select(func.max(LOG.c.id)).where(LOG.c.store_id == store_id).scalar_subquery(),
            select(VIEW.c.watermark).where(VIEW.c.store_id == store_id).scalar_subquery())).one()
        assert head == watermark
        store = BitmapStore(s, store_id)
        assert store.verify() > 0
        tuples = _tuples(s, store_id)
        truth = Oracle(SCHEMA, [OracleTuple(*t) for t in tuples])
        names = {(t, n) for x in tuples for t, n in (x[1:3], x[4:6])}
        asked = [('...', 'user', u, relation, t, n) for kind, u in sorted(names) if kind == 'user'
                 for t, relation in sorted(AST) for k, n in sorted(names) if k == t]
        assert store.check_many(asked) == [truth.check(*q) for q in asked]
        docs = sorted(n for t, n in names if t == 'doc')
        for u in sorted(n for t, n in names if t == 'user'):
            ask = {'object_type': 'doc', 'relation': 'ok'}
            want = [d for d in docs if truth.check(*user(u, 'ok', d))]
            assert sorted(store.lookup_page('...', 'user', u, **ask, limit=99).names) == want
            assert sorted(store.lookup_bitmap('...', 'user', u, ids=IDS, **ask).bitmap()) == \
                sorted(map(number, want))
        s.rollback()
        return tuples


# --------------------------------------------------------------------------- #
# Two instances, one schedule
# --------------------------------------------------------------------------- #

def _through_or_waiting(db, done, deadline=30.0):
    """True when the other one waits for a lock, False when it is through."""
    if not SERVER:
        return not done.wait(1)
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        if done.wait(0.02):
            return False
        with db.connect() as c:
            if c.execute(text('select count(*) from pg_locks where not granted')).scalar():
                return True
    raise AssertionError('the other instance neither ended nor waits for a lock')


def race(db, first, at, second):
    """``first(session)`` stops right after its first statement that contains ``at``;
    ``second(session)`` runs meanwhile. What each returned, or ``(type, text)`` of what it raised,
    and whether the second had to wait."""
    engines = {'first': another_engine(db), 'second': another_engine(db)}
    out, waited, done = {}, [], threading.Event()

    def run(name, act):
        try:
            with Session(engines[name]) as s:
                out[name] = act(s)
        except Exception as exc:                        # noqa: BLE001 - compared by the test
            out[name] = type(exc).__name__, str(exc)

    def other():
        run('second', second)
        done.set()
    thread = threading.Thread(target=other)

    def stop(_c, _cur, statement, *_a):
        if not waited and at in ' '.join(statement.split()):
            waited.append(None)
            thread.start()
            waited[0] = _through_or_waiting(db, done)
    event.listen(engines['first'], 'after_cursor_execute', stop)
    run('first', first)
    assert waited, f'no statement had {at!r}'
    thread.join(120)
    assert not thread.is_alive()
    for engine in engines.values():
        engine.dispose()
    return out['first'], out['second'], waited[0]


MOVED = 'UPDATE zanzibar_bm_store SET stamp='           # the last statement of applying a tuple


def _lagging(db):
    """A store whose view lacks one log row, the first ``viewer`` of ``u``: applying it makes new
    bitmap rows. ``x`` and ``doc:d`` are ghosts, so a rebuild gives the others new numbers."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple(*X_VIEWS_D)
        store.add_tuple(*user('u', 'blocked', 'e'))
        store.remove_tuple(*X_VIEWS_D)
        TupleSource(s, 's').add(*user('u', 'viewer', 'e'))      # a writer that knows no view
        s.commit()
        assert store.lag() == 1


def _catch_up(s):
    return BitmapStore(s, 's').catch_up()


def _block_u(s):
    return BitmapStore(s, 's').add_tuple(*user('u', 'viewer', 'f'))


@pytest.mark.parametrize('order', ['worker first', 'writer first'])
def test_a_worker_and_a_writer_take_turns_at_the_view(db, order):
    """Both find the same row missing. The second waits, and then finds nothing missing."""
    _lagging(db)
    acts = [_catch_up, _block_u][::1 if order == 'worker first' else -1]
    *got, waited = race(db, acts[0], MOVED, acts[1])
    applied, token = got if order == 'worker first' else got[::-1]
    assert (applied, type(token), waited) == (1 if order == 'worker first' else 0, int, True), got
    assert len(right(db)) == 3
    with Session(db) as s:
        store = BitmapStore(s, 's')
        assert [store.check(*user('u', r, d)) for r, d in (
            ('viewer', 'e'), ('ok', 'e'), ('ok', 'f'))] == [True, False, True]


@pytest.mark.parametrize('order', ['worker first', 'rebuild first'])
def test_a_rebuild_and_a_worker_take_turns_at_the_view(db, order):
    """A row that the worker puts in under the old numbers must not outlive the rebuild: it
    would grant to whoever gets that number next."""
    _lagging(db)
    acts = [(_catch_up, 'INTO zanzibar_bm_obj'), (lambda s: build_bitmap_view(s, 's'),
                                                  'DELETE FROM zanzibar_bm_entity')]
    (first, at), (second, _at) = acts[::1 if order == 'worker first' else -1]
    *got, waited = race(db, first, at, second)
    applied, built = got if order == 'worker first' else got[::-1]
    assert (applied, built, waited) == (1 if order == 'worker first' else 0, None, True), got
    with Session(db) as s:
        store = BitmapStore(s, 's')
        store.add_tuple(*user('u', 'viewer', 'secret'))         # gets the number that ``e`` had
        store.add_tuple(*user('z', 'viewer', 'other'))          # and ``z`` the one of ``u``
        assert store.check(*user('z', 'viewer', 'secret')) is False
        assert store.result_keys(store.lookup('user:z')) == {
            ('doc', 'other', 'viewer'), ('doc', 'other', 'ok')}
    right(db)


@pytest.mark.parametrize('order', ['rebuild first', 'writer first'])
def test_a_rebuild_and_a_writer_take_the_two_locks_in_one_order(db, order):
    """The first stops between its two locks. In the other order each would hold one and wait
    for the other's."""
    _lagging(db)
    acts = [lambda s: BitmapStore(s, 's').rebuild(group_by={'doc': 'viewer'}),
            _block_u][::1 if order == 'rebuild first' else -1]
    at = 'FOR UPDATE' if SERVER else f'UPDATE {SchemaRecord.__tablename__} SET created_at'
    *got, waited = race(db, acts[0], at, acts[1])
    built, token = got if order == 'rebuild first' else got[::-1]
    assert (built, type(token), waited) == (None, int, True), got
    assert len(right(db)) == 3


# --------------------------------------------------------------------------- #
# Making a graph index for the id
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('first', ['the open', 'the build'])
@pytest.mark.parametrize('how', ['build_index', 'build_index bulk=False', 'adopt', 'another id'])
def test_a_first_open_and_a_build_never_deadlock(db, how, first):
    """Each stops right after it made the index's own row, with whatever else it holds."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple(*U_VIEWS_D)
        token = store.add_tuple(*U_BLOCKED)
        save_schema(s, 'idx', SCHEMA)
        s.commit()
    index = 'idx' if how == 'another id' else 's'

    def build(s):
        if how == 'adopt':
            Store.adopt(s, 's')
        else:
            build_index(s, 's', index_store_id=index, bulk=how != 'build_index bulk=False')
        return 'built'

    def open_(s):
        graph = Store(s, index)
        if index == 's':
            graph.catch_up()
            assert (graph.check(*OK), graph.lag()) == (False, 0)
        return 'open'
    acts = [open_, build][::1 if first == 'the open' else -1]
    *got, waited = race(db, acts[0], 'INSERT INTO zanzibar_store_v2 ', acts[1])
    opened, built = got if first == 'the open' else got[::-1]
    assert waited, got
    if index == 's':
        assert opened == 'open'
        assert built == 'built' if first == 'the build' else built[0] == 'IndexExists'
    else:       # two sources for one index: the first wins, the second is refused
        won, lost = got
        assert won in ('open', 'built'), got
        assert lost[0] in ('IntegrityError', 'IndexExists', 'ValueError'), got
    with Session(db) as s:
        rows = s.execute(text('select index_store_id, source_store_id, applied_log_id '
                              'from zanzibar_index_cursor_v2')).all()
        assert rows == [(index, 's' if opened == 'open' and index == 's' or built == 'built'
                         else index, token if 'built' == built or index == 's' else 0)]


@pytest.mark.parametrize('n', [2, 3])
def test_first_opens_of_one_store_take_turns(db, n):
    """Only the schema is there. Every one of them finds, or makes, the same index."""
    for k in range(4):
        with Session(db) as s:
            save_schema(s, f's{k}', SCHEMA)
            s.commit()
        out, start = [], threading.Barrier(n)

        def work(sid=f's{k}', start=start, out=out):
            engine = another_engine(db)
            try:
                with Session(engine) as s:
                    start.wait(30)
                    Store(s, sid)
                    out.append('ok')
            except Exception as exc:                    # noqa: BLE001 - reported below
                out.append(repr(exc))
            engine.dispose()
        threads = [threading.Thread(target=work) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        assert out == ['ok'] * n


@pytest.mark.parametrize('how', ['build_index', 'a first Store open', 'ensure_cursor'])
@pytest.mark.parametrize('op', ['add', 'remove'])
def test_a_write_looks_for_a_graph_index_once_it_has_the_lock(db, how, op):
    """The index's maker has the source lock and has made its cursor, not committed. A write that
    looked before it waited for the lock would see no index and go in beside it."""
    with Session(db) as s:
        token = BitmapStore(s, 's', schema=SCHEMA).add_tuple(*U_VIEWS_D)

    def make(s):
        if how == 'build_index':
            build_index(s, 's')
        elif how == 'ensure_cursor':
            ensure_cursor(s, 's', 's')
            s.commit()
        else:
            Store(s, 's')

    def write(s):
        store = BitmapStore(s, 's')
        return store.add_tuple(*U_BLOCKED) if op == 'add' else store.remove_tuple(*U_VIEWS_D)
    made, refused, waited = race(db, make, 'INSERT INTO zanzibar_index_cursor_v2 ', write)
    assert isinstance(refused, tuple) and refused[0] == 'GraphIndexOwnsWrites', refused
    assert (made, waited) == (None, True)
    with Session(db) as s:
        assert BitmapStore(s, 's').watermark() == token
        assert _tuples(s, 's') == {U_VIEWS_D}
        s.rollback()


# --------------------------------------------------------------------------- #
# The audit beside writers
# --------------------------------------------------------------------------- #

def _pair(instance):
    """A graph ``Store`` that writes and a ``BitmapStore`` that follows, each on its own engine."""
    follower = BitmapStore(instance(), 's', schema=SCHEMA)
    follower.add_tuple(*U_VIEWS_D)
    s = instance()
    build_index(s, 's')
    return Store(s, 's'), follower


@pytest.mark.parametrize('writes', [1, 3, 10 ** 6])
def test_verify_is_not_fooled_by_a_writer(db, instance, monkeypatch, writes):
    """The graph ``Store`` commits once more each time the view has just caught up, so the tuples
    that the audit reads are ahead of the view. That is a lag, not a mistake."""
    monkeypatch.setattr(bitmap_mod, '_AUDIT_TRIES', 5)
    graph, follower = _pair(instance)
    graph.add_tuple(*U_BLOCKED)
    real, sent = follower._catch_up_aside, []

    def catch_up(surface):
        real(surface)
        if len(sent) < writes:
            sent.append(graph.add_tuple(*user('u', 'viewer', f'e{len(sent)}')))
    monkeypatch.setattr(follower, '_catch_up_aside', catch_up)
    if writes > 5:
        with pytest.raises(LookupNotFresh, match='found no moment'):
            follower.verify()
        assert len(sent) == 5
        monkeypatch.undo()
        assert follower.verify() > 0
    else:
        assert follower.verify() > 0
        assert len(sent) == writes and follower.lag() == 0
    right(db)


def test_a_view_that_is_wrong_is_still_found_beside_a_writer(db, instance):
    graph, follower = _pair(instance)
    with Session(db) as s:
        s.execute(insert(TUPLE).values(store_id='s', **dict(zip(PARTS, U_BLOCKED, strict=True))))
        s.commit()
    graph.add_tuple(*user('u', 'viewer', 'e'))
    with pytest.raises(AssertionError, match='BI1: the fingerprint of the view'):
        follower.verify()


# --------------------------------------------------------------------------- #
# Three rules of one instance that only another store, or another row, can show
# --------------------------------------------------------------------------- #

def test_the_lag_counts_the_log_of_this_store_only(db, instance):
    s = instance()
    for sid in ('s', 't'):
        BitmapStore(s, sid, schema=SCHEMA)
    for sid, docs in (('t', 'ab'), ('s', 'abc'), ('t', 'cdef')):
        source = TupleSource(s, sid)
        for d in docs:
            source.add(*user('u', 'viewer', d))
        s.commit()
    stores = BitmapStore(s, 's'), BitmapStore(s, 't')
    assert [x.lag() for x in stores] == [3, 6]
    assert stores[0].catch_up() == 3
    assert [x.lag() for x in stores] == [0, 6]


@pytest.mark.parametrize('star', ['subject', 'object'])
@pytest.mark.parametrize('first', ['the name', 'the star'])
def test_a_star_beside_a_name_is_a_kind_of_its_own(db, instance, first, star):
    """The schema admits the name and not the ``*``. Whichever was stored first, a build that
    looked at one of the two would let the other through."""
    named = U_VIEWS_D
    wild = named[:2] + ('*',) + named[3:] if star == 'subject' else named[:5] + ('*',)
    s = instance()
    save_schema(s, 's', SCHEMA)
    for t in (named, wild) if first == 'the name' else (wild, named):
        s.execute(insert(TUPLE).values(store_id='s', **dict(zip(PARTS, t, strict=True))))
    s.commit()
    assert set(BitmapView(s, 's').one_tuple_of_each_kind()) == {named, wild}
    s.rollback()
    with pytest.raises(AdmissionRejected, match=r'the store holds user:.*\*'):
        build_bitmap_view(s, 's')


def test_a_row_that_breaks_a_constraint_is_recorded_as_a_stall(db, instance, monkeypatch):
    """No retry gets past an ``IntegrityError``, unlike a timeout. The other instances are told
    by the view, before they try it themselves."""
    graph, follower = _pair(instance)
    other = BitmapStore(instance(), 's')
    real, tried = BitmapView.apply_add, []

    def apply_add(self, *raw, **kw):
        if raw[3] != 'blocked':
            return real(self, *raw, **kw)
        tried.append(raw)
        raise IntegrityError('INSERT INTO zanzibar_bm_subj', {}, Exception('duplicate key'))
    with monkeypatch.context() as m:
        m.setattr(BitmapView, 'apply_add', apply_add)
        token = graph.add_tuple(*U_BLOCKED)
        with pytest.raises(IndexStalled, match='could not catch up: IntegrityError'):
            follower.check(*OK)
        with pytest.raises(IndexStalled, match=f'is stalled at .*failing row {token} '):
            other.check(*OK)
        assert len(tried) == 1
    assert other.catch_up() == 1 and follower.check(*OK) is False
    right(db)


# --------------------------------------------------------------------------- #
# Real concurrency
# --------------------------------------------------------------------------- #

POOL = ([user(u, r, d) for u in ('u', 'v') for r in ('viewer', 'blocked') for d in 'de']
        + [('...', 'user', u, 'member', 'group', g) for u in ('u', 'v') for g in 'gh']
        + [('member', 'group', 'g', 'member', 'group', 'h'),
           ('member', 'group', 'h', 'member', 'group', 'g'),        # only one of these two
           G_VIEWS_D, ('member', 'group', 'h', 'blocked', 'doc', 'd')])


def _write_from_a_process(url, seed, steps):
    """What one process did: ``(token, op, tuple)`` of every accepted write."""
    rng, mine = random.Random(seed), []
    from tests.dbengine import _sqlite_file_engine, server_engine
    engine = _sqlite_file_engine(url.database) if url.drivername == 'sqlite' else server_engine(url)
    with Session(engine) as s:
        store = BitmapStore(s, 's')
        for i in range(steps):
            op, raw = rng.choice(('ADD', 'ADD', 'REMOVE')), rng.choice(POOL)
            try:
                token = (store.add_tuple if op == 'ADD' else store.remove_tuple)(*raw)
            except AdmissionRejected:
                continue
            mine.append((token, op, raw))
            own = user(f'p{seed}', 'viewer', f'd{i}')       # nobody else touches it
            store.add_tuple(*own)
            assert store.check(*own) is True
            store.remove_tuple(*own)
            assert store.check(*own) is False
    engine.dispose()
    return mine


def test_processes_that_write_one_store_agree_with_its_log(db):
    with Session(db) as s:
        BitmapStore(s, 's', schema=SCHEMA)
    with ProcessPoolExecutor(3, mp_context=multiprocessing.get_context('spawn')) as pool:
        told = [r for work in [pool.submit(_write_from_a_process, db.url, seed, 15)
                               for seed in range(3)] for r in work.result(300)]
    with Session(db) as s:
        log = {r.id: (r.op, tuple(getattr(r, p) for p in PARTS)) for r in s.execute(
            select(LOG).where(LOG.c.store_id == 's').order_by(LOG.c.id))}
    held = set()
    for op, raw in log.values():            # each row did something, given all rows before it
        assert (raw in held) is (op == 'REMOVE')
        (held.add if op == 'ADD' else held.discard)(raw)
        assert not {POOL[12], POOL[13]} <= held                 # no cycle, in any state
    assert right(db) == held
    shared = {i: row for i, row in log.items() if not row[1][2].startswith('p')}
    # A repeated add answers with the newest token and stores nothing.
    assert shared.items() <= {(token, (op, raw)) for token, op, raw in told}
    assert len(shared) > 15


def _together(*works):
    """Run them until the first one, the writer, is through; what any of them raised."""
    stop, failed = threading.Event(), []

    def run(work, leads):
        try:
            work(stop)
        except BaseException as exc:                    # noqa: BLE001 - reported by the test
            failed.append(repr(exc))
        finally:
            if leads or failed:
                stop.set()
    threads = [threading.Thread(target=run, args=(w, i == 0)) for i, w in enumerate(works)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(300)
    assert not failed, failed
    assert not any(t.is_alive() for t in threads)


def _rounds(stop, n, seen):
    """At least ``n`` rounds for the writer, and until every other one has made six."""
    i = 0
    while (i < n or min(seen) < 6) and not stop.is_set():
        yield i
        i += 1


#: Does this surface say that ``u`` has the relation on ``doc:d``?
SURFACES = {
    'check': lambda store, r: store.check(*user('u', r, 'd')),
    'check_many': lambda store, r: store.check_many([user('u', r, 'd')])[0],
    'lookup': lambda store, r: ('doc', 'd', r) in store.result_keys(store.lookup('user:u')),
    'expand': lambda store, r: ('user', 'u', '...') in store.expand(r, 'doc:d').keys,
    'lookup_page': lambda store, r: 'd' in store.lookup_page(
        'user:u', object_type='doc', relation=r, limit=99).names,
    'lookup_bitmap': lambda store, r: number('d') in store.lookup_bitmap(
        'user:u', object_type='doc', relation=r, ids=IDS).bitmap(),
    'lookup_reverse_bitmap': lambda store, r: number('u') in store.lookup_reverse_bitmap(
        r, 'doc:d', subject_type='user', ids=IDS).bitmap(),
}


def _asks(store, relation='viewer'):
    return [says(store, relation) for says in SURFACES.values()]


@pytest.mark.parametrize('surface', SURFACES)
def test_the_first_read_after_a_revocation_has_it(db, instance, surface):
    """Whichever surface it is: the graph ``Store`` took the document back, and nobody has caught
    the bitmaps up yet."""
    graph, follower = _pair(instance)
    says = SURFACES[surface]
    assert says(follower, 'viewer') is True
    graph.remove_tuple(*U_VIEWS_D)
    assert follower.lag() == 1
    assert says(follower, 'viewer') is False
    graph.add_tuple(*U_VIEWS_D)
    assert says(follower, 'viewer') is True


def test_readers_beside_a_writer_never_see_an_allow_nobody_gave(db, instance):
    """``u`` is in the group, or the group has the document, never both. Each write is its own
    commit, so a read that mixed two states would allow. The readers pause between their
    statements, to let commits in."""
    writer = BitmapStore(instance(), 's', schema=SCHEMA)
    readers = [BitmapStore(instance(), 's') for _ in range(2)]
    writer.add_tuple(*U_IN_G)
    seen, pauses = [0, 0], random.Random(1)
    for reader in readers:
        event.listen(reader.session.get_bind(), 'before_cursor_execute',
                     lambda *_a: time.sleep(pauses.random() * 0.02))

    def write(stop):
        for _ in _rounds(stop, 25, seen):
            writer.remove_tuple(*U_IN_G)
            writer.add_tuple(*G_VIEWS_D)
            writer.remove_tuple(*G_VIEWS_D)
            writer.add_tuple(*U_IN_G)

    def read(k):
        def work(stop):
            while not stop.is_set():
                assert not any(_asks(readers[k]))
                seen[k] += 1
        return work
    _together(write, read(0), read(1))
    right(db)


def test_a_follower_is_never_behind_a_revocation_that_was_committed(db, instance):
    """The graph ``Store`` gives and takes documents; when it has taken one back, no reader of the
    bitmaps may allow it, and no audit may call the view wrong. All three catch it up."""
    graph, first = _pair(instance)
    others = [BitmapStore(instance(), 's') for _ in range(2)]
    taken, seen = [None], [0, 0, 0]

    def write(stop):
        for i in _rounds(stop, 40, seen):
            graph.add_tuple(*user('u', 'viewer', f'd{i}'))
            graph.remove_tuple(*user('u', 'viewer', f'd{i}'))
            taken[0] = i

    def patiently(call, *args, **kwargs):
        """The moment, not the view: a lock that somebody else had for too long."""
        for _ in range(50):
            try:
                return call(*args, **kwargs)
            except IndexStalled:
                raise
            except LookupNotFresh:
                time.sleep(0.01)
        raise AssertionError('never served')

    def read(k):
        def work(stop):
            while not stop.is_set():
                gone = taken[0]
                if gone is not None:
                    ask = user('u', 'viewer', f'd{gone}')
                    assert patiently(others[k].check, *ask) is False, gone
                    shape = {'object_type': 'doc', 'relation': 'viewer'}
                    page = patiently(others[k].lookup_page, 'user:u', limit=99, **shape)
                    assert f'd{gone}' not in page.names
                    seen_as = patiently(others[k].lookup_bitmap, 'user:u', ids=IDS, **shape)
                    assert number(f'd{gone}') not in seen_as.bitmap()
                assert patiently(others[k].check, *U_VIEWS_D) is True
                seen[k] += 1
        return work

    def audit(stop):
        while not stop.is_set():
            assert patiently(first.verify) > 0
            seen[2] += 1
    _together(write, read(0), read(1), audit)
    first.catch_up()
    assert first.lag() == 0
    right(db)
    for store in (first, *others):          # open since before the index, or not: all refuse
        with pytest.raises(GraphIndexOwnsWrites):
            store.remove_tuple(*U_VIEWS_D)


def test_rebuilds_under_readers(db, instance):
    """Every rebuild gives the names other numbers. A reader has the old view or the new one, and
    ids from before a rebuild are refused, never read as other names."""
    writer = BitmapStore(instance(), 's', schema=SCHEMA)
    for t in (user('x', 'viewer', 'gone'), U_IN_G, G_VIEWS_D, user('u', 'viewer', 'e'),
              user('u', 'blocked', 'e'), user('v', 'viewer', 'f')):
        writer.add_tuple(*t)
    names = {('doc', 'd', 'viewer'), ('doc', 'd', 'ok'), ('doc', 'e', 'viewer'),
             ('doc', 'e', 'blocked'), ('group', 'g', 'member')}
    readers = [BitmapStore(instance(), 's') for _ in range(2)]
    seen, whole = [0, 0], [0, 0]
    held = readers[0].lookup('user:u')
    shape = {'object_type': 'doc', 'relation': 'viewer'}

    def rebuild(stop):
        for i in _rounds(stop, 12, seen):
            # the first name of the order goes, or comes back as the last
            (writer.add_tuple if i % 2 else writer.remove_tuple)(*user('x', 'viewer', 'gone'))
            writer.rebuild(group_by=[None, {'doc': 'viewer'}, {'group': 'member'}][i % 3])
        # Between two rebuilds a listing of two pages gets through by luck only (GitHub, 2026-12-28:
        # ten for one reader, none for the other). Now that the numbers rest, each owes one.
        until = time.monotonic() + 60
        while not all(whole) and not stop.is_set() and time.monotonic() < until:
            time.sleep(0.01)

    def read(k):
        def work(stop):
            while not stop.is_set():
                assert readers[k].check(*OK) is True
                assert readers[k].check(*user('u', 'ok', 'e')) is False
                found = readers[k].lookup('user:u')
                try:
                    assert readers[k].result_keys(found) == names
                except StaleLookupIds:
                    pass                                # rebuilt between the two calls
                # Our own numbers, joined in a later statement: the same names, or none.
                ours = readers[k].lookup_bitmap('user:u', **shape)
                session = readers[k].session
                rows = session.execute(select(ENTITY.c.name).where(
                    ENTITY.c.store_id == 's', ENTITY.c.type == 'doc',
                    join_allowed(ENTITY.c.name, ours, session.get_bind()))).scalars().all()
                session.rollback()
                assert sorted(rows) in ([], ['d', 'e'])
                assert set(readers[k].lookup_bitmap('user:u', ids=IDS, **shape).bitmap()) == {
                    number('d'), number('e')}
                listed, cursor = [], None
                try:
                    while True:
                        page = readers[k].lookup_page('user:u', limit=1, cursor=cursor, **shape)
                        listed += page.names
                        cursor = page.cursor
                        if cursor is None:
                            break
                    assert sorted(listed) == ['d', 'e']
                    whole[k] += 1
                except StaleCursor:
                    assert listed in (['d'], ['e'])
                seen[k] += 1
        return work
    _together(rebuild, read(0), read(1))
    assert all(whole), 'no listing got through'
    with pytest.raises(StaleLookupIds):
        readers[0].result_keys(held)
    right(db)


# --------------------------------------------------------------------------- #
# A replica, and the size of a build
# --------------------------------------------------------------------------- #

def test_a_replica_that_may_only_read_answers_everything(db, instance):
    primary = BitmapStore(instance(), 's', schema=SCHEMA)
    for t in (U_IN_G, G_VIEWS_D, user('u', 'viewer', 'e'), user('u', 'blocked', 'e')):
        primary.add_tuple(*t)
    if SERVER:
        engine = another_engine(
            db, connect_args={'options': '-c default_transaction_read_only=on'})
    else:
        engine = create_engine(f'sqlite:///file:{db.url.database}?mode=ro&uri=true')
    with Session(engine) as s:
        replica = BitmapStore(s, 's', schema=SCHEMA)

        def answers(store):
            forward, back = store.lookup('user:u'), store.lookup_reverse('viewer', 'doc:d')
            return (_asks(store), _asks(store, 'ok'), store.result_keys(forward),
                    store.result_keys(back), store.excluded_keys(back),
                    store.expand('ok', 'doc:e'), store.watermark(), store.lag())
        assert answers(replica) == answers(primary)
        assert replica.verify() == primary.verify() > 0
        for write in (lambda: replica.add_tuple(*U_BLOCKED), replica.rebuild):
            with pytest.raises((OperationalError, ProgrammingError) if not SERVER else Exception,
                               match='read-?only'):
                write()
        token = primary.add_tuple(*U_BLOCKED)           # and it follows the primary
        assert replica.check(*OK) is replica.check(*OK, at_least=token) is False
    engine.dispose()
    right(db)


def _counting_engine(db, most):
    """An engine whose cursors note in ``most[0]`` the largest number of rows that one call to the
    database gave them. (``sqlite3`` hands rows out one by one: there, what one call returned.)"""
    if SERVER:
        import psycopg2.extensions as pg

        class Cursor(pg.cursor):
            def _note(self):
                most[0] = max(most[0], self.rowcount if self.description else 0)

            def execute(self, *a):
                super().execute(*a)
                self._note()            # without a name, the client has ALL rows now

            def fetchmany(self, *a):
                rows = super().fetchmany(*a)
                most[0] = max(most[0], len(rows))
                return rows

            def fetchall(self):
                rows = super().fetchall()
                most[0] = max(most[0], len(rows))
                return rows
        return another_engine(db, connect_args={'cursor_factory': Cursor})

    class Lite(sqlite3.Cursor):
        def fetchmany(self, *a):
            rows = super().fetchmany(*a)
            most[0] = max(most[0], len(rows))
            return rows

        def fetchall(self):
            rows = super().fetchall()
            most[0] = max(most[0], len(rows))
            return rows

    class Connection(sqlite3.Connection):
        def cursor(self, factory=Lite):
            return super().cursor(factory)
    return create_engine(db.url, connect_args={'factory': Connection})


def test_the_most_rows_a_build_ever_holds_is_a_batch(db):
    """12,000 tuples and 12,000 users. The client is told apart from the server here, unlike in
    ``test_bitmap_store.py``, which looks at the options of the statements."""
    n = 12000
    with Session(db) as s:
        save_schema(s, 's', SCHEMA)
        s.execute(insert(TUPLE), [dict(zip(PARTS, user(f'u{i}', 'viewer', f'd{i % 7}'),
                                           strict=True), store_id='s') for i in range(n)])
        s.commit()
    most = [0]
    engine = _counting_engine(db, most)
    with Session(engine) as s:
        s.execute(select(TUPLE.c.id)).all()
        assert most[0] == n                             # the instrument sees a plain read
        s.rollback()
        most[0] = 0
        build_bitmap_view(s, 's')
        assert 100 < most[0] <= 5000, most
    engine.dispose()
    with Session(db) as s:
        store = BitmapStore(s, 's')
        assert len(store.lookup_reverse('viewer', 'doc:d0', subject_type='user').node_ids) == \
            sum(i % 7 == 0 for i in range(n))
        assert store.check(*user('u8', 'viewer', 'd1')) is True
        assert store.check(*user('u8', 'viewer', 'd2')) is False
