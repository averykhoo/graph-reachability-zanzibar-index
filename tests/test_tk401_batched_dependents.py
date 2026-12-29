"""TK-401: the solve of a recursive component asks for the dependents of a whole changed block
at once (``graphindex/processor.py::DeltaProcessor._scc_wake``).

A reader that is missed is a stale ALLOW. So, on random histories with stars, usersets, object
wildcards, removals, blocks and several tuples in one write: each batched answer is the answer
of a read of that key alone, straight from the database, and the rows and the outbox are those
of the solve that asked key by key.

Sabotage (on SQLite, one line of the shipped code each, this module then run):

* each key asked alone again (no ``_reach_dependents`` in ``_scc_wake``): statements
  ``([70, 69], [160, 159])`` on rows, ``([162, 159], [615, 612])`` on sets;
* the last key of a chunk not asked: 11 failed, outcomes, rows and answers;
* no chunks: ``assert 8 == 20``;
* the batched read answering for one source only: 9 failed, the rows differ;
* the memo kept past a send, or the changes that wait not added: ``['c'] == ['c', 'e']``;
* the object name not checked in ``_write_people``: ``DID NOT RAISE AdmissionRejected``.
"""
from __future__ import annotations

import random
from contextlib import closing

import pytest
from sqlalchemy import event

from tests import cascade_world as cw
from tests import test_tk349_ordered_solve as worlds
from tests.cascade_world import World, bare
from tests.dbengine import rdbms_dsn, rdbms_required
from tests.test_tk383_levels import _wide
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import ReachabilityIndex, WildcardIndex, core, overlay
from zanzibar.graphindex.pairform import start_in_rows_form, start_in_set_form
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import Entity, RelationalTriple, parse_openfga_schema
from zanzibar.schema.errors import AdmissionRejected

PAGES, USERS = [f'p{i}' for i in range(5)], [f'u{i}' for i in range(3)]
#: ``group:*`` may be written as an object here (no other relation of these schemas allows it)
SHAPES = frozenset({('group', 'member')})

_WAKE, _DEPENDENTS = DeltaProcessor._scc_wake, DeltaProcessor._scc_dependents


def _world(engine, schema, *, sets):
    w = World(engine, schema, paranoia='off')
    w.rs = parse_openfga_schema(schema, SHAPES if 'type group' in schema else frozenset())
    w.widx = WildcardIndex(ReachabilityIndex(w.session, store_id=w.store_id), w.rs.schema_info)
    w.proc = DeltaProcessor(w.widx, w.rs.compiled)
    (start_in_set_form if sets else start_in_rows_form)(w.session, w.store_id)
    w.session.commit()
    return w


def _writes(schema, seed, steps):
    """``[(op, raw), ...]`` per write: a tree with several pages under one, then 1 to 4 adds
    and removals at a time. Most new parents keep it a tree, so that a depth holds several
    pages; some close a data cycle."""
    rng = random.Random(seed)
    pool = [t for t in worlds.candidates(schema, PAGES, USERS) if t[3] != 'parent'
            or t[1] == 'space']
    pool += [worlds.up(b, a) for i, a in enumerate(PAGES) for b in PAGES[i + 1:]]
    pool += [worlds.up('p0', 'p3'), worlds.up('p1', 'p1')]
    pool += [bare(u, 'member', 'group:*') for u in USERS[:2]]
    have = list(_wide(schema, PAGES, USERS, rng))
    yield [('add', t) for t in have]
    for _ in range(steps):
        ops = []
        for _ in range(rng.choice((1, 1, 2, 4))):
            if have and rng.random() < 0.35:
                ops.append(('remove', have.pop(rng.randrange(len(have)))))
            else:
                t = rng.choice(pool)
                if t not in have:
                    have.append(t)
                    ops.append(('add', t))
        yield ops


def _ask_both(seen):
    """``_scc_wake`` that also asks for each key alone, with nothing read beforehand."""
    def checked(self, m, sid, changed, waiting):
        got = {}
        self._scc_dependents = lambda k, s: got.setdefault(k, _DEPENDENTS(self, k, s))
        try:
            _WAKE(self, m, sid, changed, waiting)
        finally:
            del self._scc_dependents
        for k in changed:
            m.send()
            m.forget()
            alone = _DEPENDENTS(self, k, sid)
            assert got[k] == alone, (k, got[k], alone)
        seen.append((len(changed), sum(map(len, got.values()))))
    return checked


def _key_by_key(self, m, sid, changed, waiting):
    """The loop ``_scc_wake`` replaced."""
    for k in changed:
        waiting.update(self._scc_told(_DEPENDENTS(self, k, sid)))


def _state(w):
    got = w.rows(), w.outbox()
    w.session.rollback()
    return got


def _apply(w, wake, ops):
    have = set(w.stored)
    with pytest.MonkeyPatch.context() as mp:
        if wake is not None:
            mp.setattr(DeltaProcessor, '_scc_wake', wake)
        # A later removal of a write whose add was refused would be refused too.
        ops = [(op, t) for op, t in ops if op == 'add' or t in have
               or ('add', t) in ops]
        try:
            w.run(*ops)
        except AssertionError:
            raise
        except Exception as exc:
            return type(exc).__name__
    return 'ok'


def _compare(engines, schema, seed, *, sets, steps):
    """One history on three stores: the shipped solve checked key by key, the shipped one, and
    the one that asks key by key. Returns ``(writes, [(keys, dependents) of each block])``."""
    made = [_world(engine, schema, sets=sets) for engine in engines]
    seen: list = []
    wakes = (_ask_both(seen), None, _key_by_key)
    queries = worlds.grid(schema, PAGES, USERS)
    done = 0
    try:
        for ops in _writes(schema, seed, steps):
            got = [_apply(w, wake, ops) for w, wake in zip(made, wakes, strict=True)]
            assert len(set(got)) == 1, (seed, done, ops, got)
            if got[0] != 'ok':
                continue
            done += 1
            checked, shipped, single = map(_state, made)
            assert shipped == single, (seed, done, ops)
            assert checked[0] == single[0], (seed, done, ops)
            oracle = Oracle(schema, [OracleTuple(*t) for t in sorted(made[1].stored)])
            wrong = [q for q in queries if made[1].widx.check(*q) != oracle.check(*q)]
            made[1].session.rollback()
            assert not wrong, (seed, done, ops, wrong[:5])
        return done, seen
    finally:
        for w in made:
            w.close()


def _memory():
    return [cw._memory_engine(None) for _ in range(3)]


#: schema -> the seeds of its histories
SEEDS = {'VIEW': (3, 8), 'GATED': (4, 9), 'MIXED': (5, 10)}


@pytest.mark.parametrize('sets', [False, True], ids=['rows', 'sets'])
@pytest.mark.parametrize('name', SEEDS)
def test_the_batched_answers_are_the_single_ones(name, sets):
    blocks_seen = []
    for seed in SEEDS[name]:
        done, seen = _compare(_memory(), getattr(worlds, name), seed, sets=sets, steps=25)
        assert done >= 12
        blocks_seen += seen
    assert max(keys for keys, _found in blocks_seen) > 1        # blocks of more than one key
    assert sum(found for _keys, found in blocks_seen) > 20      # that have readers


@pytest.mark.parametrize('name', ['VIEW', 'MIXED'])
def test_with_a_few_pairs_at_a_time(monkeypatch, name):
    """Chunks of 8 keys, and the overlay lets go of what it read between pieces of work."""
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 8)
    monkeypatch.setattr(overlay, 'PAIRS_IN_MEMORY', 6)
    done, seen = _compare(_memory(), getattr(worlds, name), 3, sets=True, steps=15)
    assert done >= 8
    assert max(keys for keys, _found in seen) > 1


def test_a_large_block_is_read_a_chunk_at_a_time(monkeypatch):
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 8)
    real, sizes, inside = DeltaProcessor._reach_dependents, [], []

    def wake(self, m, sid, changed, waiting):
        inside.append(len(changed))
        try:
            _WAKE(self, m, sid, changed, waiting)
        finally:
            inside.append(0)

    def spy(self, m, changed):
        changed = list(changed)
        if inside and inside[-1]:
            sizes.append(len(changed))
        return real(self, m, changed)

    w = _world(cw._memory_engine(None), _WIDE, sets=True)
    with closing(w):
        w.run(*[('add', t) for t in _tree(20)])
        monkeypatch.setattr(DeltaProcessor, '_scc_wake', wake)
        monkeypatch.setattr(DeltaProcessor, '_reach_dependents', spy)
        w.run(('add', bare('a', 'entry', 'page:root')))
    assert max(inside) == 20                                    # the 20 pages under the root
    assert 8 == max(sizes) and sum(sizes) == sum(inside)


def test_on_the_database_of_the_run(tmp_path):
    engine = cw.engine_for(tmp_path)
    seen: list = []
    w = _world(engine, worlds.VIEW, sets=True)
    with closing(w):
        for ops in _writes(worlds.VIEW, 3, 12):
            _apply(w, _ask_both(seen), ops)
        oracle = Oracle(worlds.VIEW, [OracleTuple(*t) for t in sorted(w.stored)])
        queries = worlds.grid(worlds.VIEW, PAGES, USERS)
        assert [q for q in queries if w.widx.check(*q) != oracle.check(*q)] == []
    assert max(keys for keys, _found in seen) > 1


# --------------------------------------------------------------------------- #
# Within one write call: what was read before a change does not answer after it
# --------------------------------------------------------------------------- #

_WIDE = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define entry: [user]
    define blocked: [user]
    define view: (entry or view from parent) but not blocked
'''


def _tree(n):
    """``n`` pages under the root, each with one page under it."""
    return [t for i in range(n) for t in (worlds.up(f'c{i}', 'root'), worlds.up(f'd{i}', f'c{i}'))]


def test_a_later_change_of_the_same_write_is_in_the_answer():
    w = World(cw._memory_engine(None), _WIDE, paranoia='off')
    with closing(w):
        w.run(('add', worlds.up('c', 'root')))
        sid = w.proc.compiled.plans['page', 'view'].scc
        root = ('page', 'view', 'root')

        def write(op, raw):
            fn = w.widx.add_tuple if op == 'add' else w.widx.remove_tuple
            for d in w.rs.apply(RelationalTriple(Entity(raw[1], raw[2]), raw[3],
                                                 Entity(raw[4], raw[5]), Ellipsis)):
                fn('...', d.subject.type, d.subject.name, d.relation, d.object.type,
                   d.object.name)

        with w.widx.idx._write_call() as m:
            def told():
                waiting: set = set()
                w.proc._scc_wake(m, sid, [root], waiting)
                return sorted(k[2] for k in waiting)

            assert told() == ['c']
            write('add', worlds.up('e', 'root'))            # waits in memory
            assert told() == ['c', 'e']
            m.send()
            assert told() == ['c', 'e']
            write('remove', worlds.up('c', 'root'))
            assert told() == ['e']
            m.send()
            assert told() == ['e']
        w.session.rollback()


# --------------------------------------------------------------------------- #
# How many statements
# --------------------------------------------------------------------------- #

def _statements(n, *, sets):
    """Statements of the two writes that change ``view`` on the root and everything under it:
    a grant, then a block. Both are blocks of ``n`` keys at the two depths below the root."""
    engine = cw._memory_engine(None)
    w = _world(engine, _WIDE, sets=sets)
    sent = []
    with closing(w):
        w.run(*[('add', t) for t in _tree(n)])
        event.listen(engine, 'before_cursor_execute', lambda *a: sent.append(a[2]))
        out = []
        for op in (bare('a', 'entry', 'page:root'), bare('a', 'blocked', 'page:root')):
            sent.clear()
            w.run(('add', op))
            out.append(len(sent))
        assert not w.widx.check('...', 'user', 'a', 'view', 'page', 'root')
        assert not w.widx.check('...', 'user', 'a', 'view', 'page', 'd0')   # the block revokes
    return out


@pytest.mark.parametrize('sets', [False, True], ids=['rows', 'sets'])
def test_dependents_are_not_read_page_by_page_after_a_send(monkeypatch, sets):
    """Ten times the changed pages, in a write under the overlay's bound and the chunk size:
    about the same statements. It does not show that of a larger write, whose statements do
    grow with its pages."""
    # A large write sends its changes while the cascade is under way, and then forgets what it
    # had read of who is reached. Do that after every block, on a small one.
    evaluate = DeltaProcessor._evaluate_stratum

    def and_send(self, scopes):
        changed = evaluate(self, scopes)
        self._overlay().send()
        return changed

    monkeypatch.setattr(DeltaProcessor, '_evaluate_stratum', and_send)
    small, large = _statements(10, sets=sets), _statements(100, sets=sets)
    assert all(b - a <= 8 for a, b in zip(small, large, strict=True)), (small, large)


def test_a_bad_object_name_is_still_refused_beside_stored_people():
    """``_write_people`` no longer checks each stored person's name; the object it writes to,
    which a caller may have named, is still checked."""
    w = World(cw._memory_engine(None), _WIDE, paranoia='off')
    with closing(w):
        w.run(('add', bare('a', 'entry', 'page:root')), ('add', bare('b', 'entry', 'page:root')))
        with w.widx.idx._write_call() as m:
            people = sorted((n for n in m.nodes_of('user')), key=lambda n: n.name)
            assert [n.name for n in people] == ['a', 'b']
            with pytest.raises(AdmissionRejected, match='bad name'):
                w.widx._write_people(people, 'entry.0', 'page', 'bad name', True)
        w.session.rollback()


if rdbms_dsn() is None and not rdbms_required():
    del test_on_the_database_of_the_run
