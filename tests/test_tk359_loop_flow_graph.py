"""``SetEngine``'s flow graph keeps only loop-capable edges and admits exactly what the whole
graph admits (TK-359; the rule is ``setengine/engine.py::_loop_shapes``).

``WholeGraph`` below is the referee: the flow graph of every tuple's every edge, as it was
before the cut. Each write is asked of both engines and must give the same result or the same
exception type and message; the graph index is asked too where it can follow. After each step
the built cut graph must equal the whole graph filtered to the loop-capable shapes, down to the
shape index that the ``w_all`` bridges walk.
"""
# Sabotage evidence, TK-359 (2026-12-26), each alone in a copy of the tree; the control is
# ``58 passed``. In ``setengine/engine.py``:
#   only the raw edge of a family in ``_loop_shapes`` (the ``from`` target shapes left out):
#     red, "add_tuple ('...', 'folder', 'folder1', 'parent', 'folder', 'folder2'): cut True,
#     whole (AdmissionRejected, 'tuple ... would create a cycle ...')"
#   bridges: wildcard restrictions skipped in ``_loop_shapes``: red, "add_tuple ('member',
#     'team', 't2', 'member', 'group', 'g4'): cut True, whole (... would create a cycle ...)"
#   bridges: the star object left out of the lazy build: red, "add_tuple ('viewer', 'folder',
#     'f2', 'member', 'group', 'g2'): cut True, whole (... would create a cycle ...)"
#   bridges: no w_any step / no w_all step in ``_flow_reaches`` (both engines share the walk,
#     so only the graph runs see it): red, "set engines True, graph index accepted=False"
#   cut on add and not on remove: red, "the cut graph is not the whole graph filtered"
#   bare subjects skipped by the lazy build: red, the same words
#   no cut in ``_loop_edges``: red, test_the_first_write_reads_the_loop_capable_tuples_only
# The undeclared-tuple tests, each alone (``-k undeclared``, control ``4 passed``):
#   no family filter in ``_stored_edges``: ``3 failed, 1 passed``, "AdmissionRejected: tuple
#     folder:f#viewer member group:g matches no declared type restriction for group#member"
#   the lazy build asking the RuleSet of every family it reads: ``2 failed, 2 passed``, the
#     same words
#   ``_apply_add`` (the undo) past ``_stored_edges``: ``2 failed, 2 passed``,
#     "SetEngineStateLost: the set engine of store 'narrowed2' has no usable in-memory state"
#   ``_apply_remove`` past ``_stored_edges``: ``2 failed, 2 passed``, the first words
from __future__ import annotations

import itertools
import random
import warnings
from collections import Counter
from itertools import chain
from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, create_engine

from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.test_bitmap_admission import _fixed_worlds, _junk, _random_schema
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.test_matrix import GraphBackend
from zanzibar.schema import (AdmissionRejected, parse_openfga_schema, parse_schema_ast,
                             unparse_schema_ast)
from zanzibar.schema.syntax import _iter_directs
from zanzibar.setengine import SetEngine
from zanzibar.setengine.setops import ALL_SETOPS

FIXTURES = Path(__file__).resolve().parent / 'fga_schemas'


class WholeGraph(SetEngine):
    """The referee: every derived edge of every stored tuple, no cut."""

    def _loop_edges(self, pairs):
        return [self._flow_pair(u, v) for u, v in pairs if u != v]

    def _stored_edges(self, *raw, pairs=None):
        return self._loop_edges(self._derived_pairs(*raw) if pairs is None else pairs)

    def _ensure_flow_graph(self):
        if self._flow_built:
            return
        self._flow_built = True
        for object_id, ns in self.node_sets.items():
            o_type, o_name, relation = self.interner.key(object_id)
            for subject_id in chain(ns.entities, ns.usersets):
                s_type, s_name, s_pred = self.interner.key(subject_id)
                for u, v in self._derived_pairs(s_pred, s_type, s_name, relation,
                                                o_type, o_name):
                    if u != v:
                        self._flow_add_edge(*self._flow_pair(u, v))


@pytest.fixture(scope='module')
def db():
    engine = create_engine('sqlite://')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
        session.rollback()
    engine.dispose()


def _expected_cut(whole: SetEngine, cut: SetEngine):
    """The whole graph filtered to the cut engine's loop-capable shape pairs."""
    edges = {(u, v): n for (u, v), n in whole._edge_count.items()
             if ((u[0], u[2]), (v[0], v[2])) in cut._loop_steps}
    adj, refs, shapes = {}, Counter(), {}
    for u, v in edges:
        adj.setdefault(u, set()).add(v)
        if cut._maintain_shape_index:
            refs.update(key for key in (u, v) if len(key) == 3)
    for key in refs:
        shapes.setdefault((key[0], key[2]), set()).add(key)
    return edges, adj, dict(refs), shapes


def _built(se: SetEngine):
    return (dict(se._edge_count), {u: set(vs) for u, vs in se._flow_adj.items() if vs},
            dict(se._flow_node_refs), {k: set(v) for k, v in se._shape_nodes.items()})


def _outcome(call, *raw):
    try:
        return call(*raw)
    except ValueError as exc:
        return type(exc), str(exc)


def _is_cycle(outcome) -> bool:
    return isinstance(outcome, tuple) and 'would create a cycle' in outcome[1]


_numbers = itertools.count()


class Pair:
    """The cut engine and the referee side by side on one session, and optionally the graph
    index. ``graph`` drives commit every write; the others commit and roll back at random."""

    def __init__(self, session, schema, owc=frozenset(), ops=ALL_SETOPS[0], context='',
                 graph=False):
        n = next(_numbers)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')             # UnprovenExtensionWarning
            self.cut = SetEngine(session, f'cut{n}', schema, object_wildcard_shapes=owc,
                                 ops=ops)
            self.whole = WholeGraph(session, f'whole{n}', schema, object_wildcard_shapes=owc,
                                    ops=ops)
            self.graph = GraphBackend(schema, owc, paranoia=False) if graph else None
        self.session = session
        self.context = f'{context}, shapes {sorted(owc)}\n{schema}'
        self.present: set[tuple] = set()
        self.log: list = []
        self.counts: Counter = Counter()

    def _where(self, what):
        return f'{what}\nwrites: {self.log}\n{self.context}'

    def write(self, op, raw):
        self.log.append((op, raw))
        call = 'add_tuple' if op == 'add' else 'remove_tuple'
        got = _outcome(getattr(self.cut, call), *raw)
        want = _outcome(getattr(self.whole, call), *raw)
        assert got == want, self._where(f'{call} {raw}: cut {got!r}, whole {want!r}')
        if want is True:
            self.present.add(raw)
        elif want is None:
            self.present.discard(raw)
        if isinstance(want, tuple):
            self.counts['cycle' if _is_cycle(want) else 'refused'] += 1
        else:
            self.counts[{True: 'added', False: 'duplicate', None: 'removed'}[want]] += 1
        if self.graph is not None and (want is True or want is None or _is_cycle(want)):
            said = self.graph.apply(raw, op)
            assert said is (not _is_cycle(want)), self._where(
                f'{call} {raw}: set engines {want!r}, graph index accepted={said}')
            self.counts['graph asked'] += 1
        self.compare()
        return want

    def compare(self):
        if self.cut._flow_built:
            self.whole._ensure_flow_graph()
            assert _built(self.cut) == _expected_cut(self.whole, self.cut), \
                self._where('the cut graph is not the whole graph filtered')
            self.counts['graphs compared'] += 1

    def rebuild(self):
        self.log.append('rebuild')
        self.cut.rebuild()
        self.whole.rebuild()
        self.counts['rebuild'] += 1


def _drive(session, schema, pool, rng, ops, context, owc=frozenset(), steps=40,
           graph=False) -> Counter:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            parse_openfga_schema(schema, object_wildcard_shapes=owc)
    except ValueError:                                  # refused by every backend alike
        return Counter({'schema refused': 1})
    pair = Pair(session, schema, owc, ops, context, graph)
    if rng.random() < .5:
        pair.cut._ensure_flow_graph()           # half the stores maintain it from the start
    kept: set[tuple] = set()                    # what a rollback goes back to
    for _ in range(steps):
        roll = rng.random()
        if not graph and roll < .03:
            pair.log.append('commit')
            session.commit()
            kept = set(pair.present)
        elif not graph and roll < .08:
            pair.log.append('rollback')
            session.rollback()
            pair.present = set(kept)
            pair.counts['rollback'] += 1
            pair.compare()
        elif roll < .12:
            if not graph:
                session.commit()
                kept = set(pair.present)
            pair.rebuild()
        else:
            raw = rng.choice(pool)
            junk = rng.random() < .1
            if junk:
                raw = _junk(rng, raw, pool)
            if not junk and pair.present and rng.random() < .22:
                pair.write('remove', rng.choice(sorted(pair.present)))
            else:
                pair.write('add', raw)
    session.rollback()
    if pair.graph is not None:
        pair.graph.close()
    return pair.counts + Counter({'schemas': 1})


def _fixture_pool(ast, owc):
    """Every declared restriction over three names a type, so that loops can close."""
    out = set()
    for (o_type, relation), expr in ast.items():
        objects = [f'{o_type}{i}' for i in range(3)] + ['*'] * ((o_type, relation) in owc)
        for direct in _iter_directs(expr):
            for r in direct.restrictions:
                subjects = ['*'] if r.wildcard else [f'{r.type}{i}' for i in range(3)]
                out.update((r.predicate, r.type, s, relation, o_type, o)
                           for s in subjects for o in objects)
    return sorted(out)


def _loop_first(ast, pool, rng):
    """A pool weighted toward the tuples that can lie on a loop, or a real schema draws none."""
    usersets = {(r.type, r.predicate) for expr in ast.values() for d in _iter_directs(expr)
                for r in d.restrictions if r.predicate != '...'}
    loopy = [t for t in pool if (t[4], t[3]) in usersets or t[0] != '...' or t[1] == t[4]]
    return pool + loopy * 6 if loopy else pool


FIXTURE_NAMES = sorted(p.name for p in FIXTURES.glob('*.fga'))


@pytest.mark.parametrize('graph', [False, True], ids=['rollback and rebuild', 'graph index'])
@pytest.mark.parametrize('name', FIXTURE_NAMES)
def test_every_fixture_schema(db, name, graph):
    schema = (FIXTURES / name).read_text(encoding='utf-8')
    ast = parse_schema_ast(schema)
    rng, total = random.Random(f'{name}{graph}'), Counter()
    relations = sorted(ast)
    for i in range(3 if graph else 6):
        # every other store declares a few object wildcards, where the schema allows them
        owc = frozenset(rng.sample(relations, min(len(relations), 3))) if i % 2 else frozenset()
        for shapes in (owc, frozenset(sorted(owc)[:1]), frozenset()):
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter('ignore')
                    parse_openfga_schema(schema, object_wildcard_shapes=shapes)
                break
            except ValueError:
                continue
        pool = _loop_first(ast, _fixture_pool(ast, shapes), rng)
        total += _drive(db, schema, pool, rng, ALL_SETOPS[i % 2], f'{name} {i}', shapes,
                        graph=graph)
    assert total['added'] > 20, total


@pytest.mark.parametrize('graph', [False, True], ids=['rollback and rebuild', 'graph index'])
@pytest.mark.parametrize('name', sorted(_fixed_worlds()))
def test_wildcard_and_nested_group_pools(db, name, graph):
    schema, pool, owc = _fixed_worlds()[name]
    rng, total = random.Random(f'{name}{graph}'), Counter()
    for i in range(12):
        total += _drive(db, schema, pool, rng, ALL_SETOPS[i % 2], f'{name} {i}', owc,
                        graph=graph)
    for kind in ('added', 'cycle', 'removed', 'graphs compared'):
        assert total[kind], (kind, total)


@pytest.mark.parametrize('graph', [False, True], ids=['rollback and rebuild', 'graph index'])
def test_random_recursive_unions(db, graph):
    rng, total = random.Random(359 + graph), Counter()
    for i in range(30 if graph else 80):
        schema, pool, owc = _random_schema(rng)
        total += _drive(db, schema, pool, rng, ALL_SETOPS[i % 2], f'unions {i}', owc,
                        graph=graph)
    assert total['schemas'] > 10 and total['cycle'] > 60 and total['added'] > 200, total


def test_generated_and_swarm_schemas(db):
    rng, total = random.Random(3590), Counter()
    for i, ast in enumerate(_sweep_schema_asts(n=20, seeds=(3591, 3592))):
        total += _drive(db, unparse_schema_ast(ast), _op_pool(ast), rng, ALL_SETOPS[i % 2],
                        f'sweep {i}', steps=25)
    for i, sw in enumerate(rng.sample(enumerate_configs(3), 50)):
        ast, owc = witness(sw)
        pool = swarm_op_pool(ast)
        pool = sorted(set(pool) | {(*r[:5], '*') for r in pool if (r[4], r[3]) in owc})
        total += _drive(db, unparse_schema_ast(ast), pool, rng, ALL_SETOPS[i % 2],
                        f'swarm {i} {sorted(sw)}', owc, steps=25)
    for i in range(16):
        rec = _rec_schema(rng.choice(('and', 'inner')), *[rng.random() < .5 for _ in range(5)])
        total += _drive(db, rec.text, sorted(set(rec.pool)), rng, ALL_SETOPS[i % 2], f'rec {i}')
    assert total['added'] > 500 and total['schemas'] > 50 and total['cycle'], total


# --------------------------------------------------------------------------- what is kept

TREE = '''type user
type group
  relations
    define member: [user, group#member, folder#viewer]
type folder
  relations
    define parent: [folder]
    define viewer: [user, group#member] or viewer from parent
'''
OUT_WC = frozenset({('folder', 'viewer')})


@pytest.mark.parametrize('graph', [False, True], ids=['set engines', 'graph index'])
@pytest.mark.parametrize('owc, writes', [
    # a loop through 'from': no stored tuple names folder#viewer, the rewrite does
    (frozenset(), [('...', 'folder', 'a', 'parent', 'folder', 'b'),
                   ('...', 'folder', 'b', 'parent', 'folder', 'a')]),
    # a loop closed by the w_all bridge of a star object
    (OUT_WC, [('viewer', 'folder', 'f1', 'member', 'group', 'g'),
              ('member', 'group', 'g', 'viewer', 'folder', '*')]),
    (OUT_WC, [('member', 'group', 'g', 'viewer', 'folder', '*'),
              ('viewer', 'folder', 'f1', 'member', 'group', 'g')]),
], ids=['from', 'star object last', 'star object stored'])
def test_a_loop_the_cut_must_still_see(db, owc, writes, graph):
    pair = Pair(db, TREE, owc, graph=graph)
    got = [pair.write('add', raw) for raw in writes]
    assert got[:-1] == [True] * (len(writes) - 1) and _is_cycle(got[-1]), got
    if not graph:
        db.commit()
        pair.rebuild()                              # the lazy build reads the stored tuples
        assert _is_cycle(pair.write('add', writes[-1]))
    db.rollback()


# TREE with one restriction dropped from group#member; the tuple is one only TREE admits
NARROWED = [
    ('[user, group#member, folder#viewer]', '[user, group#member]',
     ('viewer', 'folder', 'f', 'member', 'group', 'g')),
    ('[user, group#member, folder#viewer]', '[group#member, folder#viewer]',
     ('...', 'user', 'u', 'member', 'group', 'g')),
]
NEST = ('member', 'group', 'a', 'member', 'group', 'b')
NEST_BACK = ('member', 'group', 'b', 'member', 'group', 'a')


def _reopened(db, kept, narrowed, undeclared) -> SetEngine:
    """A store written under ``TREE`` holding ``undeclared``, opened under the narrowed text."""
    store = f'narrowed{next(_numbers)}'
    assert SetEngine(db, store, TREE).add_tuple(*undeclared) is True
    db.commit()
    return SetEngine(db, store, TREE.replace(kept, narrowed))


@pytest.mark.parametrize('kept, narrowed, undeclared', NARROWED, ids=['userset', 'bare'])
def test_an_undeclared_stored_tuple_stops_no_write(db, kept, narrowed, undeclared):
    """Its object shape is loop-capable, so the lazy build walks past it: it must not ask the
    RuleSet, which refuses the tuple."""
    se = _reopened(db, kept, narrowed, undeclared)
    assert se.add_tuple('...', 'folder', 'x', 'parent', 'folder', 'y') is True
    assert se.add_tuple(*NEST) is True
    assert se._flow_built
    with pytest.raises(AdmissionRejected, match='would create a cycle'):
        se.add_tuple(*NEST_BACK)
    db.rollback()


@pytest.mark.parametrize('kept, narrowed, undeclared', NARROWED, ids=['userset', 'bare'])
def test_removing_an_undeclared_tuple_once_the_graph_is_built(db, kept, narrowed, undeclared):
    se = _reopened(db, kept, narrowed, undeclared)
    assert se.add_tuple(*NEST) is True
    db.commit()
    assert se._flow_built
    before = _built(se)

    assert se.remove_tuple(*undeclared) is None
    assert not se._tuple_present(*undeclared) and _built(se) == before
    db.rollback()                                   # the undo adds it back
    assert se._tuple_present(*undeclared) and _built(se) == before

    assert se.remove_tuple(*undeclared) is None
    db.commit()
    assert not se._tuple_present(*undeclared) and _built(se) == before
    with pytest.raises(AdmissionRejected, match='would create a cycle'):
        se.add_tuple(*NEST_BACK)
    db.rollback()


def test_the_first_write_reads_the_loop_capable_tuples_only(db, monkeypatch):
    """Many grants and documents, two nestings: a write that cannot close a loop builds nothing,
    and one that can reads the nesting tuples alone."""
    schema = '''type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define parent: [doc]
    define viewer: [user, group#member]
'''
    se = SetEngine(db, 'cost', schema)
    for i in range(40):
        se.add_tuple('...', 'user', f'u{i}', 'member', 'group', 'g0')
        se.add_tuple('...', 'user', f'u{i}', 'viewer', 'doc', f'd{i}')
        se.add_tuple('member', 'group', 'g0', 'viewer', 'doc', f'd{i}')
        se.add_tuple('...', 'doc', f'd{i}', 'parent', 'doc', f'd{i + 1}')   # no 'from' reads it
    se.add_tuple('member', 'group', 'g1', 'member', 'group', 'g0')
    se.add_tuple('member', 'group', 'g2', 'member', 'group', 'g1')
    db.commit()
    se.rebuild()
    asked = []
    real = SetEngine._derived_pairs
    monkeypatch.setattr(SetEngine, '_derived_pairs',
                        lambda self, *raw: asked.append(raw) or real(self, *raw))

    assert se.add_tuple('...', 'user', 'new', 'member', 'group', 'g0') is True
    assert se.add_tuple('...', 'user', 'new', 'viewer', 'doc', 'd0') is True
    assert se.add_tuple('...', 'doc', 'd99', 'parent', 'doc', 'd0') is True
    assert not se._flow_built and len(asked) == 3, (se._flow_built, asked)

    asked.clear()
    with pytest.raises(AdmissionRejected, match='would create a cycle'):
        se.add_tuple('member', 'group', 'g0', 'member', 'group', 'g2')
    assert se._flow_built and len(se._edge_count) == 2, se._edge_count
    assert sorted((raw[2], raw[5]) for raw in asked) == [('g0', 'g2'), ('g1', 'g0'),
                                                         ('g2', 'g1')], asked
    db.rollback()
