"""The matrix and the hypothesis campaign with an ``Overlay`` that sends after one pair, and
after five. With the shipped bound (200,000) no world of these tests ever sends early, so what
happens between two sends of one write, and after what was read has been forgotten, would go
untested. The tests are the ones of ``test_matrix`` and ``test_hypothesis``, unchanged.

``test_the_small_bound_is_in_force`` fails when the constant is no longer what decides. It is the one
test here that runs on the PostgreSQL server when there is one; the matrix and the campaign keep SQLite.
"""

import pytest

from tests.cascade_world import World, bare, engine_for
from tests.test_hypothesis import (  # noqa: F401
    test_add_then_remove_restores_row_multiset, test_cascade_replay_from_zero,
    test_permutation_invariance, test_recursive_cascade_replay_from_zero_and_backfill,
    test_self_reference_add_then_remove_restores_row_multiset)
from tests.test_matrix import (  # noqa: F401
    test_matrix_4way_boolean, test_matrix_4way_crossable_star_ttu,
    test_matrix_4way_union_wildcard, test_matrix_star_parents)
from zanzibar.graphindex import overlay


@pytest.fixture(scope='module', autouse=True, params=[1, 5], ids=['one pair', 'five pairs'])
def small_bound(request):
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(overlay, 'PAIRS_IN_MEMORY', request.param)
        yield request.param


def test_the_small_bound_is_in_force(small_bound, monkeypatch, tmp_path):
    seen, real = [], overlay.Overlay.__init__

    def init(self, *a, **kw):
        real(self, *a, **kw)
        seen.append(self)
    monkeypatch.setattr(overlay.Overlay, '__init__', init)
    w = World(engine_for(tmp_path), """model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define e: [group#member]
    define no: [user]
    define view: e but not no
""")
    w.run(*(('add', ('member', 'group', 'g', 'e', 'doc', f'd{i}')) for i in range(20)))
    del seen[:]
    w.run(('add', bare('a', 'member', 'group:g')))
    assert max(m.sends for m in seen) >= 20 // small_bound
    assert 0 < max(m.most_waiting for m in seen) <= small_bound
    w.close()
