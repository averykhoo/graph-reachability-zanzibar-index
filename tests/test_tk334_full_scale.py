"""benchmarks/full_scale.py: the comparison of the three engines says what it measured.

The arithmetic (percentiles, whose CPU it was, what counts as throughput, what is not built) is held against
numbers written out by hand; one small cell per engine runs whole. SQLite, a file; PostgreSQL too when
``ZANZIBAR_TEST_DSN`` is set. No time in here is evidence.

SABOTAGES (2026-12-25, one break at a time in ``benchmarks/full_scale.py`` or ``server_cpu.py``, in a copy of the tree; each line is what the test then said):

* ``percentile`` rounds down: ``assert [1, 2, 2, 3] == [1, 2, 3, 4]``
* a p95 of any number of calls: ``assert (1, 1.0, None, 1.0) == (1, None, None, 1.0)``
* ``attribute_cpu``: an ended process brings its whole life; our own meter counts; another connection's parallel worker is ours; a process
  born meanwhile is skipped; what was seen to end is not told apart: ``assert {'backends': ...r': 0.25, ...} == {'backends': ...r': 0.25, ...}``, five times
* what ended unseen counts as serving, as it did at first (0.41 s of autovacuum went to 586 times "select 1"): ``assert (1.25 == (0.5 + 0.25))``
* a backend of ours that ended is nobody's: ``assert {'parallel': ...ended': 0.125} == {'backends': ...': 0.125, ...}``
* ``Watch`` forgets who has gone: ``assert [] == [(102, 'postg...er db ', 0.5)]``; lets a dead process lose its name: ``(103, '', 0.5) != (103, 'postgres: autovacuum worker db ', 0.5)``
* ``Cluster`` takes every PostgreSQL process on the machine: ``assert {'live': {100... 'ended': 2.0} == {'live': {101... 'ended': 2.0}``
* a process with the right number will do for our backend: ``Failed: DID NOT RAISE Unreadable``; the cell does not ask before it starts:
  ``Unreadable: process 9 of this machine is not our backend``, in the place of a record
* only the disk of --dbdir is watched: ``At index 1 diff: 'seed' != 'stopped'``
* one counter for checks and lookups: ``assert (630 > 40 and {'u20', 'u21', 'u4'} == {'u0', 'u1', ...``
* the report without the first pass: ``'1 / 2 / 3; st 4; mean 1.25, cpu 0.5 + -' != '1 / 2 / 3; first pass 5 (max 60); st 4; mean 1.25, cpu 0.5 + -'``; the same without the mean
* the idle wait is ignored: ``assert (True, 0.1, 1.0, 8.0) == (False, 0.1, 1.0, 8.0)``
* the server's CPU is taken for somebody else's: ``assert (False, 0.6, 1.0, 8.0) == (True, 0.1, 1.0, 8.0)``
* ``throughput`` counts the warm-up; or the instant the window ends: ``assert {'check': {'d...': [0, 1, 0]}} == {'check': {'d...': [0, 1, 0]}}``
* a client counts its errors as done: ``assert (100 == ((101 - 1) - 4))``. No test caught this one at first; the test of the client is the answer.
* a retry counts as an error: ``assert ({} == {'StaleRead':...onalError': 1}``
* ``sizes`` drops a table nobody lists: ``assert abs(got['tables_mb'] + got['indexes_mb'] + got['free_mb'] - got['file_mb'] - got['log_mb']) < 0.02``;
  counts indexes as tables: ``assert heap > 1 and index > 1``; has the graph index's tables by name: ``assert set(fs.GraphSide.tables()) - set(old) == {'zanzibar_later'}``
* a killed stage counts as finished: ``At index 1 diff: 'disk' != 'stopped'``; what was not run is not recorded: ``At index 2 diff: 'done' != 'not_run'``
* the report shows only the cells that ran: ``assert (3 == 7)``; a cell that died is "done": ``assert 'NOT BUILT: done' == 'NOT BUILT: E...``;
  a figure from a busy machine looks clean: ``'1 / 2 / 3; st 4; cpu 0.5 + - |' != '~1 / 2 / 3; st 4; cpu 0.5 + - |'``
* the report leaves out what nobody finished: ``'check 147, lookup 16; cores 1 + 0.5;... != 'check 147, lookup 16, write 0; cores 1 + 0.5;...``
* two cells may run at once: ``Failed: DID NOT RAISE SystemExit``; the build does not wait for a quiet machine: ``assert (False)``
* answers are never compared: ``KeyError: ('bitmap', 'sqlite')``
* the graph index writes nothing; the roaring engine allows everything; its lookup in its own numbers loses one: ``assert (1, [{'phase'...', ...}, ...]) == (0, [])``, three times
* the checks are asked kind by kind: ``assert 1 >= 4``; in another order for every engine: ``At index 0 diff: ('kind3', '390') != ('kind2', '264')``;
  every call counts as a different check: ``assert (967, 500) == (500, 500)``; the report does not say how many: ``7 people; 1 cut at the end |'} != {... 7 people; 40 of 1,200 checks; 1 cut at the end |'}``
* repeats that the time box, or a cut call, ended look whole: ``At index 1 diff: None != 'after 7 of 12: the time box of 6.5 s was used up'``, ``None != 'after 4 of 12: one call was cut at 5 s'``;
  look like a cut first pass: ``At index 0 diff: 'after 7 of 12: ...' != None``; are in the record and not in the report, or there without their number: ``assert (... in ...) == True``
* the data directory alone will do, without its WAL: ``Failed: DID NOT RAISE Unreadable``, three times

The server elsewhere (``tests/server_elsewhere.py``), on a PostgreSQL in a PID namespace of its own, the tests run by a user who cannot read its data:

* the roaring engine allows everything: ``assertion_failed: the write changes no answer``, ``assert (1, [{'phase'...'open', ...}]) == (0, [])``;
  its lookup loses one: ``the two forms of a lookup differ in size``, the same assertion
* the tool measures a server it cannot see: ``Failed: DID NOT RAISE Unreadable``, in the fixture
* the disk of the server is not asked for: ``assert (['start', 'se..., 'idle', ...] == ['start', 'st..._run', 'done']``
* on a server that IS here: the reader never works: ``assert (3, [{'phase'...'open', ...}]) == (0, [])``, no stand-in hides it;
  the server is always taken to be elsewhere: ``Failed: DID NOT RAISE Unreadable``
"""
from __future__ import annotations

import fcntl
import io
import json
import os
import shutil
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from benchmarks import atlassian_scale_bench as bench
from benchmarks import atlassian_scale_gen as gen
from benchmarks import full_scale as fs
from benchmarks import server_cpu
from tests.dbengine import rdbms_dsn, shared_engine
from tests.server_elsewhere import stand_in

pytestmark = pytest.mark.filterwarnings('ignore::zanzibar.UnprovenExtensionWarning')


# -- percentiles ------------------------------------------------------------- #

def test_percentiles_are_nearest_rank_and_the_order_does_not_matter():
    hundred = list(range(100, 0, -1))
    assert [fs.percentile(hundred, p) for p in (0.5, 0.95, 0.99, 1.0)] == [50, 95, 99, 100]
    assert [fs.percentile([4, 1, 3, 2], p) for p in (0.25, 0.5, 0.51, 0.99)] == [1, 2, 3, 4]
    assert (fs.percentile([7], 0.5), fs.percentile([], 0.5)) == (7, None)


@pytest.mark.parametrize('n, p95, p99', [(1, None, None), (19, None, None), (20, 19.0, None), (99, 95.0, None), (100, 95.0, 99.0)])
def test_a_percentile_needs_enough_calls(n, p95, p99):
    """Of 19 calls the "p95" is the slowest one under another name."""
    got = fs.latency([i * 1_000_000 for i in range(1, n + 1)])
    assert (got['count'], got['p95_ms'], got['p99_ms'], got['max_ms']) == (n, p95, p99, float(n))
    assert got['mean_ms'] == (n + 1) / 2


# -- whose CPU it was ----------------------------------------------------------- #

def _snap(ended: float, **live) -> dict:
    return dict(ended=ended, live={int(k[1:]): v for k, v in live.items()})


def test_cpu_goes_to_who_used_it():
    before = _snap(5.0, p10=('postgres: app db idle', 1.0), p11=('postgres: other db idle', 7.0), p12=('postgres: walwriter ', 0.5),
                   p13=('postgres: checkpointer ', 0.25), p14=('postgres: bench meter', 3.0), p15=('postgres: autovacuum worker db', 2.0),
                   p18=('postgres: background writer ', 1.0))
    after = _snap(9.5, p10=('postgres: app db SELECT', 1.5), p11=('postgres: other db idle', 8.0), p12=('postgres: walwriter ', 0.75),
                  p13=('postgres: checkpointer ', 0.25), p14=('postgres: bench meter', 4.0), p18=('postgres: background writer ', 1.125),
                  p16=('postgres: parallel worker for PID 10 ', 0.25), p17=('postgres: parallel worker for PID 11 ', 0.5),
                  p19=('postgres: autovacuum launcher ', 0.125))
    got = fs.attribute_cpu(before, after, mine={10}, meter={14}, gone=[(15, 'postgres: autovacuum worker db', 4.0)])
    # 9.5 - 5.0 of ended processes; the autovacuum worker was last seen with 4.0, of which 2.0 before we began.
    assert got == dict(backends=0.5, parallel=0.25, autovacuum=2.125, wal_writer=0.25, checkpointer=0.0, background_writer=0.125, other=1.5, ended=0.5)
    assert fs.serving(got) == 0.5 + 0.25 and fs.serving(None) is None
    # Nobody saw it end: whose the rest is cannot be said, and so it is not the calls'.
    got = fs.attribute_cpu(before, after, mine={10}, meter={14})
    assert (got['autovacuum'], got['ended'], fs.serving(got)) == (0.125, 2.5, 0.75)


def test_what_ended_belongs_to_what_it_was():
    """An autovacuum worker, a parallel worker of ours and one of another connection, a backend of ours that lost its connection, our own
    meter's, and one that still had the title of the postmaster."""
    gone = [(20, 'postgres: autovacuum worker db', 0.5), (21, 'postgres: parallel worker for PID 10 ', 0.25), (22, 'postgres: parallel worker for PID 11 ', 0.125),
            (10, 'postgres: app db SELECT', 3.0), (14, 'postgres: bench meter', 1.0), (23, '/usr/bin/postgres -D ours', 0.0625)]
    got = fs.attribute_cpu(_snap(1.0, p10=('postgres: app db idle', 2.0)), _snap(6.0), mine={10}, meter={14}, gone=gone)
    assert {k: v for k, v in got.items() if v} == dict(backends=1.0, parallel=0.25, autovacuum=0.5, other=0.125, ended=5.0 - 4.875)


def _process(proc: Path, pid: int, parent: int, title: str, ns: int, ended=(0, 0)) -> None:
    d = proc / str(pid)
    d.mkdir()
    # The name in brackets may hold spaces and brackets of its own.
    (d / 'stat').write_text(f'{pid} (postgres) x) S {parent} ' + ' '.join(['0'] * 9) + f' 3 4 {ended[0]} {ended[1]} 20 0\n')
    (d / 'comm').write_text('postgres\n')
    (d / 'cmdline').write_bytes(title.encode() + b'\0')
    (d / 'schedstat').write_text(f'{ns} 1 2\n')


def test_another_server_on_the_machine_is_not_counted(tmp_path):
    _process(tmp_path, 100, 1, 'postgres -D ours', 0, ended=(150, 50))
    _process(tmp_path, 200, 1, 'postgres -D theirs', 0, ended=(999, 999))
    _process(tmp_path, 101, 100, 'postgres: app', 2_500_000_000)
    _process(tmp_path, 102, 100, 'postgres: walwriter', 1_000_000)
    _process(tmp_path, 201, 200, 'postgres: app', 9_000_000_000)
    (tmp_path / 'self').mkdir()
    got = server_cpu.Cluster(101, tmp_path).snapshot()
    assert got == dict(live={101: ('postgres: app ', 2.5), 102: ('postgres: walwriter ', 0.001)}, ended=200 / server_cpu.TICK)


def test_a_process_that_ends_is_remembered_by_name(tmp_path):
    """The kernel keeps only the sum of its CPU. One comes and goes between two answers, one is dead and has lost its title, one gives its number to another."""
    _process(tmp_path, 100, 1, 'postgres -D ours', 0)
    _process(tmp_path, 101, 100, 'postgres: app', 1_000_000_000)
    _process(tmp_path, 102, 100, 'postgres: a', 3_000_000_000)
    w = server_cpu.Watch(server_cpu.Cluster(101, tmp_path))
    _process(tmp_path, 103, 100, 'postgres: autovacuum worker db', 250_000_000)
    w.look()
    (tmp_path / '103' / 'cmdline').write_bytes(b'')
    (tmp_path / '103' / 'schedstat').write_text('500000000 1 2\n')
    w.look()
    shutil.rmtree(tmp_path / '103')
    shutil.rmtree(tmp_path / '102')
    _process(tmp_path, 102, 100, 'postgres: b', 1_000_000)
    w.look()
    got = w.answer()
    assert sorted(got['gone']) == [(102, 'postgres: a ', 3.0), (103, 'postgres: autovacuum worker db ', 0.5)]
    assert got['live'] == [(101, 'postgres: app ', 1.0), (102, 'postgres: b ', 0.001)] and w.answer()['gone'] == []


def test_a_server_elsewhere_is_said_and_not_guessed(tmp_path):
    _process(tmp_path, 5, 4, 'bash', 1)
    _process(tmp_path, 4, 1, 'sshd', 1)
    (tmp_path / '4' / 'comm').write_text('sshd\n')
    with pytest.raises(AssertionError, match='not on this machine'):
        server_cpu.Cluster(5, tmp_path)


@pytest.mark.parametrize('idle, machine, clean, others', [(True, 14.0, True, 0.1), (True, 19.0, False, 0.6), (False, 14.0, False, 0.1)])
def test_a_figure_is_clean_only_on_a_quiet_machine(idle, machine, clean, others, monkeypatch):
    """Ten seconds in which this process used 8 s and its server 5 s; the rest is somebody else's."""
    m = fs.Meter(types.SimpleNamespace(kind='sqlite'), idle, least=5.0)
    m.mine = {10}
    snap = [dict(x, own=0.0, n=0) for x in (_snap(0.0, p10=('postgres: app', 0.0)), _snap(0.0, p10=('postgres: app', 4.0), p12=('postgres: walwriter', 1.0)))]
    a = dict(server=snap[0], client=0.0, own=0.0, machine=0.0, load=0.5, t=0.0)
    b = dict(server=snap[1], client=8.0, own=8.0, machine=machine, load=1.0, t=10.0)
    monkeypatch.setattr(m, 'now', lambda: b)
    got = m.since(a)
    assert (got['clean'], got['others_cores'], got['load'], got['client_cpu_s']) == (clean, others, 1.0, 8.0)


# -- throughput -------------------------------------------------------------------- #

def test_only_what_ended_inside_the_window_counts():
    """Two clients, a window from 10 to 20: what ended in the warm-up, at the very end or after it is out,
    and the window is the divisor, not the time the clients happened to work."""
    clients = [{'check': [9.99, 10.0, 15.0, 19.99, 20.0, 31.0]}, {'check': [12.0], 'write': [11.0, 25.0]}, {}]
    assert fs.throughput(clients, 10.0, 20.0) == {'check': dict(done=4, per_s=0.4, per_client=[3, 1, 0]), 'write': dict(done=1, per_s=0.1, per_client=[0, 1, 0])}


def test_a_client_counts_errors_and_retries_apart_from_what_it_did(tmp_path, monkeypatch, capsys):
    """A failure is fast: counted as done, a broken engine would be the quickest of all."""
    from sqlalchemy.exc import OperationalError
    from zanzibar import StaleRead
    calls: list = []
    fails = {3: StaleRead('behind'), 5: OperationalError('x', {}, Exception('database is locked')), 7: ValueError('broken'), 9: OperationalError('x', {}, Exception('no such table'))}

    class Side:
        def __init__(self, session):
            pass

        def catch_up(self):
            pass

        def check(self, *q):
            calls.append(q[5])
            if len(calls) in fails:
                raise fails[len(calls)]
            time.sleep(0.005)
            return q[5] != 'odd'                # one answer is not the known one
    known = tmp_path / 'known.json'
    known.write_text(json.dumps([['...', 'user', 'u', 'can_view', 'ticket', n, True] for n in ('a', 'b', 'c', 'odd')]))
    target = shared_engine(tmp_path, 'client.sqlite')
    stage = types.SimpleNamespace(spec=dict(role='check', client=0, known=str(known)), side=Side, obj='ticket', connect=lambda: target, a=types.SimpleNamespace(client_grace=5.0, seed=1),
                                  meter=types.SimpleNamespace(mine=set()), questions=lambda: dict(lookups=[['typical', 'u']], writes=[dict(reps=[dict(ops=[])])]))
    now = time.monotonic()
    monkeypatch.setattr(sys, 'stdin', io.StringIO(f'{now} {now + 0.5}\n'))
    try:
        fs.Stage.client(stage)
    finally:
        target.dispose()
    got = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert got['retries'] == {'StaleRead': 1, 'OperationalError': 1} and got['errors'] == {'ValueError': 1, 'OperationalError': 1}
    assert len(got['done']['check']) == len(calls) - 1 - 4 > 10 and got['cut'] == 0     # the first call is the one before "ready"
    assert calls[2] == calls[3] and calls[6] != calls[7]        # a retry asks again, an error goes on
    assert got['wrong'] == calls[1:].count('odd') - sum(calls[i - 1] == 'odd' for i in fails) > 0


@pytest.mark.parametrize('clients', [1, 4])
def test_the_mix_asks_for_every_person(clients, tmp_path, monkeypatch, capsys):
    """One lookup in ten operations and 30 people: with one counter for both it was always the same three."""
    asked: list = []

    class Side:
        def __init__(self, session):
            pass

        def catch_up(self):
            pass

        def check(self, *q):
            return True

        def can_see(self, who, *_):
            asked.append(who)
            time.sleep(0.0005)
    known = tmp_path / 'known.json'
    known.write_text(json.dumps([['...', 'user', 'u', 'can_view', 'ticket', str(n), True] for n in range(50)]))
    target = shared_engine(tmp_path, 'client.sqlite')
    people = [['typical' if n < 20 else 'heavy', f'u{n}'] for n in range(30)] + [['ghost', 'g']]
    try:
        for me in range(clients):
            asked.clear()
            stage = types.SimpleNamespace(spec=dict(role='mix', client=me, known=str(known)), side=Side, obj='ticket', connect=lambda: target, a=types.SimpleNamespace(client_grace=5.0, seed=1),
                                          meter=types.SimpleNamespace(mine={7}), questions=lambda: dict(lookups=people, writes=[dict(reps=[dict(ops=[])])]))
            now = time.monotonic()
            monkeypatch.setattr(sys, 'stdin', io.StringIO(f'{now} {now + 0.4}\n'))
            fs.Stage.client(stage)
            got = json.loads(capsys.readouterr().out.splitlines()[-1])
            assert len(asked) > 40 and set(asked[:30]) == {f'u{n}' for n in range(30)} == set(got['people']) and got['pids'] == [7]
            assert {int(x[1:]) >= 20 for x in asked[:12]} == {True, False}      # the first few are not all of one kind
            assert abs(len(got['done']['check']) / len(got['done']['lookup']) - 9) < 0.5
    finally:
        target.dispose()


def test_the_checks_are_asked_in_one_mixed_order_by_every_engine(tmp_path, monkeypatch, capsys):
    """They come kind by kind, and a slow engine that gets through the first few only was measured on other kinds than a fast one."""
    asked: list = []

    class Fast:
        pause = 0.0005

        def __init__(self, session):
            pass

        def catch_up(self):
            pass

        def check(self, *q):
            asked.append(q[2:6:3])
            time.sleep(self.pause)
            return True

    class Slow(Fast):
        pause = 0.02
    known = tmp_path / 'known.json'
    known.write_text(json.dumps([['...', 'user', f'kind{n // 100}', 'can_view', 'ticket', str(n), True] for n in range(500)]))
    target = shared_engine(tmp_path, 'client.sqlite')
    orders = []
    try:
        for side in (Fast, Slow):
            asked.clear()
            stage = types.SimpleNamespace(spec=dict(role='check', client=0, known=str(known)), side=side, obj='ticket', connect=lambda: target, a=types.SimpleNamespace(client_grace=5.0, seed=1),
                                          meter=types.SimpleNamespace(mine=set()), questions=lambda: dict(lookups=[['typical', 'u']], writes=[dict(reps=[dict(ops=[])])]))
            now = time.monotonic()
            monkeypatch.setattr(sys, 'stdin', io.StringIO(f'{now} {now + 0.6}\n'))
            fs.Stage.client(stage)
            got = json.loads(capsys.readouterr().out.splitlines()[-1])
            orders.append(asked[1:])                        # the first call is the one before "ready"
            assert (len(got['checks']), got['checks_known']) == (len(set(asked[1:])), 500)
    finally:
        target.dispose()
    fast, slow = orders
    assert len(fast) > len(slow) >= 5 and fast[:len(slow)] == slow
    assert len({kind for kind, _ in fast[:20]}) >= 4, fast[:20]


# -- a read that the time box cuts ------------------------------------------------- #

@pytest.mark.parametrize('box, breaks_at, first, repeats, n', [
    (100, None, None, None, 12),
    (6.5, None, None, 'after 7 of 12: the time box of 6.5 s was used up', 7),
    (100, 9, None, 'after 4 of 12: one call was cut at 5 s', 4),
    (100, 5, None, 'after 0 of 12: one call was cut at 5 s', 4),
    (2.5, None, 'after 3 of 4: the time box of 2.5 s was used up', None, 3)])
def test_repeats_that_were_cut_are_said_apart_from_a_cut_first_pass(box, breaks_at, first, repeats, n, tmp_path, monkeypatch):
    """Four questions, three times again, a second each by a clock of our own. A figure of half the repeats looked like one of all of them."""
    clock, recs = [0], []
    monkeypatch.setattr(fs, 'time', types.SimpleNamespace(perf_counter=lambda: clock[0], perf_counter_ns=lambda: clock[0] * 10**9, process_time_ns=lambda: 0))

    def call(q):
        clock[0] += 1
        if clock[0] == breaks_at:
            raise fs.Cut
        return 7
    stage = types.SimpleNamespace(a=types.SimpleNamespace(op_box=box), at=lambda what: None, stmts=types.SimpleNamespace(n=0), sizes={}, expect=lambda ok, what, **_: ok,
                                  meter=types.SimpleNamespace(now=lambda: None, since=lambda _: dict(server_cpu_s=None, clean=True)), eng=types.SimpleNamespace(dispose=lambda: None),
                                  emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)))
    fs.Stage.ask(stage, 'who can see Y', list('abcd'), call, lambda got: (got, got), int, 3, cap=5)
    r, = recs
    assert (r['stopped'], r['repeats_stopped'], r['count'], r['which']) == (first, repeats, n, 'repeat' if n in (12, 7) or breaks_at == 9 else 'first pass')
    page = _written(tmp_path / 'r', dict(engine='set', db='pg', **r))
    row = next(x for x in page.splitlines() if x.startswith('| who can see Y |'))
    assert (f'; repeats stopped {repeats}' in row) == bool(repeats) == ('repeats stopped' in row) and f'n={n})' in row
    # With 100 calls the count was left out, for a p99 there is; a cut one says it still.
    page = _written(tmp_path / 'r', dict(engine='set', db='pg', **{**r, 'count': 513, 'p95_ms': 2.0, 'p99_ms': 3.0}))
    assert ('| 1,000 / 2 / 3 (n=513)' in page) == bool(repeats)


# -- sizes ------------------------------------------------------------------------ #

def test_the_tables_come_from_the_models_so_a_new_one_is_counted(tmp_path):
    """The graph index will get a second stored form. In a process of its own: a mapped class cannot be taken back."""
    code = f"""
from pathlib import Path
from sqlmodel import Field, SQLModel
from sqlalchemy import text
from benchmarks import atlassian_scale_bench as base, full_scale as fs
fs.load_models()
old = fs.GraphSide.tables()
class Later(SQLModel, table=True):
    __tablename__ = 'zanzibar_later'
    __module__ = 'zanzibar.graphindex.later'
    id: int = Field(primary_key=True)
    body: str = Field(index=True)
assert set(fs.GraphSide.tables()) - set(old) == {{'zanzibar_later'}} and fs.GraphSide.tables()['zanzibar_later'] == 'engine'
assert 'zanzibar_later' not in fs.BitmapSide.tables()
t = base.Target('sqlite', Path({str(tmp_path)!r})); t.begin('x'); eng = t.engine()
SQLModel.metadata.create_all(eng)
with eng.begin() as c:
    c.execute(Later.__table__.insert(), [dict(id=i, body='x' * 500 + str(i)) for i in range(2000)])
got = fs.sizes(t, eng, fs.GraphSide.tables())
heap, index = got['by_table']['zanzibar_later']
assert heap > 1 and index > 1 and got['unlisted'] == [], got
assert abs(got['by_owner']['engine']['tables_mb'] - heap) < 0.1 and abs(got['by_owner']['engine']['indexes_mb'] - index) < 0.2, got
assert abs(got['tables_mb'] + got['indexes_mb'] + got['free_mb'] - got['file_mb'] - got['log_mb']) < 0.02, got
got = fs.sizes(t, eng, fs.BitmapSide.tables())
assert got['unlisted'] == ['zanzibar_later'] and got['by_owner']['unlisted']['tables_mb'] >= heap, got
print('all of it')
"""
    env = dict(os.environ, PYTHONPATH=f"{bench.ROOT}{os.pathsep}{bench.ROOT / 'src'}")
    got = subprocess.run([sys.executable, '-c', code], cwd=bench.ROOT, env=env, capture_output=True, text=True)
    assert got.stdout.strip() == 'all of it', got.stderr[-1500:]


# -- the writes and their probes ---------------------------------------------------- #

@pytest.mark.parametrize('site', ['jira', 'confluence'])
def test_the_writes_change_what_their_probes_ask(site):
    """By the oracle: every kind of write flips an answer, and every tuple of it is one that was (or was not) there."""
    from tests.oracle import Oracle, OracleTuple
    w = gen.make_world(site, 0.0002, n_users=40)
    stored = set(gen.generate(w))
    plan = fs.write_plan(w, 2, 2, 1)
    assert [p['wide'] for p in plan] == [False, False, True] + [True] * (site == 'confluence')
    for p in plan:
        for rep in p['reps']:
            after = set(stored)
            for op, raw in rep['ops']:
                assert (tuple(raw) in after) == (op == 'remove'), (p['kind'], op, raw)
                (after.add if op == 'add' else after.remove)(tuple(raw))
            was, now = (Oracle(gen.schema_text(site), [OracleTuple(*t) for t in ts]) for ts in (stored, after))
            assert [was.check(*q) for q in rep['probes']] != [now.check(*q) for q in rep['probes']], p['kind']


# -- whole cells -------------------------------------------------------------------- #

@pytest.fixture
def cell(monkeypatch, tmp_path):
    """Runs one tiny cell in ``out.jsonl``, with a lock of its own; returns ``(exit code, its records)``.

    When the processes or the disk of the server cannot be seen from here (a container, as on GitHub), the tool must refuse
    it, which is asserted, and then STAND-INS take the place of the reader of its CPU and of its data directory, and of
    nothing else (``tests/server_elsewhere.py``). The cell still runs on that server; its CPU figures mean nothing."""
    monkeypatch.setattr(fs, 'LOCK', tmp_path / 'lock')
    shared_engine(tmp_path, 'unused.sqlite').dispose()
    dsn = rdbms_dsn()
    if dsn:
        stand_in(monkeypatch, fs, dsn, tmp_path)

    def run(engine: str, *more) -> tuple[int, list]:
        out = tmp_path / 'out.jsonl'
        old = len(fs.read_records(out))
        monkeypatch.setattr(sys, 'argv', ['bench', '--mode', 'full', '--world', 'jira', '--backend', engine, '--scale', '0.0002', '--users', '30', '--out', str(out),
                                          '--dbdir', str(tmp_path / 'db'), *(['--db', 'pg', '--dsn', dsn] if dsn else []), '--checks', '60', '--check-rounds', '2',
                                          '--lookup-reps', '1', '--reverses', '6', '--write-reps', '2', '--wide-reps', '2', '--window', '0.5', '--warm-up', '0.2',
                                          '--opens', '1', '--clients', '1', '--least', '0.05', '--free-floor-mb', '1', '--disk-floor-mb', '1', *more])
        return bench.main(), fs.read_records(out)[old:]
    return run


def test_the_three_engines_leave_the_same_records_and_answer_alike(cell, tmp_path):
    shapes, runs = {}, {}
    for engine in fs.ENGINES:
        rc, recs = cell(engine, *(('--clients', '2') if engine == 'graph' else ()))
        assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped', 'not_run')]) == (0, [])
        runs[engine, recs[0]['db']] = recs
        ops = {r['op']: r for r in recs if r['phase'] == 'op'}
        shapes[engine] = {o.removesuffix(', own ids') for o in ops if 'caught up' not in o}
        for r in ops.values():
            assert r['count'] > 0 and r['p50_ms'] > 0 and r['client_cpu_ms'] > 0 and r['answers'] and r['others_cores'] >= 0
            assert (r['server_cpu_ms'] is not None) == (r['ended_cpu_ms'] is not None) == (r['db'] == 'pg')
            assert r['p50_ms'] <= r['mean_ms'] * r['count'] and (r['op'].startswith(('insert', 'delete')) or r['first_max_ms'] >= r['first_p50_ms'] > 0)
            assert r['server_cpu_ms'] is None or engine == 'set' or r['server_cpu_ms'] > 0
            assert engine == 'set' or r['statements_p50'] > 0
            assert not r['op'].startswith(('insert', 'delete')) or (r['wal_bytes'] or 0) > 0 or r['db'] == 'sqlite'
        order = [r['phase'] for r in recs]
        assert all(order[order.index(x) - 1] == 'idle' for x in ('build', 'open')) and order.count('idle') == 4 + len([1 for x in order if x == 'throughput'])
        assert [r['when'] for r in recs if r['phase'] == 'disk'] == ['before', 'after', 'vacuumed']
        opened = next(r for r in recs if r['phase'] == 'open')
        assert opened['rss_peak_mb'] >= opened['rss_settled_mb'] > 0
        flow = {r['what']: r for r in recs if r['phase'] == 'throughput'}
        mix = 'mix, 2 clients and a writer' if engine == 'graph' else 'mix, 1 client and a writer'
        assert list(flow) == [f'{op}, {k}' for op in ('check', 'lookup') for k in ('1 client', '2 clients')[:1 + (engine == 'graph')]] + [mix]
        assert all(sum(o['done'] for o in r['ops'].values()) > 0 and not r['wrong'] for r in flow.values())
        assert {'check', 'lookup', 'write'} == set(flow[mix]['ops']) and all(r['checks_compared'] for k, r in flow.items() if 'lookup' not in k)
        assert all((0 < r['checks_different'] <= r['checks_known']) if 'lookup' not in k else r['checks_different'] == 0 for k, r in flow.items())
        assert all(r['repeats_stopped'] is None for r in ops.values() if not r['op'].startswith(('insert', 'delete')))
        own = next(r for r in recs if r['phase'] == 'disk')['by_owner']['engine']
        assert (own['tables_mb'] > 0) == (engine != 'set')
    assert shapes['set'] == shapes['bitmap'] == shapes['graph']
    assert not list((tmp_path / 'db').iterdir())
    bad, lines = fs.compare(runs)
    assert not bad and len(lines) == 7 and not any('nobody else' in x for x in lines)
    page = fs.report(tmp_path / 'out.jsonl')
    assert page.count('NO RECORD') and 'NOT FULL SIZE' in page and 'WRONG' not in page

    # An engine that answers fast and wrong gets no figure: one lookup, one probe of a write.
    recs = runs['bitmap', recs[0]['db']]
    for op in ('what can X see, own ids', 'insert: one new issue'):
        r = next(r for r in recs if r.get('op') == op)
        first = next(iter(r['answers']))
        r['answers'][first] = 'other'
    bad, _ = fs.compare(runs)
    assert bad == {('bitmap', recs[0]['db']): {'what can X see': bad[('bitmap', recs[0]['db'])]['what can X see'], 'insert: one new issue': 'WRONG: 1 of 2 answers differ'}}
    table = '\n'.join(fs.one_table(runs))
    for op in ('what can X see', 'what can X see, own ids', 'insert: one new issue', 'delete: one new issue'):
        row = next(x for x in table.splitlines() if x.startswith(f'| {op} |')).split(' | ')
        assert sum('WRONG' in c for c in row) == 1, row


# -- what is not built ----------------------------------------------------------------- #

def test_a_stage_that_is_stopped_says_where_it_stood(cell, tmp_path):
    rc, recs = cell('graph', '--build-cap', '0.01')
    assert rc == 3 and [r['phase'] for r in recs] == ['start', 'stopped', 'not_run', 'done']
    assert recs[1]['why'] == 'time (limit 0.01 s)' and recs[1]['where'] and recs[1]['stage'] == 'seed'
    assert 'throughput' in recs[2]['stages'] and not list((tmp_path / 'db').iterdir())
    table = fs.report(tmp_path / 'out.jsonl')
    assert 'NOT BUILT, seed stopped by time (limit 0.01 s)' in table


def test_an_error_and_a_kill_from_outside_are_told_apart(cell, monkeypatch):
    got = []

    def two(self):
        self.target.begin('x')
        self.spec.update(schema=self.target.schema_name, path=str(self.target.path) if self.target.path else None)
        self.boot = self.target.engine()
        got.append(self.run_stage('no_such_stage', 60))
        Path(self.spec['progress']).write_text('row 7')
        dead = types.SimpleNamespace(returncode=-9, err=self.dir / 'err-no_such_stage-0.txt')
        got.append(self.verdict('build', dead, None, 12.0, 900.0, 60))
        self.boot.dispose()
        self.target.cleanup()
        return self.limits
    monkeypatch.setattr(fs.Cell, 'run', two)
    limits, recs = cell('bitmap')
    assert (got, limits) == ([False, False], 2)
    assert recs[0]['why'] == "an error: AttributeError: 'Stage' object has no attribute 'no_such_stage'"
    assert recs[1]['why'].startswith('killed by signal 9, not by this benchmark') and recs[1]['where'] == 'row 7' and recs[1]['seconds'] == 12.0


def _stopped_before_it_began(recs: list) -> str:
    assert [r['phase'] for r in recs] == ['start', 'stopped', 'not_run', 'done'] and recs[3]['rc'] == 3 and recs[1]['stage'] == 'seed'
    return recs[1]['why']


def test_a_server_whose_cpu_or_disk_cannot_be_read_stops_the_cell(cell, tmp_path, monkeypatch):
    """Without this it ran for days, said "done", and had "-" for the CPU of the server."""
    def no(*_, **__):
        raise fs.Unreadable('process 9 of this machine is not our backend')
    with monkeypatch.context() as m:
        m.setattr(fs, 'Meter', no)
        rc, recs = cell('bitmap')
    assert rc == 3 and _stopped_before_it_began(recs) == 'process 9 of this machine is not our backend'
    page = fs.report(tmp_path / 'out.jsonl')
    assert 'NOT BUILT, seed stopped by process 9 of this machine is not our backend after 0 s' in page
    monkeypatch.setattr(fs, 'server_disks', no)
    assert _stopped_before_it_began(cell('bitmap')[1]) == 'process 9 of this machine is not our backend'


@pytest.mark.parametrize('said, used, why', [('ready', 0.0, 'process 77 of this machine is not our backend'), ('ready', 0.5, None),
                                             ('the server is not on this machine', 0.5, 'the server is not on this machine')])
def test_the_backend_has_to_work_when_it_is_told_to(said, used, why, monkeypatch):
    """The process number of a server in a container may be another server's here, whose figures would pass for ours."""
    class Conn:
        connection = types.SimpleNamespace(dbapi_connection=types.SimpleNamespace(get_backend_pid=lambda: 77))
        engine = types.SimpleNamespace(dispose=lambda: None)
        close = execute = scalar_one = lambda self, *_: self
    left = []
    monkeypatch.setattr(fs, 'create_engine', lambda *_, **__: types.SimpleNamespace(connect=Conn))
    monkeypatch.setattr(fs.subprocess, 'Popen', lambda *_, **__: types.SimpleNamespace(stdin=io.StringIO(), stdout=io.StringIO(said + '\n'), wait=lambda: left.append(1)))
    snaps = iter([_snap(0.0, p77=('postgres: x', 1.0)), _snap(0.0, p77=('postgres: x', 1.0 + used))])
    monkeypatch.setattr(fs.Meter, 'snapshot', lambda self: next(snaps))
    target = types.SimpleNamespace(kind='pg', dsn='')
    if why is None:
        assert fs.Meter(target, True).meter == {77} and not left
    else:
        with pytest.raises(fs.Unreadable, match=why):
            fs.Meter(target, True)
        assert left == [1]                      # and its watcher is not left behind


def test_the_disk_of_the_server_is_watched_too(cell, tmp_path, monkeypatch):
    """--dbdir may be on another disk than the server."""
    theirs, real = tmp_path / 'theirs', shutil.disk_usage
    monkeypatch.setattr(fs, 'server_disks', lambda target: [theirs])
    monkeypatch.setattr(fs.shutil, 'disk_usage', lambda p: types.SimpleNamespace(free=2**19) if p == theirs else real(p))
    rc, recs = cell('bitmap')
    assert (rc, _stopped_before_it_began(recs)) == (3, f'free disk of {theirs} (floor 1 MB)')


@pytest.mark.parametrize('lost, error', [('', PermissionError(13, 'Permission denied')), ('pg_wal', PermissionError(13, 'Permission denied')), ('pg_wal', None), (None, None)])
def test_a_wal_directory_that_cannot_be_examined_is_not_passed_over(lost, error, tmp_path, monkeypatch):
    """An ordinary user may look at the data directory and not into it: the WAL was then not watched, and nothing said so."""
    data, real = tmp_path / 'data', shutil.disk_usage
    data.mkdir()
    if error or lost is None:
        (data / 'pg_wal').mkdir()                       # else it is a link to nowhere here, or not there

    def usage(p):
        if error and Path(str(p).removeprefix('/proc/77/root')) == data / lost:
            raise error
        return real(p)

    class Conn:
        connection = types.SimpleNamespace(dbapi_connection=types.SimpleNamespace(get_backend_pid=lambda: 77))
        execute = __enter__ = lambda self, *_: self
        __exit__ = lambda self, *_: None
        scalar_one = lambda self: str(data)
    monkeypatch.setattr(fs, 'create_engine', lambda *_, **__: types.SimpleNamespace(connect=Conn))
    monkeypatch.setattr(fs.server_cpu, 'Cluster', lambda pid: types.SimpleNamespace(postmaster=pid))
    monkeypatch.setattr(fs.shutil, 'disk_usage', usage)
    target = types.SimpleNamespace(kind='pg', dsn='')
    if lost is None:
        assert [str(p).removeprefix('/proc/77/root') for p in fs.server_disks(target)] == [str(data), str(data / 'pg_wal')]
    else:
        with pytest.raises(fs.Unreadable) as got:
            fs.server_disks(target)
        assert f"cannot be watched: {data / lost}: {'Permission denied' if error else 'No such file or directory'}" in str(got.value)


def _written(path: Path, *recs) -> str:
    key = dict(site='jira', profile='open', scale=1.0, share=None, users=1000, seed=1, at='2026-12-25T10:00:00')
    path.write_text(''.join(json.dumps({**key, 'run': r['engine'] + r['db'], **r}) + '\n' for r in recs))
    return fs.report(path)


def test_the_report_leaves_no_cell_out(tmp_path):
    """Six columns, always: stopped while building, dead without a word, and never run."""
    page = _written(tmp_path / 'r', dict(engine='graph', db='pg', phase='start'),
                    dict(engine='graph', db='pg', phase='seed', counts=dict(issues=1000000), questions_sha='a', settings={}),
                    dict(engine='graph', db='pg', phase='stopped', stage='build', why='size of the database (limit 9000 MB)', seconds=812.4, where='building', rss_peak_mb=3100, db_mb=9001.0),
                    dict(engine='graph', db='pg', phase='not_run', stages=['reads'], why='the store is not built'),
                    dict(engine='graph', db='pg', phase='done', rc=3),
                    dict(engine='set', db='sqlite', phase='start'))
    head, _, state = [x.split(' | ') for x in page.splitlines() if x.startswith('|')][:3]
    row = dict(zip(head, state, strict=True))
    assert len(head) == 7 and '1,000,000 issues' in page and 'NOT FULL SIZE' not in page
    assert row['graph index, PostgreSQL |'] == ('NOT BUILT, build stopped by size of the database (limit 9000 MB) after 812 s at "building", '
                                                'memory 3,100 MB, database 9,001 MB |')
    assert row['set engine, SQLite'] == 'NOT BUILT: ENDED WITHOUT A WORD after start at 2026-12-25T10:00:00'
    assert row['roaring engine, SQLite'] == 'NO RECORD: this cell was not run'


def test_a_figure_that_is_not_clean_is_marked(tmp_path):
    op = dict(phase='op', op='check, allowed', count=100, p50_ms=1.0, p95_ms=2.0, p99_ms=3.0, max_ms=4.0, mean_ms=1.25, statements_p50=4, client_cpu_ms=0.5, server_cpu_ms=None, which='repeat', first_p50_ms=5.0, first_max_ms=60.0,
              size_p50=1, size_max=1, stopped=None, answers={'q': 'a'})
    page = _written(tmp_path / 'r', dict(engine='set', db='pg', clean=True, **op), dict(engine='graph', db='pg', clean=False, **{**op, 'server_cpu_ms': 0.5, 'ended_cpu_ms': 0.06, 'which': 'first pass'}),
                    dict(engine='bitmap', db='pg', **{**op, 'count': 0, 'stopped': 'after 0 of 9: one call was cut at 5 s'}))
    row = next(x for x in page.splitlines() if x.startswith('| check, allowed |')).split(' | ')
    assert row[4:] == ['1 / 2 / 3; first pass 5 (max 60); st 4; mean 1.25, cpu 0.5 + -', 'no figure: after 0 of 9: one call was cut at 5 s',
                       '~1 / 2 / 3; FIRST PASS ONLY; st 4; mean 1.25, cpu 0.5 + 0.5 (+ up to 0.06 of processes that ended unseen) |']
    assert 'WARM' in fs.LEGEND


def test_work_that_nobody_finished_is_zero_and_said(tmp_path):
    """A writer whose first write outlasts the window has no entry in the record."""
    flow = dict(engine='graph', db='pg', phase='throughput', clean=True, client_cpu_cores=1.0, server_cpu_cores=0.5, ended_cpu_cores=0.05, people_asked=7, checks_different=40, checks_known=1200, retries={}, wrong=0)
    page = _written(tmp_path / 'r', dict(flow, what='mix, 4 clients and a writer', ops=dict(check=dict(per_s=147.0), lookup=dict(per_s=16.0)), errors={}, cut_at_the_end=1),
                    dict(flow, what='lookup, 1 client', checks_different=0, ops={}, errors=dict(ValueError=3), cut_at_the_end=0),
                    dict(flow, what='check, 4 clients', not_run='4 processes need 40000 MB, 13000 MB are to be had'))
    got = {x.split(' | ')[0]: x.split(' | ')[-1] for x in page.splitlines() if x.startswith('| ') and 'per second' in x}
    assert got == {'| mix, 4 clients and a writer: per second': 'check 147, lookup 16, write 0; cores 1 + 0.5; no error, no retry; 7 people; 40 of 1,200 checks; 1 cut at the end |',
                   '| lookup, 1 client: per second': '0; cores 1 + 0.5; errors 3 |',
                   '| check, 4 clients: per second': 'not run: 4 processes need 40000 MB, 13000 MB are to be had |'}


def test_two_cells_never_run_at_once(cell, tmp_path):
    with (tmp_path / 'lock').open('w') as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match='never run two at once'):
            cell('set')
    assert not (tmp_path / 'out.jsonl').exists()
