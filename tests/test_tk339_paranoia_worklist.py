"""TK-339: what the full tier records of a transaction's writes, and holds the cascade to.

The guard records, at the full tier and above, every pair a write call inserted or deleted
(``ParanoiaGuard.touched``: was the pair present at the FIRST event in the root transaction)
and every pair reported to the cascade (``heard``). On a schema with derived relations a net
flip that was not reported fails the commit (``delta-scoped: closure flip not reported to the
cascade``). Damage planted in the stored pairs is refused by the recount of the pair sets
(``pairaudit.py``), which the full tier reads first, so those tests expect its message.

A test that needs a lost report stubs ``Overlay._feed`` (and clears the list, as the real one
does).

SABOTAGE, each against this file:

    the check never called, or an unreported flip accepted
                                ``..._without_a_report_is_refused[add]`` and ``[remove]``,
                                ``DID NOT RAISE InvariantViolation``
    reports kept past the root  ``..._a_dead_transaction_leaves_no_flip_behind[rollback]``
"""
from __future__ import annotations

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

import zanzibar.store.build as store_build
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, stored_pairs
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import TupleSource, build_index, save_schema
from tests.changes import SEEN
from tests.wildcard_helpers import lose_pair, make_wildcard_index, plant_pairs

_PURE = '''
    type user
    type group
      relations
        define member: [user]
    type doc
      relations
        define parent_group: [group#member]
        define viewer: [user]
'''
_BOOLEAN = '''
    type user
    type group
      relations
        define member: [user]
    type doc
      relations
        define parent_group: [group#member]
        define banned: [user]
        define viewer: [user] but not banned
'''
_SCHEMAS = {False: _PURE, True: _BOOLEAN}
pytestmark = pytest.mark.usefixtures('changes')
_BOOL = pytest.mark.parametrize('boolean', [False, True], ids=['pure', 'boolean'])

_ALICE = ('...', 'user', 'alice')
_BOB = ('...', 'user', 'bob')
_G1 = ('member', 'group', 'g1')
_D1 = ('parent_group', 'doc', 'd1')


#: what the recount of the pair sets says of a pair the direct edges do not support
_MISCOUNT = 'pair sets: path count of'


def _make(boolean: bool = False, paranoia: str = 'full'):
    rs = parse_openfga_schema(_SCHEMAS[boolean], enable_boolean=boolean)
    session, widx = make_wildcard_index(rs.schema_info, paranoia=paranoia)
    if boolean:
        session.info['tk339_proc'] = DeltaProcessor(widx, rs.compiled)
    return session, widx, session.info['paranoia_guards']['test'], rs.schema_info


def _commit(session) -> None:
    """Commit; on a boolean schema run the cascade first (the commit refuses a write
    that was not cascaded, TK3). The schemas have no derived write, so it is a no-op."""
    proc = session.info.get('tk339_proc')
    if proc is not None:
        proc.run_cascade()
    session.commit()


def _populate(widx) -> None:
    """alice -> g1 -> d1 (so alice -> d1 is a pure closure row), alice -> g2, bob -> g3."""
    widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
    widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g2')
    widx.add_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1')
    widx.add_tuple('...', 'user', 'bob', 'member', 'group', 'g3')


def _id(widx, key) -> int:
    return widx.idx.node(*key, create_if_missing=False).id


def _no_reports(monkeypatch) -> None:
    """The write path stays whole; no flip reaches the cascade's memory."""
    monkeypatch.setattr(Overlay, '_feed', lambda self: self.flips.clear())


def _n_edges(session) -> int:
    return sum(1 for _ in stored_pairs(session, 'test'))          # no audit: damage is planted


def _made(mark: int) -> set:
    """The pairs reported for store ``test`` since ``mark``."""
    return {(c.subject_node_id, c.object_node_id) for c in SEEN.of('test', mark)}


def _ghost(session, widx) -> None:
    """A closure pair (bob -> d1) that no direct-edge path supports."""
    plant_pairs(session, 'test', {(_id(widx, _BOB), _id(widx, _D1)): (0, 1)})


# --------------------------------------------------------------------------- #
# T5 / T6: planted damage
# --------------------------------------------------------------------------- #

def test_a_ghost_closure_pair_is_refused():
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)                                   # control: healthy, passes
    assert _n_edges(session) > 0
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_a_lost_closure_pair_is_refused():
    """A still-supported closure pair (alice -> d1) taken out of the sets."""
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)
    alice, d1 = _id(widx, _ALICE), _id(widx, _D1)
    row = next(p for p in iter_pairs(session, 'test')
               if (p.subject_id, p.object_id) == (alice, d1))
    assert row.direct_edge_count == 0 and row.indirect_edge_count > 0
    lose_pair(session, 'test', alice, d1)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# T7: the worklist equals what was reported
# --------------------------------------------------------------------------- #

def test_the_worklist_equals_what_was_reported():
    """Per step of a mixed add / remove / node-removal walk, the pairs the guard recorded
    equal the pairs reported to the cascade, both as written and as heard."""
    session, widx, guard, _ = _make(True)
    steps = [
        lambda: widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1'),
        lambda: widx.add_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1'),
        lambda: widx.add_tuple('...', 'user', 'bob', 'member', 'group', 'g1'),
        lambda: widx.remove_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1'),
        lambda: widx.remove_node('member', 'group', 'g1'),
    ]
    kinds = set()
    for i, step in enumerate(steps):
        mark = SEEN.mark()
        step()
        session.flush()
        assert _made(mark) and guard.touched, f'step {i}: nothing recorded'
        assert set(guard.touched) == _made(mark) == set(guard.heard), f'step {i}'
        kinds |= {c.action for c in SEEN.of('test', mark)}
        _commit(session)
        assert guard.touched == {} and guard.heard == {}
    assert kinds == {'ADDED', 'REMOVED'}
    session.close()


# --------------------------------------------------------------------------- #
# T8: a rolled-back flip owes nothing
# --------------------------------------------------------------------------- #

def _shape(widx, shape: str) -> None:
    if shape == 'add':                                 # absent -> present
        widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    elif shape == 'remove_readd':                      # present -> absent -> present
        widx.remove_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
        widx.idx.session.flush()
        widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
    else:                                              # absent -> present -> absent
        widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
        widx.idx.session.flush()
        widx.remove_tuple('...', 'user', 'carol', 'member', 'group', 'g1')


@_BOOL
@pytest.mark.parametrize('rollback', ['savepoint', 'root'])
@pytest.mark.parametrize('shape', ['add', 'remove_readd', 'add_remove'])
def test_rolled_back_flips_do_not_fail_the_next_commit(boolean, rollback, shape):
    """A savepoint rollback keeps the pair of a rolled-back flip in ``touched`` (a root one
    empties it). The next commit must pass, and a later real flip
    must too. The two re-flip shapes are what the plan's kind-based completeness rule got
    wrong: delete+reinsert (present, "recorded as inserted and exists now") and
    insert+delete (absent, "recorded as deleted") both fail a healthy commit under it after
    a savepoint rollback; the NET rule (was_present at the first event != present now) does
    not."""
    session, widx, guard, _ = _make(boolean)
    _populate(widx)
    _commit(session)
    mark = SEEN.mark()
    sp = session.begin_nested() if rollback == 'savepoint' else None
    _shape(widx, shape)
    session.flush()
    assert guard.touched, 'no flip was recorded'
    assert _made(mark) if boolean else not _made(mark)
    assert _n_edges(session) > 0
    if sp is not None:
        sp.rollback()
    else:
        session.rollback()
    _commit(session)                                   # must not raise
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')   # a real flip
    _commit(session)
    assert guard.touched == {}
    session.close()


# --------------------------------------------------------------------------- #
# T9: a boolean schema owes a report for every flip
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('direction', ['add', 'remove'])
def test_boolean_flip_without_a_report_is_refused(monkeypatch, direction):
    """Boolean schema, no flip reaches the cascade's memory: the closure is right but the
    cascade would never see the change. The pure twin commits (the clause reads the
    schema)."""
    for boolean in (False, True):
        session, widx, guard, _ = _make(boolean)
        _populate(widx)
        _commit(session)
        with monkeypatch.context() as mp:
            _no_reports(mp)
            if direction == 'add':
                widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
            else:
                widx.remove_tuple('...', 'user', 'alice', 'member', 'group', 'g2')
            session.flush()
            assert _n_edges(session) > 0 and guard.heard == {}
            if boolean:
                with pytest.raises(InvariantViolation,
                                   match='closure flip not reported to the cascade'):
                    _commit(session)
                session.rollback()
            else:
                _commit(session)
        session.close()


def test_one_lost_report_among_reported_flips_is_refused(monkeypatch):
    """A PARTIAL loss: one write reported, one not, in one transaction. The clause must
    still look at every touched pair."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')       # reported
    session.flush()
    told = len(guard.heard)
    with monkeypatch.context() as mp:
        _no_reports(mp)
        widx.add_tuple('...', 'user', 'dave', 'member', 'group', 'g2')    # lost
    session.flush()
    assert len(guard.heard) == told > 0 and len(guard.touched) > told
    with pytest.raises(InvariantViolation, match='closure flip not reported to the cascade'):
        _commit(session)
    session.rollback()
    session.close()


def test_a_ghost_pair_beside_reported_flips_is_refused():
    """The other half of the partial case: a real write, and a ghost pair planted beside it
    on a PURE schema (no report clause) must still fail."""
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')
    _ghost(session, widx)
    session.flush()
    assert len(guard.touched) == 1
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_two_guarded_stores_on_one_session_do_not_share_flips():
    """Each guard records its own store's rows only: a removal in one boolean store must
    not make the other store's guard ask for a report it will never have."""
    session, widx, guard, si = _make(True)
    session.add(IndexStore(id='other'))
    session.commit()
    other = install_paranoia(session, 'other', si, level='full')
    _populate(widx)
    _commit(session)
    widx.remove_tuple('...', 'user', 'alice', 'member', 'group', 'g2')
    session.flush()
    assert guard.touched and other.touched == {}
    _commit(session)                                   # must not raise
    session.close()


@pytest.mark.parametrize('ending', ['rollback', 'close'])
def test_a_dead_transaction_leaves_no_flip_behind(tmp_path, ending):
    """Session 1 writes and abandons the transaction. Session 2 commits the SAME flip (the
    node ids are reused). Session 1 must still commit: a kept ``was_present=False`` failed
    every later commit, for ever (found by the independent verifier, 2026-12-23)."""
    rs = parse_openfga_schema(_BOOLEAN, enable_boolean=True)
    engine = create_engine(f'sqlite:///{tmp_path / "two.db"}')
    SQLModel.metadata.create_all(engine)

    def attach(session):
        widx = WildcardIndex(ReachabilityIndex(session, store_id='test'), rs.schema_info)
        session.info['tk339_proc'] = DeltaProcessor(widx, rs.compiled)
        return widx, install_paranoia(session, 'test', rs.schema_info, level='full')

    with Session(engine) as s1, Session(engine) as s2:
        s1.add(IndexStore(id='test'))
        s1.commit()
        w1, g1 = attach(s1)
        s1.commit()
        w1.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
        s1.flush()
        dead = dict(g1.touched)
        assert dead and set(dead.values()) == {False}
        getattr(s1, ending)()
        assert g1.touched == {} and g1.heard == {}, f'{ending} kept a dead transaction'

        w2, _ = attach(s2)
        w2.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
        _commit(s2)
        live = {(e.subject_id, e.object_id) for e in iter_pairs(s2, 'test')}
        assert set(dead) <= live
        s2.commit()
        _commit(s1)                                    # must not raise


def test_ghost_pair_on_a_boolean_schema_names_the_closure_disagreement(monkeypatch):
    """Order: the pairs are checked before the report clause, so a ghost pair reports the
    miscount, not a missing report."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    _no_reports(monkeypatch)
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# The tiers
# --------------------------------------------------------------------------- #

def test_the_residue_tier_records_no_flip():
    # Boolean: on a plain schema no write reports anything, at any tier.
    session, widx, guard, si = _make(boolean=True, paranoia='residue')
    _populate(widx)
    session.flush()
    assert guard.touched == {} and _n_edges(session) > 0
    assert guard.heard == {}
    _commit(session)
    install_paranoia(session, 'test', si, level='full')
    _commit(session)
    session.close()


def test_a_raise_from_residue_to_full_verifies_the_rows_written_before_it():
    """The residue tier recorded nothing, so the first full commit checks the whole store:
    a ghost pair committed at ``residue`` is found by it."""
    session, widx, guard, si = _make(paranoia='residue')
    _populate(widx)
    _ghost(session, widx)
    _commit(session)                                   # residue does not look at closure rows
    assert _n_edges(session) > 0 and not guard.touched
    install_paranoia(session, 'test', si, level='full')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_a_release_keeps_the_worklist_for_the_root_commit():
    """The S7 variant, boolean schema. A write is recorded and cascaded, a savepoint is opened
    and released (its ``before_commit`` verifies, and must not empty ``touched``), then what
    was reported is forgotten by hand. The root commit fails only because the pairs are still
    in ``touched``."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    session.info['tk339_proc'].run_cascade()
    held, told = dict(guard.touched), dict(guard.heard)
    assert held and told
    sp = session.begin_nested()
    sp.commit()
    assert (guard.touched, guard.heard) == (held, told), 'a release emptied the worklist'
    guard.heard.clear()
    with pytest.raises(InvariantViolation, match='closure flip not reported to the cascade'):
        session.commit()
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# T17: a bulk build is verified
# --------------------------------------------------------------------------- #

def _bulk_store():
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    save_schema(session, 'src', _PURE, frozenset())
    src = TupleSource(session, 'src')
    for raw in [('...', 'user', 'alice', 'member', 'group', 'g1'),
                ('member', 'group', 'g1', 'parent_group', 'doc', 'd1'),
                ('...', 'user', 'bob', 'member', 'group', 'g3')]:
        src.add(*raw)
    _commit(session)
    install_paranoia(session, 'idx', parse_openfga_schema(_PURE).schema_info, level='full')
    return session


def _node_id(session, predicate, type_, name) -> int:
    return session.exec(select(Node).where(Node.store_id == 'idx')
                        .where(Node.predicate == predicate).where(Node.type == type_)
                        .where(Node.name == name)).one().id


@pytest.mark.parametrize('corruption', ['none', 'ghost', 'missing'])
def test_bulk_build_under_a_full_guard_is_verified(monkeypatch, corruption):
    """A bulk build writes past the session's listeners; the full tier still reads the whole
    store at the commit. One closure pair is corrupted inside the build: a ghost pair (no
    path) and a MISSING pair (alice -> d1). ``none`` is the control: the same build commits."""
    session = _bulk_store()
    real, seen = store_build._materialise, {}

    def corrupt(sess, src_id, idx_id, widx, ruleset, *, bulk):
        out = real(sess, src_id, idx_id, widx, ruleset, bulk=bulk)
        seen['edges'] = sum(1 for _ in iter_pairs(sess, idx_id))
        alice, bob = (_node_id(sess, '...', 'user', 'alice'), _node_id(sess, '...', 'user', 'bob'))
        d1 = _node_id(sess, 'parent_group', 'doc', 'd1')
        if corruption == 'ghost':
            plant_pairs(sess, idx_id, {(bob, d1): (0, 1)})
        elif corruption == 'missing':
            lose_pair(sess, idx_id, alice, d1)
        return out

    monkeypatch.setattr(store_build, '_materialise', corrupt)
    if corruption == 'none':
        build_index(session, 'src', index_store_id='idx', bulk=True)
    else:
        with pytest.raises(InvariantViolation, match=_MISCOUNT):
            build_index(session, 'src', index_store_id='idx', bulk=True)
    assert seen['edges'] > 0
    session.close()
