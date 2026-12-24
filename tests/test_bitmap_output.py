"""What ``BitmapStore`` hands to an application's own query: ``lookup_bitmap``,
``lookup_reverse_bitmap``, their SQL conditions, and ``lookup_page``.

* The rows a query shows are the rows ``check`` and the oracle allow, one by one, in both
  directions, for bare subjects and usersets, with this store's numbers and with the caller's.
* A name the answer has no number for is listed or refused, never lost.
* A condition made before a rebuild shows nothing after it.
* No answer mixes two states of the database, and none is older than what was committed.
* A listing in pages shows nothing twice and nothing that is revoked by then.

A SQLite file in WAL and in rollback-journal mode; PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set.
That the SQL conditions themselves are right is in ``tests/test_bitmap_output_types.py``.
Nothing here measures time.

Sabotage (2026-12-24; one edit at a time in a copy of the tree, each file restored). Counts are
failed tests on SQLite / PostgreSQL 16, without the two-state schedules; control ``35 passed`` /
``18 passed``. Edits are in ``store/bitmap.py`` unless named. "Wrong ALLOW" marks a break that
shows a row nobody granted.

    a  the exclusions under a star are dropped (wrong ALLOW) -> 14 / 7:
         assert (True and set() == {7, 8}
    b  ``bitmap_sql.py``: under ``covers_all`` a name the map does not know is refused -> 14 / 7:
         AssertionError: assert {'amy'} == {'Bob', 'amy', 'cat', 'new'}
    c  ``bitmap_sql.py``: the generation is not compared (wrong ALLOW) -> 5 / 2:
         AssertionError: assert {'d1'} == set()
         AssertionError: [{'d'}, {'d'}, {'e'}, {'e'}, {'e'}, {'e'}, ...]
    d  a name without a number is not listed in ``unmapped`` -> 2 / 1:
         AssertionError: assert (() == ('new',)
    e  an EXCLUDED name without a number does not raise (wrong ALLOW) -> 2 / 1, and the same in
       ``bitmap_lookup.py`` for the caller's ids -> 4 / 2: DID NOT RAISE ValueError;
         TypeError: object of type 'generator' has no len()
    f  the generation is read after the numbers (wrong ALLOW) -> 3 / 1:
         AssertionError: [{'d'}, {'d'}, {'e'}, {'e'}, {'e'}, {'e'}, ...]
    g  a page does not look at the cursor's generation -> 2 / 1: DID NOT RAISE StaleCursor
    h  nor at its question -> 4 / 2: DID NOT RAISE ValueError
    i  a page starts AT the last object shown -> 12 / 6: assert ('0',) == ('1',)
    j  a full last page still has a cursor -> 2 / 1:
         AssertionError: assert (('7', 'new') == ('7', 'new')
    k  the log head is passed off as the watermark, for a bitmap or a page -> 2 / 1 each:
         AssertionError: objects;  AssertionError: page
    l  the resolver runs inside the snapshot -> 2 / 2: QueuePool limit of size 1 overflow 0 reached;
         assert {0} == {1}
    m  the stand-in number of an unmentioned object stays in ``ids`` -> 2 / 1:
         AssertionError: assert (('new',) == ('new',)
    n  ``bitmap_lookup.py``: the refusal does not name ``catch_up()`` -> 2 / 1:
         AssertionError: Regex pattern did not match.
    o  the token is not looked at -> 2 / 1: AssertionError: objects
    p  ``subject_predicate`` is ignored -> 12 / 6: AssertionError: assert (() == ('new',)
    q  ``covers_all`` is never set for objects -> 2 / 1: assert False is ('amy' == 'amy'
    r  a page under ``covers_all`` lists nothing of it -> 2 / 1: assert set() == {'d1', 'd2'}
    s  the unmentioned object's name is not put back -> 4 / 2: RuntimeError: the bitmap view of
         store 's' lists objects it has no name for
    t  a page under ``covers_all`` ignores exclusions -> GREEN: no schema gives an object star an
         exclusion (an object wildcard under a boolean relation is refused). The line stays in case
         one ever does.

The two-state schedules have their own control in here:
``test_the_same_schedules_without_the_snapshot`` finds the false ALLOW on all four surfaces.
"""
# TK-332, TK-318; docs/tk332-finish-plan-2026-12-23.md D11 to D14 and build step 7.
from __future__ import annotations

import random
import warnings
from contextlib import contextmanager

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, insert, select
from sqlmodel import Session, create_engine

from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_read_isolation import U_BLOCKED, U_VIEWS_D, engine  # noqa: F401
from tests.test_bitmap_store import (SCHEDULES, _at_every_position, _commit_quietly,
                                     short_waits)  # noqa: F401
from tests.test_tk318_bitmap_sql import _assert_rows, _own_ids, _rollback_journal, _six
from zanzibar import (BitmapIds, ForeignToken, LookupNotFresh, StaleCursor, Store,
                      UndeclaredTypeOrRelation, allowed_ids_clause, join_allowed)
from zanzibar.bitmap_lookup import IdMapTable, LibraryIds
from zanzibar.bitmapengine import VIRTUAL, BmEntity, BmStore
from zanzibar.bitmapengine import objects as objects_mod
from zanzibar.graphindex.id_map import GRAPH_ID_MAP
from zanzibar.setengine import ALL_SETOPS
from zanzibar.store import bitmap as bitmap_mod
from zanzibar.store.bitmap import BitmapStore

SCHEMA = '''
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
    define blocked: [user, group#member]
    define viewer: [user, user:*, group#member, group:*#member] or viewer from parent
    define ok: viewer but not blocked
'''
STARS = '''
type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder]
    define viewer: [user] or viewer from parent
'''
META = MetaData()
KEYS = {'user': ['amy', 'bob', 'cat', 'Bob', 'new', None], 'group': ['g', 'h', 'i', 'new', None],
        'doc': ['d0', 'd1', 'd2', 'd3', 'D3', 'new', None]}
#: The application's tables: an integer key, the string the tuples use, a filter column.
APP = {t: Table(f'e7_{t}', META, Column('id', Integer, primary_key=True), Column('key', String),
                Column('public', Integer, nullable=False)) for t in KEYS}
MAP = IdMapTable(BmEntity.__table__, BmStore.__table__)
ASK = {'object_type': 'doc', 'relation': 'ok'}


@pytest.fixture(params=['server'] if rdbms_dsn() else ['wal', 'rollback'])
def db(request, tmp_path):
    made = shared_engine(tmp_path, 'e7.db', sqlite_factory=(
        _rollback_journal if request.param == 'rollback' else None))
    META.drop_all(made)
    META.create_all(made)
    with made.begin() as c:
        for t, keys in KEYS.items():
            c.execute(insert(APP[t]), [{'id': 10 * i + 3, 'key': k, 'public': i % 2}
                                       for i, k in enumerate(keys)])
    yield made
    made.dispose()


@pytest.fixture
def session(db):
    with Session(db) as s:
        yield s


def _store(session, store_id='s', schema=SCHEMA, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                         # UnprovenExtensionWarning
        return BitmapStore(session, store_id, schema=schema, **kwargs)


def _numbers(session, entity_type, store_id='s'):
    """The map as it is stored: ``{name: ordinal}``."""
    t = BmEntity.__table__
    return dict(session.execute(select(t.c.name, t.c.ordinal).where(
        t.c.store_id == store_id, t.c.type == entity_type)).all())


def _names(session, result, entity_type, store_id='s'):
    """``(allowed, excluded)`` by name, through the map; every number has to have one."""
    back = {o: n for n, o in _numbers(session, entity_type, store_id).items()}
    return {back[o] for o in result.bitmap()}, {back[o] for o in result.excluded_bitmap()}


def _shown(session, table, condition):
    return set(session.execute(select(table.c.key).where(condition)).scalars())


def _pages(store, *args, limit, **ask):
    out, cursor = [], None
    while True:
        page = store.lookup_page(*args, limit=limit, cursor=cursor, **ask)
        assert len(page.names) == limit or (page.cursor is None and len(page.names) <= limit)
        out += page.names
        cursor = page.cursor
        if cursor is None:
            return out


# --------------------------------------------------------------------------- the right rows

@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
@pytest.mark.parametrize('seed', [0, 1])
def test_the_rows_are_those_check_and_the_oracle_allow(session, seed, ops):
    """Random worlds with everything that puts an exclusion under a star, both directions, bare
    subjects and usersets, every SQL form, alone and beside the application's own conditions."""
    rng = random.Random(seed)
    store = _store(session, ops=ops)
    users, docs = ['amy', 'bob', 'cat'], ['d0', 'd1', 'd2', 'd3']
    subjects = [*(f'user:{u}' for u in users), *(f'group:{g}#member' for g in 'ghi')]
    pool = [(s, 'viewer', f'doc:{d}') for d in docs
            for s in (*subjects, 'user:*', 'user:*', 'group:*#member')]
    pool += [(s, 'blocked', f'doc:{d}') for d in docs for s in subjects]
    pool += [(f'user:{u}', 'member', f'group:{g}') for u in users for g in 'ghi']
    pool += [('group:h#member', 'member', 'group:g'), ('group:i#member', 'member', 'group:h')]
    pool += [('group:g#member', 'viewer', 'folder:f'), *(('folder:f', 'parent', f'doc:{d}')
                                                         for d in docs)]
    # what a walk this short can miss: an exclusion under each kind of star, and three objects
    first = [('user:*', 'viewer', 'doc:d0'), ('user:amy', 'blocked', 'doc:d0'),
             ('group:*#member', 'viewer', 'doc:d0'), ('group:h#member', 'blocked', 'doc:d0'),
             *(('user:cat', 'viewer', f'doc:{d}') for d in docs)]
    pool = sorted(set(pool) - set(first))
    live: set = set()
    seen = dict.fromkeys(('some', 'all users', 'but users', 'all groups', 'but groups', 'pages'), 0)
    for turn in range(3):
        for tup in first * (turn == 0) + rng.sample(pool, 17 * (turn > 0)):
            (store.remove_tuple if tup in live else store.add_tuple)(*tup)
            live ^= {tup}
        oracle = Oracle(SCHEMA, [OracleTuple(*_six(t)) for t in sorted(live)])

        def may(subject, relation, obj, oracle=oracle):
            predicate, s_type, s_name, _, o_type, o_name = _six((subject, relation, obj))
            answer = store.check(subject, relation, obj)
            assert answer == oracle.check(predicate, s_type, s_name, relation, o_type, o_name)
            return answer
        head = store.watermark()
        for subject in ['user:cat', *rng.sample(subjects, 3)] + ['user:new', 'group:new#member']:
            def objects(ids, subject=subject, head=head):
                got = store.lookup_bitmap(subject, ids=ids, **ASK)
                assert got.watermark == head and not got.unmapped and not got.covers_all
                return got
            want = _assert_rows(session, APP['doc'], objects, lambda key, subject=subject: may(
                subject, 'ok', f'doc:{key}'), (subject, sorted(live)))
            assert _names(session, objects(None), 'doc') == (want, set())
            paged = _pages(store, subject, limit=2, **ASK)
            assert sorted(paged) == sorted(want), (subject, sorted(live))
            seen['some'] += 0 < len(want) < 4
            seen['pages'] += len(paged) > 2
        for doc in ['d0', *rng.sample(docs[1:], 2), 'new']:
            for kind, predicate in (('user', '...'), ('group', 'member')):
                def who(ids, doc=doc, kind=kind, predicate=predicate, head=head):
                    got = store.lookup_reverse_bitmap('ok', f'doc:{doc}', subject_type=kind,
                                                      subject_predicate=predicate, ids=ids)
                    assert got.watermark == head and not got.unmapped
                    return got
                suffix = '' if kind == 'user' else '#member'
                _assert_rows(session, APP[kind], who, lambda key, doc=doc, kind=kind,
                             suffix=suffix: may(f'{kind}:{key}{suffix}', 'ok', f'doc:{doc}'),
                             (doc, kind, sorted(live)))
                got = who(None)
                seen[f'all {kind}s'] += got.covers_all
                seen[f'but {kind}s'] += got.excluded is not None
    assert all(seen.values()), seen


def test_every_object_of_a_type(session):
    """``folder:*``: also the folder made a moment ago, which no tuple mentions. The pages can
    only list what some tuple mentions, and say so."""
    store = _store(session, schema=STARS, object_wildcard_shapes=frozenset({('folder', 'viewer')}))
    for t in (('user:amy', 'viewer', 'folder:*'), ('user:bob', 'viewer', 'folder:d1'),
              ('folder:d2', 'parent', 'doc:d1'), ('folder:d3', 'parent', 'doc:d1')):
        store.add_tuple(*t)
    store.remove_tuple('folder:d3', 'parent', 'doc:d1')
    for user, want in (('amy', {k for k in KEYS['doc'] if k}), ('bob', {'d1'}), ('new', set())):
        def objects(ids, user=user):
            return store.lookup_bitmap(f'user:{user}', object_type='folder', relation='viewer',
                                       ids=ids)
        assert objects(None).covers_all is (user == 'amy')
        assert want == _assert_rows(
            session, APP['doc'], objects,
            lambda key, user=user: store.check(f'user:{user}', 'viewer', f'folder:{key}'), user)
        page = store.lookup_page(f'user:{user}', object_type='folder', relation='viewer', limit=9)
        assert page.covers_all is (user == 'amy') and page.cursor is None
        assert set(page.names) == {'amy': {'d1', 'd2'}, 'bob': {'d1'}, 'new': set()}[user]


def test_two_stores_in_one_database_keep_apart(session):
    """Same names, other numbers: an answer of one store never picks the other's rows."""
    one, two = _store(session, 'one'), _store(session, 'two')
    for i in range(4):
        one.add_tuple('user:amy', 'viewer', f'doc:d{i}')
        two.add_tuple('user:amy' if i == 0 else 'user:bob', 'viewer', f'doc:d{3 - i}')
    for store, want in ((one, {'d0', 'd1', 'd2', 'd3'}), (two, {'d3'})):
        assert want == _assert_rows(
            session, APP['doc'], lambda ids, store=store: store.lookup_bitmap(
                'user:amy', ids=ids, **ASK),
            lambda key, store=store: store.check('user:amy', 'ok', f'doc:{key}'), store.store_id)
    page = one.lookup_page('user:amy', limit=2, **ASK)
    with pytest.raises(ValueError, match='belongs to another question'):
        two.lookup_page('user:amy', limit=2, cursor=page.cursor, **ASK)


# --------------------------------------------------------------------------- names without a number

def test_a_usersets_own_object_that_no_tuple_mentions(session):
    """``group:new#member`` has ``member`` on ``group:new``. This store has no number for it, so
    it is listed; the caller's own ids know it."""
    store = _store(session)
    store.add_tuple('user:amy', 'member', 'group:g')
    ask = {'object_type': 'group', 'relation': 'member'}
    assert store.check('group:new#member', 'member', 'group:new')
    got = store.lookup_bitmap('group:new#member', **ask)
    assert got.unmapped == ('new',) and not got.bitmap() and not got.covers_all
    back = store.lookup_reverse_bitmap('member', 'group:new', subject_type='group',
                                       subject_predicate='member')
    assert back.unmapped == ('new',) and not back.bitmap()
    ids = _own_ids(session, APP['group'])
    for got in (store.lookup_bitmap('group:new#member', ids=ids, **ask),
                store.lookup_reverse_bitmap('member', 'group:new', subject_type='group',
                                            subject_predicate='member', ids=ids)):
        assert got.unmapped == ()
        assert _shown(session, APP['group'], allowed_ids_clause(
            APP['group'].c.id, got, session.get_bind())) == {'new'}
    assert store.lookup_page('group:new#member', limit=5, **ask).names == ('new',)
    store.add_tuple('group:new#member', 'member', 'group:g')            # now there is one
    got = store.lookup_bitmap('group:new#member', **ask)
    assert got.unmapped == () and _names(session, got, 'group')[0] == {'g', 'new'}
    # an object that lost its last tuple keeps its number
    store.remove_tuple('group:new#member', 'member', 'group:g')
    got = store.lookup_bitmap('group:new#member', **ask)
    assert got.unmapped == () and _names(session, got, 'group')[0] == {'new'}


def test_an_excluded_object_without_a_number_is_refused(session, monkeypatch):
    """No schema gives this today: a boolean relation gives an unmentioned object nothing. Were
    one to, the answer in our own numbers would show the refused group."""
    store = _store(session)
    monkeypatch.setattr(objects_mod.ObjectEvaluator, 'members', lambda *_a: {
        ('group', 'member'): objects_mod.Part(True, store.ops.freeze([VIRTUAL]))})
    ask = {'subject_type': 'group', 'subject_predicate': 'member'}
    with pytest.raises(ValueError, match="excluded name 'new' has no id, because no tuple mentions"):
        store.lookup_reverse_bitmap('member', 'group:new', **ask)
    got = store.lookup_reverse_bitmap('member', 'group:new', ids=_own_ids(session, APP['group']),
                                      **ask)
    assert _shown(session, APP['group'], allowed_ids_clause(
        APP['group'].c.id, got, session.get_bind())) == {'g', 'h', 'i', None}


def test_the_callers_ids(session):
    store = _store(session)
    for t in (('user:amy', 'viewer', 'doc:d0'), ('user:amy', 'viewer', 'doc:gone'),
              ('user:*', 'viewer', 'doc:d1'), ('user:bob', 'blocked', 'doc:d1'),
              ('user:cat', 'blocked', 'doc:d1')):
        store.add_tuple(*t)

    def objects(resolve):
        return store.lookup_bitmap('user:amy', ids=BitmapIds('docs', resolve), **ASK)

    def who(resolve):
        return store.lookup_reverse_bitmap('ok', 'doc:d1', subject_type='user',
                                           ids=BitmapIds('people', resolve))
    big = 0xFFFFFFFF
    got = objects(lambda names: {'d0': big, 'd1': 0})
    assert set(got.bitmap()) == {0, big} and got.unmapped == ('gone',)
    assert (got.space, got.scope) == ('docs', None)
    got = who(lambda names: {'bob': 7, 'cat': 8})
    assert got.covers_all and set(got.excluded_bitmap()) == {7, 8} and not got.bitmap()
    with pytest.raises(ValueError, match="excluded name 'cat' has no id"):
        who(lambda names: {'bob': 7})
    with pytest.raises(ValueError, match="'bob' and 'cat' have the same id 7"):
        who(lambda names: {'bob': 7, 'cat': 7})
    with pytest.raises(ValueError, match='out of range'):
        objects(lambda names: {'d0': big + 1})
    with pytest.raises(ValueError, match='allowed_ids_clause needs your own ids'):
        allowed_ids_clause(APP['doc'].c.id, store.lookup_bitmap('user:amy', **ASK), 'sqlite')


def test_the_resolver_runs_after_the_read(tmp_path):
    """On a pool of ONE connection it can use the session, and it can write: no snapshot is held
    open that would keep it out."""
    if rdbms_dsn():
        url = shared_engine(tmp_path, 'one.db').url
        kwargs = {'isolation_level': 'READ COMMITTED'}
    else:
        made = _rollback_journal(tmp_path / 'one.db')
        url, kwargs = made.url, {}
        made.dispose()
    one = create_engine(url, pool_size=1, max_overflow=0, pool_timeout=0.2, **kwargs)
    META.create_all(one)
    with Session(one) as s:
        store = _store(s)
        store.add_tuple('user:amy', 'viewer', 'doc:d1')

        def resolve(names):
            s.execute(insert(APP['doc']), [{'id': 40 + i, 'key': n, 'public': 0}
                                           for i, n in enumerate(names)])
            s.commit()
            return dict(s.execute(select(APP['doc'].c.key, APP['doc'].c.id)).all())
        got = store.lookup_bitmap('user:amy', ids=BitmapIds('docs', resolve), **ASK)
        assert set(got.bitmap()) == {40}
    one.dispose()


def test_a_name_the_map_does_not_know_yet_is_a_matter_of_catching_up(session):
    """The set engine knows the newest tuple, and an index that follows the log has not numbered
    its names. The refusal names what helps. Opening the store again does not."""
    graph = Store(session, 's', schema=SCHEMA.replace(', group:*#member', ''), sync=False)
    with Session(session.get_bind()) as other:
        bitmap = _store(other, schema=None)
        maps = ((GRAPH_ID_MAP, graph.catch_up), (MAP, bitmap.catch_up))
        for t in (('user:*', 'viewer', 'doc:d0'), ('user:bob', 'blocked', 'doc:d0')):
            graph.add_tuple(*t)
        for id_map, catch_up in maps:
            def ask(id_map=id_map):
                source = LibraryIds(session.connection(), id_map, store_id='s', entity_type='user')
                try:
                    return graph.source.engine.lookup_reverse_bitmap(
                        'ok', 'doc', 'd0', subject_type='user', ids=source)
                finally:
                    session.rollback()
            with pytest.raises(ValueError, match=r"excluded name 'bob' has no id.*catch_up\(\)"):
                ask()
            Store(session, 's', sync=False)
            BitmapStore(other, 's')
            with pytest.raises(ValueError, match=r'catch_up\(\)'):
                ask()
            assert catch_up() == 2
            got = ask()
            assert got.covers_all and _shown(session, APP['user'], join_allowed(
                APP['user'].c.key, got, session.get_bind())) == {'amy', 'cat', 'Bob', 'new'}
            session.rollback()


# --------------------------------------------------------------------------- a rebuild

def test_an_answer_from_before_a_rebuild_shows_nothing(session):
    """The rebuild gives the old numbers to other names: ``d1`` gets the one ``d0`` had, and
    ``amy`` the one ``bob`` had."""
    store = _store(session)
    for t in (('user:bob', 'viewer', 'doc:d0'), ('user:amy', 'viewer', 'doc:d1'),
              ('user:*', 'viewer', 'doc:d2'), ('user:bob', 'blocked', 'doc:d2')):
        store.add_tuple(*t)
    bind = session.get_bind()

    def conditions():
        bob = store.lookup_bitmap('user:bob', **ASK)
        who = store.lookup_reverse_bitmap('ok', 'doc:d2', subject_type='user')
        assert who.covers_all and who.excluded
        for start in ('ids', 'rows', None):
            yield 'doc', join_allowed(APP['doc'].c.key, bob, bind, start_from=start)
            yield 'user', join_allowed(APP['user'].c.key, who, bind, start_from=start)
    held = list(conditions())
    want = {'doc': {'d0'}, 'user': {'amy', 'cat', 'Bob', 'new'}}
    for kind, condition in held:
        assert _shown(session, APP[kind], condition) == want[kind]
    before = _numbers(session, 'doc'), _numbers(session, 'user')
    session.rollback()
    store.remove_tuple('user:bob', 'viewer', 'doc:d0')
    # an ordinary write keeps the numbers: the held answer is old, and still says what it said
    assert _shown(session, APP['doc'], held[0][1]) == {'d0'}
    session.rollback()
    store.rebuild()
    after = _numbers(session, 'doc'), _numbers(session, 'user')
    assert before[0]['d0'] in after[0].values() and before[1]['bob'] in (
        after[1][n] for n in after[1] if n != 'bob')
    for kind, condition in held:
        assert _shown(session, APP[kind], condition) == set()
    want['doc'] = set()
    for kind, condition in conditions():
        assert _shown(session, APP[kind], condition) == want[kind]


# --------------------------------------------------------------------------- one state, and which

SURFACES = ('numbers', 'own ids', 'reverse', 'page')


def _says(surface, store, relation):
    """Does the answer show ``doc:d`` to ``u``?"""
    ask = {'object_type': 'doc', 'relation': relation}
    if surface == 'page':
        return 'd' in store.lookup_page('user:u', limit=9, **ask).names
    kind, name = ('user', 'u') if surface == 'reverse' else ('doc', 'd')
    names: list = []
    ids = None if surface == 'numbers' else BitmapIds('app', lambda asked: (
        names.extend(asked) or {n: len(names) + i for i, n in enumerate(asked)}))
    got = (store.lookup_reverse_bitmap(relation, 'doc:d', subject_type='user', ids=ids)
           if surface == 'reverse' else store.lookup_bitmap('user:u', ids=ids, **ask))
    assert not got.covers_all and not got.unmapped
    if ids is None:
        with Session(store.session.get_bind()) as s:
            return name in _names(s, got, kind, store.store_id)[0]
    assert len(got.bitmap()) == len(names)
    return name in names


def _false_allows(engine, surface):  # noqa: F811
    allowed = []
    for name, (before, first, second, relation) in SCHEDULES.items():
        def act(writer, steps=(first, second)):
            for op, t in steps:
                _commit_quietly(engine, lambda op=op, t=t: getattr(writer, f'{op}_tuple')(*t))
        for k, answer in _at_every_position(
                engine, before, act, lambda s, r=relation: _says(surface, s, r), name):
            if answer:
                allowed.append((name, k))
    return allowed


@pytest.mark.usefixtures('short_waits')
@pytest.mark.parametrize('surface', SURFACES)
def test_no_answer_mixes_two_states(engine, surface):  # noqa: F811
    """Two commits are let in at every position. In none of the three states does the subject
    have the document."""
    assert _false_allows(engine, surface) == []


@pytest.mark.usefixtures('short_waits')
@pytest.mark.parametrize('surface', SURFACES)
def test_the_same_schedules_without_the_snapshot(engine, monkeypatch, surface):  # noqa: F811
    """The control: the schedules do reach these reads. (Not where the engine's own ``BEGIN``
    listener makes every transaction a snapshot.)"""
    @contextmanager
    def plain(session):
        with Session(session.get_bind()) as side:
            yield side
    monkeypatch.setattr(bitmap_mod, 'snapshot_read', plain)
    assert bool(_false_allows(engine, surface)) is (engine.mode != 'wal-begin')


@pytest.mark.usefixtures('short_waits')
def test_a_rebuild_at_any_moment_never_shows_another_row(engine):  # noqa: F811
    """The numbers move at every position of: look up, then query. ``e`` gets the number that
    ``d`` had, and ``u`` may not see it."""
    app = Table('e7_app', MetaData(), Column('key', String))
    app.create(engine)
    with engine.begin() as c:
        c.execute(insert(app), [{'key': k} for k in ('d', 'e', 'gone')])
    before = [('...', 'user', 'x', 'viewer', 'doc', 'gone'), U_VIEWS_D,
              ('...', 'user', 'x', 'viewer', 'doc', 'e')]

    def act(writer):
        _commit_quietly(engine, lambda: writer.remove_tuple(*before[0]))
        _commit_quietly(engine, writer.rebuild)

    def read(store):
        got = store.lookup_bitmap('user:u', **ASK)
        rows = _shown(store.session, app, join_allowed(app.c.key, got, engine))
        store.session.rollback()
        return rows
    seen = [rows for _, rows in _at_every_position(engine, before, act, read)]
    assert {'d'} in seen and set() in seen and all(r in ({'d'}, set()) for r in seen), seen


def test_which_state_an_answer_is_from(db):
    """An untokened answer is of the newest commit, a graph ``Store``'s included; a token is
    honoured or refused; and ``watermark`` says which state it was."""
    schema = SCHEMA.replace(', group:*#member', '')
    with Session(db) as gs, Session(db) as bs:
        graph = Store(gs, 's', schema=schema)
        store = BitmapStore(bs, 's')
        first = graph.add_tuple('user:amy', 'viewer', 'doc:d1')
        reads = {
            'objects': lambda **k: store.lookup_bitmap('user:amy', **ASK, **k),
            'subjects': lambda **k: store.lookup_reverse_bitmap('ok', 'doc:d1', subject_type='user',
                                                                **k),
            'page': lambda **k: store.lookup_page('user:amy', limit=5, **ASK, **k)}

        def full(got):
            return bool(got.names if hasattr(got, 'names') else got.bitmap())
        for name, read in reads.items():
            got = read()
            assert full(got) and got.watermark == first, name
        for name, read in reads.items():
            token = graph.add_tuple('user:amy', 'blocked', 'doc:d1')
            old = read(at_least=first)                      # asked for, and labelled
            assert full(old) and old.watermark < token, name
            got = read()
            assert not full(got) and got.watermark == token, name
            assert read(at_least=token).watermark == token
            with pytest.raises(LookupNotFresh):
                read(at_least=token + 1)
            first = graph.remove_tuple('user:amy', 'blocked', 'doc:d1')
            store.catch_up()
        foreign = _store(bs, 't').add_tuple('user:amy', 'viewer', 'doc:d1')
        graph.add_tuple('user:amy', 'viewer', 'doc:d2')
        for read in reads.values():
            with pytest.raises(ForeignToken):
                read(at_least=foreign)


# --------------------------------------------------------------------------- pages

def test_a_listing_beside_writes(session):
    """In the store's order (first mentioned, first listed): what is revoked meanwhile is on no
    later page, what is granted ahead of the cursor is, and nothing comes twice."""
    store = _store(session)
    for i in range(8):
        store.add_tuple('user:bob', 'viewer', f'doc:{i}')
        if i != 1:
            store.add_tuple('user:amy', 'viewer', f'doc:{i}')

    def page(cursor=None, limit=2):
        return store.lookup_page('user:amy', limit=limit, cursor=cursor, **ASK)
    one = page()
    assert one.names == ('0', '2') and one.cursor and not one.covers_all
    assert page() == one
    store.remove_tuple('user:amy', 'viewer', 'doc:0')           # behind: the place holds
    store.remove_tuple('user:amy', 'viewer', 'doc:2')           # the very object it stopped at
    store.remove_tuple('user:amy', 'viewer', 'doc:3')
    store.add_tuple('user:amy', 'blocked', 'doc:4')
    store.add_tuple('user:amy', 'viewer', 'doc:1')              # behind: missed this time
    store.add_tuple('user:amy', 'viewer', 'doc:new')
    two = page(one.cursor)
    assert two.names == ('5', '6') and two.watermark > one.watermark
    three = page(two.cursor)
    assert three.names == ('7', 'new') and three.cursor is None     # a full page, and the last
    assert page(two.cursor, limit=1).cursor
    assert _pages(store, 'user:amy', limit=3, **ASK) == ['1', '5', '6', '7', 'new']


def test_what_a_cursor_is_good_for(session):
    store = _store(session)
    for i in range(4):
        store.add_tuple('user:amy', 'viewer', f'doc:{i}')
        store.add_tuple('user:bob', 'viewer', f'doc:{i}')
    cursor = store.lookup_page('user:amy', limit=1, **ASK).cursor
    assert BitmapStore(session, 's').lookup_page('...', 'user', 'amy', limit=1, cursor=cursor,
                                                 **ASK).names == ('1',)
    for args, ask in ((('user:bob',), ASK), (('user:amy',), {**ASK, 'relation': 'viewer'})):
        with pytest.raises(ValueError, match='belongs to another question'):
            store.lookup_page(*args, limit=1, cursor=cursor, **ask)
    for bad in ('', 'x', cursor + '\n', cursor[:-1], cursor.upper().replace('1.', '2.', 1)):
        with pytest.raises(ValueError, match='not a cursor of this method'):
            store.lookup_page('user:amy', limit=1, cursor=bad, **ASK)
    with pytest.raises(TypeError, match='cursor must be a str'):
        store.lookup_page('user:amy', limit=1, cursor=1, **ASK)
    for limit, error in ((0, ValueError), (-1, ValueError), (True, TypeError), ('1', TypeError)):
        with pytest.raises(error, match='limit must be'):
            store.lookup_page('user:amy', limit=limit, **ASK)
    store.remove_tuple('user:amy', 'viewer', 'doc:0')
    store.remove_tuple('user:bob', 'viewer', 'doc:0')
    store.rebuild()             # the cursor's number is now that of an object not shown yet
    with pytest.raises(StaleCursor, match='Start again without a cursor') as caught:
        store.lookup_page('user:amy', limit=1, cursor=cursor, **ASK)
    assert caught.value.store_id == 's'
    assert _pages(store, 'user:amy', limit=1, **ASK) == ['1', '2', '3']


# --------------------------------------------------------------------------- arguments

def test_what_is_refused_before_anything_is_read(session, monkeypatch):
    store = _store(session)
    monkeypatch.setattr(BitmapStore, '_read', lambda *_a: pytest.fail('read the database'))
    objects = {'object_type': 'doc', 'relation': 'ok'}
    forward = {'lookup_bitmap': {}, 'lookup_page': {'limit': 1}}
    for name, more in forward.items():
        ask = getattr(store, name)
        for args, kwargs in ((('robot:x',), objects), (('user:x#member',), objects),
                             (('user:x',), {**objects, 'object_type': 'nope'}),
                             (('user:x',), {**objects, 'relation': 'nope'})):
            with pytest.raises(UndeclaredTypeOrRelation):
                ask(*args, **kwargs, **more)
        with pytest.raises(TypeError, match=f'{name}.*relation must be a str'):
            ask('user:x', object_type='doc', relation=None, **more)
    reverse = store.lookup_reverse_bitmap
    for args, kwargs in ((('nope', 'doc:d'), {'subject_type': 'user'}),
                         (('ok', 'doc:d'), {'subject_type': 'nope'}),
                         (('ok', 'doc:d'), {'subject_type': 'user', 'subject_predicate': 'member'})):
        with pytest.raises(UndeclaredTypeOrRelation):
            reverse(*args, **kwargs)
    for ask in (lambda ids: store.lookup_bitmap('user:x', ids=ids, **objects),
                lambda ids: reverse('ok', 'doc:d', subject_type='user', ids=ids)):
        with pytest.raises(TypeError, match='ids must be a BitmapIds'):
            ask({'d': 1})


def test_in_memory():
    """One connection for everything: the read ends its own transaction before the resolver."""
    from sqlmodel import SQLModel
    from sqlalchemy.pool import StaticPool
    made = create_engine('sqlite://', poolclass=StaticPool,
                         connect_args={'check_same_thread': False})
    SQLModel.metadata.create_all(made)
    with Session(made) as s:
        store = _store(s)
        store.add_tuple(*U_VIEWS_D)
        got = store.lookup_bitmap('user:u', ids=BitmapIds('docs', lambda names: {
            n: int(not s.in_transaction()) for n in names}), **ASK)
        assert set(got.bitmap()) == {1}
        store.add_tuple(*U_BLOCKED)
        assert not store.lookup_bitmap('user:u', **ASK).bitmap()
        assert store.lookup_page('user:u', limit=1, **ASK).names == ()
        assert not s.in_transaction()
