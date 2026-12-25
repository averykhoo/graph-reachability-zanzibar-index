"""Random batches through two worlds: the cascade that names people, and a reference that
hands EVERYONE to every dependent key (``tests/cascade_world.py::whole_object``).

After every batch of 1 to 5 adds and removes in ONE cascade: the answers equal the oracle's,
every node, edge and residue row equals the reference world's (by name), and the I9 audit
changes nothing. The audit comes after EVERY batch, because a later whole-object round can
hide a name that was missed.

SABOTAGE (2026-12-24, SQLite), permanent in ``test_the_fuzz_sees_a_missed_name``: with only
the first row of each object handed on, over the seeds of the test. Literal output of the
first failure:

    general seed 3 batch 2: 1 stale ALLOW, 0 wrong deny

The same run with the other sabotages of ``tests/test_tk349_named_scopes.py``: star named as a
person, seed 1 batch 7, 1 stale ALLOW; ``from`` dependents dropped, seed 1 batch 7, 1 stale
ALLOW; bumps ignored, seed 29 batch 0, 2 wrong denies; one name of a residue difference
dropped: GREEN over these 30 seeds, so only the directed witness holds that one.

NOT covered by the fuzz: a cycle of pages that keeps a removed person alive (random batches
almost never build one; ``tests/test_tk312_scc_cascade.py`` has the directed witness) and
large scopes (``tests/test_tk349_named_scopes.py``).
"""

import random
from contextlib import closing

import pytest
from sqlmodel import Session

from tests.cascade_world import World, bare, engine_for, record_scopes, whole_object
from tests.oracle import Oracle, OracleTuple
from tests.test_hypothesis import (_grid, _op_pool, _RandomChoices, _rec_grid, _rec_schema,
                                   _schema_ast)
from tests.test_matrix import AdmissionRejected
from tests.test_tk349_named_scopes import (E_IN_F, GRANT, GRID, GROUP_SEES_F, IN_F, IN_O,
                                           SCHEMA, fan_out_the_first_row_only, sees_f)
from zanzibar.schema import UnsupportedByGraphIndex, parse_openfga_schema, unparse_schema_ast
from zanzibar.store import Store

BATCHES = 8


def _draw(kind, seed):
    """``(rng, schema text, tuple pool, check grid)``"""
    rng = random.Random(seed)
    if kind == 'recursive':
        rs = _rec_schema(rng.choice(('and', 'inner')), *(rng.random() < .5 for _ in range(5)))
        return rng, rs.text, list(rs.pool), _rec_grid(rs)
    ast = _schema_ast(_RandomChoices(rng), self_ref_motif=None)
    return rng, unparse_schema_ast(ast), _op_pool(ast), _grid(ast)


def _batch(rng, stored, pool):
    """1 to 5 random adds and removes; or, half the time, the arrival or departure of
    several subjects of ONE relation on ONE object, which random draws rarely build and
    which is where a mapper loses the second name."""
    if rng.random() < .5:
        leaving = sorted(stored)
        t = rng.choice(leaving if leaving and rng.random() < .6 else pool)
        together = [x for x in pool if x[3:] == t[3:]]
        if t in stored:
            return [('remove', x) for x in together if x in stored]
        return [('add', x) for x in together if x not in stored]
    ops, now = [], set(stored)
    for _ in range(rng.choice((1, 1, 2, 3, 5))):
        if now and rng.random() < .45:
            t = rng.choice(sorted(now))
            now.discard(t)
            ops.append(('remove', t))
        else:
            t = rng.choice(pool)
            if t not in now:
                now.add(t)
                ops.append(('add', t))
    return ops


def _worlds(engine, kind, seeds):
    for seed in seeds:
        rng, text, pool, grid = _draw(kind, seed)
        try:
            compiled = parse_openfga_schema(text).compiled
        except (UnsupportedByGraphIndex, ValueError):
            continue                                    # refused by the compiler
        if compiled is None or not compiled.plans:
            continue                                    # no boolean relation
        new = World(engine, text, store_id=f'new{seed}')
        old = World(engine, text, store_id=f'old{seed}')
        whole_object(old.proc)
        try:
            yield seed, rng, new, old, pool, grid
        finally:                            # also when a failure stops the loop early: an
            new.close()                     # open transaction would block the next test's
            old.close()                     # clean slate on the server


def _first_failure(engine, kind, seeds, stats, sabotage=None):
    with closing(_worlds(engine, kind, seeds)) as worlds:
        for world in worlds:
            failure = _drive(kind, *world, stats, sabotage)
            if failure is not None:
                return failure
    return None


def _drive(kind, seed, rng, new, old, pool, grid, stats, sabotage):
    if sabotage is not None:
        sabotage(new.proc)
    seen = record_scopes(new.proc)
    for step in range(BATCHES):
        ops = _batch(rng, new.stored, pool)
        verdicts = []
        for w in (new, old):
            try:
                w.run(*ops)
                verdicts.append('ok')
            except AdmissionRejected:
                verdicts.append('refused')
        stats['named'] += sum(1 for s in seen.values() if s is not None)
        stats['everyone'] += sum(1 for s in seen.values() if s is None)
        seen.clear()
        where = f'{kind} seed {seed} batch {step}'
        if verdicts[0] != verdicts[1]:
            return f'{where}: verdicts {verdicts}'
        stats[verdicts[0]] += 1
        allow, deny = new.diffs(grid)
        if allow or deny:
            return f'{where}: {len(allow)} stale ALLOW, {len(deny)} wrong deny'
        if new.rows() != old.rows():
            return f'{where}: rows differ from the whole-object cascade'
        new.audit()
    return None


def _stats():
    return dict.fromkeys(('named', 'everyone', 'ok', 'refused'), 0)


@pytest.mark.parametrize('kind, seeds, batches, named', [('general', range(0, 30), 180, 100),
                                                         ('recursive', range(0, 10), 70, 40)])
def test_named_scopes_leave_the_rows_of_the_whole_object_cascade(tmp_path, kind, seeds, batches,
                                                                 named):
    stats = _stats()
    assert _first_failure(engine_for(tmp_path), kind, seeds, stats) is None
    # not vacuous (measured 200 / 126 and 80 / 55): batches went through, and keys got names
    assert stats['ok'] >= batches
    assert stats['named'] >= named


def test_the_fuzz_sees_a_missed_name(tmp_path):
    failure = _first_failure(engine_for(tmp_path), 'general', range(0, 30), _stats(),
                             sabotage=fan_out_the_first_row_only)
    assert failure is not None and 'stale ALLOW' in failure


def test_several_writes_before_one_catch_up(tmp_path):
    """The asynchronous index: the log rows of several writes, one cascade over all of them."""
    pool = [IN_F, E_IN_F, GRANT, GROUP_SEES_F, IN_O, *sees_f('a', 'b', '*'),
            *[bare(x, 'member', 'group:g') for x in ('a', 'b', 'c')],
            *[bare(x, 'blocked', 'folder:f') for x in ('a', 'b', '*')],
            *[bare(x, 'viewer', 'org:o') for x in ('b', '*')],
            *[bare(x, 'hidden', 'doc:d') for x in ('a', 'c')], bare('a', 'aa', 'doc:e')]
    with Session(engine_for(tmp_path)) as session:
        store = Store(session, 's', schema=SCHEMA, sync=False, paranoia='fixpoint')
        rng, stored, named = random.Random(7), set(), 0
        seen = record_scopes(store.proc)
        for _ in range(25):
            for op, raw in _batch(rng, stored, pool):
                (store.add_tuple if op == 'add' else store.remove_tuple)(*raw)
                (stored.add if op == 'add' else stored.discard)(raw)
            store.catch_up()
            assert store.lag() == 0
            named += sum(1 for s in seen.values() if s)
            seen.clear()
            oracle = Oracle(SCHEMA, [OracleTuple(*t) for t in sorted(stored)])
            assert [q for q in GRID if store.widx.check(*q) != oracle.check(*q)] == []
            store.proc.audit_fixpoint()
            session.rollback()
        assert named >= 15                 # measured 21: not everything went to EVERYONE
