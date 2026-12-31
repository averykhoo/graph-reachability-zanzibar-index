"""TK79: a follower of the changes must see the late reconcile-time-GC ones.

``DeltaProcessor._run_cascade``'s quiescence block does NOT suppress the changes that a
reconcile-time GC makes after the round's frontier snapshot (the TK73 shape): they are
honest, balanced retractions, and whatever follows the changes must hear them. This module
holds both halves: fed them, a copy of the closure is right; without them it is wrong.
Measurements and reasoning: ``docs/tk79-outbox-replica-2026-10-12.md``.

THE REPLICA. ``overlay.py::Overlay._set`` notes ADDED when a pair starts to be reachable and
REMOVED when it stops, so the changes (``tests/changes.py``) are an exact log of the
``(subject_id, object_id)`` pair set. It is applied strictly: an ADDED for a present pair,
or a REMOVED for an absent one, is an unbalanced stream and fails.

THE FOUR TESTS.
  * ``test_drained_replica_matches_primary_closure``: on the TK73 witness, for every
    star target, the replica equals the primary's pair set after every commit.
    Vacuity guards require that a GC window really emitted rows and a settle pass ran.
  * ``test_strip_arm_rows_reach_the_replica``: the same property at the strip arm of
    ``_sync_entity_middles`` called from ``_gc_public_node`` (TK75, I14 fixture).
  * ``test_subject_gc_strip_arm_rows_reach_the_replica``: the same property at the
    THIRD site, the strip arm called at the end of ``_gc_subject_node``. On the TK73 and
    I14 fixtures that call never emits (the 2026-10-12c review measured it), so this test
    brings its own fixture, ``SUBJECT_GC_SCHEMA``, in which a recorded residue subject has
    a crossable type. On that fixture no settle pass runs (``proc._settle is None``,
    measured 2026-10-12c), so the test pins what a replica gets from the site, not that
    the rows arrive after a frontier snapshot.
  * ``test_late_gc_rows_are_load_bearing``: the permanent sabotage, the "must" half. A
    replica that skips the rows emitted inside a reconcile-time GC keeps the GC'd node's
    pairs. Once SQLite reuses that node id for ``user:u9``, the stale pair reads as the
    type-legal claim "user:u9 viewer folder:x", which the primary's ``check`` and the
    independent oracle both deny (and a control query of the same shape, for u8, both
    affirm). Reading the id as user:u9 resolves it against the primary's ``Node`` table,
    because a change is read here by its ids. That step is REASONED, not observed in a
    real consumer.

THE ORACLE LEG. The replica is a changelog of pairs; residue rows are not in the
stream, so a replica can never answer derived membership alone. "Replica == oracle"
therefore holds TRANSITIVELY: replica == primary pair set (here) and primary == oracle
(``tests/test_cascade_quiesce_gc.py::test_the_witness_generalises_on_its_star_target`` for
the TK73 family, and a grid check after every write inside
``test_subject_gc_strip_arm_rows_reach_the_replica`` for its own fixture).

SABOTAGE RECORD (2026-12-30). The narrowest plausible weakening is the fix TK73 rejected:
suppress the late changes, by handing nothing to the cascade's memory during one call of
``src/zanzibar/graphindex/processor.py``. Run against this file:

    ``_maybe_remove_bridges(n)`` in ``_gc_subject_node``:  5 failed, 3 passed
        test_drained_replica_matches_primary_closure[x], [z], [w], [q] and
        test_late_gc_rows_are_load_bearing
    ``_sync_entity_middles`` in ``_gc_public_node``:  1 failed, 7 passed
        test_strip_arm_rows_reach_the_replica
    ``_sync_entity_middles`` in ``_gc_subject_node``:  1 failed, 7 passed
        test_subject_gc_strip_arm_rows_reach_the_replica

    Each failure is the full tier's: ``closure flip not reported to the cascade``.

(!) Each of the three sites is guarded by a DIFFERENT test, and no test covers two of them.

Instrument controls, applied to this file:
    S3  ``_Replica`` silently ignores REMOVED   -> 8 failed
    S4  ``_deficient_pairs`` skips nothing      -> 3 failed
          test_strip_arm_rows_reach_the_replica: AssertionError: the GC-window rows here
          are redundant for a replica -- the strip arm is not load-bearing on this fixture
          test_subject_gc_strip_arm_rows_reach_the_replica: AssertionError: the
          subject-GC strip-arm rows are redundant for a replica on this fixture
          test_late_gc_rows_are_load_bearing: AssertionError: dropping the late rows
          should strand exactly the GC'd node's pairs; stale=[]
    S5  ``oracle_true_seen`` given no tuples    -> 1 failed
          AssertionError: grid never answers True -- vacuous

The instrument controls are of 2026-10-12c.
"""
from __future__ import annotations

import sys

import pytest

from zanzibar.graphindex.models import Node
from zanzibar.graphindex.pairstore import iter_pairs
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from tests.oracle import Oracle, OracleTuple
from tests.test_cascade_quiesce_gc import (SCHEMA, STAR_TARGET_NO_GC, STAR_TARGETS,
                                           _witness)
from tests.test_matrix import GraphBackend
from tests.wildcard_helpers import make_wildcard_index
import tests.test_i14_crossing_middles as i14


class _Replica:
    """A follower of the changes: an id-keyed pair set with a cursor."""

    def __init__(self, seen):
        self.seen = seen
        self.pairs: set[tuple[int, int]] = set()
        self.cursor = 0

    def catch_up(self, store_id):
        for c in self.seen.of(store_id, self.cursor):
            pair = (c.subject_node_id, c.object_node_id)
            if c.action == 'ADDED':
                assert pair not in self.pairs, f'unbalanced stream: ADDED for present {pair}'
                self.pairs.add(pair)
            else:
                assert c.action == 'REMOVED', c
                assert pair in self.pairs, f'unbalanced stream: REMOVED for absent {pair}'
                self.pairs.remove(pair)
        self.cursor = len(self.seen)


def _primary_pairs(session, store_id) -> set[tuple[int, int]]:
    return {(e.subject_id, e.object_id) for e in iter_pairs(session, store_id)}


def _instrument_gc(proc, seen, session) -> list[tuple[object, int, int]]:
    """Record ``(arg, lo, hi)`` for every reconcile-time GC call: the changes it made are
    ``seen[lo:hi]``. Both GC entry points are wrapped."""
    windows: list[tuple[object, int, int]] = []
    for name in ('_gc_subject_node', '_gc_public_node'):
        orig = getattr(proc, name)

        def wrapped(*a, _orig=orig, **k):
            lo = seen.mark(session)
            out = _orig(*a, **k)
            windows.append((a[0] if len(a) == 1 else a, lo, seen.mark(session)))
            return out
        setattr(proc, name, wrapped)
    return windows


def _late_ids(windows) -> set[int]:
    """The places in the list of the changes made inside those windows."""
    return {i for (_, lo, hi) in windows for i in range(lo, hi)}


def _deficient_pairs(seen, store_id, skip: set[int]) -> set[tuple[int, int]]:
    """The changes replayed WITHOUT those in ``skip`` (lenient: a skipped ADDED makes later
    REMOVEDs unbalanced, so this replica cannot be strict)."""
    pairs: set[tuple[int, int]] = set()
    for place, c in enumerate(seen):
        if place in skip or c.store_id != store_id:
            continue
        pair = (c.subject_node_id, c.object_node_id)
        (pairs.add if c.action == 'ADDED' else pairs.discard)(pair)
    return pairs


@pytest.mark.parametrize('star_target', STAR_TARGETS + (STAR_TARGET_NO_GC,))
def test_drained_replica_matches_primary_closure(star_target, changes):
    """The "a replica fed them is RIGHT" half, on the TK73 witness family."""
    g = GraphBackend(SCHEMA, frozenset())
    try:
        windows = _instrument_gc(g.proc, changes, g.session)
        replica = _Replica(changes)
        for raw, op in _witness(star_target):
            assert g.apply(raw, op), f'{op} {raw} was REJECTED'
            replica.catch_up('g')
            assert replica.pairs == _primary_pairs(g.session, 'g'), (
                f'after {op} {raw}: replica-only '
                f'{sorted(replica.pairs - _primary_pairs(g.session, "g"))}, primary-only '
                f'{sorted(_primary_pairs(g.session, "g") - replica.pairs)}')
        late = _late_ids(windows)
        if star_target == STAR_TARGET_NO_GC:
            assert g.proc._settle is None and not late, (
                'the no-GC control started GC-ing -- see '
                'test_cascade_quiesce_gc::test_the_star_target_that_shares_the_removed_object')
        else:
            # Vacuity guards: the stream really carried reconcile-time-GC rows, and the
            # remove really took the TK73 settle path (the rows were LATE).
            assert late, 'no reconcile-time GC emitted a row -- this asserts nothing'
            assert g.proc._settle is not None, 'no settle pass ran -- not the TK73 shape'
    finally:
        g.close()


def test_strip_arm_rows_reach_the_replica(changes):
    """The same property at TK75's second late-emission site (the
    ``_sync_entity_middles`` strip arm, inside a reconcile-time GC)."""
    rs, session, widx, proc = i14._make(paranoia=True)
    sid = widx.idx.store_id
    try:
        windows = _instrument_gc(proc, changes, session)
        replica = _Replica(changes)
        ops = [(i14._WITNESS, 'add'), (i14._WITNESS, 'remove'), (i14._OWC_GRANT, 'add'),
               (i14._STAR_PARENT, 'add'), (i14._WITNESS, 'add'),
               (i14._WITNESS, 'remove'), (i14._STAR_PARENT, 'remove')]
        for raw, action in ops:
            i14._write(rs, session, widx, proc, raw, action=action)
            replica.catch_up(sid)
            assert replica.pairs == _primary_pairs(session, sid), f'after {action} {raw}'
        late = _late_ids(windows)
        assert late, 'no reconcile-time GC emitted a row -- this asserts nothing'
        assert _deficient_pairs(changes, sid, late) != _primary_pairs(session, sid), (
            'the GC-window rows here are redundant for a replica -- the strip arm is '
            'not load-bearing on this fixture')
    finally:
        session.close()


#: The TK79 fix-1 fixture for the THIRD late-emission site, the strip arm at the end of
#: ``DeltaProcessor._gc_subject_node``. On the TK73 and I14 fixtures that call never emits
#: (measured by the 2026-10-12c review: a probe asserting it emits nothing ran green over
#: 24 tests), because there every recorded residue subject is a user or a group userset,
#: whose type has no crossable shape. Here a FOLDER userset (``folder:f1#member``) is the
#: recorded subject: reconcile records it in ``restricted``'s upos and promotes it
#: explicit, so it outlives the raw remove, and it is the entity folder:f1's only real
#: node. When the cascade un-records it, ``_gc_subject_node`` deletes it, the entity loses
#: its last real node, and ``_sync_entity_middles`` strips the middle folder:f1#viewer.
SUBJECT_GC_SCHEMA = (
    'type user\n'
    'type folder\n'
    '  relations\n'
    '    define parent: [folder, folder:*]\n'
    '    define member: [user]\n'
    '    define viewer: [user, user:*] or viewer from parent\n'
    'type doc\n'
    '  relations\n'
    '    define parent: [folder, folder:*]\n'
    '    define blocked: [user, folder#member]\n'
    '    define editor: [user, folder#member]\n'
    '    define viewer: [user, user:*] or viewer from parent\n'
    '    define restricted: editor but not blocked\n')
SUBJECT_GC_SHAPES = frozenset({('folder', 'viewer'), ('doc', 'viewer')})
SUBJECT_GC_TUPLE = ('member', 'folder', 'f1', 'editor', 'doc', 'd1')


def _instrument_sync_from(widx, seen, caller: str):
    """Record ``(entity, lo, hi)`` for every ``_sync_entity_middles`` call made directly by
    ``caller``: the changes it made are ``seen[lo:hi]``."""
    windows: list[tuple[tuple[str, str], int, int]] = []
    orig = widx._sync_entity_middles

    def wrapped(entity_type, name):
        lo = seen.mark(widx.idx.session)
        orig(entity_type, name)
        hi = seen.mark(widx.idx.session)
        if sys._getframe(1).f_code.co_name == caller:
            windows.append(((entity_type, name), lo, hi))
    widx._sync_entity_middles = wrapped
    return windows


def test_subject_gc_strip_arm_rows_reach_the_replica(changes):
    """The same property at the strip arm inside ``_gc_subject_node`` (TK79 fix-1: the
    first version of this module pinned only the ``_gc_public_node`` one). Also carries
    the oracle leg locally: after every write the primary agrees with the independent
    oracle on a small grid, so replica == primary pair set is replica == oracle closure
    for this fixture (the replica holds pairs only; residue rows are not in the
    stream, so a derived-membership answer always needs the primary's residue)."""
    rs = parse_openfga_schema(SUBJECT_GC_SCHEMA, SUBJECT_GC_SHAPES, enable_boolean=True)
    session, widx = make_wildcard_index(rs.schema_info, paranoia=True)
    proc = DeltaProcessor(widx, rs.compiled)
    sid = widx.idx.store_id
    try:
        windows = _instrument_sync_from(widx, changes, '_gc_subject_node_locked')
        replica = _Replica(changes)
        grid = [(sp, st, sn, rel, ot, on)
                for (sp, st, sn) in (('...', 'user', 'u1'), ('member', 'folder', 'f1'))
                for (rel, ot, on) in (('editor', 'doc', 'd1'), ('restricted', 'doc', 'd1'),
                                      ('viewer', 'doc', 'd1'), ('viewer', 'folder', 'f1'))]
        stored: list = []
        for action in ('add', 'remove'):
            i14._write(rs, session, widx, proc, SUBJECT_GC_TUPLE, action=action)
            (stored.append if action == 'add' else stored.remove)(
                OracleTuple(*SUBJECT_GC_TUPLE))
            replica.catch_up(sid)
            assert replica.pairs == _primary_pairs(session, sid), f'after {action}'
            oracle = Oracle(SUBJECT_GC_SCHEMA, stored)
            assert [widx.check(*q) for q in grid] == [oracle.check(*q) for q in grid], (
                f'primary disagrees with the oracle after {action}')
        assert oracle_true_seen(rs, grid), 'grid never answers True -- vacuous'
        emitting = [(e, lo, hi) for (e, lo, hi) in windows if hi > lo]
        assert [e for (e, _, _) in emitting] == [('folder', 'f1')], (
            f'the _gc_subject_node strip arm did not emit on this fixture: {windows}')
        late = _late_ids(emitting)
        rows = [changes[i] for i in sorted(late)]
        assert {r.action for r in rows} == {'REMOVED'} and all(
            'f1' in (r.subject_name, r.object_name) or '*' in (r.subject_name,
                                                              r.object_name)
            for r in rows), rows
        assert _deficient_pairs(changes, sid, late) != _primary_pairs(session, sid), (
            'the subject-GC strip-arm rows are redundant for a replica on this fixture')
    finally:
        session.close()


def oracle_true_seen(rs, grid) -> bool:
    """Vacuity guard for the grid above: with the tuple stored, the oracle answers True
    somewhere on it (``member@folder:f1`` is an editor, and restricted, of doc:d1)."""
    oracle = Oracle(SUBJECT_GC_SCHEMA, [OracleTuple(*SUBJECT_GC_TUPLE)])
    return any(oracle.check(*q) for q in grid)


def test_late_gc_rows_are_load_bearing(changes):
    """The "a replica MUST see them" half, as a permanent sabotage: drop exactly the rows
    emitted inside a reconcile-time GC and the replica goes wrong at the closure level.

    The membership-level half changed with TK154 (2026-10-16). Before it, SQLite recycled
    the GC'd node id (rowid = max + 1) for the next fresh node, user:u9, so the replica's
    stale pair read as a FALSE claim "user:u9 is a viewer of folder:x". ``zanzibar_node`` is
    now AUTOINCREMENT, so the id is never re-handed: the stale pair names a node that no
    longer exists (loud: ``Store.result_keys`` raises ``StaleLookupIds``) instead of a
    different, live one. Observed 2026-10-16 when this ran against the TK154 tree with the
    old precondition: ``AssertionError: precondition: id 9 was expected to be reused for
    user:u9, got None``. Sabotage: with autoincrement switched off
    (``.scratch``-only plugin ``SAB154=S3``) the ``never re-handed`` assertion below goes red,
    observed 2026-10-16: ``AssertionError: id 9 was re-handed to a new node: zanzibar_node
    lost AUTOINCREMENT ... Node(id=9, predicate='...', name='u9', ...)``."""
    g = GraphBackend(SCHEMA, frozenset())
    try:
        windows = _instrument_gc(g.proc, changes, g.session)
        replica = _Replica(changes)
        for raw, op in _witness('x'):
            assert g.apply(raw, op)
            replica.catch_up('g')

        assert g.proc._settle is not None, 'no settle pass ran -- not the TK73 shape'
        emitting = [(arg, lo, hi) for (arg, lo, hi) in windows if hi > lo]
        assert len(emitting) == 1, f'expected one emitting GC window, got {emitting}'
        gc_node, lo, hi = emitting[0]
        late_rows = changes[lo:hi]
        # Measured 2026-10-12c: rows 13..15, the implicit userset node admin@folder:x.
        assert {(r.action, r.subject_predicate, r.subject_type, r.subject_name)
                for r in late_rows} == {('REMOVED', 'admin', 'folder', 'x')}, late_rows
        assert g.session.get(Node, gc_node) is None, 'the GC did not delete the node'

        primary = _primary_pairs(g.session, 'g')
        deficient = _deficient_pairs(changes, 'g', _late_ids(windows))
        assert replica.pairs == primary
        stale = deficient - primary
        assert stale and all(s == gc_node for (s, _) in stale), (
            f'dropping the late rows should strand exactly the GC\'d node\'s pairs; '
            f'stale={sorted(stale)}')

        # Membership level (TK154): a change names its pair by node IDS, so an
        # id-keyed consumer resolves the replica's stale pair against the primary's ``Node``
        # table. Before TK154 later writes re-handed the GC'd id to user:u9 and the stale
        # pair became a false claim about u9. Now the id is never re-handed, so it resolves
        # to NO node at all.
        writes = [('...', 'user', 'u8', 'admin', 'folder', 'q'),
                  ('...', 'user', 'u9', 'editor', 'folder', 'x')]
        for raw in writes:
            assert g.apply(raw, 'add')
            replica.catch_up('g')
        primary = _primary_pairs(g.session, 'g')
        assert replica.pairs == primary
        assert g.session.get(Node, gc_node) is None, (
            f'id {gc_node} was re-handed to a new node: zanzibar_node_v2 lost AUTOINCREMENT, '
            f'so a stale id can name a DIFFERENT live node again (TK154)')
        u9 = g.widx._get_concrete('...', 'user', 'u9')
        assert u9 is not None and u9.id > gc_node, (u9, gc_node)
        viewer_x = g.widx._get_concrete('viewer', 'folder', 'x')
        assert viewer_x is not None
        claim = (gc_node, viewer_x.id)
        deficient = _deficient_pairs(changes, 'g', _late_ids(windows))
        assert claim in deficient, 'the deficient replica no longer carries the stale pair'
        assert claim not in replica.pairs and claim not in primary

        # The stale claim names a dead id, so it can no longer be read as one about u9 --
        # and u9 is indeed NOT a viewer: only an editor of folder:x and an admin of nothing. Control in the other direction: u8, an
        # admin of folder:q, IS a viewer of folder:x through the star parent, so the
        # query shape is one the oracle and the primary can answer True.
        surviving = [OracleTuple('...', 'folder', '*', 'parent', 'folder', 'x')] + [
            OracleTuple(*w) for w in writes]
        oracle = Oracle(SCHEMA, surviving)
        query = ('...', 'user', 'u9', 'viewer', 'folder', 'x')
        assert oracle.check(*query) is False and g.check(query) is False
        control = ('...', 'user', 'u8', 'viewer', 'folder', 'x')
        assert oracle.check(*control) is True and g.check(control) is True
    finally:
        g.close()
