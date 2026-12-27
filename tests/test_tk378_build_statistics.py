"""A build leaves statistics for the tables it filled, and "who can see Y" finds the refs of
one object by the object, with statistics or without. On SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``.

Row: TK-378. Without them SQLite walks every ref of the store: a second on a full Jira.

Sabotage (RUN 2026-12-26, each alone, both RED):
- the build counts nothing: ``AssertionError: {'zanzibar_edge', 'zanzibar_node',
  'zanzibar_residue', 'zanzibar_residue_ref', ...}`` not counted (SQLite and PostgreSQL);
- the index without ``subject_node_id``: the plan of "as created" without statistics does not
  search by ``object_node_id``.
"""
from __future__ import annotations

import warnings

import pytest
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel

from tests.dbengine import shared_engine
from tests.test_bulk_build import _seed_source
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.core import is_sqlite
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import build as store_build
from zanzibar.store import build_index, rebuild_index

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
FILLED = {'zanzibar_node', 'zanzibar_residue', 'zanzibar_residue_ref', 'zanzibar_index_entity'}
PAIRS = {False: {'zanzibar_edge'},
         True: {'zanzibar_reach_in', 'zanzibar_reach_out', 'zanzibar_reach_family',
                'zanzibar_reach_where'}}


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
    """Take the statistics away, as a database that was never counted has none."""
    if is_sqlite(session):
        session.execute(text('delete from sqlite_stat1'))
    else:
        session.execute(text('delete from pg_statistic where starelid in (select oid from '
                             "pg_class where relname like 'zanzibar%')"))
    session.commit()


@pytest.mark.parametrize('sets', [False, True])
def test_a_build_and_a_rebuild_leave_statistics(engine, monkeypatch, sets):
    want = FILLED | PAIRS[sets]
    with Session(engine) as s:
        _build(s, monkeypatch, sets=sets)
        assert want <= _counted(s), want - _counted(s)
        for bulk in (True, False) if not sets else (True,):
            _forget(s)
            assert not _counted(s) & want
            _build(s, monkeypatch, sets=sets, bulk=bulk)
            assert want <= _counted(s), (bulk, want - _counted(s))
        assert {t for t in FILLED if s.execute(text(f'select count(*) from {t}')).scalar_one()
                } == FILLED                                    # the list is of filled tables
    assert want <= set(SQLModel.metadata.tables)


def _plan_of_the_refs(session, *, sets: bool) -> str:
    """SQLite's plan for the statement of "who can see Y" that names ``residue_ref``."""
    compiled = parse_openfga_schema(SCHEMA)
    widx = WildcardIndex(ReachabilityIndex(session, store_id='src'), compiled.schema_info)
    widx.idx.sets_form = sets
    seen: list = []

    def heard(conn, cursor, statement, parameters, *_):
        if 'zanzibar_residue_ref' in statement:
            seen.append((statement, parameters))

    event.listen(session.get_bind(), 'before_cursor_execute', heard)
    names, everyone, excluded = widx._reverse_names('can_view', 'doc', 'd7', 'user', '...')
    event.remove(session.get_bind(), 'before_cursor_execute', heard)
    assert everyone and excluded == {f'u{u}' for u in range(5)}
    ((statement, parameters),) = seen
    return '\n'.join(row[-1] for row in session.connection().exec_driver_sql(
        'explain query plan ' + statement, parameters))


#: The refs of one object, found by store AND object.
BY_OBJECT = 'ix_zanzibar_residue_ref_store_object (store_id=? AND object_node_id=?)'


@pytest.mark.parametrize('sets', [False, True])
@pytest.mark.parametrize('index', ['as created', 'as before TK-378'])
def test_the_refs_of_one_object_are_read_by_the_object(tmp_path, monkeypatch, sets, index):
    """A new database has a covering index, which SQLite takes with no statistics. A database
    made before has a narrower one, which it takes only with them: a rebuild counts."""
    engine = shared_engine(tmp_path, 'plan.db')
    if engine.dialect.name != 'sqlite':
        engine.dispose()
        return                                      # the server's planner is not at issue
    with Session(engine) as s:
        if index != 'as created':
            s.execute(text('drop index ix_zanzibar_residue_ref_store_object'))
            s.execute(text('create index ix_zanzibar_residue_ref_store_object on '
                           'zanzibar_residue_ref (store_id, object_node_id)'))
            s.commit()
        _build(s, monkeypatch, sets=sets)
    engine.dispose()                                # a new connection reads the statistics
    with Session(engine) as s:
        assert BY_OBJECT in _plan_of_the_refs(s, sets=sets)
        _forget(s)
    engine.dispose()
    with Session(engine) as s:
        plan = _plan_of_the_refs(s, sets=sets)
        if index == 'as created':
            assert BY_OBJECT in plan, plan
        else:
            assert BY_OBJECT not in plan, 'the control: without statistics SQLite walks them all'
    engine.dispose()
