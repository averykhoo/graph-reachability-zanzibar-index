"""Whose CPU a PostgreSQL server used (TK-334), read from /proc. Standard library only: it runs as

    python -I benchmarks/server_cpu.py <pid of a backend>

beside a measurement, so that looking costs the measured client nothing. A process that has ended leaves only its CPU
in the postmaster's sum, without a name, and an autovacuum worker would pass for the work of the query beside it. So the
children of the postmaster are looked at every ``LOOK`` seconds, and the last look gives the name. A line on stdin is
answered with one JSON line (``Watch.answer``); the end of stdin ends it.
"""
from __future__ import annotations

import json
import os
import select
import sys
import time
from pathlib import Path

LOOK = 0.05
TICK = os.sysconf('SC_CLK_TCK')
KINDS = (('parallel worker', 'parallel'), ('autovacuum', 'autovacuum'), ('walwriter', 'wal_writer'), ('checkpointer', 'checkpointer'),
         ('background writer', 'background_writer'))
#: What stands beside the figure of the calls. ``ended``: of processes that came and went between two looks.
BACKGROUND = ('autovacuum', 'wal_writer', 'checkpointer', 'background_writer', 'other', 'ended')


def stat_of(pid, proc: Path = Path('/proc')) -> list:
    """The fields of /proc/<pid>/stat after the name: [0] is the state, [1] the parent."""
    return (proc / str(pid) / 'stat').read_text().rpartition(')')[2].split()


class Cluster:
    """The processes of ONE PostgreSQL server: the children of the postmaster that made ``backend``.
    Other servers on the machine have another postmaster and are never read."""

    def __init__(self, backend: int, proc: Path = Path('/proc')):
        self.proc = proc
        self.postmaster = int(stat_of(backend, proc)[1])
        assert 'postgres' in (proc / str(self.postmaster) / 'comm').read_text(), 'the server is not on this machine'

    def snapshot(self, known=()) -> dict:
        """``{live: {pid: (title, CPU seconds)}, ended: CPU seconds of all children that ended, in 10 ms steps}``.
        ``known``: looked at too, since the kernel's list of children may leave one out while others end."""
        try:
            pids = {int(p) for p in (self.proc / f'{self.postmaster}/task/{self.postmaster}/children').read_text().split()} | set(known)
        except OSError:                         # a kernel without that list
            pids = {int(d.name) for d in self.proc.iterdir() if d.name.isdigit()}
        live = {}
        for pid in pids:
            d = self.proc / str(pid)
            try:
                if int(stat_of(pid, self.proc)[1]) == self.postmaster:
                    title = (d / 'cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace')
                    live[pid] = (title, int((d / 'schedstat').read_text().split()[0]) / 1e9)      # nanoseconds
            except (OSError, IndexError, ValueError):
                continue                        # it ended while we looked
        f = stat_of(self.postmaster, self.proc)
        return dict(live=live, ended=(int(f[13]) + int(f[14])) / TICK)


class Watch:
    """Remembers who was there at the last look, and so knows the name and the CPU of who is not any more."""

    def __init__(self, cluster: Cluster):
        self.cluster, self.gone = cluster, []
        self.last = cluster.snapshot()

    def look(self) -> None:
        now, was = self.cluster.snapshot(self.last['live']), self.last['live']
        for pid, (title, cpu) in was.items():
            if pid not in now['live'] or now['live'][pid][1] < cpu:     # less than before: another process with its number
                self.gone.append((pid, title, cpu))
            elif not now['live'][pid][0]:       # dead and not yet collected: it has lost its title
                now['live'][pid] = (title, now['live'][pid][1])
        self.last = now

    def answer(self) -> dict:
        """A fresh look, and who has gone since the last answer."""
        self.look()
        gone, self.gone = self.gone, []
        return dict(live=[(pid, *v) for pid, v in self.last['live'].items()], ended=self.last['ended'], gone=gone, own=time.process_time())


def kind_of(title: str) -> str:
    """What a PostgreSQL process does, from its title."""
    return next((kind for sign, kind in KINDS if sign in title), 'other')


def attribute_cpu(before: dict, after: dict, mine: set, meter: set = frozenset(), gone: list = ()) -> dict:
    """CPU seconds between two snapshots by who used them. ``mine``: the backends of the measured connections;
    ``meter``: the benchmark's own, which belong to nobody's figure; ``gone``: ``(pid, title, CPU at the last look)`` of who
    ended in between. ``ended`` is what the postmaster's sum of ended children has beyond all these: processes that
    lived for less than a look, and the last moments of the others. Nobody can say whose it was."""
    out = dict(backends=0.0, parallel=0.0, **dict.fromkeys(BACKGROUND, 0.0))

    def add(pid: int, title: str, cpu: float) -> None:
        if pid in meter:
            return
        kind = 'backends' if pid in mine else kind_of(title)
        if kind == 'parallel' and not any(f'PID {m} ' in title + ' ' for m in mine):
            kind = 'other'                      # another connection's worker
        was = before['live'].get(pid, ('', 0.0))[1]
        out[kind] += cpu - was if cpu >= was else cpu
    for pid, (title, cpu) in after['live'].items():
        add(pid, title, cpu)
    # Of who ended, the sum has the whole life, also what was before ``before``.
    told = {pid: cpu for pid, (_, cpu) in before['live'].items() if pid not in after['live']}
    for pid, title, cpu in gone:
        if title.startswith('postgres: '):      # one that was just born still has the title of the postmaster
            add(pid, title, cpu)
            told[pid] = max(cpu, told.get(pid, 0.0))
    out['ended'] = max(0.0, after['ended'] - before['ended'] - sum(told.values()))
    return {k: round(v, 6) for k, v in out.items()}


def serving(cpu: dict | None) -> float | None:
    """The part of ``attribute_cpu`` that served the calls."""
    return None if cpu is None else cpu['backends'] + cpu['parallel']


def main() -> int:
    try:
        watch = Watch(Cluster(int(sys.argv[1])))
    except OSError as exc:
        print(f'the server is not on this machine ({exc})', flush=True)
        return 1
    except AssertionError as exc:
        print(exc, flush=True)
        return 1
    print('ready', flush=True)
    while True:
        asked = select.select([sys.stdin], [], [], LOOK)[0]
        if not asked:
            watch.look()
        elif sys.stdin.readline():
            print(json.dumps(watch.answer()), flush=True)
        else:
            return 0


if __name__ == '__main__':
    sys.exit(main())
