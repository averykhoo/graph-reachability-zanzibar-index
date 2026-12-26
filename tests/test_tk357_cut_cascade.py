"""TK-357: after an exception part way, a commit is refused or what it stores is right.

Running a ``DeltaProcessor`` call or ``advance_index`` again does not finish the work of one that
raised part way, so a commit after that would keep a revoked permission. Evidence and the routes:
docs/tk357-cut-cascade-2026-12-26.md. The guard is ``src/zanzibar/_interrupt.py``. With
``ZANZIBAR_TEST_DSN`` set the module runs on that server.

Sabotage (``docs/sabotage-procedure.md``), 2026-12-26, SQLite: each mutant applied to a copy of
the tree (anchor asserted to match exactly once), this module run; unmutated, all 29 pass. First
failing line:

  S0  ``src/`` without the fix -> ``20 failed``: ``committed a wrong index, cut at line 296``,
      ``assert {'lower': True, 'e': False, 'z': True} == {'lower': True, 'e': True, 'z': False}``.
  S1  the processor never refuses -> ``12 failed``: ``DID NOT RAISE any of (InterruptedWrite,
      CascadeNotRun)``.
  S2  taken bumps not counted as a change -> ``1 failed``: ``committed a wrong index, cut at
      line 81``.
  S3  written answers not counted -> ``3 failed``: ``committed a wrong index, cut at line 197``.
  S4  emptied keys not counted -> ``1 failed``: ``DID NOT RAISE InterruptedWrite``.
  S5  ``run_cascade`` unguarded -> ``3 failed``: ``RuntimeError: stale`` (the second call ran).
  S6 / S7 / S8  ``reconcile`` / ``reconcile_subjects`` / ``backfill`` unguarded -> ``1 failed``
      each: ``committed a wrong index``, cut at line 193 / 181 / 273.
  S9  ``advance_index`` never refuses -> ``2 failed``: ``Node missing: predicate='exempt'``.
  S10 a refused edge refuses nothing -> ``1 failed``: ``DID NOT RAISE InterruptedWrite``.
  S11 refused although nothing changed -> ``6 failed``: ``InterruptedWrite:
      DeltaProcessor.reconcile did not finish``.

The line numbers count the distinct lines the cut call reaches, and move with ``processor.py``.
"""
import os
import sys
import warnings
from collections import Counter

import pytest
from sqlalchemy import event
from sqlmodel import Session

import zanzibar._interrupt
import zanzibar.graphindex.wildcard
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar import (AdmissionRejected, CascadeNotRun, ClosureFanoutExceeded,
                      InterruptedWrite)
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
from zanzibar.store import Store, TupleSource, advance_index, ensure_cursor, save_schema

# ``lower`` changes its residue only, so ``e`` and ``z`` hear of it through memory alone.
DSL = '''model
  schema 1.1
type user
type group
  relations
    define member: [doc#e]
type doc
  relations
    define exempt: [user]
    define lower: [user:*] but not exempt
    define direct: [user]
    define e: direct and lower
    define z: direct but not lower
'''
# ``DSL`` with ``e`` and ``z`` swapped: there, GRANTING ``exempt`` is what a cap refuses.
ADDING = DSL.replace('direct and lower', 'direct but not lower').replace(
    'z: direct but not lower', 'z: direct and lower')
# No boolean: nothing owes a cascade, so only the refusal keeps a half batch from a commit.
UNION = '''model
  schema 1.1
type user
type group
  relations
    define member: [user]
type doc
  relations
    define direct: [user, group#member]
'''
# One ``editor`` tuple is three leaf edges, the last under ``but not``; the second has a fan-out.
FANNED = '''model
  schema 1.1
type user
type group
  relations
    define member: [doc#viewer]
type doc
  relations
    define editor: [user]
    define viewer: [user] or editor
    define can: [user] but not viewer
'''
# Its ``viewer`` edge closes a cycle, its ``editor`` edge does not.
LOOPED = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, doc#viewer]
type doc
  relations
    define editor: [group#member]
    define viewer: [group#member] or editor
'''
ALICE, DOC = 'user:alice', 'doc:1'
BASE = [('user:*', 'lower', DOC), (ALICE, 'direct', DOC), (ALICE, 'exempt', DOC),
        *((f'{DOC}#e', 'member', f'group:{g}') for g in 'abc')]
EXEMPT = (ALICE, 'exempt', DOC)
RELATIONS = ('lower', 'e', 'z')


def _parts(tup):
    """``(predicate, type, name, relation, object_type, object_name)`` of one tuple."""
    user, relation, obj = tup
    user, _, predicate = user.partition('#')
    return (predicate or '...', *user.split(':'), relation, *obj.split(':'))


def _oracle(dsl, tuples, relations=RELATIONS):
    o = Oracle(dsl, [OracleTuple(*_parts(t)) for t in tuples])
    return {r: o.check('...', 'user', 'alice', r, 'doc', '1') for r in relations}


class World:
    """One database. A committed store per ``open``; cases then work on it."""

    def __init__(self, engine):
        self.engine, self.stores, self.sessions = engine, 0, []
        self.server = engine.dialect.name != 'sqlite'

    def session(self):
        self.sessions.append(Session(self.engine))
        return self.sessions[-1]

    def open(self, dsl=DSL, tuples=BASE, relations=RELATIONS):
        self.stores += 1
        self.store_id, self.dsl, self.relations = f's{self.stores}', dsl, relations
        self.rules = parse_openfga_schema(dsl)
        self.s = self.session()
        self.s.add(IndexStore(id=self.store_id))
        self.s.commit()
        self.fresh()
        wm = outbox_watermark(self.s, self.store_id)
        for tup in tuples:
            self.apply('add', tup)
        if self.pr:
            self.pr.run_cascade(wm)
        self.s.commit()
        return self

    def fresh(self, cap=0):
        """New index objects: what a cut call left in the old ones is not carried over."""
        self.wx = WildcardIndex(
            ReachabilityIndex(self.s, store_id=self.store_id, max_closure_fanout=cap),
            self.rules.schema_info)
        compiled = self.rules.compiled
        self.pr = DeltaProcessor(self.wx, compiled) if compiled and compiled.plans else None

    def edges(self, tup):
        """The leaf writes of one tuple."""
        sp, st, sn, relation, ot, on = _parts(tup)
        for d in self.rules.apply(RelationalTriple(Entity(st, sn), relation, Entity(ot, on),
                                                   ... if sp == '...' else sp)):
            yield ('...' if d.subject_predicate is ... else d.subject_predicate,
                   d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)

    def apply(self, op, tup):
        for edge in self.edges(tup):
            getattr(self.wx, f'{op}_tuple')(*edge)

    def answers(self):
        """What a commit stored, read by someone else."""
        with Session(self.engine) as s:
            wx = WildcardIndex(ReachabilityIndex(s, store_id=self.store_id),
                               self.rules.schema_info)
            return {r: wx.check('...', 'user', 'alice', r, 'doc', '1') for r in self.relations}

    def audit(self):
        with Session(self.engine) as s:
            wx = WildcardIndex(ReachabilityIndex(s, store_id=self.store_id),
                               self.rules.schema_info)
            DeltaProcessor(wx, self.rules.compiled).audit_fixpoint()
            s.rollback()


@pytest.fixture
def world(tmp_path):
    engine = shared_engine(tmp_path, 'tk357.db')
    if engine.dialect.name == 'sqlite':
        event.listen(engine, 'connect', lambda raw, _: raw.execute('PRAGMA synchronous=OFF'),
                     insert=True)
        engine.dispose()
    world = World(engine)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')                  # the fan-out and wildcard notices
        yield world
    for s in world.sessions:
        s.close()
    engine.dispose()


BEFORE = _oracle(DSL, BASE)
AFTER = _oracle(DSL, [t for t in BASE if t != EXEMPT])


def test_the_world():
    assert BEFORE == {'lower': False, 'e': False, 'z': True}
    assert AFTER == {'lower': True, 'e': True, 'z': False}


def _revoke(world, cap=2):
    """The revocation, its cascade still owed. A cap of 2 refuses the cascade part way."""
    world.fresh(cap)
    wm = outbox_watermark(world.s, world.store_id)
    world.apply('remove', EXEMPT)
    return wm


def _refused_cascade(world):
    world.open()
    wm = _revoke(world)
    with pytest.raises(ClosureFanoutExceeded):
        world.pr.run_cascade(wm)
    return wm


def _raise_cap(world):
    world.wx.idx.max_closure_fanout = 0


def _again(world, wm):
    world.pr.run_cascade(wm)


def _cap_raised(world, wm):
    _raise_cap(world)
    world.pr.run_cascade(wm)


def _new_processor(world, wm):
    _raise_cap(world)
    DeltaProcessor(world.wx, world.rules.compiled).run_cascade(wm)


def _backfill(world, wm):
    _raise_cap(world)
    world.pr.backfill()


def _grants_removed_first(world, wm):
    for g in 'abc':
        world.apply('remove', (f'{DOC}#e', 'member', f'group:{g}'))
    world.pr.run_cascade(wm)


def _nothing(world, wm):
    pass


@pytest.mark.parametrize('then', [_again, _cap_raised, _new_processor, _backfill,
                                  _grants_removed_first, _nothing])
def test_nothing_after_a_refused_cascade_is_committed(world, then):
    wm = _refused_cascade(world)
    with pytest.raises((InterruptedWrite, CascadeNotRun)):
        then(world, wm)
        world.s.commit()
    with pytest.raises((InterruptedWrite, CascadeNotRun)):
        world.s.commit()
    world.s.rollback()
    assert world.answers() == BEFORE
    wm = _revoke(world, cap=0)                                  # the way out: make it again
    world.pr.run_cascade(wm)
    world.s.commit()
    assert world.answers() == AFTER
    world.audit()


@pytest.mark.parametrize('taken', ['before the write', 'before the cascade'])
def test_a_savepoint_rollback_clears_the_refusal(world, taken):
    world.open()
    world.fresh(2)
    wm = outbox_watermark(world.s, world.store_id)
    savepoint = world.s.begin_nested() if taken == 'before the write' else None
    world.apply('remove', EXEMPT)
    savepoint = savepoint or world.s.begin_nested()
    with pytest.raises(ClosureFanoutExceeded):
        world.pr.run_cascade(wm)
    savepoint.rollback()
    _raise_cap(world)
    if taken == 'before the write':
        world.apply('remove', EXEMPT)
    world.pr.run_cascade(wm)
    world.s.commit()
    assert world.answers() == AFTER
    world.audit()


def test_a_refusal_by_the_fixpoint_tier_is_kept(world, monkeypatch):
    """The check after the cascade is inside the same guard."""
    world.open()
    wm = _revoke(world, cap=0)

    def stale():
        raise RuntimeError('stale')
    monkeypatch.setattr(world.pr, '_check_cascade_fixpoint', stale)
    with pytest.raises(RuntimeError, match='stale'):
        world.pr.run_cascade(wm)
    with pytest.raises(InterruptedWrite):
        world.pr.run_cascade(wm)


# A tainted relation that reads itself: the cascade empties its keys before it solves them.
RECURSIVE = '''model
  schema 1.1
type user
type doc
  relations
    define parent: [doc]
    define banned: [user]
    define viewer: ([user] or viewer from parent) but not banned
'''


def test_a_refusal_after_a_recursive_relation_was_emptied_is_kept(world, monkeypatch):
    world.open(RECURSIVE, [(ALICE, 'viewer', 'doc:0'), ('doc:0', 'parent', DOC),
                           (DOC, 'parent', 'doc:0')], ('viewer',))
    wm = outbox_watermark(world.s, world.store_id)
    world.apply('add', (ALICE, 'banned', 'doc:0'))

    emptied = []
    clear, record = world.pr._clear_derived_key, world.pr._record_answers

    def busy(*args):
        if emptied:
            raise RuntimeError('busy')                  # after the emptying, before any answer
        return record(*args)
    monkeypatch.setattr(world.pr, '_clear_derived_key',
                        lambda key: emptied.append(key) or clear(key))
    monkeypatch.setattr(world.pr, '_record_answers', busy)
    with pytest.raises(RuntimeError, match='busy'):
        world.pr.run_cascade(wm)
    monkeypatch.undo()
    with pytest.raises(InterruptedWrite):
        world.pr.run_cascade(wm)


def test_what_changed_nothing_is_not_refused(world, monkeypatch):
    """A bad argument, and a cascade that raised before it wrote or took anything."""
    world.open()
    with pytest.raises(KeyError):
        world.pr.reconcile('doc', 'nothing', '1')
    world.s.commit()
    wm = _revoke(world, cap=0)
    def busy(rows):
        raise RuntimeError('busy')
    with monkeypatch.context() as patch, pytest.raises(RuntimeError, match='busy'):
        patch.setattr(world.pr, '_map_deltas_to_keys', busy)
        world.pr.run_cascade(wm)
    with pytest.raises(CascadeNotRun):                  # still owed, and can still be run
        world.s.commit()
    world.pr.run_cascade(wm)
    world.s.commit()
    assert world.answers() == AFTER


# --------------------------------------------------------------------------- #
# an exception at every step
# --------------------------------------------------------------------------- #

class Cut(Exception):
    pass


def _by_line(fn, at, files):
    """Run ``fn``, raising ``Cut`` at the ``at``-th distinct line of ``files`` it reaches.
    False when it has fewer lines."""
    seen = set()

    def trace(frame, what, _arg):
        if not frame.f_code.co_filename.endswith(files):
            return None
        if what == 'line':
            where = frame.f_code.co_filename, frame.f_lineno
            if where not in seen:
                seen.add(where)
                if len(seen) == at:
                    raise Cut(where)
        return trace
    old = sys.gettrace()
    sys.settrace(trace)
    try:
        fn()
        return False
    except Cut:
        return True
    finally:
        sys.settrace(old)


PROCESSOR = ('/graphindex/processor.py',)
#: On SQLite the cascade is cut at every line and the direct calls at every fourth; on a server, where
#: only the engine differs, at every eighth. With this set, at every line everywhere.
FULL = os.environ.get('ZANZIBAR_TK357_FULL') == '1'
LOWER = ('doc', 'lower', '1')
#: the call that is cut, after the revocation and before "run the cascade and commit"
CUT_CALLS = {
    'run_cascade': lambda world, wm: world.pr.run_cascade(wm),
    'reconcile': lambda world, wm: world.pr.reconcile(*LOWER),
    'reconcile_subjects': lambda world, wm: world.pr.reconcile_subjects(
        *LOWER, [('...', 'user', 'alice')]),
    'backfill': lambda world, wm: world.pr.backfill(),
}


def _restore(world):
    world.fresh()
    wm = outbox_watermark(world.s, world.store_id)
    world.apply('add', EXEMPT)
    world.pr.run_cascade(wm)
    world.s.commit()


#: what runs before the cut call and is not cut. A ``reconcile`` of its own leaves ``lower``'s
#: dependents in the processor, and the cascade is then the one that takes them out.
BEFORE_THE_CUT = {'run_cascade after a reconcile': lambda world: world.pr.reconcile(*LOWER)}
CUT_CALLS['run_cascade after a reconcile'] = CUT_CALLS['run_cascade']


@pytest.mark.parametrize('call', CUT_CALLS)
def test_cut_at_every_line_then_cascade_and_commit(world, call):
    world.open(tuples=BASE[:3])                         # no cap here, so nothing to fill one
    ended: Counter = Counter()
    step = 1 if FULL else 8 if world.server else 1 if call == 'run_cascade' else 4
    at = 1 - step
    while True:
        at += step
        wm = _revoke(world, cap=0)
        BEFORE_THE_CUT.get(call, lambda world: None)(world)
        if not _by_line(lambda: CUT_CALLS[call](world, wm), at, PROCESSOR):
            world.s.rollback()
            break
        if not call.startswith('run_cascade'):
            # What the cut call meant to tell the next cascade lives in its processor only.
            world.pr = DeltaProcessor(world.wx, world.rules.compiled)
        try:
            world.pr.run_cascade(wm)
            world.s.commit()
        except InterruptedWrite:
            world.s.rollback()
            assert world.answers() == BEFORE, at
            ended['refused'] += 1
            continue
        assert world.answers() == AFTER, f'committed a wrong index, cut at line {at}'
        ended['right'] += 1
        _restore(world)
    # both happen: before the first write a cut costs nothing, after it a rollback
    assert ended['refused'] > 40 // step and ended['right'] > 4 // step, ended
    world.audit()                                       # after all those rounds


# --------------------------------------------------------------------------- #
# advance_index, driven by hand
# --------------------------------------------------------------------------- #

class Applied:
    """``TupleSource`` and ``advance_index`` on one session, committed by hand."""

    def __init__(self, world, dsl, tuples, relations=RELATIONS):
        world.stores += 1
        self.world, self.store_id, self.relations = world, f's{world.stores}', relations
        self.rules = parse_openfga_schema(dsl)
        world.store_id, world.rules, world.relations = self.store_id, self.rules, relations
        self.s = world.s = world.session()
        self.s.add(IndexStore(id=self.store_id))
        self.s.commit()
        save_schema(self.s, self.store_id, dsl)
        self.s.commit()
        self.source = TupleSource(self.s, self.store_id)
        self.cursor = ensure_cursor(self.s, self.store_id, self.store_id)
        self.log('add', *tuples)
        self.advance()
        self.s.commit()

    def log(self, op, *tuples):
        for tup in tuples:
            getattr(self.source, op)(*_parts(tup))
        self.s.commit()

    def advance(self, cap=0):
        self.world.fresh(cap)
        return advance_index(self.s, self.cursor, self.world.wx, self.rules, self.world.pr)


def test_advance_index_again_without_a_rollback_is_refused(world):
    """A refused ADD: the rows applied before it would be applied twice."""
    without = [t for t in BASE if t != EXEMPT]
    index = Applied(world, ADDING, without)
    index.log('add', EXEMPT)
    with pytest.raises(ClosureFanoutExceeded):
        index.advance(cap=2)
    with pytest.raises(InterruptedWrite):
        index.advance()
        world.s.commit()
    world.s.rollback()
    assert world.answers() == _oracle(ADDING, without)          # not applied at all
    index.advance()
    world.s.commit()
    assert world.answers() == _oracle(ADDING, BASE)
    world.audit()


GROUP = 'group:g#member'
UNION_BASE = [('user:alice', 'member', 'group:g'), *((f'user:{n}', 'member', 'group:big')
                                                     for n in 'bcd')]
UNION_NEW = [(ALICE, 'direct', DOC), ('group:big#member', 'direct', DOC)]


def test_a_union_schema_owes_no_cascade_and_is_still_refused(world):
    """The first row is applied, the second refused. Again and commit: the first would be
    counted twice, and its removal would leave it allowed."""
    index = Applied(world, UNION, UNION_BASE, ('direct',))
    index.log('add', *UNION_NEW)
    with pytest.raises(ClosureFanoutExceeded):
        index.advance(cap=2)
    with pytest.raises(InterruptedWrite):
        world.s.commit()
    with pytest.raises(InterruptedWrite):
        index.advance()
    world.s.rollback()
    index.advance()
    index.log('remove', *UNION_NEW)
    index.advance()
    world.s.commit()
    assert world.answers() == {'direct': False}


@pytest.mark.parametrize('dsl', [DSL, UNION], ids=['boolean', 'union'])
def test_cut_advance_index_at_every_line_then_again(world, dsl):
    if dsl == DSL:
        index, change, relations = Applied(world, DSL, BASE), EXEMPT, RELATIONS
        before, after, op, undo = BEFORE, AFTER, 'remove', 'add'
    else:
        index, change, relations = Applied(world, UNION, UNION_BASE, ('direct',)), UNION_NEW[0], (
            'direct',)
        before, after, op, undo = {'direct': False}, {'direct': True}, 'add', 'remove'
    ended: Counter = Counter()
    at = 0
    while True:
        at += 1
        index.log(op, change)
        if not _by_line(index.advance, at, ('/store/apply.py',)):
            world.s.rollback()
            break
        try:
            index.advance()
            world.s.commit()
            ended['right'] += 1
        except InterruptedWrite:
            world.s.rollback()
            assert world.answers() == before, at
            index.advance()
            world.s.commit()
            ended['refused'] += 1
        assert world.answers() == after, f'committed a wrong index, cut at line {at}'
        index.log(undo, change)
        index.advance()
        world.s.commit()
        assert world.answers() == before, at
    assert ended['refused'] > 3 and ended['right'] > 3, ended
    if dsl == DSL:
        world.audit()


# --------------------------------------------------------------------------- #
# one tuple, several leaf writes
# --------------------------------------------------------------------------- #

HELD = [(ALICE, 'can', DOC), *((f'{DOC}#viewer', 'member', f'group:{g}') for g in 'abc')]
HALF = {'editor': True, 'viewer': False, 'can': True}       # neither with the tuple nor without


def _fanned(world):
    world.open(FANNED, HELD, ('editor', 'viewer', 'can'))
    return outbox_watermark(world.s, world.store_id)


def _refused_on_the_second_edge(world):
    """``editor`` is written, the ``viewer`` edge is refused, ``can`` never loses its alice."""
    wm = _fanned(world)
    edges = list(world.edges((ALICE, 'editor', DOC)))
    assert [e[3] for e in edges] == ['editor', 'viewer', 'can.1']
    world.wx.idx.max_closure_fanout = 2
    with pytest.raises(ClosureFanoutExceeded):
        world.apply('add', (ALICE, 'editor', DOC))
    _raise_cap(world)
    return wm


def test_a_tuple_refused_on_a_later_edge_is_not_committed_half(world):
    wm = _refused_on_the_second_edge(world)
    with pytest.raises(InterruptedWrite):
        world.pr.run_cascade(wm)
    with pytest.raises((InterruptedWrite, CascadeNotRun)):
        world.s.commit()


def test_a_savepoint_per_tuple_is_the_way_on(world):
    wm = _fanned(world)
    world.apply('add', ('user:bob', 'can', DOC))
    savepoint = world.s.begin_nested()
    world.wx.idx.max_closure_fanout = 2
    with pytest.raises(ClosureFanoutExceeded):
        world.apply('add', (ALICE, 'editor', DOC))
    savepoint.rollback()
    world.pr.run_cascade(wm)                            # the tuples before it are kept
    world.s.commit()
    assert world.answers() == {'editor': False, 'viewer': False, 'can': True}


def test_the_limit_a_cycle_refusal_is_the_callers_to_undo(world):
    """NOT refused: an ``AdmissionRejected`` is an ordinary answer callers handle and go on
    after. When it comes from a later edge of a tuple, the earlier ones stay staged and the
    caller has to roll back (userdocs/how-to/backends-direct.md)."""
    world.open(LOOPED, [(f'{DOC}#viewer', 'member', 'group:g')], ('editor', 'viewer'))
    edges = list(world.edges((GROUP, 'editor', DOC)))
    assert [e[3] for e in edges] == ['editor', 'viewer']
    wm = outbox_watermark(world.s, world.store_id)
    world.wx.add_tuple(*edges[0])
    with pytest.raises(AdmissionRejected, match='cycle'):
        world.wx.add_tuple(*edges[1])
    if world.pr:
        world.pr.run_cascade(wm)
    world.s.commit()


# --------------------------------------------------------------------------- #
# Store: its transaction is its own, and it rolls back by itself
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize('sync', [True, False])
def test_a_store_refuses_or_applies_as_before(world, sync, monkeypatch):
    store = Store(world.session(), 'st', schema=DSL, sync=sync)
    for tup in BASE:
        store.add_tuple(*tup)
    store.catch_up()
    store.widx.idx.max_closure_fanout = 2
    if sync:
        with pytest.raises(ClosureFanoutExceeded):
            store.remove_tuple(*EXEMPT)
        assert {r: store.check(ALICE, r, DOC) for r in RELATIONS} == BEFORE
        store.add_tuple('user:bob', 'direct', 'doc:2')      # and it goes on
    else:
        store.remove_tuple(*EXEMPT)
        store.catch_up()                                    # the cap is suspended here
        assert {r: store.check(ALICE, r, DOC) for r in RELATIONS} == AFTER
    store.session.commit()


# --------------------------------------------------------------------------- #
# sabotage, permanent: without the refusal the routes above commit wrong answers
# --------------------------------------------------------------------------- #

def _no_refusal(monkeypatch):
    for module in (zanzibar._interrupt, zanzibar.graphindex.wildcard):
        monkeypatch.setattr(module, 'poison_unless_owned', lambda session, name: None)


def test_sabotage_without_the_refusal_a_revoked_user_stays_allowed(world, monkeypatch):
    _no_refusal(monkeypatch)
    wm = _refused_cascade(world)
    _cap_raised(world, wm)
    world.s.commit()
    assert world.answers() == {'lower': True, 'e': False, 'z': True}      # z: STALE ALLOW


def test_sabotage_without_the_refusal_a_batch_is_applied_twice(world, monkeypatch):
    _no_refusal(monkeypatch)
    index = Applied(world, UNION, UNION_BASE, ('direct',))
    index.log('add', *UNION_NEW)
    with pytest.raises(ClosureFanoutExceeded):
        index.advance(cap=2)
    index.advance()
    index.log('remove', *UNION_NEW)
    index.advance()
    world.s.commit()
    assert world.answers() == {'direct': True}                # removed, and STILL ALLOWED


def test_sabotage_without_the_refusal_half_a_tuple_is_stored(world, monkeypatch):
    _no_refusal(monkeypatch)
    wm = _refused_on_the_second_edge(world)
    world.pr.run_cascade(wm)
    world.s.commit()
    assert world.answers() == HALF                              # an editor, and still ``can``
