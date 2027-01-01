"""The full-size comparison of the three engines (TK-334): one cell per run, one record shape for all.

    python -m benchmarks.atlassian_scale_bench --mode full --world jira --backend graph --db pg --dsn "$DSN" --scale 1.0
    python -m benchmarks.atlassian_scale_bench --mode report-full --out <records>

What is measured and how: docs/tk334-full-scale-benchmark-2026-12-25.md. The final run's cells, started and resumed:
``benchmarks/full_scale_run.py`` (TK-363).
A cell is (site, scale, engine, database). A supervisor runs its stages one after another, each in a
process of its own, so that memory is one stage's, and a stage that is killed still leaves a record:

    seed -> build -> disk -> open -> reads -> writes -> disk -> vacuum, disk -> throughput -> memory

The memory stage loads the store once and forks for every call, after everything that is timed (``Stage.memory``).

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
import platform
import random
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import warnings
import zlib
from pathlib import Path

from pyroaring import BitMap
from sqlalchemy import event, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool
from sqlmodel import Session, SQLModel, create_engine

from benchmarks import atlassian_scale_bench as base
from benchmarks import atlassian_scale_gen as gen
from benchmarks import server_cpu
from benchmarks import server_mem
from benchmarks.server_cpu import BACKGROUND, TICK, attribute_cpu, serving, stat_of

ENGINES = ('set', 'bitmap', 'graph')
LABEL = {'set': 'set engine', 'bitmap': 'roaring engine', 'graph': 'graph index'}
DATABASES = ('sqlite', 'pg')
SITES = ('jira', 'confluence')
#: Answer sizes a lookup is sampled by; a record per class (``sample_questions``).
CLASSES = ('heavy', 'typical', 'small')
STORE = base.STORE
#: The relation a site's group questions ask: one on which groups do have answers. ``can_view`` is empty for every
#: group (each site wants a licence or a ``user:*`` flag beside it, which a userset does not have), so it is asked once
#: a site, for TK-356, and every answer is held to be empty. (docs/tk363-benchmark-runner-2026-12-27.md)
GROUP_ASKS = {('jira', 'open'): ('ticket', 'level_member'), ('jira', 'team'): ('project', 'role_developers'),
              ('confluence', 'open'): ('page', 'view_listed')}
PREFIX = dict(ticket='T', page='PG', project='P')
#: Cores that others may use while a figure is taken, and the figure still be called clean.
OTHERS_MAX = 0.5
#: The reads whose memory is taken, each in a process of its own. ``, group``: the subject is a group.
#: "What can X see" by the public call that answers with names (TK-363), beside the one that answers with a bitmap;
#: each is asked the questions of the bitmap call.
NAMED = {'what can X see, names': 'what can X see', 'what can X see, names of the bitmap': 'what can X see',
         'what can X see, group, names': 'what can X see, group', 'what can X see, group, names of the bitmap': 'what can X see, group'}
GROUP_ACTIONS = ('check, group', 'what can X see, group', 'what can X see, group, names', 'what can X see, group, names of the bitmap',
                 'what can X see, group, can_view')
READ_ACTIONS = ('check', 'expand', 'who can see Y', 'what can X see', 'what can X see, names', 'what can X see, names of the bitmap', *GROUP_ACTIONS)
#: The reads that are asked ONCE when slow (all else twice), and whose memory a slow one gives from its timed call.
LOOKUPS = ('expand', 'who can see Y', 'what can X see', *NAMED, 'what can X see, group', 'what can X see, group, can_view')
#: The Confluence world alone is asked this one, so it is in none of the lists above; asked once when slow.
ORGANIZATION = 'what can an organization see'
#: Seconds between two looks of the server's sampler while a TIMED call runs: every 5 ms it slowed the call itself.
TIMED_LOOK = 0.05
#: ``--build-cap`` when it is not given: the graph index's build, and everything else.
GRAPH_BUILD_CAP, BUILD_CAP = 600.0, 900.0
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
            self.watch = popen([sys.executable, '-I', server_cpu.__file__, str(pid)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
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
            self.conn = self.watch = None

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


def status_mb(pid, field: str, proc: Path = Path('/proc')) -> float | None:
    try:
        for line in (proc / str(pid) / 'status').read_text().splitlines():
            if line.startswith(field + ':'):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def hand_back() -> None:
    """Gives the allocator's free memory back to the system, so that what the next call needs shows as growth."""
    gc.collect()
    with contextlib.suppress(OSError, AttributeError):
        ctypes.CDLL(None).malloc_trim(0)


def reset_peak(path: Path = Path('/proc/self/clear_refs')) -> str | None:
    """Sets this process's VmHWM back to what it holds now. Returns why not, or None."""
    try:
        path.write_text('5')
    except OSError as exc:
        return f'the peak cannot be reset: {path}: {exc.strerror}'
    return None


def peak_unmeasurable(mb: int = 64) -> str | None:
    """Why the peak of one call cannot be measured here, or None. Tried on a block of our own, not believed."""
    block = bytearray(mb * 2**20)
    block[::4096] = b'x' * len(range(0, len(block), 4096))
    del block
    if why := reset_peak():
        return why
    held, peak = status_mb('self', 'VmRSS'), status_mb('self', 'VmHWM')
    if held is None or peak is None or peak - held > mb / 4:
        return f'the kernel does not reset VmHWM (still {peak} MB over {held} MB held)'
    return None


def map_as_parent(parent: int) -> None:
    """Maps in a forked copy the code and file pages its parent has resident (a fork leaves them to be faulted in again),
    so that they stand in the copy's base and not in the growth of its first call. Where the kernel cannot, nothing is done."""
    with contextlib.suppress(OSError, AttributeError, ValueError):
        libc = ctypes.CDLL(None)
        libc.madvise.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int]
        page = os.sysconf('SC_PAGE_SIZE')
        with open(f'/proc/{parent}/pagemap', 'rb', 0) as pagemap:
            for line in Path('/proc/self/maps').read_text().splitlines():
                f = line.split()
                if f[4] == '0' or 'r' not in f[1]:          # no file behind it
                    continue
                start, end = (int(x, 16) for x in f[0].split('-'))
                pagemap.seek(start // page * 8)
                there = [b >> 7 for b in pagemap.read((end - start) // page * 8)[7::8]]        # bit 63: present
                i = 0
                while i < len(there):
                    j = i
                    while j < len(there) and there[j] == there[i]:
                        j += 1
                    if there[i]:
                        libc.madvise(start + i * page, (j - i) * page, 22)          # MADV_POPULATE_READ
                    i = j


class ServerPeak:
    """The private memory of our server processes during one call, sampled by a process of its own (``server_mem``).
    ``why``: what stops it; a backend is ours only when it is a postgres process of this machine born after ``since``."""

    def __init__(self, mine: set, since: float):
        self.child, self.why = None, None
        postmaster = None
        for pid in mine:                        # one that has ended does not count against the others
            try:
                f = stat_of(pid)
                if 'postgres' in Path(f'/proc/{pid}/comm').read_text() and int(f[19]) / TICK >= since - 0.05:
                    server_mem.memory_of(pid)
                    postmaster = f[1]
            except (OSError, KeyError):
                continue
        if postmaster is None:
            self.why = "the server's processes are not on this machine" if mine else 'no backend of ours is known'
            return
        self.child = popen([sys.executable, '-I', server_mem.__file__, postmaster], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.child.stdout.readline()

    def say(self, word: str) -> str:
        self.child.stdin.write(word + '\n')
        self.child.stdin.flush()
        return self.child.stdout.readline()

    def go(self, every: float = server_mem.LOOK) -> None:
        if self.child:
            self.say(f'go {every}')

    def stop(self, mine: set) -> dict:
        return json.loads(self.say(' '.join(['stop', *map(str, sorted(mine))]))) if self.child else dict(why_not=self.why)

    def close(self) -> None:
        if self.child:
            self.child.stdin.close()
            self.child.wait()
            self.child.stdout.close()


def question_lists(qs: dict) -> tuple:
    """``(checks, objects, people)``: the questions of the reads, in the order they are asked."""
    checks = list({' '.join(q[1]): q for q in qs['checks']}.values())
    objects = [*{q[1][2]: q for q in qs['reverses']}.values()]
    # The heavy person and one object of each kind first: a slow lookup is asked once, so of the first of each list.
    people = sorted((x for x in qs['lookups'] if x[0] != 'ghost'), key=lambda x: (*CLASSES, 'groupless', 'nested').index(x[0]))
    firsts = [q for i, q in enumerate(objects) if q[0] not in {x[0] for x in objects[:i]}]
    objects = firsts + [q for q in objects if q not in firsts]
    people = [*{x[0]: x for x in reversed(people)}.values()][::-1] + people     # one of each kind first
    return checks, objects, [*{x[1]: x for x in people}.values()]


def measured_form(side, action: str) -> str:
    """The name of the record of a read in the app's own numbers: the form that the referees and the memory of one call use."""
    return f'{action}, own ids' if side is not SetSide and action in ('who can see Y', 'what can X see') else action


def build_cap(a, stage: str) -> float:
    """``--build-cap`` of the seed, the build or an open. Only the graph index's build has a default of its own."""
    return a.build_cap or (GRAPH_BUILD_CAP if stage == 'build' and a.backend == 'graph' else BUILD_CAP)


def read_calls(action: str, qs: dict, found: dict) -> list:
    """``[(label, name, question)]`` of the calls of one read whose memory is taken. Chosen from the questions and what
    they answer, never from an engine's times, so that every engine is asked the same. ``found``: the reads' answers."""
    checks, objects, people = question_lists(qs)
    groups = qs.get('groups', dict(checks=[], lookups=[]))
    action = NAMED.get(action, action)
    if action == 'what can X see':
        return [(kind, q[1], q) for kind in CLASSES for q in [next((x for x in people if x[0] == kind), None)] if q]
    if action == 'what can X see, group':
        return [(kind, q[1], q) for kind in CLASSES for q in [next((x for x in groups['lookups'] if x[0] == kind), None)] if q]
    if action == 'what can X see, group, can_view':
        return [('any', g, ('any', g)) for g in [groups.get('can_view')] if g]
    if action == 'check, group':                # one of each answer the reads got to
        known = found.get(action, {})
        out = [next((q for q in groups['checks'] if known.get(' '.join(q[1]), [None])[0] == int(yes)), None) for yes in (True, False)]
        return [(q[0], ' '.join(q[1]), q) for q in ([x for x in out if x] or groups['checks'][:2])]
    if action != 'check':                       # the first object of each kind
        firsts = {q[0]: q for q in reversed(objects)}
        return [(q[0], q[1][2], q) for q in objects if firsts[q[0]] is q][:3]
    known, out, each = found.get('check', {}), [], 1 if 'check' in found.get('slow', []) else 2
    for yes in (True, False):                   # two kinds of check of each answer; the very first asked warms up
        kinds: dict = {}
        for q in checks[1:]:
            if known.get(' '.join(q[1]), [None])[0] == int(yes):
                kinds.setdefault(q[0], q)
        out += [(kind, ' '.join(q[1]), q) for kind, q in list(kinds.items())[:each]]
    return out or [(q[0], ' '.join(q[1]), q) for q in checks[1:1 + each]]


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

#: Where the app's own numbers begin: far from the library's, so that no answer in one form passes for the other.
OWN = 10**9


#: ns this process has spent in ``own_ids``' own mapping of names, which every lookup in the app's numbers pays.
NAMING = [0]


def own_number(name: str) -> int:
    """The app's own integer for a name: T17 -> OWN + 17; anything outside the generated world a higher one."""
    m = re.fullmatch(r'(?:T|PG|P|u)(\d+)', name)
    return OWN + int(m[1]) if m else 2**31 + zlib.crc32(name.encode()) // 2


def own_ids():
    from zanzibar import BitmapIds

    def resolve(names):
        t0 = time.perf_counter_ns()
        got = {n: own_number(n) for n in names}
        NAMING[0] += time.perf_counter_ns() - t0
        return got
    return BitmapIds('bench', resolve)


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

    def can_see(self, user: str, obj: str, ids=None, of: tuple = ('...', 'user'), relation: str = 'can_view'):
        """What can X see: the library's own form of the answer, or the app's numbers with ``ids``. ``of``: the
        subject's predicate and type, ``('member', 'group')`` for a group."""
        got = self.store.lookup_bitmap(*of, user, object_type=obj, relation=relation, ids=ids)
        self.session.rollback()
        return got

    def names(self, user: str, obj: str, of: tuple = ('...', 'user'), relation: str = 'can_view'):
        """What can X see, by name: ``lookup`` with both filters, then ``result_keys`` and ``excluded_keys``."""
        from zanzibar import ExpandResult
        res = self.store.lookup(*of, user, object_type=obj, relation=relation)
        got = ExpandResult(keys=frozenset(self.store.result_keys(res)), markers=frozenset(res.markers), excluded_keys=frozenset(self.store.excluded_keys(res)))
        self.session.rollback()
        return got

    def bitmap_names(self, user: str, obj: str, of: tuple = ('...', 'user'), relation: str = 'can_view'):
        """The same names by the other public call: ``lookup_bitmap`` with a ``BitmapIds`` that numbers each name as it
        comes. It is filtered on every engine, and on the graph index it was 10 times faster than ``lookup``."""
        from zanzibar import BitmapIds, ExpandResult
        met: list = []

        def number(names: list) -> dict:
            start = len(met)
            met.extend(names)
            return {n: start + i for i, n in enumerate(names)}
        got = self.can_see(user, obj, BitmapIds('names of one answer', number), of=of, relation=relation)
        named = lambda numbers: frozenset((obj, met[i], relation) for i in numbers)  # noqa: E731
        return ExpandResult(keys=named(got.bitmap()), markers=frozenset([(obj, relation)] if got.covers_all else ()), excluded_keys=named(got.excluded_bitmap()))

    def reopen(self) -> None:
        """A new open, after a write was cut inside the library: what it holds in memory may be half written.
        Never two stores alive: the old one goes first, its connection closed. The caller has left its ``except``,
        whose traceback would hold the old one (TK-402)."""
        self.session.close()                        # rolls back
        self.session.get_bind().dispose()
        self.store = None
        gc.unfreeze()                               # the memory stage froze what was loaded
        gc.collect()
        self.store = self.open()

    def organization_sees(self, name: str):
        """What can every member of an organization see, as one group: ``lookup`` of ``organization:<name>#member``,
        of every type and relation."""
        from zanzibar import ExpandResult
        res = self.store.lookup('member', 'organization', name)
        got = ExpandResult(keys=frozenset(self.store.result_keys(res)), markers=frozenset(res.markers), excluded_keys=frozenset(self.store.excluded_keys(res)))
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

    def can_see(self, user, obj, ids=None, of=('...', 'user'), relation='can_view'):
        return self.store.engine.lookup_bitmap(*of, user, object_type=obj, relation=relation, ids=ids or own_ids())

    def names(self, user, obj, of=('...', 'user'), relation='can_view'):
        """``SetEngine.lookup`` takes no filter: everything is looked up and named, and the one type and relation kept."""
        from zanzibar import ExpandResult
        engine = self.store.engine
        res = engine.lookup(*of, user)
        keep = lambda keys: frozenset(k for k in keys if (k[0], k[2]) == (obj, relation))  # noqa: E731
        return ExpandResult(keys=keep(engine.result_keys(res)), markers=frozenset(m for m in res.markers if m == (obj, relation)),
                            excluded_keys=keep(engine.excluded_keys(res)))

    def organization_sees(self, name):
        from zanzibar import ExpandResult
        engine = self.store.engine
        res = engine.lookup('member', 'organization', name)
        return ExpandResult(keys=frozenset(engine.result_keys(res)), markers=frozenset(res.markers), excluded_keys=frozenset(engine.excluded_keys(res)))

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
        from zanzibar.store import build as store_build
        return f'build_index, {store_build.build_index(session, STORE).constructor}'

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


def near_misses(w: gen.World, seed: int, most: int = 5000) -> list:
    """Numbers of objects that a restriction or a level may be all that keeps from a person: pages under a view
    restriction, issues with a security level, the team site's helpdesk issues. For ``sampled_names`` (TK-362)."""
    ix = w.index
    if w.world == 'confluence':
        under: list = []                        # a parent comes before its child
        for p in range(ix.n_pages):
            under.append(p in ix.p_list or (ix.p_parent[p] >= 0 and under[ix.p_parent[p]]))
        some = [p for p, x in enumerate(under) if x]
    else:
        some = range(*ix.proj_range[ix.hd_project]) if w.profile == 'team' else sorted(ix.t_level)
    return sorted(random.Random(seed + 13).sample(some, min(most, len(some))))


def sampled_names(emit, seed: int, op: str, ask: list, prefix: str, count: int, got, k: int, near=()) -> None:
    """For ``benchmarks/oracle_referee.py`` (TK-362): up to ``k`` names a lookup's answer lists and ``k`` it does not,
    of these up to half from ``near`` (``near_misses``), which the line names apart."""
    r, held = random.Random(f'{seed} {op} {ask}'), got.excluded_bitmap() if got.covers_all else got.bitmap()
    listed = lambda i: (OWN + i in held) != got.covers_all  # noqa: E731
    known = [x - OWN for x in held if OWN <= x < OWN + count]       # what ``held`` names of the generated world
    rest = [i for i in r.sample(range(count), min(40 * k, count)) if OWN + i not in held]
    if len(rest) < min(k, count - len(known)):                      # nearly everything is held: all of the few that are not
        rest = [i for i in range(count) if OWN + i not in held]
    yes, no = (rest, known) if got.covers_all else (known, rest)
    close = [i for i in near if not listed(i)]
    close = r.sample(close, min(k // 2, len(close)))
    others = no if not close else [i for i in no if i not in set(close)]
    some = [*r.sample(yes, min(k, len(yes))), *close, *r.sample(others, min(k - len(close), len(others)))]
    n = count - len(known) if got.covers_all else len(known)
    emit('sampled', op=op, ask=ask, k=k, listed=n, unlisted=count - n, strange=0 if got.covers_all else len(held) - len(known),
         near=[f'{prefix}{i}' for i in close], said={f'{prefix}{i}': listed(i) for i in some})


def sampled_organization(emit, seed: int, ask: list, got, prefix: str, obj: str, count: int) -> None:
    """For ``benchmarks/oracle_referee.py``: the answer to ``ORGANIZATION`` by (type, relation). ``can_view`` of
    ``obj`` is sampled listed and not, like a person's; of every other relation, listed names only."""
    listed: dict = {}
    for t, name, relation in got.keys:
        listed.setdefault((t, relation), []).append(name)
    mine = BitMap(OWN + int(x[len(prefix):]) for x in listed.pop((obj, 'can_view'), ()))
    held = argparse.Namespace(covers_all=False, bitmap=lambda: mine)
    sampled_names(emit, seed, ORGANIZATION, [*ask, 'can_view', obj, None], prefix, count, held, 50)
    for (t, relation), names in sorted(listed.items()):
        r = random.Random(f'{seed} {t} {relation}')
        emit('sampled', op=ORGANIZATION, ask=[*ask, relation, t, None], k=20, listed=len(names), unlisted=0, strange=0,
             near=[], said=dict.fromkeys(r.sample(sorted(names), min(20, len(names))), True))


# ---------------------------------------------------------------------------
# The stages, each in a process of its own
# ---------------------------------------------------------------------------

def popen(command: list, **kw) -> subprocess.Popen:
    """``subprocess.Popen`` whose wait lock is re-entrant. A stop raised by a signal handler between subprocess's acquire of
    that lock and its release leaves it held; the clean-up of the same thread takes it again and does not hang (TK-363)."""
    child = subprocess.Popen(command, **kw)
    child._waitpid_lock = threading.RLock()     # type: ignore[attr-defined]
    return child


def git(*args: str) -> str:
    """What ``git`` says in the repository of the benchmark, through ``popen``: a cell asks while it can be stopped."""
    with popen(['git', *args], cwd=base.ROOT, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as child:
        try:
            return child.communicate(timeout=30)[0].strip()
        except BaseException:
            child.kill()
            raise


class Cut(BaseException):
    """One call ran into its limit."""


class Refused(Exception):
    """An engine would not answer; ``ns``: how long it took to say so."""

    def __init__(self, said: str, ns: int):
        super().__init__(said)
        self.said, self.ns = said, ns


class Interrupted(BaseException):
    """The cell was told to stop (SIGTERM, SIGHUP)."""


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


def stored_in(eng, raw: tuple) -> bool:
    cols = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
    with eng.connect() as c:
        return c.execute(text('select count(*) from zanzibar_relation_tuple where store_id = :s and ' + ' and '.join(f'{x} = :{x}' for x in cols)),
                         dict(zip(cols, raw, strict=True), s=STORE)).scalar_one() > 0


def write_cap(a, wide: bool):
    """``--wide-call-cap`` for a wide write; ``--call-cap`` for any other, and when no wide one is given."""
    got = getattr(a, 'wide_call_cap', None) if wide else None
    return getattr(a, 'call_cap', None) if got is None else got


def writes_cap(a, questions: str) -> float:
    """The writes stage's limit: ``--stage-cap``, and with a longer ``--wide-call-cap`` that much for the insert and
    for the delete of every wide kind (TK-402)."""
    wide = getattr(a, 'wide_call_cap', None)
    if wide is None or wide <= a.call_cap:
        return a.stage_cap
    return a.stage_cap + 2 * wide * sum(p['wide'] for p in json.loads(Path(questions).read_text())['writes'])


def timed_calls(out: Path, run: str) -> dict:
    """``{kind: {half: figures}}`` of the wide kinds with a timed call over ``--wide-again-s``: the memory stage takes
    their figures from that call and does not make them again (TK-402)."""
    recs = [r for r in read_records(out) if r['run'] == run and r['phase'] in ('so_far', 'op') and r.get('call_mem')]
    long = {r['kind'] for r in recs if r['call_mem']['long']}
    return {k: {r['op'].split(':')[0]: dict(r['call_mem'], clean=r['clean']) for r in recs if r['kind'] == k} for k in long}


def unfinished_writes(out: Path, run: str, plans: list) -> dict:
    """``{kind: why}`` for the kinds that the writes stage cut, or was stopped in: no later stage runs them again."""
    recs = [r for r in read_records(out) if r['run'] == run]
    why = {r['kind']: f"cut it: {r['stopped']}" for r in recs if r['phase'] == 'op' and r.get('cut')}
    for r in recs:
        if r['phase'] == 'stopped' and r['stage'] == 'writes':
            for plan in plans:
                if r['where'].startswith(tuple(f"{plan['kind']} {x}" for x in ('insert', 'delete', 'taking back', 'reopen'))):
                    why[plan['kind']] = f"was stopped by {r['why']} at \"{r['where']}\""
    return why


def with_kept_inserts(recs: list) -> list:
    """A run's records, where an insert timed before a removal that never ended is the record of its kind."""
    whole = {r['op'] for r in recs if r['phase'] == 'op'}
    last = {r['op']: n for n, r in enumerate(recs) if r['phase'] == 'so_far'}
    return [dict(r, phase='op') if r['phase'] == 'so_far' and r['op'] not in whole and last[r['op']] == n else r for n, r in enumerate(recs)]


class Stage:
    """What every stage has: the spec of the cell, the target, the records and the meter."""

    def __init__(self, spec: dict):
        warnings.filterwarnings('ignore', message='.*', category=base.UnprovenExtensionWarning)
        load_models()
        self.spec, self.a = spec, argparse.Namespace(**spec['args'])
        self.side = SIDES[self.a.backend]
        self.target = base.Target(self.a.db, Path(spec['dir']), spec['dsn'])
        self.target.wal, self.target.schema_name = True, spec['schema']
        self.target.cache_mb = getattr(self.a, 'sqlite_cache_mb', None)
        self.target.path = Path(spec['path']) if spec['path'] else None
        self.obj, self.prefix = base.SUBJECT[self.a.world]
        self.meter = Meter(self.target, spec['idle'], least=self.a.least)
        self.wrong, self.sizes = 0, {}
        self.found: dict = {}           # op -> {name: [size, answer]} of the first pass, for the memory stage
        self.calls = 0                  # reads made
        self.slow: set = set()          # actions a call of which took over ``--slow-s``
        self.first_write = False        # the next write is this process's first
        self.refused: list = []         # questions the engine would not answer
        self.pid = os.getpid()          # the stage's own process; a forked call has another
        self.stopped = False            # a forked call of the memory stage did not end
        # The memory of a lookup's own timed call (``arm``): the reads' peak before a reset, why a peak cannot be taken, the server's sampler.
        self.high, self.unmeasurable, self.sampler, self.born, self.lookups = 0.0, None, None, 0.0, {}

    def emit(self, phase: str, **kw) -> None:
        if phase == 'mem' and self.spec.get('only_job') is not None:
            kw.update(alone=True, forked=os.getpid() != self.pid)
        if phase in ('op', 'so_far', 'sampled'):
            wrote = self.__dict__.setdefault('wrote', {})
            wrote[phase] = wrote.get(phase, 0) + 1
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
        if 'groups' in q:
            q['groups'] = dict(q['groups'], checks=[(c, tuple(x)) for c, x in q['groups']['checks']], lookups=[tuple(x) for x in q['groups']['lookups']])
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
        queries = gen.team_queries if a.profile == 'team' else gen.jira_queries if a.world == 'jira' else gen.confluence_queries
        qs = queries(w, n_checks=a.checks, n_reverse=a.reverses)
        self.at('sizes of the answers')
        sized = time.perf_counter()
        seeded = Path(self.spec['path']) if a.db == 'sqlite' else None
        qs.update(sample_questions(w, a.reverses, a.seed, lambda *asked: measured_sizes(a, Path(self.spec['dir']) / 'sizes', *asked, seeded=seeded)))
        sized = round(time.perf_counter() - sized, 2)
        near = near_misses(w, a.seed)
        qs['groups']['near'] = near if qs['groups']['type'] == base.SUBJECT[a.world][0] else []
        body = json.dumps(dict(checks=qs['checks'], lookups=qs['lookups'], reverses=qs['reverses'], groups=qs['groups'], expect=qs.get('expect'),
                               users=w.n_users, writes=write_plan(w, a.write_reps, a.wide_reps, a.seed), near=near,
                               objects=w.index.n_issues if a.world == 'jira' else w.index.n_pages))
        Path(self.spec['questions']).write_text(body)
        self.at('digest of the tuples')              # generated again, so that the timed seed does not pay for it
        hashed = time.perf_counter()
        tuples_sha = gen.tuples_sha(make_world(a))[0]
        self.emit('seed', tuples=n, tuples_sha=tuples_sha, digest_s=round(time.perf_counter() - hashed, 2), counts=w.counts, settle_s=settle, sizing_s=sized, questions_sha=hashlib.sha256(body.encode()).hexdigest()[:16], **spent,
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
        more = dict(settings=base.db_settings(eng))
        self.emit('build', **more, how=how, cap_s=build_cap(self.a, 'build'), statements=self.stmts.n, rows=rows, wal_mb=None if wal is None else round(wal / 2**20, 1), settle_s=settle,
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
            self.emit('open', of='open', start_s=round(started, 3), open_s=round(t1 - t0, 4), first_check_s=round(t2 - t1, 4), statements=self.stmts.n,
                      rss_before_mb=before, rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=base.proc_mb('VmHWM'), **spent)

    def opened(self, session: Session, collect: bool = True) -> Engine:
        """``self.side(session)``, timed and recorded as one more open of a new process."""
        started = time.monotonic() - self.spec['spawned']
        if collect:
            gc.collect()
        before = status_mb('self', 'VmRSS')
        mark = self.meter.now()
        t0 = time.perf_counter()
        e = self.side(session)
        t1 = time.perf_counter()
        spent = self.meter.since(mark)
        self.emit('open', of=self.spec.get('stage'), start_s=round(started, 3), open_s=round(t1 - t0, 4), first_check_s=None, rss_before_mb=before,
                  rss_settled_mb=status_mb('self', 'VmRSS'), rss_peak_mb=status_mb('self', 'VmHWM'), **spent)
        return e

    # -- reads --------------------------------------------------------------- #

    def arm(self) -> tuple:
        """Before a timed call whose memory is wanted, and outside its time: garbage collected, the allocator's free
        memory handed back, the peak reset. What the peak was until now is kept for the figure of many reads."""
        hand_back()
        self.high = max(self.high, status_mb('self', 'VmHWM') or 0.0)
        why = self.unmeasurable or reset_peak()
        before = None if why else status_mb('self', 'VmRSS')
        if self.target.kind == 'pg' and self.sampler is None:
            self.sampler = ServerPeak(self.meter.mine, self.born)
        if self.sampler:
            self.sampler.go(TIMED_LOOK)
        return why, before, time.monotonic()

    def armed(self, held: tuple, t0: int, t1: int, cut: str | None) -> dict:
        """The figures of the call since ``held = arm()``."""
        why, before, outer = held
        top = None if why else status_mb('self', 'VmHWM')
        ms = round((t1 - t0) / 1e6, 3)
        self.outside_clock(ms, time.monotonic() - outer)
        return dict(base_mb=before, peak_mb=top, extra_mb=None if why else round(max(0.0, top - before), 1), why_not=why, cut=cut, ms=ms,
                    server=self.sampler.stop(self.meter.mine) if self.sampler else None)

    def ask(self, op: str, questions: list, call, answer, size, rounds: int, cap: float | None = None, split=None, name=str, memory: dict | None = None,
            group=None, refusable: bool = False, **more) -> list:
        """Times ``call(q)`` for every question: a first pass, then ``rounds`` more, whose times are the
        figures (the first pass's when nothing else was in the time box). ``answer`` turns a result into
        what the engines are compared by, outside the time. ``split``: a record per class of answer;
        ``group``: a record per class of question, and "slow" and "cut" are judged class by class.
        ``refusable``: a call that raises is a refusal, recorded as one and never as an answer. ``memory``:
        ``{name: label}`` of the questions whose first call also gives its peak memory, kept when the action is slow."""
        box, answers, first, stopped = self.a.op_box, {}, [], None
        used_up = f'the time box of {box:g} s was used up'
        # A call over ``--slow-s`` makes its class slow: a lookup is then asked once, a check twice. Not the
        # process's very first call, which builds what later calls use.
        over = self.a.slow_s
        most = 1 if op.startswith((*LOOKUPS, ORGANIZATION)) else 2
        enough = f"a call took over {over:g} s, so {'one is' if most == 1 else 'two are'} made at most"
        peaks: list = []                        # (name, size, figures) of the calls of ``memory``
        of = group or (lambda q: '')
        measured: dict = {}                     # class -> calls that ended
        slow: set = set()                       # classes with a slow call
        ended: dict = {}                        # class -> why its first pass stopped short
        refused: dict = {}                      # class -> {name: what the engine said}
        full = lambda c: c in slow and measured.get(c, 0) >= most        # noqa: E731
        told = float('-inf')

        def one(q, arm: bool = False) -> tuple:
            nonlocal told
            c = of(q)
            if not op.startswith('check') or time.perf_counter_ns() - told > 1e8:
                # A file written before every call of 0.06 ms leaves the processor's caches cold: it made the set
                # engine's check look 20 to 40% slower. The place of a check is at most 0.1 s old.
                self.at(f'{op} {name(q)}')
                told = time.perf_counter_ns()
            self.calls = getattr(self, 'calls', 0) + 1
            kind = op.removesuffix(', own ids').removesuffix(', names').removesuffix(', names of the bitmap').removesuffix(', can_view').removesuffix(', group')
            if kind in ('who can see Y', 'what can X see'):
                made = self.__dict__.setdefault('lookups', {})
                made[kind] = made.get(kind, 0) + 1
            held = self.arm() if arm else None
            n0, named0, t0, c0 = self.stmts.n, NAMING[0], time.perf_counter_ns(), time.process_time_ns()
            try:
                with limit(cap):
                    got = call(q)
            except Cut:
                if cap > over:                  # a call that was cut is a slow one
                    slow.add(c)
                    self.slow.add(op)
                if held:
                    peaks.append((name(q), None, self.armed(held, t0, time.perf_counter_ns(), f'cut at {cap:g} s')))
                raise
            except Exception as exc:
                if not refusable:
                    raise
                took = time.perf_counter_ns() - t0
                said = f'{type(exc).__name__}: {str(exc)[:120]}'
                if held:
                    peaks.append((name(q), None, self.armed(held, t0, t0 + took, f'refused: {said}')))
                raise Refused(said, took) from exc
            c1, t1 = time.process_time_ns(), time.perf_counter_ns()
            if held:
                peaks.append((name(q), size(got), self.armed(held, t0, t1, None)))
            measured[c] = measured.get(c, 0) + 1
            if t1 - t0 > over * 1e9 and self.calls > 1:
                slow.add(c)
                self.slow.add(op)
            return t1 - t0, c1 - c0, self.stmts.n - n0, got, NAMING[0] - named0

        def refuse(q, exc: Refused) -> None:
            """A refusal counts as a call: a slow one is not made again and again."""
            c = of(q)
            if (session := getattr(self, 'session', None)) is not None:
                session.rollback()          # the call ended part way: its transaction is not used again
            self.eng.dispose()
            refused.setdefault(c, {})[name(q)] = exc.said
            self.refused.append((op, name(q)))
            measured[c] = measured.get(c, 0) + 1
            if exc.ns > over * 1e9:
                slow.add(c)
                self.slow.add(op)

        def remember(clean: bool) -> None:
            """A slow action has no copy in the memory stage: what its timed calls held is its memory of one call."""
            for key, n, figures in peaks if op in self.slow else []:
                self.emit('mem', op=op.removesuffix(', own ids'), call=f'{memory[key]}: {key}, in its timed call', first=False, in_reads=True, timed=True,
                          answer=None, size=n, clean=clean, pid=os.getpid(), **figures)

        def record(part: str, c: str, runs: list, spent: dict, which: str, cut: str | None, seen_first: set) -> None:
            n, server = len(runs), spent['server_cpu_s']
            serve = serving(server)
            keep = {r[4] for r in runs}
            firsts = latency([r[0] for r in first if r[4] in keep])
            figures = latency([r[0] for r in runs])
            is_slow = c in slow if group else op in self.slow
            if is_slow:
                figures.update(p95_ms=None, p99_ms=None)
            self.emit('op', op=op + part, slow=is_slow, **figures,
                      first_p50_ms=firsts['p50_ms'], first_max_ms=firsts['max_ms'],
                      which=which, distinct=len({r[4] for r in runs}), asked=sum(of(q) == c for q in questions) if group else len(questions),
                      stopped=ended.get(c) if group else stopped, repeats_stopped=cut,
                      size_p50=percentile([r[3] for r in runs], 0.5), size_min=min(r[3] for r in runs), size_max=max(r[3] for r in runs),
                      naming_p50_ms=round(percentile([r[5] for r in runs], 0.5) / 1e6, 3),
                      statements_p50=percentile([r[2] for r in runs], 0.5), statements_max=max(r[2] for r in runs),
                      client_cpu_ms=round(sum(r[1] for r in runs) / n / 1e6, 4), server_cpu_ms=None if serve is None else round(serve / n * 1e3, 4),
                      ended_cpu_ms=None if serve is None else round(server['ended'] / n * 1e3, 4), answers={k: v for k, v in answers.items() if k in seen_first},
                      refusals=refused.get(c, {}), **{k: v for k, v in spent.items() if k != 'client_cpu_s'}, **more)

        mark, began = self.meter.now(), time.perf_counter()
        for q in questions:
            c = of(q)
            if c in ended:
                continue
            if full(c):
                ended[c] = enough
                continue
            if time.perf_counter() - began > box:
                ended[c] = used_up
                continue
            try:
                ns, cpu, sent, got, named = one(q, arm=name(q) in (memory or ()))
            except Cut:
                if (session := getattr(self, 'session', None)) is not None:
                    session.rollback()
                self.eng.dispose()
                ended[c] = f'one call was cut at {cap:g} s'
                continue
            except Refused as exc:
                refuse(q, exc)
                continue
            answers[name(q)], n = answer(got)
            first.append((ns, cpu, sent, n, name(q), named))
        spent = self.meter.since(mark)
        done = {r[4] for r in first}
        tried = len(done) + sum(len(x) for x in refused.values())
        for c, why in list(ended.items()):
            reached = tried if not group else sum(of(q) == c for q in questions if name(q) in done) + len(refused.get(c, {}))
            ended[c] = f'after {reached} of {sum(of(q) == c for q in questions)}: {why}'
        stopped = next(iter(ended.values()), None)
        # A class that no call of answered still has its record, or a refusal would leave no trace.
        for c in dict.fromkeys(map(of, questions)) if group else ['']:
            if not (any(of(q) == c for q in questions if name(q) in done)):
                if not first and not group or group:
                    self.emit('op', op=f'{op}, {c}' if group else op, count=0, asked=sum(of(q) == c for q in questions),
                              stopped=ended.get(c) or ('refused' if refused.get(c) else 'no call was made'), answers={}, refusals=refused.get(c, {}), **more)
        if not first:
            remember(spent.get('clean', False))
            return []
        sizes = {r[4]: r[3] for r in first}
        self.sizes[op] = sizes
        self.found[op] = {r[4]: [r[3], answers[r[4]]] for r in first}
        parts: dict = {}                        # suffix of the op -> (class, questions)
        for q in questions:
            if name(q) not in sizes:
                continue
            if group:
                parts.setdefault(f', {of(q)}', (of(q), []))[1].append(q)
            else:
                parts.setdefault(split(answers[name(q)]) if split else '', ('', []))[1].append(q)
        for part, (c, qs) in parts.items():
            runs, mark, began = [], self.meter.now(), time.perf_counter()
            changed: list = []
            again, cut = [] if ended.get(c) else qs * rounds, None          # after a cut first pass there are none
            turned = False                                          # a repeat was slow, the first pass was not
            try:
                for q in again:
                    if full(c) or time.perf_counter() - began > box:
                        turned = bool(runs) and full(c)
                        cut = f'after {len(runs)} of {len(again)}: {enough if full(c) else used_up}'
                        if turned:
                            cut += f' (the slowest repeat took {max(r[0] for r in runs) / 1e9:.3g} s); the first pass is published'
                        break
                    ns, cpu, sent, got, named = one(q)
                    n = size(got)
                    if n != sizes[name(q)]:
                        changed.append((name(q), sizes[name(q)], n))
                    runs.append((ns, cpu, sent, n, name(q), named))
            except Cut:
                cut = f'after {len(runs)} of {len(again)}: one call was cut at {cap:g} s'
            except Refused as exc:
                cut = f'after {len(runs)} of {len(again)}: a call that had answered was refused: {exc.said}'
                self.expect(False, 'the same question twice, an answer and a refusal', op=op, said=exc.said)
            runs = [] if turned else runs                           # or the one slow call would stand for the action
            own = self.meter.since(mark) if runs else spent
            self.expect(not changed, 'the same question twice, two answers', op=op, changed=changed[:5])
            keep = {name(q) for q in qs}
            record(part, c, runs or [r for r in first if r[4] in keep], own, 'repeat' if runs else 'first pass', cut, keep)
        remember(spent.get('clean', False))
        if op in self.slow and rounds:
            self.emit('not_checked', what=f'{op}: each question asked again gives the same answer', why='it is slow, so not every question was asked again')
        return list(answers)

    def first_lookup(self, e: Engine, who: str, record: bool) -> None:
        """The set engine's first lookup after it is opened builds an index of the stored tuples. It is made here,
        once, so that the lookups that are timed or measured are not that build; ``record``: as a figure of its own."""
        self.at('the first lookup after opening')
        if not record:
            e.can_see(who, self.obj, own_ids())
            return
        held = self.arm()
        t0 = time.perf_counter_ns()
        got = e.can_see(who, self.obj, own_ids())
        figures = self.armed(held, t0, time.perf_counter_ns(), None)
        self.emit('warm', op='first lookup after opening', who=who, size=size_of(got), clean=self.meter.since(self.meter.now()).get('clean'), **figures)

    def reads(self) -> None:
        a, qs = self.a, self.questions()
        self.born, self.unmeasurable = time.clock_gettime(time.CLOCK_BOOTTIME), peak_unmeasurable()
        eng = self.connect()
        with Session(eng) as s:
            self.at('opening')
            self.session = s
            e = self.opened(s)
            gc.collect()
            opened = base.proc_mb('VmRSS')
            loaded, why = base.proc_mb('VmHWM'), reset_peak()      # from here the peak is that of the reads

            def seen(got) -> tuple:
                return bool(got), int(got)
            named = lambda q: ' '.join(q[1])  # noqa: E731
            checks, objects, people = question_lists(qs)
            keep = lambda: Path(self.spec['found']).write_text(json.dumps(dict(self.found, slow=sorted(self.slow))))  # noqa: E731
            for op, fresh in (('check', False), *([('check, caught up first', True)] if self.side is SetSide else [])):
                def check(q, fresh=fresh):
                    if fresh:
                        e.catch_up()
                    return e.check(*q[1])
                self.ask(op, checks, check, seen, int, a.check_rounds, split=lambda ok: ', allowed' if ok else ', refused', name=named,
                         freshness=self.side.freshness)
                keep()
            bits = [e.check(*q[1]) for q in checks]
            Path(self.spec['known']).write_text(json.dumps([[*q[1], ok] for q, ok in zip(checks, bits, strict=True)]))
            if (expect := qs.get('expect')):
                # The team site's questions say their answer by construction: an engine, or a site asked
                # another's questions, that does not agree is wrong.
                off = [(q[0], ' '.join(q[1]), ok) for q, ok in zip(checks, bits, strict=True) if q[0] in expect and ok != expect[q[0]]]
                self.expect(not off, 'a check does not answer as the site was built', wrong=len(off), first=off[:3])
                self.emit('expected', checks=sum(q[0] in expect for q in checks), of=len(checks))
            thing = lambda q: q[1][2]  # noqa: E731
            cls = lambda q: q[0]  # noqa: E731
            sampled = cls if qs.get('groups') else None             # the questions are classed by answer size
            if self.side is SetSide:
                self.first_lookup(e, next(u for label, u in people if label != 'heavy'), record=True)
            def memory(action: str, form: str) -> dict | None:
                """The calls whose memory the memory stage would take of ``action``, if ``form`` is what it would call."""
                return {key: label for label, key, _ in read_calls(action, qs, {})} if form == measured_form(self.side, action) else None
            self.ask('expand', objects, lambda q: e.expand(*q[1]), expand_answer, lambda got: len(got.keys), a.lookup_reps, a.call_cap, name=thing,
                     memory=memory('expand', 'expand'), group=sampled)
            ids = own_ids()

            def bare(got) -> tuple:             # the library's numbers mean nothing to another engine
                return size_of(got), size_of(got)
            seers: dict = {}                    # the timed answers of "who can see Y" in the app's numbers, for the referee

            def who_sees(q, numbers=None):
                got = e.who_can(*q[1], ids=numbers)
                if numbers is not None or self.side is SetSide:
                    seers[q[1][2]] = got
                return got
            self.ask('who can see Y', objects, who_sees, answer_of if self.side is SetSide else bare, size_of,
                     a.lookup_reps, a.call_cap, name=thing, memory=memory('who can see Y', 'who can see Y'), group=sampled)
            keep()
            who = lambda q: q[1]  # noqa: E731
            kept: dict = {}                     # the timed answers in the app's numbers, for the referees
            organizations: dict = {}            # and the answers to ORGANIZATION

            def see(q, numbers=None):
                got = e.can_see(q[1], self.obj, numbers)
                if numbers is not None or self.side is SetSide:
                    kept[q[1]] = got
                return got
            if getattr(a, 'world', None) == 'confluence':   # one group as the subject: everybody licensed

                def organization(q):
                    organizations[q[1]] = e.organization_sees(q[1])
                    return organizations[q[1]]
                self.ask(ORGANIZATION, [('organization', 'org1')], organization, expand_answer,
                         lambda got: len(got.keys), a.lookup_reps, a.call_cap, name=who)
                keep()
            asked = self.ask('what can X see', people, see, answer_of if self.side is SetSide else bare, size_of,
                             a.lookup_reps, a.call_cap, name=who, memory=memory('what can X see', 'what can X see'), group=sampled)
            keep()
            for op, by in (('what can X see, names', e.names), ('what can X see, names of the bitmap', e.bitmap_names)):
                self.ask(op, people, lambda q, by=by: by(q[1], self.obj), expand_answer, lambda got: len(got.keys), a.lookup_reps, a.call_cap,
                         name=who, memory=memory(op, op), group=sampled)
                keep()
            if self.side is not SetSide:        # it knows no other numbers than the app's: this is what was just measured
                self.ask('who can see Y, own ids', objects, lambda q: who_sees(q, ids), answer_of, size_of, 1, a.call_cap, name=thing,
                         memory=memory('who can see Y', 'who can see Y, own ids'), group=sampled)
                self.ask('what can X see, own ids', people, lambda q: see(q, ids), answer_of, size_of, 1, a.call_cap, name=who,
                         memory=memory('what can X see', 'what can X see, own ids'), group=sampled)
                keep()                          # the memory stage reads which forms are slow, and what they answered
                for op in ('who can see Y', 'what can X see'):      # only the second form is compared with the other engines
                    one, other = self.sizes.get(op, {}), self.sizes.get(f'{op}, own ids', {})
                    self.expect(all(one[k] == other[k] for k in one.keys() & other.keys()), 'the two forms of a lookup differ in size', op=op)
            for op in ('what can X see, names', 'what can X see, names of the bitmap'):
                self.same_sizes(op, kept)
            # Two referees outside every time: check, which walks from the object, and a person who is nobody.
            # ``check`` judges the timed answers themselves, so a slow lookup is judged too, at no further call (TK-358).
            rnd = random.Random(a.seed + 3)
            self.referee_who(e, rnd, objects, seers, qs.get('users', 0))
            if qs.get('groups'):
                self.group_reads(e, a, qs['groups'], ids, rnd, qs['objects'], keep)
            for user in asked:
                self.at(f'referee {user}')
                if user not in kept:            # its timed call was cut
                    self.emit('not_checked', what=f'check against "what can X see" of {user}', why='its timed call gave no answer')
                    continue
                sampled_names(self.emit, a.seed, 'what can X see', ['...', 'user', user, 'can_view', self.obj, None], self.prefix, qs['objects'], kept[user], 50, qs.get('near', ()))
                got = kept[user].bitmap()
                allowed = [x - OWN for x in got if x < 2**31]
                some = rnd.sample(range(qs['objects']), min(50, qs['objects'])) + rnd.sample(allowed, min(50, len(allowed)))
                self.expect([OWN + i in got for i in some] == [e.check('...', 'user', user, 'can_view', self.obj, f'{self.prefix}{i}') for i in some],
                            'check and "what can X see" disagree', user=user)
            for name, got in organizations.items():
                sampled_organization(self.emit, a.seed, ['member', 'organization', name], got, self.prefix, self.obj, qs['objects'])
            self.at('referee ghost0')
            nobody = e.can_see('ghost0', self.obj, ids).bitmap()
            refereed = 1                        # lookups made again here: the nobody
            self.expect(all(e.check('...', 'user', 'ghost0', 'can_view', self.obj, f'{self.prefix}{i - OWN}') for i in [x for x in nobody if x < 2**31][:50]),
                        'a person who is nobody sees something that check refuses')
            made = dict(self.lookups)
            made['what can X see'] = made.get('what can X see', 0) + refereed
            many = max(self.high, base.proc_mb('VmHWM'))           # before garbage is collected by us
            if self.sampler:
                self.sampler.close()
            gc.collect()
            self.emit('memory', of='one process, after the reads', rss_opened_mb=opened, rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=max(loaded, many),
                      reads_peak_mb=None if why else many, reads_why_not=why, reads_calls=self.calls, reads_lookups=sum(made.values()), reads_who=made.get('who can see Y', 0), reads_see=made['what can X see'], referee_lookups=refereed, server_mb=backends_mb(self.meter.mine))

    def same_sizes(self, op: str, kept: dict) -> None:
        """The answer by name lists as many as the bitmap, where neither is "everything but"."""
        differ = [(who, n, size_of(kept[who])) for who, n in self.sizes.get(op, {}).items() if who in kept and not kept[who].covers_all and n != size_of(kept[who])]
        self.expect(not differ, 'the call by name and the bitmap call differ in size', op=op, differ=differ[:5])

    def referee_who(self, e: Engine, rnd: random.Random, objects: list, seers: dict, users: int) -> None:
        """Every timed "who can see Y" answer against ``check``, which walks from the object: 50 people drawn from
        all and 50 from those the answer lists, whatever the size of the site and however slow the lookup."""
        for q in objects:
            name = q[1][2]
            if name not in seers:
                if any(name == n for op, n in self.refused if op.startswith('who can see Y')):
                    self.emit('not_checked', what=f'check against "who can see Y" of {name}', why='the engine refused it')
                continue
            self.at(f'referee of who can see {name}')
            got = seers[name]
            sampled_names(self.emit, self.a.seed, 'who can see Y', ['...', 'user', None, *q[1]], 'u', users, got, 50)
            listed, barred = got.bitmap(), got.excluded_bitmap()
            inside = [] if got.covers_all else [x - OWN for x in listed if x < 2**31]
            some = rnd.sample(range(users), min(50, users)) + rnd.sample(inside, min(50, len(inside)))
            said = [(OWN + i not in barred) if got.covers_all else (OWN + i in listed) for i in some]
            truth = [e.check('...', 'user', f'u{i}', *q[1]) for i in some]
            self.expect(said == truth, 'check and "who can see Y" disagree', object=name, people=[f'u{i}' for i, x, y in zip(some, said, truth, strict=True) if x != y][:5])

    def group_reads(self, e: Engine, a, groups: dict, ids, rnd: random.Random, objects: int, keep) -> None:
        """Questions whose subject is a group, on the relation of ``GROUP_ASKS`` and once on ``can_view`` (``objects`` of
        it). An engine that refuses one (TK-356) is recorded as refusing it."""
        named = lambda q: ' '.join(q[1])  # noqa: E731
        cls = lambda q: q[0]  # noqa: E731
        kind, relation = groups['type'], groups['relation']
        cap = getattr(a, 'group_cap', None) or a.call_cap      # the graph index can take very long over a group (TK-356)

        def memory(action: str) -> dict:
            return {key: label for label, key, _ in read_calls(action, dict(checks=[], lookups=[], reverses=[], groups=groups), {})}
        self.ask('check, group', groups['checks'], lambda q: e.check(*q[1]), lambda got: (bool(got), int(got)), int, a.check_rounds, cap,
                 name=named, group=cls, refusable=True, memory=memory('check, group'))
        listed = [('what can X see, group', kind, relation, PREFIX[kind], groups['count'], groups['lookups'], cls),
                  ('what can X see, group, can_view', self.obj, 'can_view', self.prefix, objects,
                   [('any', g) for g in [groups['can_view']] if g], None)]
        for op, o_type, rel, prefix, count, questions, group in listed:
            kept: dict = {}

            def see(q, o_type=o_type, rel=rel, kept=kept):
                kept[q[1]] = e.can_see(q[1], o_type, ids, of=('member', 'group'), relation=rel)
                return kept[q[1]]
            self.ask(op, questions, see, answer_of, size_of, a.lookup_reps, cap, name=lambda q: q[1], group=group, refusable=True, memory=memory(op))
            keep()
            for by_name, by in ((f'{op}, names', e.names), (f'{op}, names of the bitmap', e.bitmap_names)):
                if by_name not in NAMED:        # ``can_view``: a group's answers there are empty
                    continue
                self.ask(by_name, questions, lambda q, by=by, o_type=o_type, rel=rel: by(q[1], o_type, of=('member', 'group'), relation=rel), expand_answer,
                         lambda got: len(got.keys), a.lookup_reps, cap, name=lambda q: q[1], group=group, refusable=True, memory=memory(by_name))
                self.same_sizes(by_name, kept)
                keep()
            for _label, g in questions:
                said_what = f'check against "what can X see" ({rel}) of the group {g}'
                if g not in kept:
                    self.emit('not_checked', what=said_what, why='the lookup gave no answer')
                    continue
                self.at(f'referee group {g}')
                sampled_names(self.emit, a.seed, op, ['member', 'group', g, rel, o_type, None], prefix, count, kept[g], 20, groups.get('near', ()) if o_type == self.obj else ())
                got = kept[g].bitmap()
                allowed = [x - OWN for x in got if x < 2**31]
                if rel == 'can_view':
                    self.expect(not got, 'a group sees something through can_view, which the report calls always empty', group=g, size=len(got))
                some = rnd.sample(range(count), min(20, count)) + rnd.sample(allowed, min(20, len(allowed)))
                said = [OWN + i in got for i in some]
                truth = []
                try:
                    for i in some:
                        truth.append(e.check('member', 'group', g, rel, o_type, f'{prefix}{i}'))
                except Exception as exc:
                    e.session.rollback()
                    self.emit('not_checked', what=said_what, why=f'check refused: {type(exc).__name__}')
                    continue
                self.expect(said == truth, 'check and "what can X see" of a group disagree', group=g, relation=rel)

    # -- writes --------------------------------------------------------------- #

    def writes(self) -> None:
        eng = self.connect()
        plans = self.questions()['writes']
        self.born, self.unmeasurable = time.clock_gettime(time.CLOCK_BOOTTIME), peak_unmeasurable()
        with Session(eng) as s:
            self.at('opening')
            e = self.opened(s, collect=False)       # nothing is collected for it: the first write is a new process's
            self.first_write = True
            token = e.store.watermark()
            s.rollback()
            whole = self.meter.now()
            for plan in plans:
                token = self.write(e, plan, token)
            back = self.meter.since(whole)
            if self.sampler:
                self.sampler.close()
            gc.collect()
            self.emit('writes_done', background_cpu_s=None if back['server_cpu_s'] is None else {k: back['server_cpu_s'][k] for k in BACKGROUND},
                      rss_settled_mb=base.proc_mb('VmRSS'), rss_peak_mb=max(self.high, base.proc_mb('VmHWM') or 0.0), server_mb=backends_mb(self.meter.mine), **back)

    def write(self, e: Engine, plan: dict, token: int) -> int:
        """One kind of write: applied, looked at, taken back, looked at, ``reps`` times. The probes ask the
        engine itself, and have to change with the write."""
        did: dict = {'insert': [], 'delete': []}
        first_done = None
        call_mem: dict = {}             # half -> the memory of the first repetition of a wide write, from its timed call
        cap = write_cap(self.a, plan['wide'])
        answers: dict = {}
        flips, refused, stopped, began, start = 0, None, None, time.perf_counter(), self.meter.now()
        ask = lambda probes: [e.check(*q) for q in probes]  # noqa: E731
        slow = was_cut = False
        def record(what: str, runs: list, why: str | None, load: dict) -> dict:
            mean = lambda k: None if not runs or runs[0][k] is None else round(sum(r[k] for r in runs) / len(runs), 6)  # noqa: E731
            cpu, server, ended = mean(1), mean(3), mean(5)
            figures = latency([r[0] for r in runs])
            if slow:
                figures.update(p95_ms=None, p99_ms=None)
            return dict(op=f"{what}: {plan['kind']}", kind=plan['kind'], wide=plan['wide'], target=plan['target'], slow=slow, **figures, which='each once',
                        asked=len(plan['reps']), stopped=why, refused=bool(refused) and not was_cut, cut=was_cut, tuples=len(plan['reps'][0]['ops']),
                        size_p50=None, size_max=None,
                        statements_p50=percentile([r[2] for r in runs], 0.5), statements_max=max((r[2] for r in runs), default=None),
                        client_cpu_ms=None if cpu is None else round(cpu / 1e6, 4), server_cpu_ms=None if server is None else round(server * 1e3, 4),
                        ended_cpu_ms=None if ended is None else round(ended * 1e3, 4),
                        wal_bytes=mean(4), flips=flips, answers=answers, load=load['load'], others_cores=load['others_cores'], clean=load['clean'],
                        **({'call_mem': call_mem[what]} if what in call_mem else {}))

        def tell() -> None:
            spent = self.meter.since(start)
            if first_done:
                self.emit('mem', **first_done, clean=spent['clean'])
            for what, runs in did.items():
                self.emit('op', **record(what, runs, refused or stopped, spent))

        def keep(what: str, figures: dict) -> None:
            call_mem[what] = dict({k: figures.get(k) for k in ('base_mb', 'peak_mb', 'extra_mb', 'why_not', 'ms', 'server')},
                                  long=figures['ms'] > self.a.wide_again_s * 1e3)

        for i, rep in enumerate(plan['reps']):
            if slow and i >= 1:     # with the memory stage's call it is run twice
                stopped = f"after {i} of {len(plan['reps'])}: a call took over {self.a.slow_s:g} s, so it is timed once"
                break
            if time.perf_counter() - began > self.a.op_box:
                stopped = f"after {i} of {len(plan['reps'])}: the time box of {self.a.op_box:g} s was used up"
                break
            ops = [(op, tuple(raw)) for op, raw in rep['ops']]
            states = [ask(rep['probes'])]
            for what, todo in (('insert', ops), ('delete', [('remove' if op == 'add' else 'add', raw) for op, raw in reversed(ops)])):
                self.at(f"{plan['kind']} {what} {i}")
                wal, n0, a = self.meter.wal(), self.stmts.n, self.meter.snapshot()
                # The first write of the process: its time and its memory are of the same call.
                first, self.first_write = self.first_write, False
                if first:
                    why = self.unmeasurable or reset_peak()
                    before = None if why else status_mb('self', 'VmRSS')
                    opening = dict(op=f"{what}: {plan['kind']}", kind=plan['kind'], tuples=len(todo), wide=plan['wide'], call='first write after opening',
                                   first=True, timed=True, size=None, server=None, base_mb=before, why_not=why)
                held = self.arm() if plan['wide'] and i == 0 and not first else None
                outer, failed = time.monotonic(), None
                c0, t0 = time.process_time_ns(), time.perf_counter_ns()
                try:
                    # An insert that takes over ``--call-cap`` (a wide one: ``--wide-call-cap``) is cut and rolled back,
                    # and the next kind goes on. Without this only ``--stage-cap`` ended it, with every kind after it,
                    # and when it fell in the taking back the tuple stayed in: the memory stage then wrote it again, for
                    # nothing, and published that.
                    with limit(cap if what == 'insert' else None):
                        tokens = [e.write(op, raw) for op, raw in todo]
                except (Exception, Cut) as exc:     # a refusal of the library is a result
                    failed = (isinstance(exc, Cut), type(exc).__name__, str(exc)[:160])
                t1, c1 = time.perf_counter_ns(), time.process_time_ns()
                if failed:                      # outside the ``except``: nothing holds the frames of the call
                    was_cut, name, said = failed
                    if held:
                        self.armed(held, t0, t1, 'cut' if was_cut else 'refused')
                    if first:
                        first_done = self.written(opening, t0, t1, outer, 'cut' if was_cut else f'refused: {name}')
                    e.session.rollback()
                    refused = f'cut at {cap:g} s and rolled back' if was_cut else f'{name}: {said}'
                    self.expect(what == 'insert', 'a write could not be taken back', kind=plan['kind'], error=refused)
                    break
                if first:                       # it is its own figure, and does not make the action slow
                    first_done = self.written(opening, t0, t1, outer, None)
                    if plan['wide']:
                        keep(what, first_done)
                else:
                    slow |= t1 - t0 > self.a.slow_s * 1e9
                    if held:
                        keep(what, self.armed(held, t0, t1, None))
                sent = self.stmts.n - n0
                cpu = self.meter.share(a, self.meter.snapshot() if a else None)
                did[what].append((t1 - t0, c1 - c0, sent, serving(cpu), None if wal is None else self.meter.wal() - wal,
                                  cpu and cpu['ended']))
                late = self.missing(e, todo, tokens, token)
                self.expect(not late, 'a write is not all in the database when it returns', kind=plan['kind'], step=what, missing=late)
                token = tokens[-1]
                states.append(ask(rep['probes']))
                if what == 'insert':        # kept if the removal never ends (TK-363); the report uses it only then
                    seen = {**answers, str(i): ''.join('01'[x] for s in states for x in s)}
                    self.emit('so_far', **dict(record(what, did[what], 'its removal did not end', self.meter.since(start)), answers=seen))
            if refused:
                if was_cut:
                    tell()                      # before the reopen: a stop in it cannot lose the cut (TK-402)
                    self.at(f"{plan['kind']} reopen after the cut insert {i}")
                    e.reopen()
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
        if not was_cut:
            tell()
        return token

    def stored(self, raw: tuple) -> bool:
        return stored_in(self.eng, raw)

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

    # -- the memory of one call ------------------------------------------------ #

    def outside_clock(self, ms: float, seconds: float) -> None:
        """A call's time held against a clock read around it: a figure in the wrong unit does not pass."""
        self.expect(ms <= seconds * 1e3 + 1 and ms * 100 + 100 >= seconds * 1e3, 'the time of a call does not fit the clock around it', ms=ms, clock_s=seconds)

    def written(self, info: dict, t0: int, t1: int, outer: float, cut: str | None) -> dict:
        """The record of the first write of the timed stage, but for ``clean``."""
        top = None if info['why_not'] else status_mb('self', 'VmHWM')
        ms = round((t1 - t0) / 1e6, 3)
        self.outside_clock(ms, time.monotonic() - outer)
        return dict(info, peak_mb=top, extra_mb=None if top is None else round(max(0.0, top - info['base_mb']), 1), cut=cut, ms=ms)

    def memory(self) -> None:
        """One load, then a fork for every call: the copy is a freshly loaded process, asks or writes one thing, and
        ends. The reads come first, from the store as loaded; then one write warms this process, and the writes are
        forked from it. No connection or transaction is carried into a fork."""
        eng = self.connect()
        why = peak_unmeasurable()
        plans = self.questions()['writes']
        found = self.answered()
        # A slow lookup is not called again: the reads took its memory from its timed call.
        for action in LOOKUPS:
            if measured_form(self.side, action) in found.get('slow', []):
                self.emit('not_checked', what=f'{action}: a copy of the memory stage answers as the reads did', why='it is slow, so no copy was made')
        unfinished = unfinished_writes(Path(self.spec['out']), self.spec['key']['run'], plans)
        timed = timed_calls(Path(self.spec['out']), self.spec['key']['run'])
        jobs = [(action, i) for action in READ_ACTIONS if action not in LOOKUPS or measured_form(self.side, action) not in found.get('slow', [])
                for i in range(len(read_calls(action, self.questions(), found)))]
        jobs += [(half, k) for k in range(len(plans)) for half in ('insert', 'delete') if plans[k]['kind'] not in unfinished and plans[k]['kind'] not in timed]
        Path(self.spec['jobs']).write_text(json.dumps(jobs)) if 'jobs' in self.spec else None
        only = self.spec.get('only_job')       # this process loads for one call and makes it itself, without a fork
        if only is None and not self.spec.get('from_job'):
            for plan in plans:
                for half in ('insert', 'delete'):
                    if figures := timed.get(plan['kind'], {}).get(half):
                        self.emit('mem', **self.write_info(plan, half), **{k: v for k, v in figures.items() if k != 'long'},
                                  from_timed_call=True, timed=True, cut=None, size=None)
                    elif why_not := unfinished.get(plan['kind']):
                        self.unmade(self.write_info(plan, half), f'not run again: the writes stage {why_not}')
                    elif plan['kind'] in timed:
                        self.unmade(self.write_info(plan, half), 'not run again: the other call of this kind took over --wide-again-s, and this one has no figure')
        with Session(eng) as s:
            self.at('memory: opening')
            self.session = s
            e = self.opened(s)
            if self.side is SetSide:            # what a serving process has; its own figure is in the reads stage
                self.first_lookup(e, question_lists(self.questions())[2][-1][1], record=False)
                s.rollback()
            self.meter.close()                  # it has a connection and a process of its own
            if unfinished and (left := self.put_back(e, plans)):
                self.emit('not_run', stages=['memory'], why=f'the writes stage left {left} in the store and it could not be taken back: '
                          'every figure would be of another store than the one of the reads')
                self.stopped = True
                return
            warmed = False
            for n, (action, i) in enumerate(jobs):
                if n < self.spec.get('from_job', 0) or only not in (None, n):
                    continue
                if action not in READ_ACTIONS and not warmed:
                    self.at('memory: the first write, before the copies for the writes')
                    self.warm(e, plans[i])        # a kind that the writes stage ended
                    warmed = True
                Path(self.spec['job']).write_text(str(n))
                s.rollback()
                eng.dispose()
                gc.collect()
                gc.freeze()                     # a copy that collects does not write to, and so copy, what was loaded
                if only is not None:
                    self.job(e, action, i, why, plans)
                    continue
                self.forked(lambda action=action, i=i: self.job(e, action, i, why, plans), f"memory, {action}{'' if action in READ_ACTIONS else ': ' + plans[i]['kind']}")

    def put_back(self, e: Engine, plans: list) -> str | None:
        """Takes back what a writes stage that was killed left in, within ``--call-cap``. What is still changed, or None."""
        ops = [(op, tuple(raw)) for plan in plans for rep in plan['reps'] for op, raw in reversed(rep['ops'])]
        changed = lambda: [(op, raw) for op, raw in ops if self.stored(raw) == (op == 'add')]  # noqa: E731
        if not (todo := changed()):
            return None
        self.at('memory: taking back what the writes stage left')
        cap = write_cap(self.a, any(plan.get('wide') and any(tuple(raw) == x for rep in plan['reps'] for _, raw in rep['ops'] for _, x in todo) for plan in plans))
        failed = None
        try:
            with limit(cap):
                for op, raw in todo:
                    if self.stored(raw) == (op == 'add'):       # two repetitions may share a tuple
                        e.write('remove' if op == 'add' else 'add', raw)
        except (Exception, Cut) as exc:
            failed = f'cut at {cap:g} s' if isinstance(exc, Cut) else type(exc).__name__
        if failed:
            self.emit('not_checked', what='memory: taking back what the writes stage left', why=failed)
            self.at('memory: reopening after the taking back failed')
            e.reopen()
        e.session.rollback()
        return ', '.join(' '.join(raw) for _, raw in changed()) or None

    def warm(self, e: Engine, plan: dict) -> None:
        """One write and its taking back, unmeasured: what a process does once, at its first write, is done."""
        ops = [(op, tuple(raw)) for op, raw in plan['reps'][0]['ops']]
        cap, cut = write_cap(self.a, plan.get('wide')), False
        try:
            with limit(cap):
                for op, raw in ops:
                    e.write(op, raw)
        except Exception:
            e.session.rollback()
        except Cut:
            cut = True
        if cut:
            self.emit('not_checked', what=f"memory: the first write, before the copies: {plan.get('kind')}", why=f'cut at {cap:g} s')
            self.at('memory: reopening after the first write was cut')
            e.reopen()
        for op, raw in reversed(ops):
            if self.stored(raw) == (op == 'add'):
                e.write('remove' if op == 'add' else 'add', raw)

    def answered(self) -> dict:
        found = Path(self.spec['found'])
        return json.loads(found.read_text()) if found.exists() else {}

    def forked(self, work, name: str) -> None:
        """``work`` in a copy of this process, watched: one that dies or overruns ``--stage-cap`` leaves what it left in
        ``pending`` and a ``stopped`` record, and this process goes on."""
        sys.stdout.flush()
        parent, t0 = os.getpid(), time.monotonic()
        pid = os.fork()
        if not pid:
            code = 4
            try:
                with contextlib.suppress(OSError, AttributeError):
                    ctypes.CDLL(None).prctl(1, signal.SIGKILL)
                if os.getppid() == parent:
                    map_as_parent(parent)
                    self.wrong = 0
                    work()
                    code = int(self.wrong > 0)
            except BaseException:
                traceback.print_exc()
            finally:
                sys.stdout.flush()
                sys.stderr.flush()
                os._exit(code)
        why, hwm = None, None
        while (ended := os.waitpid(pid, os.WNOHANG))[0] == 0:
            time.sleep(0.05)
            hwm = status_mb(pid, 'VmHWM') or hwm
            if time.monotonic() - t0 > self.a.stage_cap:
                why = f'time (limit {self.a.stage_cap:g} s)'
                os.kill(pid, signal.SIGKILL)
        code = os.waitstatus_to_exitcode(ended[1])
        if code not in (0, 1):
            self.end_backends()
        left_behind(self.spec, why, hwm)
        if code == 1:
            self.wrong += 1
        elif code:
            self.stopped = True
            self.emit('stopped', stage=name, why=why or (f'killed by signal {-code}' if code < 0 else 'an error (see the log of the stage)'),
                      seconds=round(time.monotonic() - t0, 1), where=Path(self.spec['progress']).read_text(), rss_peak_mb=hwm or 0, db_mb=0)

    def end_backends(self) -> None:
        """A copy that was killed leaves its statement, and its locks, in the server: ends every backend of this cell's
        name but the asking one. The loading process holds no connection while a copy runs."""
        target = getattr(self, 'target', None)
        if target is None or target.kind != 'pg':
            return
        eng = create_engine(target.dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool)
        with eng.connect() as c:
            c.execute(text('select pg_terminate_backend(pid, 5000) from pg_stat_activity where application_name = :n and pid <> pg_backend_pid()'),
                      dict(n=os.environ.get('PGAPPNAME')))
        eng.dispose()

    def job(self, e: Engine, action: str, i: int, why: str | None, plans: list) -> None:
        """One call, in a forked copy, on connections of its own."""
        born, mine = time.clock_gettime(time.CLOCK_BOOTTIME), self.meter.mine
        mine.clear()
        held = getattr(self.eng.pool, 'checkedin', int)() + getattr(self.eng.pool, 'checkedout', int)()
        assert not held, 'a connection was carried into the fork'
        server = None
        if self.target.kind == 'pg':
            event.listen(self.eng, 'connect', lambda dbapi, _: mine.add(dbapi.get_backend_pid()))
            with self.eng.connect() as c:       # makes sure one backend of ours is known
                c.execute(text('select 1'))
            server = ServerPeak(mine, born)
        try:
            if action in READ_ACTIONS:
                self.memory_read(e, action, i, why, server)
            else:
                self.memory_write(e, plans[i], action, why, server)
        finally:
            if server:
                server.close()
            self.session.rollback()
            self.eng.dispose()

    def peak(self, info: dict, call, why: str | None, server, cap: float | None = None, refusable: bool = False) -> tuple:
        """One call measured alone: ``(ended whole, what it returned)``. A call that was cut or refused is recorded
        with the peak it reached; a whole one is returned with its record, for the caller to check and emit. What is
        about to run is left in ``pending``, for the parent when the process dies."""
        self.at(f"memory: {info['op']}, {info['call']}")
        hand_back()
        why = why or reset_peak()
        before = None if why else status_mb('self', 'VmRSS')
        if server:
            server.go()
        pending = Path(self.spec['pending'])
        pending.write_text(json.dumps(dict(info, base_mb=before, why_not=why)))
        cut, got = None, None
        outer = time.monotonic()
        t0 = time.perf_counter_ns()
        try:
            with limit(cap):
                got = call()
        except Cut:
            cut = f'cut at {cap:g} s'
        except Exception as exc:
            if not refusable:
                raise
            cut = f'refused: {type(exc).__name__}: {str(exc)[:120]}'
        t1 = time.perf_counter_ns()
        top = None if why else status_mb('self', 'VmHWM')
        seconds = time.monotonic() - outer
        served = server.stop(self.meter.mine) if server else None
        if cut:
            self.session.rollback()
        pending.unlink()
        ms = round((t1 - t0) / 1e6, 3)
        self.outside_clock(ms, seconds)
        rec = dict(info, pid=os.getpid(), base_mb=before, peak_mb=top, extra_mb=None if why else round(max(0.0, top - before), 1), why_not=why, cut=cut, ms=ms, server=served)
        if cut:
            self.emit('mem', **rec, size=None)
        return not cut, got, rec

    def memory_read(self, e: Engine, action: str, i: int, why: str | None, server) -> None:
        """The ``i``-th call of ``read_calls``. Its answer has to be the one the reads got to that question, in the
        app's own numbers."""
        found = self.answered()
        qs = self.questions()
        label, key, q = read_calls(action, qs, found)[i]
        ids = own_ids()
        call, answer = {'check': (lambda: e.check(*q[1]), lambda got: (int(got), bool(got))),
                        'check, group': (lambda: e.check(*q[1]), lambda got: (int(got), bool(got))),
                        'expand': (lambda: e.expand(*q[1]), lambda got: (len(got.keys), expand_answer(got)[0])),
                        'who can see Y': (lambda: e.who_can(*q[1], ids=ids), lambda got: (size_of(got), answer_of(got)[0])),
                        'what can X see': (lambda: e.can_see(q[1], self.obj, ids), lambda got: (size_of(got), answer_of(got)[0])),
                        'what can X see, group': (lambda: e.can_see(q[1], qs['groups']['type'], ids, of=('member', 'group'), relation=qs['groups']['relation']),
                                                  lambda got: (size_of(got), answer_of(got)[0])),
                        'what can X see, group, can_view': (lambda: e.can_see(q[1], self.obj, ids, of=('member', 'group')),
                                                            lambda got: (size_of(got), answer_of(got)[0])),
                        'what can X see, names': (lambda: e.names(q[1], self.obj), lambda got: (len(got.keys), expand_answer(got)[0])),
                        'what can X see, names of the bitmap': (lambda: e.bitmap_names(q[1], self.obj), lambda got: (len(got.keys), expand_answer(got)[0])),
                        'what can X see, group, names of the bitmap': (lambda: e.bitmap_names(q[1], qs['groups']['type'], of=('member', 'group'), relation=qs['groups']['relation']),
                                                                       lambda got: (len(got.keys), expand_answer(got)[0])),
                        'what can X see, group, names': (lambda: e.names(q[1], qs['groups']['type'], of=('member', 'group'), relation=qs['groups']['relation']),
                                                         lambda got: (len(got.keys), expand_answer(got)[0]))}[action]
        known = found.get(measured_form(self.side, action), {}).get(key)
        info = dict(op=action, call=f'{label}: {key}', first=False, compared=known is not None, answer=None if known is None or not action.startswith('check') else known[0])
        more, cap = {}, self.a.call_cap
        if action in GROUP_ACTIONS:
            more, cap = dict(refusable=True), getattr(self.a, 'group_cap', None) or cap
        whole, got, rec = self.peak(info, call, why, server, cap, **more)
        if whole:
            size, said = answer(got)
            self.emit('mem', **rec, size=size)
            if known is not None:
                self.expect(known == [size, said], 'the memory stage got another answer than the reads', op=action, question=key, reads=known[0], now=size)

    @staticmethod
    def write_info(plan: dict, half: str) -> dict:
        return dict(op=f"{half}: {plan['kind']}", call=half, first=False, kind=plan['kind'], tuples=len(plan['reps'][0]['ops']), wide=plan['wide'])

    def unmade(self, info: dict, why_not: str) -> None:
        """The record of a write of the memory stage that was not measured."""
        self.emit('mem', **info, why_not=why_not, cut=None, base_mb=None, peak_mb=None, extra_mb=None, ms=None, size=None, server=None)

    def memory_write(self, e: Engine, plan: dict, half: str, why: str | None, server) -> None:
        """The insert, or the delete, of the first repetition of one kind of write. The insert's copy leaves it in for
        the delete's, which leaves it out; a refused write is taken back."""
        ops = [(op, tuple(raw)) for op, raw in plan['reps'][0]['ops']]
        back = [('remove' if op == 'add' else 'add', raw) for op, raw in reversed(ops)]
        todo = ops if half == 'insert' else back
        info = self.write_info(plan, half)
        cap = write_cap(self.a, plan.get('wide'))

        def apply(these: list) -> list:
            return [e.write(op, raw) for op, raw in these]

        def take_back() -> None:
            for op, raw in back:
                if self.stored(raw) != (op == 'add'):
                    e.write(op, raw)
            self.expect(all(self.stored(raw) == (op == 'remove') for op, raw in ops), 'a refused write is not taken back', kind=plan['kind'])
        if half == 'delete' and not all(self.stored(raw) == (op == 'add') for op, raw in ops):
            said = None
            try:
                with limit(cap):
                    apply(ops)
            except (Exception, Cut) as exc:
                said = f'was cut at {cap:g} s' if isinstance(exc, Cut) else f'was refused: {type(exc).__name__}'
            if said:
                self.unmade(dict(info, call='nothing to delete'), f'the insert {said}')
                if said.startswith('was cut'):
                    self.at(f"memory: {info['op']}, reopening after the cut")
                    e.reopen()
                e.session.rollback()
                take_back()
                return
        # A write whose tuple is already there (or already gone) changes nothing: its figure would be of nothing.
        if any(self.stored(raw) == (op == 'add') for op, raw in todo):
            self.unmade(info, f"nothing to write: the tuple is already {'there' if todo[0][0] == 'add' else 'gone'}, left by an earlier stage")
            return
        before = e.store.watermark()
        e.session.rollback()
        whole, tokens, rec = self.peak(info, lambda: apply(todo), why, server, cap, refusable=True)
        if not whole:
            if rec['cut'].startswith('cut'):            # its record is written already
                self.at(f"memory: {info['op']}, reopening after the cut")
                e.reopen()
            take_back()
            return
        self.emit('mem', **rec, size=None)
        late = self.missing(e, todo, tokens, before)
        self.expect(not late, 'a write is not all in the database when it returns', kind=plan['kind'], step=half, missing=late)

    # -- one client of the throughput ----------------------------------------- #

    def client(self) -> None:
        """Works from ``go`` until the end and reports when each operation ended. A retry is counted and
        done again, an error is counted by its name; neither is an operation done."""
        role, me = self.spec['role'], self.spec['client']
        known = json.loads(Path(self.spec['known']).read_text())
        qs = self.questions()
        people = [u for label, u in qs['lookups'] if label != 'ghost']
        for x in (known, people):       # they come kind by kind, and a slow engine gets through the first few only
            random.Random(self.a.seed).shuffle(x)           # the same order for every engine
        issue = qs['writes'][0]['reps'][0]['ops']
        eng = self.connect()
        with Session(eng) as s:
            e = self.side(s)
            e.check(*known[0][:6])
            print('ready ' + json.dumps(dict(pids=sorted(self.meter.mine))), flush=True)
            while line := sys.stdin.readline():     # one window after another, in the one loaded process
                self.work(e, s, line.split(), known, people, issue, me, role)

    def work(self, e: Engine, s: Session, window: list, known: list, people: list, issue: list, me: int, role: str) -> None:
        """One throughput window of a client: ``[start, end, role]``; reports when each operation ended."""
        from sqlalchemy.exc import OperationalError
        from zanzibar import StaleLookupIds, StaleRead
        start, end = float(window[0]), float(window[1])
        role = window[2] if len(window) > 2 else role
        out: dict = dict(done={}, ns={}, errors={}, retries={}, wrong=0, asked=0, cut=0, people=[])
        checked: set = set()
        reset_peak()                            # the peak is of this window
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
                        for _op, raw in issue:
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
        s.rollback()                            # holds nothing while it waits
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
                          **({'restricted_share': a.restricted_share, 'overlap': a.overlap} if a.world == 'confluence'
                             else {'issue_mult': getattr(a, 'issue_mult', 1.0)} if a.profile == 'team' else {}))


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
# Which lookups are asked: small, typical and heavy answers
# ---------------------------------------------------------------------------

def measured_sizes(a, where: Path, users: int, people: list, objects: list, groups: list, seeded: Path | None = None) -> tuple[dict, dict, dict]:
    """``({person: how many they see}, {object: how many see it}, {group: (how many it has, up to 3 of them)})``, the
    last on the relation of ``GROUP_ASKS``. Asked of a roaring view of the same tuples in a file of its own that is
    removed again: a copy of ``seeded`` where there is one. Only used to choose what every engine is asked."""
    obj, prefix = base.SUBJECT[a.world]
    kind, relation = GROUP_ASKS[a.world, a.profile]
    where.mkdir(parents=True, exist_ok=True)
    path = where / 'sizes.sqlite'
    eng = base.make_engine(path)
    try:
        if seeded is None:
            w = make_world(a)
            base.seed(eng, STORE, gen.schema_text(a.world), gen.generate(w))
        else:
            with contextlib.closing(sqlite3.connect(seeded)) as old, contextlib.closing(sqlite3.connect(path)) as new:
                old.backup(new)
        with Session(eng) as s:
            BitmapSide.build(s)
        with Session(eng) as s:
            e, ids = BitmapSide(s), own_ids()
            many = lambda got: users - len(got.excluded_bitmap()) if got.covers_all else len(got.bitmap())  # noqa: E731
            listed = {}
            for g in groups:
                got = e.can_see(g, kind, ids, of=('member', 'group'), relation=relation)
                assert not got.covers_all, (g, relation)
                listed[g] = (len(got.bitmap()), [f'{PREFIX[kind]}{x - OWN}' for x in list(got.bitmap())[:3]])
            return ({u: many(e.can_see(u, obj, ids)) for u in people},
                    {i: many(e.who_can('can_view', obj, f'{prefix}{i}', ids)) for i in objects}, listed)
    finally:
        eng.dispose()
        for left in ('', '-wal', '-shm'):
            Path(f'{path}{left}').unlink(missing_ok=True)


def by_size(estimates: dict, each: dict) -> list:
    """``[(class, key)]``, heavy first: the biggest, the ones around the median and the smallest that see anything,
    ``each[class]`` of them, none twice."""
    ranked = sorted((k for k in estimates if estimates[k]), key=lambda k: (estimates[k], str(k)))
    heavy = ranked[::-1][:each['heavy']]
    rest = [k for k in ranked if k not in set(heavy)]
    small = rest[:each['small']]
    rest = rest[len(small):]
    lo = max(0, len(rest) // 2 - each['typical'] // 2)
    return [('heavy', k) for k in heavy] + [('typical', k) for k in rest[lo:lo + each['typical']]] + [('small', k) for k in small]


def sample_questions(w: gen.World, reverses: int, seed: int, measure) -> dict:
    """The lookups of a cell, by the size of their answers, and the questions with a group as the subject.
    ``measure(users, people, objects, groups)`` sizes what is drawn (``measured_sizes``); of it, five heavy, ten
    typical and five small people, ``reverses`` objects and a heavy, a typical and a small group are asked."""
    ix, r = w.index, random.Random(seed + 11)
    obj, prefix = base.SUBJECT[w.world]
    n_obj = ix.n_pages if w.world == 'confluence' else ix.n_issues
    drawn = set(r.sample(range(n_obj), min(n_obj, 10 * reverses)))
    if w.profile == 'team':                     # both ends are rare: the public project and the helpdesk
        for place in (ix.pub_project, ix.hd_project):
            lo, hi = ix.proj_range[place]
            drawn |= set(r.sample(range(lo, hi), min(hi - lo, reverses)))
    if w.world == 'confluence':
        spine = sorted(ix.p_spine)
        drawn |= set(r.sample(spine, min(len(spine), reverses)))
    if w.world == 'jira' and ix.t_level:        # an issue with a security level is seen by few
        drawn |= set(r.sample(sorted(ix.t_level), min(len(ix.t_level), reverses)))
    third = max(1, reverses // 3)
    seen, seers, listed = measure(w.n_users, r.sample(ix.users, min(len(ix.users), 40)), sorted(drawn), ix.groups)
    people = by_size(seen, dict(heavy=5, typical=10, small=5))
    objects = by_size(seers, dict(heavy=third, typical=max(1, reverses - 2 * third), small=third))

    kind, relation = GROUP_ASKS[w.world, w.profile]
    many = dict(ticket=getattr(ix, 'n_issues', 0), page=getattr(ix, 'n_pages', 0), project=ix.n_projects)[kind]
    chosen = by_size({g: listed[g][0] for g in listed}, dict(heavy=1, typical=1, small=1))
    checks: list = []
    for label, g in chosen:                     # some it has, and some drawn from all
        for name in [*listed[g][1], *(f'{PREFIX[kind]}{i}' for i in r.sample(range(many), min(many, 3)))]:
            checks.append((label, ('member', 'group', g, relation, kind, name)))
    return dict(lookups=[*((c, u) for c, u in people), ('ghost', 'ghost0')],
                reverses=[(c, ('can_view', obj, f'{prefix}{i}')) for c, i in objects],
                groups=dict(type=kind, relation=relation, count=many, checks=checks, lookups=chosen, can_view=chosen[0][1] if chosen else None))


# ---------------------------------------------------------------------------
# The supervisor
# ---------------------------------------------------------------------------

def emit(spec: dict, phase: str, **kw) -> None:
    rec = dict(phase=phase, at=datetime.datetime.now().isoformat(timespec='seconds'), **spec['key'])
    rec.update({'load': base.load1(), **kw})
    out = Path(spec['out'])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('ab+') as fh:
        if fh.seek(0, os.SEEK_END) and (fh.seek(-1, os.SEEK_END), fh.read(1))[1] != b'\n':
            fh.write(b'\n')                     # after a line that was cut short
        fh.write((json.dumps(rec, default=str) + '\n').encode())
    print(f'[{phase}] ' + json.dumps({k: v for k, v in kw.items() if k != 'answers'}, default=str)[:300], flush=True)


def tree_rss_mb(pids: list) -> float:
    return sum(status_mb(p, 'VmRSS') or 0.0 for p in pids)


def forks_of(pid: int) -> list:
    """The children of ``pid`` that are copies of it (same command line), not programs it started."""
    try:
        own = Path(f'/proc/{pid}/cmdline').read_bytes()
        return [int(c) for c in Path(f'/proc/{pid}/task/{pid}/children').read_text().split() if Path(f'/proc/{c}/cmdline').read_bytes() == own]
    except OSError:
        return []


def left_behind(spec: dict, why: str | None, hwm: float | None) -> None:
    """Records the call of the memory stage that never ended, from what it left in ``pending``."""
    pending = Path(spec['pending'])
    if not pending.exists():
        return
    r = json.loads(pending.read_text())
    pending.unlink()
    top = None if r['why_not'] else hwm
    emit(spec, 'mem', **r, peak_mb=top, extra_mb=None if top is None else round(max(0.0, top - r['base_mb']), 1),
         cut=f'the stage did not end it ({why or "it died"})', ms=None, size=None, server=None)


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
        self.template: str | None = None        # PostgreSQL: the database that was copied for this cell
        self.spec = dict(args={k: v for k, v in vars(a).items() if k != 'dsn'}, key=self.key, out=str(base.resolve_out(a.out)), dir=str(self.dir), idle=False,
                         dsn=self.target.dsn, schema=None, path=None, **{n: str(self.dir / f'{n}.json') for n in ('questions', 'known', 'progress', 'found', 'pending', 'job', 'jobs')})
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
        path.write_text(json.dumps({**self.spec, 'stage': stage, 'spawned': time.monotonic(), **more}))
        # TMPDIR: what a build keeps in temporary files goes with the cell's directory.
        env = dict(os.environ, PYTHONPATH=f"{base.ROOT}{os.pathsep}{base.ROOT / 'src'}", PGAPPNAME=self.app, PYTHONHASHSEED='0', TMPDIR=str(self.dir))
        pipes = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE) if stage == 'client' else dict(stdin=subprocess.DEVNULL)
        err = self.dir / f'err-{stage}-{n}.txt'
        with err.open('w') as fh:
            child = popen([sys.executable, '-m', 'benchmarks.full_scale', stage, str(path)], cwd=base.ROOT, env=env, text=True, stderr=fh, **pipes)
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
        why, peak, hwm = None, 0.0, None
        try:
            while child.poll() is None:
                time.sleep(0.2)
                forks = forks_of(child.pid)
                # A forked copy shares what was loaded: the larger of the two is held against the limit, not their sum.
                now = max(tree_rss_mb([p]) for p in (child.pid, *forks))
                peak = max(peak, now)
                why = why or self.breach([], t0 + cap) or (f'memory of the process (limit {self.a.rss_cap_mb:g} MB)' if now > self.a.rss_cap_mb else None)
                hwm = status_mb(forks[0] if forks else child.pid, 'VmHWM') or hwm       # the last look before a kill
                if why and child.poll() is None:
                    child.kill()
        finally:
            if child.poll() is None:            # the supervisor is stopping: nothing of the cell may go on
                child.kill()
                child.wait()
        done = self.verdict(name or stage, child, why, time.monotonic() - t0, peak, cap)
        left_behind(self.spec, why, hwm)
        return done

    def verdict(self, name: str, child, why: str | None, seconds: float, peak: float, cap: float) -> bool:
        if child.returncode == 0 and not why:
            return True
        if child.returncode == 1 and not why:
            self.failed += 1                    # it ran to its end and saw something wrong
            return True
        if child.returncode == 3 and not why:
            self.limits += 1                    # it ran to its end; a forked call did not, and is recorded
            return True
        self.limits += 1
        self.dirty |= name == 'writes'
        last = (child.err.read_text().strip().splitlines() or [''])[-1][:300]
        if not why:
            why = f'killed by signal {-child.returncode}, not by this benchmark (out of memory?)' if child.returncode < 0 else f'an error: {last}'
        self.emit('stopped', stage=name, why=why if why != 'time' else f'time (limit {cap:g} s)', seconds=round(seconds, 1),
                  where=Path(self.spec['progress']).read_text(), rss_peak_mb=round(peak, 1), db_mb=round(self.target.size_mb(self.boot), 1))
        self.end_statements()
        return False

    def end_statements(self) -> None:
        """PostgreSQL: a killed client's statement goes on in the server, with its locks. Ends the cell's backends."""
        if self.a.db == 'pg':
            with self.boot.connect() as c:
                c.execute(text('select pg_terminate_backend(pid) from pg_stat_activity where application_name = :n and pid <> pg_backend_pid()'), dict(n=self.app))

    # -- one seeded database for the three engines ----------------------------- #

    def seeded(self) -> bool:
        """The tuples and the questions of this site, size and database, generated and loaded once under
        ``--seed-cache`` and copied for each cell, so that no cell's writes reach another's. The generator is seeded
        and gives the same bytes every time; the key holds every input of it and the code that runs."""
        a = self.a
        key = seed_key(a)
        cache = Path(a.seed_cache)
        cache.mkdir(parents=True, exist_ok=True)
        meta = cache / f'{key}-{a.db}.json'
        admin = None if a.db == 'sqlite' else self.admin()
        # The meta names the database (or file) it stands for. Every name carries the run that made it: nothing of
        # another run is ever overwritten or dropped.
        saved = json.loads(meta.read_text()).get('database') if meta.exists() else None
        if saved and ((cache / saved).exists() if a.db == 'sqlite' else database_exists(admin, saved)):
            self.emit('seed', **json.loads(meta.read_text())['record'], reused=True)
        else:
            saved = f"{key}-{self.key['run']}.sqlite" if a.db == 'sqlite' else f"tk334_seed_{key}_{self.key['run']}"
            if not self.seed_anew(saved, meta):
                return False
        Path(self.spec['questions']).write_text(json.loads(meta.read_text())['questions'])
        if a.db == 'sqlite':
            shutil.copyfile(cache / saved, self.target.path)
        else:
            self.use(admin, f"tk334_cell_{self.key['run']}", template=saved)
        return True

    def seed_anew(self, saved: str, meta: Path) -> bool:
        """The seed stage into a database of its own, which gets the name ``saved`` only when the stage has ended
        whole; else what it made is removed again."""
        a = self.a
        if a.db == 'sqlite':
            own, target = self.target.path, meta.parent / saved
            self.target.path = Path(f'{target}.partial')
        else:
            admin, building = self.admin(), f'{saved}_partial'
            self.use(admin, building)
        self.boot.dispose()
        self.spec.update(schema=self.target.schema_name, path=str(self.target.path) if self.target.path else None, dsn=self.target.dsn)
        self.boot = self.target.engine()
        ok = False
        try:
            ok = self.run_stage('seed', build_cap(a, 'seed'))
        finally:
            if not ok and sys.exc_info()[0] and not a.keep_db:
                self.drop_partial(saved, meta)
        self.boot.dispose()
        if ok:
            record = next(r for r in reversed(read_records(Path(self.spec['out']))) if r['phase'] == 'seed' and r['run'] == self.key['run'])
            meta.write_text(json.dumps(dict(database=saved, questions=Path(self.spec['questions']).read_text(),
                                            record={k: v for k, v in record.items() if k not in (*self.key, 'phase', 'at')})))
        if a.db == 'sqlite':
            if ok:
                with contextlib.closing(sqlite3.connect(self.target.path)) as c:
                    c.execute('pragma wal_checkpoint(truncate)')
                os.replace(self.target.path, target)
            else:
                for left in ('', '-wal', '-shm'):
                    Path(f'{target}.partial{left}').unlink(missing_ok=True)
            self.target.path = own
        else:
            if ok:
                with self.admin().connect() as c:       # a stage's backends may outlive it by a moment
                    c.execute(text('select pg_terminate_backend(pid, 5000) from pg_stat_activity where datname = :n'), dict(n=f'{saved}_partial'))
                    c.execute(text(f'alter database {saved}_partial rename to {saved}'))
            else:
                with self.admin().connect() as c:
                    c.execute(text(f'drop database if exists {building} with (force)'))
            self.target.dsn, self.template = self.first_dsn, None
        self.spec.update(path=str(self.target.path) if self.target.path else None, dsn=self.target.dsn)
        self.boot = self.target.engine()
        return ok

    def drop_partial(self, saved: str, meta: Path) -> None:
        if self.a.db == 'sqlite':
            for left in ('', '-wal', '-shm'):
                (meta.parent / f'{saved}.partial{left}').unlink(missing_ok=True)
        else:
            self.boot.dispose()
            with self.admin().connect() as c:
                c.execute(text(f'drop database if exists {saved}_partial with (force)'))

    def admin(self):
        return create_engine(self.first_dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool)

    def use(self, admin, database: str, template: str | None = None) -> None:
        """Creates ``database`` (empty with the cell's schema, or a copy of ``template``) and turns the cell to it."""
        url = make_url(self.first_dsn).set(database=database)
        self.template = database        # named before it is made: a stop during the copy must still drop it
        with admin.connect() as c:
            c.execute(text(f'create database {database}' + (f' template {template} strategy file_copy' if template else '')))
        self.target.dsn = url.render_as_string(hide_password=False)
        self.target.schema_name = SEED_SCHEMA
        if not template:
            eng = create_engine(self.target.dsn, isolation_level='AUTOCOMMIT', poolclass=NullPool)
            with eng.connect() as c:
                c.execute(text(f'create schema {SEED_SCHEMA}'))
        self.spec.update(dsn=self.target.dsn, schema=SEED_SCHEMA)

    def clean_up(self) -> None:
        """Drops what this cell made; a saved seed stays for the next cell."""
        if self.a.db == 'pg' and self.a.seed_cache:
            if self.template:
                self.boot.dispose()
                with self.admin().connect() as c:
                    c.execute(text(f'drop database if exists {self.template} with (force)'))
        else:
            self.target.cleanup()
        shutil.rmtree(self.dir, ignore_errors=True)

    def run(self) -> int:
        a = self.a
        self.first_dsn = self.target.dsn
        if a.db == 'pg' and a.seed_cache:       # the cell gets a database of its own, not a schema of the DSN's
            self.target.info = base.live_dialect(create_engine(self.first_dsn, poolclass=NullPool))
            self.target.schema_name = 'public'
        else:
            self.target.begin(f'{a.world}-{a.scale}-{a.backend}')
        self.spec.update(schema=self.target.schema_name, path=str(self.target.path) if self.target.path else None)
        self.boot = self.target.engine()
        stages = [('build', lambda: self.timed('build', build_cap(a, 'build'))), ('disk before', lambda: self.disk('before')), ('open', self.opens),
                  ('reads', lambda: self.timed('reads', a.stage_cap)), ('writes', lambda: self.timed('writes', writes_cap(a, self.spec['questions']))),
                  ('disk after', lambda: self.disk('after')), ('disk vacuumed', lambda: self.disk('vacuumed')), ('throughput', self.throughputs),
                  ('memory', self.memories)]
        if getattr(a, 'no_throughput', False):
            stages = [x for x in stages if x[0] != 'throughput']
        try:
            self.emit('start', rev=git('rev-parse', '--short', 'HEAD') or '?', python=sys.version.split()[0], cpus=os.cpu_count(), memory_mb=round(os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2**20),
                      options=self.spec['args'], knobs=knobs(), sig=run_signature(a), code=code_signature(a), build_cap_s=build_cap(a, 'build'), **self.target.info, tables=SIDES[a.backend].tables(),
                      cell_dir=str(self.dir), keep_db=bool(a.keep_db), **host_facts(self.dir))
            ok = self.readable() and (self.seeded() if a.seed_cache else self.run_stage('seed', build_cap(a, 'seed')))
            for i, (name, stage) in enumerate(stages):
                if not ok:
                    self.emit('not_run', stages=[n for n, _ in stages[i:]], why='the tuples are not in' if i == 0 else 'the store is not built')
                    break
                done = stage()
                ok = done or name != 'build'    # any other stage may fail alone
            self.emit('done', rc=1 if self.failed else 3 if self.limits else 0)
            return 1 if self.failed else 3 if self.limits else 0
        except Interrupted as exc:
            self.emit('interrupted', why=str(exc), kept=bool(a.keep_db))
            with contextlib.suppress(Exception):
                self.end_statements()           # before the drop of the schema, which would wait for their locks
            raise
        finally:
            self.finish()

    def finish(self) -> None:
        """The clean-up of a cell. A stop that arrives during it is not heeded: it would leave what is being removed."""
        with unheeded():
            self.boot.dispose()
            if not self.a.keep_db:
                self.clean_up()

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

    def timed(self, stage: str, cap: float, name: str | None = None, **more) -> bool:
        self.idle()
        return self.run_stage(stage, cap, name, **more)

    def memories(self) -> bool:
        """The memory stage, after all that is timed. When the whole process has to be stopped, it is loaded again
        for the calls after the one that was running."""
        start = 0
        while True:
            job = Path(self.spec['job'])
            job.unlink(missing_ok=True)
            self.idle()
            if self.run_stage('memory', self.a.stage_cap * 30, from_job=start):
                return self.memories_alone() if getattr(self.a, 'memory_alone', False) else True
            if not job.exists():                # it did not get as far as the first call
                return False
            start = int(job.read_text()) + 1

    def memories_alone(self) -> bool:
        """Every call of the memory stage again, each by a process that loads for it and does not fork: what a figure
        from the shared load is held against."""
        ok = True
        for n in range(len(json.loads(Path(self.spec['jobs']).read_text()))):
            self.idle()
            ok &= self.run_stage('memory', self.a.stage_cap, f'memory alone, call {n}', only_job=n)
        return ok

    def disk(self, when: str) -> bool:
        return self.run_stage('disk', self.a.stage_cap, f'disk {when}', when=when)

    def opens(self) -> bool:
        self.idle()
        return all([self.run_stage('open', build_cap(self.a, 'open')) for _ in range(self.a.opens)])

    # -- throughput ----------------------------------------------------------- #

    def throughputs(self) -> bool:
        a = self.a
        if not Path(self.spec['known']).exists():
            self.emit('not_run', stages=['throughput'], why='the reads did not get as far as the known answers')
            return False
        ok = True
        n = a.clients
        # The clients call the plain form (the set engine's is the app's numbers either way): only its slowness counts.
        slow = any(r['phase'] == 'op' and r.get('slow') and unclassed(r['op']) == 'what can X see' and r['run'] == self.key['run']
                   for r in read_records(Path(self.spec['out'])))
        self.kids: dict = {}                    # number -> a loaded client, which serves every window that needs it
        try:
            windows = [(f'{op}, {k} client{"s" * (k > 1)}', [op] * k) for op in ('check', 'lookup') for k in dict.fromkeys((1, n))]
            for what, roles in [*windows, (f'mix, {n} client{"s" * (n > 1)} and a writer', ['mix'] * n + ['write'])]:
                if slow and roles[0] != 'check':        # they would make more calls of the slow lookup
                    self.emit('throughput', what=what, clients=len(roles), not_run=f'a lookup takes over {a.slow_s:g} s, and one call of it is made')
                    continue
                if 'write' in roles and (why := self.writer_idle()):
                    self.emit('throughput', what=what, clients=len(roles), not_run=why)
                    continue
                ok &= self.window(what, roles)
            return ok
        finally:
            self.drop(list(self.kids))

    def writer_idle(self) -> str | None:
        """Why the writer is not to be run: its write never ended in the writes stage, or would change nothing."""
        plans = json.loads(Path(self.spec['questions']).read_text())['writes']
        if why := unfinished_writes(Path(self.spec['out']), self.key['run'], plans).get(plans[0]['kind']):
            return f"the writer's write is not run again: the writes stage {why}"
        eng = self.target.engine()
        try:
            there = [stored_in(eng, raw) == (op == 'add') for op, raw in plans[0]['reps'][0]['ops']]
        finally:
            eng.dispose()
        return "nothing to write: the writer's tuple is already there (or gone), left by an earlier stage" if any(there) else None

    def drop(self, numbers: list) -> None:
        for i in numbers:
            k = self.kids.pop(i)
            with contextlib.suppress(OSError):
                k.stdin.close()
            try:
                k.wait(timeout=30)
            except subprocess.TimeoutExpired:
                k.kill()
                k.wait()
            k.stdout.close()

    def window(self, what: str, roles: list) -> bool:
        a = self.a
        opened = [r for r in read_records(Path(self.spec['out'])) if r['phase'] == 'open' and r['run'] == self.key['run']]
        # The writer is a process of its own, after the clients; the others are loaded once and stay.
        numbers = list(range(len(roles)))
        new = [i for i in numbers if i not in self.kids]
        each = max((r['rss_peak_mb'] for r in opened), default=0.0)
        need = each * len(new)
        room = (base.free_mb() or float('inf')) - a.free_floor_mb
        if need > room or (new and each > a.rss_cap_mb):
            self.limits += 1
            self.emit('throughput', what=what, clients=len(roles), not_run=f'{len(new)} more processes need {need:.0f} MB, {room:.0f} MB are to be had')
            return False
        self.idle()
        Path(self.spec['progress']).write_text(f'opening for {what}')
        t0 = time.monotonic()
        for i in new:
            self.kids[i] = self.spawn('client', i, role=roles[i], client=i)
            self.kids[i].ready = False
        kids = [self.kids[i] for i in numbers]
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
        meter, got = None, []
        try:
            meter = Meter(self.target, self.spec['idle'], [k.pid for k in kids], a.least)
            for k in kids:                      # nobody starts before the last one is open
                if not k.ready:
                    line = k.stdout.readline()
                    if not line.startswith('ready '):
                        k.wait()
                        return self.verdict(f'client of "{what}"', k, box['why'], time.monotonic() - t0, box['peak'], a.stage_cap)
                    k.ready, k.pids = True, set(json.loads(line[6:])['pids'])
                meter.mine |= k.pids
            Path(self.spec['progress']).write_text(what)
            start = time.monotonic() + a.warm_up
            end = start + a.window
            for k, role in zip(kids, roles, strict=True):
                k.stdin.write(f'{start} {end} {role}\n')
                k.stdin.flush()
            time.sleep(max(0.0, start - time.monotonic()))
            mark, wal = meter.now(), meter.wal()
            time.sleep(max(0.0, end - time.monotonic()))
            ends = meter.stop(mark)
            wal = None if wal is None else meter.wal() - wal
            for k in kids:
                line = k.stdout.readline()
                if not line:
                    k.wait()
                    return self.verdict(f'client of "{what}"', k, box['why'], time.monotonic() - t0, box['peak'], a.stage_cap)
                got.append(json.loads(line))
                meter.mine |= set(got[-1]['pids'])      # one that lost its connection had more than at "ready"
            spent = meter.since(mark, ends)
        finally:
            over.set()
            watcher.join()
            if meter:
                meter.close()
            if box['why'] or sys.exc_info()[0] or any(k.poll() is not None or not k.ready for k in kids) or len(got) < len(kids):
                for k in kids:                  # something went wrong: the next window loads anew
                    if k.poll() is None:
                        k.kill()
                self.drop(numbers)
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


#: The schema of a seeded PostgreSQL database and of its copies.
SEED_SCHEMA = 'tk334'


def seed_key(a) -> str:
    """Everything the seeded database and the questions depend on: the world's inputs, the counts of the questions, and
    the code of the generator, the questions and the tables."""
    inputs = [a.world, a.scale, a.profile, a.group_depth, a.users, a.seed, a.checks, a.reverses, a.write_reps, a.wide_reps]
    if a.world == 'confluence':
        inputs += [a.restricted_share, a.overlap]
    if a.profile == 'team':
        inputs += [getattr(a, 'issue_mult', 1.0)]
    code = [Path(gen.__file__), Path(__file__), Path(base.__file__), *sorted((base.ROOT / 'src' / 'zanzibar').rglob('*models*.py'))]
    text_of = gen.schema_text(a.world)
    return hashlib.sha256(repr((inputs, text_of, [hashlib.sha256(f.read_bytes()).hexdigest() for f in code])).encode()).hexdigest()[:16]


def database_exists(admin, name: str) -> bool:
    with admin.connect() as c:
        return c.execute(text('select count(*) from pg_database where datname = :n'), dict(n=name)).scalar_one() > 0


#: Options that change no figure: where things are put, not what is done.
NOT_IN_SIGNATURE = ('out', 'dbdir', 'dsn', 'seed_cache', 'keep_db', 'tag', 'again', 'mode')


def code_signature(a) -> str:
    """The code of the benchmark and of the library, and the interpreter."""
    files = [Path(x.__file__) for x in (gen, base, server_cpu, server_mem)] + [Path(__file__), *sorted((base.ROOT / 'src' / 'zanzibar').rglob('*.py'))]
    return digest(sys.version, [hashlib.sha256(f.read_bytes()).hexdigest() for f in files])


def knobs() -> dict:
    """The library's settings from the environment: they change the figures as an option does."""
    return {k: os.environ[k] for k in ('ZANZIBAR_MAX_CLOSURE_FANOUT', 'ZANZIBAR_PARANOIA') if k in os.environ}


def run_signature(a) -> str:
    """Everything the figures of a cell depend on: its code, and every option that shapes it."""
    return digest(code_signature(a), gen.schema_text(getattr(a, 'world', 'jira')), sorted((k, v) for k, v in vars(a).items() if k not in NOT_IN_SIGNATURE), *([knobs()] if knobs() else []))


def already(a) -> str | None:
    """Why this cell need not run, or None. Its last run with the same code and options finished: it ended without a
    failed check, and whatever was stopped was stopped by a time limit, after the tuples were in. And the graph index, once not built at this size
    on this database with this code, is not tried on the other sites."""
    runs: dict = {}
    for r in read_records(base.resolve_out(a.out)):
        runs.setdefault(r['run'], []).append(r)
    heads = [(recs, next((r for r in recs if r['phase'] == 'start'), {})) for recs in runs.values()]
    sig = run_signature(a)
    same = [recs for recs, start in heads if start.get('sig') == sig]
    if same:
        recs = same[-1]
        rc = next((r['rc'] for r in recs if r['phase'] == 'done'), None)
        limited = all(r['why'].startswith('time (limit') and r['stage'] != 'seed' for r in recs if r['phase'] == 'stopped')
        if rc == 0 or (rc == 3 and limited and any(r['phase'] == 'stopped' for r in recs)):
            return f"already finished with this code and these options: run {recs[0]['run']}, exit {rc}"
    if a.backend == 'graph':
        code = code_signature(a)
        for recs, start in heads:
            if (start and (start['engine'], start['db'], start['scale'], start.get('code')) == ('graph', a.db, a.scale, code) and not_built(recs)
                    and start['build_cap_s'] >= build_cap(a, 'build')):                # a longer limit is another try
                return once_text(f"{start['site']}, run {recs[0]['run']}")
    return None


def leftovers(a) -> list:
    """What earlier runs left behind, with sizes. Nothing here is deleted: it is for the owner of the disk to decide."""
    out: list = []
    size = lambda p: sum(f.stat().st_size for f in ([p] if p.is_file() else p.rglob('*')) if f.is_file()) / 2**20  # noqa: E731
    kept: set = set()
    if a.seed_cache and Path(a.seed_cache).is_dir():
        for meta in Path(a.seed_cache).glob('*.json'):
            with contextlib.suppress(OSError, ValueError, KeyError):
                kept.add(json.loads(meta.read_text())['database'])
        out += [f'file {p} ({size(p):.0f} MB)' for p in sorted(Path(a.seed_cache).glob('*.sqlite*')) if p.name not in kept]
    if Path(a.dbdir).is_dir():                  # under the lock: no cell of this machine is using one
        out += [f'directory {p} ({size(p):.0f} MB)' for p in sorted(Path(a.dbdir).glob('full-*'))]
    if a.db == 'pg':
        try:
            with create_engine(a.dsn or os.environ['ZANZIBAR_TEST_DSN'], poolclass=NullPool).connect() as c:
                got = c.execute(text("select datname, pg_database_size(datname) from pg_database where datname like 'tk334\\_%' order by 1")).all()
            out += [f'database {n} ({b / 2**20:.0f} MB)' for n, b in got if n not in kept]
        except Exception as exc:
            out.append(f'(the databases of the server could not be listed: {type(exc).__name__})')
    return out


def run_cell(a) -> int:
    """One cell. Two at once would measure each other, so the second is refused."""
    with LOCK.open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(f'another cell is running on this machine ({LOCK} is held): cells never run two at once') from None
        for x in leftovers(a):
            print(f'[leftover, not deleted] {x}', flush=True)
        if not a.again and (why := already(a)):
            print(f'[not run] {why}; --again runs it anyway', flush=True)
            return 0
        with stoppable():
            try:
                return Cell(a).run()
            except Interrupted as exc:
                print(f'[interrupted] {exc}; ' + ('the database is kept' if a.keep_db else 'the database of the cell is removed'), flush=True)
                return 130


@contextlib.contextmanager
def stoppable():
    """SIGTERM and SIGHUP raise ``Interrupted`` once, so that a cell that is stopped cleans up as one that ends.
    A second one, while it cleans up, is not heeded."""
    def stop(signum, _frame):
        for s in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(s, signal.SIG_IGN)
        raise Interrupted(f'stopped by {signal.Signals(signum).name}')
    old = {s: signal.signal(s, stop) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for s, was in old.items():
            signal.signal(s, was)


@contextlib.contextmanager
def unheeded():
    """SIGTERM and SIGHUP are ignored meanwhile."""
    old = {s: signal.signal(s, signal.SIG_IGN) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for s, was in old.items():
            signal.signal(s, was)


def host_facts(where: Path) -> dict:
    """The machine and the code a cell ran on."""
    cpu = next((x.split(':', 1)[1].strip() for x in Path('/proc/cpuinfo').read_text().splitlines() if x.startswith('model name')), None)
    cpu = cpu or platform.processor()          # only then: it starts a process of its own, outside ``popen``
    return dict(host=platform.node(), kernel=platform.release(), cpu=cpu, load_at_start=base.load1(), free_memory_mb=base.free_mb(),
                free_disk_mb=round(shutil.disk_usage(where).free / 2**20), commit=git('rev-parse', 'HEAD') or '?',
                uncommitted=bool(git('status', '--porcelain', '--untracked-files=no')))


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------

#: ``(path, line)`` of the broken lines that have been said: the file is read many times over.
_SAID_BROKEN: set = set()


def read_records(path: Path) -> list:
    """A line cut short (a kill or a full disk during the write) is left out: its run has no ``done`` or is asked again."""
    out: list = []
    for x in path.read_text().splitlines() if path.exists() else []:
        try:
            out.append(json.loads(x))
        except ValueError:
            if (str(path), x) not in _SAID_BROKEN:
                _SAID_BROKEN.add((str(path), x))
                print(f'[a broken line of {path} is left out] {x[:80]}', file=sys.stderr)
    return out


def num(x) -> str:
    if x is None:
        return '-'
    if isinstance(x, int) or float(x).is_integer():
        return f'{int(x):,}'
    return f'{x:,.0f}' if abs(x) >= 100 else f'{x:.3g}'


def unclassed(name: str) -> str:
    """The op without the class of answer size at its end."""
    for c in CLASSES:
        name = name.removesuffix(f', {c}')
    return name


def base_op(name: str) -> str:
    """The operation a record is of, whichever form, class or answer it holds: the key under which answers differ."""
    return unclassed(name).replace(', allowed', '').replace(', refused', '').replace(', own ids', '').replace(', caught up first', '').replace('delete: ', 'insert: ')


#: The graph index first: the set and roaring engines share one evaluator for lookups (TK-358), so it is the other witness.
REFERENCE_ORDER = ('graph', 'set', 'bitmap')


def compare(cells: dict) -> tuple[dict, list]:
    """``{column: {op: why}}`` for every operation whose answers are not the reference's, the first column of
    ``REFERENCE_ORDER`` that has the question. And lines that say how much was compared, and what was refused."""
    order = sorted(cells, key=lambda c: (REFERENCE_ORDER.index(c[0]), DATABASES.index(c[1])))
    bad: dict = {}
    lines: list = []
    # The ops in the app's own numbers carry the names; the bare ones only their size.
    alike = {'what can X see, own ids': 'what can X see', 'who can see Y, own ids': 'who can see Y'}
    truth: dict = {}
    seen: dict = {}
    against: dict = {}      # {(op, question): {column: the reference's column it differs from}}
    for col in order:
        for r in cells[col]:
            if r['phase'] != 'op' or (unclassed(r['op']) in alike.values() and col[0] != 'set'):
                continue
            plain = unclassed(r['op'])
            op = alike.get(plain, plain).replace(', allowed', '').replace(', refused', '').replace(', caught up first', '')
            if op.startswith('delete: '):
                continue                        # the same probes as its insert
            for q, answer in r['answers'].items():
                was = truth.setdefault(op, {}).setdefault(q, (col, answer))
                n = seen.setdefault((op, col), [0, 0])
                if was[0] != col:
                    n[0] += 1
                    n[1] += was[1] != answer
                    if was[1] != answer:
                        against.setdefault((op, q), {})[col] = was[0]
    # Two engines that both differ from the reference, alike or not: any of the three may be the wrong one, so all are
    # marked and none loses its figures. A column that also differs alone stays WRONG.
    disputed: dict = {}             # {(op, column): the questions}
    for (op, q), cols in against.items():
        if len({c[0] for c in cols}) > 1:
            for col in (*cols, *cols.values()):
                disputed.setdefault((op, col), set()).add(q)
    for (op, col), (n, wrong) in seen.items():
        alone = sum(col in cols and q not in disputed.get((op, col), ()) for (o, q), cols in against.items() if o == op)
        if wrong and alone:
            bad.setdefault(col, {})[op] = f'WRONG: {wrong} of {n} answers differ'
    for (op, col), questions in disputed.items():
        bad.setdefault(col, {}).setdefault(op, f'DISPUTED: two engines differ from the third on {len(questions)} answers')
    for op in truth:
        each = [f"{LABEL[c[0]]} {c[1]} {seen[op, c][0]}" for c in order if (op, c) in seen and seen[op, c][0]]
        lines.append(f"{op}: {len(truth[op])} answers; compared with the first column that has them: {', '.join(each) or 'nobody else has any'}")
    for col in order:
        no = {(r['op'], q) for r in cells[col] if r['phase'] == 'op' for q in r.get('refusals') or {}}
        if no:
            lines.append(f"REFUSED, so not compared, by the {LABEL[col[0]]} {col[1]}: " + ', '.join(f'{op} {q}' for op, q in sorted(no)))
    return bad, lines


def not_built(recs: list) -> bool:
    """The build of this run was stopped by its time limit: the store would not be built on another try either."""
    return any(r['phase'] == 'stopped' and r['stage'] == 'build' and r['why'].startswith('time (limit') for r in recs)


def once_text(where: str) -> str:
    return f'not run: the graph index on its present storage is recorded once as not built ({where})'


def shown(why: str | None, figure: str) -> str:
    """A table cell: a wrong answer has no figure; a disputed one keeps it, and is marked."""
    if why is None:
        return figure
    return f'DISPUTED: {figure}' if why.startswith('DISPUTED') else why


def one_table(cells: dict, once: dict | None = None) -> list:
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
        said = [f"max {num(r['max_ms'])}"] * few + [f"n={r['count']}"] * (few or bool(r.get('repeats_stopped')) or bool(r.get('slow')))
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
        if of('interrupted'):
            state = f"INTERRUPTED: {of('interrupted')[0]['why']}"
        elif stops:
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
                + (f", {built['how'].split(', ')[1]}" if ', ' in built['how'] else '') + (f", pairs as {built['form']}" if built.get('form') else '')
                + (f" (cap {num(built['cap_s'])} s)" if built.get('cap_s') else '')))
            put('build: memory, peak MB', col, num(built['rss_peak_mb']))
        if opens := of('open'):                     # the open stage's, and each other stage's own load
            r = sorted(opens, key=lambda r: r['open_s'])[len(opens) // 2]
            own = next((x for x in opens if x.get('first_check_s') is not None), None)
            put('open in a new process', col, mark(r, f"{num(r['open_s'])} s (median of {len(opens)})" + (
                f" + first check {num(own['first_check_s'] * 1e3)} ms" if own else '') + f" (python and imports {num(r['start_s'])} s)"))
            put('open: memory settled / peak MB', col, f"{num((own or r)['rss_settled_mb'])} / {num((own or r)['rss_peak_mb'])}")
        for when, row in (('before', 'disk before the writes, MB'), ('after', 'disk after them, not vacuumed'), ('vacuumed', 'disk after vacuum')):
            for r in of('disk', when=when):
                own = r['by_owner']['engine']
                put(row, col, f"tables {num(r['tables_mb'])} + indexes {num(r['indexes_mb'])} (the engine's own {num(own['tables_mb'])} + {num(own['indexes_mb'])})"
                    + (f"; NOT IN THE ENGINE'S LIST: {', '.join(r['unlisted'])}" if r['unlisted'] else ''))
        for r in of('warm'):
            put('first lookup after opening (builds the view by object)', col, mark(r, f"{num(r['ms'])} ms, size {num(r['size'])}; {mb_text(r)} MB"))
        for r in of('op'):
            name = r['op']
            key = base_op(name)
            why = bad.get(col, {}).get(key)
            if why and not why.startswith('DISPUTED'):
                put(name, col, why)
                continue
            if not r['count']:
                put(name, col, shown(why, refusal_text(r) if r.get('refusals') else f"no figure: {r['stopped']}"))
                continue
            size = '' if r.get('size_p50') is None or name.startswith('check') else f"; {'pairs' if r.get('size_is') else 'size'} {num(r['size_p50'])} (max {num(r['size_max'])})"
            if r.get('naming_p50_ms'):
                size += f"; of it {num(r['naming_p50_ms'])} ms the benchmark's naming"
            if empty_group(r):
                size += f'; {EMPTY}'
            many = f"; {r['tuples']} tuple{'s' * (r['tuples'] > 1)} a time" if r.get('tuples') else ''
            put(name, col, shown(why, mark(r, f"{times(r)}{many}{first(r)}; st {num(r['statements_p50'])}; mean {num(r['mean_ms'])}, cpu {num(r['client_cpu_ms'])} + {num(r['server_cpu_ms'])}"
                                + ended(r.get('ended_cpu_ms'), r['client_cpu_ms'] + (r['server_cpu_ms'] or 0)) + size
                                + (f"; WAL {num(r['wal_bytes'] / 1024)} KB" if r.get('wal_bytes') is not None else '')
                                + (f"; stopped {r['stopped']}" if r['stopped'] else '')
                                + (f"; repeats stopped {r['repeats_stopped']}" if r.get('repeats_stopped') else '')
                                + (f"; {refusal_text(r)}" if r.get('refusals') else ''))))
        calls: dict = {}
        for r in of('mem'):
            calls.setdefault((bool(r.get('alone')), r['op']), []).append(r)
        for (alone, name), got in calls.items():
            key = name.replace('delete: ', 'insert: ')
            row = f"memory of one call{', loaded alone' * alone}: {name}"
            put(row, col, shown(bad.get(col, {}).get(key), '; '.join(memory_text(r) for r in sorted(got, key=lambda r: -(r['extra_mb'] or 0)))))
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
    for name in [x for x in names if ', own ids' in x]:
        names.remove(name)
        bare = name.replace(', own ids', '')
        names.insert(names.index(bare) + 1, name) if bare in names else names.append(name)
    for row in names:
        got = rows[row]

        def cell(c, row=row, got=got) -> str:
            if c in got:
                return got[c]
            if c not in cells and c[0] == 'graph' and c[1] in (once or {}):
                return once_text(once[c[1]])
            if c not in cells:
                return 'NO RECORD: this cell was not run' if row == 'state' else 'not run'
            if 'caught up first' in row and c[0] != 'set':
                return 'does not apply: every read is current'
            if ', own ids' in row and c[0] == 'set':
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


#: A group row that says nothing about a lookup with something in it.
EMPTY = 'ALL ANSWERS EMPTY'


def empty_group(r: dict) -> bool:
    return ', group' in r['op'] and r.get('size_max') == 0


def fanout_text(cells: list) -> str:
    """What the runs did with the graph index's cap on the pairs one write may add."""
    off = [c.get('knobs', {}).get('ZANZIBAR_MAX_CLOSURE_FANOUT') == '0' for c in cells]
    if not any(off):
        return ''
    some = '' if all(off) else ' IN SOME CELLS ONLY'
    return (f'**The cap on the closure fan-out was OFF{some}** (`ZANZIBAR_MAX_CLOSURE_FANOUT=0`). With the library\'s default of '
            '100,000 pairs the graph index REFUSES a wide add such as `a big group gets a project` (`ClosureFanoutExceeded`): '
            'its figure here is what the write costs when it is allowed, not what a default installation does.')


def cache_text(cells: list) -> str:
    """Says which page cache the runs had, when it was not SQLite's own."""
    sizes = [c.get('options', {}).get('sqlite_cache_mb') for c in cells]
    if all(x is None for x in sizes):
        return ''
    said = ', '.join(sorted({"SQLite's own" if x is None else f'{x} MB' for x in sizes}))
    return f'**The SQLite page cache was set** (`--sqlite-cache-mb`; per cell: {said}): these figures are not those of the default cache.'


def refusal_text(r: dict) -> str:
    said = sorted({x.split(':')[0] for x in r['refusals'].values()})
    return f"refused by the engine ({', '.join(said)}): {len(r['refusals'])} of {r['asked']}"


def mb_text(r: dict) -> str:
    """``base + extra`` MB of one call of the client; "at least" for a call that did not end."""
    if r['why_not']:
        return f"not measured: {r['why_not']}"
    if r['extra_mb'] is None:
        return f"not measured: {r['cut']}"
    return f"{num(r['base_mb'])} + {'at least ' if r['cut'] else ''}{num(r['extra_mb'])}"


def server_text(s: dict | None) -> str:
    """The server's private memory, always sampled, so always a lower bound."""
    if s is None:
        return ''
    if s.get('why_not'):
        return f"; server not measured: {s['why_not']}"
    return f"; server {num(s['base_mb'])} + {num(s['extra_mb'])} sampled (shared buffers touched +{num(s['shared_extra_mb'])})"


def memory_text(r: dict) -> str:
    said = [r['call']]
    if r.get('tuples'):
        said.append(f"{r['tuples']} tuple{'s' * (r['tuples'] > 1)}")
    if r['size'] is not None:
        said.append(('allowed' if r['size'] else 'refused') if r['op'].startswith('check') else f"size {num(r['size'])}")
    if r.get('timed') and r['ms'] is not None:      # a forked copy's time is not a figure
        said.append(f"{'' if r['clean'] else '~'}{num(r['ms'])} ms")
    if r.get('from_timed_call'):
        said.append('taken from the timed call')
    if r['cut'] and not r['why_not']:
        said.append(r['cut'])
    return f"{mb_text(r)} MB ({', '.join(said)}){server_text(r['server'])}"


#: The write kinds of one tuple: the cheap one and the expensive one (``write_plan``).
ONE_TUPLE = {False: 'one person joins a small group', True: 'a big group gets a '}


def summary_table(cells: dict, db: str, once: dict | None = None) -> list:
    """One site, size and database: what a person asks and the writes of one tuple; p50, p95 and the peak memory
    of one call for each engine. Reads in the app's own numbers, which all engines give."""
    bad, _ = compare(cells)
    mine = {e: cells[e, db] for e in ENGINES if (e, db) in cells}
    kinds = {r['op'].removeprefix('insert: '): r['tuples'] for recs in cells.values() for r in recs if r['phase'] == 'op' and r['op'].startswith('insert: ')}
    kinds.update({r['kind']: r['tuples'] for recs in cells.values() for r in recs if r['phase'] == 'mem' and r.get('kind')})
    one = {wide: next((k for k in kinds if k.startswith(start)), None) for wide, start in ONE_TUPLE.items()}
    new = next((k for k in kinds if k.startswith('one new ')), None)

    def ops_of(e: str, op: str) -> str:
        """The record that holds the comparable form of a read."""
        plain = unclassed(op)
        return f'{plain}, own ids{op[len(plain):]}' if e != 'set' and plain in ('who can see Y', 'what can X see') else op

    def timed(e: str, op: str) -> tuple:
        r = next((r for r in mine[e] if r['phase'] == 'op' and r['op'] == ops_of(e, op)), None)
        if r is None:
            lost = next((x for x in mine[e] if x['phase'] == 'stopped' and x['stage'] in ('seed', 'build')), None)
            return (f"not built: {lost['stage']} stopped by {lost['why']}" if lost else 'no figure',) * 2
        if not r['count']:
            return (refusal_text(r) if r.get('refusals') else f"no figure: {r['stopped']}",) * 2
        sampled = op != unclassed(op)
        flags = [EMPTY] * empty_group(r) + ([f"names {num(r['naming_p50_ms'])} ms"] if r.get('naming_p50_ms') else []) + [f"size {num(r['size_p50'])}", f"n={r['count']}"] * sampled + [f"slow: n={r['count']}"] * (bool(r.get('slow')) and not sampled) + ['slow'] * (bool(r.get('slow')) and sampled) \
            + ([refusal_text(r)] if r.get('refusals') else []) + ['FIRST PASS ONLY'] * (r['which'] == 'first pass' and bool(r.get('first_max_ms'))) + ['repeats cut'] * bool(r.get('repeats_stopped')) \
            + ['stopped early'] * (op.startswith(('insert', 'delete')) and bool(r['stopped']))
        tail = f" ({', '.join(flags)})" if flags else ''
        tilde = '' if r.get('clean') else '~'
        p95 = f"{tilde}{num(r['p95_ms'])}" if r['p95_ms'] is not None else f"- ({tilde}max {num(r['max_ms'])}, n={r['count']})"
        return f"{tilde}{num(r['p50_ms'])}{tail}", p95 + tail

    def held(e: str, op: str, allowed=None, size: str | None = None) -> str:
        """The largest of the forked calls of ``op``, and which it was; a call that left no figure is said."""
        got = [r for r in mine[e] if r['phase'] == 'mem' and r['op'] == op and not r['first'] and not r.get('alone') and (allowed is None or r.get('answer') == allowed)
               and (size is None or r['call'].startswith(f'{size}: '))]
        if not got:
            stop = next((r for r in mine[e] if r['phase'] == 'stopped' and r['stage'].startswith(f'memory, {op}')), None)
            return f"not measured: {stop['why']}" if stop else 'no record'
        r = max(got, key=lambda r: (r['extra_mb'] is not None, r['extra_mb'] or 0))
        lost = [f"{x['call']} {x['cut']}" for x in got if x['cut'] and not x['why_not'] and (x is not r)]
        which = [r['call']] + [f"size {num(r['size'])}"] * (size is not None and r['size'] is not None) + [r['cut']] * bool(r['cut'] and not r['why_not']) \
            + ['taken from the timed call'] * bool(r.get('from_timed_call'))      # not a fresh fork's figure (TK-334)
        return f"{mb_text(r)} ({', '.join(which)})" + (f" ({'; '.join(lost)})" if lost else '') + server_text(r['server'])

    def first_call(e: str, op: str) -> tuple:
        """The first write of the timed writes stage: its time and its memory are of one call."""
        r = next((r for r in mine[e] if r['phase'] == 'mem' and r['op'] == op and r['first']), None)
        if r is None:
            return 'no figure', '- (n=1)', 'no record'
        said = f"{'' if r['clean'] else '~'}{num(r['ms'])}" + (f" ({r['cut']})" if r['cut'] else '')
        return said, '- (n=1)', mb_text(r)

    def warm(e: str) -> tuple:
        r = next((r for r in mine[e] if r['phase'] == 'warm'), None)
        if r is None:
            return '-', '-', '-'
        return f"{'' if r['clean'] else '~'}{num(r['ms'])}", '- (n=1)', mb_text(r)

    def many(e: str) -> tuple:
        r = next((r for r in mine[e] if r['phase'] == 'memory'), None)
        if r is None:
            return '-', '-', 'no record'
        if r.get('reads_why_not') or r.get('reads_peak_mb') is None:
            return '-', '-', f"not measured: {r.get('reads_why_not')}"
        asked = f"; lookups among them: {num(r['reads_who'])} who can see Y, {num(r['reads_see'])} what can X see" if 'reads_see' in r else ''
        return '-', '-', f"{num(r['rss_opened_mb'])} + {num(max(0.0, round(r['reads_peak_mb'] - r['rss_opened_mb'], 1)))} ({num(r['reads_calls'])} reads{asked})"

    rows: list = [(f'check ({word})', f'check, {word}', lambda e, op, yes=yes: (*timed(e, op), held(e, 'check', yes)))
                  for word, yes in (('allowed', 1), ('refused', 0))]
    asked = {r['op'] for recs in cells.values() for r in recs if r['phase'] == 'op'}
    for op, what in (('what can X see', 'a person, bitmap: lookup_bitmap'), ('what can X see, names', 'a person, names: lookup'),
                     ('what can X see, names of the bitmap', 'a person, names: lookup_bitmap'),
                     ('who can see Y', 'a page or task')):
        sizes = [c for c in CLASSES if {f'{op}, {c}', f'{op}, own ids, {c}'} & asked]
        rows += [(f'{op}, {c} answer ({what})', f'{op}, {c}', lambda e, x, op=op, c=c: (*timed(e, x), held(e, op, size=c))) for c in sizes] \
            or [(f'{op} ({what})', op, lambda e, x: (*timed(e, x), held(e, x)))]
    for op, label, call in (('check, group', 'check, a group', ''), ('what can X see, group', 'what can X see, a group', ', bitmap: lookup_bitmap'),
                            ('what can X see, group, names', 'what can X see, a group', ', names: lookup'),
                            ('what can X see, group, names of the bitmap', 'what can X see, a group', ', names: lookup_bitmap')):
        rows += [(f'{label}, {c} group{call}', f'{op}, {c}', lambda e, x, op=op, c=c: (*timed(e, x), held(e, op, size=None if op.startswith('check') else c)))
                 for c in CLASSES if f'{op}, {c}' in asked]
    if (op := 'what can X see, group, can_view') in asked:
        rows.append(('what can X see, a group, can_view (always empty on this site)', op, lambda e, x: (*timed(e, x), held(e, x))))
    for word, half in (('add', 'insert'), ('remove', 'delete')):
        for wide, cost in ((False, 'cheap'), (True, 'expensive')):
            if k := one[wide]:
                rows.append((f'{word} ONE tuple, {cost}: {k}', f'{half}: {k}', lambda e, op: (*timed(e, op), held(e, op))))
            else:
                rows.append((f'{word} ONE tuple, {cost}', None, None))
    if new:
        rows.append((f'first write after opening: {new} ({kinds[new]} tuples)', f'insert: {new}', first_call))
    rows.append(('peak of the process over many reads', 'many reads', lambda e, op: many(e)))
    if any(r['phase'] == 'warm' for recs in cells.values() for r in recs):
        rows.append(('first lookup after opening (set engine: builds the view)', 'first lookup', lambda e, op: warm(e)))

    head = ['operation'] + [f'{LABEL[e]}: {x}' for e in ENGINES for x in ('p50 ms', 'p95 ms', 'peak MB, base + extra')]
    out = ['| ' + ' | '.join(head) + ' |', '|---' * len(head) + '|']
    for label, op, cell in rows:
        got = [label]
        for e in ENGINES:
            wrong = op and bad.get((e, db), {}).get(base_op(op))
            if op is None:
                got += ['not in this world'] * 3
            elif e not in mine:
                got += [once_text(once[db]) if e == 'graph' and db in (once or {}) else 'not run'] * 3
            elif wrong:
                got += [shown(wrong, x) for x in cell(e, op)] if wrong.startswith('DISPUTED') else [wrong] * 3
            else:
                got += cell(e, op)
        out.append('| ' + ' | '.join(x.replace('|', '/') for x in got) + ' |')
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
SAMPLE_LEGEND = ('**What is asked** (TK-363). Lookups are sampled by the size their answer should have, `heavy`, `typical` and `small`, ranked from the '
                 'answers of a roaring view of the same tuples; `size` is what the engine answered, and is to be read beside the class: `small` is the smallest '
                 'that sees anything, which in open Jira is still most of the site. `names` / `the benchmark\'s naming`: the part of a lookup\'s time spent in '
                 'this benchmark\'s own mapping of names to the app\'s numbers, the same code for every engine. A `group` question has a group as its subject, '
                 'on a relation groups do have answers on (Jira `ticket level_member`, team `project role_developers`, Confluence `page view_listed`), and once '
                 'on `can_view`, which is empty for every group here. A `group` row marked ALL ANSWERS EMPTY measures the cost of finding nothing. An engine that refuses one is '
                 'recorded as refusing it, and the refusal is not compared. A lookup over `--slow-s` is made once for its class, `n=` says how many '
                 'calls a figure is of. "What can X see" is timed by two public calls, three ways. `bitmap`: `lookup_bitmap` (`Store`, `BitmapStore`, `SetEngine`). '
                 '`names`: `Store.lookup` / `BitmapStore.lookup` with `object_type` and `relation`, then `result_keys` and `excluded_keys`; '
                 '`SetEngine.lookup` takes no filter, so it looks up and names everything and the benchmark keeps the one type and relation. '
                 '`names of the bitmap`: `lookup_bitmap` with a `BitmapIds` that numbers the names as they come, read back as names, the same call for all three. '
                 'The throughput lookups are the bitmap call. The answers of the set and roaring engines are held against the graph index\'s where it has them: those two '
                 'share one evaluator, so their agreeing alone is no independent witness. The set engine\'s first lookup after opening builds its view '
                 'by object; it is a row of its own and no other lookup pays it. The team site\'s checks also have answers fixed by construction.')
MEMORY_LEGEND = ('**Peak memory** is in MB as `base + extra`: what the client process held just before, and how far above that its peak went (VmHWM, '
                 'reset before). **Of one call**: after everything timed, the store is loaded once and a fork of that process makes each call and ends. '
                 'Garbage is collected and the free memory of the allocator handed back before the call. The set engine\'s lookups leave cyclic garbage '
                 'that a running process keeps until Python collects it, so a process that serves many reads holds more than one call shows: the summary row '
                 '"peak of the process over many reads" is that, of the reads stage, with no collection of ours between the calls but before the calls '
                 'whose memory it takes (below). **The set engine\'s figure of that row keeps growing with the number of lookups** (printed beside it) until '
                 'Python\'s own collector keeps up: a process that serves more lookups than the stage made holds more. Memory that Python keeps '
                 'in part-used blocks is in `base` and is used again without showing, so `extra` can be low. The fork first maps the code and file pages '
                 'the loading process had; what a call maps beyond them is in its `extra` (a few tenths of a MB). Pages the fork writes to are '
                 'copied, which takes physical memory and is not growth of its resident size: it is not counted. Reads: each call is the first of its question '
                 'in its fork (what the engine builds at first use is in `extra`); the same questions for every engine (a heavy, a typical and a small person; two '
                 'kinds of object; two kinds of check of each answer). Writes: forked after one write has warmed the loading process, so they are not first '
                 'writes; the delete\'s fork catches up on the insert as part of its call. **First write after opening**: the first write of the timed '
                 'writes stage, a newly loaded process, not a fork, with nothing collected before it; its time and memory are of that one call. **A wide write whose '
                 'timed call took over `--wide-again-s`** is not made again: its figure is `taken from the timed call`, of the process that made the writes before it. `server`: '
                 'private memory (RssAnon) of our PostgreSQL backend and its parallel workers, SAMPLED every 5 ms (every 50 ms during a timed call, '
                 'which sampling more often slowed by 13 to 19%): at each look those alive are added up and '
                 'the largest sum is kept, so a peak between two looks is missed. The fork\'s connection is new, so what the server builds at first use is '
                 'in it. Shared buffers touched: by the one process that touched most. Summary: p50 and p95 are of the timed stages (the warm repeats of '
                 'reads; every repetition of a write), the reads in the app\'s own numbers. The set engine\'s check does not see other processes\' writes '
                 'until it catches up. **A slow action** (a call over `--slow-s`): a lookup is not asked again after its first slow call. The heavy person '
                 'or the first object comes first, so `n=1` when that call was slow: its p50 is that one call\'s time, says nothing of spread or of other '
                 'people, and includes whatever the process builds at its first such call. `n=2` when the first was under the limit and the second over '
                 'it: p50 is then the lower of the two. A check, and a write, are asked twice at most. When only a REPEAT turns slow, the repeats stop and '
                 'the figures are those of the first pass (`FIRST PASS ONLY`). **Memory of a slow lookup** is taken '
                 'from that timed call itself (`in its timed call`; garbage collected and the peak reset just before, outside the time), and the memory stage '
                 'does not call it again. It is a process that has already opened, checked and expanded, and for the roaring engine and the graph index has '
                 'made the plain lookups of the same people too (the timed call in the app\'s numbers comes after them): what all that built is in `base`, '
                 'not in `extra`, so `extra` can be lower than a fresh fork\'s (at f=0.02, 6.7 MB where a fork showed 8.2), and the server\'s connection is not new. No other engine is measured on it: the memory stage '
                 'measures the fast ones, in forks. **The graph index\'s build is stopped after `--build-cap` seconds (600 unless given)**: "not built" then '
                 'means not built within that time, and nothing about what it would have cost.')


def title_of(site: int, scale: float, share: float, profile: str = 'open') -> str:
    return f'{SITES[site].capitalize()}' + (' (team)' if profile == 'team' else '') + (f', {share:.0%} restricted' if share else '') + f', f={scale:g}'


def report(path: Path) -> str:
    return report_and_verdict(path)[0]


def report_and_verdict(path: Path) -> tuple[str, bool]:
    """``(text, failed)``. One table per site (and per size and share of restricted pages) from the last run of every
    cell. ``failed``: an answer differs between the columns, or a cell failed a check of its own."""
    runs: dict = {}
    for r in read_records(path):
        runs.setdefault(r['run'], []).append(r)
    tables: dict = {}
    for recs in map(with_kept_inserts, runs.values()):
        k = recs[0]
        tables.setdefault((SITES.index(k['site']), k['profile'], k['scale'], k['share'] or 0, k['users'], k['seed']), {})[k['engine'], k['db']] = recs
    lines: list = []
    detail: list = ['', '## Detail']
    wrong: list = []
    skipped: list = []
    once: dict = {}                             # (scale, db) -> where the graph index was not built
    for (site, _profile, scale, share, _users, _seed), cells in sorted(tables.items()):
        for (engine, db), recs in cells.items():
            if engine == 'graph' and not_built(recs):
                once.setdefault((scale, db), title_of(site, scale, share, _profile))
    for (site, profile, scale, share, users, _seed), cells in sorted(tables.items()):
        n = next((r['counts'] for recs in cells.values() for r in recs if r['phase'] == 'seed'), {})
        what = f"{n.get('issues', n.get('pages', 0)):,} {'issues' if site == 0 else 'pages'}"
        title = (f"{SITES[site].capitalize()} ({profile}), f={scale:g}: {what}, {users:,} people" + (f', {share:.0%} of pages restricted' if share else '')
                 + ('' if scale == 1.0 else ' -- NOT FULL SIZE'))
        here = {db: once[scale, db] for db in DATABASES if (scale, db) in once}
        for db in DATABASES:
            if any(d == db for _e, d in cells):
                lines += ['', f"### {title}, {'SQLite' if db == 'sqlite' else 'PostgreSQL'}", '', *summary_table(cells, db, here)]
        detail += ['', f'### {title}', '', *one_table(cells, here)]
        bad, _ = compare(cells)
        where = title_of(site, scale, share, profile)
        wrong += [f'{where}: {LABEL[e]}, {db}: {op}: {why}' for (e, db), ops in bad.items() for op, why in ops.items()]
        if len({r['questions_sha'] for recs in cells.values() for r in recs if r['phase'] == 'seed'}) > 1:
            wrong.append(f'{where}: the cells were asked different questions, so their answers are not all compared')
        for (engine, db), recs in cells.items():
            cell = f'{where}: {LABEL[engine]}, {db}'
            own = [f"{cell}: {r['where']}" for r in recs if r['phase'] == 'assertion_failed']
            wrong += own or [f'{cell}: ended with a failed check' for r in recs if r['phase'] == 'done' and r['rc'] == 1]
            skipped += [f"{cell}: {r['what']}: {r['why']}" for r in recs if r['phase'] == 'not_checked']
    cap = fanout_text([recs[0] for recs in runs.values()])
    cache = cache_text([recs[0] for recs in runs.values()])
    checks = [*([cap, ''] if cap else []), *([cache, ''] if cache else []), '## Checks', '', *([f'- **FAILED** {x}' for x in wrong] or ['- No check of a recorded cell failed, and no compared answer differs.']),
              *(f'- Not checked: {x}' for x in skipped), '']
    return '\n'.join([LEGEND, '', SAMPLE_LEGEND, '', MEMORY_LEGEND, '', *checks, '## Summary', *lines, *detail]) + '\n', bool(wrong)


def settle_streams() -> None:
    """A stream that cannot be written (a full disk) is pointed at nothing: Python's own flush at exit would otherwise make
    the exit code 120 in place of the stage's, which the supervisor reads (TK-363)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except OSError:
            null = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null, stream.fileno())
            os.close(null)


def main() -> int:
    """A stage: 0 done, 1 done but something was wrong, 4 an error, whose last line the supervisor records."""
    stage, path = sys.argv[1:3]
    with contextlib.suppress(OSError, AttributeError):          # a supervisor that is killed takes its stage along
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)
    try:
        s = Stage(json.loads(Path(path).read_text()))
        getattr(s, stage)()
        if stage in ('reads', 'writes'):            # how many records ``oracle_referee`` has to find (TK-362)
            s.emit('wrote', stage=stage, **getattr(s, 'wrote', {}))
        return 1 if s.wrong else 3 if s.stopped else 0
    except Exception:
        with contextlib.suppress(OSError):      # a full disk: an exception here would end as exit 1, "ran to its end"
            traceback.print_exc()
        return 4
    finally:
        settle_streams()


if __name__ == '__main__':
    sys.exit(main())
