"""A write inside a SAVEPOINT that is rolled back leaves no trace in the writes after it.

The index changes many rows by plain statements, not through the session's objects. SQLAlchemy
makes only objects it changed itself forget their values when a savepoint rolls back, so an
object somebody still holds (a kept exception is enough, its traceback holds them) answered with
the values that were undone. ``core.py::_follow_savepoint_rollbacks`` makes them all forget.

Every world here keeps ALL objects of its session alive, so the answer never depends on what
the garbage collector took.

SABOTAGES, run 2026-12-25 against this module, SQLite and PostgreSQL; literal output:

  nothing forgets               8 failed   3 stale ALLOW, 0 wrong deny (SQLite)
                                8 failed   I13: reference_count 5 != direct-edge degree 6 (PostgreSQL)
  nodes keep their values       8 failed   I13: reference_count 5 != direct-edge degree 6 (both)
  outbox rows keep their values 5 failed   3 stale ALLOW, 0 wrong deny (SQLite)
                                green on PostgreSQL, whose sequence never gives an id twice
  every object forgets          1 failed   assert ('id' in {'_sa_instance_state': ...}) (both)
  a listener per write          1 failed   assert 0 == 1 (both)
"""

from contextlib import closing

import pytest
from sqlalchemy import event
from sqlmodel import select

from tests.cascade_world import World, bare
from tests.dbengine import shared_engine
from tests.test_tk349_edge_batches import BY_G, G_GRANT, KEPT, _shared
from tests.test_tk349_named_scopes import GRANT, GRID, SCHEMA, adds, removes, sees_f
from tests.test_tk349_scope_fuzz import _batch, _draw
from zanzibar.graphindex import ReachabilityIndex, core
from zanzibar.graphindex.models import Edge, IndexStore
from zanzibar.schema import (ClosureFanoutExceeded, UnsupportedByGraphIndex,
                             parse_openfga_schema)


def _worlds(engine, text, tag='', **kw):
    worlds = [World(engine, text, store_id=f'{i}{tag}', **kw) for i in ('w', 'twin')]
    for w in worlds:
        w.session.commit()                                     # no snapshot held on SQLite
        w.kept = []                                            # every object ever loaded
        event.listen(w.session, 'loaded_as_persistent', lambda _s, o, w=w: w.kept.append(o))
    return worlds


class Undo(Exception):
    pass


def _undone(w, *ops, then=lambda: None):
    """Run ``ops`` and their cascade inside a savepoint, call ``then``, roll it back; the
    refusal or None."""
    s, stored, refusal = w.session, w.stored, None
    real = s.commit, s.rollback
    s.commit = s.rollback = lambda: None                       # ``run`` ends its transaction
    try:
        with s.begin_nested():
            try:
                w.run(*ops)
            except ValueError as e:
                refusal = e
            then()
            raise Undo
    except Undo:
        pass
    finally:
        s.commit, s.rollback = real
    w.stored = stored
    return refusal


def _same(w, twin, grid):
    allow, deny = w.diffs(grid)
    assert (allow, deny) == ([], []), f'{len(allow)} stale ALLOW, {len(deny)} wrong deny'
    assert w.rows() == twin.rows()
    for x in (w, twin):
        x.session.commit()                                     # one writer at a time on SQLite


FOLDERS = [bare(x, 'viewer', f'folder:{o}') for x in 'abc' for o in 'fgh']
MEMBERS = [bare(x, 'member', 'group:z') for x in 'abc']
BLOCKED = {o: bare('*', 'blocked', f'folder:{o}') for o in 'fgh'}

# name -> (before, the undone batch, refused by a cap of 4, the writes after it)
WITNESSES = {
    # the counts of a, b and c went down for folder f; then the cap refused folder g
    'the last edge of a person': (
        [*FOLDERS, *MEMBERS, GRANT, BLOCKED['g'], *[(*x[:1], 'folder', 'g', *x[3:]) for x in _shared(6)]],
        [*adds(BLOCKED['f'], BLOCKED['h']), *removes(BLOCKED['g'])], True,
        [removes(bare('a', 'viewer', f'folder:{o}')) for o in 'ghf']),
    # what the undone batch reported has the ids of what the next one reports
    'the reports of an undone batch': (
        [*KEPT, GRANT, *sees_f('a', 'b', 'c'), *BY_G], adds(BLOCKED['f']), False,
        [removes(*KEPT), removes(*BY_G), adds(bare('d', 'viewer', 'folder:f')),
         removes(*sees_f('a', 'd'))]),
    'an undone gain': (
        [GRANT, *sees_f('a', 'b', 'c'), BLOCKED['f']], removes(BLOCKED['f']), False,
        [removes(*sees_f('a')), removes(BLOCKED['f']), removes(*sees_f('b', 'c'))]),
}


@pytest.mark.parametrize('paranoia', ['off', 'full'])
@pytest.mark.parametrize('name', WITNESSES)
def test_an_undone_write_changes_nothing_after_it(tmp_path, name, paranoia):
    before, undone, refused, after = WITNESSES[name]
    grid = [*GRID, *FOLDERS, *MEMBERS, *KEPT]
    engine = shared_engine(tmp_path, 'savepoints.db')
    w, twin = _worlds(engine, SCHEMA, paranoia=paranoia)
    with closing(w), closing(twin):
        for x in (w, twin):
            x.run(*adds(*before))
        w.widx.idx.max_closure_fanout = 4
        refusal = _undone(w, *undone)
        assert isinstance(refusal, ClosureFanoutExceeded) is refused, refusal
        w.widx.idx.max_closure_fanout = 0
        for ops in after:
            w.run(*ops)
            w.session.commit()
            twin.run(*ops)
            _same(w, twin, grid)


def test_an_edge_read_inside_the_savepoint_is_read_again(tmp_path):
    """Three people reach doc:d through two folders inside the savepoint, and somebody reads the
    edges there. The batch raised their path counts by a plain statement, so SQLAlchemy does not
    know that the objects just read hold undone counts. Closing the first road then takes 2 to 1
    where the row says 1 to 0. SABOTAGE, 2026-12-25, ``Edge`` dropped from ``_ROW_CLASSES``:
    1 failed, 8 passed on SQLite and on PostgreSQL, ``AssertionError: 3 edges too many``."""
    w, twin = _worlds(shared_engine(tmp_path, 'savepoints.db'), SCHEMA, rows=True)
    with closing(w), closing(twin):
        for x in (w, twin):
            x.run(*adds(GRANT, G_GRANT, *sees_f('a', 'b', 'c'), *KEPT))
        read = []

        def look():
            read.extend(w.session.exec(select(Edge).where(Edge.store_id == w.store_id)))
            assert max(e.indirect_edge_count for e in read) == 2    # else this shows nothing

        assert _undone(w, *adds(*BY_G), then=look) is None
        for x in (w, twin):
            x.run(*removes(GRANT))
        left = w.rows()[1] - twin.rows()[1]
        assert not left, f'{len(left)} edges too many'
        _same(w, twin, [*GRID, *KEPT])


def test_random_undone_batches_change_nothing_after_them(tmp_path):
    engine, undone = shared_engine(tmp_path, 'savepoints.db'), 0
    for seed in range(300, 316):
        rng, text, pool, grid = _draw('general', seed)
        try:
            compiled = parse_openfga_schema(text).compiled
        except (UnsupportedByGraphIndex, ValueError):
            continue                                           # refused by the compiler
        if compiled is None or not compiled.plans:
            continue                                           # no boolean relation
        w, twin = _worlds(engine, text, seed)
        with closing(w), closing(twin):
            for _ in range(6):
                _undone(w, *_batch(rng, w.stored, pool))
                undone += 1
                ops, verdicts = _batch(rng, w.stored, pool), []
                for x in (w, twin):
                    try:
                        x.run(*ops)
                        verdicts.append('ok')
                    except ValueError as e:
                        verdicts.append(type(e).__name__)
                assert verdicts[0] == verdicts[1]
                _same(w, twin, grid)
    assert undone >= 40, undone


def test_only_the_index_rows_are_read_again(tmp_path):
    """The caller's session is the caller's: its other objects keep their values. One listener,
    however many writes and indexes the session sees."""
    w = World(shared_engine(tmp_path, 'savepoints.db'), SCHEMA)
    with closing(w):
        w.run(*adds(*KEPT))
        store = w.session.get(IndexStore, w.store_id)
        node = w.widx.idx.node('...', 'user', 'a', create_if_missing=False)
        assert (store.id, node.name) == (w.store_id, 'a')      # both loaded
        ReachabilityIndex(w.session, store_id=w.store_id)._lock_store()
        _undone(w, *adds(GRANT))
        assert 'id' in store.__dict__ and 'reference_count' not in node.__dict__
        listeners = [f for f in w.session.dispatch.after_soft_rollback
                     if f is core._forget_undone_values]
        assert len(listeners) == 1
