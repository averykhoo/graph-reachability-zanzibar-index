"""The bitmap engine's object side: ``check``, ``check_many``, ``lookup_reverse``, ``expand``.

The referee is the brute-force oracle. The generated worlds below hold at least 100,000
(subject, relation, object) facts, each asked through ``lookup_reverse`` and ``check_many``;
two larger runs of the same generator (``_sweep`` at scale 4, seeds 777 and 20261223) compared
437,694 and 445,418 with 0 wrong. SQLite files, and PostgreSQL when ``ZANZIBAR_TEST_DSN`` is
set. Cost is held as statement counts, never as time.

Sabotage evidence (2026-12-23, one mutant at a time in a copy of the tree). Counts are failed
tests on SQLite / PostgreSQL 16; the control is ``52 passed`` / ``36 passed``.
S5, S7, S11 to S13 and S19 ran on this module; the rest before its last two tests were added to it, with
``48 passed`` / ``32 passed`` as the control (S27 on the server ran on this module).

    S1  no self-relation -> 15 / 15:
          lookup_reverse(parent, doc, d1) covers doc:d1#parent = False, ORACLE True
    S2  the row of ``T:*`` ignored -> 4 / 4: object wildcards 0:
          lookup_reverse(viewer, folder, f2) covers group:g1#member = False, ORACLE True
    S3  one fixpoint round -> 2 / 2: cycles 1:
          lookup_reverse(view, page, p1) covers page:p2#view = False, ORACLE True
    S4  ``but not`` sees direct grants only, not those of usersets -> 8 / 8 (a false ALLOW):
          lookup_reverse(r3, doc, d1) covers doc:d1#r0 = True, ORACLE False
    S5  ``[U:*#p]`` opens no instance -> 2 / 2:
          AssertionError: ('...', 'user', 'x', 'viewer', 'doc', 'd')   assert False is (...)
    S6  a star parent opens no instance -> 2 / 2:
          lookup_reverse(viewer, doc, d1) covers group:g1#member = False, ORACLE True
    S7  an object nobody mentions is a witness -> 2 / 2 (a false ALLOW):
          AssertionError: ('owner', 'group', 'g', 'viewer', 'doc', 'd')   assert True is (...)
    S8  one stand-in for every unmentioned object -> 2 / 2 (a false ALLOW):
          assert [True, True, ... False, False] == [True, False,... False, False]
    S9  ``or`` of two "everyone except": exceptions added up -> 2 / 2:
          lookup_reverse(f, doc, d1) covers user:u1#... = False, ORACLE True
    S10 ``or``: a listed member stays an exception -> 2 / 2:
          lookup_reverse(e, doc, d2) covers user:u2#... = False, ORACLE True
    S11 ``and`` of two "everyone except": only the common exceptions -> 2 / 2 (a false ALLOW):
          lookup_reverse(both, doc, d) covers user:u2#... = True, ORACLE False
    S12 ``and`` of "everyone except" and a list: the exceptions not taken off -> 2 / 2 (same):
          lookup_reverse(mixed, doc, d) covers user:u1#... = True, ORACLE False
    S13 ``but not`` between two "everyone except" gives the first's exceptions -> 2 / 2:
          lookup_reverse(nested, doc, d) covers user:u1#... = False, ORACLE True
    S14 "everyone except" ``but not`` a list: the list forgotten -> 8 / 8 (a false ALLOW):
          lookup_reverse(r2, doc, d1) covers user:u2#... = True, ORACLE False
    S15 the star of ``T:*``'s row lost beside the object's own row -> 3 / 3:
          lookup_reverse(viewer, doc, d1) covers user:zz-ghost#... = False, ORACLE True
    S16 the first grant ends every ``check``, under ``but not`` too -> 17 / 14 (a false ALLOW):
          check('...', 'user', 'zz-ghost', 'r1', 'doc', 'd1') = True
    S17 no early stop -> 1 / 1: AssertionError: u   assert 2 == 1
    S18 one query per object -> 2 / 2: assert 19 == 6
    S19 the audit compares its roots only -> 1 / 1: Failed: DID NOT RAISE AssertionError
    S20 exclusions dropped from the result -> 8 / 8 (a false ALLOW):
          assert set() == {('user', 'mallory', '...')}
    S21 no anchors on the result -> 2 / 2: Failed: DID NOT RAISE StaleLookupIds
    S22 a narrowed ``lookup`` evaluates everything -> 1 / 1:
          assert {('doc', 'blo...p', 'member')} == {('folder', '...p', 'member')}
    S23 a batch answered for its first subject -> 8 / 8 (a false ALLOW):
          check_many(('...', 'doc', 'd2', 'parent', 'doc', 'd1'), True)
    S24 ``check`` asks the set engine -> 5 / 5: assert 0 == 6
    S25 the stand-in goes out as an id -> 9 / 9:
          assert {12884901887,..., 21474836479} == set()
    S26 a range scan returns empty rows -> 2 / 2: ``assert answers[0] == answers[1]``
    S27 the "snapshot" arm reads without one -> 8 / 4: AssertionError: [4]   assert True is ...

S5, S7, S11, S12 and S13 were GREEN at first: ``test_operators_over_everyone_except`` and
``test_a_wildcard_userset_stands_for_the_mentioned_objects`` were added for them.
"""
# TK-332; docs/tk332-finish-plan-2026-12-23.md D8 and build step 2. The schemas that notice each
# mistake are those of its probe P2: a generic sweep passed two of the breaks.
from __future__ import annotations

import inspect
import random
import sys
import warnings

import pytest
from sqlalchemy import event
from sqlmodel import Session

from tests.bitmap_local import LocalBitmap, unchecked
from tests.dbengine import shared_engine
from tests.genswarm import enumerate_configs, swarm_op_pool, witness
from tests.oracle import Oracle, OracleTuple
# ``engine`` is that module's fixture: SQLite in three modes, or the server.
from tests import test_bitmap_read_isolation as isolation
from tests.test_bitmap_read_isolation import G_VIEWS_D, U_IN_G, U_VIEWS_D, engine  # noqa: F401
from tests.test_hypothesis import _op_pool, _rec_schema, _sweep_schema_asts
from tests.test_lookup_oracle import (_UNDECLARED_FROM_CHAIN_SCHEMA, OWC_STAR_TTU_SHAPES,
                                      _names_by_type, _owc_star_ttu_pool, _subject_candidates)
from tests.test_wildcard_property import CROSSABLE_WC, _crossable_raw_tuples
from zanzibar.bitmapengine import (BitmapView, BmObj, ObjectEvaluator,
                                   evaluator as evaluator_mod)
from zanzibar.schema import (AdmissionRejected, CyclicDerivedDependency, UnsupportedByGraphIndex,
                             parse_schema_ast, unparse_schema_ast)
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import StaleLookupIds
from zanzibar.store.source import snapshot_read

GHOST = 'zz-ghost'
OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)


@pytest.fixture
def db(tmp_path):
    made = shared_engine(tmp_path, 'objects.db')
    with Session(made) as session:
        yield session
        session.rollback()
    made.dispose()


def _open(session, schema, ops=None, owc=frozenset(), store_id='o'):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                 # UnprovenExtensionWarning
        return LocalBitmap(session, store_id, schema, set_ops=ops, object_wildcard_shapes=owc)


def _u(name, rel, t, o):
    return ('...', 'user', name, rel, t, o)


def _g(name, rel, t, o):
    return ('member', 'group', name, rel, t, o)


# --------------------------------------------------------------------------- #
# Breadth: generated worlds against the oracle, by name
# --------------------------------------------------------------------------- #

class Tally:
    def __init__(self):
        self.facts = self.true = self.excluded = self.worlds = 0


def _compare(eng, schema, present, pool, rng, ctx, tally):
    """Every subject candidate against every relation of every object, both ways of asking."""
    oracle = Oracle(schema, [OracleTuple(*r) for r in sorted(present)])
    names = _names_by_type(pool)
    subjects = [s for s in _subject_candidates(eng.ast, names)
                if s[0] == '...' or (s[1], s[0]) in eng.ast]
    batch, answers = [], []
    for t, rel in sorted(eng.ast):
        for on in [*sorted(names.get(t, ())), GHOST, '*']:
            own = [] if on == '*' else [(r, t, on) for of, r in sorted(eng.ast) if of == t]
            res = eng.lookup_reverse(rel, t, on)
            keys, excluded = eng.result_keys(res), eng.excluded_keys(res)
            assert not keys & excluded and '*' not in {n for _t, n, _p in keys | excluded}
            assert not any((k[0], k[2]) in res.markers for k in keys)         # the normal form
            assert {(k[0], k[2]) for k in excluded} <= res.markers
            tally.excluded += len(excluded)
            for sp, st, sn in dict.fromkeys(subjects + own):
                want = oracle.check(sp, st, sn, rel, t, on)
                star = (st, sp) in res.markers
                got = star if sn == '*' else ((st, sn, sp) in keys
                                              or (star and (st, sn, sp) not in excluded))
                assert got == want, (
                    f'{ctx}: lookup_reverse({rel}, {t}, {on}) covers {st}:{sn}#{sp} = {got}, '
                    f'ORACLE {want}\n{schema}\n{sorted(present)}')
                batch.append((sp, st, sn, rel, t, on))
                answers.append(want)
    got = eng.check_many(batch)
    wrong = [(q, g) for q, g, w in zip(batch, got, answers, strict=True) if g != w]
    assert not wrong, f'{ctx}: check_many{wrong[0]}\n{schema}\n{sorted(present)}'
    for i in rng.sample(range(len(batch)), min(25, len(batch))):
        assert eng.check(*batch[i]) == answers[i], (
            f'{ctx}: check{batch[i]} = {not answers[i]}\n{schema}\n{sorted(present)}')
    tally.facts += len(batch)
    tally.true += sum(answers)


def _drive(session, schema, pool, rng, ctx, tally, *, owc=frozenset(), n=8):
    """Adds, compare, removes, compare; one store id and no commit. Skips a refused schema."""
    ops = ALL_SETOPS[tally.worlds % len(ALL_SETOPS)]
    try:
        eng = _open(session, schema, ops, owc)
    except (UnsupportedByGraphIndex, CyclicDerivedDependency, ValueError):
        return
    present: set = set()

    def add(k):
        for raw in rng.sample(pool, min(k, len(pool))):
            try:
                if eng.add(*raw):
                    present.add(raw)
            except AdmissionRejected:
                pass
    add(n)
    _compare(eng, schema, present, pool, rng, ctx, tally)
    for raw in rng.sample(sorted(present), len(present) // 2):
        eng.remove(*raw)
        present.discard(raw)
    _compare(eng, schema, present, pool, rng, ctx + ' after removes', tally)
    assert eng.check_agreement(sample=1) > 0
    session.rollback()
    tally.worlds += 1


TWO_RECURSIVE_ARMS = '''
type user
type page
  relations
    define parent: [page]
    define link: [page]
    define ok: [user, user:*]
    define grant: [user]
    define view: (grant or view from parent) and (ok or view from link)
'''


def _pages(rng):
    """Pages with parent and link cycles, a grant and two open pages."""
    links = [('...', 'page', f'p{a}', rel, 'page', f'p{b}') for rel in ('parent', 'link')
             for a in range(1, 7) for b in range(1, 7) if a != b]
    return (rng.sample(links, 18) + [('...', 'user', '*', 'ok', 'page', f'p{b}') for b in (1, 2)]
            + [('...', 'user', 'u1', 'grant', 'page', p) for p in ('p1', 'p3')])


def _worlds(family, rng, load, scale):
    """``(schema, pool, object wildcards, tuples to add)``."""
    if family == 'sweep':
        for ast in _sweep_schema_asts(n=8 * scale, seeds=(3323, 3324)):
            yield unparse_schema_ast(ast), _op_pool(ast), frozenset(), 8
    elif family == 'recursive':
        for _ in range(8 * scale):
            rs = _rec_schema(rng.choice(('and', 'inner')), *[rng.random() < .5 for _ in range(5)])
            yield rs.text, sorted(set(rs.pool)), frozenset(), 16
    elif family == 'cycles':
        for _ in range(10 * scale):
            yield TWO_RECURSIVE_ARMS, _pages(rng), frozenset(), 22
    elif family == 'object wildcards':
        for _ in range(4 * scale):
            yield load('owc_star_ttu.fga'), _crossable_raw_tuples(), CROSSABLE_WC, 16
            yield load('owc_star_ttu.fga'), _owc_star_ttu_pool(), OWC_STAR_TTU_SHAPES, 16
    else:
        for config in rng.sample(list(enumerate_configs(3)), 25 * scale):
            ast, owc = witness(config)
            pool = swarm_op_pool(ast)
            pool = sorted(set(pool) | {r[:5] + ('*',) for r in pool if (r[4], r[3]) in owc})
            yield unparse_schema_ast(ast), pool, owc, 9


#: family -> (facts, true ones) it must reach at scale 1; together at least 100,000 facts
FAMILIES = {'sweep': (17_000, 600), 'recursive': (21_000, 700), 'cycles': (22_000, 700),
            'object wildcards': (26_000, 800), 'swarm': (20_000, 500)}


def _sweep(session, family, load, scale=1, seed=332):
    rng, tally = random.Random(f'{family}-{seed}'), Tally()
    for i, (schema, pool, owc, n) in enumerate(_worlds(family, rng, load, scale)):
        _drive(session, schema, pool, rng, f'{family} {i}', tally, owc=owc, n=n)
    return tally


@pytest.mark.parametrize('family', FAMILIES)
def test_generated_worlds_agree_with_the_oracle(db, load_fga_schema, family):
    tally = _sweep(db, family, load_fga_schema)
    facts, true = FAMILIES[family]
    assert tally.facts >= facts and tally.true >= true, vars(tally)


REFUSED_BY_THE_COMPILER = '''
type user
type doc
  relations
    define parent: [doc]
    define a: [user, user:*, doc#b, doc:*#b]
    define b: [user, user:*]
    define c: a but not b
    define d: a and b
    define e: [user] or c
    define f: c from parent
'''


@OPS
def test_operators_over_wildcards_on_both_sides(db, ops):
    """Every pair of listed and all-but-listed operands under ``and`` / ``but not`` / ``or``,
    object wildcards on boolean relations included (the compiler refuses those, so the engine is
    assembled without its admission; the oracle takes the schema)."""
    ast, rng, tally = parse_schema_ast(REFUSED_BY_THE_COMPILER), random.Random(8), Tally()
    names = {'user': ['u1', 'u2'], 'doc': ['d1', 'd2']}
    pool = sorted({(p, t, s, rel, 'doc', o) for p, t, stars, rel in (
        ('...', 'user', ['*'], 'a'), ('...', 'user', ['*'], 'b'), ('b', 'doc', ['*'], 'a'),
        ('...', 'user', [], 'e'), ('...', 'doc', [], 'parent'))
        for s in names[t] + stars for o in names['doc'] + ['*']})
    for i in range(10):
        eng = unchecked(db, f'x{i}', ops, ast)
        present = set(rng.sample(pool, 10)) | {('...', 'user', '*', 'a', 'doc', rng.choice('*1'))}
        for raw in sorted(present):
            assert eng.store.apply_add(*raw)
        _compare(eng, REFUSED_BY_THE_COMPILER, present, pool, rng, f'refused {i}', tally)
        assert eng.check_agreement() > 500
    assert tally.excluded > 50 and tally.true > 500, vars(tally)


EXCEPTIONS = '''
type user
type doc
  relations
    define x: [user, user:*]
    define y: [user]
    define z: [user, user:*]
    define w: [user]
    define p: x but not y
    define q: z but not w
    define both: p and q
    define only: p but not q
    define either: p or q
    define mixed: p and y
    define nested: x but not only
'''


@OPS
def test_operators_over_everyone_except(db, ops):
    """Operands that are BOTH "everyone except some", with different exceptions: no other world
    here has them (three wrong rules survived all of them)."""
    rng, tally = random.Random(13), Tally()
    pool = [_u(n, r, 'doc', 'd') for r in 'xyzw' for n in ('u1', 'u2', 'u3')]
    for i in range(20):
        eng = _open(db, EXCEPTIONS, ops, store_id=f'a{i}')
        present = {_u('*', 'x', 'doc', 'd'), *rng.sample(pool, 5)}
        if i % 4:
            present.add(_u('*', 'z', 'doc', 'd'))
        for raw in sorted(present):
            eng.add(*raw)
        _compare(eng, EXCEPTIONS, present, pool, rng, f'exceptions {i}', tally)
    assert tally.excluded > 100, vars(tally)


WITNESS = '''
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
def test_a_wildcard_userset_stands_for_the_mentioned_objects(db, ops):
    """``x`` views ``d`` as a member of SOME group. ``group:g#owner`` is a member of ``g`` by the
    self-relation, but only a group that a tuple mentions counts: not before ``g`` is, and not
    after, though it keeps its ordinal."""
    eng = _open(db, WITNESS, ops)
    base = {('member', 'group', '*', 'viewer', 'doc', 'd'),
            ('...', 'group', '*', 'parent', 'doc', 'd')}
    for raw in base:
        eng.add(*raw)
    mention = _u('x', 'owner', 'group', 'g')
    rng, tally = random.Random(1), Tally()
    for present in (base, base | {mention}, base):
        if mention in present:
            eng.add(*mention)
        elif eng.store.has(*mention):
            eng.remove(*mention)
        for rel in ('viewer', 'reader'):
            for q in (_u('x', rel, 'doc', 'd'), ('owner', 'group', 'g', rel, 'doc', 'd')):
                assert eng.check(*q) is (mention in present), q
        _compare(eng, WITNESS, present, [*base, mention], rng, 'witness', tally)


# --------------------------------------------------------------------------- #
# Written by hand
# --------------------------------------------------------------------------- #

SCHEMA = '''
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
    define blocked: [user, group#member]
    define seen: [user, group#member] or public or viewer from parent
    define viewer: seen but not blocked
'''


@OPS
def test_but_not_applies_after_the_union_over_usersets(db, ops):
    """``u`` is let in by ``g1`` and blocked by ``g2``; no single userset holds both facts."""
    eng = _open(db, SCHEMA, ops)
    for raw in (_u('u', 'member', 'group', 'g1'), _u('u', 'member', 'group', 'g2'),
                _u('v', 'member', 'group', 'g1'), _g('g1', 'seen', 'doc', 'd'),
                _g('g2', 'blocked', 'doc', 'd')):
        eng.add(*raw)
    got = eng.expand('viewer', 'doc', 'd')
    assert got.keys == {('user', 'v', '...'), ('group', 'g1', 'member'), ('doc', 'd', 'seen'),
                        ('doc', 'd', 'viewer'), ('doc', 'd', 'public')}
    assert got.markers == got.excluded_keys == set()
    assert eng.check(*_u('u', 'viewer', 'doc', 'd')) is False
    assert eng.check(*_u('v', 'viewer', 'doc', 'd')) is True


@OPS
def test_everyone_except(db, ops):
    """``[user:*] but not blocked``: the users are never read, only the exceptions."""
    eng = _open(db, SCHEMA, ops)
    eng.add(*_u('*', 'public', 'doc', 'd'))
    for i in range(20):
        eng.add(*_u(f'u{i}', 'member', 'group', 'g'))
    eng.add(*_u('mallory', 'blocked', 'doc', 'd'))
    eng.store.population = lambda t: pytest.fail(f'read every {t}')
    res = eng.lookup_reverse('viewer', 'doc', 'd')
    assert res.markers == {('user', '...')}
    assert eng.excluded_keys(res) == {('user', 'mallory', '...')}
    assert {k[0] for k in eng.result_keys(res)} == {'doc'}
    for name, want in (('mallory', False), ('u1', True), (GHOST, True), ('*', True)):
        assert eng.check(*_u(name, 'viewer', 'doc', 'd')) is want
    eng.add(*_g('g', 'blocked', 'doc', 'd'))
    assert len(eng.expand('viewer', 'doc', 'd').excluded_keys) == 21


@OPS
def test_the_self_relation_and_an_object_nobody_mentions(db, ops):
    """``doc:zz-ghost#seen`` holds ``viewer`` on ``doc:zz-ghost`` in an empty store, and on no
    other document. It has no ordinal, so it goes out by key."""
    eng = _open(db, SCHEMA, ops)
    res = eng.lookup_reverse('viewer', 'doc', GHOST)
    assert res.node_ids == set() == res.markers
    assert res.implicit_keys == eng.result_keys(res) == {
        ('doc', GHOST, r) for r in ('viewer', 'seen', 'public')}
    questions = [('seen', 'doc', GHOST, 'viewer', 'doc', GHOST),
                 ('seen', 'doc', GHOST, 'viewer', 'doc', 'other'),
                 ('seen', 'doc', 'other', 'viewer', 'doc', GHOST),
                 ('seen', 'doc', '*', 'viewer', 'doc', '*'),
                 ('seen', 'doc', '*', 'viewer', 'doc', GHOST)]
    want = [True, False, False, False, False]
    assert eng.check_many(questions) == [eng.check(*q) for q in questions] == want
    eng.add(*_u('u', 'blocked', 'doc', GHOST))                          # now it has one
    res = eng.lookup_reverse('viewer', 'doc', GHOST)
    assert res.implicit_keys == set() and len(eng.result_keys(res)) == 3


def test_a_userset_of_an_undeclared_relation_is_not_listed(db):
    """``r1 from parent`` over a folder that declares no ``r1``: no read may name
    ``folder:f1#r1``, so none lists it. The bare subjects of that type stay."""
    eng = _open(db, _UNDECLARED_FROM_CHAIN_SCHEMA)
    ref = SetEngine(db, 'o', _UNDECLARED_FROM_CHAIN_SCHEMA)
    for raw in (('...', 'user', 'u1', 'r1', 'doc', 'd2'), ('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
                ('...', 'doc', 'd2', 'parent', 'doc', 'd1')):
        eng.add(*raw)
    ref.rebuild()
    for rel in ('r1', 'r2', 'parent'):
        want = ref.lookup_reverse(rel, 'doc', 'd1')
        assert eng.expand(rel, 'doc', 'd1').keys == ref.result_keys(want), rel
    assert ('user', 'u1', '...') in eng.expand('r2', 'doc', 'd1').keys


@OPS
def test_ids_are_refused_after_a_rebuild_and_after_a_rollback(db, ops):
    eng = _open(db, SCHEMA, ops)
    eng.add(*_u('*', 'public', 'doc', 'd'))
    db.commit()
    kept = eng.lookup_reverse('viewer', 'doc', 'd')
    eng.add(*_u('mallory', 'blocked', 'doc', 'd'))
    lost = eng.lookup_reverse('viewer', 'doc', 'd')
    assert eng.excluded_keys(lost) == {('user', 'mallory', '...')}
    db.rollback()
    eng.add(*_u('alice', 'blocked', 'doc', 'e'))                        # mallory's ordinal
    with pytest.raises(StaleLookupIds, match='rolled back'):
        eng.excluded_keys(lost)
    assert eng.excluded_keys(kept) == set()
    eng.rebuild()
    with pytest.raises(StaleLookupIds, match='rebuilt'):
        eng.result_keys(kept)
    db.rollback()


def test_a_narrowed_lookup_evaluates_only_what_it_needs(db):
    eng = _open(db, SCHEMA)
    for raw in (_u('u', 'member', 'group', 'g'), _g('g', 'viewer', 'folder', 'f'),
                _u('u', 'seen', 'doc', 'd')):
        eng.add(*raw)
    read = []
    real = eng.store.subj_rows
    eng.store.subj_rows = lambda *a: (read.append(a[:2]), real(*a))[1]
    res = eng.lookup('...', 'user', 'u', object_type='folder')
    assert eng.result_keys(res) == {('folder', 'f', 'viewer')}
    assert set(read) == {('group', 'member'), ('folder', 'viewer')}
    res = eng.lookup('...', 'user', 'u', relation='viewer')
    assert eng.result_keys(res) == {('folder', 'f', 'viewer'), ('doc', 'd', 'viewer')}
    ref = SetEngine(db, 'o', SCHEMA)
    full = ref.lookup('...', 'user', 'u')
    for bad in ({'object_type': 'nosuch'}, {'relation': 'nosuch'}, {'relation': '...'},
                {'object_type': 'folder', 'relation': 'seen'}, {'object_type': 3}):
        with pytest.raises((ValueError, TypeError)):
            eng.lookup('...', 'user', 'u', **bad)
    assert eng.result_keys(eng.lookup('...', 'user', 'u')) == ref.result_keys(full)


# --------------------------------------------------------------------------- #
# Cost, as statements
# --------------------------------------------------------------------------- #

class _Statements:
    def __init__(self, session):
        self.bind, self.seen = session.get_bind(), []

    def _on(self, _conn, _cursor, statement, _params, _context, _many):
        self.seen.append(statement)

    def __enter__(self):
        event.listen(self.bind, 'before_cursor_execute', self._on)
        return self

    def __exit__(self, *_exc):
        event.remove(self.bind, 'before_cursor_execute', self._on)

    @property
    def rows(self):
        """The queries of the object-side adjacency table."""
        return sum('FROM zanzibar_bm_obj' in s for s in self.seen)


def test_one_query_per_step(db):
    """5 or 60 groups on one document, each with a group in it: the same statements. (From 64 on
    a range scan of the relation may replace them.)"""
    for n in (5, 60):
        eng = _open(db, SCHEMA, store_id=f'n{n}')
        for i in range(n):
            eng.add(*_g(f'g{i}', 'seen', 'doc', 'd'))
            eng.add(*_g(f'h{i}', 'member', 'group', f'g{i}'))
        eng.add(*_u('u', 'member', 'group', f'h{n - 1}'))
        with _Statements(db) as got:
            assert ('user', 'u', '...') in eng.expand('viewer', 'doc', 'd').keys
        # all of the document; the groups on it; the groups in those
        assert got.rows == 3, got.seen
        with _Statements(db) as got:
            assert eng.check(*_u('u', 'viewer', 'doc', 'd')) is True
        assert got.rows == 3
        with _Statements(db) as got:
            assert eng.check_many([_u(w, 'viewer', 'doc', d) for w in ('u', 'v')
                                   for d in ('d', GHOST)]) == [True, False, False, False]
        assert got.rows == 3


def test_check_stops_at_the_first_grant_only_where_nothing_can_revoke_it(db):
    """``folder.viewer`` is a plain union: a direct grant ends the read before the groups are
    opened. ``doc.viewer`` has a ``but not``: the same grant there must not end it."""
    eng = _open(db, SCHEMA)
    for raw in (_u('u', 'viewer', 'folder', 'f'), _g('g', 'viewer', 'folder', 'f'),
                _u('w', 'member', 'group', 'g'), _u('u', 'seen', 'doc', 'd'),
                _g('b', 'blocked', 'doc', 'd'), _u('u', 'member', 'group', 'b')):
        eng.add(*raw)
    for who, want, rows in (('u', True, 1), ('w', True, 2), (GHOST, False, 2)):
        with _Statements(db) as got:
            assert eng.check(*_u(who, 'viewer', 'folder', 'f')) is want
        assert got.rows == rows, who
    assert eng.check(*_u('u', 'viewer', 'doc', 'd')) is False


@OPS
def test_in_lists_and_range_scans_agree(db, monkeypatch, ops):
    eng = _open(db, SCHEMA, ops)
    rng = random.Random(6)
    for i in range(40):
        eng.add(*_u(f'u{i}', 'member', 'group', f'g{i}'))
        eng.add(*_g(f'g{i}', rng.choice(('seen', 'seen', 'blocked')), 'doc', 'd'))
    scans = []
    scan, lists = eng.store._scan, eng.store.obj_many
    eng.store._scan = lambda *a: (scans.append(len(a) == 2), scan(*a))[1]
    eng.store.obj_many = lambda arms: (scans.extend(False for _ in arms), lists(arms))[1]
    answers = []
    for least, fraction in ((10 ** 9, 1.0), (1, 0.0)):
        monkeypatch.setattr(evaluator_mod, '_SCAN_MIN', least)
        monkeypatch.setattr(evaluator_mod, '_SCAN_FRACTION', fraction)
        scans.clear()
        answers.append(eng.expand('viewer', 'doc', 'd'))
        assert scans and any(scans) == (least == 1), 'the strategy under test did not run'
    assert answers[0] == answers[1] and 20 < len(answers[0].keys) < 80


def test_a_deep_chain_does_not_recurse(db):
    eng = _open(db, SCHEMA)
    eng.add(*_u('u', 'member', 'group', 'g0'))
    for i in range(1, 150):
        eng.add(*_g(f'g{i - 1}', 'member', 'group', f'g{i}'))
    eng.add(*_g('g149', 'seen', 'doc', 'd'))
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack()) + 120)       # below the chain's depth
    try:
        assert eng.check(*_u('u', 'viewer', 'doc', 'd')) is True
        assert ('user', 'u', '...') in eng.expand('viewer', 'doc', 'd').keys
    finally:
        sys.setrecursionlimit(limit)


# --------------------------------------------------------------------------- #
# What the answers come from
# --------------------------------------------------------------------------- #

def test_no_object_side_read_asks_the_set_engine(db, monkeypatch):
    eng = _open(db, SCHEMA)
    for raw in (_u('u', 'member', 'group', 'g'), _g('g', 'seen', 'doc', 'd'),
                _u('*', 'public', 'doc', 'e'), _u('u', 'blocked', 'doc', 'e')):
        eng.add(*raw)
    questions = [_u('u', 'viewer', 'doc', o) for o in ('d', 'e', GHOST)]

    def read():
        return ([eng.check(*q) for q in questions], eng.check_many(questions),
                eng.expand('viewer', 'doc', 'd'), eng.expand('viewer', 'doc', 'e'))
    before = read()
    assert before[0] == before[1] == [True, False, False] and before[3].excluded_keys

    def refuse(*_a, **_k):
        raise AssertionError('a bitmap read asked the set engine')
    for name in ('__init__', 'check', '_check_eval', 'expand', 'lookup', '_lookup', 'lookup_reverse',
                 'population', '_object_ids', '_reverse_neighbors_key'):
        monkeypatch.setattr(SetEngine, name, refuse)
    assert read() == before


def test_the_agreement_audit_sees_a_wrong_key_that_every_root_hides(db):
    """The two sides read two tables, so a row missing from one of them shows. Here that is the
    member row of ``g2``, which is not among the objects asked for (the first and last of each
    type), and the folder that is asked for answers right all the same: ``u`` has it directly."""
    eng = _open(db, SCHEMA)
    for raw in (_u('u', 'viewer', 'folder', 'f'), _u('u', 'member', 'group', 'g1'),
                _u('u', 'member', 'group', 'g2'), _g('g2', 'viewer', 'folder', 'f'),
                _u('u', 'member', 'group', 'g3')):
        eng.add(*raw)
    assert eng.check_agreement(sample=1) > 100
    t = BmObj.__table__
    ordinal = eng.store.ordinal('group', 'g2')
    assert db.execute(t.delete().where(t.c.relation == 'member',
                                       t.c.obj_ord == ordinal)).rowcount == 1
    assert eng.check(*_u('u', 'viewer', 'folder', 'f')) is True
    with pytest.raises(AssertionError, match=rf'BI3: 1 of \d+ answers differ:\nuser:u#\.\.\. on '
                                             rf'group:<{ordinal}>#member: check False, '
                                             r'members False, subject-bound True'):
        eng.check_agreement(sample=1)


# --------------------------------------------------------------------------- #
# One read, one state
# --------------------------------------------------------------------------- #

def _object_side(session, schedule, surface):
    """``(stamp of the state, may the subject)``: a whole object-side read, header first."""
    view = BitmapView(session, schedule.store_id)
    header = view.header()
    objects = ObjectEvaluator(view, schedule.bm.evaluator.plan)
    if surface == 'check':
        return header.stamp, objects.check_many([
            ('...', 'user', 'u', schedule.relation, 'doc', 'd')])[0]
    part = objects.members(schedule.relation, 'doc', 'd').get(('user', '...'))
    assert part is None or not part.star
    ordinal = view.ordinal('user', 'u')
    return header.stamp, part is not None and ordinal in part.ids


#: As ``SCHEDULES`` there, for a read that opens the document before the group: the group loses
#: the document, then the subject joins the group.
UNGRANT_THEN_JOIN = ([G_VIEWS_D, _u('u', 'viewer', 'doc', 'e')], ('remove', G_VIEWS_D),
                     ('add', U_IN_G), 'viewer')
#: The same under ``but not``: the subject loses the document, then leaves the group that is
#: blocked on it. (That module's "block, then grant" cannot go wrong here even without a snapshot:
#: both rows are the document's, and those come in one statement.)
UNVIEW_THEN_LEAVE = ([U_VIEWS_D, U_IN_G, ('member', 'group', 'g', 'blocked', 'doc', 'd')],
                     ('remove', U_VIEWS_D), ('remove', U_IN_G), 'ok')


@pytest.mark.parametrize('name', ['ungrant, then join', 'unview, then leave'])
@pytest.mark.parametrize('surface', ['check', 'lookup_reverse'])
@pytest.mark.parametrize('in_snapshot', [True, False], ids=['snapshot', 'control'])
def test_an_object_side_read_needs_a_snapshot(engine, monkeypatch, name, surface,  # noqa: F811
                                              in_snapshot):
    """A writer commits twice, at every position inside the read. The subject has the document in
    none of the three states. In a snapshot no position gives an ALLOW. Without one some do, so
    ``BitmapEngine``, which reads in the caller's session, can give a false one too; only a
    ``begin`` listener that opens a real transaction (``wal-begin``) prevents it there."""
    monkeypatch.setitem(isolation.SCHEDULES, 'ungrant, then join', UNGRANT_THEN_JOIN)
    monkeypatch.setitem(isolation.SCHEDULES, 'unview, then leave', UNVIEW_THEN_LEAVE)

    def reader(session, schedule, surface):
        if not in_snapshot:
            return _object_side(session, schedule, surface)
        with snapshot_read(session) as snap:
            return _object_side(snap, schedule, surface)
    allowed = [k for k, _schedule, _stamp, answer
               in isolation._at_every_position(engine, name, surface, reader) if answer]
    assert bool(allowed) is (not in_snapshot and engine.mode != 'wal-begin'), allowed
