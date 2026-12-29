"""How much a write re-evaluates: counts of people and SQL statements, never times.

``test_a_team_add_re_evaluates_only_the_person_who_joined`` is the net against a SILENT return
to whole-object work: every answer stays right then, so only a count can see it. One person
joins a team that sees a folder with ``n`` documents, each read through three joints. Measured
2026-12-24 (SQLite), people evaluated / statements of that one write, with 6 and with 24 people
already in the team:

                                   5 documents            10 documents
    named people                   16 / 369, 16 / 369     31 / 689, 31 / 689
    everyone, as a set             136 / 384, 406 / 384   271 / 719, 811 / 719
    everyone, one at a time        121 / 710, 391 / 1268  241 / 1360, 781 / 2458

Since 2026-12-25 a write call is sent once (``graphindex/overlay.py``) and the statements no
longer grow with the documents: 16 / 37 and 31 / 37 named, 38 for everyone as a set, 122 and 202
for everyone one at a time.

SABOTAGES, permanent in ``test_the_count_sees_whole_object_scopes``: the second line above
(``tests/cascade_world.py::whole_object``) breaks the bounds on people, and hardly shows in the
statements, since a set reads as often for one person as for all. The third line (the same
scopes with ``tests/one_at_a_time.py``) breaks the bound on statements.

THE REAL SIZE (docs/evidence/graph-columnar-measure-2026-12-24.py, worlds of 1,000 people and
200 issues): the widest team add went from 616,081 statements to 6,003 with named people and
4,581 with sets, a new issue from 53,855 to 48,990 and 34,492. All rows: docs/evidence/tk349-step1-counts-2026-12-24.json and
docs/evidence/tk349-step2-counts-2026-12-24.json.
"""

from collections import Counter
from pathlib import Path

import pytest

from sqlalchemy import event

from tests.cascade_world import World, bare, engine_for, record_scopes, whole_object
from tests.one_at_a_time import OneAtATime
from tests.test_tk349_named_scopes import GROUP_SEES_F, SCHEMA
from zanzibar.graphindex.processor import DeltaProcessor

# A page tree in the shape of Confluence: view restrictions, and pages that inherit them.
CONFLUENCE = (Path(__file__).parent / 'fga_schemas' / 'confluence.fga').read_text(encoding='utf-8')


def count(world, *ops):
    """``(people evaluated, statements)`` of one batch, commit included."""
    n = Counter()
    proc = world.proc
    record = proc._record_answers

    def evaluated(key, ctx, stars):
        n['people'] += len(ctx.subjects)
        return record(key, ctx, stars)

    decide = proc._decide_piece

    def decided(piece):                 # the same count for a block: every subject on every object
        for g in piece.groups:
            subjects = len(g.people) + len(g.usersets) if g.names is None else len(g.names)
            n['people'] += subjects * len(g.objects)
        return decide(piece)

    def seen(_conn, _cur, _sql, _params, _ctx, many):
        n['sql'] += 1
    proc._record_answers = evaluated
    proc._decide_piece = decided
    event.listen(world.engine, 'before_cursor_execute', seen)
    try:
        world.run(*ops)
    finally:
        event.remove(world.engine, 'before_cursor_execute', seen)
        del proc._record_answers, proc._decide_piece
    return n['people'], n['sql']


def _team_world(engine, people, docs, store_id, processor=DeltaProcessor, rows=False):
    w = World(engine, SCHEMA, store_id=store_id, paranoia='off', processor=processor, rows=rows)
    w.run(('add', GROUP_SEES_F), *[('add', bare(f'p{i}', 'member', 'group:g')) for i in range(people)])
    for i in range(docs):
        w.run(('add', ('...', 'folder', 'f', 'parent', 'doc', f'd{i}')),
              ('add', ('viewer', 'folder', 'f', 'shared', 'doc', f'd{i}')))
    return w


JOIN = ('add', bare('new', 'member', 'group:g'))


def _joins(engine, *, everyone=False, processor=DeltaProcessor, rows=False):
    """``{(people, docs): (people evaluated, statements)}`` of the same join in four worlds."""
    out = {}
    for people, docs in ((6, 5), (24, 5), (6, 10), (24, 10)):
        w = _team_world(engine, people, docs, f'w{people}x{docs}', processor, rows)
        if everyone:
            whole_object(w.proc)
        out[people, docs] = count(w, JOIN)
        grid = [('...', 'user', u, r, 'doc', f'd{i}') for u in ('new', 'p0', 'ghost')
                for r in ('viewer', 'alias', 'shared') for i in range(docs)]
        assert w.diffs(grid) == ([], [])
        w.close()
    return out


# The most statements the join may take, by the form of the pairs; 38 and 67 were measured
# 2026-12-29 (40 and 69 with whole-object scopes).
MOST = {False: 75, True: 45}


def _bounds(got, rows=False):
    """The names of the bounds ``got`` breaks."""
    broken = []
    for docs in (5, 10):
        if got[6, docs] != got[24, docs]:
            broken.append(f'{docs} documents: the count depends on who is already there')
        if got[24, docs][0] != 1 + 3 * docs:       # the folder, and 3 relations per document
            broken.append(f'{docs} documents: not one person per key')
        if got[24, docs][1] > MOST[rows]:
            broken.append(f'{docs} documents: too many statements')
    return broken


@pytest.mark.parametrize('rows', [False, True], ids=['sets', 'rows'])
def test_a_team_add_re_evaluates_only_the_person_who_joined(tmp_path, rows):
    assert _bounds(_joins(engine_for(tmp_path), rows=rows), rows) == []


def test_the_count_sees_one_subject_at_a_time(tmp_path):
    broken = _bounds(_joins(engine_for(tmp_path), everyone=True, processor=OneAtATime))
    assert [b for b in broken if 'statements' in b] == [
        f'{docs} documents: too many statements' for docs in (5, 10)]


def test_the_count_sees_whole_object_scopes(tmp_path):
    engine = engine_for(tmp_path)
    assert _bounds(_joins(engine, everyone=True)) == [
        f'{docs} documents: {what}' for docs in (5, 10) for what in
        ('the count depends on who is already there', 'not one person per key')]


# --------------------------------------------------------------------------- #
# Confluence: a page that does not inherit its parent's permissions
# --------------------------------------------------------------------------- #

def _open(page):
    return [bare('*', r, f'page:{page}', s_type=t)
            for t in ('user', 'anonymous') for r in ('view_open', 'edit_open')]


def _confluence(engine):
    """Pages P0 > P1 > P2 > P3 with P4 beside P1, all unrestricted, in one space that
    everybody of the site can see; ``team`` is part of the site."""
    w = World(engine, CONFLUENCE, paranoia='off')
    people = [f'u{i}' for i in range(6)]
    site = ('member', 'organization', 'o')
    raws = [('...', 'organization', 'o', 'organization', 'space', 's'),
            ('member', 'group', 'all', 'member', 'organization', 'o'),
            (*site, 'perm_view', 'space', 's'), (*site, 'perm_add_page', 'space', 's'),
            *[bare(u, 'member', 'group:all') for u in people],
            *[bare(u, 'member', 'group:team') for u in people[:3]],
            ('...', 'space', 's', 'space', 'page', 'P0')]
    raws += [('...', 'space', 's', 'home_space', 'page', f'P{i}') for i in range(5)]
    raws += [('...', 'page', a, 'parent', 'page', b)
             for a, b in (('P0', 'P1'), ('P1', 'P2'), ('P2', 'P3'), ('P0', 'P4'))]
    raws += [t for i in range(5) for t in _open(f'P{i}')]
    w.run(*[('add', r) for r in raws])
    return w


VIEW_OPEN = [bare('*', 'view_open', 'page:P1', s_type=t) for t in ('user', 'anonymous')]
TEAM_ONLY = ('member', 'group', 'team', 'restricted_viewer', 'page', 'P1')
RESTRICT = [('add', TEAM_ONLY)] + [('remove', t) for t in VIEW_OPEN]
LIFT = [('remove', TEAM_ONLY)] + [('add', t) for t in VIEW_OPEN]
CUT_P2 = [('remove', ('...', 'page', 'P1', 'parent', 'page', 'P2')),
          ('add', ('...', 'space', 's', 'space', 'page', 'P2'))]
CONFLUENCE_GRID = [('...', 'user', u, r, 'page', f'P{i}')
                   for u in ('u0', 'u2', 'u4', 'u5', 'new', 'ghost', '*')
                   for r in ('can_view', 'can_edit') for i in range(5)]


def _sees(w, user):
    return [i for i in range(5) if w.widx.check('...', 'user', user, 'can_view', 'page', f'P{i}')]


def test_a_confluence_page_that_stops_inheriting(tmp_path):
    """``u4`` is not in the team. The cut page is evaluated for EVERYONE in the write that
    cuts it, and a later change above the cut no longer reaches it."""
    w = _confluence(engine_for(tmp_path))
    seen = record_scopes(w.proc)

    def write(*ops):
        seen.clear()
        w.run(*ops)
        assert w.diffs(CONFLUENCE_GRID) == ([], [])
        w.audit()

    write(*RESTRICT)
    assert _sees(w, 'u4') == [0, 4] and _sees(w, 'u0') == [0, 1, 2, 3, 4]
    write(('add', bare('u5', 'member', 'group:team')))
    assert _sees(w, 'u5') == [0, 1, 2, 3, 4]
    write(('remove', bare('u0', 'member', 'group:team')))
    assert _sees(w, 'u0') == [0, 4]
    write(*LIFT)
    assert _sees(w, 'u4') == [0, 1, 2, 3, 4]
    write(*CUT_P2)
    assert seen['page', 'can_view', 'P2'] is None
    write(*RESTRICT)                                    # P1 again; P2 and P3 stand alone now
    assert _sees(w, 'u4') == [0, 2, 3, 4]
    assert not {key for key in seen if key[2] in ('P2', 'P3')}
    write(('remove', bare('u4', 'member', 'group:all')))
    assert _sees(w, 'u4') == []
    w.close()
