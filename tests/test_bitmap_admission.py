"""``bitmapengine/admission.py`` accepts and refuses exactly what ``SetEngine`` does.

Every write below is asked twice: ``Admission`` answers from the ``zanzibar_bm_*`` tables, then
``SetEngine.add_tuple`` / ``remove_tuple`` is called for real. The two outcomes must be equal:
True, False, or the refusal's exception type AND message. The write is then applied to the
view, so the next question sees it. Each cycle question is also put to ``forward_walk``, a
second implementation that walks from one end only and shares no code with the shipped
two-ended walk.

Runs on a SQLite file, and on PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set. No test here
measures time; the ones about cost count rows.

Sabotage evidence (2026-12-23, each alone in a copy of the tree). Counts are failed tests on
SQLite / PostgreSQL 16 ("-": not run there); the control is ``27 passed`` on both. "the cycle
line" is
    AssertionError: assert True == (<class 'zanzibar.schema.errors.AdmissionRejected'>,
    "tuple ... would create a cycle in the userset membership topology ...
that is, a loop admitted.

    A1  no step from a concrete node to ANY (the in-bridge) -> 7 / 7: the cycle line, first for
          ('...', 'folder', '*', 'parent', 'folder', 'f4')
    A2  no step from ALL to a concrete, walking back -> 1 / 1: the cycle line for
          ('viewer', 'folder', 'f1', 'member', 'group', 'g4')      ("out only" alone sees it)
    A3  ALL steps nowhere (the crossing) -> 7 / 7: the cycle line
    A4  "no path" for a shape to itself -> 12 / 12: the cycle line
    A5  the walk gives up after one round -> 12 / 12: the cycle line
    A6  the write's own edges are not walked -> 1 / -: the cycle line for
          ('...', 'b', 'b2', 'parent', 'b', 'b2')
    A8  a new entity on both sides counts as two -> 3 / 3: the cycle line for
          ('...', 'folder', 'f1', 'parent', 'folder', 'f1')
    A9  the star flag of an object row is ignored -> 5 / -: the cycle line
    A10 the star flag of a subject row is ignored -> 6 / -: the cycle line
    A12 only the forward end moves -> 1 / 1:
          AssertionError: (1203, 21)   assert (1203 > 300 and 21 <= 8)
    A13 the larger end moves -> 1 / -: AssertionError: 21   assert 21 == 0
    A15 the object-wildcard gate before the type restrictions -> 13 / 13:
          "object wildcard doc:* (relation 'viewer') is not a declared object-wildcard shape" !=
          'tuple user:* viewer doc:* matches no declared type restriction for doc#viewer: it
          admits only user, group#member'
    A18 a new entity is not among EVERY -> 6 / 6: the cycle line
    A19 rows kept from one write to the next -> 7 / 7: the cycle line
    A20 EVERY never meets a concrete, and only the forward end moves -> 3 / 3: the cycle line

Green, and why: EVERY never meets a concrete, alone (the smaller end moves first and gets there
one round later; A20 shows the rule is needed); the ends compared by their last round only (a
node met earlier was met then). ``SetEngine``'s three tests for an edge onto itself and for a
star userset on its own shape were green when left out, so ``admission.py`` does not have them:
the walk covers them, and ``forward_walk`` below still states them.

A long run by hand (``ZANZIBAR_E3_FACTOR=20``, seeds 1 to 3, SQLite): 409,015 writes
over 11,650 stores, 38,431 of them refused as cycles, no disagreement with ``SetEngine`` and none
between the two walks.
"""
# TK-332, stage E3; docs/tk332-finish-plan-2026-12-23.md D4, P3, P4 and build step 3.
from __future__ import annotations

import functools
import itertools
import os
import random
import warnings
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import event
from sqlmodel import Session

from tests.dbengine import shared_engine
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.test_lookup_oracle import OWC_STAR_TTU_SHAPES, _owc_star_ttu_pool
from tests.test_reg_tk69_entity_crossing import A, B, C, D, E, OBJ_WC, SCHEMA as TK69
from tests.test_wildcard_property import (CROSSABLE_WC, OBJECT_WC, _candidate_raw_tuples,
                                          _crossable_raw_tuples)
from zanzibar.bitmapengine import STAR, BitmapView
from zanzibar.bitmapengine import admission as adm
from zanzibar.bitmapengine.admission import Admission
from zanzibar.schema import (AdmissionRejected, parse_openfga_schema, parse_schema_ast,
                             unparse_schema_ast)
from zanzibar.setengine import ALL_SETOPS, SetEngine

OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)

TEAMS = '''
type user
type team
  relations
    define member: [user, group:*#member, group#member]
type group
  relations
    define member: [user, team#member]
'''
NESTED = '''
type user
type group
  relations
    define member: [user, group#member, group:*#member]
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, group#member] or viewer from parent
type org
  relations
    define member: [user, group#member, org#member]
'''
GROUPS = '''
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define viewer: [user, group#member]
'''
FOLDERS = '''
type user
type folder
  relations
    define parent: [folder]
    define owner: [user] or owner from parent
    define viewer: [user] or owner or viewer from parent
'''
#: an object wildcard that is no userset wildcard, so ALL steps to every concrete but not to ANY
OUT_ONLY = '''
type user
type group
  relations
    define member: [user, folder#viewer]
type folder
  relations
    define viewer: [user, group#member]
'''


# --------------------------------------------------------------------------- the reference walk

def forward_walk(view, rules, raw) -> tuple[bool, int]:
    """The cycle question from one end: everything ``v`` reaches, node by node, in the plain
    shape the design's probe ran (P3). Returns the answer and how many rows it read."""
    s_pred, s_type, s_name, relation, o_type, o_name = raw
    star, read = s_name == '*', 0
    # an entity without an ordinal is its own name
    s = view.ordinals(s_type, [s_name]).get(s_name, s_name)
    o = view.ordinals(o_type, [o_name]).get(o_name, o_name)
    own = [((s_type, frm, 'any' if star else s), (o_type, to, 'all' if o_name == '*' else o))
           for frm, to in rules._pairs[(o_type, relation, s_type, s_pred, star)]]
    if star and s_pred != '...' and (s_type, s_pred) == (o_type, relation):
        return True, 0
    if any(u[:2] == v[:2] and (s_name == o_name or star and u[:2] in rules._bridged_in)
           for u, v in own):
        return True, 0
    for u, v in own:
        seen, todo = set(), [v]
        while todo:
            node = todo.pop()
            if node == u:
                return True, read
            if node in seen:
                continue
            seen.add(node)
            t, p, x = node
            todo += [b for a, b in own if a == node]
            if x == 'all':
                if (t, p) in rules._bridged_out:
                    todo += [(t, p, i) for i in view.population(t)]
                    todo += [n for edge in own for n in edge
                             if n[:2] == (t, p) and n[2] not in ('any', 'all')]
                    if (t, p) in rules._bridged_in:
                        todo.append((t, p, 'any'))
                continue
            if x != 'any' and (t, p) in rules._bridged_in:
                todo.append((t, p, 'any'))
            if isinstance(x, str) and x != 'any':
                continue                                    # never mentioned: no rows
            for (ot, rel, st, sp, w), pairs in rules._pairs.items():
                tos = [to for frm, to in pairs if frm == p]
                if st != t or not tos or w != (x == 'any'):
                    continue
                row = view.subj_row(ot, rel, st, sp, STAR if w else x)
                read += 1
                todo += [(ot, to, i) for to in tos for i in row.bitmap]
                todo += [(ot, to, 'all') for to in tos if row.star]
    return False, read


# --------------------------------------------------------------------------- the driver

def _outcome(call, *raw):
    try:
        return call(*raw)
    except Exception as e:                  # noqa: BLE001  (any exception is an outcome here)
        return type(e), str(e)


def _is_cycle(outcome) -> bool:
    return isinstance(outcome, tuple) and 'would create a cycle' in outcome[1]


@pytest.fixture
def db(tmp_path):
    engine = shared_engine(tmp_path, 'e3.db')
    with Session(engine) as session:
        yield session
        session.rollback()
    engine.dispose()


class World:
    """One store with a ``SetEngine`` and a bitmap view side by side, never committed."""
    _numbers = itertools.count()

    def __init__(self, session, schema, owc=frozenset(), ops=ALL_SETOPS[0], context=''):
        store_id = f'w{next(self._numbers)}'
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')             # UnprovenExtensionWarning
            ruleset = parse_openfga_schema(schema, object_wildcard_shapes=owc)
            self.set_engine = SetEngine(session, store_id, schema, object_wildcard_shapes=owc,
                                        ops=ops)
        self.rules = Admission(parse_schema_ast(schema), ruleset)
        self.view = BitmapView(session, store_id, ops)
        self.view.rebuild()
        self.context = context or schema
        self.present: set[tuple] = set()
        self.counts: Counter = Counter()

    def add(self, *raw):
        got = _outcome(self.rules.admit_add, self.view, *raw)
        walk = None
        if got is True or _is_cycle(got):
            walk, _ = forward_walk(self.view, self.rules, raw)
        want = _outcome(self.set_engine.add_tuple, *raw)
        assert got == want, self._where('add', raw)
        if walk is not None:
            assert walk is _is_cycle(want), self._where('add, forward walk', raw)
        if want is True:
            assert self.view.apply_add(*raw)
            self.present.add(raw)
        self._count(want)
        return want

    def remove(self, *raw):
        got = _outcome(self.rules.admit_remove, self.view, *raw)
        want = _outcome(self.set_engine.remove_tuple, *raw)
        assert got == want, self._where('remove', raw)
        if want is None:
            assert self.view.apply_remove(*raw)
            self.present.discard(raw)
        self._count(want, 'remove ')
        return want

    def _count(self, outcome, op=''):
        kind = ('cycle' if _is_cycle(outcome) else 'refused') if isinstance(outcome, tuple) \
            else {True: 'added', False: 'duplicate', None: 'removed'}[outcome]
        self.counts[op + kind] += 1

    def _where(self, op, raw):
        return f'{op} {raw}\nstored: {sorted(self.present)}\n{self.context}'


def _junk(rng, raw, pool):
    """``raw`` with one or two parts taken from other tuples of the pool, or a star, or a name
    or a relation nobody knows: mostly refused, sometimes valid."""
    out = list(raw)
    for i in rng.sample(range(6), rng.choice((1, 1, 2))):
        out[i] = rng.choice([rng.choice(pool)[i], rng.choice(pool)[i], '*' if i in (2, 5)
                             else 'nosuch'])
    return tuple(out)


def _drive(session, schema, pool, rng, ops, context, owc=frozenset(), steps=40) -> Counter:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            parse_openfga_schema(schema, object_wildcard_shapes=owc)
    except ValueError:                                  # refused by every backend alike
        return Counter({'schema refused': 1})
    world = World(session, schema, owc, ops, f'{context}, shapes {sorted(owc)}\n{schema}')
    for _ in range(steps):
        raw = rng.choice(pool)
        roll = rng.random()
        if roll < 0.12:
            raw = _junk(rng, raw, pool)
        if roll > 0.80 and world.present:
            raw = rng.choice(sorted(world.present))
        if roll > 0.86:
            world.remove(*raw)
        else:
            world.add(*raw)
    session.rollback()
    return world.counts + Counter({'schemas': 1})


# --------------------------------------------------------------------------- pools

def _grid(families):
    """``families``: (pred, subject type, subject names, relation, object type, names)."""
    return [(p, st, sn, rel, ot, on) for p, st, sns, rel, ot, ons in families
            for sn in sns for on in ons]


_G, _F, _O = ['g1', 'g2', 'g3', 'g4'], ['f1', 'f2', 'f3', 'f4'], ['o1', 'o2', 'o3']
TEAM_POOL = _grid([('member', 'group', ['*', *_G], 'member', 'team', ['t1', 't2']),
                   ('member', 'team', ['t1', 't2'], 'member', 'group', _G)])
NEST_POOL = _grid([('member', 'group', ['*', *_G], 'member', 'group', _G),
                   ('...', 'folder', ['*', *_F], 'parent', 'folder', _F),
                   ('member', 'group', _G, 'viewer', 'folder', _F),
                   ('member', 'group', _G, 'member', 'org', _O),
                   ('member', 'org', _O, 'member', 'org', _O)])
OUT_POOL = _grid([('viewer', 'folder', _F, 'member', 'group', _G),
                  ('member', 'group', _G, 'viewer', 'folder', ['*', *_F])])
CROSS_POOL = [A, B, C, D, E, ('viewer', 'doc', 'd2', 'member', 'group', 'g'),
              ('...', 'folder', 'f1', 'parent', 'doc', 'd2'),
              ('...', 'folder', 'f1', 'parent', 'folder', 'f2'),
              ('...', 'folder', '*', 'parent', 'folder', 'f1'),
              ('member', 'group', 'g', 'viewer', 'folder', 'f1')]
OUT_WC = frozenset({('folder', 'viewer')})


def _fixture(name):
    return (Path(__file__).resolve().parent / 'fga_schemas' / name).read_text(encoding='utf-8')


def _fixed_worlds():
    star_ttu = _fixture('owc_star_ttu.fga')
    return {'teams': (TEAMS, TEAM_POOL, frozenset()),
            'nested': (NESTED, NEST_POOL, frozenset()),
            'out only': (OUT_ONLY, OUT_POOL, OUT_WC),
            'tk69': (TK69, CROSS_POOL, OBJ_WC),
            'star ttu, crossable': (star_ttu, _crossable_raw_tuples(), CROSSABLE_WC),
            'star ttu, lookup pool': (star_ttu, _owc_star_ttu_pool(), OWC_STAR_TTU_SHAPES),
            'wildcards': (_fixture('wildcards.fga'), _candidate_raw_tuples(), OBJECT_WC)}


#: ``ZANZIBAR_E3_FACTOR=20`` runs a long campaign by hand
_FACTOR = int(os.environ.get('ZANZIBAR_E3_FACTOR', '1'))
_SEED = int(os.environ.get('ZANZIBAR_E3_SEED', '0'))


# --------------------------------------------------------------------------- sweeps

@pytest.mark.parametrize('name', sorted(_fixed_worlds()))
def test_wildcard_and_nested_group_pools(db, name):
    schema, pool, owc = _fixed_worlds()[name]
    rng, total = random.Random(f'{name}{_SEED}'), Counter()
    for i in range(12 * _FACTOR):
        total += _drive(db, schema, pool, rng, ALL_SETOPS[i % 2], f'{name} {i}', owc)
    print(name, dict(total))
    for kind in ('added', 'duplicate', 'refused', 'cycle', 'remove removed', 'remove refused'):
        assert total[kind], (kind, total)


def test_generated_schemas(db):
    rng, total = random.Random(501 + _SEED), Counter()
    asts = list(_sweep_schema_asts(n=20 * _FACTOR, seeds=(501 + _SEED, 502 + _SEED)))
    for i, ast in enumerate(asts):
        total += _drive(db, unparse_schema_ast(ast), _op_pool(ast), rng, ALL_SETOPS[i % 2],
                        f'sweep {i}', steps=25)
    print(dict(total))
    assert total['added'] > 200 and total['schemas'] >= len(asts) // 2, total


def test_loops_through_a_boolean_relation_are_data_not_cycles(db):
    """A ``from`` under ``and`` gives no edge, so parent loops there are stored, not refused."""
    rng, total = random.Random(5 + _SEED), Counter()
    for i in range(16 * _FACTOR):
        rec = _rec_schema(rng.choice(('and', 'inner')), *[rng.random() < .5 for _ in range(5)])
        total += _drive(db, rec.text, sorted(set(rec.pool)), rng, ALL_SETOPS[i % 2], f'rec {i}')
    print(dict(total))
    assert total['added'] > 200 and not total['cycle'], total


def test_swarm_schemas(db):
    rng, total = random.Random(7 + _SEED), Counter()
    configs = enumerate_configs(3)
    for i, sw in enumerate(rng.sample(configs, min(len(configs), 50 * _FACTOR))):
        ast, owc = witness(sw)
        pool = swarm_op_pool(ast)
        pool = sorted(set(pool) | {(*r[:5], '*') for r in pool if (r[4], r[3]) in owc})
        total += _drive(db, unparse_schema_ast(ast), pool, rng, ALL_SETOPS[i % 2],
                        f'swarm {i} {sorted(sw)}', owc, steps=20)
    print(dict(total))
    assert total['added'] > 200 and total['schemas'] > 20, total


def _random_schema(rng):
    """Unions over two object types, where every way to make an edge can be recursive:
    usersets, wildcard usersets, ``from`` over plain and star parents, computed relations. The
    generators above draw few loops; this one is about nothing else."""
    kinds, rels = ('a', 'b'), ('r', 's', 't')
    lines, pool, shapes = ['type user'], set(), set()
    for ot in kinds:
        lines += [f'type {ot}', '  relations']
        parents = sorted({rng.choice(kinds), rng.choice(kinds)})
        stars = [t for t in parents if rng.random() < .35]
        lines.append(f'    define parent: [{", ".join(parents + [t + ":*" for t in stars])}]')
        pool.update(_grid([('...', t, [f'{t}{i}' for i in range(3)] + ['*'] * (t in stars),
                            'parent', ot, [f'{ot}{i}' for i in range(3)]) for t in parents]))
        for n, rel in enumerate(rels):
            arms = ['user']
            for st in kinds:
                for p in rels:
                    if rng.random() < .22:
                        star = rng.random() < .4
                        arms.append(f'{st}:*#{p}' if star else f'{st}#{p}')
                        pool.update(_grid([(p, st, ['*'] if star else [
                            f'{st}{i}' for i in range(3)], rel, ot, [f'{ot}{i}' for i in range(3)])]))
            body = f'[{", ".join(arms)}]'
            if n and rng.random() < .4:
                body += f' or {rng.choice(rels[:n])}'
            if rng.random() < .45:
                body += f' or {rng.choice(rels)} from parent'
            lines.append(f'    define {rel}: {body}')
            if rng.random() < .15:
                shapes.add((ot, rel))
    pool |= {(*raw[:5], '*') for raw in pool if (raw[4], raw[3]) in shapes}
    return '\n'.join(lines) + '\n', sorted(pool), frozenset(shapes)


def test_random_recursive_unions(db):
    rng, total = random.Random(11 + _SEED), Counter()
    for i in range(60 * _FACTOR):
        schema, pool, owc = _random_schema(rng)
        total += _drive(db, schema, pool, rng, ALL_SETOPS[i % 2], f'unions {i}', owc)
    print(dict(total))
    assert total['schemas'] > 20 and total['cycle'] > 100 and total['added'] > 200, total


@OPS
def test_every_order_of_the_crossing_writes(db, ops):
    """All 120 orders of the TK69 writes: which write is refused depends on the order, and it
    must be the same one. The ordinary grants A and E never are."""
    refused: Counter = Counter()
    for order in itertools.permutations([A, B, C, D, E]):
        world = World(db, TK69, OBJ_WC, ops)
        for raw in order:
            if world.add(*raw) is not True:
                refused[raw] += 1
        db.rollback()
    assert set(refused) == {B, C, D} and sum(refused.values()) == 120, refused


# --------------------------------------------------------------------------- refusals by name

BAD = [
    (None, 'user', 'a', 'viewer', 'doc', 'd'), (..., 'user', 'a', 'viewer', 'doc', 'd'),
    (5, 'user', 'a', 'viewer', 'doc', 'd'), ('...', None, 'a', 'viewer', 'doc', 'd'),
    ('...', 'user', 7, 'viewer', 'doc', 'd'), ('...', 'user', '', 'viewer', 'doc', 'd'),
    ('...', 'user', 'a b', 'viewer', 'doc', 'd'), ('...', 'user', 'a' * 257, 'viewer', 'doc', 'd'),
    ('...', 'us er', 'a', 'viewer', 'doc', 'd'), ('...', '*', 'a', 'viewer', 'doc', 'd'),
    ('...', 'user', 'a', '*', 'doc', 'd'), ('...', 'user', 'a', 'viewer', 'doc', b'd'),
    ('...', 'user', 'a', 'viewer', 'doc', '*'), ('...', 'user', '*', 'viewer', 'doc', 'd'),
    ('...', 'user', 'a', 'nosuch', 'doc', 'd'), ('...', 'user', 'a', 'viewer', 'nosuch', 'd'),
    ('...', 'nosuch', 'a', 'viewer', 'doc', 'd'), ('nosuch', 'group', 'a', 'viewer', 'doc', 'd'),
    ('member', 'group', '*', 'viewer', 'doc', 'd'), ('...', 'group', 'g', 'viewer', 'doc', 'd'),
    ('...', 'user', 'a', 'viewer.0', 'doc', 'd'), ('...', 'user', 'a', 'viewer', 'user', 'u'),
    ('*', 'group', 'g', 'viewer', 'doc', 'd'), ('...', '', 'a', 'viewer', 'doc', 'd'),
    ('...', 'user', '*', 'viewer', 'doc', '*'), ('...', 'user', 'a', 'viewer', 'group', '*'),
]


@pytest.mark.parametrize('schema', [
    GROUPS, GROUPS.replace('[user, group#member]\n', '[user, group#member]\n', 1)
    + '    define banned: [user]\n    define can: viewer but not banned\n',
    'type user\ntype alone\ntype doc\n  relations\n    define ok: [user]\n'
    '    define viewer: [user] and ok\n'], ids=['union', 'boolean', 'direct arm under and'])
def test_malformed_and_undeclared_writes_are_refused_with_the_same_words(db, schema):
    world = World(db, schema)
    for raw in BAD:
        assert isinstance(world.add(*raw), tuple), raw
        assert isinstance(world.remove(*raw), tuple), raw
    good = ('...', 'user', 'a', 'viewer', 'doc', 'd')
    assert world.add(*good) is True and world.add(*good) is False
    assert world.remove(*good) is None
    assert world.remove(*good)[0] is AdmissionRejected
    assert world.add(*good) is True                 # a ghost's ordinal is found again


@OPS
def test_the_answer_follows_the_stored_tuples(db, ops):
    """The same two writes, with either one stored first: the other closes the loop."""
    world = World(db, GROUPS, ops=ops)
    ab, ba = ('member', 'group', 'a', 'member', 'group', 'b'), \
        ('member', 'group', 'b', 'member', 'group', 'a')
    assert world.add(*ab) is True and _is_cycle(world.add(*ba))
    assert world.add(*ab) is False
    assert world.remove(*ab) is None and world.add(*ba) is True and _is_cycle(world.add(*ab))


# --------------------------------------------------------------------------- what it reads

class _Reads:
    """Counts the adjacency rows the view hands out, and the statements it sends."""

    def __init__(self, world):
        self.rows, self.sql, self.world = 0, [], world

    def __enter__(self):
        view = self.world.view
        for name in ('subj_rows', 'obj_rows'):
            setattr(view, name, functools.partial(self._counted, getattr(view, name)))
        self.engine = view.session.get_bind()
        event.listen(self.engine, 'before_cursor_execute', self._statement)
        return self

    def __exit__(self, *_):
        event.remove(self.engine, 'before_cursor_execute', self._statement)
        del self.world.view.subj_rows, self.world.view.obj_rows

    def _counted(self, real, *args):
        got = real(*args)
        self.rows += len(got)
        return got

    def _statement(self, _conn, _cur, statement, *_):
        self.sql.append(statement)


def _parent(parent, child):
    return ('...', 'folder', parent, 'parent', 'folder', child)


def test_moving_a_big_subtree_reads_the_ancestors_only(db):
    """300 folders below ``top``, a chain of 6 above ``a6``; putting ``top`` under ``a6`` must
    not read the subtree. The one-ended walk does, for each of the two rewritten relations."""
    world = World(db, FOLDERS)
    for i in range(300):
        world.view.apply_add(*_parent('top' if i < 20 else f'c{i % 20}', f'c{i}'))
    for i in range(1, 6):
        world.view.apply_add(*_parent(f'a{i}', f'a{i + 1}'))
    move = _parent('a6', 'top')
    _, forward = forward_walk(world.view, world.rules, move)
    with _Reads(world) as reads:
        assert world.rules.admit_add(world.view, *move) is True
    assert forward > 300 and reads.rows <= 8, (forward, reads.rows)
    world.view.apply_add(*move)
    with _Reads(world) as reads, pytest.raises(AdmissionRejected, match='create a cycle'):
        world.rules.admit_add(world.view, *_parent('c299', 'a1'))
    assert reads.rows <= 16, reads.rows


def test_the_mirror_case_reads_the_small_end_too(db):
    """A group with 300 nested groups in it: granting it on an empty new group must not walk
    down into them."""
    world = World(db, GROUPS)
    for i in range(300):
        world.view.apply_add('member', 'group', f'c{i}', 'member', 'group',
                             'all' if i < 20 else f'c{i % 20}')
    with _Reads(world) as reads:
        assert world.rules.admit_add(world.view, 'member', 'group', 'all', 'member', 'group',
                                     'new') is True
    assert reads.rows == 0, reads.rows


def test_an_ordinary_grant_reads_no_adjacency_and_nothing_ever_writes(db):
    world = World(db, NESTED, ops=ALL_SETOPS[0])
    world.add('member', 'group', 'g1', 'member', 'group', 'g2')
    with _Reads(world) as reads:
        world.rules.admit_add(world.view, '...', 'user', 'u', 'member', 'group', 'g1')
        world.rules.admit_add(world.view, 'member', 'group', 'g2', 'viewer', 'folder', 'f')
    assert reads.rows == 0 and len(reads.sql) == 4, reads.sql       # two name lookups each
    with _Reads(world) as reads:
        _outcome(world.rules.admit_add, world.view, 'member', 'group', 'g2', 'member', 'group',
                 'g1')
        world.rules.admit_remove(world.view, 'member', 'group', 'g1', 'member', 'group', 'g2')
    assert reads.sql and all(q.startswith('SELECT') for q in reads.sql), reads.sql


def test_a_rolled_back_write_leaves_nothing_behind(db):
    """The rules object outlives the transaction: it must have learnt nothing from it."""
    world = World(db, GROUPS)
    db.commit()
    ab, ba = ('member', 'group', 'a', 'member', 'group', 'b'), \
        ('member', 'group', 'b', 'member', 'group', 'a')
    assert world.add(*ab) is True and _is_cycle(world.add(*ba))
    db.rollback()
    world.present.clear()
    assert world.add(*ba) is True and _is_cycle(world.add(*ab))


def test_a_hand_built_ruleset_is_refused():
    from zanzibar.schema import RuleSet
    with pytest.raises(ValueError, match='compiled from a schema'):
        Admission({}, RuleSet([]))


# --------------------------------------------------------------------------- permanent sabotage

def _closed(world, *writes):
    for raw in writes:
        world.add(*raw)


def _chain(n):
    return [('member', 'group', f'g{i}', 'member', 'group', f'g{i + 1}') for i in range(n)] + [
        ('member', 'group', f'g{n}', 'member', 'group', 'g0')]


@pytest.mark.parametrize('broken', ['in-bridge', 'crossing', 'static', 'one round'])
def test_control_each_break_is_seen_on_its_own_schema(db, monkeypatch, broken):
    """The four breaks named in the build plan, each on the schema that shows it (P4: a generic
    sweep stayed green under two of them). Unbroken, every script here passes."""
    schema, owc, writes = {
        'in-bridge': (TEAMS, frozenset(), [('member', 'group', '*', 'member', 'team', 't1'),
                                           ('member', 'team', 't1', 'member', 'group', 'g1')]),
        'crossing': (TK69, OBJ_WC, [B, C, D]),
        'static': (FOLDERS, frozenset(), [_parent('f1', 'f2'), _parent('f2', 'f1')]),
        'one round': (GROUPS, frozenset(), _chain(7))}[broken]
    whole = World(db, schema, owc)
    _closed(whole, *writes)
    assert whole.counts['cycle'] == 1, whole.counts
    world = World(db, schema, owc)
    if broken == 'in-bridge':
        world.rules._bridged_in = frozenset()
    elif broken == 'crossing':          # only the folders some tuple mentions: here none
        steps = adm._Walk._next
        monkeypatch.setattr(adm._Walk, '_next', lambda *a, **k: {
            shape: ms - {adm.EVERY} for shape, ms in steps(*a, **k).items()})
    elif broken == 'static':
        world.rules._reach = {s: frozenset() for s in world.rules._reach}
    else:
        rounds = itertools.count()
        real = adm._Walk._next
        monkeypatch.setattr(adm._Walk, '_next',
                            lambda *a, **k: {} if next(rounds) else real(*a, **k))
    with pytest.raises(AssertionError, match='assert True == '):
        _closed(world, *writes)
