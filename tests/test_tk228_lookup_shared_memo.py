"""TK-228: ``SetEngine.lookup`` shares one memo across its checks (per-lookup, clean-only).

Design and measurement: docs/tk228-lookup-measurement-2026-12-09.md section 6c and the
2026-12-10 build section. The memo is PROMOTED to the per-lookup ``_LookupShared`` only from a
frame whose whole subtree saw no in-stack hit and no call-local memo hit. A naive shared memo
(promote every frame the lowlink guard memoizes) is the audit's refuted counterexample
(docs/perf-round6-audit-2026-08.md R6-1): a root-of-cycle entry is the cycle-broken answer
relative to ITS root, not a root-independent truth.

What is pinned here:

1. ``test_shared_lookup_equals_fresh_sweep``: on four corpora (both SetOps) a lookup, whose
   checks share a memo, covers exactly what ``_lookup_sweep`` covers (its checks use the
   public ``check``, a fresh memo each: the per-candidate reference), and no frame was
   kept unpromoted (``shared.unpromoted == 0``) on these four corpora's states (no cycle in
   them). That is NOT true of every admitted state: item 3 pins one that fires the rule.
2. ``test_cyclic_ast_stays_call_local``: a hand-built cyclic AST (the audit's pair, which both
   parsers refuse, so only a hand-poked engine reaches it) driven through ONE shared object:
   every answer equals a fresh ``check`` and the cycle-root entry is NOT in ``shared.memo``.
   Sabotage, 2026-12-10 (``if shared is not None and taint == taint_in:`` -> ``if shared is not
   None:`` in ``SetEngine._check_eval.sat``, i.e. the naive shared memo that promotes every frame
   the lowlink guard memoizes): this test went RED with ``AssertionError: ('y', {'x': False, 'y':
   True}, {'x': False, 'y': False})`` (the audit's counterexample, shared ``check(u, y, d)`` True
   against a fresh False), ``1 failed, 17 passed``; restored, ``18 passed``. The differential
   test above stays green under that sabotage on purpose: its corpora have no cycle.
3. ``test_admitted_ttu_cycle_fires_the_rule``: a stored TTU parent cycle (``viewer from parent``
   with a<->b, admitted because the schema is boolean) reaches an in-stack hit on a real state,
   so ``shared.unpromoted > 0``; every shared answer equals a fresh ``check`` in three key
   orders and the lookup equals the sweep. The rule is a fail-closed belt there, not the thing
   that keeps answers right: recursion through ``but not`` is refused at parse
   (``_validate_stratified_negation``), so admitted cycles are positive and a cycle-broken
   answer equals the fresh one (the verifier's 48,960-comparison fuzz: 0 mismatches, also under
   the naive memo). Sabotage, 2026-12-10 (removed the in-stack ``taint += 1`` in ``sat``): RED,
   ``AssertionError: the admitted TTU cycle did not reach an in-stack hit`` / ``assert 0 > 0``,
   ``4 failed, 17 passed`` over the whole module (an earlier ``-k`` run showed ``2 failed, 19 deselected``); restored, green.
4. ``test_call_local_hit_blocks_promotion``: the call-local-memo-hit half of the rule. Sabotage,
   2026-12-10 (removed ``if shared is not None: taint += 1`` after ``cached = memo.get(key)`` in
   ``sat``): RED, ``AssertionError: {('folder', 'c', 'viewer'): False}`` (``c`` promoted to
   ``shared.memo``), ``1 failed, 19 passed``; restored, green. Answers alone cannot show this
   (all admitted cycles are positive), so the test pins the memo's contents and counters.
5. ``test_shared_memo_is_per_lookup``: a write between two PUBLIC lookups is seen by the second.
   Sabotage, 2026-12-10 (``lookup`` passing one ``_LookupShared`` kept on the engine instead of
   a fresh one): RED, ``AssertionError: assert 1 not in {1}``, ``1 failed, 20 passed``; restored,
   green.
"""

from __future__ import annotations

import random

import pytest
from sqlmodel import Session, SQLModel, create_engine

from tests.test_lookup_hypothesis import _corpus, _covered
from tests.test_lookup_oracle import _names_by_type, _subject_candidates
from zanzibar.schema import AdmissionRejected, Computed, Direct, Exclusion, parse_schema_ast
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.engine import SetLookupResult, _LookupShared

_CORPORA = ['wildcards', 'boolean', 'demorgans_reverse', 'owc_star_ttu']


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
@pytest.mark.parametrize('corpus', _CORPORA)
@pytest.mark.parametrize('seed', [0, 1])
def test_shared_lookup_equals_fresh_sweep(corpus, ops, seed):
    schema, object_wc, pool = _corpus(corpus)
    ast = parse_schema_ast(schema)
    subjects = _subject_candidates(ast, _names_by_type(pool))
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    rng = random.Random(seed)
    present: set[tuple] = set()
    checked = 0
    promoted = 0
    with Session(engine) as session:
        se = SetEngine(session, 'w', schema, object_wildcard_shapes=object_wc, ops=ops)
        for _ in range(25):
            cands = [r for r in pool if r not in present]
            if not present or (cands and rng.random() < 0.7):
                op, raw = 'add', rng.choice(cands)
            else:
                op, raw = 'remove', rng.choice(sorted(present))
            try:
                (se.add_tuple if op == 'add' else se.remove_tuple)(*raw)
                session.commit()
            except AdmissionRejected:
                session.rollback()
                continue
            (present.add if op == 'add' else present.discard)(raw)
            keyed_ids = [(k, se.interner.get(*k)) for k in list(se.interner.key_of.values())
                         if k[2] != '...' and k[1] != '*']
            for subj in subjects:
                shared = _LookupShared()
                res = se._lookup(*subj, shared)
                ref = SetLookupResult()
                se._lookup_sweep(subj[0], subj[1], subj[2], ref)
                ref.markers = res.markers
                assert _covered(res, keyed_ids) == _covered(ref, keyed_ids), (corpus, ops.name, seed, subj)
                assert shared.unpromoted == 0, (
                    f'an in-stack or call-local hit was reached on an admitted state: {shared.unpromoted}')
                checked += 1
                promoted += shared.promoted
    assert checked and promoted, 'vacuous: no lookup promoted anything'


def _cyclic_engine(session):
    """doc: x = [user] but not y, y = [user] but not x, built by hand on an acyclic schema
    (both parsers refuse the cycle, ASK-1)."""
    se = SetEngine(session, 'c', 'type user\ntype doc\n  relations\n    define x: [user]\n    define y: [user]\n')
    se.add_tuple('...', 'user', 'u', 'x', 'doc', 'd')
    se.add_tuple('...', 'user', 'u', 'y', 'doc', 'd')
    session.commit()
    bx, by = se.ast[('doc', 'x')], se.ast[('doc', 'y')]
    assert isinstance(bx, Direct) and isinstance(by, Direct)
    se.ast[('doc', 'x')] = Exclusion(bx, Computed('y'))
    se.ast[('doc', 'y')] = Exclusion(by, Computed('x'))
    return se


def test_cyclic_ast_stays_call_local():
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        se = _cyclic_engine(session)
        fresh = {r: se.check('...', 'user', 'u', r, 'doc', 'd') for r in ('x', 'y')}
        shared = _LookupShared()
        got = {}
        for r in ('x', 'y', 'x', 'y'):
            got[r] = se._lookup_check(shared, '...', 'user', 'u', r, 'doc', 'd')
            assert got[r] == fresh[r], (r, got, fresh)
        assert ('doc', 'd', 'x') not in shared.memo and ('doc', 'd', 'y') not in shared.memo
        assert shared.unpromoted > 0


_TTU_CYCLE_SCHEMA = """type user
type folder
  relations
    define parent: [folder]
    define link: [folder]
    define banned: [user]
    define viewer: ([user] or viewer from parent or viewer from link) but not banned
"""
# (subject folder, relation, object folder): the subject is the PARENT of the object. a and b are each
# other's parent (an admitted stored cycle: a boolean schema's admission does not refuse it);
# r has parent a and link c, and c has parent a (c is reached from r after a is memoized).
_TTU_CYCLE_TUPLES = [('b', 'parent', 'a'), ('a', 'parent', 'b'), ('a', 'parent', 'r'), ('c', 'link', 'r'), ('a', 'parent', 'c')]


def _ttu_cycle_engine(session):
    se = SetEngine(session, 'ttu', _TTU_CYCLE_SCHEMA)
    for s, rel, o in _TTU_CYCLE_TUPLES:
        se.add_tuple('...', 'folder', s, rel, 'folder', o)
        session.commit()                       # raises AdmissionRejected if the cycle were refused
    return se


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_admitted_ttu_cycle_fires_the_rule(ops):
    """An ADMITTED stored TTU parent cycle reaches an in-stack hit, so the promotion rule fires
    on real states (``shared.unpromoted > 0``); every shared answer still equals a fresh ``check``
    and the lookup covers exactly what the per-candidate sweep covers. (The rule is a belt here:
    recursion through ``but not`` is refused at parse, so these cycles are positive and the naive
    memo would give the same answers; the verifier's fuzz saw 0 mismatches either way.)"""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        se = SetEngine(session, 'ttu', _TTU_CYCLE_SCHEMA, ops=ops)
        for s, rel, o in _TTU_CYCLE_TUPLES + [('w', 'parent', 'a')]:      # w is a parent OF the cycle
            se.add_tuple('...', 'folder', s, rel, 'folder', o)
            session.commit()
        se.add_tuple('...', 'user', 'u', 'viewer', 'folder', 'w')       # u reaches a and b through w
        session.commit()
        subj = ('...', 'user', 'u')
        shared = _LookupShared()
        res = se._lookup(*subj, shared)
        ref = SetLookupResult()
        se._lookup_sweep(subj[0], subj[1], subj[2], ref)
        ref.markers = res.markers
        keyed_ids = [(k, se.interner.get(*k)) for k in list(se.interner.key_of.values())
                     if k[2] != '...' and k[1] != '*']
        assert _covered(res, keyed_ids) == _covered(ref, keyed_ids)
        assert shared.unpromoted > 0, 'the admitted TTU cycle did not reach an in-stack hit'
        keys = [k for k in se.interner.key_of.values() if k[2] != '...' and k[1] != '*']
        for order in (keys, keys[::-1], random.Random(3).sample(keys, len(keys))):
            sh = _LookupShared()
            for (ot, on, rel) in order:
                got = se._lookup_check(sh, '...', 'user', 'u', rel, ot, on)
                assert got == se.check('...', 'user', 'u', rel, ot, on), (ot, on, rel, order)


def test_call_local_hit_blocks_promotion():
    """A frame whose subtree met only a CALL-LOCAL memo hit (no in-stack hit of its own) stays
    call-local too: its answer was derived from a cycle-broken one. ``r`` evaluates ``a`` (the root
    of the a<->b cycle, memoized call-locally), then ``c`` whose only taint is that memo hit.

    Sabotage and its red output: item 4 of the module docstring."""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        se = _ttu_cycle_engine(session)
        shared = _LookupShared()
        got = se._lookup_check(shared, '...', 'user', 'u', 'viewer', 'folder', 'r')
        assert got == se.check('...', 'user', 'u', 'viewer', 'folder', 'r') is False
        assert shared.memo == {}, shared.memo
        assert shared.unpromoted == 3 and shared.promoted == 0, (shared.promoted, shared.unpromoted)


def test_shared_memo_is_per_lookup():
    """Two PUBLIC lookups with a write between them: a memo reused across lookups would keep
    ``viewer(f1)`` True after ``banned(f1)`` is written."""
    schema = """type user
type f
  relations
    define banned: [user]
    define viewer: [user] but not banned
"""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        se = SetEngine(session, 'p', schema)
        se.add_tuple('...', 'user', 'u', 'viewer', 'f', 'f1')
        session.commit()
        before = se.lookup('...', 'user', 'u')
        assert se.interner.get('f', 'f1', 'viewer') in before.node_ids
        se.add_tuple('...', 'user', 'u', 'banned', 'f', 'f1')
        session.commit()
        after = se.lookup('...', 'user', 'u')
        assert se.interner.get('f', 'f1', 'viewer') not in after.node_ids


_MEMO_USE_SCHEMA = """type user
type group
  relations
    define member: [user]
type doc
  relations
    define viewer: [group#member]
"""


def _count_leaf_evals(se):
    """Wrap ``se._restrictions_of`` (called once per Direct-leaf evaluation in ``_check_eval``,
    and never on a memo hit) and return the counter cell. A refactor that keeps a Direct leaf
    behind the memo keeps this meaningful; only RELATIVE counts are asserted below."""
    calls = [0]
    orig = se._restrictions_of

    def counting(direct):
        calls[0] += 1
        return orig(direct)
    se._restrictions_of = counting
    return calls


def test_shared_memo_is_actually_consulted():
    """TK-327 (verifier sabotage D of TK-228): the answers-only tests above stay green if
    ``_check_eval.sat`` never reads ``shared.memo``, which would silently lose the speed-up.
    This pins the speed-up through evaluation work, not exact counts: (a) a second
    ``_lookup_check`` of the same key through the same ``_LookupShared`` evaluates no new frame
    (zero extra Direct-leaf evaluations) and leaves ``shared.memo`` non-empty; (b) N docs that all
    share the ``group:g#member`` subterm cost strictly fewer evaluations through one shared memo
    than N fresh public ``check`` calls, and the answers are equal.

    Sabotage, 2026-12-11 (literal ``pytest -q -k consulted`` output; engine.py restored
    byte-identical, sha256 dfc63573...354ead before and after):
      D, ``cached = shared.memo.get(key)`` -> ``cached = None`` in ``SetEngine._check_eval.sat``
        (never read the shared memo): RED, ``AssertionError: a repeated key through one shared
        memo evaluated new frames`` / ``assert 4 == 2``, ``1 failed, 21 deselected``. The 21
        other tests of this module stayed green under D, which is why this one exists;
      E, ``shared.memo[key] = result`` -> ``pass`` (never write the shared memo): RED,
        ``AssertionError: a clean frame was not promoted to the shared memo`` / ``assert {}``,
        ``1 failed, 21 deselected``;
      F, clear ``shared.memo`` at ``_check_eval`` entry: RED, ``assert 4 == 2``, ``1 failed, 21 passed``;
      G, store under a per-call key ``(key, id(stack))``: RED, ``assert 4 == 2``, ``1 failed, 21 passed``;
      H, promote the root key only: RED, ``assert 12 < 12``, ``1 failed, 21 passed``
        (F-H are the verifier's, .scratch/2026-12-11a/tk327-verify.md).
    The sabotage ran on HEAD's engine.py (sha dfc63573...) before TK-327's docstring-only edit of it.
    Part (b) is not reached under D or E (part (a) fails first); it guards the N-doc sharing."""
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    n = 6
    with Session(engine) as session:
        se = SetEngine(session, 'm', _MEMO_USE_SCHEMA)
        se.add_tuple('...', 'user', 'u', 'member', 'group', 'g')
        for i in range(n):
            se.add_tuple('member', 'group', 'g', 'viewer', 'doc', f'd{i}')
        session.commit()
        calls = _count_leaf_evals(se)
        args = ('...', 'user', 'u')

        shared = _LookupShared()
        assert se._lookup_check(shared, *args, 'viewer', 'doc', 'd0') is True
        assert shared.memo, 'a clean frame was not promoted to the shared memo'
        before = calls[0]
        assert before > 0, 'instrument saw no evaluation: the counter is not wired'
        assert se._lookup_check(shared, *args, 'viewer', 'doc', 'd0') is True
        assert calls[0] == before, 'a repeated key through one shared memo evaluated new frames'

        calls[0] = 0
        sh = _LookupShared()
        shared_answers = [se._lookup_check(sh, *args, 'viewer', 'doc', f'd{i}') for i in range(n)]
        shared_cost = calls[0]
        calls[0] = 0
        fresh_answers = [se.check(*args, 'viewer', 'doc', f'd{i}') for i in range(n)]
        fresh_cost = calls[0]
        assert shared_answers == fresh_answers == [True] * n
        assert shared_cost < fresh_cost, (shared_cost, fresh_cost)
