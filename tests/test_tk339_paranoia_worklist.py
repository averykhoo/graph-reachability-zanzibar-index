"""TK-339: the full-tier delta verifier no longer takes its worklist from the outbox alone.

Before, ``verify_outbox_deltas`` returned at once when the transaction's outbox range was
empty, so a closure change with no outbox row went unchecked. The guard records, at the full
tier and above, every pair a write call inserted or deleted (``ParanoiaGuard.touched``, net:
was the pair present at the FIRST event in the root transaction), and a boolean schema
(derived relations) owes an outbox row for every net closure flip (``require_rows``, message
``delta-scoped: closure flip not in the outbox``). A bulk build and a raise into the full tier
set ``verify_all``.

Damage planted in the stored pairs is refused by the recount of the pair sets
(``pairaudit.py``), which the full tier reads before either comparison, so those tests expect
its message.

Emission stays on in production code; a test that needs it off stubs ``Overlay._send_flips``
(and clears the list, as the real one does).

Not covered, said here on purpose: plan sabotage S8 (the completeness clause reads the index
flag instead of the schema) does not apply, because no index flag exists yet (TK-238 adds
``emit_deltas``); the clause reads ``schema_info.derived_families``.

SABOTAGE, 2026-12-29, each against this file plus ``tests/test_outbox.py``: literal pytest
summaries (``41 passed`` unmutated):

* ``touched`` ignored by the verifier: ``5 failed, 36 passed``
* early ``if not rows: return`` restored: ``3 failed, 38 passed``
* ``touched`` emptied when a savepoint ends (this file alone): ``1 failed, 31 passed``
* the LAST event wins, not the first: ``2 failed, 39 passed``
* ``raise_to`` not setting ``verify_all``: ``2 failed, 39 passed``
* ``require_rows`` never passed: ``5 failed, 36 passed``
* flips recorded in every store's guard: ``1 failed, 40 passed``
* flips not recorded at all: ``23 failed, 18 passed``
* ``note_bulk_load`` not setting ``verify_all``: ``3 failed, 38 passed``

``verify_all`` cut to the stored pairs survives (``41 passed``): a missing pair makes the path
counts wrong, and the audit under ``iter_pairs`` refuses that first.
"""
from __future__ import annotations

import pytest
from sqlalchemy import delete
from sqlmodel import Session, SQLModel, create_engine, select

import zanzibar.store.build as store_build
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, stored_pairs
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.models import DeltaOutbox, Node
from zanzibar.graphindex.overlay import Overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark, prune_outbox
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import TupleSource, build_index, save_schema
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
        proc.run_cascade(0)
    session.commit()


def _populate(widx) -> None:
    """alice -> g1 -> d1 (so alice -> d1 is a pure closure row), alice -> g2, bob -> g3."""
    widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
    widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g2')
    widx.add_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1')
    widx.add_tuple('...', 'user', 'bob', 'member', 'group', 'g3')


def _id(widx, key) -> int:
    return widx.idx.node(*key, create_if_missing=False).id


def _no_emission(monkeypatch) -> None:
    """Stub the outbox flush: the write path stays whole, no flip reaches the outbox."""
    def stub(self):
        self.flips.clear()
    monkeypatch.setattr(Overlay, '_send_flips', stub)


def _n_edges(session) -> int:
    return sum(1 for _ in stored_pairs(session, 'test'))          # no audit: damage is planted


def _in_range(session, wm: int) -> int:
    return len(outbox_rows(session, 'test', wm))


def _pairs(rows) -> set:
    return {(r.subject_node_id, r.object_node_id) for r in rows}


def _ghost(session, widx) -> None:
    """A closure pair (bob -> d1) that no direct-edge path supports."""
    plant_pairs(session, 'test', {(_id(widx, _BOB), _id(widx, _D1)): (0, 1)})


# --------------------------------------------------------------------------- #
# T5 / T6: emission off, the closure change is still verified
# --------------------------------------------------------------------------- #

def test_ungated_schema_flips_are_still_verified(monkeypatch):
    """The permanent anti-vacuity test. Emission stubbed: a healthy write commits (control:
    more than 0 closure pairs, 0 outbox rows), a ghost closure pair (no direct path) does
    not."""
    session, widx, guard, _ = _make()
    _no_emission(monkeypatch)
    wm = outbox_watermark(session, 'test')
    _populate(widx)
    _commit(session)                                   # control: healthy, no row, passes
    assert _n_edges(session) > 0
    assert _in_range(session, wm) == 0, 'the stub did not stop the emission'
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_ungated_schema_removed_row_is_verified(monkeypatch):
    """Emission stubbed: a still-supported closure pair (alice -> d1) taken out of the sets
    fails the commit."""
    session, widx, guard, _ = _make()
    _no_emission(monkeypatch)
    wm = outbox_watermark(session, 'test')
    _populate(widx)
    _commit(session)
    alice, d1 = _id(widx, _ALICE), _id(widx, _D1)
    row = next(p for p in iter_pairs(session, 'test')
               if (p.subject_id, p.object_id) == (alice, d1))
    assert row.direct_edge_count == 0 and row.indirect_edge_count > 0
    assert _n_edges(session) > 0 and _in_range(session, wm) == 0
    lose_pair(session, 'test', alice, d1)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# T7: the worklist equals the outbox when emission is on
# --------------------------------------------------------------------------- #

@_BOOL
def test_worklist_equals_outbox_when_emitting(boolean):
    """Per step of a mixed add / remove / node-removal walk, the pairs the guard recorded
    equal the pairs the outbox rows name, and both are non-empty."""
    session, widx, guard, _ = _make(boolean)
    steps = [
        lambda: widx.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1'),
        lambda: widx.add_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1'),
        lambda: widx.add_tuple('...', 'user', 'bob', 'member', 'group', 'g1'),
        lambda: widx.remove_tuple('member', 'group', 'g1', 'parent_group', 'doc', 'd1'),
        lambda: widx.remove_node('member', 'group', 'g1'),
    ]
    kinds = set()
    for i, step in enumerate(steps):
        wm = outbox_watermark(session, 'test')
        step()
        session.flush()
        rows = outbox_rows(session, 'test', wm)
        assert rows and guard.touched, f'step {i}: nothing recorded'
        assert set(guard.touched) == _pairs(rows), f'step {i}'
        kinds |= {r.action for r in rows}
        _commit(session)
        assert guard.touched == {} and not guard.verify_all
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
    """A flip rolled back loses its outbox rows; a savepoint rollback keeps its pair in
    ``touched`` (a root one empties it). The next commit must pass, and a later real flip
    must too. The two re-flip shapes are what the plan's kind-based completeness rule got
    wrong: delete+reinsert (present, "recorded as inserted and exists now") and
    insert+delete (absent, "recorded as deleted") both fail a healthy commit under it after
    a savepoint rollback; the NET rule (was_present at the first event != present now) does
    not."""
    session, widx, guard, _ = _make(boolean)
    _populate(widx)
    _commit(session)
    wm = outbox_watermark(session, 'test')
    sp = session.begin_nested() if rollback == 'savepoint' else None
    _shape(widx, shape)
    session.flush()
    assert guard.touched, 'no flip was recorded'
    assert _in_range(session, wm) > 0 and _n_edges(session) > 0
    if sp is not None:
        sp.rollback()
    else:
        session.rollback()
    assert _in_range(session, wm) == 0, 'the rollback kept outbox rows'
    _commit(session)                                   # must not raise
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')   # a real flip
    _commit(session)
    assert guard.touched == {}
    session.close()


# --------------------------------------------------------------------------- #
# T9: a boolean schema owes an outbox row for every flip
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('direction', ['add', 'remove'])
def test_boolean_flip_without_a_row_is_refused(monkeypatch, direction):
    """Boolean schema, emission stubbed: the closure is right (BFS agrees) but no outbox
    row reports the flip, and the cascade would never see it. The commit fails with
    ``not in the outbox``. The pure twin commits (the clause reads the schema)."""
    for boolean in (False, True):
        session, widx, guard, _ = _make(boolean)
        _populate(widx)
        _commit(session)
        wm = outbox_watermark(session, 'test')
        with monkeypatch.context() as mp:
            _no_emission(mp)
            if direction == 'add':
                widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
            else:
                widx.remove_tuple('...', 'user', 'alice', 'member', 'group', 'g2')
            session.flush()
            assert _n_edges(session) > 0 and _in_range(session, wm) == 0
            if boolean:
                with pytest.raises(InvariantViolation,
                                   match='delta-scoped: closure flip not in the outbox'):
                    _commit(session)
                session.rollback()
            else:
                _commit(session)
        session.close()


@pytest.mark.parametrize('verify_all', [False, True], ids=['flips only', 'verify_all'])
def test_one_lost_row_among_reported_flips_is_refused(monkeypatch, verify_all):
    """A PARTIAL loss: one write reported, one not, in one transaction. The range is not
    empty, and the clause must still look at every touched pair; ``verify_all`` does not
    switch it off."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    wm = outbox_watermark(session, 'test')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')       # reported
    with monkeypatch.context() as mp:
        _no_emission(mp)
        widx.add_tuple('...', 'user', 'dave', 'member', 'group', 'g2')    # lost
    guard.verify_all = verify_all
    session.flush()
    assert _in_range(session, wm) == 1
    assert len(guard.touched) == 2
    with pytest.raises(InvariantViolation,
                       match='delta-scoped: closure flip not in the outbox'):
        _commit(session)
    session.rollback()
    session.close()


def test_a_ghost_row_beside_reported_flips_is_refused():
    """The other half of the partial case: a real write fills the outbox range, and a ghost
    pair planted beside it on a PURE schema (no completeness clause) must still fail."""
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)
    wm = outbox_watermark(session, 'test')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')
    _ghost(session, widx)
    session.flush()
    assert _in_range(session, wm) == 1 and len(guard.touched) == 1
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_two_guarded_stores_on_one_session_do_not_share_flips():
    """Each guard records its own store's rows only: a removal in one boolean store must
    not make the other store's guard ask for an outbox row it will never have."""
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
    node ids are reused) and prunes at its own watermark, so no outbox row is left for the
    pair. Session 1 must still commit: a kept ``was_present=False`` failed every later
    commit, for ever (found by the independent verifier, 2026-12-23)."""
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
        assert g1.touched == {}, f'{ending} kept the flips of a dead transaction'

        w2, _ = attach(s2)
        w2.add_tuple('...', 'user', 'alice', 'member', 'group', 'g1')
        _commit(s2)
        w2.add_tuple('...', 'user', 'bob', 'member', 'group', 'g2')
        _commit(s2)
        prune_outbox(s2, 'test', outbox_watermark(s2, 'test'))
        s2.commit()
        live = {(e.subject_id, e.object_id) for e in iter_pairs(s2, 'test')}
        assert set(dead) <= live and not set(dead) & _pairs(outbox_rows(s2, 'test', 0))
        s2.commit()
        _commit(s1)                                    # must not raise


def test_ghost_row_on_a_boolean_schema_names_the_closure_disagreement(monkeypatch):
    """Order: the pairs are checked before the completeness clause, so a ghost pair reports
    the miscount, not a missing outbox row."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    _no_emission(monkeypatch)
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# The tiers
# --------------------------------------------------------------------------- #

def test_the_residue_tier_records_no_flip_and_a_raise_owes_the_whole_store():
    session, widx, guard, si = _make(paranoia='residue')
    _populate(widx)
    session.flush()
    assert guard.touched == {} and _n_edges(session) > 0
    _commit(session)
    assert not guard.verify_all
    install_paranoia(session, 'test', si, level='full')
    assert guard.verify_all
    _commit(session)
    assert not guard.verify_all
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


def test_a_raise_still_owes_its_check_after_a_rollback():
    """``verify_all`` set by a raise survives a rollback: the ghost row was COMMITTED at
    ``residue``, so rolling back the first full-tier transaction does not settle it."""
    session, widx, guard, si = _make(paranoia='residue')
    _populate(widx)
    _ghost(session, widx)
    _commit(session)
    install_paranoia(session, 'test', si, level='full')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    session.flush()
    session.rollback()
    assert guard.touched == {} and guard.verify_all
    widx.add_tuple('...', 'user', 'dave', 'member', 'group', 'g2')
    with pytest.raises(InvariantViolation, match=_MISCOUNT):
        _commit(session)
    session.rollback()
    session.close()


def test_a_release_keeps_the_worklist_for_the_root_commit():
    """The S7 variant, boolean schema. A write is recorded and cascaded, a savepoint is opened
    and released (its ``before_commit`` verifies, and must not empty ``touched``), then the
    write's outbox rows are deleted by a Core statement. The root commit fails only because the
    pairs are still in ``touched``."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    session.info['tk339_proc'].run_cascade(0)
    held = dict(guard.touched)
    assert held
    sp = session.begin_nested()
    sp.commit()
    assert guard.touched == held, 'a release emptied the worklist'
    session.connection().execute(delete(DeltaOutbox.__table__))
    with pytest.raises(InvariantViolation, match='closure flip not in the outbox'):
        session.commit()
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# T17: a bulk build is verified, with its own outbox row removed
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
    """A bulk build writes past the session's listeners and says so (``note_bulk_load``), which
    turns ``verify_all`` on. After the build its own outbox row (one ``SNAPSHOT`` row, which
    would turn it on too) is deleted and one closure pair is corrupted: a ghost pair (no path)
    and a MISSING pair (alice -> d1). ``none`` is the control: the same build commits."""
    session = _bulk_store()
    real, seen = store_build._materialise, {}

    def corrupt(sess, src_id, idx_id, widx, ruleset, *, bulk, replaces):
        out = real(sess, src_id, idx_id, widx, ruleset, bulk=bulk, replaces=replaces)
        seen['verify_all'] = sess.info['paranoia_guards'][idx_id].verify_all
        seen['edges'] = sum(1 for _ in iter_pairs(sess, idx_id))
        seen['rows_before'] = len(sess.exec(select(DeltaOutbox)
                                            .where(DeltaOutbox.store_id == idx_id)).all())
        sess.connection().execute(delete(DeltaOutbox.__table__)
                                  .where(DeltaOutbox.__table__.c.store_id == idx_id))
        alice, bob = (_node_id(sess, '...', 'user', 'alice'), _node_id(sess, '...', 'user', 'bob'))
        d1 = _node_id(sess, 'parent_group', 'doc', 'd1')
        if corruption == 'ghost':
            plant_pairs(sess, idx_id, {(bob, d1): (0, 1)})
        elif corruption == 'missing':
            lose_pair(sess, idx_id, alice, d1)
        seen['rows_after'] = len(outbox_rows(sess, idx_id))
        return out

    monkeypatch.setattr(store_build, '_materialise', corrupt)
    if corruption == 'none':
        build_index(session, 'src', index_store_id='idx', bulk=True)
    else:
        with pytest.raises(InvariantViolation, match=_MISCOUNT):
            build_index(session, 'src', index_store_id='idx', bulk=True)
    assert seen['verify_all'] is True
    assert seen['edges'] > 0 and seen['rows_before'] > 0 and seen['rows_after'] == 0
    session.close()
