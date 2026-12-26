"""A failure part way through an edge, or through a send, is remembered for the rest of the
write call, also by a caller that catches it and writes on (TK-349,
``src/zanzibar/graphindex/overlay.py``).

``Overlay.partial`` (an edge is not finished) and ``Overlay.torn`` (one change of memory is not)
used to be put back to False by the next change that succeeded, so a call that had caught the
failure sent and committed half an edge. No code of the library catches and carries on inside an
open call; this needs ``WildcardIndex``'s owner to do it.

Refusals are another thing: they are raised before anything changes, so the call goes on.

SABOTAGE, permanent in ``test_the_old_rules_commit_half_an_edge``. Run on the code before the
repair, 2026-12-26, the same steps: ``commit taken; (a in h, g#member in h) = (True, False)``.
Run once each on a copy of the tree, the same day: ``wildcard.py`` refuses nothing on a size
refusal -> ``2 failed``: ``DID NOT RAISE InterruptedWrite``; a torn change forgotten by
``change_block`` or ``clear_block`` -> ``2 failed`` each: ``DID NOT RAISE any of
(InterruptedWrite, InvariantViolation)``.
"""

import contextlib

import pytest

from tests.cascade_world import World, bare, engine_for
from zanzibar._interrupt import InterruptedWrite
from zanzibar.graphindex import core
from zanzibar.graphindex.core import ClosureFanoutExceeded, PathCountExceeded
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.overlay import Overlay
from zanzibar.schema import AdmissionRejected

SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
'''
G_IN_H = ('member', 'group', 'g', 'member', 'group', 'h')
BEFORE = [bare('a', 'member', 'group:g'), bare('a', 'member', 'group:k'), G_IN_H]
EVERY = [(*s, 'member', 'group', o) for s in
         (('...', 'user', 'a'), ('...', 'user', 'z'), ('member', 'group', 'g')) for o in 'ghk']


@pytest.fixture
def world(tmp_path):
    w = World(engine_for(tmp_path), SCHEMA)
    w.run(*(('add', raw) for raw in BEFORE))
    yield w
    w.close()


#: where the failure lands -> the method of ``Overlay`` that fails, once
WHERE = {
    'between two steps of an edge': 'change_block',
    'inside one change of memory': '_set',
    'inside a send': '_insert_edges',
}


def _fail_once(mp, name):
    real, done = getattr(Overlay, name), []

    def once(self, *a):
        if not done:
            done.append(1)
            raise RuntimeError('cut')
        return real(self, *a)
    mp.setattr(Overlay, name, once)


def _catch_and_write_on(w, mp, where):
    """Leave ``g`` and ``h``, fail half way, catch it inside the open call, make another edge,
    commit. True: the commit was taken."""
    _fail_once(mp, WHERE[where])
    try:
        with w.widx.idx._write_call() as m:
            with pytest.raises(RuntimeError, match='cut'):
                if where == 'inside a send':
                    w.widx.add_tuple('...', 'user', 'y', 'member', 'group', 'k')
                    m.send()
                else:
                    w.widx.remove_tuple('member', 'group', 'g', 'member', 'group', 'h')
            w.widx.add_tuple('...', 'user', 'z', 'member', 'group', 'k')
        w.session.commit()
    except (InterruptedWrite, InvariantViolation):
        w.session.rollback()
        return False
    return True


@pytest.mark.parametrize('where', WHERE)
def test_a_caught_failure_keeps_the_call_refused(world, monkeypatch, where):
    assert not _catch_and_write_on(world, monkeypatch, where)
    assert world.diffs(EVERY) == ([], [])
    world.run(('add', bare('z', 'member', 'group:h')))              # the session writes on
    assert world.diffs(EVERY) == ([], [])


def test_the_old_rules_commit_half_an_edge(world, monkeypatch):
    @contextlib.contextmanager
    def one_change(self):
        self.partial = True
        yield
        self.partial = False
    monkeypatch.setattr(Overlay, 'one_change', one_change)
    assert _catch_and_write_on(world, monkeypatch, 'between two steps of an edge')
    world.stored = {*BEFORE, bare('z', 'member', 'group:k')}
    assert world.diffs(EVERY) != ([], [])


def _cap(w, mp):
    w.widx.idx.max_closure_fanout = 1
    return ClosureFanoutExceeded, lambda: w.widx.add_tuple(
        'member', 'group', 'h', 'member', 'group', 'k')


def _paths(w, mp):
    mp.setattr(core, 'MAX_PATH_COUNT', 1)          # a second way from ``a`` to ``h``
    return PathCountExceeded, lambda: w.widx.add_tuple(
        '...', 'user', 'a', 'member', 'group', 'h') or w.widx.add_tuple(
        'member', 'group', 'k', 'member', 'group', 'h')


def _not_there(w, mp):
    return AdmissionRejected, lambda: w.widx.remove_tuple(
        '...', 'user', 'a', 'member', 'group', 'h')


@pytest.mark.parametrize('savepoint', [False, True])
@pytest.mark.parametrize('refusal', [_cap, _paths, _not_there])
def test_a_refusal_leaves_the_call_and_a_savepoint_usable(world, monkeypatch, refusal,
                                                          savepoint):
    """A refused edge, rolled back to a savepoint: what follows is committed. So it is after an
    ``AdmissionRejected`` caught inside the open call. A SIZE refusal caught there stands until
    a rollback (TK-357): the next write and the commit are refused."""
    stands = not savepoint and refusal is not _not_there
    with monkeypatch.context() as mp:
        kind, refused = refusal(world, mp)

        def write_on():
            world.widx.idx.max_closure_fanout = 0
            mp.setattr(core, 'MAX_PATH_COUNT', 2 ** 31)
            world.widx.add_tuple('...', 'user', 'z', 'member', 'group', 'k')
        if savepoint:
            nested = world.session.begin_nested()
            with pytest.raises(kind):
                refused()
            nested.rollback()
            write_on()
        else:
            with world.widx.idx._write_call():
                with pytest.raises(kind):
                    refused()
                if stands:
                    with pytest.raises(InterruptedWrite):
                        write_on()
                else:
                    write_on()
    if stands:
        with pytest.raises(InterruptedWrite):
            world.session.commit()
        world.session.rollback()
        assert world.diffs(EVERY) == ([], [])
        return
    world.session.commit()
    assert world.widx.check('...', 'user', 'z', 'member', 'group', 'k')
    if refusal is not _paths:       # (its first edge, the one that fits, stands)
        world.stored = {*BEFORE, bare('z', 'member', 'group:k')}
        assert world.diffs(EVERY) == ([], [])


#: the changes of memory -> how one is made on the pairs of ``g`` and ``h``
CHANGES = {
    'change_direct': lambda m, s, o: m.change_direct(s, o, 1, False),
    'change_block': lambda m, s, o: m.change_block([(s, 1)], [(o, 1)], 1),
    'clear_block': lambda m, s, o: m.clear_block([s], [o]),
}


@pytest.mark.parametrize('later', CHANGES)
@pytest.mark.parametrize('cut', ['change_block', 'clear_block'])
def test_a_later_change_does_not_forget_a_torn_one(world, monkeypatch, cut, later):
    """The overlay is driven directly: no public route cuts one of these and goes on."""
    node = world.widx._get_concrete
    a, z = (node('...', 'user', 'a').id, node('...', 'user', 'a').id)
    g, h = node('member', 'group', 'g').id, node('member', 'group', 'h').id
    with pytest.raises((InterruptedWrite, InvariantViolation)):
        with world.widx.idx._write_call() as m:
            with monkeypatch.context() as mp, pytest.raises(RuntimeError, match='cut'):
                _fail_once(mp, '_set')
                CHANGES[cut](m, a, h)
            assert m.torn
            CHANGES[later](m, z, g)
    with pytest.raises(InterruptedWrite):
        world.session.commit()
    world.session.rollback()
    assert world.diffs(EVERY) == ([], [])
