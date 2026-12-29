"""The bulk build into the compressed pair tables (``bulk_build.py::PairSetRows``) against the
bulk build into edge rows, pair by pair BY NAME, on random worlds, on both databases. A pair
under the wrong subject or object would be a stale ALLOW once checks read these tables.

The row writer is one referee and ``count_referee.py`` the other (the closure of the stored direct
counts, and a node's reference count against them). The row writer is pinned to the tuple-by-tuple
load by ``tests/test_tk28_streaming_build.py``. All four tables are compared, each with what the
referee's pairs and the new index's own nodes say it must hold. The ``derived`` flag is not stored
in the new form: it is checked to be a property of the object in the referee's rows.

Rows are cut small (8 objects, 16 subjects, 3 chunks) in the small layouts, so that worlds of a
few hundred nodes cross every border. Runs on SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``. ``test_sabotage`` keeps planted faults.

Row: TK-367.

Sabotage (2026-12-26), each edit applied to the source alone and the file restored, all red:

    rebuild_index does not clear            reach_family holds ('sets', 0, 'folder', '...')
    clear skips reach_out / in / where      rows of the store left: 106 / 114 / 64
    clear skips the family                  reach_family left
    ids reserved from 1                     IntegrityError: UNIQUE constraint failed
    first id not at a row of reach_in       assert 58 % 16 == 115 % 16
    COPY without the bytes form (PG)        DataError: invalid byte sequence
    the writer's own faults                 ``test_sabotage``, kept
    waiting rows ignore the byte cap        assert 1 >= 5
    open audiences never folded early       AssertionError: 23
    the guard told always / never           assert ['x'] == [] / [] == ['x']
    no second reservation over a gap        RuntimeError: generator raised StopIteration
    rebuild clears without asking           no such table / relation does not exist
    some tables missing is skipped          DID NOT RAISE TablesNotCreated
    check does not compare the directions   AssertionError: [] (3 damaged builds)
    check does not ask the oracle           AssertionError: [] (rows under the next object)
    compare never refuses                   DID NOT RAISE SystemExit

``count_referee.closure`` giving ``(1, 1)`` for every pair (``test_random_worlds and 0``):
``assert [('referee', ..., (1, 1))})")] == []``; 5 failed.
"""
from __future__ import annotations

import functools
import inspect
import types
import warnings
from collections import Counter, defaultdict

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from tests import count_referee
from tests.dbengine import shared_engine
from tests.test_bulk_build import _nodes_proj, _residues_proj, _seed_source
from tests.test_tk28_streaming_build import DEEP, FAMILIES, page_graph, refs_proj, world
from tests.test_tk364_pairsets import SMALL, stored_tables
from zanzibar.graphindex import pairaudit, residuesets, bulk_build as bulk_module
from zanzibar.graphindex import pairsets, stored_pairs
from zanzibar.graphindex.core import load_rows
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.models import Edge, IndexStore, Node, ReachIn, ReachOut
from zanzibar.graphindex.pairform import ROWS_FORM, SETS_FORM
from zanzibar.setengine.models import RelationTuple
from zanzibar.setengine.setops import ALL_SETOPS
from zanzibar.store import TupleSource, build_index, rebuild_index
from zanzibar.store import build as store_build
from zanzibar.store.schema_io import TablesNotCreated

#: Schemas with wildcards warn; the warning is not what is tested here.
pytestmark = pytest.mark.filterwarnings('ignore')

SEEDS = range(8)


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk367.db')
    yield e
    e.dispose()


def _tiny_limits(patch):
    """Every buffer and memory of the writer full at once."""
    for name in ('_SET_ROWS', '_SET_BYTES', '_AUDIENCES', '_AUDIENCE_BYTES', '_ALIGN_FROM'):
        patch.setattr(bulk_module, name, 1)


def build(session, index, *, sets, module=bulk_module, ops=None, how=build_index, source='src'):
    """``how`` (build or rebuild) of ``index`` with one of the two writers of ``module``. The
    mark is checked after it: comparisons of the two writers must not compare sets with sets.

    SABOTAGE, 2026-12-29, the writer patched in with ``pair_sets=True`` whatever ``sets``
    says: ``84 failed, 22 passed``."""
    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        patch.setattr(store_build, 'bulk_build',
                      functools.partial(module.bulk_build, pair_sets=sets, ops=ops))
        out = how(session, source, index_store_id=index)
    said = session.execute(select(IndexStore.description).where(IndexStore.id == index)).scalar()
    assert said == (SETS_FORM if sets else ROWS_FORM), ('this builds two forms', index, said)
    return out


def key_of(node: Node) -> tuple:
    return node.predicate, node.type, node.name, node.wildcard


def nodes_of(s: Session, index: str) -> dict:
    return {n.id: n for n in s.exec(select(Node).where(Node.store_id == index))}


def row_pairs(s: Session, index: str) -> dict:
    """``{(subject, object): (direct, paths)}`` by name, of what the index holds."""
    nodes = nodes_of(s, index)
    out, derived = {}, {}
    for e in stored_pairs(s, index):
        obj = key_of(nodes[e.object_id])
        out[key_of(nodes[e.subject_id]), obj] = (e.direct_edge_count, e.indirect_edge_count)
        assert derived.setdefault(obj, e.derived) == e.derived, obj
    return out


def expected_tables(s: Session, index: str, pairs: dict, layout):
    """The four tables as ``stored_tables`` gives them, for these pairs over ``index``'s ids."""
    nodes = nodes_of(s, index)
    ids = {key_of(n): i for i, n in nodes.items()}
    in_rows: dict = defaultdict(dict)
    out_rows: dict = defaultdict(int)
    family: dict = defaultdict(int)
    where: dict = defaultdict(int)
    for (subject, obj), counts in pairs.items():
        x, o = ids[subject], ids[obj]
        in_rows[o, x >> layout.in_bits][x % (1 << layout.in_bits)] = counts
        chunk = o >> layout.out_bits
        out_rows[x, chunk] |= 1 << o % (1 << layout.out_bits)
        predicate, type_, _name, wildcard = obj
        if not wildcard and ('.' not in predicate or predicate == '...'):
            block, bit = divmod(chunk, layout.where_chunks)
            where[x, type_, predicate, block] |= 1 << bit
    for i, n in nodes.items():
        if not n.wildcard:
            family[index, i >> layout.out_bits, n.type, n.predicate] |= (
                1 << i % (1 << layout.out_bits))
    return dict(in_rows), dict(out_rows), dict(family), dict(where)


def tables_of(s: Session, index: str, layout):
    """``stored_tables`` cut to the rows of one store's node ids."""
    mine = set(nodes_of(s, index))
    in_rows, out_rows, family, where = stored_tables(s, layout)
    return ({k: v for k, v in in_rows.items() if k[0] in mine},
            {k: v for k, v in out_rows.items() if k[0] in mine},
            {k: v for k, v in family.items() if k[0] == index},
            {k: v for k, v in where.items() if k[0] in mine})


def set_refs(s: Session, index: str) -> set:
    """``refs_proj`` of a set store: who its residue sets name (TK-382), checked against its
    residue rows on the way."""
    pairaudit.check_residue_sets(s, index)
    name = {i: (n.predicate, n.type, n.name, n.wildcard) for i, n in nodes_of(s, index).items()}
    return {(name[row.subject_id], name[o])
            for row in s.connection().execute(select(residuesets.BY_SUBJECT))
            if row.subject_id in name
            for o in residuesets.ids_of(row.chunk, residuesets.decode(row.neg)
                                        | residuesets.decode(row.upos))}


def differences(s: Session, want: str, got: str, layout) -> list:
    """What the index ``got`` (pair sets) holds otherwise than the index ``want`` (rows)."""
    out = []
    for name, of in (('nodes', _nodes_proj), ('residues', _residues_proj)):
        if of(s, want) != of(s, got):
            out.append((name,))
    if set(refs_proj(s, want)) != set_refs(s, got) or refs_proj(s, got):
        out.append(('refs',))
    if list(s.exec(select(Edge).where(Edge.store_id == got))):
        out.append(('edge rows written',))
    pairs = row_pairs(s, want)
    for name, stored, expected in zip(('reach_in', 'reach_out', 'reach_family', 'reach_where'),
                                      tables_of(s, got, layout),
                                      expected_tables(s, got, pairs, layout), strict=True):
        if stored != expected:
            wrong = sorted(k for k in {*stored, *expected} if stored.get(k) != expected.get(k))
            out.append((name, len(wrong), wrong[0], stored.get(wrong[0]), expected.get(wrong[0])))
    nodes = nodes_of(s, got)
    sets = pairsets.PairSets(s, got)
    by_name = {(key_of(nodes[x]), key_of(nodes[o])): (d, p) for x, o, d, p in sets.iter_pairs()}
    if by_name != pairs:
        out.append(('iter_pairs', len(by_name), len(pairs)))
    try:
        count_referee.check(by_name, {key_of(n): n.reference_count for n in nodes.values()})
    except AssertionError as exc:
        out.append(('referee', str(exc)))
    if sets.orphans():
        out.append(('orphans', sets.orphans()))
    return out


def compare(s: Session, text, owc, facts, layout, *, ops=None, module=bulk_module) -> list:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        _seed_source(s, 'src', text, owc, facts)
    build(s, 'rows', sets=False)
    build(s, 'sets', sets=True, module=module, ops=ops)
    return differences(s, 'rows', 'sets', layout)


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('seed', SEEDS)
def test_random_worlds(engine, monkeypatch, family, seed):
    """Seeds by turns: small rows; small rows and no room for anything; the real layout."""
    drawn = world(family, seed)
    if drawn is None:
        return
    layout = pairsets.LAYOUT if seed % 4 == 3 else SMALL
    monkeypatch.setattr(pairsets, 'LAYOUT', layout)
    if seed % 2:
        _tiny_limits(monkeypatch)
    ops = ALL_SETOPS[seed // 2 % len(ALL_SETOPS)]
    with Session(engine) as s:
        assert compare(s, *drawn, layout, ops=ops) == []


@pytest.mark.parametrize('seed', DEEP)
def test_cycles(engine, monkeypatch, seed):
    monkeypatch.setattr(pairsets, 'LAYOUT', SMALL)
    with Session(engine) as s:
        assert compare(s, *page_graph(seed), SMALL) == []


def test_the_worlds_reach_what_they_are_for(engine, monkeypatch):
    """A floor under what the comparisons above can see."""
    seen: Counter = Counter()
    with Session(engine) as s:
        for n, (family, seed) in enumerate((f, x) for f in FAMILIES for x in SEEDS):
            drawn = world(family, seed)
            if drawn is None:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                _seed_source(s, str(n), *drawn)
            build(s, f'{n} rows', sets=False, source=str(n))
            nodes = nodes_of(s, f'{n} rows')
            for (x, o), (direct, paths) in row_pairs(s, f'{n} rows').items():
                seen['pairs'] += 1
                seen['direct > 1'] += direct > 1
                seen['paths > 1'] += paths > 1
                seen['indirect'] += direct == 0
                seen['userset subject'] += x[0] != '...'
                seen['wildcard subject'] += bool(x[3])
                seen['wildcard object'] += bool(o[3])
                seen['leaf object'] += '.' in o[0] and o[0] != '...'
            seen['derived'] += sum(bool(p.derived) for p in stored_pairs(s, f'{n} rows'))
            seen['nodes'] += len(nodes)
    # Measured 2026-12-26: 2,510 pairs, 7 with a direct count above 1.
    floors = {'pairs': 2000, 'direct > 1': 5, 'paths > 1': 200, 'indirect': 500,
              'userset subject': 500, 'wildcard subject': 100, 'wildcard object': 20,
              'leaf object': 100, 'derived': 100, 'nodes': 1000}
    print(dict(seen))
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}


def test_an_empty_store(engine):
    with Session(engine) as s:
        _seed_source(s, 'src', world('groups', 0)[0], frozenset(), [])
        build(s, 'sets', sets=True)
        assert stored_tables(s, pairsets.LAYOUT) == ({}, {}, {}, {})


def test_beside_other_stores_and_their_ids(engine, monkeypatch):
    """A build into a database that already has nodes, and a second one beside it."""
    monkeypatch.setattr(pairsets, 'LAYOUT', SMALL)
    monkeypatch.setattr(bulk_module, '_ALIGN_FROM', 1)
    with Session(engine) as s:
        _seed_source(s, 'src', *world('groups', 1))
        build(s, 'rows', sets=False)
        before = max(nodes_of(s, 'rows'))
        build(s, 'first', sets=True)
        build(s, 'second', sets=True)
        first, second = set(nodes_of(s, 'first')), set(nodes_of(s, 'second'))
        assert before < min(first) and max(first) < min(second)
        assert min(first) % (1 << SMALL.in_bits) == min(second) % (1 << SMALL.in_bits) == 0
        assert differences(s, 'rows', 'first', SMALL) == []
        assert differences(s, 'rows', 'second', SMALL) == []


def _revoke(s: Session, share: int) -> None:
    """Take every ``share``-th tuple of ``src`` away, through the source."""
    rows = list(s.exec(select(RelationTuple).where(RelationTuple.store_id == 'src')
                       .order_by(RelationTuple.id)))
    source = TupleSource(s, 'src')
    for r in rows[::share]:
        source.remove(r.subject_predicate, r.subject_type, r.subject_name, r.relation,
                      r.object_type, r.object_name)
    s.commit()


def _named_pairs(s: Session, index: str) -> set:
    nodes = nodes_of(s, index)
    return {(key_of(nodes[x]), key_of(nodes[o]))
            for x, o, _d, _p in pairsets.PairSets(s, index).iter_pairs()}


def _rebuild_over_data(engine, patch, family='groups', seed=1) -> None:
    """Build, revoke, rebuild: the tables are those of a build from what is left, beside another
    store that is not touched; then a rebuild into rows leaves none of the store's."""
    patch.setattr(pairsets, 'LAYOUT', SMALL)
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world(family, seed))
        build(s, 'sets', sets=True)
        build(s, 'other', sets=True)
        was, kept = _named_pairs(s, 'sets'), tables_of(s, 'other', SMALL)
        _revoke(s, 3)
        build(s, 'sets', sets=True, how=rebuild_index)
        build(s, 'rows', sets=False)
        assert differences(s, 'rows', 'sets', SMALL) == []
        assert was - _named_pairs(s, 'sets'), 'nothing was revoked: the test says nothing'
        assert tables_of(s, 'other', SMALL) == kept
        theirs = set(nodes_of(s, 'other'))
        _revoke(s, 4)
        build(s, 'sets', sets=False, how=rebuild_index)         # the rows writer
        in_rows, out_rows, family_rows, where = stored_tables(s, SMALL)
        left = {'reach_in': {k for k in in_rows if k[0] not in theirs},
                'reach_out': {k for k in out_rows if k[0] not in theirs},
                'reach_family': {k for k in family_rows if k[0] != 'other'},
                'reach_where': {k for k in where if k[0] not in theirs}}
        assert {k: len(v) for k, v in left.items() if v} == {}
        assert tables_of(s, 'other', SMALL) == kept


def test_rebuild_over_existing_data(engine, monkeypatch):
    _rebuild_over_data(engine, monkeypatch)


def _drop(engine, *names) -> None:
    with engine.begin() as conn:
        for name in names:
            conn.exec_driver_sql(f'drop table zanzibar_reach_{name}_v2')


def test_rebuild_without_the_pair_tables(engine):
    """A database that was never given ``create_all`` for them: the rebuild still recovers."""
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world('groups', 1))
        build(s, 'x', sets=False)
        _revoke(s, 3)
        _drop(engine, 'out', 'in', 'family', 'where')
        build(s, 'x', sets=False, how=rebuild_index)
        build(s, 'fresh', sets=False)
        assert row_pairs(s, 'x') == row_pairs(s, 'fresh') != {}


def test_rebuild_with_some_of_the_pair_tables_is_refused(engine):
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world('groups', 1))
        build(s, 'x', sets=False)
        was = row_pairs(s, 'x')
        s.commit()
        _drop(engine, 'where')
        with pytest.raises(TablesNotCreated, match='zanzibar_reach_where_v2'):
            build(s, 'x', sets=False, how=rebuild_index)
        assert row_pairs(s, 'x') == was


def test_a_failed_rebuild_keeps_the_old_pairs(engine, monkeypatch):
    with Session(engine) as s:
        _seed_source(s, 'src', *world('groups', 1))
        build(s, 'sets', sets=True)
        kept = tables_of(s, 'sets', pairsets.LAYOUT)

        def fail(self):
            raise RuntimeError('cut')
        monkeypatch.setattr(bulk_module.PairSetRows, 'finish', fail)
        with pytest.raises(RuntimeError, match='cut'):
            build(s, 'sets', sets=True, how=rebuild_index)
        assert kept[0] and tables_of(s, 'sets', pairsets.LAYOUT) == kept


def test_a_gap_over_the_aligned_id(engine, monkeypatch):
    """Another session draws while the ids are reserved, the aligned one among them: more are
    reserved, and the build is right."""
    monkeypatch.setattr(pairsets, 'LAYOUT', SMALL)
    monkeypatch.setattr(bulk_module, '_ALIGN_FROM', 1)
    drawn: list = []
    real = bulk_module.reserve_node_ids

    def cut(session, count):
        runs = real(session, count)
        if drawn and engine.dialect.name == 'sqlite':       # nothing inserted: the same ids again
            runs = [(drawn[-1] + 100, drawn[-1] + 99 + count)]
        drawn.append(runs[-1][1])
        if len(drawn) > 1:
            return runs
        first, last = runs[0][0], runs[-1][1]
        aligned = first + -first % (1 << SMALL.in_bits)
        return [(first, aligned - 1), (aligned + 2, last)]  # the aligned id and the next are gone
    monkeypatch.setattr(bulk_module, 'reserve_node_ids', cut)
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world('groups', 1))
        build(s, 'sets', sets=True)
        assert len(drawn) == 2 and min(nodes_of(s, 'sets')) % (1 << SMALL.in_bits) == 0
        monkeypatch.undo()
        monkeypatch.setattr(pairsets, 'LAYOUT', SMALL)
        build(s, 'rows', sets=False)
        assert differences(s, 'rows', 'sets', SMALL) == []


@pytest.mark.parametrize('sets', [False, True])
def test_who_tells_the_self_checks(engine, monkeypatch, sets):
    """A build tells the guard, into edge rows and into pair sets alike (until TK-371 a build
    into pair sets did not, since no check read them)."""
    told: list = []
    monkeypatch.setattr(bulk_module, 'note_bulk_load', lambda session, index: told.append(index))
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world('groups', 1))
        build(s, 'x', sets=sets)
    assert told == ['x']


def test_waiting_rows_are_sent_at_the_byte_cap(engine, monkeypatch):
    """Rows of a table are sent once their bodies reach ``_SET_BYTES``, however few they are."""
    monkeypatch.setattr(bulk_module, '_SET_BYTES', 40)
    real, sent = bulk_module.load_rows, defaultdict(list)

    def load(session, table, columns, rows):
        rows = list(rows)
        if table.name in ('zanzibar_reach_in_v2', 'zanzibar_reach_out_v2') and rows:
            sent[table.name].append([len(r[-1]) for r in rows])
        return real(session, table, columns, rows)
    monkeypatch.setattr(bulk_module, 'load_rows', load)
    with Session(engine) as s:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            _seed_source(s, 'src', *world('groups', 1))
        build(s, 'x', sets=True)
    for table in ('zanzibar_reach_in_v2', 'zanzibar_reach_out_v2'):
        assert len(sent[table]) >= 5, table     # 5 sends of reach_out, measured 2026-12-26
        assert all(sum(bodies[:-1]) < 40 for bodies in sent[table]), table


@pytest.mark.parametrize('cap', [1, 32 << 20])
def test_open_audiences_are_folded_at_the_byte_cap(engine, monkeypatch, cap):
    """The open chunk keeps audiences up to ``_AUDIENCE_BYTES``; past it they are folded into
    one set of objects for each subject. The control: with the real cap many stay open."""
    monkeypatch.setattr(bulk_module, '_AUDIENCE_BYTES', cap)
    real, held = bulk_module.PairSetRows._add_out, [0]

    def add_out(self, *args):
        real(self, *args)
        held.append(len(self.open))
    monkeypatch.setattr(bulk_module.PairSetRows, '_add_out', add_out)
    with Session(engine) as s:
        assert compare(s, *world('groups', 1), pairsets.LAYOUT) == []
    assert max(held) == 1 if cap == 1 else max(held) > 5, max(held)


# --------------------------------------------------------------------------- #
# The full-size run's check (benchmarks/pair_build.py)
# --------------------------------------------------------------------------- #

def _checked(engine, patch, *, writer_shift: int = 0, damage=None) -> list[str]:
    """What ``pair_build.py check`` says of a small Jira built into pair sets. ``writer_shift``:
    the writer puts every object's pairs under that much later an id; ``damage`` is run on the
    built database."""
    from benchmarks import atlassian_scale_bench as base
    from benchmarks import atlassian_scale_gen as gen_world
    from benchmarks import pair_build
    base.seed(engine, 's', gen_world.schema_text('jira'),
              gen_world.generate(gen_world.make_world('jira', 0.002)))
    if writer_shift:
        real = bulk_module.PairSetRows._object

        def shifted(self, object_id, *args):
            real(self, object_id + writer_shift, *args)
        patch.setattr(bulk_module.PairSetRows, '_object', shifted)
    with Session(engine) as s:
        build(s, 's', sets=True, source='s')
        if damage:
            damage(s)
            s.commit()
        found = pair_build.check_store(s, 's', tickets=25, users=4)
        assert found['tickets'] == 25 and found['allow'] + found['deny'] == found['questions']
        return found['problems']


def test_the_full_size_check_passes_a_right_build(engine, monkeypatch):
    assert _checked(engine, monkeypatch) == []


def _one_row(s, model):
    return s.exec(select(model)).first()


def _moved_bit(s) -> None:
    row = _one_row(s, ReachOut)
    mask = pairsets.decode_bits(row.body)
    free = next(i for i in range(4096) if not mask >> i & 1)
    row.body = pairsets.encode_bits(mask & (mask - 1) | 1 << free)


def _missing_row(model):
    return lambda s: s.delete(_one_row(s, model))


@pytest.mark.parametrize('damage', [_moved_bit, _missing_row(ReachOut), _missing_row(ReachIn)],
                         ids=['a moved bit', 'no reach_out row', 'no reach_in row'])
def test_the_full_size_check_sees_damage(engine, monkeypatch, damage):
    """One row among tens of thousands, sampled or not: the two directions no longer agree."""
    problems = _checked(engine, monkeypatch, damage=damage)
    assert any(p.startswith('the two directions differ') for p in problems), problems[:3]


def test_the_full_size_check_sees_rows_under_the_next_object(engine, monkeypatch):
    """Wrong in both directions alike, so only the oracle's answers can tell."""
    problems = _checked(engine, monkeypatch, writer_shift=1)
    assert any(p.startswith('answer') for p in problems), problems[:3]


def test_the_full_size_compare_refuses_other_counts(tmp_path):
    from benchmarks import pair_build
    one, other = tmp_path / 'a.json', tmp_path / 'b.json'
    one.write_text('{"pairs": 3, "reach_in": 2}')
    other.write_text('{"pairs": 3, "reach_in": 2}')
    pair_build.main(['compare', str(one), str(other)])
    other.write_text('{"pairs": 2, "reach_in": 2}')
    with pytest.raises(SystemExit) as refused:
        pair_build.main(['compare', str(one), str(other)])
    assert refused.value.code == 1


def test_an_id_out_of_order_is_refused(engine, monkeypatch):
    """``reach_out`` is written a chunk at a time: an object after its chunk must not pass."""
    monkeypatch.setattr(pairsets, 'LAYOUT', SMALL)
    real = bulk_module._WaitingClosure.pairs

    def backwards(self, node, planes, direct):
        real(self, node, planes, direct)
        if len(self.order) == 40:
            self.order.reverse()
    monkeypatch.setattr(bulk_module._WaitingClosure, 'pairs', backwards)
    with Session(engine) as s, pytest.raises(InvariantViolation, match='after its chunk'):
        compare(s, *world('groups', 1), SMALL)


def test_the_bulk_load_keeps_bytes(engine):
    """``load_rows`` (``COPY`` on PostgreSQL) gives back every byte value."""
    bodies = [bytes(range(256)), b'', b'\\x00', b'\t\n\r\\', bytes(3000)]
    with Session(engine) as s:
        load_rows(s, ReachOut.__table__, ('subject_id', 'chunk', 'body'),
                  ((i, 0, b) for i, b in enumerate(bodies)))
        got = s.exec(select(ReachOut.subject_id, ReachOut.body).order_by(ReachOut.subject_id))
        assert [bytes(body) for _, body in got] == bodies


# --------------------------------------------------------------------------- #
# Planted faults
# --------------------------------------------------------------------------- #

SABOTAGES = {
    'the open chunk is not written': (
        '        """Write what is still open, and the families."""\n        self._close_chunk()\n',
        '        """Write what is still open, and the families."""\n'),
    'the open block of reach_where is not written': (
        '        self._close_block()\n        for (chunk, type_, predicate), bits',
        '        for (chunk, type_, predicate), bits'),
    'rows that wait are never sent': (
        '            rows.send()\n', '            pass\n'),
    'a bit under the next object': (
        'held[1] |= 1 << bit', 'held[1] |= 1 << (bit ^ 1)'),
    'a row of reach_in under the next object': (
        'self.in_rows.add((object_id, chunk, body), len(body))\n            return',
        'self.in_rows.add((object_id + 1000000, chunk, body), len(body))\n            return'),
    'an audience is taken for another of its size': (
        'key = nodes.serialize()', 'key = len(nodes).to_bytes(4, "little")'),
    'path counts are left as they are': (
        'paths.append(self._ids_of(plane ^ borrow))', 'paths.append(self._ids_of(plane))'),
    'direct counts above one are lost': (
        'over = [(s, n - 1) for s, n in direct.items() if n > 1]', 'over = []'),
    'a leaf relation is listed in reach_where': (
        'if not pairsets._is_leaf(predicate):', 'if True:'),
}


def _broken(old, new):
    """``bulk_build.py`` compiled again with one change."""
    source = inspect.getsource(bulk_module)
    assert source.count(old) == 1, f'the sabotage must be rewritten: {source.count(old)} x {old!r}'
    copy = types.ModuleType(bulk_module.__name__)
    copy.__package__ = bulk_module.__package__
    exec(compile(source.replace(old, new), bulk_module.__file__, 'exec'), copy.__dict__)
    return copy


def _first_difference(engine, patch, module):
    """The first world where ``module``'s writer of sets differs from the rows."""
    patch.setattr(pairsets, 'LAYOUT', SMALL)
    with Session(engine) as s:
        for n, (family, seed) in enumerate((f, x) for x in range(4) for f in FAMILIES):
            drawn = world(family, seed)
            if drawn is None:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                _seed_source(s, str(n), *drawn)
            build(s, f'{n} rows', sets=False, source=str(n))
            try:
                build(s, f'{n} sets', sets=True, module=module, source=str(n))
                found = differences(s, f'{n} rows', f'{n} sets', SMALL)
            except Exception as exc:                        # noqa: BLE001 - it noticed by itself
                s.rollback()
                found = [(type(exc).__name__, str(exc)[:80])]
            if found:
                return n, found[0]
    return None


def test_the_unbroken_writer_differs_nowhere(engine, monkeypatch):
    """The control for ``test_sabotage``: the same loop, the module compiled again as it is."""
    assert _first_difference(engine, monkeypatch, _broken('import json\n', 'import json\n')) is None


@pytest.mark.parametrize('what', SABOTAGES)
def test_sabotage(engine, monkeypatch, what):
    found = _first_difference(engine, monkeypatch, _broken(*SABOTAGES[what]))
    print(what, '->', found)
    assert found is not None, f'nothing above notices: {what}'


def test_sabotage_ids_from_one(engine, monkeypatch):
    """A writer that numbers from 1 meets the nodes that are there."""
    monkeypatch.setattr(bulk_module, 'reserve_node_ids', lambda session, count: [(1, count)])
    with pytest.raises((AssertionError, IntegrityError)):
        test_beside_other_stores_and_their_ids(engine, monkeypatch)


@pytest.mark.parametrize('table', ['reach_out', 'reach_in', 'reach_where', 'reach_family'])
def test_sabotage_a_rebuild_leaves_a_table(engine, monkeypatch, table):
    real_clear = pairsets.PairSets.clear

    def clear(self):
        if table == 'reach_family':
            before = list(self.session.exec(select(pairsets.ReachFamily)))
            kept = [r.model_dump() for r in before]
            real_clear(self)
            if kept:
                self.session.connection().execute(pairsets._FAMILY.insert(), kept)
            self.session.expire_all()
        else:
            name = f'zanzibar_{table}_v2'
            monkeypatch.setattr(pairsets, '_BY_NODE', tuple(
                (t, c) for t, c in ((pairsets._OUT, pairsets._OUT.c.subject_id),
                                    (pairsets._IN, pairsets._IN.c.object_id),
                                    (pairsets._WHERE, pairsets._WHERE.c.subject_id))
                if t.name != name))
            real_clear(self)
    monkeypatch.setattr(pairsets.PairSets, 'clear', clear)
    with pytest.raises((AssertionError, IntegrityError)):
        _rebuild_over_data(engine, monkeypatch)
