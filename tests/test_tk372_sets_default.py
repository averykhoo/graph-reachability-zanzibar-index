"""The graph index keeps its pairs as compressed sets in every new store, by every way to build
one; a store that already holds rows is read as rows until ``rebuild_index``.

The referee of every answer is ``tests/oracle.py``, beside the set engine. Task: TK-372 step S9,
docs/tk372-cut-over-plan-2026-12-27.md.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

import pytest
from sqlalchemy import func, select, text, update
from sqlmodel import Session

from tests.dbengine import rdbms_dsn, rdbms_required, shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar import Store
from zanzibar.graphindex import ReachabilityIndex, bulk_build, pairaudit
from zanzibar.graphindex.models import (Edge, IndexStore, Node, ReachFamily, ReachIn, ReachOut,
                                        ReachWhere, Residue, ResidueBySubject, ResidueRef,
                                        ResidueStar)
from zanzibar.graphindex.pairform import ROWS_FORM, SETS_FORM, start_in_rows_form
from zanzibar.schema import parse_openfga_schema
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


def _mark(session, index):
    return session.execute(select(IndexStore.description).where(IndexStore.id == index)).scalar()


def _assert_sets(session, index):
    """``index`` is marked sets and has pairs, and no row in either table of the rows form."""
    assert _mark(session, index) == SETS_FORM, _mark(session, index)
    mine = select(Node.id).where(Node.store_id == index)
    assert session.execute(select(func.count()).select_from(ReachOut)
                           .where(ReachOut.subject_id.in_(mine))).scalar() > 0
    for model in (Edge, ResidueRef):
        assert session.execute(select(func.count()).select_from(model)
                               .where(model.store_id == index)).scalar() == 0, model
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
    assert _mark(session, 'x') == SETS_FORM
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


def _rebuild(bulk, *, was_rows=False):
    def how(session):
        _log(session)
        build_index(session, 'src', index_store_id='x')
        if was_rows:                                    # what 0.1.x and before S9 kept
            _to_rows(session, 'x')
        rebuild_index(session, 'src', index_store_id='x', bulk=bulk)
        return ['x']
    return how


def _to_rows(session, index):
    """Rebuild ``index`` into an UNMARKED rows store, as this package left one before sets
    were the default."""
    session.execute(update(IndexStore).where(IndexStore.id == index)
                    .values(description=ROWS_FORM))
    session.commit()
    rebuild_index(session, 'src', index_store_id=index)
    assert _count(session, Edge) > 0
    session.execute(update(IndexStore).where(IndexStore.id == index).values(description=''))
    session.commit()


def _by_hand(session):
    """A store row the application made itself, with its own description."""
    session.add(IndexStore(id='x', description='the tenant of Ann'))
    session.commit()
    idx = ReachabilityIndex(session, store_id='x')
    idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
    session.commit()
    assert idx.check_reachable('...', 'user', 'a', 'member', 'group', 'g')
    return ['x']


WAYS = {'sync first write': _sync_write, 'catch_up of a new index': _catch_up,
        'bulk build': _bulk, 'incremental build': _incremental,
        'build of an empty log': _catch_up_of_an_empty_build,
        'bulk rebuild': _rebuild(True), 'incremental rebuild': _rebuild(False),
        'bulk rebuild of rows': _rebuild(True, was_rows=True),
        'incremental rebuild of rows': _rebuild(False, was_rows=True),
        'a store row made by hand': _by_hand}


@pytest.mark.parametrize('way', WAYS)
def test_every_way_to_build_an_index_keeps_sets(engine, way):
    """SABOTAGES, 2026-12-29, each alone: (a) ``_lock_and_read_form`` marks
    nothing: ``4 failed, 6 passed`` (sync first write, catch_up of a new index, incremental
    build, a store row made by hand). (b) ``bulk_build`` with ``pair_sets = False`` for
    ``adopt_sets``: ``3 failed, 7 passed`` (bulk build, bulk rebuild, bulk rebuild of rows).
    (c) ``rebuild_index`` without ``adopt_sets``: ``1 failed`` (incremental rebuild of rows)"""
    with Session(engine) as s:
        for index in WAYS[way](s):
            _assert_sets(s, index)
            if way != 'a store row made by hand':
                assert _index_says(s, index) == _want()


def test_a_reader_opened_before_the_first_write_sees_it(engine):
    """It takes the store for one on rows until a statement finds the mark.

    SABOTAGE, 2026-12-29, ``ReachabilityIndex.read_pairs`` never flips its guess: ``1 failed``."""
    with Session(engine) as writer, Session(engine) as reader:
        writer.add(IndexStore(id='x'))
        writer.commit()
        early = ReachabilityIndex(reader, store_id='x')
        ask = ('...', 'user', 'a', 'member', 'group', 'h')
        assert not early.sets_form
        assert not early.check_reachable(*ask)
        reader.rollback()
        idx = ReachabilityIndex(writer, store_id='x')
        idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
        idx.add_edge('member', 'group', 'g', 'member', 'group', 'h')
        writer.commit()
        assert early.check_reachable(*ask)
        assert not early.check_reachable('...', 'user', 'z', 'member', 'group', 'h')
        assert early.sets_form


@pytest.mark.parametrize('marked', [True, False], ids=['marked rows', 'from before sets'])
@pytest.mark.parametrize('sync', [True, False])
def test_a_store_that_holds_rows_keeps_them_until_a_rebuild(engine, marked, sync):
    """Writes on it stay rows, nothing goes into the sets, and every answer is the oracle's; a
    rebuild turns an unmarked one into sets and keeps a marked one on rows.

    SABOTAGES, 2026-12-29, each alone: (a) ``adopt_sets`` marks a store that holds
    nodes: ``2 failed, 2 passed`` (both "from before sets"). (b) ``adopt_sets`` does not stop at
    the rows mark: ``4 failed``"""
    first, rest = TUPLES[:4], TUPLES[4:]
    with Session(engine) as s:
        Store(s, 'x', schema=SCHEMA)
        start_in_rows_form(s, 'x')
        s.commit()
        store = Store(s, 'x', sync=sync, paranoia='full')
        for t in first:
            store.add_tuple(*t)
        store.catch_up()                  # the index holds rows from here on
        if not marked:
            s.execute(update(IndexStore).values(description=''))
            s.commit()
        store = Store(s, 'x', sync=sync, paranoia='full')
        for t in rest:
            store.add_tuple(*t)
        store.remove_tuple(*TUPLES[1])
        store.add_tuple(*TUPLES[1])
        store.catch_up()
        assert _mark(s, 'x') == (ROWS_FORM if marked else '')
        assert _count(s, Edge) > 0
        assert [_count(s, m) for m in SET_TABLES] == [0] * len(SET_TABLES)
        assert _index_says(s, 'x') == _want()
        rebuild_index(s, 'x')
        if marked:
            assert _mark(s, 'x') == ROWS_FORM and _count(s, Edge) > 0
            assert [_count(s, m) for m in SET_TABLES] == [0] * len(SET_TABLES)
            s.rollback()
        else:
            _assert_sets(s, 'x')
        assert _index_says(s, 'x') == _want()


def test_a_rebuild_without_the_set_tables_is_refused_whole(engine):
    """A database never given ``create_all`` for them: the library's own error, and the old
    index of rows is left as it was.

    SABOTAGE, 2026-12-29, ``build._clear_pair_sets`` returns when all four are missing: ``1 failed``."""
    with Session(engine) as s:
        _log(s)
        build_index(s, 'src', index_store_id='x')
        _to_rows(s, 'x')
        rows = _count(s, Edge)
        s.commit()
    with engine.begin() as conn:
        for model in (ReachOut, ReachIn, ReachWhere, ReachFamily):
            conn.exec_driver_sql(f'drop table {model.__tablename__}')
    with Session(engine) as s:
        with pytest.raises(TablesNotCreated, match='zanzibar_reach_in_v2'):
            rebuild_index(s, 'src', index_store_id='x')
        assert _count(s, Edge) == rows and _mark(s, 'x') == ''


def test_the_rows_mark_keeps_an_emptied_store_on_rows(engine):
    """A tests' rows store stays one when its last node goes; an unmarked one takes sets.

    SABOTAGE, 2026-12-29, ``pairform.set_form`` writes ``''`` for rows: ``1 failed``."""
    with Session(engine) as s:
        for name in ('marked', 'bare'):
            Store(s, name, schema=SCHEMA)
            start_in_rows_form(s, name)
            s.commit()
            store = Store(s, name)
            store.add_tuple(*TUPLES[0])
            if name == 'bare':
                s.execute(update(IndexStore).where(IndexStore.id == name).values(description=''))
                s.commit()
            store.remove_tuple(*TUPLES[0])
            assert s.execute(select(Node.id).where(Node.store_id == name)).first() is None
            s.rollback()
            store.add_tuple(*TUPLES[0])
        assert _mark(s, 'marked') == ROWS_FORM and _mark(s, 'bare') == SETS_FORM


def test_a_first_write_rolled_back_leaves_no_mark_and_the_next_one_makes_it(engine):
    """The mark is part of the write's transaction, and of a savepoint of it.

    SABOTAGE, 2026-12-29, ``ReachabilityIndex._lock_store`` keys its memo by the store alone:
    ``1 failed``."""
    with Session(engine) as s:
        s.add(IndexStore(id='x'))
        s.commit()
        idx = ReachabilityIndex(s, store_id='x')
        for undo in ('savepoint', 'transaction'):
            point = s.begin_nested() if undo == 'savepoint' else None
            idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
            assert _mark(s, 'x') == SETS_FORM
            (point or s).rollback()
            assert _mark(s, 'x') == ''
        idx.add_edge('...', 'user', 'b', 'member', 'group', 'g')
        s.commit()
        _assert_sets(s, 'x')
        assert idx.check_reachable('...', 'user', 'b', 'member', 'group', 'g')
        assert not idx.check_reachable('...', 'user', 'a', 'member', 'group', 'g')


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


def test_the_first_write_of_another_store_does_not_spoil_an_open_write_call(engine):
    """One session, two stores: the mark of one is no change of the other's form.

    SABOTAGE, 2026-12-29, ``pairform.form_epoch`` counted for the session, not for the store:
    ``1 failed``."""
    with Session(engine) as s:
        for name in ('open', 'new'):
            s.add(IndexStore(id=name))
        s.commit()
        first = ReachabilityIndex(s, store_id='open')
        first.add_edge('...', 'user', 'a', 'member', 'group', 'g')
        s.commit()
        with first._write_call():
            first.add_edge('...', 'user', 'b', 'member', 'group', 'g')
            ReachabilityIndex(s, store_id='new').add_edge('...', 'user', 'c', 'member',
                                                          'group', 'g')
            first.add_edge('...', 'user', 'd', 'member', 'group', 'g')
        s.commit()
        assert first.check_reachable('...', 'user', 'b', 'member', 'group', 'g')
        for name in ('open', 'new'):
            _assert_sets(s, name)


def test_a_build_told_to_write_rows_marks_them_rows(engine):
    """``bulk_build(pair_sets=False)``, the tests' and tools' way to a rows index, over a row
    already marked sets: rows written under a sets mark would be read by nothing.

    SABOTAGE, 2026-12-29, ``bulk_build`` lets the mark win over ``pair_sets=False``: ``1 failed``."""
    with Session(engine) as s:
        _log(s)
        s.add(IndexStore(id='x', description=SETS_FORM))
        s.commit()
        rules = parse_openfga_schema(SCHEMA)
        bulk_build.bulk_build(s, 'src', 'x', rules, rules.schema_info, pair_sets=False)
        s.commit()
        assert _mark(s, 'x') == ROWS_FORM and _count(s, Edge) > 0


def test_a_second_first_writer_waits_and_finds_the_mark(engine):
    """PostgreSQL: two writers reach an unmarked empty store; the second reads the mark from the
    row it waited for, and writes sets too.

    SABOTAGE, 2026-12-29, ``_lock_and_read_form`` answers from a read made before the lock: ``1 failed`` on PostgreSQL (and the mark
    taken from that read; reading early but using the locked row stays green)."""
    with Session(engine) as s:
        s.add(IndexStore(id='x'))
        s.commit()
    said: list = []

    def second():
        try:
            with Session(engine) as t:
                ReachabilityIndex(t, store_id='x').add_edge('...', 'user', 'b', 'member',
                                                            'group', 'g')
                t.commit()
            said.append('written')
        except Exception as exc:                                    # noqa: BLE001
            said.append(repr(exc))

    with Session(engine) as s:
        idx = ReachabilityIndex(s, store_id='x')
        idx.add_edge('...', 'user', 'a', 'member', 'group', 'g')
        writer = threading.Thread(target=second)
        writer.start()
        writer.join(1.5)
        assert writer.is_alive(), said                  # it waits for the lock
        s.commit()
        writer.join(60)
    assert said == ['written']
    with Session(engine) as s:
        _assert_sets(s, 'x')
        idx = ReachabilityIndex(s, store_id='x')
        for user in 'ab':
            assert idx.check_reachable('...', 'user', user, 'member', 'group', 'g')


if rdbms_dsn() is None and not rdbms_required():
    del test_a_second_first_writer_waits_and_finds_the_mark
