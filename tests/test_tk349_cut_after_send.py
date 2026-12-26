"""A write that fails in the middle of an edge, after a part of it was sent, is never committed
(TK-349, ``src/zanzibar/graphindex/overlay.py``).

An edge is several changes: the direct edge, the paths through it, the counts of its two nodes.
A failure between two of them must leave the commit refused, and ``Overlay.partial`` is what says
so, to two readers. When the edge did not fit the bound, its first changes are sent already and
nothing waits in memory: ``Overlay.waiting`` must count ``partial``. When everything still waits,
the handler of ``write_call`` must not send it, or nothing waits afterwards either; there
``waiting`` and the handler each cover for the other.

The smallest world: user ``a`` is in group ``g``, and the members of ``g`` join, or leave, group
``h``. The other two writes that mark their steps the same way (a node is removed; many subjects
are written at once) have a world each. The failure is an ordinary exception out of the call; a
commit after it must raise ``InterruptedWrite``. An interrupt would not show the rule: it is
refused a second way (``zanzibar/_interrupt.py``). Each ``RULES`` entry takes a rule out, and
``WRONG`` states the answers
that then get committed. The last two tests pin what else ``waiting`` must count.
"""

import contextlib
import inspect
from dataclasses import dataclass, replace

import pytest
from sqlmodel import select

from tests.cascade_world import World, bare, engine_for
from tests.wildcard_helpers import assert_wildcard_invariants
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import core, overlay
from zanzibar.graphindex.models import Node
from zanzibar.graphindex.overlay import Overlay

GROUPS = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
'''
A_IN_G = bare('a', 'member', 'group:g')
A_IN_K = bare('a', 'member', 'group:k')                     # keeps the node of ``a`` alive
B_IN_K = bare('b', 'member', 'group:k')
G_IN_H = ('member', 'group', 'g', 'member', 'group', 'h')   # ``group:g#member member group:h``
A_IN_H, B_IN_H = bare('a', 'member', 'group:h'), bare('b', 'member', 'group:h')
A, B = ('...', 'user', 'a'), ('...', 'user', 'b')
G = ('member', 'group', 'g')
EVERY = [(*s, 'member', 'group', o) for s in (A, B, G) for o in 'ghk']


def _join(w):
    w.widx.add_tuple(*G, 'member', 'group', 'h')


def _leave(w):
    w.widx.remove_tuple(*G, 'member', 'group', 'h')


def _remove_the_node(w):
    w.widx.remove_node('member', 'group', 'g')


def _two_join(w):
    """The write of many subjects to one object, which the delta processor uses."""
    people = [w.widx.idx.node('...', 'user', u, create_if_missing=False) for u in 'ab']
    assert w.widx._write_people(people, 'member', 'group', 'h', True)


@dataclass(frozen=True)
class Write:
    before: list                # the tuples stored
    call: object                # the write that fails
    step: tuple                 # (method, its n-th call): a later step of the same edge
    after: list                 # the tuples it would have left
    asked: tuple                # two subjects: are they members of h


WRITES = {
    # joining: the paths through the new edge come first, the edge itself last
    'g joins h': Write([A_IN_G], _join, ('change_direct', 1), [A_IN_G, G_IN_H], (A, G)),
    # leaving: the edge goes first, the paths through it after
    'g leaves h': Write([A_IN_G, A_IN_K, G_IN_H], _leave, ('change_block', 1),
                        [A_IN_G, A_IN_K], (A, G)),
    # ``ReachabilityIndex._remove_node_unsafe``: the paths through the node, then its own rows
    'the group g is removed': Write([A_IN_G, A_IN_K, G_IN_H], _remove_the_node,
                                    ('clear_block', 1), [A_IN_K], (A, G)),
    # ``_change_edges_from_unreached``: one subject after the other, then their counts
    'a and b join h at once': Write([A_IN_K, B_IN_K], _two_join, ('change_direct', 2),
                                    [A_IN_K, B_IN_K, A_IN_H, B_IN_H], (A, B)),
}
#: Where the failure lands: bound -> (sends before it, whether rows still wait at it). With the
#: small bound, right after the first send inside the edge; else at the step ``Write.step``.
SENT = {'sent in pieces': (1, 1, False), 'all waits': (50_000, 0, True)}


@pytest.fixture
def world(tmp_path):
    w = World(engine_for(tmp_path), GROUPS)
    yield w
    w.close()


def _fail_in_the_edge(mp, step, outside=False):
    """Raise inside an edge: with a ``step`` ``(method, n)``, instead of the ``n``-th call of
    ``Overlay.<method>``; without one, right after the first ``send`` made inside the edge.
    Returns ``(sends, rows wait)`` as they were then. ``outside``: the edge has ended by then, as
    if the failing step stood after its ``one_change``."""
    seen, send, calls = [], Overlay.send, []

    def cut(self):
        seen.append((self.sends, self._rows_wait))
        if outside:
            self.partial = False
        raise RuntimeError('cut')

    def send_then_cut(self):
        sent = self.sends
        send(self)
        if self.partial and self.sends > sent:
            cut(self)
    if step is None:
        mp.setattr(Overlay, 'send', send_then_cut)
    else:
        name, at = step
        real = getattr(Overlay, name)

        def nth(self, *a):
            calls.append(1)
            if len(calls) == at:
                cut(self)
            return real(self, *a)
        mp.setattr(Overlay, name, nth)
    return seen


def _answers(w, write):
    """What the store says: is each of the two ``asked`` subjects a member of h."""
    return tuple(w.widx.check(*s, 'member', 'group', 'h') for s in WRITES[write].asked)


def _cut(w, mp, spec, size, outside=False):
    """Make ``spec``, fail it half way and commit all the same. True: the commit was taken."""
    bound, sends, rows_wait = SENT[size]
    w.run(*(('add', raw) for raw in spec.before))
    mp.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
    with pytest.MonkeyPatch.context() as cut:
        seen = _fail_in_the_edge(cut, None if sends else spec.step, outside)
        with pytest.raises(RuntimeError, match='cut'):
            spec.call(w)
    assert seen == [(sends, rows_wait)], 'the failure did not land where meant'
    try:
        w.session.commit()
    except InterruptedWrite:
        w.session.rollback()
        return False
    return True


@pytest.mark.parametrize('size', SENT)
@pytest.mark.parametrize('write', WRITES)
def test_a_write_cut_off_between_two_steps_of_an_edge_is_not_committed(world, monkeypatch,
                                                                       write, size):
    assert not _cut(world, monkeypatch, WRITES[write], size)
    world.stored = set(WRITES[write].before)
    assert world.diffs(EVERY) == ([], [])
    world.run(('add', bare('z', 'member', 'group:h')))              # the session writes on
    assert world.diffs(EVERY) == ([], [])


# --------------------------------------------------------------------------- #
# The rules, taken out
# --------------------------------------------------------------------------- #

def _waiting_ignores_partial(mp):
    mp.setattr(Overlay, 'waiting', property(lambda m: m.torn or m._rows_wait))


def _partial_ends_with_a_failure(mp):
    """``one_change`` with its last line in a ``finally``."""
    @contextlib.contextmanager
    def one_change(self):
        self.partial = True
        try:
            yield
        finally:
            self.partial = False
    mp.setattr(Overlay, 'one_change', one_change)


def _no_one_change(mp):
    """An edge whose steps are not marked as belonging together."""
    mp.setattr(Overlay, 'one_change', lambda self: contextlib.nullcontext())


def _waiting_and_the_handler_ignore_partial(mp):
    """Two rules that cover each other while everything waits: ``write_call`` does not send after
    a failure inside an edge, and ``waiting`` counts ``partial``. Without the first alone the half
    edge is sent and the commit still refused; without the second alone it is not sent, so rows
    wait and the commit is refused. Without both it is sent, nothing waits, and it is taken."""
    _waiting_ignores_partial(mp)
    source = inspect.getsource(inspect.unwrap(overlay.write_call))
    guard = 'if not (m.torn or m.partial):'
    assert source.count(guard) == 1, 'the handler of write_call has changed'
    made = dict(vars(overlay))
    exec(source.replace(guard, 'if not m.torn:'), made)
    mp.setattr(core, 'write_call', made['write_call'])


#: rule -> (how it is taken out, where the failure lands)
RULES = {
    'partial not waited for': (_waiting_ignores_partial, 'sent in pieces'),
    'partial cleared by a failure': (_partial_ends_with_a_failure, 'all waits'),
    'steps not marked': (_no_one_change, 'all waits'),
    'partial seen by neither the handler nor waiting': (
        _waiting_and_the_handler_ignore_partial, 'all waits'),
}
#: write -> the answers that are then committed
WRONG = {
    'g joins h': (True, False),             # a is let in by a write that FAILED, the group is not
    'g leaves h': (True, False),            # the edge is gone, the path of a through it is not
    'the group g is removed': (False, True),        # a is shut out of what g is still in
    'a and b join h at once': (True, False),        # half of the two
}


@pytest.mark.parametrize('write', WRITES)
@pytest.mark.parametrize('rule', RULES)
def test_each_broken_rule_lets_half_an_edge_in(world, monkeypatch, rule, write):
    """SABOTAGE 2026-12-26: the green test above, with each rule taken out of ``overlay.py``
    itself.

        ``waiting`` without ``partial``     4 failed, 4 passed: the four ``sent in pieces``,
                                            AssertionError: assert not True
        ``partial`` cleared in ``finally``  8 failed: AssertionError: assert not True
        ``one_change`` marks nothing        8 failed: assert not True (``all waits``), DID NOT
                                            RAISE RuntimeError (``sent in pieces``: no send is
                                            then seen to fall inside an edge)
        ``waiting`` without ``partial``
        and ``if not m.torn``               8 failed: AssertionError: assert not True
    """
    patch, size = RULES[rule]
    patch(monkeypatch)
    assert _cut(world, monkeypatch, WRITES[write], size), 'commit refused'
    assert _answers(world, write) == WRONG[write]
    # Neither the tuples before the write nor the ones after it give these rows.
    for tuples in (WRITES[write].before, WRITES[write].after):
        world.stored = set(tuples)
        assert world.diffs(EVERY) != ([], [])


#: write -> the call of ``set_node`` that fails: the first of the two counts of an edge, or, of
#: many subjects, the count of the object after those of the subjects
COUNTS = {'g joins h': 1, 'g leaves h': 1, 'a and b join h at once': 3}


@pytest.mark.parametrize('outside', [False, True])
@pytest.mark.parametrize('write', COUNTS)
def test_the_node_counts_are_part_of_the_edge(world, monkeypatch, write, outside):
    """The counts move last, when every row of the closure is right: a failure there must still
    refuse the commit. ``outside`` is the rule taken out.

    SABOTAGE 2026-12-26, the count loop of ``core.py::_add_direct_edge_unsafe`` and the
    ``set_node(target, ...)`` of ``_change_edges_from_unreached`` moved out of their
    ``one_change``: the three ``False`` cases red, ``AssertionError: assert True == False``
    (the commit was taken), the rest of the file green.
    """
    spec = replace(WRITES[write], step=('set_node', COUNTS[write]))
    assert _cut(world, monkeypatch, spec, 'all waits', outside) == outside
    if outside:
        with pytest.raises(AssertionError, match='I13'):
            assert_wildcard_invariants(world.widx)
    else:
        assert_wildcard_invariants(world.widx)
        world.stored = set(spec.before)
        assert world.diffs(EVERY) == ([], [])


def test_the_path_of_a_removed_edge_stays_for_good(world, monkeypatch):
    """What the broken rule leaves behind: ``a`` leaves ``g`` afterwards, no tuple leads to
    ``h`` any more, and ``a`` is still let in."""
    _waiting_ignores_partial(monkeypatch)
    assert _cut(world, monkeypatch, WRITES['g leaves h'], 'sent in pieces')
    world.stored = {A_IN_G, A_IN_K}
    world.run(('remove', A_IN_G))
    assert world.diffs([(*A, 'member', 'group', 'h')]) == ([(*A, 'member', 'group', 'h')], [])


# --------------------------------------------------------------------------- #
# What else can wait alone: a new flag of a node, and a node to delete
# --------------------------------------------------------------------------- #

def _not_counted(mp, what):
    """``_rows_wait`` without ``what``."""
    rows = ('changed', 'flips', 'node_now', 'dead', 'records_changed')
    mp.setattr(Overlay, '_rows_wait',
               property(lambda m: any(getattr(m, name) for name in rows if name != what)))


def _node_g(w):
    w.session.commit()
    return w.session.exec(select(Node).where(
        Node.store_id == w.store_id, Node.type == 'group', Node.name == 'g')).first()


@pytest.mark.parametrize('broken', [False, True])
def test_a_write_that_only_pins_a_node_is_sent(world, monkeypatch, broken):
    """``node(..., implicit=False)`` on a node that is there changes its flag and nothing else,
    so ``_rows_wait`` must count ``node_now``. A pinned node outlives its last edge.

    SABOTAGE 2026-12-26, ``m.node_now`` taken out of ``_rows_wait`` in ``overlay.py``: the
    ``False`` case red, ``AssertionError: None`` (the node went with its last edge)."""
    if broken:
        _not_counted(monkeypatch, 'node_now')
    world.run(('add', A_IN_G))
    world.widx.idx.node('member', 'group', 'g', create_if_missing=False, implicit=False)
    world.session.commit()
    world.run(('remove', A_IN_G))
    kept = _node_g(world)
    assert (kept is None) == broken, kept


@pytest.mark.parametrize('broken', [False, True])
def test_a_write_that_only_deletes_a_node_is_sent(world, monkeypatch, broken):
    """``remove_node`` of a node without an edge leaves nothing to send but its row, so
    ``_rows_wait`` must count ``dead``.

    SABOTAGE 2026-12-26, ``self.dead`` taken out of ``_rows_wait`` in ``overlay.py``: the
    ``False`` case red, ``AssertionError: Node(... name='g', implicit=False ... reference_count=0)``
    (the removed node is still there)."""
    if broken:
        _not_counted(monkeypatch, 'dead')
    world.widx.idx.node('member', 'group', 'g', create_if_missing=True, implicit=False)
    world.session.commit()
    world.widx.remove_node('member', 'group', 'g')
    kept = _node_g(world)
    assert (kept is not None) == broken, kept
