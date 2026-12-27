"""Tests of ``benchmarks/full_scale.py`` against a PostgreSQL server whose processes this machine does not show.

On GitHub the server runs in a service container, with process numbers and a disk of its own. The tool refuses to
measure such a server, and that must stay so. Most of its tests are about something else (do the engines answer alike,
does a stopped stage say where), and those have to run on that server too, not be left out. So two readers are replaced
here, and nothing else:

* ``StandInCluster`` for ``server_cpu.Cluster``, which reads /proc. The processes are the server's own, as
  ``pg_stat_activity`` lists them; the CPU of each is A STAND-IN, its age. No figure made with it means anything.
* a directory of this machine for the server's data directory (``stand_in``).

The writes, the checks, the lookups, their answers, the stages and the ``Meter`` stay the tool's own. A stage is a process
of its own, where no monkeypatch reaches, and the reader is another one: ``Processes`` starts this file in the place of
both. A test that runs the tool's runner as a process starts it here too (``runner_module``), and each cell of that runner.
The forms: ``python -m tests.server_elsewhere <stage> <spec>``, ``... runner <options>``, ``... --mode full <options>`` (a
cell) and ``python -I tests/server_elsewhere.py <pid>`` (the reader).

Whether the server is here is found out WITHOUT the tool. If the tool's own refusal decided, a reader that broke would
bring in its own stand-in, and every test would go on passing on a machine where the server can be read.
"""
from __future__ import annotations

import functools
import os
import subprocess
import sys
import time
import types
from pathlib import Path

from sqlalchemy import create_engine, text

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # -I leaves it out

from benchmarks import server_cpu

READER = server_cpu.__file__


@functools.cache
def what_is_here(dsn: str) -> tuple[bool, bool]:
    """``(its processes, its disk)``: can this user see them? The backend of a connection made now is a PostgreSQL
    process born since; a process of another server with the same number is older."""
    asked = time.clock_gettime(time.CLOCK_BOOTTIME)
    engine = create_engine(dsn)
    try:
        with engine.connect() as c:
            pid = c.connection.dbapi_connection.get_backend_pid()
            try:
                _, parent, *rest = server_cpu.stat_of(pid)
                here = 'postgres' in Path(f'/proc/{pid}/comm').read_text() and int(rest[17]) / server_cpu.TICK >= asked - 0.05
                owner = os.stat(f'/proc/{parent}').st_uid
            except OSError:
                return False, False
    finally:
        engine.dispose()
    return here, here and os.geteuid() in (0, owner)


class StandInCluster:
    """What ``server_cpu.Cluster`` tells, for a server elsewhere. THE CPU IS NOT MEASURED: it is the age of the process."""

    def __init__(self, backend: int):
        self.conn = create_engine(os.environ['ZANZIBAR_TEST_DSN'], isolation_level='AUTOCOMMIT',
                                  connect_args=dict(application_name='stand-in reader')).connect()
        assert backend in self.snapshot()['live'], 'no such backend on the server of ZANZIBAR_TEST_DSN'

    def snapshot(self, known=()) -> dict:
        rows = self.conn.execute(text("select pid, backend_type, leader_pid, coalesce(extract(epoch from clock_timestamp() - backend_start), 0) from pg_stat_activity"))
        return dict(live={pid: (f'postgres: {kind}' + (f' for PID {leader} ' if leader else ' '), float(age)) for pid, kind, leader, age in rows}, ended=0.0)


class Processes:
    """In the place of ``subprocess`` in the tool and in its runner: the reader is ours, and so is what a cell or a stage
    is started with. Every other name the two take from ``subprocess`` is here as it is (a test holds that)."""
    PIPE, DEVNULL, TimeoutExpired = subprocess.PIPE, subprocess.DEVNULL, subprocess.TimeoutExpired
    run = staticmethod(subprocess.run)          # ``git``, of the facts of the host: no process of the tool's
    INSTEAD = {READER: __file__, 'benchmarks.full_scale': 'tests.server_elsewhere', 'benchmarks.atlassian_scale_bench': 'tests.server_elsewhere'}

    @classmethod
    def Popen(cls, command: list, **kw) -> subprocess.Popen:
        return subprocess.Popen([cls.INSTEAD.get(x, x) for x in command], **kw)


def stand_in(monkeypatch, fs, dsn: str, directory: Path) -> None:
    """Puts in the stand-ins for what this machine does not show of the server of ``dsn``, and for nothing else.
    First the tool itself has to refuse what it cannot see."""
    import pytest                               # not above: every stage and reader would wait for it
    processes, disk = what_is_here(dsn)
    target = types.SimpleNamespace(kind='pg', dsn=dsn)
    if not processes:
        with pytest.raises(fs.Unreadable, match='the CPU of the server cannot be read'):
            fs.Meter(target, True)
        monkeypatch.setattr(fs, 'subprocess', Processes)
    if not disk:
        if processes:
            with pytest.raises(fs.Unreadable, match='the disk of the server cannot be watched'):
                fs.server_disks(target)
        monkeypatch.setattr(fs, 'server_disks', lambda target: [directory])


def runner_module(dsn: str | None) -> list:
    """What ``python -m`` is given to run the tool's runner: the runner itself where the server can be read."""
    return ['benchmarks.full_scale_run'] if not dsn or all(what_is_here(dsn)) else ['tests.server_elsewhere', 'runner']


def main() -> int:
    if len(sys.argv) == 2:
        server_cpu.Cluster = StandInCluster
        return server_cpu.main()
    if sys.argv[1] == 'runner':
        from benchmarks import full_scale_run
        full_scale_run.subprocess = Processes
        return full_scale_run.main(sys.argv[2:])
    from benchmarks import full_scale
    if sys.argv[1].startswith('--'):            # a cell, as the runner starts one
        from benchmarks import atlassian_scale_bench
        a = atlassian_scale_bench.arg_parser().parse_args(sys.argv[1:])
        if a.db == 'pg':
            stand_in(types.SimpleNamespace(setattr=setattr), full_scale, a.dsn, Path(a.dbdir))
        return atlassian_scale_bench.main()
    full_scale.subprocess = Processes
    return full_scale.main()


if __name__ == '__main__':
    sys.exit(main())
