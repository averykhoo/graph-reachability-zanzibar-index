"""Stage S1 of ``docs/roaring-build-plan-2026-12-23.md`` (``TK-318``, ``TK-332``, ``TK-335``):
the bitmap answer (``zanzibar.bitmap_lookup``) and its SQL forms (``zanzibar.bitmap_sql``).

Every result here is made by hand, so no backend is involved. The SQL tests run on SQLite as a
file database in WAL and in rollback-journal mode, and on PostgreSQL when ``ZANZIBAR_TEST_DSN``
is set (``tests/dbengine.py``).

Sabotage (2026-12-23; one edit at a time in ``bitmap_sql.py`` (Q) or ``bitmap_lookup.py`` (L),
each file restored and its sha256 checked). Controls: SQLite ``100 passed``, PostgreSQL 16
``67 passed``. S2 and S3 ran without the 40,000-row test, which is quadratic under them. The
counts are SQLite's; PostgreSQL was red too, except where noted.

* S1 Q generation condition dropped -> ``8 failed, 92 passed``, ``assert {'T-1', 'T-2'} == set()``
* S2 Q ``type`` condition dropped -> ``16 failed, 80 passed, 4 deselected``
* S3 Q ``store_id`` condition dropped -> ``16 failed, 80 passed, 4 deselected``
* S4 Q "rows" form tests ``(SELECT ordinal ...) NOT IN (excluded)``, NULL for a name without an
  ordinal -> ``5 failed, 95 passed``, ``T-9`` among ``Extra items in the right set`` (SQLite code)
* S5 Q no explicit collation -> ``2 failed, 98 passed``, ``assert ['T-1', 't-1'] == ['T-1']``
* S6 Q ``IS NOT NULL`` dropped -> ``16 failed, 84 passed``, ``None`` among the shown keys, and
  ``test_join_keeps_the_app_table_outside_the_subquery`` red
* S7 Q unqualified column accepted -> ``4 failed, 96 passed``, ``DID NOT RAISE ValueError``
* S8 Q column type not checked -> ``3 failed, 97 passed``, ``DID NOT RAISE TypeError``
* S9 Q ``ordinal IN (<one parameter per id>)`` -> ``4 failed, 96 passed``,
  ``(sqlite3.OperationalError) too many SQL variables`` (SQLite code)
* S10 Q the type written into the SQL text -> ``20 failed, 80 passed``,
  ``assert "x' OR '1'='1" not in 's1_app."key...ration = ?))'``
* S11 Q library ordinals accepted by the integer clause -> ``1 failed, 99 passed``
* S12 Q ``covers_all`` ignored -> ``20 failed, 80 passed``
* S13 replaced by S23
* S14 L an excluded name without an id only listed -> ``4 failed, 96 passed``, ``DID NOT RAISE``
* X1 L its refusal always gives the advice for the caller's own ids / always the one for library
  ordinals (with ``test_tk318_lookup_bitmap.py``, control ``16 passed``) -> ``3 failed`` /
  ``2 failed``, ``Regex pattern did not match``
* S15 L two names on one id accepted -> ``2 failed, 98 passed``
* S16 L generation read by its own statement -> ``2 failed, 98 passed``, ``assert 2 == 1``
* S17 L the whole list to the resolver -> ``1 failed, 99 passed``, ``[25, 25, 25] == [10, 10, 5]``
* S18 L ``SetOps`` imported at the top -> ``1 failed, 99 passed``, ``At index 1 diff:
  'zanzibar._autoflush' != 'zanzibar.bitmap_lookup'``
* S19 L ``True`` taken as id 1 -> ``1 failed, 99 passed``, ``DID NOT RAISE TypeError``

Second round, after a review (2026-12-23). Controls: SQLite ``119 passed``, PostgreSQL 16
``80 passed``. All edits are in ``bitmap_sql.py``.

* S20 the PostgreSQL join compares with ``unnest`` -> PostgreSQL ``2 failed, 78 passed``,
  ``(psycopg2.errors.QueryCanceled) canceling statement due to statement timeout``; SQLite does
  not use that code. Without the test's ``ANALYZE`` this stayed green.
* S21 the PostgreSQL integer clause compares with ``unnest`` -> PostgreSQL ``4 failed, 76 passed``,
  the same error
* S22 the array is always ``bigint[]`` -> SQLite ``1 failed, 118 passed``, ``assert ('AS INTEGER[])'
  in ...``; PostgreSQL ``3 failed, 77 passed``, two of them the timeout
* S23 the array is always ``integer[]`` -> SQLite ``4 failed, 115 passed``, ``assert ('AS BIGINT[])'
  in ...``; PostgreSQL ``6 failed, 74 passed``, two of them ``NumericValueOutOfRange) integer out of
  range``
* S24 ``integer[]`` for a bigint column when the ids fit -> SQLite ``3 failed, 116 passed``,
  PostgreSQL ``3 failed, 77 passed``, ``assert ('AS BIGINT[])' in ...``
* S25 ``type_coerce`` accepted -> SQLite ``3 failed, 116 passed``, PostgreSQL ``3 failed, 77
  passed``, ``DID NOT RAISE TypeError``

Third round, ``smallint`` columns and the ``ANALYZE`` note (2026-12-23, stage G1). Controls: SQLite
``126 passed``, PostgreSQL 16 ``86 passed``. All edits are in ``bitmap_sql.py``.

* S26 ids for a smallint column sent as ``integer[]`` -> SQLite ``1 failed, 125 passed``, PostgreSQL
  ``1 failed, 85 passed``, ``assert ('AS SMALLINT[])' in ...``
* S27 always ``smallint[]`` for such a column -> SQLite ``2 failed, 124 passed``, PostgreSQL ``3
  failed, 83 passed``, ``NumericValueOutOfRange) smallint out of range``
* S28 the docstring does not name ``ANALYZE`` -> ``1 failed, 125 passed``
"""
from __future__ import annotations

import json
import os
import random
import subprocess
import sys
import warnings
from pathlib import Path

import pytest
from pyroaring import BitMap
from sqlalchemy import (BigInteger, Column, Integer, MetaData, SmallInteger, String, Table,
                        UniqueConstraint, cast, column, event,
                        func, insert, inspect, literal_column, or_, select, text,
                        type_coerce, update)
from sqlalchemy.dialects import postgresql
from sqlmodel import create_engine

from tests.dbengine import rdbms_dsn, shared_engine
from zanzibar import bitmap_sql
from zanzibar.bitmap_lookup import (MAX_ID, BitmapIds, BitmapLookup, IdMapTable, LibraryIds,
                                    OrdinalScope, resolve_lookup)
from zanzibar.bitmap_sql import allowed_ids_clause, join_allowed
from zanzibar.setengine import PySets, RoaringSets
from zanzibar.setengine.setops import ALL_SETOPS

SRC = Path(__file__).resolve().parents[1] / 'src'
OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
START = pytest.mark.parametrize('start_from', ['ids', 'rows'])

GENERATION = 2**62 + 7          # a random 63-bit number, as the map's owner draws it
HOSTILE = ["x' OR '1'='1", "'); DROP TABLE s1_app; --", '%s %(a)s :b ? "q" \\', '["T-1"]', 'é😀']

META = MetaData()
MAP = Table('s1_map', META,
            Column('store_id', String, primary_key=True), Column('type', String, primary_key=True),
            Column('name', String, primary_key=True), Column('ordinal', Integer, nullable=False),
            UniqueConstraint('store_id', 'type', 'ordinal', name='s1_map_ordinal'))
GENS = Table('s1_gens', META, Column('store_id', String, primary_key=True),
             Column('generation', BigInteger, nullable=False))
APP = Table('s1_app', META, Column('id', Integer, primary_key=True), Column('key', String),
            Column('num', BigInteger))
#: This column ignores case; PostgreSQL needs a collation made for it.
LOOSE = Table('s1_loose', META, Column('key', String(collation='NOCASE').with_variant(
    String(collation='s1_nocase'), 'postgresql')))
ID_MAP = IdMapTable(MAP, GENS)

#: ordinal of each ticket that some tuple mentions. The other two maps give the same ordinals
#: to other names, so a join that forgets the store or the type shows wrong rows.
TICKETS = {'T-1': 0, 'T-2': 1, 't-1': 2, '007': 3, 'T-5': 4, 'T-6': 5,
           **{n: 6 + i for i, n in enumerate(HOSTILE)}}
#: ``T-9`` is mentioned by no tuple; the last row has no key at all.
KEYS = [*TICKETS, 'T-9', None]


def _rollback_journal(path):
    return create_engine(f'sqlite:///{path}')


@pytest.fixture(scope='module', params=['server'] if rdbms_dsn() else ['wal', 'rollback'])
def engine(request, tmp_path_factory):
    """One database per module and journal mode; each test's writes are rolled back."""
    made = shared_engine(tmp_path_factory.mktemp('s1'), f'{request.param}.db',
                         sqlite_factory=None if request.param == 'wal' else _rollback_journal)
    if made.dialect.name == 'sqlite':
        with made.connect() as c:
            mode = c.exec_driver_sql('PRAGMA journal_mode').scalar()
            assert mode == {'wal': 'wal', 'rollback': 'delete'}[request.param]
    else:
        with made.begin() as c:
            c.exec_driver_sql("CREATE COLLATION s1_nocase (provider = icu, "
                              "locale = 'und-u-ks-level2', deterministic = false)")
    META.create_all(made)
    others = list(TICKETS)[::-1]
    with made.begin() as c:
        c.execute(insert(GENS), [{'store_id': s, 'generation': GENERATION} for s in ('s', 'other')])
        c.execute(insert(MAP), [
            {'store_id': s, 'type': t, 'name': n, 'ordinal': o}
            for s, t, names in (('s', 'ticket', list(TICKETS)), ('s', 'page', others),
                                ('other', 'ticket', others))
            for o, n in enumerate(names)])
        c.execute(insert(APP), [{'id': i, 'key': k, 'num': None if k is None else MAX_ID - i}
                                for i, k in enumerate(KEYS)])
    yield made
    made.dispose()


@pytest.fixture
def conn(engine):
    with engine.connect() as c:
        yield c
        c.rollback()


def _library(ids, ops=RoaringSets, *, generation=GENERATION, **kw):
    return BitmapLookup.from_ids(ids, ops, scope=OrdinalScope(ID_MAP, 's', 'ticket', generation),
                                 **kw)


def _keys(conn, clause):
    return {k for (k,) in conn.execute(select(APP.c.key).where(clause))}


# --------------------------------------------------------------------------- the join on names

@OPS
@START
def test_join_shows_exactly_the_allowed_rows(conn, ops, start_from):
    """100 random answers, both shapes, against a per-row truth written in Python."""
    rng = random.Random(1)
    shapes = set()
    for _ in range(100):
        some = set(rng.sample(sorted(TICKETS), rng.randrange(len(TICKETS) + 1)))
        ids = [TICKETS[n] for n in some]
        got = _keys(conn, join_allowed(APP.c.key, _library(ids, ops), conn, start_from=start_from))
        assert got == some
        # everyone except these: a name no tuple mentions is allowed, a NULL key is not
        got = _keys(conn, join_allowed(APP.c.key, _library([], ops, covers_all=True, excluded=ids),
                                       conn, start_from=start_from))
        assert got == (set(TICKETS) | {'T-9'}) - some
        shapes.add(len(some))
    assert {0, len(TICKETS)} <= shapes and len(shapes) > 5


@START
@pytest.mark.parametrize('covers_all', [False, True])
def test_join_is_empty_after_a_rebuild(conn, start_from, covers_all):
    clause = join_allowed(APP.c.key, _library([0, 1], covers_all=covers_all), conn,
                          start_from=start_from)
    assert {'T-1', 'T-2'} <= _keys(conn, clause)
    # the rebuild hands T-1's ordinal to a name the subject may not see
    conn.execute(update(GENS).where(GENS.c.store_id == 's').values(generation=GENERATION + 1))
    assert _keys(conn, clause) == set()


@START
def test_join_compares_names_exactly(conn, start_from):
    """The app column ignores case; the grant on ``T-1`` still must not reach ``t-1``."""
    conn.execute(insert(LOOSE), [{'key': 'T-1'}, {'key': 't-1'}])
    # the instrument: this column really is loose
    assert conn.scalar(select(func.count()).where(LOOSE.c.key == 'T-1')) == 2
    for result, want in ((_library([0]), ['T-1']),
                         (_library([], covers_all=True, excluded=[0]), ['t-1'])):
        clause = join_allowed(LOOSE.c.key, result, conn, start_from=start_from)
        assert conn.scalars(select(LOOSE.c.key).where(clause)).all() == want


@START
def test_join_keeps_the_app_table_outside_the_subquery(conn, start_from):
    """A statement that names the table nowhere else: were it listed inside the ``EXISTS``
    alone, the condition would hold as soon as ONE row is allowed."""
    clause = join_allowed(APP.c.key, _library([0, 1]), conn, start_from=start_from)
    assert conn.scalar(select(func.count()).where(clause)) == 2
    other = APP.alias('other')
    with warnings.catch_warnings():     # a cached statement does not warn, so do not require it
        warnings.filterwarnings('ignore', 'SELECT statement has a cartesian product')
        rows = conn.execute(select(other.c.id, APP.c.key).where(clause)).all()
    assert {k for _, k in rows} == {'T-1', 'T-2'} and len(rows) == 2 * len(KEYS)
    # an alias of the caller's own is followed
    mine = join_allowed(other.c.key, _library([0, 1]), conn, start_from=start_from)
    assert set(conn.scalars(select(other.c.key).where(mine))) == {'T-1', 'T-2'}
    changed = conn.execute(update(APP).where(clause).values(num=0))
    assert changed.rowcount == 2


@START
def test_join_on_a_column_of_the_map_itself(conn, start_from):
    clause = join_allowed(MAP.c.name, _library([0, 1]), conn, start_from=start_from)
    rows = conn.scalars(select(MAP.c.name).where(MAP.c.store_id == 's', MAP.c.type == 'ticket',
                                                 clause)).all()
    assert sorted(rows) == ['T-1', 'T-2']


def test_join_works_with_a_backends_own_tables(conn):
    from zanzibar.bitmapengine.models import BmEntity, BmStore
    BmStore.metadata.create_all(conn, tables=[BmStore.__table__, BmEntity.__table__])
    conn.execute(insert(BmStore), {'store_id': 'b', 'format_version': 1, 'encoding': 'x',
                                   'stamp': 1, 'watermark': 0, 'generation': 3, 'fingerprint': ''})
    conn.execute(insert(BmEntity), [{'store_id': 'b', 'type': 'ticket', 'name': n, 'ordinal': o,
                                     'mentions': 1, 'nonce': 1} for n, o in (('T-1', 0), ('T-2', 1))])
    source = LibraryIds(conn, IdMapTable(BmEntity.__table__, BmStore.__table__), store_id='b',
                        entity_type='ticket')
    result = resolve_lookup(['T-2'], source, RoaringSets)
    assert _keys(conn, join_allowed(APP.c.key, result, conn)) == {'T-2'}


@pytest.mark.parametrize('bad, error, match', [
    ('key', TypeError, 'must be a SQLAlchemy column'),
    (text('key'), TypeError, 'must be a SQLAlchemy column'),
    # SQLite compares an INTEGER column with '007' as numbers: row 7 would get that grant
    (APP.c.id, TypeError, 'must have a String type'),
    (column('key'), TypeError, 'must have a String type'),
    # inside the EXISTS an unqualified name is the MAP's column: every row would be allowed
    (column('name', String), ValueError, 'must name its table'),
    (literal_column('name', String), ValueError, 'must name its table'),
    (func.lower(column('name', String), type_=String), ValueError, 'must name its table'),
    # changes the type in Python only, so the comparison with '007' is one of numbers again
    (type_coerce(APP.c.id, String), TypeError, 'type_coerce does not convert'),
    (type_coerce(APP.c.id, String).label('k'), TypeError, 'type_coerce does not convert'),
])
def test_join_refuses_a_column_it_cannot_compare(bad, error, match):
    with pytest.raises(error, match=match):
        join_allowed(bad, _library([0]), 'sqlite')


@START
def test_join_takes_a_cast_integer_column(conn, start_from):
    conn.execute(insert(MAP), {'store_id': 's', 'type': 'ticket', 'name': '7', 'ordinal': 99})
    for ordinal, want in ((TICKETS['007'], []), (99, [7])):
        clause = join_allowed(cast(APP.c.id, String), _library([ordinal]), conn,
                              start_from=start_from)
        assert conn.scalars(select(APP.c.id).where(clause)).all() == want


def test_the_plan_follows_the_size_of_the_answer(monkeypatch):
    monkeypatch.setattr(bitmap_sql, 'IDS_FIRST_MAX', 2)

    def rows_first(result, dialect='sqlite', **kw):
        return 'EXISTS (SELECT * \nFROM s1_map' in str(join_allowed(APP.c.key, result, dialect,
                                                                   **kw))
    assert not rows_first(_library([0, 1])) and rows_first(_library([0, 1, 2]))
    assert rows_first(_library([], covers_all=True, excluded=[0, 1, 2]))
    assert not rows_first(_library([0, 1, 2]), start_from='ids')
    assert rows_first(_library([0]), start_from='rows')
    with pytest.raises(ValueError, match='start_from'):
        join_allowed(APP.c.key, _library([0]), 'sqlite', start_from='fast')


# --------------------------------------------------------------------------- limits, injection

@START
def test_forty_thousand_ids_and_names(conn, start_from):
    """More than SQLite's 32,766 bound parameters, for the names in and for the ids out."""
    n = 40_000
    names = [f'B-{i}' for i in range(n)]
    conn.execute(insert(MAP), [{'store_id': 's', 'type': 'big', 'name': k, 'ordinal': i}
                               for i, k in enumerate(names)])
    conn.execute(insert(APP), [{'id': 100 + i, 'key': k, 'num': i} for i, k in enumerate(names)])
    result = resolve_lookup(names[:-1], LibraryIds(conn, ID_MAP, store_id='s', entity_type='big'),
                            RoaringSets)
    assert len(result.bitmap()) == n - 1
    clause = join_allowed(APP.c.key, result, conn, start_from=start_from)
    assert len(clause.compile(conn.engine).params) <= 5
    assert conn.scalar(select(func.count()).where(clause)) == n - 1
    own = BitmapLookup.from_ids(range(n - 1), RoaringSets, space='n')
    assert conn.scalar(select(func.count()).where(allowed_ids_clause(APP.c.num, own, conn))) == n - 1


@pytest.mark.parametrize('covers_all', [False, True])
@pytest.mark.parametrize('form', ['name', 'integer', 'bigint'])
def test_a_large_answer_combined_with_or(conn, form, covers_all):
    """OR stops PostgreSQL from joining, so it tests row by row; reading the whole list for each
    of the 100,000 rows takes far longer than the limit, which is well above the second or two
    of the hashed form."""
    n = 100_000
    if conn.dialect.name == 'postgresql':
        # The smallest memory a hash may use: other plans then turn slow at this size already.
        conn.exec_driver_sql("SET LOCAL work_mem = '64kB'")
        conn.exec_driver_sql("SET LOCAL statement_timeout = '20s'")
        numbers = f'generate_series(0, {n - 1}) AS t(i)'
    else:
        numbers = (f'(WITH RECURSIVE t(i) AS (SELECT 0 UNION ALL SELECT i + 1 FROM t '
                   f'WHERE i < {n - 1}) SELECT i FROM t) AS t')
    conn.exec_driver_sql(f"INSERT INTO s1_map (store_id, type, name, ordinal) "
                         f"SELECT 's', 'big', 'B-' || i, i FROM {numbers}")
    conn.exec_driver_sql(f"INSERT INTO s1_app (id, key, num) "
                         f"SELECT 100 + i, 'B-' || i, 100 + i FROM {numbers}")
    if conn.dialect.name == 'postgresql':
        # Without statistics it takes the map for small and picks a plan that is fast by luck.
        conn.exec_driver_sql('ANALYZE s1_map, s1_app')
    first, column_ = (0, APP.c.key) if form == 'name' else (
        100, APP.c.id if form == 'integer' else APP.c.num)
    ids = range(first, first + n - 1000)
    kw = {'covers_all': True, 'excluded': ids} if covers_all else {}
    named = [] if covers_all else ids
    if form == 'name':
        clause = join_allowed(column_, BitmapLookup.from_ids(
            named, RoaringSets, scope=OrdinalScope(ID_MAP, 's', 'big', GENERATION), **kw), conn)
    else:
        clause = allowed_ids_clause(column_, BitmapLookup.from_ids(
            named, RoaringSets, space='n', **kw), conn)
    # rows B-0 (allowed, or excluded) and B-99999 (the other way round) are public
    query = select(func.count()).where(APP.c.id >= 100,
                                       or_(clause, APP.c.key.in_(['B-0', f'B-{n - 1}'])))
    assert conn.scalar(query) == (1001 if covers_all else n - 1000 + 1)


SMALL = Table('s1_small', META, Column('n', SmallInteger))


def test_a_smallint_column(conn):
    """The rows only, up to the largest smallint. That PostgreSQL gets ``smallint[]``, which it
    can hash, is pinned by the test on the SQL text; without it this one is slower, not red."""
    ids = [0, 7, 2**15 - 1]
    conn.execute(insert(SMALL), [{'n': n} for n in (*ids, 1, 2**15 - 2, None)])
    for more in ([], [2**15], [2**31]):         # ids the column cannot hold
        for kw, want in (({}, set(ids)), ({'covers_all': True}, {1, 2**15 - 2})):
            listed = ids + more
            result = BitmapLookup.from_ids([] if kw else listed, RoaringSets, space='n',
                                           excluded=listed if kw else (), **kw)
            clause = allowed_ids_clause(SMALL.c.n, result, conn)
            assert set(conn.execute(select(SMALL.c.n).where(clause)).scalars()) == want


def test_the_docstring_tells_to_analyze():
    """Nothing else in the module can: whether the caller's table has statistics is not ours."""
    assert 'Run ``ANALYZE`` on a table you have just loaded in bulk' in ' '.join(
        bitmap_sql.__doc__.split())


@pytest.mark.parametrize('declared, largest, want', [
    (Integer(), 2**31 - 1, 'INTEGER[]'), (Integer(), 2**31, 'BIGINT[]'),
    (BigInteger(), 5, 'BIGINT[]'),
    (BigInteger().with_variant(Integer, 'sqlite'), 5, 'BIGINT[]'),
    (Integer().with_variant(BigInteger, 'postgresql'), 5, 'BIGINT[]'),
    (SmallInteger(), 2**15 - 1, 'SMALLINT[]'), (SmallInteger(), 2**15, 'INTEGER[]'),
    (SmallInteger(), 2**31, 'BIGINT[]'),
    (SmallInteger().with_variant(Integer, 'postgresql'), 5, 'INTEGER[]'),
], ids=str)
def test_postgresql_gets_the_ids_in_the_type_of_the_column(declared, largest, want):
    """It hashes the array only then, and otherwise reads it in full for every row."""
    meta = MetaData()
    entities = Table('m', meta, *(Column(c, String) for c in ('store_id', 'type', 'name')),
                     Column('ordinal', declared))
    scope = OrdinalScope(IdMapTable(entities, GENS), 's', 'ticket', 1)
    for clause in (
            join_allowed(APP.c.key, BitmapLookup.from_ids([0, largest], RoaringSets, scope=scope),
                         'postgresql'),
            allowed_ids_clause(entities.c.ordinal, BitmapLookup.from_ids(
                [0, largest], RoaringSets, space='n'), 'postgresql')):
        sql = str(clause.compile(dialect=postgresql.dialect()))
        assert f'AS {want})' in sql and sql.count('[]') == sql.count(want)


@START
@pytest.mark.parametrize('hostile', HOSTILE)
def test_names_store_and_type_never_reach_the_sql_text(conn, start_from, hostile):
    conn.execute(insert(GENS), {'store_id': hostile, 'generation': 1})
    conn.execute(insert(MAP), {'store_id': hostile, 'type': hostile, 'name': hostile, 'ordinal': 0})
    result = resolve_lookup([hostile, hostile + 'x'], LibraryIds(
        conn, ID_MAP, store_id=hostile, entity_type=hostile), RoaringSets)
    assert list(result.bitmap()) == [0] and result.unmapped == (hostile + 'x',)
    clause = join_allowed(APP.c.key, result, conn, start_from=start_from)
    assert hostile not in str(clause.compile(conn.engine))
    assert _keys(conn, clause) == {hostile}
    assert inspect(conn).has_table('s1_app')


# --------------------------------------------------------------------------- the integer column

@OPS
def test_integer_clause(conn, ops):
    """``num`` holds ids just under 2**32, beyond a 4-byte signed integer."""
    ids = [MAX_ID, MAX_ID - 3]
    named = BitmapLookup.from_ids(ids, ops, space='nums')
    assert _keys(conn, allowed_ids_clause(APP.c.num, named, conn)) == {'T-1', '007'}
    # ids too large for a 4-byte column match nothing there, and are no error
    assert _keys(conn, allowed_ids_clause(APP.c.id, named, conn)) == set()
    small = BitmapLookup.from_ids([0, 3], ops, space='rows')
    assert _keys(conn, allowed_ids_clause(APP.c.id, small, conn)) == {'T-1', '007'}
    rest = BitmapLookup.from_ids([5], ops, space='nums', covers_all=True, excluded=ids)
    # the row with num NULL is not shown
    assert _keys(conn, allowed_ids_clause(APP.c.num, rest, conn)) == (
        set(TICKETS) | {'T-9'}) - {'T-1', '007'}
    everyone = BitmapLookup.from_ids([], ops, space='nums', covers_all=True)
    assert _keys(conn, allowed_ids_clause(APP.c.num, everyone, conn)) == set(TICKETS) | {'T-9'}
    none = BitmapLookup.from_ids([], ops, space='nums')
    assert _keys(conn, allowed_ids_clause(APP.c.num, none, conn)) == set()


def test_each_form_refuses_the_other_kind_of_ids():
    """Ordinals against the app's ids, or the reverse, would show rows at random."""
    with pytest.raises(ValueError, match='use join_allowed'):
        allowed_ids_clause(APP.c.id, _library([0]), 'sqlite')
    with pytest.raises(ValueError, match='use allowed_ids_clause'):
        join_allowed(APP.c.key, BitmapLookup.from_ids([0], PySets, space='nums'), 'sqlite')
    own = BitmapLookup.from_ids([0], PySets, space='nums')
    with pytest.raises(TypeError, match='must have a Integer type'):
        allowed_ids_clause(APP.c.key, own, 'sqlite')
    with pytest.raises(TypeError, match='type_coerce does not convert'):
        allowed_ids_clause(type_coerce(APP.c.key, Integer), own, 'sqlite')
    with pytest.raises(ValueError, match='must name its table'):
        allowed_ids_clause(column('value', Integer), own, 'postgresql')


@pytest.mark.parametrize('dialect', ['mysql', None, 3])
def test_an_unknown_database_is_refused(dialect):
    with pytest.raises(ValueError, match='dialect must be'):
        join_allowed(APP.c.key, _library([0]), dialect)


# --------------------------------------------------------------------------- the library's ids

def test_library_ids_read_ids_and_generation_in_one_statement(engine):
    """Two statements could pair the ordinals of one generation with the number of the next."""
    seen = []
    with engine.connect() as c:
        event.listen(c, 'before_cursor_execute', lambda *a: seen.append(a[2]))
        c.scalar(select(1))         # begins the transaction, which SQLite's WAL recipe sends itself
        seen.clear()
        source = LibraryIds(c, ID_MAP, store_id='s', entity_type='ticket')
        got = resolve_lookup(['T-2', 'nobody'], source, RoaringSets)
        assert len(seen) == 1
        assert list(got.bitmap()) == [1] and got.unmapped == ('nobody',)
        assert (got.scope.generation, got.scope.store_id, got.scope.entity_type, got.space) == (
            GENERATION, 's', 'ticket', None)
        # nothing allowed is an answer too, and still carries its generation
        empty = resolve_lookup([], source, RoaringSets)
        assert not empty.bitmap() and empty.scope.generation == GENERATION
        for names in ([], ['T-1']):
            with pytest.raises(ValueError, match='has no id map'):
                resolve_lookup(names, LibraryIds(c, ID_MAP, store_id='absent',
                                                 entity_type='ticket'), RoaringSets)


def test_library_ids_refuse_an_excluded_name_without_an_ordinal(conn):
    source = LibraryIds(conn, ID_MAP, store_id='s', entity_type='ticket')
    with pytest.raises(ValueError, match="excluded name 'ghost' has no id.*open the Store again"):
        resolve_lookup([], source, RoaringSets, covers_all=True, excluded=['T-1', 'ghost'])


def test_id_map_table_checks_its_columns():
    with pytest.raises(ValueError, match='entities table has no column store_id, type, name'):
        IdMapTable(APP, GENS)
    with pytest.raises(ValueError, match='generations table has no column generation'):
        IdMapTable(MAP, MAP)
    with pytest.raises(TypeError, match='must be a SQLAlchemy table'):
        IdMapTable('s1_map', GENS)


# --------------------------------------------------------------------------- the caller's ids

def _ids(table, **kw):
    return BitmapIds('nums', lambda names: {n: table[n] for n in names if n in table}, **kw)


@OPS
def test_caller_ids(ops):
    got = resolve_lookup(['a', 'b', 'gone'], _ids({'a': 0, 'b': MAX_ID}), ops, watermark=9)
    assert set(got.bitmap()) == {0, MAX_ID}
    assert (got.unmapped, got.space, got.scope, got.watermark, got.covers_all) == (
        ('gone',), 'nums', None, 9, False)
    got = resolve_lookup(['a'], _ids({'a': 1, 'b': 2}), ops, covers_all=True, excluded=['b'])
    assert (set(got.bitmap()), set(got.excluded_bitmap())) == ({1}, {2})
    # a resolver over an outer join answers None for a name it does not know
    got = resolve_lookup(['a'], BitmapIds('nums', lambda names: dict.fromkeys(names)), ops)
    assert got.unmapped == ('a',) and not got.bitmap()


@pytest.mark.parametrize('table, error, match', [
    ({'a': 1, 'b': 1}, ValueError, "'a' and 'b' have the same id 1"),
    ({'a': 1}, ValueError, "excluded name 'b' has no id.* Give it an id, or remove"),
    ({'a': 1, 'b': None}, ValueError, "excluded name 'b' has no id.* Give it an id, or remove"),
    ({'a': -1, 'b': 1}, ValueError, 'out of range'),
    ({'a': 2**32, 'b': 1}, ValueError, 'out of range'),
    ({'a': True, 'b': 2}, TypeError, 'must be an integer'),
    ({'a': '1', 'b': 2}, TypeError, 'must be an integer'),
    ({'a': 1.0, 'b': 2}, TypeError, 'must be an integer'),
])
def test_bad_caller_ids_are_refused(table, error, match):
    with pytest.raises(error, match=match):
        resolve_lookup(['a'], _ids(table), RoaringSets, covers_all=True, excluded=['b'])


def test_two_allowed_names_with_one_id_are_refused():
    with pytest.raises(ValueError, match='have the same id 1'):
        resolve_lookup(['a', 'b'], _ids({'a': 1, 'b': 1}), RoaringSets)


def test_the_resolver_is_asked_in_batches():
    calls = []
    table = {f'n{i}': i for i in range(25)}

    def resolve(names):
        calls.append(len(names))
        return {n: table[n] for n in names}
    got = resolve_lookup(table, BitmapIds('nums', resolve, batch=10), RoaringSets)
    assert set(got.bitmap()) == set(range(25)) and calls == [10, 10, 5]


@pytest.mark.parametrize('make, error', [
    (lambda: BitmapIds('', dict), TypeError), (lambda: BitmapIds(None, dict), TypeError),
    (lambda: BitmapIds('nums', {'a': 1}), TypeError), (lambda: BitmapIds('nums', dict, 0), ValueError),
    (lambda: resolve_lookup(['a'], BitmapIds('nums', lambda n: [1]), PySets), TypeError),
])
def test_a_bad_resolver_is_refused(make, error):
    with pytest.raises(error):
        make()


# --------------------------------------------------------------------------- the result

def test_the_result_refuses_what_has_no_meaning():
    scope = OrdinalScope(ID_MAP, 's', 'ticket', 1)
    for kw in ({}, {'space': 'n', 'scope': scope}):
        with pytest.raises(ValueError, match='exactly one of space'):
            BitmapLookup.from_ids([1], PySets, **kw)
    with pytest.raises(ValueError, match='only with covers_all'):
        BitmapLookup.from_ids([1], PySets, space='n', excluded=[2])
    with pytest.raises(ValueError, match='only with covers_all'):
        resolve_lookup(['a'], _ids({'a': 1, 'b': 2}), PySets, excluded=['b'])
    with pytest.raises(ValueError, match='both allowed and excluded'):
        BitmapLookup.from_ids([1], PySets, space='n', covers_all=True, excluded=[1])
    with pytest.raises(ValueError, match='both allowed and excluded'):
        resolve_lookup(['a'], _ids({'a': 1}), PySets, covers_all=True, excluded=['a'])


@OPS
def test_the_bytes_are_portable_roaring(ops):
    ids = {0, 5, 70_000, MAX_ID, *range(200_000, 210_000)}
    got = BitmapLookup.from_ids(ids, ops, space='n', covers_all=True, excluded=[9])
    assert set(BitMap.deserialize(got.ids)) == ids
    assert set(BitMap.deserialize(got.excluded)) == {9}
    assert set(got.bitmap()) == ids
    assert repr(got) == (f"BitmapLookup({len(ids)} ids, covers_all=True, 1 excluded, 0 unmapped, "
                         f"space='n')")


def test_neither_module_imports_a_backend():
    """A fresh interpreter: what this process has loaded says nothing."""
    code = ('import json, sys\n'
            'import zanzibar.bitmap_lookup, zanzibar.bitmap_sql\n'
            'print(json.dumps(sorted(m for m in sys.modules if m.startswith("zanzibar"))))')
    out = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True,
                         env={**os.environ, 'PYTHONPATH': str(SRC)})
    assert json.loads(out.stdout) == ['zanzibar', 'zanzibar.bitmap_lookup', 'zanzibar.bitmap_sql']
