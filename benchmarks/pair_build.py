"""The bulk build's two writers of pairs, measured: time, memory, temporary disk, final size.

    python -m benchmarks.pair_build seed  --world jira --f 0.1 --db sqlite --at /dir/jira.sqlite
    python -m benchmarks.pair_build build --form sets --db sqlite --at /dir/jira.sqlite
    python -m benchmarks.pair_build seed  --world jira --f 0.1 --db pg --at postgresql+psycopg2://.../seeded

``seed`` writes the world's tuples into an empty database. ``build`` builds the graph index in
it, once, in one transaction, and prints one JSON line; give each build a fresh copy of the
seeded database (a copy of the file, or ``create database x template seeded``). One build per
process, so that the memory figure is the build's. A watchdog ends the process when its memory
passes ``--max-rss-gb`` or the disk under ``--disk`` has less than ``--min-free-gb`` free.

Results and the commands of the full-size run: docs/tk367-pair-builder-2026-12-26.md (TK-367).
"""
from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import sys
import threading
import time
import warnings
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlmodel import Session

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from zanzibar.graphindex import bulk_build as bulk_module
from zanzibar.graphindex import closure_stream, pairsets
from zanzibar.store import build as store_build
from zanzibar.store import build_index

STORE = 's'
GB = 1 << 30


def status_mb(pid: int | str, key: str) -> float:
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith(key + ':'):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


class Watch(threading.Thread):
    """Samples twice a second; ends the process when a limit is passed."""

    def __init__(self, disk: str, max_rss_gb: float, min_free_gb: float):
        super().__init__(daemon=True)
        self.disk, self.max_rss, self.min_free = disk, max_rss_gb * 1024, min_free_gb * GB
        self.free_at_start = self.least_free = shutil.disk_usage(disk).free
        self.backend: int | None = None
        self.server_anon = 0.0
        self.stop = threading.Event()

    def look(self) -> None:
        free = shutil.disk_usage(self.disk).free
        self.least_free = min(self.least_free, free)
        if self.backend:
            self.server_anon = max(self.server_anon, status_mb(self.backend, 'RssAnon'))
        rss = status_mb('self', 'VmRSS')
        if rss > self.max_rss or free < self.min_free:
            print(json.dumps(dict(aborted=True, rss_mb=round(rss), free_gb=round(free / GB, 1))),
                  flush=True)
            os._exit(3)     # the open transaction is never committed

    def run(self) -> None:
        while not self.stop.wait(0.5):
            self.look()


def engine_of(db: str, at: str):
    return base.make_engine(Path(at), False) if db == 'sqlite' else create_engine(at)


def seed(a) -> None:
    world = gen.make_world(a.world, a.f, profile=a.profile)
    eng = engine_of(a.db, a.at)
    t = time.time()
    n = base.seed(eng, STORE, gen.schema_text(a.world), gen.generate(world))
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
        c.execute(text('analyze'))
    print(json.dumps(dict(seeded=a.world, f=a.f, profile=a.profile, tuples=n,
                          seconds=round(time.time() - t, 1))))


def timed(spent: dict, name: str, real):
    def call(*args, **kwargs):
        t = time.perf_counter()
        try:
            return real(*args, **kwargs)
        finally:
            spent[name] = spent.get(name, 0.0) + time.perf_counter() - t
    return call


def sizes(db: str, eng, at: str) -> dict:
    """MB per table with its indexes, and the whole database."""
    with eng.connect() as c:
        if db == 'pg':
            out = {name: size / 2**20 for name, size in c.execute(text(
                "select c.relname, pg_total_relation_size(c.oid) from pg_class c join "
                "pg_namespace n on n.oid = c.relnamespace where n.nspname = 'public' "
                "and c.relkind = 'r' and c.relname like 'zanzibar%'"))}
            out['database'] = c.execute(
                text('select pg_database_size(current_database())')).scalar_one() / 2**20
        else:
            out = {'database': os.path.getsize(at) / 2**20}
            try:
                for name, size in c.execute(text(
                        'select m.tbl_name, sum(s.pgsize) from dbstat s join sqlite_master m '
                        'on m.name = s.name group by m.tbl_name')):
                    out[name] = size / 2**20
            except Exception:       # noqa: BLE001 - a SQLite without dbstat
                pass
    return {k: round(v, 1) for k, v in out.items() if v >= 0.05}


def build(a) -> None:
    eng = engine_of(a.db, a.at)
    before = sizes(a.db, eng, a.at)
    watch = Watch(a.disk, a.max_rss_gb, a.min_free_gb)
    spent: dict = {}
    waiting_bytes: dict = {}
    real_batches, real_nodes = bulk_module._Waiting.batches, bulk_module._write_nodes

    def batches(self):
        self._close_batch()
        waiting_bytes[id(self)] = self.file.tell()
        return real_batches(self)

    def write_nodes(session, *args):
        if a.db == 'pg':
            watch.backend = session.connection().exec_driver_sql(
                'select pg_backend_pid()').scalar_one()
        return real_nodes(session, *args)

    bulk_module._Waiting.batches = batches
    closure_stream.ClosureBuilder.run = timed(spent, 'closure', closure_stream.ClosureBuilder.run)
    bulk_module._write_nodes = timed(spent, 'nodes', write_nodes)
    bulk_module._write_residues = timed(spent, 'residues', bulk_module._write_residues)
    for writer in (bulk_module.PairRows, bulk_module.PairSetRows):
        for name in ('write', 'finish'):
            setattr(writer, name, timed(spent, 'pairs', getattr(writer, name)))
    store_build.bulk_build = functools.partial(bulk_module.bulk_build,
                                               pair_sets=a.form == 'sets')
    watch.start()
    wall, cpu = time.time(), time.process_time()
    with Session(eng) as s:
        report = build_index(s, STORE)
        assert report.constructor == 'bulk'
    wall, cpu = time.time() - wall, time.process_time() - cpu
    watch.look()
    watch.stop.set()
    peak = status_mb('self', 'VmHWM')
    after = sizes(a.db, eng, a.at)
    with eng.connect() as c:
        rows = {t: c.execute(text(f'select count(*) from {t}')).scalar_one() for t in (
            'zanzibar_node', 'zanzibar_edge', 'zanzibar_reach_in', 'zanzibar_reach_out',
            'zanzibar_reach_family', 'zanzibar_reach_where', 'zanzibar_residue')}
        pairs = rows['zanzibar_edge']
        if a.form == 'sets':        # the members of every reach_in row
            pairs = sum(len(pairsets.decode_in(body).members) for body, in c.execution_options(
                yield_per=1000).execute(text('select body from zanzibar_reach_in')))
    print(json.dumps(dict(
        db=a.db, form=a.form, at=a.at, wall_s=round(wall, 1), client_cpu_s=round(cpu, 1),
        phase_s={k: round(v, 1) for k, v in spent.items()}, peak_rss_mb=round(peak),
        server_backend_anon_mb=round(watch.server_anon) if a.db == 'pg' else None,
        waiting_file_mb=round(sum(waiting_bytes.values()) / 2**20, 1),
        disk_used_peak_mb=round((watch.free_at_start - watch.least_free) / 2**20),
        grown_mb=round(after['database'] - before['database'], 1), pairs=pairs, sizes_mb=after,
        rows=rows)),
        flush=True)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog='python -m benchmarks.pair_build')
    sub = p.add_subparsers(dest='what', required=True)
    for name in ('seed', 'build'):
        q = sub.add_parser(name)
        q.add_argument('--db', choices=('sqlite', 'pg'), required=True)
        q.add_argument('--at', required=True, help='SQLite file, or PostgreSQL URL')
        if name == 'seed':
            q.add_argument('--world', choices=('jira', 'confluence'), required=True)
            q.add_argument('--f', type=float, required=True)
            q.add_argument('--profile', default='open')
        else:
            q.add_argument('--form', choices=('rows', 'sets'), required=True)
            q.add_argument('--disk', default='/var/tmp', help='the file system to watch')
            q.add_argument('--max-rss-gb', type=float, default=11)
            q.add_argument('--min-free-gb', type=float, default=10)
    a = p.parse_args(argv)
    warnings.simplefilter('ignore')
    {'seed': seed, 'build': build}[a.what](a)


if __name__ == '__main__':
    sys.exit(main())
