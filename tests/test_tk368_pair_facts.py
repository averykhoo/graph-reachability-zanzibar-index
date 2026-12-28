"""What a write reads from the compressed pair tables (``graphindex/pairfacts.py::SetPairs``)
against the same reads of the edge rows (``pairstore.py::RowPairs``) and of the in-memory referee
(``count_referee.py::RefereePairs`` over the history's own dictionary), method by method, on
random histories, on both databases. A count read too low would let a
later removal delete a pair too early or leave paths behind.

Rows are cut small (8 objects, 16 subjects, 3 chunks) so that a few dozen nodes cross every
border. Runs on SQLite, and on PostgreSQL with ``ZANZIBAR_TEST_DSN``. ``test_sabotage`` keeps
planted faults.

Row: TK-368.

Sabotage (2026-12-26). Each edit applied to the source alone, this module run on SQLite without
``test_sabotage``, the file restored; failures and the first ``E`` line, literal:

    into ignores its limit                10 failed   AssertionError: ('into', 1)
    out_of ignores its limit               8 failed   AssertionError: ('out_of', 1)
    a pair without counts is not refused  14 failed   Failed: DID NOT RAISE InvariantViolation
    a missing row drops its pairs          7 failed   Failed: DID NOT RAISE InvariantViolation
    wildcard nodes left out of reached     8 failed   AssertionError: ('reached', ('doc', 'view'))
    a leaf asked through reach_where       9 failed   AssertionError: ('reached', ('doc', 'view.0'))
    a reach_where hole not refused         1 failed   Failed: DID NOT RAISE InvariantViolation
    a missing family not refused           1 failed   AssertionError: Regex pattern did not match.
    a family id that is no node passes     3 failed   KeyError: 20
    direct_touching without the out side  11 failed   AssertionError: ('direct_touching', 8)
    direct_into gives every pair           8 failed   assert {(7, 8, 0, 1,...83647, False)} == ...
    direct_sums_out keeps the last one     9 failed   AssertionError: direct_sums_out
    sizes counts rows, not members        10 failed   AssertionError: sizes
    block by out forgets the object mask   6 failed   AssertionError: block
    block by in keeps other subjects       7 failed   AssertionError: block
    paths_into does not sort its chunks    1 failed   AssertionError: ('paths_into', 20)
    paths_out_of does not sort chunks      1 failed   AssertionError: ('paths_out_of', 59)
    keys not below the new order numbers   9 failed   AssertionError: (221360928884514619400, 12, 8)
    a read goes through the session        1 failed   AssertionError: {'begin', 'insert', 'select'}
    a limit reads every row                1 failed   assert (5 == 5 and 41 == 1)
    the library imports the module         1 failed   assert ['wildcard.py'] == []
    direct > paths not refused             7 failed   Failed: DID NOT RAISE InvariantViolation
    the same, out side of direct_touching  1 failed   Failed: DID NOT RAISE InvariantViolation
    a where bit without a node passes      1 failed   Failed: DID NOT RAISE InvariantViolation
    the family read names store 'a'        1 failed   InvariantViolation: reach_where names chunk 0 of 2, ...
    the node check ignores the store       1 failed   Failed: DID NOT RAISE InvariantViolation
    block by out asks all at once          1 failed   AssertionError: ('largest_paths', 262144)
    block by out lists, then batches       1 failed   AssertionError: ('largest_paths', 24)
    paths_out_of asks all at once          1 failed   AssertionError: 4096
    direct_sums_out asks all at once       1 failed   AssertionError: ('direct_sums_out', 262144)
    direct subjects counted as members     5 failed   AssertionError: direct_counts_into
    rows count every pair as direct        8 failed   AssertionError: direct_counts_into

The kept faults of ``test_sabotage``, the first assertion each breaks:

    all counts read as 1, every count one more, counts above one one less,
    the top count plane not read, direct counts above one lost         into
    the largest path count 1, or one less                              largest_paths

``count_referee.py::RefereePairs`` giving path count 1 in every pair row (``random_histories or
needs_no_edge or borders``): ``AssertionError: into``; 8 failed.
"""
from __future__ import annotations

import itertools
import random
import tracemalloc
from pathlib import Path

import pytest
from pyroaring import BitMap
from sqlalchemy import delete, event, insert, select, update
from sqlmodel import Session

from tests.count_referee import RefereePairs
from tests.dbengine import shared_engine
from tests.test_tk364_pairsets import KINDS, LEAF, SMALL, Model, add_nodes, step
from zanzibar.graphindex import core, pairfacts, pairsets
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.models import Edge, IndexStore, Node, ReachFamily, ReachIn, ReachOut
from zanzibar.graphindex.pairfacts import SetPairs, pair_key
from zanzibar.graphindex.pairsets import LAYOUT, PairSets
from zanzibar.graphindex.pairstore import RowPairs

_EDGE = Edge.__table__           # type: ignore[attr-defined]
_NODE = Node.__table__           # type: ignore[attr-defined]
_IN = ReachIn.__table__          # type: ignore[attr-defined]
_OUT = ReachOut.__table__        # type: ignore[attr-defined]
_FAMILY = ReachFamily.__table__  # type: ignore[attr-defined]

ASKED = [k for k in KINDS if k is not None]


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk368.db')
    with Session(e) as s:
        s.add(IndexStore(id='a'))
        s.add(IndexStore(id='b'))
        s.commit()
    yield e
    e.dispose()


def _small_pieces(patch):
    """Every batch of the reads, and of ``apply``, a few items long."""
    patch.setattr(pairfacts, 'IDS_PER_READ', 2)
    patch.setattr(pairfacts, 'ROWS_PER_FETCH', 1)
    patch.setattr(pairfacts, 'KEYS_PER_BATCH', 2)
    patch.setattr(pairfacts, 'PAIRS_PER_BATCH', 3)
    patch.setattr(core, 'IDS_PER_STATEMENT', 8)
    patch.setattr(pairsets, 'ROWS_PER_BATCH', 2)


class Both:
    """One store written in both forms."""

    def __init__(self, session, layout, store='a', *, edge_rows=True):
        self.session, self.layout, self.store = session, layout, store
        self.edge_rows = edge_rows              # ``False``: the referee alone, no row form
        self.model = Model()
        self.sets = PairSets(session, store, _test_layout=layout)
        self.rows = RowPairs(session, store)
        self.new = SetPairs(session, store, _test_layout=layout)
        self.wild: dict[int, tuple[str, str]] = {}      # id -> kind of a wildcard node

    def node(self, i, kind):
        """What ``step`` calls a node of ``kind``: ``None`` is a wildcard node (of a kind
        that is asked about, while there is a free one) or a node nobody asks about."""
        if kind is not None:
            values = dict(type=kind[0], predicate=kind[1], name=f'n{i}', wildcard='')
        else:
            free = [(k, w) for k in ASKED for w in ('any', 'all')
                    if (k, w) not in self.wild_slots()]
            if free:
                k, w = free[i % len(free)]
                self.wild[i] = (k, w)
                values = dict(type=k[0], predicate=k[1], name='*', wildcard=w)
            else:
                values = dict(type='other', predicate='x', name=f'n{i}', wildcard='')
        self.session.connection().execute(
            update(_NODE).where(_NODE.c.id == i).values(**values))

    def referee(self) -> RefereePairs:
        """The reads computed from what the history says, without ``zanzibar_edge``."""
        nodes = {i: (t, p, n) for i, t, p, n in self.session.connection().execute(
            select(_NODE.c.id, _NODE.c.type, _NODE.c.predicate, _NODE.c.name)
            .where(_NODE.c.store_id == self.store))}
        return RefereePairs({p: c for p, c in self.model.pairs.items() if c[1]}, nodes)

    def referees(self):
        return [*([self.rows] if self.edge_rows else []), self.referee()]

    def wild_slots(self):
        return set(self.wild.values())

    def write(self, changes, born, died, gone):
        """``changes`` and nodes to both forms; ``gone``: ids of the nodes that died."""
        conn = self.session.connection()
        self.sets.apply(changes, born, died)
        for (s, o) in changes if self.edge_rows else ():
            conn.execute(delete(_EDGE).where(_EDGE.c.subject_id == s, _EDGE.c.object_id == o))
        rows = [dict(store_id=self.store, subject_id=s, object_id=o, direct_edge_count=d,
                     indirect_edge_count=n, derived=False)
                for (s, o) in changes for d, n in [self.model.pairs.get((s, o), (0, 0))] if n]
        if rows and self.edge_rows:     # not in the order of the ids: rows order by age
            random.Random(len(rows)).shuffle(rows)
            conn.execute(insert(_EDGE), rows)
        if gone:
            conn.execute(delete(_NODE).where(_NODE.c.id.in_(gone)))
            for i in gone:
                self.wild.pop(i, None)


def _plain(rows):
    """Pair rows without their keys; no pair twice."""
    out = [(s, o, d, n, bool(v)) for _, s, o, d, n, v in rows]
    assert len(out) == len(set(out))
    return set(out)


def _keyed(rows):
    rows = list(rows)
    for key, s, o, *_ in rows:
        assert key == pair_key(s, o) and key < 0, (key, s, o)
    return rows


def compare(world, subjects, objects):
    """Every method, against the rows and against the referee, over these ids; returns how many
    non-empty answers one of them had."""
    said = {compare_reads(rows, world.new, subjects, objects) for rows in world.referees()}
    assert len(said) == 1, said
    return said.pop()


def compare_reads(rows, new, subjects, objects, *, keyed=_keyed):
    """Every method of ``new`` against ``rows``; ``keyed`` checks the keys of ``new``'s rows."""
    subjects, objects = sorted(set(subjects)), sorted(set(objects))
    some = 0
    for name, ids in (('into', objects), ('out_of', subjects)):
        want = _plain(getattr(rows, name)(ids))
        assert _plain(keyed(getattr(new, name)(ids))) == want, name
        some += bool(want)
        total = len(want)
        for limit in sorted({0, 1, 2, max(total - 1, 0), total, total + 1}):
            got = getattr(new, name)(ids, limit=limit)
            assert len(got) == len(getattr(rows, name)(ids, limit=limit)), (name, limit)
            assert len(got) == min(limit, total) and _plain(keyed(got)) <= want, (name, limit)
    assert _plain(keyed(new.direct_into(objects))) == _plain(rows.direct_into(objects))
    want = _plain(rows.block(subjects, objects))
    assert _plain(keyed(new.block(subjects, objects))) == want, 'block'
    # One side much the longer, both ways round: the two directions a block can be read by.
    for few, many in ((subjects[:1], objects), (subjects, objects[:1])):
        assert _plain(new.block(few, many)) == _plain(rows.block(few, many)), 'block'
        assert new.largest_paths(few, many) == rows.largest_paths(few, many), 'largest_paths'
    assert new.largest_paths(subjects, objects) == rows.largest_paths(subjects, objects)
    for o in objects:
        got = new.paths_into(o)
        assert got == sorted(rows.paths_into(o)), ('paths_into', o)
    for s in subjects:
        assert new.paths_out_of(s) == rows.paths_out_of(s), ('paths_out_of', s)
    for i in sorted({*subjects, *objects}):
        want = sorted(tuple(r) for r in rows.direct_touching(i))
        assert new.direct_touching(i) == want, ('direct_touching', i)
        some += bool(want)
    want = {tuple(r) for r in rows.sizes(objects, subjects)}
    assert set(new.sizes(objects, subjects)) == want, 'sizes'
    ids = sorted({*subjects, *objects})
    want = {(o, int(n)) for o, n in rows.direct_counts_into(ids)}
    got = new.direct_counts_into(ids)
    assert len(got) == len(set(got)) and set(got) == want, 'direct_counts_into'
    want = {(s, int(n)) for s, n in rows.direct_sums_out(subjects)}
    got = new.direct_sums_out(subjects)
    assert len(got) == len(set(got)) and set(got) == want, 'direct_sums_out'
    for kind in ASKED:
        want = sorted(tuple(r) for r in rows.reached(subjects, *kind))
        assert new.reached(subjects, *kind) == want, ('reached', kind)
        some += bool(want)
    return some


def history(engine, seed, steps, layout=SMALL, *, edge_rows=True):
    """Random writes to both forms, compared after each; returns what was seen."""
    rng = random.Random(seed)
    with Session(engine) as session:
        world = Both(session, layout, edge_rows=edge_rows)
        last = [rng.choice((1, 5))]

        def new_id():
            last[0] += rng.choice((1, 1, 1, 2, 5, 17))
            add_nodes(session, 'a', [last[0]])
            return last[0]

        seen = dict(compared=0, direct=1, paths=0, wild=0, leaf=0, died=0)
        for _ in range(steps):
            before = world.model.copy()
            changes, born, died = step(rng, world.model, new_id)
            gone = sorted(i for i in before.kinds if i not in world.model.kinds)
            for i in sorted(set(world.model.kinds) - set(before.kinds)):
                world.node(i, world.model.kinds[i])
            world.write(changes, born, died, gone)
            live = sorted(world.model.kinds)
            pairs = sorted(world.model.pairs)
            subjects = rng.sample(live, min(len(live), rng.choice((1, 3, 9))))
            objects = rng.sample(live, min(len(live), rng.choice((1, 3, 9))))
            if pairs:
                s, o = rng.choice(pairs)
                subjects.append(s)
                objects.append(o)
            seen['compared'] += compare(world, subjects, objects)
            seen['direct'] = max([seen['direct'], *(d for d, _ in world.model.pairs.values())])
            seen['paths'] = max([seen['paths'], *(q for _, q in world.model.pairs.values())])
            seen['wild'] += any(o in world.wild for _, o in pairs)
            seen['leaf'] += any(world.model.kinds.get(o) in LEAF for _, o in pairs)
            seen['died'] += bool(gone)
        compare(world, list(world.model.kinds), list(world.model.kinds))
        session.rollback()
    return seen


@pytest.mark.parametrize('seed', range(6))
def test_random_histories_answer_like_the_rows(engine, monkeypatch, seed):
    if seed % 2:
        _small_pieces(monkeypatch)
    seen = history(engine, seed, steps=22 if seed % 2 else 30)
    assert seen['compared'] > 50 and seen['direct'] > 1 and seen['paths'] > 1000
    assert seen['wild'] and seen['leaf'] and seen['died'], seen


def test_the_referee_comparison_needs_no_edge_rows(engine):
    """What is left when the row form goes: the same histories with no row of ``zanzibar_edge``
    written or read."""
    sent: list[str] = []

    def note(conn, cursor, statement, *rest):
        sent.append(statement.lower())

    event.listen(engine, 'before_cursor_execute', note)
    try:
        seen = history(engine, 1, steps=22, edge_rows=False)
    finally:
        event.remove(engine, 'before_cursor_execute', note)
    assert seen['compared'] > 50 and seen['direct'] > 1 and seen['paths'] > 1000, seen
    named = [q for q in sent if 'zanzibar_edge_v2' in q and not q.lstrip().startswith(
        ('create', 'drop', 'pragma'))]
    assert any('zanzibar_reach_in_v2' in q for q in sent) and not named, named[:2]


def test_no_answer_rests_on_the_order_of_the_rows(engine, monkeypatch):
    """A database gives rows in any order without ``ORDER BY``; here every read by id or by
    key gives them backwards, and batches are small, so that no sort within one hides it."""
    _small_pieces(monkeypatch)
    monkeypatch.setattr(pairfacts, 'PAIRS_PER_BATCH', 1)
    for name in ('rows_by_id', 'rows_by_key'):
        real = getattr(core, name)
        monkeypatch.setattr(core, name, lambda *a, _real=real, **k: _real(*a, **k)[::-1])
    seen = history(engine, 2, steps=12)
    assert seen['compared'] > 20


def test_nothing_asked_and_nothing_stored(engine):
    with Session(engine) as session:
        world = Both(session, SMALL)
        assert compare(world, [], []) == 0
        add_nodes(session, 'a', [1, 2])
        assert compare(world, [1, 2], [1, 2]) == 0
        new = world.new
        assert new.into([]) == new.out_of([]) == new.direct_into([]) == []
        assert list(new.block([], [1])) == list(new.block([1], [])) == []
        assert list(new.sizes([], [])) == new.direct_sums_out([]) == []
        assert new.reached([], 'doc', 'view') == [] and new.largest_paths([], [1]) == 0


# --------------------------------------------------------------------------- #
# Lists longer than one statement, ids across the borders of the production layout
# --------------------------------------------------------------------------- #

def wide_world(session):
    """Two stores' worth of nodes on both sides of 4,096, 65,536 and 60 chunks, and one hub
    on each side with more pairs than a statement's piece."""
    border = 60 * 4096
    edges = [1, 4095, 4096, 4097, 65535, 65536, 65537, border - 1, border, border + 1]
    many = list(range(10_000, 12_100))
    world = Both(session, LAYOUT)
    add_nodes(session, 'a', edges + many)
    for i in edges:
        world.model.kinds[i] = ('doc', 'view')
    for i in many:
        world.model.kinds[i] = ('doc', 'edit')
    session.connection().execute(update(_NODE).where(_NODE.c.id.in_(edges + many))
                                 .values(type='doc', predicate='edit'))
    session.connection().execute(update(_NODE).where(_NODE.c.id.in_(edges))
                                 .values(predicate='view'))
    changes = {(s, o): (1 + (s + o) % 3, 4 + s % 5) for s in edges for o in edges if s != o}
    changes |= {(m, 1): (m % 2, 1 + m % 7) for m in many}
    changes |= {(1, m): (1 if m % 3 == 0 else 0, 2) for m in many}
    changes[65536, 65535] = (2, core.MAX_PATH_COUNT)
    world.model.pairs = changes
    world.write(changes, [(i, *k) for i, k in world.model.kinds.items()], [], [])
    return world, edges, many


def test_long_lists_and_the_borders_of_the_layout(engine):
    with Session(engine) as session:
        world, edges, many = wide_world(session)
        compare(world, edges, edges)
        new = world.new
        for rows in world.referees():
            ids = edges + many
            assert len(many) > 2 * core.IDS_PER_STATEMENT
            for name in ('into', 'out_of'):
                want = _plain(getattr(rows, name)(ids))
                assert _plain(getattr(new, name)(ids)) == want
                for limit in (899, 900, 901, len(want) - 1, len(want), len(want) + 1):
                    got = getattr(new, name)(ids, limit=limit)
                    assert len(got) == min(limit, len(want)) and _plain(got) <= want, (name, limit)
            assert _plain(new.direct_into(ids)) == _plain(rows.direct_into(ids))
            assert _plain(new.block(ids, [1, 4096])) == _plain(rows.block(ids, [1, 4096]))
            assert _plain(new.block([1, 4096], ids)) == _plain(rows.block([1, 4096], ids))
            assert set(new.sizes(sorted(ids), sorted(ids))) == {
                tuple(r) for r in rows.sizes(sorted(ids), sorted(ids))}
            assert set(new.direct_sums_out(ids)) == {
                (s, int(n)) for s, n in rows.direct_sums_out(ids)}
            assert set(new.direct_counts_into(ids)) == {
                (o, int(n)) for o, n in rows.direct_counts_into(ids)}
            assert new.largest_paths(many, [1, 4095]) == rows.largest_paths(many, [1, 4095]) == 7
            assert new.largest_paths(edges, edges) == core.MAX_PATH_COUNT
            for kind in (('doc', 'view'), ('doc', 'edit')):
                assert new.reached(ids, *kind) == sorted(
                    tuple(r) for r in rows.reached(ids, *kind))
            assert new.paths_out_of(1) == rows.paths_out_of(1)
            assert new.paths_into(1) == sorted(rows.paths_into(1))
            assert new.direct_touching(1) == sorted(tuple(r) for r in rows.direct_touching(1))
        session.rollback()


# --------------------------------------------------------------------------- #
# A count that should be there and is not
# --------------------------------------------------------------------------- #

def small_world(session):
    """Subjects 1 and 2 reach the objects 20, 40 and 3 (a ``doc#view``, a ``doc#view`` and a
    leaf); 1 reaches 2."""
    world = Both(session, SMALL)
    add_nodes(session, 'a', [1, 2, 3, 20, 40])
    for i, kind in ((20, ('doc', 'view')), (40, ('doc', 'view')), (3, ('doc', 'view.0'))):
        world.model.kinds[i] = kind
        session.connection().execute(update(_NODE).where(_NODE.c.id == i)
                                     .values(type=kind[0], predicate=kind[1]))
    changes = {(s, o): (1, 2) for s in (1, 2) for o in (20, 40, 3)} | {(1, 2): (0, 1)}
    world.model.pairs = changes
    world.write(changes, [(i, *k) for i, k in world.model.kinds.items()], [], [])
    return world


#: Every read that starts from ``reach_out``, over the pair (1, 20).
_FROM_OUT = {
    'out_of': lambda new: new.out_of([1]),
    'out_of with a limit': lambda new: new.out_of([1], limit=50),
    'paths_out_of': lambda new: new.paths_out_of(1),
    'direct_touching': lambda new: new.direct_touching(1),
    'direct_sums_out': lambda new: new.direct_sums_out([1]),
    'block, few subjects': lambda new: list(new.block([1], [2, 20, 40, 3])),
    'largest_paths, few subjects': lambda new: new.largest_paths([1], [2, 20, 40, 3]),
}


@pytest.mark.parametrize('how', ['the row is gone', 'the member is gone'])
@pytest.mark.parametrize('read', sorted(_FROM_OUT))
def test_a_pair_without_counts_raises(engine, how, read):
    with Session(engine) as session:
        world = small_world(session)
        _FROM_OUT[read](world.new)                             # sound: answered
        conn = session.connection()
        at = (_IN.c.object_id == 20, _IN.c.chunk == 0)
        if how == 'the row is gone':
            conn.execute(delete(_IN).where(*at))
        else:
            row = pairsets.decode_in(
                conn.execute(select(_IN.c.body).where(*at)).scalar_one(), SMALL)
            row.put(1, 0, 0)
            conn.execute(update(_IN).where(*at).values(body=pairsets.encode_in(row)))
        with pytest.raises(InvariantViolation, match=r'\(1, 20\).*no counts'):
            _FROM_OUT[read](world.new)
        session.rollback()


@pytest.mark.parametrize('damage, predicate, said', [
    ('reach_out', 'view', 'which hold nothing'),
    ('reach_family', 'view', 'which has no family'),
    ('node', 'view', r'which is no \(doc, view\) node'),
    ('node', 'view.0', r'which is no \(doc, view.0\) node'),
])
def test_reached_raises_on_tables_that_disagree(engine, damage, predicate, said):
    with Session(engine) as session:
        world = small_world(session)
        assert world.new.reached([1], 'doc', predicate)
        conn = session.connection()
        if damage == 'reach_out':
            conn.execute(delete(_OUT).where(_OUT.c.subject_id == 1, _OUT.c.chunk == 2))
        elif damage == 'reach_family':
            conn.execute(delete(_FAMILY).where(_FAMILY.c.chunk == 2))
        else:
            conn.execute(update(_NODE).where(_NODE.c.id.in_([20, 3])).values(type='gone'))
        with pytest.raises(InvariantViolation, match=said):
            world.new.reached([1], 'doc', predicate)
        session.rollback()


def test_reached_raises_on_a_where_bit_without_a_node(engine):
    """Chunk 2 keeps a family of the kind (node 21, which 1 does not reach), and ``reach_out``
    of 1 keeps the chunk (node 22): only the reached node of the kind is gone."""
    with Session(engine) as session:
        world = small_world(session)
        add_nodes(session, 'a', [21, 22])
        world.sets.apply({(1, 22): (1, 1)})
        conn = session.connection()
        assert world.new.reached([1], 'doc', 'view')
        conn.execute(update(_FAMILY).where(_FAMILY.c.chunk == 2, _FAMILY.c.predicate == 'view')
                     .values(body=pairsets.encode_bits(1 << 21 % 8, SMALL)))
        with pytest.raises(InvariantViolation, match='reaches no node of the family'):
            world.new.reached([1], 'doc', 'view')
        session.rollback()


#: Every read that gives both counts of a pair, over the pair (1, 20).
_BOTH_COUNTS = {
    'into': lambda new: new.into([20]),
    'into with a limit': lambda new: new.into([20], limit=50),
    'out_of': lambda new: new.out_of([1]),
    'direct_into': lambda new: new.direct_into([20]),
    'block': lambda new: list(new.block([1], [20])),
    'direct_touching, in side': lambda new: new.direct_touching(20),
    'direct_touching, out side': lambda new: new.direct_touching(1),
}


@pytest.mark.parametrize('read', sorted(_BOTH_COUNTS))
def test_more_direct_edges_than_paths_raises(engine, read):
    with Session(engine) as session:
        world = small_world(session)
        _BOTH_COUNTS[read](world.new)
        conn = session.connection()
        at = (_IN.c.object_id == 20, _IN.c.chunk == 0)
        row = pairsets.decode_in(conn.execute(select(_IN.c.body).where(*at)).scalar_one(), SMALL)
        row.directs = [BitMap([1])]             # direct count 2, path count left at 1
        row.paths = []
        conn.execute(update(_IN).where(*at).values(body=pairsets.encode_in(row)))
        with pytest.raises(InvariantViolation,
                           match=r'\(1, 20\) direct count 2 with path count 1'):
            _BOTH_COUNTS[read](world.new)
        session.rollback()


# --------------------------------------------------------------------------- #
# Two stores in the same chunks
# --------------------------------------------------------------------------- #

def two_stores(session):
    """Stores 'a' and 'b' with nodes in turn, so every chunk holds both. Each has one concrete
    and one wildcard node of each kind that is asked about, and two subjects that reach all of
    them."""
    ids = itertools.count(1)
    worlds = {store: Both(session, SMALL, store) for store in ('a', 'b')}
    nodes = {store: dict(subjects=[], objects=[]) for store in worlds}
    what = [(None, ''), (None, '')] + [(k, w) for k in ASKED for w in ('', 'any')]
    for (kind, wildcard), (store, world) in itertools.product(what, worlds.items()):
        i = next(ids)
        add_nodes(session, store, [i])
        world.model.kinds[i] = None if wildcard else kind
        if kind is None:
            nodes[store]['subjects'].append(i)
            continue
        nodes[store]['objects'].append(i)
        session.connection().execute(update(_NODE).where(_NODE.c.id == i).values(
            type=kind[0], predicate=kind[1], name='*' if wildcard else f'n{i}',
            wildcard=wildcard))
    for store, world in worlds.items():
        changes = {(s, o): (1, 1 + s % 3) for s in nodes[store]['subjects']
                   for o in nodes[store]['objects']}
        world.model.pairs = changes
        world.write(changes, [(i, *k) for i, k in world.model.kinds.items() if k], [], [])
    return worlds, nodes


def test_two_stores_in_the_same_chunks(engine):
    with Session(engine) as session:
        worlds, nodes = two_stores(session)
        for store, world in worlds.items():
            mine = nodes[store]
            assert compare(world, mine['subjects'], mine['objects']) > 3
            for kind in ASKED:
                got = world.new.reached(mine['subjects'][:1], *kind)
                assert {o for _, o, _ in got} <= set(mine['objects']) and len(got) == 2, kind
        session.rollback()


def test_a_family_that_names_another_stores_node_raises(engine):
    with Session(engine) as session:
        worlds, nodes = two_stores(session)
        a, b = worlds['a'], worlds['b']
        kind = ASKED[0]
        theirs = next(i for i, k in b.model.kinds.items() if k == kind)
        s = nodes['a']['subjects'][0]
        conn = session.connection()
        chunk, bit = theirs >> SMALL.out_bits, theirs % (1 << SMALL.out_bits)
        for table, at in (
                (_OUT, (_OUT.c.subject_id == s, _OUT.c.chunk == chunk)),
                (_FAMILY, (_FAMILY.c.store_id == 'a', _FAMILY.c.chunk == chunk,
                           _FAMILY.c.type == kind[0], _FAMILY.c.predicate == kind[1]))):
            body = conn.execute(select(table.c.body).where(*at)).scalar_one()
            conn.execute(update(table).where(*at).values(body=pairsets.encode_bits(
                pairsets.decode_bits(body, SMALL) | 1 << bit, SMALL)))
        with pytest.raises(InvariantViolation, match=f'holds {theirs}, which is no'):
            a.new.reached([s], *kind)
        session.rollback()


# --------------------------------------------------------------------------- #
# The bound on what waits for counts
# --------------------------------------------------------------------------- #

def test_reads_by_the_out_side_hold_no_more_than_a_batch(engine, monkeypatch):
    """64 subjects that each reach the same 4,096 objects (262,144 pairs): a list of them
    alone is over 20 MB. The reads that start from ``reach_out`` and answer with less than the
    pairs stay far below that, and ask for counts a batch of 1,000 at a time."""
    monkeypatch.setattr(pairfacts, 'PAIRS_PER_BATCH', 1000)
    with Session(engine) as session:
        session.connection()
        subjects = [i * 65536 + 5 for i in range(1, 65)]
        objects = list(range(4096, 8192))
        body = pairsets.encode_in(pairsets.InRow(BitMap([5]), BitMap([5])))
        core.upsert_rows(session, _IN, ('object_id', 'chunk', 'body'), ('object_id', 'chunk'),
                         [(o, s >> 16, body) for o in objects for s in subjects])
        every = pairsets.encode_bits((1 << 4096) - 1)
        session.connection().execute(insert(_OUT), [dict(subject_id=s, chunk=1, body=every)
                                                    for s in subjects])
        new = SetPairs(session, 'a')
        asked: list[int] = []
        real = SetPairs._counted

        def spy(self, wanted):
            asked.append(sum(len(v) for v in wanted.values()))
            return real(self, wanted)

        monkeypatch.setattr(SetPairs, '_counted', spy)
        for name, read in (('largest_paths', lambda: new.largest_paths(subjects, objects)),
                           ('direct_sums_out', lambda: new.direct_sums_out(subjects))):
            asked.clear()
            tracemalloc.start()
            try:
                read()
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            assert sum(asked) == 64 * 4096 and max(asked) <= 1000, (name, max(asked))
            assert peak < 12 << 20, (name, peak >> 20)
        for read in (new.paths_out_of, new.direct_touching):
            asked.clear()
            assert len(read(subjects[0])) == 4096
            assert sum(asked) == 4096 and max(asked) <= 1000, max(asked)
        session.rollback()


# --------------------------------------------------------------------------- #
# Only reads; reads no more than asked
# --------------------------------------------------------------------------- #

def test_it_only_reads_and_never_flushes(engine):
    with Session(engine) as session:
        world = small_world(session)
        session.commit()
        pending = Node(id=999, store_id='a', predicate='p', type='t', name='pending')
        session.add(pending)
        sent: list[str] = []

        def note(conn, cursor, statement, *rest):
            sent.append(statement.split()[0].lower())

        event.listen(engine, 'before_cursor_execute', note)
        try:
            for read in _FROM_OUT.values():
                read(world.new)
            new = world.new
            new.into([20]), new.into([20], limit=1), new.direct_into([20])
            new.paths_into(20), list(new.sizes([20], [1])), new.reached([1], 'doc', 'view')
            new.direct_counts_into([20])
        finally:
            event.remove(engine, 'before_cursor_execute', note)
        assert 'select' in sent and set(sent) <= {'select', 'begin'}, set(sent)
        assert pending in session.new
        session.rollback()


def _counted_calls(monkeypatch, name):
    calls: list = []
    real = getattr(pairfacts, name)

    def counting(*args, **kwargs):
        calls.append(args)
        return real(*args, **kwargs)

    monkeypatch.setattr(pairfacts, name, counting)
    return calls


def test_a_limit_and_a_size_decode_no_more_than_they_need(engine, monkeypatch):
    """A hub with 40 rows each way: a limit decodes the rows it takes, ``sizes`` and
    ``largest_paths`` decode no count of a single pair."""
    with Session(engine) as session:
        world = Both(session, SMALL)
        ids = list(range(1000, 1000 + 40 * 16))
        add_nodes(session, 'a', [1, *ids])
        changes = {(s, 1): (1, 3) for s in ids} | {(1, o): (1, 3) for o in ids}
        world.model.pairs = changes
        world.write(changes, [], [], [])
        ins = _counted_calls(monkeypatch, 'decode_in')
        outs = _counted_calls(monkeypatch, 'decode_bits')
        each = _counted_calls(monkeypatch, '_counts')
        assert len(world.new.into([1], limit=5)) == 5 and len(ins) == 1
        ins.clear(), outs.clear(), each.clear()
        assert len(world.new.out_of([1], limit=5)) == 5
        assert len(outs) == 1 and len(ins) <= 5
        ins.clear(), outs.clear(), each.clear()
        assert world.new.direct_counts_into([1]) == [(1, 640)]
        assert not ins and not each
        assert set(world.new.sizes([1], [1])) == {(0, 1, 640), (1, 1, 640)}
        assert not ins and not each
        assert world.new.largest_paths(ids, [1]) == 3 and not each
        session.rollback()


def test_only_the_listed_modules_use_it():
    """``pairwrites.py`` is what a write reads and changes (TK-370); ``pairstore.py`` answers
    one audit question with it (``direct_pairs_of_sets``)."""
    src = Path(__file__).resolve().parents[1] / 'src' / 'zanzibar'
    users = {p.name for p in src.rglob('*.py')
             if p.name != 'pairfacts.py' and 'pairfacts' in p.read_text(encoding='utf-8')}
    assert users == {'pairwrites.py', 'pairstore.py'}, users


# --------------------------------------------------------------------------- #
# Planted faults
# --------------------------------------------------------------------------- #

def _all_one(planes, among):
    return dict.fromkeys(among, 1)


def _one_more(planes, among):
    return {x: n + 1 for x, n in _REAL_COUNTS(planes, among).items()}


def _one_less_over_one(planes, among):
    return {x: n - (n > 1) for x, n in _REAL_COUNTS(planes, among).items()}


def _top_plane_lost(planes, among):
    return _REAL_COUNTS(planes[:-1], among)


_REAL_COUNTS, _REAL_LARGEST = pairfacts._counts, pairfacts._largest
_REAL_ROWS = pairfacts._pair_rows


def _direct_lost(row, base, object_id, among):
    for key, s, o, d, n, v in _REAL_ROWS(row, base, object_id, among):
        yield key, s, o, min(d, 1), n, v


FAULTS = {
    'all counts read as 1': ('_counts', _all_one),
    'every count one more': ('_counts', _one_more),
    'counts above one, one less': ('_counts', _one_less_over_one),
    'the top count plane is not read': ('_counts', _top_plane_lost),
    'the largest path count is 1': ('_largest', lambda planes, among: 1),
    'the largest path count one less': ('_largest',
                                        lambda p, a: max(_REAL_LARGEST(p, a) - 1, 1)),
    'direct counts above one are lost': ('_pair_rows', _direct_lost),
}


@pytest.mark.parametrize('fault', sorted(FAULTS))
def test_sabotage(engine, monkeypatch, fault):
    name, planted = FAULTS[fault]
    monkeypatch.setattr(pairfacts, name, planted)
    with pytest.raises(AssertionError), Session(engine) as session:
        world, edges, _ = wide_world(session)
        compare(world, edges, edges)
