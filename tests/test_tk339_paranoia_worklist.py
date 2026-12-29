"""TK-339: the full-tier delta verifier no longer takes its worklist from the outbox alone.

Before, ``verify_outbox_deltas`` returned at once when the transaction's outbox range was
empty, so a closure change with no outbox row (emission stubbed, a bulk Core write, a
row deleted by hand) was never compared with BFS. The guard now records, at the full
tier and above, every ``Edge`` pair a flush inserted or deleted (``ParanoiaGuard.touched``,
net: was the row present at the FIRST event in the root transaction) and a Core write to
the ``Edge`` table (``verify_all``, a ``do_orm_execute`` listener), and a boolean
schema (derived relations) also owes an outbox row for every net closure flip
(``require_rows``, message ``delta-scoped: closure flip not in the outbox``).

Emission stays on in production code; a test that needs it off stubs
``Overlay._send_flips`` (and clears the list, as the real one does).

Not covered, said here on purpose: plan sabotage S8 (the completeness clause reads the
index flag instead of the schema) does not apply, because no index flag exists yet
(TK-238 adds ``emit_deltas``); the clause reads ``schema_info.derived_families``. An ORM
UPDATE of an ``Edge`` (``sess.dirty``) is not a flip and is not recorded.

SABOTAGE (2026-12-23, first-hand, TK-339), each against this whole file plus
``tests/test_outbox.py`` (``45 passed`` unmutated), literal pytest summaries. The ones marked
(*) SURVIVED an earlier version of this file; independent verifiers found them:

* control (``touched`` ignored by the verifier): ``5 failed, 40 passed in 12.50s``: both
  ungated tests, both ghost_row tests, a_release_keeps_the_worklist.
* S5 (early ``if not rows: return`` restored): ``8 failed, 37 passed in 11.58s``: both
  ungated tests, boolean_flip_without_a_row x2, ghost_row_on_a_boolean,
  a_release_keeps_the_worklist, bulk_build [ghost, missing].
* S6 (record only ``sess.new``): ``6 failed, 39 passed in 12.82s``: ungated_removed_row,
  worklist_equals_outbox x2, rolled_back[remove_readd-savepoint-boolean],
  boolean_flip_without_a_row[remove], two_guarded_stores.
* S7 (empty ``touched`` / ``verify_all`` on a savepoint release): ``1 failed, 44 passed in
  12.06s``: a_release_keeps_the_worklist_for_the_root_commit only.
* S12b (``do_orm_execute`` listener never attached): ``8 failed, 37 passed in 10.45s``:
  a_core_write_to_edge x4, listener_is_absent, one_lost_row[after_core_write],
  bulk_build [ghost, missing].
* the plan's kind-based completeness rule ("inserted and exists now" / "deleted and absent
  now"): ``4 failed, 41 passed in 10.09s``: rolled_back [remove_readd and add_remove,
  savepoint, boolean], plus both dead_transaction rows, whose setup assert reads the value type.
* the LAST event wins, not the first: ``2 failed, 43 passed in 11.16s``: the same two
  rolled_back rows.
* ``verify_all`` worklist = closure rows only: ``1 failed, 44 passed in 11.12s``:
  bulk_build[missing]; [ghost] stays green, as it must.
* ``raise_to`` not setting ``verify_all``: ``3 failed, 42 passed in 12.11s``:
  listener_is_absent, a_raise_from_residue_to_full, a_raise_still_owes_its_check.
* ``require_rows`` never passed: ``4 failed, 41 passed in 9.25s``:
  boolean_flip_without_a_row x2, one_lost_row x2.
* (*) no store filter in the recorder: ``1 failed, 44 passed in 9.41s``: two_guarded_stores.
* (*) ``touched`` used only when the outbox range is empty: ``3 failed, 42 passed in 7.18s``:
  one_lost_row x2, ghost_row_beside_reported_flips.
* (*) completeness clause only when the range is empty: ``2 failed, 43 passed in 7.54s``:
  one_lost_row x2.
* clause switched off under ``verify_all``: ``1 failed, 44 passed in 7.72s``:
  one_lost_row[after_core_write].
* ``touched`` emptied by a root COMMIT only: ``3 failed, 42 passed in 7.67s``:
  dead_transaction [rollback, close], a_raise_still_owes_its_check.
* ``touched`` emptied by a savepoint or flush end too: ``26 failed, 19 passed in 8.36s``.
* aliases not unwrapped: ``1 failed, 44 passed in 8.94s``: a_core_write[aliased-update].
* (*) ``verify_all`` emptied by any root transaction end (root commit, rollback or close):
  ``1 failed, 44 passed in 9.96s``: a_raise_still_owes_its_check only.
Every run restored ``invariants.py`` (hash equal to the pre-sweep copy).
"""
from __future__ import annotations

import pytest
from sqlalchemy import delete, insert, update
from sqlalchemy.orm import aliased
from sqlmodel import Session, SQLModel, create_engine, select

import zanzibar.store.build as store_build
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.invariants import InvariantViolation, install_paranoia
from zanzibar.graphindex.models import DeltaOutbox, Edge, Node
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.graphindex.overlay import Overlay, _before_statement
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark, prune_outbox
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.schema import parse_openfga_schema
from zanzibar.store import TupleSource, build_index, save_schema
from tests.wildcard_helpers import make_wildcard_index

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


def _make(boolean: bool = False, paranoia: str = 'full'):
    """A store that keeps a row for each pair: what these tests plant is damage to edge rows."""
    rs = parse_openfga_schema(_SCHEMAS[boolean], enable_boolean=boolean)
    session, widx = make_wildcard_index(rs.schema_info, paranoia=paranoia, rows=True)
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
    return sum(1 for _ in iter_pairs(session, 'test'))


def _in_range(session, wm: int) -> int:
    return len(outbox_rows(session, 'test', wm))


def _pairs(rows) -> set:
    return {(r.subject_node_id, r.object_node_id) for r in rows}


def _ghost(session, widx):
    """A closure row (bob -> d1) that no direct-edge path supports."""
    row = Edge(store_id='test', subject_id=_id(widx, _BOB), object_id=_id(widx, _D1),
               direct_edge_count=0, indirect_edge_count=1)
    session.add(row)
    return row


# --------------------------------------------------------------------------- #
# T5 / T6: emission off, the closure change is still verified
# --------------------------------------------------------------------------- #

def test_ungated_schema_flips_are_still_verified(monkeypatch):
    """The permanent anti-vacuity test. Emission stubbed: a healthy write commits (control:
    more than 0 closure edges, 0 outbox rows), a ghost closure row (no direct path) does
    not. Before TK-339 the verifier returned at ``if not rows`` and committed it."""
    session, widx, guard, _ = _make()
    _no_emission(monkeypatch)
    wm = outbox_watermark(session, 'test')
    _populate(widx)
    _commit(session)                                   # control: healthy, no row, passes
    assert _n_edges(session) > 0
    assert _in_range(session, wm) == 0, 'the stub did not stop the emission'
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
        _commit(session)
    session.rollback()
    session.close()


def test_ungated_schema_removed_row_is_verified(monkeypatch):
    """Emission stubbed: a still-supported closure row (alice -> d1) deleted by an ORM
    delete fails the commit. Catches ``record only sess.new`` (S6)."""
    session, widx, guard, _ = _make()
    _no_emission(monkeypatch)
    wm = outbox_watermark(session, 'test')
    _populate(widx)
    _commit(session)
    alice, d1 = _id(widx, _ALICE), _id(widx, _D1)
    row = session.exec(select(Edge).where(Edge.subject_id == alice)
                       .where(Edge.object_id == d1)).one()
    assert row.direct_edge_count == 0 and row.indirect_edge_count > 0
    assert _n_edges(session) > 0 and _in_range(session, wm) == 0
    session.delete(row)
    with pytest.raises(InvariantViolation,
                       match=r'delta-scoped: closure row disagrees .* bfs=True row=False'):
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


@pytest.mark.parametrize('core_write', [False, True], ids=['orm', 'after_core_write'])
def test_one_lost_row_among_reported_flips_is_refused(monkeypatch, core_write):
    """A PARTIAL loss: one write reported, one not, in one transaction. The range is not
    empty, and the clause must still look at every touched pair; a Core write to ``Edge``
    in the same transaction (``verify_all``) does not switch it off."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    wm = outbox_watermark(session, 'test')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')       # reported
    with monkeypatch.context() as mp:
        _no_emission(mp)
        widx.add_tuple('...', 'user', 'dave', 'member', 'group', 'g2')    # lost
    if core_write:
        _core_write(session, widx, 'delete')
    session.flush()
    assert guard.verify_all is core_write and _in_range(session, wm) == 1
    assert len(guard.touched) == 2
    with pytest.raises(InvariantViolation,
                       match='delta-scoped: closure flip not in the outbox'):
        _commit(session)
    session.rollback()
    session.close()


def test_a_ghost_row_beside_reported_flips_is_refused():
    """The BFS half of the partial case: a real write fills the outbox range, and a ghost
    row planted beside it on a PURE schema (no completeness clause) must still fail."""
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)
    wm = outbox_watermark(session, 'test')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g2')
    _ghost(session, widx)
    session.flush()
    assert _in_range(session, wm) == 1 and len(guard.touched) == 2
    with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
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
    """Order: the BFS / closure comparison runs before the completeness clause, so a ghost
    row reports the disagreement, not the missing outbox row."""
    session, widx, guard, _ = _make(True)
    _populate(widx)
    _commit(session)
    _no_emission(monkeypatch)
    _ghost(session, widx)
    with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
        _commit(session)
    session.rollback()
    session.close()


# --------------------------------------------------------------------------- #
# The listener, and the tier it belongs to
# --------------------------------------------------------------------------- #

def _core_write(session, widx, kind):
    alice, g2 = _id(widx, _ALICE), _id(widx, ('member', 'group', 'g2'))
    if kind == 'insert':
        session.execute(insert(Edge), [dict(store_id='test', subject_id=_id(widx, _BOB),
                                            object_id=g2, direct_edge_count=0,
                                            indirect_edge_count=1)])
    elif kind == 'update':
        session.execute(update(Edge).where(Edge.subject_id == alice)
                        .values(indirect_edge_count=Edge.indirect_edge_count))
    elif kind == 'delete':
        session.execute(delete(Edge).where(Edge.subject_id == -1))
    else:
        alias = aliased(Edge)
        session.execute(update(alias).where(alias.subject_id == -1)
                        .values(indirect_edge_count=1))


@pytest.mark.parametrize('kind', ['insert', 'update', 'delete', 'aliased-update'])
def test_a_core_write_to_edge_sets_verify_all(kind):
    """Any Core insert / update / delete on the ``Edge`` table sets ``verify_all`` at the
    full tier, a write to another table does not, and a root commit clears it."""
    session, widx, guard, _ = _make()
    _populate(widx)
    _commit(session)
    assert _n_edges(session) > 0 and not guard.verify_all
    session.execute(update(Node).where(Node.id == -1).values(reference_count=0))
    assert not guard.verify_all, 'a write to another table set verify_all'
    if kind == 'insert':
        # a row the store would not hold: take it back out before the commit verifies
        _core_write(session, widx, kind)
        assert guard.verify_all
        session.rollback()
        session.close()
        return
    _core_write(session, widx, kind)
    assert guard.verify_all
    _commit(session)
    assert not guard.verify_all
    session.close()


def test_the_listener_is_absent_at_the_residue_tier():
    """``residue`` pays nothing per query: no ``do_orm_execute`` listener of the guard's, no
    recording (the one of ``overlay.py`` is on every session that writes an index).
    Raising into the full tier attaches it and sets ``verify_all`` once."""
    session, widx, guard, si = _make(paranoia='residue')

    def listeners():
        return [f for f in session.dispatch.do_orm_execute if f is not _before_statement]
    assert not listeners()
    _populate(widx)
    session.flush()
    assert guard.touched == {} and _n_edges(session) > 0
    _commit(session)
    assert not guard.verify_all and not listeners()
    install_paranoia(session, 'test', si, level='full')
    assert len(listeners()) == 1 and guard.verify_all
    _commit(session)
    assert not guard.verify_all
    session.close()


def test_a_raise_from_residue_to_full_verifies_the_rows_written_before_it():
    """The residue tier recorded nothing, so the first full commit checks the whole store:
    a ghost row committed at ``residue`` is found by it. Catches ``raise_to`` not setting
    ``verify_all``."""
    session, widx, guard, si = _make(paranoia='residue')
    _populate(widx)
    _ghost(session, widx)
    _commit(session)                                   # residue does not look at closure rows
    assert _n_edges(session) > 0 and not guard.touched
    install_paranoia(session, 'test', si, level='full')
    widx.add_tuple('...', 'user', 'carol', 'member', 'group', 'g1')
    with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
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
    with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
        _commit(session)
    session.rollback()
    session.close()


def test_a_release_keeps_the_worklist_for_the_root_commit(monkeypatch):
    """The S7 variant. Emission stubbed. An outer write is recorded, a savepoint is opened
    and released (its ``before_commit`` verifies, and must not empty ``touched``), then the
    closure row of that write is deleted behind the flush hook's back (a connection-level
    statement: no flush record, no ``do_orm_execute``). The root commit fails only because
    the pair is still in ``touched``. Emptying it on the release makes this green."""
    session, widx, guard, _ = _make()
    _no_emission(monkeypatch)
    wm = outbox_watermark(session, 'test')
    _populate(widx)
    session.flush()
    alice, d1 = _id(widx, _ALICE), _id(widx, _D1)
    assert (alice, d1) in guard.touched and _in_range(session, wm) == 0
    sp = session.begin_nested()
    sp.commit()
    assert (alice, d1) in guard.touched, 'a release emptied the worklist'
    session.connection().execute(
        delete(Edge.__table__).where(Edge.__table__.c.subject_id == alice)
        .where(Edge.__table__.c.object_id == d1))
    with pytest.raises(InvariantViolation, match=r'bfs=True row=False'):
        _commit(session)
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
    session.add(IndexStore(id='idx'))         # rows: ``Edge`` is what gets damaged below
    session.flush()
    start_in_rows_form(session, 'idx')
    _commit(session)
    install_paranoia(session, 'idx', parse_openfga_schema(_PURE).schema_info, level='full')
    return session


def _node_id(session, predicate, type_, name) -> int:
    return session.exec(select(Node).where(Node.store_id == 'idx')
                        .where(Node.predicate == predicate).where(Node.type == type_)
                        .where(Node.name == name)).one().id


@pytest.mark.parametrize('corruption', ['none', 'ghost', 'missing'])
def test_bulk_build_under_a_full_guard_is_verified(monkeypatch, corruption):
    """``bulk_build`` writes ``Edge`` through Core, which fires no flush record. After the
    build, its own outbox row (one ``SNAPSHOT`` row since 2026-12-24, which turns
    ``verify_all`` on by itself) is deleted and one closure row is corrupted by a
    CONNECTION-level statement (invisible to the listener too), so only the bulk write's
    own ``verify_all`` can catch it: a ghost row (no path) and a MISSING row (alice -> d1,
    which only the "direct edge then closure row" half of the worklist enumerates).
    ``none`` is the control: the same build commits."""
    session = _bulk_store()
    real, seen = store_build._materialise, {}

    def corrupt(sess, src_id, idx_id, widx, ruleset, *, bulk, replaces):
        out = real(sess, src_id, idx_id, widx, ruleset, bulk=bulk, replaces=replaces)
        seen['edges'] = sum(1 for _ in iter_pairs(sess, idx_id))
        seen['rows_before'] = len(sess.exec(select(DeltaOutbox)
                                            .where(DeltaOutbox.store_id == idx_id)).all())
        conn = sess.connection()
        conn.execute(delete(DeltaOutbox.__table__)
                     .where(DeltaOutbox.__table__.c.store_id == idx_id))
        alice, bob = (_node_id(sess, '...', 'user', 'alice'), _node_id(sess, '...', 'user', 'bob'))
        d1 = _node_id(sess, 'parent_group', 'doc', 'd1')
        if corruption == 'ghost':
            conn.execute(insert(Edge.__table__).values(
                store_id=idx_id, subject_id=bob, object_id=d1,
                direct_edge_count=0, indirect_edge_count=1))
        elif corruption == 'missing':
            conn.execute(delete(Edge.__table__).where(Edge.__table__.c.subject_id == alice)
                         .where(Edge.__table__.c.object_id == d1))
        seen['rows_after'] = len(outbox_rows(sess, idx_id))
        return out

    monkeypatch.setattr(store_build, '_materialise', corrupt)
    if corruption == 'none':
        build_index(session, 'src', index_store_id='idx', bulk=True)
    else:
        with pytest.raises(InvariantViolation, match='delta-scoped: closure row disagrees'):
            build_index(session, 'src', index_store_id='idx', bulk=True)
    assert seen['edges'] > 0 and seen['rows_before'] > 0 and seen['rows_after'] == 0
    session.close()

