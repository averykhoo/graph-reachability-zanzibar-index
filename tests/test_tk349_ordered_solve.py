"""A recursive component is solved INPUTS FIRST and in place; only a real data cycle is cleared.

The reference is the solve this one replaced (``RegionSolve``, kept only here): clear every key
below the scheduled ones, then derive them all again. Both must leave the same rows, and the
answers must be the oracle's. The worlds are pages under pages, with cycles, pages that are their
own parent, stars, usersets and nested groups.
"""
from __future__ import annotations

import os
import random
from collections import deque

import pytest
from sqlalchemy import event

from tests.cascade_world import World, bare, engine_for, record_scopes
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor


class RegionSolve(DeltaProcessor):
    """The solve before the ordered one: the whole region below the scheduled keys is cleared
    and derived again."""

    def _solve_scc(self, sid, scheduled, **_kwargs):
        adj, queue = {}, deque(sorted(scheduled))
        while queue:
            k = queue.popleft()
            if k not in adj:
                adj[k] = self._scc_dependents(k, sid)
                queue.extend(adj[k])
        for k in sorted(adj):
            self._clear_derived_key(k)
        work = deque(sorted(adj))
        for _ in range(100 * len(adj) ** 2 + 100):
            if not work:
                return
            k = work.popleft()
            if self.reconcile(*k):
                work.extend(d for d in adj[k] if d not in work)
        raise AssertionError('the reference solve did not converge')


HEAD = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, user:*, group#member]
'''
VIEW = HEAD + '''type space
  relations
    define view: [user, user:*, group#member]
type page
  relations
    define parent: [page, space, space:*]
    define entry: [user, user:*, group#member]
    define blocked: [user, group#member]
    define hidden: [user]
    define view: (entry or view from parent) but not blocked
    define final: view but not hidden
'''
GATED = HEAD + '''type page
  relations
    define parent: [page]
    define entry: [user, user:*, group#member]
    define ok: [user, user:*, group#member]
    define hidden: [user, group#member]
    define view: (entry or view from parent) and ok
    define final: view but not hidden
'''
# two relations in one component, and a grant to the viewers of another page
MIXED = HEAD + '''type page
  relations
    define parent: [page]
    define editor: [user, group#member]
    define blocked: [user]
    define edit: (editor or edit from parent or view from second) but not blocked
    define second: [page]
    define shared: [user, user:*, page#view]
    define view: (shared or edit or view from parent) but not blocked
    define final: view but not blocked
'''
NEST = '''model
  schema 1.1
type user
type page
  relations
    define ok: [user, user:*]
    define hidden: [user]
    define view: ([user, user:*] or [page#view]) and ok
    define final: view but not hidden
'''


def up(child, parent, rel='parent'):
    return ('...', 'page', parent, rel, 'page', child)


def member_of(group, rel, obj):
    return ('member', 'group', group, rel, *obj.split(':'))


# -- the fuzz ----------------------------------------------------------------------------------

def candidates(schema, pages, users):
    page = [f'page:{p}' for p in pages]
    if schema is NEST:
        return [*[bare(u, r, p) for p in page for u in (*users, '*') for r in ('ok', 'view')],
                *[bare(u, 'hidden', p) for p in page for u in users],
                *[('view', 'page', a, 'view', 'page', b) for a in pages for b in pages] * 2]
    out = [bare(u, 'member', f'group:{g}') for u in users for g in 'gh']
    out += [bare('*', 'member', 'group:h'), member_of('g', 'member', 'group:h'),
            member_of('h', 'member', 'group:g')]
    out += [up(a, b) for a in pages for b in pages] * 2                # cycles, self-parents
    if schema is VIEW:
        out += [('...', 'space', s, 'parent', 'page', a) for s in ('s', '*') for a in pages[:2]]
        out += [bare(u, 'view', f'space:{s}') for u in (*users[:2], '*') for s in 'st']
    named = {VIEW: ('entry', 'blocked'), GATED: ('entry', 'ok', 'ok', 'hidden'),
             MIXED: ('editor',)}[schema]
    out += [member_of(g, r, p) for g in 'gh' for r in named for p in page]
    starred = {VIEW: ('entry',), GATED: ('entry', 'ok'), MIXED: ('shared',)}[schema]
    out += [bare('*', r, p) for r in starred for p in page]
    people = {VIEW: ('entry', 'blocked', 'hidden'), GATED: ('entry', 'ok'),
              MIXED: ('editor', 'blocked', 'shared')}[schema]
    out += [bare(u, r, p) for u in users for r in people for p in page]
    if schema is MIXED:
        out += [('view', 'page', a, 'shared', 'page', b) for a in pages for b in pages]
        out += [up(a, b, 'second') for a in pages for b in pages]
    return out


def start(schema, pages, users, rng):
    """A tree or one long cycle, so that long cycles are common; everybody passes ``ok``."""
    if schema is NEST:
        out = [('view', 'page', a, 'view', 'page', b) for a, b in zip(pages, pages[1:], strict=False)]
        out += [bare('*', 'ok', f'page:{p}') for p in pages]
        return [*out, ('view', 'page', pages[-1], 'view', 'page', pages[0])][:rng.choice((None, -1))]
    out = [up(b, a) for a, b in zip(pages, pages[1:], strict=False)]
    if rng.random() < 0.5:
        out.append(up(pages[0], pages[-1]))
    if schema is GATED:
        out += [bare('*', 'ok', f'page:{p}') for p in pages]
    return [*out, *[bare(u, 'member', 'group:g') for u in users[:2]]]


def moved(stored, pages, rng):
    """One page leaves its parents and gets another: what makes and breaks cycles."""
    child = rng.choice(pages)
    gone = [t for t in stored if t[3] == 'parent' and t[1] == 'page' and t[5] == child]
    new = up(child, rng.choice(pages))
    return [('remove', t) for t in gone if t != new] + (
        [('add', new)] if new not in stored else [])


def grid(schema, pages, users):
    who = [('...', 'user', u) for u in (*users, 'ghost', '*')] + [
        ('view', 'page', p) for p in (*pages[:3], 'nowhere')]
    if schema is not NEST:
        who += [('member', 'group', g) for g in 'gh']
    rels = ('view', 'final', 'edit') if schema is MIXED else ('view', 'final')
    return [(*s, r, 'page', p) for s in who for r in rels for p in pages]


def both_ways(w):
    """The readers of a key and the inputs of a key are one relation, read from both ends.
    Returns the pairs only one of the two reports."""
    c, bad = w.proc.compiled, []
    with w.widx.idx._write_call():
        for sid in range(len(c.sccs)):
            keys = w.proc._scc_live_keys(sid)
            down = {(k, r) for k in keys for r in w.proc._scc_dependents(k, sid)}
            ups = {(i, k) for k in keys for i in w.proc._scc_inputs(k, sid)}
            bad += sorted(p for p in down ^ ups if p[0] in keys and p[1] in keys)
    return bad


def fuzz(engine, schema, seed, batches, n_pages=7, people=4, name=''):
    """Two stores, one random history. Returns the batches accepted and how many outbox rows
    the ordered and the region solve wrote."""
    rng = random.Random(f'{seed}/{n_pages}')
    pages, users = [f'p{i}' for i in range(n_pages)], [f'u{i}' for i in range(people)]
    rng.shuffle(pages)
    new = World(engine, schema, f'{name}new', paranoia='residue')
    old = World(engine, schema, f'{name}old', paranoia='off', processor=RegionSolve)
    pool, queries, done = candidates(schema, pages, users), grid(schema, pages, users), 0
    people_ask = [q for q in queries if q[0] == '...']
    others_ask = [q for q in queries if q[0] != '...']      # slow on a dense cycle: read by plan
    reported = [0, 0]
    try:
        for step in range(batches):
            if step == 0:
                ops = [('add', t) for t in start(schema, pages, users, rng)]
            else:
                ops, now = [], set(new.stored)
                if schema is not NEST and rng.random() < 0.3:
                    ops = moved(sorted(now), pages, rng)
                    for op, t in ops:
                        (now.add if op == 'add' else now.discard)(t)
                for t in rng.sample(pool, rng.randint(1, 3)):
                    ops.append(('remove' if t in now else 'add', t))
                    now ^= {t}
            tops = [outbox_watermark(w.session, w.store_id) for w in (new, old)]
            outcome = []
            for w in (new, old):
                try:
                    w.run(*ops)
                    outcome.append('ok')
                except ValueError as e:                       # a cycle of plain groups
                    outcome.append(type(e).__name__)
            assert outcome[0] == outcome[1], (seed, step, ops, outcome)
            if outcome[0] != 'ok':
                continue
            done += 1
            for i, w in enumerate((new, old)):
                reported[i] += sum(w.outbox(tops[i]).values())
            assert new.rows() == old.rows(), (seed, step, ops)
            stale, denied = new.diffs(people_ask + rng.sample(others_ask, 1))
            assert not stale and not denied, (seed, step, ops, stale[:3], denied[:3])
            assert both_ways(new) == [], (seed, step, ops)
        new.audit()
    finally:
        new.close()
        old.close()
    return done, *reported


@pytest.mark.parametrize('name', ['VIEW', 'GATED', 'MIXED', 'NEST'])
def test_the_rows_are_those_of_the_region_solve_and_the_answers_the_oracles(tmp_path, name):
    """A short run; ``ZANZIBAR_ORDERED_SOLVE_SEEDS`` makes it longer."""
    engine = engine_for(tmp_path)
    accepted = now = before = 0
    for seed in range(int(os.environ.get('ZANZIBAR_ORDERED_SOLVE_SEEDS', '2'))):
        n, a, b = fuzz(engine, globals()[name], seed, 10, n_pages=6 + seed % 3, name=f'{seed}')
        accepted, now, before = accepted + n, now + a, before + b
    assert accepted >= 5
    assert now < before                                    # what did not flip is not reported


# -- directed worlds ---------------------------------------------------------------------------

def passes(users, *pages):
    return [bare(u, 'ok', f'page:{p}') for u in users for p in pages]


CHAIN = [up('b', 'a'), up('c', 'b'), up('d', 'c')]                    # a > b > c > d
RING = [*CHAIN, up('a', 'd')]
ALICE, BOB = bare('alice', 'entry', 'page:a'), bare('bob', 'entry', 'page:a')
EVERYONE = bare('*', 'entry', 'page:a')

# name -> (schema, tuples before, one batch)
CASES = {
    'a person leaves a cycle of four pages': (
        GATED, [*RING, *passes(('alice', 'bob'), *'abcd'), ALICE, BOB],
        [('remove', ALICE)]),
    'a person leaves a page that is its own parent': (
        GATED, [up('a', 'a'), up('b', 'a'), *passes(('alice', 'bob'), *'ab'), ALICE, BOB],
        [('remove', ALICE)]),
    'everyone leaves a cycle': (
        VIEW, [*RING, EVERYONE, bare('alice', 'blocked', 'page:c')],
        [('remove', EVERYONE)]),
    'a star enters a cycle, one person is blocked on it': (
        VIEW, [*RING, bare('alice', 'blocked', 'page:c'), bare('bob', 'entry', 'page:b')],
        [('add', EVERYONE)]),
    'a move makes a cycle while a person leaves': (
        GATED, [*CHAIN, *passes(('alice', 'bob'), *'abcd'), ALICE, BOB,
                bare('alice', 'entry', 'page:c')],
        [('add', up('b', 'd')), ('remove', bare('alice', 'entry', 'page:c')), ('remove', ALICE)]),
    'a move breaks a cycle': (
        GATED, [*RING, *passes(('alice', 'bob'), *'abcd'), ALICE, bare('bob', 'entry', 'page:c')],
        [('remove', up('c', 'b'))]),
    'a cycle below a tree': (
        GATED, [*CHAIN, up('b', 'd'), *passes(('alice', 'bob'), *'abcd'), ALICE, BOB],
        [('remove', ALICE)]),
    'a person leaves the top of a tree': (
        VIEW, [*CHAIN, ALICE, BOB],
        [('remove', ALICE)]),
    'a person is blocked at the top and again lower down': (
        VIEW, [*CHAIN, EVERYONE],
        [('add', bare('alice', 'blocked', 'page:a')), ('add', bare('bob', 'blocked', 'page:c'))]),
    'a group leaves a tree': (
        VIEW, [*CHAIN, bare('alice', 'member', 'group:g'), member_of('g', 'entry', 'page:a')],
        [('remove', member_of('g', 'entry', 'page:a'))]),
    'two waiting pages on one path': (
        VIEW, [*CHAIN, ALICE, BOB, bare('carol', 'entry', 'page:d')],
        [('remove', ALICE), ('add', bare('bob', 'blocked', 'page:d'))]),
    'a viewer grant round a cycle': (
        MIXED, [('view', 'page', 'a', 'shared', 'page', 'b'),
                ('view', 'page', 'b', 'shared', 'page', 'a'), up('c', 'b'),
                bare('alice', 'shared', 'page:a'), bare('bob', 'shared', 'page:a')],
        [('remove', bare('alice', 'shared', 'page:a'))]),
    'a loop through two relations': (
        MIXED, [up('b', 'a', 'second'), up('a', 'b'), bare('alice', 'editor', 'page:a'),
                bare('bob', 'editor', 'page:a')],
        [('remove', bare('alice', 'editor', 'page:a'))]),
}


def run_case(tmp_path, name, patch=None):
    """``(stale ALLOWs, wrong denies)`` after the batch, or the violation's first words. The
    world is built unbroken; ``patch`` is applied before the batch."""
    schema, first, batch = CASES[name]
    w = World(engine_for(tmp_path), schema, paranoia='off')
    try:
        w.run(*[('add', t) for t in first])
        if patch is not None:
            patch(w.proc)
        w.run(*batch)
        stale, denied = w.diffs(grid(schema, 'abcd', ('alice', 'bob', 'carol')))
        if patch is None:
            w.audit()
        return len(stale), len(denied)
    except InvariantViolation as e:
        return str(e).split(':')[0]
    finally:
        w.close()


@pytest.mark.parametrize('name', CASES)
def test_directed_worlds(tmp_path, name):
    assert run_case(tmp_path, name) == (0, 0)


def every_part_is_a_tree(proc):
    real = proc._scc_parts
    proc._scc_parts = lambda graph: [([k], False) for part, _cyclic in real(graph) for k in part]


def readers_before_what_they_read(proc):
    real = proc._scc_parts
    proc._scc_parts = lambda graph: real(graph)[::-1]


def a_change_is_not_passed_on(proc):
    proc._scc_told = lambda readers: []


def the_last_reader_is_not_told(proc):
    proc._scc_told = lambda readers: readers[:-1]


def what_a_key_reads_is_not_known(proc):
    proc._scc_inputs = lambda key, sid: []


def a_cycle_is_not_cleared(proc):
    proc._clear_derived_key = lambda key: False


def a_cycle_is_derived_in_one_pass(proc):
    proc._scc_requeue = lambda adj, key: []


SABOTAGES = [every_part_is_a_tree, readers_before_what_they_read, a_change_is_not_passed_on,
             the_last_reader_is_not_told, what_a_key_reads_is_not_known, a_cycle_is_not_cleared,
             a_cycle_is_derived_in_one_pass]


# sabotage -> (the world that needs what it breaks, what is seen there)
WITNESS = {
    every_part_is_a_tree: ('a cycle below a tree', (6, 0)),
    readers_before_what_they_read: ('two waiting pages on one path', '_solve_scc(0)'),
    a_change_is_not_passed_on: ('a person leaves the top of a tree', (6, 0)),
    the_last_reader_is_not_told: ('a person is blocked at the top and again lower down', (8, 0)),
    what_a_key_reads_is_not_known: ('a person leaves a cycle of four pages', (8, 0)),
    a_cycle_is_not_cleared: ('everyone leaves a cycle', (32, 0)),
    a_cycle_is_derived_in_one_pass: ('a loop through two relations', (0, 6)),
}


@pytest.mark.parametrize('sabotage', SABOTAGES, ids=lambda f: f.__name__)
def test_each_broken_rule_is_seen(tmp_path, sabotage):
    """THE SABOTAGES, permanent. Literal output over all 13 directed worlds, 2026-12-25, SQLite,
    "(stale ALLOWs, wrong denies)" of the worst world (without a sabotage all 13 are ``(0, 0)``):

        every_part_is_a_tree              8 red  (32, 0)  everyone leaves a cycle
        readers_before_what_they_read     3 red  InvariantViolation  two waiting pages on one path
        a_change_is_not_passed_on         8 red  (8, 0)   a person is blocked at the top and ...
        the_last_reader_is_not_told       8 red  (8, 0)   a person is blocked at the top and ...
        what_a_key_reads_is_not_known    10 red  (32, 0)  everyone leaves a cycle
        a_cycle_is_not_cleared            7 red  (32, 0)  everyone leaves a cycle
        a_cycle_is_derived_in_one_pass    2 red  (0, 4)   a viewer grant round a cycle

    Since TK-356 a userset reads the stored rows, so the last one's witness shows (0, 6), not
    (0, 3) (RUN 2026-12-27).

    The wrong ORDER gives no wrong answer: the key taken too early is told of a change after it
    was solved, and the solve refuses the write."""
    name, seen = WITNESS[sabotage]
    assert run_case(tmp_path, name, sabotage) == seen


def test_a_relation_outside_hears_only_of_who_changed(tmp_path):
    """On a tree nothing is cleared, so ``final`` below it is told of alice alone. With
    ``RegionSolve`` in place of the solve, where bob is deleted and written again:
    ``{'a': {('...', 'user', 'alice'), ('...', 'user', 'bob')}} != {'a': {('...', 'user',
    'alice')}}``."""
    w = World(engine_for(tmp_path), VIEW)
    w.run(*[('add', t) for t in (*CHAIN, ALICE, BOB)])
    seen = record_scopes(w.proc)
    w.run(('remove', ALICE))
    assert {k[2]: v for k, v in seen.items() if k[1] == 'final'} == {
        p: {('...', 'user', 'alice')} for p in 'abcd'}
    w.close()


def _move_cost(engine, below, name):
    """Statements and outbox rows of one move that changes nobody's access: page ``m``, with
    ``below`` pages under it in threes, goes from ``b`` to ``c``, both under ``a``.
    (``GATED``: under ``VIEW`` the viewers of ``c`` as a userset become a member of every page
    below, which is a change.)"""
    w = World(engine, GATED, name, paranoia='off')
    pages = [f'x{i}' for i in range(below)]
    w.run(('add', up('b', 'a')), ('add', up('c', 'a')), ('add', up('m', 'b')), ('add', ALICE),
          *[('add', bare('*', 'ok', f'page:{p}')) for p in ('a', 'b', 'c', 'm', *pages)],
          *[('add', up(x, 'm' if i < 3 else pages[i // 3 - 1])) for i, x in enumerate(pages)])
    sent = []
    top = outbox_watermark(w.session, name)
    w.session.commit()

    def count(_conn, _cursor, sql, *_rest):
        sent.append(' '.join(sql.split()))
    event.listen(engine, 'before_cursor_execute', count)
    try:
        w.run(('remove', up('m', 'b')), ('add', up('m', 'c')))
    finally:
        event.remove(engine, 'before_cursor_execute', count)
    rows = sum(w.outbox(top).values())
    assert w.diffs(grid(GATED, ('m', *pages), ('alice', 'bob'))[:40]) == ([], [])
    w.close()
    return len(sent), rows, [s for s in sent if 'count(' in s.lower() and 'zanzibar_node_v2' in s]


def test_a_move_costs_the_same_whatever_hangs_below_the_page(tmp_path):
    """The solve reads UP from the moved page and stops below it, because its audience did not
    change; and nothing counts the nodes of the store. Three breaks, literal:

    * ``RegionSolve`` in place of the solve: ``assert 10 == 2`` (outbox rows, small tree);
    * ``reconcile`` always says "changed": ``assert (79, 2, []) == (254, 2, [])``;
    * a node count before the solve, as until 2026-12-25: ``Left contains one more item: 'SELECT
      count(*) AS count_1 FROM zanzibar_node WHERE zanzibar_node.store_id = ?'``."""
    engine = engine_for(tmp_path)
    small, big = _move_cost(engine, 3, 's'), _move_cost(engine, 24, 'b')
    assert small[1] == 2                                   # the two parent tuples, nobody else
    assert small == big
    assert small[2] == []


def test_a_very_long_chain_is_cut_without_recursion():
    """``_tarjan_sccs`` as a recursive function: ``RecursionError: maximum recursion depth
    exceeded``."""
    n = 20_000
    chain = {('page', 'view', f'{i:05}'): [('page', 'view', f'{i + 1:05}')] for i in range(n)}
    chain['page', 'view', f'{n:05}'] = []
    parts = DeltaProcessor._scc_parts(None, chain)
    assert [p[0][2] for p, _ in parts] == [f'{i:05}' for i in range(n, -1, -1)]
    assert not any(cyclic for _, cyclic in parts)
    chain['page', 'view', f'{n:05}'] = [('page', 'view', '00000')]
    assert [(len(p), cyclic) for p, cyclic in DeltaProcessor._scc_parts(None, chain)] == [
        (n + 1, True)]
