"""``BitmapStore``: the permission store over the bitmap view, on SQLite files and PostgreSQL.

* its answers are the oracle's and ``SetEngine``'s after every op of random worlds;
* tuple, log row and view are one transaction, also when a signal cuts the write off;
* a view behind the log is caught up by an untokened read, or the read is refused, never answered;
* every read, the id translations included, answers from one state of the database;
* a store the view cannot speak for (never built, another format, a graph index beside it) is
  refused by name.

SQLite in WAL mode, for the snapshot tests in three modes; PostgreSQL when ``ZANZIBAR_TEST_DSN`` is
set. Nothing here measures time.

Sabotage evidence (2026-12-24, each alone in a copy of the tree). Counts are failed tests on
SQLite / PostgreSQL 16, of the 75 / 49 that are not the oracle worlds; control ``75 passed`` /
``49 passed``.

    a  the view applied after the commit of tuple and log row -> 5 / 5:
         assert ((1, 1) == (1, 1) and not [(1, 0)])        (log head 1, view 0, at a commit)
    b  an empty view made when only the LOG is empty -> 1 / 1: DID NOT RAISE RuntimeError
    c  a write does not look for a graph index -> 1 / 1: DID NOT RAISE GraphIndexOwnsWrites
    d  a build without ``yield_per`` -> 1 / 1:
         AssertionError: [(None, None), (None, None), (None, None)]
    e  one surface reads in the caller's session instead of the snapshot:
         check 2 / 2, check_many 1 / 1, lookup 1 / 1, lookup_reverse 1 / 1, expand 2 / 2:
           AssertionError: assert [('revoke, th...en grant', 6)] == []          (false ALLOWs)
         result_keys 1 / 1, excluded_keys 1 / 1:
           AssertionError: assert {('doc', 'e',...e', 'viewer')} == {('doc', 'd',...d', 'viewer')}
    f  a read ends the caller's transaction -> 2 / 2:
         assert (1 == 1 and True is True and 0 == 1)       (the pending row is gone)
    g  catching up moves the watermark and applies nothing -> 11 / 11: assert True is False
    h  an untokened read is served while behind -> 14 / 14: assert True is False
    i  no interrupt mark on a write -> 2 / 2:
         sqlalchemy.exc.PendingRollbackError: Can't reconnect until invalid transaction is ...
       and with a caller that rolls such a flush back -> 2 / 2:
         AssertionError: assert True is False              (a block stored, unknown to the view)
       (It SURVIVED until the signal also came between two statements.)
    j  an open reads the tuples -> 1 / 1:
         AssertionError: ['SELECT zanzibar_relation_tuple.id FROM zanzibar_relation_tuple WHERE ...
    k  the format of the view is not looked at -> 1 / 1: DID NOT RAISE RuntimeError
    l  an open rebuilds a view whose fingerprint differs -> 1 / 1, by the SELECT it needs; and 2 in
       ``test_bitmap_storage.py``: assert Header(stamp=...log_head=None) == Header(stamp=...
    m  ``verify`` without ``check_agreement`` -> 1 / 1: DID NOT RAISE InvariantViolation
    n  ``lookup_reverse`` ignores ``subject_type`` -> 1 / 1:
         AssertionError: assert {('doc', 'd',...g', 'member')} == set()
    o  a write takes no lock -> 1 / 1: (sqlite3.OperationalError) database is locked;
         (psycopg2.errors.UniqueViolation) duplicate key value violates unique constraint
         "zanzibar_bm_entity_...
    p  a stall is not recorded -> 1 / 1: Regex pattern did not match.
    q  a log row that changes nothing is skipped -> 1 / 1: DID NOT RAISE IndexStalled

The oracle worlds (8 tests), on PostgreSQL. Both mutants SURVIVED random walks alone; the fixed
first steps of each world are there for them:

    r  ``excluded_keys`` returns nothing -> 2: At index 2 diff: set() != {('user', 'u1', '...')}
    s  admission is not asked -> 8: accept/refuse disagreement on add ('...', 'user', '*', ...

A second round the same day, for what independent checks of the first one found. SQLite /
PostgreSQL, of the 53 / 47 that are not the oracle worlds, the signals or the two-state schedules;
control ``53 passed`` / ``47 passed``. ``-``: that database is not affected.

    t  ``build_index`` does not take the source lock -> 1 / 1:
         assert (True, 1, False) == (False, 0, False)      (the graph index ALLOWS what is revoked)
         ["OperationalError('(sqlite3.OperationalError) database is locked')"]
    u  ``ensure_cursor`` does not take it (a first ``Store`` open) -> - / 2:
         assert (True, 1, False) == (False, 0, False)
    u2 ``Store.adopt`` reads before it locks -> 1 / -:
         ["OperationalError('(sqlite3.OperationalError) database is locked')"]
    v  a build does not look for tuples the schema refuses -> 2 / 2: DID NOT RAISE AdmissionRejected
    w  the loser of a creation is not retried -> - / 1:
         assert [(0, 'IntegrityError'), (1, 'IntegrityError'), (2, 'IntegrityError'), (3, 'ok')] in
    w2 a creation reads before it locks -> 1 / -:
         assert [(0, 'OperationalError'), (1, 'OperationalError'), (2, 'OperationalError'), ...
    x  a failure of the moment is recorded as a stall -> 1 / 1: assert not True
    y  a stall is recorded without looking at the watermark -> 1 / 1:
         IndexStalled: check() cannot be served: the bitmap view of store 's' is stalled at log id 2
    z  catching up stops after one chunk -> 2 / 2: DID NOT RAISE OverflowError; LookupNotFresh:
         ... holds the log through 2, and the read needs 5.
    aa a write does not apply what the view lacks -> 3 / 3: assert ((4, 4) == (4, 4) and False is True)
    bb a build reads the log head before the locks -> 1 / 1: assert (('...', 'user', 'u',
         'blocked', 'doc', 'd') in {...} and 2 == 1);  sqlite3: database is locked
    cc a foreign token below the head is served -> 1 / 1: DID NOT RAISE ForeignToken
    dd an open keeps its first connection -> 1 / 1: QueuePool limit of size 1 overflow 0 reached
    ee ``verify`` takes any ``sample`` -> 1 / 1: InvariantViolation: 5 bitmap-store ...
"""
# TK-332; docs/tk332-finish-plan-2026-12-23.md D1 to D7 and build step 4.
from __future__ import annotations

import random
import signal
import sys
import threading
import time
import warnings
from collections import Counter
from contextlib import contextmanager

import pytest
from sqlalchemy import Column, MetaData, String, Table, delete, event, func, insert, select, update
from sqlalchemy.exc import DBAPIError, OperationalError
from sqlalchemy.pool import NullPool, StaticPool
from sqlmodel import Session, SQLModel, create_engine

from tests import test_bitmap_read_isolation as isolation
from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_engine_parity import _outcome, _scenarios, _Side, _World
from tests.test_bitmap_objects import UNGRANT_THEN_JOIN
from tests.test_bitmap_read_isolation import (AST, G_VIEWS_D, SCHEMA, U_BLOCKED, U_IN_G,
                                              U_VIEWS_D, X_VIEWS_D, engine)  # noqa: F401
from zanzibar import (AdmissionRejected, ExpandResult, ForeignToken, GraphIndexOwnsWrites,
                      IndexStalled, InvariantViolation, LookupNotFresh, SchemaMismatch,
                      StaleLookupIds, StoreNotFound, TablesNotCreated, UndeclaredTypeOrRelation,
                      UnsafeIsolationLevel, WatermarkGap)
from zanzibar.bitmapengine import (BitmapView, BmEntity, BmObj, BmStore, BmSubj,
                                   objects as objects_mod)
from zanzibar.graphindex import DeltaProcessor, core
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import Store, TupleSource, bitmap as bitmap_mod, build_index, save_schema
from zanzibar.store.apply import advance_index, ensure_cursor
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view
from zanzibar.store.models import TupleLog
from zanzibar.store.schema_io import open_graph_index

SERVER = bool(rdbms_dsn())
OK = U_VIEWS_D[:3] + ('ok', 'doc', 'd')
META = MetaData()
APP = Table('e4_app', META, Column('key', String, primary_key=True))
LOG, TUPLE, VIEW = TupleLog.__table__, RelationTuple.__table__, BmStore.__table__
BM_TABLES = [m.__table__ for m in (BmStore, BmEntity, BmSubj, BmObj)]


@pytest.fixture
def db(tmp_path):
    made = shared_engine(tmp_path, 'e4.db')
    META.create_all(made)
    yield made
    made.dispose()


@contextmanager
def statements(db):
    """Every statement sent on the engine meanwhile, with its context."""
    sent = []

    def note(_c, cursor, statement, _p, context, _m):
        sent.append((' '.join(statement.split()), context, cursor))
    event.listen(db, 'before_cursor_execute', note)
    try:
        yield sent
    finally:
        event.remove(db, 'before_cursor_execute', note)


def state(db, store_id='s'):
    """What another connection sees: the tuples, the log head, the view's watermark."""
    with Session(db) as other:
        return (isolation._tuples(other, store_id),
                other.execute(select(func.coalesce(func.max(LOG.c.id), 0)).where(
                    LOG.c.store_id == store_id)).scalar(),
                other.execute(select(VIEW.c.watermark).where(VIEW.c.store_id == store_id)).scalar())


def raw_view(db):
    with Session(db) as other:
        return [sorted(map(repr, other.execute(select(t)).all())) for t in BM_TABLES]


def oracle(db, store_id='s'):
    return Oracle(SCHEMA, [OracleTuple(*t) for t in state(db, store_id)[0]])


@pytest.fixture
def no_catch_up(monkeypatch):
    """A read that finds the view behind fails the test."""
    def refuse(_self, surface):
        raise AssertionError(f'{surface} had to catch up')
    monkeypatch.setattr(BitmapStore, '_catch_up_aside', refuse)


# --------------------------------------------------------------------------- #
# Answers
# --------------------------------------------------------------------------- #

class _FrontDoor(BitmapStore):
    """The names the shared comparator uses, on ``BitmapStore``."""
    check_invariants = BitmapStore.verify

    def check_agreement(self, sample):
        return self.verify(sample)

    def expand(self, *args):
        got = super().expand(*args)
        return got.keys, got.markers, got.excluded_keys


class _StoreSide:
    kind = 'store'

    def __init__(self, db, schema, owc, ops, store_id):
        self.session, self.reads = Session(db), Session(db)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')                     # UnprovenExtensionWarning
            self.writer = BitmapStore(self.session, store_id, schema=schema,
                                      object_wildcard_shapes=owc, ops=ops)
            self.eng = _FrontDoor(self.reads, store_id, ops=ops)    # another instance reads

    def apply(self, op, raw):
        before = self.writer.watermark()
        out = _outcome(getattr(self.writer, f'{op}_tuple'), *raw)
        assert not self.session.in_transaction()
        after = self.writer.watermark()
        if out[0] == 'raise':
            assert after == before
            return out
        assert out[1] == after >= before
        return 'ok', (after != before if op == 'add' else None)

    result_cover = _Side.result_cover


class _StoreWorld(_World):
    def __init__(self, db, *args, **kw):
        self.db = db
        super().__init__(*args, **kw)

    def _bitmap_side(self, store_id):
        return _StoreSide(self.db, self.schema, self.owc, self.ops, store_id)

    def _assert_ordinals(self, covers, mentioned, where):       # not on the front door
        self.ordinals_compared += 1

    def close(self):
        super().close()
        self.bm.reads.close()


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
@pytest.mark.parametrize('name', ['wildcards', 'boolean', 'owc_star_ttu', 'groups'])
def test_every_answer_is_the_oracles(db, load_fga_schema, ops, name):
    """Every surface over the full grid after every op, and the same accept or refuse as
    ``SetEngine``; written through one instance and read through another. Each world starts with
    what a random walk of this length seldom finds, then walks."""
    if name == 'groups':
        pool = [('...', 'user', u, 'member', 'group', g) for u in 'uv' for g in 'gh']
        pool += [('member', 'group', g, r, 'doc', d) for g in 'gh' for r in ('viewer', 'blocked')
                 for d in 'de'] + [('member', 'group', 'g', 'member', 'group', 'h'),
                                   ('member', 'group', 'h', 'member', 'group', 'g')]
        schema, owc = SCHEMA, frozenset()
    else:
        schema, owc, pool = _scenarios(load_fga_schema)[name]
    first, refused = {
        'wildcards': ([('member', 'group', '*', 'viewer', 'document', 'd1')],
                      ('...', 'user', '*', 'member', 'group', 'g1')),
        # a star with an exclusion
        'boolean': ([('...', 'user', '*', 'public', 'doc', 'd1'),
                     ('...', 'user', 'u1', 'blocked', 'doc', 'd1')],
                    ('...', 'user', 'u1', 'viewer', 'doc', 'd1')),
        'owc_star_ttu': ([('...', 'user', 'u1', 'viewer', 'folder', '*')],
                         ('...', 'user', 'u1', 'parent', 'doc', '*')),
        'groups': ([('member', 'group', 'g', 'member', 'group', 'h')],      # a cycle
                   ('member', 'group', 'h', 'member', 'group', 'g'))}[name]
    rng = random.Random(name)
    w = _StoreWorld(db, schema, owc, ops, pool)
    try:
        accepted = 0
        for raw in first:
            assert w.apply('add', raw) == ('ok', True)
        assert w.apply('add', refused)[0] == 'raise'
        excluded = w.bm.eng.lookup_reverse('viewer', 'doc', 'd1') if name == 'boolean' else None
        assert excluded is None or w.bm.eng.excluded_keys(excluded) == {('user', 'u1', '...')}
        for _ in range(6):
            absent = [r for r in sorted(pool) if r not in w.present]
            if absent and (not w.present or rng.random() < 0.7):
                accepted += w.apply('add', rng.choice(absent))[0] == 'ok'
            else:
                w.apply('remove', rng.choice(sorted(w.present)))
        some = rng.choice(sorted(w.present))
        assert w.apply('add', some) == ('ok', False)
        w.apply('remove', some)
        assert w.apply('remove', some)[0] == 'raise'
        w.bm.writer.rebuild()
        w.assert_state('after a rebuild')
        assert accepted >= 2 and w.checks_compared > 500 and w.lookups_compared > 30
    finally:
        w.close()


def test_a_filtered_reverse_lookup_is_that_part_of_the_full_one(db):
    with Session(db) as s:
        store = BitmapStore(s, 's', schema='''
type user
type group
  relations
    define member: [user, user:*]
type doc
  relations
    define blocked: [user]
    define base: [user, user:*, group#member]
    define viewer: base but not blocked
''')
        for t in (('user:*', 'base', 'doc:d'), ('user:x', 'blocked', 'doc:d'),
                  ('group:g#member', 'base', 'doc:d'), ('user:u', 'member', 'group:g')):
            store.add_tuple(*t)
        full = store.lookup_reverse('viewer', 'doc:d')
        assert store.excluded_keys(full) == {('user', 'x', '...')} and full.markers
        seen = 0
        declared = {'user': (), 'group': ('member',), 'doc': ('viewer',), None: ('member', 'viewer')}
        for kind, relations in declared.items():
            for predicate in ('...', None, *relations):
                part = store.lookup_reverse('viewer', 'doc:d', subject_type=kind,
                                            subject_predicate=predicate)

                def keep(t, p, kind=kind, predicate=predicate):
                    return kind in (None, t) and predicate in (None, p)
                for what in ('result_keys', 'excluded_keys'):
                    got = getattr(store, what)(part)
                    assert got == {k for k in getattr(store, what)(full) if keep(k[0], k[2])}
                    seen += len(got)
                assert part.markers == {m for m in full.markers if keep(*m)}
        assert seen > 5
        with pytest.raises(UndeclaredTypeOrRelation):
            store.lookup_reverse('viewer', 'doc:d', subject_type='nope')


# --------------------------------------------------------------------------- #
# Writes and tokens
# --------------------------------------------------------------------------- #

def test_the_view_is_in_the_transaction_of_the_log_row(db, no_catch_up):
    """At every commit of a write, and straight after it, another session finds the view at the
    head of the log, and reads the new answer without any catching up."""
    with Session(db) as s, Session(db) as other:
        store = BitmapStore(s, 's', schema=SCHEMA)
        reader = BitmapStore(other, 's')
        commits = []
        event.listen(s, 'after_commit', lambda _s: commits.append(state(db)[1:]))
        for op, t, want in (('add', U_VIEWS_D, True), ('add', U_BLOCKED, False),
                            ('remove', U_BLOCKED, True), ('remove', U_VIEWS_D, False)):
            token = getattr(store, f'{op}_tuple')(*t)
            assert type(token) is int and not s.in_transaction()
            _tuples, head, watermark = state(db)
            assert head == watermark == token
            assert commits.pop() == (token, token) and not commits
            assert reader.check(*OK) is store.check(*OK, at_least=token) is want
        assert store.verify() > 0


def test_a_write_the_view_cannot_take_stores_nothing(db, monkeypatch):
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple(*U_VIEWS_D)
        before = state(db), raw_view(db)

        def fail(*_a, **_k):
            raise ConnectionError('planted')
        with monkeypatch.context() as m:
            m.setattr(BitmapView, '_flip', fail)
            for write in (lambda: store.add_tuple(*U_BLOCKED),
                          lambda: store.remove_tuple(*U_VIEWS_D)):
                with pytest.raises(ConnectionError, match='planted'):
                    write()
                assert not s.in_transaction() and (state(db), raw_view(db)) == before
        store.add_tuple(*U_BLOCKED)                             # the retry is applied
        assert store.check(*OK) is False and store.verify() > 0


def test_refused_and_repeated_writes_change_nothing(db):
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple('member', 'group', 'g', 'member', 'group', 'h')
        token = store.add_tuple(*U_VIEWS_D)
        before = state(db), raw_view(db)
        assert store.add_tuple('user:u', 'viewer', 'doc:d') == token == store.watermark()
        for call in (lambda: store.add_tuple('member', 'group', 'h', 'member', 'group', 'g'),
                     lambda: store.add_tuple('user:u', 'ok', 'doc:d'),
                     lambda: store.add_tuple('user:a b', 'viewer', 'doc:d'),
                     lambda: store.remove_tuple('user:nobody', 'viewer', 'doc:d')):
            with pytest.raises(AdmissionRejected):
                call()
            assert not s.in_transaction() and (state(db), raw_view(db)) == before
        s.add(RelationTuple(store_id='zz', subject_predicate='...', subject_type='user',
                            subject_name='u', relation='viewer', object_type='doc',
                            object_name='pending'))
        for call in (lambda: store.add_tuple(*U_BLOCKED), lambda: store.remove_tuple(*U_VIEWS_D),
                     store.catch_up, store.refresh, store.rebuild,
                     lambda: BitmapStore(s, 's')):
            with pytest.raises(ValueError, match='pending changes'):
                call()
        assert len(s.new) == 1 and store.check(*OK) is True and len(s.new) == 1
        s.rollback()
        assert (state(db), raw_view(db)) == before


def test_tokens(db, no_catch_up):
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        other = BitmapStore(s, 't', schema=SCHEMA)
        token = store.add_tuple(*U_VIEWS_D)
        foreign = other.add_tuple(*U_VIEWS_D)
        held = store.lookup('user:u')
        reads = {'check': lambda **k: store.check(*OK, **k),
                 'check_many': lambda **k: store.check_many([OK], **k),
                 'lookup': lambda **k: store.lookup('user:u', **k),
                 'lookup_reverse': lambda **k: store.lookup_reverse('ok', 'doc:d', **k),
                 'expand': lambda **k: store.expand('ok', 'doc:d', **k)}
        for name, read in reads.items():
            assert read(at_least=token), name
            with pytest.raises(ForeignToken):
                read(at_least=foreign)
            with pytest.raises(LookupNotFresh, match='past the newest log id'):
                read(at_least=foreign + 1)
            for bad in ('1', True, -1):
                with pytest.raises((TypeError, ValueError)):
                    read(at_least=bad)
        assert type(store.expand('ok', 'doc:d')) is ExpandResult
        assert store.expand('ok', 'doc:d').keys == {
            ('user', 'u', '...'), ('doc', 'd', 'ok'), ('doc', 'd', 'viewer')}
        with pytest.raises(StaleLookupIds, match='another store object'):
            other.result_keys(held)


def test_a_token_of_another_store_is_refused_below_the_head_too(db):
    """Above the head it is refused as too new; below it, only its owner tells."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        foreign = BitmapStore(s, 't', schema=SCHEMA).add_tuple(*U_BLOCKED)
        assert store.add_tuple(*U_VIEWS_D) > foreign
        for read in (store.check, lambda *a, **k: store.lookup('user:u', **k)):
            with pytest.raises(ForeignToken):
                read(*OK, at_least=foreign)


def test_a_view_of_another_format_is_not_written_into(db):
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple(*U_VIEWS_D)
        s.execute(update(VIEW).values(format_version=1))
        s.commit()
        before = state(db), raw_view(db)
        for call in (lambda: store.add_tuple(*U_BLOCKED), lambda: store.remove_tuple(*U_VIEWS_D),
                     store.catch_up, lambda: store.check(*OK), lambda: BitmapStore(s, 's')):
            with pytest.raises(RuntimeError, match='view of format 1'):
                call()
            assert (state(db), raw_view(db)) == before
        build_bitmap_view(s, 's')
        store.add_tuple(*U_BLOCKED)
        assert store.check(*OK) is False and store.verify() > 0


# --------------------------------------------------------------------------- #
# Opening, building
# --------------------------------------------------------------------------- #

def test_an_open_reads_no_tuple_and_writes_nothing(db):
    """Nor does a check or a write read them: the tuples are the source of a rebuild and of
    ``verify``, nothing else."""
    with Session(db) as s:
        first = BitmapStore(s, 's', schema=SCHEMA)
        for t in (U_IN_G, G_VIEWS_D, X_VIEWS_D):
            first.add_tuple(*t)
        with statements(db) as sent:
            for kw in ({}, {'schema': SCHEMA}):
                store = BitmapStore(s, 's', **kw)
            assert not s.in_transaction() and len(sent) > 2
            assert not [q for q, *_ in sent if q.split()[0] in ('INSERT', 'UPDATE', 'DELETE')
                        or 'FOR UPDATE' in q]
            assert store.check(*OK) is True
            store.lookup_reverse('ok', 'doc:d')
            store.add_tuple(*U_BLOCKED)
            store.remove_tuple(*U_BLOCKED)
            touching = [q for q, *_ in sent if 'zanzibar_relation_tuple' in q]
        assert touching and not [q for q in touching if q.startswith('SELECT')], touching


def test_what_an_open_refuses(db):
    with Session(db) as s:
        with pytest.raises(StoreNotFound):
            BitmapStore(s, 's')
        BitmapStore(s, 's', schema=SCHEMA)
        with pytest.raises(SchemaMismatch):
            BitmapStore(s, 's', schema=SCHEMA + '\n    define more: [user]\n')
        assert BitmapStore(s, 's', schema=SCHEMA).check(*OK) is False
        with db.connect() as conn, Session(bind=conn) as joined:
            with pytest.raises(UnsafeIsolationLevel, match='second database connection'):
                BitmapStore(joined, 's')
        SQLModel.metadata.drop_all(db, tables=BM_TABLES)
        for call in (lambda: BitmapStore(s, 's'), lambda: BitmapStore(s, 'n', schema=SCHEMA),
                     lambda: build_bitmap_view(s, 's')):
            with pytest.raises(TablesNotCreated, match='zanzibar_bm_store'):
                call()


def test_an_adopted_store_is_never_opened_over_an_empty_view(db):
    """The tuples came from a plain engine and were adopted, so the log is EMPTY; one of them
    blocks. A view made because the log is empty would allow what it blocks."""
    with Session(db) as s:
        SetEngine(s, 's', SCHEMA).add_tuple(*U_BLOCKED)
        save_schema(s, 's', SCHEMA)
        s.commit()
        assert state(db)[1] == 0
        for kw in ({}, {'schema': SCHEMA}):
            with pytest.raises(RuntimeError, match='it has tuples or a tuple log. Build the view'):
                BitmapStore(s, 's', **kw)
        assert raw_view(db) == [[], [], [], []]
        build_bitmap_view(s, 's')
        store = BitmapStore(s, 's')
        store.add_tuple(*U_VIEWS_D)
        assert store.check(*U_VIEWS_D) is True and store.check(*OK) is False
        assert store.verify() > 0


def test_a_store_whose_log_outlived_its_tuples_needs_a_build_too(db):
    with Session(db) as s:
        graph = Store(s, 's', schema=SCHEMA)
        graph.add_tuple(*U_VIEWS_D)
        token = graph.remove_tuple(*U_VIEWS_D)
        with pytest.raises(RuntimeError, match='build_bitmap_view'):
            BitmapStore(s, 's')
        build_bitmap_view(s, 's')
        assert state(db) == (set(), token, token)
        assert BitmapStore(s, 's').check(*OK, at_least=token) is False


def test_a_build_refuses_tuples_the_schema_does_not_admit(db):
    """``lookup`` would leave out what ``check`` grants through them. ``build_index`` refuses them
    as well. A view that was there stays."""
    other = '''
type user
type doc
  relations
    define viewer: [user, user:*, doc]
'''
    for sid, (bad, words) in enumerate((
            (('...', 'doc', 'e', 'viewer', 'doc', 'd'), 'doc:e viewer doc:d'),
            (('...', 'user', '*', 'viewer', 'doc', 'd'), r'user:\* viewer doc:d'),
            (('...', 'user', 'u', 'viewer', 'doc', '*'), r'user:u viewer doc:\*.*object wildcard'))):
        with Session(db) as s:
            SetEngine(s, f's{sid}', other, object_wildcard_shapes=frozenset({('doc', 'viewer')})
                      ).add_tuple(*bad)
            save_schema(s, f's{sid}', SCHEMA)
            s.commit()
            with pytest.raises(AdmissionRejected, match=f'cannot be built: .* {words}'):
                build_bitmap_view(s, f's{sid}')
            assert not s.in_transaction() and raw_view(db) == [[], [], [], []]
            with pytest.raises(ValueError):
                build_index(s, f's{sid}')


def test_processes_that_create_the_same_store_at_once_all_open_it(db):
    """The losers find the winner's schema: the same one opens, another one is a mismatch."""
    out = []

    def work(sid, i, start):
        with Session(db) as s:
            start.wait(30)
            try:
                BitmapStore(s, sid, schema=SCHEMA if i else SCHEMA + '\n    define more: [user]\n')
                out.append((i, 'ok'))
            except Exception as exc:                    # noqa: BLE001 - compared below
                out.append((i, type(exc).__name__))
    for n in range(8):
        start = threading.Barrier(4)
        threads = [threading.Thread(target=work, args=(f's{n}', i, start)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        got = sorted(out)
        out.clear()
        assert got in ([(0, 'SchemaMismatch')] + [(i, 'ok') for i in (1, 2, 3)],
                       [(0, 'ok')] + [(i, 'SchemaMismatch') for i in (1, 2, 3)])
        with Session(db) as s:
            assert BitmapStore(s, f's{n}').verify() > 0


def test_one_connection_is_enough_for_an_idle_session(db):
    one = create_engine(db.url, pool_size=1, max_overflow=0, pool_timeout=0.5)
    with Session(one) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store = BitmapStore(s, 's')
        store.add_tuple(*U_VIEWS_D)
        with Session(db) as other:                      # a lag, for the read to catch up
            _graph(other).add_tuple(*U_BLOCKED)
        assert store.check(*OK) is False and store.lag() == 0
        store.rebuild()
        assert store.verify() > 0
    one.dispose()


def test_a_build_reads_the_log_after_it_has_the_locks(db, monkeypatch):
    """A write commits while the build waits for its first lock: the tuple is in the view, so the
    watermark must be past its log row."""
    with Session(db) as s, Session(db) as other:
        writer = BitmapStore(other, 's', schema=SCHEMA)
        writer.add_tuple(*U_VIEWS_D)
        real, late = bitmap_mod.lock_source, [U_BLOCKED]

        def lock_source(*a):
            if late:
                writer.add_tuple(*late.pop())
            return real(*a)
        monkeypatch.setattr(bitmap_mod, 'lock_source', lock_source)
        build_bitmap_view(s, 's')
        tuples, head, watermark = state(db)
        assert U_BLOCKED in tuples and head == watermark
        assert writer.check(*OK) is False and writer.verify() > 0


def test_a_build_streams_the_tuples(db):
    """At most a batch of tuples in memory: every SELECT of a build asks the driver for its rows
    in batches, which on the server is a named cursor."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        for t in (U_IN_G, G_VIEWS_D):
            store.add_tuple(*t)
        with statements(db) as sent:
            build_bitmap_view(s, 's')
        reads = [(context.execution_options.get('yield_per'), getattr(cursor, 'name', None))
                 for q, context, cursor in sent
                 if q.startswith('SELECT') and 'zanzibar_relation_tuple' in q]
        assert len(reads) == 4 and all(0 < (size or 0) <= 5000 for size, _ in reads), reads
        assert all(bool(name) is SERVER for _, name in reads), reads
        assert store.verify() > 0


def test_a_build_renumbers_and_refuses_the_old_ids(db):
    with Session(db) as s, Session(db) as other:
        store = BitmapStore(s, 's', schema=SCHEMA)
        gone = ('...', 'user', 'x', 'viewer', 'doc', 'gone')
        store.add_tuple(*gone)
        store.add_tuple(*U_VIEWS_D)
        second = BitmapStore(other, 's')
        held = store.lookup('user:u')
        keys = store.result_keys(held)
        store.remove_tuple(*gone)
        store.add_tuple(*X_VIEWS_D)
        assert store.result_keys(held) == keys                  # a write does not make it stale
        second.rebuild()
        with pytest.raises(StaleLookupIds, match='rebuilt since'):
            store.result_keys(held)
        assert store.result_keys(store.lookup('user:u')) == keys
        assert isolation._map(s)[('doc', 'd')] == 0             # the case is the hard one


# --------------------------------------------------------------------------- #
# Beside a graph Store: following its log
# --------------------------------------------------------------------------- #

@pytest.fixture
def pair(db):
    """A graph ``Store`` that writes, and a ``BitmapStore`` on the same id."""
    with Session(db) as a, Session(db) as b:
        bitmap = BitmapStore(b, 's', schema=SCHEMA)
        bitmap.add_tuple(*U_VIEWS_D)
        yield _graph(a), bitmap


def _graph(session):
    build_index(session, 's')
    return Store(session, 's')


def test_a_bitmap_store_does_not_write_beside_a_graph_index(db, pair):
    """A revocation written here would not reach the graph index, whose untokened reads would go
    on allowing it."""
    graph, bitmap = pair
    assert graph.check(*OK) is bitmap.check(*OK) is True
    before = state(db)
    for write in (lambda: bitmap.remove_tuple(*U_VIEWS_D), lambda: bitmap.add_tuple(*U_BLOCKED),
                  lambda: bitmap.add_tuple(*U_VIEWS_D)):
        with pytest.raises(GraphIndexOwnsWrites) as refusal:
            write()
        assert refusal.value.store_id == 's' and state(db) == before
        # The order that works: a Store opened before the build answers from an empty index.
        assert "build it first, with zanzibar.store.build_index(session, 's')" in str(refusal.value)
    graph.remove_tuple(*U_VIEWS_D)
    assert graph.check(*OK) is bitmap.check(*OK) is False


def _by_hand(session):
    while True:
        try:
            cursor = ensure_cursor(session, 's', 's')
            break
        except OperationalError as exc:     # SQLite: here the caller retries a busy database
            assert not SERVER and 'locked' in str(exc)
            session.rollback()
            time.sleep(0.05)
    widx, ruleset = open_graph_index(session, 's')
    advance_index(session, cursor, widx, ruleset, DeltaProcessor(widx, ruleset.compiled))
    session.commit()


@pytest.mark.parametrize('how', ['build_index', 'adopt', 'open', 'by hand'])
def test_a_graph_index_made_beside_a_write_does_not_miss_it(db, monkeypatch, how):
    """A revocation is about to commit when another session makes a graph index for the id. That
    session waits for it, so the index never starts out with an ALLOW nobody will take back."""
    made, errors, done = [], [], threading.Event()

    def make():
        try:
            with Session(db) as s:
                {'build_index': lambda: build_index(s, 's'), 'adopt': lambda: Store.adopt(s, 's'),
                 'open': lambda: Store(s, 's').catch_up(), 'by hand': lambda: _by_hand(s)}[how]()
        except Exception as exc:                        # noqa: BLE001 - reported below
            errors.append(repr(exc))
        done.set()
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        store.add_tuple(*U_VIEWS_D)
        real = bitmap_mod.commit_owned

        def commit(session):
            if session is s and not made:
                made.append(threading.Thread(target=make))
                made[0].start()
                done.wait(2)                            # without the lock it is through by now
            real(session)
        with monkeypatch.context() as m:
            m.setattr(bitmap_mod, 'commit_owned', commit)
            token = store.remove_tuple(*U_VIEWS_D)
        made[0].join(60)
        assert not errors, errors
        with Session(db) as other:
            graph = Store(other, 's')
            assert (graph.check(*OK), graph.lag(), store.check(*OK)) == (False, 0, False)
        with pytest.raises(GraphIndexOwnsWrites):
            store.add_tuple(*U_VIEWS_D)
        assert state(db)[1] == token


READS = {
    'check': lambda b: b.check(*OK),
    'check_many': lambda b: b.check_many([OK])[0],
    'lookup': lambda b: ('doc', 'd', 'ok') in b.result_keys(b.lookup('user:u')),
    'lookup_reverse': lambda b: ('user', 'u', '...') in b.result_keys(
        b.lookup_reverse('ok', 'doc:d')),
    'expand': lambda b: ('user', 'u', '...') in b.expand('ok', 'doc:d').keys}


@pytest.mark.parametrize('read', READS)
def test_an_untokened_read_catches_up_with_the_graph_store(db, pair, read):
    graph, bitmap = pair
    old = state(db)[1]
    graph.add_tuple(*G_VIEWS_D)
    token = graph.add_tuple(*U_BLOCKED)
    assert bitmap.lag() == 2
    # a token the view has reached is served as it is, without catching up
    assert bitmap.check(*OK, at_least=old) is True and bitmap.lag() == 2
    assert READS[read](bitmap) is False
    assert (bitmap.lag(), state(db)[2]) == (0, token)
    graph.remove_tuple(*U_BLOCKED)
    assert bitmap.catch_up() == 1 and bitmap.catch_up() == 0
    assert READS[read](bitmap) is True and bitmap.verify() > 0


def _refuse_blocks(monkeypatch):
    """No ``blocked`` tuple can be applied to a view."""
    real = BitmapView.apply_add

    def apply_add(self, *raw, **kw):
        if raw[3] == 'blocked':
            raise OverflowError('planted')
        return real(self, *raw, **kw)
    monkeypatch.setattr(BitmapView, 'apply_add', apply_add)


def test_a_row_that_cannot_be_applied_stalls_the_reads_and_names_itself(db, pair, monkeypatch):
    graph, bitmap = pair
    held = bitmap.lookup('user:u')
    old = graph.add_tuple(*G_VIEWS_D)
    token = graph.add_tuple(*U_BLOCKED)
    with monkeypatch.context() as m:
        _refuse_blocks(m)
        before = state(db)
        for read in READS.values():
            with pytest.raises(IndexStalled, match='planted'):
                read(bitmap)
        assert state(db) == before and bitmap.lag() == 2        # nothing half applied
        with pytest.raises(OverflowError, match='planted') as failure:
            bitmap.catch_up(batch=1)
        assert failure.value.failing_log_row[0] == token
        # one batch got through, so a token up to there is served, and nothing past it
        assert bitmap.lag() == 1 and bitmap.check(*OK, at_least=old) is True
        for call in (lambda: bitmap.check(*OK, at_least=token), lambda: bitmap.check(*OK),
                     lambda: bitmap.lookup('user:u')):
            with pytest.raises(IndexStalled, match=rf'failing row {token}.*planted'):
                call()
        assert bitmap.result_keys(held)
    with pytest.raises(IndexStalled):                           # recorded: no read retries it
        bitmap.check(*OK)
    assert bitmap.catch_up() == 1
    assert bitmap.check(*OK, at_least=token) is False and bitmap.verify() > 0


def test_a_failure_of_the_moment_is_not_recorded(db, pair, monkeypatch):
    """The next read tries again by itself. Nothing is served meanwhile."""
    graph, bitmap = pair
    token = graph.add_tuple(*U_BLOCKED)
    for failure in (OperationalError('INSERT', {}, Exception('statement timeout')),
                    DBAPIError('INSERT', {}, Exception('gone'), connection_invalidated=True),
                    WatermarkGap('not visible yet')):
        def fail(*_a, failure=failure, **_k):
            raise failure
        with monkeypatch.context() as m:
            m.setattr(BitmapView, 'apply_add', fail)
            with pytest.raises(LookupNotFresh, match='just now; retry') as refusal:
                bitmap.check(*OK)
            assert type(refusal.value) is LookupNotFresh
            with pytest.raises(type(failure)):
                bitmap.catch_up()
        with Session(db) as s:
            assert not BitmapView(s, 's').header().stalled
    assert bitmap.check(*OK) is False and state(db)[2] == token


def test_a_stall_is_not_recorded_on_a_view_that_moved_on(db, pair, monkeypatch):
    """Another process applied the row between our failure and the record of it."""
    graph, bitmap = pair
    graph.add_tuple(*U_BLOCKED)
    real = BitmapStore._record_stall
    with monkeypatch.context() as m:
        _refuse_blocks(m)

        def late(self, *a):
            m.undo()
            with Session(db) as s:
                assert BitmapStore(s, 's').catch_up() == 1
            real(self, *a)
        m.setattr(BitmapStore, '_record_stall', late)
        with pytest.raises(OverflowError, match='planted'):
            bitmap.catch_up()
    graph.add_tuple(*X_VIEWS_D)
    assert bitmap.check(*X_VIEWS_D) is True and bitmap.verify() > 0


@pytest.mark.parametrize('lag', [1, 2, 5])
def test_a_lag_longer_than_a_chunk(db, monkeypatch, lag):
    """By a read, by ``catch_up``, and by a write: a ``TupleSource`` writes the same id in turn
    with the store."""
    monkeypatch.setattr(bitmap_mod, '_LOG_CHUNK', 2)
    with Session(db) as a, Session(db) as b:
        store = BitmapStore(b, 's', schema=SCHEMA)
        source = TupleSource(a, 's')

        def behind(n):
            for i in range(lag):
                source.add('...', 'user', f'u{n}', 'viewer', 'doc', f'd{i}')
            a.commit()
            assert store.lag() == lag
            return '...', 'user', f'u{n}', 'ok', 'doc', f'd{lag - 1}'
        assert store.check(*behind(0)) is True
        last = behind(1)
        assert store.catch_up() == lag and store.check(*last) is True
        last = behind(2)
        token = store.add_tuple(*U_VIEWS_D)
        assert state(db)[1:] == (token, token) and store.check(*last, at_least=token) is True
        behind(3)
        assert store.add_tuple(*U_VIEWS_D) == store.watermark() > token     # a no-op, caught up
        behind(4)
        store.remove_tuple('...', 'user', 'u4', 'viewer', 'doc', f'd{lag - 1}')
        assert store.lag() == 0 and store.verify() > 0


def test_a_view_that_did_not_move_is_never_taken_for_a_fresh_one(db, pair, monkeypatch):
    """The catch-up does nothing, for whatever reason: refused, not answered."""
    graph, bitmap = pair
    token = graph.add_tuple(*U_BLOCKED)
    monkeypatch.setattr(BitmapStore, '_follow', lambda self, *_a: 0)
    for read in (*READS.values(), lambda b: b.verify()):
        with pytest.raises(LookupNotFresh, match=f'the read needs {token}'):
            read(bitmap)


def test_a_log_row_that_changes_nothing_is_an_error(db, pair):
    """The view would be out of step with the log, and saying nothing would hide it."""
    graph, bitmap = pair
    graph.add_tuple(*U_BLOCKED)
    with Session(db) as s:
        assert BitmapView(s, 's').apply_add(*U_BLOCKED)         # behind the log's back
        s.commit()
    with pytest.raises(IndexStalled, match='ADD changes nothing'):
        bitmap.check(*OK)
    build_bitmap_view(bitmap.session, 's')
    assert bitmap.check(*OK) is False and bitmap.verify() > 0


def test_a_log_row_that_would_be_skipped_is_refused(db, pair, monkeypatch):
    """A writer without the lock can commit a lower log id later. ``log_gap`` finds it (its own
    tests say when); here it reports one, on both ways into the view."""
    graph, bitmap = pair
    with Session(db) as s:
        store = BitmapStore(s, 'alone', schema=SCHEMA)
        store.add_tuple(*U_VIEWS_D)
        graph.add_tuple(*U_BLOCKED)
        asked = []
        monkeypatch.setattr(bitmap_mod, 'log_gap', lambda *a: asked.append(a[2:]) or 7)
        before = state(db), state(db, 'alone')
        with pytest.raises(WatermarkGap, match='would skip committed log row 7'):
            store.add_tuple(*U_BLOCKED)
        with pytest.raises(WatermarkGap, match='would skip committed log row 7'):
            bitmap.catch_up()
        assert (state(db), state(db, 'alone')) == before and len(asked) == 2
        for at, head, seen in asked:
            assert at < head and seen == [head]


def test_a_read_leaves_the_callers_transaction_alone(db, pair):
    """An application row is staged and flushed, the view is behind, and the read has to catch
    it up. SQLite has one write lock and the caller holds it, so the read says so there."""
    graph, bitmap = pair
    graph.add_tuple(*U_BLOCKED)
    s = bitmap.session
    s.execute(insert(APP), [{'key': 'mine'}])

    def mine(session):
        return session.execute(select(APP.c.key)).scalars().all()
    if SERVER:
        assert bitmap.check(*OK) is False
    else:
        with pytest.raises(LookupNotFresh, match='Commit or roll back first'):
            bitmap.check(*OK)
    assert s.in_transaction() and mine(s) == ['mine']           # neither rolled back ...
    with Session(db) as other:
        assert mine(other) == []                                # ... nor committed
    s.rollback()
    assert mine(s) == []
    s.rollback()
    assert bitmap.check(*OK) is False
    s.execute(insert(APP), [{'key': 'kept'}])                   # and with nothing to catch up
    for read in READS.values():
        assert read(bitmap) is False
    assert bitmap.lag() == 0 and bitmap.verify() > 0
    assert mine(s) == ['kept']
    s.commit()
    assert mine(s) == ['kept']
    s.rollback()


def test_a_read_only_connection_reads_and_does_not_catch_up(db, pair):
    graph, bitmap = pair
    if SERVER:
        ro = create_engine(db.url, connect_args={'options': '-c default_transaction_read_only=on'},
                           isolation_level='READ COMMITTED')
    else:
        ro = create_engine(f'sqlite:///file:{db.url.database}?mode=ro&uri=true',
                           connect_args={'timeout': 0.1})
    with Session(ro) as s:
        replica = BitmapStore(s, 's')                           # an open writes nothing
        assert replica.check(*OK) is True and replica.verify() > 0
        token = graph.add_tuple(*U_BLOCKED)
        for call in (lambda: replica.check(*OK), lambda: replica.check(*OK, at_least=token)):
            with pytest.raises(LookupNotFresh, match='read-only' if SERVER else 'behind its log'):
                call()
        assert replica.check(*OK, at_least=token - 1) is True   # served, and said to be old
        bitmap.catch_up()
        assert replica.check(*OK) is False
    ro.dispose()


def test_catch_up_arguments(pair):
    _graph_store, bitmap = pair
    for bad, error in ((0, ValueError), (-1, ValueError), (True, TypeError), ('1', TypeError)):
        with pytest.raises(error, match='batch must be'):
            bitmap.catch_up(batch=bad)


# --------------------------------------------------------------------------- #
# One read, one state
# --------------------------------------------------------------------------- #

SCHEDULES = {**isolation.SCHEDULES, 'ungrant, then join': UNGRANT_THEN_JOIN}


def _asks(surface, store, relation):
    """Does the read say that ``u`` has ``doc:d``?"""
    if surface == 'check':
        return store.check('...', 'user', 'u', relation, 'doc', 'd')
    if surface == 'check_many':
        return store.check_many([('...', 'user', 'u', relation, 'doc', 'd')])[0]
    if surface == 'lookup':
        return ('doc', 'd', relation) in store.result_keys(store.lookup('user:u'))
    if surface == 'lookup_reverse':
        return ('user', 'u', '...') in store.result_keys(store.lookup_reverse(relation, 'doc:d'))
    assert surface == 'expand'
    return ('user', 'u', '...') in store.expand(relation, 'doc:d').keys


def _writer_at(engine, k, act):  # noqa: F811
    """A listener that lets ``act`` in just before the ``k``-th statement of the others;
    ``(listener, [statements seen])``."""
    seen, busy = [0], [False]

    def let_in(*_a):
        if not busy[0]:
            seen[0] += 1
            if seen[0] == k + 1:
                busy[0] = True
                try:
                    act()
                finally:
                    busy[0] = False
    return let_in, seen


def _at_every_position(engine, prepare, act, read, prefix='p'):  # noqa: F811
    """``read(store)`` once per statement position, with ``act(writer)`` let in there, on a
    store of its own; yields what each returned."""
    for k in range(200):
        with Session(engine) as ws, Session(engine) as rs:
            writer = BitmapStore(ws, f'{prefix}{k}', schema=SCHEMA)
            for t in prepare:
                writer.add_tuple(*t)
            reader = BitmapStore(rs, f'{prefix}{k}')
            let_in, seen = _writer_at(engine, k, lambda writer=writer: act(writer))
            event.listen(engine, 'before_cursor_execute', let_in)
            try:
                got = read(reader)
            finally:
                event.remove(engine, 'before_cursor_execute', let_in)
        if seen[0] <= k:
            assert k >= 3
            return
        yield k, got
    raise AssertionError('the read never ended')


def _commit_quietly(engine, call):  # noqa: F811
    """Without WAL a commit cannot get past a reader: then the read had one state anyway."""
    try:
        call()
    except OperationalError as exc:
        assert engine.mode == 'rollback' and 'locked' in str(exc)


@pytest.fixture
def short_waits(monkeypatch):
    """The writer runs inside the read it would wait for, on the same thread."""
    monkeypatch.setattr(core, 'SQLITE_BUSY_TIMEOUT_MS', 50)


SURFACES = ['check', 'check_many', 'lookup', 'lookup_reverse', 'expand']


def _false_allows(engine, surface):  # noqa: F811
    allowed = []
    for name, (before, first, second, relation) in SCHEDULES.items():
        def act(writer, steps=(first, second)):
            for op, t in steps:
                _commit_quietly(engine, lambda op=op, t=t: getattr(writer, f'{op}_tuple')(*t))
        for k, answer in _at_every_position(
                engine, before, act, lambda s, r=relation: _asks(surface, s, r), name):
            if answer:
                allowed.append((name, k))
    return allowed


@pytest.mark.usefixtures('short_waits')
@pytest.mark.parametrize('surface', SURFACES)
def test_no_read_mixes_two_states(engine, surface):  # noqa: F811
    """Two commits are let in at every position. In none of the three states does the subject
    have the document."""
    assert _false_allows(engine, surface) == []


@pytest.mark.usefixtures('short_waits')
@pytest.mark.parametrize('surface', SURFACES)
def test_the_same_schedules_without_the_snapshot(engine, monkeypatch, surface):  # noqa: F811
    """The control: without the snapshot, a false ALLOW on every surface. (Not where the
    engine's own ``BEGIN`` listener makes every transaction a snapshot.)"""
    @contextmanager
    def plain(session):
        with Session(session.get_bind()) as side:
            yield side
    monkeypatch.setattr(bitmap_mod, 'snapshot_read', plain)
    assert bool(_false_allows(engine, surface)) is (engine.mode != 'wal-begin')


@pytest.mark.usefixtures('short_waits')
@pytest.mark.parametrize('surface', ['expand', 'lookup', 'excluded_keys'])
def test_a_rebuild_between_two_statements_never_gives_a_wrong_name(engine, surface):  # noqa: F811
    """``d`` is number 1 before the rebuild and 0 after it, where 1 is ``e``, which ``u`` may not
    see. ``expand`` is one read, so it is right every time; a result kept between two calls is
    right, or refused."""
    before = [('...', 'user', 'x', 'viewer', 'doc', 'gone'),
                          ('...', 'user', 'x0', 'viewer', 'doc', 'd'), U_VIEWS_D,
                          ('...', 'user', 'x', 'viewer', 'doc', 'e')]
    stale = right = 0

    def act(writer):
        _commit_quietly(engine, lambda: writer.remove_tuple(*before[0]))
        _commit_quietly(engine, writer.rebuild)

    def read(store):
        nonlocal stale, right
        try:
            if surface == 'expand':
                got = store.expand('viewer', 'doc:d').keys
                want = {('user', 'x0', '...'), ('user', 'u', '...'), ('doc', 'd', 'viewer')}
            else:
                res = store.lookup('user:u')
                if surface == 'excluded_keys':          # the same ids, through the other door
                    res.node_ids, res.excluded_node_ids = set(), res.node_ids
                    got = store.excluded_keys(res)
                else:
                    got = store.result_keys(res)
                want = {('doc', 'd', 'viewer'), ('doc', 'd', 'ok')}
            assert got == want
            right += 1
        except StaleLookupIds:
            stale += 1
            assert surface != 'expand'
    for _ in _at_every_position(engine, before, act, read):
        pass
    assert right and (stale > 0) is (surface != 'expand'), (right, stale)


# --------------------------------------------------------------------------- #
# Interrupts
# --------------------------------------------------------------------------- #

class SignalAt:
    """A real SIGINT at the ``n``-th of these: a statement or a commit on the engine, or a line of
    ``store/bitmap.py`` (the first two times it runs). Between the statements lie the places where
    one row is stored and the next is not."""

    def __init__(self, db, n):
        self.db, self.left, self.done, self.runs = db, n, False, Counter()

    def __call__(self, *_a):
        if not self.done:
            self.left -= 1
            if self.left < 0:
                self.done = True
                signal.raise_signal(signal.SIGINT)

    def _line(self, frame, kind, _arg):
        if kind == 'line' and frame.f_code.co_filename == bitmap_mod.__file__:
            self.runs[frame.f_code, frame.f_lineno] += 1
            if self.runs[frame.f_code, frame.f_lineno] <= 2:
                self()
        return self._line

    def _call(self, frame, _kind, _arg):
        return self._line if frame.f_code.co_filename == bitmap_mod.__file__ else None

    def __enter__(self):
        # a run in the background starts with SIGINT ignored
        self.before = signal.signal(signal.SIGINT, signal.default_int_handler)
        for name in ('before_cursor_execute', 'commit'):
            event.listen(self.db, name, self)
        self.tracing = sys.gettrace()
        sys.settrace(self._call)
        return self

    def __exit__(self, *_exc):
        sys.settrace(self.tracing)
        for name in ('before_cursor_execute', 'commit'):
            event.remove(self.db, name, self)
        signal.signal(signal.SIGINT, self.before)


#: name -> (tuples before, the call, tuples after it)
CUT = {
    'add': ([U_VIEWS_D], lambda b: b.add_tuple(*U_BLOCKED), {U_VIEWS_D, U_BLOCKED}),
    'remove': ([U_VIEWS_D], lambda b: b.remove_tuple(*U_VIEWS_D), set()),
    'rebuild': ([U_VIEWS_D, U_BLOCKED], lambda b: b.rebuild(), {U_VIEWS_D, U_BLOCKED}),
    'create': ([], lambda b: BitmapStore(b.session, b.store_id, schema=SCHEMA), set()),
    'catch_up': ([U_VIEWS_D, U_BLOCKED], lambda b: b.catch_up(), {U_VIEWS_D, U_BLOCKED}),
    'read': ([U_VIEWS_D, U_BLOCKED], lambda b: b.check(*OK), {U_VIEWS_D, U_BLOCKED}),
}


@pytest.mark.parametrize('what', CUT)
def test_a_signal_anywhere_in_a_write_leaves_it_whole_or_absent(db, what):
    """The caller swallows the interrupt and commits. Another connection then finds the write
    whole or not there, never a tuple or a log row the view does not know of; no lock is left;
    and the same object goes on."""
    before, call, after = CUT[what]
    own = create_engine(db.url, poolclass=NullPool)     # an interrupt can spoil a pooled one
    n, cuts, cut = 0, 0, None
    while cut is None or cut.done:
        sid = f'c{n}'
        with Session(own) as s:
            store = None
            if what == 'create':
                store = type('Late', (), {'session': s, 'store_id': sid})()
            else:
                store = BitmapStore(s, sid, schema=SCHEMA)
                for t in before:
                    store.add_tuple(*t)
            if what in ('catch_up', 'read'):            # the block is in the log alone
                view = BitmapView(s, sid)
                at = s.execute(select(func.min(LOG.c.id)).where(LOG.c.store_id == sid)).scalar()
                assert view.apply_remove(*U_BLOCKED, watermark=at)
                s.commit()
                assert store.lag() == 1
            s.rollback()
            old = state(own, sid)
            cut = SignalAt(own, n)
            with cut:
                try:
                    call(store)
                except KeyboardInterrupt:
                    cuts += 1
            s.commit()                                  # as if nothing had happened
            tuples, head, watermark = now = state(own, sid)
            assert tuples in (set(before), after), n
            assert now == old or watermark == head, (n, now)
            if what == 'create':
                assert (watermark is None) is (now == old), n
                store = BitmapStore(s, sid, schema=SCHEMA)
            else:
                if tuples != after:
                    call(store)
                assert state(own, sid)[0] == after
            with Session(own) as other:                 # nothing is locked
                second = BitmapStore(other, sid)
                assert second.check(*OK) is store.check(*OK) is False
                assert second.lag() == 0 and second.verify() > 0
                second.add_tuple(*X_VIEWS_D)
            assert store.check(*X_VIEWS_D) is True
        n += 1
    own.dispose()
    assert cuts > 20, cuts


# --------------------------------------------------------------------------- #
# Several writers, other sessions, the audit
# --------------------------------------------------------------------------- #

def test_writers_in_several_threads_take_turns(db):
    """Half of the tuples are everyone's: one add of each is the write, the others get a
    watermark back."""
    with Session(db) as s:
        BitmapStore(s, 's', schema=SCHEMA)
    tokens, failed = [], []
    start = threading.Barrier(3)

    def work(name):
        try:
            with Session(db) as s:
                store = BitmapStore(s, 's')
                start.wait(30)
                for i in range(8):
                    who = 'all' if i % 2 else name
                    tokens.append(store.add_tuple('...', 'user', who, 'viewer', 'doc', f'd{i}'))
                    assert store.check('...', 'user', who, 'ok', 'doc', f'd{i}') is True
                store.remove_tuple('...', 'user', name, 'viewer', 'doc', 'd0')
        except BaseException as exc:                    # noqa: BLE001 - reported below
            failed.append(exc)
    threads = [threading.Thread(target=work, args=(f't{i}',)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    assert not failed and len(tokens) == 24
    tuples, head, watermark = state(db)
    assert head == watermark and len(tuples) == 4 + 3 * 3
    with Session(db) as s:
        assert BitmapStore(s, 's').verify() > 0


def test_a_session_without_autoflush_and_one_in_memory(db):
    memory = create_engine('sqlite://', poolclass=StaticPool,
                           connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(memory)
    for bind in (db, memory):
        with Session(bind, autoflush=False) as s:
            store = BitmapStore(s, 's', schema=SCHEMA)
            for t in (U_IN_G, G_VIEWS_D, U_BLOCKED):
                store.add_tuple(*t)
            assert store.check(*OK) is False
            store.remove_tuple(*U_BLOCKED)
            assert READS['expand'](store) is READS['lookup'](store) is True
            store.rebuild()
            assert store.verify() > 0 and not s.in_transaction()
            store.refresh()
            assert store.result_keys(store.lookup('user:u')) == {
                (t, n, r) for t, r in AST for n in 'dg'
                if Oracle(SCHEMA, [OracleTuple(*x) for x in isolation._tuples(s)]).check(
                    '...', 'user', 'u', r, t, n)}
    memory.dispose()


def test_a_memory_store_follows_a_graph_store_on_its_one_connection():
    memory = create_engine('sqlite://', poolclass=StaticPool)
    SQLModel.metadata.create_all(memory)
    with Session(memory) as s:
        bitmap = BitmapStore(s, 's', schema=SCHEMA)
        bitmap.add_tuple(*U_VIEWS_D)
        graph = _graph(s)
        graph.add_tuple(*U_BLOCKED)
        assert bitmap.lag() == 1 and bitmap.check(*OK) is False and bitmap.lag() == 0
    memory.dispose()


def test_verify_sees_a_view_that_is_wrong(db):
    """Either half of it: a tuple the view does not have, and two reads that disagree."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        for t in (U_VIEWS_D, U_BLOCKED):
            store.add_tuple(*t)
        assert store.verify() > 0
        s.execute(delete(TUPLE).where(TUPLE.c.relation == 'viewer'))
        s.commit()
        with pytest.raises(InvariantViolation, match='BI1: the fingerprint of the view'):
            store.verify()
        for bad, error in ((0, ValueError), (-1, ValueError), (True, TypeError), ('a', TypeError)):
            with pytest.raises(error, match='sample must be an int >= 1'):
                store.verify(sample=bad)
        for translate in ('result_keys', 'excluded_keys'):
            with pytest.raises(TypeError, match=rf'^{translate}\(\)'):
                getattr(store, translate)({1})
        with pytest.raises(RuntimeError, match='is not stored: rebuild the view'):
            store.remove_tuple(*U_VIEWS_D)
        store.rebuild()
        assert store.verify() > 0 and store.check(*U_VIEWS_D) is False


def test_verify_asks_the_reads_against_each_other(db, monkeypatch):
    """The stored view is right here; one evaluator is not."""
    with Session(db) as s:
        store = BitmapStore(s, 's', schema=SCHEMA)
        for t in (U_VIEWS_D, U_BLOCKED):
            store.add_tuple(*t)
        monkeypatch.setattr(objects_mod._Truth, 'subtract', lambda self, a, b: a)
        assert store.check(*OK) is True                         # a false ALLOW
        with pytest.raises(InvariantViolation, match='BI3: .* answers differ'):
            store.verify()
