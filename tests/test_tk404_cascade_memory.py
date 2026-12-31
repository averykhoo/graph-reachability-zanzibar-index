"""The cascade hears what changed from memory (``graphindex/unheard.py``), and nothing of it is stored.

A change it never hears is a stale ALLOW under ``but not``, so every test here ends at the
oracle's answers or at the pairs the index stores.
"""
from __future__ import annotations

import tracemalloc

import pytest
from sqlalchemy import event
from sqlmodel import Session

from tests import cascade_world as cw
from tests import test_tk349_ordered_solve as worlds
from tests.changes import SEEN
from tests.cascade_world import World, bare
from tests.oracle import Oracle, OracleTuple
from tests.test_bulk_build import _seed_source
from tests.test_tk357_cut_cascade import SPARE, Cut, _by_line
from tests.test_tk383_change_chunks import _history
from zanzibar import CascadeNotRun
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import IndexStore, ReachabilityIndex, overlay, unheard
from zanzibar.graphindex.pairstore import stored_pairs
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import build_index

pytestmark = pytest.mark.usefixtures('changes')

SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type page
  relations
    define no: [user]
    define g: [group#member, user]
    define view: g but not no
    define final: view but not no
'''
A_SEES_P = [('add', bare('a', 'member', 'group:g')),
            ('add', ('member', 'group', 'g', 'g', 'page', 'p')),
            ('add', ('member', 'group', 'g', 'g', 'page', 'q'))]
BAN_A = ('add', bare('a', 'no', 'page:p'))


def _write(w, *ops):
    """The raw writes of ``World.run``, a write call each, without the cascade and the commit."""
    for op, raw in ops:
        sp = Ellipsis if raw[0] == '...' else raw[0]
        fn = w.widx.add_tuple if op == 'add' else w.widx.remove_tuple
        for d in w.rs.apply(RelationalTriple(
                Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)):
            fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
               d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
        (w.stored.add if op == 'add' else w.stored.discard)(raw)


def _wrong(w):
    """``(relation, user, page)`` where the index and the oracle disagree."""
    oracle = Oracle(w.schema, [OracleTuple(*t) for t in w.stored])
    asked = [('...', 'user', u, r, 'page', p) for u in ('a', 'b', 'zed')
             for r in ('view', 'final') for p in ('p', 'q', 'new', 'gone')]
    got = [q for q in asked if w.widx.check(*q) != oracle.check(*q)]
    w.session.rollback()
    return got


@pytest.fixture
def world(tmp_path):
    engine, made = cw.engine_for(tmp_path), []         # once: the server is wiped by it

    def make(schema=SCHEMA, **kw):
        kw.setdefault('paranoia', 'off')
        w = World(engine, schema, store_id=f'w{len(made)}', **kw)
        made.append(w)
        return w
    yield make
    for w in made:
        w.close()


def _ready(world, *ops, **kw):
    w = world(**kw)
    w.run(*(ops or A_SEES_P))
    assert w.widx.check('...', 'user', 'a', 'view', 'page', 'p')
    w.session.rollback()
    return w


def _commit_and_judge(w):
    w.session.commit()
    assert _wrong(w) == []
    w.proc.audit_fixpoint()
    w.session.rollback()


# --------------------------------------------------------------------------- #
# What is heard is what was fed, and adds up to what is stored
# --------------------------------------------------------------------------- #

class _Both:
    """The accounts of each transaction of one store: what the cascades heard (with what still
    waits at the commit), what was fed to the memory, and the pairs the index stores."""

    def __init__(self, mp, session, store_id):
        self.session, self.store_id = session, store_id
        self.heard: set = set()
        self.judged = 0
        self.start = SEEN.mark()
        self.pairs = self.stored()
        session.rollback()
        real = overlay.Overlay.hear

        def hear(m):
            chunks = real(m)

            def read():
                for chunk in chunks:
                    if m.store_id == store_id:
                        self.heard.update(chunk)
                    yield chunk
            return read()
        mp.setattr(overlay.Overlay, 'hear', hear)
        event.listen(session, 'before_commit', self.judge)

    def stored(self):
        return {(p.subject_id, p.object_id)
                for p in stored_pairs(self.session, self.store_id)}

    def judge(self, session):
        made = SEEN.of(self.store_id, self.start)
        fed = {(c.subject_node_id, c.subject_predicate, c.subject_type, c.subject_name,
                c.object_predicate, c.object_type, c.object_name) for c in made}
        heard = self.heard | set(unheard.waiting(session, self.store_id))
        assert {tuple(h) for h in heard} == fed, (
            'heard and not fed', sorted({tuple(h) for h in heard} - fed)[:3],
            'fed and not heard', sorted(fed - {tuple(h) for h in heard})[:3])
        for c in made:                                  # they add up to the stored pairs, strictly
            pair = (c.subject_node_id, c.object_node_id)
            assert (pair in self.pairs) is (c.action == 'REMOVED'), c
            self.pairs ^= {pair}
        assert self.pairs == self.stored(), 'the changes do not add up to what is stored'
        self.judged += bool(made)
        self.forget()

    def forget(self):
        self.heard = set()
        self.start = SEEN.mark()


SHAPES = {'view': worlds.VIEW, 'gated': worlds.GATED, 'mixed': worlds.MIXED, 'nest': worlds.NEST}
PAGES, USERS = [f'p{i}' for i in range(5)], [f'u{i}' for i in range(3)]


@pytest.mark.parametrize('bound', [1, 10 ** 9], ids=['send-each', 'send-once'])
@pytest.mark.parametrize('chunk', [1, 10 ** 9], ids=['chunk-1', 'chunk-all'])
@pytest.mark.parametrize('name', SHAPES)
def test_what_is_heard_is_what_changed(world, monkeypatch, name, chunk, bound):
    """Histories with adds, removals and moves, one to three of them a transaction: at every
    commit the pairs the cascade heard are those fed to its memory, and the fed changes,
    replayed over the pairs stored before, give the pairs stored now.

    SABOTAGE, RUN 2026-12-30, each in a copy of the tree. ``send`` feeds nothing: all 16 cases,
    ``('heard and not written', [], 'fed and not heard', [(1, '...', 'page', 'p0', 'parent',
    'page', ...)])``. The last chunk that is not full is not yielded: the four chunk-all cases
    with send-once, the same message.
    """
    monkeypatch.setattr(overlay, 'CHANGES_AT_A_TIME', chunk)
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
    w = world(SHAPES[name])
    with monkeypatch.context() as mp:
        both = _Both(mp, w.session, w.store_id)
        batch: list = []
        for i, (op, raw, _have) in enumerate(_history(SHAPES[name], 3, steps=30)):
            batch.append((op, raw))
            if len(batch) > i % 3:
                try:
                    w.run(*batch)
                except Exception as exc:        # a refusal (a cycle): rolled back, both accounts
                    assert not isinstance(exc, AssertionError), exc
                    both.forget()
                batch = []
        assert both.judged >= 8, both.judged


# --------------------------------------------------------------------------- #
# Savepoints
# --------------------------------------------------------------------------- #

def test_a_cascade_rolled_back_by_a_savepoint_hears_again(world):
    """SABOTAGE, RUN 2026-12-30: no merge back after the rollback, ``assert [('...', 'use... 'page',
    'p')] == []`` (a stale ALLOW), here and in the two tests below; ``hear`` not feeding what has
    not been sent, ``assert [('...', 'use... 'page', 'q')] == []``.
    """
    w = _ready(world)
    _write(w, BAN_A)
    sp = w.session.begin_nested()
    w.proc.run_cascade()
    assert not w.widx.check('...', 'user', 'a', 'view', 'page', 'p')
    sp.rollback()
    w.proc.run_cascade()
    _commit_and_judge(w)


def test_a_cascade_in_a_released_savepoint_of_a_rolled_back_one_hears_again(world):
    w = _ready(world)
    _write(w, BAN_A)
    outer = w.session.begin_nested()
    inner = w.session.begin_nested()
    w.proc.run_cascade()
    inner.commit()
    outer.rollback()
    w.proc.run_cascade()
    _commit_and_judge(w)


def test_two_cascades_of_savepoints_both_rolled_back(world):
    w = _ready(world)
    _write(w, BAN_A)
    for extra in (('add', bare('a', 'no', 'page:q')), ('add', bare('b', 'g', 'page:q'))):
        sp = w.session.begin_nested()
        w.proc.run_cascade()
        sp.rollback()
        _write(w, extra)
    w.proc.run_cascade()
    _commit_and_judge(w)


def _with_b(world):
    return _ready(world, *A_SEES_P, ('add', bare('b', 'member', 'group:g')))


def test_what_is_given_back_joins_what_was_written_since(world):
    """One object's changes are taken out in a savepoint; after its rollback another subject
    of the same object is written. Both have to be heard.

    SABOTAGE, RUN 2026-12-30: given back by assignment, or only where nothing came since:
    ``assert [('...', 'use... 'page', 'p')] == []``, a stale ALLOW for ``b`` in the
    first case and for ``a`` in the second.
    """
    w = _with_b(world)
    _write(w, BAN_A)
    sp = w.session.begin_nested()
    w.proc.run_cascade()
    sp.rollback()
    _write(w, ('add', bare('b', 'no', 'page:p')))
    w.proc.run_cascade()
    _commit_and_judge(w)


def test_a_rollback_gives_back_only_its_own_and_keeps_the_outer_ones(world):
    """Two nested savepoints, a cascade in each, the inner rolled back first: what the outer
    one holds is still there for its own rollback.

    SABOTAGE, RUN 2026-12-30: entries of savepoints still active dropped,
    ``assert [('...', 'use... 'page', 'p')] == []``.
    """
    w = _with_b(world)
    _write(w, BAN_A)
    outer = w.session.begin_nested()
    w.proc.run_cascade()
    inner = w.session.begin_nested()
    _write(w, ('add', bare('b', 'no', 'page:q')))
    w.proc.run_cascade()
    inner.rollback()
    w.stored.discard(bare('b', 'no', 'page:q'))
    w.proc.run_cascade()
    outer.rollback()
    w.proc.run_cascade()
    _commit_and_judge(w)


def test_a_write_cut_at_every_line_of_unheard_loses_nothing(world):
    """A write in a savepoint raises inside ``unheard`` and the savepoint is rolled back. What
    is written next must be heard as itself: the sets outlive the savepoint.

    SABOTAGE, RUN 2026-12-30: ``add`` registering a subject's number before appending it,
    ``AssertionError: 19`` (the cut line), ``assert [('...', 'use... 'page', 'p')] == []``.
    """
    at = 0
    while True:
        at += 1
        w = _with_b(world)
        sp = w.session.begin_nested()
        try:
            cut = _by_line(lambda w=w: _write(w, ('add', bare('b', 'no', 'page:q'))), at,
                           ('/graphindex/unheard.py',))
        except Cut:
            cut = True
        sp.rollback()
        w.stored.discard(bare('b', 'no', 'page:q'))
        _write(w, BAN_A, ('add', bare('b', 'no', 'page:p')))
        w.proc.run_cascade()
        w.session.commit()
        assert _wrong(w) == [], at
        if not cut:
            break
    assert at > 10, at


def test_a_released_savepoint_is_not_heard_again(world):
    """What a cascade took out in a released savepoint is done with: a later cascade of the
    same transaction has nothing to do.

    SABOTAGE, RUN 2026-12-30: no ``after_commit`` listener, ``assert not [Heard(subject_node_id=1, ...
    subject_name='a', object_predicate='no', ...), ...]``.
    """
    w = _ready(world)
    _write(w, BAN_A)
    with w.session.begin_nested():
        w.proc.run_cascade()
    assert not list(unheard.waiting(w.session, w.store_id))
    assert not w.session.info.get(unheard._KEPT)
    _commit_and_judge(w)


def test_a_build_one_tuple_at_a_time_keeps_no_changes(tmp_path):
    """``build_index(bulk=False)`` derives with ``backfill``; no cascade would drain what it
    wrote. The index it hands back keeps changes again.

    SABOTAGE, RUN 2026-12-30: the changes kept during the build, ``AssertionError: 14``, ``assert [Heard(...), ...] ==
    []``.
    """
    w_raws = [raw for _, raw in A_SEES_P] + [BAN_A[1]]
    with Session(cw.engine_for(tmp_path)) as s:
        _seed_source(s, 'src', SCHEMA, frozenset(), w_raws)
        waiting: list = []
        event.listen(s, 'before_commit',
                     lambda session: waiting.extend(unheard.waiting(session, 'src')))
        report = build_index(s, 'src', bulk=False)
        assert waiting == [], len(waiting)
        assert report.widx.idx.cascade_hears is True
        assert not report.widx.check('...', 'user', 'a', 'view', 'page', 'p')
        assert report.widx.check('...', 'user', 'a', 'view', 'page', 'q')


def test_writes_rolled_back_by_a_savepoint_leave_the_others_heard(world):
    """The node ids a rolled back savepoint used are given out again on SQLite: the changes
    are kept under names, so what was written after under the same ids is heard as itself.

    SABOTAGE, RUN 2026-12-30: objects keyed by node id, ``assert [('...', 'use... 'page', 'p')]
    == []``.
    """
    w = _ready(world)
    before = set(w.stored)
    sp = w.session.begin_nested()
    _write(w, ('add', bare('a', 'no', 'page:gone')))
    lost = w.widx.idx.node('no', 'page', 'gone', create_if_missing=False).id
    sp.rollback()
    w.stored = before
    _write(w, BAN_A)
    taken = w.widx.idx.node('no', 'page', 'p', create_if_missing=False).id
    if w.engine.dialect.name == 'sqlite':
        assert taken == lost, (taken, lost)          # else this test says nothing
    w.proc.run_cascade()
    _commit_and_judge(w)


# --------------------------------------------------------------------------- #
# A cascade that raises
# --------------------------------------------------------------------------- #

def _raise_once(mp, w, method, at=1):
    real, calls = getattr(w.proc, method), [0]

    def fail(*a, **kw):
        calls[0] += 1
        if calls[0] == at:
            raise RuntimeError('busy')
        return real(*a, **kw)
    mp.setattr(w.proc, method, fail)


@pytest.mark.parametrize('method', ['_map_deltas_to_keys', '_evaluate_stratum'])
def test_a_cascade_that_raised_cannot_be_run_again(world, monkeypatch, method):
    """It took the changes and derived nothing: a second run would hear nothing and pay the
    debt. Only the rollback is left; the write made again is right.

    SABOTAGE, RUN 2026-12-30: ``_refused_if_cut`` not counting a drain, ``Failed: DID NOT RAISE
    InterruptedWrite`` at both places.
    """
    w = _ready(world)
    _write(w, BAN_A)
    with monkeypatch.context() as mp:
        _raise_once(mp, w, method)
        with pytest.raises(RuntimeError, match='busy'):
            w.proc.run_cascade()
    with pytest.raises(InterruptedWrite):
        w.proc.run_cascade()
    with pytest.raises((InterruptedWrite, CascadeNotRun)):     # still owed, and cut
        w.session.commit()
    w.session.rollback()
    w.stored.discard(BAN_A[1])
    w.run(BAN_A)
    assert _wrong(w) == []


@pytest.mark.parametrize('method', ['_map_deltas_to_keys', '_evaluate_stratum'])
def test_a_cascade_that_raised_in_a_savepoint_hears_again(world, monkeypatch, method):
    w = _ready(world)
    _write(w, BAN_A)
    sp = w.session.begin_nested()
    with monkeypatch.context() as mp:
        _raise_once(mp, w, method, at=1)
        with pytest.raises(RuntimeError, match='busy'):
            w.proc.run_cascade()
    sp.rollback()
    w.proc.run_cascade()
    _commit_and_judge(w)


# --------------------------------------------------------------------------- #
# Several write calls, stores, transactions
# --------------------------------------------------------------------------- #

def test_write_calls_one_after_another_then_one_cascade(world):
    """A grant, a ban, and a user who comes and goes (his node is deleted before the cascade),
    each a write call of its own."""
    w = _ready(world)
    _write(w, ('add', bare('b', 'g', 'page:q')), BAN_A,
           ('add', bare('zed', 'g', 'page:new')), ('remove', bare('zed', 'g', 'page:new')))
    w.proc.run_cascade()
    _commit_and_judge(w)


def test_two_stores_in_one_session(world):
    first = _ready(world)
    second = _second(world, first)
    first.session.commit()
    for w in (first, second):
        _write(w, BAN_A)
    second.proc.run_cascade()
    first.proc.run_cascade()
    first.session.commit()
    assert _wrong(first) == [] and _wrong(second) == []


def test_a_cascade_cut_in_a_released_savepoint_is_refused_or_right(world):
    """The savepoint is released, not rolled back, so nothing is given back: a cut after the
    changes were taken has to be refused, although no row was changed yet.

    SABOTAGE, RUN 2026-12-30: ``drain`` counting itself only outside a savepoint,
    ``AssertionError: 13`` (the cut line), ``assert [('...', 'use... 'page', 'p')] == []``.
    """
    ended = {'right': 0, 'refused': 0}
    at = 0
    while True:
        at += 1
        w = _ready(world)
        _write(w, BAN_A)
        sp = w.session.begin_nested()
        cut = _by_line(w.proc.run_cascade, at, ('/graphindex/unheard.py',), SPARE)
        try:
            sp.commit()
            w.proc.run_cascade()
            w.session.commit()
        except (InterruptedWrite, CascadeNotRun):
            w.session.rollback()
            w.stored.discard(BAN_A[1])
            ended['refused'] += 1
        else:
            ended['right'] += 1
        assert _wrong(w) == [], at
        if not cut:
            break
    assert ended['refused'] > 5 and ended['right'] > 0, ended


def test_a_release_moves_only_its_own_savepoints_entries(world):
    """A set taken out in a savepoint that was rolled back waits for the next drain. A sibling
    released before then must not move it to the outer savepoint, whose release would drop it.

    SABOTAGE, RUN 2026-12-30: ``_after_commit`` moving every entry,
    ``assert [('...', 'use... 'page', 'p')] == []``, a stale ALLOW.
    """
    w = _ready(world)
    _write(w, BAN_A)
    outer = w.session.begin_nested()
    inner = w.session.begin_nested()
    w.proc.run_cascade()
    inner.rollback()
    w.session.begin_nested().commit()
    w.proc.run_cascade()
    outer.commit()
    _commit_and_judge(w)


def _second(world, first):
    """Another store on ``first``'s session, with the same tuples, derived and not committed."""
    second = world()
    second.session = first.session
    second.widx = type(first.widx)(ReachabilityIndex(first.session, second.store_id),
                                   second.rs.schema_info)
    second.proc = DeltaProcessor(second.widx, second.rs.compiled)
    _write(second, *A_SEES_P)
    second.proc.run_cascade()
    return second


def test_two_stores_both_cascaded_in_a_rolled_back_savepoint(world):
    """Both stores get their own changes back.

    SABOTAGE, RUN 2026-12-30: only the first store's entries given back,
    ``assert [('...', 'use... 'page', 'p')] == []`` for the second store.
    """
    first = _ready(world)
    second = _second(world, first)
    first.session.commit()
    both = (first, second)
    for w in both:
        _write(w, BAN_A)
    sp = first.session.begin_nested()
    for w in both:
        w.proc.run_cascade()
    sp.rollback()
    for w in both:
        w.proc.run_cascade()
    first.session.commit()
    assert _wrong(first) == [] and _wrong(second) == []


@pytest.mark.parametrize('end', ['commit', 'rollback', 'close'])
def test_nothing_is_kept_past_the_transaction(world, end):
    """SABOTAGE, RUN 2026-12-30: the root's end keeps the sets, all three:
    ``assert not [Heard(subject_node_id=14, ... subject_name='a', ...)]``.
    """
    w = _ready(world)
    w.session.add(IndexStore(id='bare'))
    w.session.commit()
    _write(w, BAN_A)
    sp = w.session.begin_nested()
    w.proc.run_cascade()
    sp.rollback()
    assert list(unheard.waiting(w.session, w.store_id))
    w.proc.run_cascade()
    # a store no cascade is owed for, so its change is still unheard at a commit
    ReachabilityIndex(w.session, 'bare').add_edge('...', 'user', 'a', 'g', 'page', 'p')
    assert list(unheard.waiting(w.session, 'bare'))
    getattr(w.session, end)()
    assert not list(unheard.waiting(w.session, w.store_id))
    assert not list(unheard.waiting(w.session, 'bare'))
    assert unheard._KEPT not in w.session.info
    if end != 'commit':
        w.stored.discard(BAN_A[1])
    w.run(('add', bare('b', 'g', 'page:q')))        # the session is used again
    assert _wrong(w) == []


def test_only_a_store_with_derived_relations_keeps_changes(world):
    """A plain schema has no cascade to hear anything; a bare index knows no schema.

    SABOTAGE, RUN 2026-12-30: a bare index not heard, ``assert [] == ['a']``; the facade never
    saying "no cascade", ``assert not [Heard(subject_node_id=1, ... 'page', object_name='p')]``.
    """
    plain = world('model\n  schema 1.1\ntype user\ntype page\n  relations\n'
                  '    define g: [user]\n')
    _write(plain, ('add', bare('a', 'g', 'page:p')))
    assert not list(unheard.waiting(plain.session, plain.store_id))
    plain.session.rollback()

    # a bare index knows no schema, and is heard
    s = plain.session
    s.add(IndexStore(id='bare'))
    s.commit()
    ReachabilityIndex(s, 'bare').add_edge('...', 'user', 'a', 'g', 'page', 'p')
    assert [h.subject_name for h in unheard.waiting(s, 'bare')] == ['a']
    s.rollback()


# --------------------------------------------------------------------------- #
# The memory of a wide write
# --------------------------------------------------------------------------- #

def test_a_wide_block_is_held_small_and_once(world, monkeypatch):
    """20 people join a group that 500 pages are granted to: 10,000 pairs and more. Held as one
    bitmap of subjects for each object; no second copy at the root; given back as it is read.

    SABOTAGE, RUN 2026-12-30: the drained sets kept at the root too, ``AssertionError: 1001``
    objects still held.
    """
    w = world()
    w.run(*[('add', ('member', 'group', 'g', 'g', 'page', f'p{i}')) for i in range(500)])
    held: dict = {}
    real = unheard.drain

    def drain(session, store_id, size):
        have = session.info[unheard._SETS][store_id]
        if 'pairs' not in held and have.objects:
            tracemalloc.start()
            before = tracemalloc.get_traced_memory()[0]
            copy = {tuple(k): type(v)(v) for k, v in have.objects.items()}
            held['bytes'] = tracemalloc.get_traced_memory()[0] - before
            tracemalloc.stop()
            del copy
            held['pairs'] = sum(len(v) for v in have.objects.values())
            held['dict'] = have.objects
        return real(session, store_id, size)
    monkeypatch.setattr(unheard, 'drain', drain)
    with w.widx.idx._write_call():
        _write(w, *[('add', bare(f'u{i}', 'member', 'group:g')) for i in range(20)])
        w.proc.run_cascade()
    assert held['pairs'] >= 10_000, held['pairs']
    assert held['bytes'] < 16 * held['pairs'], held['bytes'] / held['pairs']
    assert not held['dict'], len(held['dict'])              # emptied as it was read
    assert unheard._KEPT not in w.session.info
    w.session.commit()
