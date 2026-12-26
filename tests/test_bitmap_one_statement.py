"""How the bitmap engine's object side reads: one statement per step, a whole tree of parents at once.

SQLite files, and PostgreSQL when ``ZANZIBAR_TEST_DSN`` is set. Cost is held as exact statement counts, never as
time. The answers are the oracle's.

Sabotage evidence (2026-12-25, all rerun one at a time against this version; counts are failed tests of 26 on SQLite,
the control is ``26 passed``). In ``objects.py`` and ``storage.py`` of the bitmap engine unless a line says otherwise.

    the rows of any store -> 2: a: {('v', 'find'): True} != {('v', 'find'): False}   (a false ALLOW)
    a range scan over any store -> 2: a: {('u', 'read'): False} != {('u', 'read'): True}
    the names of any store -> 2: At index 0 diff: {('user', 'u'): 0, ('page', 'x'): 3} != {('page', 'x'): 4, ('user', 'u'): 0}
    the climb over any store -> 2: test_the_climb_reads_every_ordinal_there_is
    only the first segment of a bitmap -> 2: At index 8 diff: False != True   (a user blocked by a later one)
    the star flag dropped -> 21: assert False is True
    the row of ``T:*`` not asked for -> 7: lookup_reverse(find, page, zz-ghost) covers group:g2#member = False, ORACLE True
    an early grant taken from a page that was only read ahead -> 1: assert True is False   (a false ALLOW)
    the first grant ends a check under ``but not`` too -> 18: assert 'hno' == 'hnooo'
    a session instead of ``snapshot_read`` in ``store/bitmap.py`` -> 3: assert True is False   (a false ALLOW)
    no climb -> 8: assert 'hnoooo' == 'hnocooo'
    the pages above read ahead but not walked -> 2: assert 'hnocoooo' == 'hnocooo'
    a climb that found nothing repeated -> 1: assert 'hnococococococococococococo' == 'hnocoooooooooooo'
    a statement per relation -> 6: assert 'hnoooooooooooooo' == 'hnooo'
    the relations of one object level by level -> 6: assert 'hnooooo' == 'hnooo'
    many objects in one UNION ALL with the rest -> 1: assert (2 == 2 and not ['SELECT ...
    the climb without the top byte -> 2: assert [1, 7, 255, ...] == [1, 255, 256, ...]
    the climb into a bitmap of two -> 3: At index 1 diff: 8 != 255
    no limit on what one climb returns -> 2: assert (20 == 7); assert (1005 == 1000)
    no limit on parameters -> 1: assert (900 >= 7620)
    arms past the first statement dropped -> 2: Omitting 500 identical items
    names of a type that did not ask for them -> 2: test_two_stores_in_one_database_do_not_mix

Five of these were GREEN at first, and the tests were changed: both stores gave the same number to the same role; the
write came in the order that cannot show a mix; the engine's ``begin`` listener made every session a snapshot; and, found
by a later check, all shared names had the same number in both stores, and nothing pinned the limit of a climb.

On PostgreSQL 16 the control is the same (``26 passed``). Rerun there against this version:

    the names of any store -> 2, no limit on what one climb returns -> 2: the same lines
    a session instead of ``snapshot_read`` -> 3: assert True is False
    the climb in 32-bit numbers -> 2: psycopg2.errors.NumericValueOutOfRange: integer out of range   (SQLite: green)
"""
# Provenance: TK-332; docs/roaring-faster-check-2026-12-24.md.
from __future__ import annotations

import random
import re

import pytest
from sqlalchemy import event, insert, select
from sqlmodel import Session

from benchmarks.atlassian_scale_gen import schema_text
from tests import test_bitmap_objects as worlds
from tests import test_bitmap_read_isolation as isolation
from tests.bitmap_local import LocalBitmap
from tests.dbengine import another_engine, rdbms_dsn, shared_engine
from tests.oracle import Oracle, OracleTuple
from zanzibar.bitmapengine import MAX_ORDINAL, BitmapView, BmEntity, BmObj, objects, storage
from zanzibar.setengine import evaluator
from zanzibar.setengine import ALL_SETOPS
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import save_schema
from zanzibar.store.bitmap import BitmapStore, build_bitmap_view

SERVER = rdbms_dsn() is not None
OPS = pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
GHOST = worlds.GHOST

WIKI = '''
type user
type group
  relations
    define member: [user, group#member]
type space
  relations
    define viewer: [user, user:*, group#member]
type page
  relations
    define space: [space]
    define parent: [page]
    define above: [page, page:*]
    define link: [page]
    define open: [user:*]
    define listed: [user, group#member]
    define tag: [user, group#member]
    define blocked: [user, user:*, group#member]
    define ok: open or listed
    define view: (view from parent or viewer from space) and ok
    define read: view but not blocked
    define find: listed or tag or find from parent or find from above or find from link
    define hop: listed or hip from parent
    define hip: hop from link
'''


@pytest.fixture
def db(tmp_path):
    # without the ``begin`` listener of the default engine, which makes any session a snapshot
    made = shared_engine(tmp_path, 'one.db', sqlite_factory=lambda path: isolation._sqlite(path, 'WAL'))
    yield made
    made.dispose()


def bare(kind, name, rel, o_type, o):
    return ('...', kind, name, rel, o_type, o)


class Sent:
    """What reaches the driver meanwhile: ``(text, bound values)``."""

    def __init__(self, engine):
        self.engine, self.all = engine, []

    def _note(self, _c, _cur, statement, params, *_a):
        values = list(params.values()) if isinstance(params, dict) else list(params)
        self.all.append((' '.join(statement.split()), values))

    def __enter__(self):
        event.listen(self.engine, 'before_cursor_execute', self._note)
        return self

    def __exit__(self, *_exc):
        event.remove(self.engine, 'before_cursor_execute', self._note)

    @property
    def reads(self):
        return [(q, v) for q, v in self.all if not re.match('BEGIN|SET ', q)]

    @property
    def kinds(self):
        """One letter each: the header, names, the climb, the rows of objects, a range scan, the
        size of a type; ``!`` for anything else."""
        def kind(q):
            for letter, mark in (('h', 'zanzibar_bm_store'), ('c', 'WITH RECURSIVE'),
                                 ('m', 'max('), ('n', 'zanzibar_bm_entity')):
                if mark in q:
                    return letter
            return '!' if 'zanzibar_bm_obj' not in q else 's' if 'ORDER BY' in q else 'o'
        return ''.join(kind(q) for q, _ in self.reads)


# --------------------------------------------------------------------------- #
# Statements per question
# --------------------------------------------------------------------------- #

def confluence(depth, sites=1):
    out = [bare('user', 'ann', 'member', 'organization', 'org'), bare('user', 'ann', 'member', 'group', 'g'),
           ('member', 'group', 'g', 'perm_view', 'space', 'S'),
           bare('organization', 'org', 'organization', 'space', 'S')]
    for site in range(sites):
        for level in range(1, depth + 1):
            page = f'P{site}-{level}'
            out += [bare('space', 'S', 'home_space', 'page', page),
                    bare('space', 'S', 'space', 'page', page) if level == 1
                    else bare('page', f'P{site}-{level - 1}', 'parent', 'page', page)]
            if level % 5 == 3:          # restricted to a group of its own, which ann is in
                out += [('member', 'group', f'g{level}', 'restricted_viewer', 'page', page),
                        bare('user', 'ann', 'member', 'group', f'g{level}')]
            else:
                out.append(bare('user', '*', 'view_open', 'page', page))
    return out


def loaded(session, schema, tuples, **kw):
    store_id = kw.pop('store_id', 's')
    save_schema(session, store_id, schema)
    session.execute(insert(RelationTuple.__table__), [
        dict(zip(('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name'),
                 t, strict=True), store_id=store_id) for t in dict.fromkeys(tuples)])
    session.commit()
    build_bitmap_view(session, store_id)
    return BitmapStore(session, store_id, **kw)


@OPS
def test_a_confluence_check_takes_the_same_statements_at_every_level(db, ops):
    """The header, the names, the page; then what lies above it, all levels at once; what those pages name; the site
    and the groups. The groups of the restricted pages above do not add a round each."""
    tuples = confluence(40)
    oracle = Oracle(schema_text('confluence'), [OracleTuple(*t) for t in tuples])
    with Session(db) as s:
        store = loaded(s, schema_text('confluence'), tuples, ops=ops)
        for level, kinds in ((1, 'hnooo'), (2, 'hnocooo'), (3, 'hnocooo'), (8, 'hnocooo'), (14, 'hnocooo'),
                             (40, 'hnocooo')):
            for who in ('ann', 'bob'):
                with Sent(db) as sent:
                    got = store.check('...', 'user', who, 'can_view', 'page', f'P0-{level}')
                assert got is oracle.check('...', 'user', who, 'can_view', 'page', f'P0-{level}') is (who == 'ann')
                assert sent.kinds == kinds, (level, who)


JIRA = [
    bare('user', 'ann', 'member', 'organization', 'site'), bare('organization', 'site', 'organization', 'project', 'P'),
    bare('permission_scheme', 'S', 'scheme', 'project', 'P'), bare('user', 'ann', 'role_developers', 'project', 'P'),
    bare('user', '*', 'browse_to_developers', 'permission_scheme', 'S'),
    ('member', 'group', 'g', 'browse_grant', 'permission_scheme', 'S'), bare('user', 'eve', 'member', 'group', 'g'),
    bare('project', 'P', 'project', 'ticket', 'T1'), bare('project', 'P', 'project', 'ticket', 'T2'),
    bare('user', '*', 'has_level', 'ticket', 'T2'), bare('security_level', 'L', 'security_level', 'ticket', 'T2'),
    ('member', 'group', 'h', 'member', 'security_level', 'L'), bare('user', 'ann', 'member', 'group', 'h')]


@OPS
def test_a_jira_check_reads_ticket_project_scheme_and_groups_in_a_statement_each(db, ops):
    oracle = Oracle(schema_text('jira'), [OracleTuple(*t) for t in JIRA])
    with Session(db) as s:
        store = loaded(s, schema_text('jira'), JIRA, ops=ops)
        for ticket in ('T1', 'T2'):
            for who, want in (('ann', True), ('eve', False), ('bob', False)):
                q = ('...', 'user', who, 'can_view', 'ticket', ticket)
                with Sent(db) as sent:
                    assert store.check(*q) is oracle.check(*q) is want, q
                # the scheme with the site and the groups of the level; then the scheme's groups
                assert sent.kinds == 'hnoooo', q


def test_a_batch_never_puts_many_objects_beside_anything_else(db):
    """PostgreSQL ran a UNION ALL over 200 pages with parallel workers, slower than one query per relation. So what is
    wanted of more than 50 objects is a statement without UNION ALL; there are fewer of them than relations; and the
    one per level is gone here too."""
    with Session(db) as s:
        store = loaded(s, schema_text('confluence'), confluence(8, sites=250))
        for sites, many in ((3, 0), (60, 2)):
            batch = [('...', 'user', who, 'can_view', 'page', f'P{i}-8') for i in range(sites) for who in ('ann', 'bob')]
            with Sent(db) as sent:
                assert store.check_many(batch) == [True, False] * sites
            big = [(q, v) for q, v in sent.reads if 'zanzibar_bm_obj' in q and 'RECURSIVE' not in q
                   and sum(isinstance(x, int) for x in v) > 51]
            assert len(big) == many and not [q for q, _ in big if 'UNION ALL' in q], [q for q, _ in big]
            assert sent.kinds.count('c') == 1 and len(sent.reads) <= 14, sent.kinds
            assert max(len(v) for _, v in sent.reads) <= 900


def test_where_the_climb_finds_nothing_it_is_not_tried_again(db):
    """Two parents on every level: SQL cannot look into those bitmaps. One wasted statement, not one per level."""
    ladder = [bare('page', f'{up}{i}', 'link', 'page', f'{low}{i + 1}') for i in range(12) for up in 'ab' for low in 'ab']
    with Session(db) as s:
        store = loaded(s, WIKI, [*ladder, bare('user', 'u', 'listed', 'page', 'a0')])
        for who, want in (('u', True), (GHOST, False)):
            with Sent(db) as sent:
                assert store.check('...', 'user', who, 'find', 'page', 'a12') is want
            assert sent.kinds == 'hnoc' + 12 * 'o', who


@pytest.mark.parametrize('most', [7, None], ids=['cap of 7', 'as shipped'])
def test_one_climb_returns_no_more_than_its_cap(db, monkeypatch, most):
    """A chain deeper than ``_ANCESTORS``: one climb brings that many real ancestors and no more, the next one goes on
    from there, and a grant or a block above the cap still counts."""
    if most:
        monkeypatch.setattr(storage, '_ANCESTORS', most)
    most = storage._ANCESTORS
    depth = 20 if most == 7 else most + 5
    tuples = [bare('page', f'd{i}', 'parent', 'page', f'd{i + 1}') for i in range(depth)]
    tuples += [bare('user', '*', 'open', 'page', f'd{i}') for i in range(depth + 1) if i != 1]
    tuples += [bare('space', 's1', 'space', 'page', 'd0'), bare('user', '*', 'viewer', 'space', 's1'),
               bare('user', 'top', 'listed', 'page', 'd0'), bare('user', 'top', 'listed', 'page', 'd1')]
    with Session(db) as s:
        store = loaded(s, WIKI, tuples)
        view, low = store._view(s), f'd{depth}'
        number = view.ordinals('page', [f'd{i}' for i in range(depth + 1)])
        got = view.ancestors('page', ['parent'], [number[low]])
        assert len(got) == most and set(got) < {o for name, o in number.items() if name != low}
        # a thousand pages at once are read by a range scan, which brings the rest of the chain too
        climbs = 3 if most == 7 else 1
        for rel in ('find', 'view'):                    # ends at the first grant; walks everything
            for who, want in (('top', True), (GHOST, False)):
                with Sent(db) as sent:
                    assert store.check('...', 'user', who, rel, 'page', low) is want, (rel, who)
                assert sent.kinds.count('c') == climbs, (rel, who, sent.kinds)


def test_no_statement_has_more_parameters_than_an_old_sqlite_takes(db):
    """Five types' worth of arms and 1,200 pages, each statement within 999 parameters, and nothing lost on the way."""
    with Session(db) as s:
        eng = LocalBitmap(s, 's', WIKI)
        t = BmObj.__table__
        s.execute(insert(t), [dict(store_id='s', obj_type='page', relation=rel, obj_ord=o, subj_type='user', subj_pred='...',
                                   seg=-1, star=False, blob=eng.ops.serialize(eng.ops.new([o + 1])))
                              for rel in ('listed', 'blocked') for o in range(1200)])
        arms = [('page', [rel, *(f'x{i}' for i in range(250))], range(1200)) for rel in ('listed', 'blocked')]
        arms += [('page', ['listed'], range(1000 + 40 * i, 1040 + 40 * i)) for i in range(30)]
        with Sent(db) as sent:
            got = eng.store.obj_many(arms)
        assert {k: set(v['user', '...'].bitmap) for k, v in got.items()} == {
            ('page', rel, o): {o + 1} for rel in ('listed', 'blocked') for o in range(1200)}
        assert 900 >= max(len(v) for _, v in sent.reads) > 400 and len(sent.reads) > 6


# --------------------------------------------------------------------------- #
# Answers
# --------------------------------------------------------------------------- #

def wiki_pool():
    users, pages, groups = ('u1', 'u2'), [f'p{i}' for i in range(1, 7)], ('g1', 'g2')
    pool = [bare('page', a, rel, 'page', b) for rel in ('parent', 'link') for a in pages for b in pages if a != b]
    pool += [bare('user', '*', 'open', 'page', p) for p in pages] * 3
    pool += [bare('page', a, 'above', 'page', b) for a in ('*', 'p5') for b in pages[:2]]
    pool += [bare('user', '*', 'blocked', 'page', pages[0]), bare('user', '*', 'viewer', 'space', 's1')]
    for p in pages:
        pool += [bare('space', 's1', 'space', 'page', p)] * 2
        pool += [bare('user', u, rel, 'page', p) for u in users for rel in ('listed', 'blocked')]
        pool += [('member', 'group', g, rel, 'page', p) for g in groups for rel in ('listed', 'blocked')]
    pool += [bare('user', u, 'member', 'group', g) for u in users for g in groups]
    pool += [('member', 'group', 'g1', 'member', 'group', 'g2'), bare('user', 'u1', 'viewer', 'space', 's1')]
    return sorted(set(pool)) + [bare('page', f'p{i}', 'parent', 'page', f'p{i + 1}') for i in range(1, 6)] * 4


TAGGED_ANYWHERE = frozenset({('page', 'tag')})


def _wiki_worlds(session, seed, tally, n=4):
    """Trees, two parents, cycles, star parents, stars on both sides; adds, a comparison, removes, a comparison."""
    rng = random.Random(seed)
    for i in range(n):
        owc = TAGGED_ANYWHERE if i % 2 else frozenset()
        pool = wiki_pool() + [('member', 'group', 'g2', 'tag', 'page', '*'), bare('user', 'u1', 'tag', 'page', '*')] * (4 * len(owc))
        worlds._drive(session, WIKI, pool, rng, f'wiki {seed}/{i}', tally, owc=owc, n=30)


#: least facts and true ones of one run of ``_wiki_worlds``
FLOOR = (10_000, 800)


@pytest.mark.parametrize('limits', [{}, dict(_FEW=1), dict(_ANCESTORS=1), dict(_PARAMS=20, _IN_CHUNK=3), dict(_FEW_NAMES=0)],
                         ids=lambda x: ' '.join(x) or 'as shipped')
def test_trees_agree_with_the_oracle(db, monkeypatch, limits):
    for name, value in limits.items():
        monkeypatch.setattr(objects if hasattr(objects, name) else storage, name, value)
    with Session(db) as s:
        tally = worlds.Tally()
        _wiki_worlds(s, 1, tally)
    assert tally.worlds == 4 and tally.facts >= FLOOR[0] and tally.true >= FLOOR[1], vars(tally)


@pytest.mark.parametrize('hint', ['nothing', 'anything'])
def test_a_wrong_hint_changes_no_answer(db, monkeypatch, hint):
    """``ancestors`` decides only WHEN rows are read. Here it names no page, or every one, the pages that are not above
    the object included."""
    asked = []

    def ancestors(self, entity_type, relations, ordinals):
        asked.append(ordinals)
        return list(range(self.next_ordinal(entity_type) + 2)) if hint == 'anything' else []
    monkeypatch.setattr(BitmapView, 'ancestors', ancestors)
    with Session(db) as s:
        tally = worlds.Tally()
        _wiki_worlds(s, 2, tally)
        eng = LocalBitmap(s, 'plain', WIKI)             # ``find`` ends at the first grant it reads
        for t in (bare('page', 'top', 'parent', 'page', 'mid'), bare('page', 'mid', 'parent', 'page', 'low'),
                  bare('user', 'u', 'listed', 'page', 'elsewhere')):
            eng.add(*t)
        assert eng.schema.plan.is_plain(('page', 'find'))
        assert eng.check('...', 'user', 'u', 'find', 'page', 'low') is False
        assert eng.check('...', 'user', 'u', 'find', 'page', 'elsewhere') is True
    assert asked and tally.facts >= FLOOR[0] and tally.true >= FLOOR[1], vars(tally)


@OPS
def test_the_climb_reads_every_ordinal_there_is(db, ops):
    """A chain of ordinals with something in each of the four bytes, up to the last one there is; it ends at a page with
    two parents, goes past an unrelated type and another store, and does not turn in a circle."""
    chain = [0, 1, 255, 256, 65535, 65536, 2**24 + 7, 2**31 - 1, 2**31, 0x89ABCDEF, MAX_ORDINAL]

    def row(o, above, relation='parent', subj_type='page', store_id='s'):
        return dict(store_id=store_id, obj_type='page', relation=relation, obj_ord=o, subj_type=subj_type, subj_pred='...',
                    seg=-1, star=False, blob=ops.serialize(ops.new(above)))
    with Session(db) as s:
        view = LocalBitmap(s, 's', WIKI, set_ops=ops).store
        s.execute(insert(BmObj.__table__), [row(o, [up]) for o, up in zip(chain[:-1], chain[1:], strict=True)]
                  + [row(0, [77], 'space', 'space'), row(5, [6]), row(6, [5]), row(MAX_ORDINAL, [8, 9]), row(8, [10]),
                     row(MAX_ORDINAL, [12], store_id='other')])
        assert view.ancestors('page', ['parent'], [0]) == chain[1:]
        assert view.ancestors('page', ['link', 'parent'], [chain[-2], 5]) == [5, 6, MAX_ORDINAL]
        assert view.ancestors('page', ['link'], [0]) == view.ancestors('page', ['parent'], [10]) == []
        assert view.ancestors('page', ['parent'], []) == []


@OPS
def test_every_segment_of_a_large_bitmap_is_read(db, ops):
    """Two and three rows for one bitmap: the members of the last one count, for a grant, a userset and an exclusion."""
    with Session(db) as s:
        eng = LocalBitmap(s, 's', WIKI, set_ops=ops, segment_threshold=0)
        tuples = [bare('space', 's1', 'space', 'page', 'p'), bare('user', '*', 'open', 'page', 'p'),
                  bare('user', '*', 'viewer', 'space', 's1')]
        for part in range(3):
            tuples += [bare('user', f'in{part}', 'listed', 'page', 'p'), bare('user', f'out{part}', 'blocked', 'page', 'p'),
                       bare('user', f'm{part}', 'member', 'group', f'g{part}'),
                       ('member', 'group', f'g{part}', 'blocked', 'page', 'p'),
                       bare('user', '*', 'blocked', 'page', 'q') if part else bare('user', 'in0', 'blocked', 'page', 'q')]
        for i, t in enumerate(dict.fromkeys(tuples)):
            if i in (8, 13):                            # the next names of both types are a container further
                s.execute(insert(BmEntity.__table__), [dict(
                    store_id='s', type=t_, name=f'pad{i}', ordinal=70000 * (1 + i // 10), mentions=0, nonce=0)
                    for t_ in ('user', 'group')])
            eng.add(*t)
        oracle = Oracle(WIKI, [OracleTuple(*t) for t in dict.fromkeys(tuples)])
        b = BmObj.__table__
        rows = s.execute(select(b.c.relation, b.c.subj_type).where(b.c.obj_type == 'page')).all()
        assert min(rows.count(k) for k in (('listed', 'user'), ('blocked', 'user'), ('blocked', 'group'))) >= 3
        people = [f'{k}{i}' for k in ('in', 'out', 'm') for i in range(3)] + [GHOST, '*']
        qs = [('...', 'user', who, rel, 'page', p) for who in people for rel in ('listed', 'read', 'find', 'blocked')
              for p in 'pq']
        want = [oracle.check(*q) for q in qs]
        assert [eng.check(*q) for q in qs] == want == eng.check_many(qs) and 20 < sum(want) < len(want) - 20
        eng.check_invariants()


@OPS
def test_two_stores_in_one_database_do_not_mix(db, monkeypatch, ops):
    """The same names with opposite facts, asked in turn: a statement is kept, its store is not. All but ``x`` have the
    same number in both stores, so a mix of their rows shows; ``x`` has another one, so a mix of their names does."""
    def tuples(good, bad):
        return [bare('page', 'top', 'parent', 'page', 'mid'), bare('page', 'mid', 'parent', 'page', 'low'),
                bare('space', 's1', 'space', 'page', 'top'), bare('user', '*', 'viewer', 'space', 's1'),
                *[bare('user', '*', 'open', 'page', p) for p in ('top', 'mid', 'low')],
                bare('user', good, 'listed', 'page', 'top'), bare('user', bad, 'blocked', 'page', 'low')]
    with Session(db) as s:
        stores = {'a': loaded(s, WIKI, tuples('u', 'v'), store_id='a', ops=ops)}
        for page in ('only-a', 'x'):                    # after the build: numbers 3 and 4
            stores['a'].add_tuple(*bare('user', 'u', 'listed', 'page', page))
        # reversed, so that ``u``, ``v`` and ``low`` have the same number in both
        stores['b'] = loaded(s, WIKI, [*reversed(tuples('v', 'u')), bare('page', 'x', 'above', 'page', 'top'),
                                       bare('page', 'low', 'parent', 'page', 'x'),
                                       bare('user', 'w', 'listed', 'page', 'x')], store_id='b', ops=ops)
        assert [stores[sid]._view(s).ordinals_of({'user': 'uv', 'page': ['low']}) for sid in 'ab'] == [
            {('page', 'low'): 2, ('user', 'u'): 0, ('user', 'v'): 1}] * 2
        assert [stores[sid]._view(s).ordinals_of({'user': 'u', 'page': 'x'}) for sid in 'ab'] == [
            {('page', 'x'): 4, ('user', 'u'): 0}, {('page', 'x'): 3, ('user', 'u'): 0}]
        assert stores['b']._view(s).ordinals_of({'page': ['x', 'u', 'nobody'], 'user': ['w', 'x'], 'group': []}) == {
            ('page', 'x'): 3, ('user', 'w'): 2}
        for scan in (False, True):                      # lists, then range scans
            if scan:
                monkeypatch.setattr(evaluator, '_SCAN_MIN', 1)
                monkeypatch.setattr(evaluator, '_SCAN_FRACTION', 0.0)
            for sid, good, bad in (('a', 'u', 'v'), ('b', 'v', 'u')):
                got = {(who, rel): stores[sid].check('...', 'user', who, rel, 'page', 'low')
                       for who in 'uvw' for rel in ('read', 'find')}
                assert got == {(good, 'read'): True, (bad, 'read'): False, ('w', 'read'): True, (good, 'find'): True,
                               (bad, 'find'): False, ('w', 'find'): sid == 'b'}, sid
                assert stores[sid].check_many([('...', 'user', *k, 'page', 'low') for k in got]) == list(got.values())
                on_x = [('...', 'user', who, 'find', 'page', 'x') for who in 'uvw']
                assert [stores[sid].check(*q) for q in on_x] == stores[sid].check_many(on_x) == (
                    [True, False, False] if sid == 'a' else [False, True, True]), sid


@pytest.mark.parametrize('surface', ['check', 'check_many', 'expand'])
def test_a_write_between_any_two_statements_is_not_seen(db, surface):
    """``u`` may not see ``low``: the place in the space, or the space of the top page, is missing. Between two
    statements of the read ``u`` is blocked on ``low``, and then gets what is missing: still a no. Reading ``low`` before
    and the rest after gives a yes that was never true."""
    grants = [bare('space', 's1', 'space', 'page', 'top'), bare('user', 'u', 'viewer', 'space', 's1'),
              bare('page', 'top', 'parent', 'page', 'mid'), bare('page', 'mid', 'parent', 'page', 'low'),
              *[bare('user', '*', 'open', 'page', p) for p in ('top', 'mid', 'low')]]
    q = bare('user', 'u', 'read', 'page', 'low')
    blocked = bare('user', 'u', 'blocked', 'page', 'low')

    def read(store):
        if surface == 'expand':
            return ('user', 'u', '...') in store.expand('read', 'page:low').keys
        return store.check(*q) if surface == 'check' else store.check_many([q, q])[1]
    side = another_engine(db)
    try:
        with Session(db) as s, Session(side) as w:
            store = loaded(s, WIKI, grants)
            writer = BitmapStore(w, 's')
            for missing in grants[:2]:
                at = 0
                while True:
                    writer.remove_tuple(*missing)
                    seen = [0]

                    def between(_c, _cur, statement, *_a, at=at, missing=missing, seen=seen):
                        if 'zanzibar_bm_' in statement:
                            seen[0] += 1
                            if seen[0] == at + 1:
                                writer.add_tuple(*blocked)
                                writer.add_tuple(*missing)
                    event.listen(db, 'after_cursor_execute', between)
                    try:
                        assert read(store) is False, (missing, at)
                    finally:
                        event.remove(db, 'after_cursor_execute', between)
                    if seen[0] <= at:
                        writer.add_tuple(*missing)
                        assert read(store) is True
                        break
                    assert read(store) is False
                    writer.remove_tuple(*blocked)
                    at += 1
                assert at >= 5, 'the write was never between two statements'
    finally:
        side.dispose()


def test_which_relations_climb(db):
    """A tree is a type that asks its parents what it was asked, by name or not; a loop over two tuplesets climbs both."""
    with Session(db) as s:
        plan = LocalBitmap(s, 's', WIKI).schema.plan
        assert plan.climbs == {
            ('page', 'view'): (('parent',), ('view',)), ('page', 'read'): (('parent',), ('view',)),
            ('page', 'find'): (('above', 'link', 'parent'), ('find',))}
        jira = LocalBitmap(s, 'j', schema_text('jira')).schema.plan
        assert jira.climbs == {}                        # a ticket's parent gives it nothing
        assert set(jira.same_object['ticket', 'reporter_browse']) == {'reporter_browse', 'reporter'}
