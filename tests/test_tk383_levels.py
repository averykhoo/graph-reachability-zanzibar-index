"""A recursive component is solved in depth levels, the keys of one level evaluated together as
blocks (TK-383, ``graphindex/processor.py::DeltaProcessor._solve_scc``): the rows and the outbox
of the one-key-at-a-time solve (``tests/one_at_a_time.py``), the answers of ``tests/oracle.py``,
and a count of keys read that grows with the keys and not with their square.
"""
from __future__ import annotations

from contextlib import closing
from types import MethodType

import pytest

from tests import cascade_world as cw
from tests import test_tk349_ordered_solve as worlds
from tests import test_tk383_outbox_chunks as ch
from tests.cascade_world import World, bare
from tests.dbengine import rdbms_dsn, rdbms_required
from tests.one_at_a_time import per_key_solve_scc
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import blocks, overlay
from zanzibar.graphindex.cascade_mark import CascadeNotRun
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple


def _wide(schema, pages, users, rng):
    """A tree with several pages under one, so that a level holds several keys, and a few
    grants at the top that flow down it."""
    root, *rest = pages
    under = [(rest[0], root), (rest[1], root), (rest[2], root), (rest[3], rest[0])]
    if schema is worlds.NEST:
        out = [('view', 'page', parent, 'view', 'page', child) for child, parent in under]
        return [*out, bare('*', 'ok', f'page:{root}'),
                *[bare('*', 'ok', f'page:{p}') for p in rest],
                bare(users[0], 'view', f'page:{root}')]
    out = [worlds.up(child, parent) for child, parent in under]
    if schema is worlds.GATED:
        out += [bare('*', 'ok', f'page:{p}') for p in pages]
    rel = 'editor' if schema is worlds.MIXED else 'entry'
    return [*out, bare(users[0], rel, f'page:{root}'), bare(users[1], 'member', 'group:g'),
            worlds.member_of('g', rel, f'page:{root}')]


def _compare(engine, schema, seed, *, sets, sync, bound, steps):
    """One history on three stores: the shipped solve, the per-key solve, and the shipped one
    at ``bound`` pairs in memory (pieces cut, chunks short). Returns ``(writes, batches the
    levels evaluated)``."""
    stores = {who: ch._Stored(engine, schema, f'{who}{seed}', sets=sets, sync=sync,
                              chunk=ch.WHOLE)
              for who in ('levels', 'perkey', 'small')}
    queries = [q for q in worlds.grid(schema, ch.PAGES, ch.USERS)]
    done, together = 0, []
    real = DeltaProcessor._evaluate_stratum

    def spy(self, scopes):
        if any(self.compiled.plans[k[:2]].scc is not None for k in scopes):
            together.append(len(scopes))
        return real(self, scopes)

    try:
        for op, raw, have in ch._history(schema, seed, steps, start=_wide):
            got = {}
            for who, store in stores.items():
                with pytest.MonkeyPatch.context() as mp:
                    if who == 'perkey':
                        mp.setattr(DeltaProcessor, '_solve_scc', per_key_solve_scc)
                    elif who == 'small':
                        mp.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
                        store.chunk = bound
                    else:
                        mp.setattr(DeltaProcessor, '_evaluate_stratum', spy)
                    got[who] = store.apply(op, raw)
            assert len(set(got.values())) == 1, (seed, done, op, raw, got)
            if got['levels'] != 'ok':
                (have.remove if op == 'add' else have.append)(raw)
                continue
            done += 1
            states = {who: s.state() for who, s in stores.items()}
            assert states['levels'] == states['perkey'], (seed, done, op, raw)
            assert states['small'][0] == states['perkey'][0], (seed, done, op, raw)
            oracle = Oracle(schema, [OracleTuple(*t) for t in have])
            wrong = [q for q in queries if stores['small'].store.check(*q) != oracle.check(*q)]
            stores['small'].session.rollback()
            assert not wrong, (seed, done, op, raw, wrong[:5])
        return done, together
    finally:
        for s in stores.values():
            s.session.close()


#: schema -> the seed of its history
SEEDS = {'view': 3, 'gated': 4, 'mixed': 5, 'nest': 6}


@pytest.mark.parametrize('sets', [False, True], ids=['rows', 'sets'])
@pytest.mark.parametrize('sync', [True, False], ids=['sync', 'async'])
@pytest.mark.parametrize('name', SEEDS)
def test_the_levels_leave_what_the_per_key_solve_leaves(name, sync, sets):
    done, together = _compare(cw._memory_engine(None), ch.SCHEMAS[name], SEEDS[name],
                              sets=sets, sync=sync, bound=12, steps=20)
    assert done >= 18
    assert max(together, default=0) > 1             # levels of more than one key were reached


def test_the_levels_on_the_database_of_the_run(tmp_path):
    done, _together = _compare(cw.engine_for(tmp_path), worlds.VIEW, 7, sets=True, sync=True,
                               bound=12, steps=10)
    assert done >= 10


# --------------------------------------------------------------------------- #
# Directed worlds, each broken rule
# --------------------------------------------------------------------------- #

def _all_one_level(self, graph):
    return [self._scc_parts(graph)]


def _nothing_said_to_have_changed(self, scopes):
    blocks.evaluate(self, self._overlay(), scopes)
    return set()


def _a_cycle_taken_as_a_tree(self, graph):
    return [[([k], False) for part, _cyclic in level for k in part]
            for level in _LEVELS(self, graph)]


_LEVELS = DeltaProcessor._scc_levels

#: rule broken -> (method, what takes its place, a world of ``test_tk349_ordered_solve.CASES``
#: that needs it, what is seen there). RUN 2026-12-28, SQLite
BROKEN = {
    'two depths in one batch': (
        '_scc_levels', _all_one_level, 'two waiting pages on one path', None),
    'a change not reported by the blocks': (
        '_evaluate_stratum', _nothing_said_to_have_changed,
        'a person leaves the top of a tree', None),
    'a cycle batched as acyclic': (
        '_scc_levels', _a_cycle_taken_as_a_tree, 'everyone leaves a cycle', None),
}


@pytest.mark.parametrize('rule', BROKEN)
def test_each_broken_rule_of_the_levels_is_seen(tmp_path, rule):
    """SABOTAGE, permanent: the three of ``BROKEN``. RUN 2026-12-28: ``_solve_scc(0)`` (the
    read-after violation), ``(6, 0)`` and ``_solve_scc(0)``.

    Run once, one line of ``blocks.py`` changed in a copy of the tree, each red in
    ..._leave_what_the_per_key_solve_leaves (the rows differ from the per-key solve's):
    ``changed`` taken from recorded usersets only; a change of the residue not counted;
    a change of an edge not counted. Only the last piece reporting its changes: red in
    ..._tells_the_readers_of_every_piece and in no random history."""
    method, broken, world, seen = BROKEN[rule]
    got = worlds.run_case(tmp_path, world,
                          lambda proc: setattr(proc, method, MethodType(broken, proc)))
    assert got != (0, 0), got
    assert seen is None or got == seen, got


# --------------------------------------------------------------------------- #
# The audit judges what the blocks wrote
# --------------------------------------------------------------------------- #

_SOLVE, _EVALUATE = DeltaProcessor._solve_scc, DeltaProcessor._evaluate_stratum


def _stale_by_the_blocks(monkeypatch):
    """``a`` is let in at a root two pages deep and put out again, with blocks that forget to
    take an edge away (they stay broken for the audit)."""
    real = DeltaProcessor._decide_piece

    def forgets(self, piece):
        changes = real(self, piece)
        for change in changes:
            change.remove = []
        return changes

    w = World(cw._memory_engine(None), WIDE, paranoia='off')
    entry = bare('a', 'entry', 'page:root')
    w.run(('add', worlds.up('c', 'root')), ('add', worlds.up('d', 'c')), ('add', entry))
    monkeypatch.setattr(DeltaProcessor, '_decide_piece', forgets)
    w.run(('remove', entry))
    stale, denied = w.diffs([('...', 'user', 'a', 'view', 'page', p) for p in ('root', 'c', 'd')])
    assert (len(stale), denied) == (3, [])
    return w


def test_the_audit_sees_what_the_blocks_wrote_wrong(monkeypatch):
    """Sabotage (2026-12-28): ``_audit_scc`` calling ``_solve_scc`` without ``judge`` -> ``1
    failed``, ``Failed: DID NOT RAISE <class '...InvariantViolation'>``."""
    with closing(_stale_by_the_blocks(monkeypatch)) as w:
        with pytest.raises(InvariantViolation, match='least fixpoint'):
            w.audit()


def test_the_audit_takes_no_depth_level(monkeypatch):
    """Sabotage (2026-12-28): the ``judge`` walk taken by ``_scc_levels`` -> ``1 failed``,
    ``AssertionError: the audit went by levels``."""
    with closing(_tree(cw._memory_engine(None), 'g')) as w:
        w.run(('add', bare('a', 'entry', 'page:root')))

        def by_levels(self, graph):
            raise AssertionError('the audit went by levels')

        monkeypatch.setattr(DeltaProcessor, '_scc_levels', by_levels)
        w.audit()


def test_an_audit_through_the_blocks_passes_over_what_they_wrote_wrong(monkeypatch):
    """SABOTAGE, permanent: the same store, the audit's solve made to go level by level."""
    def through_the_blocks(self, sid, scheduled, *, judge=False):
        _SOLVE(self, sid, scheduled)

    with closing(_stale_by_the_blocks(monkeypatch)) as w:
        monkeypatch.setattr(DeltaProcessor, '_solve_scc', through_the_blocks)
        w.audit()


# --------------------------------------------------------------------------- #
# How many keys are read
# --------------------------------------------------------------------------- #

WIDE = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define entry: [user]
    define blocked: [user]
    define view: (entry or view from parent) but not blocked
'''


def _every_waiting_key_again(self, scopes):
    keys, changed = list(scopes), set()
    for i in range(len(keys)):
        changed |= _EVALUATE(self, dict.fromkeys(keys[i:]))
    return changed


def _keys_read(pages, *, quadratic):
    """A person is let in at the root of ``pages`` pages under it, at a bound of 10 pairs:
    the number of keys handed to the two readers of operands."""
    asked = []
    real_read, real_declare = blocks._read, DeltaProcessor._declare

    def read(proc, m, scopes, **kw):
        asked.append(len(scopes))
        return real_read(proc, m, scopes, **kw)

    def declare(self, group, **kw):
        asked.append(len(group))
        return real_declare(self, group, **kw)

    with closing(World(cw._memory_engine(None), WIDE, paranoia='off')) as w:
        w.run(*[('add', worlds.up(f'c{i}', 'root')) for i in range(pages)])
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(overlay, 'PAIRS_IN_MEMORY', 10)
            mp.setattr(blocks, '_read', read)
            mp.setattr(DeltaProcessor, '_declare', declare)
            if quadratic:
                mp.setattr(DeltaProcessor, '_evaluate_stratum', _every_waiting_key_again)
            w.run(('add', bare('a', 'entry', 'page:root')))
        assert w.widx.check('...', 'user', 'a', 'view', 'page', f'c{pages - 1}')
    return sum(asked)


def test_the_keys_read_grow_with_the_keys_and_not_with_their_square():
    """SABOTAGE, permanent, the second assertion: a solve that hands the reader every key
    still waiting before each one (``_every_waiting_key_again``) is over ten times the
    bound at 80 pages."""
    for pages in (20, 80):
        assert _keys_read(pages, quadratic=False) <= 3 * (pages + 1), pages
    assert _keys_read(80, quadratic=True) > 10 * 81


# --------------------------------------------------------------------------- #
# A write cut off inside a level
# --------------------------------------------------------------------------- #

def _tree(engine, store_id):
    w = World(engine, WIDE, store_id=store_id, paranoia='residue')
    w.run(*[('add', worlds.up(f'c{i}', 'root')) for i in range(6)],
          *[('add', worlds.up(f'd{i}', f'c{i}')) for i in range(6)])
    return w


def test_a_level_cut_into_pieces_tells_the_readers_of_every_piece(monkeypatch):
    """At a bound of one pair each key of a level is a piece of its own."""
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', 1)
    with closing(_tree(cw._memory_engine(None), 'g')) as w:
        w.run(('add', bare('a', 'entry', 'page:root')))
        assert w.diffs([('...', 'user', 'a', 'view', 'page', f'{c}{i}')
                        for c in 'cd' for i in range(6)]) == ([], [])


def _cut(monkeypatch, at, exc):
    """Raise ``exc`` at the ``at``-th batch of derived edges."""
    real, calls = DeltaProcessor._write_derived_people, []

    def cut(self, people, key, add):
        calls.append(key)
        if len(calls) == at:
            raise exc
        return real(self, people, key, add)
    monkeypatch.setattr(DeltaProcessor, '_write_derived_people', cut)
    return calls


@pytest.mark.parametrize('exc', [KeyboardInterrupt(), RuntimeError('cut')],
                         ids=['interrupt', 'error'])
def test_a_write_cut_inside_a_level_is_rolled_back_whole(monkeypatch, exc):
    grant = ('add', bare('a', 'entry', 'page:root'))
    with closing(_tree(cw._memory_engine(None), 'g')) as w:
        before = w.rows(), w.outbox()
        w.session.rollback()
        with monkeypatch.context() as mp:
            calls = _cut(mp, 5, exc)                 # root, then 4 of the 6 of the level below
            with pytest.raises(type(exc)):
                w.run(grant)
            assert len(calls) == 5
        assert (w.rows(), w.outbox()) == before
        w.session.rollback()
        w.run(grant)
        assert w.diffs([('...', 'user', 'a', 'view', 'page', p)
                        for p in ('root', 'c0', 'c5', 'd0', 'd5')]) == ([], [])


def test_a_write_cut_inside_a_level_cannot_be_committed(monkeypatch):
    with closing(_tree(cw._memory_engine(None), 'g')) as w:
        wm = outbox_watermark(w.session, 'g')
        for d in w.rs.apply(RelationalTriple(Entity('user', 'a'), 'entry', Entity('page', 'root'),
                                             Ellipsis)):
            w.widx.add_tuple('...', d.subject.type, d.subject.name, d.relation, d.object.type,
                             d.object.name)
        with monkeypatch.context() as mp:
            _cut(mp, 3, RuntimeError('cut'))
            with pytest.raises(RuntimeError):
                w.proc.run_cascade(wm)
        with pytest.raises(CascadeNotRun):
            w.session.commit()
        w.session.rollback()


if rdbms_dsn() is None and not rdbms_required():
    del test_the_levels_on_the_database_of_the_run
