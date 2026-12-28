"""Graph ``lookup`` and ``lookup_reverse`` and set-engine ``expand`` after writes whose recursive
component went through the blocks (TK-383), against ``tests/oracle.py``: the worlds of the
ordered solve, one with object wildcards (``folder:*``, ``group:*``), and one where a
block-decided key lets everyone in but some (``user:*`` with ``but not``).
"""
from __future__ import annotations

import random

import pytest

from tests import cascade_world as cw
from tests import test_lookup_oracle as surfaces
from tests import test_tk349_ordered_solve as worlds
from tests import test_tk383_levels as levels
from tests import test_tk383_outbox_chunks as ch
from tests.dbengine import rdbms_dsn, rdbms_required
from tests.oracle import Oracle, OracleTuple
from zanzibar.graphindex import overlay
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.schema import parse_schema_ast

#: ``folder:*`` and ``group:*`` grants, read by the recursive relation through usersets (an
#: object wildcard may not flow into a derived relation any other way)
OWC = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type folder
  relations
    define parent: [folder]
    define pin: [user, group#member]
    define entry: [user, user:*, group#member, folder#pin]
    define blocked: [user, group#member, folder#pin]
    define view: (entry or view from parent) but not blocked
    define final: view but not blocked
'''
OWC_SHAPES = frozenset({('folder', 'pin'), ('group', 'member')})
FOLDERS = [f'f{i}' for i in range(5)]


def _owc_history(seed, steps):
    """A tree of folders whose entries read ``folder#pin`` and ``group#member``, some granted
    on ``folder:*`` and ``group:*``, then adds and removals."""
    rng = random.Random(seed)
    f0, *rest = FOLDERS
    under = list(zip(rest, (f0, f0, f0, rest[0]), strict=True))
    pool = [('...', 'user', u, 'pin', 'folder', o) for u in ch.USERS for o in (*FOLDERS, '*')]
    pool += [('...', 'user', u, 'member', 'group', o) for u in ch.USERS for o in ('g', 'h', '*')]
    pool += [('pin', 'folder', a, r, 'folder', b) for a in FOLDERS for b in FOLDERS
             for r in ('entry', 'blocked')]
    pool += [('member', 'group', 'g', r, 'folder', o) for o in FOLDERS
             for r in ('entry', 'blocked', 'pin')]
    pool += [('...', 'user', '*', 'entry', 'folder', o) for o in FOLDERS]
    pool += [('...', 'folder', a, 'parent', 'folder', b) for a in FOLDERS for b in FOLDERS]
    have = [('...', 'folder', parent, 'parent', 'folder', child) for child, parent in under]
    have += [('pin', 'folder', f1, 'entry', 'folder', f0) for f1 in (rest[0], rest[1])]
    have += [('member', 'group', 'g', 'entry', 'folder', f0),
             ('...', 'user', 'u0', 'pin', 'folder', '*'),
             ('...', 'user', 'u1', 'member', 'group', '*'),
             ('...', 'user', 'u2', 'member', 'group', 'g')]
    first, have = have, []
    for t in first:
        have.append(t)
        yield 'add', t, have
    for _ in range(steps):
        if have and rng.random() < 0.4:
            t = rng.choice(have)
            have.remove(t)
            yield 'remove', t, have
        else:
            t = rng.choice(pool)
            if t not in have:
                have.append(t)
                yield 'add', t, have


#: ``user:*`` let in and some blocked: the recursive keys record who is left out
STARRED = '''model
  schema 1.1
type user
type page
  relations
    define parent: [page]
    define entry: [user, user:*]
    define blocked: [user]
    define view: (entry or view from parent) but not blocked
    define final: view but not blocked
'''


def _starred_history(seed, steps):
    """A tree with blocks on it, then ``user:*`` at the root, then adds and removals."""
    rng = random.Random(seed)
    root, *rest = ch.PAGES
    under = list(zip(rest, (root, root, root, rest[0]), strict=True))
    pool = [('...', 'user', u, r, 'page', p) for u in ch.USERS for p in ch.PAGES
            for r in ('entry', 'blocked')]
    pool += [('...', 'user', '*', 'entry', 'page', p) for p in ch.PAGES]
    first = [worlds.up(child, parent) for child, parent in under]
    first += [('...', 'user', 'u1', 'blocked', 'page', rest[0]),
              ('...', 'user', 'u2', 'blocked', 'page', rest[1]),
              ('...', 'user', '*', 'entry', 'page', root)]
    have: list = []
    for t in first:
        have.append(t)
        yield 'add', t, have
    for _ in range(steps):
        if have and rng.random() < 0.4:
            t = rng.choice(have)
            have.remove(t)
            yield 'remove', t, have
        else:
            t = rng.choice(pool)
            if t not in have:
                have.append(t)
                yield 'add', t, have


def _universe(schema):
    """``(subjects, objects)`` asked about."""
    pages = ch.PAGES if schema is not OWC else FOLDERS
    kind = 'folder' if schema is OWC else 'page'
    rels = ('view', 'final', 'edit') if schema is worlds.MIXED else ('view', 'final')
    subjects = [('...', 'user', u) for u in (*ch.USERS, 'ghost', '*')]
    subjects += [('view', kind, p) for p in (*pages[:2], 'nowhere')]
    if schema not in (worlds.NEST, STARRED):
        subjects += [('member', 'group', g) for g in ('g', 'h')]
    if schema is OWC:
        subjects += [('pin', 'folder', f) for f in FOLDERS[:3]]
    objects = [(r, kind, p) for r in rels for p in (*pages, 'nowhere', '*')]
    return subjects, objects


def _surfaces_agree(store, schema, ast, have):
    oracle, memo = Oracle(schema, [OracleTuple(*t) for t in have]), {}

    def oc(*q):
        if q not in memo:
            memo[q] = oracle.check(*q)
        return memo[q]

    subjects, objects = _universe(schema)
    widx, ids = store.store.widx, {}
    for subject in subjects:
        surfaces._check_graph_forward(widx, ast, oc, subject, objects, widx.lookup(*subject),
                                      ids)
    for obj in objects:
        surfaces._check_graph_reverse(widx, oc, subjects, obj, widx.lookup_reverse(*obj), ids)
    store.store.source.catch_up_evaluator()
    se = store.store.source.engine
    for obj in objects:
        surfaces._check_set_expand(se, oc, subjects, obj, se.expand(*obj))
    store.session.rollback()


def _walk(engine, name, seed, *, sets, steps, bound=None):
    """Returns ``(writes, largest batch of recursive keys the blocks evaluated, recursive keys
    they decided with someone left out)``. ``bound``: pairs held in memory."""
    schema = {'owc': OWC, 'starred': STARRED}.get(name) or ch.SCHEMAS[name]
    shapes = OWC_SHAPES if name == 'owc' else frozenset()
    if name == 'owc':
        history = _owc_history(seed, steps)
    elif name == 'starred':
        history = _starred_history(seed, steps)
    else:
        history = ch._history(schema, seed, steps, start=levels._wide)
    store = ch._Stored(engine, schema, f'{name}{seed}', sets=sets, sync=True, chunk=ch.WHOLE,
                       shapes=shapes)
    ast, done, together, left_out = parse_schema_ast(schema), 0, [0], []
    real, decide = DeltaProcessor._evaluate_stratum, DeltaProcessor._decide_piece

    def spy(self, scopes):
        if any(self.compiled.plans[k[:2]].scc is not None for k in scopes):
            together.append(len(scopes))
        return real(self, scopes)

    def watch(self, piece):
        changes = decide(self, piece)
        left_out.extend(c.key for c in changes
                        if c.neg and self.compiled.plans[c.key[:2]].scc is not None)
        return changes

    try:
        with pytest.MonkeyPatch.context() as mp:
            mp.setattr(DeltaProcessor, '_evaluate_stratum', spy)
            mp.setattr(DeltaProcessor, '_decide_piece', watch)
            if bound is not None:
                mp.setattr(overlay, 'PAIRS_IN_MEMORY', bound)
            for op, raw, have in history:
                outcome = store.apply(op, raw)
                if outcome != 'ok':
                    (have.remove if op == 'add' else have.append)(raw)
                    continue
                done += 1
                try:
                    _surfaces_agree(store, schema, ast, have)
                except AssertionError as e:
                    raise AssertionError(f'{name} seed {seed} write {done} {op} {raw}: '
                                         f'{e}') from e
        return done, max(together), len(left_out)
    finally:
        store.session.close()


WORLDS = {'view': 3, 'gated': 4, 'mixed': 5, 'nest': 6, 'owc': 8, 'starred': 10}


@pytest.mark.parametrize('sets', [False, True], ids=['rows', 'sets'])
@pytest.mark.parametrize('name', WORLDS)
def test_the_lookups_after_block_solved_writes_are_the_oracles(name, sets):
    done, largest, _ = _walk(cw._memory_engine(None), name, WORLDS[name], sets=sets, steps=12)
    assert done >= 12
    assert largest > 1                              # the blocks took keys of the component


@pytest.mark.parametrize('bound', [None, 4], ids=['default', 'small'])
def test_the_blocks_decide_keys_that_leave_someone_out(bound):
    done, largest, left_out = _walk(cw._memory_engine(None), 'starred', WORLDS['starred'],
                                    sets=True, steps=12, bound=bound)
    assert done >= 12
    assert left_out > 0 and largest > 1


@pytest.mark.parametrize('bound', [None, 4], ids=['default', 'small'])
def test_blocks_that_drop_every_exclusion_are_seen_by_the_lookups(monkeypatch, bound):
    """SABOTAGE, permanent: every change of a block loses its ``neg``. RUN 2026-12-28, at both
    bounds: at write 7, ``graph.lookup('...', 'user', 'u1') leaked page:p1#view (oracle says no
    access)``."""
    real = DeltaProcessor._decide_piece

    def lets_all_in(self, piece):
        changes = real(self, piece)
        for change in changes:
            change.neg = set()
        return changes

    monkeypatch.setattr(DeltaProcessor, '_decide_piece', lets_all_in)
    with pytest.raises(AssertionError, match='oracle'):
        _walk(cw._memory_engine(None), 'starred', WORLDS['starred'], sets=True, steps=12,
              bound=bound)


def test_blocks_that_forget_a_removal_are_seen_by_the_lookups(monkeypatch):
    """SABOTAGE, permanent: blocks that never take an edge away, over the ``owc`` history.
    RUN 2026-12-28: at write 11, a removal, ``graph.lookup('...', 'user', 'u1') leaked
    folder:f0#view (oracle says no access)``."""
    real = DeltaProcessor._decide_piece

    def forgets(self, piece):
        changes = real(self, piece)
        for change in changes:
            change.remove = []
        return changes

    monkeypatch.setattr(DeltaProcessor, '_decide_piece', forgets)
    with pytest.raises(AssertionError, match='oracle'):
        _walk(cw._memory_engine(None), 'owc', WORLDS['owc'], sets=True, steps=30)


def test_the_lookups_on_the_database_of_the_run(tmp_path):
    done, _largest, _ = _walk(cw.engine_for(tmp_path), 'owc', 9, sets=True, steps=6)
    assert done >= 8


if rdbms_dsn() is None and not rdbms_required():
    del test_the_lookups_on_the_database_of_the_run
