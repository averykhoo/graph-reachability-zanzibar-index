"""TK-357: after an exception part way, a commit is refused or what it stores is right.

Running a ``DeltaProcessor`` call or ``advance_index`` again does not finish the work of one that
raised part way, so a commit after that would keep a revoked permission. Evidence and the routes:
docs/tk357-cut-cascade-2026-12-26.md. The guard is ``src/zanzibar/_interrupt.py``. With
``ZANZIBAR_TEST_DSN`` set the module runs on that server.

Sabotage (``docs/sabotage-procedure.md``), 2026-12-26, SQLite: each mutant applied to a copy of
the tree (anchor asserted to match exactly once), this module run. First failing line:

  S0  the first version's run, ``src/`` without any refusal -> ``committed a wrong index, cut at
      line 296``, ``assert {'lower': True, 'e': False, 'z': True} == {'lower': True, 'e': True,
      'z': False}``.
  S1  the processor never refuses -> ``17 failed``: ``DID NOT RAISE any of (InterruptedWrite,
      CascadeNotRun)``.
  S3 / S4 / S14  were of ``DeltaProcessor._changes``, which the overlay's count replaced (A1
      to A3 below).
  S5  ``run_cascade`` unguarded -> ``2 failed``: ``RuntimeError: stale`` (the second call ran).
  S6 / S7  ``reconcile`` / ``reconcile_subjects`` unguarded -> ``2 failed`` each: ``DID NOT RAISE
      InterruptedWrite``, and the sweep commits a wrong index.
  S8  ``backfill`` unguarded -> ``1 failed``: ``committed a wrong index, cut at line 273``.
  S9  ``advance_index`` never refuses -> ``3 failed``: ``Node missing: predicate='exempt'``.
  S10 a refused edge refuses nothing -> ``2 failed``: ``DID NOT RAISE InterruptedWrite``.
  S11 refused although nothing changed -> ``6 failed``: ``InterruptedWrite:
      DeltaProcessor.reconcile did not finish``.
  S12 ``reconcile_subject`` unguarded -> ``1 failed``: ``DID NOT RAISE InterruptedWrite``.
  S13 ``_solve_scc`` unguarded -> ``2 failed``: the same line, both audit cuts.
  S15 only ``ClosureFanoutExceeded`` refused, not ``PathCountExceeded`` -> ``1 failed``: the
      same line.
  S16 ``advance_index`` counted as begun after the nodes are made -> ``1 failed``: the same line.

(S2 guarded a line that the kept rechecks made redundant; the line is gone.) The kept rechecks:

  R1  by-hand bumps not kept -> ``11 failed``: ``committed a wrong index, cut at line 81``.
  R2  a cascade does not merge them -> ``8 failed``: the same line.
  R3  the merge consumes them -> ``4 failed``: ``committed a wrong index, cut at line 85``.
  K1  not dropped with the root transaction -> ``3 failed``: ``assert 'zanzibar_bumped_by_hand'
      not in {...}``.
  K2  one list for all stores -> ``11 failed``: ``committed a wrong index, cut at line 81``.
  K3 / K4  a cascade's own bumps kept / a backfill's kept -> ``4`` / ``3 failed``: ``assert not
      {('doc', 'lower', '1'): {('...', 'user', 'alice')}}``.

The overlay's count and the savepoint inside an open call (56 tests):

  A1  no change is counted -> ``23 failed``: ``DID NOT RAISE any of (InterruptedWrite,
      CascadeNotRun)``.
  A2  a closure pair is not counted -> ``1 failed``, the census: ``AssertionError: {'_set'}``.
  A3  a residue is not counted -> ``19 failed``: ``DID NOT RAISE any of (InterruptedWrite,
      CascadeNotRun)``.
  F1  ``core.py`` does not call ``refuse_open`` -> ``1 failed``: ``DID NOT RAISE
      InterruptedWrite``.

Six more routes (a second check of TK-357), each mutant run on this tree, ``1 failed`` each:

  N2  a later bump of a key replaces the first -> ``assert [True, False] == [False, False]``.
  N3  kept rechecks merged only into an empty processor -> ``assert (not False and not True)``.
  N5  only named scopes kept -> ``assert {'lower': Tru...se, 'z': True} == {'lower': Tru...e,
      'z': False}``.
  N7  ``keep_bumps`` installs no listeners -> ``assert 'zanzibar_bumped_by_hand' not in {...}``.
  N11 refused only outside a savepoint -> ``DID NOT RAISE InterruptedWrite``.
  N14 a size refusal refuses only a boolean schema -> the same line.

The line numbers count the distinct lines the cut call reaches, and move with the file cut.
"""
import ast
import inspect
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
                      InterruptedWrite, PathCountExceeded)
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, core, overlay, unheard
from zanzibar.graphindex.cascade_mark import BUMPED_KEY, _cascade_check_waived, kept_bumps
from zanzibar.graphindex.invariants import InvariantViolation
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


DIRECT = {
    'reconcile': lambda pr: pr.reconcile(*LOWER),
    'reconcile_subject': lambda pr: pr.reconcile_subject(*LOWER, ('...', 'user', 'alice')),
    'reconcile_subjects': lambda pr: pr.reconcile_subjects(*LOWER, [('...', 'user', 'alice')]),
}


@pytest.mark.parametrize('call', DIRECT)
def test_a_direct_call_that_raised_after_it_wrote_refuses_the_commit(world, call, monkeypatch):
    """Sabotage: see S6, S7 and S12 in the module docstring."""
    world.open()
    wm = _revoke(world, cap=0)
    record = world.pr._record_answers

    def busy(*args):
        record(*args)
        raise RuntimeError('busy')
    monkeypatch.setattr(world.pr, '_record_answers', busy)
    with pytest.raises(RuntimeError, match='busy'):
        DIRECT[call](world.pr)
    monkeypatch.undo()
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


@pytest.mark.parametrize('cut', ['_write_derived_people', '_record_answers'],
                         ids=['while emptying', 'while solving'])
def test_an_audit_cut_inside_a_recursive_solve_refuses_the_commit(world, cut, monkeypatch):
    """No cascade is around it, so only the solve's own guard can refuse. Committed, the
    emptied keys would deny a user who is allowed. Sabotage: see S13 and S14."""
    world.open(RECURSIVE, [(ALICE, 'viewer', 'doc:0'), ('doc:0', 'parent', DOC),
                           (DOC, 'parent', 'doc:0')], ('viewer',))
    world.s.rollback()
    emptied, clear = [], world.pr._clear_derived_key
    wrapped = getattr(world.pr, cut)

    def busy(*args, **kwargs):
        if not emptied:
            return wrapped(*args, **kwargs)
        if cut == '_write_derived_people':
            wrapped(*args, **kwargs)                        # the edges go, then we stop
        raise RuntimeError('busy')
    monkeypatch.setattr(world.pr, '_clear_derived_key',
                        lambda key: emptied.append(key) or clear(key))
    monkeypatch.setattr(world.pr, cut, busy)
    with pytest.raises(RuntimeError, match='busy'):
        world.pr.audit_fixpoint()
    with pytest.raises(InterruptedWrite):
        world.s.commit()


def test_what_changed_nothing_is_not_refused(world, monkeypatch):
    """A bad argument, and a cascade that raised before it wrote or took anything."""
    world.open()
    with pytest.raises(KeyError):
        world.pr.reconcile('doc', 'nothing', '1')
    world.s.commit()
    wm = _revoke(world, cap=0)
    def busy(self):
        raise RuntimeError('busy')                  # before anything is taken
    with monkeypatch.context() as patch, pytest.raises(RuntimeError, match='busy'):
        patch.setattr(overlay.Overlay, 'hear', busy)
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


def _by_line(fn, at, files, spare=()):
    """Run ``fn``, raising ``Cut`` at the ``at``-th distinct line of ``files`` it reaches, the
    functions named in ``spare`` aside. False when it has fewer lines."""
    seen = set()

    def trace(frame, what, _arg):
        if not frame.f_code.co_filename.endswith(files) or frame.f_code.co_name in spare:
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


#: where the cuts land. Rows are changed through ``blocks.py`` and ``overlay.py`` too
CUT_FILES = {'processor': PROCESSOR, 'blocks': ('/graphindex/blocks.py',),
             'overlay': ('/graphindex/overlay.py', '/graphindex/pairstore.py'),
             'unheard': ('/graphindex/unheard.py',)}
#: not cut: SQLAlchemy calls it in the middle of ending a transaction, its own flushes' too, so a
#: raise there leaves the ``Session`` itself unusable. It only drops sets at the root's end.
SPARE = ('_after_transaction_end',)
#: (the call that is cut, the files it is cut in, a new processor runs the next cascade)
CUTS = [(call, 'processor', False) for call in CUT_CALLS] + [
    ('run_cascade', files, new) for files in CUT_FILES for new in (False, True)
    if (files, new) != ('processor', False)]


@pytest.mark.parametrize('call, files, new', CUTS, ids=[
    f'{call}-{files}-{"new" if new else "same"}' for call, files, new in CUTS])
def test_cut_at_every_line_then_cascade_and_commit(world, call, files, new):
    world.open(tuples=BASE[:3])                         # no cap here, so nothing to fill one
    ended: Counter = Counter()
    step = 1 if FULL else 8 if world.server else 1 if call == 'run_cascade' else 4
    at = 1 - step
    while True:
        at += step
        wm = _revoke(world, cap=0)
        BEFORE_THE_CUT.get(call, lambda world: None)(world)
        if not _by_line(lambda wm=wm: CUT_CALLS[call](world, wm), at, CUT_FILES[files],
                        SPARE):
            world.s.rollback()
            break
        # A direct call that is cut told its own processor only what the next cascade must do.
        if new or not call.startswith('run_cascade'):
            world.pr = DeltaProcessor(world.wx, world.rules.compiled)
        try:
            world.pr.run_cascade(wm)
            world.s.commit()
        except (InterruptedWrite, CascadeNotRun, InvariantViolation):
            world.s.rollback()
            assert world.answers() == BEFORE, at
            ended['refused'] += 1
            continue
        assert world.answers() == AFTER, f'committed a wrong index, cut at line {at}'
        ended['right'] += 1
        _restore(world)
    # both happen: before anything is changed or taken a cut costs nothing, after it a rollback
    assert ended['refused'] > (0 if files == 'unheard' else 20 // step), ended
    if files == 'blocks':       # reached only after the cascade has taken what is unheard
        assert ended['right'] == 0, ended
    elif files == 'unheard':    # a small file: few lines run before the changes are taken
        assert ended['right'] > 0, ended
    else:
        assert ended['right'] > 16 // step, ended
    world.audit()                                       # after all those rounds


@pytest.mark.parametrize('cut_in', ['the savepoint', 'the run after it'])
def test_cut_a_cascade_of_a_rolled_back_savepoint(world, cut_in):
    """A cascade in a savepoint that is rolled back, then run again and committed. Cut in the
    first run, the second must be right; cut in the second, it is refused or right.

    SABOTAGE, RUN 2026-12-30: ``drain`` emptying the set before it counts and keeps it,
    ``committed a wrong index, cut at line 9``, here in both cases and in the two
    ``run_cascade-unheard`` cases of the test above.
    """
    world.open(tuples=BASE[:3])
    ended: Counter = Counter()
    at = 0
    while True:
        at += 1
        wm = _revoke(world, cap=0)
        run = lambda wm=wm: world.pr.run_cascade(wm)  # noqa: E731
        sp = world.s.begin_nested()
        if cut_in == 'the savepoint':
            cut = _by_line(run, at, CUT_FILES['unheard'], SPARE)
            sp.rollback()
        else:
            run()
            sp.rollback()
            cut = _by_line(run, at, CUT_FILES['unheard'], SPARE)
        if not cut:
            world.s.rollback()
            break
        try:
            world.pr.run_cascade(wm)
            world.s.commit()
        except (InterruptedWrite, CascadeNotRun):
            assert cut_in != 'the savepoint', at      # its rollback cleared the refusal
            world.s.rollback()
            assert world.answers() == BEFORE, at
            ended['refused'] += 1
            continue
        assert world.answers() == AFTER, f'committed a wrong index, cut at line {at}'
        ended['right'] += 1
        _restore(world)
    assert ended['right'] > (8 if cut_in == 'the savepoint' else 0), ended
    world.audit()


# --------------------------------------------------------------------------- #
# rechecks a direct call leaves for the next cascade
# --------------------------------------------------------------------------- #

def _other(world):
    return DeltaProcessor(world.wx, world.rules.compiled)


def _by_reconcile(world, wm):
    world.pr.reconcile(*LOWER)
    _other(world).run_cascade(wm)


def _by_reconcile_subject(world, wm):
    world.pr.reconcile_subject(*LOWER, ('...', 'user', 'alice'))
    _other(world).run_cascade(wm)


def _by_reconcile_subjects(world, wm):
    world.pr.reconcile_subjects(*LOWER, [('...', 'user', 'alice')])
    _other(world).run_cascade(wm)


def _by_audit(world, wm):
    with pytest.raises(InvariantViolation, match='I9'):
        world.pr.audit_fixpoint()                       # repairs ``lower``, then raises
    _other(world).run_cascade(wm)


def _rolled_back_cascade(world, wm, inside=lambda world, wm: world.pr.run_cascade(wm)):
    world.pr.reconcile(*LOWER)
    savepoint = world.s.begin_nested()
    inside(world, wm)
    savepoint.rollback()
    world.pr.run_cascade(wm)


def _refused(world, wm):
    world.wx.idx.max_closure_fanout = 2
    with pytest.raises(ClosureFanoutExceeded):
        world.pr.run_cascade(wm)


def _rolled_back_refusal(world, wm):
    """The way out that the docs give, after a ``reconcile``."""
    def refused(world, wm):
        _refused(world, wm)

    world.pr.reconcile(*LOWER)
    savepoint = world.s.begin_nested()
    refused(world, wm)
    savepoint.rollback()
    _raise_cap(world)
    world.pr.run_cascade(wm)


def _rolled_back_backfill(world, wm):
    _rolled_back_cascade(world, wm, lambda world, wm: world.pr.backfill())


@pytest.mark.parametrize('route', [
    _by_reconcile, _by_reconcile_subject, _by_reconcile_subjects, _by_audit,
    _rolled_back_cascade, _rolled_back_refusal, _rolled_back_backfill])
def test_the_dependents_of_a_direct_call_are_not_forgotten(world, route):
    """Nothing is refused here: the next cascade has to know whom to check.

    Sabotage: see R1 to R3 in the module docstring."""
    world.open()
    wm = _revoke(world, cap=0)
    route(world, wm)
    world.s.commit()
    assert world.answers() == AFTER
    world.audit()


@pytest.mark.parametrize('end', ['commit', 'rollback', 'close'])
def test_the_kept_rechecks_end_with_the_transaction(world, end):
    """Sabotage: see K1 to K4 in the module docstring."""
    world.open()
    assert not world.s.info.get(BUMPED_KEY)              # a cascade's own bumps are not kept
    wm = _revoke(world, cap=0)
    world.pr.backfill()                                  # nor a backfill's
    assert not kept_bumps(world.s, world.store_id)
    world.s.rollback()
    wm = _revoke(world, cap=0)
    world.pr.reconcile(*LOWER)
    assert set(kept_bumps(world.s, world.store_id)) == {('doc', 'lower', '1')}
    assert not kept_bumps(world.s, 'another store')
    assert not kept_bumps(world.session(), world.store_id)       # nor another session
    if end == 'commit':
        world.pr.run_cascade(wm)
        assert kept_bumps(world.s, world.store_id)               # a savepoint may undo it
        world.s.commit()
    else:
        getattr(world.s, end)()
    assert BUMPED_KEY not in world.s.info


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
        index, change = Applied(world, DSL, BASE), EXEMPT
        before, after, op, undo = BEFORE, AFTER, 'remove', 'add'
    else:
        index, change = Applied(world, UNION, UNION_BASE, ('direct',)), UNION_NEW[0]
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


def test_a_path_count_refusal_on_a_later_edge_is_refused_too(world, monkeypatch):
    """The other size limit. Alice is already a ``viewer``, so the tuple's second edge would
    count a second path. Sabotage: see S15."""
    world.open(FANNED, [*HELD, (ALICE, 'viewer', DOC)], ('editor', 'viewer', 'can'))
    wm = outbox_watermark(world.s, world.store_id)
    monkeypatch.setattr(core, 'MAX_PATH_COUNT', 1)
    with pytest.raises(PathCountExceeded):
        world.apply('add', (ALICE, 'editor', DOC))
    monkeypatch.undo()
    with pytest.raises(InterruptedWrite):
        world.pr.run_cascade(wm)


def test_advance_index_cut_while_it_makes_nodes_refuses_the_commit(world, monkeypatch):
    """The nodes are in the transaction by then. Sabotage: see S16."""
    index = Applied(world, UNION, UNION_BASE, ('direct',))
    index.log('add', *UNION_NEW)

    def busy(*args):
        raise RuntimeError('busy')
    monkeypatch.setattr(ReachabilityIndex, '_prepare', busy)        # after the new nodes
    with pytest.raises(RuntimeError, match='busy'):
        index.advance()
    with pytest.raises(InterruptedWrite):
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
    caller has to roll back (userdocs/how-to/backends-direct.md). Committed without one, the
    index allows what the refused tuple would have granted in part."""
    base = [(ALICE, 'member', 'group:g'), (f'{DOC}#viewer', 'member', 'group:g')]
    world.open(LOOPED, base, ('editor', 'viewer'))
    edges = list(world.edges((GROUP, 'editor', DOC)))
    assert [e[3] for e in edges] == ['editor', 'viewer']
    wm = outbox_watermark(world.s, world.store_id)
    world.wx.add_tuple(*edges[0])
    with pytest.raises(AdmissionRejected, match='cycle'):
        world.wx.add_tuple(*edges[1])
    if world.pr:
        world.pr.run_cascade(wm)
    world.s.commit()
    assert _oracle(LOOPED, base, ('editor',)) == {'editor': False}
    assert world.answers()['editor'] is True                # half of a refused tuple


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


# --------------------------------------------------------------------------- #
# more routes: several subjects, keys and processors, savepoints, a schema with no boolean
# --------------------------------------------------------------------------- #

BOB = 'user:bob'


def _ask(world, user, relation, name='1'):
    with Session(world.engine) as s:
        wx = WildcardIndex(ReachabilityIndex(s, store_id=world.store_id), world.rules.schema_info)
        return wx.check('...', 'user', user.split(':')[1], relation, 'doc', name)


def test_the_rechecks_of_two_subjects_of_one_key_are_both_kept(world):
    world.open(tuples=[*BASE, (BOB, 'direct', DOC), (BOB, 'exempt', DOC)])
    wm = outbox_watermark(world.s, world.store_id)
    for user in (ALICE, BOB):
        world.apply('remove', (user, 'exempt', DOC))
        world.pr.reconcile_subject(*LOWER, ('...', 'user', user.split(':')[1]))
    _other(world).run_cascade(wm)
    world.s.commit()
    assert [_ask(world, user, 'z') for user in (ALICE, BOB)] == [False, False]


def test_kept_rechecks_reach_a_processor_that_has_its_own(world):
    world.open(tuples=[*BASE, ('user:*', 'lower', 'doc:2'), (BOB, 'direct', 'doc:2'),
                       (BOB, 'exempt', 'doc:2')])
    wm = outbox_watermark(world.s, world.store_id)
    world.apply('remove', EXEMPT)
    world.apply('remove', (BOB, 'exempt', 'doc:2'))
    world.pr.reconcile(*LOWER)
    _other(world).reconcile('doc', 'lower', '2')
    world.pr.run_cascade(wm)
    world.s.commit()
    assert not _ask(world, ALICE, 'z') and not _ask(world, BOB, 'z', '2')


def test_a_recheck_for_everyone_is_kept(world):
    base = [(ALICE, 'direct', DOC)]
    world.open(tuples=base)
    wm = outbox_watermark(world.s, world.store_id)
    world.apply('add', ('user:*', 'lower', DOC))                    # the stars change
    world.pr.reconcile(*LOWER)
    _other(world).run_cascade(wm)
    world.s.commit()
    assert world.answers() == _oracle(DSL, [*base, ('user:*', 'lower', DOC)])


def test_rechecks_kept_with_nothing_owed_end_with_the_transaction(world):
    world.open()
    with _cascade_check_waived(world.wx, reason='no cascade may be owed here'):
        world.apply('remove', EXEMPT)
    world.s.commit()
    world.s = world.session()
    world.fresh()
    world.pr.reconcile(*LOWER)
    assert kept_bumps(world.s, world.store_id)
    world.s.rollback()
    assert BUMPED_KEY not in world.s.info


def test_a_refusal_inside_a_savepoint_that_is_released_stands(world):
    world.open()
    wm = _revoke(world, cap=2)
    sp = world.s.begin_nested()
    with pytest.raises(ClosureFanoutExceeded):
        world.pr.run_cascade(wm)
    sp.commit()
    _raise_cap(world)
    with pytest.raises(InterruptedWrite):
        world.pr.run_cascade(wm)
        world.s.commit()


def test_a_tuple_of_two_edges_refused_on_a_union_schema(world):
    dsl = FANNED.replace('    define can: [user] but not viewer\n', '')
    held = [(f'{DOC}#viewer', 'member', f'group:{g}') for g in 'abc']
    world.open(dsl, held, ('editor', 'viewer'))
    world.wx.idx.max_closure_fanout = 2
    with pytest.raises(ClosureFanoutExceeded):
        world.apply('add', (ALICE, 'editor', DOC))
    with pytest.raises(InterruptedWrite):
        world.s.commit()


# --------------------------------------------------------------------------- #
# what counts as "changed": the overlay's change methods (``Overlay._changing``)
# --------------------------------------------------------------------------- #

# The block writer (``blocks.py``) refuses on a cap after it stored ``lower``'s residue.
BLOCKS_DSL = DSL.replace('member: [doc#e]',
                         'member: [doc#x0]') + '    define x0: direct but not exempt\n'
BLOCKS_RELATIONS = (*RELATIONS, 'x0')
BLOCKS_BASE = [*(t for t in BASE if '#e' not in t[0]),
               *((f'{DOC}#x0', 'member', f'group:{g}') for g in 'abc')]


def _refused_in_blocks(world):
    """The refusal comes out of the block writer; new index objects, the cascade, a commit."""
    world.open(BLOCKS_DSL, BLOCKS_BASE, BLOCKS_RELATIONS)
    wm = _revoke(world)
    with pytest.raises(ClosureFanoutExceeded):
        world.pr.run_cascade(wm)
    world.fresh()
    world.pr.run_cascade(wm)
    world.s.commit()


def test_a_refusal_in_the_block_writer_is_kept(world):
    before = _oracle(BLOCKS_DSL, BLOCKS_BASE, BLOCKS_RELATIONS)
    with pytest.raises(InterruptedWrite):
        _refused_in_blocks(world)
    world.s.rollback()
    assert world.answers() == before


def test_sabotage_uncounted_changes_commit_a_stale_allow(world, monkeypatch):
    """Sabotage, permanent: the same steps when neither a change of a row is counted nor a
    taking of the unheard changes. Either one alone still refuses them."""
    monkeypatch.setattr(overlay.Overlay, '_changing', lambda self: None)
    monkeypatch.setattr(unheard, 'drained', lambda session: 0)
    _refused_in_blocks(world)
    want = _oracle(BLOCKS_DSL, [t for t in BLOCKS_BASE if t != EXEMPT], BLOCKS_RELATIONS)
    assert not want['z'] and world.answers()['z']               # STALE ALLOW


#: methods that change the containers because they have written, or given up, what waits
_AFTER_SENDING = {'__init__', 'send', '_send_edges', '_send_records', '_send_nodes',
                  '_insert_edges', '_send_flips', 'forget', 'drop'}


def _uncounted(source):
    """``(methods of Overlay that change a row, those of them without _changing())``."""
    cls = next(n for n in ast.parse(source).body
               if isinstance(n, ast.ClassDef) and n.name == 'Overlay')
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}

    def mine(node):
        return (node.attr if isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name) and node.value.id == 'self' else None)
    waiting = {mine(n) for n in ast.walk(methods['_rows_wait'])} - {None}
    changes, bare = set(), set()
    for name, method in methods.items():
        if name in _AFTER_SENDING:
            continue
        touched = counted = False
        for n in ast.walk(method):
            if isinstance(n, ast.Call):
                f = n.func
                counted |= mine(f) == '_changing'
                touched |= isinstance(f, ast.Name) and f.id == 'insert'
                touched |= (isinstance(f, ast.Attribute) and mine(f.value) in waiting
                            and f.attr in {'add', 'append', 'extend', 'update', 'pop',
                                           'setdefault', 'remove', 'discard', 'clear'})
            elif isinstance(n, (ast.Attribute, ast.Subscript)) and not isinstance(
                    n.ctx, ast.Load):
                touched |= mine(n if isinstance(n, ast.Attribute) else n.value) in waiting
        if touched:
            changes.add(name)
            if not counted:
                bare.add(name)
    return changes, bare


def test_every_method_that_changes_a_row_is_counted():
    source = inspect.getsource(overlay)
    changes, bare = _uncounted(source)
    assert changes >= {'_set', 'set_node', 'kill', 'create', 'set_record'} and not bare, bare
    # the census sees a count that is taken away
    cut = source.replace("""        \"\"\"A new residue on one object node; an empty one removes the row.\"\"\"
        self._changing()
""", '')
    assert cut != source and _uncounted(cut)[1] == {'set_record'}


# --------------------------------------------------------------------------- #
# a savepoint rolled back inside an open write call
# --------------------------------------------------------------------------- #

def _savepoint_inside_an_open_call(world):
    """The revocation, a cascade under a savepoint that is sent and rolled back, the cascade
    again: the open call still holds what the savepoint undid."""
    world.open(tuples=BASE[:3])
    wm = _revoke(world, cap=0)
    with world.wx.idx._write_call() as m:
        sp = world.s.begin_nested()
        world.pr.run_cascade(wm)
        m.send()
        sp.rollback()
        world.pr.run_cascade(wm)
    world.s.commit()


def test_a_savepoint_rolled_back_inside_an_open_call_refuses(world):
    """SABOTAGE, RUN 2026-12-30: ``run_cascade`` not refusing on a partial call,
    ``sqlalchemy.orm.exc.ObjectDeletedError: Instance '<Node at ...>' has been deleted, or its
    row is otherwise not present.``
    """
    with pytest.raises(InterruptedWrite):
        _savepoint_inside_an_open_call(world)
    world.s.rollback()
    assert world.answers() == BEFORE


def test_sabotage_an_open_call_that_is_not_told_commits_wrong_answers(world, monkeypatch):
    monkeypatch.setattr(core, 'refuse_open', lambda session: None)
    # as the unheard set keeps what a rolled back savepoint wrote, the second cascade would
    # trip over the call's stale node objects first (ObjectDeletedError)
    real = unheard.add
    monkeypatch.setattr(unheard, 'add', lambda session, *a: None
                        if session.in_nested_transaction() else real(session, *a))
    _savepoint_inside_an_open_call(world)
    assert world.answers() != AFTER
