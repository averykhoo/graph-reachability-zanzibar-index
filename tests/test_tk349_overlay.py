"""One write of the graph index is worked out in memory and sent once
(``src/zanzibar/graphindex/overlay.py``). What a caller sees must not depend on that: not on
the bound, not on how the write is sent, not on savepoints, exceptions, other sessions or other
statements in between.

Every ``SABOTAGE`` breaks one rule of the overlay or of the declared reads and is run on the
world that needs the rule. The world must then FAIL, and with the recorded kind of failure, so a
rule that stops mattering, or a world that stops seeing it, is red here. Their worlds come from
the faults of the prototype (docs/tk349-seam-in-src-2026-12-25.md says where those are).

The rest was seen to fail too, 2026-12-25, on a copy of the package with one rule taken out:

    a statement of the caller does not send     ..._inside_an_open_call_sees_the_rows: 0 == 1
    a write of the caller does not forget       the same one: assert not {1: {2: <...Pair
    the commit does not look at open calls      DID NOT RAISE InvariantViolation
    a dropped write does not refuse the commit  17 of the cut-off tests: DID NOT RAISE InterruptedWrite
    a change of memory is not marked as torn    2 of them: DID NOT RAISE InterruptedWrite
    a send is not marked as torn                ..._is_not_tried_again: DID NOT RAISE InterruptedWrite
    a refusal drops what was finished           ..._leaves_the_ones_before_it: assert False
    an overlay is good in any transaction       ..._not_used_by_a_later_transaction: is None
    one overlay for every store                 ..._share_nothing: <...Overlay> is not <...Overlay>
    the end of a call does not send             three of the savepoint and reader tests: assert False
    the lock is taken after the first read      ..._locks_come_first_and_in_their_order: 9 < 0
    the bound is not asked                      ..._than_the_bound: 301 <= 40, 301 <= 7
    the region is read before the limit         ..._is_not_read_first: 60 <= 21
    the same                                    ..._read_and_held_whatever_the_edge: 600 == 0
    a large side is kept                        the same one: 600 <= 500
    nothing read is let go                      the same one: 601 <= 500
    the residues are read to see who is named   ..._does_not_read_the_others: 240 <= 3
    the people come in the order of their ids   ..._are_read_through_their_index: USING INDEX
                                                sqlite_autoindex_zanzibar_edge_1 (store_id=?)
    the names of the flips are read last        ..._is_right_at_every_bound_...[1-public]:
                                                'two people leave...': InvariantViolation. Found by
                                                that world the same day, then as 'outbox': a row of
                                                a person who had just died was sent without a name.
    the sum of the ways is not asked            DID NOT RAISE PathCountExceeded
    a pair that came back has no stored row     ..._goes_and_comes_back_in_one_batch, sync and batch:
                                                InvariantViolation: closure region count mismatch:
                                                count(*) gave (9, 0), the loaded region has (8, 0);
                                                for the documents (0, 18) and (0, 16). Not a rule taken
                                                out but the code as it was until that evening.
    the same                                    ..._does_not_depend_on_what_was_sent: (5, 9, True,
                                                ['d0', 'd1', 'd2', 'd3']) != (4, 7, True,
                                                ['d0', 'd1', 'd3'])
    its old row is not deleted                  the first one, all three routes: IntegrityError
"""

from contextlib import nullcontext

import pytest
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from tests import cascade_world as cw
from tests.cascade_world import World, bare
from tests.test_matrix import AdmissionRejected
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import IndexStore, ReachabilityIndex, WildcardIndex, stored_pairs
from zanzibar.graphindex import core, overlay, pairsets, processor
from zanzibar.graphindex.cascade_mark import clear
from zanzibar.graphindex.core import ClosureFanoutExceeded, PathCountExceeded
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.models import Edge, Node, ReachIn, Residue
from zanzibar.graphindex.pairform import start_in_rows_form
from zanzibar.graphindex.outbox import outbox_rows, outbox_watermark
from zanzibar.graphindex.overlay import Overlay
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.store import Store

HEAD = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
'''
PAGE = HEAD + '''type page
  relations
    define parent: [page]
    define entry: [user, user:*, group#member]
    define blocked: [user]
    define ok: [user]
'''
TREE = PAGE + '    define view: (entry or view from parent) but not blocked\n'
BOTH = PAGE + '''    define view: (entry or view from parent) and ok
    define final: view but not blocked
'''
KIN = PAGE + '''    define hidden: [user]
    define view: entry but not blocked
    define final: view from parent but not hidden
'''
KID = PAGE + '''    define view: entry but not blocked
    define final: view and ok
'''
DIES = '''model
  schema 1.1
type user
type page
  relations
    define blocked: [user]
    define other: [user]
    define aa: [user] but not other
    define zz: [user, user:*] but not blocked
'''
SELF = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define entry: [user]
    define both: entry and entry from parent
    define only: entry but not entry from parent
    define up: only from parent
'''
LAYERS = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define x: [user]
    define a: [user] but not x
    define b: [user] but not a
    define c: [user] but not b
    define y: [user]
    define v: c from parent but not y
'''
DOC = HEAD + '''type doc
  relations
    define e: [user, group#member]
    define no: [user]
    define view: e but not no
    define x: [user]
    define see: view but not x
'''


def up(parent, child):
    return ('...', 'page', parent, 'parent', 'page', child)


def grant(group, rel, obj):
    return ('member', 'group', group, rel, *obj.split(':'))


def add(*raws):
    return [('add', r) for r in raws]


def remove(*raws):
    return [('remove', r) for r in raws]


# --------------------------------------------------------------------------- #
# The ways to send one write
# --------------------------------------------------------------------------- #

def _edges(w, ops):
    out = []
    for op, raw in ops:
        sp = Ellipsis if raw[0] == '...' else raw[0]
        out += [(op, ('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                      d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name))
                for d in w.rs.apply(RelationalTriple(
                    Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp))]
    return out


def send(w, ops, how='public'):
    """``ops`` as one transaction. ``public``: a call for each edge, then the cascade. ``two``:
    the same in two halves, each with its cascade, both from the first watermark. ``outer``:
    one open call round everything. ``outer2``: one open call round two halves, the second
    watermark read in the middle of it."""
    now = set(w.stored)
    halves = [ops] if how in ('public', 'outer') else [ops[:len(ops) // 2], ops[len(ops) // 2:]]
    try:
        first = outbox_watermark(w.session, w.store_id)
        with (w.widx.idx._write_call() if how.startswith('outer') else nullcontext()) as m:
            for part in halves:
                at = m.watermark() if how == 'outer2' else first
                for op, t in _edges(w, part):
                    (w.widx.add_tuple if op == 'add' else w.widx.remove_tuple)(*t)
                w.proc.run_cascade(at)
        w.session.commit()
    except BaseException:
        w.session.rollback()
        w.proc._bumped.clear()
        raise
    for op, raw in ops:
        (now.add if op == 'add' else now.discard)(raw)
    w.stored = now


ROUTES = ('public', 'two', 'outer', 'outer2')


@pytest.fixture
def worlds(tmp_path):
    """``worlds(schema, **kw)`` makes one more world on this test's database."""
    engine, made = cw.engine_for(tmp_path), []

    def make(schema, **kw):
        made.append(World(engine, schema, store_id=f'w{len(made)}', **kw))
        return made[-1]
    yield make
    for w in made:
        w.close()


@pytest.fixture
def bound(monkeypatch):
    return lambda n: monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', n)


@pytest.fixture
def count(monkeypatch):
    """The statements of a call: ``count(w, fn)``."""
    def counted(w, fn):
        n = []
        hook = lambda *a: n.append(a[2])
        event.listen(w.engine, 'before_cursor_execute', hook)
        try:
            fn()
        finally:
            event.remove(w.engine, 'before_cursor_execute', hook)
        return n
    return counted


@pytest.fixture
def opened(monkeypatch):
    """Every overlay that is opened from now on."""
    seen, real = [], Overlay.__init__

    def init(self, *a, **kw):
        real(self, *a, **kw)
        seen.append(self)
    monkeypatch.setattr(Overlay, '__init__', init)
    return seen


# --------------------------------------------------------------------------- #
# Worlds that need one rule each
# --------------------------------------------------------------------------- #

CHAIN = add(up('p0', 'p1'), up('p1', 'p2'), up('p2', 'p3'))
FAN = add(up('p0', 'p1'), up('p0', 'p2'), up('p0', 'p3'))
A0, B0 = bare('a', 'entry', 'page:p0'), bare('b', 'entry', 'page:p0')
STAR0 = bare('*', 'entry', 'page:p0')
OKS = add(*(bare(u, 'ok', f'page:p{i}') for u in 'ab' for i in range(3)))
SPREAD = 12

WITNESSES = {
    'a person leaves a two page cycle': (
        BOTH, [*add(up('p0', 'p1'), up('p1', 'p0'), A0, bare('b', 'entry', 'page:p1')), *OKS],
        [remove(A0)]),
    'a cycle below a tree': (
        BOTH, [*add(up('p0', 'p1'), up('p1', 'p2'), up('p2', 'p1'), A0, B0), *OKS], [remove(A0)]),
    'two people leave a tree': (TREE, [*CHAIN, *add(A0, B0)], [remove(A0, B0)]),
    'a star with exceptions in a tree': (
        TREE, [*CHAIN, *add(STAR0, bare('a', 'entry', 'page:p2'))],
        [add(bare('a', 'blocked', 'page:p0')),
         add(bare('b', 'blocked', 'page:p1'), bare('c', 'blocked', 'page:p1')),
         remove(bare('a', 'blocked', 'page:p0'))]),
    'a page moves and people change with it': (
        TREE, [*CHAIN, *add(A0, bare('b', 'entry', 'page:p1'))],
        [remove(A0, up('p1', 'p2')) + add(bare('a', 'blocked', 'page:p3'), up('p0', 'p2'),
                                          bare('c', 'entry', 'page:p1'))]),
    'a membership and its group leave in one write': (
        TREE, add(grant('g', 'entry', 'page:p0'), up('p0', 'p1'), bare('a', 'member', 'group:g'),
                  bare('b', 'member', 'group:g')),
        [remove(bare('a', 'member', 'group:g'), grant('g', 'entry', 'page:p0'))]),
    'the last grant and the last member of a group leave': (
        TREE, add(grant('g', 'entry', 'page:p0'), bare('a', 'member', 'group:g')),
        [remove(grant('g', 'entry', 'page:p0'), bare('a', 'member', 'group:g'))]),
    'one person is excepted from a star that three pages read': (
        KIN, [*FAN, *add(STAR0)], [add(bare('a', 'blocked', 'page:p0'))]),
    'three people are excepted from a star': (
        KIN, [FAN[0], *add(STAR0)], [add(*(bare(u, 'blocked', 'page:p0') for u in 'abc'))]),
    'a person is no longer hidden under a star': (
        KIN, [*FAN, *add(STAR0, bare('b', 'hidden', 'page:p1'), bare('b', 'hidden', 'page:p3'))],
        [remove(bare('b', 'hidden', 'page:p1'))]),
    'one person loses three pages': (KIN, [*FAN, *add(A0, B0)], [remove(A0)]),
    'one person gains three pages': (KIN, [*FAN, *add(B0)], [add(A0)]),
    'a page with two parents': (
        KIN, add(up('p0', 'p2'), up('p1', 'p2'), A0, bare('a', 'entry', 'page:p1')),
        [remove(A0), remove(bare('a', 'entry', 'page:p1')) + add(bare('b', 'entry', 'page:p1'))]),
    'two people leave what three pages read': (KIN, [*FAN, *add(A0, B0)], [remove(A0, B0)]),
    'an exception goes and comes back in one write': (
        KIN, [FAN[0], *add(STAR0, bare('a', 'blocked', 'page:p0'))],
        [remove(bare('a', 'blocked', 'page:p0')) + add(bare('a', 'blocked', 'page:p0'))]),
    'a person dies in one key and is recorded in the next': (
        DIES, add(bare('a', 'aa', 'page:p1'), bare('*', 'zz', 'page:p0'),
                  bare('a', 'blocked', 'page:p0')),
        [remove(bare('a', 'aa', 'page:p1'), bare('a', 'blocked', 'page:p0'))]),
    'an operand on the same object': (
        KID, add(A0, B0, bare('a', 'ok', 'page:p0')), [add(bare('b', 'ok', 'page:p0'))]),
    'a page becomes its own parent': (
        SELF, add(A0, B0), [add(up('p0', 'p0'))]),
    'a page gets a parent, and in the same write somebody loses it': (
        LAYERS, add(*(bare('a', rel, 'page:p0') for rel in 'abc')),
        [add(up('p0', 'p1'), bare('a', 'x', 'page:p0'))]),
    'one person joins and leaves a group on many documents': (
        DOC, add(*(grant('g', 'e', f'doc:p{i}') for i in range(SPREAD))),
        [add(bare('a', 'member', 'group:g'), bare('b', 'member', 'group:h')),
         remove(bare('a', 'member', 'group:g'), bare('b', 'member', 'group:h'))]),
}


def replay(w):
    """The pairs a consumer of the outbox ends up with, by name, stars by their number."""
    stars = {n.id: n.wildcard for n in w.session.execute(select(Node).where(
        Node.store_id == w.store_id, Node.wildcard != '')).scalars()}
    have = set()
    for r in outbox_rows(w.session, w.store_id, 0):
        pair = ((r.subject_predicate, r.subject_type, r.subject_name,
                 stars.get(r.subject_node_id, '')),
                (r.object_predicate, r.object_type, r.object_name,
                 stars.get(r.object_node_id, '')))
        if r.subject_name == '*' and not pair[0][3] or r.object_name == '*' and not pair[1][3]:
            continue                                      # a star node that is gone by now
        (have.add if r.action == 'ADDED' else have.discard)(pair)
    return have


def run_witness(make, name, how, **kw):
    """``_witness`` with worlds of its own, closed at the end: a server has few connections."""
    made = []
    try:
        return _witness(lambda *a, **k: made.append(make(*a, **k)) or made[-1], name, how, **kw)
    finally:
        for w in made:
            w.close()


def _witness(make, name, how, *, size=overlay.PAIRS_IN_MEMORY, patch=None, **kw):
    """The failure this world shows, or 'green': 'stale ALLOW', 'wrong deny', 'rows', 'an edge
    without its node', or the name of the exception. The rows are compared with a bulk-free rebuild from the tuples."""
    schema, first, steps = WITNESSES[name]
    w = make(schema, **kw)
    w.run(*first)                                       # built unbroken
    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(overlay, 'PAIRS_IN_MEMORY', size)
            if patch is not None:
                patch(mp)
            for ops in steps:
                send(w, ops, how)
    except Exception as exc:
        return type(exc).__name__
    kind = 'doc' if schema is DOC else 'page'
    rels = [r for t, r in w.rs.compiled.plans if t == kind]
    allow, deny = w.diffs([('...', 'user', u, r, kind, f'p{i}') for u in ('a', 'b', 'c', '*')
                           for r in rels for i in range(SPREAD if schema is DOC else 4)])
    if allow or deny:
        return 'stale ALLOW' if allow else 'wrong deny'
    if replay(w) != {pair[:2] for pair in w.rows()[1]}:
        return 'outbox'
    fresh = make(schema)
    for raw in sorted(w.stored):
        fresh.run(('add', raw))
    try:
        return 'green' if w.rows() == fresh.rows() else 'rows'
    except KeyError:
        return 'an edge without its node'


@pytest.mark.parametrize('how', ROUTES)
@pytest.mark.parametrize('size', [50_000, 5, 1])
def test_every_world_is_right_at_every_bound_and_by_every_route(worlds, size, how):
    assert {name: got for name in WITNESSES
            if (got := run_witness(worlds, name, how, size=size, paranoia='residue')) != 'green'} == {}


# --------------------------------------------------------------------------- #
# Each rule broken once
# --------------------------------------------------------------------------- #

def _declaring(change):
    """A sabotage inside ``DeltaProcessor._declare`` only: ``change(monkeypatch context)``."""
    def patch(mp):
        real = processor.DeltaProcessor._declare

        def declare(self, group, **kw):
            with pytest.MonkeyPatch.context() as inner:
                change(inner)
                return real(self, group, **kw)
        mp.setattr(processor.DeltaProcessor, '_declare', declare)
        _one_object_at_a_time(mp)
    return patch


def _one_object_at_a_time(mp):
    """The declarations weakened here are those of ``reconcile``; the blocks of a cascade read
    for themselves (``test_tk349_blocks.py``). The keys of a stratum are declared together and
    then evaluated one at a time."""
    def one_at_a_time(self, scopes):
        self._overlay().breathe()
        self._declare(scopes)
        for key, names in scopes.items():
            if names is None:
                self.reconcile(*key)
            else:
                self.reconcile_subjects(*key, names)
    mp.setattr(processor.DeltaProcessor, '_evaluate_stratum', one_at_a_time)


def _by_object(patch):
    """``patch`` breaks a rule of ``reconcile``: run it with the cascade going by objects."""
    def both(mp):
        patch(mp)
        _one_object_at_a_time(mp)
    return both


def _own_node_only(mp):
    real = processor._Reads.__init__

    def init(self, proc, key, names):
        real(self, proc, key, names)
        self.operands = [key]
    mp.setattr(processor._Reads, '__init__', init)


def _first_parent(mp):
    real = processor.DeltaProcessor._expand_tupleset_parents
    mp.setattr(processor.DeltaProcessor, '_expand_tupleset_parents',
               lambda self, *a: real(self, *a)[:1])


def _one_name(mp):
    real = processor.DeltaProcessor._schedule
    mp.setattr(processor.DeltaProcessor, '_schedule', lambda self, keys, key, scope: real(
        self, keys, key, scope and {min(scope)}))


def _unheard_rows(mp):
    real = Overlay.listen

    def listen(self, start):
        real(self, start)
        self.unheard_rows = False
    mp.setattr(Overlay, 'listen', listen)


def _sent_flips_lost(mp):
    real = Overlay._send_flips

    def send_flips(self):
        real(self)
        self.unheard_rows = False
    mp.setattr(Overlay, '_send_flips', send_flips)


def _recorded_as_stored(mp):
    real = Overlay.recorded

    def recorded(self, node_id, *, live):
        waits, self.records_changed = self.records_changed, set()
        now, self.recorded_now = self.recorded_now, {}
        try:
            return real(self, node_id, live=live)
        finally:
            self.records_changed, self.recorded_now = waits, now
    mp.setattr(Overlay, 'recorded', recorded)


def _pairs_as_stored(mp):
    """Rows read late replace what waits in memory."""
    real = Overlay._add

    def add_rows(self, rows):
        rows = list(rows)
        for r in rows:
            p = self.by_s.get(r[1], {}).get(r[2])
            if p is not None:
                p.d, p.n, p.v = r[3], r[4], bool(r[5])
        real(self, rows)
    mp.setattr(Overlay, '_add', add_rows)


def _reached_as_stored(mp):
    """The objects a node reaches are what the database says, without the rows that wait."""
    def names_reached(self, source, object_type, predicate):
        self.reach((source,), object_type, predicate)
        found = self.reached.get((source, object_type, predicate), {})
        return [found[o] for o in sorted(found)]
    mp.setattr(Overlay, 'names_reached', names_reached)


def _loss_as_gain(mp):
    real = Overlay._flip
    mp.setattr(Overlay, '_flip', lambda self, s, o, added: real(self, s, o, True))


def _everyone_is_anyone(mp):
    """A key read for everyone counts as read for any name (a real fault, found 2026-12-25 by
    ``test_tk349_small_bound.py``): nobody has asked for a node of a person without rows."""
    real = processor.DeltaProcessor._was_declared
    mp.setattr(processor.DeltaProcessor, '_was_declared', lambda self, m, key, scope: real(
        self, m, key, None if self._declared.get(key, scope) is None else scope))


#: rule -> (how it is broken, the world that needs it, route, bound, how that world fails)
SABOTAGES = {
    'the operands not declared': (
        _by_object(_own_node_only), 'an operand on the same object', 'public', 50_000, 'UndeclaredRead'),
    'no residue declared': (
        _declaring(lambda mp: mp.setattr(processor._Reads, 'records', {})),
        'two people leave a tree', 'public', 50_000, 'UndeclaredRead'),
    'no pairs declared for names': (
        _declaring(lambda mp: mp.setattr(Overlay, 'read_block', lambda self, s, o: None)),
        'one person loses three pages', 'public', 50_000, 'UndeclaredRead'),
    'no pairs declared for everyone': (
        _declaring(lambda mp: mp.setattr(
            Overlay, 'read_into', lambda self, o, at_most=None: True)),
        'two people leave a tree', 'public', 50_000, 'UndeclaredRead'),
    'declared for everyone is declared for any name': (
        _by_object(_everyone_is_anyone), 'a page becomes its own parent', 'public', 5, 'UndeclaredRead'),
    'only the first parent': (
        _first_parent, 'a page with two parents', 'public', 50_000, 'wrong deny'),
    'only one of several people handed on': (
        _one_name, 'two people leave what three pages read', 'public', 50_000, 'stale ALLOW'),
    'a changed residue not handed on': (
        lambda mp: mp.setattr(processor.DeltaProcessor, '_bump', lambda *a: None),
        'one person is excepted from a star that three pages read', 'public', 50_000,
        'stale ALLOW'),
    'a data cycle not cleared': (
        lambda mp: mp.setattr(processor.DeltaProcessor, '_clear_derived_key',
                              lambda self, key: False),
        'a person leaves a two page cycle', 'public', 50_000, 'stale ALLOW'),
    'the dead-node barrier removed': (
        _by_object(lambda mp: mp.setattr(processor.DeltaProcessor, '_residue_records_dead_id',
                                         lambda *a: False)),
        'a person dies in one key and is recorded in the next', 'public', 50_000,
        'InvariantViolation'),
    'flips sent before the cascade not heard': (
        _unheard_rows, 'two people leave a tree', 'public', 50_000, 'stale ALLOW'),
    'flips sent during the cascade not heard': (
        _sent_flips_lost, 'a page with two parents', 'outer', 1, 'wrong deny'),
    'recorded subjects asked of the database': (
        _recorded_as_stored, 'the last grant and the last member of a group leave', 'public',
        50_000, 'rows'),
    'rows read late win over what waits': (
        _pairs_as_stored, 'a cycle below a tree', 'outer', 50_000, 'stale ALLOW'),
    'waiting rows left out of what a node reaches': (
        _reached_as_stored, 'a page gets a parent, and in the same write somebody loses it',
        'outer', 50_000, 'stale ALLOW'),
    'a loss reported as a gain': (
        _loss_as_gain, 'one person loses three pages', 'public', 50_000, 'outbox'),
}


@pytest.mark.parametrize('rule', SABOTAGES)
def test_each_broken_rule_is_seen(worlds, rule):
    patch, name, how, size, failure = SABOTAGES[rule]
    assert run_witness(worlds, name, how, size=size, patch=patch, paranoia='off') == failure


# --------------------------------------------------------------------------- #
# Transactions: nothing waits longer than its call, nothing half done is committed
# --------------------------------------------------------------------------- #

G_D = [grant('g', 'e', f'doc:d{i}') for i in range(4)]
JOIN, LEAVE = add(bare('a', 'member', 'group:g')), remove(bare('a', 'member', 'group:g'))
GRID = [('...', 'user', u, r, 'doc', f'd{i}') for u in 'abc' for r in ('view', 'see')
        for i in range(4)]


def edges(w, ops, cascade=True):
    """``ops`` without a commit."""
    at = outbox_watermark(w.session, w.store_id)
    for op, t in _edges(w, ops):
        (w.widx.add_tuple if op == 'add' else w.widx.remove_tuple)(*t)
    if cascade:
        w.proc.run_cascade(at)


def nothing_open(w):
    return not w.session.info.get('zanzibar_overlays')


def same_as_built(worlds, w):
    """The rows, and the answers, of a store that only ever got the tuples ``w`` holds."""
    fresh = worlds(w.schema)
    if w.stored:
        fresh.run(*add(*sorted(w.stored)))
    assert w.diffs(GRID) == ([], [])
    assert w.rows() == fresh.rows()


def test_a_savepoint_takes_its_write_back_and_the_next_write_does_not_see_it(worlds):
    w = worlds(DOC, paranoia='full')
    w.run(*add(*G_D))
    with pytest.raises(RuntimeError):
        with w.session.begin_nested():
            edges(w, JOIN)
            assert w.widx.check('...', 'user', 'a', 'see', 'doc', 'd1')
            raise RuntimeError
    assert nothing_open(w)
    assert not w.widx.check('...', 'user', 'a', 'see', 'doc', 'd1')
    b_joins = add(bare('b', 'member', 'group:g'))
    edges(w, b_joins)
    w.session.commit()
    w.stored |= {r for _, r in b_joins}
    same_as_built(worlds, w)


def test_a_callers_nested_transaction_keeps_what_it_released(worlds):
    w = worlds(DOC, paranoia='full')
    w.run(*add(*G_D))
    with w.session.begin_nested():
        edges(w, JOIN)
        with w.session.begin_nested() as inner:
            edges(w, LEAVE)
            inner.rollback()
        edges(w, add(bare('a', 'no', 'doc:d0')))
    w.session.commit()
    w.stored |= {JOIN[0][1], bare('a', 'no', 'doc:d0')}
    same_as_built(worlds, w)


def test_a_reader_between_two_writes_sees_the_first(worlds):
    w = worlds(DOC)
    w.run(*add(*G_D))
    edges(w, JOIN)
    assert w.widx.check('...', 'user', 'a', 'see', 'doc', 'd3')
    see = set(w.session.execute(select(Node.id).where(
        Node.store_id == w.store_id, Node.predicate == 'see')).scalars())
    assert sum(p.object_id in see for p in stored_pairs(w.session, w.store_id)) == 4
    assert len(outbox_rows(w.session, w.store_id, 0)) == len(
        w.session.execute(text('select 1 from zanzibar_delta_outbox_v2 where store_id = :s'),
                          {'s': w.store_id}).all())
    edges(w, LEAVE)
    assert not w.widx.check('...', 'user', 'a', 'see', 'doc', 'd3')
    w.session.commit()
    same_as_built(worlds, w)


@pytest.mark.parametrize('rows', [False, True], ids=['sets', 'rows'])
def test_a_statement_of_the_caller_inside_an_open_call_sees_the_rows(worlds, opened, rows):
    """And what it changes is read again."""
    w = worlds(DOC, rows=rows)
    w.run(*add(*G_D))

    def count_edges():
        if rows:
            return w.session.execute(select(func.count()).select_from(Edge).where(
                Edge.store_id == w.store_id)).scalar_one()
        mine = select(Node.id).where(Node.store_id == w.store_id)
        said = w.session.execute(select(ReachIn.body).where(ReachIn.object_id.in_(mine)))
        return sum(len(pairsets.decode_in(body).members) for body, in said)
    before = count_edges()
    del opened[:]
    with w.widx.idx._write_call() as m:
        edges(w, JOIN, cascade=False)
        assert len(m.changed) == 9 and m.foreign == 1 and m.sends == 0
        assert count_edges() == before + 9      # the group, and ``e`` and its leaf on 4 documents
        assert m.foreign == 2 and m.sends == 1 and not m.changed and m.by_s
        w.session.execute(text('update zanzibar_node_v2 set implicit = implicit where 1 = 0'))
        assert not m.by_s                           # a write of theirs: nothing read is kept
        assert w.widx.check('...', 'user', 'a', 'e', 'doc', 'd1')
    w.session.rollback()
    assert len(opened) == 1


@pytest.mark.parametrize('how', ROUTES)
def test_no_statement_of_the_index_itself_makes_the_overlay_send_early(worlds, opened, how):
    w = worlds(DOC, paranoia='off')
    w.run(*add(*G_D))
    del opened[:]
    for ops in (JOIN, LEAVE, add(bare('b', 'member', 'group:g'), bare('b', 'no', 'doc:d1'))):
        send(w, ops, how)
    assert opened and {m.foreign for m in opened} == {0}


def test_a_commit_inside_an_open_call_is_refused(worlds):
    w = worlds(DOC, paranoia='off')
    w.run(*add(*G_D))
    before = w.rows()
    with pytest.raises(InvariantViolation, match='commit inside an open write call'):
        with w.widx.idx._write_call():
            edges(w, JOIN)
            w.session.commit()
    w.session.rollback()
    assert nothing_open(w) and w.rows() == before


def _fail_at(mp, name, at, exc):
    """The ``at``-th call of ``Overlay.<name>`` raises instead."""
    real, calls = getattr(Overlay, name), []

    def fail(self, *a, **kw):
        calls.append(1)
        if len(calls) == at:
            raise exc
        return real(self, *a, **kw)
    mp.setattr(Overlay, name, fail)
    return calls


# Where a write can be cut off: while the numbers in memory are changed, and at each part of
# sending them.
CUTS = [('_set', 2), ('_send_edges', 1), ('_send_records', 1), ('_send_nodes', 1),
        ('_insert_edges', 1), ('_send_flips', 1)]


@pytest.mark.parametrize('exc', [RuntimeError, KeyboardInterrupt], ids=lambda e: e.__name__)
@pytest.mark.parametrize('name, at', CUTS, ids=[n for n, _ in CUTS])
@pytest.mark.parametrize('how', ['public', 'one call', 'sent in parts'])
def test_a_write_cut_off_half_way_cannot_be_committed(worlds, bound, name, at, exc, how):
    """Every cut leaves either nothing or a part of the write in the transaction. The commit
    refuses, a rollback clears it, and the session writes on as if nothing had happened."""
    w = worlds(DOC, paranoia='off')
    w.run(*add(*G_D))
    before = w.rows()
    if how == 'sent in parts':
        bound(1)
    with pytest.MonkeyPatch.context() as mp:
        _fail_at(mp, name, at, exc('cut'))
        with pytest.raises(exc):
            with nullcontext() if how == 'public' else w.widx.idx._write_call():
                edges(w, JOIN)
    assert nothing_open(w)
    clear(w.session, w.store_id)           # that no cascade ran would refuse the commit as well
    with pytest.raises(InterruptedWrite):
        w.session.commit()
    w.session.rollback()
    w.proc._bumped.clear()
    assert w.rows() == before
    w.run(*JOIN)
    w.run(*add(bare('b', 'member', 'group:g')))
    same_as_built(worlds, w)


def test_a_send_that_failed_is_not_tried_again(worlds):
    """A part of it is in the transaction, and a second one could write that part twice."""
    w = worlds(DOC, paranoia='off')
    w.run(*add(*G_D))
    with pytest.MonkeyPatch.context() as mp:
        calls = _fail_at(mp, '_send_records', 1, RuntimeError('cut'))
        with pytest.raises(RuntimeError, match='cut'):
            with w.widx.idx._write_call():
                edges(w, JOIN, cascade=False)
                w.session.execute(select(Edge)).all()        # the rows go out for this one
    clear(w.session, w.store_id)
    with pytest.raises(InterruptedWrite):
        w.session.commit()
    assert calls == [1]
    w.session.rollback()


def test_a_refused_edge_leaves_the_ones_before_it(worlds):
    """An ordinary refusal: what was finished before it is in the transaction, as it was when
    every edge was sent at once, and the caller may go on."""
    w = worlds(HEAD, paranoia='full')
    a_g = bare('a', 'member', 'group:g')
    with pytest.raises(AdmissionRejected):
        with w.widx.idx._write_call():
            w.widx.add_tuple(*_edges(w, add(a_g))[0][1])
            w.widx.remove_tuple(*_edges(w, add(bare('b', 'member', 'group:g')))[0][1])
    assert w.widx.check('...', 'user', 'a', 'member', 'group', 'g')
    w.session.commit()
    w.stored = {a_g}
    fresh = worlds(HEAD)
    fresh.run(('add', a_g))
    assert w.rows() == fresh.rows()


def test_an_overlay_left_behind_is_not_used_by_a_later_transaction(worlds):
    """Two interrupts can skip the clean-up. The next transaction must not see those rows."""
    w = worlds(DOC, paranoia='off')
    w.run(*add(*G_D))
    before = w.rows()
    call = w.widx.idx._write_call()
    call.__enter__()
    edges(w, JOIN)
    left = dict(w.session.info['zanzibar_overlays'])
    assert left[w.store_id].changed
    w.session.info['zanzibar_overlays'] = {}
    w.session.rollback()
    w.session.info['zanzibar_overlays'] = left
    w.session.info.pop('zanzibar_write_interrupted', None)
    assert overlay.opened(w.session, w.store_id) is None
    assert not w.widx.check('...', 'user', 'a', 'view', 'doc', 'd0')
    w.run(*add(bare('b', 'member', 'group:g')))
    assert not w.widx.check('...', 'user', 'a', 'view', 'doc', 'd0')
    assert w.rows()[0] != before[0]
    same_as_built(worlds, w)


def test_two_stores_and_two_sessions_share_nothing(worlds):
    one = worlds(DOC)
    one.run(*add(*G_D))
    session = one.session
    session.add(IndexStore(id='second'))
    session.commit()
    second = WildcardIndex(ReachabilityIndex(session, store_id='second'), one.rs.schema_info)
    with one.widx.idx._write_call() as m, second.idx._write_call() as other:
        assert m is not other
        one.widx.add_tuple(*_edges(one, JOIN)[0][1])
        second.add_tuple('...', 'user', 'z', 'member', 'group', 'g')
        assert not second.check('...', 'user', 'a', 'member', 'group', 'g')
        assert not one.widx.check('...', 'user', 'z', 'member', 'group', 'g')
        with Session(one.engine) as away:
            assert overlay.opened(away, one.store_id) is None
    assert second.check('...', 'user', 'z', 'member', 'group', 'g')
    session.rollback()


def test_the_locks_come_first_and_in_their_order(worlds, count):
    """The row of the source, then the row of the index store, then the first read of the index.
    What was read before the lock could be out of date."""
    w = worlds(DOC)
    store = Store(w.session, 'both', schema=DOC)
    store.add_tuple('group:g#member', 'e', 'doc:d')

    def first(said, *words):
        return next(i for i, sql in enumerate(said) if all(x in sql for x in words))
    lock = ('FOR UPDATE',) if w.engine.dialect.name == 'postgresql' else ('UPDATE',)
    said = count(w, lambda: store.add_tuple('user:a', 'member', 'group:g'))
    source, index = (first(said, *lock, f'zanzibar_{t}') for t in ('schema_record', 'store_v2'))
    reads = [first(said, f'zanzibar_{t}') for t in ('node_v2', 'reach_', 'residue_v2', 'delta_outbox_v2')]
    assert source < index < min(reads), said
    w.session.commit()
    said = count(w, lambda: w.widx.idx.add_edge('...', 'user', 'a', 'member', 'group', 'g'))
    assert first(said, *lock, 'zanzibar_store_v2') < first(said, 'zanzibar_node_v2'), said
    w.session.rollback()


def test_the_lower_layer_works_alone(worlds):
    """A ``ReachabilityIndex`` without a facade, and a processor without a write before it."""
    w = worlds(DOC)
    idx = w.widx.idx
    a, g, d = (idx.node(p, t, n, create_if_missing=True) for p, t, n in (
        ('...', 'user', 'a'), ('member', 'group', 'g'), ('e.0', 'doc', 'd0')))
    idx.add_edge_by_id(a.id, g.id)
    idx.add_edge_by_id(g.id, d.id)
    assert idx.check_reachable_by_id(a.id, d.id)
    idx.remove_edge_by_id(a.id, g.id)
    assert not idx.check_reachable_by_id(a.id, d.id)
    w.session.rollback()

    w.run(*add(*G_D, *(r for _, r in JOIN)))
    want = w.rows()
    assert not w.proc.reconcile('doc', 'view', 'd0')
    w.proc.backfill()
    assert w.rows() == want
    w.session.rollback()


def test_an_id_given_out_again_after_a_savepoint_is_the_new_node(worlds):
    """SQLite gives the id of a node that was rolled back to the next one. Here the session
    lets the old object's values go at the rollback; ``populate_existing`` in
    ``Overlay.create`` is for when it does not (RUN on a bare session, 2026-12-25: the object
    made for 'b' was named 'a')."""
    w = worlds(HEAD, paranoia='off')
    held = []
    for name in 'ab':
        nested = w.session.begin_nested()
        held.append(w.widx.idx.node('...', 'user', name, create_if_missing=True))
        assert name == held[-1].name
        if name == 'a':
            nested.rollback()
    if w.session.get_bind().dialect.name == 'sqlite':
        assert held[0] is held[1]
    w.session.rollback()


def test_a_node_removed_in_the_call_is_found_by_nobody(worlds):
    """Its row goes with the next send, so every query for nodes has to leave it out.
    SABOTAGE 2026-12-25: without ``n.id not in self.dead`` in ``Overlay._select_nodes`` red:
    assert [1, 2] == [2]; without the same in ``names_of_type``: assert ['a', 'b'] == ['b']."""
    w = worlds(HEAD, paranoia='off')
    w.run(*add(bare('a', 'member', 'group:g'), bare('b', 'member', 'group:g')))
    with w.widx.idx._write_call() as m:
        a, b = (w.widx.idx.node('...', 'user', n, create_if_missing=False) for n in 'ab')
        w.widx.remove_tuple('...', 'user', 'a', 'member', 'group', 'g')
        assert m.dead == {a.id: a}
        assert [n.id for n in m.nodes_of('user')] == [b.id]
        assert m.names_of_type('user') == m.names_of_shape('user', '...') == ['b']
        assert m.entity_nodes('user', 'a') == [] and m.find([('...', 'user', 'a', '')]) == {}
        assert m.load_nodes([a.id, b.id]) == {b.id: b} and m.gone([a.id, b.id]) == [a.id]
    w.session.rollback()


# --------------------------------------------------------------------------- #
# Limits and growth
# --------------------------------------------------------------------------- #

def test_one_way_too_many_is_refused_before_anything_is_written(worlds, monkeypatch):
    """Four ways to one document, limit three: each edge alone is allowed, the sum is not."""
    monkeypatch.setattr(core, 'MAX_PATH_COUNT', 3)
    w = worlds(HEAD + 'type doc\n  relations\n    define r: [group#member]\n')
    w.run(*add(*(grant('g', 'member', f'group:h{i}') for i in range(4))))
    w.run(*add(*(grant(f'h{i}', 'r', 'doc:d') for i in range(3))))
    before = w.rows()
    with pytest.raises(PathCountExceeded):
        w.run(*add(grant('h3', 'r', 'doc:d')))
    assert w.rows() == before
    with pytest.raises(PathCountExceeded):
        w.run(*add(bare('a', 'member', 'group:g'), grant('h3', 'r', 'doc:d')))
    assert w.rows() == before


@pytest.mark.parametrize('n', [30, 90])
def test_a_refused_edge_is_not_read_first(worlds, count, n, monkeypatch):
    """The fan-out limit is asked before the rows it is about are read, but for as many as it
    allows, and nothing is written."""
    w = worlds(HEAD + 'type doc\n  relations\n    define r: [group#member]\n', paranoia='off')
    w.run(*add(*(bare(f'u{i}', 'member', 'group:g') for i in range(n)),
               *(grant('h', 'r', f'doc:d{i}') for i in range(n))))
    before = w.rows()
    w.widx.idx.max_closure_fanout = 20
    w.session.expunge_all()
    read = []
    real = Overlay._add
    monkeypatch.setattr(Overlay, '_add', lambda self, rows: real(
        self, [read.append(r) or r for r in rows]))

    def refused():
        with pytest.raises(ClosureFanoutExceeded):
            w.run(('add', grant('g', 'member', 'group:h')))
    said = count(w, refused)
    assert len(said) <= 12 and len(read) <= 21, (len(said), len(read))
    assert w.rows() == before


@pytest.mark.parametrize('broken', [False, True])
def test_a_group_leaves_more_documents_than_memory_holds(worlds, bound, monkeypatch, broken):
    """Through ``Store``, one membership that decides far more pairs than four times the bound, so
    its flips are sent and forgotten before the cascade is over. Broken (the later rounds do not hear
    what was sent, ``_sent_flips_lost``), the documents stay readable: stale ALLOW."""
    w = worlds(DOC, paranoia='off')
    store = Store(w.session, 'large', schema=DOC)
    docs = [f'd{i}' for i in range(60)]
    for d in docs:
        store.add_tuple('group:g#member', 'e', f'doc:{d}')
    store.add_tuple('user:a', 'member', 'group:g')
    held = [sum(store.check('...', 'user', 'a', r, 'doc', d) for d in docs) for r in ('view', 'see')]
    bound(4)
    if broken:
        _sent_flips_lost(monkeypatch)
    store.remove_tuple('user:a', 'member', 'group:g')
    left = [sum(store.check('...', 'user', 'a', r, 'doc', d) for d in docs) for r in ('view', 'see')]
    assert held == [60, 60] and (sum(left) > 0) is broken, left
    w.session.commit()


# --------------------------------------------------------------------------- #
# A pair that goes and comes back in one call
# --------------------------------------------------------------------------- #

MANY, IN_MEMORY = 8, 5                          # a side of ``g`` that is larger than the bound
#: side -> (what is stored, the tuple that goes and comes back, what then asks for that side).
#: ``other`` keeps the node of the pair alive: one that died comes back with another id.
AGAIN = {
    'people': ([*(bare(f'u{i}', 'member', 'group:g') for i in range(MANY)),
                bare('u1', 'member', 'group:other')],
               bare('u1', 'member', 'group:g'), grant('g', 'e', 'doc:d0')),
    'documents': ([*(grant('g', 'e', f'doc:d{i}') for i in range(MANY)),
                   grant('other', 'e', 'doc:d1')],
                  grant('g', 'e', 'doc:d1'), bare('a', 'member', 'group:g'))}


def _counted_as_new(mp):
    """The fault of 2026-12-25: a pair that came back counted as one the database has not got,
    while its old row was still there."""
    def broken(name, side):
        real = getattr(Overlay, name)

        def size(self, i):
            back = sum(p.again and p.n > 0 for p in getattr(self, f'by_{side}').get(i, {}).values())
            return real(self, i) + (0 if i in getattr(self, f'full_{side}') else back)
        mp.setattr(Overlay, name, size)
    broken('size_into', 'o')
    broken('size_out', 's')


def _old_row_stays(mp):
    real = core.delete_rows
    mp.setattr(core, 'delete_rows', lambda session, table, ids: (
        None if table.name == 'zanzibar_edge_v2' else real(session, table, ids)))


@pytest.mark.parametrize('side', AGAIN)
@pytest.mark.parametrize('route, broken', [
    *((r, None) for r in ('sync', 'async', 'batch')),
    *((r, _old_row_stays) for r in ('sync', 'async', 'batch')),
    # the async route suspends the fan-out limit, and nothing else there asks for the size
    ('sync', _counted_as_new), ('batch', _counted_as_new)],
    ids=lambda x: x if isinstance(x, str) else getattr(x, '__name__', 'right'))
def test_a_tuple_goes_and_comes_back_in_one_batch(worlds, bound, monkeypatch, route, broken, side):
    """``sync``: a ``Store`` in sync mode writes once more and catches up with an async one on the
    way. ``async``: ``catch_up``. ``batch``: the edges in one open call of ``WildcardIndex``."""
    first, back, then = AGAIN[side]
    # the broken delete of edge rows needs a store that has edge rows
    rows = broken is _old_row_stays
    w = worlds(DOC, paranoia='residue', rows=rows and route == 'batch')
    if route == 'batch':
        w.run(*add(*first))
    else:
        store = Store(w.session, 'lags', schema=DOC, sync=False)
        if rows:
            start_in_rows_form(w.session, 'lags')
            w.session.commit()
        for raw in first:
            store.add_tuple(*raw)
        store.catch_up()
    w.session.commit()
    bound(IN_MEMORY)
    if broken:
        broken(monkeypatch)
    last = bare('z', 'e', 'doc:other')

    def write():
        if route == 'batch':
            send(w, remove(back) + add(back, then, last), 'outer')
            return w
        store.remove_tuple(*back)
        for raw in (back, then):
            store.add_tuple(*raw)
        if route == 'async':
            store.add_tuple(*last)
            assert store.catch_up() == 4
        else:
            again = Store(w.session, 'lags', sync=True)
            assert again.lag() == 3
            again.add_tuple(*last)
            assert again.lag() == 0
        w.session.commit()
        w.store_id, w.widx = 'lags', store.widx
        return w
    if broken:
        with pytest.raises(InvariantViolation if broken is _counted_as_new else IntegrityError,
                           match='count mismatch' if broken is _counted_as_new else None):
            write()
        w.session.rollback()
        return
    write()
    w.stored = {*first, then, last}
    fresh = worlds(DOC)
    fresh.run(*add(*sorted(w.stored)))
    assert w.diffs(GRID) == ([], [])
    assert w.rows() == fresh.rows()


def test_what_is_counted_does_not_depend_on_what_was_sent(worlds):
    """Three pairs go and come back, one of them goes again. Everything the overlay works out as
    "what the database says, corrected by what waits" is the same before and after it is sent."""
    w = worlds(DOC, paranoia='off')
    w.run(*add(*(bare(f'u{i}', 'member', 'group:g') for i in range(4)),
               *(grant('g', 'e', f'doc:d{i}') for i in range(4)),
               bare('u1', 'member', 'group:other'), grant('other', 'e', 'doc:d1'),
               grant('other', 'e', 'doc:d2')))
    nodes = {(n.predicate, n.name): n.id for n in w.session.execute(select(Node).where(
        Node.store_id == w.store_id)).scalars()}
    g = nodes['member', 'g']

    def said(m):
        asked = {i: m.node(i) for i in nodes.values()}
        return {name: (m.size_into(i), m.size_out(i), m.held_directly(asked[i]),
                       m.names_reached(i, 'doc', 'e')) for name, i in nodes.items()}
    with w.widx.idx._write_call() as m:
        start = said(m)
        assert start['member', 'g'][2] and len(start['member', 'g'][3]) == 4
        for s, o, gone in ((nodes['...', 'u1'], g, False), (g, nodes['e', 'd1'], False),
                           (g, nodes['e', 'd2'], True)):
            for by in (-1, 1, -1) if gone else (-1, 1):
                m.change_direct(s, o, by, False)
                for i in (s, o):
                    m.set_node(m.node(i), by)
        assert m.sends == 0 and not m.full_s and not m.full_o
        waiting = said(m)
        m.send()
        m.forget()
        assert waiting == said(m)
        assert {k: v for k, v in waiting.items() if k != ('member', 'g') and k[1] != 'd2'} == {
            k: v for k, v in start.items() if k != ('member', 'g') and k[1] != 'd2'}
        assert waiting['member', 'g'][3] == ['d0', 'd1', 'd3']
    w.session.rollback()


@pytest.mark.parametrize('size', [40, 7])
def test_no_more_pairs_wait_than_the_bound(worlds, bound, opened, size):
    """One person gains 150 documents of three relations, a chain of edges makes the later ones
    larger, a folder leads to many documents: never more than the bound waits, and the pairs
    that are only read stay within a few times the bound."""
    w = worlds(DOC, paranoia='off')
    w.run(*add(*(grant('g', 'e', f'doc:d{i}') for i in range(150))))
    chain = worlds(HEAD, paranoia='off')
    chain.run(*add(*(bare(f'u{i}', 'member', 'group:g0') for i in range(20))))
    bound(size)
    del opened[:]
    for how in ROUTES:
        send(w, JOIN, how)
        send(w, LEAVE, how)
    links = add(*(grant(f'g{i}', 'member', f'group:g{i + 1}') for i in range(9)))
    send(chain, links, 'outer')
    send(chain, remove(*(r for _, r in links)), 'outer')
    assert 0 < max(m.most_waiting for m in opened) <= size
    assert w.rows() and chain.widx.check('...', 'user', 'u3', 'member', 'group', 'g0')
    assert not chain.widx.check('...', 'user', 'u3', 'member', 'group', 'g9')


FOLDERS = HEAD + '''type folder
  relations
    define v: [user]
    define no: [user]
    define view: v but not no
type doc
  relations
    define r: [folder#view]
'''
UPWARDS = HEAD + '''type page
  relations
    define up: [page]
    define v: [user]
    define no: [user]
    define view: (v or view from up) but not no
'''
A_VIEWS, A_TOP = bare('a', 'v', 'folder:f'), bare('a', 'v', 'page:top')

def test_little_is_read_and_held_whatever_the_edge(worlds, bound, opened, monkeypatch):
    """600 people, objects or pages behind one edge at a bound of 100. A refused edge reads no
    pair, also after an edge that went before it; the rest hold about four times the bound."""
    read = [0]
    real = Overlay._add

    def add_(self, rows):
        rows = list(rows)
        read[0] += len(rows)
        real(self, rows)
    monkeypatch.setattr(Overlay, '_add', add_)
    n, got = 600, {}

    def measured(name, w, ops, refused=False):
        del opened[:]
        read[0] = 0
        with pytest.raises(ClosureFanoutExceeded) if refused else nullcontext():
            w.run(*ops)
        got[name] = max(m.most_held for m in opened)
        assert not refused or read[0] == 0, name
    flat = HEAD + 'type doc\n  relations\n    define r: [group#member]\n'
    crowd, wide, deep = (worlds(s, paranoia='off') for s in (flat, flat, UPWARDS))
    crowd.run(*add(*(bare(f'u{i}', 'member', 'group:g') for i in range(n))))
    wide.run(*add(bare('a', 'member', 'group:g'), *(grant('g', 'r', f'doc:d{i}') for i in range(n))))
    deep.run(*add(*(('...', 'page', f'p{(i - 1) // 3}' if i else 'top', 'up', 'page', f'p{i}')
                    for i in range(n))))
    bound(100)
    small, large = bare('z', 'member', 'group:h'), grant('g', 'r', 'doc:d')
    crowd.widx.idx.max_closure_fanout = n // 2
    measured('refused', crowd, add(large), refused=True)
    measured('refused after a small one', crowd, add(small, large), refused=True)
    crowd.widx.idx.max_closure_fanout = 10 ** 6
    measured('accepted after a small one', crowd, add(small, large))
    measured('the last person leaves', wide, remove(bare('a', 'member', 'group:g')))
    measured('pages below one', deep, add(A_TOP))
    measured('and back', deep, remove(A_TOP))
    assert max(got.values()) <= 500, got


def test_one_grant_less_does_not_read_the_others(worlds, opened, monkeypatch):
    """A group with a blocked member has ``e`` on 60 documents and loses it on one. The other 59
    residues name the group and the member too, and whether one does is all that is asked."""
    w = worlds(DOC, paranoia='off')
    grants = [grant('g', 'e', f'doc:d{i}') for i in range(60)]
    w.run(*add(bare('a', 'member', 'group:g'), *grants,
               *(bare('a', 'no', f'doc:d{i}') for i in range(60))))
    assert w.session.execute(select(func.count()).select_from(Residue).where(
        Residue.store_id == w.store_id)).scalar_one() >= 60
    w.session.expunge_all()
    del opened[:]
    named = []
    real = Overlay._recorders_stored
    monkeypatch.setattr(Overlay, '_recorders_stored', lambda self, ids: [
        named.append(row) or row for row in real(self, ids)])
    w.run(*remove(grants[7]))
    read = (max(m.most_held for m in opened), max(len(m.records) for m in opened), len(named))
    assert read[0] <= 10 and read[1] <= 3 and read[2] <= 3, read


def test_the_people_of_a_large_edge_are_read_through_their_index(worlds, bound, monkeypatch):
    """The database may not walk the pairs of the whole store for them. Asked of SQLite without
    statistics, where the prototype did."""
    w = worlds(HEAD + 'type doc\n  relations\n    define r: [group#member]\n', paranoia='off',
               rows=True)                       # the statement and the index are the rows'
    w.run(*add(*(bare(f'u{i}', 'member', 'group:g') for i in range(30))))
    bound(5)
    said = []
    hook = lambda conn, cur, sql, params, *_: said.append((sql, params))
    event.listen(w.engine, 'before_cursor_execute', hook)
    try:
        w.run(('add', grant('g', 'r', 'doc:d')))
    finally:
        event.remove(w.engine, 'before_cursor_execute', hook)
    reads = [(sql, p) for sql, p in said if sql.startswith('SELECT zanzibar_edge_v2.subject_id, '
                                                           'zanzibar_edge_v2.indirect_edge_count')]
    assert reads
    if w.engine.dialect.name != 'sqlite':
        w.session.rollback()
        return                                  # its plan needs a store of a real size
    raw = w.session.connection().connection.driver_connection
    for sql, params in reads:
        plan = ' '.join(r[3] for r in raw.execute('explain query plan ' + sql, params))
        assert 'ix_zanzibar_edge_v2_store_object (store_id=? AND object_id=?)' in plan, plan
    w.session.rollback()


#: name -> (schema, tuples for a size, the write whose statements are counted)
GROWTH = {
    'one person, many documents': (
        DOC, lambda n: [grant('g', 'e', f'doc:d{i}') for i in range(n)], JOIN[0][1]),
    'one document of a group with many': (
        DOC, lambda n: [*(grant('g', 'e', f'doc:d{i}') for i in range(n)),
                        *(bare('u', 'no', f'doc:d{i}') for i in range(n))],
        grant('g', 'e', 'doc:new')),
    'many people on one document': (
        DOC, lambda n: [bare(f'u{i}', 'e', 'doc:d') for i in range(n)], bare('a', 'e', 'doc:d')),
    'a folder that leads to many documents': (
        FOLDERS, lambda n: [('view', 'folder', 'f', 'r', 'doc', f'd{i}') for i in range(n)],
        A_VIEWS),
    'many pages below one': (
        UPWARDS, lambda n: [('...', 'page', 'top', 'up', 'page', f'p{i}') for i in range(n)],
        A_TOP),
}


@pytest.mark.parametrize('rows', [False, True], ids=['sets', 'rows'])
@pytest.mark.parametrize('name', GROWTH)
def test_the_statements_do_not_grow_with_the_rows(worlds, count, name, rows):
    """How many statements one write takes does not depend on how many rows it moves."""
    schema, tuples, raw = GROWTH[name]
    said = {}
    for n in (6, 60):
        w = worlds(schema, paranoia='off', rows=rows)
        w.run(*add(*tuples(n)))
        for how in ('outer', 'public'):
            w.session.expunge_all()
            said[n, how] = [len(count(w, lambda w=w, op=op, how=how: send(w, [(op, raw)], how)))
                            for op in ('add', 'remove')]
    pins = STATEMENTS if rows else STATEMENTS_ON_SETS
    assert said[6, 'outer'] == said[60, 'outer'] == pins[name], said
    assert said[6, 'public'] == said[60, 'public'], said


#: Statements of the write and of its undo as one call, the commit not counted. The same on
#: SQLite and PostgreSQL. A larger number is a read that was not declared or a second send.
#: Two adds went down on 2026-12-26 (from 22 and 27): a key that gains an edge is no longer
#: asked whether its node can be collected (``blocks.py::_write``). "Many pages below one" went
#: from 31 to 30 on 2026-12-28: its component is solved by depth levels (TK-383).
STATEMENTS_ON_SETS = {
    'one person, many documents': [32, 41],
    'one document of a group with many': [40, 43],
    'many people on one document': [33, 41],
    'a folder that leads to many documents': [47, 53],
    'many pages below one': [51, 51],
}
#: The same on rows.
STATEMENTS = {
    'one person, many documents': [19, 22],
    'one document of a group with many': [23, 29],
    'many people on one document': [20, 26],
    'a folder that leads to many documents': [26, 30],
    'many pages below one': [30, 31],
}
