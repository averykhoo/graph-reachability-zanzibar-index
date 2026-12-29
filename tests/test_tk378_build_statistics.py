"""On PostgreSQL a build leaves statistics for the tables it filled. On SQLite it leaves none:
nothing renews them there, and those of a store built small make a check read the whole pair
table once the store has grown. "Who can see Y" finds the refs of one object by the object
without them.

Row: TK-378.

Sabotage (RUN 2026-12-26, each alone, all RED):
- the build counts nothing: ``AssertionError: {'zanzibar_edge', 'zanzibar_node',
  'zanzibar_residue', 'zanzibar_residue_ref', ...}`` not counted (SQLite and PostgreSQL);
- the index without ``subject_node_id``: the plan of "as created" without statistics does not
  search by ``object_node_id``;
- ``ANALYZE`` on SQLite too: ``AssertionError: ['SCAN zanzibar_edge', ...]`` in
  ``test_a_store_built_small_still_checks_by_the_index``.
"""
from __future__ import annotations

import warnings

import pytest
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel

from tests.dbengine import shared_engine
from tests.test_bulk_build import _seed_source
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.core import is_sqlite
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import build as store_build
from zanzibar.store import Store, build_index, rebuild_index

pytestmark = pytest.mark.filterwarnings('ignore')

#: Enough documents that a walk of a table costs SQLite more than a search of its index.
DOCS = 600
#: ``banned`` users make each document's residue record them, so there are refs to walk.
SCHEMA = '''
type user
type doc
  relations
    define viewer: [user, user:*]
    define banned: [user]
    define can_view: viewer but not banned
'''
FACTS = [('...', 'user', '*', 'viewer', 'doc', f'd{i}') for i in range(DOCS)] \
    + [('...', 'user', f'u{u}', 'banned', 'doc', f'd{i}') for i in range(DOCS) for u in range(5)]
#: The tables a build of this world fills, in each form.
FILLED = {'zanzibar_node_v2', 'zanzibar_residue_v2', 'zanzibar_index_entity_v2'}
PAIRS = {False: {'zanzibar_edge_v2', 'zanzibar_residue_ref_v2'},
         True: {'zanzibar_reach_in_v2', 'zanzibar_reach_out_v2', 'zanzibar_reach_family_v2',
                'zanzibar_reach_where_v2', 'zanzibar_residue_by_subject_v2', 'zanzibar_residue_star_v2'}}


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk378.db')
    yield e
    e.dispose()


def _build(session, monkeypatch, *, sets: bool, bulk: bool = True):
    real = store_build.bulk_build
    with monkeypatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        patch.setattr(store_build, 'bulk_build',
                      lambda *a, **k: real(*a, **k, pair_sets=sets))
        if not session.info.get('tk378'):
            _seed_source(session, 'src', SCHEMA, frozenset(), FACTS)
            session.info['tk378'] = True
            build_index(session, 'src', bulk=bulk)
        else:
            rebuild_index(session, 'src', bulk=bulk)


def _counted(session) -> set[str]:
    """The library's tables that the server has statistics of."""
    if is_sqlite(session):
        if session.execute(text(
                "select 1 from sqlite_master where name = 'sqlite_stat1'")).first() is None:
            return set()
        return {t for t, in session.execute(text('select distinct tbl from sqlite_stat1'))}
    return {t for t, in session.execute(text(
        'select c.relname from pg_statistic as s join pg_class as c on c.oid = s.starelid '
        "where c.relname like 'zanzibar%'"))}


def _forget(session):
    """Take the server's statistics away, as a database that was never counted has none."""
    session.execute(text('delete from pg_statistic where starelid in (select oid from '
                         "pg_class where relname like 'zanzibar%')"))
    session.commit()


@pytest.mark.parametrize('sets', [False, True])
def test_a_build_and_a_rebuild_leave_statistics(engine, monkeypatch, sets):
    filled = FILLED | PAIRS[sets]
    with Session(engine) as s:
        want = set() if is_sqlite(s) else filled
        _build(s, monkeypatch, sets=sets)
        assert _counted(s) & filled == want
        for bulk in (True, False) if not sets else (True,):
            if want:
                _forget(s)
                assert not _counted(s) & want
            _build(s, monkeypatch, sets=sets, bulk=bulk)
            assert _counted(s) & filled == want, bulk
        assert {t for t in filled if s.execute(text(f'select count(*) from {t}')).scalar_one()
                } == filled                                    # the list is of filled tables
    assert filled <= set(SQLModel.metadata.tables)


def test_a_store_built_small_still_checks_by_the_index(tmp_path):
    """A build of a few tuples, then growth by writes: SQLite must not take the pair table for
    a tiny one."""
    engine = shared_engine(tmp_path, 'small.db')
    if engine.dialect.name != 'sqlite':
        engine.dispose()
        return                          # the server sizes a table by its pages, not by the count
    with Session(engine) as s:
        _seed_source(s, 'src', SCHEMA, frozenset(), FACTS[:1])
        s.add(IndexStore(id='src'))          # the pair table is the rows form's
        s.flush()
        start_in_rows_form(s, 'src')
        s.commit()
        build_index(s, 'src')
    engine.dispose()                    # a new connection reads whatever statistics are there
    seen: list = []

    def heard(conn, cursor, statement, parameters, *_):
        if 'zanzibar_edge_v2' in statement:
            seen.append((statement, parameters))

    with Session(engine) as s:
        store = Store(s, 'src')
        store.add_tuple('user:u1', 'viewer', 'doc:d0')
        event.listen(engine, 'before_cursor_execute', heard)
        assert store.check('user:u1', 'viewer', 'doc:d0')
        event.remove(engine, 'before_cursor_execute', heard)
        assert seen
        for statement, parameters in seen:
            plan = [row[-1] for row in s.connection().exec_driver_sql(
                'explain query plan ' + statement, parameters)]
            assert not [step for step in plan if step.startswith('SCAN zanzibar_edge_v2')], plan
    engine.dispose()


def _plan_of_the_refs(session, *, sets: bool) -> str:
    """SQLite's plan for the statement of "who can see Y" that names ``residue_ref``."""
    compiled = parse_openfga_schema(SCHEMA)
    widx = WildcardIndex(ReachabilityIndex(session, store_id='src'), compiled.schema_info)
    widx.idx.sets_form = sets
    seen: list = []

    def heard(conn, cursor, statement, parameters, *_):
        if 'zanzibar_residue_ref_v2' in statement:
            seen.append((statement, parameters))

    event.listen(session.get_bind(), 'before_cursor_execute', heard)
    names, everyone, excluded = widx._reverse_names('can_view', 'doc', 'd7', 'user', '...')
    event.remove(session.get_bind(), 'before_cursor_execute', heard)
    assert everyone and excluded == {f'u{u}' for u in range(5)}
    if sets:                        # no refs are kept: the residue's own ids are named (TK-382)
        assert not seen
        return ''
    ((statement, parameters),) = seen
    return '\n'.join(row[-1] for row in session.connection().exec_driver_sql(
        'explain query plan ' + statement, parameters))


#: The refs of one object, found by store AND object.
BY_OBJECT = 'ix_zanzibar_residue_ref_v2_store_object (store_id=? AND object_node_id=?)'


@pytest.mark.parametrize('sets', [False, True])
@pytest.mark.parametrize('index', ['as created', 'as before TK-378'])
def test_the_refs_of_one_object_are_read_by_the_object(tmp_path, monkeypatch, sets, index):
    """The covering index of a new database is taken with no statistics. The narrower one of a
    database made before is not: the control."""
    engine = shared_engine(tmp_path, 'plan.db')
    if engine.dialect.name != 'sqlite':
        engine.dispose()
        return                                      # the server's planner is not at issue
    with Session(engine) as s:
        if index != 'as created':
            s.execute(text('drop index ix_zanzibar_residue_ref_v2_store_object'))
            s.execute(text('create index ix_zanzibar_residue_ref_v2_store_object on '
                           'zanzibar_residue_ref_v2 (store_id, object_node_id)'))
            s.commit()
        _build(s, monkeypatch, sets=sets)
    engine.dispose()                                # a new connection: no plan is left over
    with Session(engine) as s:
        plan = _plan_of_the_refs(s, sets=sets)
        assert (BY_OBJECT in plan) is (index == 'as created' and not sets), plan
    engine.dispose()
