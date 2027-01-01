"""The referee of full-size records (TK-362, ``benchmarks/oracle_referee.py``): a slice answers as the whole world does,
on all three sites, and a wrong answer in a record is named.

SABOTAGES (2026-12-27), each made in the source, seen red, and taken back; the literal outputs:
* ``Slicer.arms`` gives only the base of a ``but not``: the grids of jira and team, ``assert ... Left contains 158 more
  items, first extra item: (('...', 'user', 'u0', 'can_edit', 'ticket', 'T0'), False, True)`` (whole DENY, slice ALLOW);
* ``Slicer.rows`` leaves out the view rows of every parent page: confluence, ``Left contains 246 more items, first extra
  item: (('...', 'user', 'u29', 'can_add_restrictions', 'page', 'PG5'), True, False)``;
* the walk does not follow ``parent``: confluence, ``Left contains 86 more items``;
* ``judge`` drops the write's ``ops``: ``assert 1 == 0`` with ``'verdict': 'WRONG ALLOW', 'source': 'write, after'``;
In a real record (jira, roaring, 0.003), through the command line, each exit 1: a check answer flipped, ``1 WRONG ALLOW``;
a name added to "who can see Y", ``who can see Y: 479 right, 1 WRONG ALLOW``; a name left out of "what can X see",
``what can X see: 1918 right, 1 WRONG DENY``.

The record that lost evidence, the engine that refuses, the digest and the near misses (2026-12-27, after the check):
* ``BY_DESIGN`` honoured with no recorded refusal, or for any engine: ``assert 0 == 2``, each;
* the digest is not compared, or a missing one is no gap: ``assert (0 == 2)``, each;
* no near miss is drawn: ``assert (50 == 50 and 0 == 25)``;
* near misses of confluence without the pages under a restriction: ``At index 1 diff: 31 != 19``;
* a stop of the group checks excuses lost checks: ``assert 0 == 2``; removals of a write are not counted: ``assert 0 == 2``;
* an earlier run of a cell keeps its gaps: ``assert 2 == 0``;
* answers stripped from a record, or a sample without ``k``, are no gap: ``assert (0, []) == (2, [])``, each.
The checker's 21 faults and 18 more (39 in all) were run on the whole module; each turns a test of it red.

The closing count, the last run, the cut by time and the run's own verdict (2026-12-27, the second check). On the whole
module, each ``1 failed, 64 passed`` unless a number is given:
* ``assertion_failed`` lines unread: 3 failed; done with rc 1 unread; a failed check not in the exit: 4 failed; counted in
  the last run only; counted only when the run is refereed: 4 failed;
* a stop that is no time limit is no gap; an exit nothing explains is no gap: 2 failed; exit 3 with no stop, or another
  exit, passes; a time stop is not said; a refusal counts as cut; the file order, or the run number, ignored.
On the tests of lost evidence, later runs, time limits and kinds, each rc 1: the run number ignored for the file's; the
options not in the cell; the count not compared; a missing count accepted; any stop read as a time limit; any note read
as a time cut; a time cut exits 0; ``listed`` not asked for.
"""
from __future__ import annotations

import copy
import json
import sys

import pytest
from pyroaring import BitMap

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
    assert any(r['near'] for r in records if r['phase'] == 'sampled' and r['op'] == 'what can X see')     # this size has one levelled issue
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


@pytest.fixture(scope='module')
def organization_records(tmp_path_factory):
    """As ``records``, of the Confluence world: the one with ``full_scale.ORGANIZATION``."""
    where = tmp_path_factory.mktemp('tk384')
    out = where / 'out.jsonl'
    with pytest.MonkeyPatch.context() as m:
        m.setattr(fs, 'LOCK', where / 'lock')
        m.setattr(sys, 'argv', ['bench', '--mode', 'full', '--world', 'confluence', '--backend', 'bitmap', '--scale', '0.0002', '--users', '30',
                                '--restricted-share', '0.05', '--out', str(out), '--dbdir', str(where / 'db'), '--checks', '60',
                                '--check-rounds', '1', '--lookup-reps', '1', '--reverses', '6', '--write-reps', '2', '--wide-reps', '1',
                                '--opens', '0', '--no-throughput', '--slow-s', '600', '--least', '0.05', '--free-floor-mb', '1',
                                '--disk-floor-mb', '1'])
        assert bench.main() == 0
    return fs.read_records(out)


def test_the_organization_row_is_refereed_by_sampled_organization(organization_records, tmp_path):
    """The row ``what can an organization see`` (``full_scale.sampled_organization``) is judged by
    the referee, and a planted wrong name, either way, is named.

    Sabotage (2027-01-01), no sample emitted for the row:
    ``assert 2 == 0`` (the referee's exit; its first line says ``not refereed``). The same with
    ``ORGANIZATION`` left out of the ops ``oracle_referee.claims`` reads as lookups."""
    op = fs.ORGANIZATION
    rc, last, odd = refereed(organization_records, tmp_path)
    assert rc == 0, odd[:5]
    assert last['counts'].get(f'{op}: right', 0) >= 10, last['counts']

    samples = [i for i, r in enumerate(organization_records) if r['phase'] == 'sampled' and r['op'] == op]
    view = next(i for i in samples if organization_records[i]['ask'][3] == 'can_view')
    other, name = next((i, n) for i in samples if i != view for n, x in organization_records[i]['said'].items() if x)
    for i, planted, said, verdict in ((view, 'PG999999', True, ref.ALLOW), (other, name, False, ref.DENY)):
        recs = copy.deepcopy(organization_records)
        recs[i]['said'][planted] = said
        rc, _, odd = refereed(recs, tmp_path)
        (source, got, question), = wrongs(odd)
        assert (rc, source, got) == (1, op, verdict) and planted in question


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


def test_what_cannot_be_judged_is_never_counted_as_right(records, tmp_path, capsys):
    rc, last, odd = refereed([r for r in records if r['phase'] != 'sampled'], tmp_path)
    assert rc == 2 and not any(k.startswith(('who can', 'what can')) and k.endswith('right') for k in last['counts'])
    assert any(x['why'] == 'the record holds no sample of the names of the answer' for x in odd)
    other = [dict(r, tuples=r['tuples'] + 1) if r['phase'] == 'seed' else r for r in records]
    capsys.readouterr()
    rc, last, _ = refereed(other, tmp_path)
    assert rc == 2 and 'is not the one of the record' in last['why']
    assert 'total: 0 right, 0 WRONG ALLOW, 0 WRONG DENY, 1 not refereed; INCOMPLETE, 1 gaps' in capsys.readouterr().out


def edited(recs: list, which, change) -> list:
    return [change(copy.deepcopy(r)) if which(r) else r for r in recs]


def is_op(start: str):
    return lambda r: r['phase'] in ('op', 'so_far') and r['op'].startswith(start)


LOSSES = {
    'no refused checks': lambda recs: [r for r in recs if not is_op('check, refused')(r)],
    'no group checks': lambda recs: [r for r in recs if not is_op('check, group')(r)],
    'no writes': lambda recs: [r for r in recs if not is_op('insert: ')(r)],
    'no lookups': lambda recs: [r for r in recs if r['phase'] != 'sampled' and not is_op('who can')(r) and not is_op('what can')(r)],
    'checks under a name the referee does not know': lambda recs: edited(recs, is_op('check'), lambda r: dict(r, op=f'many {r["op"]}')),
    'every check refused': lambda recs: edited(recs, is_op('check'), lambda r: dict(r, answers={}, refusals=dict.fromkeys(r['answers'], 'No: x'))),
    'one name a sample': lambda recs: edited(recs, lambda r: r['phase'] == 'sampled', lambda r: dict(r, said=dict([*r['said'].items()][:1]))),
    'a name of no generated thing': lambda recs: edited(recs, lambda r: r['phase'] == 'sampled', lambda r: dict(r, strange=1)),
    'short answers of one write': lambda recs: edited(recs, is_op('insert: one new'), lambda r: dict(r, answers={k: v[:-1] for k, v in r['answers'].items()})),
    'a group check stripped of an answer': lambda recs: edited(recs, is_op('check, group'), lambda r: dict(r, answers=dict(list(r['answers'].items())[1:]))),
    'a sample that does not say its size': lambda recs: edited(recs, lambda r: r['phase'] == 'sampled', lambda r: {k: v for k, v in r.items() if k != 'k'}),
    'the run did not end': lambda recs: [r for r in recs if r['phase'] != 'done'],
    'a second run on another world': lambda recs: [*recs, *(dict(r, run=str(int(r['run']) + 1), **({'tuples': 1} if r['phase'] == 'seed' else {})) for r in recs)],
    'one class of group checks': lambda recs: [r for r in recs if not is_op('check, group, heavy')(r)],
    'the last lines of every write': lambda recs: [r for r in recs if not (r['phase'] == 'op' and r['op'].startswith(('insert: ', 'delete: ')))],
    'one lookup with its samples': lambda recs: without_a_lookup(recs),
    'the count of a stage': lambda recs: [r for r in recs if not (r['phase'] == 'wrote' and r['stage'] == 'writes')],
    'a sample that does not say how many are listed': lambda recs: edited(recs, lambda r: r['phase'] == 'sampled', lambda r: {k: v for k, v in r.items() if k != 'listed'}),
}


def without_a_lookup(recs: list) -> list:
    gone = [r for r in recs if is_op('what can X see')(r) and 'heavy' in r['op'] and 'group' not in r['op']]
    people = {x for r in gone for x in r['answers']}
    assert gone and people
    return [r for r in recs if r not in gone and not (r['phase'] == 'sampled' and r['op'] == 'what can X see' and r['ask'][2] in people)]


@pytest.mark.parametrize('loss', LOSSES)
def test_a_record_that_lost_evidence_is_no_pass(records, tmp_path, loss):
    """Before this, each of these exited 0: a pass on what was left."""
    rc, _, odd = refereed(LOSSES[loss](records), tmp_path)
    assert (rc, wrongs([x for x in odd if 'verdict' in x])) == (2, [])


def test_a_line_that_cannot_be_read_is_no_pass(records, tmp_path):
    path = tmp_path / 'r.jsonl'
    path.write_text(''.join(json.dumps(r) + '\n' for r in records) + '{"phase": "op", "op": "che\n')
    assert ref.main([str(path)]) == 2


def test_two_lines_of_one_write_that_differ_are_both_judged(records, tmp_path):
    def flip(r):
        first, *rest = r['answers']['0']
        return dict(r, answers={**r['answers'], '0': '10'[int(first)] + ''.join(rest)})
    rc, _, odd = refereed(edited(records, lambda r: is_op('insert: ')(r) and r['phase'] == 'so_far', flip), tmp_path)
    assert rc == 1 and {w[0] for w in wrongs(odd)} == {'write, before'}


class Answer:
    def __init__(self, held, covers_all: bool = False):
        self.held, self.covers_all = held, covers_all

    def bitmap(self):
        return set() if self.covers_all else self.held

    def excluded_bitmap(self):
        return self.held if self.covers_all else set()


def drawn(got: Answer, count: int, seed: int = 1) -> dict:
    out: list = []
    fs.sampled_names(lambda phase, **kw: out.append(kw), seed, 'what can X see', ['...', 'user', 'u1', 'can_view', 'ticket', None], 'T', count, got, 50)
    return out[0]


@pytest.mark.parametrize('covers_all', [False, True])
def test_the_few_names_on_the_rare_side_are_all_sampled(covers_all):
    few, count = {7, 49_999, 123_456}, 200_000
    held = {fs.OWN + i for i in range(count) if (i in few) == covers_all}
    got = drawn(Answer(held, covers_all), count)
    assert {n for n, x in got['said'].items() if not x} == {f'T{i}' for i in few}
    assert (sum(got['said'].values()), got['listed'], got['unlisted']) == (50, count - 3, 3)


def test_a_sample_is_the_same_each_time_and_spread_over_the_answer():
    held = BitMap(range(fs.OWN, fs.OWN + 100_000, 2))      # in order, as an engine's answer is
    got = drawn(Answer(held | BitMap([2**31 + 5])), 100_000)
    assert got == drawn(Answer(held | BitMap([2**31 + 5])), 100_000) and got['strange'] == 1
    yes = [int(n[1:]) for n, x in got['said'].items() if x]
    assert len(yes) == 50 and max(yes) > 50_000 and got['said'] != drawn(Answer(held), 100_000, seed=2)['said']


def test_a_world_with_other_counts_and_as_many_tuples_is_refused(records, tmp_path):
    other = edited(records, lambda r: r['phase'] == 'seed', lambda r: dict(r, counts={**r['counts'], 'subtasks': -1}))
    rc, last, _ = refereed(other, tmp_path)
    assert rc == 2 and 'is not the one of the record' in last['why']


def test_two_seeds_are_two_worlds(records):
    options = next(r for r in records if r['phase'] == 'start')['options']
    worlds = ref.Worlds()
    one, two = worlds.get(options)[1], worlds.get({**options, 'seed': options['seed'] + 1})[1]
    assert worlds.generated == 2 and one != two


def test_a_refusal_of_the_engine_is_reported():
    recs = [dict(phase='op', op='check, group', answers={}, refusals={'member group g can_view ticket T1': 'No: x'})]
    assert ref.claims(recs, None)[1] == [('check', 'member group g can_view ticket T1', 'the engine refused: No: x')]


def test_a_row_taken_away_and_given_back_is_there():
    schema = 'model\n  schema 1.1\ntype user\ntype doc\n  relations\n    define viewer: [user]\n'
    row = ('...', 'user', 'u', 'viewer', 'doc', 'd')
    slicer = ref.Slicer(schema, ref.by_object([row])[0], (('remove', row), ('add', row)))
    assert set(slicer.slice('doc', 'd', 'viewer')) == {row}


def test_every_lost_check_and_write_answer_needs_its_own_reason(records, tmp_path):
    """A stop excuses as many answers as it says are missing, and only of its own action."""
    def stripped(r):
        kept = dict(list(r['answers'].items())[2:])
        return dict(r, answers=kept, distinct=len(kept))
    lost = edited(records, lambda r: r['phase'] == 'op' and r['op'] == 'check, refused', stripped)
    for note in ('check, group', 'check'):        # another action stopped far short; this one stopped one short, not two
        def stopped(r, note=note):
            n = r['asked']
            done = 0 if note == 'check, group' else n - 1
            return dict(r, stopped=f'after {done} of {n}: one call was cut')
        which = (lambda r, note=note: r['phase'] == 'op' and (r['op'].startswith('check, group') if note == 'check, group'
                                                              else r['op'].startswith('check') and ', group' not in r['op']))
        assert refereed(edited(lost, which, stopped), tmp_path)[0] == 2
    assert refereed(edited(records, is_op('check, refused'), lambda r: dict(r, answers=dict(list(r['answers'].items())[1:]))), tmp_path)[0] == 2
    one = next(r['kind'] for r in records if r['phase'] == 'op' and r['op'].startswith('insert: ') and len(r['answers']) == 2)
    short = edited(records, lambda r: is_op('insert: ')(r) and r['kind'] == one, lambda r: dict(r, answers={'0': r['answers']['0']} if r['answers'] else {}))
    slow = edited(short, lambda r: r['phase'] == 'op' and r['op'] == f'insert: {one}', lambda r: dict(r, stopped='after 1 of 2: it is slow'))
    assert refereed(slow, tmp_path)[0] == 2                     # taken back twice, one answer
    assert refereed([r for r in records if not (r['phase'] == 'op' and r['op'] == f'delete: {one}')], tmp_path)[0] == 2


def test_a_run_that_a_later_one_replaces_leaves_no_gap_but_its_wrong_answers_count(records, tmp_path):
    cut = [dict(r, run='1') for r in records if r['phase'] not in ('sampled', 'done')]
    good = [dict(r, run='2') for r in records]
    assert refereed([*cut, *good], tmp_path)[0] == 0
    assert refereed([*good, *cut], tmp_path)[0] == 2            # the report publishes the last in the file
    late = [dict(r, run='3') for r in cut]
    assert refereed([*good, *late], tmp_path)[0] == refereed([*late, *good], tmp_path)[0] == 2
    more = [dict(r, options={**r['options'], 'checks': 5000}) if r['phase'] == 'start' else r for r in cut]
    assert refereed([*more, *good], tmp_path)[0] == 2           # it asked more than the run after it
    wrong = edited(cut, is_op('check, refused'), lambda r: dict(r, answers={**r['answers'], next(iter(r['answers'])): True}))
    assert refereed([*wrong, *good], tmp_path)[0] == 1
    other = [dict(r, engine='set') for r in cut]                # another cell is not replaced
    assert refereed([*other, *good], tmp_path)[0] == 2


def test_what_a_replaced_run_found_wrong_counts_only_while_the_code_is_the_same(records, tmp_path, capsys):
    """A fault that was mended (the code signature differs) is told in words: else the file stays red for ever. With the same
    code nothing was mended, so a good rerun does not wash it away. The last run always counts."""
    def of(recs, run, code):
        return [dict(r, run=run, **({'code': code} if r['phase'] == 'start' else {})) for r in recs]
    failed = [*records, noted(records, 'assertion_failed', where='x')]
    wrong = edited(records, is_op('check, refused'), lambda r: dict(r, answers={**r['answers'], next(iter(r['answers'])): True}))
    for bad in (failed, wrong):
        assert refereed([*of(bad, '1', 'a'), *of(records, '2', 'a')], tmp_path)[0] == 1
        capsys.readouterr()
        assert refereed([*of(bad, '1', 'a'), *of(records, '2', 'b')], tmp_path)[0] == 0
        out = capsys.readouterr().out
        assert 'replaced by a run of other code, not counted: ' in out and '1 wrong or failed in replaced runs' in out
        assert refereed([*of(records, '1', 'a'), *of(bad, '2', 'b')], tmp_path)[0] == 1


def test_a_run_killed_in_a_write_or_before_its_first_line_is_replaced_like_any_other(records, tmp_path):
    path, torn = tmp_path / 'r.jsonl', '{"phase": "op", "op": "che\n'
    text = lambda recs, run: ''.join(json.dumps(dict(r, run=run)) + '\n' for r in recs)  # noqa: E731
    path.write_text(text(records[:9], '1') + torn + text(records, '2'))
    assert ref.main([str(path)]) == 0
    path.write_text(text(records[:9], '1') + text(records[:9], '2') + torn + text(records[9:], '2'))
    assert ref.main([str(path)]) == 2                           # a line of the last run
    path.write_text(torn + text(records, '2'))
    assert ref.main([str(path)]) == 2                           # nobody knows whose
    none = [noted(records, 'interrupted', why='SIGTERM')]
    path.write_text(text(none, '1') + text(records, '2'))
    assert ref.main([str(path)]) == 0
    path.write_text(text(records, '1') + text(none, '2'))
    assert ref.main([str(path)]) == 2                           # nothing came after it


def refusing(recs: list, start: str) -> list:
    """The record of an engine that refuses every question of the ops that begin with ``start``."""
    return edited(unsampled(recs, start), is_op(start),
                  lambda r: dict(r, answers={}, distinct=0, refusals=dict.fromkeys(r['answers'], 'No: by design')))


def unsampled(recs: list, start: str) -> list:
    """The record of a cell that took no samples of the lookups that begin with ``start``, its count included."""
    kept = [r for r in recs if not (r['phase'] == 'sampled' and r['op'].startswith(start))]
    return edited(kept, lambda r: r['phase'] == 'wrote' and r['stage'] == 'reads',
                  lambda r: dict(r, sampled=sum(x['phase'] == 'sampled' for x in kept)))


def test_what_a_time_limit_cut_is_said_and_is_not_lost_evidence(records, tmp_path, capsys):
    """Exit 3 and a line of its own, not a ``GAP``: the owner takes the numbers that come out. The same record with no
    reason, or with an error for one, is a gap."""
    def cut(why):
        return edited(unsampled(records, 'what can X see, group'), is_op('what can X see, group'),
                      lambda r: dict(r, answers={}, distinct=0, count=0, stopped=why))
    capsys.readouterr()
    rc, last, _ = refereed(cut('after 0 of 1: one call was cut at 60 s'), tmp_path)
    out = capsys.readouterr().out
    assert (rc, last['gaps']) == (3, []) and 'GAP' not in out
    assert 'not refereed, cut by time: every question of the kind "what can X see, group"' in out
    assert refereed(cut('after 0 of 1: no call was made'), tmp_path)[0] == 2
    noted = {**{k: v for k, v in records[0].items() if k in ref.CELL or k == 'run'}, 'phase': 'stopped', 'stage': 'writes'}
    left = [r for r in records if not is_op('insert: ')(r) and not is_op('delete: ')(r) and not (r['phase'] == 'wrote' and r['stage'] == 'writes')]
    assert refereed([*left, dict(noted, why='time (limit 900 s)')], tmp_path)[0] == 3
    capsys.readouterr()
    assert refereed([*left, dict(noted, why='an error: x')], tmp_path)[0] == 2
    assert 'not refereed, cut by time' not in capsys.readouterr().out     # an error is never called a time cut
    assert refereed(left, tmp_path)[0] == 2


def noted(recs: list, phase: str, **kw) -> dict:
    """A line of the run of ``recs``."""
    return {**{k: v for k, v in recs[0].items() if k in ref.CELL or k == 'run'}, 'phase': phase, **kw}


def ended_with(recs: list, rc: int) -> list:
    return edited(recs, lambda r: r['phase'] == 'done', lambda r: dict(r, rc=rc))


RUN_VERDICTS = {
    'a failed assertion': (1, lambda recs: [*recs, noted(recs, 'assertion_failed', where='answers differ after a write')]),
    'exit 1 and no line that says why': (1, lambda recs: ended_with(recs, 1)),
    'a failed assertion, and a world that cannot be refereed': (1, lambda recs: [*edited(
        recs, lambda r: r['phase'] == 'seed', lambda r: dict(r, tuples=1)), noted(recs, 'assertion_failed', where='x')]),
    'a failed assertion in a run that a later one replaces': (1, lambda recs: [
        *(dict(r, run='1') for r in [*recs, noted(recs, 'assertion_failed', where='x')]), *(dict(r, run='2') for r in recs)]),
    'exit 3 and no stop': (2, lambda recs: ended_with(recs, 3)),
    'another exit': (2, lambda recs: ended_with(recs, 4)),
    'the memory stage out of memory': (2, lambda recs: ended_with(
        [*recs, noted(recs, 'stopped', stage='memory', why='memory of the process (limit 4000 MB)')], 3)),
    'the memory stage out of time': (3, lambda recs: ended_with([*recs, noted(recs, 'stopped', stage='memory', why='time (limit 9 s)')], 3)),
}


@pytest.mark.parametrize('case', RUN_VERDICTS)
def test_the_runs_own_verdict_counts(records, tmp_path, capsys, case):
    """Every answer of these records is right: before this, each of them exited 0."""
    want, change = RUN_VERDICTS[case]
    capsys.readouterr()
    assert refereed(change(records), tmp_path)[0] == want
    out = capsys.readouterr().out
    assert ('FAILED CHECK OF THE RUN' in out) == (want == 1)


def test_a_kind_that_is_refused_in_a_stage_that_ran_out_of_time_is_a_gap_and_not_cut(records, tmp_path):
    left = [r for r in refusing(records, 'what can X see, group') if not (r['phase'] == 'wrote' and r['stage'] == 'reads')]
    rc, last, _ = refereed([*left, noted(records, 'stopped', stage='reads', why='time (limit 9 s)')], tmp_path)
    assert rc == 2 and any('what can X see, group' in x for x in last['gaps'])


def test_an_engine_that_refuses_a_whole_kind_is_a_gap_unless_the_table_names_it(records, tmp_path, monkeypatch, capsys):
    groups = refusing(records, 'what can X see, group')
    rc, last, _ = refereed(groups, tmp_path)
    assert rc == 2 and last['gaps'] == ['no answer of the kind "what can X see, group" was judged']
    monkeypatch.setattr(ref, 'BY_DESIGN', {('bitmap', 'what can X see, group'): 'it has no userset subjects'})
    capsys.readouterr()
    rc, last, _ = refereed(groups, tmp_path)
    assert (rc, last['gaps']) == (0, [])
    assert 'refused by design: bitmap, what can X see, group: it has no userset subjects' in capsys.readouterr().out
    assert refereed([dict(r, engine='set') for r in groups], tmp_path)[0] == 2                 # another engine
    assert refereed(refusing(groups, 'check, group'), tmp_path)[0] == 2                        # another kind
    silent = [r for r in records if not (r['phase'] == 'sampled' and r['op'].startswith('what can X see, group'))
              and not is_op('what can X see, group')(r)]
    assert refereed(silent, tmp_path)[0] == 2                                                  # no refusal recorded


def test_other_tuples_of_the_same_number_are_seen(records, tmp_path):
    seed = next(r for r in records if r['phase'] == 'seed')
    options = next(r for r in records if r['phase'] == 'start')['options']
    assert seed['tuples_sha'] == gen.tuples_sha(fs.make_world(__import__('argparse').Namespace(**options)))[0]
    rc, last, _ = refereed(edited(records, lambda r: r['phase'] == 'seed', lambda r: dict(r, tuples_sha='0' * 64)), tmp_path)
    assert rc == 2 and 'digest of the tuples differs' in last['why']
    rc, last, _ = refereed(edited(records, lambda r: r['phase'] == 'seed', lambda r: {k: v for k, v in r.items() if k != 'tuples_sha'}), tmp_path)
    assert rc == 2 and last['gaps'] == ['the seed record holds no digest of the tuples']


@pytest.mark.parametrize('site', sorted(WORLDS))
def test_near_misses_are_objects_that_something_takes_away(site):
    if site == 'confluence':                    # few pages restricted, so that some are only UNDER a restriction
        w = gen.make_world('confluence', 0.0005, n_users=30, restricted_share=0.05)
        list(gen.generate(w))
    else:
        w = small(site)[0]
    near = fs.near_misses(w, 1)
    assert near and near == fs.near_misses(w, 1)
    if site == 'confluence':
        parent = w.index.p_parent
        def under(p):
            return p >= 0 and (p in w.index.p_list or under(parent[p]))
        assert near == [p for p in range(w.index.n_pages) if under(p)] and any(p not in w.index.p_list for p in near)
    elif site == 'team':
        assert near == list(range(*w.index.proj_range[w.index.hd_project]))
    else:
        assert near == sorted(w.index.t_level)


@pytest.mark.parametrize('covers_all', [False, True])
def test_half_of_the_unlisted_sample_is_drawn_from_the_near_misses(covers_all):
    count, near = 100_000, list(range(50_000, 50_400))
    listed = {i for i in range(count) if i % 3 == 0}
    held = {fs.OWN + i for i in range(count) if (i in listed) != covers_all}
    out: list = []
    for _ in range(2):
        fs.sampled_names(lambda phase, **kw: out.append(kw), 1, 'what can X see', ['x'], 'T', count, Answer(held, covers_all), 50, near)
    got, again = out
    assert got == again
    unlisted = [n for n, x in got['said'].items() if not x]
    assert len(unlisted) == 50 and len(got['near']) == 25 and set(got['near']) <= set(unlisted)
    assert all(int(n[1:]) in near for n in got['near']) and sum(int(n[1:]) in near for n in unlisted) < 30
    few: list = []
    fs.sampled_names(lambda phase, **kw: few.append(kw), 1, 'what can X see', ['x'], 'T', count, Answer(held, covers_all), 50, [1, 3])
    assert few[0]['near'] == ['T1'] and sum(not x for x in few[0]['said'].values()) == 50
