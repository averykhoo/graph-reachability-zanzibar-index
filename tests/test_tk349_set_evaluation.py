"""One object, a SET of subjects, one evaluation: the same state as one subject at a time.

The twin is ``tests/one_at_a_time.py``, the processor as it was before (one plan evaluation and
its own reads per subject). Both worlds schedule the same named scopes. After every batch:
equal verdicts, equal ``changed`` flags of every reconcile call, equal node, edge and residue
rows, equal outbox rows of the batch (all by name), answers equal to the oracle's, and the
set context equal to ``_EvalContext`` on every live key, subject by subject and star by star.

SABOTAGES. Twelve weakenings of the set are permanent in ``test_each_weakened_set_is_seen``, each with
its literal verdict in ``VERDICTS``. Four more were run once, 2026-12-24, on SQLite, against
``test_no_statement_takes_more_ids_than_the_limit``: a read that sends only its FIRST piece.

    _load_nodes        red: 0 stale ALLOW, 24 wrong deny
    _resolve_nodes     red: 0 stale ALLOW, 39 wrong deny
    _closure_rows      red: the set differs from one subject: (('doc', 'shared', 'd'), 'named')
    _residue_states    red: 0 stale ALLOW, 6 wrong deny
                       (GREEN with 9 parents, under the limit of 12: hence the 15)

Run once in the source, 2026-12-25, SQLite, this whole file: the last line of ``_SetContext._member`` as
``any(shape in stars for stars, _ in ops.starred) and any(s_id not in neg for _, neg in ops.starred)``.
1 failed, 43 passed; only the witness "a user blocked in one folder, the other open to bots only" sees it:

    AssertionError: assert ('1 stale ALL...g deny', None) == (None, 'ok')
      At index 0 diff: '1 stale ALLOW, 0 wrong deny' != None
"""

from collections import Counter
from contextlib import closing, contextmanager
from copy import copy
from functools import partial

import pytest
from sqlalchemy import event

from tests.cascade_world import World, bare, engine_for, record_scopes
from tests.one_at_a_time import object_by_object
from tests.one_at_a_time import OneAtATime
from tests.test_matrix import AdmissionRejected
from tests.test_tk349_named_scopes import (CASES, E_IN_F, ELSEWHERE, GRANT, GRID, IN_F,
                                           IN_O, SCHEMA, adds, removes, sees_f)
from tests.test_tk349_scope_fuzz import _batch, _draw
from zanzibar.graphindex import core, overlay, processor
from zanzibar.graphindex.outbox import outbox_watermark
from zanzibar.graphindex.processor import DeltaProcessor, _EvalContext, _SetContext
from zanzibar.schema import UnsupportedByGraphIndex, parse_openfga_schema


def _dispatched(proc):
    """``(key, scope)`` of everything the cascade rounds of ``proc`` hand to evaluation from now
    on, and the call that stops recording. Not the keys of a recursive component: its solve
    hands them over itself, the twin's one key at a time (TK-383)."""
    out = []
    real = proc._evaluate_stratum

    def recording(scopes):
        out.extend((key, scope if scope is None else frozenset(scope))
                   for key, scope in scopes.items()
                   if proc.compiled.plans[key[:2]].scc is None)
        return real(scopes)
    was = proc.__dict__.get('_evaluate_stratum')
    proc._evaluate_stratum = recording

    def stop():
        if was is None:
            del proc._evaluate_stratum
        else:
            proc._evaluate_stratum = was
    return out, stop


def _live_keys(proc):
    return [(t, r, n) for t, r in proc.compiled.plans for n in sorted(proc._live_keys_of(t, r))]


def _set_differs(w, subjects):
    """The first live key where a set answers anything else than ``_EvalContext``, or None."""
    subjects = [s for s in subjects if s[2] != '*']
    for key in _live_keys(w.proc):
        plan = w.proc.compiled.plans[key[:2]]
        one = _EvalContext(w.proc, key[0], key[2])
        want = {s: bool(plan.check_fn(one, s)) for s in subjects}
        with w.widx.idx._write_call(), w.proc._stored_cache_scope():
            named = _SetContext(w.proc, key, subjects)
            whole = _SetContext(w.proc, key, None)
        if {s: bool(plan.check_fn(named, s)) for s in subjects} != want:
            return key, 'named'
        stars = plan.stars_fn(one)
        if plan.stars_fn(whole) != stars:
            return key, 'stars'
        for s in subjects:
            # everybody whose answer is not the star's must be on the list
            if s in whole.subjects:
                if bool(plan.check_fn(whole, s)) != want[s]:
                    return key, 'whole'
            elif want[s] != ((s[1], s[0]) in stars):
                return key, f'not listed: {s}'
    return None


# Two folders open to everyone, each with its own exceptions: the only shape in which it matters
# WHICH operand excludes a person. ``only`` reads it negated, so pooling shows as an ALLOW.
TWO_OPEN_FOLDERS = '''model
  schema 1.1
type user
type folder
  relations
    define blocked: [user]
    define viewer: [user:*] but not blocked
type doc
  relations
    define parent: [folder]
    define base: [user]
    define viewer: viewer from parent but not base
    define only: base but not viewer from parent
'''
OPEN_GRID = [('...', 'user', u, r, 'doc', 'd') for u in ('a', 'b', 'c', '*')
             for r in ('viewer', 'only')]


# One folder open to every user but some, the other to every bot: the star of one operand and
# the exceptions of the other must not be put together, or a blocked user gets in.
TWO_KINDS_OF_STAR = '''model
  schema 1.1
type user
type bot
type folder
  relations
    define blocked: [user, bot]
    define viewer: [user:*, bot:*] but not blocked
type doc
  relations
    define parent: [folder]
    define hidden: [user]
    define viewer: viewer from parent but not hidden
'''
KINDS_GRID = [('...', t, u, 'viewer', 'doc', 'd') for t in ('user', 'bot') for u in ('a', 'b', '*')]


def _step(new, old, ops, grid):
    """Run one batch through both worlds; what differs, or None, and the verdict."""
    verdicts, sent, flags = [], [], []
    for w in (new, old):
        seen, stop = _dispatched(w.proc)
        last = outbox_watermark(w.session, w.store_id)
        try:
            w.run(*ops)
            verdicts.append('ok')
        except AdmissionRejected:
            verdicts.append('refused')
        finally:
            stop()
        sent.append(w.outbox(last))
        flags.append(seen)
    if verdicts[0] != verdicts[1]:
        return f'verdicts {verdicts}', None
    allow, deny = new.diffs(grid)
    if allow or deny:
        return f'{len(allow)} stale ALLOW, {len(deny)} wrong deny', None
    if new.rows() != old.rows():
        return 'rows differ', None
    if flags[0] != flags[1]:
        return f'keys or scopes differ: {[x for x in zip(*flags, strict=False) if x[0] != x[1]][:1]}', None
    if sent[0] != sent[1]:
        return f'outbox rows differ: {sent[0] - sent[1]} / {sent[1] - sent[0]}', None
    differs = _set_differs(new, sorted({q[:3] for q in grid}))
    return (None if differs is None else f'the set differs from one subject: {differs}'), verdicts[0]


def _twins(engine, schema, tag=''):
    return (World(engine, schema, store_id=f'new{tag}'),
            World(engine, schema, store_id=f'old{tag}', processor=OneAtATime))


# witnesses beyond those of the named scopes: what only a whole-object pass, or only the
# subjects a named pass leaves alone, can show
BLOCKED = [*sees_f('*'), bare('a', 'blocked', 'folder:f')]
WITNESSES = {**{name: case[:2] for name, case in CASES.items()},
             'a document moves into a folder that excludes someone': (
                 [E_IN_F, *BLOCKED], adds(IN_F, GRANT)),
             'a second person is blocked': (
                 [IN_F, GRANT, *BLOCKED, *ELSEWHERE], adds(bare('b', 'blocked', 'folder:f'))),
             'one of two parents loses a person the other keeps': (
                 [IN_F, IN_O, *sees_f('a', 'b'), bare('a', 'viewer', 'org:o'),
                  bare('b', 'viewer', 'org:o')],
                 removes(*sees_f('a'), bare('b', 'viewer', 'org:o'))),
             'one of two open folders blocks a person': (
                 [IN_F, ('...', 'folder', 'g', 'parent', 'doc', 'd'), bare('a', 'base', 'doc:d'),
                  bare('*', 'viewer', 'folder:f'), bare('*', 'viewer', 'folder:g')],
                 adds(bare('a', 'blocked', 'folder:f'), bare('b', 'blocked', 'folder:f')),
                 TWO_OPEN_FOLDERS, OPEN_GRID),
             'a user blocked in one folder, the other open to bots only': (
                 [IN_F, ('...', 'folder', 'g', 'parent', 'doc', 'd'),
                  bare('*', 'viewer', 'folder:f'), ('...', 'bot', '*', 'viewer', 'folder', 'g')],
                 adds(bare('a', 'blocked', 'folder:f')),
                 TWO_KINDS_OF_STAR, KINDS_GRID)}


def _witness(name):
    """``(before, batch, schema, grid)``; most witnesses share a schema and a grid."""
    return (*WITNESSES[name], SCHEMA, GRID)[:4]


@pytest.mark.parametrize('name', WITNESSES)
def test_a_set_leaves_what_one_subject_at_a_time_leaves(tmp_path, name):
    before, batch, schema, grid = _witness(name)
    new, old = _twins(engine_for(tmp_path), schema)
    with closing(new), closing(old):
        for ops in (adds(*before), batch):
            assert _step(new, old, ops, grid) == (None, 'ok')


def _fuzz(engine, kind, seeds, batches, stats, sabotage=None):
    for seed in seeds:
        rng, text, pool, grid = _draw(kind, seed)
        try:
            compiled = parse_openfga_schema(text).compiled
        except (UnsupportedByGraphIndex, ValueError):
            continue                                    # refused by the compiler
        if compiled is None or not compiled.plans:
            continue                                    # no boolean relation
        new, old = _twins(engine, text, seed)
        with closing(new), closing(old):
            if sabotage is not None:
                sabotage(new.proc)
            seen = record_scopes(new.proc)
            for step in range(batches):
                differs, verdict = _step(new, old, _batch(rng, new.stored, pool), grid)
                if differs is not None:
                    return f'{kind} seed {seed} batch {step}: {differs}'
                stats[verdict] += 1
            stats['named'] += sum(1 for s in seen.values() if s is not None)
            stats['everyone'] += sum(1 for s in seen.values() if s is None)
    return None


@pytest.mark.parametrize('kind, seeds, batches, named', [('general', range(100, 130), 140, 20),
                                                         ('recursive', range(100, 108), 35, 3)])
def test_random_batches_leave_what_one_subject_at_a_time_leaves(tmp_path, kind, seeds, batches,
                                                                named):
    """The bars are non-vacuity, RUN 2026-12-24 on SQLite: 162 batches and 23 named keys for
    ``general``. A key counts as named only if NO batch scheduled it for everyone."""
    stats = Counter()
    assert _fuzz(engine_for(tmp_path), kind, seeds, 6, stats) is None
    assert stats['ok'] >= batches and stats['named'] >= named and stats['everyone'] >= 10, stats


# --------------------------------------------------------------------------- #
# sabotages: one narrow, plausible weakening of the set evaluation each
# --------------------------------------------------------------------------- #

def _members(edit):
    """Evaluate every leaf after ``edit(ops, s)`` changed what was read for it."""
    def sabotage(proc, monkeypatch):
        real = _SetContext._member

        def member(self, ops, s):
            weak = copy(ops)
            edit(weak, s)
            return real(self, weak, s)
        monkeypatch.setattr(_SetContext, '_member', member)
    return sabotage


def _listed(drop):
    """Leave out of a whole-object pass the subjects for which ``drop(proc, key, ctx, s, node)``."""
    def sabotage(proc, monkeypatch):
        real = proc._record_answers

        def record(key, ctx, stars):
            if stars is not None:
                for s in [s for s, n in ctx.subjects.items() if n and drop(proc, key, ctx, s, n)]:
                    del ctx.subjects[s]
            return real(key, ctx, stars)
        monkeypatch.setattr(proc, '_record_answers', record)
    return sabotage


def _reached(ctx, node_id):
    return any(node_id in ops.plain | ops.edges for ops in ctx._leaves.values())


def forget_the_rest_of_the_residue(proc, monkeypatch):
    """A named pass that writes the residue of its own subjects only."""
    real = proc._store_residue

    def store(object_type, rel, obj_name, stars, neg, upos):
        named = {n.id for s in scope[0] if (n := proc._node(*s)) is not None}
        return real(object_type, rel, obj_name, stars, neg & named, upos & named)

    scope = [()]
    named_pass = proc._reconcile_subjects

    def reconcile_subjects(object_type, rel, obj_name, subjects):
        scope[0] = subjects
        monkeypatch.setattr(proc, '_store_residue', store)
        try:
            return named_pass(object_type, rel, obj_name, subjects)
        finally:
            monkeypatch.setattr(proc, '_store_residue', real)
    monkeypatch.setattr(proc, '_reconcile_subjects', reconcile_subjects)


def keep_a_dropped_node(proc, monkeypatch):
    monkeypatch.setattr(proc, '_gc_subject_node', lambda node_id: None)


def forget_the_stored_parent_itself(proc, monkeypatch):
    real = _SetContext.ttu_check
    monkeypatch.setattr(_SetContext, 'ttu_check', lambda self, target, ts, types, s: (
        s[0] != target and real(self, target, ts, types, s)))


def pool_the_exceptions(proc, monkeypatch):
    """Whoever ONE operand excludes is excluded by all of them."""
    real = _SetContext._member

    def member(self, ops, s):
        weak = copy(ops)
        pooled = frozenset().union(*(neg for _, neg in ops.starred))
        weak.starred = [(stars, pooled) for stars, _ in ops.starred]
        return real(self, weak, s)
    monkeypatch.setattr(_SetContext, '_member', member)


def part_the_stars_from_the_exceptions(proc, monkeypatch):
    """``any(shape in stars ...) and any(s_id not in neg ...)``: the star of one operand, and
    not being an exception of ANOTHER, let a person in. The other way round of pooling."""
    real = _SetContext._member

    def member(self, ops, s):
        weak = copy(ops)
        every = frozenset().union(*(stars for stars, _ in ops.starred))
        weak.starred = [(every, neg) for _, neg in ops.starred]
        return real(self, weak, s)
    monkeypatch.setattr(_SetContext, '_member', member)


def read_the_first_key_only(proc, monkeypatch):
    real = processor._Operands
    monkeypatch.setattr(processor, '_Operands', lambda keys, stars=(): real(list(keys)[:1], stars))


SABOTAGES = {
    'the star of a plain leaf is ignored': _members(
        lambda ops, s: setattr(ops, 'plain_stars', set())),
    "an operand's exceptions are ignored": _members(
        lambda ops, s: setattr(ops, 'starred', [(stars, frozenset()) for stars, _ in ops.starred])),
    'the exceptions of one operand count for all': pool_the_exceptions,
    'the star of one operand undoes the exception of another': part_the_stars_from_the_exceptions,
    "an operand's stars are ignored": _members(lambda ops, s: setattr(ops, 'starred', [])),
    'a userset is looked up in the edges': _members(lambda ops, s: setattr(ops, 'upos', ops.edges)),
    'only the first parent of a leaf is read': read_the_first_key_only,
    'an edge holder nobody admits any more is not listed': _listed(
        lambda proc, key, ctx, s, n: n.id in ctx.edge_holders and not _reached(ctx, n.id)),
    'a person only an operand excludes is not listed': _listed(
        lambda proc, key, ctx, s, n: not _reached(ctx, n.id) and any(
            n.id in neg for ops in ctx._leaves.values() for _, neg in ops.starred)),
    'a named pass drops what the residue says of others': forget_the_rest_of_the_residue,
    'a node nobody records any more is kept': keep_a_dropped_node,
    'the stored parent itself is no member': forget_the_stored_parent_itself,
}

# sabotage -> (the witness, its literal verdict), RUN 2026-12-24 on SQLite
VERDICTS = {
    'the star of a plain leaf is ignored':
        ('everyone is blocked', '8 stale ALLOW, 0 wrong deny'),
    "an operand's exceptions are ignored":
        ('two of everyone are blocked', '6 stale ALLOW, 0 wrong deny'),
    'the exceptions of one operand count for all':
        ('one of two open folders blocks a person', '1 stale ALLOW, 1 wrong deny'),
    'the star of one operand undoes the exception of another':
        ('a user blocked in one folder, the other open to bots only',
         '1 stale ALLOW, 0 wrong deny'),
    "an operand's stars are ignored":
        ('one of everyone is unblocked', '0 stale ALLOW, 3 wrong deny'),
    'a userset is looked up in the edges':
        ('a document moves into a folder that excludes someone', '0 stale ALLOW, 1 wrong deny'),
    'only the first parent of a leaf is read':
        ('one of two parents loses a person the other keeps', '0 stale ALLOW, 2 wrong deny'),
    'an edge holder nobody admits any more is not listed':
        ('a parent goes and a person changes', '4 stale ALLOW, 0 wrong deny'),
    'a person only an operand excludes is not listed':
        ('a document moves into a folder that excludes someone', '3 stale ALLOW, 0 wrong deny'),
    'a named pass drops what the residue says of others':
        ('a second person is blocked', '4 stale ALLOW, 3 wrong deny'),
    'a node nobody records any more is kept':
        ('an empty group leaves', 'rows differ'),
    'the stored parent itself is no member':
        ('a document moves into a folder that excludes someone', '0 stale ALLOW, 2 wrong deny'),
}

# of those, the two a check read past until it took the stored answer (TK-356, RUN 2026-12-27):
# the rows differ as well, which was all that showed them before
SHOWN_BY_ROWS = ('a userset is looked up in the edges',
                 'the stored parent itself is no member')


@pytest.mark.parametrize('name', SABOTAGES)
def test_each_weakened_set_is_seen(tmp_path, monkeypatch, name):
    """The state BEFORE the batch is built by the real code; only the batch runs weakened."""
    witness, verdict = VERDICTS[name]
    before, batch, schema, grid = _witness(witness)
    new, old = _twins(engine_for(tmp_path), schema)
    with closing(new), closing(old):
        assert _step(new, old, adds(*before), grid) == (None, 'ok')
        object_by_object(new.proc)          # what is weakened here evaluates one object
        SABOTAGES[name](new.proc, monkeypatch)
        assert _step(new, old, batch, grid)[0] == verdict
        if name in SHOWN_BY_ROWS:
            assert new.rows() != old.rows(), 'the stored rows no longer show the weakening'


# --------------------------------------------------------------------------- #
# how many statements, and how many parameters in one
# --------------------------------------------------------------------------- #

@contextmanager
def _statements(engine):
    seen = []

    def on(_conn, _cur, sql, params, _ctx, many):
        seen.append((sql.split(None, 1)[0], 0 if many or params is None else len(params)))
    event.listen(engine, 'before_cursor_execute', on)
    try:
        yield seen
    finally:
        event.remove(engine, 'before_cursor_execute', on)


def test_the_reads_do_not_grow_with_the_people(tmp_path):
    """A document with ``n`` people behind two parents and a grant, everything current, so all
    statements are reads. Statements of the whole-object pass, and of a pass over all ``n``
    names, measured 2026-12-24 on SQLite with 5 and 40 people:

                                  everyone, 5   40    names, 5   40
        as a set                            8    8           7    7
        one subject at a time              65  310          40  285
    """
    engine = engine_for(tmp_path)
    got = {}
    for processor_class in (DeltaProcessor, OneAtATime):
        for n in (5, 40):
            crowd = [f'p{i}' for i in range(n)]
            w = World(engine, SCHEMA, store_id=f'{processor_class.__name__}{n}',
                      paranoia='off', processor=processor_class)
            with closing(w):
                w.run(*adds(IN_F, IN_O, GRANT, *sees_f(*crowd), bare('p0', 'viewer', 'org:o')))
                names = [('...', 'user', p) for p in crowd]
                for kind, call in (
                        ('everyone', partial(w.proc.reconcile, 'doc', 'viewer', 'd')),
                        ('names', partial(w.proc.reconcile_subjects, 'doc', 'viewer', 'd', names))):
                    with _statements(engine) as seen:
                        assert call() is False
                    got[processor_class.__name__, kind, n] = len(seen)
    for kind in ('everyone', 'names'):
        assert got['DeltaProcessor', kind, 5] == got['DeltaProcessor', kind, 40] <= 12, got
        assert got['OneAtATime', kind, 40] >= got['OneAtATime', kind, 5] + 35, got


def test_no_statement_takes_more_ids_than_the_limit(tmp_path, monkeypatch):
    """With the limit at 12 every read of the set evaluation goes out in pieces, in worlds
    small enough to compare in full, and no SELECT carries more than 12 ids and 6 others."""
    monkeypatch.setattr(core, 'IDS_PER_STATEMENT', 12)
    crowd = [f'p{i:02}' for i in range(20)]
    folders = [f'f{i:02}' for i in range(15)]
    before = [*[('...', 'folder', f, 'parent', 'doc', 'd') for f in folders],
              *[('viewer', 'folder', f, 'shared', 'doc', 'd') for f in folders],
              *[bare(p, 'viewer', f'folder:{folders[i % 15]}') for i, p in enumerate(crowd)],
              *[bare('*', 'viewer', f'folder:{f}') for f in folders[13:]],
              *[bare(p, 'blocked', f'folder:{f}') for p in crowd[:15] for f in folders[13:]]]
    batches = [adds(*[bare(p, 'hidden', 'doc:d') for p in crowd[5:]]),
               removes(('...', 'folder', 'f14', 'parent', 'doc', 'd')),
               removes(*[bare(p, 'hidden', 'doc:d') for p in crowd[5:]],
                       *[bare('*', 'viewer', f'folder:{f}') for f in folders[13:]])]
    grid = [('...', 'user', p, r, 'doc', 'd') for p in (*crowd, 'ghost', '*')
            for r in ('viewer', 'alias', 'shared')]
    engine = engine_for(tmp_path)
    new, old = _twins(engine, SCHEMA)
    with closing(new), closing(old):
        assert _step(new, old, adds(*before), grid) == (None, 'ok')
        for ops in batches:
            assert _step(new, old, ops, grid) == (None, 'ok')
        with _statements(engine) as seen:
            assert new.proc.reconcile('doc', 'viewer', 'd') is False
            assert new.proc.reconcile_subjects('doc', 'viewer', 'd', [
                ('...', 'user', p) for p in crowd]) is False
    assert max(n for sql, n in seen if sql == 'SELECT') <= 12 + 6
    assert core.IDS_PER_STATEMENT == 12 and sum(1 for sql, _ in seen if sql == 'SELECT') > 20


# The statements of those reads on a store of sets, measured 2026-12-29.
SET_STATEMENTS = {'sqlite': 26, 'postgresql': 22}


@pytest.mark.parametrize('rows', [False, True], ids=['sets', 'rows'])
def test_the_shipped_limit_fits_the_oldest_sqlite(tmp_path, rows):
    """The REAL limit, on reads larger than it: no statement passes 999 parameters, SQLite's
    limit before 3.32. The ids need not exist, only the statements are looked at. SABOTAGE,
    2026-12-24: IDS_PER_STATEMENT = 10**6 is red with "4001 parameters in one statement"."""
    w = World(engine_for(tmp_path), SCHEMA, rows=rows)
    with closing(w), _statements(w.engine) as seen:
        some = range(10**6, 10**6 + 1000)
        w.widx.idx._load_nodes(some)
        w.widx.idx._resolve_nodes([('...', 'user', f'x{i}', '') for i in some])
        with w.widx.idx._write_call() as m:
            m.read_block(some, some)
            m.read_into(some)
        most = max(n for _, n in seen)
        assert 900 <= most <= 999, f'{most} parameters in one statement'
        # What one row holds, not two reads of 500; a server takes the pairs as one array each.
        pairs = 4 * 3 + 2 if w.engine.dialect.name == 'sqlite' else 3
        if rows:
            assert len(seen) == 2 + 5 + pairs
        else:                   # a set's members are read by holder and pair family
            assert len(seen) == SET_STATEMENTS[w.engine.dialect.name], len(seen)


def test_the_writes_do_not_look_up_people_the_set_has_read(tmp_path, monkeypatch):
    """Adding a document to a folder ``n`` people see writes their edges together (since
    2026-12-25), and the keys after it find their nodes in memory. Statements, measured
    2026-12-25 on SQLite with 10 and 30 people: 32 and 32, and 47 and 67 with ``Overlay.find`` and
    ``Overlay.load_nodes`` asking for one node at a time (the permanent sabotage here). Before
    the overlay 71 and 71, before the batches 353 and 953."""
    got = {}
    engine = engine_for(tmp_path)
    for remembers in (True, False):
        if not remembers:
            for name in ('find', 'load_nodes'):
                real = getattr(overlay.Overlay, name)
                monkeypatch.setattr(overlay.Overlay, name, lambda self, some, real=real: {
                    k: v for one in some for k, v in real(self, [one]).items()})
        for n in (10, 30):
            w = World(engine, SCHEMA, store_id=f'{remembers}{n}', paranoia='off')
            with closing(w):
                w.run(*adds(*sees_f(*(f'p{i}' for i in range(n)))))
                with _statements(engine) as seen:
                    w.run(*adds(IN_F))
                got[remembers, n] = len(seen)
    assert got[True, 10] == got[True, 30] < got[False, 10] < got[False, 30], got


# every relation of a schema with a plain, a grant, a derived and an ordinary operand
OPERANDS = """model
  schema 1.1
type user
type org
  relations
    define viewer: [user]
    define unread: [user]
type folder
  relations
    define blocked: [user]
    define viewer: [user] but not blocked
type doc
  relations
    define parent: [folder, org]
    define hidden: [user]
    define base: [user]
    define grant: [folder#viewer] but not hidden
    define viewer: viewer from parent but not hidden
    define both: viewer and base
"""


def _operand_relations(object_type, kind, node):
    """The ``(type, relation)`` pairs ``_SetContext`` reads for one leaf."""
    if kind == 'closure':
        return {(object_type, node.predicate)}
    if kind == 'derived-computed':
        return {(object_type, node.relation)}
    if kind == 'derived-userset':
        return {(node.subject_type, node.subject_predicate)}
    assert kind == 'derived-ttu', kind
    return {(p, node.target_rel) for p in node.parent_types}


def test_no_operand_can_hold_for_every_object():
    """Why a set does not look for a ``T:*`` OBJECT: the compiler refuses the shape on whatever
    a plan reads. An accepted shape that some operand reads would be a silent wrong deny."""
    accepted = set()
    for t, r in [('org', 'viewer'), ('org', 'unread'), ('folder', 'blocked'),
                 ('folder', 'viewer'), ('doc', 'parent'), ('doc', 'hidden'), ('doc', 'base'),
                 ('doc', 'grant'), ('doc', 'viewer'), ('doc', 'both')]:
        try:
            rules = parse_openfga_schema(OPERANDS, object_wildcard_shapes=frozenset({(t, r)}))
        except UnsupportedByGraphIndex:
            continue
        accepted.add((t, r))
        shapes = rules.schema_info.object_wildcard_shapes
        for (ot, _rel), plan in rules.compiled.plans.items():
            for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True):
                read = _operand_relations(ot, spec.kind, node)
                assert not shapes & read, (t, r, spec.kind)
    assert accepted == {('org', 'unread')}
