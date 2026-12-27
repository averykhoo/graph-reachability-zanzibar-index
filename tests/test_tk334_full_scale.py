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

The memory stage, on whole cells (2026-12-26; the other new tests say their own):

* the memory stage runs before the throughput: ``ValueError: 'open' is not in list``; the writes stage does not mark its first write:
  ``not enough values to unpack (expected 1, got 0)``; it loads the store before that write: ``['open', 'reads', 'memory'] == ['open',
  'reads', 'writes', 'memory']``; the peak is not reset before the reads: ``assert ('no' is None)``

The server elsewhere (``tests/server_elsewhere.py``), on a PostgreSQL in a PID namespace of its own, the tests run by a user who cannot read its data:

* the roaring engine allows everything: ``assertion_failed: the write changes no answer``, ``assert (1, [{'phase'...'open', ...}]) == (0, [])``;
  its lookup loses one: ``the two forms of a lookup differ in size``, the same assertion
* the tool measures a server it cannot see: ``Failed: DID NOT RAISE Unreadable``, in the fixture
* the disk of the server is not asked for: ``assert (['start', 'se..., 'idle', ...] == ['start', 'st..._run', 'done']``
* on a server that IS here: the reader never works: ``assert (3, [{'phase'...'open', ...}]) == (0, [])``, no stand-in hides it;
  the server is always taken to be elsewhere: ``Failed: DID NOT RAISE Unreadable``
"""
from __future__ import annotations

import contextlib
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
        stage.work = types.MethodType(fs.Stage.work, stage)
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
            stage.work = types.MethodType(fs.Stage.work, stage)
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
            stage.work = types.MethodType(fs.Stage.work, stage)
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
    stage = types.SimpleNamespace(a=types.SimpleNamespace(op_box=box, slow_s=2.0), calls=0, slow=set(), at=lambda what: None, stmts=types.SimpleNamespace(n=0), sizes={}, found={}, expect=lambda ok, what, **_: ok,
                                  meter=types.SimpleNamespace(now=lambda: None, since=lambda _: dict(server_cpu_s=None, clean=True)), eng=types.SimpleNamespace(dispose=lambda: None),
                                  emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)))
    fs.Stage.ask(stage, 'who can see Y', list('abcd'), call, lambda got: (got, got), int, 3, cap=5)
    r, = [x for x in recs if x['phase'] == 'op']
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


def test_the_three_engines_leave_the_same_records_and_answer_alike(cell, tmp_path, monkeypatch):
    """SABOTAGES (2026-12-26): found.json is not written again after the own-ids reads: ``assert {'what can X see', 'who can see Y'} <= {...}``
    fails; the memory stage asks a lookup in the library's own form: red on ``assertion_failed`` (another answer than the reads).
    TK-363, seen red: "what can X see" is not timed by name: ``assert False`` with the list of the ops.
    TK-363, seen red: the set engine's first lookup is not made on its own: ``assert 0 == ('set' == 'set'``."""
    shapes, runs, calls = {}, {}, {}
    given: list = []                                # what each cell left for its memory stage
    cleaned = fs.Cell.clean_up

    def clean_up(self):
        given.append(json.loads(Path(self.spec['found']).read_text()))
        cleaned(self)
    monkeypatch.setattr(fs.Cell, 'clean_up', clean_up)
    for engine in fs.ENGINES:
        # Nothing here is slow by its own cost; a loaded machine must not make it so (the graph index's group lookup).
        rc, recs = cell(engine, '--slow-s', '600', *(('--clients', '2') if engine == 'graph' else ()))
        assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped', 'not_run')]) == (0, [])
        runs[engine, recs[0]['db']] = recs
        ops = {r['op']: r for r in recs if r['phase'] == 'op'}
        forms = {op if engine == 'set' else f'{op}, own ids' for op in ('who can see Y', 'what can X see')}
        assert forms <= set(given[-1]), (engine, sorted(given[-1]))
        # A record per class of answer size, each with its sizes; the classes are in the order of their sizes.
        for op in forms:
            each = {c: ops[f'{op}, {c}'] for c in fs.CLASSES}
            assert all(r['size_min'] <= r['size_p50'] <= r['size_max'] for r in each.values()), each
            assert each['heavy']['size_p50'] >= each['typical']['size_p50'] >= each['small']['size_p50'], {c: r['size_p50'] for c, r in each.items()}
        # The group questions: a class for each size of group that has any (a tiny site may lack one), and can_view once.
        asked = {r['op'] for r in recs if r['phase'] == 'op' and ', group' in r['op']}
        classed = {f'{op}, {c}' for op in ('check, group', 'what can X see, group', 'what can X see, group, names', 'what can X see, group, names of the bitmap') for c in fs.CLASSES}
        assert {'check, group, heavy', 'what can X see, group, heavy', 'what can X see, group, names, heavy', 'what can X see, group, can_view'} <= asked <= classed | {
            'what can X see, group, can_view'}, asked
        assert all(f'what can X see, names, {c}' in ops for c in fs.CLASSES), sorted(ops)         # by name too, with its own times
        assert [r['phase'] for r in recs].count('warm') == (engine == 'set')
        assert engine != 'set' or next(r for r in recs if r['phase'] == 'warm')['extra_mb'] >= 0
        assert all(r['compared'] for r in recs if r['phase'] == 'mem' and r['op'] in fs.READ_ACTIONS), 'a read copy compared its answer with nothing'
        assert recs[0]['build_cap_s'] == (600 if engine == 'graph' else 900)
        assert not any(r.get('in_reads') for r in recs)
        shapes[engine] = {o.replace(', own ids', '') for o in ops if 'caught up' not in o}
        for r in ops.values():
            assert r['count'] > 0 and r['p50_ms'] > 0 and r['client_cpu_ms'] > 0 and r['answers'] and r['others_cores'] >= 0
            assert (r['server_cpu_ms'] is not None) == (r['ended_cpu_ms'] is not None) == (r['db'] == 'pg')
            assert r['p50_ms'] <= r['mean_ms'] * r['count'] and (r['op'].startswith(('insert', 'delete')) or r['first_max_ms'] >= r['first_p50_ms'] > 0)
            assert r['server_cpu_ms'] is None or engine == 'set' or r['server_cpu_ms'] > 0
            assert engine == 'set' or r['statements_p50'] > 0
            assert not r['op'].startswith(('insert', 'delete')) or (r['wal_bytes'] or 0) > 0 or r['db'] == 'sqlite'
        order = [r['phase'] for r in recs]
        # build, open, reads, writes, one per throughput run, and one for the whole memory stage.
        assert all(order[order.index(x) - 1] == 'idle' for x in ('build', 'open')) and order.count('idle') == 4 + len([1 for x in order if x == 'throughput']) + 1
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
        # Every stage that loads the store records its open: the open stage, the reads, the writes and, once, the memory stage.
        assert [r['of'] for r in recs if r['phase'] == 'open'] == ['open', 'reads', 'writes', 'memory']
        assert all(r['open_s'] > 0 and r['rss_peak_mb'] > 0 for r in recs if r['phase'] == 'open')
        read = next(r for r in recs if r['phase'] == 'memory')
        assert read['reads_why_not'] is None and read['rss_peak_mb'] >= read['reads_peak_mb'] >= read['rss_opened_mb'] > 0 and read['reads_calls'] > 20
        assert read['referee_lookups'] < read['reads_lookups'] <= read['reads_calls'] + read['referee_lookups']
        kinds = [o.removeprefix('insert: ') for o in ops if o.startswith('insert: ')]
        # The first write of the writes stage: the new issue, time and memory of one call.
        first, = [r for r in recs if r['phase'] == 'mem' and r['first']]
        assert first['op'] == 'insert: one new issue' and first['timed'] and first['ms'] > 0 and first['extra_mb'] >= 0 and first['base_mb'] > 0 and first['why_not'] is None
        # The memory stage: after all that is timed, one load, and a copy of its own for every call.
        mem = [r for r in recs if r['phase'] == 'mem' and not r['first']]
        assert order.index('open', order.index('throughput')) > max(i for i, x in enumerate(order) if x == 'throughput') and len({r['pid'] for r in mem}) == len(mem)
        assert {r['op'] for r in mem} == {*fs.READ_ACTIONS, *(f'{h}: {k}' for k in kinds for h in ('insert', 'delete'))}
        assert all(r['why_not'] is None is r['cut'] and r['extra_mb'] >= 0 and r['base_mb'] > 0 and r['ms'] > 0 for r in mem), mem
        calls[engine] = [(r['op'], r['call']) for r in mem]
        assert [r['answer'] for r in mem if r['op'] == 'check'] == [r['size'] for r in mem if r['op'] == 'check'] == [1, 1, 0, 0]
        assert all(r['tuples'] == ops[f"insert: {r['kind']}"]['tuples'] and r['call'] == r['op'].split(':')[0] for r in mem if r['op'].startswith(('insert', 'delete')))
        for r in mem:
            if r['db'] == 'sqlite':
                assert r['server'] is None
            else:
                assert r['server'].get('why_not') == "the server's processes are not on this machine" or r['server']['base_mb'] > 0, r
    assert shapes['set'] == shapes['bitmap'] == shapes['graph']
    # check, expand, who, what (a class each), a group: check (the answers there are), what it can see (a class each) and can_view, the writes.
    assert calls['set'] == calls['bitmap'] == calls['graph'] and len(calls['set']) in (4 + 5 * 3 + k + 3 * n + 1 + 2 * 3 for k in (1, 2) for n in (1, 2, 3)), calls
    assert not list((tmp_path / 'db').iterdir())
    bad, lines = fs.compare(runs)
    assert not bad and len(lines) == 14 and not any('nobody else' in x for x in lines), lines
    page = fs.report(tmp_path / 'out.jsonl')
    assert page.count('NO RECORD') and 'NOT FULL SIZE' in page and 'WRONG' not in page

    # An engine that answers fast and wrong gets no figure: one lookup, one probe of a write.
    recs = runs['bitmap', recs[0]['db']]
    for op in ('what can X see, own ids, heavy', 'insert: one new issue'):
        r = next(r for r in recs if r['phase'] == 'op' and r['op'] == op)
        first = next(iter(r['answers']))
        r['answers'][first] = 'other'
    bad, _ = fs.compare(runs)
    assert bad == {('bitmap', recs[0]['db']): {'what can X see': bad[('bitmap', recs[0]['db'])]['what can X see'], 'insert: one new issue': 'WRONG: 1 of 2 answers differ'}}
    table = '\n'.join(fs.one_table(runs))
    for op in ('what can X see, heavy', 'what can X see, own ids, heavy', 'insert: one new issue', 'delete: one new issue'):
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
    head, _, state = [x.split(' | ') for x in page.split('## Detail')[1].splitlines() if x.startswith('|')][:3]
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


# -- the memory of one call ---------------------------------------------------------- #

def _peaks(code: str, tmp_path: Path) -> list:
    """Runs ``code`` in a process of its own, whose allocator nothing else has touched, and returns what it emitted.
    ``peak(name, call, ...)`` is ``Stage.peak`` itself; ``stage`` also has ``forked``."""
    head = f"""
import contextlib, gc, json, os, signal, time, types
from pathlib import Path
from benchmarks import full_scale as fs
recs = []
def emit(phase, **kw):
    recs.append(dict(kw, phase=phase))
    Path({str(tmp_path / 'recs')!r}).write_text(json.dumps(recs))
stage = types.SimpleNamespace(at=lambda what: Path({str(tmp_path / 'progress')!r}).write_text(what), session=types.SimpleNamespace(rollback=lambda: None),
                              spec=dict(pending={str(tmp_path / 'pending')!r}, progress={str(tmp_path / 'progress')!r}, out={str(tmp_path / 'out')!r}, key={{}}),
                              meter=types.SimpleNamespace(mine=set()), a=types.SimpleNamespace(stage_cap=2.0), wrong=0, stopped=False, emit=emit,
                              expect=lambda ok, what, **_: ok or emit('assertion_failed', where=what))
for name in ('outside_clock', 'forked', 'end_backends'):
    setattr(stage, name, types.MethodType(getattr(fs.Stage, name), stage))
def peak(name, call, why=None, cap=None, **kw):
    whole, got, rec = fs.Stage.peak(stage, dict(op=name, call='one', first=False), call, why, None, cap, **kw)
    if whole:
        emit('mem', **rec)
    return whole
"""
    env = dict(os.environ, PYTHONPATH=f"{bench.ROOT}{os.pathsep}{bench.ROOT / 'src'}")
    got = subprocess.run([sys.executable, '-c', head + code + '\nprint(json.dumps(recs))'], cwd=bench.ROOT, env=env, capture_output=True, text=True)
    assert got.returncode == 0, got.stderr[-1500:]
    return json.loads(got.stdout.splitlines()[-1])


def test_a_call_after_a_bigger_one_still_shows_what_it_needs(tmp_path):
    """The peak is reset before each call, and the allocator hands its free memory back: a freed block of small objects
    that something later in the heap holds down would be used again without any growth.

    SABOTAGES: no ``malloc_trim``: ``[299.8, 0.0, 0.0]``; no reset before each call: ``[299.9, 299.9, 299.9]``."""
    big, one, two = _peaks("""
def many(n):
    x = [bytes(1000) for _ in range(n)]
    pin = bytes(1000)
    del x
    return pin
peak('big', lambda: len(bytearray(b'x') * (300 * 2**20)))
kept = many(150_000)
for _ in range(2):
    peak('small', lambda: many(100_000))
""", tmp_path)
    extra = [r['extra_mb'] for r in (big, one, two)]
    assert 290 < extra[0] < 320 and all(85 < x < 130 for x in extra[1:]), extra
    assert all(r['peak_mb'] - r['base_mb'] == pytest.approx(r['extra_mb'], abs=0.11) and r['why_not'] is None is r['cut'] for r in (big, one, two))
    assert not (tmp_path / 'pending').exists()


def test_garbage_left_before_a_call_is_not_in_its_base(tmp_path):
    """SABOTAGES: ``hand_back`` does not collect: ``assert 173.4 < (60.6 + 20)``."""
    r, after = _peaks("""
def cycles():
    for i in range(100_000):
        a = [bytes(1000)]
        a.append(a)
gc.disable()
held = fs.status_mb('self', 'VmRSS')
cycles()
peak('x', lambda: None)
emit('held', mb=held)
""", tmp_path)
    assert r['base_mb'] < after['mb'] + 20, (r['base_mb'], after['mb'])


def test_a_call_that_is_cut_or_refused_says_the_peak_it_reached(tmp_path):
    """SABOTAGES: a cut call keeps no peak: ``assert peak('cut', lambda: work(80), cap=1.5) is False`` fails in the child; its figure
    loses its "at least": ``assert 'at least 80.1' in '60.6 + 80.1'``."""
    cut, refused = _peaks("""
def work(n):
    x = bytearray(b'x') * (n * 2**20)
    time.sleep(30)
def no():
    x = bytearray(b'x') * (40 * 2**20)
    raise ValueError('too wide')
assert peak('cut', lambda: work(80), cap=1.5) is False
assert peak('refused', no, refusable=True) is False
""", tmp_path)
    assert cut['cut'] == 'cut at 1.5 s' and 75 < cut['extra_mb'] < 100 and refused['cut'] == 'refused: ValueError: too wide' and 35 < refused['extra_mb'] < 60
    assert f"at least {fs.num(cut['extra_mb'])}" in fs.mb_text(cut)


def test_the_time_of_a_call_is_held_against_a_clock_around_it(tmp_path):
    """SABOTAGES: the call is timed in microseconds: ``KeyError: 'ms'`` (the check refuses the record); nothing is held against the
    clock around: ``assert ['said', 'said', 'said'] == ['said', 'sai...rtion_failed']``."""
    recs = _peaks("""
peak('x', lambda: time.sleep(0.3))
for ms in (300.5, 300_000.0, 0.3):
    emit('said', ms=ms)
    stage.outside_clock(ms, 0.3005)
""", tmp_path)
    assert 299 < recs[0]['ms'] < 1500
    assert [r['phase'] for r in recs[1:]] == ['said', 'said', 'assertion_failed', 'said', 'assertion_failed']


def test_memory_is_read_in_mebibytes(tmp_path):
    """SABOTAGE: MB of 1000 kB: ``assert (2048.0, 1.0, None, None) == (2000.0, 1.0, None, None)``."""
    (tmp_path / '7').mkdir()
    (tmp_path / '7' / 'status').write_text('Name:\tx\nVmHWM:\t 2048000 kB\nVmRSS:\t    1024 kB\n')
    assert (fs.status_mb(7, 'VmHWM', tmp_path), fs.status_mb(7, 'VmRSS', tmp_path), fs.status_mb(7, 'VmSwap', tmp_path), fs.status_mb(8, 'VmRSS', tmp_path)) == (2000.0, 1.0, None, None)


def test_a_fork_that_dies_or_overruns_is_recorded_and_the_others_go_on(tmp_path):
    """SABOTAGES: the job runs in the loading process: ``assert (36 > 34 and 1 == 16)``; a connection is carried into the fork:
    ``assert (3, [...]) == (0, [])``; a fork's failure is not recorded: ``assert ([] == ['memory, die...mory, sleeps']``; no cap on a fork:
    ``assert (['memory, dies'] == ['memory, die...mory, sleeps']``."""
    recs = _peaks("""
def die():
    peak('dies', lambda: (bytearray(b'x') * (60 * 2**20), time.sleep(0.4), os.kill(os.getpid(), signal.SIGKILL)))
stage.forked(die, 'memory, dies')
stage.forked(lambda: peak('sleeps', lambda: time.sleep(30)), 'memory, sleeps')
recs.extend(json.loads(x) for x in Path(stage.spec['out']).read_text().splitlines())     # what the parent wrote
emit('state', stopped=stage.stopped, wrong=stage.wrong)
""", tmp_path)
    stops = [r for r in recs if r['phase'] == 'stopped']
    left = {r['op']: r for r in recs if r['phase'] == 'mem'}
    assert [r['stage'] for r in stops] == ['memory, dies', 'memory, sleeps'] and stops[0]['why'] == 'killed by signal 9' and stops[1]['why'] == 'time (limit 2 s)', stops
    assert 55 < left['dies']['extra_mb'] < 80 and left['sleeps']['cut'] == 'the stage did not end it (time (limit 2 s))'
    assert recs[-1] == dict(phase='state', stopped=True, wrong=0) and not (tmp_path / 'pending').exists()


def test_a_fork_shows_no_growth_for_pages_its_parent_had(tmp_path):
    """The code and file pages of the loading process are mapped in the copy before the call, or a call that reads them
    shows megabytes it did not take: a fork drops them, to be faulted in again. 40 MB of a mapped file stand for them.

    SABOTAGE: the copy does not map its parent's pages: ``assert 40.3 < 1.5``."""
    _peaks("""
import mmap
where = stage.spec['out'] + '.pages'
with open(where, 'wb') as f:
    f.write(os.urandom(2**20) * 40)
with open(where, 'rb') as f:
    pages = mmap.mmap(f.fileno(), 0, prot=mmap.PROT_READ)
read = lambda: sum(pages[i] for i in range(0, len(pages), 4096)) and None
read()                                          # resident in the parent
def work():
    peak('nothing', read)
stage.forked(work, 'memory, nothing')
""", tmp_path)
    r, = json.loads((tmp_path / 'recs').read_text())        # what the fork wrote
    assert r['extra_mb'] < 1.5, r


def test_a_memory_stage_that_had_to_be_killed_goes_on_with_the_next_call(tmp_path):
    """SABOTAGES: the stage is not started again after a kill: ``assert (False is True)``."""
    starts, waits = [], []

    def run_stage(stage, cap, **more):
        starts.append(more['from_job'])
        if len(starts) == 1:
            (tmp_path / 'job').write_text('3')
        return len(starts) > 1
    cell = types.SimpleNamespace(spec=dict(job=str(tmp_path / 'job')), idle=lambda: waits.append(1), a=types.SimpleNamespace(stage_cap=1.0), run_stage=run_stage)
    assert fs.Cell.memories(cell) is True and starts == [0, 4] and len(waits) == 2
    starts.clear()
    cell.run_stage = lambda *_, **more: starts.append(more['from_job']) or False       # died while loading: not again and again
    assert fs.Cell.memories(cell) is False and starts == [0]


def _questions() -> dict:
    checks = [(c, ('...', 'user', f'u{n}', 'can_view', 'ticket', f'T{n}')) for n, c in enumerate(('warm', 'reporter', 'reporter', 'level', 'random', 'ghost', 'ghost', 'random'))]
    lookups = [('groupless', 'u9'), ('typical', 'u2'), ('heavy', 'u1'), ('nested', 'u3'), ('heavy', 'u4'), ('ghost', 'ghost0')]
    reverses = [(c, ('can_view', 'ticket', f'T{n}')) for n, c in enumerate(('plain', 'plain', 'level', 'plain'))]
    return dict(checks=checks, lookups=lookups, reverses=reverses)


def test_every_engine_is_asked_the_same_calls_whatever_it_got_through(tmp_path):
    """Chosen from the questions and their answers: no time of an engine is in it, and a box that cut the reads after
    the first few of each kind changes nothing for the lookups.

    SABOTAGES: a person who was not asked yet is preferred: ``assert [('heavy', 'u...pical', 'u2')] == [('heavy', 'u4')]``; the warm-up
    check is asked: ``assert [('warm', 'u0...andom', 'u7')] == [('reporter',...andom', 'u7')]``."""
    qs = _questions()
    yes = {f'... user u{n} can_view ticket T{n}': [int(n < 5), n < 5] for n in range(8)}
    got = lambda action, found: [(label, name) for label, name, _ in fs.read_calls(action, qs, found)]       # noqa: E731
    assert got('what can X see', {}) == got('what can X see', {'what can X see': {'u1': [1, 'x'], 'u2': [1, 'x']}}) == [('heavy', 'u1'), ('typical', 'u2')]
    assert got('who can see Y', {}) == got('expand', {}) == [('plain', 'T0'), ('level', 'T2')]
    assert [(label, name.split()[2]) for label, name in got('check', {'check': yes})] == [('reporter', 'u1'), ('level', 'u3'), ('ghost', 'u5'), ('random', 'u7')]
    assert [name.split()[2] for _, name in got('check', {})] == ['u1', 'u2']


@pytest.mark.parametrize('side, form', [('set', 'who can see Y'), ('bitmap', 'who can see Y, own ids')])
def test_the_memory_stage_asks_the_chosen_question_in_the_app_numbers(side, form, tmp_path, monkeypatch):
    """And holds the answer against the reads': another size, another answer, or the library's own form does not pass.

    SABOTAGES: every job asks the first question: ``assert (['T0', 'T0'] == ['T0', 'T2']``; the lookup is asked in the library's own
    form: ``KeyError: 'size'``; the answer is held against nothing: ``assert ['mem'] == ['mem', 'assertion_failed']``."""
    qs, asked, recs = _questions(), [], []
    answers = {'T0': [2, 'two'], 'T2': [3, 'three']}
    (tmp_path / 'found').write_text(json.dumps({form: answers}))

    class Got:
        def __init__(self, name, ids):
            self.name, self.ids = name, ids
    monkeypatch.setattr(fs, 'size_of', lambda got: answers[got.name][0])
    monkeypatch.setattr(fs, 'answer_of', lambda got: (answers[got.name][1] if got.ids else 'library', 0))
    monkeypatch.setattr(fs, 'own_ids', lambda: 'app')

    def who_can(relation, o_type, name, ids=None):
        asked.append(name)
        return Got(name, ids)
    stage = types.SimpleNamespace(questions=lambda: qs, answered=lambda: json.loads((tmp_path / 'found').read_text()), side=fs.SetSide if side == 'set' else fs.BitmapSide,
                                  obj='ticket', a=types.SimpleNamespace(call_cap=None), emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)),
                                  expect=lambda ok, what, **_: ok or recs.append(dict(phase='assertion_failed')),
                                  peak=lambda info, call, why, server, cap: (True, call(), dict(info)))
    engine = types.SimpleNamespace(who_can=who_can)
    for i in (0, 1):
        fs.Stage.memory_read(stage, engine, 'who can see Y', i, None, None)
    assert asked == ['T0', 'T2'] and [(r['phase'], r['size'], r['call']) for r in recs] == [('mem', 2, 'plain: T0'), ('mem', 3, 'level: T2')]
    answers['T2'] = [3, 'other']                    # the same size, another answer
    recs.clear()
    stage.answered = lambda: {form: {'T0': [2, 'two'], 'T2': [3, 'three']}}
    fs.Stage.memory_read(stage, engine, 'who can see Y', 1, None, None)
    assert [r['phase'] for r in recs] == ['mem', 'assertion_failed']
    stage.answered = lambda: json.loads((tmp_path / 'found').read_text())
    answers['T2'] = [4, 'four']                     # what it answers now is not what the reads got
    recs.clear()
    fs.Stage.memory_read(stage, engine, 'who can see Y', 1, None, None)
    assert [r['phase'] for r in recs] == ['mem', 'assertion_failed']


@pytest.mark.parametrize('half', ['insert', 'delete'])
def test_a_write_refused_half_way_is_taken_back(half):
    """A page restriction is four tuples: the third is refused and the two that are in come out again.

    SABOTAGES: what got in stays in: ``assert (set() == {('a',), ('b',)}``."""
    plan = dict(kind='a page is restricted', wide=True, reps=[dict(ops=[['remove', ['a']], ['remove', ['b']], ['add', ['c']], ['add', ['d']]])])
    inside = {('a',), ('b',)} if half == 'insert' else {('c',), ('d',)}
    start, done, bad, recs = set(inside), [], [], []

    def write(op, raw):
        done.append(op)
        if len(done) == 3:
            raise ValueError('too wide')
        (inside.add if op == 'add' else inside.discard)(raw)
        return len(done)

    def peak(info, call, why, server, cap, refusable):
        with contextlib.suppress(ValueError):
            call()
        return False, None, dict(info, cut='refused: ValueError: too wide')
    engine = types.SimpleNamespace(write=write, store=types.SimpleNamespace(watermark=lambda: 0), session=types.SimpleNamespace(rollback=lambda: None))
    stage = types.SimpleNamespace(stored=lambda raw: raw in inside, emit=lambda phase, **kw: recs.append(kw), a=types.SimpleNamespace(call_cap=None),
                                  expect=lambda ok, what, **_: ok or bad.append(what), peak=peak, write_info=fs.Stage.write_info)
    stage.unmade = types.MethodType(fs.Stage.unmade, stage)
    fs.Stage.memory_write(stage, engine, plan, half, None, None)
    # Either way what is left is what was there before the insert.
    assert inside == {('a',), ('b',)} and not bad, (inside, bad, start)


@pytest.mark.parametrize('broken', ['no permission', 'ignored by the kernel'])
def test_a_peak_that_cannot_be_reset_is_not_measured(broken, tmp_path, monkeypatch):
    """Without the reset VmHWM is the peak of the whole life of the process, and would pass for the call's.

    SABOTAGES (2026-12-26): ``peak_unmeasurable`` returns None without looking: ``assert (None)``; ``reset_peak`` swallows
    the error: ``assert (None)``; a reset that fails later is not heeded: ``assert (60.5, 1.0, None) == (None, None, 'gone meanwhile')``."""
    if broken == 'no permission':
        why = fs.reset_peak(tmp_path / 'nothing' / 'clear_refs')
        assert why and why.startswith('the peak cannot be reset: ') and 'No such file' in why
    else:
        assert fs.peak_unmeasurable() is None
        monkeypatch.setattr(fs, 'reset_peak', lambda: None)
        why = fs.peak_unmeasurable()
        assert why and why.startswith('the kernel does not reset VmHWM')
    r, late = _peaks(f"""
peak('x', lambda: bytearray(2**20), why={why!r})
fs.reset_peak = lambda: 'gone meanwhile'
peak('y', lambda: bytearray(2**20))
""", tmp_path)
    assert (late['base_mb'], late['extra_mb'], late['why_not']) == (None, None, 'gone meanwhile')
    assert (r['base_mb'], r['peak_mb'], r['extra_mb'], r['why_not']) == (None, None, None, why) and fs.mb_text(r) == f'not measured: {why}'


def test_a_call_the_supervisor_has_to_kill_leaves_its_peak(cell, monkeypatch):
    """The stage cannot say anything any more. What it left in ``pending``, and the peak seen before the kill, are recorded;
    the block was freed again, so only the peak (VmHWM) still shows it.

    SABOTAGES (2026-12-26): the supervisor does not read ``pending``: ``assert (False is False and not True)`` (the file is
    still there); it looks at VmRSS in the place of VmHWM: ``assert ('what can X see' == 'what can X see'`` on the last line, the
    record's extra being that of the freed block."""
    child = ("import json, sys, time; from benchmarks import full_scale as fs; fs.reset_peak(); base = fs.status_mb('self', 'VmRSS'); "
             "open(sys.argv[1], 'w').write(json.dumps(dict(op='what can X see', call='heaviest: u1', first=False, base_mb=base, why_not=None))); "
             "x = bytearray(b'x') * (120 * 2**20); del x; time.sleep(60)")

    def spawn(self, stage, n=0, **more):
        err = self.dir / 'err.txt'
        err.write_text('')
        env = dict(os.environ, PYTHONPATH=f"{bench.ROOT}{os.pathsep}{bench.ROOT / 'src'}")
        got = subprocess.Popen([sys.executable, '-c', child, self.spec['pending']], cwd=bench.ROOT, env=env)
        got.err = err
        return got

    def one(self):
        self.target.begin('x')
        self.spec.update(schema=self.target.schema_name, path=str(self.target.path) if self.target.path else None)
        self.boot = self.target.engine()
        self.target.size_mb = lambda eng: 0.0
        assert self.run_stage('memory', 8, 'memory, what can X see') is False and not Path(self.spec['pending']).exists()
        self.boot.dispose()
        self.target.cleanup()
        return 0
    monkeypatch.setattr(fs.Cell, 'spawn', spawn)
    monkeypatch.setattr(fs.Cell, 'run', one)
    _, recs = cell('bitmap')
    assert [r['phase'] for r in recs] == ['stopped', 'mem']
    r = recs[1]
    assert r['op'] == 'what can X see' and r['cut'] == 'the stage did not end it (time)' and 90 < r['extra_mb'] < 140, r


def _status(proc: Path, pid: int, parent: int, title: str, anon: int, shm: int) -> None:
    d = proc / str(pid)
    d.mkdir(exist_ok=True)
    (d / 'status').write_text(f'Name:\tpostgres\nVmRSS:\t{anon + shm + 9} kB\nRssAnon:\t{anon} kB\nRssFile:\t9 kB\nRssShmem:\t{shm} kB\n')
    (d / 'cmdline').write_bytes(title.encode() + b'\0')
    (d / 'stat').write_text(f'{pid} (postgres) S {parent} 0 0\n')


def test_the_memory_of_the_server_is_private_and_of_our_processes_only(tmp_path):
    """Ours: the backend and its parallel worker, born during the call. The shared buffers it touches stand apart. The peak
    is between the first look and the last.

    SABOTAGES: shared pages counted as private: ``assert {'base_mb': 1...b': 20.0, ...} == {'base_mb': 1...b': 20.0, ...}``; the last look
    in the place of the largest, and every process counted as ours, the same, red."""
    proc = tmp_path
    (proc / '1' / 'task' / '1').mkdir(parents=True)
    _status(proc, 101, 1, 'postgres: app db idle', 10 * 1024, 1024)
    _status(proc, 102, 1, 'postgres: other db idle', 70 * 1024, 0)
    s = fs.server_mem.Sampler(1, proc)
    s.begin()
    _status(proc, 101, 1, 'postgres: app db SELECT', 50 * 1024, 21 * 1024)
    _status(proc, 103, 1, 'postgres: parallel worker for PID 101 ', 4 * 1024, 0)
    _status(proc, 104, 1, 'postgres: parallel worker for PID 102 ', 500 * 1024, 0)
    s.look()
    _status(proc, 101, 1, 'postgres: app db idle', 12 * 1024, 21 * 1024)
    got = s.answer({101})
    assert got == dict(base_mb=10.0, peak_mb=54.0, extra_mb=44.0, shared_extra_mb=20.0, looks=3)
    assert s.answer({999}) == dict(why_not='none of our backends was seen')
    assert fs.server_text(got) == '; server 10 + 44 sampled (shared buffers touched +20)'


def test_workers_that_never_lived_together_are_not_added_up(tmp_path):
    """Three parallel workers of one query, one after another, then two at once.

    SABOTAGE: each process's own peak is added up: ``assert 120.0 == 40.0``."""
    proc = tmp_path
    (proc / '1' / 'task' / '1').mkdir(parents=True)
    _status(proc, 101, 1, 'postgres: app db idle', 10 * 1024, 0)
    s = fs.server_mem.Sampler(1, proc)
    s.begin()
    for pid in (103, 104, 105):
        _status(proc, pid, 1, 'postgres: parallel worker for PID 101 ', 40 * 1024, 0)
        s.look()
        shutil.rmtree(proc / str(pid))
        s.look()
    assert s.answer({101})['extra_mb'] == 40.0
    for pid in (106, 107):
        _status(proc, pid, 1, 'postgres: parallel worker for PID 101 ', 40 * 1024, 0)
    assert s.answer({101})['extra_mb'] == 80.0


def test_the_sampler_looks_often_enough(tmp_path):
    """The program itself, for a second: a look every 5 ms is about 200; a busy machine still gives 20.

    SABOTAGE: a look every 0.5 s: ``assert 3 >= 20``."""
    (tmp_path / '1' / 'task' / '1').mkdir(parents=True)
    _status(tmp_path, 101, 1, 'postgres: app db idle', 1024, 0)
    child = subprocess.Popen([sys.executable, '-I', fs.server_mem.__file__, '1', str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    def say(word: str) -> str:
        child.stdin.write(word + '\n')
        child.stdin.flush()
        return child.stdout.readline()
    try:
        assert child.stdout.readline() == 'ready\n' and say('go') == 'going\n'
        time.sleep(1.0)
        assert json.loads(say('stop 101'))['looks'] >= 20
    finally:
        child.stdin.close()
        child.wait()
        child.stdout.close()


def test_a_server_backend_that_works_is_seen_to_grow():
    """On the server of ZANZIBAR_TEST_DSN, when its processes are on this machine; else it must say that it cannot see it.
    Whether they are here is found out without the tool (``tests/server_elsewhere.py``).

    SABOTAGE (2026-12-26): ``ServerPeak`` never starts its sampler: ``assert ('why_not' not in {'why_not': None})``."""
    dsn = rdbms_dsn()
    if not dsn:
        assert fs.ServerPeak(set(), 0.0).why == 'no backend of ours is known'
        assert fs.ServerPeak({2**22 + 1}, 0.0).stop(set()) == dict(why_not="the server's processes are not on this machine")
        return
    from sqlalchemy import create_engine, text
    from tests.server_elsewhere import what_is_here
    born = time.clock_gettime(time.CLOCK_BOOTTIME)
    eng = create_engine(dsn)
    try:
        with eng.connect() as c:
            mine = {c.connection.dbapi_connection.get_backend_pid()}
            server = fs.ServerPeak(mine, born)
            try:
                c.execute(text("set work_mem = '400MB'"))
                server.go()
                c.execute(text("select count(*) from (select repeat(md5(i::text), 4) x from generate_series(1, 700000) i order by 1) t")).scalar_one()
                got = server.stop(mine)
            finally:
                server.close()
    finally:
        eng.dispose()
    if what_is_here(dsn)[0]:
        assert 'why_not' not in got and got['extra_mb'] > 50, got
    else:
        assert got == dict(why_not="the server's processes are not on this machine")


def test_the_summary_says_every_caveat(tmp_path):
    """One table per site and database, on top: p50, p95 and the memory of one call for each engine, marked as the rows are.

    SABOTAGES: no ``~``: ``['1', '2', ...] == ['~1', '~2', ...]`` (and on the write's and the first write's time the same); a wrong
    answer's figure shown: ``['~220,000', '- (n=1)', '20 + 5']``; the smallest of the calls shown, or what was lost left out:
    ``'20 + at least 30 (heavy: u1, cut at 5 s)' != ...``; a fork's time shown: ``KeyError: 'clean'``; the first write's memory taken
    from the fork: ``['~220,000', '- (n=1)', '20 + 8 (insert)']``; the row of many reads from the peak of the load: ``'20 + 79
    (1,234 reads)' != '20 + 43 (1,234 reads)'``; a lookup in the library's own form: ``assert ['1 (repeats ...repeats cut)'] ==
    ['99', '2']``; no tuple count on a row: red on ``'; 3 tuples a time;'``."""
    def op(name, **kw):
        return dict(phase='op', op=name, count=30, p50_ms=1.0, p95_ms=2.0, p99_ms=None, max_ms=4.0, mean_ms=1.0, statements_p50=1, client_cpu_ms=1.0, server_cpu_ms=None, which='repeat',
                    first_p50_ms=5.0, first_max_ms=6.0, size_p50=1, size_max=1, stopped=None, answers={'q': 'a'}, clean=True, **kw)

    def mem(name, extra, **kw):
        return {**dict(phase='mem', op=name, call='heavy: u1', first=False, base_mb=20.0, peak_mb=None if extra is None else 20.0 + extra, extra_mb=extra, why_not=None,
                       cut=None, ms=3.0, size=1, server=None), **kw}
    small, wide, new = 'one person joins a small group', 'a big group gets a project', 'one new issue'
    recs = []
    for e in ('set', 'bitmap'):
        sfx = '' if e == 'set' else ', own ids'
        wrong = {'q': 'b'} if e == 'bitmap' else {'q': 'a'}
        rows = [op('check, allowed'), op(f'what can X see{sfx}', repeats_stopped='after 1 of 2: x'),
                {**op(f'who can see Y{sfx}'), 'which': 'first pass', 'p50_ms': 7.0}, {**op('what can X see'), 'p50_ms': 99.0},
                {**op(f'insert: {small}', tuples=1), 'clean': False}, {**op(f'insert: {wide}', tuples=1), 'count': 3, 'p95_ms': None, 'stopped': 'after 3 of 5: the time box'},
                {**op(f'insert: {new}', tuples=3), 'answers': wrong}, op(f'delete: {small}', tuples=1),
                mem('who can see Y', 1.0), mem('who can see Y', 30.0, cut='cut at 5 s'), mem('who can see Y', None, call='level: T9', cut='the stage did not end it (it died)', size=None),
                mem('check', 2.0, answer=1), mem('check', 9.0, answer=0, call='ghost: q2', size=None, cut='cut at 5 s'),
                mem(f'insert: {small}', 4.0, kind=small, tuples=1, server=dict(base_mb=5.0, extra_mb=6.0, shared_extra_mb=7.0, looks=2)),
                mem(f'insert: {new}', 5.0, kind=new, tuples=3, call='first write after opening', first=True, timed=True, ms=220000.0, clean=False),
                mem(f'insert: {new}', 8.0, kind=new, tuples=3, call='insert'),
                dict(phase='memory', rss_opened_mb=20.0, rss_settled_mb=21.0, rss_peak_mb=99.0, reads_peak_mb=63.0, reads_why_not=None, reads_calls=1234, reads_who=50, reads_see=6, server_mb=None)]
        recs += [dict(engine=e, db='sqlite', **r) for r in rows]
    path = tmp_path / 'r'
    page = _written(path, *recs)
    assert page.index('## Summary') < page.index('## Detail') and page.split('## Summary')[1].count('| operation |') == 1
    head = '| operation |' + page.split('| operation |')[1].split('\n')[0]
    assert 'set engine: p50 ms | set engine: p95 ms | set engine: peak MB, base + extra' in head
    table = {x.split(' | ')[0][2:]: [c.strip(' |') for c in x.split(' | ')[1:]] for x in page.split('## Detail')[0].splitlines() if x.startswith('| ')}
    st, ro, gr = (lambda row, i=i: table[row][3 * i:3 * i + 3] for i in range(3))
    assert st('check (allowed)') == ['1', '2', '20 + 2 (heavy: u1)'] and st('check (refused)')[2] == '20 + at least 9 (ghost: q2, cut at 5 s)'
    assert st('what can X see (a person, bitmap: lookup_bitmap)')[:2] == ['1 (repeats cut)', '2 (repeats cut)'] == ro('what can X see (a person, bitmap: lookup_bitmap)')[:2]    # the own ids form, not the 99
    assert st('who can see Y (a page or task)') == ['7 (FIRST PASS ONLY)', '2 (FIRST PASS ONLY)',
                                                    '20 + at least 30 (heavy: u1, cut at 5 s) (level: T9 the stage did not end it (it died))']
    assert st(f'add ONE tuple, cheap: {small}') == ['~1', '~2', '20 + 4 (heavy: u1); server 5 + 6 sampled (shared buffers touched +7)']
    assert st(f'add ONE tuple, expensive: {wide}')[:2] == ['1 (stopped early)', '- (max 4, n=3) (stopped early)']
    assert st(f'remove ONE tuple, cheap: {small}')[2] == 'no record' and table['add ONE tuple, expensive: ' + wide][6:] == ['not run'] * 3
    first = f'first write after opening: {new} (3 tuples)'
    assert st(first) == ['~220,000', '- (n=1)', '20 + 5'], st(first)     # both of the one call of the writes stage, not the fork's 8
    assert all('WRONG' in c for c in ro(first)), ro(first)
    assert st('peak of the process over many reads') == ['-', '-', '20 + 43 (1,234 reads; lookups among them: 50 who can see Y, 6 what can X see)']
    detail = page.split('## Detail')[1]
    row = next(x for x in detail.splitlines() if x.startswith(f'| insert: {new} |'))
    assert '; 3 tuples a time;' in row and 'WRONG' in row
    row = next(x for x in detail.splitlines() if x.startswith('| memory of one call: who can see Y |'))
    assert row.index('20 + at least 30 MB (heavy: u1, size 1, cut at 5 s)') < row.index('20 + 1 MB (heavy: u1, size 1)') and ' ms' not in row
    row = next(x for x in detail.splitlines() if x.startswith(f'| memory of one call: insert: {new} |'))
    assert '20 + 5 MB (first write after opening, 3 tuples, size 1, ~220,000 ms)' in row.replace(', size 1, ~', ', size 1, ~') and '20 + 8 MB (insert, 3 tuples, size 1)' in row


def test_a_write_the_library_refuses_is_a_result_of_the_memory_stage_too(cell, monkeypatch):
    """The fan-out cap refuses the wide writes of the graph index. The insert's fork records the peak it reached and why;
    the delete's has nothing to delete and says so, and the cell goes on.

    SABOTAGE (2026-12-26): a fork does not catch the refusal: ``assert (3, [{'phase'...'open', ...}]) == (0, [])``."""
    monkeypatch.setenv('ZANZIBAR_MAX_CLOSURE_FANOUT', '25')
    rc, recs = cell('graph')
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    wide = 'a big group gets a project'
    into = [r for r in recs if r['phase'] == 'mem' and r['op'] == f'insert: {wide}']
    out = [r for r in recs if r['phase'] == 'mem' and r['op'] == f'delete: {wide}']
    assert len(into) == len(out) == 1, (into, out)
    assert into[0]['cut'].startswith('refused: ClosureFanoutExceeded') and into[0]['extra_mb'] >= 0 and into[0]['base_mb'] > 0
    assert (out[0]['call'], out[0]['why_not'], out[0]['extra_mb']) == ('nothing to delete', 'the insert was refused: ClosureFanoutExceeded', None)


@pytest.mark.parametrize('clients, loaded', [(1, 2), (2, 3)])
def test_a_throughput_client_is_loaded_once_and_serves_every_window(clients, loaded, cell, monkeypatch):
    """The clients and the writer: without this every window loaded its own, nine processes for two clients.

    SABOTAGE: the clients are loaded again for each window: ``assert (0 == 0 and 3 == 3 and 4 == 2)``."""
    real, spawned = fs.Cell.spawn, []

    def spawn(self, stage, n=0, **more):
        spawned.append(stage)
        return real(self, stage, n, **more)
    monkeypatch.setattr(fs.Cell, 'spawn', spawn)
    rc, recs = cell('bitmap', '--clients', str(clients))
    flow = [r for r in recs if r['phase'] == 'throughput']
    assert rc == 0 and len(flow) == (3 if clients == 1 else 5) and spawned.count('client') == loaded, spawned
    assert all(sum(o['done'] for o in r['ops'].values()) > 0 and not r['wrong'] and not r['errors'] for r in flow), flow


# -- a slow action is run twice, not more --------------------------------------------- #

@pytest.mark.parametrize('costs, rounds, calls, stopped, cut', [
    ([3, 3, 3, 3], 3, 2, 'after 2 of 4', None),
    ([3, 1, 1, 1], 3, 16, None, None),                        # the process's first call does not count
    ([3, 1, 1, 1], 0, 4, None, None),
    ([1, 1, 3, 1], 3, 3, 'after 3 of 4', None),
    ([1, 1, 1, 1, 3], 3, 5, None, 'after 1 of 12'),           # slow only when asked again
    ([1] * 45 + [3], 12, 46, None, 'after 42 of 48'),         # slow late: enough calls for a p95, which is not printed
])
def test_an_action_slower_than_the_limit_is_called_twice_at_most(costs, rounds, calls, stopped, cut, monkeypatch):
    """``--slow-s``: once a call takes longer, two measured calls in all, and no p95.

    SABOTAGES: nothing is slow: ``assert (16, None, None) == (2, 'after 2 of 4', None)``; the process's first call counts:
    ``assert (2, 'after 2 of 4', None) == (16, None, None)``; three calls: ``assert (3, 'after 3 of 4', None) == (2, ...)``; the
    repeats go on: ``assert (16, None, None) == (5, None, 'after 1 of 12')``; the p95 stays: ``assert (not True or (1000.0 is None))``."""
    clock, made, recs = [0], [], []
    monkeypatch.setattr(fs, 'time', types.SimpleNamespace(perf_counter=lambda: clock[0], perf_counter_ns=lambda: clock[0] * 10**9, process_time_ns=lambda: 0))

    def call(q):
        made.append(q)
        clock[0] += costs[min(len(made), len(costs)) - 1]
        return 7
    stage = types.SimpleNamespace(a=types.SimpleNamespace(op_box=1000, slow_s=2.0), calls=0, slow=set(), at=lambda what: None, stmts=types.SimpleNamespace(n=0), sizes={}, found={},
                                  expect=lambda ok, what, **_: ok, meter=types.SimpleNamespace(now=lambda: None, since=lambda _: dict(server_cpu_s=None, clean=True)),
                                  eng=types.SimpleNamespace(dispose=lambda: None), emit=lambda phase, **kw: recs.append(dict(kw, phase=phase)))
    questions = list('abcd')
    fs.Stage.ask(stage, 'check', questions, call, lambda got: (got, got), int, rounds)
    r, = [x for x in recs if x['phase'] == 'op']
    assert [x['phase'] for x in recs].count('not_checked') == int(r['slow'] and rounds > 0)
    said = lambda x: x and x.split(':')[0]                  # noqa: E731
    assert (len(made), said(r['stopped']), said(r['repeats_stopped'])) == (calls, stopped, cut), (made, r)
    assert r['slow'] == (stopped is not None or cut is not None) == ('check' in stage.slow)
    assert not r['slow'] or (r['p95_ms'] is None is r['p99_ms'] and r['count'] <= calls)
    if cut:     # only a repeat was slow: the figures are the first pass's, one slow call does not stand for the action
        assert (r['which'], r['count'], r['p50_ms']) == ('first pass', 4, 1000.0) and 'the first pass is published' in r['repeats_stopped'], r


@pytest.mark.parametrize('engine', ['set', 'bitmap'])
def test_a_cell_whose_actions_are_all_slow_makes_few_calls_and_says_how_many(engine, cell, tmp_path):
    """Every call is over a limit of a microsecond: one call of each lookup and write (class by class), two of each check, no
    window of lookups, and no copy for a lookup in the memory stage: its memory is that of the timed call.

    SABOTAGES: the unmeasured lookups are made all the same:
    ``assert 1 == 0``; the lookup windows run: ``assert ([] == ['lookup, 1 c...and a writer']``; the summary does not say it:
    ``assert ('slow: n=1' in ...``. TK-363, seen red: a slow write is timed twice: ``assert False`` (count 2)."""
    rc, recs = cell(engine, '--slow-s', '0.000001', '--write-reps', '5', '--wide-reps', '5', *(('--opens', '0') if engine == 'set' else ()))
    assert [r['of'] for r in recs if r['phase'] == 'open'] == ([] if engine == 'set' else ['open']) + ['reads', 'writes', 'memory']
    said = {r['what'].split(':')[0] for r in recs if r['phase'] == 'not_checked'}
    assert {*fs.LOOKUPS, 'what can X see'} <= said and 'check against "what can X see"' not in said, said
    assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped')]) == (0, [])
    ops = {r['op']: r for r in recs if r['phase'] == 'op'}
    reads = {o: r for o, r in ops.items() if not o.startswith(('insert', 'delete', 'check, caught'))}
    assert all(r['slow'] and r['p95_ms'] is None for r in reads.values()), reads
    # A check is made twice at most (and once more for the process's first call), a lookup once, class by class.
    assert all(r['count'] <= 3 if o.startswith('check') else r['count'] == 1 for o, r in reads.items()), {o: r['count'] for o, r in reads.items()}
    writes = {o: r for o, r in ops.items() if o.startswith(('insert', 'delete'))}
    assert all(r['slow'] and r['count'] == 1 and r['stopped'].startswith('after 1 of 5') for r in writes.values()), writes
    assert next(r for r in recs if r['phase'] == 'memory')['referee_lookups'] == 1       # the nobody
    mem = [r for r in recs if r['phase'] == 'mem' and not r['first']]
    timed = [r for r in mem if r.get('in_reads')]
    # One for each class of each lookup, from its timed call, and no copy beside them.
    groups = sum(r['op'] == 'what can X see, group' for r in mem)
    each = [*(op for op in ('expand', 'who can see Y', 'what can X see', 'what can X see, names', 'what can X see, names of the bitmap') for _ in fs.CLASSES),
            *['what can X see, group', 'what can X see, group, names', 'what can X see, group, names of the bitmap'] * groups, 'what can X see, group, can_view']
    held = [r['op'] for r in mem if r['op'] in fs.LOOKUPS]             # the two forms of a lookup are not timed in one order
    assert groups and [r['op'] for r in timed if r['op'] in fs.LOOKUPS] == held and sorted(held) == sorted(each), mem
    assert all(r['extra_mb'] >= 0 and r['base_mb'] > 0 and r['ms'] > 0 and r['call'].endswith(', in its timed call') for r in timed), timed
    assert {r['pid'] for r in timed}.isdisjoint(r['pid'] for r in mem if not r.get('in_reads'))
    assert [r['op'] for r in mem].count('check') in (1, 2)      # checks: one of each answer the reads got to
    flow = {r['what']: r for r in recs if r['phase'] == 'throughput'}
    assert [w for w, r in flow.items() if r.get('not_run')] == ['lookup, 1 client', 'mix, 1 client and a writer'] and not flow['check, 1 client'].get('not_run'), flow
    page = fs.report(tmp_path / 'out.jsonl')
    assert 'slow: n=1' in page.split('## Detail')[0] and 'one is made at most' in page and 'two are made at most' in page and 'in its timed call' in page


def test_of_a_slow_lookup_the_heavy_person_is_asked_and_the_first_object_of_each_kind_comes_first():
    """SABOTAGE: the groupless person first: ``assert ['u9', ...] == ['u1', 'u2']``; two checks of each answer all the same:
    ``('level', 'u3') != ('ghost', 'u5')``."""
    qs = _questions()
    assert [u for _, u in fs.question_lists(qs)[2][:2]] == ['u1', 'u2']
    assert [q[1][2] for q in fs.question_lists(qs)[1]] == ['T0', 'T2', 'T1', 'T3']
    assert [name for _, name, _ in fs.read_calls('what can X see', qs, {})] == ['u1', 'u2']
    yes = {f'... user u{n} can_view ticket T{n}': [int(n < 5), n < 5] for n in range(8)}
    assert [(kind, name.split()[2]) for kind, name, _ in fs.read_calls('check', qs, {'check': yes, 'slow': ['check']})] == [('reporter', 'u1'), ('ghost', 'u5')]


# -- what the report calls a failure ------------------------------------------------- #

def test_the_answer_digests_hold_the_content_not_the_size():
    """SABOTAGE (2026-12-26): the digest takes the lengths: ``assert 'f0...' != 'f0...'``, the same for two answers."""
    def got(ids, out=(), every=False):
        return types.SimpleNamespace(unmapped=None, covers_all=every, bitmap=lambda: set(ids), excluded_bitmap=lambda: set(out))
    assert fs.answer_of(got([1, 2]))[0] != fs.answer_of(got([1, 3]))[0] and fs.answer_of(got([1, 2]))[1] == 2
    assert fs.answer_of(got([], [4], True))[0] != fs.answer_of(got([], [5], True))[0]
    assert fs.answer_of(got([1]))[0] != fs.answer_of(got([1], every=True))[0]
    assert fs.answer_of(got([2, 1])) == fs.answer_of(got([1, 2]))
    keys = lambda *k: types.SimpleNamespace(markers=[], excluded_keys=[], keys=[('user', x, '...') for x in k])        # noqa: E731
    assert fs.expand_answer(keys('a', 'b'))[0] != fs.expand_answer(keys('a', 'c'))[0]


def test_the_referees_see_a_person_who_is_given_too_much(tmp_path):
    """SABOTAGE (2026-12-26): the comparison with ``check`` is removed: ``assert [] == ['check and "what can X see" disagree', ...]``."""
    recs: list = []

    class Sees(_Got):
        def bitmap(self):
            return {fs.OWN}
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)), _engine(can_see=lambda user, obj, ids=None: _Got() if user == 'ghost0' else Sees()))
    stage.ask = lambda op, questions, call, *a, name=str, **kw: [(call(q), name(q))[1] for q in questions]
    fs.Stage.reads(stage)
    assert {r['where'] for r in recs if r['phase'] == 'assertion_failed'} == {'check and "what can X see" disagree'}, recs


def test_a_repeat_with_another_answer_is_a_failure():
    """SABOTAGE (2026-12-26): not compared: ``assert 'assertion_failed' in ['op']``."""
    recs, made = [], []
    stage = _reads_stage(Path('.'), lambda phase, **kw: recs.append(dict(kw, phase=phase)), None)
    stage.ask('expand', ['a'], lambda q: made.append(q) or len(made), lambda got: (got, got), int, 1)
    assert 'assertion_failed' in [r['phase'] for r in recs]


@pytest.mark.parametrize('broken, said', [
    (None, None), ('answer', 'WRONG: 1 of 1 answers differ'), ('own check', 'a client got another answer'),
    ('exit 1', 'ended with a failed check'), ('questions', 'asked different questions')])
def test_a_wrong_answer_makes_the_report_red(broken, said, tmp_path, monkeypatch, capsys):
    """SABOTAGE (2026-12-26): ``report-full`` returns 0 whatever it prints: ``assert (0, ...) == (1, ...)`` in the four broken cases."""
    def cell(engine):
        answer = 'b' if broken == 'answer' and engine == 'bitmap' else 'a'
        return [dict(engine=engine, db='sqlite', phase='seed', counts={}, settings={}, questions_sha='s2' if broken == 'questions' and engine == 'set' else 's1'),
                dict(engine=engine, db='sqlite', phase='op', op='check, allowed', count=0, stopped='x', answers={'q': answer}),
                *([dict(engine=engine, db='sqlite', phase='assertion_failed', where='a client got another answer than one process alone')] if broken == 'own check' and engine == 'set' else []),
                dict(engine=engine, db='sqlite', phase='not_checked', what='the thing', why='it is slow'),
                dict(engine=engine, db='sqlite', phase='done', rc=1 if broken == 'exit 1' and engine == 'set' else 0)]
    _written(tmp_path / 'r', *cell('set'), *cell('bitmap'))
    monkeypatch.setattr(sys, 'argv', ['bench', '--mode', 'report-full', '--out', str(tmp_path / 'r')])
    rc = bench.main()
    page = capsys.readouterr().out
    assert rc == int(broken is not None), page.split('## Summary')[0][-600:]
    assert 'Not checked: Jira, f=1: set engine, sqlite: the thing: it is slow' in page
    assert (said in page) if said else '**FAILED**' not in page


# -- a rerun, what is left behind, and the graph index recorded once ------------------- #

def test_a_finished_cell_is_not_run_again_and_leftovers_are_printed_not_deleted(cell, tmp_path, capsys):
    """SABOTAGES (2026-12-26): a finished cell is not looked for: ``assert [{'phase': 'start', ...}, ...] == []``; the options are not
    in the signature: ``assert [] != []`` (the changed option is skipped too); leftovers are not looked for: red on ``[leftover``;
    what is printed is also removed: red on ``assert stale.exists()``."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import NullPool
    cache, stale = tmp_path / 'seeds', tmp_path / 'db' / 'full-stale'
    stale.mkdir(parents=True)
    (stale / 'x.sqlite').write_bytes(b'x' * 2**20)
    cache.mkdir()
    (cache / 'gone.sqlite.partial').write_bytes(b'x')
    dsn, name = rdbms_dsn(), f'tk334_left_{os.getpid()}_{time.time_ns()}'
    admin = create_engine(dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool) if dsn else None
    if admin is not None:
        with admin.connect() as c:
            c.execute(text(f'create database {name}'))
    try:
        rc, first = cell('set', '--seed-cache', str(cache))
        assert rc == 0 and first
        said = capsys.readouterr().out
        assert f'[leftover, not deleted] directory {stale} (1 MB)' in said and 'gone.sqlite.partial' in said, said[:600]
        assert dsn is None or f'[leftover, not deleted] database {name}' in said
        kept = json.loads(next(cache.glob('*.json')).read_text())['database']
        rc, recs = cell('set', '--seed-cache', str(cache))
        said = capsys.readouterr().out
        assert (rc, recs) == (0, []) and '[not run] already finished' in said, said
        assert not any(kept in line for line in said.splitlines() if line.startswith('[leftover'))      # a saved seed is not a leftover
        assert stale.exists() and (cache / 'gone.sqlite.partial').exists()
        for more in (('--again',), ('--lookup-reps', '2')):
            rc, recs = cell('set', '--seed-cache', str(cache), *more)
            assert rc == 0 and recs, more
        if admin is not None:
            with admin.connect() as c:
                assert c.execute(text('select count(*) from pg_database where datname = :n'), dict(n=name)).scalar_one() == 1
    finally:
        if admin is not None:
            with admin.connect() as c:
                c.execute(text(f'drop database {name}'))
                for x in [json.loads(m.read_text())['database'] for m in cache.glob('*.json')]:
                    c.execute(text(f'drop database {x} with (force)'))


@pytest.mark.parametrize('rc, stops, skipped', [(0, [], True), (1, [], False), (3, [('build', 'time (limit 600 s)')], True), (3, [('seed', 'time (limit 9 s)')], False),
                                                (3, [('reads', 'free memory of the machine (floor 1000 MB)')], False), (None, [], False)])
def test_only_a_cell_that_finished_is_skipped(rc, stops, skipped, tmp_path, monkeypatch):
    """SABOTAGE (2026-12-26): any last record will do: ``assert True is False`` for the run that ended without a word."""
    monkeypatch.setattr(fs, 'run_signature', lambda a: 'sig')
    recs = [dict(phase='start', sig='sig'), *(dict(phase='stopped', stage=a, why=b) for a, b in stops), *([] if rc is None else [dict(phase='done', rc=rc)])]
    (tmp_path / 'r').write_text(''.join(json.dumps(dict(run='1', **r)) + '\n' for r in recs))
    assert (fs.already(types.SimpleNamespace(out=str(tmp_path / 'r'), backend='set')) is not None) == skipped


def test_the_graph_index_is_recorded_as_not_built_once(cell, tmp_path, capsys):
    """The other sites are not tried, and the report says so in their columns.

    SABOTAGES (2026-12-26): every site is tried: ``assert (3, [...]) == (0, [])``; the report does not say it: red on ``recorded once``;
    a longer limit is not another try: ``assert (0 == 3)``."""
    cache = tmp_path / 'seeds'
    assert cell('bitmap', '--seed-cache', str(cache))[0] == 0                                          # the seed, with time enough
    rc, recs = cell('graph', '--seed-cache', str(cache), '--build-cap', '0.05')
    assert rc == 3 and [r['stage'] for r in recs if r['phase'] == 'stopped'] == ['build']
    capsys.readouterr()
    rc, recs = cell('graph', '--seed-cache', str(cache), '--build-cap', '0.05', '--world', 'confluence')
    assert (rc, recs) == (0, []) and 'recorded once as not built (jira, run' in capsys.readouterr().out
    assert cell('bitmap', '--seed-cache', str(cache), '--world', 'confluence', '--restricted-share', '0.5')[0] == 0
    page = fs.report(tmp_path / 'out.jsonl')
    for part in page.split('## Detail'):                # the summary's table and the detail's
        confluence = part.split('### Confluence')[1]
        assert 'recorded once as not built (Jira, f=0.0002)' in confluence, confluence[:900]
    rc, recs = cell('graph', '--seed-cache', str(cache), '--build-cap', '0.06', '--world', 'confluence')  # a longer limit is another try
    assert rc == 3 and recs
    if rdbms_dsn():
        from sqlalchemy import create_engine, text
        from sqlalchemy.pool import NullPool
        with create_engine(rdbms_dsn(), isolation_level='AUTOCOMMIT', poolclass=NullPool).connect() as c:
            for x in [json.loads(m.read_text())['database'] for m in cache.glob('*.json')]:
                c.execute(text(f'drop database {x} with (force)'))


@pytest.mark.parametrize('every', [None, 0.2])
def test_the_sampler_looks_as_seldom_as_it_is_told(every, tmp_path, monkeypatch):
    """And a timed call is told ``TIMED_LOOK``: every 5 ms the sampler slowed the call it watched.

    SABOTAGES (2026-12-26): the period is ignored: ``assert 172 < 15``; the timed call is sampled like a copy's: ``assert [0.005] == [0.05]``;
    no ``go`` before the call: ``assert [] == [0.05]``."""
    (tmp_path / '1' / 'task' / '1').mkdir(parents=True)
    child = subprocess.Popen([sys.executable, '-I', fs.server_mem.__file__, '1', str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline() == 'ready\n'
        child.stdin.write(f"go{'' if every is None else f' {every}'}\n")
        child.stdin.flush()
        child.stdout.readline()
        time.sleep(1.0)
        _status(tmp_path, 101, 1, 'postgres: app db idle', 10, 10)
        (tmp_path / '1' / 'task' / '1' / 'children').write_text('101')
        time.sleep(0.5)
        child.stdin.write('stop 101\n')
        child.stdin.flush()
        looks = json.loads(child.stdout.readline())['looks']
    finally:
        child.stdin.close()
        child.wait()
        child.stdout.close()
    assert looks < 15 if every else looks > 40, looks
    went: list = []
    stage = _reads_stage(tmp_path, lambda *a, **k: None, None)
    stage.target.kind, stage.sampler = 'pg', types.SimpleNamespace(go=went.append)
    stage.arm()
    assert went == [fs.TIMED_LOOK] == [0.05]


# -- a slow lookup, and the memory of its timed call ----------------------------------- #

class _Got:
    """An empty answer of any read."""
    covers_all = unmapped = False
    markers = keys = excluded_keys = ()

    def bitmap(self):
        return set()
    excluded_bitmap = bitmap


def _engine(**more):
    empty = lambda *_, **__: _Got()     # noqa: E731
    return types.SimpleNamespace(**{**dict(check=lambda *_: False, expand=empty, who_can=empty, can_see=empty, names=empty, bitmap_names=empty, catch_up=lambda: None), **more})


def _reads_stage(tmp_path: Path, emit, engine, side=fs.BitmapSide, opened=None):
    """A ``Stage`` over a stand-in engine, with its own ``ask``, ``arm`` and ``armed``."""
    qs = dict(_questions(), objects=4)
    stage = types.SimpleNamespace(
        a=types.SimpleNamespace(check_rounds=1, lookup_reps=1, call_cap=None, scale=0.01, seed=1, op_box=100.0, slow_s=100.0), side=side, obj='ticket', prefix='T',
        questions=lambda: qs, connect=lambda: None, at=lambda what: None, opened=opened or (lambda session: engine), sizes={}, found={}, slow=set(), calls=0, lookups={},
        spec=dict(found=str(tmp_path / 'found'), known=str(tmp_path / 'known')), stmts=types.SimpleNamespace(n=0), eng=types.SimpleNamespace(dispose=lambda: None),
        target=types.SimpleNamespace(kind='sqlite'), high=0.0, sampler=None, refused=[], unmeasurable=None, born=0.0, emit=emit,
        meter=types.SimpleNamespace(mine=set(), now=lambda: None, since=lambda _: dict(server_cpu_s=None, clean=True)),
        expect=lambda ok, what, **_: ok or emit('assertion_failed', where=what))
    for name in ('ask', 'arm', 'armed', 'outside_clock', 'first_lookup', 'referee_who', 'group_reads', 'same_sizes'):
        setattr(stage, name, types.MethodType(getattr(fs.Stage, name), stage))
    return stage


@pytest.mark.parametrize('costs, calls', [([3, 3, 3, 3], 1), ([1, 3, 1, 1], 2)])
def test_a_slow_lookup_is_asked_once(costs, calls, monkeypatch):
    """Where a check is asked twice. A lookup found slow at its second question has two calls behind it, and no third.

    SABOTAGE (2026-12-26): a lookup is asked twice like the rest: ``assert (2 == 1``."""
    clock, made, recs = [0], [], []
    monkeypatch.setattr(fs, 'time', types.SimpleNamespace(perf_counter=lambda: clock[0], perf_counter_ns=lambda: clock[0] * 10**9, process_time_ns=lambda: 0))

    def call(q):
        made.append(q)
        clock[0] += costs[min(len(made), len(costs)) - 1]
        return 7
    stage = _reads_stage(Path('.'), lambda phase, **kw: recs.append(kw), None)
    stage.a.slow_s, stage.a.op_box, stage.calls = 2.0, 1000, 1
    stage.ask('what can X see', list('abcd'), call, lambda got: (got, got), int, 3)
    r, = [x for x in recs if 'count' in x]
    assert len(made) == calls == r['count'] and r['stopped'].startswith(f'after {calls} of 4') and 'one is made at most' in r['stopped'], (made, r)


def test_the_memory_of_a_slow_lookup_is_that_of_its_timed_call(tmp_path):
    """The peak is reset just before the call, and the collection stands outside its time. A cut call keeps its peak and
    makes its action slow, so that no copy repeats it; a call of an action that is not slow leaves no record.

    SABOTAGES (2026-12-26): no reset before the call: ``assert 80 < 299.9 < 130``; the collection is inside the time: ``assert 4361.7 < 3000`` (2026-12-27);
    a cut call does not mark the action: ``assert 'who can see Y' in set()``; recorded whether slow or not: ``assert 3 == 2``."""
    recs = _peaks(f"""
import time
from tests import test_tk334_full_scale as t
def alloc(mb):
    x = bytearray(b'x') * (mb * 2**20)
def cycles():
    for i in range(100_000):
        a = [bytes(1000)]
        a.append(a)
real = fs.hand_back
fs.hand_back = lambda: (time.sleep(4), real())         # far above what 100 MB takes on a loaded machine (0.6 s seen)
stage = t._reads_stage(Path({str(tmp_path)!r}), emit, None)
gc.disable()
alloc(300)                                          # the peak of the process's life
cycles()
stage.calls, stage.a.slow_s = 1, 1e-9
kw = dict(answer=lambda got: (0, 0), size=lambda got: 0, rounds=0, name=lambda q: q[1])
stage.ask('what can X see', [('heavy', 'u1')], lambda q: alloc(100), memory={{'u1': 'heavy'}}, **kw)
stage.a.slow_s = 0.5
stage.ask('who can see Y', [('x', 'T0')], lambda q: (alloc(60), time.sleep(30)), memory={{'T0': 'x'}}, cap=1.0, **kw)
emit('slow', ops=sorted(stage.slow))
stage.a.slow_s = 100.0
stage.ask('expand', [('x', 'T0')], lambda q: None, memory={{'T0': 'x'}}, **kw)
""", tmp_path)
    mem = [r for r in recs if r['phase'] == 'mem']
    assert 'who can see Y' in next(r for r in recs if r['phase'] == 'slow')['ops']
    assert len(mem) == 2, mem
    one, cut = mem
    assert (one['op'], one['call'], one['cut']) == ('what can X see', 'heavy: u1, in its timed call', None) and 80 < one['extra_mb'] < 130, one
    assert one['ms'] < 3000 and one['timed'] and one['in_reads'], one
    assert cut['cut'] == 'cut at 1 s' and 40 < cut['extra_mb'] < 90 and cut['size'] is None, cut


@pytest.mark.parametrize('where', ['check', 'ghost'])
def test_the_peak_over_many_reads_is_the_reads_own_and_taken_before_garbage_is_collected(where, tmp_path):
    """Not the load's, which is bigger here. A peak before the lookups' resets is kept, and one in the very last call shows.

    SABOTAGES (2026-12-26): not reset after the load: ``assert 140 < 300.0 < 200`` (both cases); taken after the collection, as what is
    then resident: ``assert 140 < 0.0 < 200`` (the last call); the resets of the lookups lose what was before: ``assert 140 < 0.0 < 200``."""
    recs = _peaks(f"""
from tests import test_tk334_full_scale as t
def alloc(mb):
    x = bytearray(b'x') * (mb * 2**20)
once = []
def big():
    if not once:
        once.append(alloc(150))
def check(*q):
    if {where!r} == 'check':
        big()
    return False
def can_see(user, obj, ids=None):
    if user == 'ghost0' and {where!r} == 'ghost':
        big()
    return t._Got()
engine = t._engine(check=check, can_see=can_see)
stage = t._reads_stage(Path({str(tmp_path)!r}), emit, engine, opened=lambda s: (alloc(300), engine)[1])
fs.Stage.reads(stage)
""", tmp_path)
    r, = [r for r in recs if r['phase'] == 'memory']
    assert not [x for x in recs if x['phase'] == 'assertion_failed']
    assert 140 < r['reads_peak_mb'] - r['rss_opened_mb'] < 200, r


@pytest.mark.parametrize('side, slow', [(fs.SetSide, []), (fs.SetSide, ['what can X see']), (fs.BitmapSide, []),
                                        (fs.BitmapSide, ['what can X see, own ids', 'what can X see'])])
def test_the_referees_judge_the_timed_answers_in_the_app_numbers_at_full_size(side, slow, tmp_path):
    """Every person asked, at any size and however slow the lookup: the answer that was timed is held against ``check``,
    and only the nobody is looked up again. The roaring engine's answer in the library's numbers is not judged.

    SABOTAGES (2026-12-26): the set engine is left out above f=0.1, or a slow lookup is left out: ``ValueError: 'referee u1'
    is not in list``; the library's form is kept: ``assert ['u1', 'u1', ...1', 'u2', ...] == ['u1', 'u1', ...2', 'u2', ...]``."""
    recs, calls, checked = [], [], []

    class Library(_Got):
        def bitmap(self):
            return {fs.OWN}

    def can_see(user, obj, ids=None):
        calls.append(user)
        return _Got() if ids is not None or side is fs.SetSide else Library()
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)),
                         _engine(can_see=can_see, check=lambda *q: bool(checked.append(q[2]))), side=side)
    stage.a.scale = 1.0
    stage.at = lambda what: checked.append(what)
    stage.ask = lambda op, questions, call, *a, name=str, **kw: [(call(q), name(q))[1] for q in questions]
    stage.slow = set(slow)
    fs.Stage.reads(stage)
    r, = [r for r in recs if r['phase'] == 'memory']
    people = [u for _, u, *_ in fs.question_lists(_questions())[2]]
    timed = len(people) * (1 if side is fs.SetSide else 2) + (side is fs.SetSide)       # the set engine's first lookup
    refereeing = checked[checked.index(f'referee {people[0]}'):]
    assert [u for u in refereeing if u in people] == [u for person in people for u in [person] * 4], r      # 4 objects in all
    assert (r['referee_lookups'], len(calls), r['reads_see']) == (1, timed + 1, 1), r
    assert not [x for x in recs if x['phase'] in ('not_checked', 'assertion_failed')], recs


def test_the_referees_draw_from_what_was_allowed_too(tmp_path):
    """One wrongly allowed object among a million others: a draw over all of them would miss it.

    SABOTAGE (2026-12-26): only the draw over all objects: ``assert set() == {'check and "what can X see" disagree'}``."""
    recs: list = []

    class One(_Got):
        def bitmap(self):
            return {fs.OWN + 7}
    stage = _reads_stage(tmp_path, lambda phase, **kw: recs.append(dict(kw, phase=phase)), _engine(can_see=lambda user, obj, ids=None: _Got() if user == 'ghost0' else One()))
    qs = dict(stage.questions(), objects=10**6)
    stage.questions = lambda: qs
    stage.ask = lambda op, questions, call, *a, name=str, **kw: [(call(q), name(q))[1] for q in questions]
    fs.Stage.reads(stage)
    assert {r['where'] for r in recs if r['phase'] == 'assertion_failed'} == {'check and "what can X see" disagree'}, recs


@pytest.mark.parametrize('slow, held_back', [('what can X see, own ids', False), ('what can X see', True)])
def test_the_lookup_windows_judge_the_form_the_clients_call(slow, held_back, tmp_path):
    """SABOTAGE (2026-12-26): every form whose name begins so counts: ``assert ['lookup, 1 client', ...] == []`` in the first case."""
    (tmp_path / 'known').write_text('[]')
    (tmp_path / 'out').write_text(json.dumps(dict(phase='op', op=slow, slow=True, run='r')) + '\n')
    ran, said = [], []
    cell = types.SimpleNamespace(a=types.SimpleNamespace(clients=1, slow_s=2.0), spec=dict(known=str(tmp_path / 'known'), out=str(tmp_path / 'out')), key=dict(run='r'),
                                 window=lambda what, roles: ran.append(what) or True, emit=lambda phase, **kw: said.append(kw['what']), drop=lambda numbers: None,
                                 writer_idle=lambda: None)
    assert fs.Cell.throughputs(cell) is True
    lookups = ['lookup, 1 client', 'mix, 1 client and a writer']
    assert (ran, said) == ((['check, 1 client'], lookups) if held_back else (['check, 1 client', *lookups], []))


@pytest.mark.parametrize('side, slow', [(fs.SetSide, 'what can X see'), (fs.BitmapSide, 'what can X see, own ids'), (fs.BitmapSide, 'what can X see')])
def test_one_write_warms_the_loading_process_before_the_write_copies(side, slow, tmp_path, monkeypatch):
    """The read copies come first, from the store as loaded; then one write, put in and taken back; then the write copies.
    No copy for a lookup whose own-numbers form is slow.

    SABOTAGES (2026-12-26): no warm write: ``assert [...] == [..., 'add', 'remove', ...]`` fails; a slow lookup is copied all the same:
    the same, with its two calls."""
    order: list = []
    qs = dict(_questions(), writes=[dict(kind='one', reps=[dict(ops=[['add', ['a']]])])])
    session = types.SimpleNamespace(rollback=lambda: None)
    monkeypatch.setattr(fs, 'Session', lambda eng: contextlib.nullcontext(session))
    monkeypatch.setattr(fs, 'peak_unmeasurable', lambda: None)
    monkeypatch.setattr(fs.gc, 'freeze', lambda: None)
    engine = types.SimpleNamespace(write=lambda op, raw: order.append(op))
    stage = types.SimpleNamespace(connect=lambda: types.SimpleNamespace(dispose=lambda: None), questions=lambda: qs, answered=lambda: dict(slow=[slow]), side=side,
                                  spec=dict(job=str(tmp_path / 'job'), out=str(tmp_path / 'out'), key=dict(run='r')), a=types.SimpleNamespace(call_cap=None),
                                  at=lambda what: None, emit=lambda phase, **kw: None, opened=lambda s: engine, meter=types.SimpleNamespace(close=lambda: None), stored=lambda raw: True,
                                  forked=lambda work, name: order.append(name))
    stage.warm = types.MethodType(fs.Stage.warm, stage)
    stage.first_lookup = lambda e, who, record: order.append('first lookup')
    stage.questions = lambda: qs
    fs.Stage.memory(stage)
    skipped = not (side is fs.BitmapSide and slow == 'what can X see')
    reads = [f'memory, {a}' for a in ['check'] * 2 + ['expand'] * 2 + ['who can see Y'] * 2 + ['what can X see'] * (0 if skipped else 2) + ['what can X see, names'] * 2 + ['what can X see, names of the bitmap'] * 2]
    first = ['first lookup'] * (side is fs.SetSide)     # and the set engine has its view before any copy
    assert order == [*first, *reads, 'add', 'remove', 'memory, insert: one', 'memory, delete: one']


def test_the_peak_of_the_first_write_is_reset_just_before_it(tmp_path):
    """Or it is the peak of the whole life of the process, the load of the store among it.

    SABOTAGE (2026-12-26): not reset: ``assert 40 < 299.9 < 80``."""
    recs = _peaks("""
def alloc(mb):
    x = bytearray(b'x') * (mb * 2**20)
alloc(300)
inside, tokens = set(), []
def write(op, raw):
    (inside.add if op == 'add' else inside.discard)(raw)
    alloc(50)
    tokens.append(1)
    return len(tokens)
e = types.SimpleNamespace(write=write, check=lambda *q: bool(inside), pairs=lambda mark=None: None, session=types.SimpleNamespace(rollback=lambda: None))
nothing = lambda *a: None
stage.a = types.SimpleNamespace(slow_s=100.0, op_box=100.0)
stage.unmeasurable, stage.first_write, stage.side, stage.stmts = None, True, fs.SetSide, types.SimpleNamespace(n=0)
stage.missing = lambda *a: []
stage.meter = types.SimpleNamespace(wal=nothing, snapshot=nothing, share=lambda a, b: None, now=nothing, since=lambda a: dict(clean=True, load=0, others_cores=0))
for name in ('write', 'written'):
    setattr(stage, name, types.MethodType(getattr(fs.Stage, name), stage))
stage.write(e, dict(kind='one', wide=False, target='t', reps=[dict(ops=[['add', ['a']]], probes=[[1]])]), 0)
""", tmp_path)
    r, = [r for r in recs if r['phase'] == 'mem']
    assert not [x for x in recs if x['phase'] == 'assertion_failed'] and r['first'] and 40 < r['extra_mb'] < 80, recs


def test_a_killed_copy_takes_its_server_backend_with_it(tmp_path):
    """A statement of a killed client goes on in the server, with its locks, and the next copy would wait for them. On
    SQLite only that the parent asks for it; with a server, that the lock is free and no backend is left.

    SABOTAGES (2026-12-26): not asked: ``assert [] == ['ended']``; asked also after a copy that ended whole: ``assert ['ended', 'ended'] == ['ended']``;
    the backends are not ended (PostgreSQL): ``assert (1, False) == (0, True)``."""
    dsn = rdbms_dsn()
    name = f'tk334-fork-{os.getpid()}-{time.time_ns()}'
    recs = _peaks(f"""
import time
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
dsn = {dsn!r}
os.environ['PGAPPNAME'] = {name!r}
eng = create_engine(dsn, poolclass=NullPool) if dsn else None
def work():
    if eng is None:
        time.sleep(30)
    with eng.connect() as c:
        c.execute(text('select pg_advisory_xact_lock(3340334)'))
        c.execute(text('select pg_sleep(30)'))
stage.target = types.SimpleNamespace(kind='pg' if dsn else 'sqlite', dsn=dsn)
real = stage.end_backends
stage.end_backends = lambda: (emit('ended'), real())
Path(stage.spec['progress']).write_text('x')
stage.forked(lambda: None, 'memory, whole')
stage.forked(work, 'memory, stuck')
if eng is not None:
    os.environ['PGAPPNAME'] = 'look'
    with eng.connect() as c:
        left = c.execute(text('select count(*) from pg_stat_activity where application_name = :n'), dict(n={name!r})).scalar_one()
        free = c.execute(text('select pg_try_advisory_xact_lock(3340334)')).scalar_one()
    emit('left', left=left, free=free)
""", tmp_path)
    assert [r['phase'] for r in recs] == ['ended', 'stopped'] + ['left'] * bool(dsn), recs
    assert not dsn or (recs[-1]['left'], recs[-1]['free']) == (0, True), recs


def test_the_graph_build_has_a_cap_of_its_own_unless_one_is_given():
    """SABOTAGES (2026-12-26): the graph index has the others' cap: ``assert [900, 900, 900] == [900, 600, 900]``; its cap also cuts the
    seed: ``assert [600, 600, 600] == [900, 600, 900]``."""
    of = lambda backend, cap: [fs.build_cap(types.SimpleNamespace(backend=backend, build_cap=cap), stage) for stage in ('seed', 'build', 'open')]  # noqa: E731
    assert of('graph', None) == [900, 600, 900] and of('set', None) == of('bitmap', None) == [900, 900, 900]
    assert of('graph', 7200.0) == of('set', 7200.0) == [7200.0] * 3


# -- one seeded database for the three engines ------------------------------------------ #

def test_the_generator_gives_the_same_bytes_for_the_same_seed():
    """In two processes whose string hashes differ: nothing comes out of the order of a set.

    SABOTAGE: the users go through a set: the two processes give different digests, red."""
    code = """
import hashlib, json
from benchmarks import atlassian_scale_gen as gen, full_scale as fs
out = []
for site in ('jira', 'confluence'):
    w = gen.make_world(site, 0.001, n_users=60)
    tuples = list(gen.generate(w))
    qs = (gen.jira_queries if site == 'jira' else gen.confluence_queries)(w, n_checks=100, n_reverse=10)
    out.append(hashlib.sha256(json.dumps([tuples, qs, fs.write_plan(w, 3, 2, 1)]).encode()).hexdigest())
print(json.dumps(out))
"""
    got = [subprocess.run([sys.executable, '-c', code], cwd=bench.ROOT, capture_output=True, text=True, check=True,
                          env=dict(os.environ, PYTHONHASHSEED=seed, PYTHONPATH=f"{bench.ROOT}{os.pathsep}{bench.ROOT / 'src'}")).stdout for seed in ('1', '2')]
    assert got[0] == got[1] and len(set(json.loads(got[0]))) == 2


def test_the_key_of_a_saved_seed_holds_what_it_was_made_from():
    """SABOTAGE: the wide repetitions left out of the key: ``assert 10 == 11``."""
    a = dict(world='confluence', scale=0.1, profile='open', group_depth=0, users=100, seed=1, checks=10, reverses=5, write_reps=3, wide_reps=2, restricted_share=0.5,
             overlap=0.6, backend='set', db='sqlite', op_box=1.0)
    key = lambda **kw: fs.seed_key(types.SimpleNamespace(**{**a, **kw}))       # noqa: E731
    assert key() == key(backend='graph', db='pg', op_box=9.0)
    others = [key(**{k: v}) for k, v in dict(world='jira', scale=0.2, users=101, seed=2, checks=11, reverses=6, write_reps=4, wide_reps=3, restricted_share=0.2, overlap=0.5).items()]
    assert len({key(), *others}) == 11


def test_one_seed_serves_the_engines_and_no_write_reaches_it(cell, tmp_path, monkeypatch):
    """Two engines, one generated and loaded database: each gets a copy, and what they write stays in the copy. A cell
    overwrites and drops only what its own run made: a seed its cache no longer names stays.

    On a server this test looks at, and drops, only databases whose name carries one of its own runs.

    SABOTAGES: the cell works in the saved database: ``assert 156 == 0`` (its tuple log has rows), SQLite and PostgreSQL; every cell
    seeds anew: ``KeyError: 'reused'``; a cut seed is kept: ``StopIteration``; the copy is not dropped on PostgreSQL:
    ``['tk334_seed_...', 'tk334_cell_...', 'tk334_cell_...'] == ['tk334_seed_...']``. (2026-12-26) the seed's name carries no run:
    ``assert 1 == 2`` (the second seed took the first's place), SQLite and PostgreSQL; a cut seed's partial is left: red on
    ``not made()`` / ``not list(cache.glob('*.sqlite*'))``."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url
    from sqlalchemy.pool import NullPool
    real, spawned = fs.Cell.spawn, []

    def spawn(self, stage, n=0, **more):
        spawned.append(stage)
        return real(self, stage, n, **more)
    monkeypatch.setattr(fs.Cell, 'spawn', spawn)
    dsn, cache = rdbms_dsn(), tmp_path / 'seeds'
    runs_made: set = set()
    admin = create_engine(dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool) if dsn else None

    def made() -> list:
        """The databases of this test's own cells, by the run in their name."""
        if admin is None:
            return []
        with admin.connect() as c:
            names = [n for n, in c.execute(text('select datname from pg_database'))]
        return sorted(n for n in names if any(run in n for run in runs_made))

    def ran(engine: str, *more) -> tuple:
        rc, recs = cell(engine, '--seed-cache', str(cache), *more)
        runs_made.update(r['run'] for r in recs)
        return rc, recs
    try:
        rc, recs = ran('bitmap', '--build-cap', '0.01')                     # a seed that was cut leaves nothing
        assert rc == 3 and not list(cache.glob('*.json')) and not list(cache.glob('*.sqlite*')) and not made(), made()
        runs = {}
        for engine in ('bitmap', 'set'):
            spawned.clear()
            rc, recs = ran(engine)
            assert (rc, [r for r in recs if r['phase'] in ('assertion_failed', 'stopped', 'not_run')]) == (0, [])
            seed, = [r for r in recs if r['phase'] == 'seed']
            runs[engine] = (seed, spawned.count('seed'), recs)
        (first, made_first, one), (again, not_again, two) = runs['bitmap'], runs['set']
        assert (made_first, not_again, bool(first.get('reused')), again['reused']) == (1, 0, False, True)
        assert (first['questions_sha'], first['tuples']) == (again['questions_sha'], again['tuples'])
        assert not fs.compare({(r[0]['engine'], r[0]['db']): r for r in (one, two)})[0]
        meta, = cache.glob('*.json')
        saved = json.loads(meta.read_text())['database']
        if dsn:
            assert made() == [saved], made()
            eng, schema = create_engine(make_url(dsn).set(database=saved), poolclass=NullPool), 'tk334.'
        else:
            eng, schema = create_engine(f'sqlite:///{cache / saved}', poolclass=NullPool), ''
        try:
            with eng.connect() as c:
                assert c.execute(text(f'select count(*) from {schema}zanzibar_tuple_log')).scalar_one() == 0
                assert c.execute(text(f'select count(*) from {schema}zanzibar_relation_tuple')).scalar_one() == first['tuples']
        finally:
            eng.dispose()

        meta.unlink()                                   # the cache no longer names it: it is not this next run's to remove
        rc, _ = ran('set', '--again')
        other = json.loads(meta.read_text())['database']
        assert rc == 0 and other != saved
        kept = made() if dsn else sorted(p.name for p in cache.glob('*.sqlite*'))
        assert len(kept) == 2 and set(kept) == {saved, other}, kept
    finally:
        for name in made():
            with admin.connect() as c:
                c.execute(text(f'drop database {name} with (force)'))
