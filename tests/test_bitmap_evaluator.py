"""TK-332 design stage 2: the bitmap engine's subject-bound evaluator, beyond the parity gate.

``tests/test_bitmap_engine_parity.py`` (written independently of the engine) is the answer
gate. This file adds what it does not cover:

* BREADTH: generated schemas (``_sweep_schema_asts``, the TK-312 recursive family, and the
  ``genswarm`` configs with object wildcards), each driven with adds and removes and compared
  with the oracle BY NAME (lookup coverage, ``lookup_ordinals``, a sample of ``check``);
* COST SHAPE, as statement counts and never as time: a lookup issues the same number of SQL
  statements whatever the number of objects (no per-candidate loop), and a recursive relation
  reads each row once;
* INDEPENDENCE: with every ``SetEngine`` read broken the answers do not change;
* the two row-fetch strategies (IN lists, range scan) agree;
* lookup ids: stable over plain writes, refused after a ``rebuild()``.

SABOTAGE (2026-12-23, one mutant of the evaluator or engine at a time, on a private copy, this
module only, baseline green first; the first assertion line observed, shortened):

    but-not ignores group grants in the subtrahend   -> lookup('r0', 'doc', 'd1') covers doc:d1#r2 = True, ORACLE False
      (the TK-332 trap: the exclusion not applied after the union)
    the ``[U:*]`` star row dropped                   -> lookup('...', 'user', 'u1') covers doc:d1#r0 = False, ORACLE True
    a ghost witnesses its own existence              -> AssertionError: ('viewer', False)
      (SURVIVED the generated sweeps; ``test_a_ghost_userset_is_not_its_own_witness`` was added)
    no implicit self-relation                        -> lookup('parent', 'doc', 'd1') covers doc:d1#parent = False, ORACLE True
    the fixpoint stops after one round               -> lookup('...', 'user', 'u1') covers doc:d3#a = False, ORACLE True
    no shape match on the star row                   -> lookup('r0', 'doc', 'zz-ghost') covers doc:d1#r1 = False, ORACLE True
    the object-star flag dropped                     -> swarm 6: marker (doc, r1) missing
    a ghost object not covered by a marker           -> check('...', 'user', 'u1', 'r10', 'doc', 'zz-ghost')
    the own object missing from the universe         -> lookup('b', 'doc', 'zz-ghost') covers doc:zz-ghost#c = True, ORACLE False
      (and "lookup forgets exclusions" -> lookup('b', 'doc', 'd1') covers doc:d1#c = True; both SURVIVED until
      ``test_exclusions_under_an_object_wildcard``: no compilable schema reaches them)
    a star source read as its explicit objects only  -> lookup_ordinals('...', 'user', 'u2') doc#r1 = [], ORACLE ['d1', 'd2']
    each round re-reads every member's row           -> AssertionError: [0, 0, 1, 0, 1, 2, ...]
    lookup_ordinals lists a ghost own object         -> assert 0 == 1
    check falls back to SetEngine when L0 says no     -> a bitmap read asked the set engine
      (SURVIVED ``test_no_read_asks_the_set_engine`` until it asked a False check too)
    check delegated to SetEngine                     -> {..., ('u', 12, 'check'): 0, ...}
    stale lookup ids not refused                     -> DID NOT RAISE StaleLookupIds
    a per-object loop in lookup_ordinals             -> {('u', 12): 23, ..., ('zz-ghost', 12): 15, ...}
"""
import inspect
import random
import sys
import warnings

import pytest
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.oracle import Oracle, OracleTuple
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar import UndeclaredTypeOrRelation
from zanzibar.bitmapengine import BitmapEngine, BitmapStore, evaluator as evaluator_mod
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency,
                             UnsupportedByGraphIndex, parse_schema_ast, unparse_schema_ast)
from zanzibar.schema.syntax import declared_relations
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import StaleLookupIds

GHOST = 'zz-ghost'

OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)


def _open(schema, ops=None, owc=frozenset(), store_id='e'):
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                 # UnprovenExtensionWarning
        eng = BitmapEngine(session, store_id, schema, set_ops=ops, object_wildcard_shapes=owc)
    return session, eng


# ---------------------------------------------------------------------------------------
# Breadth: generated schemas against the oracle, by name
# ---------------------------------------------------------------------------------------

def _compare(eng, schema, present, pool, rng, ctx) -> int:
    """Every subject candidate's lookup and ordinals against the oracle; returns the number
    of TRUE facts seen, so a caller can refuse a vacuous sweep."""
    oracle = Oracle(schema, [OracleTuple(*r) for r in sorted(present)])
    ast = parse_schema_ast(schema)
    names = _names_by_type(pool)
    mentioned = _names_by_type(present)
    trues = 0
    for (sp, st, sn) in _subject_candidates(ast, names):
        if sp != '...' and (st, sp) not in ast:         # DEC-16: refused, never answered
            with pytest.raises(UndeclaredTypeOrRelation):
                eng.lookup(sp, st, sn)
            continue
        res = eng.lookup(sp, st, sn)
        keys, excluded = eng.result_keys(res), eng.excluded_keys(res)
        assert not keys & excluded
        for (t, rel) in sorted(ast):
            want = {on for on in sorted(names.get(t, set())) + [GHOST, '*', sn]
                    if oracle.check(sp, st, sn, rel, t, on)}
            trues += len(want)
            star = (t, rel) in res.markers
            assert star == ('*' in want), (ctx, (sp, st, sn), rel, t, '*', sorted(present))
            for on in sorted(names.get(t, set())) + [GHOST] + ([sn] if sn != '*' else []):
                got = (t, on, rel) in keys or (star and (t, on, rel) not in excluded)
                assert got == (on in want), (
                    f'{ctx}: lookup{(sp, st, sn)} covers {t}:{on}#{rel} = {got}, ORACLE '
                    f'{on in want}\n{schema}\n{sorted(present)}')
            if rng.random() < 0.25:
                bitmap = eng.lookup_ordinals(sp, st, sn, t, rel)
                listed = set(eng.store.names(t, bitmap).values())
                assert len(listed) == len(bitmap)
                assert listed == want & mentioned.get(t, set()), (
                    f'{ctx}: lookup_ordinals{(sp, st, sn)} {t}#{rel} = {sorted(listed)}, '
                    f'ORACLE {sorted(want & mentioned.get(t, set()))}\n{schema}\n'
                    f'{sorted(present)}')
            if rng.random() < 0.1:
                on = rng.choice(sorted(names.get(t, {GHOST})) + [GHOST, '*'])
                assert eng.check(sp, st, sn, rel, t, on) == oracle.check(sp, st, sn, rel, t, on), (
                    f'{ctx}: check{(sp, st, sn, rel, t, on)}\n{schema}\n{sorted(present)}')
    return trues


def _drive(schema, pool, rng, ops, ctx, *, owc=frozenset(), n_add=8) -> int | None:
    """Random adds, compare, random removes, compare. None if the schema is refused."""
    try:
        session, eng = _open(schema, ops, owc)
    except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError):
        return None
    try:
        present: set = set()

        def add(k):
            for raw in rng.sample(pool, min(k, len(pool))):
                try:
                    if eng.add(*raw):
                        present.add(raw)
                except AdmissionRejected:
                    pass

        add(n_add)
        trues = _compare(eng, schema, present, pool, rng, ctx)
        for raw in rng.sample(sorted(present), len(present) // 2):
            eng.remove(*raw)
            present.discard(raw)
        add(2)
        trues += _compare(eng, schema, present, pool, rng, ctx + ' after removes')
        eng.check_invariants()
        return trues
    finally:
        session.close()


def _assert_not_vacuous(results, least):
    driven = [r for r in results if r is not None]
    assert len(driven) >= least, f'only {len(driven)} of {len(results)} schemas were driven'
    assert sum(1 for r in driven if r > 10) >= least // 2, 'the sweep compared empty worlds'


def test_generated_schemas_agree_with_the_oracle():
    rng = random.Random(332)
    asts = list(_sweep_schema_asts(n=14, seeds=(3321, 3322, 3323)))
    results = [_drive(unparse_schema_ast(ast), _op_pool(ast), rng,
                      ALL_SETOPS[i % len(ALL_SETOPS)], f'sweep {i}')
               for i, ast in enumerate(asts)]
    _assert_not_vacuous(results, 25)


def test_recursive_schemas_agree_with_the_oracle():
    """The Confluence motif, mutual recursion included, over parent data that may be cyclic."""
    rng = random.Random(3320)
    results = []
    for i in range(20):
        flags = [rng.random() < 0.5 for _ in range(5)]
        rs = _rec_schema(rng.choice(('and', 'inner')), *flags)
        pool = sorted(set(rs.pool))
        results.append(_drive(rs.text, pool, rng, ALL_SETOPS[i % len(ALL_SETOPS)],
                              f'recursive {i} {rs.flavour}', n_add=16))
    assert None not in results
    _assert_not_vacuous(results, 20)


def test_object_wildcard_and_star_configs_agree_with_the_oracle():
    """``genswarm`` witnesses: star tuplesets, wildcard usersets, object wildcards, booleans.
    Object-wildcard tuples are added to the pool here (the pool generator writes none)."""
    rng = random.Random(33200)
    configs = list(enumerate_configs(3))
    results, with_owc = [], 0
    for i, config in enumerate(rng.sample(configs, min(60, len(configs)))):
        ast, owc = witness(config)
        pool = swarm_op_pool(ast)
        pool = sorted(set(pool) | {raw[:5] + ('*',) for raw in pool if (raw[4], raw[3]) in owc})
        got = _drive(unparse_schema_ast(ast), pool, rng, ALL_SETOPS[i % len(ALL_SETOPS)],
                     f'swarm {i} owc={sorted(owc)}', owc=owc, n_add=9)
        results.append(got)
        with_owc += got is not None and bool(owc)
    _assert_not_vacuous(results, 20)
    assert with_owc >= 5, f'only {with_owc} driven configs declare an object wildcard'


GHOST_WITNESS = '''
type user
type group
  relations
    define owner: [user]
    define member: [user] or owner
type doc
  relations
    define parent: [group, group:*]
    define viewer: [group:*#member]
    define reader: member from parent
'''


@OPS
def test_a_ghost_userset_is_not_its_own_witness(ops):
    """``group:g#owner`` is a member of ``g`` by the self-relation, but ``[group:*#member]``
    and a ``group:*`` parent need a TUPLE-MENTIONED group as the witness."""
    session, eng = _open(GHOST_WITNESS, ops)
    base = {('member', 'group', '*', 'viewer', 'doc', 'd'), ('...', 'group', '*', 'parent', 'doc', 'd')}
    for raw in base:
        eng.add(*raw)
    mention = ('...', 'user', 'x', 'owner', 'group', 'g')
    for present, want in ((base, False), (base | {mention}, True), (base, False)):
        if mention in present:
            eng.add(*mention)
        elif eng.store.has(*mention):
            eng.remove(*mention)                    # g keeps its ordinal, as a ghost
        for rel in ('viewer', 'reader'):
            q = ('owner', 'group', 'g', rel, 'doc', 'd')
            assert Oracle(GHOST_WITNESS, [OracleTuple(*r) for r in present]).check(*q) is want
            assert eng.check(*q) is want, (rel, want)
    session.close()


REFUSED_BY_THE_COMPILER = '''
type user
type doc
  relations
    define parent: [doc]
    define a: [user, user:*, doc#b, doc:*#b]
    define b: [user]
    define c: a but not b
    define d: a and b
    define e: [user] or c
    define f: c from parent
'''


def _by_hand(session, store_id, ops, ast):
    """A ``BitmapEngine`` without its admission engine, for a schema the compiler refuses."""
    eng = BitmapEngine.__new__(BitmapEngine)
    eng.session, eng.store_id, eng.ops, eng.ast = session, store_id, ops, ast
    eng.store = BitmapStore(session, store_id, ops)
    eng.store.open()
    eng.evaluator = evaluator_mod.Evaluator(eng.store, ast)
    eng._declared = declared_relations(ast, frozenset(t for t, _rel in ast))
    eng._keys, eng._serial = sorted(ast), id(eng)
    return eng


@OPS
def test_exclusions_under_an_object_wildcard(ops):
    """``a but not b`` with ``a`` granted on ``doc:*``: a marker WITH exclusions. The compiler
    refuses an object wildcard on a boolean relation, so no engine built from a schema gets
    here; the algebra must be right all the same (it is what would serve that shape). The
    engine is assembled by hand, without its admission; the oracle takes the schema."""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    ast = parse_schema_ast(REFUSED_BY_THE_COMPILER)
    names = {'user': ['u1', 'u2'], 'doc': ['d1', 'd2']}
    pool = sorted({(p, t, s, rel, 'doc', o) for (p, t, stars, rel) in (
        ('...', 'user', ['*'], 'a'), ('...', 'user', [], 'b'), ('b', 'doc', ['*'], 'a'),
        ('...', 'user', [], 'e'), ('...', 'doc', [], 'parent'))
        for s in names[t] + stars for o in names['doc'] + ['*']})
    rng = random.Random(9)
    excluded = 0
    with Session(engine) as session:
        for i in range(12):
            eng = _by_hand(session, f'x{i}', ops, ast)
            present = set(rng.sample(pool, 9)) | {('...', 'user', '*', 'a', 'doc', '*'),
                                                  ('b', 'doc', '*', 'a', 'doc', '*')}
            for raw in sorted(present):
                assert eng.store.apply_add(*raw)
            _compare(eng, REFUSED_BY_THE_COMPILER, present, pool, rng, f'refused {i}')
            for sp, st, sn in (('...', 'user', 'u1'), ('b', 'doc', 'd1'), ('b', 'doc', GHOST)):
                excluded += len(eng.excluded_keys(eng.lookup(sp, st, sn)))
    assert excluded > 10, 'no marker carried an exclusion: the test compared nothing new'


EXCLUDED_ONLY = '''
type user
type folder
  relations
    define b: [user]
type doc
  relations
    define parent: [folder]
    define a: [user]
    define c: a but not b from parent
'''


@OPS
def test_a_rolled_back_exclusion_is_refused(ops):
    """The object is named by ``excluded_node_ids`` ALONE (no relation on it is held), so only
    an anchor taken from the exclusions can tell that its ordinal went to another object.
    Hand-assembled for the reason above.
    REDS (mutant), anchors from ``node_ids`` alone: ``Failed: DID NOT RAISE StaleLookupIds``."""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        eng = _by_hand(session, 'x', ops, parse_schema_ast(EXCLUDED_ONLY))
        add = eng.store.apply_add
        assert add('...', 'user', 'u', 'a', 'doc', '*')
        assert add('...', 'user', 'u', 'b', 'folder', 'f')
        session.commit()
        kept = eng.lookup('...', 'user', 'u')
        assert add('...', 'folder', 'f', 'parent', 'doc', 'secret')
        lost = eng.lookup('...', 'user', 'u')
        assert eng.result_keys(lost) == {('folder', 'f', 'b')}
        assert eng.excluded_keys(lost) == {('doc', 'secret', 'c')}
        session.rollback()
        assert add('...', 'folder', 'f', 'parent', 'doc', 'other')      # the same ordinal
        with pytest.raises(StaleLookupIds, match='rolled back'):
            eng.excluded_keys(lost)
        assert eng.excluded_keys(kept) == set()                 # it names nothing rolled back


# ---------------------------------------------------------------------------------------
# Cost shape: statement counts
# ---------------------------------------------------------------------------------------

SCALE_SCHEMA = '''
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
    define public: [user:*]
    define blocked: [user]
    define viewer: ([user, group#member] or public or viewer from parent) but not blocked
'''


class _Statements:
    def __init__(self, session):
        self.bind, self.seen = session.get_bind(), []

    def _on(self, _conn, _cursor, statement, params, _context, _many):
        self.seen.append((statement, params))

    def __enter__(self):
        event.listen(self.bind, 'before_cursor_execute', self._on)
        return self.seen

    def __exit__(self, *_exc):
        event.remove(self.bind, 'before_cursor_execute', self._on)


def _scaled(n):
    session, eng = _open(SCALE_SCHEMA)
    eng.add('...', 'user', 'u', 'member', 'group', 'g')
    eng.add('member', 'group', 'g', 'viewer', 'folder', 'f')
    for i in range(n):
        d = f'd{i}'
        eng.add(*(('...', 'user', '*', 'public', 'doc', d) if i % 3 == 0 else
                  ('member', 'group', 'g', 'viewer', 'doc', d) if i % 3 == 1 else
                  ('...', 'folder', 'f', 'parent', 'doc', d)))
        if i % 5 == 0:
            eng.add('...', 'user', 'u', 'blocked', 'doc', d)
    session.commit()
    return session, eng


def test_a_lookup_issues_the_same_statements_at_any_object_count():
    """No per-candidate loop: 12 documents or 240, reached through a star, a group and a
    parent, cost the same number of statements, for a member and for a ghost subject."""
    counts = {}
    for n in (12, 240):
        session, eng = _scaled(n)
        for who in ('u', GHOST):
            with _Statements(session) as seen:
                bitmap = eng.lookup_ordinals('...', 'user', who, 'doc', 'viewer')
            blocked = -(-n // 5)
            assert len(bitmap) == (n - blocked if who == 'u' else -(-n // 3))
            counts[(who, n)] = len(seen)
            with _Statements(session) as seen:
                eng.lookup('...', 'user', who)
            counts[(who, n, 'lookup')] = len(seen)
            with _Statements(session) as seen:
                eng.check('...', 'user', who, 'viewer', 'doc', 'd1')
            counts[(who, n, 'check')] = len(seen)
        session.close()
    for (who, _n, *what), count in counts.items():
        assert count == counts[(who, 12, *what)], counts
        assert 0 < count < 40, counts


PAGES = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user]
    define ok: [user:*]
    define view: (entry or view from parent) and ok
'''


def test_a_recursive_relation_reads_each_row_once():
    """A 30-page chain needs about 30 rounds; the child rows are read one new member at a
    time, never the whole visible set again (semi-naive), so the bound parents asked for over
    the whole lookup are the visible pages, once each."""
    n = 30
    session, eng = _open(PAGES)
    eng.add('...', 'user', 'u', 'entry', 'page', 'p0')
    for i in range(n):
        eng.add('...', 'user', '*', 'ok', 'page', f'p{i}')
        if i:
            eng.add('...', 'page', f'p{i - 1}', 'parent', 'page', f'p{i}')
    asked = []
    real = eng.store.subj_rows

    def spy(*args):
        if args[1] == 'parent':
            asked.extend(args[4] if len(args) > 4 else ['scan'])
        return real(*args)

    eng.store.subj_rows = spy
    assert len(eng.lookup_ordinals('...', 'user', 'u', 'page', 'view')) == n
    assert len(asked) == n and len(set(asked)) == n, asked
    session.close()


@OPS
def test_in_lists_and_range_scans_agree(monkeypatch, ops):
    session, eng = _open(SCALE_SCHEMA, ops)
    rng = random.Random(5)
    for i in range(20):
        eng.add('...', 'user', 'u', 'member', 'group', f'g{i}')
    for i in range(60):
        eng.add('member', 'group', f'g{rng.randrange(30)}', 'viewer', 'doc', f'd{i}')
    scans = []
    real = eng.store.subj_rows
    eng.store.subj_rows = lambda *a: (scans.append(len(a) == 4), real(*a))[1]
    answers = []
    for least, fraction in ((10 ** 9, 1.0), (1, 0.0)):
        monkeypatch.setattr(evaluator_mod, '_SCAN_MIN', least)
        monkeypatch.setattr(evaluator_mod, '_SCAN_FRACTION', fraction)
        scans.clear()
        answers.append(set(eng.lookup_ordinals('...', 'user', 'u', 'doc', 'viewer')))
        assert any(scans) == (least == 1) and scans, 'the strategy under test did not run'
    assert answers[0] == answers[1] and 0 < len(answers[0]) < 60
    session.close()


def test_a_deep_group_chain_does_not_recurse():
    session, eng = _open(SCALE_SCHEMA)
    n = 150
    eng.add('...', 'user', 'u', 'member', 'group', 'g0')
    for i in range(1, n):
        eng.add('member', 'group', f'g{i - 1}', 'member', 'group', f'g{i}')
    eng.add('member', 'group', f'g{n - 1}', 'viewer', 'doc', 'd')
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack()) + 120)       # below the chain's depth
    try:
        assert eng.check('...', 'user', 'u', 'viewer', 'doc', 'd') is True
    finally:
        sys.setrecursionlimit(limit)
    session.close()


# ---------------------------------------------------------------------------------------
# Independence, and lookup ids
# ---------------------------------------------------------------------------------------

def test_no_read_asks_the_set_engine(monkeypatch):
    session, eng = _scaled(12)
    before = (eng.check('...', 'user', 'u', 'viewer', 'doc', 'd1'),
              # a False answer too: an engine that asks the set engine only when L0 says no
              eng.check('...', 'user', 'u', 'viewer', 'doc', 'd0'),
              eng.result_keys(eng.lookup('...', 'user', 'u')),
              set(eng.lookup_ordinals('...', 'user', 'u', 'doc', 'viewer')))

    def refuse(*_a, **_k):
        raise AssertionError('a bitmap read asked the set engine')

    for name in ('check', '_check_eval', 'expand', 'lookup', '_lookup', 'lookup_reverse',
                 'population', '_object_ids', '_reverse_neighbors_key'):
        monkeypatch.setattr(SetEngine, name, refuse)
    eng.set_engine.node_sets = eng.set_engine.member_of = eng.set_engine.interner = None
    after = (eng.check('...', 'user', 'u', 'viewer', 'doc', 'd1'),
             eng.check('...', 'user', 'u', 'viewer', 'doc', 'd0'),
             eng.result_keys(eng.lookup('...', 'user', 'u')),
             set(eng.lookup_ordinals('...', 'user', 'u', 'doc', 'viewer')))
    assert before == after and before[:2] == (True, False) and before[2] and before[3]
    session.close()


def test_lookup_ids_survive_writes_and_are_refused_after_a_rebuild():
    session, eng = _scaled(6)
    res = eng.lookup('...', 'user', 'u')
    keys = eng.result_keys(res)
    assert ('doc', 'd1', 'viewer') in keys
    eng.remove('member', 'group', 'g', 'viewer', 'doc', 'd1')      # d1 becomes a ghost
    eng.add('...', 'user', 'new', 'member', 'group', 'other')
    assert eng.result_keys(res) == keys                             # ordinals not reused
    session.commit()
    second = BitmapEngine(session, 'e', SCALE_SCHEMA)
    with pytest.raises(StaleLookupIds, match='another engine instance'):
        second.result_keys(res)
    second.rebuild()                                                # by ANOTHER instance
    with pytest.raises(StaleLookupIds, match='rebuilt'):
        eng.result_keys(res)
    with pytest.raises(StaleLookupIds, match='rebuilt'):
        eng.excluded_keys(res)
    session.close()
