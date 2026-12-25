"""TK-312 step 2: the processor's SCC primitives and offline paths.

These tests build a store with ``build_index(bulk=False)`` (its
``backfill`` is the SCC-aware one) and drive ``DeltaProcessor._solve_scc`` by hand after a
raw leaf write. The referee is ``tests/oracle.py::Oracle`` (least fixpoint, lowlink memo).

The schema: ``view = (entry or view from parent) and ok`` -- a derived relation that reads
ITSELF positively through a stored ``parent`` tuple, the Confluence "view from parent" shape.

What is pinned (each against the oracle, never a hand-edited golden):

* ``_scc_dependents`` is ``_fan_out`` filtered to the SCC; a data cycle names the other page;
* data cycle with / without an entry, self-parent, star entry;
* REVOKE inside a cycle (the over-delete case): after the entry goes nobody is a member, not
  "a views because b views because a";
* two-level restriction: re-adding a restriction re-derives a chain, and a ring, whose child
  sorts BEFORE its parent (names chosen so one pass by name cannot get it right);
* the store after each solve is row-for-row the store a fresh ``build_index`` builds
  (``snapshot_rows``: the add-then-remove canonical form);
* ``audit_fixpoint`` sees a hand-planted SELF-SUPPORTING cycle, which per-key I9 cannot
  (the plain reconcile of each planted key is a fixpoint: asserted below as the control);
* the defensive cap, the non-member refusal and the ``_live_keys_of`` visited guard.

SABOTAGE (2026-12-08, claude-sonnet-5-5). Each is a permanent test below: the world is built
honestly, ONE symbol is then patched, and the scenario that guards it must FAIL with the
named message; the sibling test runs the same scenario unpatched (the control, green):

* S1 ``DeltaProcessor._clear_derived_key`` -> no-op (skip the clear of a data cycle):
  ``test_sabotage_no_region_clear_keeps_a_self_supporting_cycle`` -- the scenario raised
  ``AssertionError: alice must not view a after the entry is revoked`` (the cycle outlives
  its entry). Control: ``test_revoke_inside_a_data_cycle_leaves_nobody`` passes.
* S2 ``DeltaProcessor._scc_requeue`` -> ``[]`` (one pass round a data cycle, no re-enqueue):
  ``test_sabotage_one_pass_leaves_a_ring_underived`` -- the scenario raised
  ``AssertionError: alice must view x again (two pages round the ring)``. Control:
  ``test_a_restriction_on_a_ring_revoke_and_restore`` passes. (Re-aimed 2026-12-25: until then
  the witness was a chain, which is now solved in order and needs no re-enqueue.)
* S5 ``DeltaProcessor._scc_snapshot`` -> ``{}`` (no from-scratch comparison in the audit):
  ``test_sabotage_audit_without_comparison_misses_a_planted_cycle`` -- the audit raised
  nothing (``Failed: DID NOT RAISE InvariantViolation``). Control:
  ``test_audit_fixpoint_detects_a_planted_self_supporting_cycle_and_repairs_it`` passes,
  and ``test_per_key_reconcile_cannot_see_a_planted_self_supporting_cycle`` shows the plain
  per-key I9 is blind to the same state.
"""
from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest
from sqlmodel import Session, SQLModel, create_engine

from zanzibar.graphindex.invariants import InvariantViolation, snapshot_rows
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import TupleSource, build_index, save_schema
from zanzibar.store.apply import _norm
from tests.oracle import Oracle, OracleTuple

SCHEMA = '''
type user
type page
  relations
    define parent: [page]
    define entry: [user, user:*]
    define ok: [user, user:*]
    define view: (entry or view from parent) and ok
'''
VIEW = ('page', 'view')
USERS = ('alice', 'bob', 'zed')


def U(user, rel, page):
    return ('...', 'user', user, rel, 'page', page)


def PARENT(child, parent):
    return ('...', 'page', parent, 'parent', 'page', child)


class World:
    """A graph index built by the production bootstrap (``bulk=False`` + SCC backfill)
    over ``tuples``, plus the oracle's copy of the same tuples."""

    def __init__(self, tuples):
        self.tuples = list(tuples)
        engine = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(engine)
        self.session = Session(engine)
        save_schema(self.session, 'src', SCHEMA, frozenset())
        src = TupleSource(self.session, 'src')
        for raw in self.tuples:
            src.add(*raw)
        self.session.commit()
        _, self.widx, self.ruleset = build_index(self.session, 'src', index_store_id='idx',
                                                 bulk=False)
        self.proc = DeltaProcessor(self.widx, self.ruleset.compiled)

    def _leaf_write(self, raw, *, add):
        sp, st, sn, rel, ot, on = raw
        triple = RelationalTriple(Entity(st, sn), rel, Entity(ot, on),
                                  Ellipsis if sp == '...' else sp)
        for d in self.ruleset.apply(triple):
            write = self.widx.add_tuple if add else self.widx.remove_tuple
            write(_norm(d.subject_predicate), d.subject.type, d.subject.name,
                  d.relation, d.object.type, d.object.name)

    def grant(self, raw, *schedule):
        """Raw leaf add, then solve the SCC for the keys the cascade would schedule."""
        self.tuples.append(raw)
        self._leaf_write(raw, add=True)
        self.solve(*schedule)

    def revoke(self, raw, *schedule):
        self.tuples.remove(raw)
        self._leaf_write(raw, add=False)
        self.solve(*schedule)

    def solve(self, *pages):
        self.proc._solve_scc(0, {('page', 'view', p) for p in pages})
        self.session.flush()

    def pages(self):
        return sorted({t[5] for t in self.tuples if t[4] == 'page'}
                      | {t[2] for t in self.tuples if t[1] == 'page'})

    def truth(self):
        """{(user, page): graph answer} for every user and page in the world."""
        return {(u, p): self.proc.derived_check('page', 'view', p, ('...', 'user', u))
                for u in USERS for p in self.pages()}

    def oracle(self):
        oracle = Oracle(SCHEMA, [OracleTuple(*t) for t in self.tuples])
        return {(u, p): oracle.check('...', 'user', u, 'view', 'page', p)
                for u in USERS for p in self.pages()}

    def assert_equivalent(self, why=''):
        got, want = self.truth(), self.oracle()
        assert got == want, f'{why}: graph != oracle at {sorted(k for k in want if got[k] != want[k])}'
        # canonical form: row-for-row the store a fresh build over the same tuples builds
        fresh = World(self.tuples)
        assert snapshot_rows(self.session, 'idx') == snapshot_rows(fresh.session, 'idx'), \
            f'{why}: rows differ from a fresh build'


def test_the_schema_compiles_to_one_recursive_scc():
    w = World([])
    assert w.ruleset.compiled.sccs == ((VIEW,),)
    assert w.ruleset.compiled.plans[VIEW].scc == 0


def test_scc_dependents_is_fan_out_filtered_to_the_scc():
    w = World([U('alice', 'entry', 'a'), PARENT('b', 'a'), PARENT('c', 'a'), PARENT('a', 'c')])
    with w.proc.idx._write_call():
        assert w.proc._scc_dependents(('page', 'view', 'a'), 0) == [
            ('page', 'view', 'b'), ('page', 'view', 'c')]
        assert w.proc._scc_dependents(('page', 'view', 'c'), 0) == [('page', 'view', 'a')]
        assert w.proc._scc_dependents(('page', 'view', 'b'), 0) == []
        # filtered: asking about an SCC that does not hold the dependents finds none
        assert w.proc._scc_dependents(('page', 'view', 'a'), 1) == []


def test_data_cycle_with_an_entry_admits_both_and_without_one_admits_nobody():
    base = [PARENT('a', 'b'), PARENT('b', 'a'), U('alice', 'ok', 'a'), U('alice', 'ok', 'b')]
    w = World(base)
    assert not any(w.truth().values())
    w.assert_equivalent('cycle, no entry')
    w = World(base + [U('alice', 'entry', 'a')])
    assert w.truth()[('alice', 'a')] and w.truth()[('alice', 'b')]
    assert not w.truth()[('bob', 'a')]
    w.assert_equivalent('cycle with entry')


def test_self_parent_is_not_self_supporting():
    base = [PARENT('a', 'a'), U('alice', 'ok', 'a')]
    w = World(base)
    assert not any(w.truth().values())
    w.grant(U('alice', 'entry', 'a'), 'a')
    assert w.truth()[('alice', 'a')]
    w.assert_equivalent('self-parent with entry')
    w.revoke(U('alice', 'entry', 'a'), 'a')
    assert not any(w.truth().values())
    w.assert_equivalent('self-parent, entry revoked')


def _revoke_inside_a_cycle(w):
    assert w.truth()[('alice', 'b')], 'precondition: the cycle admits alice'
    w.revoke(U('alice', 'entry', 'a'), 'a')
    assert not w.truth()[('alice', 'a')], 'alice must not view a after the entry is revoked'
    assert not w.truth()[('alice', 'b')], 'alice must not view b after the entry is revoked'
    w.assert_equivalent('after revoke')
    w.grant(U('alice', 'entry', 'b'), 'b')           # add after revoke, via the other page
    assert w.truth()[('alice', 'a')] and w.truth()[('alice', 'b')]
    w.assert_equivalent('after re-grant')


def _cycle_world():
    return World([PARENT('a', 'b'), PARENT('b', 'a'), U('alice', 'ok', 'a'),
                  U('alice', 'ok', 'b'), U('alice', 'entry', 'a')])


def test_revoke_inside_a_data_cycle_leaves_nobody():
    _revoke_inside_a_cycle(_cycle_world())


def test_sabotage_no_region_clear_keeps_a_self_supporting_cycle(monkeypatch):
    """S1: without the over-delete, the cycle outlives the entry that justified it."""
    w = _cycle_world()                                # built honestly, THEN sabotaged
    monkeypatch.setattr(DeltaProcessor, '_clear_derived_key', lambda self, key: False)
    with pytest.raises(AssertionError, match='alice must not view a after the entry is revoked'):
        _revoke_inside_a_cycle(w)


# a chain whose CHILD sorts before its PARENT: x -> y -> z (x child of y child of z)
def _chain():
    return [PARENT('x', 'y'), PARENT('y', 'z'), U('alice', 'entry', 'z'),
            U('alice', 'ok', 'x'), U('alice', 'ok', 'y'), U('alice', 'ok', 'z')]


def _two_level_restriction(w):
    assert w.truth()[('alice', 'x')]
    w.revoke(U('alice', 'ok', 'y'), 'y')              # restriction at the middle level
    assert not w.truth()[('alice', 'y')] and not w.truth()[('alice', 'x')]
    w.assert_equivalent('restriction revoked')
    w.grant(U('alice', 'ok', 'y'), 'y')                # re-derive the chain below y
    assert w.truth()[('alice', 'y')], 'alice must view y again'
    assert w.truth()[('alice', 'x')], 'alice must view x again (two levels below the grant)'
    w.assert_equivalent('restriction restored')


def test_two_level_restriction_revoke_and_restore():
    _two_level_restriction(World(_chain()))


def _restriction_on_a_ring(w):
    assert w.truth()[('alice', 'x')]
    w.revoke(U('alice', 'ok', 'y'), 'y')
    assert not w.truth()[('alice', 'y')] and not w.truth()[('alice', 'x')]
    w.assert_equivalent('restriction on the ring')
    w.grant(U('alice', 'ok', 'y'), 'y')
    assert w.truth()[('alice', 'x')], 'alice must view x again (two pages round the ring)'
    w.assert_equivalent('restriction on the ring lifted')


def _ring():
    return World(_chain() + [PARENT('z', 'x')])        # x reads y reads z reads x; entry on z


def test_a_restriction_on_a_ring_revoke_and_restore():
    _restriction_on_a_ring(_ring())


def test_sabotage_one_pass_leaves_a_ring_underived(monkeypatch):
    """S2: a DATA CYCLE derived in one pass (no re-enqueue) takes x and y before z, so both stay
    false. A chain no longer needs the re-enqueue (it is solved inputs first), hence the ring."""
    w = _ring()                                       # built honestly, THEN sabotaged
    monkeypatch.setattr(DeltaProcessor, '_scc_requeue', lambda self, adj, key: [])
    with pytest.raises(AssertionError, match='alice must view x again'):
        _restriction_on_a_ring(w)


def test_star_entry_through_a_data_cycle():
    base = [PARENT('a', 'b'), PARENT('b', 'a'), U('*', 'ok', 'a'), U('*', 'ok', 'b'),
            ('...', 'user', '*', 'entry', 'page', 'a')]
    w = World(base)
    assert w.truth()[('zed', 'b')]
    w.assert_equivalent('star entry')
    w.revoke(base[-1], 'a')
    assert not any(w.truth().values())
    w.assert_equivalent('star entry revoked')


def test_backfill_is_idempotent_and_matches_the_incremental_store():
    w = World(_chain() + [PARENT('z', 'x')] )         # chain closed into a data cycle
    before = snapshot_rows(w.session, 'idx')
    w.proc.backfill()
    w.session.flush()
    assert snapshot_rows(w.session, 'idx') == before
    w.assert_equivalent('closed chain')


def _plant(w):
    """alice in view@a and view@b with NO entry anywhere: each supports the other."""
    for p in ('a', 'b'):
        w.proc._write_derived(('...', 'user', 'alice'), 'page', 'view', p, add=True)
    w.session.flush()


def _planted_world():
    return World([PARENT('a', 'b'), PARENT('b', 'a'), U('alice', 'ok', 'a'),
                  U('alice', 'ok', 'b')])


def test_per_key_reconcile_cannot_see_a_planted_self_supporting_cycle():
    """The control for the audit: the planted state IS a reconcile fixpoint."""
    w = _planted_world()
    _plant(w)
    assert w.truth()[('alice', 'a')], 'precondition: the planted cycle is live'
    assert not w.proc.reconcile('page', 'view', 'a')
    assert not w.proc.reconcile('page', 'view', 'b')


def _planted_cycle_is_detected(w):
    _plant(w)
    with pytest.raises(InvariantViolation, match='least fixpoint'):
        w.proc.audit_fixpoint()


def test_audit_fixpoint_detects_a_planted_self_supporting_cycle_and_repairs_it():
    w = _planted_world()
    _planted_cycle_is_detected(w)
    assert not any(w.truth().values()), 'the audit repairs as it detects'
    w.proc.audit_fixpoint()                           # now clean: no raise


def test_audit_fixpoint_is_clean_on_a_correct_recursive_store():
    w = _cycle_world()
    w.proc.audit_fixpoint()
    w.assert_equivalent('audit left the store alone')


def test_sabotage_audit_without_comparison_misses_a_planted_cycle(monkeypatch):
    """S5: with the snapshot comparison blinded, the planted cycle goes unreported."""
    monkeypatch.setattr(DeltaProcessor, '_scc_snapshot', lambda self, keys: {})
    with pytest.raises(pytest.fail.Exception, match='DID NOT RAISE'):
        _planted_cycle_is_detected(_planted_world())


def test_solve_refuses_a_key_outside_the_scc():
    w = _cycle_world()
    with pytest.raises(InvariantViolation, match='not a member'):
        w.proc._solve_scc(0, {('page', 'nope', 'a')})


def test_a_solve_that_never_converges_hits_the_defensive_cap(monkeypatch):
    w = _cycle_world()
    monkeypatch.setattr(DeltaProcessor, 'reconcile', lambda self, *k: True)
    with pytest.raises(InvariantViolation, match='did not converge'):
        w.proc._solve_scc(0, {('page', 'view', 'a')})


def test_live_keys_of_has_a_visited_guard(monkeypatch):
    w = _cycle_world()
    assert w.proc._live_keys_of(*VIEW) == {'a', 'b'}
    assert w.proc._live_keys_of(*VIEW, _seen=frozenset({VIEW})) == set()
    # a (parse-refused) computed self-reference would recurse forever without the guard
    plan = w.ruleset.compiled.plans[VIEW]
    loop = SimpleNamespace(positive=True, kind='derived-computed', predicate='view')
    monkeypatch.setitem(w.ruleset.compiled.plans, VIEW,
                        dataclasses.replace(plan, leaves=plan.leaves + (loop,)))
    assert w.proc._live_keys_of(*VIEW) == {'a', 'b'}


def test_clear_derived_key_drops_edges_and_residue_and_is_idempotent():
    w = _cycle_world()
    key = ('page', 'view', 'a')
    assert w.proc._clear_derived_key(key) is True
    assert not w.proc.derived_check('page', 'view', 'a', ('...', 'user', 'alice'))
    assert w.proc._clear_derived_key(key) is False
    assert w.proc._scc_snapshot([key]) == {}
