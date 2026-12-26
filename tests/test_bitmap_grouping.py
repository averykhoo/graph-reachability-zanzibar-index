"""The order in which a build of the bitmap view numbers names (``build_bitmap_view``'s
``group_by``, and what the schema says without it).

* No answer depends on it: every surface equals the oracle under every order, also after writes.
* The tickets of a project have consecutive numbers. The children of the pages of one stretch are
  a stretch, siblings that the same people may see lie side by side, and so do their children.
* So the reads "children of these visible pages" of a Confluence lookup fall into few runs of
  consecutive numbers. Counted, not timed.
* A build holds no tuple in memory for it, and one that is refused or cut off changes nothing.

Range runs of ``page#can_view``, the ``parent`` rows only (RUN 2026-12-24 on
``benchmarks/atlassian_scale_gen.py`` worlds, median of 11 users: 3 heavy, 8 typical; "BFS" is the
tree order without ``Order.apart``):

    world          pages    today    grouped by space   BFS    as built    answer, bytes
    f=0.03        18,120    1,209        1,045          458       197       2,460 -> 719
    f=0.1         60,240    3,034        2,525        1,201       372       6,132 -> 1,479
    f=0.03, DC    18,120    1,513        1,330          629       299       3,090 -> 1,127

"DC" has nested groups (``group_depth=3``). The answers were the same sets of names each time.
The build's peak of Python memory at f=0.1 (``tracemalloc``): 15.2 MB before, 16.3 MB as built.

Sabotage (2026-12-24; one edit at a time in a copy of the tree, on SQLite; control ``21 passed``).

    a  ``_build_side`` writes the ``obj_ord`` KEY with the numbers from before the order -> 6 red:
         BI1: obj table is missing 37 tuple(s) of RelationTuple, first ('...', 'org', 'org0', ...
       What answers do then: ``test_a_key_column_that_was_not_renumbered_is_found``.
    b  the same for the MEMBERS of the subject side -> 7 red:
         BI1: subj table holds 37 tuple(s) not in RelationTuple, first ('...', 'org', 'org0', ...
    c  ``Order.apart`` left out (plain BFS) -> 2 red:
         AssertionError: ((1061, 2449, 4093), (2360, 2449, 5074))    assert (1061 * 3) <= 2360
    d  ``apart`` holds every relation -> 2 red: assert (930 * 3) <= 2360
    e  no tree -> 4 red: assert (2086 * 3) <= 2360
    f  no group -> 4 red: assert 85 == 9;  assert (942 * 3) <= 2360
    g  a child does not take its parent's group -> 2 red:
         AssertionError: assert ['b1', 'b2', ...3', 'x1', ...] == ['b', 'b1', '...x', 'a2', ...]
    h  types in alphabetical order, not after what groups them -> 2 red: assert 3 == 9
    i  ``group_by`` is ignored -> 6 red: assert 66 == 5;  DID NOT RAISE UndeclaredTypeOrRelation
    j  the extra read without ``yield_per`` -> 1 red:
         AssertionError: [(5000, None), (5000, None), (None, None), (None, None), (None, None), ...
    k  ``rebuild`` is not ``@marked`` -> 1 red: DID NOT RAISE InterruptedWrite
    l  the last stored parent counts, not the first -> 1 red:
         AssertionError: assert ['root', 'sel...wo', 'a', ...] == ['root', 'sel...in', 'a', ...]
    m  pages in a circle are not placed -> 2 red:
         sqlite3.IntegrityError: UNIQUE constraint failed: zanzibar_bm_entity.store_id, ...
    n  siblings side by side, but not the children of neighbours -> 1 red: assert (930 * 3) <= 2360
    o  the front door does not pass the order on -> 7 red: assert (2360 * 3) <= 2360;  assert 85 == 9
    p  ``_reorder`` skips a name that is not in the map -> GREEN: ``_build_side`` meets the same
       tuple and refuses it with the same words. The refusal stays: it costs nothing there.
    q  ``[user:*]`` counts as something to group by -> 1 red: DID NOT RAISE ValueError
    r  ``mentions`` written in the new order, names in the old -> 6 red: BI4: mentions of page:a is 3, recount is 2

Three more, the same on SQLite and PostgreSQL 16 (control ``24 passed``), 1 red each:

    s  a grant on ``page:*`` is not left out of the extra read ->
         RuntimeError: the tuples of store 's0' changed while its bitmap view was built
    t  the extra read sees every store -> assert ['p1', 'p3', ...', 'p4', 'p6'] == ['p6', 'p1', ...
    u  groups of every type are numbered from 0 ->
         AssertionError: assert ['t0', 'o0', ...0', 'o0', ...] == ['t0', 't1', 'o0', 'o1']
"""
# TK-332; docs/tk332-finish-plan-2026-12-23.md D10 and build step 8, and the update on M-P in
# docs/roaring-build-plan-2026-12-23.md.
from __future__ import annotations

import itertools
import random
import warnings
from contextlib import contextmanager

import pytest
from sqlalchemy import insert, select
from sqlmodel import Session

from benchmarks.atlassian_scale_gen import _pick_users, generate, make_world, schema_text
from tests.dbengine import rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from tests.test_bitmap_store import raw_view, statements
from zanzibar import InterruptedWrite, UndeclaredTypeOrRelation
from zanzibar.bitmapengine import (BitmapSchema, BitmapView, BmEntity, BmObj, BmSubj, Order)
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import save_schema
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view

FIELDS = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type',
          'object_name')
WIKI = '''
type user
  relations
    define manager: [user]
type group
  relations
    define member: [user, group#member]
type org
  relations
    define admin: [user]
type space
  relations
    define org: [org]
    define viewer: [user, group#member] or admin from org
type page
  relations
    define space: [space]
    define parent: [page]
    define home: [space]
    define owner: [user]
    define open: [user:*]
    define listed: [user, group#member]
    define ok: open or listed
    define can_view: (can_view from parent or viewer from space) and ok
    define can_edit: can_view and viewer from home
    define can_own: owner but not listed
'''
E = '...'


@pytest.fixture
def db(tmp_path):
    made = shared_engine(tmp_path, 'e8.db')
    yield made
    made.dispose()


def fill(db, schema, raws, store_id='s', shapes=frozenset(), **options):
    """A store with these tuples and a view built over them."""
    with Session(db) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')                         # UnprovenExtensionWarning
        save_schema(s, store_id, schema, shapes)
        rows = (dict(zip(FIELDS, raw, strict=True), store_id=store_id, created_at=0)
                for raw in raws)
        while batch := list(itertools.islice(rows, 5000)):
            s.execute(insert(RelationTuple.__table__), batch)
        s.commit()
        build_bitmap_view(s, store_id, **options)


def line(db, entity_type, store_id='s'):
    """The names of a type, in the order of their numbers."""
    t = BmEntity.__table__
    with Session(db) as s:
        rows = s.execute(select(t.c.ordinal, t.c.name).where(
            t.c.store_id == store_id, t.c.type == entity_type).order_by(t.c.ordinal)).all()
    assert [r.ordinal for r in rows] == list(range(len(rows)))
    return [r.name for r in rows]


@contextmanager
def opened(db, store_id='s'):
    with Session(db) as s, warnings.catch_warnings():
        warnings.simplefilter('ignore')
        yield BitmapStore(s, store_id)


def on(objects, relation, subject, of='page', pred=E):
    s_type, s_name = subject.split(':')
    return [(pred, s_type, s_name, relation, of, o) for o in objects.split()]


# --------------------------------------------------------------------------- #
# The order
# --------------------------------------------------------------------------- #

def test_the_schema_says_what_belongs_together():
    """Groups before what they group; ``apart`` holds what decides who gets down the tree, so not
    ``owner``, which would give every page an order of its own."""
    order = BitmapSchema(WIKI).order()
    assert order == {'space': Order('org'),
                     'page': Order('space', 'parent', frozenset({'open', 'listed'}))}
    assert list(order) == ['space', 'page']
    assert BitmapSchema(schema_text('jira')).order()['ticket'].group == 'project'
    got = BitmapSchema(WIKI).order({'page': 'owner', 'user': 'manager'})
    assert got['page'] == Order('owner', 'parent', frozenset({'open', 'listed'}))
    assert got['user'] == Order('manager', 'manager')
    assert list(got).index('user') < list(got).index('page')
    # One relation for parents of both kinds, and types that group each other.
    mixed = BitmapSchema('''
type a
  relations
    define up: [a, b]
    define v: v from up
type b
  relations
    define up: [a]
    define v: v from up
''').order()
    assert mixed == {'a': Order('up', 'up'), 'b': Order('up')}


def test_the_tickets_of_a_project_are_neighbours(db):
    """The issues of a repo have consecutive numbers, and so do those of a whole organization,
    although they came in mixed; a caller's own choice wins."""
    schema = '''
type user
type org
  relations
    define admin: [user]
type repo
  relations
    define org: [org]
    define admin: admin from org
type issue
  relations
    define repo: [repo]
    define assignee: [user]
    define admin: admin from repo or assignee
'''
    r = random.Random(8)
    raws = [(E, 'org', f'o{i % 3}', 'org', 'repo', f'r{i}') for i in range(9)]
    raws += [(E, 'repo', f'r{r.randrange(9)}', 'repo', 'issue', f'i{i}') for i in range(90)]
    raws += [(E, 'user', f'u{r.randrange(4)}', 'assignee', 'issue', f'i{i}') for i in range(80)]
    r.shuffle(raws)
    fill(db, schema, raws)
    of = {(relation, o): s for _, _, s, relation, _, o in raws}

    def stretches(entity_type, *path):
        groups = []
        for name in line(db, entity_type):
            for relation in path:
                name = of.get((relation, name))
            groups.append(name)
        return [key for key, _ in itertools.groupby(groups)]
    assert len(stretches('issue', 'repo')) == 9
    assert len(stretches('repo', 'org')) == len(stretches('issue', 'repo', 'org')) == 3
    with opened(db) as store:
        store.rebuild(group_by={'issue': 'assignee'})
    assert len(stretches('issue', 'assignee')) == 5             # ``None`` for those without
    assert len(stretches('issue', 'repo')) > 9
    assert len(stretches('repo', 'org')) == 3                   # the schema's, still


def test_the_children_of_neighbours_are_neighbours(db):
    """A tree by hand. ``x`` is restricted, so its siblings are not split by it and its children
    do not come between theirs."""
    raws = [
        *on('b', 'space', 'space:T'), *on('a', 'space', 'space:S'),
        *on('x a2', 'parent', 'page:a'), *on('x1', 'parent', 'page:x'),
        *on('a3', 'parent', 'page:a'), *on('b1 b2', 'parent', 'page:b'),
        *on('a21', 'parent', 'page:a2'), *on('x2', 'parent', 'page:x'),
        *on('a31', 'parent', 'page:a3'), *on('a22', 'parent', 'page:a2'),
        *on('a b a2 a3 a21 a22 a31 b1 b2 x1 x2', 'open', 'user:*'),
        *on('x', 'listed', 'user:u'), *on('a22', 'owner', 'user:u')]
    fill(db, WIKI, raws)
    assert line(db, 'space') == ['T', 'S']
    assert line(db, 'page') == ['b', 'b1', 'b2',
                                'a', 'x', 'a2', 'a3', 'x1', 'x2', 'a21', 'a22', 'a31']
    # Without the restriction, siblings stay in the order they came.
    fill(db, WIKI, [t for t in raws if t[3] not in ('listed', 'open')], 'plain')
    assert line(db, 'page', 'plain') == ['b', 'b1', 'b2', 'a', 'x', 'a2', 'a3',
                                         'x1', 'x2', 'a21', 'a22', 'a31']


def test_shapes_that_are_no_tree(db):
    """Circles, a page that is its own parent, two parents, a star parent, a child with a group of
    its own: every name gets one number, and the first stored parent counts."""
    schema = '''
type user
type box
  relations
    define seen: [user]
type page
  relations
    define box: [box]
    define next: [page, page:*]
    define title: [user]
    define near: title from next or seen from box
'''
    raws = [*on('root', 'title', 'user:u'), *on('b', 'next', 'page:a'),
            *on('c', 'next', 'page:b'), *on('a', 'next', 'page:c'), *on('kin', 'next', 'page:self'),
            *on('self', 'next', 'page:self'), *on('two', 'next', 'page:root'),
            *on('two', 'next', 'page:self'), *on('star', 'next', 'page:*'),
            *on('own', 'next', 'page:root'), *on('own', 'box', 'box:B'),
            *on('b', 'box', 'box:B'), *on('child', 'next', 'page:own')]
    fill(db, schema, raws)
    got = line(db, 'page')
    assert got == ['root', 'self', 'star', 'two', 'kin', 'a',         # no box
                   'own', 'child', 'b', 'c']                      # the box, stored or inherited
    with opened(db) as store:
        assert store.verify() > 0
        assert store.check('user:u', 'near', 'page:two') is True


def test_a_grant_on_every_object_puts_no_object_anywhere(db):
    """``page:*`` is no page, so what is stored on it, in the relation of the group, of the tree or
    of ``apart``, orders nothing and is no reason to refuse the build."""
    schema = '''
type user
type space
  relations
    define viewer: [user]
type page
  relations
    define space: [space]
    define parent: [page]
    define listed: [user]
    define can_view: listed or viewer from space or can_view from parent
'''
    assert BitmapSchema(schema).order() == {
        'page': Order('space', 'parent', frozenset({'listed'}))}
    raws = [*on('p1', 'space', 'space:B'), *on('p2', 'space', 'space:A'),
            *on('p3', 'space', 'space:B'),
            *on('p4', 'parent', 'page:p1'), *on('p5', 'parent', 'page:p1')]
    stars = [*on('*', 'space', 'space:A'), *on('*', 'listed', 'user:u'),
             *on('*', 'parent', 'page:p2')]
    fill(db, schema, raws)
    want = line(db, 'page')
    assert want == ['p1', 'p3', 'p4', 'p5', 'p2']
    for k, star in enumerate(stars):
        fill(db, schema, [star, *raws, *on('A', 'viewer', 'user:u', 'space')], f's{k}',
             frozenset({('page', star[3])}))
        got = line(db, 'page', f's{k}')
        # Its space is mentioned first, by the star, so the pages of that space are.
        assert got == (['p2', 'p1', 'p3', 'p4', 'p5'] if star[3] == 'space' else want), star
        with opened(db, f's{k}') as store:
            assert store.verify() > 0
            assert store.check(*star[:5], 'p3') is store.check(*star[:5], 'ghost') is True


def test_another_store_with_the_same_names_changes_nothing(db):
    """Its tuples came first and put every page elsewhere."""
    mine = [*on('p1', 'space', 'space:B'), *on('p2', 'space', 'space:A'),
            *on('p3', 'space', 'space:B'), *on('p4', 'space', 'space:A'),
            *on('p5', 'parent', 'page:p1'), *on('p6', 'listed', 'user:u')]
    theirs = [*on('p1 p4 p6', 'space', 'space:A'), *on('p2 p3', 'space', 'space:B'),
              *on('p5', 'parent', 'page:p2'), *on('p1', 'listed', 'user:u')]
    fill(db, WIKI, mine, 'alone')
    want = line(db, 'page', 'alone')
    assert want == ['p6', 'p1', 'p3', 'p5', 'p2', 'p4']
    fill(db, WIKI, theirs, 'before')
    fill(db, WIKI, mine)
    assert line(db, 'page') == want
    assert line(db, 'page', 'before') != want


def test_groups_of_two_types_are_not_mixed(db):
    """``team:t0`` and ``org:o0`` both have the number 0, as ``t1`` and ``o1`` both have 1."""
    schema = '''
type user
type team
  relations
    define seen: [user]
type org
  relations
    define seen: [user]
type doc
  relations
    define in: [team, org]
    define seen: seen from in
'''
    raws = [(E, of, f'{of[0]}{i % 2}', 'in', 'doc', f'd{i}{of[0]}')
            for i in range(8) for of in ('team', 'org')]
    fill(db, schema, raws)
    of = {o: s for _, _, s, _, _, o in raws}
    assert [k for k, _ in itertools.groupby(of[d] for d in line(db, 'doc'))] == [
        't0', 't1', 'o0', 'o1']


# --------------------------------------------------------------------------- #
# No answer depends on it
# --------------------------------------------------------------------------- #

GROUPINGS = [None, {'page': 'space'}, {'page': 'parent'}, {'page': 'owner', 'user': 'manager'},
             {'page': 'listed', 'group': 'member', 'space': 'viewer'}, {'page': 'home'}]
NAMES = {'user': 6, 'group': 4, 'org': 2, 'space': 3, 'page': 12}


def _world(r):
    """Random tuples; parents and member groups only point back, so no circle."""
    out = set()

    def put(relation, s_type, o_type, share, pred=E, back=False):
        for o in range(NAMES[o_type]):
            for _ in range(2):
                n = o if back else NAMES[s_type]
                if n and r.random() < share:
                    out.add((pred, s_type, f'{s_type}{r.randrange(n)}', relation, o_type,
                             f'{o_type}{o}'))
    put('manager', 'user', 'user', .4)
    put('member', 'user', 'group', .5)
    put('member', 'group', 'group', .3, 'member', back=True)
    put('admin', 'user', 'org', .5)
    put('org', 'org', 'space', .4)
    put('viewer', 'user', 'space', .5)
    put('viewer', 'group', 'space', .4, 'member')
    put('space', 'space', 'page', .2)
    put('home', 'space', 'page', .4)
    put('parent', 'page', 'page', .5, back=True)
    put('owner', 'user', 'page', .4)
    put('listed', 'user', 'page', .3)
    put('listed', 'group', 'page', .2, 'member')
    out |= {(E, 'user', '*', 'open', 'page', f'page{o}')
            for o in range(NAMES['page']) if r.random() < .6}
    return r.sample(sorted(out), len(out))


def _compare(store, tuples):
    """The whole grid through ``check_many``, and three users through the bitmap surfaces."""
    truth = Oracle(WIKI, [OracleTuple(*t) for t in tuples])
    names = {t: [f'{t}{i}' for i in range(n)] + ['absent'] for t, n in NAMES.items()}
    subjects = ([(E, 'user', n) for n in names['user']]
                + [('member', 'group', n) for n in names['group']]
                + [('can_view', 'page', n) for n in names['page'][::4]])
    grid = [(*s, relation, t, o) for s in subjects
            for t, relation in [('group', 'member'), ('space', 'viewer'), ('page', 'can_view'),
                                ('page', 'can_edit'), ('page', 'can_own')] for o in names[t]]
    want = [truth.check(*q) for q in grid]
    got = store.check_many(grid)
    assert got == want, [q for q, a, b in zip(grid, got, want, strict=True) if a != b][:3]
    for user in names['user'][:3]:
        page = store.lookup_page(E, 'user', user, object_type='page', relation='can_view',
                                 limit=99)
        assert sorted(page.names) == sorted(o for o in names['page']
                                            if truth.check(E, 'user', user, 'can_view', 'page', o))
    for o in names['page'][:4]:
        got = store.expand('can_view', 'page', o)
        assert not got.markers and {n for t, n, p in got.keys if (t, p) == ('user', E)} == {
            n for n in names['user'] if truth.check(E, 'user', n, 'can_view', 'page', o)}
    return sum(want)


@pytest.mark.parametrize('seed', range(5))
def test_no_answer_depends_on_the_order(db, seed):
    r = random.Random(seed)
    tuples = _world(r)
    fill(db, WIKI, tuples)
    lines, allowed = set(), 0
    with opened(db) as store:
        for group_by in GROUPINGS:
            store.rebuild(group_by=group_by)
            lines.add(tuple(line(db, 'page')))
            store.verify()                  # both tables, in names, against the stored tuples
            allowed += _compare(store, tuples)
            for raw in r.sample(tuples, 4):                     # writes under these numbers
                store.remove_tuple(*raw)
                tuples.remove(raw)
            new = (E, 'user', 'user1', 'listed', 'page', f'new{len(lines)}')
            store.add_tuple(*new)
            tuples.append(new)
            _compare(store, tuples)
        store.verify()
    assert len(lines) >= 4 and allowed > 50, (len(lines), allowed)


# --------------------------------------------------------------------------- #
# What it is for: few runs
# --------------------------------------------------------------------------- #

def test_a_confluence_lookup_reads_few_runs(db, monkeypatch):
    """The ``parent`` rows each round of a lookup asks for, as runs of consecutive numbers, summed
    over 11 users: today's order (first mention) against the schema's. The answers are the same
    names, and take fewer bytes."""
    world = make_world('confluence', 0.004)
    raws = list(dict.fromkeys(generate(world)))
    asked = []

    def counted(real):
        def read(self, *key):
            if key[1] == 'parent' and len(key) > 4:
                asked.append(sorted(key[4]))
            return real(self, *key)
        return read
    for name in ('subj_rows', 'subj_union'):            # the two reads of parent rows
        monkeypatch.setattr(BitmapView, name, counted(getattr(BitmapView, name)))
    users = [u for _, u in _pick_users(world.index, random.Random(1))]
    fill(db, schema_text('confluence'), raws)

    def measure():
        answers, runs, keys, size = [], 0, 0, 0
        with opened(db) as store:
            for user in users[:3] + users[5:13]:
                asked.clear()
                got = store.lookup_bitmap(f'user:{user}', object_type='page', relation='can_view')
                runs += sum(1 for one in asked for i, o in enumerate(one)
                            if i == 0 or one[i - 1] != o - 1)
                keys += sum(map(len, asked))
                size += len(got.ids)
                answers.append(sorted(numbered[o] for o in got.bitmap()))
        return answers, runs, keys, size
    numbered = line(db, 'page')
    new = measure()
    with Session(db) as s:
        BitmapView(s, 's').rebuild()                            # no order: first mention
        s.commit()
    numbered = line(db, 'page')
    old = measure()
    assert new[0] == old[0] and new[2] == old[2] > 1000
    assert new[1] * 3 <= old[1], (new[1:], old[1:])
    assert new[3] * 2 <= old[3], (new[1:], old[1:])


# --------------------------------------------------------------------------- #
# The build
# --------------------------------------------------------------------------- #

def test_the_order_is_made_from_a_stream(db):
    """The extra reads of the tuples come in batches too: a named cursor on the server."""
    fill(db, WIKI, _world(random.Random(3)))
    with Session(db) as s, statements(db) as sent:
        build_bitmap_view(s, 's', group_by={'user': 'manager'})
    reads = [(context.execution_options.get('yield_per'), getattr(cursor, 'name', None))
             for q, context, cursor in sent
             if q.startswith('SELECT') and 'zanzibar_relation_tuple' in q]
    assert len(reads) == 4 + 3, reads                           # user, space, page
    assert all(0 < (size or 0) <= 5000 for size, _ in reads), reads
    assert all(bool(name) is bool(rdbms_dsn()) for _, name in reads), reads


@pytest.mark.parametrize('group_by, error, match', [
    ({'pages': 'space'}, UndeclaredTypeOrRelation, 'pages'),
    ({'page': 'spaces'}, UndeclaredTypeOrRelation, 'spaces'),
    ({'page': 'can_view'}, ValueError, r'page#can_view'),
    ({'page': 'open'}, ValueError, r'page#open'),
    ('page', TypeError, 'group_by'),
    ({'page': None}, TypeError, 'group_by'),
    ([('page', 'space')], TypeError, 'group_by')])
def test_a_refused_grouping_changes_nothing(db, group_by, error, match):
    fill(db, WIKI, _world(random.Random(4)))
    before = raw_view(db)
    with opened(db) as store:
        with pytest.raises(error, match=match):
            store.rebuild(group_by=group_by)
        assert not store.session.in_transaction()
    assert raw_view(db) == before


def test_an_interrupt_while_the_order_is_made(db, monkeypatch):
    """The old rows are deleted by then: a caller that commits all the same is refused, and the
    view is what it was."""
    fill(db, WIKI, _world(random.Random(5)))
    before = raw_view(db)
    real = BitmapView._reorder

    def reorder(self, *args):
        real(self, *args)
        raise KeyboardInterrupt
    monkeypatch.setattr(BitmapView, '_reorder', reorder)
    with Session(db) as s:
        with pytest.raises(KeyboardInterrupt):
            BitmapView(s, 's').rebuild(order=BitmapSchema(WIKI).order())
        with pytest.raises(InterruptedWrite):
            s.commit()
        s.rollback()
        with pytest.raises(KeyboardInterrupt):
            build_bitmap_view(s, 's')
        s.commit()                                              # rolled back already
    assert raw_view(db) == before


def test_tuples_that_appear_meanwhile_are_refused(db, monkeypatch):
    """A parent stored by somebody who takes no lock, between the two reads."""
    fill(db, WIKI, _world(random.Random(6)))
    before = raw_view(db)
    real = BitmapView._reorder

    def reorder(self, *args):
        if args[0] == 'page':
            late = on('page1', 'parent', 'page:late')[0]
            self.session.execute(insert(RelationTuple.__table__).values(
                dict(zip(FIELDS, late, strict=True), store_id='s', created_at=0)))
        real(self, *args)
    monkeypatch.setattr(BitmapView, '_reorder', reorder)
    with Session(db) as s, pytest.raises(RuntimeError, match='changed while'):
        build_bitmap_view(s, 's')
    assert raw_view(db) == before


def test_a_key_column_that_was_not_renumbered_is_found(db):
    """The audit's own control: the page numbers of one table's KEYS are left as they were, the
    bitmaps are renumbered. ``verify`` and the grid must both see it."""
    tuples = _world(random.Random(7))
    fill(db, WIKI, tuples)
    with Session(db) as s:                                      # shift every page key by one
        for table, col in ((BmSubj.__table__, 'subj_ord'), (BmObj.__table__, 'obj_ord')):
            kind = table.c[col.replace('ord', 'type')]
            top = NAMES['page'] + 100
            for by in (top, 1 - top):
                s.execute(table.update().where(kind == 'page', table.c[col] >= 0)
                          .values({col: table.c[col] + by}))
        s.commit()
    with opened(db) as store:
        with pytest.raises(AssertionError, match='BI1'):
            store.verify()
        with pytest.raises((AssertionError, RuntimeError)):
            _compare(store, tuples)
