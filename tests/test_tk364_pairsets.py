"""The graph index's pairs as sets (``graphindex/pairsets.py``, TK-364) against a plain
dictionary: after every step all four tables hold exactly what the dictionary says, in both
directions. A removal that reached one table and not the other would be a stale ALLOW.

Rows are cut small (8 objects, 16 subjects, 3 chunks) and batches to 2, so histories cross
every border. Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``.

Planted faults stay in the module (``test_the_comparison_sees_a_planted_fault``,
``test_two_writers_without_the_lock_are_seen``).

Sabotage (2026-12-26), each edit applied to the source alone, the file restored by sha256; all
red, first failing line and count of failed tests (SQLite unless said):

    path and direct planes lost on unpack      AssertionError: reach_in      11
    planes left out on pack                    AssertionError: reach_in      11
    reach_out never written                    AssertionError: reach_out     14
    removals never reach reach_out             AssertionError: reach_out     12 (PostgreSQL too)
    reach_in never written back                AssertionError: reach_in      17
    off by one at a reach_out chunk border     AssertionError: reach_family   8
    off by one at a reach_in chunk border      AssertionError: reach_in       8
    off by one in the reach_where block        AssertionError: reach_where    9
    empty reach_in row kept                    empty reach_in row 68,0        9 (PostgreSQL too)
    empty reach_out row kept                   empty reach_out row 16,0       9
    empty reach_family row kept                empty reach_family row 7,...   9
    where bit judged before the additions      AssertionError: reach_where    1 (seed 5)
    deaths applied before births               AssertionError: reach_family   7
    where bit never cleared                    AssertionError: reach_where   10
    apply takes no lock, SQLite                OperationalError: locked       2 (two writers)
    apply takes no lock, PostgreSQL            AssertionError: reach_in       2 (two writers)
    batches ignored (1000 keys)                assert 3 <= 2                  1
    apply reads an object's whole side         SELECT ... reach_in            2
    clear deletes from zanzibar_node           ('DELETE', 'zanzibar_node')    1
    SQLite probes by row-value IN (core.py)    SEARCH ... (subject_id=?)      1
"""
from __future__ import annotations

import random
import threading
from collections import defaultdict

import pytest
from sqlalchemy import event, inspect, select
from sqlalchemy.exc import OperationalError
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex import pairsets
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.core import MAX_PATH_COUNT
from zanzibar.graphindex.models import (PAIR_TABLE_PREFIX, IndexStore, Node, ReachFamily,
                                        ReachIn, ReachOut, ReachWhere, Residue)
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


def stored_tables(session):
    """The four tables as plain values, rows of both stores. An empty row fails here."""
    in_rows, out_rows, family, where = {}, {}, {}, {}
    for o, c, body in session.execute(select(ReachIn.object_id, ReachIn.chunk, ReachIn.body)):
        row = decode_in(body)
        assert row.members, f'empty reach_in row {o},{c}'
        assert row.direct <= row.members
        assert all(p <= row.members for p in row.paths)
        assert all(q <= row.direct for q in row.directs)
        in_rows[(o, c)] = {x: row.get(x) for x in row.members}
    for s, c, body in session.execute(
            select(ReachOut.subject_id, ReachOut.chunk, ReachOut.body)):
        out_rows[(s, c)] = decode_bits(body)
        assert out_rows[(s, c)], f'empty reach_out row {s},{c}'
    for store, c, t, p, body in session.execute(select(
            ReachFamily.store_id, ReachFamily.chunk, ReachFamily.type, ReachFamily.predicate,
            ReachFamily.body)):
        family[(store, c, t, p)] = decode_bits(body)
        assert family[(store, c, t, p)], f'empty reach_family row {c},{t},{p}'
    for s, t, p, block, mask in session.execute(select(
            ReachWhere.subject_id, ReachWhere.type, ReachWhere.predicate, ReachWhere.block,
            ReachWhere.chunks)):
        assert mask, f'empty reach_where row {s},{t},{p},{block}'
        where[(s, t, p, block)] = mask
    return in_rows, out_rows, family, where


def assert_tables(session, model, layout, store_id='a'):
    for name, got, want in zip(('reach_in', 'reach_out', 'reach_family', 'reach_where'),
                               stored_tables(session), model.tables(store_id, layout),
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
        sets = PairSets(session, 'a', LEAF, SMALL)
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
        sets = PairSets(session, 'a', LEAF)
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
        sets = PairSets(session, 'a', LEAF)
        sets.apply({(s, o): (1, 3), (o, s): (0, 1)}, born=[(o, 'doc', 'view')])
        assert sets.has([(s, o)]) and not sets.has([(s, o + 1)])
        assert sets.counts([(s, o)]) == {(s, o): (1, 3)}
        assert sets.objects_of(s) == [o] and sets.subjects_of(o) == {s: (1, 3)}
        assert sets.reached(s, 'doc', 'view') == [o]
        sets.apply({(s, o): (-1, -3), (o, s): (0, -1)}, died=[(o, 'doc', 'view')])
        assert stored_tables(session) == ({}, {}, {}, {})


def test_a_removal_reaches_both_directions(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2, 3])
        sets = PairSets(session, 'a', LEAF, SMALL)
        sets.apply({(1, 2): (1, 1), (1, 3): (0, 1)}, [(2, 'doc', 'view'), (3, 'doc', 'view')])
        assert sets.apply({(1, 2): (-1, -1)}) == {(1, 2): -1}
        assert not sets.has([(1, 2)]) and sets.has([(1, 3)])
        assert sets.objects_of(1) == [3] and sets.subjects_of(2) == {}
        assert sets.reached(1, 'doc', 'view') == [3]


def test_changes_that_do_not_fit_are_refused(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', LEAF, SMALL)
        born = [(2, 'doc', 'view')]
        sets.apply({(1, 2): (1, 2)}, born)
        session.commit()
        for changes, born_again, died in (
                ({(1, 1): (0, -1)}, (), ()),                   # removes what is not there
                ({(1, 2): (0, -3)}, (), ()),                   # path count below zero
                ({(1, 2): (2, 0)}, (), ()),                    # more direct than paths
                ({(1, 2): (-2, -1)}, (), ()),                  # direct count below zero
                ({(1, 2): (0, MAX_PATH_COUNT - 1)}, (), ()),   # past the path count bound
                ({}, born, ()),                                # born twice
                ({}, (), [(1, 'doc', 'view')])):               # died, never born
            with pytest.raises(InvariantViolation):
                sets.apply(changes, born_again, died)
            session.rollback()
        sets.apply({(1, 2): (0, MAX_PATH_COUNT - 2)})
        assert sets.counts([(1, 2)]) == {(1, 2): (1, MAX_PATH_COUNT)}
        session.rollback()
        # A net change of nothing writes nothing, and makes no row for an absent pair.
        assert sets.apply({(1, 2): (0, 0), (2, 1): (0, 0)}) == {}
        model = Model()
        model.pairs, model.kinds = {(1, 2): (1, 2)}, {2: ('doc', 'view')}
        assert_tables(session, model, SMALL)


def test_a_node_born_and_dead_in_one_call(engine):
    with Session(engine) as session:
        add_nodes(session, 'a', [1, 2])
        sets = PairSets(session, 'a', LEAF, SMALL)
        sets.apply({}, born=[(2, 'doc', 'view')], died=[(2, 'doc', 'view')])
        assert stored_tables(session) == ({}, {}, {}, {})


def test_savepoint_rollback_restores_every_table(engine):
    rng = random.Random(11)
    model = Model()
    with Session(engine) as session:
        sets = PairSets(session, 'a', LEAF, SMALL)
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
            PairSets(session, store, LEAF, SMALL).apply({(s, o): (1, 1)}, [(o, 'doc', 'view')])
        PairSets(session, 'a', LEAF, SMALL).clear()
        other = Model()
        other.pairs, other.kinds = {(3, 4): (1, 1)}, {4: ('doc', 'view')}
        assert_tables(session, other, SMALL, 'b')
        assert list(PairSets(session, 'a', LEAF, SMALL).iter_pairs()) == []
        assert list(PairSets(session, 'b', LEAF, SMALL).iter_pairs()) == [(3, 4, 1, 1)]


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
            sets = PairSets(session, 'a', LEAF, SMALL)
            sets.apply({(1, 2): (1, 1)}, born=[(2, 'doc', 'view')])
            sets.apply({(1, 2): (-1, -1)}, died=[(2, 'doc', 'view')])
            sets.clear()
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
    written.discard(('UPDATE', 'zanzibar_store'))
    assert {table for _, table in written} == {
        PAIR_TABLE_PREFIX + n for n in ('out', 'in', 'family', 'where')}, written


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
        sets = PairSets(session, 'a', LEAF, SMALL)
        ids = list(range(1, 3001))
        sets.apply({(s, s + 1): (1, 1) for s in ids} | {(5000, o): (1, 1) for o in ids},
                   born=[(o, 'doc', 'view') for o in range(1, 3002)])
        session.connection().exec_driver_sql('ANALYZE')
        event.listen(engine, 'before_cursor_execute', watch)
        try:
            sets.has([(5000, 9), (5000, 99)])
            sets.counts([(5000, 9), (7, 8)])
            sets.apply({(5000, 9): (-1, -1), (7, 9): (1, 1)})
        finally:
            event.remove(engine, 'before_cursor_execute', watch)
        steps = [row[-1] for statement, parameters in asked for row in
                 session.connection().exec_driver_sql('EXPLAIN QUERY PLAN ' + statement,
                                                      parameters)]
        searches = [s for s in steps if s.startswith(('SEARCH', 'SCAN zanzibar'))]
        for s in searches:
            assert s.startswith('SEARCH'), s
            last = {'zanzibar_reach_out': 'chunk=?', 'zanzibar_reach_in': 'chunk=?',
                    'zanzibar_reach_where': 'block=?', 'zanzibar_reach_family': 'chunk=?'}
            assert last[s.split()[1]] in s, s
        assert len(searches) >= 6, steps
    engine.dispose()


def test_apply_never_reads_a_whole_side(engine, monkeypatch):
    """One changed pair of a subject with many rows and an object with many rows: what comes
    back from the database is a handful of rows, and no read goes round the keyed ones."""
    with Session(engine) as session:
        ids = list(range(1, 401))
        add_nodes(session, 'a', ids)
        sets = PairSets(session, 'a', LEAF, SMALL)
        sets.apply({(1, o): (1, 1) for o in ids[1:]} | {(s, 400): (1, 1) for s in ids[1:-1]},
                   [(i, 'doc', 'view') for i in ids])
        keys_asked, rows_back, selects = [], [], []
        real_rows, real_family = pairsets.rows_by_key, PairSets._family_rows

        def rows(session_, columns, key, keys, *where):
            got = real_rows(session_, columns, key, keys, *where)
            keys_asked.append(len(keys))
            rows_back.append(len(got))
            return got

        def family(self, chunks):
            got = real_family(self, chunks)
            rows_back.append(len(got))
            return got

        monkeypatch.setattr(pairsets, 'rows_by_key', rows)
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
        PairSets(session, 'a', LEAF, SMALL).apply({(1, 3): (1, 1)}, born)
        session.commit()
    removal, addition = {(1, 3): (-1, -1)}, {(1, 4): (1, 1), (2, 3): (1, 1)}
    one, two = (removal, addition) if first == 'removes' else (addition, removal)
    other = another_engine(engine)
    failures: list[BaseException] = []

    def second():
        try:
            with Session(other) as session:
                PairSets(session, 'a', LEAF, SMALL).apply(two)
                session.commit()
        except BaseException as exc:      # reported by the main thread
            failures.append(exc)

    try:
        with Session(engine) as session:
            PairSets(session, 'a', LEAF, SMALL).apply(one)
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
                        lambda body: InRow(real(body).members, real(body).direct))


def _empty_rows_kept(monkeypatch):
    monkeypatch.setattr(pairsets, 'delete_by_key', lambda *args: None)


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


def test_the_star_residue_index_comes_with_a_new_table_only(engine):
    """``create_all`` makes the index with ``zanzibar_residue`` and never adds it to a table
    that is there."""
    def names():
        return {ix['name'] for ix in inspect(engine).get_indexes('zanzibar_residue')}

    assert 'ix_zanzibar_residue_star' in names()
    star = next(ix for ix in Residue.__table__.indexes           # type: ignore[attr-defined]
                if ix.name == 'ix_zanzibar_residue_star')
    with engine.begin() as conn:
        star.drop(conn)
    Residue.metadata.create_all(engine)
    assert 'ix_zanzibar_residue_star' not in names()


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
        assert decode_bits(encode_bits(mask, layout)) == mask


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
        again = decode_in(encode_in(back))
        assert {x: again.get(x) for x in again.members} == want
        assert again.get(next(i for i in range(70000) if i not in want)) == (0, 0)


def test_an_unusable_layout_is_refused():
    for bad in (dict(out_bits=17), dict(in_bits=0), dict(where_chunks=64)):
        with pytest.raises(ValueError):
            Layout(**bad)
