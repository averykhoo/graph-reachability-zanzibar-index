"""A person's node dies in the middle of a cascade round, while another object's residue
still records its id.

THE DEFECT (shipped until this module; docs/tk349-changed-subjects-plan-2026-12-24.md
section 5). One batch removes ``x aa doc:e`` and ``x hidden doc:d``; everybody may ``zz``
``doc:d`` except ``x``, so ``x``'s id sits in ``neg(doc:d#zz)``. The round reconciles
``(doc, aa, e)`` first, which removes ``x``'s last edge and collects its node; then
``(doc, zz, d)`` takes the per-subject path for ``x``, finds no node and keeps the dead id.
It failed CLOSED (the settle pass raises), but it refused a legal write.

SABOTAGE (2026-12-24, SQLite): ``DeltaProcessor._residue_records_dead_id`` returns False.
Literal output:

    InvariantViolation: cascade failed to quiesce after 1 strata rounds; the settle pass
    CHANGED derived state at [('doc', 'zz', 'd')] -- those keys were genuinely stale
    (leftover keys: [('doc', 'zz', 'd')])

``test_without_the_barrier_the_write_is_refused`` keeps that sabotage permanent.
It also holds the round budget: with one round more than the strata (RUN 2026-12-24) the same
world commits, "no raise", because the extra round repairs what the settle pass must report.
"""

import pytest

from tests.cascade_world import World, bare, engine_for
from tests.one_at_a_time import object_by_object
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.processor import DeltaProcessor

SCHEMA = '''model
  schema 1.1
type user
type doc
  relations
    define hidden: [user]
    define hidden2: [user]
    define {first}: [user] but not hidden2
    define {second}: [user, user:*] but not hidden
'''
GRID = [('...', 'user', s, r, 'doc', d)
        for s in ('x', 'y', 'ghost', '*') for r in ('aa', 'zz') for d in 'de']


def _world(tmp_path, *, dies_first=True):
    # (doc, aa, _) is reconciled before (doc, zz, _): the order is by relation name
    lone, starred = ('aa', 'zz') if dies_first else ('zz', 'aa')
    w = World(engine_for(tmp_path), SCHEMA.format(first=lone, second=starred))
    w.run(('add', bare('x', lone, 'doc:e')), ('add', bare('*', starred, 'doc:d')),
          ('add', bare('x', 'hidden', 'doc:d')))
    batch = [('remove', bare('x', lone, 'doc:e')), ('remove', bare('x', 'hidden', 'doc:d'))]
    return w, batch


@pytest.mark.parametrize('dies_first', [True, False])
def test_a_node_that_dies_mid_round_leaves_no_dead_id(tmp_path, dies_first):
    w, batch = _world(tmp_path, dies_first=dies_first)
    w.run(*batch)
    assert w.diffs(GRID) == ([], [])
    assert all(None not in neg | upos for _stars, neg, upos in w.rows()[2].values())
    w.audit()
    w.close()


def test_a_new_person_does_not_inherit_the_dead_exclusion(tmp_path):
    """The premise of the barrier: ``y`` arrives in the same batch and gets a NEW id."""
    w, batch = _world(tmp_path)
    w.run(*batch, ('add', bare('y', 'aa', 'doc:e')))
    assert w.diffs(GRID) == ([], [])
    assert w.widx.check('...', 'user', 'y', 'zz', 'doc', 'd')
    w.close()


def test_without_the_barrier_the_write_is_refused(tmp_path, monkeypatch):
    w, batch = _world(tmp_path)
    object_by_object(w.proc)    # a block reads both keys before either is written
    monkeypatch.setattr(DeltaProcessor, '_residue_records_dead_id', lambda self, *key: False)
    with pytest.raises(InvariantViolation, match=r"CHANGED derived state at \[\('doc', 'zz', 'd'\)\]"):
        w.run(*batch)
    w.close()
