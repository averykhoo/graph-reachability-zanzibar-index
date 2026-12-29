"""The derived edges one object gains or loses are written together: the same state, outbox rows and
refusals as one edge at a time.

The twin is ``OneEdge``, the processor with its one-edge writer (``_write_derived``, which the
shipped one still uses where a batch is not allowed). Both run the same batches. After each:
equal refusals (type and text), equal node, edge and residue rows by name, equal outbox rows in
the SAME ORDER, answers equal to the oracle's. Every world runs at paranoia ``full``, so each
commit also recomputes the closure and the outbox claims.

SABOTAGES, each the narrowest edit of the shipped code, run on SQLite 2026-12-25 against this
module; literal pytest totals and the first message ("STORE" is the store's name):

  no store lock                          1 failed    StopIteration
  nobody asks what reaches the people    3 failed    DID NOT RAISE InvariantViolation
  no fan-out cap                         3 failed    DID NOT RAISE ClosureFanoutExceeded
  the cap shared by three edges          2 failed    assert ("verdicts ['... 'ok']", None) == (None, 'ok')
  the cap asked after the writes         1 failed    the rows changed before the refusal
  removals capped too                    1 failed    over the limit of 1 for store 'new'
  the cap refuses a replayed row         1 failed    assert ("verdicts ['... 'ok']", None) == (None, 'ok')
  no path-count limit                    1 failed    AssertionError: None
  a missing direct edge not refused      1 failed    no closure row to take a path from: 5 -> 1
  a dead node not noticed                1 failed    DID NOT RAISE ValueError
  the last new row lost                 19 failed    I13: reference_count 2 != direct-edge degree 1
  the last dead row stays               13 failed    I1: edge references a missing node
  the counts of a kept row stand         4 failed    assert ('rows differ', None) == (None, 'ok')
  the last outbox row lost              17 failed    closure flip not in the outbox for (4 -> 5)
  an outbox row without the names       18 failed    I10: outbox row 4 missing denormalized endpoints
  the direct edge reported first        10 failed    assert ('outbox order differs', None) == (None, 'ok')
  the derived flag not set              18 failed    I5: direct edge into derived family lacks the derived flag
  people not counted                    19 failed    I13: reference_count 1 != direct-edge degree 2
  the object counts one edge            17 failed    I13: reference_count 1 != direct-edge degree 3
  held nodes keep the old count         19 failed    I1: edge references a missing node
  held closure rows keep the old counts  1 failed    assert {6: 1, 8: 1, 1: 1, ...} == {6: 1, 8: 1, 1: 1, ...}
  a node without an edge stays           6 failed    assert ('rows differ', None) == (None, 'ok')
  a collected node stays in the cache    1 failed    DID NOT RAISE KeyError
  the object not pinned                  6 failed    assert ('rows differ', None) == (None, 'ok')
  no bridges for the object              1 failed    I3: ... missing its concrete->w_any bridge
  bridges left behind                    1 failed    the rows of the two worlds differ
  no cascade owed                        1 failed    DID NOT RAISE CascadeNotRun
  anybody may write a derived family     1 failed    DID NOT RAISE ValueError
  types with middles batched too         1 failed    AssertionError: assert not True
  the guard not told of new rows         1 failed    AssertionError: ok
  the guard not told of dead rows        1 failed    AssertionError: ok
  one unbounded piece                    1 failed    AssertionError: 320
  one unbounded read of rows             1 failed    AssertionError: 1004
  recorders: only the first piece        1 failed    AssertionError: assert ({('doc', 'ali...viewer', 'f')} == ...
  a round's subjects read one by one     1 failed    {10: 71, ('map', 10): 27, 30: 71, ('map', 30): 67}
  a user's edge loses its last new row   6 failed    closure row disagrees with direct-edge BFS for (14 -> 13)
  a user's edge keeps its last dead row  3 failed    I1: edge references a missing node

Three were green at first ("one unbounded piece", "only the first piece", "stays in the cache")
and got the witness that now fails.
"""

import logging
from collections import Counter
from contextlib import closing, contextmanager
from functools import partial
from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlmodel import select

from tests.cascade_world import World as _World, bare, engine_for
from tests.one_at_a_time import object_by_object
from tests.test_matrix import AdmissionRejected
from tests.test_tk349_named_scopes import (E_IN_F, GRANT, GRID, IN_F, IN_O, SCHEMA, adds, removes,
                                           sees_f)
from tests.test_tk349_scope_fuzz import _batch, _draw
from zanzibar.graphindex import core, overlay, stored_pairs
from zanzibar.graphindex.cascade_mark import CascadeNotRun
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.models import Edge, Node
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import (ClosureFanoutExceeded, PathCountExceeded, UnsupportedByGraphIndex,
                             parse_openfga_schema)

# The edge-batch writer writes edge rows, which only a store kept as rows has.
World = partial(_World, rows=True)


class OneEdge(DeltaProcessor):
    def _write_derived_people(self, people, key, add):
        for n in people:
            self._write_derived((n.predicate, n.type, n.name), *key, add=add)


def _twins(engine, schema=SCHEMA, tag='', paranoia='full'):
    return (World(engine, schema, store_id=f'new{tag}', paranoia=paranoia),
            World(engine, schema, store_id=f'old{tag}', paranoia=paranoia, processor=OneEdge))


def _sent(w, after):
    return [(r.action, r.subject_type, r.subject_name, r.subject_predicate, r.object_type,
             r.object_name, r.object_predicate) for r in outbox_rows(w.session, w.store_id, after)]


def _run(w, *ops):
    """The refusal of one batch, its store's own name taken out, or 'ok'."""
    try:
        w.run(*ops)
        return 'ok'
    except Exception as e:                                     # compared, never swallowed
        return f'{type(e).__name__}: {e}'.replace(repr(w.store_id), 'STORE')


def _step(new, old, ops, grid, ordered=True):
    """Run ``ops`` in both worlds: ``(what differs or None, the verdict)``."""
    after = [outbox_watermark(w.session, w.store_id) for w in (new, old)]
    verdicts = [_run(w, *ops) for w in (new, old)]
    if verdicts[0] != verdicts[1]:
        return f'verdicts {verdicts}', None
    allow, deny = new.diffs(grid)
    if allow or deny:
        return f'{len(allow)} stale ALLOW, {len(deny)} wrong deny', None
    if new.rows() != old.rows():
        return 'rows differ', None
    sent = [_sent(w, a) for w, a in zip((new, old), after, strict=True)]
    if Counter(sent[0]) != Counter(sent[1]):
        return 'outbox rows differ', None
    if ordered and sent[0] != sent[1]:
        return 'outbox order differs', None
    return None, verdicts[0]


@contextmanager
def _batches(monkeypatch):
    """The sizes of the batches written while open, below 0 for a loss."""
    sizes, real = [], core.ReachabilityIndex._change_edges_from_unreached

    def spy(self, subject_ids, object_id, count):
        sizes.append(count * len(subject_ids))
        return real(self, subject_ids, object_id, count)
    monkeypatch.setattr(core.ReachabilityIndex, '_change_edges_from_unreached', spy)
    yield sizes


G = ('...', 'folder', 'g', 'parent', 'doc', 'e')
BY_G = [bare(x, 'viewer', 'folder:g') for x in 'abc']
G_GRANT = ('viewer', 'folder', 'g', 'shared', 'doc', 'd')          # a second road to doc:d
KEPT = [bare(x, 'aa', 'doc:z') for x in 'abc']

# name -> (before, batch, the largest batch of edges)
WITNESSES = {
    'a document joins a folder three people see': (
        sees_f('a', 'b', 'c'), adds(IN_F), 3),
    'three people join a folder two documents are shared with': (
        [GRANT, (*GRANT[:5], 'e'), *KEPT], adds(*sees_f('a', 'b', 'c')), 3),
    'a second road to a document people already reach': (
        [GRANT, G_GRANT, *sees_f('a', 'b')], adds(*BY_G), 3),
    'a block on everyone is lifted': (
        [IN_F, *sees_f('a', 'b', 'c'), bare('*', 'blocked', 'folder:f')],
        removes(bare('*', 'blocked', 'folder:f')), 3),
    'a document leaves a folder three people see': (
        [IN_F, *sees_f('a', 'b', 'c')], removes(IN_F), -3),
    'three people leave and their nodes go': (
        [IN_F, GRANT, (*GRANT[:5], 'e'), *sees_f('a', 'b', 'c')],
        removes(*sees_f('a', 'b', 'c')), -3),
    'three people leave and their nodes stay': (
        [IN_F, GRANT, *sees_f('a', 'b', 'c'), *KEPT], removes(*sees_f('a', 'b', 'c')), -3),
    'one of two roads to a document closes': (
        [GRANT, G_GRANT, *sees_f('a', 'b'), *BY_G], removes(*BY_G), -3),
    'everyone is blocked': (
        [IN_F, *sees_f('a', 'b', 'c')], adds(bare('*', 'blocked', 'folder:f')), -3),
    'two come and two go': (
        [IN_F, *sees_f('a', 'b')],
        [*removes(*sees_f('a', 'b')), *adds(*[bare(x, 'viewer', 'folder:f') for x in 'cd'])], -2),
}


@pytest.mark.parametrize('name', WITNESSES)
def test_a_batch_leaves_what_one_edge_at_a_time_leaves(tmp_path, monkeypatch, name):
    before, batch, largest = WITNESSES[name]
    new, old = _twins(engine_for(tmp_path))
    with closing(new), closing(old):
        assert _step(new, old, adds(*before), GRID) == (None, 'ok')
        with _batches(monkeypatch) as sizes:
            # a batch that mixes gains and losses writes the gains first, not by name
            assert _step(new, old, batch, GRID, ordered=name != 'two come and two go'
                         ) == (None, 'ok')
        assert (max if largest > 0 else min)(sizes) == largest


@pytest.mark.parametrize('kind, seeds, batches, several', [('general', range(200, 232), 120, 4),
                                                           ('recursive', range(200, 206), 30, 0)])
def test_random_batches_leave_what_one_edge_at_a_time_leaves(tmp_path, monkeypatch, kind, seeds,
                                                             batches, several):
    engine, stats = engine_for(tmp_path), Counter()
    with _batches(monkeypatch) as sizes:
        for seed in seeds:
            rng, text, pool, grid = _draw(kind, seed)
            try:
                compiled = parse_openfga_schema(text).compiled
            except (UnsupportedByGraphIndex, ValueError):
                continue                                    # refused by the compiler
            if compiled is None or not compiled.plans:
                continue                                    # no boolean relation
            new, old = _twins(engine, text, seed)
            with closing(new), closing(old):
                for step in range(6):
                    # one batch of edges may mix a gain and a loss, which are then sorted
                    differs, verdict = _step(new, old, _batch(rng, new.stored, pool), grid,
                                             ordered=False)
                    assert differs is None, f'{kind} seed {seed} batch {step}: {differs}'
                    stats['ok' if verdict == 'ok' else 'refused'] += 1
    # the pools have three people, so a batch of edges is small here
    assert stats['ok'] >= batches and min(sum(1 for n in sizes if n > 1),
                                              sum(1 for n in sizes if n < -1)) >= several, (stats, sizes)


def test_an_object_with_bridges_gets_and_loses_them(tmp_path):
    """The compiler refuses a star over a derived relation, so no derived edge meets a bridge
    today; the batch keeps ``add_tuple``'s promise all the same. A plain relation shows it."""
    schema = """model
  schema 1.1
type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [group:*#member]
type doc
  relations
    define hidden: [user]
    define viewer: [user] but not hidden
"""
    engine, got = engine_for(tmp_path), []
    for together in (True, False):
        w = World(engine, schema, store_id=f'{together}', paranoia='full')
        with closing(w):
            w.run(*adds(('member', 'group', '*', 'viewer', 'folder', 'f'),
                        *[bare(x, 'viewer', 'doc:z') for x in 'abc']))
            for add in (True, False):
                last, people = outbox_watermark(w.session, w.store_id), _people(w, 'abc')
                if together:
                    assert w.widx._write_people(people, 'member', 'group', 'g', add)
                else:
                    for n in people:
                        (w.widx.add_tuple if add else w.widx.remove_tuple)(
                            '...', 'user', n.name, 'member', 'group', 'g')
                w.proc.run_cascade(last)
                w.session.commit()
                got.append((w.rows(), _sent(w, last)))
                assert w.widx.check('...', 'user', 'a', 'viewer', 'folder', 'f') is add
    assert got[:2] == got[2:]


# --------------------------------------------------------------------------- #
# refusals
# --------------------------------------------------------------------------- #

def _shared(n):
    return [('viewer', 'folder', 'f', 'shared', 'doc', f's{i}') for i in range(n)]


def _capped(new, old, cap):
    for w in (new, old):
        w.widx.idx.max_closure_fanout = cap


def test_the_fan_out_cap_bounds_one_edge_not_the_sum(tmp_path):
    """Unblocking three people adds three edges with 4 closure rows each (one row a document).
    A cap of 3 refuses, with the text of one edge, and leaves nothing; a cap of 4 admits all
    three, 12 rows in all, as one edge at a time does."""
    new, old = _twins(engine_for(tmp_path))
    block = bare('*', 'blocked', 'folder:f')
    with closing(new), closing(old):
        assert _step(new, old, adds(*_shared(4), *sees_f('a', 'b', 'c'), block), GRID) == (None, 'ok')
        rows = new.rows()
        _capped(new, old, 3)
        differs, verdict = _step(new, old, removes(block), GRID)
        assert differs is None and verdict.startswith(
            'ClosureFanoutExceeded: closure fan-out cap exceeded: this write would add 4 '), verdict
        assert new.rows() == rows and not _sent(new, outbox_watermark(new.session, 'new'))
        _capped(new, old, 4)
        assert _step(new, old, removes(block), GRID) == (None, 'ok')
        _capped(new, old, 1)                                   # a removal is never capped
        for w in (new, old):
            w.proc._write_derived_people(_people(w, 'abc'), ('folder', 'viewer', 'f'), add=False)
            w.session.rollback()


def test_the_cap_refuses_before_the_first_write(tmp_path):
    """Asked in the transaction itself, before any rollback: a refused batch wrote nothing."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(*_shared(4), *KEPT))
        people = _people(w, 'abc')
        w.widx.idx.max_closure_fanout = 3
        rows, last = w.rows(), outbox_watermark(w.session, w.store_id)
        with pytest.raises(ClosureFanoutExceeded):
            w.proc._write_derived_people(people, ('folder', 'viewer', 'f'), add=True)
        w.session.flush()
        assert w.rows()[1] == rows[1] and not _sent(w, last)


def test_a_replay_over_the_cap_is_written_with_a_warning(tmp_path, caplog):
    new, old = _twins(engine_for(tmp_path))
    block = bare('*', 'blocked', 'folder:f')
    with closing(new), closing(old):
        assert _step(new, old, adds(*_shared(4), *sees_f('a', 'b', 'c'), block), GRID) == (None, 'ok')
        _capped(new, old, 3)
        with new.widx.idx.fanout_cap_suspended(), old.widx.idx.fanout_cap_suspended(), \
                caplog.at_level(logging.WARNING, logger='zanzibar.graphindex.core'):
            assert _step(new, old, removes(block), GRID) == (None, 'ok')
        assert "over the limit of 3 for store 'new'" in caplog.text


def test_the_path_count_limit_is_asked_before_the_first_write(tmp_path, monkeypatch):
    """b already reaches doc:d on two roads; the third is over a limit of 2. a comes first and
    is within it, yet nothing of a is written either."""
    monkeypatch.setattr(core, 'MAX_PATH_COUNT', 2)
    third = [('viewer', 'folder', 'h', 'shared', 'doc', 'd'), *KEPT]
    new, old = _twins(engine_for(tmp_path))
    with closing(new), closing(old):
        assert _step(new, old, adds(GRANT, G_GRANT, *third, *sees_f('b'), BY_G[1]), GRID) == (None, 'ok')
        differs, verdict = _step(new, old, adds(*[bare(x, 'viewer', 'folder:h') for x in 'ab']), GRID)
        assert differs is None and verdict.startswith(
            'PathCountExceeded: path count bound exceeded: this edge would give closure row '
            'user:b -> doc:d#shared.0 3 distinct derivation paths'), verdict
        rows, last = new.rows(), outbox_watermark(new.session, 'new')
        with pytest.raises(PathCountExceeded):
            new.proc._write_derived_people(_people(new, 'ab'), ('folder', 'viewer', 'h'), add=True)
        assert new.rows()[1] == rows[1] and not _sent(new, last)


def _people(w, names):
    return [w.widx.idx.node('...', 'user', x, create_if_missing=False) for x in names]


def _corrupt(w):
    """A closure row from folder:f#viewer to user:b, which no write can make."""
    a, b = (w.widx.idx.node(*k, create_if_missing=False)
            for k in (('viewer', 'folder', 'f'), ('...', 'user', 'b')))
    w.session.add(Edge(store_id=w.store_id, subject_id=a.id, object_id=b.id,
                       direct_edge_count=1, indirect_edge_count=1))
    w.session.flush()


def test_a_corrupted_store_with_a_cycle_is_refused(tmp_path):
    engine = engine_for(tmp_path)
    for processor in (DeltaProcessor, OneEdge):
        w = World(engine, SCHEMA, store_id=processor.__name__, processor=processor)
        with closing(w):
            w.run(*adds(GRANT, *KEPT))
            _corrupt(w)
            with pytest.raises(InvariantViolation, match='derived write would close a cycle'):
                w.proc._write_derived_people(_people(w, 'abc'), ('folder', 'viewer', 'f'), add=True)
            w.session.rollback()


def test_an_edge_that_is_not_there_is_refused(tmp_path):
    """Before the first write: a's edge, which is there, stays."""
    engine = engine_for(tmp_path)
    for processor in (DeltaProcessor, OneEdge):
        w = World(engine, SCHEMA, store_id=processor.__name__, processor=processor)
        with closing(w):
            w.run(*adds(GRANT, *KEPT, *sees_f('a')))
            rows = w.rows()[1]
            for key, says in ((('folder', 'viewer', 'f'), 'has no direct edge to'),
                              (('folder', 'viewer', 'none'), 'Non-existent edge')):
                people = _people(w, 'abc')
                with pytest.raises(AdmissionRejected, match=says):
                    w.proc._write_derived_people(people, key, add=False)
                assert processor is OneEdge or w.rows()[1] == rows
                w.session.rollback()


def test_a_node_that_is_gone_is_refused(tmp_path):
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        people = _people(w, 'abc')
        assert people[1].id           # loaded, so the object still answers after the row went
        w.session.expunge(people[1])
        w.run(*removes(KEPT[1]))
        with pytest.raises(ValueError, match='no longer exists'):
            w.proc._write_derived_people(people, ('folder', 'viewer', 'f'), add=True)


def test_only_the_processor_writes_a_derived_family(tmp_path):
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        with pytest.raises(ValueError, match='derived .boolean. relation'):
            w.widx._write_people(_people(w, 'abc'), 'viewer', 'folder', 'f', True)


def test_a_batch_on_a_leaf_owes_a_cascade(tmp_path):
    """The mark ``add_tuple`` leaves: a commit without the cascade is refused."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        for add in (True, False):
            assert w.widx._write_people(_people(w, 'abc'), 'viewer.0', 'folder', 'f', add)
            with pytest.raises(CascadeNotRun):
                w.session.commit()
            w.session.rollback()
            w.run(*adds(*sees_f('a', 'b', 'c')))


def test_types_with_crossing_middles_go_one_by_one(tmp_path):
    """``_write_people`` declines, and changes nothing, where an endpoint needs middle nodes, a
    subject is a userset or a star, or something reaches a subject."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        abc = _people(w, 'abc')
        rows, key = w.rows(), ('viewer.0', 'folder', 'f', True)
        folder = w.widx.idx.node('viewer', 'folder', 'f', create_if_missing=False)
        assert not w.widx._write_people([*abc, folder], *key)
        info = w.widx.schema_info
        try:
            for t in ('user', 'folder'):
                w.widx.schema_info = SimpleNamespace(**{
                    **{k: getattr(info, k) for k in dir(info) if k[0] != '_'},
                    'crossable_shapes': {(t, 'x')}})
                assert not w.widx._write_people(abc, *key)
        finally:
            w.widx.schema_info = info
        _corrupt(w)
        assert not w.widx._write_people(abc, *key)
        w.session.rollback()
        assert w.rows() == rows


# --------------------------------------------------------------------------- #
# the lock, the session's own objects, the paranoia guard
# --------------------------------------------------------------------------- #

@contextmanager
def _statements(engine):
    seen = []

    def on(_conn, _cur, sql, params, _ctx, many):
        seen.append((' '.join(sql.split()), 0 if many or params is None else len(params)))
    event.listen(engine, 'before_cursor_execute', on)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', on)


def test_the_store_is_locked_before_the_batch_reads(tmp_path):
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, *KEPT))
        people = _people(w, 'abc')
        w.session.commit()
        for n in people:
            assert n.id                                        # loaded again, nothing locked
        w.widx.processor_writes = True
        try:
            with _statements(w.engine) as seen:
                assert w.widx._write_people(people, 'viewer', 'folder', 'f', True)
        finally:
            w.widx.processor_writes = False
        sql = [s for s, _ in seen]
        lock = next(i for i, s in enumerate(sql) if (
            s.startswith('UPDATE zanzibar_store_v2') or s.endswith('FOR UPDATE')))
        assert lock < next(i for i, s in enumerate(sql) if 'zanzibar_edge_v2' in s)
        w.session.rollback()


def test_objects_the_session_holds_follow_the_batch(tmp_path):
    """The batch writes without the session's objects: a person's ``reference_count`` and a
    closure row somebody holds must not answer with the old numbers afterwards."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(GRANT, G_GRANT, *sees_f('a', 'b')))
        people = _people(w, 'ab')
        counts = [n.reference_count for n in people]
        held = w.session.exec(select(Edge).where(Edge.store_id == w.store_id)
                              .where(Edge.subject_id == people[0].id)).all()
        w.proc._write_derived_people(people, ('folder', 'viewer', 'g'), add=True)
        assert [n.reference_count for n in people] == [c + 1 for c in counts]
        stored = w.session.connection().exec_driver_sql(
            "select id, indirect_edge_count from zanzibar_edge_v2 where store_id = 'g'").all()
        now = w.session.exec(select(Edge).where(Edge.store_id == w.store_id)).all()
        assert {e.id: e.indirect_edge_count for e in now} == dict(stored)
        assert any(dict(stored)[e.id] == 2 for e in held)      # one of the held rows did change
        # the same on the way back, where a held row and a held person go
        held = {e.id for e in now}
        w.proc._write_derived_people(people, ('folder', 'viewer', 'g'), add=False)
        assert [n.reference_count for n in people] == counts
        left = {i for i, _ in w.session.connection().exec_driver_sql(
            "select id, 1 from zanzibar_edge_v2 where store_id = 'g'")}
        assert len(held - left) == 2 and {
            k[1][0] for k in w.session.identity_map.keys() if k[0] is Edge} <= left
        w.session.commit()                                     # and paranoia finds nothing


def test_a_collected_node_is_not_served_again_in_the_same_batch(tmp_path):
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(*[bare(x, 'member', 'group:z') for x in 'abc']))
        with w.widx.idx._write_call():
            people = [w.widx.idx.node('...', 'user', x, create_if_missing=False) for x in 'abc']
            assert w.widx._write_people(people, 'member', 'group', 'z', False)
            for x in 'abc':
                with pytest.raises(KeyError):
                    w.widx.idx.node('...', 'user', x, create_if_missing=False)


def test_a_flip_without_an_outbox_row_does_not_commit(tmp_path, monkeypatch):
    """The guard sees a flush of ``Edge`` objects by itself, not this statement: the batch tells
    it. SABOTAGE, permanent: with ``note_edge_flips`` doing nothing the lost row goes unseen."""
    real = overlay.Overlay._send_flips

    def lose_one(self):
        if self.flips:
            self.flips.pop()
        real(self)
    engine = engine_for(tmp_path)
    for tells in (True, False):
        w = World(engine, SCHEMA, store_id=f's{tells}', paranoia='full')
        with closing(w):
            w.run(*adds(GRANT, *KEPT))
            for ops in (adds(*sees_f('a', 'b')), removes(*sees_f('a', 'b'))):
                with monkeypatch.context() as m:
                    m.setattr(overlay.Overlay, '_send_flips', lose_one)
                    if not tells:
                        m.setattr(overlay, 'note_edge_flips', lambda *a, **k: None)
                    wrote = _run(w, *ops)
                assert ('closure flip not in the outbox' in wrote) is tells, wrote
                if tells:
                    assert _run(w, *ops) == 'ok'


# --------------------------------------------------------------------------- #
# how many statements, how many parameters
# --------------------------------------------------------------------------- #

def test_the_statements_do_not_grow_with_the_people(tmp_path):
    engine, got = engine_for(tmp_path), {}
    for processor in (DeltaProcessor, OneEdge):
        for n in (10, 30):
            w = World(engine, SCHEMA, store_id=f'{processor.__name__}{n}', paranoia='off',
                      processor=processor)
            if processor is OneEdge:
                object_by_object(w.proc)    # a block has read the pairs of every edge already
            with closing(w):
                w.run(*adds(*sees_f(*(f'p{i}' for i in range(n)))))
                for way in (adds, removes):
                    with _statements(engine) as seen:
                        w.run(*way(IN_F, E_IN_F))
                    got[processor.__name__, way.__name__, n] = len(seen)
    for way in ('adds', 'removes'):
        assert got['DeltaProcessor', way, 10] == got['DeltaProcessor', way, 30] <= 50, got
        assert got['OneEdge', way, 30] >= got['OneEdge', way, 10] + 20, got     # one read each


def test_many_people_who_go_are_looked_up_together(tmp_path):
    """The document leaves for good, and with it the last tuple of each of its people: one read
    for their nodes and one for the residues that name them, however many they are."""
    engine, got = engine_for(tmp_path), {}
    for n in (10, 30):
        w = World(engine, SCHEMA, store_id=f'n{n}', paranoia='off')
        with closing(w):
            ops = [bare(f'p{i}', 'viewer', 'org:o') for i in range(n)]
            w.run(*adds(IN_O, *ops))
            w.run(*removes(*ops[1:]))
            w.run(*adds(*ops[1:]))
            w.session.expunge_all()
            keys = w.proc._map_deltas_to_keys
            with _statements(engine) as seen:
                w.run(*removes(IN_O))
            got[n] = len(seen)
            rows = outbox_rows(w.session, w.store_id, 0)
            with _statements(engine) as seen, w.widx.idx._write_call():
                assert keys(rows)
            got['map', n] = len(seen)
    assert got[10] == got[30] <= 80 and got['map', 10] == got['map', 30] <= 20, got


def _writes(w, people, key, add=True):
    """The statements of one batch of edges, its own only."""
    w.widx.processor_writes = True
    try:
        with _statements(w.engine) as seen:
            assert w.widx._write_people(people, key[1], key[0], key[2], add)
    finally:
        w.widx.processor_writes = False
    return [n for sql, n in seen if sql.startswith(('SELECT', 'UPDATE', 'DELETE'))]


def test_every_recorder_of_every_dead_node_is_found(tmp_path, monkeypatch):
    """One id in a statement: the pieces give what the ids give one by one."""
    w = World(engine_for(tmp_path), SCHEMA)
    with closing(w):
        w.run(*adds(IN_F, E_IN_F, *sees_f('*'), *[bare(x, 'blocked', 'folder:f') for x in 'ab'],
                    bare('c', 'hidden', 'doc:d'), bare('*', 'viewer', 'folder:g'),
                    bare('c', 'blocked', 'folder:g')))
        ids = [n.id for n in _people(w, 'abc')]
        want = {k for i in ids for k in w.proc._keys_referencing(i)}
        only_c = {k for k in want if k not in w.proc._keys_referencing(*ids[:2])}
        assert ('folder', 'viewer', 'g') in only_c and ('folder', 'viewer', 'f') in want - only_c
        for limit in (900, 1):
            monkeypatch.setattr(core, 'IDS_PER_STATEMENT', limit)
            got = w.proc._keys_referencing(*ids)
            assert set(got) == want and len(got) == len(want)


def test_no_statement_takes_more_ids_than_the_limit(tmp_path, monkeypatch):
    """The limit at 12 and pieces of at most 40 closure rows: the same end, in small worlds."""
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 12)
    crowd = [f'p{i:02}' for i in range(20)]
    grid = [('...', 'user', p, r, 'doc', d) for p in (*crowd, 'ghost', '*')
            for r in ('viewer', 'shared') for d in ('d', 's0', 's14')]
    engine = engine_for(tmp_path)
    block = bare('*', 'blocked', 'folder:f')
    for tag, rows in (('wide', 10**6), ('narrow', 40)):
        monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', rows)
        new, old = _twins(engine, tag=tag)
        pieces, change = [], overlay.Overlay.change_direct

        def spy(self, *a, pieces=pieces, change=change):
            change(self, *a)
            pieces.append(len(self.changed))
        monkeypatch.setattr(overlay.Overlay, 'change_direct', spy)
        with closing(new), closing(old):
            assert _step(new, old, adds(IN_F, *_shared(15), *sees_f(*crowd), block), grid) == (None, 'ok')
            assert _step(new, old, removes(block), grid) == (None, 'ok')
            assert _step(new, old, adds(block), grid) == (None, 'ok')
            new.run(*adds(('viewer', 'folder', 'h', 'shared', 'doc', 's1')))
            for add in (True, False):
                sent = _writes(new, _people(new, crowd), ('folder', 'viewer', 'h'), add)
                assert 12 <= max(sent) <= 12 + 6, sent
            assert 20 < max(pieces) <= rows, max(pieces)
            monkeypatch.setattr(overlay.Overlay, 'change_direct', change)
            new.session.rollback()


def test_the_shipped_limits_fit_the_oldest_sqlite(tmp_path):
    """The REAL limits, 1,000 people on an empty object and 2 on one that reaches 1,000 others:
    no statement passes 999 parameters, SQLite's limit before 3.32."""
    w = World(engine_for(tmp_path), SCHEMA, paranoia='off')
    with closing(w):
        def nodes(pred, t, n):
            made = [Node(store_id=w.store_id, predicate=pred, type=t, name=f'{pred}{i}'.replace('.', ''),
                         wildcard='', implicit=False) for i in range(n)]
            w.session.add_all(made)
            w.session.flush()
            return made
        people, docs = nodes('...', 'user', 1000), nodes('shared.0', 'doc', 1000)
        f = w.widx.idx.node('viewer', 'folder', 'f', create_if_missing=True, implicit=False)
        w.session.add_all([Edge(store_id=w.store_id, subject_id=f.id, object_id=d.id,
                                direct_edge_count=1, indirect_edge_count=1) for d in docs])
        w.session.flush()
        for some, name, rows in ((people, 'empty', 1000), (people[:2], 'f', 3002)):
            for add in (True, False, True):
                sent = _writes(w, some, ('folder', 'viewer', name), add)
                assert max(sent) <= 999, max(sent)
                # a list of ids there, one array on a server
                assert max(sent) >= (450 if w.engine.dialect.name == 'sqlite' else 1), max(sent)
            users = set(w.session.exec(select(Node.id).where(Node.type == 'user')).all())
            assert sum(p.subject_id in users
                       for p in stored_pairs(w.session, w.store_id)) == rows
        w.session.rollback()
