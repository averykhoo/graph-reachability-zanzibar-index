"""On PostgreSQL a build leaves statistics for the tables it filled. On SQLite it leaves none:
nothing renews them there, and those of a store built small would mislead the planner once the
store has grown.

Row: TK-378.

Sabotage (RUN 2026-12-29, each alone):
- the build counts nothing: on PostgreSQL ``1 failed, 1 passed``
  (SQLite cannot see it: it wants no statistics)
- ``ANALYZE`` on SQLite too: ``1 failed, 1 passed``
"""
from __future__ import annotations

import warnings

import pytest
from sqlalchemy import event, text
from sqlmodel import Session, SQLModel

from tests.dbengine import shared_engine
from tests.test_bulk_build import _seed_source
from zanzibar.graphindex.core import is_sqlite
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
#: The tables a build of this world fills.
FILLED = {'zanzibar_node_v2', 'zanzibar_residue_v2', 'zanzibar_index_entity_v2',
          'zanzibar_reach_in_v2', 'zanzibar_reach_out_v2', 'zanzibar_reach_family_v2',
          'zanzibar_reach_where_v2', 'zanzibar_residue_by_subject_v2',
          'zanzibar_residue_star_v2'}


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk378.db')
    yield e
    e.dispose()


def _build(session, *, bulk: bool = True):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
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


def test_a_build_and_a_rebuild_leave_statistics(engine):
    with Session(engine) as s:
        want = set() if is_sqlite(s) else FILLED
        _build(s)
        assert _counted(s) & FILLED == want
        for bulk in (True, False):
            if want:
                _forget(s)
                assert not _counted(s) & want
            _build(s, bulk=bulk)
            assert _counted(s) & FILLED == want, bulk
        assert {t for t in FILLED if s.execute(text(f'select count(*) from {t}')).scalar_one()
                } == FILLED                                    # the list is of filled tables
    assert FILLED <= set(SQLModel.metadata.tables)


def test_a_store_built_small_still_checks_by_the_keys(tmp_path):
    """A build of a few tuples, then growth by writes: SQLite must not take a table for a tiny
    one and read it whole."""
    engine = shared_engine(tmp_path, 'small.db')
    if engine.dialect.name != 'sqlite':
        engine.dispose()
        return                          # the server sizes a table by its pages, not by the count
    with Session(engine) as s:
        _seed_source(s, 'src', SCHEMA, frozenset(), FACTS[:1])
        build_index(s, 'src')
    engine.dispose()                    # a new connection reads whatever statistics are there
    seen: list = []

    def heard(conn, cursor, statement, parameters, *_):
        if 'zanzibar_reach_out_v2' in statement:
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
            assert not [step for step in plan if step.startswith('SCAN zanzibar_')], plan
    engine.dispose()
