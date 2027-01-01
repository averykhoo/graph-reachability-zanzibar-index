"""``lookup`` of a group as the subject works out each moved relation as a SET
(``graphindex/selfsets.py``), not one ``check`` per object. The dangerous side is a wrong
ALLOW: an object listed that ``check`` refuses; every answer here is compared with the oracle,
in both lookup directions and ``check``.

Row: TK-384. Evidence: docs/evidence/tk384-organization-lookup-2026-12-31/README.md. Sabotage
runs are in the docstrings. With ``ZANZIBAR_TEST_DSN`` set the store worlds live on that server.
"""
from __future__ import annotations

import random
import re
from collections import Counter

import pytest
from sqlmodel import Session

import tests.test_tk356_group_reads as g
import tests.test_tk369_pair_reads as t369
from tests.dbengine import shared_engine
from zanzibar.graphindex import pairreads
from zanzibar.graphindex.selfsets import SelfSets
from zanzibar.graphindex.wildcard import WildcardIndex

pytestmark = pytest.mark.filterwarnings('ignore')

T = g.T


@pytest.fixture
def engine(tmp_path):
    e = shared_engine(tmp_path, 'tk384.db')
    yield e
    e.dispose()


@pytest.fixture
def taken(monkeypatch):
    """What the sets did: plan node kinds, recursive components and stored ``T:*`` parents."""
    seen: Counter = Counter()

    def noted(name, label):
        real = getattr(SelfSets, name)

        def f(self, *a):
            seen.update(label(*a))
            return real(self, *a)
        monkeypatch.setattr(SelfSets, name, f)
    noted('_node', lambda t, node: [type(node).__name__])
    noted('_solve', lambda members: ['solve'])
    noted('_children', lambda keys, t, rel: ['star parent'] * any(k[2] == '*' for k in keys))
    return seen


def _ask(engine, text, tuples, subject=('member', 'org', '1')):
    """Every userset subject of the world, every read, against the oracle; the answers of
    ``lookup`` for ``org:1#member`` as ``(type, name, relation)``."""
    with Session(engine) as s:
        w = t369.World(s, (text, frozenset(), tuples))
        assert sorted(w.stored) == sorted(tuples)
        seen: Counter = Counter()
        g._compare_reads(w, w.sets, g._usersets(w), seen)
        assert seen['check allow'] and seen['check deny'], seen
        res = w.sets.lookup(*subject)
        return g._keys(w.sets, res.node_ids, res.implicit_keys)


# --------------------------------------------------------------------------- #
# Each leaf of a plan, over more than one object
# --------------------------------------------------------------------------- #

_ORG = g._type('org', member='[user]', can_use='member', banned='[user]',
               ok='can_use but not banned')

#: name -> (schema, tuples, listed for org:1#member, not listed). ``org:1#member`` is in
#: ``org:1#can_use`` only by being a member of itself, so every one of these moves.
CASES = {
    # ``from``: the children of the spaces the group can manage, one of them excluded
    'children-of-a-set': (
        g._text(_ORG,
                g._type('space', org='[org]', admin='[org#member]',
                        manage='admin and can_use from org'),
                g._type('page', space='[space]', banned='[user]', locked='[space]',
                        edit='manage from space but not banned')),
        [T('...', 'org', '1', 'org', 'space', 's1'), T('...', 'org', '1', 'org', 'space', 's2'),
         T('member', 'org', '1', 'admin', 'space', 's1'),
         T('...', 'space', 's1', 'space', 'page', 'p1'),
         T('...', 'space', 's1', 'space', 'page', 'p2'),
         T('...', 'space', 's2', 'space', 'page', 'p3'),
         T('...', 'user', 'u', 'banned', 'page', 'p1')],
        {('page', 'p1', 'edit'), ('page', 'p2', 'edit'), ('space', 's1', 'manage')},
        {('page', 'p3', 'edit'), ('space', 's2', 'manage')}),
    # a granted userset whose own membership is derived
    'userset-grant': (
        g._text(_ORG, g._type('doc', blocked='[org#member]', view='[org#ok]',
                              other='[org#ok] but not blocked')),
        [T('ok', 'org', '1', 'view', 'doc', '1'), T('ok', 'org', '2', 'view', 'doc', '2'),
         T('ok', 'org', '1', 'view', 'doc', '3'), T('ok', 'org', '1', 'other', 'doc', '1'),
         T('member', 'org', '1', 'blocked', 'doc', '1'),
         T('...', 'user', 'u', 'member', 'org', '2')],
        {('doc', '1', 'view'), ('doc', '3', 'view')},
        {('doc', '2', 'view'), ('doc', '1', 'other')}),
    # a stored ``team:*`` parent beside a parent type whose target is derived (a star on that
    # type is refused): any instance that holds the target serves
    'star-parent': (
        g._text(_ORG, g._type('team', ok='[user, org#can_use]'),
                g._type('doc', src='[org, team:*]', banned='[user]',
                        view='ok from src but not banned')),
        [T('...', 'team', '*', 'src', 'doc', '1'), T('...', 'org', '1', 'src', 'doc', '2'),
         T('...', 'org', '2', 'src', 'doc', '3'), T('can_use', 'org', '1', 'ok', 'team', 't'),
         T('...', 'user', 'u', 'member', 'org', '1')],
        {('doc', '1', 'view'), ('doc', '2', 'view')}, {('doc', '3', 'view')}),
    # an ordinary target beside a derived one: ``team:t`` holds its own ``ok`` only by being
    # a member of itself
    'own-object-of-an-ordinary-target': (
        g._text(_ORG, g._type('team', member='[user]', ok='member'),
                g._type('doc', src='[org, team]', banned='[user]',
                        view='ok from src but not banned')),
        [T('...', 'team', '1', 'src', 'doc', '1'), T('...', 'team', '2', 'src', 'doc', '2'),
         T('...', 'user', 'u', 'member', 'team', '1'), T('...', 'user', 'u', 'member', 'team', '2'),
         T('...', 'user', 'u', 'member', 'org', '1')],
        {('doc', '1', 'view')}, {('doc', '2', 'view')}),
    # stored for the group, refused with the rule: it is excluded as a member of ``org:2``
    'stored-but-refused': (
        g._text(g._type('org', member='[user, org#any]', any='member'),
                g._type('doc', blocked='[org#member]',
                        view='[org#member] but not blocked')),
        [T('any', 'org', '1', 'member', 'org', '2'), T('member', 'org', '2', 'blocked', 'doc', '1'),
         T('member', 'org', '1', 'view', 'doc', '1'), T('member', 'org', '1', 'view', 'doc', '2')],
        {('doc', '2', 'view')}, {('doc', '1', 'view')}),
    # ``from`` itself, repeatedly, round a data cycle and down a chain
    'recursive': (
        g._text(_ORG, g._type('folder', parent='[folder]', banned='[user]',
                              admin='[org#can_use]',
                              view='(admin or view from parent) but not banned')),
        [T('can_use', 'org', '1', 'admin', 'folder', 'a'),
         T('...', 'folder', 'a', 'parent', 'folder', 'b'),
         T('...', 'folder', 'b', 'parent', 'folder', 'c'),
         T('...', 'folder', 'c', 'parent', 'folder', 'd'),
         T('...', 'folder', 'd', 'parent', 'folder', 'b'),
         T('...', 'folder', 'x', 'parent', 'folder', 'y'),
         T('...', 'user', 'u', 'member', 'org', '1')],
        {('folder', n, 'view') for n in 'abcd'}, {('folder', 'x', 'view'), ('folder', 'y', 'view')}),
    # the subject's own object read from another one: ``org:1`` is the parent of itself and
    # of ``org:2``
    'own-object-as-parent': (
        g._text(g._type('org', member='[user]', can_use='member', up='[org]',
                        banned='[user]', ok='can_use but not banned',
                        below='ok from up but not banned')),
        [T('...', 'org', '1', 'up', 'org', '1'), T('...', 'org', '1', 'up', 'org', '2'),
         T('...', 'user', 'u', 'member', 'org', '1'),
         T('...', 'user', 'u', 'member', 'org', '2')],
        {('org', '1', 'ok'), ('org', '1', 'below'), ('org', '2', 'below')},
        {('org', '2', 'ok')}),
}


@pytest.mark.parametrize('case', sorted(CASES))
def test_each_leaf_over_many_objects(engine, taken, case):
    """Sabotage (2026-12-31), one at a time on SQLite, then restored; the first line of each
    ``AssertionError``:

    * no ``T:*`` arm for a ``from`` -- ``star-parent`` alone:
      ``('lookup', ('can_use', 'org', '1'), ('view', 'doc', '1'), True)``
    * the own object not decided by ``check`` -- ``own-object-as-parent`` among 6:
      ``('lookup', ('can_use', 'org', '1'), ('below', 'org', '2'), True)``
    * a recursive component solved in one round -- ``recursive`` among 5:
      ``('lookup', ('admin', 'folder', 'a'), ('view', 'folder', 'b'), True)``
    * ``but not`` ignored -- ``stored-but-refused`` and ``userset-grant``:
      ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), False)``
    * ``and`` takes its first side only -- random worlds 0, 2, 3:
      ``('lookup', ('r1', 'a', '1'), ('r2', 'b', '1'), False)``
    * a set of an ordinary relation lacks the subject's own object --
      ``own-object-of-an-ordinary-target`` alone:
      ``('lookup', ('member', 'team', '1'), ('view', 'doc', '1'), True)``
    * the seed nodes not read (``wildcard.py::_self_nodes``) -- 6, ``children-of-a-set``:
      ``('lookup', ('member', 'org', '1'), ('edit', 'page', 'p1'), True)``
    * every relation read as stored -- all 12 of the module, the same line first
    * the stored answers of a moved relation kept beside its set -- ``stored-but-refused``
      alone: ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), False)``"""
    text, tuples, listed, absent = CASES[case]
    subject = ('member', 'team' if case == 'own-object-of-an-ordinary-target' else 'org', '1')
    got = _ask(engine, text, tuples, subject)
    assert listed <= got and not (absent & got), sorted(got)
    assert taken, 'no set was worked out'
    want = {'children-of-a-set': 'PDerivedTTU', 'userset-grant': 'PDerivedUserset',
            'star-parent': 'star parent', 'recursive': 'solve',
            'own-object-of-an-ordinary-target': 'PDerivedTTU', 'stored-but-refused': 'PExclusion',
            'own-object-as-parent': 'PDerivedTTU'}[case]
    assert taken[want], taken


# --------------------------------------------------------------------------- #
# A stored ``T:*`` parent and a name no tuple mentions
# --------------------------------------------------------------------------- #

_STAR = g._text(
    g._type('org', member='[user]', banned='[user]', ok='member but not banned', can='ok'),
    g._type('team', member='[user]', ok='member', can='ok'),
    g._type('doc', src='[org, team:*]', banned='[user]',
            view='(ok from src or can from src) but not banned'))

#: name -> (subject, is ``doc:1#view`` listed). Only ``team:t`` is in a tuple.
STAR_CASES = {
    # no instance holds ``ok``: ``team:ghost`` does, but no tuple names it
    'unmentioned': (('member', 'team', 'ghost'), False),
    # a ``from`` target itself: a ``team:*`` parent holds every such userset
    'unmentioned-own-shape': (('ok', 'team', 'ghost'), True),
    # the subject's own object is the one instance
    'mentioned': (('member', 'team', 't'), True),
}


@pytest.mark.parametrize('case', sorted(STAR_CASES))
def test_a_star_parent_counts_only_instances_and_the_own_shape(engine, taken, case):
    """Sabotage (2027-01-01), one at a time on SQLite, then restored:

    * the star parent added whenever any name holds the target -- ``unmentioned``:
      ``('lookup', ('member', 'team', 'ghost'), ('view', 'doc', '1'), False)``
    * no rule for the subject's own shape -- ``unmentioned-own-shape``:
      ``('lookup', ('ok', 'team', 'ghost'), ('view', 'doc', '1'), True)``
    * the subject's own name never an instance -- ``mentioned``:
      ``('lookup', ('member', 'team', 't'), ('view', 'doc', '1'), True)``"""
    subject, listed = STAR_CASES[case]
    tuples = [T('...', 'team', '*', 'src', 'doc', '1'), T('...', 'user', 'u', 'member', 'team', 't')]
    with Session(engine) as s:
        w = t369.World(s, (_STAR, frozenset(), tuples))
        g._compare_reads(w, w.sets, [subject], Counter())
        res = w.sets.lookup(*subject)
        got = g._keys(w.sets, res.node_ids, res.implicit_keys)
    assert (('doc', '1', 'view') in got) is listed, sorted(got)
    assert taken['PDerivedTTU'], taken


#: name -> (schema, tuples, subject, (object, listed) ...): shapes where one line of the sets
#: decides alone
PINS = {
    # ``org:1#member`` is stored in ``ok`` of ``org:1`` and refused there (it is its own ``can``)
    'own-object-stored-but-refused': (
        g._text(g._type('org', member='[user]', can='member', ok='[user, org#member] but not can'),
                g._type('doc', up='[org]', banned='[user]', view='ok from up but not banned')),
        [T('member', 'org', '1', 'ok', 'org', '1'), T('...', 'org', '1', 'up', 'doc', '1'),
         T('member', 'org', '1', 'ok', 'org', '2'), T('...', 'org', '2', 'up', 'doc', '2')],
        ('member', 'org', '1'), {('doc', '1'): False, ('doc', '2'): True}),
    # the subject is named by no tuple, and ANOTHER instance holds the target beside it
    'another-instance-holds-the-target': (
        g._text(g._type('org', a='[user]', n='[user]', b='a but not n'),
                g._type('team', a='[user]', b='[user, team:*#a] or a'),
                g._type('doc', src='[org, team:*]', banned='[user]',
                        view='b from src but not banned')),
        [T('a', 'team', '*', 'b', 'team', 't2'), T('...', 'team', '*', 'src', 'doc', '1')],
        ('a', 'team', 'ghost'), {('doc', '1'): True}),
    # ``team:*#a`` reaches an unmentioned ``team:ghost#a`` only through its own shape
    'star-of-the-own-shape': (
        g._text(g._type('team', a='[user]', b='a'),
                g._type('doc', src='[doc]', grp='[team:*#a]', x='[team#b]', banned='[user]',
                        view='(grp or x) but not banned')),
        [T('a', 'team', '*', 'grp', 'doc', '1')],
        ('a', 'team', 'ghost'), {('doc', '1'): True}),
}


@pytest.mark.parametrize('case', sorted(PINS))
def test_one_line_of_the_sets_decides(engine, taken, case):
    """Sabotage (2027-01-01), one at a time on SQLite (``selfsets.py``, ``wildcard.py``),
    then restored:

    * ``_patched`` never takes the subject's own name out -- ``own-object-stored-but-refused``:
      ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), False)``
    * ``_star_holds`` without ``len(held) > 1`` -- ``another-instance-holds-the-target``:
      ``('lookup', ('a', 'team', 'ghost'), ('view', 'doc', '1'), True)``
    * ``_self_nodes`` without the ``w_any`` of the subject's shape --
      ``star-of-the-own-shape``:
      the same line, and ``another-instance-holds-the-target`` too"""
    text, tuples, subject, objects = PINS[case]
    with Session(engine) as s:
        w = t369.World(s, (text, frozenset(), tuples))
        g._compare_reads(w, w.sets, [subject], Counter())
        res = w.sets.lookup(*subject)
        got = g._keys(w.sets, res.node_ids, res.implicit_keys)
    assert {o: (*o, 'view') in got for o in objects} == objects, sorted(got)
    assert taken['PExclusion'], taken


def test_parents_past_one_batch_are_all_read(engine, monkeypatch):
    """More parents held than one statement of ``pairreads.objects_of_each`` names (the batch
    made 2 here).

    Sabotage (2027-01-01), only its first batch read:
    ``assert {'p5', 'p6'} == {'p0', 'p1', ...4', 'p5', ...}``"""
    text = CASES['children-of-a-set'][0]
    spaces = range(7)
    tuples = [T('...', 'org', '1', 'org', 'space', f's{i}') for i in spaces]
    tuples += [T('member', 'org', '1', 'admin', 'space', f's{i}') for i in spaces]
    tuples += [T('...', 'space', f's{i}', 'space', 'page', f'p{i}') for i in spaces]
    sizes, real = [], pairreads.objects_of_each

    def noted(session, store_id, ids):
        sizes.append(len(ids))
        return real(session, store_id, ids)
    with Session(engine) as s:
        w = t369.World(s, (text, frozenset(), sorted(tuples)))
        monkeypatch.setattr(pairreads, 'IDS_PER_STATEMENT', 2)
        monkeypatch.setattr(pairreads, 'objects_of_each', noted)
        res = w.sets.lookup('member', 'org', '1')
        names = g._keys(w.sets, res.node_ids, res.implicit_keys)
    assert {n for t, n, rel in names if rel == 'edit'} == {f'p{i}' for i in spaces}, sorted(names)
    assert max(sizes) > 2, sizes


def test_an_answer_with_no_node_is_listed(engine, taken):
    """``view`` of ``doc:1`` holds nobody stored, so it has no node to list by.

    Sabotage (2027-01-01): the names without a node not added to ``implicit_keys``
    (``wildcard.py::_self_lookup``):
    ``('lookup', ('member', 'org', '1'), ('view', 'doc', '1'), True)``"""
    text = g._text(_ORG, g._type('doc', org='[org]', grp='[org#can_use]',
                                 view='grp and member from org'))
    tuples = [T('can_use', 'org', '1', 'grp', 'doc', '1'), T('...', 'org', '1', 'org', 'doc', '1')]
    with Session(engine) as s:
        w = t369.World(s, (text, frozenset(), tuples))
        g._compare_reads(w, w.sets, [('member', 'org', '1')], Counter())
        res = w.sets.lookup('member', 'org', '1')
        assert ('doc', '1', 'view') in res.implicit_keys, res.implicit_keys
    assert taken['PIntersection'], taken


# --------------------------------------------------------------------------- #
# Random worlds: three names, more tuples, recursion through data
# --------------------------------------------------------------------------- #

def _starred(text: str, r: random.Random) -> str:
    """Every ``from`` tupleset also takes ``z:*``: ``z`` is a type whose relations are all
    each written directly and given to ``z#m`` too, beside types whose targets may be derived
    (refused under a star)."""
    targets = re.findall(r'(\w+) from [pq]\b', text)
    types_ = re.findall(r'^type ([abc])$', text, flags=re.M)
    rels = re.findall(r'^type (\w+)\n  relations\n((?:    define .*\n)+)', text, flags=re.M)
    plain = []
    for rel in sorted(set(targets)):
        of = r.choice(types_)
        has = re.findall(r'define (r\d)', dict(rels)[of])
        plain.append(f'    define {rel}: [user, {of}#{r.choice(has)}] or m\n')
    text = re.sub(r'^(    define [pq]: \[.*)\]$', r'\1, z:*]', text, flags=re.M)
    return text + 'type z\n  relations\n    define m: [user]\n' + ''.join(plain)


def _worlds(seed: int, starred: bool = False):
    r = random.Random(1000 + seed)
    while True:
        text = g._random_schema(r)
        if starred:
            if not re.search(r' from [pq]\b', text):
                continue
            text = _starred(text, r)
        ast = g._parse(text)
        if ast is None or not g._derived(ast) or len(ast) > 15:
            continue
        slots = g._slots(ast)
        yield text, frozenset(), sorted({g._random_tuple(r, slots, ['1', '2', '3'])
                                         for _ in range(r.choice([8, 16, 24]))})


@pytest.mark.parametrize('seed', range(4))
def test_random_worlds_match_the_oracle(engine, taken, seed):
    """Sabotage (2026-12-31): see ``test_each_leaf_over_many_objects``."""
    seen: Counter = Counter()
    worlds = _worlds(seed)
    with Session(engine) as s:
        n = 0
        while seen['worlds'] < 8:
            drawn = next(worlds)
            n += 1
            try:
                w = t369.World(s, drawn, src=f'src{n}', sets=f'sets{n}')
            except ValueError:             # a schema the graph index does not take
                s.rollback()
                continue
            if not w.stored:
                continue
            seen['worlds'] += 1
            g._compare_reads(w, w.sets, g._usersets(w), seen)
    assert seen['check allow'] >= 100 and seen['check deny'] >= 1000, seen
    for kind in ('PDerivedTTU', 'PDerivedUserset', 'PClosureLeaf', 'PDerivedComputed', 'solve'):
        assert taken[kind], (kind, taken)


@pytest.mark.parametrize('seed', range(4))
def test_random_worlds_with_star_parents(engine, taken, seed):
    """Stored ``T:*`` parents, and beside the names of the tuples a subject named by none.

    Sabotage (2027-01-01), the star parent added whenever any name holds the target:
    all 4 seeds, and seed 0 says
    ``('lookup', ('m', 'z', '2'), ('r1', 'a', '3'), False)``"""
    seen: Counter = Counter()
    worlds = _worlds(seed, starred=True)
    with Session(engine) as s:
        n = 0
        while seen['worlds'] < 3:
            drawn = next(worlds)
            n += 1
            try:
                w = t369.World(s, drawn, src=f'src{n}', sets=f'sets{n}')
            except ValueError:             # a schema the graph index does not take
                s.rollback()
                continue
            ghosts = [(p, t, 'ghost') for t, p in sorted(w.ast)]
            before = taken['star parent']
            for subject in ghosts:         # is a stored ``z:*`` parent read at all?
                w.sets.lookup(*subject)
            if taken['star parent'] == before:
                s.rollback()
                continue
            seen['worlds'] += 1
            g._compare_reads(w, w.sets, g._usersets(w) + ghosts, seen)
    assert seen['check allow'] and seen['check deny'] >= 100, seen


# --------------------------------------------------------------------------- #
# The cost
# --------------------------------------------------------------------------- #

def test_a_group_lookup_asks_no_check_per_object(engine, monkeypatch):
    """The checks and statements of a ``lookup`` are the same over 3 pages and over 60.

    Sabotage (2026-12-31): a moved relation listed by one ``check`` per object again --
    ``assert (8, 35) == (65, 377)`` (checks, statements at 3 and at 60 pages), and every other
    test of the module red with ``no set was worked out``."""
    text = CASES['children-of-a-set'][0]
    cost = {}
    with Session(engine) as s:
        for n in (3, 60):
            tuples = [T('...', 'org', '1', 'org', 'space', 's'),
                      T('member', 'org', '1', 'admin', 'space', 's'),
                      *(T('...', 'space', 's', 'space', 'page', f'p{i}') for i in range(n))]
            w = t369.World(s, (text, frozenset(), sorted(tuples)), src=f'src{n}', sets=f'sets{n}')
            s.commit()
            asked, real = [], WildcardIndex.check

            def noted(self, *a, _asked=asked, _real=real):
                _asked.append(a)
                return _real(self, *a)
            with monkeypatch.context() as patch:
                patch.setattr(WildcardIndex, 'check', noted)
                got, statements = g._statements(
                    engine, lambda side=w.sets: side.lookup('member', 'org', '1'))
            names = g._keys(w.sets, got.node_ids, got.implicit_keys)
            assert sum(rel == 'edit' for _t, _n, rel in names) == n, sorted(names)
            cost[n] = (len(asked), statements)
    assert cost[3] == cost[60], cost


def test_the_statements_do_not_grow_with_the_parents_held(engine):
    """The closures of the parents held are read together: 3 spaces and 60 cost the same.

    Sabotage (2027-01-01): one closure read per parent again (``SelfSets._reached``):
    ``AssertionError: {3: 27, 60: 84}``"""
    text = CASES['children-of-a-set'][0]
    cost = {}
    with Session(engine) as s:
        for n in (3, 60):
            tuples = [T('...', 'org', '1', 'org', 'space', f's{i}') for i in range(n)]
            tuples += [T('member', 'org', '1', 'admin', 'space', f's{i}') for i in range(n)]
            tuples += [T('...', 'space', f's{i}', 'space', 'page', f'p{i}') for i in range(n)]
            w = t369.World(s, (text, frozenset(), sorted(tuples)), src=f'src{n}', sets=f'sets{n}')
            s.commit()
            got, cost[n] = g._statements(
                engine, lambda side=w.sets: side.lookup('member', 'org', '1'))
            names = g._keys(w.sets, got.node_ids, got.implicit_keys)
            assert sum(rel == 'edit' for _t, _n, rel in names) == n, sorted(names)
    assert cost[3] == cost[60], cost
