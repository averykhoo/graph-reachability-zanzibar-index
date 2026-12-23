"""The answers of ``Store.lookup_bitmap`` / ``lookup_reverse_bitmap`` as SQL conditions
(``TK-318``; I-plan step 6): the rows a query shows are the rows ``check`` allows, asked one
row at a time, in both directions.

Real answers from a real ``Store``, on a SQLite file in WAL and in rollback-journal mode, and on
PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set. What the SQL does with answers made by hand is in
``tests/test_bitmap_output_types.py``; that the answers are right, in
``tests/test_tk318_lookup_bitmap.py``.

Sabotage (2026-12-23), control ``8 passed`` on SQLite, ``4 passed`` on PostgreSQL 16:

* G6 ``bitmap_sql.py`` ignores ``covers_all`` -> SQLite ``6 failed, 2 passed``, ``Extra items in the
  right set: 'bob' 'amy'``
* G1 and G3 of ``tests/test_tk318_lookup_bitmap.py`` (``excluded`` or ``neg`` lost in the graph
  index) turn ``test_the_rows_are_those_check_allows`` red too, in all four SQLite runs.
"""
from __future__ import annotations

import random

import pytest
from sqlalchemy import Column, Integer, MetaData, String, Table, and_, insert, not_, or_, select
from sqlmodel import Session, SQLModel, create_engine

from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar import BitmapIds, Store, allowed_ids_clause, join_allowed

SCHEMA = '''
type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [user, group#member]
type doc
  relations
    define parent: [folder]
    define blocked: [user]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not blocked
'''
STARS = frozenset({('folder', 'viewer')})
META = MetaData()
#: The application's own rows: an integer key, the string the tuples use, and a filter column.
DOCS = Table('g1_docs', META, Column('id', Integer, primary_key=True), Column('key', String),
             Column('public', Integer, nullable=False))
PEOPLE = Table('g1_people', META, Column('id', Integer, primary_key=True), Column('key', String),
               Column('public', Integer, nullable=False))
#: ``new`` is in no tuple; the last row has no key.
DOC_KEYS = ['d0', 'd1', 'd2', 'd3', 'd4', 'D4', 'new', None]
PEOPLE_KEYS = ['amy', 'bob', 'cat', 'dan', 'new', None]


def _rollback_journal(path):
    made = create_engine(f'sqlite:///{path}')
    SQLModel.metadata.create_all(made)
    return made


@pytest.fixture(params=['server'] if rdbms_dsn() else ['wal', 'rollback'])
def session(request, tmp_path):
    engine = shared_engine(tmp_path, 'g1sql.db', sqlite_factory=(
        _rollback_journal if request.param == 'rollback' else None))
    if engine.dialect.name == 'sqlite':
        with engine.connect() as c:
            assert c.exec_driver_sql('PRAGMA journal_mode').scalar() == {
                'wal': 'wal', 'rollback': 'delete'}[request.param]
    META.drop_all(engine)
    META.create_all(engine)
    with engine.begin() as c:
        for table, keys in ((DOCS, DOC_KEYS), (PEOPLE, PEOPLE_KEYS)):
            c.execute(insert(table), [{'id': 10 * i, 'key': k, 'public': i % 2}
                                      for i, k in enumerate(keys)])
    with Session(engine) as s:
        yield s
    engine.dispose()


def _own_ids(session, table):
    """An application's resolver: names to primary keys."""
    return BitmapIds(table.name, lambda names: {k: i for k, i in session.execute(
        select(table.c.key, table.c.id).where(table.c.key.in_(names)))})


def _forms(session, table, ask):
    """The same question as SQL in every form, with a name for the report."""
    bind = session.get_bind()
    numbered = ask(None)
    for start in ('ids', 'rows', None):
        yield f'join, {start}', join_allowed(table.c.key, numbered, bind, start_from=start)
    yield 'integers', and_(table.c.key.is_not(None),
                           allowed_ids_clause(table.c.id, ask(_own_ids(session, table)), bind))


def _assert_rows(session, table, ask, allowed, where):
    """``allowed(key)`` is the truth for one row. A row without a key is never shown."""
    keys = [k for k in session.execute(select(table.c.key)).scalars() if k is not None]
    want = {k for k in keys if allowed(k)}
    public = {k for k in session.execute(select(table.c.key).where(table.c.public == 1)).scalars()
              if k is not None}
    for form, clause in _forms(session, table, ask):
        def rows(condition):
            return set(session.execute(select(table.c.key).where(
                table.c.key.is_not(None), condition)).scalars())
        assert rows(clause) == want, (form, *where)
        assert rows(or_(clause, table.c.public == 1)) == want | public, (form, *where)
        assert rows(and_(clause, table.c.public == 1)) == want & public, (form, *where)
        assert rows(not_(clause)) == set(keys) - want, (form, *where)
        assert None not in set(session.execute(select(table.c.key).where(clause)).scalars())
    return want


@pytest.mark.parametrize('seed', [0, 1])
def test_the_rows_are_those_check_allows(session, seed):
    rng = random.Random(seed)
    store = Store(session, 's', schema=SCHEMA)
    users, docs = ['amy', 'bob', 'cat', 'dan'], ['d0', 'd1', 'd2', 'd3', 'd4']
    pool = [('user:*', 'viewer', f'doc:{d}') for d in docs]
    pool += [(f'user:{u}', r, f'doc:{d}') for u in users for d in docs for r in ('viewer', 'blocked')]
    pool += [(f'user:{u}', 'member', 'group:g') for u in users]
    pool += [('group:g#member', 'viewer', 'folder:f'), ('group:g#member', 'viewer', 'doc:d1')]
    pool += [('folder:f', 'parent', f'doc:{d}') for d in docs]
    live: set = set()
    seen = {'covers_all': 0, 'excluded': 0, 'some': 0}
    for _ in range(4):
        for tup in rng.sample(pool, 12):
            (store.remove_tuple if tup in live else store.add_tuple)(*tup)
            live ^= {tup}
        oracle = Oracle(SCHEMA, [OracleTuple(*_six(t)) for t in sorted(live)])
        for user in [*users, 'new']:
            def objects(ids, user=user):
                return store.lookup_bitmap(f'user:{user}', object_type='doc', relation='can_view',
                                           ids=ids)

            def may(key, user=user, oracle=oracle):
                answer = store.check(f'user:{user}', 'can_view', f'doc:{key}')
                assert answer == oracle.check('...', 'user', user, 'can_view', 'doc', key)
                return answer
            seen['some'] += bool(_assert_rows(session, DOCS, objects, may, (user, sorted(live))))
        for doc in [*docs, 'new']:
            def subjects(ids, doc=doc):
                return store.lookup_reverse_bitmap('can_view', f'doc:{doc}', subject_type='user',
                                                   ids=ids)
            _assert_rows(session, PEOPLE, subjects, lambda key, doc=doc: store.check(
                f'user:{key}', 'can_view', f'doc:{doc}'), (doc, sorted(live)))
            seen['covers_all'] += subjects(None).covers_all
            seen['excluded'] += subjects(None).excluded is not None
    assert all(seen.values()), seen


def _six(tup):
    subject, relation, object_ = tup
    subject, _, predicate = subject.partition('#')
    return (predicate or '...', *subject.split(':'), relation, *object_.split(':'))


def test_every_object_of_a_type(session):
    """``folder:*``: also the folder made a moment ago that no tuple mentions."""
    store = Store(session, 'stars', schema=SCHEMA.replace('or viewer from parent', ''),
                  object_wildcard_shapes=STARS)
    store.add_tuple('user:amy', 'viewer', 'folder:*')
    store.add_tuple('user:bob', 'viewer', 'folder:d1')
    for user, want in (('amy', {k for k in DOC_KEYS if k}), ('bob', {'d1'}), ('new', set())):
        def objects(ids, user=user):
            return store.lookup_bitmap(f'user:{user}', object_type='folder', relation='viewer',
                                       ids=ids)
        assert objects(None).covers_all == (user == 'amy')
        assert want == _assert_rows(
            session, DOCS, objects,
            lambda key, user=user: store.check(f'user:{user}', 'viewer', f'folder:{key}'), (user,))


def test_two_stores_in_one_database_keep_apart(session):
    """Same names, other numbers: an answer of one store never picks the other's rows."""
    one, two = Store(session, 'one', schema=SCHEMA), Store(session, 'two', schema=SCHEMA)
    for i in range(5):
        one.add_tuple('user:amy', 'viewer', f'doc:d{i}')
        two.add_tuple('user:amy' if i == 0 else 'user:bob', 'viewer', f'doc:d{4 - i}')
    for store, want in ((one, {'d0', 'd1', 'd2', 'd3', 'd4'}), (two, {'d4'})):
        def objects(ids, store=store):
            return store.lookup_bitmap('user:amy', object_type='doc', relation='can_view', ids=ids)
        assert want == _assert_rows(session, DOCS, objects, lambda key, store=store: store.check(
            'user:amy', 'can_view', f'doc:{key}'), (store.store_id,))
