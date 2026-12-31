"""TK-363: the full-size benchmark asks the team site its own questions, samples lookups by answer size, records a
refusal as a refusal, and its runner goes on where it was stopped.

Tiny cells on SQLite, a file; PostgreSQL too when ``ZANZIBAR_TEST_DSN`` is set. No time in here is evidence.

SABOTAGES: each test says its own.
"""
from __future__ import annotations

import contextlib
import fcntl
import inspect
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool

from benchmarks import atlassian_scale_gen as gen
from benchmarks import full_scale as fs
from benchmarks import full_scale_run as runner
from tests import server_elsewhere
from tests import test_tk334_full_scale as t334
from tests.dbengine import rdbms_dsn
from tests.test_tk334_full_scale import _Got, _engine, _reads_stage, _written

pytestmark = pytest.mark.filterwarnings('ignore::zanzibar.UnprovenExtensionWarning')

cell = t334.cell                                    # the fixture of TK-334's cells

#: The team site small enough for a test: 30 people, and a fiftieth of each project's issues.
TEAM = ('--profile', 'team', '--scale', '0.01', '--issue-mult', '0.02')


# -- which lookups are asked ---------------------------------------------------------- #

def test_the_classes_are_the_biggest_the_middle_and_the_smallest_that_see_anything():
    estimates = {f'x{i}': i for i in range(20)}
    got = fs.by_size(estimates, dict(heavy=3, typical=4, small=2))
    assert got == [('heavy', 'x19'), ('heavy', 'x18'), ('heavy', 'x17'), ('typical', 'x8'), ('typical', 'x9'), ('typical', 'x10'), ('typical', 'x11'),
                   ('small', 'x1'), ('small', 'x2')]                    # x0 sees nothing
    assert len({k for _, k in fs.by_size({'a': 1, 'b': 2}, dict(heavy=5, typical=5, small=5))}) == len(fs.by_size({'a': 1, 'b': 2}, dict(heavy=5, typical=5, small=5)))


@pytest.mark.parametrize('site, profile', [('jira', 'open'), ('jira', 'team'), ('confluence', 'open')])
def test_the_sampled_classes_are_in_the_order_of_their_true_sizes(site, profile, tmp_path):
    """Held against the oracle: the sizes the classes were chosen by are true ones, heavy is seen and sees at least as
    much as typical and typical as small; groups likewise on the asked relation, with names they have among their checks.

    SABOTAGES, seen red: heavy from the small end: ``assert (180.8 >= 200.0)``; a ``user:*`` answer sized by its excluded
    names: ``assert 0 == 40``; a group's checks drawn from all only: ``assert (0 >= 2)``."""
    from tests.oracle import Oracle, OracleTuple
    a = types.SimpleNamespace(world=site, profile=profile, scale=0.01 if profile == 'team' else 0.0002, users=1000 if profile == 'team' else 40,
                              seed=20261206, group_depth=0, issue_mult=0.02, restricted_share=0.5, overlap=0.6)
    w = fs.make_world(a)
    truth = Oracle(gen.schema_text(site), [OracleTuple(*t) for t in gen.generate(w)])
    obj, prefix = fs.base.SUBJECT[site]
    n_obj = w.index.n_pages if site == 'confluence' else w.index.n_issues
    sized: dict = {}

    asked: list = []

    def measure(users, people, objects, groups):
        seen, seers, listed = fs.measured_sizes(a, tmp_path / 'sizes', users, people, objects, groups)
        sized.update(seen=seen, seers=seers, listed=listed)
        asked.append(len(people))
        return seen, seers, listed
    qs = fs.sample_questions(w, 9, 1, measure)
    assert not list((tmp_path / 'sizes').iterdir()) and asked == [min(len(w.index.users), 40)]
    for i in sized['seers']:
        assert sized['seers'][i] == sum(truth.check('...', 'user', u, 'can_view', obj, f'{prefix}{i}') for u in w.index.users), i
    u = next(iter(sized['seen']))
    assert sized['seen'][u] == sum(truth.check('...', 'user', u, 'can_view', obj, f'{prefix}{i}') for i in range(n_obj))
    mean = lambda xs: sum(xs) / len(xs)  # noqa: E731
    seen = {c: mean([sized['seen'][u] for k, u in qs['lookups'] if k == c]) for c in fs.CLASSES}
    seers = {c: mean([sized['seers'][int(q[2][len(prefix):])] for k, q in qs['reverses'] if k == c]) for c in fs.CLASSES}
    for got in (seen, seers):
        assert got['heavy'] >= got['typical'] >= got['small'] and got['heavy'] > got['small'], (seen, seers)
    groups = qs['groups']
    kind, relation, many = groups['type'], groups['relation'], groups['count']
    assert (kind, relation) == fs.GROUP_ASKS[site, profile]
    every = [f'{fs.PREFIX[kind]}{i}' for i in range(many)]
    size = {g: sum(truth.check('member', 'group', g, relation, kind, n) for n in every) for g in w.index.groups}
    assert size == {g: n for g, (n, _) in sized['listed'].items()}
    assert [k for k, _ in groups['lookups']] == list(fs.CLASSES)[:len(groups['lookups'])] and groups['lookups']
    order = [size[g] for _, g in groups['lookups']]
    assert order == sorted(order, reverse=True) and order[-1] > 0 and order[0] == max(size.values()), order
    assert groups['can_view'] == groups['lookups'][0][1]
    for label, g in groups['lookups']:
        mine = [q for c, q in groups['checks'] if c == label]
        assert sum(truth.check(*q) for q in mine) >= min(3, size[g]) and all(q[:4] == ('member', 'group', g, relation) for q in mine), (label, mine)
        assert not any(truth.check('member', 'group', g, 'can_view', obj, f'{prefix}{i}') for i in range(n_obj)), 'can_view of a group is not empty'


def test_a_seeded_file_is_not_generated_a_second_time(tmp_path, monkeypatch):
    """The sizes are read from a copy of the seeded file, which is left as it was.

    SABOTAGE, seen red: the site is generated again: ``AssertionError: generated a second time``."""
    a = types.SimpleNamespace(world='jira', profile='open', scale=0.0002, users=40, seed=20261206, group_depth=0, restricted_share=0.5, overlap=0.6)
    w = fs.make_world(a)
    path = tmp_path / 'seed.sqlite'
    eng = fs.base.make_engine(path)
    fs.base.seed(eng, fs.STORE, gen.schema_text('jira'), gen.generate(w))
    eng.dispose()

    def again(*_):
        raise AssertionError('generated a second time')
    monkeypatch.setattr(gen, 'generate', again)
    before = path.read_bytes()
    seen, seers, listed = fs.measured_sizes(a, tmp_path / 'sizes', w.n_users, w.index.users[:3], [0, 1], w.index.groups[:3], seeded=path)
    assert len(seen) == 3 and len(seers) == 2 and len(listed) == 3 and any(seen.values()) and path.read_bytes() == before


def test_the_team_site_is_asked_its_own_questions_and_answers_them_as_built(cell, tmp_path, monkeypatch):
    """The team site's checks carry their answers by construction; the cell holds the engine's against them.

    SABOTAGES, seen red: the team site is asked the open site's questions: ``ValueError: not enough values to unpack
    (expected 1, got 0)`` (no ``expected`` record); an answer is not held against the construction: ``assert [] ==
    ['a check does not answer as the site was built']``."""
    rc, recs = cell('set', *TEAM, '--no-throughput')
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    expected, = [r for r in recs if r['phase'] == 'expected']
    assert expected['checks'] > expected['of'] / 2
    assert recs[0]['profile'] == 'team' and next(r for r in recs if r['phase'] == 'seed')['counts']['teams'] > 1
    assert not [r for r in recs if r['phase'] == 'throughput']
    assert 'Jira (team)' in fs.report(tmp_path / 'out.jsonl')
    said: list = []
    stage = _reads_stage(tmp_path, lambda phase, **kw: said.append(dict(kw, phase=phase)), _engine())
    qs = dict(stage.questions(), expect=dict(reporter=True))
    stage.questions = lambda: qs
    stage.ask = lambda op, questions, call, *a, name=str, **kw: []
    fs.Stage.reads(stage)                           # a stand-in engine refuses everything, the reporter too
    assert [r['where'] for r in said if r['phase'] == 'assertion_failed'] == ['a check does not answer as the site was built']


def test_one_wrong_name_in_a_big_answer_is_seen():
    """Between engines by the digest of the content, class by class.

    SABOTAGES, seen red: the digest takes only the sizes, or the report does not join the classes of one action:
    ``assert {} == {('set', 'sqlite'): {'what can X see': 'WRONG: 1 of 1 answers differ'}}``."""
    def got(ids):
        return types.SimpleNamespace(unmapped=None, covers_all=False, bitmap=lambda: ids, excluded_bitmap=set)
    big = set(range(100_000))
    one_wrong = (big - {50_000}) | {200_000}

    def column(engine, ids, sfx):
        digest, size = fs.answer_of(got(ids))
        return [dict(engine=engine, db='sqlite', phase='op', op=f'what can X see{sfx}, heavy', answers={'u1': digest})]
    bad, _ = fs.compare({('graph', 'sqlite'): column('graph', big, ', own ids'), ('set', 'sqlite'): column('set', one_wrong, '')})
    assert bad == {('set', 'sqlite'): {'what can X see': 'WRONG: 1 of 1 answers differ'}}


@pytest.mark.parametrize('covers_all', [False, True])
def test_who_can_see_is_held_against_check_on_people_inside_the_answer(covers_all, tmp_path):
    """One person too many among those the answer lists (or, under ``user:*``, one refusal it forgot).

    SABOTAGE, seen red: no referee for "who can see Y": ``assert set() == {'check and "who can see Y" disagree'}``."""
    class Answer(_Got):
        def __init__(self):
            self.covers_all = covers_all

        def bitmap(self):
            return set() if covers_all else {fs.OWN + 1, fs.OWN + 2}

        def excluded_bitmap(self):
            return set()

    def check(*q):                                  # u2 may not; everyone else may
        return q[2] != 'u2' if covers_all else q[2] == 'u1'
    recs: list = []
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)), _engine(check=check), side=fs.SetSide)
    stage.ask = lambda op, questions, call, *a, name=str, **kw: []
    stage.refused = []
    rnd = __import__('random').Random(1)
    fs.Stage.referee_who(stage, stage.opened(None), rnd, fs.question_lists(stage.questions())[1], {'T0': Answer()}, 6)
    assert {r['where'] for r in recs if r['phase'] == 'assertion_failed'} == {'check and "who can see Y" disagree'}, recs


# -- a refusal, and a class that is slow ------------------------------------------------ #

def test_a_refusal_is_recorded_as_a_refusal_and_is_no_answer(tmp_path):
    """The graph index refuses a group 100 parents deep (TK-356). The cell goes on; the report says refused.

    SABOTAGES, seen red: a refusal is taken for the answer: ``assert 0 == 2`` (no refusal is recorded); it is not
    caught: ``RecursionError: maximum recursion depth exceeded``; the report leaves it out: ``assert ('refused by the
    engine (RecursionError): 2 of 2' in '| check, group, heavy | not run | not run |  | ...')``."""
    recs: list = []
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)), None)
    rolled: list = []
    stage.session = types.SimpleNamespace(rollback=lambda: rolled.append(1))

    def call(q):
        if q[1] in 'ab':
            raise RecursionError('maximum recursion depth exceeded')
        return True
    fs.Stage.ask(stage, 'check, group', [('heavy', 'a'), ('heavy', 'b'), ('small', 'c')], call, lambda got: (got, 1), lambda got: 1, 1,
                 name=lambda q: q[1], group=lambda q: q[0], refusable=True)
    ops = {r['op']: r for r in recs if r['phase'] == 'op'}
    assert set(ops) == {'check, group, heavy', 'check, group, small'} and len(rolled) == 2
    heavy, small = ops['check, group, heavy'], ops['check, group, small']
    assert (heavy['count'], heavy['answers'], sorted(heavy['refusals'])) == (0, {}, ['a', 'b'])
    assert (small['answers'], small['refusals']) == ({'c': True}, {})
    col = [dict(engine='graph', db='sqlite', **r) for r in recs]
    other = [dict(r, engine='set', answers={'a': False, 'b': False, 'c': True}, refusals={}) for r in col if r['op'].endswith('heavy')]
    bad, lines = fs.compare({('graph', 'sqlite'): col, ('set', 'sqlite'): other})
    assert not bad and any(x.startswith('REFUSED, so not compared, by the graph index sqlite') for x in lines), (bad, lines)
    page = _written(tmp_path / 'r', *col)
    summary, detail = page.split('## Detail')
    row = next(x for x in detail.splitlines() if x.startswith('| check, group, heavy |'))
    assert 'refused by the engine (RecursionError): 2 of 2' in row and 'refused by the engine (RecursionError): 2 of 2' in summary
    with pytest.raises(RecursionError):             # without ``refusable`` it is a fault of the cell
        fs.Stage.ask(stage, 'check', [('heavy', 'a')], call, lambda got: (got, 1), lambda got: 1, 0, name=lambda q: q[1])


def test_slow_is_judged_class_by_class_and_each_class_has_its_count(monkeypatch):
    """The heavy answers are slow and asked once; the small ones are fast and asked every time.

    SABOTAGES, seen red: slow is judged for the whole action: ``assert [1, 1] == [1, 6]``; the per-class record takes
    the action's flag: ``assert ((True, True) == (True, False)``."""
    clock, made, recs = [0], [], []
    monkeypatch.setattr(fs, 'time', types.SimpleNamespace(perf_counter=lambda: clock[0], perf_counter_ns=lambda: clock[0] * 10**9, process_time_ns=lambda: 0))

    def call(q):
        made.append(q)
        clock[0] += 3 if q[0] == 'heavy' else 1
        return 7
    stage = _reads_stage(Path('.'), lambda phase, **kw: recs.append(dict(kw, phase=phase)), None)
    stage.a.slow_s, stage.a.op_box, stage.calls = 2.0, 1000, 1
    stage.ask('what can X see', [('heavy', 'h0'), ('heavy', 'h1'), ('small', 's0'), ('small', 's1')], call, lambda got: (got, got), int, 2,
              name=lambda q: q[1], group=lambda q: q[0])
    ops = {r['op'].split(', ')[1]: r for r in recs if r['phase'] == 'op'}
    assert [sum(q[0] == c for q in made) for c in ('heavy', 'small')] == [1, 6], made
    assert (ops['heavy']['slow'], ops['small']['slow']) == (True, False) and ops['heavy']['count'] == 1 and ops['small']['count'] == 4
    assert ops['heavy']['stopped'].startswith('after 1 of 2') and ops['small']['stopped'] is None
    assert (ops['heavy']['p95_ms'], ops['heavy']['asked'], ops['small']['asked']) == (None, 2, 2)


# -- the graph cell, and a shared load ---------------------------------------------------- #

def test_a_graph_cell_holds_pair_sets_and_measures_its_writes(cell, tmp_path):
    """The graph index holds its pairs as sets, and its writes are timed and measured."""
    assert cell('set', '--no-throughput')[0] == 0
    rc, recs = cell('graph')
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    build, = [r for r in recs if r['phase'] == 'build']
    assert build['settings']
    assert any(n for t, n in build['rows'].items() if t.startswith('zanzibar_reach_'))
    writes = [r for r in recs if r['phase'] == 'op' and r['op'].startswith(('insert: ', 'delete: '))]
    assert writes and all(r['count'] > 0 and not r['refused'] and r['flips'] > 0 for r in writes), writes
    mem = [r for r in recs if r['phase'] == 'mem' and r['op'].startswith(('insert: ', 'delete: ')) and not r['first']]
    assert len(mem) == len(writes) and all(r['extra_mb'] is not None and not r['cut'] for r in mem), mem
    assert not [r for r in recs if r['phase'] == 'throughput' and r.get('not_run')]
    page, failed = fs.report_and_verdict(tmp_path / 'out.jsonl')
    assert not failed and 'fan-out was OFF' not in page, page.split('## Summary')[0][-800:]
    assert {'host', 'commit', 'load_at_start', 'free_disk_mb', 'cpu'} <= set(recs[0]) and len(recs[0]['commit']) == 40


def test_every_call_can_also_be_made_by_a_process_that_loads_alone(cell):
    """What a figure from the shared load is held against (docs/tk363-benchmark-runner-2026-12-27.md).

    SABOTAGES, seen red: the lone process forks its call too: ``assert (23 == 23 and False)``; it makes every call:
    ``Left contains 506 more items``."""
    rc, recs = cell('set', '--no-throughput', '--memory-alone', '--slow-s', '600')     # no call is slow by the machine's load
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    mem = [r for r in recs if r['phase'] == 'mem' and not r['first']]
    shared, alone = ([r for r in mem if bool(r.get('alone')) is x] for x in (False, True))
    assert [(r['op'], r['call']) for r in alone] == [(r['op'], r['call']) for r in shared] and len(shared) > 10
    assert len({r['pid'] for r in alone}) == len(alone) and all(r['extra_mb'] >= 0 and not r['forked'] for r in alone), alone
    # An alone process is one stage each, which loaded for itself.
    assert [r['of'] for r in recs if r['phase'] == 'open'].count('memory') == 1 + len(alone)


# -- stopping --------------------------------------------------------------------------- #

def test_a_killed_stage_leaves_no_statement_in_the_server(tmp_path):
    """A stage that was killed leaves no statement running in the server.

    SABOTAGE, seen red: ``select pid`` for ``select pg_terminate_backend(pid)``: on SQLite ``assert (1 == 1 and
    'pg_terminate_backend' in 'select pid from pg_stat_activity where ...')``; on PostgreSQL ``assert not
    [('active',)]``."""
    dsn = rdbms_dsn()
    app = f'tk363-b4-{os.getpid()}-{time.time_ns()}'
    sent: list = []
    if dsn:
        boot = create_engine(dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool)

        def sleeper():
            with pytest.raises(OperationalError):
                with create_engine(dsn, poolclass=NullPool, connect_args=dict(application_name=app)).connect() as c:
                    c.execute(text('select pg_sleep(30)'))
        t = threading.Thread(target=sleeper, daemon=True)
        t.start()
        busy = text("select state from pg_stat_activity where application_name = :n and query like '%pg_sleep%'")
        for _ in range(200):
            with boot.connect() as c:
                if c.execute(busy, dict(n=app)).all():
                    break
            time.sleep(0.05)
    else:
        class Boot:
            def connect(self):
                return contextlib.nullcontext(types.SimpleNamespace(execute=lambda q, p=None: sent.append(str(q))))
        boot = Boot()
    (tmp_path / 'progress').write_text('somewhere')
    stub = types.SimpleNamespace(failed=0, limits=0, dirty=False, a=types.SimpleNamespace(db='pg'), app=app, boot=boot, spec=dict(progress=str(tmp_path / 'progress')),
                                 target=types.SimpleNamespace(size_mb=lambda eng: 0), emit=lambda phase, **kw: None)
    stub.end_statements = lambda: fs.Cell.end_statements(stub)
    assert fs.Cell.verdict(stub, 'reads', types.SimpleNamespace(returncode=-9, err=tmp_path / 'progress'), 'time', 1.0, 1.0, 1.0) is False
    if dsn:
        for _ in range(100):
            with boot.connect() as c:
                left = c.execute(busy, dict(n=app)).all()
            if not left:
                break
            time.sleep(0.05)
        assert not left
        t.join(timeout=10)
        assert not t.is_alive()
        boot.dispose()
    else:
        assert len(sent) == 1 and 'pg_terminate_backend' in sent[0], sent


@pytest.mark.parametrize('keep_db', [False, True])
def test_a_cell_told_to_stop_ends_its_statements_before_it_drops_anything(keep_db, tmp_path, monkeypatch):
    """SABOTAGE, seen red: the interrupted cell does not end them: ``assert ['interrupted', 'clean up'] ==
    ['interrupted', 'end', 'clean up']``."""
    did: list = []

    def told(*_):
        raise fs.Interrupted('stopped by SIGTERM')
    a = types.SimpleNamespace(db='sqlite', seed_cache=None, keep_db=keep_db, world='jira', scale=1.0, backend='set', no_throughput=True)
    stub = types.SimpleNamespace(a=a, target=types.SimpleNamespace(dsn='x', begin=lambda n: None, engine=lambda: types.SimpleNamespace(dispose=lambda: None),
                                                                   schema_name=None, path=None, info={}),
                                 spec=dict(args={}), emit=lambda phase, **kw: did.append('interrupted') if phase == 'interrupted' else None, readable=told,
                                 end_statements=lambda: did.append('end'), clean_up=lambda: did.append('clean up'), dir=tmp_path,
                                 opens=None, throughputs=None, memories=None)
    stub.finish = types.MethodType(fs.Cell.finish, stub)
    for name in ('build_cap', 'run_signature', 'code_signature'):
        monkeypatch.setattr(fs, name, lambda *a, **kw: 0)
    monkeypatch.setitem(fs.SIDES, 'set', types.SimpleNamespace(tables=list))
    monkeypatch.setattr(fs, 'host_facts', lambda where: {})
    with pytest.raises(fs.Interrupted):
        fs.Cell.run(stub)
    assert did == ['interrupted', 'end'] + ([] if keep_db else ['clean up'])


def test_a_database_that_is_being_made_is_already_named_for_removal():
    """PostgreSQL: a stop arrives when ``create database`` returns, so the name is taken down before the call.

    SABOTAGE, seen red: the name is taken down after the call: ``assert None == 'tk334_cell_1'``."""
    def stopped(*_):
        raise fs.Interrupted('stopped by SIGTERM')

    class Admin:
        def connect(self):
            return contextlib.nullcontext(types.SimpleNamespace(execute=stopped))
    stub = types.SimpleNamespace(first_dsn='postgresql://u@h/d', template=None)
    with pytest.raises(fs.Interrupted):
        fs.Cell.use(stub, Admin(), 'tk334_cell_1', 'seed')
    assert stub.template == 'tk334_cell_1'


def test_a_group_question_has_a_limit_of_its_own(cell):
    """``--group-cap`` cuts the questions whose subject is a group and no others.

    SABOTAGES, seen red: the option is not used: ``assert set() == {'check, group', 'what can X see, group', ...}``; a group
    is not asked by name: ``assert {'check, grou...X see, group'} == {'check, grou...group, names'}``."""
    rc, recs = cell('set', '--no-throughput', '--group-cap', '0.000001')
    ops = [r for r in recs if r['phase'] == 'op']
    cut = {r['op'].rsplit(', ', 1)[0] for r in ops if 'was cut at' in str(r.get('stopped'))}
    assert cut == {'check, group', 'what can X see, group', 'what can X see, group, names', 'what can X see, group, names of the bitmap'}, (rc, cut)
    assert rc == 0 and not [r for r in recs if r['phase'] == 'assertion_failed']


# -- the runner --------------------------------------------------------------------------- #

CELLS = [dict(name=n, args=['--backend', e, '--world', 'jira', '--opens', '0']) for n, e in (('one', 'set'), ('two', 'bitmap'), ('three', 'graph'))]
SMALL = ['--scale', '0.0002', '--users', '30', '--checks', '40', '--check-rounds', '1', '--lookup-reps', '1', '--reverses', '6', '--write-reps', '2',
         '--wide-reps', '2', '--least', '0.05', '--idle-wait', '0', '--free-floor-mb', '1', '--disk-floor-mb', '1']


class Run:
    """The runner as a process of its own, with its lock and every cell under ``tmp_path``."""

    def __init__(self, tmp_path: Path):
        self.dir = tmp_path
        (tmp_path / 'cells.json').write_text(json.dumps(CELLS))
        (tmp_path / 'tmp').mkdir(exist_ok=True)

    def argv(self, *more, extra=()) -> list:
        dsn = rdbms_dsn()
        return [sys.executable, '-u', '-m', *server_elsewhere.runner_module(dsn), '--out', str(self.dir / 'out.jsonl'), '--dbdir', str(self.dir / 'db'),
                '--cells', str(self.dir / 'cells.json'), '--busy-cores', '1000', '--busy-window', '0.05', '--need-free-mb', '1', '--need-disk-mb', '1', *more,
                '--', *SMALL, *(['--db', 'pg', '--dsn', dsn] if dsn else []), *extra]

    def env(self) -> dict:
        return dict(os.environ, TMPDIR=str(self.dir / 'tmp'), PYTHONPATH=f"{fs.base.ROOT}{os.pathsep}{fs.base.ROOT / 'src'}")

    def go(self, *more, extra=()) -> tuple:
        got = subprocess.run(self.argv(*more, extra=extra), cwd=fs.base.ROOT, env=self.env(), capture_output=True, text=True, timeout=600)
        return got.returncode, got.stdout + got.stderr

    def start(self, *more) -> subprocess.Popen:
        with (self.dir / 'first.log').open('w') as log:
            return subprocess.Popen(self.argv(*more), cwd=fs.base.ROOT, env=self.env(), stdout=log, stderr=subprocess.STDOUT, start_new_session=True)

    def records(self) -> list:
        return fs.read_records(self.dir / 'out.jsonl')

    def until_cell_two_is_at_work(self, child: subprocess.Popen) -> str:
        """Its run id, once the second cell is past its seed and its copy of it: it has a database."""
        until = time.monotonic() + 300
        while time.monotonic() < until:
            assert child.poll() is None, (self.dir / 'first.log').read_text()[-2000:]
            with_start = [r for r in self.records() if r['phase'] == 'start']
            if len(with_start) == 2 and any(r['phase'] == 'idle' and r['run'] == with_start[1]['run'] for r in self.records()):
                return with_start[1]['run']
            time.sleep(0.02)
        raise AssertionError('the second cell did not start')

    def left(self) -> list:
        return sorted(p.name for p in (self.dir / 'db').glob('full-*'))


@pytest.fixture
def run(tmp_path):
    r = Run(tmp_path)
    yield r
    if dsn := rdbms_dsn():
        eng = create_engine(dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool)
        ids = {x['run'] for x in r.records()}
        with eng.connect() as c:
            for (name,) in c.execute(text("select datname from pg_database where datname like 'tk334\\_%'")).all():
                if any(i in name for i in ids):
                    c.execute(text(f'drop database {name} with (force)'))
        eng.dispose()


def _gone(child: subprocess.Popen) -> None:
    """Waits until no process of the runner's group is left."""
    child.wait(timeout=120)
    until = time.monotonic() + 120
    while time.monotonic() < until:
        try:
            os.killpg(child.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    raise AssertionError('processes of the runner are still there')


def _databases(run_id: str) -> list:
    eng = create_engine(rdbms_dsn(), poolclass=NullPool)
    with eng.connect() as c:
        got = [n for n, in c.execute(text('select datname from pg_database')) if run_id in n and n.startswith('tk334_cell_')]
    eng.dispose()
    return got


def _three_whole_columns(run: Run) -> None:
    runs: dict = {}
    for r in run.records():
        runs.setdefault(r['run'], []).append(r)
    last = {recs[0]['engine']: recs for recs in runs.values()}
    assert sorted(last) == ['bitmap', 'graph', 'set'] and all(recs[-1]['phase'] == 'done' and recs[-1]['rc'] == 0 for recs in last.values()), runs
    page = fs.report(run.dir / 'out.jsonl')
    state = next(x for x in page.splitlines() if x.startswith('| state |'))
    assert [x.strip() for x in state.split('|')].count('done') == 3, state


@pytest.mark.parametrize('how', [signal.SIGKILL, signal.SIGTERM])
def test_stopped_in_the_second_cell_of_three_it_goes_on_with_three_whole_columns(run, how):
    """The runner alone is stopped: the cell is told (by the runner, or by the kernel when the runner is killed), ends
    its stages and removes its database. Run again: the first cell is skipped, the second made again, the third made.

    SABOTAGES, seen red: the runner does not set the knobs: ``assert False`` (not all records have them);
    on PostgreSQL the copied database is named only after ``create database`` returns: ``Left
    contains one more item: 'tk334_cell_...'``; a started cell counts as finished: ``assert (0 == 0 and ['finished', ..., 'new'] ==
    ['finished', 'started', 'new'])``; no SIGTERM handler: ``assert (['full-f9sr0d71'] == []``; the kernel is not asked
    to tell the cell, SIGKILL case: ``assert not [{'phase': 'done', ...}]`` (the orphan ran on)."""
    child = run.start()
    second = run.until_cell_two_is_at_work(child)
    child.send_signal(how)
    _gone(child)
    assert child.returncode == (-how if how == signal.SIGKILL else 130), (run.dir / 'first.log').read_text()[-2000:]
    assert run.left() == [] and (not rdbms_dsn() or _databases(second) == [])
    assert not [r for r in run.records() if r['run'] == second and r['phase'] == 'done']
    assert [r['phase'] for r in run.records() if r['run'] == second][-1] == 'interrupted'
    rc, said = run.go('--list')
    assert rc == 1 and [x.split('] ')[1].split()[0] for x in said.splitlines() if x.startswith('[cell ')] == ['finished', 'started', 'new'], said
    rc, said = run.go()
    assert rc == 0 and 'one] skipped' in said and 'two] again' in said and 'three] starts' in said, said
    _three_whole_columns(run)
    rc, said = run.go('--list')
    assert rc == 0, said
    rc, said = run.go()
    assert rc == 0 and said.count('skipped') == 3 and 'starts' not in said, said
    assert all(r['knobs'] == {'ZANZIBAR_MAX_CLOSURE_FANOUT': '0'} for r in run.records() if r['phase'] == 'start')
    assert 'fan-out was OFF' in fs.report(run.dir / 'out.jsonl') and 'IN SOME CELLS' not in fs.report(run.dir / 'out.jsonl')


def test_when_everything_is_killed_the_next_run_removes_what_was_left(run):
    """No process lives to clean up: the next run removes the directory and the database that the started cell made.

    SABOTAGE, seen red: the directory is not removed: ``assert (['full-3eg36f...mebody-elses'] == ['full-somebody-elses']``."""
    child = run.start()
    second = run.until_cell_two_is_at_work(child)
    os.killpg(child.pid, signal.SIGKILL)
    _gone(child)
    assert len(run.left()) == 1
    other = run.dir / 'db' / 'full-somebody-elses'
    other.mkdir()
    rc, said = run.go()
    assert rc == 0 and 'removed what it left' in said, said
    assert run.left() == ['full-somebody-elses'] and (not rdbms_dsn() or _databases(second) == [])
    _three_whole_columns(run)


def test_told_to_keep_it_a_stopped_cell_leaves_its_database(run):
    """SABOTAGES, seen red: ``--keep-db`` does not reach the cell: ``assert ('full-rwzs3pf_' in [])``. On a server elsewhere
    (``tests/server_elsewhere.py``): the cell is not started through the stand-in, the runner keeps its own ``subprocess``,
    or the cell puts no stand-in in: ``AssertionError`` with ``the CPU of the server cannot be read`` in the runner's log."""
    child = run.start('--keep-db')
    second = run.until_cell_two_is_at_work(child)
    child.send_signal(signal.SIGTERM)
    _gone(child)
    kept = next(r['cell_dir'] for r in run.records() if r['phase'] == 'start' and r['run'] == second)
    assert Path(kept).name in run.left() and (not rdbms_dsn() or _databases(second) == [f'tk334_cell_{second}'])


def test_it_refuses_a_busy_machine_and_a_full_disk(run):
    """SABOTAGES, seen red: busy is not looked at, or room is not looked at: the cell runs, ``[cell 1 of 1: one] starts``
    where the refusal was asserted."""
    rc, said = run.go('--busy-cores', '-1', '--busy-wait', '0', '--only', 'one')
    assert rc == 2 and 'the machine is busy' in said and 'cores over' in said and not run.records(), said
    rc, said = run.go('--need-disk-mb', str(10**9), '--only', 'one')
    assert rc == 2 and 'no room' in said and 'MB of disk are free' in said and not run.records(), said
    rc, said = run.go('--need-free-mb', str(10**9), '--only', 'one')
    assert rc == 2 and 'memory are to be had' in said and not run.records(), said


def test_busy_is_the_cores_that_others_use_and_a_cell_that_runs(monkeypatch, tmp_path):
    """Two CPU seconds of others in one second of window are two cores; our own are not counted.

    SABOTAGES, seen red: our own CPU is counted as theirs: ``assert 3.0 == 2.0``; a held lock is not looked at:
    ``AttributeError: 'NoneType' object has no attribute 'startswith'``."""
    clock, machine, own = [0.0], [10.0], [0.0]

    def sleep(s):
        clock[0] += s
        machine[0] += 3.0 * s
        own[0] += 1.0 * s
    monkeypatch.setattr(runner, 'time', types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    monkeypatch.setattr(fs, 'machine_busy', lambda: machine[0])
    monkeypatch.setattr(runner.os, 'times', lambda: (own[0], 0.0, 0.0, 0.0, 0.0))
    monkeypatch.setattr(fs, 'LOCK', tmp_path / 'lock')
    assert runner.others_cores(1.0) == 2.0
    args = types.SimpleNamespace(busy_wait=0, busy_window=1.0, busy_cores=0.5)
    assert '2.00 cores' in runner.busy(args)
    args.busy_cores = 2.5
    assert runner.busy(args) is None
    with fs.LOCK.open('w') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        assert runner.busy(args).startswith('a cell is running')


def test_the_final_run_is_twelve_cells_that_parse():
    """Four sites (the team site among them) by three engines on SQLite; the graph index in the pair-set form.

    SABOTAGE, seen red: a site is left out: ``assert (9 == 12)``."""
    run = types.SimpleNamespace(out=Path('o.jsonl'), dbdir=Path('/tmp/d'), seed_cache=Path('/tmp/d/seeds'), scale=None, again=False, keep_db=False)
    got = [runner.parsed(runner.options(c, run, [])) for c in runner.final_cells()]
    assert len(got) == 12 and {a.db for a in got} == {'sqlite'} and {a.scale for a in got} == {1.0}
    assert {(a.world, a.profile, a.restricted_share if a.world == 'confluence' else None) for a in got} == {
        ('jira', 'open', None), ('jira', 'team', None), ('confluence', 'open', 0.5), ('confluence', 'open', 0.05)}
    assert any(a.backend == 'graph' for a in got) and all(a.no_throughput for a in got)
    assert all(a.slow_s == 2.0 for a in got)


# -- what the independent check found ----------------------------------------------- #

def _op(engine: str, op: str, answer) -> dict:
    return dict(phase='op', op=op, answers={'u1': answer}, engine=engine)


def _rec(engine: str, answer) -> dict:
    """A whole record of one timed read, as ``Stage.ask`` writes it."""
    op = 'what can X see, heavy' if engine == 'set' else 'what can X see, own ids, heavy'
    return dict(engine=engine, db='sqlite', phase='op', at='x', op=op, answers={'u1': answer}, count=1, which='repeat', clean=True, stopped=None, statements_p50=1,
                p50_ms=4321.0, p95_ms=None, p99_ms=None, max_ms=4321.0, mean_ms=4321.0, client_cpu_ms=1.0, server_cpu_ms=None, size_p50=2, size_max=2)


def test_a_wrong_graph_index_does_not_pass_unmarked_beside_two_engines_called_wrong(tmp_path):
    """Two engines agree against the reference: all three are DISPUTED and keep their figures; a column that also differs
    alone stays WRONG.

    SABOTAGES, seen red: no DISPUTED: ``assert ({'bitmap', 'set'} == {'bitmap', 'graph', 'set'}``; the summary replaces the
    figures: ``assert 0 == 3``; the detail table does: ``assert 'DISPUTED: 4,321' in '| | set engine, SQLite |...``; a column
    that differs alone is DISPUTED too: ``assert (False)``, on ``startswith('WRONG')``."""
    said = (('graph', ['x', 1]), ('set', ['y', 2]), ('bitmap', ['y', 2]))
    cells = {(e, 'sqlite'): [_rec(e, a)] for e, a in said}
    bad, _ = fs.compare(cells)
    assert {c[0] for c in bad} == {'graph', 'set', 'bitmap'} and all(x['what can X see'].startswith('DISPUTED') for x in bad.values()), bad
    table = '\n'.join(fs.summary_table(cells, 'sqlite'))
    line = next(x for x in table.splitlines() if x.startswith('| what can X see, heavy'))
    assert line.count('DISPUTED: 4,321') == 3, line
    assert 'DISPUTED: 4,321' in '\n'.join(fs.one_table(cells))
    alone = dict(cells)                             # the set engine differs from both on another question
    alone['set', 'sqlite'] = [dict(_rec('set', ['y', 2]), answers={'u1': ['y', 2], 'u2': ['q', 1]})]
    alone['graph', 'sqlite'] = [dict(_rec('graph', ['x', 1]), answers={'u1': ['x', 1], 'u2': ['z', 1]})]
    bad, _ = fs.compare(alone)
    assert bad['set', 'sqlite']['what can X see'].startswith('WRONG') and bad['bitmap', 'sqlite']['what can X see'].startswith('DISPUTED'), bad


def test_the_place_of_a_stage_is_not_written_before_every_check():
    """Writing a file before a call of 0.06 ms made the set engine's check look slower.

    SABOTAGE, seen red: written every time: ``AssertionError: check`` on ``len(said) < 50``."""
    s = fs.Stage.__new__(fs.Stage)
    said: list = []
    nothing = types.SimpleNamespace(now=dict, since=lambda *a: dict(server_cpu_s=None, seconds=1, clean=True))
    s.__dict__.update(a=types.SimpleNamespace(op_box=60, slow_s=2.0), spec=dict(only_job=None), stmts=types.SimpleNamespace(n=0), meter=nothing, sizes={}, found={},
                      slow=set(), calls=0, wrong=0, at=said.append, emit=lambda *a, **k: None)
    for op in ('check', 'expand'):
        said.clear()
        s.ask(op, list(range(500)), lambda q: True, lambda got: (got, 1), int, 0)
        assert said[0] == f'{op} 0' and (len(said) < 50 if op == 'check' else len(said) == 500), op


def test_a_failed_stage_on_a_full_disk_is_an_error_and_not_a_finished_one(tmp_path):
    """Its exit is the stage's code also when nothing can be written: the supervisor reads it.

    SABOTAGES, seen red: the traceback's ``OSError`` gets out: ``assert 1 == 4``; the streams are left to Python's flush at
    exit: ``assert 120 == 4``; only standard error is looked after: ``assert 120 == 0``."""
    env = dict(os.environ, PYTHONPATH=f"{fs.base.ROOT}{os.pathsep}{fs.base.ROOT / 'src'}")
    env.pop('PYTHONUNBUFFERED', None)       # with it nothing is left for the flush at exit, and the fault cannot show
    with open('/dev/full', 'w') as full:
        got = subprocess.run([sys.executable, '-m', 'benchmarks.full_scale', 'build', str(tmp_path / 'none.json')], cwd=fs.base.ROOT, env=env, stderr=full)
        assert got.returncode == 4
        said = 'from benchmarks import full_scale as fs; print("x"); fs.settle_streams()'
        assert subprocess.run([sys.executable, '-c', said], cwd=fs.base.ROOT, env=env, stdout=full).returncode == 0        # standard output too


def test_the_stand_in_for_subprocess_has_every_name_the_tool_takes_from_it():
    """Where the server is elsewhere ``server_elsewhere.Processes`` is ``subprocess`` to the tool and its runner. A name it
    lacks shows only there, so it is held here, everywhere.

    SABOTAGE, seen red: ``TimeoutExpired`` left out: ``assert ['TimeoutExpired'] == []``."""
    used = {name for module in (fs, runner) for name in re.findall(r'\bsubprocess\.(\w+)', Path(module.__file__).read_text())}
    assert {'Popen', 'TimeoutExpired'} <= used                      # the reading itself finds them
    assert sorted(x for x in used if not hasattr(server_elsewhere.Processes, x)) == []


def test_a_record_cut_short_does_not_stop_the_runner_or_spoil_the_next_one(tmp_path):
    """SABOTAGE, seen red: the next record is written on the broken line: ``assert ['1'] == ['1', '2']``."""
    out = tmp_path / 'o.jsonl'
    out.write_text('{"phase": "start", "run": "1"}\n{"phase": "op", "ru')
    fs.emit(dict(out=str(out), key=dict(run='2')), 'start')
    assert [r['run'] for r in fs.read_records(out)] == ['1', '2']


def test_the_settings_of_the_library_and_of_the_cell_are_in_the_signature(monkeypatch):
    """SABOTAGES, seen red: the scale, an option, the code or the knobs left out: ``assert '28330caf5e9e12a1' !=
    '28330caf5e9e12a1'`` and the like."""
    a = types.SimpleNamespace(world='jira', scale=1.0, options='as before')
    monkeypatch.delenv('ZANZIBAR_MAX_CLOSURE_FANOUT', raising=False)
    was = fs.run_signature(a)
    monkeypatch.setenv('ZANZIBAR_MAX_CLOSURE_FANOUT', '0')
    assert fs.run_signature(a) != was
    monkeypatch.delenv('ZANZIBAR_MAX_CLOSURE_FANOUT')
    assert fs.run_signature(a) == was
    for other in (dict(scale=0.5), dict(options='other')):
        assert fs.run_signature(types.SimpleNamespace(**{**vars(a), **other})) != was, other
    monkeypatch.setattr(fs, 'code_signature', lambda a: 'other code')
    assert fs.run_signature(a) != was


def test_a_runner_that_waits_for_a_quiet_machine_can_be_stopped(tmp_path, monkeypatch):
    """SABOTAGE, seen red: the wait does not look: ``assert (130 == 130 and (...) < 10)``, after the whole wait."""
    monkeypatch.setattr(fs, 'LOCK', tmp_path / 'lock')
    monkeypatch.setattr(runner, 'others_cores', lambda window: time.sleep(0.05) or 4.0)
    threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    t0 = time.monotonic()
    rc = runner.main(['--out', str(tmp_path / 'o.jsonl'), '--dbdir', str(tmp_path / 'db'), '--only', 'jira set', '--busy-wait', '20'])
    assert rc == 130 and time.monotonic() - t0 < 10


@pytest.mark.parametrize('which', ['of the machine', 'of the databases'])
def test_a_second_runner_is_refused_by_either_lock(which, tmp_path, monkeypatch):
    """One lock under TMPDIR, one beside the databases, which another TMPDIR does not move.

    SABOTAGES, seen red: either lock is not taken: ``assert 0 == 2``."""
    monkeypatch.setattr(fs, 'LOCK', tmp_path / 'lock')
    (tmp_path / 'db').mkdir()
    (tmp_path / 'c.json').write_text('[]')
    held = Path(f'{fs.LOCK}-runner') if which == 'of the machine' else tmp_path / 'db' / '.runner.lock'
    argv = ['--out', str(tmp_path / 'o'), '--dbdir', str(tmp_path / 'db'), '--cells', str(tmp_path / 'c.json')]
    assert runner.main(argv) == 0
    with held.open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert runner.main(argv) == 2


@pytest.mark.parametrize('where, kept, goes', [('db/full-mine', False, True), ('db/full-mine', True, False), ('elsewhere/full-mine', False, False),
                                               ('db/mine', False, False), ('db/sub/full-mine', False, False)])
def test_only_what_a_stopped_cell_made_in_its_place_is_removed(where, kept, goes, tmp_path, monkeypatch):
    """SABOTAGES, seen red: any directory a record names is removed, or a ``--keep-db`` database is: ``assert not False is
    False`` (it is gone)."""
    place = tmp_path / where
    place.mkdir(parents=True)
    a = types.SimpleNamespace(dbdir=tmp_path / 'db', seed_cache=None, db='sqlite')
    monkeypatch.setattr(runner, 'runs_of', lambda a: [[dict(phase='start', run='1', cell_dir=str(place), keep_db=kept)]])
    runner.remove_left(a)
    assert (not place.exists()) is goes


@pytest.mark.parametrize('codes, rc', [((0, 0), 0), ((1, 0), 1), ((0, 4), 1), ((3, 0), 3)])
def test_the_runner_says_how_its_cells_ended(codes, rc, tmp_path, monkeypatch):
    """SABOTAGE, seen red: a failed cell is not passed on: ``assert 0 == 1``."""
    left = list(codes)
    monkeypatch.setattr(runner, 'busy', lambda *a: None)
    monkeypatch.setattr(runner, 'room', lambda *a: None)
    monkeypatch.setattr(runner.Runner, 'cell', lambda self, argv: left.pop(0))
    run = types.SimpleNamespace(out=tmp_path / 'o', dbdir=tmp_path / 'db', seed_cache=tmp_path / 's', scale=None, again=False, keep_db=False, list=False)
    assert runner.Runner(run, CELLS[:2], []).go() == rc


@pytest.mark.parametrize('scale, fits', [(1.0, False), (0.5, True)])
def test_the_room_a_cell_needs_goes_with_its_size(scale, fits, tmp_path, monkeypatch):
    """SABOTAGE, seen red: the need is not scaled: ``assert ('7000 MB of memory are to be had, 12000 MB are needed' is None)
    is True``."""
    monkeypatch.setattr(fs.base, 'free_mb', lambda: 7_000.0)
    monkeypatch.setattr(runner.shutil, 'disk_usage', lambda p: types.SimpleNamespace(free=10**12))
    a = types.SimpleNamespace(backend='set', scale=scale, dbdir=tmp_path)
    run = types.SimpleNamespace(need_free_mb=None, need_disk_mb=None)
    assert (runner.room(a, run) is None) is fits


def test_a_write_that_is_not_in_the_database_is_said():
    """SABOTAGE, seen red: the database is not asked: ``assert [] == ["add ('a',)"]``."""
    stage = types.SimpleNamespace(stored=lambda raw: False)

    class Eng:
        def connect(self):
            return contextlib.nullcontext(types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(scalar_one=lambda: 1)))
    stage.eng = Eng()
    e = types.SimpleNamespace(session=types.SimpleNamespace(in_transaction=lambda: False), behind=lambda t: None)
    assert fs.Stage.missing(stage, e, [('add', ('a',))], [5], 4) == ["add ('a',)"]


@pytest.mark.parametrize('restores', [True, False])
def test_a_removal_that_does_not_restore_the_answers_is_said(restores):
    """SABOTAGE, seen red: the answers after the removal are not held against those before: ``assert [] == ['answers
    differ after a write that was taken back']``."""
    written: list = []
    said: list = []

    def write(op, raw):
        written.append(op)
        return len(written)
    e = types.SimpleNamespace(check=lambda *q: bool(written) and (written[-1] == 'add' or not restores), write=write, pairs=lambda *a: None,
                              session=types.SimpleNamespace(rollback=lambda: None))
    meter = types.SimpleNamespace(now=lambda: None, wal=lambda: None, snapshot=lambda: None, share=lambda *a: None,
                                  since=lambda _: dict(server_cpu_s=None, clean=True, load=0, others_cores=0))
    stage = types.SimpleNamespace(a=types.SimpleNamespace(slow_s=100.0, op_box=100.0), side=fs.SetSide, meter=meter, stmts=types.SimpleNamespace(n=0), at=lambda what: None,
                                  first_write=False, unmeasurable=None, missing=lambda *a: [], stored=lambda raw: False, emit=lambda *a, **kw: None,
                                  expect=lambda ok, what, **_: ok or said.append(what))
    plan = dict(kind='one', wide=False, target='x', reps=[dict(ops=[('add', ('r',))], probes=[('q',)])])
    fs.Stage.write(stage, e, plan, 0)
    assert said == ([] if restores else ['answers differ after a write that was taken back'])


def _group_stage(tmp_path, sees, may):
    """``group_reads`` over a stand-in: ``sees(obj, relation)`` the numbers a lookup gives, ``may(q)`` what check says."""
    recs: list = []
    asked: list = []

    class Answer(_Got):
        def __init__(self, ids):
            self.ids = ids

        def bitmap(self):
            return self.ids

    def can_see(name, obj, ids=None, of=('...', 'user'), relation='can_view'):
        asked.append((name, obj, of, relation))
        return Answer({fs.OWN + i for i in sees(obj, relation)})

    def names(name, obj, of=('...', 'user'), relation='can_view'):
        got = _Got()
        got.keys = frozenset((obj, f'x{i}', relation) for i in sees(obj, relation))
        return got
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)), None)
    groups = dict(type='project', relation='role_developers', count=4, checks=[('heavy', ('member', 'group', 'g1', 'role_developers', 'project', 'P0'))],
                  lookups=[('heavy', 'g1')], can_view='g1')
    fs.Stage.group_reads(stage, t334._engine(check=may, can_see=can_see, names=names, bitmap_names=names), stage.a, groups, None, __import__('random').Random(1), 4, lambda: None)
    return asked, {r['where'] for r in recs if r['phase'] == 'assertion_failed'}, recs


def test_a_group_is_asked_as_a_group_and_its_answers_are_held_against_check(tmp_path):
    """On the relation of ``GROUP_ASKS`` with its own objects, and once on ``can_view``, which has to be empty.

    SABOTAGES, seen red: the group is asked as a person: ``('g1', 'project', ('...', 'user'), ...)`` in the calls; no
    referee: ``assert set() == {'check and "...oup disagree'}``; a full ``can_view`` answer is let by: ``assert set() ==
    {'a group see...always empty'}``."""
    sees = lambda obj, relation: {1} if relation == 'role_developers' else set()     # noqa: E731
    may = lambda *q: q[3] == 'role_developers' and q[5] == 'P1'                      # noqa: E731
    asked, wrong, recs = _group_stage(tmp_path, sees, may)
    assert sorted(set(asked)) == [('g1', 'project', ('member', 'group'), 'role_developers'), ('g1', 'ticket', ('member', 'group'), 'can_view')] and not wrong, (asked, wrong)
    assert {r['op'] for r in recs if r['phase'] == 'op'} == {'check, group, heavy', 'what can X see, group, heavy', 'what can X see, group, names, heavy', 'what can X see, group, names of the bitmap, heavy',
                                                            'what can X see, group, can_view'}
    _, wrong, _ = _group_stage(tmp_path, sees, lambda *q: False)
    assert wrong == {'check and "what can X see" of a group disagree'}
    _, wrong, _ = _group_stage(tmp_path, lambda obj, relation: {1}, lambda *q: q[5].endswith('1'))
    assert wrong == {'a group sees something through can_view, which the report calls always empty'}


def test_the_report_flags_an_empty_group_row_and_says_the_naming(tmp_path):
    """SABOTAGES, seen red: no flag: ``assert (0 == 2)``; the naming is not said: ``assert ('names 4.5 ms' in ...``."""
    base = dict(phase='op', engine='set', db='sqlite', count=1, p50_ms=5.0, p95_ms=None, p99_ms=None, max_ms=5.0, mean_ms=5.0, first_p50_ms=5.0, first_max_ms=5.0,
                which='repeat', stopped=None, statements_p50=1, client_cpu_ms=1.0, server_cpu_ms=None, answers={}, refusals={}, slow=False, clean=True, load=0)
    page = _written(tmp_path / 'r', dict(base, op='what can X see, group, heavy', size_p50=0, size_max=0, naming_p50_ms=0.0),
                    dict(base, op='what can X see, heavy', size_p50=9, size_max=9, naming_p50_ms=4.5),
                    dict(base, op='what can X see, group, can_view', size_p50=0, size_max=0, naming_p50_ms=0.0))
    summary, detail = page.split('## Detail')
    for part in (summary, detail):
        rows = {x.split('|')[1].strip(): x for x in part.splitlines() if x.startswith('| ')}
        empty = [k for k, x in rows.items() if 'ALL ANSWERS EMPTY' in x]
        assert len(empty) == 2 and all('group' in k for k in empty), (empty, rows)
    assert 'names 4.5 ms' in summary and "of it 4.5 ms the benchmark's naming" in detail
    assert 'can_view (always empty on this site)' in summary


# -- a write that is cut, or whose tuple is already there ----------------------------- #

def _writes_stage(recs: list, write, stored=lambda raw: False, call_cap=0.2, **more):
    """A ``Stage`` for ``write`` over a stand-in engine; ``(stage, engine, plan, what was rolled back or reopened, failed checks)``."""
    said: list = []
    did: list = []
    e = types.SimpleNamespace(check=lambda *q: False, write=write, pairs=lambda *a: None, reopen=lambda: did.append('reopen'),
                              session=types.SimpleNamespace(rollback=lambda: did.append('rollback'), in_transaction=lambda: False),
                              store=types.SimpleNamespace(watermark=lambda: 0))
    meter = types.SimpleNamespace(now=lambda: None, wal=lambda: None, snapshot=lambda: None, share=lambda *a: None,
                                  since=lambda _: dict(server_cpu_s=None, clean=True, load=0, others_cores=0))
    stage = types.SimpleNamespace(a=types.SimpleNamespace(slow_s=100.0, op_box=100.0, call_cap=call_cap, wide_again_s=600.0), side=fs.SetSide, meter=meter, stmts=types.SimpleNamespace(n=0),
                                  at=lambda what: None, first_write=False, arm=lambda: None, unmeasurable=None, missing=lambda *a: [], stored=stored,
                                  emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)), expect=lambda ok, what, **_: ok or said.append(what), **more)
    for name in ('unmade', 'memory_write'):
        setattr(stage, name, types.MethodType(getattr(fs.Stage, name), stage))
    stage.write_info = fs.Stage.write_info
    plan = dict(kind='wide', wide=True, target='x', reps=[dict(ops=[('add', ('r',))], probes=[('q',)])])
    return stage, e, plan, did, said


def test_an_insert_over_the_call_cap_is_cut_and_is_no_refusal():
    """``--call-cap`` bounds an insert of the writes stage: it is cut, the engine opened again, and the record says cut.

    SABOTAGES, seen red: no limit round the insert: ``assert ((20205.376550824 - 20195.373458494) < 3)``; the engine is not
    opened again: ``... and 'reopen' in ['rollback'])``; a cut counted as a refusal: ``... and True is False)``."""
    recs: list = []
    stage, e, plan, did, said = _writes_stage(recs, lambda op, raw: time.sleep(5))
    t0 = time.monotonic()
    fs.Stage.write(stage, e, plan, 0)
    assert time.monotonic() - t0 < 3 and 'reopen' in did and not said
    insert = next(r for r in recs if r['phase'] == 'op' and r['op'] == 'insert: wide')
    assert insert['stopped'] == 'cut at 0.2 s and rolled back' and insert['refused'] is False and insert['cut'] is True


def test_an_insert_timed_before_a_removal_that_never_ended_is_in_the_report(tmp_path):
    """The insert's figures are written before the removal starts, and the report uses them when nothing else came.

    SABOTAGES, seen red: nothing written before the removal: ``StopIteration``; the report does not use it:
    ``assert 'its removal did not end' in 'How to read it. ...``."""
    recs: list = []

    def write(op, raw):
        if op == 'remove':
            raise KeyboardInterrupt            # as a kill: nothing of the stage runs after it
        return 1
    stage, e, plan, _, _ = _writes_stage(recs, write, call_cap=None)
    with pytest.raises(KeyboardInterrupt):
        fs.Stage.write(stage, e, plan, 0)
    kept = next(r for r in recs if r['phase'] == 'so_far')
    assert kept['op'] == 'insert: wide' and kept['count'] == 1 and kept['p50_ms'] is not None and not any(r['phase'] == 'op' for r in recs)
    page = _written(tmp_path / 'r', *(dict(r, engine='set', db='sqlite') for r in recs))
    assert 'its removal did not end' in page
    whole = dict(kept, phase='op', stopped=None)            # the removal ended: the whole record stands alone
    assert fs.with_kept_inserts([kept, whole]) == [kept, whole]


def test_the_memory_stage_does_not_run_a_write_that_the_writes_stage_cut_or_was_stopped_in(tmp_path):
    """Neither its insert nor its removal, and the record says why; the other kinds run, and the warm-up is one of them.

    SABOTAGES, seen red: every kind kept in the jobs: ``assert (['insert: cut...delete: fine'] == ['insert: fin...delete: fine']``;
    a kind the stage was killed in is not looked for: ``assert (['insert: kil...delete: fine'] == ...``; warmed with the
    first plan: ``... and ['cut kind'] == ['fine']``."""
    plans = [dict(kind=k, wide=False, reps=[dict(ops=[('add', (k,))])]) for k in ('cut kind', 'killed kind', 'fine')]
    out = tmp_path / 'o.jsonl'
    for rec in (dict(phase='op', op='insert: cut kind', kind='cut kind', cut=True, stopped='cut at 1 s and rolled back'),
                dict(phase='stopped', stage='writes', why='time (limit 3 s)', where='killed kind delete 0')):
        fs.emit(dict(out=str(out), key=dict(run='r')), **rec)
    ran: list = []
    warmed: list = []
    recs: list = []
    conn = types.SimpleNamespace(dispose=lambda: None)
    stage = types.SimpleNamespace(
        spec=dict(out=str(out), key=dict(run='r'), job=str(tmp_path / 'job')), side=fs.GraphSide, connect=lambda: conn, questions=lambda: dict(checks=[], lookups=[], reverses=[], writes=plans),
        answered=dict, put_back=lambda e, plans: None, opened=lambda s: None, at=lambda what: None, meter=types.SimpleNamespace(close=lambda: None), warm=lambda e, plan: warmed.append(plan['kind']),
        forked=lambda work, name: ran.append(name), emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)), write_info=fs.Stage.write_info)
    stage.unmade = types.MethodType(fs.Stage.unmade, stage)
    fs.Stage.memory(stage)
    assert [x.removeprefix('memory, ') for x in ran] == ['insert: fine', 'delete: fine'] and warmed == ['fine']
    why = {r['op']: r['why_not'] for r in recs if r['phase'] == 'mem'}
    assert set(why) == {f'{h}: {k} kind' for k in ('cut', 'killed') for h in ('insert', 'delete')}
    assert 'cut at 1 s' in why['delete: cut kind'] and 'time (limit 3 s) at "killed kind delete 0"' in why['insert: killed kind']


@pytest.mark.parametrize('half, there', [('insert', True), ('delete', False)])
def test_a_write_that_would_change_nothing_is_not_measured(half, there):
    """The tuple is already there before the insert, or already gone before the removal: no figure, and the reason.

    SABOTAGE, seen red: measured whatever is stored: ``Failed: measured``."""
    recs: list = []

    def write(op, raw):                 # the redo of the insert before a removal: it returns and leaves nothing
        return 1
    stage, e, plan, _, _ = _writes_stage(recs, write, stored=lambda raw: there, peak=lambda *a, **k: pytest.fail('measured'))
    stage.memory_write(e, plan, half, None, None)
    said = recs[-1]
    assert said['phase'] == 'mem' and said['ms'] is None and said['why_not'].startswith(f"nothing to write: the tuple is already {'there' if there else 'gone'}"), said


def test_the_redo_of_the_insert_in_the_memory_stage_obeys_the_call_cap():
    """SABOTAGE, seen red: no limit round it: ``assert ((20266.342209142 - 20261.342049694) < 3)``."""
    recs: list = []
    stage, e, plan, did, said = _writes_stage(recs, lambda op, raw: time.sleep(5), peak=lambda *a, **k: pytest.fail('measured'))
    t0 = time.monotonic()
    stage.memory_write(e, plan, 'delete', None, None)
    assert time.monotonic() - t0 < 3 and 'reopen' in did and not said
    assert recs[-1]['why_not'] == 'the insert was cut at 0.2 s', recs


@pytest.mark.parametrize('case, why', [('cut', "the writer's write is not run again"), ('there', 'nothing to write'), ('clean', None)])
def test_the_writer_of_the_throughput_runs_only_a_write_that_can_be_made(case, why, tmp_path, monkeypatch):
    """SABOTAGES, seen red: no look at the writes stage: ``AssertionError: None`` / ``assert None`` in ``cut``; no look at
    the store: the same in ``there``."""
    plans = [dict(kind='k', reps=[dict(ops=[('add', ['r'])])])]
    (tmp_path / 'q').write_text(json.dumps(dict(writes=plans)))
    out = tmp_path / 'o.jsonl'
    if case == 'cut':
        fs.emit(dict(out=str(out), key=dict(run='r')), 'op', op='insert: k', kind='k', cut=True, stopped='cut at 1 s and rolled back')
    monkeypatch.setattr(fs, 'stored_in', lambda eng, raw: case == 'there')
    cell_ = types.SimpleNamespace(spec=dict(questions=str(tmp_path / 'q'), out=str(out)), key=dict(run='r'),
                                  target=types.SimpleNamespace(engine=lambda: types.SimpleNamespace(dispose=lambda: None)))
    got = fs.Cell.writer_idle(cell_)
    assert got is None if why is None else got and got.startswith(why), got


def test_a_torn_line_is_said_once(tmp_path, capsys):
    """SABOTAGE, seen red: said at every reading: ``assert 3 == 1``."""
    out = tmp_path / 'o.jsonl'
    out.write_text('{"phase": "start", "run": "1"}\n{"phase": "op", "ru')
    for _ in range(3):
        assert len(fs.read_records(out)) == 1
    assert capsys.readouterr().err.count('a broken line') == 1


# -- "what can X see" by name --------------------------------------------------------- #

def test_each_side_asks_what_can_x_see_by_name_with_the_public_call():
    """``Store.lookup`` / ``BitmapStore.lookup`` with both filters, then ``result_keys`` and ``excluded_keys``; the set
    engine's ``lookup`` has no filter, so the one type and relation are kept from it.

    SABOTAGES, seen red: the filters not passed: ``assert (('...', 'use...), None, None) == (('...', 'use...'doc', 'view')``;
    the set engine's answer not filtered: ``assert (frozenset({('...', 'member')}) == {('doc', 'd', 'view')}``."""
    asked: list = []
    res = types.SimpleNamespace(markers={('doc', 'view', 'any')})

    def lookup(*q, object_type=None, relation=None):
        asked.append((q, object_type, relation))
        return res
    store = types.SimpleNamespace(lookup=lookup, result_keys=lambda r: {('doc', 'd', 'view')}, excluded_keys=lambda r: {('doc', 'e', 'view')})
    for side in (fs.GraphSide, fs.BitmapSide):
        e = side.__new__(side)
        e.store, e.session = store, types.SimpleNamespace(rollback=lambda: None)
        got = e.names('u1', 'doc', relation='view')
        assert asked.pop() == (('...', 'user', 'u1'), 'doc', 'view')
        assert got.keys == {('doc', 'd', 'view')} and got.excluded_keys == {('doc', 'e', 'view')}
    engine = types.SimpleNamespace(lookup=lambda *q: types.SimpleNamespace(markers={('doc', 'view'), ('group', 'member')}),
                                   result_keys=lambda r: {('doc', 'd', 'view'), ('group', 'g', 'member')}, excluded_keys=lambda r: {('doc', 'e', 'view'), ('x', 'y', 'z')})
    e = fs.SetSide.__new__(fs.SetSide)
    e.store = types.SimpleNamespace(engine=engine)
    got = e.names('u1', 'doc', relation='view')
    assert got.keys == {('doc', 'd', 'view')} and got.excluded_keys == {('doc', 'e', 'view')} and got.markers == {('doc', 'view')}


@pytest.mark.parametrize('covers_all, n, differs', [(False, 2, False), (False, 3, True), (True, 3, False)])
def test_the_answer_by_name_is_as_long_as_the_bitmap(covers_all, n, differs):
    """SABOTAGE, seen red: nothing compared: ``assert [] == ['the call by...ffer in size']``."""
    said: list = []
    got = types.SimpleNamespace(covers_all=covers_all, bitmap=lambda: {1, 2}, excluded_bitmap=set)
    stage = types.SimpleNamespace(sizes={'what can X see, names': {'u1': n}}, expect=lambda ok, what, **_: ok or said.append(what))
    fs.Stage.same_sizes(stage, 'what can X see, names', {'u1': got})
    assert said == (['the call by name and the bitmap call differ in size'] if differs else [])


# -- a cell that is told to stop ------------------------------------------------------ #

def _stop_after_the_acquire(method) -> tuple:
    """A trace that sends SIGTERM to this process at the line of ``method`` of ``Popen`` that follows its acquire of the wait
    lock, where the lock is held and nothing yet releases it; ``(trace, what it did)``."""
    lines, first = inspect.getsourcelines(method)
    at = first + next(n for n, x in enumerate(lines) if x.strip() == 'try:')
    sent: list = []

    def local(frame, event, arg):
        if event == 'line' and frame.f_lineno == at and not sent:
            sent.append(at)
            signal.raise_signal(signal.SIGTERM)
        return local
    return (lambda frame, event, arg: local if frame.f_code is method.__code__ else None), sent


def _cut_in_popen(method, call) -> None:
    """``call`` under ``stoppable``, stopped at the worst line of ``method``. A clean-up that waits for the lock the stop left
    held is ended by ``fs.limit``, and the test fails on ``Cut`` and not on a hang."""
    trace, sent = _stop_after_the_acquire(method)
    was = sys.gettrace()
    with fs.stoppable(), fs.limit(20):
        sys.settrace(trace)
        try:
            with pytest.raises(fs.Interrupted):
                call()
        finally:
            sys.settrace(was)
    assert sent, 'the stop was never sent: this test no longer finds the place'


@pytest.mark.parametrize('method', [subprocess.Popen._internal_poll, subprocess.Popen._wait], ids=['poll', 'wait'])
def test_a_stop_inside_popens_wait_lock_does_not_hang_the_clean_up_of_a_stage(method, tmp_path, monkeypatch):
    """A stop raised while ``subprocess`` holds the lock it waits for a child under: the clean-up of the stage still ends the
    child and returns. Seen as a cell alive 13 hours, its child a zombie.

    SABOTAGE, seen red: ``popen`` leaves the lock as ``subprocess`` made it: ``benchmarks.full_scale.Cut``, raised over the
    ``Interrupted``, both."""
    children: list = []

    def spawn(stage, **more):
        children.append(fs.popen([sys.executable, '-c', 'import time; time.sleep(60)']))
        return children[-1]

    def breach(pids, deadline):
        if method is subprocess.Popen._wait:        # the other wait: with a time limit, as ``Cell.drop``'s
            children[-1].wait(timeout=30)
    cell_ = types.SimpleNamespace(spec=dict(progress=str(tmp_path / 'progress')), spawn=spawn, breach=breach, a=types.SimpleNamespace(rss_cap_mb=1e9))
    try:
        _cut_in_popen(method, lambda: fs.Cell.run_stage(cell_, 'reads', 100.0))
        assert children[0].returncode == -signal.SIGKILL
    finally:
        for child in children:
            with contextlib.suppress(ProcessLookupError):
                os.kill(child.pid, signal.SIGKILL)


def test_every_process_of_the_tool_is_started_through_popen():
    """``popen`` gives the lock that a stop cannot leave held against its own thread; ``subprocess.run`` and the like make a
    ``Popen`` of their own.

    SABOTAGE, seen red: the stages started with ``subprocess.Popen``: ``assert ['Popen', 'Popen'] == ['Popen']``."""
    source = Path(fs.__file__).read_text()
    assert re.findall(r'\bsubprocess\.(Popen|run|call|check_call|check_output)\(', source) == ['Popen']


def test_a_stop_during_the_clean_up_of_a_cell_is_not_heeded():
    """SABOTAGE, seen red: heeded: ``benchmarks.full_scale.Interrupted: stopped by SIGTERM``."""
    done: list = []

    def clean_up():
        signal.raise_signal(signal.SIGTERM)
        done.append(True)
    cell_ = types.SimpleNamespace(boot=types.SimpleNamespace(dispose=lambda: None), a=types.SimpleNamespace(keep_db=False), clean_up=clean_up)
    with fs.stoppable():
        fs.Cell.finish(cell_)
        assert signal.getsignal(signal.SIGTERM) not in (signal.SIG_IGN, signal.SIG_DFL), 'the stop is not heeded afterwards either'
    assert done


@pytest.mark.parametrize('kept', [False, True], ids=['removed', 'keep-db'])
def test_the_runner_kills_a_stopped_cell_that_does_not_end_and_removes_what_it_left(kept, tmp_path, monkeypatch, capsys):
    """A cell that hangs, and ignores SIGTERM, is killed after ``--stop-wait``; its directory and copy of the seed are
    removed for it, unless it was told to keep them. It said ``done``: it hung while it cleaned up.

    SABOTAGES, seen red: never killed: ``AssertionError`` with ``ended: exit 0 after 60 s`` in what the runner said; what it
    left not removed, or its ``done`` looked at: ``assert True is False`` on the directory, ``removed``; ``--keep-db`` not looked
    at: ``removed what it left: .../full-hung`` in the ``keep-db`` case."""
    monkeypatch.setattr(fs, 'LOCK', tmp_path / 'lock')
    ready, out = tmp_path / 'ready', tmp_path / 'o.jsonl'
    codes: list = []

    def command(self, argv):
        a = runner.parsed(argv)
        where = Path(a.dbdir) / 'full-hung'
        where.mkdir()
        key = dict(out=a.out, key=dict(run='hung'))
        fs.emit(key, 'start', sig=fs.run_signature(a), cell_dir=str(where), keep_db=kept)
        fs.emit(key, 'done', rc=0)
        code = f'import signal, time, pathlib; signal.signal(signal.SIGTERM, signal.SIG_IGN); pathlib.Path({str(ready)!r}).touch(); time.sleep(60)'
        return [sys.executable, '-c', code]
    whole = runner.Runner.cell

    def cell_(self, argv):
        codes.append(whole(self, argv))
        return codes[-1]
    monkeypatch.setattr(runner.Runner, 'command', command)
    monkeypatch.setattr(runner.Runner, 'cell', cell_)

    def stop_it():
        until = time.monotonic() + 30
        while not ready.exists() and time.monotonic() < until:
            time.sleep(0.02)
        if ready.exists():          # or the runner has ended, and nothing of it would catch the signal
            os.kill(os.getpid(), signal.SIGTERM)
    thread = threading.Thread(target=stop_it)
    thread.start()
    t0 = time.monotonic()
    rc = runner.main(['--out', str(out), '--dbdir', str(tmp_path / 'db'), '--only', 'jira set', '--busy-cores', '1000', '--busy-window', '0.05',
                      '--need-free-mb', '1', '--need-disk-mb', '1', '--again', '--stop-wait', '1', *(['--keep-db'] if kept else [])])
    thread.join()
    said = capsys.readouterr().out
    assert rc == 130 and -9 in codes and time.monotonic() - t0 < 40 and 'did not end within 1 s of SIGTERM: killed' in said, said
    assert (tmp_path / 'db' / 'full-hung').exists() is kept, said


@pytest.mark.parametrize('code, gone', [(-9, True), (0, False)])
def test_what_a_cell_that_a_signal_ended_left_is_removed_at_once(code, gone, tmp_path, monkeypatch):
    """TK-334: a cell that a signal ended (the kernel, out of memory) left its database for the cells after it to
    make room around. SABOTAGE, seen red: only a cell the runner killed is cleaned after: ``assert [] == [True]``."""
    removed: list = []
    monkeypatch.setattr(runner, 'busy', lambda *a: None)
    monkeypatch.setattr(runner, 'room', lambda *a: None)
    monkeypatch.setattr(runner.Runner, 'cell', lambda self, argv: code)
    monkeypatch.setattr(runner, 'remove_left', lambda a, ended_too=False: removed.append(ended_too) or [])
    run = types.SimpleNamespace(out=tmp_path / 'o', dbdir=tmp_path / 'db', seed_cache=tmp_path / 's', scale=None, again=False, keep_db=False, list=False)
    runner.Runner(run, CELLS[:1], []).go()
    assert removed == ([True] if gone else [])


def test_the_list_of_cells_that_ended_with_a_failed_check_is_not_all_done(tmp_path, monkeypatch):
    """TK-334. SABOTAGE, seen red: ``--list`` returns 0 whatever it lists: ``assert 0 == 1``."""
    run = types.SimpleNamespace(out=tmp_path / 'o', dbdir=tmp_path / 'db', seed_cache=tmp_path / 's', scale=None, again=False, keep_db=False, list=True)
    for why, rc in (('already finished', 0), ('run 1 ended with a failed check', 1)):
        monkeypatch.setattr(runner, 'status', lambda a, why=why: ('finished', why))
        assert runner.Runner(run, CELLS[:2], []).go() == rc


def test_a_record_file_that_is_not_there_is_neither_a_wrong_answer_nor_a_good_report(tmp_path, monkeypatch, capsys):
    """TK-334. SABOTAGES, seen red: the referee reads on (``FileNotFoundError``); the report prints an empty page
    (``DID NOT RAISE SystemExit``)."""
    from benchmarks import oracle_referee
    assert oracle_referee.main([str(tmp_path / 'none.jsonl')]) == 2
    monkeypatch.setattr(sys, 'argv', ['bench', '--mode', 'report-full', '--out', str(tmp_path / 'none.jsonl')])
    with pytest.raises(SystemExit) as stop:
        fs.base.main()
    assert stop.value.code == 2 and 'there is no record file' in capsys.readouterr().err


@pytest.mark.parametrize('mb, pages', [(None, -2000), (64, -65536)])
def test_the_page_cache_option_reaches_every_connection_of_a_cell(mb, pages, tmp_path):
    """TK-334. SABOTAGE, seen red: the pragma is not sent: ``assert -2000 == -65536``."""
    a = runner.parsed(['--mode', 'full', '--out', str(tmp_path / 'r'), *([] if mb is None else ['--sqlite-cache-mb', str(mb)])])
    target = fs.base.make_target(a, tmp_path)
    target.path = tmp_path / 'x.sqlite'
    with target.engine().connect() as c:
        assert c.execute(text('pragma cache_size')).scalar_one() == pages
    said = fs.cache_text([dict(options=vars(a))])
    assert said == '' if mb is None else '64 MB' in said


def test_a_stage_of_a_cell_runs_with_the_page_cache_that_was_asked(run):
    """TK-334: the build stage's own connection says which cache it had. SABOTAGE, seen red: ``Stage`` does not hand
    ``--sqlite-cache-mb`` to its target: ``assert [-2000] == [-65536]``."""
    rc, said = run.go('--only', 'one', extra=['--db', 'sqlite', '--sqlite-cache-mb', '64'])
    assert rc == 0, said
    assert [r['settings']['cache_size'] for r in run.records() if r['phase'] == 'build'] == [-65536]


def test_the_summary_says_that_a_wide_writes_memory_is_of_its_timed_call():
    """TK-334. SABOTAGE, seen red: the summary names the call only: ``assert 'taken from the timed call' in``
    ``'... 100 + 5 (insert)'``."""
    rec = dict(phase='mem', op='insert: a big group gets a project', kind='a big group gets a project', tuples=1, first=False,
               call='insert', why_not=None, cut=None, base_mb=100.0, extra_mb=5.0, size=None, server=None, from_timed_call=True)
    row = next(x for x in fs.summary_table({('graph', 'sqlite'): [rec]}, 'sqlite') if x.startswith('| add ONE tuple, expensive'))
    assert '100 + 5 (insert, taken from the timed call)' in row
