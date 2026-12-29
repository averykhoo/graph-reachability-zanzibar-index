"""TK-402: a write of the full-size benchmark that is cut leaves one store alive at the next open, its record is written
before that open, a wide write has a limit of its own, and the memory stage takes a long one from its timed call.

The stand-in cells are tiny, SQLite files; the whole cell at the end runs on PostgreSQL too. No time in here is evidence.

SABOTAGES: each test says its own.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import types
import weakref
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from benchmarks import full_scale as fs
from benchmarks import full_scale_run as runner
from benchmarks import oracle_referee
from tests import test_tk334_full_scale as t334
from tests.test_tk363_full_scale_run import _writes_stage

pytestmark = pytest.mark.filterwarnings('ignore::zanzibar.UnprovenExtensionWarning')

cell = t334.cell                                    # the fixture of TK-334's cells
ROOT = Path(__file__).resolve().parents[1]
WIDE = 'a big group gets a project'


# -- never two stores alive ------------------------------------------------------------ #

def _real_stage(tmp_path: Path, side, monkeypatch):
    """``(stage, engine, a tuple not stored, live, cut)`` over a real store of one engine. ``cut()``: the next write runs
    into its limit inside the store's own frame. ``live``: the stores alive; ``open`` asserts there is none."""
    fs.load_models()
    eng = create_engine(f'sqlite:///{tmp_path / "db.sqlite"}')
    w = gen.make_world('jira', 0.0002, seed=1, n_users=30)
    base.seed(eng, fs.STORE, gen.schema_text('jira'), gen.generate(w))
    with Session(eng) as s:
        side.build(s)
    live, opens, armed = weakref.WeakSet(), [], []
    real_open = side.open

    def opening(self):
        assert not list(live), f'{len(live)} store(s) still alive at an open'
        if opens:                           # an open after a cut: nothing of the old connection is left
            pool = self.session.get_bind().pool
            held = pool.checkedin() + pool.checkedout()
            assert not self.session.in_transaction() and not held, f'{held} connection(s) kept at an open'
        got = real_open(self)
        live.add(got)
        opens.append(1)
        return got
    monkeypatch.setattr(side, 'open', opening)
    session = Session(eng)
    e = side(session)
    name = 'add' if side is fs.SetSide else 'add_tuple'
    real_add = getattr(type(e.store), name)

    def add(self, *raw):                    # the traceback of a Cut keeps ``self``
        if armed:
            armed.pop()
            raise fs.Cut
        return real_add(self, *raw)
    monkeypatch.setattr(type(e.store), name, add)
    recs: list = []
    stage = types.SimpleNamespace(
        a=types.SimpleNamespace(call_cap=60.0, wide_call_cap=None, wide_again_s=600.0, slow_s=100.0, op_box=100.0), side=side, eng=eng, session=session,
        meter=types.SimpleNamespace(now=lambda: None, wal=lambda: None, snapshot=lambda: None, share=lambda *_: None, mine=set(),
                                    since=lambda _: dict(server_cpu_s=None, clean=True, load=0, others_cores=0)),
        stmts=types.SimpleNamespace(n=0), at=lambda what: None, first_write=False, unmeasurable=None, high=0.0, sampler=None,
        target=types.SimpleNamespace(kind='sqlite'), spec=dict(pending=str(tmp_path / 'pending')), recs=recs,
        emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)), expect=lambda ok, what, **_: ok or recs.append(dict(phase='assertion_failed', where=what)))
    for method in ('write', 'put_back', 'warm', 'memory_write', 'peak', 'unmade', 'outside_clock', 'stored', 'missing', 'arm', 'armed'):
        setattr(stage, method, types.MethodType(getattr(fs.Stage, method), stage))
    stage.write_info = fs.Stage.write_info
    return stage, e, ('...', 'user', 'u1', 'member', 'group', 'tk402'), live, lambda: armed.append(1), opens


@pytest.mark.parametrize('engine', fs.ENGINES)
def test_a_cut_write_never_leaves_two_stores_alive(engine, tmp_path, monkeypatch):
    """Every place that opens again after a cut, on a real store: the writes stage's insert, the taking back and the
    first write of the memory stage, and both cuts of a write of the memory stage.

    SABOTAGES (2026-12-29), each seen red in every engine (``3 failed``): ``Engine.reopen`` keeps ``self.store``:
    ``AssertionError: 1 store(s) still alive at an open``; it does not dispose the engine: ``1 connection(s) kept at an
    open``; ``warm``, or the writes stage, opens again inside its ``except``: ``1 store(s) still alive at an open``."""
    stage, e, raw, live, cut, opens = _real_stage(tmp_path, fs.SIDES[engine], monkeypatch)
    plan = dict(kind='k', wide=False, target='x', reps=[dict(ops=[('add', raw)], probes=[('...', 'user', 'u1', 'member', 'group', 'tk402')])])

    def opened_once(what):
        assert len(opens) == 1 + what and len(live) == 1, (what, len(opens), len(live))

    cut()
    stage.write(e, plan, 0)
    opened_once(1)                                                  # the writes stage
    assert next(r for r in stage.recs if r.get('op') == 'insert: k')['cut'] is True
    cut()
    stage.warm(e, plan)
    opened_once(2)
    cut()                                                           # taking back a removal adds: cut there
    stage.put_back(e, [dict(plan, reps=[dict(ops=[('remove', raw)])])])
    opened_once(3)
    cut()
    stage.memory_write(e, plan, 'delete', None, None)               # the insert it makes first is cut
    opened_once(4)
    cut()
    stage.memory_write(e, plan, 'insert', None, None)               # the measured call is cut
    opened_once(5)
    e.session.close()
    stage.eng.dispose()


# -- the cut's record is written before the open ------------------------------------------ #

KILLED = """
import os, signal, sys, time
from pathlib import Path
from benchmarks import full_scale as fs
from tests.test_tk363_full_scale_run import _writes_stage

out, progress = sys.argv[1:]
stage, e, plan, _, _ = _writes_stage([], lambda op, raw: time.sleep(30))
stage.emit = lambda phase, **kw: fs.emit(dict(out=out, key=dict(run='r', engine='set', db='sqlite', site='jira')), phase, **kw)
stage.at = lambda what: Path(progress).write_text(what)
e.reopen = lambda: os.kill(os.getpid(), signal.SIGKILL)
fs.Stage.write(stage, e, plan, 0)
"""


def test_a_kill_during_the_open_after_a_cut_leaves_the_cut_recorded_and_names_the_open(tmp_path):
    """The process is killed outright in ``reopen``. The insert's record says cut, the progress file names the open, and
    the memory stage, the report and the referee read both.

    SABOTAGES (2026-12-29), seen red: the records told after the open: ``StopIteration``; the open not named:
    ``assert 'wide insert 0' == 'wide reopen after the cut insert 0'``."""
    out, progress = tmp_path / 'o.jsonl', tmp_path / 'progress'
    env = dict(os.environ, PYTHONPATH=f'{ROOT}{os.pathsep}{ROOT / "src"}')
    done = subprocess.run([sys.executable, '-c', KILLED, str(out), str(progress)], cwd=ROOT, env=env, timeout=120)
    assert done.returncode == -signal.SIGKILL
    recs = fs.read_records(out)
    insert = next(r for r in recs if r['phase'] == 'op' and r['op'] == 'insert: wide')
    assert insert['cut'] is True and insert['stopped'] == 'cut at 0.2 s and rolled back'
    where = progress.read_text()
    assert where == 'wide reopen after the cut insert 0'
    fs.emit(dict(out=str(out), key=dict(run='r', engine='set', db='sqlite', site='jira')), 'stopped', stage='writes', why='memory of the process (limit 1 MB)', where=where)
    why = fs.unfinished_writes(out, 'r', [dict(kind='wide')])
    assert why == dict(wide=f'was stopped by memory of the process (limit 1 MB) at "{where}"')
    recs = fs.read_records(out)
    gaps, timed = oracle_referee.run_end(recs)
    assert gaps == ['the stage writes was stopped: memory of the process (limit 1 MB)'] and not timed
    said, skipped = oracle_referee.claims(recs, [dict(kind='wide', reps=[dict(ops=[], probes=[])])])
    assert ('write', 'wide 0', 'the record holds no answers of it: cut at 0.2 s and rolled back') in skipped


# -- a limit of its own for wide writes -------------------------------------------------- #

@pytest.mark.parametrize('wide, caps', [(True, dict(call_cap=100.0, wide_call_cap=0.2)), (False, dict(call_cap=0.2, wide_call_cap=100.0)),
                                        (True, dict(call_cap=0.2, wide_call_cap=None))])
def test_a_wide_write_is_cut_at_its_own_cap_and_any_other_at_the_ordinary_one(wide, caps):
    """SABOTAGE (2026-12-29), seen red: every write at ``--call-cap``: ``assert (157685.057439038 - 157675.056667515) < 3``, one case of three."""
    recs: list = []
    stage, e, plan, _, _ = _writes_stage(recs, lambda op, raw: time.sleep(5), call_cap=caps['call_cap'])
    stage.a.wide_call_cap, plan['wide'] = caps['wide_call_cap'], wide
    t0 = time.monotonic()
    fs.Stage.write(stage, e, plan, 0)
    assert time.monotonic() - t0 < 3
    assert next(r for r in recs if r['op'] == 'insert: wide')['stopped'] == 'cut at 0.2 s and rolled back'


def test_the_wide_cap_reaches_the_cell_from_the_runner_and_lengthens_the_writes_stage(tmp_path):
    """SABOTAGES (2026-12-29), seen red: the runner does not pass it: ``assert None == 5400.0``; no longer writes stage:
    ``assert 10800.0 == (10800.0 + (2 * 5400.0))``."""
    run = types.SimpleNamespace(out=tmp_path / 'o', dbdir=tmp_path, seed_cache=tmp_path, scale=None, again=False, keep_db=False, wide_call_cap=5400.0)
    a = runner.parsed(runner.options(runner.final_cells()[0], run, []))
    assert a.wide_call_cap == 5400.0 and a.call_cap == 900.0 and a.stage_cap == 10800.0
    run.wide_call_cap = None
    assert runner.parsed(runner.options(runner.final_cells()[0], run, [])).wide_call_cap is None
    questions = tmp_path / 'q'
    questions.write_text(json.dumps(dict(writes=[dict(wide=False), dict(wide=True)])))
    assert fs.writes_cap(a, str(questions)) == 10800.0 + 2 * 5400.0
    a.wide_call_cap = None
    assert fs.writes_cap(a, str(questions)) == 10800.0


# -- the memory of a long wide write is that of its timed call ------------------------------ #

@pytest.mark.parametrize('again_s, taken', [('0', True), ('600', False)])
def test_the_memory_stage_takes_a_long_wide_write_from_its_timed_call(again_s, taken, cell, tmp_path):
    """A whole cell: with ``--wide-again-s 0`` every wide call is long. Its records are marked and have the timed call's
    figures; every other write is made again in a fork, and unmarked.

    SABOTAGES (2026-12-29), seen red: the jobs keep the kind: ``assert [True, None] == [True]``; the record not marked:
    ``assert [None] == [True]``; no figures kept in the writes stage: ``KeyError: 'call_mem'``."""
    rc, recs = cell('graph', '--wide-again-s', again_s, '--wide-call-cap', '300')
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    assert next(r for r in recs if r['phase'] == 'start')['options']['wide_call_cap'] == 300.0
    timed = next(r for r in recs if r['phase'] == 'op' and r['op'] == f'insert: {WIDE}')['call_mem']
    assert timed['long'] is taken and timed['ms'] > 0
    for half in ('insert', 'delete'):
        got = [r for r in recs if r['phase'] == 'mem' and r['op'] == f'{half}: {WIDE}' and not r['first']]
        assert [r.get('from_timed_call') for r in got] == [True if taken else None], got
        small = [r.get('from_timed_call') for r in recs if r['phase'] == 'mem' and r['op'] == f'{half}: one new issue' and not r['first']]
        assert small == [None]
        if taken:
            own = next(r for r in recs if r['phase'] == 'op' and r['op'] == f'{half}: {WIDE}')['call_mem']
            assert got[0]['extra_mb'] == own['extra_mb'] >= 0 and got[0]['base_mb'] == own['base_mb'] > 0 and got[0]['ms'] == own['ms']
    page = fs.report(tmp_path / 'out.jsonl')
    assert ('taken from the timed call' in page.split('## Detail')[1]) is taken
