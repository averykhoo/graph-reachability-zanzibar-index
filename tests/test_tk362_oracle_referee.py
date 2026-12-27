"""The referee of full-size records (TK-362, ``benchmarks/oracle_referee.py``): a slice answers as the whole world does,
on all three sites, and a wrong answer in a record is named.

SABOTAGES (2026-12-27), each made in the source, seen red, and taken back; the literal outputs:
* ``Slicer.arms`` gives only the base of a ``but not``: the grids of jira and team, ``assert ... Left contains 158 more
  items, first extra item: (('...', 'user', 'u0', 'can_edit', 'ticket', 'T0'), False, True)`` (whole DENY, slice ALLOW);
* ``Slicer.rows`` leaves out the view rows of every parent page: confluence, ``Left contains 246 more items, first extra
  item: (('...', 'user', 'u29', 'can_add_restrictions', 'page', 'PG5'), True, False)``;
* the walk does not follow ``parent``: confluence, ``Left contains 86 more items``;
* ``judge`` drops the write's ``ops``: ``assert 1 == 0`` with ``'verdict': 'WRONG ALLOW', 'source': 'write, after'``;
* ``full_scale.sampled_names`` records no unlisted name: ``assert 2 >= 10`` (the right answers of ``what can X see, group``).
In a real record (jira, roaring, 0.003), through the command line, each exit 1: a check answer flipped, ``1 WRONG ALLOW``;
a name added to "who can see Y", ``who can see Y: 479 right, 1 WRONG ALLOW``; a name left out of "what can X see",
``what can X see: 1918 right, 1 WRONG DENY``.
"""
from __future__ import annotations

import copy
import json
import sys

import pytest

from benchmarks import atlassian_scale_bench as bench
from benchmarks import atlassian_scale_gen as gen
from benchmarks import full_scale as fs
from benchmarks import oracle_referee as ref
from tests import oracle

# ---------------------------------------------------------------------------
# Small worlds of the three sites, with rows that take access away
# ---------------------------------------------------------------------------

#: Rows the small worlds lack or have too few of: each takes away, except the last of jira and of confluence, which
#: nest a group and grant on every space at once.
EXTRAS = {
    'jira': [('...', 'user', '*', 'archived', 'ticket', f'T{i}') for i in range(6)]
    + [r for i in range(6, 20) for r in (('...', 'security_level', 'L0', 'security_level', 'ticket', f'T{i}'),
                                        ('...', 'user', '*', 'has_level', 'ticket', f'T{i}'))]
    + [('member', 'group', 'g1', 'member', 'group', 'g0')],
    'team': [('...', 'user', '*', 'archived', 'ticket', f'T{i}') for i in range(6)]
    + [r for i in range(6, 20) for r in (('...', 'security_level', 'L0', 'security_level', 'ticket', f'T{i}'),
                                        ('...', 'user', '*', 'has_level', 'ticket', f'T{i}'))]
    + [('...', 'user', 'u1', 'member', 'security_level', 'L0')],
    'confluence': [('member', 'group', 'g1', 'member', 'group', 'g0'), ('...', 'user', 'u2', 'perm_add_page', 'space', '*')],
}
CONFLUENCE_PAGES = 32
WORLDS = {'jira': dict(world='jira', f=0.00003, n_users=30),
          'team': dict(world='jira', f=0.03, profile='team', issue_mult=0.025),
          'confluence': dict(world='confluence', f=0.00003, n_users=30, group_depth=1)}


def small(site: str) -> tuple[gen.World, str, list]:
    w = gen.make_world(seed=20261206, **WORLDS[site])
    tuples = [*gen.generate(w), *EXTRAS[site]]
    if site == 'confluence':    # its two spines are 40 pages deep, which the whole-world side takes minutes over
        tuples = [t for t in tuples if t[4] != 'page' or int(t[5][2:]) < CONFLUENCE_PAGES]
    return w, gen.schema_text(w.world), tuples


def written(tuples: list, ops: tuple) -> list:
    out = dict.fromkeys(tuples)
    for op, raw in ops:
        if op == 'add':
            out[raw] = None
        else:
            del out[raw]
    return list(out)


def writes_of(site: str, tuples: list) -> tuple:
    """Adds and removes that change answers: a group gets a role, a page is restricted, a flag is taken away."""
    if site == 'confluence':
        root = next(t for t in tuples if t[3] == 'view_open' and t[1] == 'user')[5]
        return (*(('remove', t) for t in tuples if t[3] == 'view_open' and t[5] == root),
                ('add', ('...', 'user', 'u0', 'restricted_viewer', 'page', root)),
                ('add', ('...', 'user', 'u3', 'member', 'group', 'g0')))
    flag = next(t for t in tuples if t[3] in ('browse_to_reporter', 'browse_to_developers'))
    return (('remove', flag), ('add', ('member', 'group', 'g0' if site == 'jira' else 'team0', 'role_developers', 'project', 'P0')),
            ('remove', ('...', 'user', '*', 'archived', 'ticket', 'T0')), ('add', ('...', 'user', '*', 'has_level', 'ticket', 'T25')))


def grid(w: gen.World, ast: dict, tuples: list) -> list:
    """Every declared relation on every object of its type, for people, a ghost, anonymous and groups."""
    names: dict = {}
    for t in tuples:
        if t[5] != '*':
            names.setdefault(t[4], {})[t[5]] = None
    users = w.index.users
    subjects = [('...', 'user', u) for u in (users[0], users[1], users[2], users[3], users[len(users) // 2], users[-1])]
    named = dict.fromkeys(t[2] for t in tuples if t[3] in ('reporter', 'assignee') and t[5] == 'T10')
    subjects += [('...', 'user', u) for u in named if ('...', 'user', u) not in subjects]     # someone a flag shuts out
    subjects += [('...', 'user', 'ghost0'), ('...', 'anonymous', 'a'), *(('member', 'group', g) for g in w.index.groups[:2])]
    return [(*s, rel, typ, name) for typ, rel in sorted(ast) for name in names.get(typ, ()) for s in subjects]


class Whole:
    """The oracle over all of a world."""

    def __init__(self, schema: str, tuples: list):
        self.oracle = oracle.Oracle(schema, [oracle.OracleTuple(*t) for t in tuples])
        self.known: dict = {}

    def check(self, q: tuple) -> bool:
        if q not in self.known:
            self.known[q] = self.oracle.check(*q)
        return self.known[q]


def lifted(site: str, tuples: list) -> list:
    """The world with nothing taken away: no level or archive flag, and every page open to view."""
    if site != 'confluence':
        return [t for t in tuples if t[3] not in ('has_level', 'archived')]
    pages = dict.fromkeys(t[5] for t in tuples if t[4] == 'page')
    return [*tuples, *(('...', 'user', '*', 'view_open', 'page', p) for p in pages)]


@pytest.fixture(scope='module')
def sites():
    """``{site: (schema, tuples, ops, questions, whole-world answers as they are, after ops, with nothing taken away)}``."""
    out = {}
    for site in WORLDS:
        w, schema, tuples = small(site)
        ops = writes_of(site, tuples)
        qs = grid(w, oracle.parse_schema_ast(schema), tuples)
        now, then, free = Whole(schema, tuples), Whole(schema, written(tuples, ops)), Whole(schema, lifted(site, tuples))
        denied = [q for q in qs if not now.check(q)]
        out[site] = dict(schema=schema, tuples=tuples, ops=ops, qs=qs, now=[now.check(q) for q in qs],
                         then=[then.check(q) for q in qs], taken=sum(free.check(q) for q in denied))
    return out


def differs(site: dict, slicer: type = ref.Slicer, after: bool = False) -> list:
    """``[(question, whole, slice)]`` where the two disagree."""
    index, _ = ref.by_object(site['tuples'])
    judge = ref.Judge(slicer(site['schema'], index, site['ops'] if after else ()))
    truth = site['then' if after else 'now']
    return [(q, x, y) for q, x in zip(site['qs'], truth, strict=True) if (y := judge.check(q)) != x]


#: ``(ALLOWs, DENYs that a taken row causes, answers a write changes)`` at least, per site.
FLOORS = {'jira': (4000, 50, 60), 'team': (3400, 60, 40), 'confluence': (1100, 270, 60)}


@pytest.mark.parametrize('site', sorted(WORLDS))
def test_slice_and_whole_world_give_the_same_answers(sites, site):
    s = sites[site]
    assert differs(s) == [] and differs(s, after=True) == []
    allows, taken, changed = FLOORS[site]
    assert sum(s['now']) >= allows and s['taken'] >= taken
    assert sum(x != y for x, y in zip(s['now'], s['then'], strict=True)) >= changed
    index, n = ref.by_object(s['tuples'])
    ticket = 'page' if site == 'confluence' else 'ticket'
    one = ref.Slicer(s['schema'], index).slice(ticket, 'PG1' if ticket == 'page' else 'T1', 'can_view')
    assert 0 < len(one) < n / 2, (len(one), n)          # or the "slice" is the world and proves nothing


class NoSubtrahend(ref.Slicer):
    """Reads what is added and not what is taken away."""

    def arms(self, expr):
        return (expr.base,) if isinstance(expr, oracle.OExclusion) else super().arms(expr)


class NoParentRestrictions(ref.Slicer):
    """Leaves out the view rows of every page that is somebody's parent."""

    def rows(self, o_type, o_name, relation):
        parents = {t[2] for ts in self.index.values() for t in ts if t[3] == 'parent'}
        if relation in ('view_open', 'restricted_viewer') and o_name in parents:
            return iter(())
        return super().rows(o_type, o_name, relation)


class ForgetsRemovals(ref.Slicer):
    def __init__(self, schema, index, ops=()):
        super().__init__(schema, index, ops)
        self.removed = set()


@pytest.mark.parametrize('site', ['jira', 'team'])
def test_a_slice_without_the_subtrahend_passes_a_wrong_allow_and_is_seen(sites, site):
    got = differs(sites[site], NoSubtrahend)
    assert any(not whole and sliced for _, whole, sliced in got), 'the grid does not see a missing `but not` row'


def test_a_slice_without_the_parents_restrictions_is_seen(sites):
    assert differs(sites['confluence'], NoParentRestrictions)


@pytest.mark.parametrize('site', sorted(WORLDS))
def test_a_slice_that_forgets_a_removal_is_seen(sites, site):
    got = differs(sites[site], ForgetsRemovals, after=True)
    assert any(not whole and sliced for _, whole, sliced in got), 'a stale ALLOW after a removal is not seen'


def test_a_star_that_needs_every_instance_is_not_refereed():
    schema = 'model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define parent: [doc:*]\n    define viewer: [user] or viewer from parent\n'
    index, _ = ref.by_object([('...', 'doc', '*', 'parent', 'doc', 'd1')])
    with pytest.raises(ref.NotRefereed, match='every instance'):
        ref.Slicer(schema, index).slice('doc', 'd1', 'viewer')
    got = ref.judge(schema, index, [('check', ('...', 'user', 'u', 'viewer', 'doc', 'd1'), True, ())])
    assert [(v, why.split(':')[0]) for v, _, _, _, why in got] == [(ref.NOT, 'a tuple needs every instance of a type')]


# ---------------------------------------------------------------------------
# The record of a real cell
# ---------------------------------------------------------------------------

@pytest.fixture(scope='module')
def records(tmp_path_factory):
    """One tiny cell of the roaring engine on SQLite, as ``full_scale`` records it."""
    where = tmp_path_factory.mktemp('tk362')
    out = where / 'out.jsonl'
    with pytest.MonkeyPatch.context() as m:
        m.setattr(fs, 'LOCK', where / 'lock')
        m.setattr(sys, 'argv', ['bench', '--mode', 'full', '--world', 'jira', '--backend', 'bitmap', '--scale', '0.0002', '--users', '30',
                                '--out', str(out), '--dbdir', str(where / 'db'), '--checks', '60', '--check-rounds', '1', '--lookup-reps', '1',
                                '--reverses', '6', '--write-reps', '2', '--wide-reps', '1', '--opens', '0', '--no-throughput', '--slow-s', '600',
                                '--least', '0.05', '--free-floor-mb', '1', '--disk-floor-mb', '1'])
        assert bench.main() == 0
    return fs.read_records(out)


def refereed(recs: list, tmp_path) -> tuple[int, dict, list]:
    path, verdicts = tmp_path / 'r.jsonl', tmp_path / 'v.jsonl'
    path.write_text(''.join(json.dumps(r) + '\n' for r in recs))
    rc = ref.main([str(path), '--out', str(verdicts)])
    lines = [json.loads(x) for x in verdicts.read_text().splitlines()]
    return rc, lines[-1], lines[:-1]


def test_every_kind_of_answer_in_a_record_is_refereed(records, tmp_path):
    rc, last, odd = refereed(records, tmp_path)
    assert rc == 0, odd[:5]
    for source in ('check', 'who can see Y', 'what can X see', 'what can X see, group', 'what can X see, group, can_view',
                   'write, before', 'write, after'):
        assert last['counts'].get(f'{source}: right', 0) >= 10, (source, last['counts'])
    said = [(r['op'], x) for r in records if r['phase'] == 'sampled' for x in r['said'].values()]
    assert {(op, x) for op, x in said} >= {(op, x) for op in ('who can see Y', 'what can X see', 'what can X see, group') for x in (True, False)}
    # Only ``expand`` is left out, and it says why.
    assert {(x['source'], x['verdict'], x['why']) for x in odd} == {('expand', ref.NOT, 'the record holds a digest of the answer only')}


def wrongs(odd: list) -> list:
    return [(x['source'], x['verdict'], x['question']) for x in odd if x['verdict'] != ref.NOT]


def sample(recs: list, op: str, said: bool | None) -> tuple:
    """``(record index, name)`` of a name of a lookup: one the answer lists (``said``), or with None one that is in no
    sample and does not exist, to be added."""
    if said is None:
        i = next(i for i, r in enumerate(recs) if r['phase'] == 'sampled' and r['op'] == op)
        return i, {'who can see Y': 'u999999', 'what can X see': 'T999999', 'what can X see, group': 'P999999'}[op]
    return next((i, name) for i, r in enumerate(recs) if r['phase'] == 'sampled' and r['op'] == op
                for name, x in r['said'].items() if x == said)


@pytest.mark.parametrize('op', ['who can see Y', 'what can X see', 'what can X see, group'])
@pytest.mark.parametrize('listed', [True, False], ids=['a listed name left out', 'a name listed that may not be'])
def test_a_wrong_name_in_a_lookup_is_named(records, tmp_path, op, listed):
    recs = copy.deepcopy(records)
    i, name = sample(recs, op, True) if listed else sample(recs, op, None)
    recs[i]['said'][name] = not listed
    rc, _, odd = refereed(recs, tmp_path)
    (source, verdict, question), = wrongs(odd)
    assert (rc, source, verdict) == (1, op, ref.DENY if listed else ref.ALLOW) and name in question


def test_a_flipped_check_and_a_flipped_write_answer_are_named(records, tmp_path):
    recs = copy.deepcopy(records)
    answers = next(r for r in recs if r['phase'] == 'op' and r['op'] == 'check, allowed')['answers']
    name = next(iter(answers))
    answers[name] = False
    rc, _, odd = refereed(recs, tmp_path)
    assert (rc, wrongs(odd)) == (1, [('check', ref.DENY, name.split(' '))])

    recs = copy.deepcopy(records)
    insert = [r for r in recs if r['phase'] in ('op', 'so_far') and r['op'].startswith('insert: ')]
    kind, bits = insert[0]['kind'], insert[0]['answers']['0']
    flipped = ('0' if bits[-1] == '1' else '1')
    for r in insert:
        if r['kind'] == kind:
            r['answers']['0'] = bits[:-1] + flipped
    rc, _, odd = refereed(recs, tmp_path)
    assert rc == 1 and [w[:2] for w in wrongs(odd)] == [('write, after', ref.ALLOW if flipped == '1' else ref.DENY)]


def test_what_cannot_be_judged_is_never_counted_as_right(records, tmp_path):
    rc, last, odd = refereed([r for r in records if r['phase'] != 'sampled'], tmp_path)
    assert rc == 0 and not any(k.startswith(('who can', 'what can')) and k.endswith('right') for k in last['counts'])
    assert any(x['why'] == 'the record holds no sample of the names of the answer' for x in odd)
    other = [dict(r, tuples=r['tuples'] + 1) if r['phase'] == 'seed' else r for r in records]
    rc, last, _ = refereed(other, tmp_path)
    assert rc == 2 and 'is not the one of the record' in last['why']
