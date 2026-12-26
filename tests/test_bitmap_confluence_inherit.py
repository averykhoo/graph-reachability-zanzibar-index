"""A Confluence page that does not inherit its parent's view restrictions, on the bitmap engine.

Atlassian ships no such setting for VIEW restrictions (checked 2026-12-24), but
``confluence.fga`` can store such a page, in two ways:

* ``instead``: the page has a ``space`` tuple and no ``parent`` tuple;
* ``beside``: it has both. Its viewers are then those of the parent PLUS those of the space.

Its own restriction still applies, and its descendants inherit from it, not from what is above it.

Every state below is compared with the oracle over the whole grid after EVERY single write, so
also in the middle of a switch, and after each step through ``lookup``, ``lookup_page`` and
``expand`` too. Each step is then compared again after a rebuild in tree order, and the next
step's writes go into that numbering. The answers that matter are written out by hand as well, so an
oracle and an engine that are wrong together do not pass.

Sabotage (2026-12-24; one edit at a time in a copy of the tree, on SQLite; control ``19 passed``;
the four random tests were left out of the sabotaged runs, so 15 ran).

    a  a remove leaves the ``space`` tuple in the subject table -> 10 failed:
         AssertionError: ('...', 'user', 'bob')  assert ['leaf', 'mem...note', 'root'] == ['news', ...
    b  a remove leaves the ``parent`` tuple in the object table -> 7 failed:
         AssertionError: [(('...', 'user', 'ann', 'can_view', 'page', 'leaf'), 'stale ALLOW'), ...
    c  ``lookup`` does not ask ``view_ok`` -> 14 errors in the fixture:
         assert ['attic', 'le... 'plans', ...] == ['leaf', 'mem...lans', 'root']
    d  the order leaves out a page that has a space and a parent -> 6 failed:
         sqlite3.IntegrityError: UNIQUE constraint failed: zanzibar_bm_entity.store_id, ...
    e  the build ignores the order -> 3 failed: assert (3951 * 4) <= 3951, and in
         ``test_a_page_that_narrows`` the line of pages is the one from before.
    f  the schema gives no tree -> 1 failed: assert (2999 * 4) <= 3951
    g  the switch writes nothing (in this file: engine and oracle AGREE) -> 12 failed, by hand:
         {'memo': 'eve'} != {'memo': 'ann bob cat dan eve'}
    h  ``instead`` keeps the parent tuple (they agree) -> 1 failed:
         {'news': 'ann bob cat dan eve zoe'} != {'news': 'dan eve zoe'}
    i  every page gets a ``space`` tuple (they agree) -> 10 failed:
         {'memo': 'ann bob cat dan eve'} != {'memo': 'ann cat eve'}
    j  the oracle is one removal behind -> 14 failed:
         AssertionError: [(('...', 'user', 'ann', 'can_view', 'page', 'leaf'), 'lost ALLOW'), ...
    k  ``check`` does not ask ``view_ok`` -> 14 errors in the fixture:
         AssertionError: [(('...', 'user', 'ann', 'can_view', 'page', 'attic'), 'stale ALLOW'), ...
    l  the order forgets every parent -> 1 failed: assert (2382 * 4) <= 3951
"""
# Docs: docs/confluence-non-inheriting-pages-2026-12-24.md.
from __future__ import annotations

import random

import pytest
from sqlmodel import Session

from benchmarks.atlassian_scale_gen import _pick_users, generate, make_world, schema_text
from tests.dbengine import shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_grouping import E, fill, line, on, opened
from zanzibar.bitmapengine import BitmapView

SCHEMA = schema_text('confluence')
USERS = ('ann', 'bob', 'cat', 'dan', 'eve', 'zoe')
SUBJECTS = [(E, 'user', u) for u in (*USERS, 'absent')] + [
    (E, 'anonymous', 'x'), ('member', 'group', 'team')]
RELATIONS = ('can_view', 'can_edit')

# ann, bob, cat and dan may view space S; dan and zoe space T; eve is a Confluence administrator.
SITE = [
    *((E, 'user', u, 'member', 'organization', 'O') for u in USERS),
    (E, 'user', 'eve', 'admin', 'organization', 'O'),
    (E, 'user', 'cat', 'member', 'group', 'core'),
    ('member', 'group', 'core', 'member', 'group', 'team'),
    *((E, 'organization', 'O', 'organization', 'space', s) for s in 'ST'),
    *((E, 'user', u, 'perm_view', 'space', 'S') for u in ('ann', 'bob', 'dan')),
    ('member', 'group', 'team', 'perm_view', 'space', 'S'),
    (E, 'user', 'bob', 'perm_add_page', 'space', 'S'),
    *((E, 'user', u, 'perm_view', 'space', 'T') for u in ('dan', 'zoe'))]


class Wiki:
    """The pages, and the tuples each one needs. ``sync`` writes the difference to the store, one
    tuple at a time, removals first, and compares after each."""

    def __init__(self, store, form):
        self.store, self.form = store, form
        self.pages = {}                     # name -> dict(space, parent, inherits, viewers)
        self.tuples = set(SITE)
        self.states = 0

    def page(self, name, **state):
        """Change a page, or make it. ``viewers=None``: it has no restriction of its own."""
        old = self.pages.get(name, dict(space='S', parent=None, inherits=True, viewers=None))
        self.pages[name] = old | state

    def wanted(self):
        out = set(SITE)
        for name, p in self.pages.items():
            out |= {*on(name, 'home_space', f'space:{p["space"]}'),
                    *on(name, 'edit_open', 'user:*')}
            loose = p['parent'] is None or not p['inherits']
            if loose:
                out |= {*on(name, 'space', f'space:{p["space"]}')}
            if p['parent'] is not None and (p['inherits'] or self.form == 'beside'):
                out |= {*on(name, 'parent', f'page:{p["parent"]}')}
            if p['viewers'] is None:
                out |= {*on(name, 'view_open', 'user:*'), *on(name, 'view_open', 'anonymous:*')}
            for viewer in p['viewers'] or ():
                out |= {*on(name, 'restricted_viewer', viewer,
                            pred='member' if viewer.startswith('group:') else E)}
        return out

    def sync(self):
        wanted = self.wanted()
        for raw in sorted(self.tuples - wanted):
            self.store.remove_tuple(*raw)
            self.tuples.remove(raw)
            self.compare()
        for raw in sorted(wanted - self.tuples):
            self.store.add_tuple(*raw)
            self.tuples.add(raw)
            self.compare()

    def compare(self, lists=False):
        """The engine against the oracle, from the tuples as they are NOW: every subject, relation
        and page through ``check_many``; with ``lists``, the surfaces that list as well."""
        self.states += 1
        truth = Oracle(SCHEMA, [OracleTuple(*t) for t in self.tuples])
        names = [*self.pages, 'absent']
        grid = [(*s, r, 'page', o) for s in SUBJECTS for r in RELATIONS for o in names]
        want = {q: truth.check(*q) for q in grid}
        got = dict(zip(grid, self.store.check_many(grid), strict=True))
        assert got == want, [(q, 'stale ALLOW' if got[q] else 'lost ALLOW')
                             for q in grid if got[q] != want[q]][:4]
        for s in SUBJECTS[:-1] if lists else ():
            allowed = sorted(o for o in names if want[(*s, 'can_view', 'page', o)])
            page = self.store.lookup_page(*s, object_type='page', relation='can_view', limit=99)
            assert sorted(page.names) == allowed, s
            found = self.store.result_keys(self.store.lookup(*s, object_type='page',
                                                             relation='can_view'))
            assert sorted(n for t, n, p in found if (t, p) == ('page', 'can_view')) == allowed, s
        for o in names if lists else ():
            seen = self.store.expand('can_view', 'page', o)
            assert {n for t, n, p in seen.keys if (t, p) == ('user', E)
                    } == {u for u in USERS if want[(E, 'user', u, 'can_view', 'page', o)]}, o

    def viewers(self, names):
        """{page: its viewers}, as the engine says."""
        asked = [(o, u) for o in names for u in USERS]
        got = self.store.check_many([(E, 'user', u, 'can_view', 'page', o) for o, u in asked])
        return {o: ' '.join(u for (of, u), yes in zip(asked, got, strict=True) if yes and of == o)
                for o in names}


@pytest.fixture(params=['instead', 'beside'])
def wiki(request, tmp_path):
    """The tree below, numbered by first mention: no tree order yet.

        root - plans (ann, team) - memo - note - leaf (ann, bob)
             - news
        attic (dan)               the space T has one page, desk
    """
    db = shared_engine(tmp_path, 'inherit.db')
    w = Wiki(None, request.param)
    w.db = db
    w.page('leaf', parent='note', viewers=('user:ann', 'user:bob'))
    w.page('news', parent='root')
    w.page('note', parent='memo')
    w.page('memo', parent='plans')
    w.page('plans', parent='root', viewers=('user:ann', 'group:team'))
    w.page('root')
    w.page('attic', viewers=('user:dan',))
    w.page('desk', space='T')
    w.tuples = w.wanted()
    fill(db, SCHEMA, sorted(w.tuples))
    with Session(db) as s:
        BitmapView(s, 's').rebuild()
        s.commit()
    with opened(db) as w.store:
        w.compare(lists=True)
        yield w
        w.store.verify()
    db.dispose()


def step(w, *changes, expect):
    """Apply the changes, compare, look at the viewers by hand; rebuild in tree order, again."""
    for name, state in changes:
        w.page(name, **state)
    w.sync()
    w.compare(lists=True)
    assert w.viewers(expect) == expect
    w.store.rebuild()
    w.compare(lists=True)
    assert w.viewers(expect) == expect


ALL = 'ann bob cat dan eve'
TEAM = 'ann cat eve'
START = {'root': ALL, 'news': ALL, 'plans': TEAM, 'memo': TEAM, 'note': TEAM, 'leaf': 'ann eve',
         'attic': 'dan eve', 'desk': 'dan eve zoe'}


def test_a_page_that_narrows(wiki):
    """The start, and the tree order is really another one; then a narrower page and back."""
    before = line(wiki.db, 'page')
    step(wiki, expect=START)
    assert line(wiki.db, 'page') != before
    step(wiki, ('memo', dict(viewers=('user:cat', 'user:dan'))),
         expect=START | {'memo': 'cat eve', 'note': 'cat eve', 'leaf': 'eve'})
    step(wiki, ('memo', dict(viewers=None)), expect=START)


def test_a_page_that_does_not_inherit(wiki):
    """``memo`` lies under the restricted ``plans``: its descendants open up with it, down to the
    next restriction, and ``plans`` itself stays shut. Off again, everything is shut again."""
    loose = START | {'memo': ALL, 'note': ALL, 'leaf': 'ann bob eve'}
    for _ in range(2):
        step(wiki, ('memo', dict(inherits=False)), expect=loose)
        step(wiki, ('memo', dict(inherits=True)), expect=START)


def test_not_inheriting_and_a_restriction_of_its_own(wiki):
    """Both switches, in each order, on and off. ``bob`` is listed but not a viewer above."""
    alone = {'memo': 'bob eve', 'note': 'bob eve', 'leaf': 'bob eve'}
    own = dict(viewers=('user:bob', 'user:zoe'))        # zoe has no permission for the space
    step(wiki, ('memo', own), expect=START | {'memo': 'eve', 'note': 'eve', 'leaf': 'eve'})
    step(wiki, ('memo', dict(inherits=False)), expect=START | alone)
    step(wiki, ('memo', dict(viewers=None)),
         expect=START | {'memo': ALL, 'note': ALL, 'leaf': 'ann bob eve'})
    step(wiki, ('memo', own), expect=START | alone)
    step(wiki, ('memo', dict(inherits=True, viewers=None)), expect=START)


def test_two_that_do_not_inherit_one_under_the_other(wiki):
    """``leaf`` cuts loose below ``memo``; what happens to ``memo`` then no longer reaches it."""
    step(wiki, ('memo', dict(inherits=False)), ('leaf', dict(inherits=False)),
         expect=START | {'memo': ALL, 'note': ALL, 'leaf': 'ann bob eve'})
    step(wiki, ('memo', dict(viewers=('user:dan',))),
         expect=START | {'memo': 'dan eve', 'note': 'dan eve', 'leaf': 'ann bob eve'})
    step(wiki, ('memo', dict(inherits=True)),
         expect=START | {'memo': 'eve', 'note': 'eve', 'leaf': 'ann bob eve'})
    step(wiki, ('leaf', dict(inherits=True)),
         expect=START | {'memo': 'eve', 'note': 'eve', 'leaf': 'eve'})


def test_moving_pages(wiki):
    """An inheriting page takes on what is above its new place; one that does not inherit keeps
    its viewers inside the space; a move of the parent takes the whole branch along."""
    step(wiki, ('memo', dict(parent='attic')),
         expect=START | {'memo': 'dan eve', 'note': 'dan eve', 'leaf': 'eve'})
    step(wiki, ('memo', dict(inherits=False)),
         expect=START | {'memo': ALL, 'note': ALL, 'leaf': 'ann bob eve'})
    step(wiki, ('memo', dict(parent='plans')),
         expect=START | {'memo': ALL, 'note': ALL, 'leaf': 'ann bob eve'})
    step(wiki, ('note', dict(parent='plans')),
         expect=START | {'memo': ALL})
    step(wiki, ('plans', dict(parent='attic')),
         expect=START | {'plans': 'eve', 'memo': ALL, 'note': 'eve', 'leaf': 'eve'})
    step(wiki, ('memo', dict(inherits=True)),
         expect=START | {'plans': 'eve', 'memo': 'eve', 'note': 'eve', 'leaf': 'eve'})


def test_moving_to_another_space(wiki):
    """``memo`` does not inherit and goes to space T, with its branch: only T's viewers count."""
    step(wiki, ('memo', dict(inherits=False)), expect={'memo': ALL, 'note': ALL})
    branch = [(o, dict(space='T')) for o in ('note', 'leaf')]
    step(wiki, ('memo', dict(space='T', parent='desk')), *branch,
         expect=START | {'memo': 'dan eve zoe', 'note': 'dan eve zoe', 'leaf': 'eve'})


def test_beside_keeps_the_viewers_of_a_parent_in_another_space(wiki):
    """Why ``instead`` is the safer form: a writer that moves the page's space tuples but forgets
    its parent tuple leaves the old parent's viewers in. The engine and the oracle agree on it, as
    the tuples say so; without a parent tuple there is nothing to forget."""
    step(wiki, ('news', dict(inherits=False, space='T')),
         expect={'news': 'ann bob cat dan eve zoe' if wiki.form == 'beside' else 'dan eve zoe'})


@pytest.mark.parametrize('seed', range(2))
def test_random_switches_and_moves(wiki, seed):
    """Restrict, open, stop and start inheriting, move, in any order; every write compared."""
    r = random.Random(seed)
    names = list(wiki.pages)
    lists = [None, None, ('user:ann',), ('user:bob', 'group:team'), ('user:dan', 'user:zoe')]
    loose = 0
    for i in range(14):
        name = r.choice(names)
        now = wiki.pages[name]
        what = r.choice(('viewers', 'inherits', 'inherits', 'parent'))
        if what == 'viewers':
            wiki.page(name, viewers=r.choice(lists))
        elif what == 'inherits':
            wiki.page(name, inherits=not now['inherits'])
        else:
            below, grew = {name}, True
            while grew:
                more = {o for o, p in wiki.pages.items() if p['parent'] in below} - below
                below, grew = below | more, bool(more)
            wiki.page(name, parent=r.choice([None, *sorted(
                o for o in names if o not in below and wiki.pages[o]['space'] == now['space'])]))
        wiki.sync()
        loose += any(p['parent'] and not p['inherits'] for p in wiki.pages.values())
        if i % 3 == 2:
            wiki.compare(lists=True)
            wiki.store.rebuild()
            wiki.compare(lists=True)
    assert loose >= 4 and wiki.states >= 25, (loose, wiki.states)


def test_the_tree_order_still_pays(tmp_path, monkeypatch):
    """A quarter of the child pages do not inherit, stored as ``instead``: the runs of consecutive
    numbers that 11 lookups ask the ``parent`` rows for, in first-mention and in tree order."""
    world = make_world('confluence', 0.004)
    raws = list(dict.fromkeys(generate(world)))
    children = [t[5] for t in raws if t[3] == 'parent']
    loose = set(random.Random(1).sample(children, len(children) // 4))
    space = {t[5]: t[2] for t in raws if t[3] == 'home_space'}
    raws = [on(t[5], 'space', f'space:{space[t[5]]}')[0]
            if t[3] == 'parent' and t[5] in loose else t for t in raws]
    users = [u for _, u in _pick_users(world.index, random.Random(1))]
    runs = []

    def counted(real):
        def read(self, *key):
            if key[1] == 'parent' and len(key) > 4:
                asked = sorted(key[4])
                runs.append(sum(1 for i, o in enumerate(asked) if i == 0 or asked[i - 1] != o - 1))
            return real(self, *key)
        return read
    for name in ('subj_rows', 'subj_union'):            # the two reads of parent rows
        monkeypatch.setattr(BitmapView, name, counted(getattr(BitmapView, name)))
    db = shared_engine(tmp_path, 'runs.db')
    fill(db, SCHEMA, raws)

    def measure():
        runs.clear()
        with opened(db) as store:
            answers = [store.lookup_page(E, 'user', u, object_type='page', relation='can_view',
                                         limit=10 ** 6).names for u in users[:3] + users[5:13]]
        return sum(runs), [sorted(names) for names in answers]
    tree = measure()
    with Session(db) as s:
        BitmapView(s, 's').rebuild()
        s.commit()
    mention = measure()
    db.dispose()
    assert tree[1] == mention[1] and mention[0] > 1000
    assert tree[0] * 4 <= mention[0], (tree[0], mention[0])
