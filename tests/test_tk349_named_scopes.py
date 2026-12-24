"""The cascade hands on the CHANGED PEOPLE, not "everyone", across every boolean joint.

One directed witness per joint. Each asserts two things after ONE cascade over a batch: every
answer equals the oracle's, and the scope the cascade scheduled for each key is the one
written here. The second half matters as much as the first: with whole-object scopes every
answer is right too, so a silent return to them would pass a test of answers alone.

THE SABOTAGES are permanent (``test_each_missed_name_is_a_wrong_answer``). Literal output of
all of them over all 20 witnesses, 2026-12-24, SQLite, "stale ALLOWs / wrong denies" of the
worst witness (no witness is red without a sabotage):

    drop_the_last_dependent: 17 of 20 red                    10 0 everyone is withdrawn
    drop_the_from_dependents: 12 of 20 red                   10 0 everyone is withdrawn
    fan_out_the_first_row_only: 4 of 20 red                   2 0 two people leave in one batch
    drop_one_name_of_a_residue_difference: 3 of 20 red        6 0 two of everyone are blocked
    hand_on_the_userset_instead_of_its_member: 14 of 20 red   6 0 two of everyone are blocked
    treat_a_star_as_a_person: 3 of 20 red                    20 0 everyone is withdrawn
    treat_a_star_change_as_its_exceptions: 2 of 20 red       15 0 everyone is withdrawn
    compare_a_residue_with_the_argument: 5 of 20 red         15 0 everyone is withdrawn
    ignore_the_residue_bumps: 5 of 20 red                    15 0 everyone is withdrawn
    name_the_parent_of_a_changed_parent_tuple: 2 of 20 red    4 2 a parent goes and a person changes

A star parent and a dead userset go to EVERYONE without a witness that needs it: naming
there gave no wrong answer in any witness, so only their scope is pinned.
"""

import json
from types import SimpleNamespace

import pytest

from tests.cascade_world import World, bare, engine_for, record_scopes
from zanzibar.graphindex.invariants import InvariantViolation
from zanzibar.graphindex.processor import SCOPE_LIMIT

SCHEMA = '''model
  schema 1.1
type user
type group
  relations
    define member: [user, user:*]
type org
  relations
    define viewer: [user, user:*]
type folder
  relations
    define blocked: [user, user:*]
    define viewer: [user, user:*, group#member] but not blocked
type doc
  relations
    define parent: [folder, org, org:*]
    define hidden: [user, group#member]
    define viewer: viewer from parent but not hidden
    define alias: viewer but not hidden
    define shared: [folder#viewer] but not hidden
    define aa: [user, group#member] but not hidden
'''
ALL = 'EVERYONE'

IN_F = ('...', 'folder', 'f', 'parent', 'doc', 'd')              # doc:d is in folder:f
E_IN_F = ('...', 'folder', 'f', 'parent', 'doc', 'e')
IN_O = ('...', 'org', 'o', 'parent', 'doc', 'd')
IN_ANY_ORG = ('...', 'org', '*', 'parent', 'doc', 'd')
GRANT = ('viewer', 'folder', 'f', 'shared', 'doc', 'd')           # shared: folder:f#viewer
GROUP_SEES_F = ('member', 'group', 'g', 'viewer', 'folder', 'f')
ELSEWHERE = [bare(x, 'aa', 'doc:z') for x in 'ab']                # keeps a and b alive


def adds(*raws):
    return [('add', r) for r in raws]


def removes(*raws):
    return [('remove', r) for r in raws]


def sees_f(*people):
    return [bare(x, 'viewer', 'folder:f') for x in people]


def all_f(names):
    """Every key below folder:f, when doc:d is in it and is granted its viewers."""
    return {'folder:f#viewer': names, 'doc:d#viewer': names, 'doc:d#alias': names,
            'doc:d#shared': names}


def through_from(names):
    return {'doc:d#viewer': names, 'doc:d#alias': names}


# name -> (tuples before, the batch, the scope of every key the cascade schedules)
CASES = {
    'one person joins': (
        [IN_F, GRANT, *sees_f('b')],
        adds(*sees_f('a')),
        all_f('a')),
    'one person leaves': (
        [IN_F, GRANT, *sees_f('a', 'b')],
        removes(*sees_f('a')),
        all_f('a')),
    'two people leave in one batch': (
        [IN_F, GRANT, *sees_f('a', 'b')],
        removes(*sees_f('a', 'b')),
        all_f('a b')),
    'one leaves, comes back, another leaves': (
        [IN_F, GRANT, *sees_f('a', 'b')],
        [*removes(*sees_f('a')), *adds(*sees_f('a')), *removes(*sees_f('b'))],
        {**all_f('b'), 'folder:f#viewer': 'a b'}),
    'two people leave an org read through from': (
        [IN_O, bare('a', 'viewer', 'org:o'), bare('b', 'viewer', 'org:o')],
        removes(bare('a', 'viewer', 'org:o'), bare('b', 'viewer', 'org:o')),
        through_from('a b')),
    'a person joins an org behind a star parent': (
        [IN_ANY_ORG],
        adds(bare('a', 'viewer', 'org:o2')),
        {'doc:d#viewer': ALL, 'doc:d#alias': 'a'}),
    'a group member leaves': (
        [IN_F, GRANT, GROUP_SEES_F, bare('a', 'member', 'group:g'), bare('b', 'member', 'group:g')],
        removes(bare('a', 'member', 'group:g')),
        all_f('a')),
    'the group itself leaves': (
        [IN_F, GRANT, GROUP_SEES_F, bare('a', 'member', 'group:g')],
        removes(GROUP_SEES_F),
        all_f('a group:g#member')),
    'an empty group leaves': (
        [IN_F, GRANT, GROUP_SEES_F],
        removes(GROUP_SEES_F),
        all_f('group:g#member')),
    'one of everyone is blocked': (
        [IN_F, GRANT, *sees_f('*'), *ELSEWHERE],
        adds(bare('a', 'blocked', 'folder:f')),
        all_f('a')),
    'two of everyone are blocked': (
        [IN_F, GRANT, *sees_f('*')],
        adds(bare('a', 'blocked', 'folder:f'), bare('b', 'blocked', 'folder:f')),
        all_f('a b')),
    'one of everyone is unblocked': (
        [IN_F, GRANT, *sees_f('*'), *ELSEWHERE, bare('a', 'blocked', 'folder:f')],
        removes(bare('a', 'blocked', 'folder:f')),
        all_f('a')),
    'everyone is withdrawn': (
        [IN_F, GRANT, *sees_f('*'), *ELSEWHERE],
        removes(*sees_f('*')),
        all_f(ALL)),
    'everyone is blocked': (
        [IN_F, GRANT, *sees_f('a', 'b')],
        adds(bare('*', 'blocked', 'folder:f')),
        {**all_f('a b'), 'folder:f#viewer': ALL}),
    "an org's everyone is withdrawn": (
        [IN_O, bare('*', 'viewer', 'org:o'), *ELSEWHERE],
        removes(bare('*', 'viewer', 'org:o')),
        through_from(ALL)),
    'a parent tuple is removed': (
        [IN_F, E_IN_F, *sees_f('a')],
        removes(IN_F),
        {'doc:d#viewer': ALL, 'doc:d#alias': 'a folder:f#viewer'}),
    'a parent goes and a person changes': (
        [IN_F, E_IN_F, IN_O, *sees_f('a'), bare('b', 'viewer', 'org:o')],
        [*removes(IN_F, bare('b', 'viewer', 'org:o')), *adds(bare('c', 'viewer', 'org:o'))],
        {'doc:d#viewer': ALL, 'doc:d#alias': 'a b c folder:f#viewer'}),
    'a stored grant is removed': (
        [GRANT, *sees_f('a')],
        removes(GRANT),
        {'doc:d#shared': ALL}),
    'a person leaves everything and has no node left': (
        [IN_F, GRANT, bare('a', 'aa', 'doc:e'), *sees_f('a', 'b')],
        removes(*sees_f('a'), bare('a', 'aa', 'doc:e')),
        {**all_f('a'), 'doc:e#aa': 'a'}),
    'a group nobody recorded leaves and dies': (
        [('member', 'group', 'g', 'aa', 'doc', 'e'), ('member', 'group', 'g', 'hidden', 'doc', 'e')],
        removes(('member', 'group', 'g', 'aa', 'doc', 'e'), ('member', 'group', 'g', 'hidden', 'doc', 'e')),
        {f'doc:e#{r}': ALL for r in ('viewer', 'alias', 'shared', 'aa')}),
}


def show(scope):
    if scope is None:
        return ALL
    return ' '.join(sorted(n if p == '...' and t == 'user' else f'{t}:{n}' + ('' if p == '...' else f'#{p}')
                           for p, t, n in scope))


SUBJECTS = [('...', 'user', x) for x in ('a', 'b', 'c', 'ghost', '*')] + [
    ('member', 'group', 'g'), ('viewer', 'folder', 'f'), ('viewer', 'org', 'o')]
GRID = [(*s, r, 'doc', d) for s in SUBJECTS for r in ('viewer', 'alias', 'shared', 'aa')
        for d in 'de'] + [(*s, 'viewer', 'folder', 'f') for s in SUBJECTS]


def run_case(tmp_path, name, *, sabotage=None, paranoia='residue'):
    """The world after the case's batch, and the scopes its one cascade scheduled. The
    state BEFORE the batch is built by the real code; only the batch runs sabotaged."""
    before, batch, _ = CASES[name]
    w = World(engine_for(tmp_path), SCHEMA, paranoia=paranoia)
    for raw in before:
        w.run(('add', raw))
    seen = record_scopes(w.proc)
    if sabotage is not None:
        sabotage(w.proc)
    w.run(*batch)
    return w, {f'{t}:{n}#{r}': show(s) for (t, r, n), s in seen.items()}


@pytest.mark.parametrize('name', CASES)
def test_the_changed_people_cross_every_joint(tmp_path, name):
    w, scopes = run_case(tmp_path, name)
    assert scopes == CASES[name][2]
    assert w.diffs(GRID) == ([], [])
    w.audit()
    w.close()


# --------------------------------------------------------------------------- #
# sabotages: one narrow, plausible mistake per joint, on the batch's cascade only
# --------------------------------------------------------------------------- #

def _edit_dependents(proc, edit):
    deps = proc.compiled.dependents
    for source in list(deps):
        deps[source] = edit(deps[source])


def drop_the_last_dependent(proc):
    _edit_dependents(proc, lambda edges: edges[:-1])


def drop_the_from_dependents(proc):
    _edit_dependents(proc, lambda edges: [e for e in edges if e.via != 'ttu'])


def fan_out_the_first_row_only(proc):
    """The one-pass mapper: each object is handed on at its first row."""
    real_map, real_fan = proc._map_deltas_to_keys, proc._fan_out

    def mapped(rows):
        first = {}
        for r in rows:
            first.setdefault((r.object_type, r.object_predicate, r.object_name),
                             (r.subject_predicate, r.subject_type, r.subject_name))
        proc._fan_out = lambda source, name, keys, scope: real_fan(
            source, name, keys, scope and {first[(*source, name)]})
        try:
            return real_map(rows)
        finally:
            proc._fan_out = real_fan
    proc._map_deltas_to_keys = mapped


def _after_bump(proc, edit):
    real = proc._bump

    def bump(key, *args):
        real(key, *args)
        if proc._bumped.get(key):
            proc._bumped[key] = edit(key, proc._bumped[key])
    proc._bump = bump


def drop_one_name_of_a_residue_difference(proc):
    _after_bump(proc, lambda key, names: set(sorted(names)[1:]))


def hand_on_the_userset_instead_of_its_member(proc):
    _after_bump(proc, lambda key, names: {(key[1], key[0], key[2])})
    real = proc._fan_out
    proc._fan_out = lambda source, name, keys, scope: real(
        source, name, keys, scope and {(source[1], source[0], name)})


def treat_a_star_as_a_person(proc):
    proc._nameable = lambda s: True


def treat_a_star_change_as_its_exceptions(proc):
    real = proc._bump

    def bump(key, row, stars, neg, upos):
        old = frozenset() if row is None else frozenset(map(tuple, json.loads(row.stars)))
        real(key, row, old, neg, upos)
    proc._bump = bump


def compare_a_residue_with_the_argument(proc):
    real = proc._bump
    proc._bump = lambda key, row, stars, neg, upos: real(
        key, SimpleNamespace(stars=json.dumps(sorted(stars)), neg=json.dumps(sorted(neg)),
                             upos=json.dumps(sorted(upos))), stars, neg, upos)


def ignore_the_residue_bumps(proc):
    proc._bump = lambda *args: None


def name_the_parent_of_a_changed_parent_tuple(proc):
    real = proc._map_deltas_to_keys

    def mapped(rows):
        keys = real(rows)
        for r in rows:
            for e in proc.compiled.tupleset_feeders.get((r.object_type, r.object_predicate), []):
                keys[(*e.dependent, r.object_name)] = {
                    (r.subject_predicate, r.subject_type, r.subject_name)}
        return keys
    proc._map_deltas_to_keys = mapped


# sabotage -> (the witness, its literal verdict: stale ALLOWs, wrong denies)
SABOTAGES = {
    drop_the_last_dependent: ('two people leave in one batch', (4, 0)),
    drop_the_from_dependents: ('two people leave in one batch', (4, 0)),
    fan_out_the_first_row_only: ('two people leave in one batch', (2, 0)),
    drop_one_name_of_a_residue_difference: ('two of everyone are blocked', (6, 0)),
    hand_on_the_userset_instead_of_its_member: ('two of everyone are blocked', (6, 0)),
    treat_a_star_as_a_person: ('everyone is withdrawn', (20, 0)),
    treat_a_star_change_as_its_exceptions: ('everyone is withdrawn', (15, 0)),
    compare_a_residue_with_the_argument: ('two of everyone are blocked', (6, 0)),
    ignore_the_residue_bumps: ('two of everyone are blocked', (6, 0)),
    name_the_parent_of_a_changed_parent_tuple: ('a parent tuple is removed', (2, 0)),
}


@pytest.mark.parametrize('sabotage', SABOTAGES, ids=lambda f: f.__name__)
def test_each_missed_name_is_a_wrong_answer(tmp_path, sabotage):
    case, verdict = SABOTAGES[sabotage]
    w, _ = run_case(tmp_path, case, sabotage=sabotage)
    allow, deny = w.diffs(GRID)
    assert (len(allow), len(deny)) == verdict
    w.close()


def test_the_fixpoint_tier_judges_the_scopes(tmp_path):
    """At paranoia ``'fixpoint'`` every scheduled key is reconciled again WHOLE and must not
    change, so a scope that is too small aborts the write instead of committing it."""
    with pytest.raises(InvariantViolation, match='I9: the cascade left derived state STALE'):
        run_case(tmp_path, 'two people leave in one batch', paranoia='fixpoint',
                 sabotage=fan_out_the_first_row_only)


@pytest.mark.parametrize('people, crossed', [(SCOPE_LIMIT, 'named'), (SCOPE_LIMIT + 1, ALL)])
def test_a_scope_over_the_limit_crosses_as_everyone(tmp_path, people, crossed):
    """The limit is on what CROSSES. The key that owns the changed leaf keeps its names at
    any number: a batch must not cost more there than the people in it."""
    crowd = [f'p{i}' for i in range(people)]
    w = World(engine_for(tmp_path), SCHEMA)
    w.run(('add', IN_F))
    seen = record_scopes(w.proc)
    w.run(*adds(*sees_f(*crowd)))
    names = {('...', 'user', p) for p in crowd}
    assert seen == {('folder', 'viewer', 'f'): names,
                    ('doc', 'viewer', 'd'): names if crossed == 'named' else None,
                    ('doc', 'alias', 'd'): names if crossed == 'named' else None}
    assert w.diffs([('...', 'user', p, r, 'doc', 'd') for p in (*crowd, 'ghost')
                    for r in ('viewer', 'alias')]) == ([], [])
    w.close()


def test_one_removal_that_cuts_two_edges_of_a_path_still_names_the_person(tmp_path):
    """One tuple out cuts the first and the last leg of ``a``'s path at once, so in the final
    graph nothing next to ``can`` remembers who stood behind it. The rows do: the closure
    writes one per flipped pair while it changes. A mapper that rebuilt the pairs from the
    final graph would lose ``a`` and leave a stale ALLOW."""
    schema = """model
  schema 1.1
type user
type folder
  relations
    define t1: [user]
    define t2: [doc#r1]
type doc
  relations
    define parent: [folder]
    define blk: [user]
    define r1: t1 from parent
    define r2: t2 from parent
    define can: r2 but not blk
"""
    link = ('...', 'folder', 'f', 'parent', 'doc', 'd')
    w = World(engine_for(tmp_path), schema)
    for raw in (link, ('r1', 'doc', 'd', 't2', 'folder', 'f'), bare('a', 't1', 'folder:f')):
        w.run(('add', raw))
    assert w.widx.check('...', 'user', 'a', 'can', 'doc', 'd')
    seen = record_scopes(w.proc)
    w.run(('remove', link))
    assert ('...', 'user', 'a') in seen['doc', 'can', 'd']
    assert w.diffs([('...', 'user', x, 'can', 'doc', 'd') for x in ('a', 'b')]) == ([], [])
    w.close()


def test_a_recursive_component_hands_named_people_to_its_dependents(tmp_path):
    """Inside a recursive component (two pages that are each other's parent) everyone is
    solved again; the relation OUTSIDE it hears only of the person who changed."""
    schema = """model
  schema 1.1
type user
type doc
  relations
    define parent: [doc]
    define entry: [user]
    define ok: [user]
    define blocked: [user]
    define view: (entry or view from parent) and ok
    define final: view but not blocked
"""
    w = World(engine_for(tmp_path), schema)
    w.run(*adds(('...', 'doc', 'd1', 'parent', 'doc', 'd2'), ('...', 'doc', 'd2', 'parent', 'doc', 'd1'),
                *[bare(x, 'ok', f'doc:{d}') for x in 'ab' for d in ('d1', 'd2')],
                bare('a', 'entry', 'doc:d1'), bare('b', 'entry', 'doc:d1')))
    seen = record_scopes(w.proc)
    w.run(('remove', bare('a', 'entry', 'doc:d1')))
    grid = [('...', 'user', x, r, 'doc', d) for x in ('a', 'b', 'c') for r in ('view', 'final')
            for d in ('d1', 'd2')]
    assert w.diffs(grid) == ([], [])
    assert w.widx.check('...', 'user', 'b', 'final', 'doc', 'd2')
    everyone_moved = {('...', 'user', x) for x in 'ab'}        # the solve clears and re-derives
    assert seen['doc', 'final', 'd1'] == seen['doc', 'final', 'd2'] == everyone_moved
    w.audit()
    w.close()
