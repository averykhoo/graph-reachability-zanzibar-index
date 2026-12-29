"""Checks and lookups on the compressed pair tables (``graphindex/pairreads.py``) against the
oracle, the set engine and a closure computed from the stored direct edges, on random worlds, on
both databases.

Each world is built into one database, with rows of ids cut small and statement batches of a few
ids, so that answers cross every border. Runs on SQLite, and on PostgreSQL with
``ZANZIBAR_TEST_DSN``. The stored counts, and the reads under the lookups, are held to
``count_referee.py``.

Row: TK-369; the second side was the edge-row form until TK-372. Sabotage runs:
docs/tk369-pair-reads-2026-12-26.md.

SABOTAGE, 2026-12-29: each alone:
* a check testing the neighbouring bit: ``27 failed, 11 passed``
* ``has`` answering False: ``27 failed, 11 passed``
* a residue's ``neg`` not subtracted: ``6 failed, 32 passed``
* the reverse sets by subject not read: ``9 failed, 29 passed``
"""
from __future__ import annotations

import functools
import itertools
import random
import re
import warnings
from collections import Counter
from contextlib import contextmanager

import pytest
from pyroaring import BitMap
from sqlalchemy import create_engine, delete, event, text
from sqlmodel import Session, select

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
from zanzibar.graphindex import pairreads, pairsets, pairstore
from zanzibar.graphindex import wildcard as wildcard_module
from zanzibar.graphindex.invariants import InvariantViolation, verify_outbox_deltas
from zanzibar.graphindex.models import Node, ReachIn
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema, parse_schema_ast
from zanzibar.store import (Store, TupleSource, build_index, open_set_engine,
                            rebuild_index)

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


def _build(session, source, index, *, how=build_index):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return how(session, source, index_store_id=index)


class World:
    """One drawn world in one database: the index ``sets`` built from ``src``, the set engine
    and the oracle over ``src``'s tuples, and the questions to ask."""

    def __init__(self, session, drawn, seed=0, src='src', sets='sets'):
        self.session = session
        self.text, self.owc, tuples = drawn
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.stored = _seed_source(session, src, self.text, self.owc, tuples)
            self.ruleset = parse_openfga_schema(self.text, object_wildcard_shapes=self.owc)
        _build(session, src, sets)
        self.sets = self.index(sets)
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
    """Ask the index everything; assert it, the oracle and the set engine agree."""
    types = _declared_types(w.ast)
    for sp, st, sn in w.subjects:
        for rel, ot, on in w.objects:
            want = w.oc(sp, st, sn, rel, ot, on)
            q = (sp, st, sn, rel, ot, on)
            assert w.sets.check(*q) is want, (q, want)
            seen['allow' if want else 'deny'] += 1
            if not _undeclared_subject(w.ast, types, (sp, st, sn)) and on != '*':
                assert w.set_engine.check(*q) is want, ('set engine', q, want)
    for subject in w.subjects:
        got = w.sets.lookup(*subject)
        _check_graph_forward(w.sets, w.ast, w.oc, subject, w.objects, got)
        sp, st, sn = subject
        for ot, rel in sorted(w.ast):
            names, everything = w.sets._forward_names(sp, st, sn, ot, rel)
            seen['forward names'] += len(names)
            seen['forward everything'] += everything
            for name in sorted({n for _, t, n in w.objects if t == ot and n != '*'}):
                assert (everything or name in names) is w.oc(sp, st, sn, rel, ot, name), (
                    subject, rel, ot, name)
    for rel, ot, on in w.objects:
        got = w.sets.lookup_reverse(rel, ot, on)
        _check_graph_reverse(w.sets, w.oc, w.subjects, (rel, ot, on), got)
        for t, p in sorted({(t, p) for p, t, _ in w.subjects}):
            names, everyone, excluded = w.sets._reverse_names(rel, ot, on, t, p)
            seen['reverse names'] += len(names)
            seen['reverse everyone'] += everyone
            seen['reverse excluded'] += len(excluded)
            for name in sorted({n for q, u, n in w.subjects if (u, q) == (t, p) and n != '*'}):
                listed = name in names or (everyone and name not in excluded)
                assert listed is w.oc(p, t, name, rel, ot, on), (rel, ot, on, t, name, p)
    internals(w, seen)


def internals(w: World, seen: Counter) -> None:
    """The reads under the lookups, on every node and every pair of nodes, against the closure
    of the stored direct edges."""
    side = w.sets
    nodes = {n.id: n for n in w.session.exec(
        select(Node).where(Node.store_id == side.idx.store_id))}
    names = {i: (n.predicate, n.type, n.name, n.wildcard) for i, n in nodes.items()}
    ids = {key: i for i, key in names.items()}
    proc = side._read_processor() if w.ruleset.compiled and \
        w.ruleset.compiled.plans else DeltaProcessor(side, w.ruleset.compiled)
    want = referee_closure(w, names)

    def named(found):
        return sorted(names[x] for x in found)

    keys = sorted(ids)
    for key in keys:
        reached = named(side.idx.lookup_reachable(ids[key]))
        assert reached == sorted(o for s, o in want if s == key), key
        seen['reached'] += len(reached)
        sources = sorted(s for s, o in want if o == key)
        assert named(side.idx.lookup_reverse(ids[key])) == sources, key
        usersets = named(side.idx._usersets_reaching([ids[key]])[ids[key]])
        assert usersets == [s for s in sources if s[0] != '...'], key
        seen['usersets'] += len(usersets)
        direct = named(proc._direct_incoming(ids[key]))
        assert direct == sorted(s for (s, o), (d, _) in want.items() if o == key and d), key
        seen['direct in'] += len(direct)
    several = keys[::3]
    together = side.idx._usersets_reaching([ids[k] for k in several])
    assert {names[o]: named(found) for o, found in together.items()} == {
        k: sorted(s for s, o in want if o == k and s[0] != '...') for k in several}
    r = random.Random(len(keys))
    pairs = [(a, b) for a in keys for b in keys]
    for a, b in r.sample(pairs, min(len(pairs), 300)):
        linked = side.idx.check_reachable_by_id(ids[a], ids[b])
        assert linked == ((a, b) in want), (a, b)
        seen['linked'] += linked
        direct = side.idx.direct_edge_exists_by_id(ids[a], ids[b])
        assert direct == (want.get((a, b), (0, 0))[0] > 0), (a, b)
        seen['direct'] += direct


def referee_closure(w: World, names) -> dict:
    """Hold the stored counts to ``count_referee.py``; the pairs, by name."""
    refs = {names[i]: r for i, r in w.session.exec(
        select(Node.id, Node.reference_count).where(Node.store_id == w.sets.idx.store_id))}
    stored = {(names[p.subject_id], names[p.object_id]):
              (p.direct_edge_count, p.indirect_edge_count)
              for p in pairstore.iter_pairs(w.session, w.sets.idx.store_id)}
    count_referee.check(stored, refs)
    return stored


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
            differences(World(s, one, n, f'src{n}', f'sets{n}'), seen)
    print(dict(seen))
    floors = {'allow': 150, 'deny': 1000, 'forward names': 200, 'forward everything': 1,
              'reverse names': 200, 'reverse everyone': 20, 'reverse excluded': 10,
              'reached': 500, 'usersets': 100, 'direct in': 100, 'linked': 100, 'direct': 20}
    assert {k: seen[k] for k, v in floors.items() if seen[k] < v} == {}


# --------------------------------------------------------------------------- #
# Statements and writes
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
            if re.search(r'zanzibar_reach_(out|in|where)_v2\b', q)]


def test_one_statement_on_pairs(engine):
    """A check, and each lookup of one shape, reads the pairs by ONE statement, so it is the
    state of one moment."""
    with Session(engine) as s:
        side = docs(s).sets
        for read in (lambda: side.check(*BO), lambda: side.check('...', 'user', 'al', 'viewer', 'folder', 'f'),
                     lambda: side._forward_names('...', 'user', 'al', 'doc', 'viewer'),
                     lambda: side._forward_names('...', 'user', 'al', 'doc', 'can_view'),
                     lambda: side._reverse_names('viewer', 'doc', '1', 'user', '...'),
                     lambda: side._reverse_names('can_view', 'doc', '2', 'user', '...')):
            with _statements(s) as seen:
                read()
            assert len(_on_pairs(seen)) == 1, seen


def _sets_store(session, *, paranoia=None, sync=True) -> Store:
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        _seed_source(session, 'src', DOCS, frozenset(), FACTS)
    _build(session, 'src', 'src')
    return Store(session, 'src', paranoia=paranoia, sync=sync)


@pytest.mark.parametrize('paranoia', [0, 'residue'])
def test_a_built_store_takes_writes(engine, paranoia):
    with Session(engine) as s:
        store = _sets_store(s, paranoia=paranoia)
        assert store.check('user:bo', 'can_view', 'doc:1')
        store.remove_tuple('user:bo', 'viewer', 'doc:1')
        store.add_tuple('user:zz', 'viewer', 'doc:1')
        assert not store.check('user:bo', 'can_view', 'doc:1')
        assert store.check('user:zz', 'can_view', 'doc:1')


def test_an_async_built_store_catches_up(engine):
    with Session(engine) as s:
        store = _sets_store(s, sync=False)
        assert store.check('user:bo', 'can_view', 'doc:1')
        store.remove_tuple('user:bo', 'viewer', 'doc:1')            # only the log
        assert store.catch_up() == 1
        assert not store.index_stalled
        assert not store.check('user:bo', 'can_view', 'doc:1')
        assert 'doc:1' not in repr(store.lookup('user:bo'))
        rebuild_index(s, 'src')
        store = Store(s, 'src')
        assert not store.check('user:bo', 'can_view', 'doc:1')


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


def _revoke_and_rebuild(engine):
    """From another process: bo's tuple on doc:1 goes, and the index is built again."""
    other = another_engine(engine)
    with Session(other) as t:
        TupleSource(t, 'src').remove('...', 'user', 'bo', 'viewer', 'doc', '1')
        t.commit()
        _build(t, 'src', 'sets', how=rebuild_index)
    other.dispose()


@pytest.mark.parametrize('surface', ['forward', 'reverse'])
def test_a_commit_between_the_pairs_and_the_names(engine, monkeypatch, surface):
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
                _revoke_and_rebuild(engine)
            return real(*args)

        monkeypatch.setattr(pairreads, 'names_of', late)
        if surface == 'forward':
            names, _ = w.sets._forward_names('...', 'user', 'bo', 'doc', 'viewer')
            assert names == {'2', '3'}
        else:
            names, _, _ = w.sets._reverse_names('viewer', 'doc', '1', 'user', '...')
            assert names == {'al'}
        assert done


def test_a_commit_during_a_userset_lookup(engine, monkeypatch):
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
                _revoke_and_rebuild(engine)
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
        _build(s, 'src', 'sets2')
        keys = [('...', 'user', 'al', ''), ('member', 'group', 'a', '')]     # a direct pair

        def ids(side):
            got = side.idx.resolve_node_ids(keys)
            return got[keys[0]], got[keys[1]]

        sides = {name: w.index(name) for name in ('sets', 'sets2')}
        for side in sides.values():
            a, f = ids(side)
            assert side.idx.check_reachable_by_id(a, f) and side.idx.lookup_reachable(a)
            assert side.idx.direct_edge_exists_by_id(a, f)
        for asked, side in sides.items():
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
        want = w.sets._forward_names('...', 'user', 'al', 'doc', 'viewer')
        assert len(want[0]) > pairreads.DENSE_ANSWER
        s.commit()
    with Session(engine.execution_options(isolation_level='AUTOCOMMIT')) as s:
        w.session = s
        side = w.index('sets')
        with _statements(s) as seen:
            assert side._forward_names('...', 'user', 'al', 'doc', 'viewer') == want
        assert any(q.startswith('select id, name from zanzibar_node_v2') for q in seen), seen


def test_an_audit_of_the_outbox_reads_the_pairs(engine):
    """It never passes on a store it could not read: with every pair gone it refuses."""
    with Session(engine) as s:
        docs(s)
        verify_outbox_deltas(s, 'sets', 0, verify_all=True)
        mine = select(Node.id).where(Node.store_id == 'sets')
        s.execute(delete(ReachIn).where(ReachIn.object_id.in_(mine)))
        with pytest.raises(InvariantViolation, match='no pair is stored'):
            verify_outbox_deltas(s, 'sets', 0, verify_all=True)


def test_a_residue_grant_to_one_subject():
    """``upos`` grants a subject the stars of a residue do not cover, and overrides ``neg``.

    Sabotage (2026-12-29, each alone): ``_Grants.into`` without ``& ~neg``, ``assert BitMap([1, 2, 3, 4,
    5]) == BitMap([1, 2, 4, 5])``; without ``upos``, ``assert BitMap([5]) == BitMap([1, 2, 4, 5])``.
    """
    bits = lambda *objects: pairsets.encode_bits(sum(1 << o for o in objects))
    every = bits(1, 2, 3, 4, 5, 6)          # the family; object 6 names another subject only
    grants, found = pairreads._Grants(), BitMap()
    grants.add(2, 0, bits(3, 4, 5), every, None)                   # the star covers the subject
    grants.add(3, 0, bits(3, 4), every, bits(1, 2, 4))             # its ``neg``, then ``upos``
    grants.into(found)
    assert found == BitMap([1, 2, 4, 5])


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
