"""The full-size comparison of the three engines (TK-334): one cell per run, one record shape for all.

    python -m benchmarks.atlassian_scale_bench --mode full --world jira --backend graph --db pg --dsn "$DSN" --scale 1.0
    python -m benchmarks.atlassian_scale_bench --mode report-full --out <records>

What is measured, how, and the commands of the final run: docs/tk334-full-scale-benchmark-2026-12-25.md.
A cell is (site, scale, engine, database). A supervisor runs its stages one after another, each in a
process of its own, so that memory is one stage's, and a stage that is killed still leaves a record:

    seed -> build -> disk -> open (3 processes) -> reads -> writes -> disk -> vacuum, disk -> throughput

Every engine is used through its public front door: ``TupleSource`` (the set engine), ``BitmapStore`` and
``Store`` (the graph index; its open loads a set engine too, which is part of its price).
"""
from __future__ import annotations

import argparse
import contextlib
import ctypes
import datetime
import fcntl
import gc
import hashlib
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import warnings
import zlib
from pathlib import Path

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from benchmarks import server_cpu
from benchmarks.server_cpu import BACKGROUND, TICK, attribute_cpu, serving, stat_of

ENGINES = ('set', 'bitmap', 'graph')
LABEL = {'set': 'set engine', 'bitmap': 'roaring engine', 'graph': 'graph index'}
DATABASES = ('sqlite', 'pg')
SITES = ('jira', 'confluence')
STORE = base.STORE
#: Cores that others may use while a figure is taken, and the figure still be called clean.
OTHERS_MAX = 0.5
LOCK = Path(tempfile.gettempdir()) / 'zanzibar-full-scale-bench.lock'


# ---------------------------------------------------------------------------
# Arithmetic (tests/test_tk334_full_scale.py)
# ---------------------------------------------------------------------------

def percentile(xs: list, p: float):
    """Nearest rank: the smallest value that at least ``p`` of all values do not exceed."""
    ys = sorted(xs)
    return ys[max(0, math.ceil(p * len(ys)) - 1)] if ys else None


def latency(ns: list) -> dict:
    """Milliseconds. A p95 needs 20 calls and a p99 needs 100: with fewer they would be the maximum
    under another name, so they are left out and the maximum stands for itself."""
    ms = [x / 1e6 for x in ns]
    if not ms:
        return dict(count=0, mean_ms=None, p50_ms=None, p95_ms=None, p99_ms=None, max_ms=None)
    return dict(count=len(ms), mean_ms=round(sum(ms) / len(ms), 4), p50_ms=round(percentile(ms, 0.5), 4), p95_ms=round(percentile(ms, 0.95), 4) if len(ms) >= 20 else None,
                p99_ms=round(percentile(ms, 0.99), 4) if len(ms) >= 100 else None, max_ms=round(max(ms), 4))


def in_window(done: list, start: float, end: float) -> int:
    """How many operations ENDED inside [start, end). The clients work before and after the window too,
    so what was begun before it and what is unfinished at its end balance out."""
    return sum(start <= t < end for t in done)


def throughput(clients: list, start: float, end: float) -> dict:
    """Operations per second by kind, from ``[{kind: [end times]}, ...]``, one entry per client."""
    kinds = sorted({k for c in clients for k in c})
    each = {k: [in_window(c.get(k, []), start, end) for c in clients] for k in kinds}
    return {k: dict(done=sum(n), per_s=round(sum(n) / (end - start), 3), per_client=n) for k, n in each.items()}


# ---------------------------------------------------------------------------
# What the machine and the server did meanwhile
# ---------------------------------------------------------------------------

def ticks_of(pid) -> float:
    """CPU seconds of a process with all its threads, in 10 ms steps; 0 when it is gone."""
    try:
        f = stat_of(pid)
        return (int(f[11]) + int(f[12])) / TICK
    except OSError:
        return 0.0


def machine_busy(path: Path = Path('/proc/stat')) -> float:
    """CPU seconds the whole machine has worked, time stolen by its host included."""
    user, nice, system, _idle, _iowait, irq, soft, steal = map(int, path.read_text().split('\n', 1)[0].split()[1:9])
    return (user + nice + system + irq + soft + steal) / TICK


class Unreadable(RuntimeError):
    """What the server costs cannot be read. A cell stops here: its figures would look like those of an engine that costs the server nothing."""


class Meter:
    """Brackets a stretch of work: seconds, CPU of client and server by process, WAL, load, and how many
    cores somebody else used meanwhile."""

    def __init__(self, target: base.Target, idle: bool, clients: list | None = None, least: float = 1.0):
        self.idle, self.clients, self.least = idle, clients, least            # clients: pids whose CPU is the client's; None: this process
        self.mine: set = set()
        self.gone: list = []                    # every server process that ended, as ``Watch`` saw it last
        self.watch = self.conn = None
        self.meter: set = set()
        if target.kind == 'pg':
            eng = create_engine(target.dsn, isolation_level='AUTOCOMMIT')
            self.conn = eng.connect()
            pid = self.conn.connection.dbapi_connection.get_backend_pid()
            self.meter = {pid}
            self.watch = subprocess.Popen([sys.executable, '-I', server_cpu.__file__, str(pid)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
            try:
                if (said := self.watch.stdout.readline().strip()) != 'ready':
                    raise Unreadable(f'the CPU of the server cannot be read: {said}')
                # A server in a container has process numbers of its own, which may be somebody else's here: this one has to work when it is told to.
                a = self.snapshot()['live']
                self.conn.execute(text('select count(*) from generate_series(1, 500000)')).scalar_one()
                b = self.snapshot()['live']
                if pid not in a or pid not in b or b[pid][1] - a[pid][1] < 0.005:
                    raise Unreadable(f'the CPU of the server cannot be read: process {pid} of this machine is not our backend')
            except BaseException:
                self.close()
                raise

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn.engine.dispose()
            self.watch.stdin.close()
            self.watch.wait()
            self.watch.stdout.close()

    def snapshot(self) -> dict | None:
        """The server's processes now; ``n``: how many had ended by then."""
        if self.watch is None:
            return None
        self.watch.stdin.write('\n')
        self.watch.stdin.flush()
        got = json.loads(self.watch.stdout.readline())
        self.gone += map(tuple, got['gone'])
        return dict(live={pid: (title, cpu) for pid, title, cpu in got['live']}, ended=got['ended'], own=got['own'], n=len(self.gone))

    def share(self, a: dict | None, b: dict | None, meter: set | None = None) -> dict | None:
        """``attribute_cpu`` between two snapshots."""
        return None if a is None else attribute_cpu(a, b, self.mine, self.meter if meter is None else meter, self.gone[a['n']:b['n']])

    def track(self, eng) -> None:
        """Every connection ``eng`` opens from now on is one of the measured ones."""
        if self.watch is not None:
            event.listen(eng, 'connect', lambda dbapi, _: self.mine.add(dbapi.get_backend_pid()))

    def wal(self) -> int | None:
        return None if self.conn is None else int(self.conn.execute(text(
            "select pg_wal_lsn_diff(pg_current_wal_insert_lsn(), '0/0')")).scalar_one())

    def client_cpu(self) -> float:
        return time.process_time() if self.clients is None else sum(ticks_of(p) for p in self.clients)

    def now(self) -> dict:
        return dict(server=self.snapshot(), client=self.client_cpu(), own=time.process_time(),
                    machine=machine_busy(), load=base.load1(), t=time.perf_counter())

    def stop(self, a: dict) -> tuple:
        """The end of the stretch that began at ``a = now()``. ``least``: the machine counts in 10 ms steps, so what the
        others did is read over at least so many seconds, also after a shorter stretch of work."""
        b = self.now()
        if (short := self.least - (b['t'] - a['t'])) > 0:
            time.sleep(short)
        return b, self.now()

    def since(self, a: dict, ends: tuple | None = None) -> dict:
        """What happened since ``a``. With ``ends``, from an earlier ``stop``: a client that lost its connection
        says only later which backends were its own."""
        b, c = ends or self.stop(a)
        ours = c['own'] - a['own'] + (0.0 if self.clients is None else c['client'] - a['client'])
        if c['server']:
            ours += sum(self.share(a['server'], c['server'], set()).values()) + c['server']['own'] - a['server']['own']
        others = max(0.0, (c['machine'] - a['machine'] - ours) / (c['t'] - a['t']))
        return dict(seconds=round(b['t'] - a['t'], 4), client_cpu_s=round(b['client'] - a['client'], 6), server_cpu_s=self.share(a['server'], b['server']),
                    load=max(a['load'] or 0.0, b['load'] or 0.0), others_cores=round(others, 2), clean=bool(self.idle and others <= OTHERS_MAX))


def server_disks(target: base.Target) -> list:
    """Where the server writes: its data directory and its WAL, which may lie on another disk. Both or neither:
    a full disk of the WAL stops the server just as well, and one that is not watched must not pass for watched."""
    if target.kind != 'pg':
        return []
    with create_engine(target.dsn).connect() as c:
        pid = c.connection.dbapi_connection.get_backend_pid()
        try:
            data = c.execute(text('show data_directory')).scalar_one()
        except Exception as exc:
            raise Unreadable(f'the disk of the server cannot be watched: {str(exc).splitlines()[0]}') from None
    # As the server sees the path, when we may look; else the path as it is.
    for root in (f'/proc/{server_cpu.Cluster(pid).postmaster}/root', ''):
        got = [Path(root + data), Path(root + data) / 'pg_wal']
        try:
            for p in got:
                shutil.disk_usage(p)
            return got
        except OSError as exc:
            why = f'{p}: {exc.strerror}'
    raise Unreadable(f'the disk of the server cannot be watched: {why} (run as root or as the user of the server)')


# ---------------------------------------------------------------------------
# The engines behind one set of calls
# ---------------------------------------------------------------------------

def own_number(name: str) -> int:
    """The app's own integer for a name: T17 -> 17; anything outside the generated world a high one."""
    m = re.fullmatch(r'(?:T|PG|u)(\d+)', name)
    return int(m[1]) if m else 2**31 + zlib.crc32(name.encode()) // 2


def own_ids():
    from zanzibar import BitmapIds
    return BitmapIds('bench', lambda names: {n: own_number(n) for n in names})


def digest(*parts) -> str:
    return hashlib.sha256(repr(parts).encode()).hexdigest()[:16]


class Engine:
    """One engine, open. A read ends its transaction, as a request of an application does."""

    #: Packages whose tables hold this engine's own form; those of the tuples and their log are SOURCE.
    PACKAGES: tuple = ()
    SOURCE = ('zanzibar.setengine', 'zanzibar.store')
    #: How a read comes to see another process's writes.
    freshness = 'every read sees all that is committed'

    def __init__(self, session: Session):
        self.session = session
        self.store = self.open()

    def open(self):
        raise NotImplementedError

    @staticmethod
    def build(session: Session) -> str:
        raise NotImplementedError

    def check(self, *q) -> bool:
        got = self.store.check(*q)
        self.session.rollback()
        return got

    def catch_up(self) -> None:
        """What a process has to do before a read, to see what other processes wrote."""

    def can_see(self, user: str, obj: str, ids=None):
        """What can X see: the library's own form of the answer, or the app's numbers with ``ids``."""
        got = self.store.lookup_bitmap('...', 'user', user, object_type=obj, relation='can_view', ids=ids)
        self.session.rollback()
        return got

    def who_can(self, relation: str, o_type: str, name: str, ids=None):
        got = self.store.lookup_reverse_bitmap(relation, o_type, name, subject_type='user', ids=ids)
        self.session.rollback()
        return got

    def expand(self, relation: str, o_type: str, name: str):
        got = self.store.expand(relation, o_type, name)
        self.session.rollback()
        return got

    def write(self, op: str, raw: tuple) -> int:
        return (self.store.add_tuple if op == 'add' else self.store.remove_tuple)(*raw)

    def pairs(self, mark: int | None = None) -> int | None:
        """Pairs of the closure changed since ``mark`` (None: the mark itself). Only the graph index has any."""
        return None

    def behind(self, token: int) -> str | None:
        """What of the engine's stored form does not hold the write ``token`` yet."""
        return None

    def _mark(self, column, store, token) -> str | None:
        from sqlalchemy import select
        with self.session.get_bind().connect() as c:
            at = c.execute(select(column).where(store == STORE)).scalar()
        return None if at == token else f'the stored form is at {at}, the write is {token}'

    @classmethod
    def tables(cls) -> dict:
        """``{table: 'source' or 'engine'}``, from the models themselves: a table the engine gets later is in here by itself."""
        out = {}
        for m in SQLModel._sa_registry.mappers:
            mod, name = m.class_.__module__, m.local_table.name
            if any(mod.startswith(p) for p in (*cls.PACKAGES, *cls.SOURCE)):
                out[name] = 'engine' if any(mod.startswith(p) for p in cls.PACKAGES) else 'source'
        return out


class SetSide(Engine):
    freshness = 'one query for the log before each read, when other processes write (throughput; "caught up first")'

    def open(self):
        from zanzibar.store import TupleSource
        got = TupleSource(self.session, STORE)
        self.session.rollback()
        return got

    @staticmethod
    def build(session: Session) -> str:
        return 'nothing to build: the engine loads every tuple at each open'

    def catch_up(self) -> None:
        self.session.rollback()
        self.store.catch_up_evaluator()
        self.session.rollback()

    def check(self, *q) -> bool:
        return self.store.check(*q)

    def can_see(self, user, obj, ids=None):
        return self.store.engine.lookup_bitmap('...', 'user', user, object_type=obj, relation='can_view', ids=ids or own_ids())

    def who_can(self, relation, o_type, name, ids=None):
        return self.store.engine.lookup_reverse_bitmap(relation, o_type, name, subject_type='user', ids=ids or own_ids())

    def expand(self, relation, o_type, name):
        """As ``Store.expand`` turns the engine's answer into names."""
        from zanzibar import ExpandResult
        m, key = self.store.engine.expand(relation, o_type, name), self.store.engine.interner.key
        keys = frozenset(key(i) for i in m.pos) | frozenset(m.ipos)
        return ExpandResult(keys=keys, markers=frozenset(m.stars), excluded_keys=(frozenset(key(i) for i in m.neg) | frozenset(m.ineg)) - keys)

    def write(self, op, raw):
        token = (self.store.add if op == 'add' else self.store.remove)(*raw)
        self.session.commit()
        return token


class BitmapSide(Engine):
    PACKAGES = ('zanzibar.bitmapengine',)

    def open(self):
        from zanzibar.store.bitmap import BitmapStore
        return BitmapStore(self.session, STORE)

    @staticmethod
    def build(session):
        from zanzibar.store.bitmap import build_bitmap_view
        build_bitmap_view(session, STORE)
        return 'build_bitmap_view'

    def behind(self, token):
        from zanzibar.bitmapengine import BmStore
        return self._mark(BmStore.watermark, BmStore.store_id, token)


class GraphSide(Engine):
    PACKAGES = ('zanzibar.graphindex',)

    def open(self):
        from zanzibar import Store
        got = Store(self.session, STORE)
        self.session.rollback()
        return got

    @staticmethod
    def build(session):
        from zanzibar.store import build_index
        return f'build_index, {build_index(session, STORE).constructor}'

    def pairs(self, mark=None):
        from sqlalchemy import func, select
        from zanzibar.graphindex.outbox import DeltaOutbox
        with self.session.get_bind().connect() as c:
            if mark is None:
                return c.execute(select(func.max(DeltaOutbox.id)).where(DeltaOutbox.store_id == STORE)).scalar() or 0
            return c.execute(select(func.count()).select_from(DeltaOutbox).where(DeltaOutbox.store_id == STORE, DeltaOutbox.id > mark)).scalar_one()

    def behind(self, token):
        from zanzibar.store.models import IndexCursor
        return self._mark(IndexCursor.applied_log_id, IndexCursor.index_store_id, token)


SIDES = {'set': SetSide, 'bitmap': BitmapSide, 'graph': GraphSide}


def load_models() -> None:
    import zanzibar.bitmapengine.models  # noqa: F401
    import zanzibar.graphindex.models  # noqa: F401
    import zanzibar.setengine.models  # noqa: F401
    import zanzibar.store.models  # noqa: F401


def answer_of(got) -> tuple[str, int]:
    """``(digest, size)`` of an answer in the app's own numbers."""
    assert not got.unmapped
    ids, refused = sorted(got.bitmap()), sorted(got.excluded_bitmap())
    return digest(got.covers_all, ids, refused), size_of(got)


def size_of(got) -> int:
    return len(got.excluded_bitmap()) if got.covers_all else len(got.bitmap())


def expand_answer(got) -> tuple[str, int]:
    """What the answer covers: a key that a marker covers may be listed or not."""
    shapes = {(m[0], m[1]) for m in got.markers}
    keys = sorted(k for k in got.keys if (k[0], k[2]) not in shapes)
    return digest(keys, sorted(shapes), sorted(got.excluded_keys)), len(got.keys)


# ---------------------------------------------------------------------------
# Disk
# ---------------------------------------------------------------------------

def sizes(target: base.Target, eng, listed: dict) -> dict:
    """Bytes of tables and of indexes apart, for the engine's own tables and those of the tuples. A
    library table that is not in the engine's list is counted and named in ``unlisted``."""
    rows, more = [], {}
    with eng.connect() as c:
        if target.kind == 'pg':
            rows = [tuple(r) for r in c.execute(text(
                'select c.relname, pg_table_size(c.oid), pg_indexes_size(c.oid) from pg_class c join pg_namespace n on n.oid = c.relnamespace '
                "where n.nspname = :s and c.relkind = 'r'"), dict(s=target.schema_name))]
            dead, runs = c.execute(text('select coalesce(sum(n_dead_tup), 0), coalesce(sum(autovacuum_count), 0) from pg_stat_user_tables '
                                        'where schemaname = :s'), dict(s=target.schema_name)).one()
            more = dict(dead_rows=int(dead), autovacuum_runs=int(runs))
        else:
            parts: dict = {}
            for table, kind, n in c.execute(text('select m.tbl_name, m.type, sum(s.pgsize) from dbstat s join sqlite_master m on m.name = s.name '
                                                 'where s.aggregate = 1 group by 1, 2')):
                parts.setdefault(table, dict(table=0, index=0))[kind] += n
            rows = [(t, p['table'], p['index']) for t, p in parts.items()]
            more = dict(file_mb=round(target.path.stat().st_size / 2**20, 2), log_mb=round(base.file_mb(target.path) - target.path.stat().st_size / 2**20, 2),
                        free_mb=round(c.execute(text('pragma freelist_count')).scalar_one() * c.execute(text('pragma page_size')).scalar_one() / 2**20, 2))
    mb = lambda n: round(float(n) / 2**20, 3)  # noqa: E731
    group: dict = {k: dict(tables_mb=0.0, indexes_mb=0.0) for k in ('source', 'engine', 'unlisted')}
    for name, heap, index in rows:
        g = group[listed.get(name, 'unlisted')]
        g['tables_mb'], g['indexes_mb'] = round(g['tables_mb'] + mb(heap), 3), round(g['indexes_mb'] + mb(index), 3)
    return dict(tables_mb=round(sum(g['tables_mb'] for g in group.values()), 3), indexes_mb=round(sum(g['indexes_mb'] for g in group.values()), 3),
                by_owner=group, unlisted=sorted(n for n, h, i in rows if n not in listed and h + i > 65536),
                by_table={n: [mb(h), mb(i)] for n, h, i in sorted(rows) if h + i > 65536}, **more)


# ---------------------------------------------------------------------------
# The stages, each in a process of its own
# ---------------------------------------------------------------------------

class Cut(BaseException):
    """One call ran into its limit."""


@contextlib.contextmanager
def limit(seconds: float | None):
    if not seconds:
        yield
        return

    def ring(*_):
        raise Cut
    old = signal.signal(signal.SIGALRM, ring)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


class Stage:
    """What every stage has: the spec of the cell, the target, the records and the meter."""

    def __init__(self, spec: dict):
        warnings.filterwarnings('ignore', message='.*', category=base.UnprovenExtensionWarning)
        load_models()
        self.spec, self.a = spec, argparse.Namespace(**spec['args'])
        self.side = SIDES[self.a.backend]
        self.target = base.Target(self.a.db, Path(spec['dir']), spec['dsn'])
        self.target.wal, self.target.schema_name = True, spec['schema']
        self.target.path = Path(spec['path']) if spec['path'] else None
        self.obj, self.prefix = base.SUBJECT[self.a.world]
        self.meter = Meter(self.target, spec['idle'], least=self.a.least)
        self.wrong, self.sizes = 0, {}

    def emit(self, phase: str, **kw) -> None:
        emit(self.spec, phase, **kw)

    def at(self, what: str) -> None:
        Path(self.spec['progress']).write_text(what)

    def expect(self, ok: bool, what: str, **more) -> None:
        if not ok:
            self.wrong += 1
            self.emit('assertion_failed', where=what, **more)

    def connect(self):
        self.eng = self.target.engine()         # its first connection only asks who is there
        self.eng.dispose()
        self.meter.track(self.eng)
        self.stmts = base.Stmts(self.eng)
        return self.eng

    def questions(self) -> dict:
        q = json.loads(Path(self.spec['questions']).read_text())
        q['checks'] = [(c, tuple(x)) for c, x in q['checks']]
        q['reverses'] = [(label, tuple(x)) for label, x in q['reverses']]
        return q

    # -- seed and build ---------------------------------------------------- #

    def seed(self) -> None:
        a = self.a
        w = make_world(a)
        eng = self.connect()
        mark = self.meter.now()
        self.at('tuples')
        n = base.seed(eng, STORE, gen.schema_text(a.world), gen.generate(w))
        spent = self.meter.since(mark)
        self.at('settle')
        settle = base.settle_db(eng)
        qs = (gen.jira_queries if a.world == 'jira' else gen.confluence_queries)(w, n_checks=a.checks, n_reverse=a.reverses)
        body = json.dumps(dict(checks=qs['checks'], lookups=qs['lookups'], reverses=qs['reverses'], writes=write_plan(w, a.write_reps, a.wide_reps, a.seed),
                               objects=w.index.n_issues if a.world == 'jira' else w.index.n_pages))
        Path(self.spec['questions']).write_text(body)
        self.emit('seed', tuples=n, counts=w.counts, settle_s=settle, questions_sha=hashlib.sha256(body.encode()).hexdigest()[:16], **spent,
                  settings=base.db_settings(eng))

    def build(self) -> None:
        eng = self.connect()
        before = base.proc_mb('VmRSS')
        with Session(eng) as s:
            self.at('building')
            mark, wal = self.meter.now(), self.meter.wal()
            how = self.side.build(s)
            spent, wal = self.meter.since(mark), None if wal is None else self.meter.wal() - wal
        self.at('settle')
        settle = base.settle_db(eng)
        with eng.connect() as c:
            rows = {t: c.execute(text(f'select count(*) from {t}')).scalar_one() for t, whose in self.side.tables().items() if whose == 'engine'}
        self.emit('build', how=how, statements=self.stmts.n, rows=rows, wal_mb=None if wal is None else round(wal / 2**20, 1), settle_s=settle,
                  rss_before_mb=before, rss_peak_mb=base.proc_mb('VmHWM'), **spent)

    def disk(self) -> None:
        when = self.spec['when']
        eng = self.connect()
        seconds = None
        if when == 'vacuumed':
            t0 = time.perf_counter()
            with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
                c.execute(text('vacuum analyze' if self.target.kind == 'pg' else 'vacuum'))
                if self.target.kind == 'sqlite':
                    c.execute(text('pragma wal_checkpoint(truncate)')).all()
            seconds = round(time.perf_counter() - t0, 2)
        self.emit('disk', when=when, vacuum_s=seconds, **sizes(self.target, eng, self.side.tables()))

    # -- opening ------------------------------------------------------------ #

    def open(self) -> None:
        """A new process up to its first answer. Python's own start and the imports are apart."""
        started = time.monotonic() - self.spec['spawned']
        q = json.loads(Path(self.spec['questions']).read_text())['checks'][0][1]
        eng = self.connect()
        gc.collect()
        before = base.proc_mb('VmRSS')
        mark = self.meter.now()
        self.at('opening')
        with Session(eng) as s:
            t0 = time.perf_counter()
            e = self.side(s)
            t1 = time.perf_counter()
            e.check(*q)
            t2 = time.perf_counter()
            spent = self.meter.since(mark)
            gc.collect()
            self.emit('open', start_s=round(started, 3), open_s=round(t1 - t0, 4), first_check_s=round(t2 - t1, 4), statements=self.stmts.n,
                      rss_before_mb=before, rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=base.proc_mb('VmHWM'), **spent)

    # -- reads --------------------------------------------------------------- #

    def ask(self, op: str, questions: list, call, answer, size, rounds: int, cap: float | None = None, split=None, name=str, **more) -> list:
        """Times ``call(q)`` for every question: a first pass, then ``rounds`` more, whose times are the
        figures (the first pass's when nothing else was in the time box). ``answer`` turns a result into
        what the engines are compared by, outside the time. ``split``: a record per class of answer."""
        box, answers, first, stopped = self.a.op_box, {}, [], None
        used_up = f'the time box of {box:g} s was used up'

        def one(q) -> tuple:
            self.at(f'{op} {name(q)}')
            n0, t0, c0 = self.stmts.n, time.perf_counter_ns(), time.process_time_ns()
            with limit(cap):
                got = call(q)
            c1, t1 = time.process_time_ns(), time.perf_counter_ns()
            return t1 - t0, c1 - c0, self.stmts.n - n0, got

        def record(part: str, runs: list, spent: dict, which: str, cut: str | None) -> None:
            n, server = len(runs), spent['server_cpu_s']
            serve = serving(server)
            keep = {r[4] for r in runs}
            firsts = latency([r[0] for r in first if r[4] in keep])
            self.emit('op', op=op + part, **latency([r[0] for r in runs]),
                      first_p50_ms=firsts['p50_ms'], first_max_ms=firsts['max_ms'],
                      which=which, distinct=len({r[4] for r in runs}), asked=len(questions), stopped=stopped, repeats_stopped=cut,
                      size_p50=percentile([r[3] for r in runs], 0.5), size_max=max(r[3] for r in runs),
                      statements_p50=percentile([r[2] for r in runs], 0.5), statements_max=max(r[2] for r in runs),
                      client_cpu_ms=round(sum(r[1] for r in runs) / n / 1e6, 4), server_cpu_ms=None if serve is None else round(serve / n * 1e3, 4),
                      ended_cpu_ms=None if serve is None else round(server['ended'] / n * 1e3, 4), answers={k: v for k, v in answers.items() if k in keep}, **{k: v for k, v in spent.items() if k != 'client_cpu_s'},
                      **more)

        mark, began = self.meter.now(), time.perf_counter()
        for q in questions:
            if time.perf_counter() - began > box:
                stopped = f'after {len(first)} of {len(questions)}: {used_up}'
                break
            try:
                ns, cpu, sent, got = one(q)
            except Cut:
                self.eng.dispose()
                stopped = f'after {len(first)} of {len(questions)}: one call was cut at {cap:g} s'
                break
            answers[name(q)], n = answer(got)
            first.append((ns, cpu, sent, n, name(q)))
        spent = self.meter.since(mark)
        if not first:
            self.emit('op', op=op, count=0, asked=len(questions), stopped=stopped, answers={}, **more)
            return []
        known = self.sizes[op] = {r[4]: r[3] for r in first}
        parts = {'': [q for q in questions if name(q) in known]}
        if split:
            parts = {}
            for q in questions:
                if name(q) in known:
                    parts.setdefault(split(answers[name(q)]), []).append(q)
        for part, qs in parts.items():
            runs, mark, began = [], self.meter.now(), time.perf_counter()
            changed: list = []
            again, cut = [] if stopped else qs * rounds, None       # after a cut first pass there are none
            try:
                for q in again:
                    if time.perf_counter() - began > box:
                        cut = f'after {len(runs)} of {len(again)}: {used_up}'
                        break
                    ns, cpu, sent, got = one(q)
                    n = size(got)
                    if n != known[name(q)]:
                        changed.append((name(q), known[name(q)], n))
                    runs.append((ns, cpu, sent, n, name(q)))
            except Cut:
                cut = f'after {len(runs)} of {len(again)}: one call was cut at {cap:g} s'
            own = self.meter.since(mark) if runs else spent
            self.expect(not changed, 'the same question twice, two answers', op=op, changed=changed[:5])
            keep = {name(q) for q in qs}
            record(part, runs or [r for r in first if r[4] in keep], own, 'repeat' if runs else 'first pass', cut)
        return list(answers)

    def reads(self) -> None:
        a, qs = self.a, self.questions()
        eng = self.connect()
        with Session(eng) as s:
            self.at('opening')
            e = self.side(s)
            gc.collect()
            opened = base.proc_mb('VmRSS')
            truth: dict = {}

            def seen(got) -> tuple:
                return bool(got), int(got)
            named = lambda q: ' '.join(q[1])  # noqa: E731
            checks = list({named(q): q for q in qs['checks']}.values())
            for op, fresh in (('check', False), *([('check, caught up first', True)] if self.side is SetSide else [])):
                def check(q, fresh=fresh):
                    if fresh:
                        e.catch_up()
                    return e.check(*q[1])
                self.ask(op, checks, check, seen, int, a.check_rounds, split=lambda ok: ', allowed' if ok else ', refused', name=named,
                         freshness=self.side.freshness)
            bits = [e.check(*q[1]) for q in checks]
            Path(self.spec['known']).write_text(json.dumps([[*q[1], ok] for q, ok in zip(checks, bits, strict=True)]))
            thing = lambda q: q[1][2]  # noqa: E731
            objects = [*{thing(q): q for q in qs['reverses']}.values()]
            self.ask('expand', objects, lambda q: e.expand(*q[1]), expand_answer, lambda got: len(got.keys), a.lookup_reps, a.call_cap, name=thing)
            ids = own_ids()

            def bare(got) -> tuple:             # the library's numbers mean nothing to another engine
                return size_of(got), size_of(got)
            self.ask('who can see Y', objects, lambda q: e.who_can(*q[1]), answer_of if self.side is SetSide else bare, size_of,
                     a.lookup_reps, a.call_cap, name=thing)
            people = sorted((x for x in qs['lookups'] if x[0] != 'ghost'), key=lambda x: ('groupless', 'typical', 'heavy', 'nested').index(x[0]))
            people = [*{x[0]: x for x in reversed(people)}.values()][::-1] + people     # one of each kind first
            people = [*{x[1]: x for x in people}.values()]
            who = lambda q: q[1]  # noqa: E731
            asked = self.ask('what can X see', people, lambda q: e.can_see(q[1], self.obj), answer_of if self.side is SetSide else bare, size_of,
                             a.lookup_reps, a.call_cap, name=who)
            if self.side is not SetSide:        # it knows no other numbers than the app's: this is what was just measured
                self.ask('who can see Y, own ids', objects, lambda q: e.who_can(*q[1], ids=ids), answer_of, size_of, 1, a.call_cap, name=thing)
                self.ask('what can X see, own ids', people, lambda q: e.can_see(q[1], self.obj, ids), answer_of, size_of, 1, a.call_cap, name=who)
                for op in ('who can see Y', 'what can X see'):      # only the second form is compared with the other engines
                    one, other = self.sizes.get(op, {}), self.sizes.get(f'{op}, own ids', {})
                    self.expect(all(one[k] == other[k] for k in one.keys() & other.keys()), 'the two forms of a lookup differ in size', op=op)
            # Two referees outside every time: check, which walks from the object, and a person who is nobody.
            rnd = random.Random(a.seed + 3)
            slow = self.side is SetSide and a.scale > 0.1       # a lookup takes minutes there, and this asks again
            for user in [] if slow else asked:
                self.at(f'referee {user}')
                got = e.can_see(user, self.obj, ids).bitmap()
                some = rnd.sample(range(qs['objects']), min(50, qs['objects']))
                self.expect([i in got for i in some] == [e.check('...', 'user', user, 'can_view', self.obj, f'{self.prefix}{i}') for i in some],
                            'check and "what can X see" disagree', user=user)
            nobody = e.can_see('ghost0', self.obj, ids).bitmap()
            self.expect(all(e.check('...', 'user', 'ghost0', 'can_view', self.obj, f'{self.prefix}{i}') for i in list(nobody)[:50]),
                        'a person who is nobody sees something that check refuses')
            gc.collect()
            self.emit('memory', of='one process, after the reads', rss_opened_mb=opened, rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=base.proc_mb('VmHWM'),
                      server_mb=backends_mb(self.meter.mine))

    # -- writes --------------------------------------------------------------- #

    def writes(self) -> None:
        eng = self.connect()
        plans = self.questions()['writes']
        with Session(eng) as s:
            self.at('opening')
            e = self.side(s)
            token = e.store.watermark()
            s.rollback()
            whole = self.meter.now()
            for plan in plans:
                token = self.write(e, plan, token)
            back = self.meter.since(whole)
            gc.collect()
            self.emit('writes_done', background_cpu_s=None if back['server_cpu_s'] is None else {k: back['server_cpu_s'][k] for k in BACKGROUND},
                      rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=base.proc_mb('VmHWM'), server_mb=backends_mb(self.meter.mine), **back)

    def write(self, e: Engine, plan: dict, token: int) -> int:
        """One kind of write: applied, looked at, taken back, looked at, ``reps`` times. The probes ask the
        engine itself, and have to change with the write."""
        did: dict = {'insert': [], 'delete': []}
        answers: dict = {}
        flips, refused, stopped, began, start = 0, None, None, time.perf_counter(), self.meter.now()
        ask = lambda probes: [e.check(*q) for q in probes]  # noqa: E731
        for i, rep in enumerate(plan['reps']):
            if time.perf_counter() - began > self.a.op_box:
                stopped = f"after {i} of {len(plan['reps'])}: the time box of {self.a.op_box:g} s was used up"
                break
            ops = [(op, tuple(raw)) for op, raw in rep['ops']]
            states = [ask(rep['probes'])]
            for what, todo in (('insert', ops), ('delete', [('remove' if op == 'add' else 'add', raw) for op, raw in reversed(ops)])):
                self.at(f"{plan['kind']} {what} {i}")
                pairs, wal, n0, a = e.pairs(), self.meter.wal(), self.stmts.n, self.meter.snapshot()
                c0, t0 = time.process_time_ns(), time.perf_counter_ns()
                try:
                    tokens = [e.write(op, raw) for op, raw in todo]
                except Exception as exc:        # a refusal of the library is a result
                    e.session.rollback()
                    refused = f'{type(exc).__name__}: {str(exc)[:160]}'
                    self.expect(what == 'insert', 'a write could not be taken back', kind=plan['kind'], error=refused)
                    break
                t1, c1 = time.perf_counter_ns(), time.process_time_ns()
                sent = self.stmts.n - n0
                cpu = self.meter.share(a, self.meter.snapshot() if a else None)
                did[what].append((t1 - t0, c1 - c0, sent, None if pairs is None else e.pairs(pairs), serving(cpu), None if wal is None else self.meter.wal() - wal,
                                  cpu and cpu['ended']))
                late = self.missing(e, todo, tokens, token)
                self.expect(not late, 'a write is not all in the database when it returns', kind=plan['kind'], step=what, missing=late)
                token = tokens[-1]
                states.append(ask(rep['probes']))
            if refused:
                # What went in before the refusal comes out again; the figures of this kind end here.
                self.at(f"{plan['kind']} taking back")
                for op, raw in reversed(ops):
                    if self.stored(raw) == (op == 'add'):
                        token = e.write('remove' if op == 'add' else 'add', raw)
                break
            flips += sum(x != y for x, y in zip(states[0], states[1], strict=True))
            self.expect(states[0] == states[2], 'answers differ after a write that was taken back', kind=plan['kind'])
            answers[str(i)] = ''.join('01'[x] for s in states[:2] for x in s)
        if not refused:
            self.expect(flips > 0, 'the write changes no answer', kind=plan['kind'])
        spent = self.meter.since(start)
        for what, runs in did.items():
            mean = lambda k: None if not runs or runs[0][k] is None else round(sum(r[k] for r in runs) / len(runs), 6)  # noqa: E731, B023
            cpu, server, ended = mean(1), mean(4), mean(6)
            self.emit('op', op=f"{what}: {plan['kind']}", wide=plan['wide'], target=plan['target'], **latency([r[0] for r in runs]), which='each once',
                      asked=len(plan['reps']), stopped=refused or stopped, refused=bool(refused), tuples=len(plan['reps'][0]['ops']),
                      size_p50=percentile([r[3] for r in runs if r[3] is not None], 0.5), size_max=max((r[3] for r in runs if r[3] is not None), default=None),
                      size_is='pairs of the closure that changed' if self.side is GraphSide else None,
                      statements_p50=percentile([r[2] for r in runs], 0.5), statements_max=max((r[2] for r in runs), default=None),
                      client_cpu_ms=None if cpu is None else round(cpu / 1e6, 4), server_cpu_ms=None if server is None else round(server * 1e3, 4),
                      ended_cpu_ms=None if ended is None else round(ended * 1e3, 4),
                      wal_bytes=mean(5), flips=flips, answers=answers, load=spent['load'], others_cores=spent['others_cores'], clean=spent['clean'])
        return token

    def stored(self, raw: tuple) -> bool:
        cols = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
        with self.eng.connect() as c:
            return c.execute(text('select count(*) from zanzibar_relation_tuple where store_id = :s and ' + ' and '.join(f'{x} = :{x}' for x in cols)),
                             dict(zip(cols, raw, strict=True), s=STORE)).scalar_one() > 0

    def missing(self, e: Engine, ops: list, tokens: list, before: int) -> list:
        """What another connection does not find of a write that has returned."""
        if e.session.in_transaction():
            e.session.rollback()
        bad = [f'{op} {raw}' for op, raw in ops if self.stored(raw) != (op == 'add')]
        with self.eng.connect() as c:
            logged = c.execute(text('select count(*) from zanzibar_tuple_log where store_id = :s and id > :b'), dict(s=STORE, b=before)).scalar_one()
        if logged != len(ops) or tokens != sorted(set(tokens)) or tokens[0] <= before:
            bad.append(f'{logged} log rows for {len(ops)} tuples')
        return bad + [x for x in [e.behind(tokens[-1])] if x]

    # -- one client of the throughput ----------------------------------------- #

    def client(self) -> None:
        """Works from ``go`` until the end and reports when each operation ended. A retry is counted and
        done again, an error is counted by its name; neither is an operation done."""
        from sqlalchemy.exc import OperationalError
        from zanzibar import StaleLookupIds, StaleRead
        role, me = self.spec['role'], self.spec['client']
        known = json.loads(Path(self.spec['known']).read_text())
        qs = self.questions()
        people = [u for label, u in qs['lookups'] if label != 'ghost']
        for x in (known, people):       # they come kind by kind, and a slow engine gets through the first few only
            random.Random(self.a.seed).shuffle(x)           # the same order for every engine
        issue = qs['writes'][0]['reps'][0]['ops']
        eng = self.connect()
        out: dict = dict(done={}, ns={}, errors={}, retries={}, wrong=0, asked=0, cut=0, people=[])
        checked: set = set()
        with Session(eng) as s:
            e = self.side(s)
            e.check(*known[0][:6])
            print('ready ' + json.dumps(dict(pids=sorted(self.meter.mine))), flush=True)
            start, end = map(float, sys.stdin.readline().split())
            # A turn for each kind of work: with one for all, every tenth would always meet the same people.
            i, turn, ids = me * 7919, dict(check=me * 7919, lookup=me * 7919, write=0), own_ids() if self.side is SetSide else None

            def step(kind: str):
                if kind == 'write':
                    for op, raw in issue:
                        e.write(op, tuple(raw))
                    for op, raw in reversed(issue):
                        e.write('remove' if op == 'add' else 'add', tuple(raw))
                    return
                e.catch_up()
                if kind == 'lookup':
                    who = people[turn[kind] % len(people)]
                    e.can_see(who, self.obj, ids)
                    if who not in out['people']:
                        out['people'].append(who)
                    return
                at = turn[kind] % len(known)
                q = known[at]
                out['asked'] += 1
                out['wrong'] += e.check(*q[:6]) != q[6]
                checked.add(at)
            over = end + self.a.client_grace
            with contextlib.suppress(Cut), limit(max(0.01, over - time.monotonic())):
                while time.monotonic() < end:
                    kind = role if role != 'mix' else 'lookup' if i % 10 == 9 else 'check'
                    t0 = time.perf_counter_ns()
                    out['cut'] = 1
                    try:
                        step(kind)
                    except Exception as exc:
                        s.rollback()
                        again = isinstance(exc, (StaleRead, StaleLookupIds)) or (isinstance(exc, OperationalError) and re.search(
                            'locked|busy|deadlock|serializ', str(exc)))
                        if kind == 'write':     # half of the issue may be in: start from a clean one
                            for op, raw in issue:
                                with contextlib.suppress(Exception):
                                    if self.stored(tuple(raw)):
                                        e.write('remove', tuple(raw))
                        box = out['retries' if again else 'errors']
                        box[type(exc).__name__] = box.get(type(exc).__name__, 0) + 1
                        i += not again
                        turn[kind] += not again
                        out['cut'] = 0
                        continue
                    now = time.monotonic()
                    out['done'].setdefault(kind, []).append(round(now, 5))
                    if start <= now < end:
                        out['ns'].setdefault(kind, []).append(time.perf_counter_ns() - t0)
                    out['cut'] = 0
                    i += 1
                    turn[kind] += 1
        out.update(checks=sorted(checked), checks_known=len(known), pids=sorted(self.meter.mine), rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=base.proc_mb('VmHWM'))
        print(json.dumps(out), flush=True)


def backends_mb(pids: set) -> float | None:
    """Memory of the server processes themselves; what they touch of the shared buffers is not theirs."""
    got = []
    for p in pids:
        with contextlib.suppress(OSError):
            got += [int(x.split()[1]) / 1024 for x in Path(f'/proc/{p}/status').read_text().splitlines() if x.startswith('RssAnon:')]
    return round(sum(got), 1) if got else None


def make_world(a) -> gen.World:
    return gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth, n_users=a.users,
                          **({'restricted_share': a.restricted_share, 'overlap': a.overlap} if a.world == 'confluence' else {}))


def write_plan(w: gen.World, reps: int, wide: int, seed: int) -> list:
    """The writes of a site: small ones (one issue or page, one person) and wide ones (a big group, a page
    restriction). ``probes`` are checks that bear on the write; at least one asks for the written thing itself."""
    r, ix = random.Random(seed + 7), w.index
    P = lambda u, rel, t, n: ('...', 'user', u, rel, t, n)  # noqa: E731
    big = max(ix.groups, key=lambda g: (len(ix.group_users[g]), g))
    small = min(ix.groups, key=lambda g: (len(ix.group_users[g]), g))
    outside = [u for u in ix.users if u not in ix.group_users[small]]
    crowd = ix.group_users[big]
    out = []
    pages = w.world == 'confluence'
    obj, prefix = base.SUBJECT[w.world]
    n_obj = ix.n_pages if pages else ix.n_issues

    def add(kind: str, is_wide: bool, target: str, n: int, mk) -> None:
        out.append(dict(kind=kind, wide=is_wide, target=target, reps=[dict(zip(('ops', 'probes'), mk(i), strict=True)) for i in range(n)]))

    def thing(i):
        name = f'{prefix}W{i}'
        some = r.sample(ix.users, 3)
        probes = [P(u, 'can_view', obj, name) for u in some]
        if not pages:
            return ([('add', ('...', 'project', f'P{r.randrange(ix.n_projects)}', 'project', obj, name)), ('add', P(some[0], 'reporter', obj, name)),
                     ('add', P(some[1], 'assignee', obj, name))], [*probes, P(some[0], 'reporter', obj, name)])
        parent = r.randrange(n_obj)
        return ([('add', ('...', 'space', f'SP{ix.p_space[parent]}', 'home_space', obj, name)), ('add', ('...', 'page', f'PG{parent}', 'parent', obj, name)),
                 *(('add', ('...', t, '*', rel, obj, name)) for rel in ('view_open', 'edit_open') for t in ('user', 'anonymous'))],
                [*probes, P(some[0], 'view_open', obj, name)])
    add(f'one new {"page" if pages else "issue"}', False, 'a random place', reps, thing)
    add('one person joins a small group', False, f'{small}, {len(ix.group_users[small])} members', reps, lambda i: (
        [('add', P(outside[i % len(outside)], 'member', 'group', small))],
        [P(outside[i % len(outside)], 'member', 'group', small), *(P(outside[i % len(outside)], 'can_view', obj, f'{prefix}{r.randrange(n_obj)}') for _ in range(5))]))

    of = ix.p_space if pages else ix.t_project
    count: dict = {}
    for x in of:
        count[x] = count.get(x, 0) + 1
    holders = ix.space_groups if pages else ix.proj_role_groups
    place = max((x for x in count if big not in holders[x]), key=lambda x: (count[x], x), default=None)
    if place is not None:
        where, relation = (('space', f'SP{place}'), 'perm_view') if pages else (('project', f'P{place}'), 'role_developers')
        inside = [i for i, x in enumerate(of) if x == place][:3]
        some = r.sample(crowd, min(10, len(crowd)))
        add(f'a big group gets a {where[0]}', True, f'{big}, {len(crowd)} members, {where[1]} with {count[place]} {obj}s', wide, lambda i: (
            [('add', ('member', 'group', big, relation, *where))],
            [('member', 'group', big, relation, *where), *(P(u, relation, *where) for u in some), *(P(u, 'can_view', obj, f'{prefix}{x}') for u in some for x in inside)]))
    if pages:
        size = [1] * n_obj
        for p in range(n_obj - 1, -1, -1):
            if ix.p_parent[p] >= 0:
                size[ix.p_parent[p]] += size[p]
        root = max((p for p in range(n_obj) if p not in ix.p_list), key=lambda p: size[p])
        two, some = r.sample(ix.users, 2), r.sample(ix.users, 10)
        add('a page is restricted', True, f'PG{root}, {size[root]} pages in its tree', wide, lambda i: (
            [*(('remove', ('...', t, '*', 'view_open', obj, f'PG{root}')) for t in ('user', 'anonymous')),
             *(('add', P(u, 'restricted_viewer', obj, f'PG{root}')) for u in two)],
            [P(two[0], 'restricted_viewer', obj, f'PG{root}'), *(P(u, 'can_view', obj, f'PG{root}') for u in some)]))
    return out


# ---------------------------------------------------------------------------
# The supervisor
# ---------------------------------------------------------------------------

def emit(spec: dict, phase: str, **kw) -> None:
    rec = dict(phase=phase, at=datetime.datetime.now().isoformat(timespec='seconds'), **spec['key'])
    rec.update({'load': base.load1(), **kw})
    out = Path(spec['out'])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('a') as fh:
        fh.write(json.dumps(rec, default=str) + '\n')
    print(f'[{phase}] ' + json.dumps({k: v for k, v in kw.items() if k != 'answers'}, default=str)[:300], flush=True)


def tree_rss_mb(pids: list) -> float:
    total = 0.0
    for p in pids:
        with contextlib.suppress(OSError):
            total += sum(int(x.split()[1]) for x in Path(f'/proc/{p}/status').read_text().splitlines() if x.startswith('VmRSS:')) / 1024
    return total


class Cell:
    """Runs the stages of one cell and watches them. What stops a stage is recorded with where it stood;
    a stage that cannot run because of it is recorded as not run."""

    def __init__(self, a):
        load_models()
        self.a = a
        dbdir = Path(a.dbdir)
        dbdir.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix='full-', dir=dbdir))
        self.target = base.make_target(a, self.dir)
        self.target.wal = True
        self.failed = self.limits = 0
        self.disks: list = []                   # the server's, beside our own
        self.dirty = False                      # a killed write may be in: the known answers no longer bind
        self.key = dict(site=a.world, profile=a.profile, scale=a.scale, share=a.restricted_share if a.world == 'confluence' else None, users=a.users,
                        seed=a.seed, engine=a.backend, db=a.db, run=f'{time.time_ns()}')
        self.spec = dict(args={k: v for k, v in vars(a).items() if k != 'dsn'}, key=self.key, out=str(base.resolve_out(a.out)), dir=str(self.dir), idle=False,
                         dsn=self.target.dsn, schema=None, path=None, **{n: str(self.dir / f'{n}.json') for n in ('questions', 'known', 'progress')})
        self.app = f"tk334-{self.key['run']}"

    def emit(self, phase: str, **kw) -> None:
        emit(self.spec, phase, **kw)

    def idle(self) -> None:
        """Waits for a quiet machine. When it does not come, the figures are taken and called not clean."""
        t0 = time.monotonic()
        while (base.load1() or 0.0) > base.MAX_LOAD and time.monotonic() - t0 < self.a.idle_wait:
            time.sleep(2.0)
        self.spec['idle'] = (base.load1() or 0.0) <= base.MAX_LOAD
        self.emit('idle', waited_s=round(time.monotonic() - t0, 1), reached=self.spec['idle'])

    def spawn(self, stage: str, n: int = 0, **more) -> subprocess.Popen:
        path = self.dir / f'spec-{stage}-{n}.json'
        path.write_text(json.dumps({**self.spec, 'spawned': time.monotonic(), **more}))
        env = dict(os.environ, PYTHONPATH=f"{base.ROOT}{os.pathsep}{base.ROOT / 'src'}", PGAPPNAME=self.app, PYTHONHASHSEED='0')
        pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE) if stage == 'client' else dict(stdin=subprocess.DEVNULL)
        err = self.dir / f'err-{stage}-{n}.txt'
        with err.open('w') as fh:
            child = subprocess.Popen([sys.executable, '-m', 'benchmarks.full_scale', stage, str(path)], cwd=base.ROOT, env=env, text=True, stderr=fh, **pipes)
        child.err = err
        return child

    def breach(self, pids: list, deadline: float) -> str | None:
        a = self.a
        if time.monotonic() > deadline:
            return 'time'
        if tree_rss_mb(pids) > a.rss_cap_mb:
            return f'memory of the process (limit {a.rss_cap_mb:g} MB)'
        if (base.free_mb() or float('inf')) < a.free_floor_mb:
            return f'free memory of the machine (floor {a.free_floor_mb:g} MB)'
        for d in (self.dir, *self.disks):
            if shutil.disk_usage(d).free / 2**20 < a.disk_floor_mb:
                return f'free disk of {d} (floor {a.disk_floor_mb:g} MB)'
        if self.db_mb() > a.db_cap_mb:
            return f'size of the database (limit {a.db_cap_mb:g} MB)'
        return None

    def db_mb(self) -> float:
        """Looked up again every five seconds: on PostgreSQL it is a query."""
        t, mb = getattr(self, '_db', (-1e9, 0.0))
        if time.monotonic() - t > 5.0:
            mb = self.target.size_mb(self.boot)
            self._db = (time.monotonic(), mb)
        return mb

    def run_stage(self, stage: str, cap: float, name: str | None = None, **more) -> bool:
        """True when it finished. Otherwise a ``stopped`` record says why and where."""
        Path(self.spec['progress']).write_text('starting')
        t0 = time.monotonic()
        child = self.spawn(stage, **more)
        why, peak = None, 0.0
        while child.poll() is None:
            time.sleep(0.2)
            peak = max(peak, tree_rss_mb([child.pid]))
            why = why or self.breach([child.pid], t0 + cap)
            if why and child.poll() is None:
                child.kill()
        return self.verdict(name or stage, child, why, time.monotonic() - t0, peak, cap)

    def verdict(self, name: str, child, why: str | None, seconds: float, peak: float, cap: float) -> bool:
        if child.returncode == 0 and not why:
            return True
        if child.returncode == 1 and not why:
            self.failed += 1                    # it ran to its end and saw something wrong
            return True
        self.limits += 1
        self.dirty |= name == 'writes'
        last = (child.err.read_text().strip().splitlines() or [''])[-1][:300]
        if not why:
            why = f'killed by signal {-child.returncode}, not by this benchmark (out of memory?)' if child.returncode < 0 else f'an error: {last}'
        self.emit('stopped', stage=name, why=why if why != 'time' else f'time (limit {cap:g} s)', seconds=round(seconds, 1),
                  where=Path(self.spec['progress']).read_text(), rss_peak_mb=round(peak, 1), db_mb=round(self.target.size_mb(self.boot), 1))
        if self.a.db == 'pg':                   # a killed client's statement goes on in the server
            with self.boot.connect() as c:
                c.execute(text('select pg_terminate_backend(pid) from pg_stat_activity where application_name = :n and pid <> pg_backend_pid()'), dict(n=self.app))
        return False

    def run(self) -> int:
        a = self.a
        self.target.begin(f'{a.world}-{a.scale}-{a.backend}')
        self.spec.update(schema=self.target.schema_name, path=str(self.target.path) if self.target.path else None)
        self.boot = self.target.engine()
        stages = [('build', lambda: self.timed('build', a.build_cap)), ('disk before', lambda: self.disk('before')), ('open', self.opens),
                  ('reads', lambda: self.timed('reads', a.stage_cap)), ('writes', lambda: self.timed('writes', a.stage_cap)),
                  ('disk after', lambda: self.disk('after')), ('disk vacuumed', lambda: self.disk('vacuumed')), ('throughput', self.throughputs)]
        try:
            self.emit('start', rev=base.git_rev(), python=sys.version.split()[0], cpus=os.cpu_count(), memory_mb=round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**20),
                      options=self.spec['args'], **self.target.info, tables=SIDES[a.backend].tables())
            ok = self.readable() and self.run_stage('seed', a.build_cap)
            for i, (name, stage) in enumerate(stages):
                if not ok:
                    self.emit('not_run', stages=[n for n, _ in stages[i:]], why='the tuples are not in' if i == 0 else 'the store is not built')
                    break
                done = stage()
                ok = done or name != 'build'    # any other stage may fail alone
            self.emit('done', rc=1 if self.failed else 3 if self.limits else 0)
            return 1 if self.failed else 3 if self.limits else 0
        finally:
            self.boot.dispose()
            if not a.keep_db:
                self.target.cleanup()
                shutil.rmtree(self.dir, ignore_errors=True)

    def readable(self) -> bool:
        """Asked before days of work, not found out after them: can the server's CPU and disk be read?"""
        try:
            Meter(self.target, False).close()
            self.disks = server_disks(self.target)
            return True
        except Unreadable as exc:
            self.limits += 1
            self.emit('stopped', stage='seed', why=str(exc), seconds=0, where='before the first stage', rss_peak_mb=0, db_mb=0)
            return False

    def timed(self, stage: str, cap: float) -> bool:
        self.idle()
        return self.run_stage(stage, cap)

    def disk(self, when: str) -> bool:
        return self.run_stage('disk', self.a.stage_cap, f'disk {when}', when=when)

    def opens(self) -> bool:
        self.idle()
        return all([self.run_stage('open', self.a.build_cap) for _ in range(self.a.opens)])

    # -- throughput ----------------------------------------------------------- #

    def throughputs(self) -> bool:
        a = self.a
        if not Path(self.spec['known']).exists():
            self.emit('not_run', stages=['throughput'], why='the reads did not get as far as the known answers')
            return False
        ok = True
        n = a.clients
        for what, roles in ((f'{op}, {k} client{"s" * (k > 1)}', [op] * k) for op in ('check', 'lookup') for k in dict.fromkeys((1, n))):
            ok &= self.window(what, roles)
        return self.window(f'mix, {n} client{"s" * (n > 1)} and a writer', ['mix'] * n + ['write']) and ok

    def window(self, what: str, roles: list) -> bool:
        a = self.a
        opened = [r for r in read_records(Path(self.spec['out'])) if r['phase'] == 'open' and r['run'] == self.key['run']]
        need = max((r['rss_peak_mb'] for r in opened), default=0.0) * len(roles)
        room = (base.free_mb() or float('inf')) - a.free_floor_mb
        if need > min(room, a.rss_cap_mb if len(roles) == 1 else room):
            self.limits += 1
            self.emit('throughput', what=what, clients=len(roles), not_run=f'{len(roles)} processes need {need:.0f} MB, {room:.0f} MB are to be had')
            return False
        self.idle()
        Path(self.spec['progress']).write_text(f'opening for {what}')
        t0 = time.monotonic()
        kids = [self.spawn('client', i, role=role, client=i) for i, role in enumerate(roles)]
        box: dict = {'why': None, 'peak': 0.0}
        over = threading.Event()

        def watch() -> None:
            while not over.wait(0.5):
                box['peak'] = max(box['peak'], tree_rss_mb([k.pid for k in kids]))
                box['why'] = box['why'] or self.breach([], t0 + a.stage_cap)
                if box['why']:
                    for k in kids:
                        k.kill()
                    return
        watcher = threading.Thread(target=watch, daemon=True)
        watcher.start()
        meter = None
        try:
            meter = Meter(self.target, self.spec['idle'], [k.pid for k in kids], a.least)
            for k in kids:                      # nobody starts before the last one is open
                line = k.stdout.readline()
                if not line.startswith('ready '):
                    k.wait()
                    return self.verdict(f'client of "{what}"', k, box['why'], time.monotonic() - t0, box['peak'], a.stage_cap)
                meter.mine |= set(json.loads(line[6:])['pids'])
            Path(self.spec['progress']).write_text(what)
            start = time.monotonic() + a.warm_up
            end = start + a.window
            for k in kids:
                k.stdin.write(f'{start} {end}\n')
                k.stdin.flush()
            time.sleep(max(0.0, start - time.monotonic()))
            mark, wal = meter.now(), meter.wal()
            time.sleep(max(0.0, end - time.monotonic()))
            ends = meter.stop(mark)
            wal = None if wal is None else meter.wal() - wal
            got = []
            for k in kids:
                line = k.stdout.readline()
                k.wait()
                if not line or k.returncode:
                    return self.verdict(f'client of "{what}"', k, box['why'], time.monotonic() - t0, box['peak'], a.stage_cap)
                got.append(json.loads(line))
                meter.mine |= set(got[-1]['pids'])      # one that lost its connection had more than at "ready"
            spent = meter.since(mark, ends)
        finally:
            over.set()
            watcher.join()
            if meter:
                meter.close()
            for k in kids:
                if k.poll() is None:
                    k.kill()
                k.wait()
                k.stdin.close()
                k.stdout.close()
        ops = throughput([c['done'] for c in got], start, end)
        for kind, o in ops.items():
            o.update(latency([x for c in got for x in c['ns'].get(kind, [])]))
        total = lambda key: {name: sum(c[key].get(name, 0) for c in got) for name in sorted({n for c in got for n in c[key]})}  # noqa: E731
        wrong = sum(c['wrong'] for c in got)
        if wrong and not self.dirty:
            self.failed += 1
            self.emit('assertion_failed', where='a client got another answer than one process alone', workload=what, wrong=wrong)
        done = sum(o['done'] for o in ops.values())
        server, serve = spent['server_cpu_s'], serving(spent['server_cpu_s'])
        self.emit('throughput', what=what, clients=len(roles), window_s=a.window, warm_up_s=a.warm_up, ops=ops, errors=total('errors'), retries=total('retries'),
                  wrong=wrong, wrong_may_be_a_killed_write=self.dirty, checks_compared=sum(c['asked'] for c in got), cut_at_the_end=sum(c['cut'] for c in got),
                  client_cpu_cores=round(spent['client_cpu_s'] / spent['seconds'], 2), server_cpu_cores=None if serve is None else round(serve / spent['seconds'], 2),
                  ended_cpu_cores=None if serve is None else round(server['ended'] / spent['seconds'], 2), people_asked=len({p for c in got for p in c['people']}),
                  checks_different=len({n for c in got for n in c['checks']}), checks_known=got[0]['checks_known'],
                  cpu_ms_per_op=round((spent['client_cpu_s'] + (serve or 0.0)) / done * 1e3, 4) if done else None, wal_bytes=wal,
                  rss_settled_mb=[c['rss_settled_mb'] for c in got], rss_peak_mb=[c['rss_peak_mb'] for c in got],
                  freshness=SIDES[a.backend].freshness, writers='one at a time in the whole database: they serialise' if a.db == 'sqlite' else
                  'one at a time per store: the store row is locked', **spent)
        return True


def run_cell(a) -> int:
    """One cell. Two at once would measure each other, so the second is refused."""
    with LOCK.open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(f'another cell is running on this machine ({LOCK} is held): cells never run two at once') from None
        return Cell(a).run()


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

def read_records(path: Path) -> list:
    return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []


def num(x) -> str:
    if x is None:
        return '-'
    if isinstance(x, int) or float(x).is_integer():
        return f'{int(x):,}'
    return f'{x:,.0f}' if abs(x) >= 100 else f'{x:.3g}'


def compare(cells: dict) -> tuple[dict, list]:
    """``{column: {op: why}}`` for every operation whose answers are not the reference's: the set engine
    first, which shares the least with the others. And lines that say how much was compared."""
    order = sorted(cells, key=lambda c: (ENGINES.index(c[0]), DATABASES.index(c[1])))
    bad: dict = {}
    lines: list = []
    # The ops in the app's own numbers carry the names; the bare ones only their size.
    alike = {'what can X see, own ids': 'what can X see', 'who can see Y, own ids': 'who can see Y'}
    truth: dict = {}
    seen: dict = {}
    for col in order:
        for r in cells[col]:
            if r['phase'] != 'op' or (r['op'] in alike.values() and col[0] != 'set'):
                continue
            op = alike.get(r['op'], r['op']).replace(', allowed', '').replace(', refused', '').replace(', caught up first', '')
            if op.startswith('delete: '):
                continue                        # the same probes as its insert
            for q, answer in r['answers'].items():
                was = truth.setdefault(op, {}).setdefault(q, (col, answer))
                n = seen.setdefault((op, col), [0, 0])
                if was[0] != col:
                    n[0] += 1
                    n[1] += was[1] != answer
    for (op, col), (n, wrong) in seen.items():
        if wrong:
            bad.setdefault(col, {})[op] = f'WRONG: {wrong} of {n} answers differ'
    for op in truth:
        each = [f"{LABEL[c[0]]} {c[1]} {seen[op, c][0]}" for c in order if (op, c) in seen and seen[op, c][0]]
        lines.append(f"{op}: {len(truth[op])} answers; compared with the first column that has them: {', '.join(each) or 'nobody else has any'}")
    return bad, lines


def one_table(cells: dict) -> list:
    """The Markdown table of one site at one size: a column per engine and database, six in all, there or not."""
    cols = [(e, d) for d in DATABASES for e in ENGINES]
    bad, compared = compare(cells)
    rows: dict = {}
    whole: dict = {}

    def put(row: str, col, value: str) -> None:
        rows.setdefault(row, {})[col] = value

    def mark(r: dict, value: str) -> str:
        return value if r.get('clean') else f'~{value}'

    def times(r: dict) -> str:
        t = ' / '.join(num(r[k]) for k in ('p50_ms', 'p95_ms', 'p99_ms'))
        few = r['p99_ms'] is None
        said = [f"max {num(r['max_ms'])}"] * few + [f"n={r['count']}"] * (few or bool(r.get('repeats_stopped')))
        return f"{t} ({', '.join(said)})" if said else t

    def ended(part, whole) -> str:
        """Said when it could change the figure: more than a twentieth of it."""
        return f' (+ up to {num(part)} of processes that ended unseen)' if part and part > 0.05 * whole else ''

    def first(r: dict) -> str:
        if not r.get('first_max_ms'):
            return ''
        return '; FIRST PASS ONLY' if r['which'] == 'first pass' else f"; first pass {num(r['first_p50_ms'])} (max {num(r['first_max_ms'])})"
    for name in ('state', 'first bulk build', 'build: memory, peak MB', 'open in a new process', 'open: memory settled / peak MB', 'disk before the writes, MB',
                 'disk after them, not vacuumed', 'disk after vacuum'):
        rows[name] = {}
    for col, recs in cells.items():
        of = lambda phase, **want: [r for r in recs if r['phase'] == phase and all(r.get(k) == v for k, v in want.items())]  # noqa: E731, B023
        stops, done = of('stopped'), of('done')
        built = next(iter(of('build')), None)
        wrong = of('assertion_failed')
        state = 'done' if done else f"ENDED WITHOUT A WORD after {recs[-1]['phase']} at {recs[-1]['at']}"
        if stops:
            state = '; '.join(f"{'NOT BUILT, ' if r['stage'] in ('seed', 'build') else ''}{r['stage']} stopped by {r['why']} after {num(r['seconds'])} s at \"{r['where']}\", "
                              f"memory {num(r['rss_peak_mb'])} MB, database {num(r['db_mb'])} MB" for r in stops)
        elif not built and not done:
            state = 'NOT BUILT: ' + state
        if wrong:
            state += f"; FAILED ITS OWN CHECK: {wrong[0]['where']}"
        put('state', col, state)
        whole[col] = 'not built' if not built else None
        if built:
            put('first bulk build', col, 'none: it loads at every open' if built['how'].startswith('nothing') else mark(
                built, f"{num(built['seconds'])} s, cpu {num(built['client_cpu_s'])} + {num(serving(built['server_cpu_s']))} s"
                + (ended(built['server_cpu_s']['ended'], built['client_cpu_s'] + serving(built['server_cpu_s'])) if built['server_cpu_s'] else '')
                + (f", {built['how'].split(', ')[1]}" if ', ' in built['how'] else '')))
            put('build: memory, peak MB', col, num(built['rss_peak_mb']))
        if opens := of('open'):
            r = sorted(opens, key=lambda r: r['open_s'])[len(opens) // 2]
            put('open in a new process', col, mark(r, f"{num(r['open_s'])} s + first check {num(r['first_check_s'] * 1e3)} ms (python and imports {num(r['start_s'])} s)"))
            put('open: memory settled / peak MB', col, f"{num(r['rss_settled_mb'])} / {num(r['rss_peak_mb'])}")
        for when, row in (('before', 'disk before the writes, MB'), ('after', 'disk after them, not vacuumed'), ('vacuumed', 'disk after vacuum')):
            for r in of('disk', when=when):
                own = r['by_owner']['engine']
                put(row, col, f"tables {num(r['tables_mb'])} + indexes {num(r['indexes_mb'])} (the engine's own {num(own['tables_mb'])} + {num(own['indexes_mb'])})"
                    + (f"; NOT IN THE ENGINE'S LIST: {', '.join(r['unlisted'])}" if r['unlisted'] else ''))
        for r in of('op'):
            name = r['op']
            key = name.replace(', allowed', '').replace(', refused', '').replace(', own ids', '').replace(', caught up first', '').replace('delete: ', 'insert: ')
            if key in bad.get(col, {}):
                put(name, col, bad[col][key])
                continue
            if not r['count']:
                put(name, col, f"no figure: {r['stopped']}")
                continue
            size = '' if r.get('size_p50') is None or name.startswith('check') else f"; {'pairs' if r.get('size_is') else 'size'} {num(r['size_p50'])} (max {num(r['size_max'])})"
            put(name, col, mark(r, f"{times(r)}{first(r)}; st {num(r['statements_p50'])}; mean {num(r['mean_ms'])}, cpu {num(r['client_cpu_ms'])} + {num(r['server_cpu_ms'])}"
                                + ended(r.get('ended_cpu_ms'), r['client_cpu_ms'] + (r['server_cpu_ms'] or 0)) + size
                                + (f"; WAL {num(r['wal_bytes'] / 1024)} KB" if r.get('wal_bytes') is not None else '')
                                + (f"; stopped {r['stopped']}" if r['stopped'] else '')
                                + (f"; repeats stopped {r['repeats_stopped']}" if r.get('repeats_stopped') else '')))
        for r in of('memory'):
            put('one process after the reads: memory settled / peak MB', col, f"{num(r['rss_settled_mb'])} / {num(r['rss_peak_mb'])}"
                + (f"; its server processes {num(r['server_mb'])}" if r['server_mb'] else ''))
        for r in of('writes_done'):
            put('server CPU beside the writes, s', col, '-' if not r['background_cpu_s'] else ', '.join(f"{'ended unseen' if k == 'ended' else k.replace('_', ' ')} {num(v)}" for k, v in r['background_cpu_s'].items() if v >= 0.0005) or '0')
        for r in of('throughput'):
            name = f"{r['what']}: per second"
            if r.get('not_run'):
                put(name, col, f"not run: {r['not_run']}")
                continue
            rate = {k: r['ops'].get(k, {}).get('per_s', 0) for k in (('check', 'lookup', 'write') if r['what'].startswith('mix') else (r['what'].split(',')[0],))}
            what = ', '.join(f'{k} {num(v)}' for k, v in rate.items()) if len(rate) > 1 else num(*rate.values())     # what nobody finished is 0, and said
            trouble = [f"{k} {sum(r[k].values())}" for k in ('errors', 'retries') if r[k]]
            put(name, col, mark(r, f"{what}; cores {num(r['client_cpu_cores'])} + {num(r['server_cpu_cores'])}"
                                + ended(r.get('ended_cpu_cores'), r['client_cpu_cores'] + (r['server_cpu_cores'] or 0))
                                + f"; {', '.join(trouble) or 'no error, no retry'}" + (f"; {r['people_asked']} people" if 'lookup' in r['ops'] else '')
                                + (f"; {num(r['checks_different'])} of {num(r['checks_known'])} checks" if r.get('checks_different') else '')
                                + (f"; {r['cut_at_the_end']} cut at the end" if r.get('cut_at_the_end') else '')
                                + (f"; {r['wrong']} answers {'after a killed write' if r['wrong_may_be_a_killed_write'] else 'WRONG'}" if r['wrong'] else '')))
        for r in of('not_run'):
            whole[col] = whole[col] or f"not run: {r['why']}" if 'reads' in r['stages'] else whole[col]
    out = ['| | ' + ' | '.join(f"{LABEL[e]}, {'SQLite' if d == 'sqlite' else 'PostgreSQL'}" for e, d in cols) + ' |', '|---' * (len(cols) + 1) + '|']
    heads = {c: cells[c][0] for c in cells}
    # The rows of one kind side by side, whichever engine brought them first.
    names = list(rows)
    for name in [x for x in names if x.endswith(', own ids')]:
        names.remove(name)
        names.insert(names.index(name.removesuffix(', own ids')) + 1, name) if name.removesuffix(', own ids') in names else names.append(name)
    for row in names:
        got = rows[row]

        def cell(c) -> str:
            if c in got:
                return got[c]
            if c not in cells:
                return 'NO RECORD: this cell was not run' if row == 'state' else 'not run'
            if 'caught up first' in row and c[0] != 'set':
                return 'does not apply: every read is current'
            if row.endswith(', own ids') and c[0] == 'set':
                return 'does not apply: it has one form'
            return whole[c] or 'no figure'
        out.append(f'| {row} | ' + ' | '.join(cell(c).replace('|', '/') for c in cols) + ' |')
    out += ['', *(f'- Answers, {x}.' for x in compared)]
    asked = {r['questions_sha'] for recs in cells.values() for r in recs if r['phase'] == 'seed'}
    if len(asked) > 1:
        out.append(f'- **NOT COMPARABLE: the cells were asked different questions ({len(asked)} sets).**')
    if heads:
        out.append(f"- Revisions {', '.join(sorted({r.get('rev', '?') for r in heads.values()}))}; from {min(r['at'] for r in heads.values())}; "
                   f"servers {', '.join(sorted({r.get('server', '?') for r in heads.values()}))}; shared buffers "
                   f"{', '.join(sorted({r['settings']['shared_buffers'] for recs in cells.values() for r in recs if r['phase'] == 'seed' and 'shared_buffers' in r['settings']})) or '-'}.")
    return out


LEGEND = ('How to read it. Latency is p50 / p95 / p99 in ms per operation; "-" where there were too few calls for that percentile. '
          '**The figures of reads are WARM: the same questions again, in the same process**, and the throughput clients too go round and round one list. `first pass`: p50 and '
          'maximum of asking each question for the first time in that process. That is the nearest thing here to a cold read, and not really one: the disk cache is not emptied. '
          '`st`: statements sent (p50). `mean`: the mean time per operation, for comparison with `cpu a + b` beside it, which is a mean over all calls too, as is WAL: CPU of the client '
          'and of the server processes that served it, ms per operation. "-" on SQLite, which works inside the client. Autovacuum and the other processes of the server are not in it. '
          'Throughput: `cores` is CPU used per second by clients + server; `people`: how many different ones the lookups asked for; `n of m checks`: how many '
          'different ones of the list were asked. `repeats stopped`: the time box cut the repeats short, so the figure is of the `n` calls before that, and not every question has the '
          'same weight in it. **`~` marks a figure that is NOT CLEAN**: the machine '
          f'was not idle before it, or others used more than {OTHERS_MAX} cores meanwhile.')


def report(path: Path) -> str:
    """One table per site (and per size and share of restricted pages) from the last run of every cell."""
    runs: dict = {}
    for r in read_records(path):
        runs.setdefault(r['run'], []).append(r)
    tables: dict = {}
    for recs in runs.values():
        k = recs[0]
        tables.setdefault((SITES.index(k['site']), k['profile'], k['scale'], k['share'] or 0, k['users'], k['seed']), {})[k['engine'], k['db']] = recs
    lines = [LEGEND]
    for (site, profile, scale, share, users, _seed), cells in sorted(tables.items()):
        n = next((r['counts'] for recs in cells.values() for r in recs if r['phase'] == 'seed'), {})
        what = f"{n.get('issues', n.get('pages', 0)):,} {'issues' if site == 0 else 'pages'}"
        lines += ['', f"### {SITES[site].capitalize()} ({profile}), f={scale:g}: {what}, {users:,} people" + (f', {share:.0%} of pages restricted' if share else '')
                  + ('' if scale == 1.0 else ' -- NOT FULL SIZE'), '', *one_table(cells)]
    return '\n'.join(lines) + '\n'


def main() -> int:
    """A stage: 0 done, 1 done but something was wrong, 4 an error, whose last line the supervisor records."""
    stage, path = sys.argv[1:3]
    with contextlib.suppress(OSError, AttributeError):          # a supervisor that is killed takes its stage along
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)
    try:
        s = Stage(json.loads(Path(path).read_text()))
        getattr(s, stage)()
        return int(s.wrong > 0)
    except Exception:
        traceback.print_exc()
        return 4


if __name__ == '__main__':
    sys.exit(main())
