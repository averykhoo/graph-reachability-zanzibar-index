"""The strip arm at the end of ``DeltaProcessor._gc_subject_node_locked`` (TK79).

A reconcile-time GC can leave an entity without a real node, and ``_sync_entity_middles``
then strips its crossing middle, after the round took its changes. Those late changes must
still reach the cascade: the full paranoia tier refuses the commit otherwise. Of the three
late sites, only this module's fixture reaches this one; why they are fed: ``TK-79``.

SABOTAGE, RUN 2026-12-31: nothing handed to the cascade's memory during that one
``_sync_entity_middles`` call:
``InvariantViolation: delta-scoped: closure flip not reported to the cascade for (3 -> 4):
row was present=True, is present=False``.
"""
from __future__ import annotations

import sys

from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_openfga_schema
from tests.oracle import Oracle, OracleTuple
from tests.wildcard_helpers import make_wildcard_index
import tests.test_i14_crossing_middles as i14


#: The fixture for the THIRD late-emission site, the strip arm at the end of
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


def test_subject_gc_strip_arm_changes_reach_the_cascade(changes):
    """The strip arm changes ``folder:f1`` from inside a GC, and the graph index agrees with
    the independent oracle on a small grid after each write, under full paranoia."""
    rs = parse_openfga_schema(SUBJECT_GC_SCHEMA, SUBJECT_GC_SHAPES, enable_boolean=True)
    session, widx = make_wildcard_index(rs.schema_info, paranoia=True)
    proc = DeltaProcessor(widx, rs.compiled)
    try:
        windows = _instrument_sync_from(widx, changes, '_gc_subject_node_locked')
        grid = [(sp, st, sn, rel, ot, on)
                for (sp, st, sn) in (('...', 'user', 'u1'), ('member', 'folder', 'f1'))
                for (rel, ot, on) in (('editor', 'doc', 'd1'), ('restricted', 'doc', 'd1'),
                                      ('viewer', 'doc', 'd1'), ('viewer', 'folder', 'f1'))]
        stored: list = []
        for action in ('add', 'remove'):
            i14._write(rs, session, widx, proc, SUBJECT_GC_TUPLE, action=action)
            (stored.append if action == 'add' else stored.remove)(
                OracleTuple(*SUBJECT_GC_TUPLE))
            oracle = Oracle(SUBJECT_GC_SCHEMA, stored)
            assert [widx.check(*q) for q in grid] == [oracle.check(*q) for q in grid], (
                f'the graph index disagrees with the oracle after {action}')
        assert oracle_true_seen(rs, grid), 'grid never answers True -- vacuous'
        emitting = [(e, lo, hi) for (e, lo, hi) in windows if hi > lo]
        assert [e for (e, _, _) in emitting] == [('folder', 'f1')], (
            f'the _gc_subject_node strip arm did not emit on this fixture: {windows}')
        made = [changes[i] for (_, lo, hi) in emitting for i in range(lo, hi)]
        assert {c.action for c in made} == {'REMOVED'} and all(
            'f1' in (c.subject_name, c.object_name) or '*' in (c.subject_name,
                                                              c.object_name)
            for c in made), made
    finally:
        session.close()


def oracle_true_seen(rs, grid) -> bool:
    """Vacuity guard for the grid above: with the tuple stored, the oracle answers True
    somewhere on it (``member@folder:f1`` is an editor, and restricted, of doc:d1)."""
    oracle = Oracle(SUBJECT_GC_SCHEMA, [OracleTuple(*SUBJECT_GC_TUPLE)])
    return any(oracle.check(*q) for q in grid)
