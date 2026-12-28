"""The graph index's pairs as sets (``graphindex/pairsets.py``, TK-364) against a plain
dictionary: after every step all four tables hold exactly what the dictionary says, in both
directions. A removal that reached one table and not the other would be a stale ALLOW.

Rows are cut small (8 objects, 16 subjects, 3 chunks) and batches to 2, so histories cross
every border. Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``.

Planted faults stay in the module (``test_the_comparison_sees_a_planted_fault``,
``test_two_writers_without_the_lock_are_seen``).

Sabotage (2026-12-26), each edit applied to the source alone and the file restored; all red,
first failing line and count of failed tests (SQLite unless said):

    path and direct planes lost on unpack      AssertionError: reach_in
    planes left out on pack                    AssertionError: reach_in
    reach_out never written                    AssertionError: reach_out
    removals never reach reach_out             AssertionError: reach_out
    reach_in never written back                AssertionError: reach_in
    off by one at a chunk border (out, in)     reach_family, reach_in       8, 8
    off by one in the reach_where block        AssertionError: reach_where  9
    empty in / out / family row kept           refused body, empty row      17, 14, 10
    where bit judged before the additions      AssertionError: reach_where  1 (seed 5)
    deaths applied before births               AssertionError: reach_family 7
    where bit never cleared                    AssertionError: reach_where  12
    apply takes no lock, SQLite / PostgreSQL   locked / reach_in            3, 3
    batches ignored (1000 keys)                assert 3 <= 2                1
    apply reads an object's whole side         SEARCH ... (object_id=?)     2
    clear deletes from zanzibar_node           ('DELETE', 'zanzibar_node')  1
    birth / death order not checked            DID NOT RAISE                1, 1 (birth: PG too)
    death checked on the object side only      DID NOT RAISE                1
    '...' read as a leaf / nothing as a leaf   assert not True, reach_where 1, 8
    reach_out / reach_where misfit unchecked   DID NOT RAISE                2, 1
    family rows of every store read            assert [] == [2]             1
    clear takes no lock, SQLite / PostgreSQL   DELETE first / did not wait  2, 2
    keyed read drops a short part / a key      counts differ                2, 3
    keyed delete by the first key only, PG     AssertionError: reach_family 8
    reached skips a chunk that holds nothing   DID NOT RAISE                1
    list count, L count, bitmap length, bit
      string length, deflate tail, offsets,
      sets that do not fit: each unchecked     DID NOT RAISE                1 each
    clear_orphans leaves rows of no node       orphans != {}                1
    clear deletes rows of no node again        assert {} == {(80, 4): ...}  3
    clear does not ask the family rows         reach_in left, orphans       2
    clear deletes by a subquery over nodes     assert {} == {(80, 4): ...}  3
    iter_pairs ordered by the row's object id  a TEMP B-TREE in the plan    1
    store without its row accepted             DID NOT RAISE                1
    cached SQL not keyed by its table          KeyError / damaged body      36
    SQLite probes by row-value IN (core.py)    SEARCH ... (subject_id=?)    1
"""
from __future__ import annotations

import random
import threading
import warnings
from collections import defaultdict
from pathlib import Path

import pytest
from pyroaring import BitMap
from sqlalchemy import event, select
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex import core, pairsets
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.core import MAX_PATH_COUNT
from zanzibar.graphindex.models import (PAIR_TABLE_PREFIX, IndexStore, Node, ReachFamily,
                                        ReachIn, ReachOut, ReachWhere)
from zanzibar.schema import parse_openfga_schema
from zanzibar.graphindex.pairsets import (LAYOUT, InRow, Layout, PairSets,
                                          decode_bits, decode_in, encode_bits, encode_in)

from tests.dbengine import another_engine, shared_engine

SMALL = Layout(out_bits=3, in_bits=4, where_chunks=3)
#: ``None`` stands for a wildcard node: never born, so in no family.
KINDS = [('doc', 'view'), ('doc', 'edit'), ('folder', 'view'), ('doc', 'view.0'), None]
LEAF = frozenset({('doc', 'view.0')})


@pytest.fixture(autouse=True)
def _small_batches(monkeypatch):
    monkeypatch.setattr(pairsets, 'ROWS_PER_BATCH', 2)


@pytest.fixture()
def engine(tmp_path):
    engine = shared_engine(tmp_path, 'pairsets.db')
    with Session(engine) as s:
        s.add(IndexStore(id='a'))
        s.add(IndexStore(id='b'))
        s.commit()
    yield engine
    engine.dispose()


def add_nodes(session, store_id, ids):
    for i in ids:
        session.add(Node(id=i, store_id=store_id, predicate='p', type='t', name=f'n{i}'))
    session.flush()


class Model:
    """What the tables must say: the pairs with their counts, and the live nodes."""

    def __init__(self):
        self.pairs: dict[tuple[int, int], tuple[int, int]] = {}
        self.kinds: dict[int, tuple[str, str] | None] = {}

    def copy(self):
        out = Model()
        out.pairs, out.kinds = dict(self.pairs), dict(self.kinds)
        return out

    def tables(self, store_id, layout):
        in_rows: dict = defaultdict(dict)
        out_rows: dict = defaultdict(int)
        family: dict = defaultdict(int)
        where: dict = defaultdict(int)
        for (s, o), counts in self.pairs.items():
            in_rows[(o, s >> layout.in_bits)][s & (1 << layout.in_bits) - 1] = counts
            chunk = o >> layout.out_bits
            out_rows[(s, chunk)] |= 1 << (o & (1 << layout.out_bits) - 1)
            kind = self.kinds.get(o)
            if kind is not None and kind not in LEAF:
                block, i = divmod(chunk, layout.where_chunks)
                where[(s, *kind, block)] |= 1 << i
        for i, kind in self.kinds.items():
            if kind is not None:
                family[(store_id, i >> layout.out_bits, *kind)] |= (
                    1 << (i & (1 << layout.out_bits) - 1))
        return dict(in_rows), dict(out_rows), dict(family), dict(where)


def stored_tables(session, layout=SMALL):
    """The four tables as plain values, rows of both stores. An empty row fails here."""
    in_rows, out_rows, family, where = {}, {}, {}, {}
    for o, c, body in session.execute(select(ReachIn.object_id, ReachIn.chunk, ReachIn.body)):
        row = decode_in(body, layout)
        assert row.members, f'empty reach_in row {o},{c}'
        assert row.direct <= row.members
        assert all(p <= row.members for p in row.paths)
        assert all(q <= row.direct for q in row.directs)
        in_rows[(o, c)] = {x: row.get(x) for x in row.members}
    for s, c, body in session.execute(
            select(ReachOut.subject_id, ReachOut.chunk, ReachOut.body)):
        out_rows[(s, c)] = decode_bits(body, layout)
        assert out_rows[(s, c)], f'empty reach_out row {s},{c}'
    for store, c, t, p, body in session.execute(select(
            ReachFamily.store_id, ReachFamily.chunk, ReachFamily.type, ReachFamily.predicate,
            ReachFamily.body)):
        family[(store, c, t, p)] = decode_bits(body, layout)
        assert family[(store, c, t, p)], f'empty reach_family row {c},{t},{p}'
    for s, t, p, block, mask in session.execute(select(
            ReachWhere.subject_id, ReachWhere.type, ReachWhere.predicate, ReachWhere.block,
            ReachWhere.chunks)):
        assert mask, f'empty reach_where row {s},{t},{p},{block}'
        where[(s, t, p, block)] = mask
    return in_rows, out_rows, family, where


def assert_tables(session, model, layout, store_id='a'):
    for name, got, want in zip(('reach_in', 'reach_out', 'reach_family', 'reach_where'),
                               stored_tables(session, layout), model.tables(store_id, layout),
                               strict=True):
        assert got == want, name


def assert_reads(sets, model, rng):
    subjects = sorted({s for s, _ in model.pairs} | set(rng.sample(sorted(model.kinds), 3)))
    objects = sorted({o for _, o in model.pairs} | set(rng.sample(sorted(model.kinds), 3)))
    probes = [(rng.choice(subjects), rng.choice(objects)) for _ in range(12)]
    probes += rng.sample(sorted(model.pairs), min(4, len(model.pairs)))
    for p in probes:
        assert sets.has([p]) == (p in model.pairs), p
    few = rng.sample(probes, 3)
    assert sets.has(few) == any(p in model.pairs for p in few)
    assert sets.counts(probes) == {p: model.pairs[p] for p in probes if p in model.pairs}
    for s in rng.sample(subjects, min(4, len(subjects))):
        assert sets.objects_of(s) == sorted(o for x, o in model.pairs if x == s)
        for kind in KINDS[:4]:
            want = [] if kind in LEAF else sorted(
                o for x, o in model.pairs if x == s and model.kinds[o] == kind)
            assert sets.reached(s, *kind) == want, (s, kind)
    for o in rng.sample(objects, min(4, len(objects))):
        want = {s: v for (s, y), v in model.pairs.items() if y == o}
        got = sets.subjects_of(o)
        assert got == want and list(got) == sorted(want)
    assert sorted(sets.iter_pairs()) == sorted((*p, *v) for p, v in model.pairs.items())


def _count(rng):
    return rng.choice((0, 0, 1, 1, 1, 2, 3, 5, 9, 1000, MAX_PATH_COUNT))


def step(rng, model, new_id):
    """One call's worth of changes to ``model``: ``(changes, born, died)``."""
    born, died, changes = [], [], {}
    for _ in range(rng.choice((0, 0, 1, 2, 4)) if len(model.kinds) > 8 else 9):
        i, kind = new_id(), rng.choice(KINDS)
        model.kinds[i] = kind
        if kind is not None:
            born.append((i, *kind))
    live = sorted(model.kinds)
    dying = set(rng.sample(live, rng.choice((0, 0, 0, 1, 2)))) if len(live) > 9 else set()

    def put(pair, direct, paths):
        old = model.pairs.get(pair, (0, 0))
        changes[pair] = (direct - old[0], paths - old[1])
        if paths:
            model.pairs[pair] = (direct, paths)
        else:
            model.pairs.pop(pair, None)

    for _ in range(rng.choice((1, 3, 8, 30))):
        if model.pairs and rng.random() < 0.45:
            pair = rng.choice(sorted(model.pairs))
        else:
            pair = (rng.choice(live), rng.choice(live))
        if pair in changes:
            continue
        paths = 0 if rng.random() < 0.4 else max(1, _count(rng))
        put(pair, min(_count(rng), paths), paths)
    for pair in sorted(model.pairs):
        if dying.intersection(pair):
            old = model.pairs.pop(pair)
            made = changes.get(pair, (0, 0))
            changes[pair] = (made[0] - old[0], made[1] - old[1])
    for i in dying:
        kind = model.kinds.pop(i)
        if kind is not None:
            died.append((i, *kind))
    return changes, born, died


def flips_of(before, after):
    return {p: 1 if p in after.pairs else -1
            for p in set(before.pairs) ^ set(after.pairs)}


def id_source(rng, session, store_id='a'):
    """Ascending ids with gaps, from just under a chunk border and, late, past 2**30
    (``zanzibar_node.id`` is 32-bit on PostgreSQL; wider ids have a test of their own)."""
    last = [rng.choice((1, 5))]

    def new_id():
        last[0] += rng.choice((1, 1, 1, 2, 5, 17))
        if rng.random() < 0.01 and last[0] < 1 << 30:
            last[0] += 1 << 30
        add_nodes(session, store_id, [last[0]])
        return last[0]
    return new_id


@pytest.mark.parametrize('seed', range(6))
def test_random_histories_match_a_dictionary(engine, seed):
    history(engine, seed, steps=70)


def history(engine, seed, steps):
    rng = random.Random(seed)
    model = Model()
    with Session(engine) as session:
        sets = PairSets(session, 'a', _test_layout=SMALL)
        new_id = id_source(rng, session)
        for n in range(steps):
            before = model.copy()
            changes, born, died = step(rng, model, new_id)
            flips = sets.apply(changes, born, died)
            assert flips == flips_of(before, model), n
            assert_tables(session, model, SMALL)
            if n % 7 == 0:
                assert_reads(sets, model, rng)
            if n % 10 == 9:
                session.commit()
        # Everything removed leaves nothing.
        sets.apply({p: (-d, -q) for p, (d, q) in model.pairs.items()},
                   died=[(i, *k) for i, k in model.kinds.items() if k is not None])
        assert stored_tables(session) == ({}, {}, {}, {})
        session.commit()


def test_default_layout_across_its_borders(engine):
    """Ids on both sides of 4,096, 65,536 and 60 chunks, and a row of thousands."""
    border = 60 * 4096
    ids = [1, 4095, 4096, 4097, 65535, 65536, 65537, border - 1, border, border + 1,
           (1 << 30) + 3]
    model = Model()
    with Session(engine) as session:
        many = list(range(10_000, 12_000))
        add_nodes(session, 'a', ids + many)
        sets = PairSets(session, 'a')
        for i in ids:
            model.kinds[i] = ('doc', 'view')
        for i in many:
            model.kinds[i] = ('doc', 'edit')
        born = [(i, *k) for i, k in model.kinds.items()]
        changes = {(s, o): (1, 2) for s in ids for o in ids if s != o}
        changes |= {(m, 1): (0, 1) for m in many} | {(1, m): (1, 1) for m in many[::3]}
        model.pairs = dict(changes)
        sets.apply(changes, born)
        assert_tables(session, model, LAYOUT)
        assert_reads(sets, model, random.Random(1))
        assert sets.reached(1, 'doc', 'view') == ids[1:]
        assert sets.reached(1, 'doc', 'edit') == many[::3]
        gone = {p: (-d, -q) for p, (d, q) in model.pairs.items()
                if 4096 in p or p[0] % 2 == 0}
        for p in gone:
            del model.pairs[p]
        sets.apply(gone)
        assert_tables(session, model, LAYOUT)
        session.commit()


def test_ids_wider_than_32_bits(engine):
    """The new tables' keys hold ids that ``zanzibar_node`` cannot yet."""
    s, o = (1 << 62) + 5, (1 << 61) + 70_000
    with Session(engine) as session:
        sets = PairSets(session, 'a')
        sets.apply({(s, o): (1, 3), (o, s): (0, 1)}, born=[(o, 'doc', 'view')])
        assert sets.has([(s, o)]) and not sets.has([(s, o + 1)])
        assert sets.counts([(s, o)]) == {(s, o): (1, 3)}
        assert sets.objects_of(s) == [o] and sets.subjects_of(o) == {s: (1, 3)}
        assert sets.reached(s, 'doc', 'view') == [o]
        sets.apply({(s, o): (-1, -3), (o, s): (0, -1)}, died=[(o, 'doc', 'view')])
        assert stored_tables(session, LAYOUT) == ({}, {}, {}, {})


def test_a_removal_reaches_both_directions(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1), (1, 3): (0, 1)}, [(2, 'doc', 'view'), (3, 'doc', 'view')])
        assert sets.apply({(1, 2): (-1, -1)}) == {(1, 2): -1}
        assert not sets.has([(1, 2)]) and sets.has([(1, 3)])
        assert sets.objects_of(1) == [3] and sets.subjects_of(2) == {}
        assert sets.reached(1, 'doc', 'view') == [3]


def test_changes_that_do_not_fit_are_refused(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        born = [(2, 'doc', 'view'), (3, 'doc', 'view')]
        sets.apply({(1, 2): (1, 2)}, born)
        session.commit()
        for changes, born_again, died in (
                ({(1, 1): (0, -1)}, (), ()),                   # removes what is not there
                ({(1, 2): (0, -3)}, (), ()),                   # path count below zero
                ({(1, 2): (2, 0)}, (), ()),                    # more direct than paths
                ({(1, 2): (-2, -1)}, (), ()),                  # direct count below zero
                ({(1, 2): (0, MAX_PATH_COUNT - 1)}, (), ()),   # past the path count bound
                ({}, born[1:], ()),                            # born twice (no pair on it)
                ({}, (), [(4, 'doc', 'view')])):               # died, never born
            with pytest.raises(InvariantViolation):
                sets.apply(changes, born_again, died)
            session.rollback()
        sets.apply({(1, 2): (0, MAX_PATH_COUNT - 2)})
        assert sets.counts([(1, 2)]) == {(1, 2): (1, MAX_PATH_COUNT)}
        session.rollback()
        # A net change of nothing writes nothing, and makes no row for an absent pair.
        assert sets.apply({(1, 2): (0, 0), (2, 1): (0, 0)}) == {}
        model = Model()
        model.pairs = {(1, 2): (1, 2)}
        model.kinds = {2: ('doc', 'view'), 3: ('doc', 'view')}
        assert_tables(session, model, SMALL)


def test_a_node_born_and_dead_in_one_call(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({}, born=[(2, 'doc', 'view')], died=[(2, 'doc', 'view')])
        assert stored_tables(session) == ({}, {}, {}, {})


def test_savepoint_rollback_restores_every_table(engine):
    rng = random.Random(11)
    model = Model()
    with Session(engine) as session:
        sets = PairSets(session, 'a', _test_layout=SMALL)
        new_id = id_source(rng, session)
        for n in range(30):
            changes, born, died = step(rng, model, new_id)
            sets.apply(changes, born, died)
            savepoint = session.begin_nested()
            tried = model.copy()
            # The nodes this attempt makes are undone with it; their ids are drawn again by
            # nobody, so the source only moves on.
            changes, born, died = step(rng, tried, new_id)
            sets.apply(changes, born, died)
            assert_tables(session, tried, SMALL)
            if n % 3:
                savepoint.rollback()
                assert_tables(session, model, SMALL)
            else:
                savepoint.commit()
                model = tried
        session.commit()
    with Session(engine) as session:
        assert_tables(session, model, SMALL)


def test_clear_takes_one_store_only(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        add_nodes(session, 'b', [3, 4])
        for store, s, o in (('a', 1, 2), ('b', 3, 4)):
            PairSets(session, store, _test_layout=SMALL).apply({(s, o): (1, 1)}, [(o, 'doc', 'view')])
        PairSets(session, 'a', _test_layout=SMALL).clear()
        other = Model()
        other.pairs, other.kinds = {(3, 4): (1, 1)}, {4: ('doc', 'view')}
        assert_tables(session, other, SMALL, 'b')
        assert list(PairSets(session, 'a', _test_layout=SMALL).iter_pairs()) == []
        assert list(PairSets(session, 'b', _test_layout=SMALL).iter_pairs()) == [(3, 4, 1, 1)]


def test_clear_leaves_pairs_whose_nodes_are_not_there_yet(engine):
    """A store may have pairs before its node rows (a writer in one transaction, in any order):
    ``clear`` of another store knows nothing of them and leaves them."""
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        PairSets(session, 'a', _test_layout=SMALL).apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        PairSets(session, 'b', _test_layout=SMALL).apply({(70, 80): (1, 2)},
                                                         [(80, 'doc', 'view')])
        PairSets(session, 'a', _test_layout=SMALL).clear()
        other = Model()
        other.pairs, other.kinds = {(70, 80): (1, 2)}, {80: ('doc', 'view')}
        assert_tables(session, other, SMALL, 'b')


def test_clear_finds_a_node_that_went_without_its_pairs(engine):
    """A node row deleted while its pairs stayed is still named by the store's family rows."""
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        session.delete(session.get(Node, 2))
        session.flush()
        sets.clear()
        assert stored_tables(session) == ({}, {}, {}, {})


def test_clear_reads_no_row_of_another_store(engine, monkeypatch):
    """The plan of every statement of ``clear`` on a pair table looks up the store's own ids:
    none reads a table from end to end, beside a store many times larger."""
    monkeypatch.setattr(pairsets, 'IDS_PER_DELETE', 4)
    with Session(engine) as session:
        add_nodes(session, 'a', range(1, 11))
        add_nodes(session, 'b', range(100, 140))
        PairSets(session, 'a', _test_layout=SMALL).apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        session.commit()
    big = [(s, c) for s in range(100, 140) for c in range(500)]
    with engine.begin() as conn:
        conn.execute(ReachOut.__table__.insert(),
                     [dict(subject_id=s, chunk=c, body=encode_bits(1, SMALL)) for s, c in big])
        conn.execute(ReachIn.__table__.insert(),
                     [dict(object_id=s, chunk=c, body=b'x') for s, c in big])
        conn.execute(ReachWhere.__table__.insert(),
                     [dict(subject_id=s, type='doc', predicate='view', block=c, chunks=1)
                      for s, c in big])
        conn.execute(ReachFamily.__table__.insert(),
                     [dict(store_id='b', chunk=c, type='doc', predicate='view',
                           body=encode_bits(1, SMALL)) for c in range(20_000)])
    if engine.dialect.name != 'sqlite':
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
            conn.exec_driver_sql('analyze')
    seen = []

    def watch(conn, cursor, statement, parameters, context, executemany):
        if PAIR_TABLE_PREFIX in statement:
            seen.append((statement, parameters))

    with Session(engine) as session:
        event.listen(engine, 'before_cursor_execute', watch)
        try:
            PairSets(session, 'a', _test_layout=SMALL).clear()
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
        explain = 'explain query plan ' if engine.dialect.name == 'sqlite' else 'explain '
        deletes = 0
        for statement, parameters in seen:
            plan = '\n'.join(str(row[-1]) for row in session.connection().exec_driver_sql(
                explain + statement, parameters))
            deletes += statement.lower().startswith('delete')
            assert f'Seq Scan on {PAIR_TABLE_PREFIX}' not in plan, (statement, plan)
            assert f'SCAN {PAIR_TABLE_PREFIX}' not in plan, (statement, plan)
        assert deletes >= 10, deletes     # three tables for each batch of ids, and the family


def test_only_the_pair_tables_are_written(engine):
    """``apply`` and ``clear`` leave every other table alone, so the form beside this one can
    still be rolled back to. SQLite's lock is an UPDATE of the store row that changes nothing."""
    written = set()

    def watch(conn, cursor, statement, *rest):
        words = statement.split()
        verb = words[0].upper()
        if verb in ('INSERT', 'UPDATE', 'DELETE', 'ALTER', 'DROP'):
            written.add((verb, words[1] if verb == 'UPDATE' else words[2]))

    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        session.commit()
        event.listen(engine, 'before_cursor_execute', watch)
        try:
            sets = PairSets(session, 'a', _test_layout=SMALL)
            sets.apply({(1, 2): (1, 1)}, born=[(2, 'doc', 'view')])
            sets.apply({(1, 2): (-1, -1)}, died=[(2, 'doc', 'view')])
            sets.clear()
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
    written.discard(('UPDATE', 'zanzibar_store_v2'))
    # ``clear`` also takes the sets over the residues (TK-382): they are of the set form too.
    assert {table for _, table in written} == {
        PAIR_TABLE_PREFIX + n + '_v2' for n in ('out', 'in', 'family', 'where')} | {
        'zanzibar_residue_by_subject_v2', 'zanzibar_residue_star_v2'}, written


def test_reads_search_by_the_whole_key_with_statistics(tmp_path):
    """SQLite with ``ANALYZE`` run and few rows for each subject on average, then one subject
    with many: every probe must still name the chunk, or a check reads all of its rows.
    SQLite only (a plan of its planner), so it takes its own file on every leg."""
    engine = create_engine(f'sqlite:///{tmp_path / "plan.db"}')
    SQLModel.metadata.create_all(engine)
    asked = []

    def watch(conn, cursor, statement, parameters, *rest):
        if statement.lstrip().lower().startswith('select') and 'zanzibar_reach' in statement:
            asked.append((statement, parameters))

    with Session(engine) as session:
        session.add(IndexStore(id='a'))
        add_nodes(session, 'a', [*range(1, 3002), 5000])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        ids = list(range(1, 3001))
        sets.apply({(s, s + 1): (1, 1) for s in ids} | {(5000, o): (1, 1) for o in ids},
                   born=[(o, 'doc', 'view') for o in range(1, 3002)])
        session.connection().exec_driver_sql('ANALYZE')
        event.listen(engine, 'before_cursor_execute', watch)
        try:
            sets.has([(5000, 9), (5000, 99)])
            sets.counts([(5000, 9), (7, 8)])
            assert sets.reached(5000, 'doc', 'view')[:2] == [1, 2]
            assert len(list(sets.iter_pairs())) == 6000
            sets.apply({(5000, 9): (-1, -1), (7, 9): (1, 1)})
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
        # ``iter_pairs`` streams: the walk of the nodes gives its order, nothing is sorted.
        streamed = [(t, p) for t, p in asked if 'JOIN zanzibar_node_v2' in t]
        assert len(streamed) == 1, asked
        plan = [row[-1] for row in session.connection().exec_driver_sql(
            'EXPLAIN QUERY PLAN ' + streamed[0][0], streamed[0][1])]
        assert not any('TEMP B-TREE' in row for row in plan), plan
        asked.remove(streamed[0])
        steps = [row[-1] for statement, parameters in asked for row in
                 session.connection().exec_driver_sql('EXPLAIN QUERY PLAN ' + statement,
                                                      parameters)]
        searches = [s for s in steps if s.startswith(('SEARCH', 'SCAN zanzibar'))]
        for s in searches:
            assert s.startswith('SEARCH'), s
            last = {'zanzibar_reach_out_v2': 'chunk=?', 'zanzibar_reach_in_v2': 'chunk=?',
                    'zanzibar_reach_where_v2': 'block=?', 'zanzibar_reach_family_v2': 'chunk=?',
                    'w': 'predicate=?'}                 # ``reached``: the whole relation
            assert last[s.split()[1]] in s, s
        assert len(searches) >= 6, steps
    engine.dispose()


def test_apply_never_reads_a_whole_side(engine, monkeypatch):
    """One changed pair of a subject with many rows and an object with many rows: what comes
    back from the database is a handful of rows, and no read goes round the keyed ones."""
    with Session(engine) as session:
        ids = list(range(1, 401))
        add_nodes(session, 'a', ids)
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, o): (1, 1) for o in ids[1:]} | {(s, 400): (1, 1) for s in ids[1:-1]},
                   [(i, 'doc', 'view') for i in ids])
        keys_asked, rows_back, selects = [], [], []
        real_rows, real_family = core.rows_by_key, PairSets._family_rows

        def rows(session_, columns, key, keys, *where):
            got = real_rows(session_, columns, key, keys, *where)
            keys_asked.append(len(keys))
            rows_back.append(len(got))
            return got

        def family(self, chunks):
            got = real_family(self, chunks)
            rows_back.append(len(got))
            return got

        monkeypatch.setattr(core, 'rows_by_key', rows)
        monkeypatch.setattr(PairSets, '_family_rows', family)

        def watch(conn, cursor, statement, *rest):
            if statement.lstrip().upper().startswith('SELECT') and 'zanzibar_reach' in statement:
                selects.append(statement)

        event.listen(engine, 'before_cursor_execute', watch)
        try:
            sets.apply({(1, 400): (-1, -1), (200, 3): (1, 1), (300, 5): (1, 1)})
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
        assert max(keys_asked) <= pairsets.ROWS_PER_BATCH
        assert sum(rows_back) <= 8, rows_back
        assert len(selects) == len(rows_back), selects


@pytest.mark.parametrize('first', ['removes', 'adds'])
def test_two_writers_on_one_row(engine, first):
    """One removes a pair, the other adds its neighbour in the same rows. The second waits
    for the first to commit, so neither change is lost: a lost removal is a stale ALLOW."""
    two_writers(engine, first)


def two_writers(engine, first):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3, 4])
        born = [(i, 'doc', 'view') for i in (3, 4)]
        PairSets(session, 'a', _test_layout=SMALL).apply({(1, 3): (1, 1)}, born)
        session.commit()
    removal, addition = {(1, 3): (-1, -1)}, {(1, 4): (1, 1), (2, 3): (1, 1)}
    one, two = (removal, addition) if first == 'removes' else (addition, removal)
    other = another_engine(engine)
    failures: list[BaseException] = []

    def second():
        try:
            with Session(other) as session:
                PairSets(session, 'a', _test_layout=SMALL).apply(two)
                session.commit()
        except BaseException as exc:      # reported by the main thread
            failures.append(exc)

    try:
        with Session(engine) as session:
            PairSets(session, 'a', _test_layout=SMALL).apply(one)
            thread = threading.Thread(target=second)
            thread.start()
            thread.join(1.0)
            waited = thread.is_alive()
            session.commit()
        thread.join(60)
        assert not thread.is_alive() and not failures, failures
        assert waited, 'the second writer did not wait for the first'
        model = Model()
        model.pairs = {(1, 4): (1, 1), (2, 3): (1, 1)}
        model.kinds = {3: ('doc', 'view'), 4: ('doc', 'view')}
        with Session(engine) as session:
            assert_tables(session, model, SMALL)
    finally:
        other.dispose()


def _no_removals_from_reach_out(monkeypatch):
    real = PairSets._apply_out
    monkeypatch.setattr(PairSets, '_apply_out',
                        lambda self, add, cut, born: real(self, add, {}, born))


def _counts_lost_on_repack(monkeypatch):
    real = pairsets.decode_in
    monkeypatch.setattr(pairsets, 'decode_in',
                        lambda body, layout: InRow(real(body, layout).members,
                                                   real(body, layout).direct))


def _empty_rows_kept(monkeypatch):
    monkeypatch.setattr(core, 'delete_by_key', lambda *args: None)


def _off_by_one_at_a_chunk_border(monkeypatch):
    monkeypatch.setattr(PairSets, '_split_out', lambda self, i: (
        (i + 1) >> self.layout.out_bits, i & (1 << self.layout.out_bits) - 1))


@pytest.mark.parametrize('fault', [_no_removals_from_reach_out, _counts_lost_on_repack,
                                   _empty_rows_kept, _off_by_one_at_a_chunk_border])
def test_the_comparison_sees_a_planted_fault(engine, monkeypatch, fault):
    """The instrument of the history test: each of these must turn it red."""
    fault(monkeypatch)
    with pytest.raises(AssertionError):
        history(engine, 0, steps=40)


@pytest.mark.parametrize('first', ['removes', 'adds'])
def test_two_writers_without_the_lock_are_seen(engine, monkeypatch, first):
    """With no lock the second writer does not wait: on PostgreSQL it writes over the first
    one's row, on SQLite it is refused."""
    monkeypatch.setattr(PairSets, 'lock', lambda self: None)
    with pytest.raises((AssertionError, OperationalError)):
        two_writers(engine, first)


@pytest.mark.parametrize('layout', [SMALL, LAYOUT, Layout(out_bits=16)])
def test_sets_of_every_shape_come_back(layout):
    rng = random.Random(3)
    size = 1 << layout.out_bits
    masks = [1, 1 << size - 1, (1 << size) - 1]
    for n in (1, 6, 7, 40, 199, 201, size // 2, size - 1):
        picked = rng.sample(range(size), min(n, size))
        masks.append(sum(1 << i for i in picked))
        masks.append((1 << min(n, size)) - 1)
    for mask in masks:
        assert decode_bits(encode_bits(mask, layout), layout) == mask


def test_rows_of_every_shape_come_back():
    rng = random.Random(4)
    for trial in range(300):
        size = rng.choice((1, 3, 8, 9, 200, 254, 255, 300, 5000, 65536))
        if trial % 7 == 0:
            members = range(size)
        else:
            members = sorted(rng.sample(range(65536), size))
        row, want = InRow(), {}
        kind = rng.choice(('none', 'all', 'some'))
        for x in members:
            paths = rng.choice((1, 1, 1, 2, 3, MAX_PATH_COUNT)) if size < 2000 else 1
            direct = 0 if kind == 'none' or kind == 'some' and rng.random() < 0.5 \
                else rng.choice((1, 1, paths))
            row.put(x, direct, paths)
            want[x] = (direct, paths)
        back = decode_in(encode_in(row))
        assert {x: back.get(x) for x in back.members} == want
        for x in list(want)[::2]:
            back.put(x, 0, 0)
            del want[x]
        if not want:                               # an empty row is deleted, never stored
            continue
        again = decode_in(encode_in(back))
        assert {x: again.get(x) for x in again.members} == want
        assert again.get(next(i for i in range(70000) if i not in want)) == (0, 0)


def test_an_unusable_layout_is_refused():
    for bad in (dict(out_bits=17), dict(in_bits=0), dict(where_chunks=64)):
        with pytest.raises(ValueError):
            Layout(**bad)


# ---- misuse and damage ------------------------------------------------------------------

def test_births_and_deaths_out_of_order_are_refused(engine):
    """A birth after a pair into the node would leave ``reach_where`` without its bit, a death
    before the last pair would leave pairs of a dead node: both raise."""
    born = [(2, 'doc', 'view')]
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3])
        session.commit()
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1)})
        with pytest.raises(InvariantViolation, match='born after'):
            sets.apply({}, born)
        session.rollback()
        for pair in ((1, 2), (2, 3)):                      # a pair into it, a pair from it
            sets.apply({pair: (1, 1)}, born)
            with pytest.raises(InvariantViolation, match='pair left'):
                sets.apply({}, died=born)
            session.rollback()
        # In one call: born with its first pair, dead with its last.
        sets.apply({(1, 2): (1, 1), (2, 3): (1, 1)}, born)
        sets.apply({(1, 2): (-1, -1), (2, 3): (-1, -1)}, died=born)
        assert stored_tables(session) == ({}, {}, {}, {})


@pytest.mark.parametrize('damage, changes', [
    ('delete from zanzibar_reach_out_v2', {(1, 2): (-1, -1)}),      # a removal finds no bit
    ('delete from zanzibar_reach_in_v2', {(1, 2): (1, 1)}),         # an addition finds its bit
    ('delete from zanzibar_reach_where_v2', {(1, 2): (-1, -1), (1, 3): (-1, -1)}),
    ('delete from zanzibar_reach_in_v2', {(1, 2): (-1, -1)}),
], ids=['out-lost', 'in-lost', 'where-lost', 'in-lost-removal'])
def test_a_change_on_disagreeing_tables_raises(engine, damage, changes):
    """One table damaged behind ``apply``'s back: the next change there refuses, rather than
    leave a bit that ``has`` would answer from."""
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1), (1, 3): (1, 1)}, [(2, 'doc', 'view'), (3, 'doc', 'view')])
        session.connection().exec_driver_sql(damage)
        with pytest.raises(InvariantViolation):
            sets.apply(changes)


def test_reached_refuses_a_chunk_that_holds_nothing(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        session.connection().exec_driver_sql('delete from zanzibar_reach_family_v2')
        with pytest.raises(InvariantViolation, match='holds nothing'):
            sets.reached(1, 'doc', 'view')


def test_another_store_in_the_same_chunk_changes_nothing(engine):
    """The families of two stores share a chunk and a relation: each keeps its own bits."""
    with Session(engine) as session:
        add_nodes(session, 'a', [2])
        add_nodes(session, 'b', [3])
        add_nodes(session, 'a', [4])
        add_nodes(session, 'b', [5])
        a = PairSets(session, 'a', _test_layout=SMALL)
        b = PairSets(session, 'b', _test_layout=SMALL)
        a.apply({}, [(2, 'doc', 'view')])
        b.apply({}, [(3, 'doc', 'view')])
        a.apply({(4, 2): (1, 1)}, [(4, 'user', '...')])
        b.apply({(5, 3): (1, 1)}, [(5, 'user', '...')])
        assert a.reached(4, 'doc', 'view') == [2]
        assert b.reached(5, 'doc', 'view') == [3]


def test_clear_locks_before_it_deletes(engine):
    """``clear`` waits for a writer that holds the store's lock, and its first statement takes
    that lock (on SQLite any write would wait, so the order is what tells there)."""
    statements: list[str] = []
    other = another_engine(engine)
    event.listen(other, 'before_cursor_execute',
                 lambda conn, cursor, statement, *rest: statements.append(statement))
    failures: list[BaseException] = []

    def second():
        try:
            with Session(other) as session:
                PairSets(session, 'a', _test_layout=SMALL).clear()
                session.commit()
        except BaseException as exc:
            failures.append(exc)

    try:
        with Session(engine) as session:
            PairSets(session, 'a', _test_layout=SMALL).lock()
            thread = threading.Thread(target=second)
            thread.start()
            thread.join(1.0)
            waited = thread.is_alive()
            session.commit()
        thread.join(60)
        assert not thread.is_alive() and not failures, failures
        assert waited, 'clear did not wait for the writer'
        first = next(s for s in statements
                     if s.split()[0].upper() in ('SELECT', 'UPDATE', 'DELETE')
                     and 'zanzibar_' in s)
        assert 'zanzibar_store_v2' in first, first
    finally:
        other.dispose()


@pytest.mark.parametrize('n', [449, 451, 901, 1500])
def test_reads_of_more_keys_than_a_statement_holds(engine, n):
    with Session(engine) as session:
        ids = list(range(1, n + 1))
        add_nodes(session, 'a', [*ids, 5000])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(5000, o): (1, 1) for o in ids})
        probes = [(5000, o) for o in ids]
        assert sets.counts(probes) == {p: (1, 1) for p in probes}
        assert all(sets.has([p]) for p in probes[-3:])
        # ``apply`` in one batch of all of them: the keyed read, update and delete.
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(pairsets, 'ROWS_PER_BATCH', 10_000)
            sets.apply({p: (0, 1) for p in probes})
            assert sets.counts(probes) == {p: (1, 2) for p in probes}
            sets.apply({p: (-1, -2) for p in probes})
        assert stored_tables(session) == ({}, {}, {}, {})


def test_a_store_without_its_row_is_refused(engine):
    """There is nothing to lock, so two writers would not wait for each other."""
    with Session(engine) as session:
        sets = PairSets(session, 'nobody')
        for call in (sets.lock, sets.clear, lambda: sets.apply({(1, 2): (1, 1)})):
            with pytest.raises(InvariantViolation, match='no store'):
                call()
            session.rollback()


def test_rows_of_no_node_are_listed_and_cleared(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        add_nodes(session, 'b', [3, 4])
        a = PairSets(session, 'a', _test_layout=SMALL)
        a.apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        PairSets(session, 'b', _test_layout=SMALL).apply({(3, 4): (1, 1)},
                                                         [(4, 'doc', 'view')])
        assert a.orphans() == {}
        # Ids that are no node: what a node deleted without its pairs would leave.
        a.apply({(50, 60): (1, 1)}, [(60, 'doc', 'view')])
        assert list(a.iter_pairs()) == [(1, 2, 1, 1)]
        assert a.orphans() == {'zanzibar_reach_out_v2': [50], 'zanzibar_reach_in_v2': [60],
                               'zanzibar_reach_where_v2': [50]}
        # ``clear`` finds what its family rows name (60), not what nothing says is its own (50).
        a.clear()
        assert a.orphans() == {'zanzibar_reach_out_v2': [50], 'zanzibar_reach_where_v2': [50]}
        a.clear_orphans()
        assert a.orphans() == {}
        other = Model()
        other.pairs, other.kinds = {(3, 4): (1, 1)}, {4: ('doc', 'view')}
        assert_tables(session, other, SMALL, 'b')


def _bodies():
    """Bodies of every kind and shape, with the decoder that reads them."""
    rng = random.Random(8)
    for n in (1, 3, 6, 40, 300, 2000, 4095):
        mask = sum(1 << i for i in rng.sample(range(4096), n))
        yield f'bits-{n}', encode_bits(mask), decode_bits
    yield 'bits-full', encode_bits((1 << 4096) - 1), decode_bits
    for n in (1, 4, 9, 300, 3000):
        row = InRow()
        for x in rng.sample(range(65536), n):
            paths = rng.choice((1, 1, 2, 5))
            row.put(x, rng.choice((0, 1, paths)), paths)
        yield f'row-{n}', encode_in(row), decode_in
    run = InRow(BitMap(range(100, 900)))
    yield 'row-run', encode_in(run), decode_in
    # Members alone: no other set would notice a member cut off or added.
    yield 'row-plain', encode_in(InRow(BitMap([3, 7, 9]))), decode_in


def test_a_cut_or_lengthened_body_raises():
    kinds = set()
    for _name, body, decode in _bodies():
        decode(body)
        if decode is decode_bits:
            kinds.add(body[:1])
        cuts = range(len(body)) if len(body) < 200 else [
            *range(8), *range(8, len(body), len(body) // 60), len(body) - 2, len(body) - 1]
        for n in cuts:
            with pytest.raises(InvariantViolation):
                decode(body[:n])
        for tail in (b'\x00', b'\x00\x00', b'\x09\x00', b'\xff\xff'):
            with pytest.raises(InvariantViolation):
                decode(body + tail)
    assert kinds == {b'L', b'Z', b'B'}


def test_a_body_that_does_not_fit_its_layout_or_itself_raises():
    wrong = [
        (decode_bits, encode_bits(1 << 4096 - 1), SMALL),          # past the chunk
        (decode_bits, b'L\x02\x05\x00\x05\x00', LAYOUT),           # a member twice
        (decode_bits, b'Qx', LAYOUT),
        (decode_in, encode_in(InRow(BitMap([1, 40]))), SMALL),     # past the chunk
        (decode_in, encode_in(InRow(BitMap([1]), BitMap([1, 2]))), LAYOUT),
        (decode_in, encode_in(InRow(BitMap([1]), BitMap(), [BitMap([9])])), LAYOUT),
        (decode_in, encode_in(InRow(BitMap([1, 2]), BitMap([1]), [], [BitMap([2])])), LAYOUT),
        (decode_in, encode_in(InRow()), LAYOUT),                   # holds nobody
    ]
    for decode, body, layout in wrong:
        with pytest.raises(InvariantViolation):
            decode(body, layout)


def test_reached_is_one_statement(engine):
    """Two statements could name a state that never was (READ COMMITTED)."""
    seen: list[str] = []
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', _test_layout=SMALL)
        sets.apply({(1, 2): (1, 1)}, [(2, 'doc', 'view')])
        event.listen(engine, 'before_cursor_execute',
                     lambda conn, cursor, statement, *rest: seen.append(statement))
        assert sets.reached(1, 'doc', 'view') == [2]
        assert len(seen) == 1, seen


def test_every_leaf_relation_of_a_compiled_schema_reads_as_a_leaf():
    """``reach_where`` leaves leaves out by their name alone."""
    leaves = 0
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        for path in sorted((Path(__file__).parent / 'fga_schemas').glob('*.fga')):
            try:
                info = parse_openfga_schema(path.read_text()).schema_info
            except ValueError:
                continue
            for _, predicate in info.leaf_families:
                assert pairsets._is_leaf(predicate), (path.name, predicate)
                leaves += 1
    assert leaves > 5, leaves
    assert not pairsets._is_leaf('...') and not pairsets._is_leaf('view')


def test_no_code_of_the_library_gives_a_test_layout():
    """A store written under one layout and read under another names objects never linked."""
    src = Path(pairsets.__file__).parents[1]
    users = [p.relative_to(src).as_posix() for p in src.rglob('*.py')
             if '_test_layout=' in p.read_text(encoding='utf-8')]
    assert users == ['graphindex/pairsets.py'], users
