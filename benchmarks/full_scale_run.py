"""Runs the cells of the full-size comparison one after another, and can be run again after it was stopped (TK-363).

    python -m benchmarks.full_scale_run --out <records> --dbdir <big disk>            # the 12 cells on SQLite
    python -m benchmarks.full_scale_run --out <records> --dbdir <disk> --list         # what is finished, run nothing
    python -m benchmarks.atlassian_scale_bench --mode report-full --out <records>

A FINISHED cell (it ended, with this code and these options) is skipped. One that only STARTED is run again, after what its
run left behind is removed. Nothing starts on a busy machine or without the memory and disk a cell is expected to need. On
SIGTERM the running cell is stopped and removes its database (``--keep-db``: leaves it); one that does not end within
``--stop-wait`` is killed, and the runner removes what it left, as it does for a cell that a signal ended (TK-334). Each cell is a process of
``benchmarks/full_scale.py``, with the library's cap on the closure fan-out off (``KNOBS``). Exit: 0 all done, 1 a check failed, 2 refused or a cell had no room, 3 a limit, 130 stopped.
With ``--list``: 0 only when every listed cell is finished and none ended with a failed check, else 1.
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import text

from benchmarks import atlassian_scale_bench as base
from benchmarks import full_scale as fs

#: Options of every cell of the final run; a cell's own come after and win.
COMMON = ['--mode', 'full', '--scale', '1.0', '--no-throughput', '--idle-wait', '900', '--build-cap', '7200', '--rss-cap-mb', '13000',
          '--db-cap-mb', '60000', '--disk-floor-mb', '10000', '--free-floor-mb', '1000', '--op-box', '1800', '--call-cap', '900', '--group-cap', '300', '--stage-cap', '10800']
SITES = {'jira': ['--world', 'jira'], 'team': ['--world', 'jira', '--profile', 'team'],
         'confluence-50': ['--world', 'confluence', '--restricted-share', '0.5'], 'confluence-5': ['--world', 'confluence', '--restricted-share', '0.05']}
ENGINES = {'set': ['--opens', '0'], 'bitmap': ['--opens', '1'], 'graph': ['--opens', '1']}
#: ``(memory MB, disk MB)`` a cell is expected to need at full size; less at a smaller one, never under ``LEAST``.
#: From loads of about 11 GB and a graph build beside its temporary files (docs/tk363-benchmark-runner-2026-12-27.md).
NEEDS = {'set': (12_000, 8_000), 'bitmap': (3_000, 10_000), 'graph': (12_000, 25_000)}
LEAST = (500, 1_000)
#: Seconds a cell that was told to stop has to clean up (the drop of a full-size database is part of it) before it is killed.
STOP_WAIT = 300.0
#: The library's settings of every cell, in place of the environment's: the figures of a wide write are of the write made,
#: not of its refusal at the default cap. Recorded in each run and part of its signature (``full_scale.knobs``).
KNOBS = {'ZANZIBAR_MAX_CLOSURE_FANOUT': '0'}


def final_cells() -> list:
    return [dict(name=f'{site} {engine}', args=['--backend', engine, *SITES[site], *ENGINES[engine]]) for engine in ENGINES for site in SITES]


def options(cell: dict, run: argparse.Namespace, extra: list) -> list:
    out = [*COMMON, '--out', str(run.out), '--dbdir', str(run.dbdir), '--seed-cache', str(run.seed_cache)]
    if run.scale:
        out += ['--scale', str(run.scale)]
    if getattr(run, 'wide_call_cap', None) is not None:
        out += ['--wide-call-cap', str(run.wide_call_cap)]
    out += [*cell['args'], *extra]
    return out + ['--again'] * run.again + ['--keep-db'] * run.keep_db


def parsed(argv: list) -> argparse.Namespace:
    a = base.arg_parser().parse_args(argv)
    a.out = str(base.resolve_out(a.out))
    return a


def runs_of(a) -> list:
    """The runs of this cell with this code and these options, oldest first: each its records."""
    runs: dict = {}
    for r in fs.read_records(Path(a.out)):
        runs.setdefault(r['run'], []).append(r)
    sig = fs.run_signature(a)
    return [recs for recs in runs.values() if any(r['phase'] == 'start' and r.get('sig') == sig for r in recs)]


def status(a) -> tuple:
    """``('finished' | 'started' | 'new', why)``. Only a run that ENDED is finished; ``fs.already`` says which endings count,
    and a run that ended with a failed check is a result, not to be made again by itself."""
    if not a.again and (why := fs.already(a)):
        return 'finished', why
    mine = runs_of(a)
    if mine:
        rc = next((r['rc'] for r in mine[-1] if r['phase'] == 'done'), None)
        if rc is None:
            return 'started', f"run {mine[-1][0]['run']} started and did not end"
        if rc == 1 and not a.again:
            return 'finished', f"run {mine[-1][0]['run']} ended with a failed check"
    return 'new', ''


def remove_left(a, ended_too: bool = False) -> list:
    """Removes what runs of this cell that did not end left behind, unless they were told to keep it. Only what those
    runs made: their directory under ``--dbdir``, their copy of the seed, their unfinished seed. ``ended_too``: also of
    runs that said they ended, for a cell that was killed while it cleaned up."""
    gone: list = []
    for recs in runs_of(a):
        start = next(r for r in recs if r['phase'] == 'start')
        if not ended_too and any(r['phase'] == 'done' for r in recs) or start.get('keep_db'):
            continue
        run, where = start['run'], Path(start.get('cell_dir') or '/')
        if where.name.startswith('full-') and where.parent == Path(a.dbdir) and where.is_dir():
            shutil.rmtree(where)
            gone.append(str(where))
        if a.seed_cache and Path(a.seed_cache).is_dir():
            for left in Path(a.seed_cache).glob(f'*-{run}.sqlite.partial*'):
                left.unlink()
                gone.append(str(left))
        if a.db == 'pg':
            gone += drop_databases(a, run)
    return gone


def drop_databases(a, run: str) -> list:
    from sqlalchemy.pool import NullPool
    from sqlmodel import create_engine
    eng = create_engine(a.dsn or os.environ['ZANZIBAR_TEST_DSN'], isolation_level='AUTOCOMMIT', poolclass=NullPool)
    with eng.connect() as c:
        names = [n for n, in c.execute(text('select datname from pg_database where datname like :a or datname like :b'),
                                       dict(a=f'tk334\\_cell\\_{run}', b=f'tk334\\_seed\\_%\\_{run}\\_partial'))]
        for n in names:
            c.execute(text(f'drop database {n} with (force)'))
    eng.dispose()
    return [f'database {n}' for n in names]


def cell_running() -> bool:
    with fs.LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return True
        fcntl.flock(lock, fcntl.LOCK_UN)
    return False


def others_cores(window: float) -> float:
    """Cores that other processes used over ``window`` seconds, as the machine counts them."""
    own = lambda: sum(os.times()[:4])  # noqa: E731
    m0, o0, t0 = fs.machine_busy(), own(), time.monotonic()
    time.sleep(window)
    return max(0.0, (fs.machine_busy() - m0 - (own() - o0)) / (time.monotonic() - t0))


def busy(run, stopped=lambda: False) -> str | None:
    """Why the machine is busy, or None. Busy: a cell is running, or other processes used more than ``--busy-cores`` cores
    over ``--busy-window`` seconds; waited out for up to ``--busy-wait`` seconds. The 1-minute load is not used: it still
    counts the cell that just ended."""
    until = time.monotonic() + run.busy_wait
    while True:
        why = f'a cell is running on this machine ({fs.LOCK} is held)' if cell_running() else None
        if why is None and (used := others_cores(run.busy_window)) > run.busy_cores:
            why = f'other processes used {used:.2f} cores over {run.busy_window:g} s (at most {run.busy_cores:g})'
        if why is None or stopped() or time.monotonic() >= until:
            return why


def room(a, run) -> str | None:
    """Why there is no room for the cell, or None."""
    memory, disk = (max(low, round(n * a.scale)) for n, low in zip(NEEDS[a.backend], LEAST, strict=True))
    memory, disk = run.need_free_mb or memory, run.need_disk_mb or disk
    free = base.free_mb()
    if free is not None and free < memory:
        return f'{free:.0f} MB of memory are to be had, {memory} MB are needed'
    got = shutil.disk_usage(a.dbdir).free / 2**20
    if got < disk:
        return f'{got:.0f} MB of disk are free under {a.dbdir}, {disk} MB are needed'
    return None


def die_with_us() -> None:
    """In the cell's process, before it starts: if this runner is killed outright, the cell is told to stop."""
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None).prctl(1, signal.SIGTERM)


class Runner:
    def __init__(self, run, cells: list, extra: list):
        self.run, self.cells, self.extra = run, cells, extra
        self.child: subprocess.Popen | None = None
        self.stopped: str | None = None
        self.since = 0.0                        # when the first stop arrived
        self.killed = False                     # the last cell had to be killed

    def stop(self, signum, _frame) -> None:
        if not self.stopped:
            self.since = time.monotonic()
        self.stopped = signal.Signals(signum).name
        if self.child and self.child.poll() is None:
            self.child.send_signal(signal.SIGTERM)

    def command(self, argv: list) -> list:
        return [sys.executable, '-m', 'benchmarks.atlassian_scale_bench', *argv]

    def cell(self, argv: list) -> int:
        """Runs one cell. One that does not end within ``--stop-wait`` of being told to stop is killed: its stages, and the
        processes under them, ask the kernel to die with their parent."""
        env = dict(os.environ, PYTHONPATH=f"{base.ROOT}{os.pathsep}{base.ROOT / 'src'}")
        self.killed = False
        self.child = subprocess.Popen(self.command(argv), cwd=base.ROOT, env=env, preexec_fn=die_with_us)
        if self.stopped:                        # it arrived before there was a child to tell
            self.child.send_signal(signal.SIGTERM)
        while True:
            try:
                return self.child.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                if self.stopped and not self.killed and time.monotonic() - self.since > self.run.stop_wait:
                    print(f'[the cell (pid {self.child.pid}) did not end within {self.run.stop_wait:g} s of {self.stopped}: killed]', flush=True)
                    self.child.kill()
                    self.killed = True

    def go(self) -> int:
        codes: list = []
        refused: list = []
        short = False                           # ``--list``: a cell that is not finished, or failed a check
        for n, cell in enumerate(self.cells, 1):
            if self.stopped:
                break
            argv = options(cell, self.run, self.extra)
            a = parsed(argv)
            state, why = status(a)
            say = f'[cell {n} of {len(self.cells)}: {cell["name"]}]'
            if self.run.list:
                short |= state != 'finished' or 'failed check' in why
                print(f'{say} {state} {why}'.rstrip(), flush=True)
                continue
            if state == 'finished':
                print(f'{say} skipped: {why}', flush=True)
                continue
            said = busy(self.run, lambda: self.stopped)
            if self.stopped:
                break
            if said:
                print(f'{say} REFUSED, the machine is busy: {said}', flush=True)
                return 2
            Path(a.dbdir).mkdir(parents=True, exist_ok=True)
            if state == 'started':
                print(f'{say} again: {why}', flush=True)
                for left in remove_left(a):
                    print(f'{say} removed what it left: {left}', flush=True)
            if said := room(a, self.run):
                print(f'{say} NOT RUN, no room: {said}', flush=True)
                refused.append(cell['name'])
                continue
            if self.stopped:
                break
            print(f'{say} starts', flush=True)
            t0 = time.monotonic()
            codes.append(self.cell(argv))
            print(f'{say} ended: exit {codes[-1]} after {time.monotonic() - t0:.0f} s', flush=True)
            if self.killed or codes[-1] < 0:    # it could not clean up after itself
                for left in remove_left(a, ended_too=True):
                    print(f'{say} removed what it left: {left}', flush=True)
        if self.stopped:
            print(f'[stopped by {self.stopped}] run the same command again to go on', flush=True)
            return 130
        if refused:
            print(f'[no room for] {", ".join(refused)}', flush=True)
        if any(c not in (0, 3) for c in codes):
            return 1
        return 2 if refused else 3 if 3 in codes else int(short)


def main(argv: list | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                epilog='Options after -- are given to every cell.')
    p.add_argument('--out', required=True, help='the records; the same file again goes on where it stopped')
    p.add_argument('--dbdir', required=True, help='where the databases are made: a disk with room')
    p.add_argument('--seed-cache', default=None, help='default: <dbdir>/seeds')
    p.add_argument('--cells', default=None, help='a JSON file, [{"name": ..., "args": [...]}, ...], in the place of the 12 cells')
    p.add_argument('--only', action='append', default=[], help='a cell by its name; may be given again')
    p.add_argument('--scale', type=float, default=None, help='all cells at this size (a rehearsal)')
    p.add_argument('--list', action='store_true', help='say what each cell is, run nothing')
    p.add_argument('--wide-call-cap', type=float, default=None, help='seconds one wide write of a cell may take (default: its --call-cap)')
    p.add_argument('--again', action='store_true', help='finished cells too')
    p.add_argument('--keep-db', action='store_true', help='a cell leaves its database, also when it is stopped')
    p.add_argument('--busy-cores', type=float, default=fs.OTHERS_MAX)
    p.add_argument('--busy-window', type=float, default=10.0)
    p.add_argument('--busy-wait', type=float, default=600.0, help='seconds to wait for a quiet machine before refusing')
    p.add_argument('--stop-wait', type=float, default=STOP_WAIT, help='seconds a stopped cell has to clean up before it is killed')
    p.add_argument('--need-free-mb', type=int, default=None, help='memory a cell needs, in the place of the estimate')
    p.add_argument('--need-disk-mb', type=int, default=None, help='disk a cell needs, in the place of the estimate')
    argv = sys.argv[1:] if argv is None else argv
    cut = argv.index('--') if '--' in argv else len(argv)
    run = p.parse_args(argv[:cut])
    run.out, run.dbdir = base.resolve_out(run.out), Path(run.dbdir).resolve()
    run.seed_cache = Path(run.seed_cache).resolve() if run.seed_cache else run.dbdir / 'seeds'
    cells = json.loads(Path(run.cells).read_text()) if run.cells else final_cells()
    if unknown := set(run.only) - {c['name'] for c in cells}:
        p.error(f'no such cell: {", ".join(sorted(unknown))}; there are: {", ".join(c["name"] for c in cells)}')
    cells = [c for c in cells if not run.only or c['name'] in run.only]
    runner = Runner(run, cells, argv[cut + 1:])
    if not run.list:
        run.dbdir.mkdir(parents=True, exist_ok=True)
    # The second lock lies with the databases: fs.LOCK is under TMPDIR, and a runner with another TMPDIR removed what a live cell was using.
    with Path(f'{fs.LOCK}-runner').open('w') as lock, (open(os.devnull) if run.list else (run.dbdir / '.runner.lock').open('w')) as here:
        if not run.list:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(here, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                print('REFUSED: another runner is at work on this machine', flush=True)
                return 2
        old = {s: signal.signal(s, runner.stop) for s in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP)}
        set_before = {k: os.environ.get(k) for k in KNOBS}
        os.environ.update(KNOBS)
        try:
            return runner.go()
        finally:
            for k, was in set_before.items():
                os.environ.pop(k, None) if was is None else os.environ.__setitem__(k, was)
            for s, was in old.items():
                signal.signal(s, was)


if __name__ == '__main__':
    sys.exit(main())
