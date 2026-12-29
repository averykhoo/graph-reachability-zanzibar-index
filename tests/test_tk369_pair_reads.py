"""Checks and lookups on the compressed pair tables (``graphindex/pairreads.py``) against the
oracle, the set engine and the same store's facts as edge rows, on random worlds, on both
databases; and that a store is never read in the wrong form, nor written in the set form.

Each world is built twice into one database, as rows and as sets, with rows of ids cut small
and statement batches of a few ids, so that answers cross every border. Runs on SQLite, and on
PostgreSQL with ``ZANZIBAR_TEST_DSN``.

Each side's stored counts, and the reads under the lookups, are also held to
``count_referee.py``.

Row: TK-369. Sabotage runs: docs/tk369-pair-reads-2026-12-26.md.
``count_referee.closure`` giving ``(1, 1)`` for every pair (``same_answers and 0``):
``AssertionError: ('referee: pair -> (stored, computed)', {(('...', 'user', '*', 'any'),
('r1', 'doc', 'd2', '')): ((2, 2), (1, 1)), ...``; 6 failed.
"""
from __future__ import annotations

import functools
import itertools
import random
import re
import threading
import warnings
from collections import Counter
from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine, delete, event, text
from sqlmodel import Session, SQLModel, select

from tests import count_referee
from tests.dbengine import another_engine, shared_engine
from tests.oracle import Oracle
from tests.test_bulk_build import _seed_source
from tests.test_lookup_oracle import (_check_graph_forward, _check_graph_reverse,
                                      _declared_types, _names_by_type, _subject_candidates,
                                      _object_candidates, _undeclared_subject)
from tests.test_tk28_streaming_build import FAMILIES, page_graph, world
from tests.test_tk364_pairsets import SMALL
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex
from zanzibar.graphindex import bulk_build as bulk_module
from zanzibar.graphindex import pairreads, pairsets, pairstore
from zanzibar.graphindex import wildcard as wildcard_module
from zanzibar.graphindex.invariants import InvariantViolation, verify_outbox_deltas
from zanzibar.graphindex.models import Edge, IndexStore, Node, ReachIn
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.pairform import ROWS_FORM, SETS_FORM, set_form
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema, parse_schema_ast
from zanzibar.schema.errors import AdmissionRejected
from zanzibar.store import (Store, TupleSource, build_index, open_set_engine,
                            rebuild_index)
from zanzibar.store import build as store_build

pytestmark = pytest.mark.filterwarnings('ignore')

SEEDS = range(3)
#: Questions of each kind asked of a world, at most.
ASKED = 120


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk369.db')
    yield e
    e.dispose()


def _small(patch, *, tiny: bool):
    """Rows of 8 object ids and 16 subject ids; statements of 3 ids."""
    patch.setattr(pairsets, 'LAYOUT', SMALL)
    if tiny:
        patch.setattr(pairreads, 'IDS_PER_STATEMENT', 3)
        patch.setattr(pairreads, 'DENSE_ANSWER', 2)


def _build(session, source, index, *, sets, how=build_index):
    with pytest.MonkeyPatch.context() as patch, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        patch.setattr(store_build, 'bulk_build',
                      functools.partial(bulk_module.bulk_build, pair_sets=sets))
        return how(session, source, index_store_id=index)


class World:
    """One drawn world in one database: stores ``rows`` and ``sets`` built from ``src``, the
    set engine and the oracle over ``src``'s tuples, and the questions to ask."""

    def __init__(self, session, drawn, seed=0, src='src', rows='rows', sets='sets'):
        self.session = session
        self.text, self.owc, tuples = drawn
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.stored = _seed_source(session, src, self.text, self.owc, tuples)
            self.ruleset = parse_openfga_schema(self.text, object_wildcard_shapes=self.owc)
        _build(session, src, rows, sets=False)
        _build(session, src, sets, sets=True)
        self.rows, self.sets = self.index(rows), self.index(sets)
        self.set_engine = open_set_engine(session, src)
        oracle = Oracle(self.text, self.stored)
        self.oc = functools.cache(oracle.check)
        self.ast = parse_schema_ast(self.text)
        names = _names_by_type(tuples)
        r = random.Random(seed)
        every = _subject_candidates(self.ast, names)
        for t, p in sorted({(t, p) for p, t, _ in every}):      # every name, not two
            every += [(p, t, n) for n in sorted(names.get(t, ()))[2:]]
        objects = _object_candidates(self.ast, names)
        for rel, t in sorted({(rel, t) for rel, t, _ in objects}):
            objects += [(rel, t, n) for n in sorted(names.get(t, ()))[2:]]
        self.subjects, self.objects = self._some(r, every), self._some(r, objects)

    def index(self, name, **info):
        idx = WildcardIndex(ReachabilityIndex(self.session, store_id=name),
                            self.ruleset.schema_info)
        if self.ruleset.compiled and self.ruleset.compiled.plans:
            DeltaProcessor(idx, self.ruleset.compiled)
        return idx

    @staticmethod
    def _some(r, questions):
        limit = int(ASKED ** 0.5) * 2
        return questions if len(questions) <= limit else r.sample(questions, limit)


def _keys(widx, result):
    """A lookup result by name: ids differ between the two builds."""
    nodes = widx.idx._load_nodes(result.node_ids | result.excluded_node_ids)

    def named(ids):
        return sorted((nodes[i].type, nodes[i].name, nodes[i].predicate, nodes[i].wildcard)
                      for i in ids)
    return (named(result.node_ids), named(result.excluded_node_ids), sorted(result.markers),
            sorted(result.implicit_keys), sorted(result.implicit_excluded_keys))


def differences(w: World, seen: Counter) -> None:
    """Ask both indexes everything; assert they, the oracle and the set engine agree."""
    types = _declared_types(w.ast)
    for sp, st, sn in w.subjects:
        for rel, ot, on in w.objects:
            want = w.oc(sp, st, sn, rel, ot, on)
            q = (sp, st, sn, rel, ot, on)
            assert w.sets.check(*q) is want, ('sets', q, want)
            assert w.rows.check(*q) is want, ('rows', q, want)
            seen['allow' if want else 'deny'] += 1
            if not _undeclared_subject(w.ast, types, (sp, st, sn)) and on != '*':
                assert w.set_engine.check(*q) is want, ('set engine', q, want)
    for subject in w.subjects:
        got = w.sets.lookup(*subject)
        _check_graph_forward(w.sets, w.ast, w.oc, subject, w.objects, got)
        assert _keys(w.sets, got) == _keys(w.rows, w.rows.lookup(*subject)), subject
        sp, st, sn = subject
        for ot, rel in sorted(w.ast):
            names, everything = w.sets._forward_names(sp, st, sn, ot, rel)
            assert (names, everything) == w.rows._forward_names(sp, st, sn, ot, rel), (
                subject, ot, rel)
            seen['forward names'] += len(names)
            seen['forward everything'] += everything
            for name in sorted({n for _, t, n in w.objects if t == ot and n != '*'}):
                assert (everything or name in names) is w.oc(sp, st, sn, rel, ot, name), (
                    subject, rel, ot, name)
    for rel, ot, on in w.objects:
        got = w.sets.lookup_reverse(rel, ot, on)
        _check_graph_reverse(w.sets, w.oc, w.subjects, (rel, ot, on), got)
        assert _keys(w.sets, got) == _keys(w.rows, w.rows.lookup_reverse(rel, ot, on)), (
            rel, ot, on)
        for t, p in sorted({(t, p) for p, t, _ in w.subjects}):
            answer = w.sets._reverse_names(rel, ot, on, t, p)
            assert answer == w.rows._reverse_names(rel, ot, on, t, p), (rel, ot, on, t, p)
            names, everyone, excluded = answer
            seen['reverse names'] += len(names)
            seen['reverse everyone'] += everyone
            seen['reverse excluded'] += len(excluded)
            for name in sorted({n for q, u, n in w.subjects if (u, q) == (t, p) and n != '*'}):
                listed = name in names or (everyone and name not in excluded)
                assert listed is w.oc(p, t, name, rel, ot, on), (rel, ot, on, t, name, p)
    internals(w, seen)
    assert w.sets.idx.sets_form and not w.rows.idx.sets_form


def internals(w: World, seen: Counter) -> None:
    """The reads under the lookups, on every node and every pair of nodes."""
    by_name, procs, ids = {}, {}, {}
    for side in (w.rows, w.sets):
        nodes = {n.id: n for n in w.session.exec(
            select(Node).where(Node.store_id == side.idx.store_id))}
        by_name[side] = {i: (n.predicate, n.type, n.name, n.wildcard) for i, n in nodes.items()}
        ids[side] = {key: i for i, key in by_name[side].items()}
        procs[side] = side._read_processor() if w.ruleset.compiled and \
            w.ruleset.compiled.plans else DeltaProcessor(side, w.ruleset.compiled)
    assert sorted(ids[w.rows]) == sorted(ids[w.sets])
    want = referee_closure(w, by_name)

    def everywhere(read, computed=None):
        got = [read(side, by_name[side], ids[side]) for side in (w.rows, w.sets)]
        assert got[0] == got[1]
        if computed is not None:
            assert got[0] == computed, ('referee', got[0], computed)
        return got[0]

    keys = sorted(ids[w.rows])
    for key in keys:
        seen['reached'] += len(everywhere(
            lambda s, names, i, key=key: sorted(
                names[x] for x in s.idx.lookup_reachable(i[key])),
            sorted(o for s, o in want if s == key)))
        everywhere(lambda s, names, i, key=key: sorted(
            names[x] for x in s.idx.lookup_reverse(i[key])),
            sorted(s for s, o in want if o == key))
        seen['usersets'] += len(everywhere(lambda s, names, i, key=key: sorted(
            names[x] for x in s.idx._usersets_reaching([i[key]])[i[key]])))
        seen['direct in'] += len(everywhere(lambda s, names, i, key=key: sorted(
            names[x] for x in procs[s]._direct_incoming(i[key])),
            sorted(s for (s, o), (d, _) in want.items() if o == key and d)))
    several = keys[::3]
    everywhere(lambda s, names, i: sorted(
        (names[o], sorted(names[x] for x in found)) for o, found in
        s.idx._usersets_reaching([i[k] for k in several]).items()))
    r = random.Random(len(keys))
    pairs = [(a, b) for a in keys for b in keys]
    for a, b in r.sample(pairs, min(len(pairs), 300)):
        seen['linked'] += everywhere(
            lambda s, names, i, a=a, b=b: s.idx.check_reachable_by_id(i[a], i[b]),
            (a, b) in want)
        seen['direct'] += everywhere(
            lambda s, names, i, a=a, b=b: s.idx.direct_edge_exists_by_id(i[a], i[b]),
            want.get((a, b), (0, 0))[0] > 0)


def referee_closure(w: World, by_name) -> dict:
    """Hold each side's stored counts to ``count_referee.py``; the set form's pairs, by name."""
    held = {}
    for side in (w.sets, w.rows):
        refs = {by_name[side][i]: r for i, r in w.session.exec(
            select(Node.id, Node.reference_count).where(Node.store_id == side.idx.store_id))}
        stored = {(by_name[side][p.subject_id], by_name[side][p.object_id]):
                  (p.direct_edge_count, p.indirect_edge_count)
                  for p in pairstore.iter_pairs(w.session, side.idx.store_id)}
        count_referee.check(stored, refs)
        held[side] = stored
    return held[w.sets]


def _nth_world(family: str, n: int):
    """The ``n``-th world of the family whose schema the compiler takes: it refuses some
    drawn ones, and a case on a refused one would compare nothing."""
    taken = (w for w in map(functools.partial(world, family), range(40)) if w is not None)
    return next(itertools.islice(taken, n, None))


@pytest.mark.parametrize('family', FAMILIES)
@pytest.mark.parametrize('seed', SEEDS)
def test_same_answers(engine, monkeypatch, family, seed):
    """Seeds by turns: small rows; small rows and statements of three ids; the real layout."""
    drawn = _nth_world(family, seed)
    if seed % 3 != 2:
        _small(monkeypatch, tiny=seed % 3 == 1)
    with Session(engine) as s:
        differences(World(s, drawn, seed), Counter())


def test_cycles(engine, monkeypatch):
    _small(monkeypatch, tiny=False)
    with Session(engine) as s:
        differences(World(s, page_graph(1), 1), Counter())


def test_the_worlds_reach_what_they_are_for(engine, monkeypatch):
    """A floor under what the comparisons above can see, over one world of each family and one
    page graph, several stores in one database."""
    _small(monkeypatch, tiny=True)
    seen: Counter = Counter()
    with Session(engine) as s:
        drawn = [world(f, seed) or _nth_world(f, 0)
                 for f, seed in zip(FAMILIES, (1, 0, 1, 0, 1, 0, 1, 0), strict=True)]
        for n, one in enumerate([*drawn, page_graph(1)]):
            differences(World(s, one, n, f'src{n}', f'rows{n}', f'sets{n}'), seen)
    print(dict(seen))
    floors = {'allow': 150, 'deny': 1000, 'forward names': 200, 'forward everything': 1,
              'reverse names': 200, 'reverse everyone': 20, 'reverse excluded': 10,
              'reached': 500, 'usersets': 100, 'direct in': 100, 'linked': 100, 'direct': 20}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}


# --------------------------------------------------------------------------- #
# The form of a store
# --------------------------------------------------------------------------- #

DOCS = '''
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define viewer: [user, group#member]
type doc
  relations
    define parent: [folder]
    define banned: [user, group#member]
    define viewer: [user, user:*, group#member] or viewer from parent
    define can_view: viewer but not banned
'''
FACTS = [('member', 'group', 'a', 'member', 'group', 'b'), ('...', 'user', 'al', 'member', 'group', 'a'),
         ('member', 'group', 'b', 'viewer', 'folder', 'f'), ('...', 'folder', 'f', 'parent', 'doc', '1'),
         ('...', 'user', '*', 'viewer', 'doc', '2'), ('...', 'user', 'al', 'banned', 'doc', '2'),
         ('...', 'user', 'bo', 'viewer', 'doc', '1'), ('member', 'group', 'b', 'banned', 'doc', '3'),
         ('...', 'user', 'bo', 'viewer', 'doc', '3')]
AL = ('...', 'user', 'al', 'can_view', 'doc', '1')
BO = ('...', 'user', 'bo', 'can_view', 'doc', '1')
PLAIN = ('...', 'user', 'al', 'viewer', 'folder', 'f')     # no derived relation: one probe


def docs(session) -> World:
    return World(session, (DOCS, frozenset(), FACTS))


def ask(widx):
    """One answer of each kind: check, both lookups, both bitmaps' names."""
    return ([widx.check(*AL), widx.check(*BO), widx.check('...', 'user', 'al', 'can_view', 'doc', '2'),
             widx.check('member', 'group', 'a', 'viewer', 'folder', 'f')],
            _keys(widx, widx.lookup('...', 'user', 'al')),
            _keys(widx, widx.lookup('member', 'group', 'a')),
            _keys(widx, widx.lookup_reverse('can_view', 'doc', '2')),
            _keys(widx, widx.lookup_reverse('viewer', 'folder', 'f')),
            widx._forward_names('...', 'user', 'al', 'doc', 'viewer'),
            widx._reverse_names('can_view', 'doc', '2', 'user', '...'))


def test_a_wrong_guess_of_the_form_is_corrected(engine):
    with Session(engine) as s:
        w = docs(s)
        right = ask(w.rows)
        assert right[0] == [True, True, False, True] and right[-1][2] == {'al'}
        assert ask(w.sets) == right
        for name in ('rows', 'sets'):
            for read in (lambda i: i.check(*BO), lambda i: i.check(*PLAIN),
                         lambda i: i.lookup('...', 'user', 'al'),
                         lambda i: i.lookup_reverse('viewer', 'folder', 'f'),
                         lambda i: i._forward_names('...', 'user', 'al', 'doc', 'viewer'),
                         lambda i: i._reverse_names('viewer', 'doc', '1', 'user', '...'),
                         lambda i: i.idx.direct_edge_exists_by_id(1, 2),
                         lambda i: i.idx.check_reachable_by_id(1, 2),
                         lambda i: i.idx.lookup_reachable(1),
                         lambda i: i.idx.lookup_reverse(1),
                         lambda i: i.idx._usersets_reaching([1]),
                         lambda i: i._read_processor()._direct_incoming(1)):
                wrong = w.index(name)
                wrong.idx.sets_form = name == 'rows'
                read(wrong)
                assert wrong.idx.sets_form is (name == 'sets'), name
            wrong = w.index(name)
            wrong.idx.sets_form = name == 'rows'
            assert ask(wrong) == right


def test_an_index_that_outlives_a_rebuild(engine):
    """The guess was right once: after a rebuild into the other form each read says so."""
    with Session(engine) as s:
        w = docs(s)
        right = ask(w.sets)
        for sets in (False, True, False):
            _build(s, 'src', 'sets', sets=sets, how=rebuild_index)
            assert ask(w.sets) == right and w.sets.idx.sets_form is sets


@contextmanager
def _statements(session):
    seen: list[str] = []

    def heard(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    event.listen(session.get_bind(), 'before_cursor_execute', heard)
    try:
        yield seen
    finally:
        event.remove(session.get_bind(), 'before_cursor_execute', heard)


def _on_pairs(statements):
    return [q for q in statements
            if re.search(r'zanzibar_(edge|reach_out|reach_in|reach_where)_v2\b', q)]


@pytest.mark.parametrize('name', ['rows', 'sets'])
def test_one_statement_on_pairs(engine, name):
    """A check, and each lookup of one shape, reads the pairs by ONE statement, so it is the
    state of one moment; a rows store sends no statement that names a pair-set table."""
    with Session(engine) as s:
        w = docs(s)
        side = w.index(name)
        side.idx.sets_form = name == 'sets'
        for read in (lambda: side.check(*BO), lambda: side.check('...', 'user', 'al', 'viewer', 'folder', 'f'),
                     lambda: side._forward_names('...', 'user', 'al', 'doc', 'viewer'),
                     lambda: side._forward_names('...', 'user', 'al', 'doc', 'can_view'),
                     lambda: side._reverse_names('viewer', 'doc', '1', 'user', '...'),
                     lambda: side._reverse_names('can_view', 'doc', '2', 'user', '...')):
            with _statements(s) as seen:
                read()
            assert len(_on_pairs(seen)) == 1, seen
            if name == 'rows':
                assert not [q for q in seen if 'zanzibar_reach' in q]


def _everything(session):
    out = {}
    for table in SQLModel.metadata.sorted_tables:
        if table.name.startswith('zanzibar_'):
            out[table.name] = sorted(map(repr, session.connection().execute(table.select())))
    return out


def test_a_write_to_the_set_form_answers_as_the_rows_do(engine):
    with Session(engine) as s:
        w = docs(s)
        s.commit()
        for name, write in {
            'add_tuple': lambda g: g.add_tuple('...', 'user', 'zz', 'viewer', 'doc', '1'),
            'remove_tuple': lambda g: g.remove_tuple('...', 'user', 'bo', 'viewer', 'doc', '1'),
            'remove_node': lambda g: g.remove_node('...', 'user', 'al'),
            'add_edge': lambda g: g.idx.add_edge('...', 'user', 'zz', 'viewer', 'doc', '1'),
            'add_edge_by_id': lambda g: g.idx.add_edge_by_id(*g.idx.resolve_node_ids(
                [('...', 'user', 'al', ''), ('viewer', 'doc', '1', '')]).values()),
            'remove_edge': lambda g: g.idx.remove_edge('...', 'user', 'bo', 'viewer', 'doc', '1'),
            'cascade': lambda g: g._read_processor().run_cascade(outbox_watermark(s, g.idx.store_id)),
            'reconcile': lambda g: g._read_processor().reconcile('doc', 'can_view', '1'),
            'backfill': lambda g: g.backfill(),
        }.items():
            said = []
            for side in (w.rows, w.sets):
                try:
                    write(side)
                    said.append('written')
                except AdmissionRejected as exc:
                    said.append(type(exc).__name__)
            assert said[0] == said[1], (name, said)
            assert ask(w.sets) == ask(w.rows), name
            assert not s.connection().execute(_edges_of(w.sets)).all(), name
            s.rollback()


def _edges_of(widx):
    return select(Edge.__table__.c.id).where(Edge.__table__.c.store_id == widx.idx.store_id)


def _sets_store(session, *, paranoia=None, sync=True) -> Store:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        _seed_source(session, 'src', DOCS, frozenset(), FACTS)
    _build(session, 'src', 'src', sets=True)
    return Store(session, 'src', paranoia=paranoia, sync=sync)


# Not ``full``: the whole-store audit reads edge rows, so it refuses this form at a commit
# (row G8 of the breakdown).
@pytest.mark.parametrize('paranoia', [0, 'residue'])
def test_a_store_of_the_set_form_takes_writes(engine, paranoia):
    with Session(engine) as s:
        store = _sets_store(s, paranoia=paranoia)
        assert store.check('user:bo', 'can_view', 'doc:1')
        store.remove_tuple('user:bo', 'viewer', 'doc:1')
        store.add_tuple('user:zz', 'viewer', 'doc:1')
        assert not store.check('user:bo', 'can_view', 'doc:1')
        assert store.check('user:zz', 'can_view', 'doc:1')
        assert s.get(IndexStore, 'src').description == SETS_FORM


def test_an_async_store_of_the_set_form_catches_up(engine):
    with Session(engine) as s:
        store = _sets_store(s, sync=False)
        assert store.check('user:bo', 'can_view', 'doc:1')
        store.remove_tuple('user:bo', 'viewer', 'doc:1')            # only the log
        assert store.catch_up() == 1
        assert not store.index_stalled
        assert not store.check('user:bo', 'can_view', 'doc:1')
        assert 'doc:1' not in repr(store.lookup('user:bo'))
        rebuild_index(s, 'src')
        assert s.get(IndexStore, 'src').description == SETS_FORM
        store = Store(s, 'src')
        assert not store.check('user:bo', 'can_view', 'doc:1')


@pytest.mark.parametrize('bulk', [True, False])
def test_rebuild_of_a_set_store_marked_back_returns_it_to_rows(engine, bulk):
    """The rows mark is the tests' way back; a rebuild goes by it."""
    with Session(engine) as s:
        _sets_store(s)
        set_form(s, 'src', sets=False)
        s.commit()
        rebuild_index(s, 'src', bulk=bulk)
        assert s.get(IndexStore, 'src').description == ROWS_FORM
        assert s.execute(select(Edge.id).where(Edge.store_id == 'src').limit(1)).first()
        store = Store(s, 'src')
        assert store.check('user:al', 'can_view', 'doc:1')
        store.remove_tuple('user:al', 'member', 'group:a')
        assert not store.check('user:al', 'can_view', 'doc:1')


def test_the_mark_of_an_uncommitted_build_is_seen_by_a_waiting_writer(engine):
    """A writer that waits for the lock of a build into the set form reads the mark that build
    made: on PostgreSQL the locking statement returns the row as committed. A writer that went
    by an older row would find nodes under no mark and write rows beside the sets."""
    with Session(engine) as s:
        s.add(IndexStore(id='late'))
        s.commit()
    other = another_engine(engine)
    outcome: list = []

    def write():
        with Session(other) as t:
            index = ReachabilityIndex(t, store_id='late')
            try:
                index.add_edge('...', 'user', 'late', 'viewer', 'doc', '1')
                t.commit()
                outcome.append('written')
            except Exception as exc:                            # noqa: BLE001
                outcome.append(repr(exc))

    with Session(engine) as s:
        held = ReachabilityIndex(s, store_id='late')
        held.add_edge('...', 'user', 'early', 'viewer', 'doc', '1')
        writer = threading.Thread(target=write)
        writer.start()
        writer.join(1.0)
        assert writer.is_alive(), outcome                       # it waits for the lock
        s.commit()
        writer.join(60)
    other.dispose()
    assert outcome == ['written']
    with Session(engine) as s:
        assert not s.connection().execute(select(Edge.__table__.c.id).where(
            Edge.__table__.c.store_id == 'late')).all()
        assert ReachabilityIndex(s, store_id='late').check_reachable(
            '...', 'user', 'late', 'viewer', 'doc', '1')


# --------------------------------------------------------------------------- #
# Commits that land during a lookup
# --------------------------------------------------------------------------- #

@contextmanager
def _sees_commits(engine):
    """A session whose statements each see the latest commit: PostgreSQL at READ COMMITTED,
    and SQLite as a caller gets it, with no transaction around the reads."""
    own = create_engine(engine.url) if engine.dialect.name == 'sqlite' else engine
    with Session(own) as s:
        yield s
    if own is not engine:
        own.dispose()


def _revoke_and_rebuild(engine, sets):
    """From another process: bo's tuple on doc:1 goes, and the index is built again."""
    other = another_engine(engine)
    with Session(other) as t:
        TupleSource(t, 'src').remove('...', 'user', 'bo', 'viewer', 'doc', '1')
        t.commit()
        _build(t, 'src', 'sets', sets=sets, how=rebuild_index)
    other.dispose()


@pytest.mark.parametrize('into_sets', [True, False])
@pytest.mark.parametrize('surface', ['forward', 'reverse'])
def test_a_commit_between_the_pairs_and_the_names(engine, monkeypatch, surface, into_sets):
    """The ids of one build are named after another replaced it: all is read again, and the
    answer is the new state, not the old one with names missing."""
    with Session(engine) as s:
        w = docs(s)
        s.commit()
    with _sees_commits(engine) as s:
        w.session = s
        w.sets = w.index('sets')
        real, done = pairreads.names_of, []

        def late(*args):
            if not done:
                done.append(True)
                _revoke_and_rebuild(engine, into_sets)
            return real(*args)

        monkeypatch.setattr(pairreads, 'names_of', late)
        if surface == 'forward':
            names, _ = w.sets._forward_names('...', 'user', 'bo', 'doc', 'viewer')
            assert names == {'2', '3'}
        else:
            names, _, _ = w.sets._reverse_names('viewer', 'doc', '1', 'user', '...')
            assert names == {'al'}
        assert done


@pytest.mark.parametrize('into_sets', [True, False])
def test_a_commit_during_a_userset_lookup(engine, monkeypatch, into_sets):
    """A lookup that takes many reads is made again when a commit landed among them."""
    with Session(engine) as s:
        w = docs(s)
        s.commit()
    with _sees_commits(engine) as s:
        w.session = s
        w.sets = w.index('sets')
        assert w.sets.lookup_reverse('viewer', 'doc', '1').node_ids
        real, done = wildcard_module.WildcardIndex._collect_residue_memberships, []

        def late(self, *args):
            # after the closure is read, before the residues and the own-object checks
            if not done:
                done.append(True)
                _revoke_and_rebuild(engine, into_sets)
            return real(self, *args)

        monkeypatch.setattr(wildcard_module.WildcardIndex, '_collect_residue_memberships', late)
        result = w.sets.lookup('member', 'group', 'a')
        assert done
        monkeypatch.undo()
        fresh = w.index('sets')
        assert _keys(w.sets, result) == _keys(fresh, fresh.lookup('member', 'group', 'a'))


# --------------------------------------------------------------------------- #
# Another store's ids, a session without a transaction, and what is not audited
# --------------------------------------------------------------------------- #

def test_another_stores_ids_answer_nothing(engine):
    """Node ids are one series for every store and the pair tables have no store column: a
    store asked for another's ids must find nothing, one id foreign or both."""
    with Session(engine) as s:
        w = docs(s)
        _build(s, 'src', 'sets2', sets=True)
        _build(s, 'src', 'rows2', sets=False)
        keys = [('...', 'user', 'al', ''), ('member', 'group', 'a', '')]     # a direct pair

        def ids(side):
            got = side.idx.resolve_node_ids(keys)
            return got[keys[0]], got[keys[1]]

        sides = {name: w.index(name) for name in ('rows', 'sets', 'rows2', 'sets2')}
        for side in sides.values():
            a, f = ids(side)
            assert side.idx.check_reachable_by_id(a, f) and side.idx.lookup_reachable(a)
            assert side.idx.direct_edge_exists_by_id(a, f)
        for asked, side in sides.items():
            side.idx.sets_form = asked.startswith('sets')
            own_a, own_f = ids(side)
            proc = side._read_processor()
            for other, theirs in sides.items():
                if other == asked:
                    continue
                a, f = ids(theirs)
                for subject, obj in ((a, f), (a, own_f), (own_a, f)):
                    q = (asked, other, subject, obj)
                    assert not side.idx.check_reachable_by_id(subject, obj), q
                    assert not side.idx.direct_edge_exists_by_id(subject, obj), q
                assert side.idx.lookup_reachable(a) == set(), (asked, other)
                assert side.idx.lookup_reverse(f) == set(), (asked, other)
                assert side.idx._usersets_reaching([f]) == {f: {}}, (asked, other)
                assert proc._direct_incoming(f) == [], (asked, other)


def test_a_dense_answer_is_named_without_a_transaction(engine, monkeypatch):
    """PostgreSQL has no server-side cursor outside a transaction."""
    monkeypatch.setattr(pairreads, 'DENSE_ANSWER', 1)
    with Session(engine) as s:
        w = docs(s)
        want = w.rows._forward_names('...', 'user', 'al', 'doc', 'viewer')
        assert len(want[0]) > pairreads.DENSE_ANSWER
        s.commit()
    with Session(engine.execution_options(isolation_level='AUTOCOMMIT')) as s:
        w.session = s
        side = w.index('sets')
        with _statements(s) as seen:
            assert side._forward_names('...', 'user', 'al', 'doc', 'viewer') == want
        assert any(q.startswith('select id, name from zanzibar_node_v2') for q in seen), seen


def test_an_audit_of_the_outbox_reads_the_set_form(engine):
    """It passes on both forms, and never passes on a set store it could not read: with every
    pair gone it refuses (until TK-371 it refused every set store)."""
    with Session(engine) as s:
        docs(s)
        verify_outbox_deltas(s, 'rows', 0, verify_all=True)
        verify_outbox_deltas(s, 'sets', 0, verify_all=True)
        mine = select(Node.id).where(Node.store_id == 'sets')
        s.execute(delete(ReachIn).where(ReachIn.object_id.in_(mine)))
        with pytest.raises(InvariantViolation, match='no pair is stored'):
            verify_outbox_deltas(s, 'sets', 0, verify_all=True)


def test_a_residue_grant_to_one_subject(engine):
    """``upos`` grants a subject the stars of a residue do not cover, and overrides ``neg``."""
    with Session(engine) as s:
        side = docs(s).sets
        other, star = '[["group", "member"]]', '[["user", "..."]]'
        residues = [('plain', '[]', '[]', '[5]', 5), ('other-star', other, '[]', '[5]', 5),
                    ('refused', star, '[5]', '[]', 5), ('granted-back', star, '[5]', '[5]', 5),
                    ('covered', star, '[]', '[]', 5), ('not-mine', '[]', '[]', '[6]', 5)]
        assert side._granted_by_residues('user', '...', residues) == {
            'plain', 'other-star', 'granted-back', 'covered'}


def test_a_chunk_that_holds_nothing_is_refused(engine):
    """``reach_where`` names a chunk that ``reach_out`` does not have: the store is damaged and
    the answer would be short."""
    with Session(engine) as s:
        w = docs(s)
        al = w.sets.idx.resolve_node_ids([('...', 'user', 'al', '')])[('...', 'user', 'al', '')]
        assert w.sets._forward_names('...', 'user', 'al', 'doc', 'viewer')[0]
        s.execute(text('delete from zanzibar_reach_out_v2 where subject_id = :s'), {'s': al})
        with pytest.raises(InvariantViolation, match='holds nothing'):
            w.sets._forward_names('...', 'user', 'al', 'doc', 'viewer')
