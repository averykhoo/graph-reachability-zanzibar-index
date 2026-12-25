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
both. It has two forms: ``python -m tests.server_elsewhere <stage> <spec>`` and ``python -I tests/server_elsewhere.py <pid>``.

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
    """In the place of ``full_scale.subprocess``: the reader is ours, and so is what a stage is started with."""
    PIPE, DEVNULL = subprocess.PIPE, subprocess.DEVNULL
    INSTEAD = {READER: __file__, 'benchmarks.full_scale': 'tests.server_elsewhere'}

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


def main() -> int:
    if len(sys.argv) == 2:
        server_cpu.Cluster = StandInCluster
        return server_cpu.main()
    from benchmarks import full_scale
    full_scale.subprocess = Processes
    return full_scale.main()


if __name__ == '__main__':
    sys.exit(main())
