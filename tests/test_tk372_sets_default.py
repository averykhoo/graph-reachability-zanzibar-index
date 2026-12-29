"""The graph index keeps its pairs as compressed sets, by every way to build one; a database
that an unreleased build left with a row for each pair is refused until ``rebuild_index``.

The referee of every answer is ``tests/oracle.py``, beside the set engine. Task: TK-372 steps S9
and S10, docs/tk372-cut-over-plan-2026-12-27.md.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from sqlalchemy import func, inspect, select, text
from sqlmodel import Session

from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar import Store
from zanzibar.graphindex import InvariantViolation, ReachabilityIndex, pairaudit, stored_pairs
from zanzibar.graphindex.models import (IndexStore, Node, ReachFamily, ReachIn, ReachOut,
                                        ReachWhere, Residue, ResidueBySubject, ResidueStar)
from zanzibar.store import TupleSource, build_index, rebuild_index
from zanzibar.store.schema_io import TablesNotCreated, open_graph_index, save_schema

pytestmark = pytest.mark.filterwarnings('ignore')

SCHEMA = """
model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define entry: [user, user:*, group#member]
    define blocked: [user]
    define view: entry but not blocked
"""
TUPLES = [('user:a', 'member', 'group:g'), ('group:g#member', 'member', 'group:h'),
          ('group:h#member', 'entry', 'doc:1'), ('user:*', 'entry', 'doc:2'),
          ('user:a', 'blocked', 'doc:2'), ('user:b', 'entry', 'doc:1')]
SUBJECTS = ['user:a', 'user:b', 'user:z', 'group:g#member']
ASKS = [(s, r, o) for s in SUBJECTS for r, o in (
    ('member', 'group:h'), ('entry', 'doc:1'), ('view', 'doc:1'), ('view', 'doc:2'))]
SET_TABLES = (ReachOut, ReachIn, ReachWhere, ReachFamily, ResidueBySubject, ResidueStar)


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'sets_default.db')
    yield e
    e.dispose()


def _oracle(tuples):
    def split(subject, relation, obj):
        subject, _, predicate = subject.partition('#')
        st, sn = subject.split(':')
        ot, on = obj.split(':')
        return OracleTuple(predicate or '...', st, sn, relation, ot, on)
    said = Oracle(SCHEMA, [split(*t) for t in tuples])
    return lambda s, r, o: said.check(*(lambda t: (t.subject_predicate, t.subject_type,
                                                   t.subject_name))(split(s, r, o)),
                                      r, *o.split(':'))


def _want(tuples=TUPLES):
    check = _oracle(tuples)
    got = [check(*q) for q in ASKS]
    assert any(got) and not all(got)
    return got


def _index_says(session, index):
    """Every question of ``ASKS``, asked of the graph index itself."""
    widx, _ = open_graph_index(session, index)
    out = []
    for subject, relation, obj in ASKS:
        subject, _, predicate = subject.partition('#')
        out.append(widx.check(predicate or '...', *subject.split(':'), relation, *obj.split(':')))
    session.rollback()
    return out


def _count(session, model) -> int:
    return session.execute(select(func.count()).select_from(model)).scalar()


#: the tables of the unreleased builds that kept a row for each pair
ROW_TABLES = ('zanzibar_edge_v2', 'zanzibar_residue_ref_v2')


def _assert_sets(session, index):
    """``index`` has pairs in the sets, the audit passes them, and no row table was made."""
    mine = select(Node.id).where(Node.store_id == index)
    assert session.execute(select(func.count()).select_from(ReachOut)
                           .where(ReachOut.subject_id.in_(mine))).scalar() > 0
    assert not set(ROW_TABLES) & set(inspect(session.connection()).get_table_names())
    assert len(list(pairaudit.audited_pairs(session, index))) > 0
    session.rollback()


def _log(session, name='src', tuples=TUPLES):
    """A tuple log with its schema and no graph index."""
    save_schema(session, name, SCHEMA)
    session.commit()
    source = TupleSource(session, name)
    for t in tuples:
        source.add(*t)


def _sync_write(session):
    store = Store(session, 'x', schema=SCHEMA, paranoia='full')
    for t in TUPLES:
        store.add_tuple(*t)
    return ['x']


def _catch_up(session):
    store = Store(session, 'x', schema=SCHEMA, sync=False, paranoia='full')
    for t in TUPLES:
        store.add_tuple(*t)
    store.catch_up()
    return ['x']


def _bulk(session):
    _log(session)
    build_index(session, 'src', index_store_id='x')
    return ['x']


def _incremental(session):
    _log(session)
    assert build_index(session, 'src', index_store_id='x', bulk=False).constructor != 'bulk'
    return ['x']


def _catch_up_of_an_empty_build(session):
    """An index built from an empty log, then caught up: ``build_index`` of nothing marks it."""
    save_schema(session, 'src', SCHEMA)
    session.commit()
    build_index(session, 'src', index_store_id='x')
    source = TupleSource(session, 'src')
    for t in TUPLES:
        source.add(*t)
    from zanzibar.store.apply import advance_index, ensure_cursor
    from zanzibar.graphindex.processor import DeltaProcessor
    widx, ruleset = open_graph_index(session, 'x')
    cursor = ensure_cursor(session, 'x', 'src')
    advance_index(session, cursor, widx, ruleset, DeltaProcessor(widx, ruleset.compiled))
    session.commit()
    return ['x']


def _rebuild(bulk):
    def how(session):
        _log(session)
        build_index(session, 'src', index_store_id='x')
        rebuild_index(session, 'src', index_store_id='x', bulk=bulk)
        return ['x']
    return how


def _by_hand(session):
    """A store row the application made itself, with its own description."""
    session.add(IndexStore(id='x', description='the tenant of Ann'))
    session.commit()
    idx = ReachabilityIndex(session, store_id='x')
    idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
    session.commit()
    assert idx.check_reachable('...', 'user', 'a', 'member', 'group', 'g')
    assert session.get(IndexStore, 'x').description == 'the tenant of Ann'     # never ours
    return ['x']


WAYS = {'sync first write': _sync_write, 'catch_up of a new index': _catch_up,
        'bulk build': _bulk, 'incremental build': _incremental,
        'build of an empty log': _catch_up_of_an_empty_build,
        'bulk rebuild': _rebuild(True), 'incremental rebuild': _rebuild(False),
        'a store row made by hand': _by_hand}


@pytest.mark.parametrize('way', WAYS)
def test_every_way_to_build_an_index_keeps_sets(engine, way):
    with Session(engine) as s:
        for index in WAYS[way](s):
            _assert_sets(s, index)
            if way != 'a store row made by hand':
                assert _index_says(s, index) == _want()


@pytest.fixture
def row_tables(engine):
    """The row tables as an unreleased build made them: the columns the refusal and the delete
    read, and the node foreign key a rebuild has to respect. Dropped afterwards."""
    with engine.begin() as conn:
        for name in ROW_TABLES:
            conn.exec_driver_sql(f'drop table if exists {name}')
        conn.exec_driver_sql(
            'create table zanzibar_edge_v2 (store_id varchar, subject_id integer references '
            'zanzibar_node_v2 (id), object_id integer references zanzibar_node_v2 (id))')
        conn.exec_driver_sql(
            'create table zanzibar_residue_ref_v2 (store_id varchar, subject_node_id integer '
            'references zanzibar_node_v2 (id), object_node_id integer references '
            'zanzibar_node_v2 (id))')
    yield
    with engine.begin() as conn:
        for name in ROW_TABLES:
            conn.exec_driver_sql(f'drop table {name}')


def _rows_held(session, store) -> list[int]:
    return [session.execute(text(f'select count(*) from {t} where store_id = :s'),
                            {'s': store}).scalar() for t in ROW_TABLES]


@pytest.mark.parametrize('table', ROW_TABLES)
def test_a_store_that_holds_rows_is_refused_until_a_rebuild(engine, row_tables, table):
    """Nothing reads the rows, so the store is refused at every open and by ``stored_pairs``,
    and never read as empty; another store of the database is served. A rebuild deletes them.

    SABOTAGES: 2026-12-29, each alone: the refusal disabled, or not asked by
    ``stored_pairs``: ``2 failed, 10 passed``; ``delete_row_form`` deleting nothing:
    ``2 failed, 10 passed``; one of the two tables not looked at: ``1 failed, 11 passed``."""
    with Session(engine) as s:
        for name in ('x', 'kept'):
            store = Store(s, name, schema=SCHEMA)
            for one in TUPLES:
                store.add_tuple(*one)
        assert _index_says(s, 'x') == _want()                   # empty row tables refuse nobody
        a, b = list(s.execute(select(Node.id).where(Node.store_id == 'x').limit(2)).scalars())
        columns = 'subject_id, object_id' if table == ROW_TABLES[0] else \
            'subject_node_id, object_node_id'
        s.execute(text(f"insert into {table} (store_id, {columns}) values ('x', {a}, {b})"))
        s.commit()
        for read in (lambda: open_graph_index(s, 'x'), lambda: Store(s, 'x'),
                     lambda: Store(s, 'x', sync=False), lambda: list(stored_pairs(s, 'x'))):
            with pytest.raises(InvariantViolation, match=f'rows in {table}.*rebuild_index'):
                read()
            s.rollback()
        assert _index_says(s, 'kept') == _want()
        rebuild_index(s, 'x')
        assert _rows_held(s, 'x') == [0, 0]
        assert _index_says(s, 'x') == _want()
        assert list(stored_pairs(s, 'x'))


def test_a_rebuild_without_the_set_tables_is_refused_whole(engine):
    """A database never given ``create_all`` for them: the library's own error, and nothing of
    the old index is deleted.

    SABOTAGE, 2026-12-29, ``build._clear_pair_sets`` returns when all four are missing: ``1 failed, 11 passed``."""
    with Session(engine) as s:
        _log(s)
        build_index(s, 'src', index_store_id='x')
        nodes = _count(s, Node)
        s.commit()
    with engine.begin() as conn:
        for model in (ReachOut, ReachIn, ReachWhere, ReachFamily):
            conn.exec_driver_sql(f'drop table {model.__tablename__}')
    with Session(engine) as s:
        with pytest.raises(TablesNotCreated, match='zanzibar_reach_in_v2'):
            rebuild_index(s, 'src', index_store_id='x')
        s.rollback()
        assert _count(s, Node) == nodes > 0


def test_the_documented_delete_of_a_store_leaves_nothing_of_it(engine):
    """The SQL of ``userdocs/reference/tables.md``, run for one of two stores: no row of it is
    left in any table, and the other store passes the whole audit and answers as before.

    SABOTAGE, 2026-12-29, the page without its ``zanzibar_reach_in_v2`` line: ``1 failed``."""
    page = (Path(__file__).parents[1] / 'userdocs' / 'reference' / 'tables.md').read_text('utf-8')
    block, = re.findall(r'```sql\n(-- the graph index.*?)```', page, re.S)
    statements = [x.strip() for x in re.sub(r'--[^\n]*', '', block).split(';') if x.strip()]
    with Session(engine) as s:
        for name in ('gone', 'kept'):
            store = Store(s, name, schema=SCHEMA, paranoia='off')
            for t in TUPLES:
                store.add_tuple(*t)
        nodes = {n: set(s.execute(select(Node.id).where(Node.store_id == n)).scalars())
                 for n in ('gone', 'kept')}
        assert all(_count(s, m) for m in (*SET_TABLES, Residue))
        before = list(pairaudit.audited_pairs(s, 'kept'))
        for statement in statements:
            s.execute(text(statement), {'id': 'gone'} if ':id' in statement else {})
        s.commit()
        for model in SET_TABLES:
            for column in ('store_id',):
                if column in model.__table__.c:
                    assert s.execute(select(func.count()).select_from(model)
                                     .where(model.store_id == 'gone')).scalar() == 0, model
        for model, column in ((ReachOut, ReachOut.subject_id), (ReachIn, ReachIn.object_id),
                              (ReachWhere, ReachWhere.subject_id),
                              (ResidueBySubject, ResidueBySubject.subject_id)):
            held = set(s.execute(select(column)).scalars())
            assert held and held <= nodes['kept'], model
        assert list(pairaudit.audited_pairs(s, 'kept')) == before
        s.rollback()
        assert _index_says(s, 'kept') == _want()
        Store(s, 'kept', paranoia='full').add_tuple('user:z', 'entry', 'doc:1')
