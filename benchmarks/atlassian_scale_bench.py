"""TK-314 Atlassian-tenant scale benchmark: ONE cell per process.

Plan: docs/tk314-scale-benchmark-2026-12-06.md. A cell is (world, profile, scale f,
group_depth, backend). Results append to a NEW jsonl under ``benchmarks/results/`` (one
JSON line per phase, so a watchdog kill keeps everything measured before it).

    python -m benchmarks.atlassian_scale_bench --world jira --profile open --scale 0.01 --backend set
    python -m benchmarks.atlassian_scale_bench --world jira --profile open --scale 0.0002 --backend graph
    python -m benchmarks.atlassian_scale_bench --mode controls          # plan section 4

The full-size comparison of all three engines (per operation, throughput, CPU, memory, disk) is
``--mode full`` and ``--mode report-full``: benchmarks/full_scale.py, docs/tk334-full-scale-benchmark-2026-12-25.md.

``--backend`` is ``set`` (roaring), ``set-py``, ``graph`` or ``bitmap`` (``BitmapStore``: see
"BitmapStore cells" at the end of this text). Confluence on ``graph`` is
REFUSED by the schema compiler (CyclicDerivedDependency, TK-312): the cell records that
refusal as its result, it is never skipped silently.

Differences from ``bulk_scale_bench.py`` (which stays untouched, frozen evidence): the seed
store is an ON-DISK SQLite file written by chunked Core inserts (so the set engine's RSS is
its own, not the seed rows'); latencies are per-call lists, not rates; a watchdog thread
kills the process on an RSS / DB-size / wall-clock breach and records it as a result (exit
code 3); the check mix is stratified and asserted. Writes use ``PRAGMA synchronous=OFF``
(the question is engine compute, not fsync). paranoia=False everywhere.

BitmapStore cells (TK-334; plan: docs/roaring-build-plan-2026-12-23.md stage E9, docs/tk332-finish-plan-2026-12-23.md)
-----------------------------------------------------------------------------------------------------------------------
``--backend bitmap``, on SQLite (WAL, ``synchronous=NORMAL``) or ``--db pg``. One process, one world, no ``SetEngine``. It:

1. seeds the tuples and builds the view; opens the store (``bitmap_build``, ``bitmap_open``);
2. for each of 31 people times ``lookup_bitmap``, the SQL query "newest 50 allowed" through ``join_allowed`` (and a count of all),
   ``lookup_page`` (first and second), and ``check_many`` on 50 rows; for a typical and a heavy one also the lookup with the
   caller's own ids, with other ways to fetch rows, and beside a process that writes without pause;
3. times ``check`` over the stratified set, and ``lookup_reverse_bitmap`` on 100 objects;
4. rebuilds with names numbered by first mention (as before stage E8), looks up again, rebuilds with the shipped order;
5. times the routine writes of the other cells, and one tuple of a ``user:*`` family. ``BitmapStore`` commits each TUPLE by itself.

Every record is on disk before the next part starts, and holds the statements sent, the size of what came back, the machine's
load since the record before (``load_max``), and ``decides``: what the number is for. ``bitmap_verdicts`` turns them into the rows of
E-plan section 6. It decides nothing below f=1.0, on a busy machine, or when the run failed a check of its own.

Checks inside a cell (exit 1), none of them inside a time: the SQL count equals the bitmap's; ``check_many``, which reads the object side,
agrees with the lookup on 50 random rows, with every ``check`` and with "who can see this" for 200 people, and allows every row shown; two
pages repeat and miss nothing; the order of names, the way of reading and writes taken back change no answer; every repeated read sends
statements; and the number of objects each person sees equals what the set engine (TK-314) and the probe (TK-333) found over the same tuples.
After EVERY write and every revert another connection finds the tuple, its log row and both bitmaps as they should be, and the view at
the end of the log. (That read leaves the pages it touched in memory, for the revert mostly.) One person then leaves the organization
and comes back, and every surface has to notice (``bitmap_fresh``; also under ``--pass reads``).
``--mode controls-bitmap`` compares every surface by name with ``SetEngine`` and the oracle, also while one write of every kind is
applied, and must see two damaged views.

What it does not say: ``first_s`` is the first call in this process, but the operating system may have the pages in memory. PostgreSQL is
vacuumed and analyzed after the seed and each build (``settle_s``), which autovacuum would do later. Statements leave out
what opens and closes the snapshot of a read: three more round trips on PostgreSQL (BEGIN, SET TRANSACTION, ROLLBACK).
The store starts without log rows, as one that was adopted.

Full size, on an idle machine, one line at a time (delete nothing by hand: a cell removes its database, unless a limit killed it)::

    R="--backend bitmap --scale 1.0 --idle-wait 900 --build-cap 7200 --rss-cap-mb 9000 --db-cap-mb 12000 --cell-limit 14400
       --dbdir /var/tmp/tk334 --out tk334_bitmap_f1.0.jsonl"
    python -m benchmarks.atlassian_scale_bench $R --world jira
    python -m benchmarks.atlassian_scale_bench $R --world confluence
    python -m benchmarks.atlassian_scale_bench $R --world jira --db pg --dsn "$DSN"
    python -m benchmarks.atlassian_scale_bench $R --world confluence --db pg --dsn "$DSN"
    python -m benchmarks.atlassian_scale_bench --mode report-bitmap --out tk334_bitmap_f1.0.jsonl

``--pass writes`` or ``--pass reads`` repeats one half. A PostgreSQL 16 for it, with its own settings and ``fsync`` on::

    B=/usr/lib/postgresql/16/bin; D=$(mktemp -d /var/tmp/tk334pg-XXXXXX); chown postgres $D
    su postgres -c "$B/initdb -D $D/data -A trust -U postgres && $B/pg_ctl -D $D/data -o '-p 55434 -k $D' -l $D/log -w start"
    DSN=postgresql+psycopg2://postgres@127.0.0.1:55434/postgres
    su postgres -c "$B/pg_ctl -D $D/data -m fast stop"; rm -rf "$D"          # at the end

What it needs, REASONED: ten times what cells at f=0.1 took (RUN 2026-12-24: 308,000 and 367,000 tuples; the machine was shared, so
no time is quoted from them):

- memory: 131 MB at the peak at f=0.1 (Jira, PostgreSQL), so 1 to 2 GB; a ``SetEngine`` needed 10 GB, which is why none is opened;
- disk, SQLite: 0.9 to 1 GB for the file (0.1 GB at f=0.1), as much again for its log during a rebuild: 2 GB;
- disk, PostgreSQL: 2.3 GB after two rebuilds (0.21 and 0.23 GB), and 1 to 2 GB of WAL: 5 GB;
- have 10 GB free for one cell: it stops by itself (exit 3) with under 5 GB of disk or 1 GB of memory left.

Exit 0: done, 1: a check of the cell failed, 3: a limit; the records so far stay in every case. After exit 3 the SQLite file in ``--dbdir``,
or the schema ``tk325_*`` in PostgreSQL (``DROP SCHEMA ... CASCADE``), is still there.

The controls, and the answers against the set engine (which is why it stays small: 10 GB at f=1.0)::

    python -m benchmarks.atlassian_scale_bench --mode controls-bitmap --scale 0.001 --out <jsonl> --dbdir <dir>     # both worlds
    python -m benchmarks.atlassian_scale_bench --mode controls-bitmap --scale 0.1 --world jira --out <jsonl> --dbdir <dir>
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import functools
import gc
import hashlib
import json
import os
import random
import shutil
import statistics
import subprocess
import sys
import threading
import time
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

from zanzibar import UnprovenExtensionWarning
from zanzibar.setengine import PySets, RoaringSets
from zanzibar.setengine.models import RelationTuple
from zanzibar.store import build_index, save_schema
from zanzibar.setengine import SetEngine

from benchmarks._harness import rss_mb
from benchmarks import atlassian_scale_gen as gen

RESULTS = ROOT / 'benchmarks' / 'results'


def resolve_out(name: str) -> Path:
    """``--out`` as an ABSOLUTE path (TK-325 repair, 2026-12-23: a relative ``--out`` such as
    ``.scratch/x/m.jsonl`` used to become ``benchmarks/results/.scratch/x/m.jsonl``, which does not
    exist, and every cell crashed). An absolute path is used as given; a bare file name keeps the
    TK-314 meaning (a file in ``benchmarks/results``); anything with a directory part is relative to
    the current directory, the same way ``atlassian_team_matrix`` reads it."""
    p = Path(name)
    if p.is_absolute():
        return p
    if p.parent == Path('.'):
        return RESULTS / p
    return (Path.cwd() / p).resolve()
DEFAULT_OUT = 'atlassian_scale_2026-12-06.jsonl'
TODAY = '2026-12-06'


def git_rev() -> str:
    try:
        return subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT, capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception:
        return '?'


# ---------------------------------------------------------------------------
# Result log + watchdog
# ---------------------------------------------------------------------------

class Log:
    def __init__(self, out: Path, cell: dict):
        self.out, self.cell = out, cell
        # ``base`` rides on EVERY record so each time sits beside its date, dialect and world size
        # (TK-325); it is empty for the TK-314 flows, whose records stay exactly as they were.
        self.base: dict = {}
        # BitmapStore cells only: the machine's state for every record, and the statement counter.
        self.live = None
        self.stmts: Stmts | None = None
        self.landed = None              # called after every timed write, outside its time

    def emit(self, phase: str, **kw) -> None:
        rec = dict(cell=self.cell['id'], phase=phase, date=self.cell.get('date', TODAY))
        rec.update(self.base)
        if self.live is not None:
            rec.update(self.live())
            if phase in DECIDES:
                rec['decides'] = DECIDES[phase]
        rec.update(kw)
        self.out.parent.mkdir(parents=True, exist_ok=True)
        with self.out.open('a') as fh:
            fh.write(json.dumps(rec, default=str) + '\n')
        print(f'[{phase}] ' + json.dumps(kw, default=str)[:400], flush=True)


class Watchdog(threading.Thread):
    """Polls RSS, DB size and a per-phase deadline every second; on a breach appends a
    ``wall`` record and ``os._exit(3)``. The caller sets the phase with ``set_phase``.

    ``main`` ends with ``stop_all``: a run that raises leaves its last deadline set, and in a
    process that lives on (pytest calls ``main``) that deadline would kill it minutes later."""

    running: 'list[Watchdog]' = []

    def __init__(self, log: Log, rss_cap_mb: float, db_cap_mb: float, db_path: Path | None,
                 cell_limit: float = float('inf')):
        super().__init__(daemon=True)
        self.log, self.rss_cap, self.db_cap, self.db_path = log, rss_cap_mb, db_cap_mb, db_path
        self.phase, self.deadline, self.extra = 'init', float('inf'), {}
        self.cell_deadline = time.monotonic() + cell_limit      # TK-325: a wall-clock limit for the WHOLE cell
        self.free_floor_mb = self.disk_floor_mb = 0.0           # BitmapStore cells: what must stay free
        self.disk_dir = '.'
        self.halt = threading.Event()
        self.running.append(self)
        self.start()

    @classmethod
    def stop_all(cls) -> None:
        while cls.running:
            wd = cls.running.pop()
            wd.halt.set()
            wd.join()

    def set_phase(self, name: str, seconds: float = float('inf'), **extra) -> None:
        self.phase, self.deadline, self.extra = name, time.monotonic() + seconds, extra

    def run(self) -> None:
        while not self.halt.wait(1.0):
            rss = rss_mb('current') or 0.0
            db = file_mb(self.db_path) if self.db_path else 0.0
            why = None
            if rss > self.rss_cap:
                why = 'rss'
            elif db > self.db_cap:
                why = 'db_size'
            elif time.monotonic() > self.deadline:
                why = 'time'
            elif time.monotonic() > self.cell_deadline:
                why = 'cell_time'
            elif self.free_floor_mb and (free_mb() or float('inf')) < self.free_floor_mb:
                why = 'free_memory'             # a PostgreSQL server's memory is not in our RSS
            elif self.disk_floor_mb and shutil.disk_usage(self.disk_dir).free / 1048576 < self.disk_floor_mb:
                why = 'free_disk'
            if why:
                self.log.emit('wall', wall=why, in_phase=self.phase, rss_mb=round(rss, 1),
                              peak_mb=round(rss_mb('peak') or 0, 1), db_mb=round(db, 1), **self.extra)
                os._exit(3)


# ---------------------------------------------------------------------------
# Seeding and backends
# ---------------------------------------------------------------------------

def file_mb(path: Path) -> float:
    """A SQLite file with its write-ahead log."""
    return sum(p.stat().st_size for p in (path, path.with_name(path.name + '-wal')) if p.exists()) / 1048576


def free_mb() -> float | None:
    """Memory the machine can still give out, None where the platform does not say."""
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def make_engine(path: Path, wal: bool = False, cache_mb: int | None = None):
    """``wal``: the settings ``BitmapStore`` documents, WAL with ``synchronous=NORMAL``. Otherwise
    those of the TK-314 cells, which keep nothing safe from a crash. ``cache_mb``: SQLite's page cache of each
    connection; None leaves SQLite's own 2 MB."""
    eng = create_engine(f'sqlite:///{path}')

    @event.listens_for(eng, 'connect')
    def _pragma(dbapi, _):  # noqa: ANN001
        c = dbapi.cursor()
        c.execute(f"PRAGMA synchronous={'NORMAL' if wal else 'OFF'}")
        c.execute(f"PRAGMA journal_mode={'WAL' if wal else 'MEMORY'}")
        if cache_mb is not None:
            c.execute(f'PRAGMA cache_size={-1024 * int(cache_mb)}')     # negative: in KiB
        c.close()
    return eng


def live_dialect(eng) -> dict:
    """The dialect of a LIVE connection, proven by a statement only that engine can run (never
    read from the environment or the URL): ``sqlite_version()`` exists only on SQLite,
    ``version()`` here must say PostgreSQL. TK-325 trap: a PG number without a DSN is a SQLite number."""
    with eng.connect() as conn:
        name = conn.dialect.name
        if name == 'sqlite':
            ver = conn.execute(text('select sqlite_version()')).scalar_one()
            return dict(dialect='sqlite', server=f'SQLite {ver}')
        if name == 'postgresql':
            ver = conn.execute(text('select version()')).scalar_one()
            assert 'PostgreSQL' in ver, f'dialect says postgresql but version() says {ver!r}'
            return dict(dialect='postgresql', server=ver.split(' on ')[0] if ' on ' in ver else ver[:80])
        raise AssertionError(f'unsupported dialect {name!r} (SQLite and PostgreSQL only)')


class Target:
    """Where one cell's store lives. ``kind`` is what the run ASKED for; ``engine()`` asserts the
    live connection is that dialect, so a run that asked for PG and got SQLite stops at once."""

    def __init__(self, kind: str, dbdir: Path, dsn: str | None = None):
        assert kind in ('sqlite', 'pg')
        self.kind, self.dbdir, self.dsn = kind, dbdir, dsn
        self.path: Path | None = None
        self.schema_name: str | None = None
        self.info: dict = {}
        self.label = ''
        self.wal = False                # SQLite: see make_engine
        self.cache_mb: int | None = None

    def begin(self, label: str) -> None:
        if self.kind == 'sqlite':
            self.path = self.dbdir / f'{label}-{time.time_ns()}.sqlite'
        else:
            self.schema_name = f'tk325_{time.time_ns()}'
            boot = create_engine(self.dsn, isolation_level='AUTOCOMMIT')
            got = live_dialect(boot)['dialect']          # BEFORE any DDL: a non-PG DSN stops here
            assert got == 'postgresql', f'asked for pg but the live connection is {got}'
            with boot.connect() as c:
                c.execute(text(f'create schema {self.schema_name}'))
            boot.dispose()

    def engine(self):
        if self.kind == 'sqlite':
            eng = make_engine(self.path, self.wal, self.cache_mb)
        else:
            eng = create_engine(self.dsn, connect_args={'options': f'-csearch_path={self.schema_name}'})
        info = live_dialect(eng)
        want = 'sqlite' if self.kind == 'sqlite' else 'postgresql'
        assert info['dialect'] == want, f'asked for {self.kind} but the live connection is {info["dialect"]}'
        self.info = info
        return eng

    def size_mb(self, eng) -> float:
        """On-disk size of the cell's store: heap, TOAST and indexes, each counted ONCE. On PostgreSQL
        ``pg_total_relation_size`` of a table already includes its indexes, so only tables are summed."""
        if self.kind == 'sqlite':
            return round(file_mb(self.path), 1)
        with eng.connect() as c:
            n = c.execute(text('select coalesce(sum(pg_total_relation_size(c.oid)), 0) from pg_class c '
                               'join pg_namespace n on n.oid = c.relnamespace '
                               "where n.nspname = :s and c.relkind = 'r'"), dict(s=self.schema_name)).scalar_one()
        return round(float(n) / 1048576, 1)      # a PG sum is a Decimal: float() keeps db_mb a JSON number

    def cleanup(self) -> None:
        if self.kind == 'pg' and self.schema_name:
            boot = create_engine(self.dsn, isolation_level='AUTOCOMMIT')
            with boot.connect() as c:
                c.execute(text(f'drop schema if exists {self.schema_name} cascade'))
            boot.dispose()


def seed(eng, store_id: str, schema: str, tuples, chunk: int = 50_000, record: bool = True) -> int:
    """Persist the schema, then Core-insert the (generator-unique) tuples in chunks."""
    SQLModel.metadata.create_all(eng)
    if record:      # the graph build needs the SchemaRecord; a standalone SetEngine must NOT have one
        with Session(eng) as s:
            save_schema(s, store_id, schema, frozenset())
            s.commit()
    tbl = RelationTuple.__table__
    now = time.time()
    n, buf = 0, []
    with eng.begin() as conn:
        for t in tuples:
            buf.append(dict(store_id=store_id, subject_predicate=t[0], subject_type=t[1], subject_name=t[2],
                            relation=t[3], object_type=t[4], object_name=t[5], created_at=now))
            if len(buf) >= chunk:
                conn.execute(tbl.insert(), buf)
                n += len(buf)
                buf = []
        if buf:
            conn.execute(tbl.insert(), buf)
            n += len(buf)
    return n


def pct(xs: list, p: float):
    if not xs:
        return None
    ys = sorted(xs)
    return ys[min(len(ys) - 1, int(round(p * (len(ys) - 1))))]


def lat_stats(ns: list) -> dict:
    return dict(n=len(ns), p50_us=round(pct(ns, 0.5) / 1000, 1) if ns else None,
                p99_us=round(pct(ns, 0.99) / 1000, 1) if ns else None,
                mean_us=round(sum(ns) / len(ns) / 1000, 1) if ns else None,
                # a p99 over a few hundred samples hides a single outlier (TK-314 fix round 1, F1):
                # the maximum and the first sample are recorded, never inferred from mean vs p50
                max_us=round(max(ns) / 1000, 1) if ns else None,
                first_us=round(ns[0] / 1000, 1) if ns else None)


def count_stats(xs: list) -> dict:
    return dict(p50=pct(xs, 0.5), max=max(xs)) if xs else {}


def _graph_keys(be, ids) -> set:
    """(type, name, predicate) keys of graph-index node ids (what ``Store.result_keys`` does; the
    bench drives the WildcardIndex directly). An id naming no node becomes a ``?missing`` key, so a
    wrong-id answer compares UNEQUAL instead of crashing the comparison."""
    ids = list(ids)
    nodes = be.idx._load_nodes(ids) if ids else {}
    keys = {(n.type, n.name, n.predicate) for n in nodes.values()}
    keys |= {('?missing', str(i), '?') for i in ids if i not in nodes}
    return keys


def result_cover(be, res) -> tuple:
    """A lookup result as WHAT IT COVERS, comparable across the two backends (TK-325 repair,
    2026-12-23: the controls used to compare only counts). Returns ``(concrete keys, marker shapes,
    excluded keys)``: the keys ``result_keys`` gives, minus those a marker already covers (the graph
    index may list them, the set engine does not: ``LookupResult`` docstring), the markers as
    ``(type, predicate)`` shapes (the set engine has no variant), and ``excluded_keys``."""
    if hasattr(be, 'result_keys'):                           # SetEngine
        keys, excl = set(be.result_keys(res)), set(be.excluded_keys(res))
    else:                                                    # WildcardIndex
        keys = _graph_keys(be, res.node_ids) | set(res.implicit_keys)
        excl = _graph_keys(be, res.excluded_node_ids) | set(res.implicit_excluded_keys)
    shapes = {(m[0], m[1]) for m in res.markers}
    return (frozenset(k for k in keys if (k[0], k[2]) not in shapes), frozenset(shapes), frozenset(excl))


def cover_digest(cover: tuple) -> str:
    """A short stable digest of a ``result_cover`` (sorted, so two equal covers hash equal)."""
    return hashlib.sha256(repr([sorted(part) for part in cover]).encode()).hexdigest()[:16]


def answers_sha(ans: list) -> str:
    """Digest of EVERY check answer, in query order (``answers_sig500`` hashed the first 500 only,
    and the team profile's first 500 queries are all one class, so it was a constant)."""
    return hashlib.sha256(bytes(1 if a else 0 for a in ans)).hexdigest()[:16]


def dec42(seconds: float, n_results: int) -> str:
    """DEC-42 (owner, 2026-12-12, corrected by the 2026-12-12c amendment): under 0.5 s per lookup
    is the target at EVERY result size; 0.5-1 s is tolerable only for 1,000+ results (paging
    bounds the wait); over 1 s, or 0.5-1 s with fewer than 1,000 results, is slow."""
    if seconds <= 0.5:
        return 'target'
    if seconds <= 1.0 and n_results >= 1000:
        return 'tolerable'
    return 'slow'


# ---------------------------------------------------------------------------
# Phases
# ---------------------------------------------------------------------------

def phase_checks(be, qs: list, w: gen.World, log: Log, wd: Watchdog, expect: dict | None = None, rounds: int = 3) -> dict:
    classes = [c for c, _ in qs]
    queries = [q for _, q in qs]
    wd.set_phase('checks', 1800)
    cold, ans, sent = [], [], []
    for q in queries:
        n0 = log.stmts.n if log.stmts else 0
        t0 = time.perf_counter_ns()
        a = bool(be.check(*q))
        cold.append(time.perf_counter_ns() - t0)
        ans.append(a)
        sent.append(log.stmts.n - n0 if log.stmts else 0)
    warm_runs = []
    moved, n1 = 0, log.stmts.n if log.stmts else 0
    for _ in range(rounds):
        run = []
        for q, first in zip(queries, ans, strict=True):
            t0 = time.perf_counter_ns()
            a = be.check(*q)
            run.append(time.perf_counter_ns() - t0)
            moved += bool(a) != first
        warm_runs.append(run)
    n2 = log.stmts.n if log.stmts else 0
    warm = [int(statistics.median(x)) for x in zip(*warm_runs, strict=True)]
    real = [i for i, c in enumerate(classes) if c != 'ghost']
    trues = sum(ans[i] for i in real)
    frac = trues / len(real)
    per_class: dict = {}
    for c in sorted(set(classes) - {'ghost'}):
        idx = [i for i, cc in enumerate(classes) if cc == c]
        per_class[c] = dict(n=len(idx), true=sum(ans[i] for i in idx))
    ghosts_false = all(not ans[i] for i, c in enumerate(classes) if c == 'ghost')
    buckets: dict = {}
    for i in real:
        buckets.setdefault(gen.check_bucket(w, queries[i]), []).append(i)
    by_bucket = {b: dict(cold=lat_stats([cold[i] for i in ix]), warm=lat_stats([warm[i] for i in ix]),
                         true_frac=round(sum(ans[i] for i in ix) / len(ix), 3)) for b, ix in sorted(buckets.items())}
    sig = f'{int("".join("01"[b] for b in ans[:500]), 2):x}'
    bad_expect: dict = {}
    if expect:      # TK-325: classes whose answer is fixed by construction, independent of both backends
        for c, want in expect.items():
            idx = [i for i, cc in enumerate(classes) if cc == c]
            wrong = sum(1 for i in idx if ans[i] != want)
            per_class[c]['expected'] = want
            per_class[c]['wrong'] = wrong
            if wrong:
                bad_expect[c] = wrong
    rec = dict(n_checks=len(real), true_fraction=round(frac, 4), per_class=per_class, ghosts_false=ghosts_false,
               cold=lat_stats([cold[i] for i in real]), warm=lat_stats([warm[i] for i in real]),
               by_bucket=by_bucket, answers_sig500=sig, answers_sha256_all=answers_sha(ans),
               class_sha256={c: answers_sha([ans[i] for i, cc in enumerate(classes) if cc == c])
                             for c in sorted(set(classes))})
    if log.stmts:
        rec['statements'] = {b: count_stats([sent[i] for i in ix]) for b, ix in dict(all=real, **buckets).items()}
        rec['warm_answers_that_differ'] = moved
        rec['warm_statements_per_check'] = round((n2 - n1) / max(1, rounds * len(queries)), 2)
    log.emit('checks', **rec)
    assert not bad_expect, f'answers contradict the by-construction expectation (class -> wrong answers): {bad_expect}'
    if w.world == 'confluence' or w.profile == 'team':      # jira (TK-314 worlds): a public scheme (user:* browse_public) legitimately shows a ghost user those tickets
        assert ghosts_false, 'a ghost user can view something'
    assert 0.15 <= frac <= 0.85, f'degenerate check mix: true fraction {frac:.3f} outside [0.15, 0.85]'
    assert all(v['n'] >= 100 for v in per_class.values()), f'a construction class has < 100 members: {per_class}'
    return rec


def phase_lookups(be, lookups: list, w: gen.World, log: Log, wd: Watchdog, args) -> list:
    obj = 'ticket' if w.world == 'jira' else 'page'
    order = {'ghost': 0, 'groupless': 1, 'typical': 2, 'nested': 3, 'heavy': 4, 'agent': 5}
    spent = 0.0
    out = []
    # first pass: one subject of each label (ghost, groupless, typical, nested, heavy), so the
    # heavy user is measured even when the cumulative box runs out; then the rest, lightest first
    ranked = sorted(lookups, key=lambda x: order[x[0]])
    first, seen_l = [], set()
    for x in ranked:
        if x[0] not in seen_l:
            seen_l.add(x[0])
            first.append(x)
    for label, user in first + [x for x in ranked if x not in first]:
        if spent > args.lookup_box:
            log.emit('lookup', user=user, label=label, completed=False,
                     note=f'cumulative lookup box {args.lookup_box}s exhausted before this subject; not run')
            continue
        wd.set_phase(f'lookup:{user}', args.call_cap, user=user, label=label)
        t0 = time.perf_counter()
        res = be.lookup('...', 'user', user)
        dt = time.perf_counter() - t0
        spent += dt
        raw = len(res.node_ids) + len(res.markers)
        t0 = time.perf_counter()
        filt = be.filter_result(res, obj, 'can_view')
        ft = time.perf_counter() - t0                       # a real caller (Store.lookup) pays this too
        spent += ft
        n_obj = len(filt.node_ids)
        rec = dict(user=user, label=label, completed=True, seconds=round(dt, 3), raw_size=raw,
                   visible=n_obj, markers=len(res.markers),
                   ms_per_result=round(dt * 1000 / max(1, raw), 3))
        if w.profile == 'team':
            rec['filter_seconds'] = round(ft, 3)
            rec['total_seconds'] = round(dt + ft, 3)
            rec['dec42'] = dec42(dt + ft, n_obj)   # DEC-42 on lookup + filter_result, over the visible (returned) ticket count
            rec['answer_sha'] = cover_digest(result_cover(be, filt))      # outside the timer; equal across backends
        out.append(rec)
        log.emit('lookup', **rec)
    done = [r for r in out if r['label'] != 'ghost']
    ts = [r['seconds'] for r in done]
    tt = [r.get('total_seconds', r['seconds']) for r in done]
    verdicts = {v: sum(1 for r in done if r.get('dec42') == v) for v in ('target', 'tolerable', 'slow')}         if w.profile == 'team' else None
    log.emit('lookup_summary', dec42_counts=verdicts, n=len(done), p50_s=pct(ts, 0.5), p99_s=pct(ts, 0.99), max_s=max(ts) if ts else None,
             total_p50_s=pct(tt, 0.5), total_p99_s=pct(tt, 0.99), total_max_s=max(tt) if tt else None,
             max_visible=max((r['visible'] for r in done), default=0),
             ghost_empty=all(r['visible'] == 0 for r in out if r['label'] == 'ghost'),
             first_page_latency='NOT MEASURABLE: lookup has no page size (SetEngine.lookup signature)')
    return out


def phase_reverse(be, rev: list, w: gen.World, log: Log, wd: Watchdog, args) -> None:
    ns, sizes, by, digests, fns, tns = [], [], {}, [], [], []
    spent = 0.0
    wd.set_phase('reverse', args.call_cap * 2)
    for label, q in rev:
        if spent > args.reverse_box:
            break
        t0 = time.perf_counter_ns()
        res = be.lookup_reverse(*q)
        dt = time.perf_counter_ns() - t0
        sz = len(res.node_ids) + len(res.markers)
        ft = 0
        if w.profile == 'team':
            t0 = time.perf_counter_ns()
            filt = be.filter_result(res, 'user', '...')
            ft = time.perf_counter_ns() - t0                 # timed beside the reverse call, judged on the sum
            digests.append([q[2], cover_digest(result_cover(be, filt))])     # one digest PER ticket, outside the timer
        spent += (dt + ft) / 1e9
        ns.append(dt)
        fns.append(ft)
        tns.append(dt + ft)
        sizes.append(sz)
        by.setdefault(label, []).append((dt + ft, sz, dt))
    log.emit('reverse', n=len(ns), completed=len(ns) == len(rev), stats=lat_stats(ns),
             **(dict(answer_sha=hashlib.sha256(repr(digests).encode()).hexdigest()[:16], answer_digests=digests,
                     filter_stats=lat_stats(fns), total_stats=lat_stats(tns)) if digests else {}),
             size_p50=pct(sizes, 0.5), size_max=max(sizes) if sizes else None,
             by_label={k: dict(n=len(v), p50_ms=round(pct([r for _, _, r in v], 0.5) / 1e6, 2),
                               size_p50=pct([s for _, s, _ in v], 0.5),
                               **(dict(total_p50_ms=round(pct([d for d, _, _ in v], 0.5) / 1e6, 2),
                                       max_ms=round(max(d for d, _, _ in v) / 1e6, 2),
                                       dec42_p50=dec42(pct([d for d, _, _ in v], 0.5) / 1e9, pct([s for _, s, _ in v], 0.5)),
                                       dec42_max=dec42(max(d for d, _, _ in v) / 1e9, pct([s for _, s, _ in v], 0.5)))
                                  if w.profile == 'team' else {})) for k, v in by.items()})


def timed_ops(name: str, add_fn, rem_fn, reps: int, log: Log, wd: Watchdog, box: float = 60.0) -> None:
    wd.set_phase(f'write:{name}', box * 4)
    add_ns, rem_ns, sent = [], [], []
    there = log.stmts.already if log.stmts else 0
    t_start = time.perf_counter()
    for i in range(reps):
        n0 = (log.stmts.n, log.stmts.tuples) if log.stmts else (0, 0)
        t0 = time.perf_counter_ns()
        add_fn(i)
        add_ns.append(time.perf_counter_ns() - t0)
        if log.stmts:
            sent.append((log.stmts.n - n0[0], log.stmts.tuples - n0[1]))
        if log.landed:
            log.landed(name, sent[-1][0])
        n1 = log.stmts.n if log.stmts else 0
        t0 = time.perf_counter_ns()
        rem_fn(i)
        rem_ns.append(time.perf_counter_ns() - t0)
        if log.landed:
            log.landed(f'{name}, taken back', log.stmts.n - n1)
        if time.perf_counter() - t_start > box:
            break
    log.emit('write', op=name, reps=len(add_ns), apply=lat_stats(add_ns), revert=lat_stats(rem_ns),
             boxed=len(add_ns) < reps,
             **(dict(statements=count_stats([n for n, _ in sent]), tuples=count_stats([t for _, t in sent]),
                     adds_that_were_there=log.stmts.already - there)
                if sent else {}))


class Writer:
    """Apply a list of ('add'|'remove', raw) in one transaction, per backend."""

    def __init__(self, backend: str, be, sess, ruleset=None, proc=None):
        self.backend, self.be, self.sess, self.ruleset, self.proc = backend, be, sess, ruleset, proc
        self.stmts: Stmts | None = None         # bitmap: counts the tuples written
        self.token = be.watermark() if backend == 'bitmap' else 0
        self.noops: list = []                   # adds of a tuple that was there; its revert is skipped
        self.last: list = []                    # what the last ``apply`` asked for: (op, raw, its token or None)

    def apply(self, ops: list) -> None:
        if self.backend == 'bitmap':            # one transaction per TUPLE: its front door commits each
            self.last = []
            for op, raw in ops:
                if op == 'add':
                    token = self.be.add_tuple(*raw)
                    if token == self.token:     # no log row: it changed nothing, so it is no write
                        self.noops.append(raw)
                        self.last.append((op, raw, None))
                        if self.stmts:
                            self.stmts.already += 1
                        continue
                elif raw in self.noops:         # a revert must not remove a tuple of the world
                    self.noops.remove(raw)
                    continue
                else:
                    token = self.be.remove_tuple(*raw)
                self.token = token
                self.last.append((op, raw, token))
                if self.stmts:
                    self.stmts.tuples += 1
            return
        if self.backend.startswith('set'):
            for op, raw in ops:
                (self.be.add_tuple if op == 'add' else self.be.remove_tuple)(*raw)
            self.sess.commit()
            return
        from zanzibar.schema import Entity, RelationalTriple
        for op, raw in ops:
            sp = Ellipsis if raw[0] == '...' else raw[0]
            tr = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
            fn = self.be.add_tuple if op == 'add' else self.be.remove_tuple
            for d in self.ruleset.apply(tr):
                fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type,
                   d.subject.name, d.relation, d.object.type, d.object.name)
        if self.proc is not None:
            self.proc.run_cascade()
        self.sess.commit()


def not_landed(eng, last: list, token: int) -> list:
    """What the database lacks of the writes in ``Writer.last``: read over ANOTHER connection, so only
    what is committed counts, and from the tables themselves, because a read of the store would first
    bring a view up to date that the write left behind. An engine that skips a part of its
    work would otherwise be timed as a fast one."""
    from sqlalchemy import func, select
    from zanzibar.bitmapengine import BmStore
    from zanzibar.bitmapengine.storage import BitmapView
    from zanzibar.store.models import TupleLog
    cols = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
    bad = []
    with Session(eng) as s:
        view = BitmapView(s, STORE)
        for op, raw, own in last:
            at = [getattr(RelationTuple, c) == v for c, v in zip(cols, raw, strict=True)]
            here = [s.execute(select(func.count()).select_from(RelationTuple).where(RelationTuple.store_id == STORE, *at)).scalar_one(),
                    view.has(*raw)]
            o_ord, s_ord = view.ordinal(raw[4], raw[5]), view.ordinal(raw[1], raw[2])
            row = None if None in (o_ord, s_ord) else view.obj_row(raw[4], raw[3], o_ord, raw[1], raw[0])
            here.append(row is not None and (row.star if raw[2] == '*' else s_ord in row.bitmap))
            bad += [f'{op}: {part}' for part, is_in in zip(('the tuple', 'the bitmap by subject', 'the bitmap by object'), here, strict=True)
                    if bool(is_in) != (op == 'add')]
            if own is not None:
                logged = s.execute(select(TupleLog.op, *(getattr(TupleLog, c) for c in cols)).where(
                    TupleLog.store_id == STORE, TupleLog.id == own)).first()
                if logged is None or tuple(logged) != (op.upper(), *raw):
                    bad.append(f'{op}: the log row of its token')
        head = s.execute(select(func.max(TupleLog.id)).where(TupleLog.store_id == STORE)).scalar() or 0
        mark = s.execute(select(BmStore.watermark).where(BmStore.store_id == STORE)).scalar()
        if not head == mark == token:
            bad.append(f'the log ends at {head}, the view at {mark}, the token is {token}')
    return bad


def phase_writes(wr: Writer, w: gen.World, log: Log, wd: Watchdog, reps: int, seed: int) -> None:
    import random
    r = random.Random(seed + 7)
    ix = w.index
    if w.world == 'jira':
        base = lambda i: [('add', ('...', 'project', f'P{r.randrange(ix.n_projects)}', 'project', 'ticket', f'TW{i}')),
                          ('add', ('...', 'user', r.choice(ix.users), 'reporter', 'ticket', f'TW{i}')),
                          ('add', ('...', 'user', r.choice(ix.users), 'assignee', 'ticket', f'TW{i}'))]
        ops_cache: dict = {}

        def add_issue(i):
            ops_cache[('i', i)] = base(i)
            wr.apply(ops_cache[('i', i)])

        def rem_issue(i):
            wr.apply([('remove', raw) for _, raw in ops_cache[('i', i)]])
        timed_ops('add_issue(3 tuples)', add_issue, rem_issue, reps, log, wd)

        lv_ops: dict = {}

        # skip tickets that already carry a level (a duplicate add would be a no-op, not a measurement)
        free = [t for t in range(min(ix.n_issues, reps * 4)) if t not in ix.t_level][:reps]

        def add_lv(i):
            t = f'T{free[i]}'
            lv_ops[i] = [('...', 'security_level', 'L0', 'security_level', 'ticket', t),
                         ('...', 'user', '*', 'has_level', 'ticket', t), ('...', 'anonymous', '*', 'has_level', 'ticket', t)]
            wr.apply([('add', x) for x in lv_ops[i]])
        timed_ops('set_security_level(3 tuples)', add_lv, lambda i: wr.apply([('remove', x) for x in lv_ops[i]]),
                  min(reps, len(free)), log, wd)

        rm_ops: dict = {}

        def add_member(i):
            p = r.randrange(ix.n_projects)
            u = r.choice(ix.users)
            rm_ops[i] = ('...', 'user', u, 'role_developers', 'project', f'P{p}')
            wr.apply([('add', rm_ops[i])])
        timed_ops('add_project_role_member(1 tuple)', add_member, lambda i: wr.apply([('remove', rm_ops[i])]), reps, log, wd)
    else:
        children = set(x for x in ix.p_parent if x >= 0)
        leaves = [p for p in range(ix.n_pages) if p not in ix.p_list and p not in children]
        r.shuffle(leaves)

        def restrict_ops(p, i):
            P = f'PG{p}'
            return ([('remove', ('...', 'user', '*', 'view_open', 'page', P)),
                     ('remove', ('...', 'anonymous', '*', 'view_open', 'page', P)),
                     ('add', ('...', 'user', ix.users[i % len(ix.users)], 'restricted_viewer', 'page', P)),
                     ('add', ('...', 'user', ix.users[(i + 1) % len(ix.users)], 'restricted_viewer', 'page', P))],
                    None)
        cache: dict = {}

        def do_restrict(i, p):
            ops, _ = restrict_ops(p, i)
            cache[i] = ops
            wr.apply(ops)

        def undo(i):
            inv = [('add' if op == 'remove' else 'remove', raw) for op, raw in reversed(cache[i])]
            wr.apply(inv)
        timed_ops('restrict_leaf_page(2 del + 2 add)', lambda i: do_restrict(i, leaves[i]), undo,
                  min(reps, len(leaves)), log, wd)
        # root of the largest subtree
        size = [1] * ix.n_pages
        for p in range(ix.n_pages - 1, -1, -1):
            par = ix.p_parent[p]
            if par >= 0:
                size[par] += size[p]
        cands = [p for p in range(ix.n_pages) if p not in ix.p_list and ix.p_parent[p] < 0 or
                 (p not in ix.p_list)]
        root = max(cands, key=lambda p: size[p])
        log.emit('write_target', op='restrict_root_of_largest_unrestricted_subtree', page=f'PG{root}',
                 subtree_size=size[root], depth=int(ix.p_depth[root]))
        timed_ops('restrict_largest_subtree_root(2 del + 2 add)', lambda i: do_restrict(i, root), undo,
                  min(reps, 20), log, wd)
        # remove a space role group (reach = every page of the space)
        counts: dict = {}
        for s in ix.p_space:
            counts[s] = counts.get(s, 0) + 1
        sp = max(counts, key=counts.get)
        g = ix.space_groups[sp][0]
        tup = ('member', 'group', g, 'perm_view', 'space', f'SP{sp}')
        log.emit('write_target', op='remove_space_role_group', space=f'SP{sp}', pages=counts[sp])
        timed_ops('remove_space_role_group(1 tuple)', lambda i: wr.apply([('remove', tup)]),
                  lambda i: wr.apply([('add', tup)]), min(reps, 20), log, wd)
        # add a user to a group: top group vs a leaf group
        top, leaf = ix.groups[0], ix.leaf_groups[-1]
        outsider = [u for u in ix.users if u not in ix.group_users[top]][:reps]
        timed_ops(f'add_user_to_top_group({top})',
                  lambda i: wr.apply([('add', ('...', 'user', outsider[i], 'member', 'group', top))]),
                  lambda i: wr.apply([('remove', ('...', 'user', outsider[i], 'member', 'group', top))]),
                  min(reps, len(outsider)), log, wd)
        timed_ops(f'add_user_to_leaf_group({leaf}; depth {w.group_depth})',
                  lambda i: wr.apply([('add', ('...', 'user', outsider[i], 'member', 'group', leaf))]),
                  lambda i: wr.apply([('remove', ('...', 'user', outsider[i], 'member', 'group', leaf))]),
                  min(reps, len(outsider)), log, wd)


def phase_writes_team(wr: Writer, w: gen.World, log: Log, wd: Watchdog, reps: int, seed: int, box: float) -> None:
    """Single writes on the team world (TK-325). Each op is applied and then reverted, ``reps``
    times or until ``box`` seconds; one transaction per apply. Targets are drawn from the Index."""
    import random
    r = random.Random(seed + 7)
    ix = w.index
    users = ix.users
    ordinary = [p for p, k in enumerate(ix.proj_kind) if k == 'ordinary']
    names = ix.groups
    cache: dict = {}

    def team_member(p):
        return r.choice(sorted({u for g in ix.proj_teams[p] for u in ix.group_users[g]}))

    def run(name, mk, n=reps):
        def add(i):
            cache[(name, i)] = mk(i)
            wr.apply([('add', x) for x in cache[(name, i)]])
        timed_ops(name, add, lambda i: wr.apply([('remove', x) for x in cache[(name, i)]]), n, log, wd, box)

    def add_ordinary(i):
        p, T = r.choice(ordinary), f'TW{i}'
        return [('...', 'project', f'P{p}', 'project', 'ticket', T), ('...', 'user', team_member(p), 'reporter', 'ticket', T),
                ('...', 'user', team_member(p), 'assignee', 'ticket', T)]
    run('add_ordinary_issue(3 tuples)', add_ordinary)

    def add_helpdesk(i):
        T = f'TH{i}'
        part = r.sample([u for u in users if u not in ix.hd_agents], 3)
        return [('...', 'project', f'P{ix.hd_project}', 'project', 'ticket', T), ('...', 'user', r.choice(users), 'reporter', 'ticket', T),
                ('...', 'user', r.choice(ix.hd_agents), 'assignee', 'ticket', T)] + \
               [('...', 'user', u, 'assignee', 'ticket', T) for u in part]
    run('add_helpdesk_issue(reporter+agent+3 participants)', add_helpdesk)

    def add_public(i):
        T = f'TP{i}'
        return [('...', 'project', f'P{ix.pub_project}', 'project', 'ticket', T), ('...', 'user', r.choice(users), 'reporter', 'ticket', T),
                ('...', 'user', r.choice(users), 'assignee', 'ticket', T)]
    run('add_public_issue(3 tuples)', add_public)

    hd_tickets = list(range(*ix.proj_range[ix.hd_project]))

    def add_participant(i):
        t = r.choice(hd_tickets)
        named = set(ix.hd_agents) | set(ix.t_participants.get(t, ()))
        u = r.choice([x for x in users if x not in named])
        return [('...', 'user', u, 'assignee', 'ticket', f'T{t}')]
    run('add_helpdesk_participant(1 tuple)', add_participant)

    def add_member(i):
        g = r.choice(names)
        u = r.choice([x for x in users if x not in ix.group_users[g]])
        return [('...', 'user', u, 'member', 'group', g)]
    run('add_team_member(1 tuple)', add_member)

    def share_project(i):
        p = r.choice(ordinary)
        g = r.choice([x for x in names if x not in ix.proj_teams[p]])
        return [('member', 'group', g, 'role_developers', 'project', f'P{p}')]
    run('share_project_with_team(1 tuple)', share_project)

    # revocation: the applied op is the REMOVE of an existing grant, the revert re-adds it
    gone: dict = {}

    def revoke(i):
        g = r.choice(names)
        gone[i] = [('...', 'user', r.choice(ix.group_users[g]), 'member', 'group', g)]
        wr.apply([('remove', x) for x in gone[i]])
    timed_ops('revoke_team_member(1 tuple)', revoke, lambda i: wr.apply([('add', x) for x in gone[i]]), reps, log, wd, box)


# ---------------------------------------------------------------------------
# One cell
# ---------------------------------------------------------------------------

def build_cell(w: gen.World, backend: str, dbdir: Path, log: Log, wd: Watchdog, schema: str,
               target: 'Target | None' = None):
    """Generate + seed + build. Returns (be, session, ruleset_or_None, proc_or_None, info)."""
    info: dict = {}
    tgt = target or Target('sqlite', dbdir)
    tgt.begin(f'{w.world}-{w.profile}-{w.f}-{w.group_depth}-{backend}')
    dbpath = tgt.path
    wd.db_path = dbpath
    gc.collect()
    r0 = rss_mb('current')
    wd.set_phase('seed', 3600)
    t0 = time.perf_counter()
    eng = tgt.engine()
    if w.profile == 'team':                       # TK-325: the dialect is read off the live connection
        log.base.update(tgt.info)
        log.emit('db', **tgt.info, requested=tgt.kind, schema=tgt.schema_name)
    sid = 'src' if backend == 'graph' else 'sets'
    try:
        n = seed(eng, sid, schema, gen.generate(w), record=(backend == 'graph'))
    except Exception as e:   # the graph compiler's refusal (Confluence, TK-312) is a RESULT, not a failure
        if type(e).__name__ != 'CyclicDerivedDependency':
            raise
        log.emit('graph_refused', error=type(e).__name__, message=str(e)[:300], note='REFUSED (TK-312)')
        raise SystemExit(4) from e
    info['seed_s'] = round(time.perf_counter() - t0, 2)
    info['tuples'] = n
    eng.dispose()
    gc.collect()
    r1 = rss_mb('current')
    info.update(seed_rss_delta_mb=round(r1 - r0, 1), db_mb=tgt.size_mb(eng) if tgt.kind == 'pg' else
                round(dbpath.stat().st_size / 1048576, 1), counts=w.counts)
    log.emit('seed', **info)
    if w.profile == 'team':
        log.base.update(users=w.counts.get('users'), issues=w.counts.get('issues'), projects=w.counts.get('projects'),
                        teams=w.counts.get('teams'), tuples=n)
    eng = tgt.engine()
    sess = Session(eng)
    ruleset = proc = None
    t0 = time.perf_counter()
    if backend == 'graph':
        wd.set_phase('graph_build', getattr(wd, 'build_cap', 3600.0), tuples=n)
        try:
            _, be, ruleset = build_index(sess, 'src', index_store_id='gidx', bulk=True)
        except Exception as e:  # the Confluence refusal is a RESULT
            log.emit('graph_refused', error=type(e).__name__, message=str(e)[:300], seconds=round(time.perf_counter() - t0, 2),
                     note='REFUSED (TK-312) when CyclicDerivedDependency')
            raise SystemExit(4) from e
        build_s = time.perf_counter() - t0
        from zanzibar.graphindex.processor import DeltaProcessor
        if ruleset.compiled is not None and ruleset.compiled.plans:
            proc = DeltaProcessor(be, ruleset.compiled)
        counts = {t: sess.execute(text(f'select count(*) from {t}')).one()[0]
                  for t in ('zanzibar_reach_in_v2', 'zanzibar_reach_out_v2')}
        info2 = dict(build_s=round(build_s, 2), **{f'{k}_rows': v for k, v in counts.items()})
    else:
        wd.set_phase('set_open', 3600)
        ops = RoaringSets if backend == 'set' else PySets
        be = SetEngine(sess, sid, schema, object_wildcard_shapes=frozenset(), ops=ops)   # standalone: direct writes legal
        info2 = dict(open_replay_s=round(time.perf_counter() - t0, 2),
                     tuples_per_s=round(n / (time.perf_counter() - t0)))
    gc.collect()
    info2.update(rss_after_build_mb=round(rss_mb('current'), 1), rss_backend_delta_mb=round(rss_mb('current') - r1, 1),
                 peak_rss_mb=round(rss_mb('peak'), 1),
                 db_mb=tgt.size_mb(eng) if tgt.kind == 'pg' else round(dbpath.stat().st_size / 1048576, 1))
    log.emit('build', **info2)
    info.update(info2)
    info['target'] = tgt
    return be, sess, ruleset, proc, info


def team_knobs(a) -> dict:
    ks = dict(issue_mult=a.issue_mult)
    if a.sabotage:
        ks['sabotage_' + a.sabotage] = True
    return ks


def make_target(a, dbdir: Path) -> Target:
    """``--db pg`` needs a DSN (``--dsn`` or ``ZANZIBAR_TEST_DSN``) and never falls back to SQLite;
    the live connection is checked against what was asked for in ``Target.engine``."""
    if a.db == 'pg':
        dsn = a.dsn or os.environ.get('ZANZIBAR_TEST_DSN')
        if not dsn:
            raise SystemExit('--db pg needs --dsn or ZANZIBAR_TEST_DSN: refusing to run a "PG" cell without one')
        return Target('pg', dbdir, dsn)
    target = Target('sqlite', dbdir)
    target.cache_mb = getattr(a, 'sqlite_cache_mb', None)
    return target


def run_cell(a) -> int:
    team = a.profile == 'team'
    w = gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth,
                       n_users=a.users, **({'restricted_share': a.restricted_share, 'overlap': a.overlap}
                                           if a.world == 'confluence' else team_knobs(a) if team else {}))
    cid = f'{a.world}/{a.profile}/f={a.scale}/d={a.group_depth}/{a.backend}' + (f'/{a.tag}' if a.tag else '')
    if team:
        cid += (f'/{a.pass_}' if a.pass_ != 'all' else '') + f'/{a.db}' + (f'/mult={a.issue_mult}' if a.issue_mult != 1.0 else '') + (f'/sab={a.sabotage}' if a.sabotage else '')
    bitmap = a.backend == 'bitmap'
    if bitmap and not team:
        cid += (f'/{a.pass_}' if a.pass_ != 'all' else '') + f'/{a.db}'
    cell = dict(id=cid, **(dict(date=datetime.date.today().isoformat()) if team or bitmap else {}))
    out = resolve_out(a.out)
    log = Log(out, cell)
    dbdir = Path(a.dbdir)
    dbdir.mkdir(parents=True, exist_ok=True)
    target = make_target(a, dbdir)
    wd = Watchdog(log, a.rss_cap_mb, a.db_cap_mb, None, cell_limit=a.cell_limit)
    wd.build_cap = a.build_cap
    log.emit('start', world=a.world, profile=a.profile, scale=a.scale, group_depth=a.group_depth, backend=a.backend,
             seed=a.seed, rev=git_rev(), python=sys.version.split()[0], users=a.users,
             restricted_share=a.restricted_share if a.world == 'confluence' else None,
             overlap=a.overlap if a.world == 'confluence' else None,
             dc_sourced_nested_groups=a.group_depth > 0,
             graph_status='REFUSED (TK-312)' if (a.world == 'confluence') else 'runs',
             **(dict(db=a.db, options=dict(vars(a), dsn=None), cpus=os.cpu_count()) if bitmap else {}))
    schema = gen.schema_text(a.world)
    try:
        if bitmap:
            return BitmapCell(a, w, log, wd, target).run()
        be, sess, ruleset, proc, info = build_cell(w, a.backend, dbdir, log, wd, schema, target)
        qfn = gen.team_queries if team else gen.jira_queries if a.world == 'jira' else gen.confluence_queries
        qs = qfn(w, n_checks=a.checks)
        rc = 0
        if a.pass_ != 'writes':
            try:
                phase_checks(be, qs['checks'], w, log, wd, qs.get('expect'))
            except AssertionError as e:
                log.emit('assertion_failed', where='checks', error=str(e))
                rc = 1
            if not a.skip_lookups:
                phase_lookups(be, qs['lookups'], w, log, wd, a)
                phase_reverse(be, qs['reverses'], w, log, wd, a)
        if not a.skip_writes and a.pass_ != 'reads':
            wrt = Writer(a.backend, be, sess, ruleset, proc)
            if team:
                phase_writes_team(wrt, w, log, wd, a.write_reps, a.seed, a.write_box)
            else:
                phase_writes(wrt, w, log, wd, a.write_reps, a.seed)
        log.emit('done', peak_rss_mb=round(rss_mb('peak'), 1), rc=rc)
        wd.set_phase('done')
        sess.close()
        return rc
    finally:
        target.cleanup()      # PG: drop this cell's schema (a watchdog kill skips it; see the report)


# ---------------------------------------------------------------------------
# Controls (plan section 4)
# ---------------------------------------------------------------------------

def run_controls(a) -> int:
    from zanzibar.setengine.engine import SetLookupResult
    out = resolve_out(a.out)
    log = Log(out, dict(id='controls'))
    wd = Watchdog(log, a.rss_cap_mb, a.db_cap_mb, None)
    dbdir = Path(a.dbdir)
    dbdir.mkdir(parents=True, exist_ok=True)
    log.emit('start', rev=git_rev(), python=sys.version.split()[0])

    def cell(world, f, backend, profile='open', depth=0, users=1000, **knobs):
        w = gen.make_world(world, f, profile=profile, group_depth=depth, n_users=users, **knobs)
        nolog = Log(out, dict(id=f'controls/{world}/{profile}/f={f}/{backend}'))
        be, sess, rs, pr, info = build_cell(w, backend, dbdir, nolog, wd, gen.schema_text(world))
        return w, be, sess, info

    only = getattr(a, 'only', '')
    # C3 timer sanity: injected delay + ghost vs heavy (on the smallest jira world)
    if only == 'confluence':
        _run_conf_controls(a, cell, wd, log, only)
        return 0
    w, be, sess, _ = cell('jira', 0.001, 'set')
    q = gen.jira_queries(w, n_checks=400)
    heavy = [u for l, u in q['lookups'] if l == 'heavy'][0]
    t0 = time.perf_counter(); be.lookup('...', 'user', heavy); th = time.perf_counter() - t0
    t0 = time.perf_counter(); be.lookup('...', 'user', 'ghost0'); tg = time.perf_counter() - t0
    chk = q['checks'][0][1]
    slow = lambda *x: (time.sleep(0.01), be.check(*x))[1]
    t0 = time.perf_counter_ns(); slow(*chk); td = (time.perf_counter_ns() - t0) / 1e6
    t0 = time.perf_counter_ns(); be.check(*chk); tc = (time.perf_counter_ns() - t0) / 1e6
    log.emit('control_timer', heavy_lookup_s=round(th, 4), ghost_lookup_s=round(tg, 6),
             ghost_vs_heavy_ratio=round(th / max(tg, 1e-9), 1), injected_10ms_reads_ms=round(td, 2),
             plain_check_ms=round(tc, 3), pass_ghost=th >= 10 * tg, pass_sleep=td >= 10.0)
    sess.close()
    sess.get_bind().dispose()

    # C1 known-slow variant: _lookup_sweep grows with the store, lookup with the reach
    for f in ((0.001, 0.01, 0.1) if not only else (0.01, 0.1)):
        w, be, sess, info = cell('jira', f, 'set', profile=a.profile)
        q = gen.jira_queries(w, n_checks=400)
        # one subject per label, distinct (fix round 1, F5a: the earlier selection returned u652 twice)
        subs = []
        for lab in ('typical', 'heavy', 'groupless'):
            subs.extend([u for l, u in q['lookups'] if l == lab and u not in subs][:1])
        rows = []
        for u in subs:
            wd.set_phase(f'sweep:{u}', 1200)
            t0 = time.perf_counter(); r1 = be.lookup('...', 'user', u); t_lk = time.perf_counter() - t0
            res = SetLookupResult()
            t0 = time.perf_counter(); be._lookup_sweep('...', 'user', u, res); t_sw = time.perf_counter() - t0
            rows.append(dict(user=u, lookup_s=round(t_lk, 4), sweep_s=round(t_sw, 4),
                             same_ids=(r1.node_ids == res.node_ids), n_ids=len(r1.node_ids)))
        log.emit('control_sweep', profile=a.profile, f=f, tuples=info['tuples'], rows=rows)
        sess.close()
        sess.get_bind().dispose()

    if only == 'sweep':
        log.emit('done')
        return 0
    _run_conf_controls(a, cell, wd, log, only, jira_too=True)
    return 0


def _run_conf_controls(a, cell, wd, log, only, jira_too=False) -> None:
    # C2 answer equivalence: set:roaring vs set:py vs graph (bulk) vs oracle on small worlds
    from tests.oracle import Oracle, OracleTuple
    for world, prof in ((('jira', 'open'), ('jira', 'scoped')) if jira_too else ()) + (('confluence', 'open'),):
        f = 0.0002 if world == 'jira' else 0.001
        sigs = {}
        for backend in (('set', 'set-py', 'graph') if world == 'jira' else ('set', 'set-py')):
            w, be, sess, info = cell(world, f, backend, profile=prof)
            q = (gen.jira_queries if world == 'jira' else gen.confluence_queries)(w, n_checks=800)
            ans = [bool(be.check(*x)) for _, x in q['checks']]
            sigs[backend] = (sum(ans), f'{int("".join("01"[b] for b in ans), 2):x}'[:24] + '..' + str(hash(tuple(ans)) % 10**8))
            if backend == 'set':
                tuples = list(gen.generate(gen.make_world(world, f, profile=prof)))
                orc = Oracle(gen.schema_text(world), [OracleTuple(*t) for t in tuples])
                wd.set_phase('oracle', 1500)
                t0 = time.perf_counter()
                sample = list(range(0, len(q['checks']), max(1, len(q['checks']) // 300)))
                mism = [i for i in sample if orc.check(*q['checks'][i][1]) != ans[i]]
                log.emit('control_oracle', world=world, profile=prof, f=f, sample=len(sample), mismatches=len(mism),
                         seconds=round(time.perf_counter() - t0, 1))
                base = ans
            else:
                sigs[backend] += (('identical to set' if ans == base else 'DIFFERS from set'),)
            sess.close()
        sess.get_bind().dispose()
        log.emit('control_equivalence', world=world, profile=prof, f=f, sigs=sigs)

    # C4 sabotage: drop 10% of the unrestricted pages' view_open markers
    res = {}
    for drop in (0.0, 0.10):
        w, be, sess, info = cell('confluence', 0.01, 'set', sabotage_drop_view_open=drop)
        q = gen.confluence_queries(w, n_checks=2000)
        ans = [bool(be.check(*x)) for _, x in q['checks']]
        real = [a_ for a_, (c, _) in zip(ans, q['checks'], strict=True) if c != 'ghost']
        typ = [u for l, u in q['lookups'] if l == 'typical'][:3]
        vis = [len(be.filter_result(be.lookup('...', 'user', u), 'page', 'can_view').node_ids) for u in typ]
        res[str(drop)] = dict(true_fraction=round(sum(real) / len(real), 4), typical_visible_pages=vis,
                              unrestricted_pages_total=w.counts['pages'] - w.counts['restricted_pages'])
        sess.close()
        sess.get_bind().dispose()
    log.emit('control_sabotage_drop_view_open', **res)
    log.emit('done')
    wd.set_phase('done')


def control_covers(be, q: dict, n_reverse: int = 12) -> tuple:
    """The FULL answers the equality control compares (TK-325 repair, 2026-12-23: it used to compare
    sizes of the first 4 subjects, all labelled heavy): for ONE subject of every lookup label (heavy,
    agent, typical, ghost) the visible tickets, as ``result_cover``; and the users who can view each of
    the first ``n_reverse`` tickets of the reverse set (helpdesk, public and ordinary all appear)."""
    lk, seen = {}, set()
    for lab, u in q['lookups']:
        if lab not in seen:
            seen.add(lab)
            lk[f'{lab}:{u}'] = result_cover(be, be.filter_result(be.lookup('...', 'user', u), 'ticket', 'can_view'))
    rev = {}
    for i, (_lab, rq) in enumerate(q['reverses'][:n_reverse]):
        rev[f'{i}:{rq[2]}'] = result_cover(be, be.filter_result(be.lookup_reverse(*rq), 'user', '...'))
    return lk, rev


def run_team_controls(a) -> int:
    """TK-325 instrument controls on a tiny team world (the TK-314 C2 / sabotage controls, plus the
    by-construction expectation and the DEC-42 verdict function):

    1. answer equivalence: set:roaring vs set:py vs graph(bulk) give the SAME 700-query answers,
       the same visible TICKETS (the keys, plus markers and exclusions, ``result_cover``) for one
       subject of every lookup label and the same reverse USERS for 12 tickets, and a sample of
       the checks agrees with the independent oracle;
    2. each by-construction class (member, reporter, outsider, hd_participant, hd_outsider, public)
       is answered as constructed by every backend;
    3. sabotage: a world whose helpdesk is opened to everyone (``sabotage_helpdesk_open``) and one
       whose participants are not emitted (``sabotage_drop_participants``) MUST turn the matching
       class red, on the set engine; the unsabotaged world must not;
    4. the DEC-42 verdict function reads the four owner thresholds correctly.
    Exit 1 when any control fails (a control that stays green on a sabotage is a failure)."""
    from tests.oracle import Oracle, OracleTuple
    today = datetime.date.today().isoformat()
    out = resolve_out(a.out)
    log = Log(out, dict(id='controls-team', date=today))
    wd = Watchdog(log, a.rss_cap_mb, a.db_cap_mb, None, cell_limit=a.cell_limit)
    dbdir = Path(a.dbdir)
    dbdir.mkdir(parents=True, exist_ok=True)
    f = a.scale or 0.05
    mult = a.issue_mult if a.issue_mult != 1.0 else 0.01
    schema = gen.schema_text('jira')
    log.emit('start', rev=git_rev(), python=sys.version.split()[0], f=f, issue_mult=mult, db=a.db)
    rc = 0

    def cell(backend, **knobs):
        w = gen.make_world('jira', f, profile='team', n_users=a.users, issue_mult=mult, seed=a.seed, **knobs)
        tgt = make_target(a, dbdir)
        nolog = Log(out, dict(id=f'controls-team/{backend}' + ''.join(f'/{k}' for k in knobs), date=today))
        be, sess, _rs, _pr, info = build_cell(w, backend, dbdir, nolog, wd, schema, tgt)
        return w, be, sess, tgt

    def answers(w, be):
        q = gen.team_queries(w, n_checks=700)
        ans = [bool(be.check(*x)) for _, x in q['checks']]
        wrong: dict = {}
        for (c, _), v in zip(q['checks'], ans, strict=True):
            if c in q['expect'] and v != q['expect'][c]:
                wrong[c] = wrong.get(c, 0) + 1
        return q, ans, wrong

    base_ans, sizes, covers = None, {}, {}
    for backend in ('set', 'set-py', 'graph'):
        w, be, sess, tgt = cell(backend)
        q, ans, wrong = answers(w, be)
        lk, rev = control_covers(be, q)
        sizes[backend] = dict(true=sum(ans), wrong_vs_construction=wrong, lookup_sizes={k: len(v[0]) for k, v in lk.items()},
                              reverse_sizes=[len(v[0]) for v in rev.values()],
                              lookup_digests={k: cover_digest(v) for k, v in lk.items()},
                              reverse_digests=[cover_digest(v) for v in rev.values()])
        covers[backend] = (lk, rev)
        if backend == 'set':
            tuples = list(gen.generate(gen.make_world('jira', f, profile='team', n_users=a.users, issue_mult=mult, seed=a.seed)))
            orc = Oracle(schema, [OracleTuple(*t) for t in tuples])
            wd.set_phase('oracle', 1500)
            sample = list(range(0, len(q['checks']), 3))
            mism = [i for i in sample if orc.check(*q['checks'][i][1]) != ans[i]]
            log.emit('control_oracle', f=f, sample=len(sample), mismatches=len(mism))
            rc |= bool(mism)
            base_ans = ans
        else:
            sizes[backend]['same_answers_as_set'] = (ans == base_ans)
            rc |= ans != base_ans
        rc |= bool(wrong)
        sess.close()
        sess.get_bind().dispose()
        tgt.cleanup()
    same_vis = sizes['set']['lookup_digests'] == sizes['set-py']['lookup_digests'] == sizes['graph']['lookup_digests']
    same_rev = sizes['set']['reverse_digests'] == sizes['set-py']['reverse_digests'] == sizes['graph']['reverse_digests']
    log.emit('control_equivalence', f=f, per_backend=sizes, same_lookup_answers=same_vis, same_reverse_answers=same_rev,
             subjects=sorted(covers['set'][0]), tickets=[k for k in covers['set'][1]])
    rc |= not (same_vis and same_rev)

    for knob, cls in (('sabotage_helpdesk_open', 'hd_outsider'), ('sabotage_drop_participants', 'hd_participant')):
        w, be, sess, tgt = cell('set', **{knob: True})
        _q, _ans, wrong = answers(w, be)
        red = wrong.get(cls, 0) > 0
        log.emit('control_sabotage', knob=knob, expected_red_class=cls, wrong=wrong, went_red=red)
        rc |= not red
        sess.close()
        sess.get_bind().dispose()
        tgt.cleanup()

    cases = [(0.4, 5, 'target'), (0.7, 50, 'slow'), (0.7, 1000, 'tolerable'), (1.2, 5000, 'slow'), (0.5, 5, 'target'), (1.0, 999, 'slow')]
    bad = [(s_, n_, want, dec42(s_, n_)) for s_, n_, want in cases if dec42(s_, n_) != want]
    log.emit('control_dec42', cases=len(cases), bad=bad)
    rc |= bool(bad)
    log.emit('done', rc=int(rc), controls='PASS' if not rc else 'FAIL')
    wd.set_phase('done')
    return int(bool(rc))


# ---------------------------------------------------------------------------
# BitmapStore cells (TK-334; build plan stage E9). What they do: the module text.
# ---------------------------------------------------------------------------

STORE = 'bm'
PAGE = 50
#: A busy single thread reads up to 1.0; 0.5 more is somebody else (as in bitmap_lookup_probe).
MAX_LOAD = 1.5
SUBJECT = {'jira': ('ticket', 'T'), 'confluence': ('page', 'PG')}
#: Earlier runs over the same tuples, whose answer sizes a cell must repeat: the set engine's
#: (TK-314) and the roaring probe's (TK-333, all 31 subjects at f=0.3 and f=1.0).
REFERENCES = ('atlassian_scale_2026-12-06.jsonl', 'atlassian_scale_confluence_v2_2026-12-06.jsonl',
              'tk333-probe-f0.3-2026-12-24.jsonl', 'tk333-probe-f1.0-2026-12-24.jsonl')

#: What each number is for. "E-plan": docs/tk332-finish-plan-2026-12-23.md section 6.
DECIDES = {
    'bitmap_build': 'whether a rebuild fits a maintenance window: writers wait for it, readers do not. rebuild_schema_order against '
                    'rebuild_first_mention: what the order of names costs. No threshold set',
    'bitmap_open': 'whether a process can open the store per request. No threshold set',
    'bitmap_lookup': 'DEC-42 (under 0.5 s). Over it for a typical or heavy subject: build a pin for this relation (E-plan). '
                     'Beside order=first_mention: whether the order of names stays the default, and whether live id ranges are worth building',
    'bitmap_scan': 'evaluator._SCAN_FRACTION: when to read a whole row family instead of IN lists (E-plan)',
    'bitmap_names': 'a stored translation from ordinals to caller ids, when the library part passes 0.25 s for a heavy subject (E-plan)',
    'checks': 'a shortcut in check by the subject\'s own groups, when the warm p50 passes 2 ms on SQLite (E-plan)',
    'bitmap_check_many': 'whether the recipe "ask again for the page you are about to show" is affordable. Read against DEC-42; no threshold of its own',
    'bitmap_page': 'DEC-42 for the first page of names. The second page costs a whole lookup too: over the bar, an answer cache is back on the table',
    'bitmap_reverse': 'DEC-42 for "who can see this"',
    'bitmap_sql': 'a dense bit string (PostgreSQL) or a callback (SQLite) instead of the id list, when "newest 50 allowed" passes 0.5 s for a heavy subject (E-plan)',
    'bitmap_beside_writer': 'nothing changes while the lookup beside one busy writer stays under 1.5 times the quiet one; over it, find the cause first (E-plan)',
    'write': 'what a write costs its caller. Reading one container instead of the whole bitmap, when p50 on a user:* family passes 15 ms (E-plan)',
}


class Stmts:
    """How many statements the engine sent. What opens and closes a transaction is not in it (BEGIN,
    SET TRANSACTION, COMMIT, ROLLBACK), nor the fetches of a server-side cursor (a build); an
    ``executemany`` counts once. ``tuples``: those written; ``already``: adds of a tuple that was there."""

    def __init__(self, eng):
        self.n = self.tuples = self.already = 0
        event.listen(eng, 'before_cursor_execute', self._sent)

    def _sent(self, _conn, _cursor, statement: str, *_a) -> None:
        self.n += not statement.lstrip().upper().startswith(('BEGIN', 'SET TRANSACTION'))


def load1() -> float | None:
    try:
        return round(os.getloadavg()[0], 2)
    except (OSError, AttributeError):       # Windows
        return None


def proc_mb(field: str) -> float | None:
    """``VmRSS`` (now) or ``VmHWM`` (peak); ``rss_mb('current')`` is the peak on Linux."""
    try:
        for line in Path('/proc/self/status').read_text().splitlines():
            if line.startswith(field + ':'):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return rss_mb('current' if field == 'VmRSS' else 'peak')


@contextlib.contextmanager
def first_mention_order():
    """Builds inside number names as they were before stage E8: in the order of first mention. All
    else about them is the shipped ``build_bitmap_view``."""
    from zanzibar.bitmapengine import BitmapSchema
    shipped = BitmapSchema.order
    BitmapSchema.order = lambda self, group_by=None, method='': {}
    try:
        yield
    finally:
        BitmapSchema.order = shipped


@contextlib.contextmanager
def scan_fraction(value: float):
    from zanzibar.setengine import evaluator
    shipped = evaluator._SCAN_FRACTION
    evaluator._SCAN_FRACTION = value
    try:
        yield
    finally:
        evaluator._SCAN_FRACTION = shipped


class CountingOps:
    """The store's ``SetOps``, which also counts the bitmap rows and bytes that come from the database:
    every stored blob is decoded once, by ``deserialize``."""

    def __init__(self, ops):
        self._ops, self.rows, self.bytes = ops, 0, 0

    def __getattr__(self, name):
        return getattr(self._ops, name)

    def deserialize(self, blob):
        self.rows, self.bytes = self.rows + 1, self.bytes + len(blob)
        return self._ops.deserialize(blob)


@functools.cache
def app_table():
    """The app's own table, for the SQL filter: a string key and something to sort by. One object, as
    in an app: SQLAlchemy's statement cache keeps the parameters of the first statement of every
    shape, id list included, and a new ``Table`` is a new shape (17 MB each for 94,000 ids on
    PostgreSQL)."""
    from sqlalchemy import BigInteger, Column, MetaData, String, Table
    return Table('bench_app_row', MetaData(), Column('key', String, primary_key=True),
                 Column('created', BigInteger, index=True, nullable=False))


def fill_app_table(eng, world: str, n: int) -> None:
    """A row for every ticket or page. ``created`` jumps about, so that "newest" says nothing of
    the project, the space or the ordinal."""
    tbl, prefix = app_table(), SUBJECT[world][1]
    tbl.metadata.create_all(eng)
    with eng.begin() as conn:
        for lo in range(0, n, 50_000):
            conn.execute(tbl.insert(), [dict(key=f'{prefix}{i}', created=i * 2654435761 % 4294967296)
                                        for i in range(lo, min(n, lo + 50_000))])


def settle_db(eng) -> float:
    """What the server does by itself a little later, done now so that no timing falls into it:
    VACUUM ANALYZE on PostgreSQL, ANALYZE and then a full checkpoint of the log on SQLite. Returns seconds."""
    t0 = time.perf_counter()
    with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
        if eng.dialect.name == 'postgresql':
            c.execute(text('vacuum analyze'))
        else:
            c.execute(text('analyze'))
            c.execute(text('pragma wal_checkpoint(truncate)')).all()
    return round(time.perf_counter() - t0, 2)


def bitmap_target(a, dbdir: Path) -> Target:
    tgt = make_target(a, dbdir)
    tgt.wal = True
    return tgt


def db_settings(eng) -> dict:
    names = (('journal_mode', 'synchronous', 'cache_size', 'page_size') if eng.dialect.name == 'sqlite' else
             ('shared_buffers', 'work_mem', 'synchronous_commit', 'fsync', 'jit', 'default_transaction_isolation',
              'max_parallel_workers_per_gather'))
    with eng.connect() as c:
        return {k: c.execute(text(('pragma ' if eng.dialect.name == 'sqlite' else 'show ') + k)).scalar() for k in names}


def reference_answers(w: gen.World, seed: int, tuples: int, paths=None) -> tuple[dict, dict]:
    """What earlier runs over the SAME tuples answered: ``{user: {visible ...}}`` and ``{number of
    checks: {digest of the first 500 answers ...}}``. Same world, profile, scale, seed and tuple
    count, or it is not in here."""
    sizes: dict = {}
    sigs: dict = {}
    for path in ([RESULTS / n for n in REFERENCES] if paths is None else paths):
        if not path.exists():
            continue
        same: dict = {}
        for r in map(json.loads, path.read_text().splitlines()):
            if r.get('measure') == 'm1':                     # bitmap_lookup_probe
                if (r['world'], r['profile'], r['scale'], r['group_depth'], r['seed'], r['users'], r['world_tuples']) == (
                        w.world, w.profile, w.f, w.group_depth, seed, w.n_users, tuples) and r['target'] == f'{SUBJECT[w.world][0]}#can_view':
                    sizes.setdefault(r['subject'], set()).add(r['result_size'])
            elif r.get('phase') == 'start':
                same[r['cell']] = (r.get('world'), r.get('profile'), r.get('scale'), r.get('group_depth'), r.get('seed'), r.get('users')) == (
                    w.world, w.profile, w.f, w.group_depth, seed, w.n_users)
            elif r.get('phase') == 'seed':
                same[r['cell']] = same.get(r['cell'], False) and r['tuples'] == tuples
            elif same.get(r.get('cell')) and r['phase'] == 'lookup' and r.get('completed'):
                sizes.setdefault(r['user'], set()).add(r['visible'])
            elif same.get(r.get('cell')) and r['phase'] == 'checks':
                sigs.setdefault(r['n_checks'], set()).add(r['answers_sig500'])
    return sizes, sigs


class BitmapCell:
    """One world on ``BitmapStore``. ``run`` is the measurement; the controls use its parts. It never
    makes a ``SetEngine``: at f=1.0 that alone peaks at 10 GB."""

    def __init__(self, a, w: gen.World, log: Log, wd: Watchdog, target: Target):
        self.a, self.w, self.log, self.wd, self.target = a, w, log, wd, target
        target.wal = True
        self.obj, self.prefix = SUBJECT[w.world]
        self.max_load = 0.0
        self.numbers: dict = {}         # the app's own number of a person: see can_see
        wd.free_floor_mb, wd.disk_floor_mb, wd.disk_dir = a.free_floor_mb, a.disk_floor_mb, a.dbdir
        log.live = self._live
        self.wrong: list = []
        self.stop = threading.Event()
        threading.Thread(target=self._poll, daemon=True).start()

    def _poll(self) -> None:
        while not self.stop.wait(1.0):
            self.max_load = max(self.max_load, load1() or 0.0)

    def _live(self) -> dict:
        """The highest load since the last record belongs to this one."""
        now = load1()
        top, self.max_load = max(self.max_load, now or 0.0), 0.0
        free = free_mb()
        return dict(load=now, load_max=None if now is None else top, rss_now_mb=proc_mb('VmRSS'), rss_peak_mb=proc_mb('VmHWM'),
                    free_mb=None if free is None else round(free))

    def idle(self) -> None:
        self.wd.set_phase('idle_wait', self.a.idle_wait + 60)
        t0 = time.monotonic()
        while (load1() or 0.0) > MAX_LOAD and time.monotonic() - t0 < self.a.idle_wait:
            time.sleep(2.0)
        self.log.emit('idle', waited_s=round(time.monotonic() - t0, 1))
        self.max_load = 0.0

    def expect(self, ok: bool, what: str, **more) -> None:
        if not ok:
            self.wrong.append(what)
            self.log.emit('assertion_failed', where=what, **more)

    # -- the store ---------------------------------------------------------- #

    def seed(self) -> None:
        """Tuples and schema, as a store that something else filled: no log rows, no view yet."""
        a, w, log, tgt = self.a, self.w, self.log, self.target
        import zanzibar.store.bitmap  # noqa: F401  its four tables, for create_all
        tgt.begin(f'{w.world}-{w.profile}-{w.f}-{w.group_depth}-bitmap')
        self.wd.db_path = tgt.path
        self.eng = eng = tgt.engine()
        log.base.update(tgt.info, scale=w.f)
        log.emit('db', **tgt.info, requested=tgt.kind, schema=tgt.schema_name, path=tgt.path, settings=db_settings(eng))
        self.wd.set_phase('seed', a.build_cap)
        t0 = time.perf_counter()
        self.tuples = seed(eng, STORE, gen.schema_text(w.world), gen.generate(w))
        seconds = time.perf_counter() - t0
        self.n_objects = w.index.n_issues if w.world == 'jira' else w.index.n_pages
        log.base.update(tuples=self.tuples, users=w.n_users, objects=self.n_objects)
        settled = settle_db(eng)
        self.base_mb = tgt.size_mb(eng)
        log.emit('seed', seconds=round(seconds, 2), settle_s=settled, db_mb=self.base_mb, counts=w.counts)
        log.stmts = self.stmts = Stmts(eng)
        self.sess = Session(eng)

    def build(self, kind: str) -> None:
        """``first`` (no view to delete), ``rebuild_first_mention`` or ``rebuild_schema_order``."""
        from zanzibar.store.bitmap import build_bitmap_view
        self.wd.set_phase(f'build:{kind}', self.a.build_cap)
        with first_mention_order() if kind == 'rebuild_first_mention' else contextlib.nullcontext():
            seconds, sent, _ = self.call(lambda: build_bitmap_view(self.sess, STORE))
        settled = settle_db(self.eng)
        self.order = 'first_mention' if kind == 'rebuild_first_mention' else 'schema'
        with self.eng.connect() as c:
            rows = {t: c.execute(text(f'select count(*) from zanzibar_bm_{t}')).scalar_one() for t in ('entity', 'subj', 'obj')}
        size = self.target.size_mb(self.eng)
        self.log.emit('bitmap_build', kind=kind, seconds=round(seconds, 2), statements=sent, rows=rows, settle_s=settled,
                      db_mb=size, view_mb=round(size - self.base_mb, 1))

    def open(self) -> None:
        from zanzibar.store.bitmap import BitmapStore
        self.wd.set_phase('open', 300)
        seconds, sent, self.store = self.call(lambda: BitmapStore(self.sess, STORE))
        self.log.emit('bitmap_open', seconds=round(seconds, 4), statements=sent)

    # -- timing ------------------------------------------------------------- #

    def call(self, fn):
        n0, t0 = self.stmts.n, time.perf_counter()
        got = fn()
        return time.perf_counter() - t0, self.stmts.n - n0, got

    def repeat(self, fn, reps: int | None = None) -> tuple[dict, object]:
        """The same call again and again. ``first_s`` is the first one in this process; the operating
        system may hold the pages already."""
        runs = [self.call(fn) for _ in range(reps or self.a.lookup_reps)]
        self.expect(min(n for _, n, _ in runs) > 0, 'a timed read sent no statement: its answer is not from the database')
        times = [t for t, _, _ in runs]
        return dict(first_s=round(times[0], 5), p50_s=round(statistics.median(times), 5), max_s=round(max(times), 5),
                    reps=len(times), statements=runs[-1][1]), runs[-1][2]

    # -- reads -------------------------------------------------------------- #

    def lookup(self, user: str, **kw):
        return self.store.lookup_bitmap(f'user:{user}', object_type=self.obj, relation='can_view', **kw)

    def rows_read(self, user: str) -> dict:
        """What one lookup fetches: a run of its own, so that counting is in no time."""
        shipped = self.store.ops
        self.store.ops = counting = CountingOps(shipped)
        try:
            self.lookup(user)
        finally:
            self.store.ops = shipped
        return dict(rows_read=counting.rows, bytes_read=counting.bytes)

    def sql(self, seen, what: str):
        """``newest``: the keys of the 50 newest rows allowed. ``count``: how many are. ``among``:
        the allowed ones of a list of keys."""
        from sqlalchemy import func, select
        from zanzibar import join_allowed
        tbl = app_table()
        allowed = join_allowed(tbl.c.key, seen, self.eng)
        with self.eng.connect() as c:
            if what == 'newest':
                return list(c.execute(select(tbl.c.key).where(allowed).order_by(tbl.c.created.desc()).limit(PAGE)).scalars())
            if what == 'count':
                return c.execute(select(func.count()).select_from(tbl).where(allowed)).scalar_one()
            return set(c.execute(select(tbl.c.key).where(allowed, tbl.c.key.in_(what))).scalars())

    def lookups(self, subjects: list, more: bool = True) -> dict:
        """Everything a listing screen does, for each subject. Returns what was answered, so that two
        states of the store can be compared."""
        answers: dict = {}
        rnd = random.Random(self.a.seed + 3)
        for label, user in subjects:
            who = dict(user=user, label=label, order=self.order)
            self.wd.set_phase(f'lookup:{user}', self.a.call_cap, **who)
            stats, seen = self.repeat(lambda user=user: self.lookup(user))
            read = self.rows_read(user)
            self.expect(not seen.covers_all, 'a forward answer covers everything', user=user)
            visible = len(seen.bitmap())
            self.expect(read['rows_read'] > 0 or not visible, 'the row counter counts nothing', user=user)
            self.log.emit('bitmap_lookup', **who, **stats, visible=visible, answer_bytes=len(seen.ids), **read, dec42=dec42(stats['p50_s'], visible))
            t_sql, newest = self.repeat(lambda seen=seen: self.sql(seen, 'newest'))
            t_count, count = self.repeat(lambda seen=seen: self.sql(seen, 'count'), 2)
            self.expect(count == visible, 'the SQL filter and the bitmap count differently', user=user, sql=count, bitmap=visible)
            answers[user] = (visible, hashlib.sha256(repr(newest).encode()).hexdigest()[:16])
            if not more:
                continue
            self.log.emit('bitmap_sql', **who, query='newest 50 allowed', **t_sql, result_size=len(newest), ids=visible, count_all=t_count)
            page = lambda cursor=None, user=user: self.store.lookup_page(  # noqa: E731
                f'user:{user}', object_type=self.obj, relation='can_view', limit=PAGE, cursor=cursor)
            t_page, first = self.repeat(page)
            t_next, second = self.repeat(lambda page=page, first=first: page(first.cursor)) if first.cursor else (None, None)
            both = [*first.names, *(second.names if second else ())]
            self.expect(len(both) == len(set(both)) == min(2 * PAGE, visible) and len(first.names) == min(PAGE, visible),
                        'the first two pages miss a name or repeat one', user=user, visible=visible, names=len(both), different=len(set(both)))
            self.log.emit('bitmap_page', **who, **t_page, result_size=len(first.names), visible=visible, second_page=t_next)
            # The recipe, and a referee: check walks the other table, from the object.
            some = [f'{self.prefix}{i}' for i in rnd.sample(range(self.n_objects), min(PAGE, self.n_objects))]
            t_many, verdicts = self.repeat(lambda user=user, some=some: self.store.check_many(
                [(f'user:{user}', 'can_view', f'{self.obj}:{k}') for k in some]))
            allowed = {k for k, ok in zip(some, verdicts, strict=True) if ok}
            self.log.emit('bitmap_check_many', **who, **t_many, result_size=len(some), true=len(allowed))
            self.expect(allowed == self.sql(seen, some), 'check_many and the SQL filter disagree', user=user)
            shown = [*newest, *both]
            self.expect(not shown or all(self.store.check_many([(f'user:{user}', 'can_view', f'{self.obj}:{k}') for k in shown])),
                        'a row is shown that check refuses', user=user)
        return answers

    def scans(self, subjects: list) -> None:
        for label, user in subjects:
            got = {}
            for name, value in (('as_shipped', None), ('never_scan', 2.0), ('always_scan', 0.0)):
                self.wd.set_phase(f'scan:{name}:{user}', self.a.call_cap)
                with contextlib.nullcontext() if value is None else scan_fraction(value):
                    got[name], seen = self.repeat(lambda user=user: self.lookup(user))
                    read = self.rows_read(user)
                got[name].update(read, visible=len(seen.bitmap()))
            self.log.emit('bitmap_scan', user=user, label=label, **got)
            self.expect(len({g['visible'] for g in got.values()}) == 1, 'the way of reading changes the answer', user=user)

    def names(self, subjects: list) -> None:
        """The same answer in the app's own integers. ``resolve_s`` is the app's part of it."""
        from zanzibar import BitmapIds
        for label, user in subjects:
            self.wd.set_phase(f'names:{user}', self.a.call_cap)
            plain, seen = self.repeat(lambda user=user: self.lookup(user))
            spent = [0.0]

            def resolve(names, spent=spent):
                t0 = time.perf_counter()
                got = {n: int(n[len(self.prefix):]) for n in names}
                spent[0] += time.perf_counter() - t0
                return got
            own, got = self.repeat(lambda user=user, resolve=resolve: self.lookup(user, ids=BitmapIds('bench', resolve)))
            resolve_s = spent[0] / own['reps']
            self.expect(len(got.bitmap()) == len(seen.bitmap()) and not got.unmapped, 'names were lost on the way to ids', user=user)
            self.log.emit('bitmap_names', user=user, label=label, **own, result_size=len(got.bitmap()), resolve_s=round(resolve_s, 5),
                          plain_p50_s=plain['p50_s'], translate_s=round(own['p50_s'] - plain['p50_s'] - resolve_s, 5))

    def reverse(self, questions: list) -> None:
        self.wd.set_phase('reverse', self.a.call_cap * 2)
        by: dict = {}
        t0 = time.perf_counter()
        for label, (relation, o_type, name) in questions:
            if time.perf_counter() - t0 > self.a.reverse_box:
                break
            seconds, sent, got = self.call(lambda r=relation, o=f'{o_type}:{name}': self.store.lookup_reverse_bitmap(r, o, subject_type='user'))
            size = self.w.n_users if got.covers_all else len(got.bitmap())
            by.setdefault(label, []).append((seconds, sent, size))
        done = [x for xs in by.values() for x in xs]
        self.log.emit('bitmap_reverse', completed=len(done) == len(questions), n=len(done), **self._spread(done),
                      by_label={k: dict(n=len(v), **self._spread(v)) for k, v in by.items()})
        # check_many as the referee, on two objects of every kind.
        people = self.w.index.users
        some = random.Random(self.a.seed + 5).sample(range(len(people)), min(200, len(people)))
        for label, answers in by.items():
            asked = [q for of, q in questions if of == label]
            for (relation, o_type, name), (_, _, size) in list(zip(asked, answers))[:2]:  # noqa: B905  the box may cut it short
                o = f'{o_type}:{name}'
                got, everyone = self.can_see(relation, o)
                self.expect((self.w.n_users if everyone else len(got)) == size, 'the same "who can see this" twice, two answers', object=o)
                says = self.store.check_many([(f'user:{people[i]}', relation, o) for i in some])
                self.expect([(people[i] in got) != everyone for i in some] == says, 'check_many and "who can see this" disagree', object=o)

    def can_see(self, relation: str, o: str) -> tuple[set, bool]:
        """``(names, False)``, or ``(names, True)``: everyone but these."""
        from zanzibar import BitmapIds
        number = self.numbers
        got = self.store.lookup_reverse_bitmap(relation, o, subject_type='user', ids=BitmapIds(
            'people', lambda names: {n: number.setdefault(n, len(number)) for n in names}))
        name = {i: n for n, i in number.items()}
        return {name[i] for i in (got.excluded_bitmap() if got.covers_all else got.bitmap())}, got.covers_all

    def fresh(self, user: str) -> None:
        """No surface may answer from memory. Takes ``user`` out of the organization, in one tuple that
        is then written back, and asks every surface before, while it is gone, and after."""
        from zanzibar import BitmapIds
        self.wd.set_phase('fresh', self.a.call_cap)
        ids = BitmapIds('bench', lambda names: {n: int(n[len(self.prefix):]) for n in names})
        writer = Writer('bitmap', self.store, self.sess)
        gone = ('...', 'user', user, 'member', 'organization', 'J' if self.w.world == 'jira' else 'org1')

        def change(op: str) -> None:
            writer.apply([(op, gone)])
            self.landed(writer, f'{op} the membership of {user}')

        def seen() -> set:
            return set(self.lookup(user, ids=ids).bitmap())
        full = seen()
        change('remove')
        less = seen()
        change('add')
        lost = sorted(full - less)
        self.expect(less < full, 'a lookup did not notice that the person left the organization', user=user, before=len(full), after=len(less))
        if not lost:
            return
        o = f'{self.obj}:{self.prefix}{lost[len(lost) // 2]}'
        question = (f'user:{user}', 'can_view', o)

        def ask() -> dict:
            page = self.store.lookup_page(f'user:{user}', object_type=self.obj, relation='can_view', limit=len(full))
            names, everyone = self.can_see('can_view', o)
            return dict(check=self.store.check(*question), check_many=self.store.check_many([question]) == [True],
                        reverse=(user in names) != everyone, page={int(n[len(self.prefix):]) for n in page.names}, lookup=seen())
        yes = dict(check=True, check_many=True, reverse=True, page=full, lookup=full)
        no = dict(check=False, check_many=False, reverse=False, page=less, lookup=less)
        stale: list = []
        for when, change_first, want in (('before', None, yes), ('while gone', 'remove', no), ('back again', 'add', yes)):
            if change_first:
                change(change_first)
            got = ask()
            stale += [f'{surface} {when}' for surface in want if got[surface] != want[surface]]
        self.expect(not stale, 'a surface answers wrongly around a change', user=user, object=o, surfaces=stale)
        self.log.emit('bitmap_fresh', user=user, visible=len(full), visible_while_gone=len(less), object=o)

    def landed(self, writer: Writer, name: str, sent: int | None = None) -> None:
        bad = not_landed(self.eng, writer.last, writer.token)
        if sent == 0 and writer.last:
            bad.append('it sent no statement')
        self.expect(not bad, 'a write is not all in the database when it returns', op=name, missing=bad)

    @staticmethod
    def _spread(xs: list) -> dict:
        times = [t for t, _, _ in xs]
        return dict(p50_s=round(pct(times, 0.5), 5), max_s=round(max(times), 5), statements=count_stats([n for _, n, _ in xs]),
                    result_size=count_stats([s for _, _, s in xs])) if xs else {}

    def beside_writer(self, subjects: list) -> None:
        """The lookups again while another process adds and removes a tuple as fast as it can."""
        def lookups() -> dict:
            got = {}
            for _, u in subjects:           # for a second or more, or a short pause of the writer decides
                once = self.call(lambda u=u: self.lookup(u))[0]
                got[u] = self.repeat(lambda u=u: self.lookup(u), min(100, max(self.a.lookup_reps, int(1 / once))))[0]
            return got
        quiet = lookups()
        env = dict(os.environ, TK334_DSN=self.target.dsn or '', TK334_SCHEMA=self.target.schema_name or '',
                   TK334_PATH=str(self.target.path or ''), PYTHONPATH=f'{ROOT}{os.pathsep}{ROOT / "src"}')
        self.wd.set_phase('beside_writer', self.a.call_cap)
        child = subprocess.Popen([sys.executable, '-m', 'benchmarks.atlassian_scale_bench', '--mode', 'busy-writer', '--world', self.w.world,
                                  '--db', self.a.db], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            assert child.stdout.readline() == 'ready\n', 'the writer did not start'
            t0, marks = time.perf_counter(), [self.store.watermark()]
            busy = lookups()
            marks.append(self.store.watermark())
            seconds = time.perf_counter() - t0
        finally:
            child.stdin.close()             # it ends after the write it is in
            rc = child.wait(60)
        self.expect(rc == 0, 'the busy writer failed', rc=rc)
        self.log.emit('bitmap_beside_writer', busy_processes=2, writes_meanwhile=marks[1] - marks[0], seconds=round(seconds, 2),
                      subjects=[dict(user=u, label=l, reps=busy[u]['reps'], statements=busy[u]['statements'],
                                     quiet_p50_s=quiet[u]['p50_s'], busy_p50_s=busy[u]['p50_s']) for l, u in subjects])

    # -- writes ------------------------------------------------------------- #

    def writes(self) -> None:
        a, w = self.a, self.w
        writer = Writer('bitmap', self.store, self.sess)
        writer.stmts = self.stmts
        self.first_ops: dict = {}               # what each kind of write did first, for the controls
        there = self.stmts.already

        def landed(name: str, sent: int) -> None:
            if not name.endswith(', taken back'):
                self.first_ops.setdefault(name, [(op, raw) for op, raw, _ in writer.last])
            self.landed(writer, name, sent)
        self.log.landed = landed
        if w.profile == 'team':
            phase_writes_team(writer, w, self.log, self.wd, a.write_reps, a.seed, a.write_box)
        else:
            phase_writes(writer, w, self.log, self.wd, a.write_reps, a.seed)
        # One tuple of a user:* family, whose bitmap holds an object per ticket with a level, or per open page.
        ix = w.index
        if w.world == 'jira':
            free = [t for t in range(self.n_objects) if not ix.t_level or t not in ix.t_level][:a.write_reps]
            raw = lambda i: ('...', 'user', '*', 'has_level', 'ticket', f'T{free[i]}')  # noqa: E731
            ops = ('add', 'remove')
        else:
            free = [p for p in range(self.n_objects) if p not in ix.p_list][:a.write_reps]
            raw = lambda i: ('...', 'user', '*', 'view_open', 'page', f'PG{free[i]}')  # noqa: E731
            ops = ('remove', 'add')
        timed_ops('one tuple of a user:* family', lambda i: writer.apply([(ops[0], raw(i))]),
                  lambda i: writer.apply([(ops[1], raw(i))]), len(free), self.log, self.wd)
        self.log.landed = None
        self.log.emit('bitmap_writes_done', adds_that_were_there=self.stmts.already - there)

    # -- the whole ---------------------------------------------------------- #

    def run(self) -> int:
        a, w = self.a, self.w
        try:
            self.seed()
            qfn = gen.team_queries if w.profile == 'team' else gen.jira_queries if w.world == 'jira' else gen.confluence_queries
            qs = qfn(w, n_checks=a.checks)
            subjects = qs['lookups']
            main = [x for x in subjects if x[0] in ('typical', 'heavy')]
            pair = [next(x for x in main if x[0] == label) for label in ('typical', 'heavy') if any(x[0] == label for x in main)]
            self.build('first')
            self.open()
            fill_app_table(self.eng, w.world, self.n_objects)
            settle_db(self.eng)
            if a.pass_ != 'writes':
                self.idle()
                before = self.lookups(subjects)
                self.compare(before)
                self.scans(pair)
                self.names(pair)
                try:
                    checked = phase_checks(self.store, qs['checks'], w, self.log, self.wd, qs.get('expect'), a.check_rounds)
                    self.compare_checks(checked, qs['checks'])
                except AssertionError as e:
                    self.expect(False, f'checks: {str(e)[:60]}', error=str(e))
                self.reverse(qs['reverses'])
                self.beside_writer(pair)
                self.fresh(pair[0][1])
                self.build('rebuild_first_mention')
                self.idle()
                self.same(before, self.lookups(main, more=False), 'the order of names changes an answer')
                self.build('rebuild_schema_order')
            if not a.skip_writes and a.pass_ != 'reads':
                self.idle()
                before = self.lookups(pair, more=False)
                self.writes()
                self.same(before, self.lookups(pair, more=False), 'answers differ after writes that were all taken back')
            rc = int(bool(self.wrong))
            self.log.emit('done', rc=rc, wrong=self.wrong)
            self.wd.set_phase('done')
            print(bitmap_report(self.log.out, self.log.cell['id']), flush=True)
            return rc
        finally:
            self.close()

    def same(self, before: dict, after: dict, what: str) -> None:
        for user, answer in after.items():
            self.expect(before[user] == answer, what, user=user, before=before[user], after=answer)

    def compare(self, answers: dict) -> None:
        """Against what the set engine and the probe answered over the same tuples, long ago."""
        sizes, self.sigs = reference_answers(self.w, self.a.seed, self.tuples)
        both = sorted(set(sizes) & set(answers))
        for user in both:
            self.expect(sizes[user] == {answers[user][0]}, 'an earlier run saw another number of objects', user=user,
                        now=answers[user][0], then=sorted(sizes[user]))
        self.log.emit('bitmap_reference', subjects_compared=len(both), of=len(answers), check_digests=len(self.sigs.get(self.a.checks, ())))

    def compare_checks(self, checked: dict, questions: list) -> None:
        """``check`` against ``check_many``, itself held against the lookups, on the same questions; and
        against earlier runs over the same tuples."""
        self.wd.set_phase('checks again', 1800)
        many: list = []
        for i in range(0, len(questions), 200):
            many += self.store.check_many([q for _, q in questions[i:i + 200]])
        self.expect(checked['answers_sha256_all'] == answers_sha(many) and not checked['warm_answers_that_differ'], 'check and check_many disagree',
                    warm=checked['warm_answers_that_differ'])
        self.expect(checked['warm_statements_per_check'] >= 1 or not self.a.check_rounds, 'check answers without asking the database',
                    statements=checked['warm_statements_per_check'])
        then = self.sigs.get(checked['n_checks'], set())
        self.expect(not then or then == {checked['answers_sig500']}, 'earlier runs answered the first 500 checks otherwise')

    def close(self) -> None:
        self.stop.set()
        if hasattr(self, 'sess'):
            self.sess.close()
        if hasattr(self, 'eng'):
            self.eng.dispose()
        path = self.target.path
        if path and not self.a.keep_db:
            for p in (path, path.with_name(path.name + '-wal'), path.with_name(path.name + '-shm')):
                p.unlink(missing_ok=True)


def busy_writer(a) -> int:
    """Child of ``BitmapCell.beside_writer``: writes until its stdin closes."""
    from zanzibar.store.bitmap import BitmapStore
    warnings.filterwarnings('ignore', category=UnprovenExtensionWarning)
    env = os.environ
    tgt = Target(a.db, ROOT, env['TK334_DSN'] or None)
    tgt.path, tgt.schema_name, tgt.wal = Path(env['TK334_PATH']), env['TK334_SCHEMA'], True
    raw = ('...', 'user', 'u1', *(('assignee', 'ticket') if a.world == 'jira' else ('restricted_editor', 'page')), 'BUSY')
    over = threading.Event()
    with Session(tgt.engine()) as sess:
        store = BitmapStore(sess, STORE)
        print('ready', flush=True)
        threading.Thread(target=lambda: (sys.stdin.read(), over.set()), daemon=True).start()
        while not over.is_set():
            store.add_tuple(*raw)
            store.remove_tuple(*raw)
    return 0


# -- what the numbers say --------------------------------------------------- #

def bitmap_verdicts(recs: list) -> list[dict]:
    """The rows of E-plan section 6 (and DEC-42) for the records of ONE cell. A row is NOT DECIDED,
    with the reason, unless the numbers it reads are there, at f=1.0, from a quiet machine, and
    nothing in the cell answered wrongly."""
    start = next((r for r in recs if r['phase'] == 'start'), {})
    broken = [r.get('where', '?') for r in recs if r['phase'] == 'assertion_failed']
    dialect = next((r['dialect'] for r in recs if 'dialect' in r), '?')
    out: list[dict] = []

    def of(phase: str, **want) -> list:
        return [r for r in recs if r['phase'] == phase and all(r.get(k) == v for k, v in want.items())]

    def row(question: str, read: list, value, verdict: str) -> None:
        why = None
        if broken:
            why = f'the run failed its own check: {broken[0]}'
        elif not read or value is None:
            why = 'not measured'
        elif start.get('scale') != 1.0:
            why = f"f={start.get('scale')}, the bars are for f=1.0"
        elif start.get('users') != 1000 or start.get('group_depth') or start.get('profile') != 'open':
            why = 'not the world the bars are for (open, 1,000 users, flat groups)'
        else:
            tops = [(r.get('load_max'), MAX_LOAD + r.get('busy_processes', 1) - 1) for r in read]
            if any(top is None for top, _ in tops):
                why = 'the load of the machine is not known'
            elif any(top > most for top, most in tops):
                why = f'the machine was busy (load {max(top for top, _ in tops)})'
        out.append(dict(question=question, value=value, verdict=f'NOT DECIDED: {why}' if why else verdict, would_be=verdict if why else None))

    def worst(read: list, key='p50_s'):
        return max((r[key] for r in read), default=None)

    def flips(value, bar: float, yes: str, no: str) -> str:
        return yes if value is not None and value > bar else no

    main = [r for label in ('typical', 'heavy') for r in of('bitmap_lookup', label=label, order='schema')]
    # Each subject once: its first measurement, before any write.
    main = list({r['user']: r for r in reversed(main)}.values())
    slowest = worst(main)
    row('pins', main, slowest, flips(slowest, 0.5, 'BUILD a pin for this relation', 'none'))
    scans = of('bitmap_scan')
    ratio = None
    best = 'as shipped'
    if scans:
        total = {k: sum(r[k]['p50_s'] for r in scans) for k in ('as_shipped', 'never_scan', 'always_scan')}
        best = min(('never_scan', 'always_scan'), key=total.__getitem__)
        ratio = round(total['as_shipped'] / max(total[best], 1e-9), 2)
    row('when to scan a row family', scans, ratio, flips(ratio, 1.2, f'CHANGE _SCAN_FRACTION: {best} is faster', 'keep 0.25'))
    checks = of('checks')
    p50 = checks[-1]['warm']['p50_us'] / 1000 if checks else None
    row('a shortcut in check (ms)', checks, p50, flips(p50, 2.0, 'BUILD the shortcut' if dialect == 'sqlite' else
        'over 2 ms, but that bar is for SQLite: if only PostgreSQL passes it, a recursive query for the parents comes first', 'no'))
    plain = [r for r in of('bitmap_lookup', order='first_mention') if r['label'] in ('typical', 'heavy')]
    typical = [r for r in plain if r['label'] == 'typical']
    grouped = {r['user']: r['bytes_read'] for r in main}
    growth = pct([r['bytes_read'] / max(1, grouped[r['user']]) for r in typical if r['user'] in grouped], 0.5)
    slow = pct([r['p50_s'] for r in typical], 0.5)
    # An unordered view is the worst that growth between two rebuilds can do to an ordered one.
    row('live id ranges (bytes read, no order / order)', typical, None if growth is None else round(growth, 2),
        'MEASURE a view that grew by 10%' if growth is not None and growth >= 2 and slow > 0.25 else 'no')
    pairs = [(r['p50_s'], next(m['p50_s'] for m in main if m['user'] == r['user'])) for r in plain if r['user'] in grouped]
    gain = round(sum(p for p, _ in pairs) / max(sum(m for _, m in pairs), 1e-9), 2) if pairs else None
    row('the order of names (lookup time, no order / order)', plain + main if plain else [], gain,
        'keep it the default' if gain is not None and gain >= 0.95 else 'RECONSIDER: it makes lookups slower')
    star = of('write', op='one tuple of a user:* family')
    ms = star[-1]['apply']['p50_us'] / 1000 if star else None
    row('read one container on a write (ms)', star, ms, flips(ms, 15.0, 'BUILD it', 'no'))
    names = of('bitmap_names', label='heavy')
    value = worst(names, 'translate_s')
    row('a stored translation to caller ids', names, value, flips(value, 0.25, 'BUILD it', 'no'))
    sql = of('bitmap_sql', label='heavy')
    value = worst(sql)
    row('another form of the SQL filter', sql, value, flips(value, 0.5, 'BUILD ' + (
        'a callback that tests the bitmap' if dialect == 'sqlite' else 'the dense bit string'), 'no'))
    beside = of('bitmap_beside_writer')
    value = None
    if beside and beside[-1]['writes_meanwhile'] > 0:
        value = round(max(s['busy_p50_s'] / max(s['quiet_p50_s'], 1e-9) for s in beside[-1]['subjects']), 2)
    row('reads beside a writer (busy / quiet)', beside, value, flips(value, 1.5, 'FIND THE CAUSE before any claim against DEC-42', 'no change'))
    pages, reverse, many = of('bitmap_page'), of('bitmap_reverse'), of('bitmap_check_many')
    row('DEC-42: the first page of names', pages, worst(pages), flips(worst(pages), 0.5, 'NOT MET', 'met'))
    row('DEC-42: who can see this', reverse, worst(reverse, 'max_s'), flips(worst(reverse, 'max_s'), 0.5, 'NOT MET', 'met'))
    row('DEC-42: asking again for 50 rows', many, worst(many), flips(worst(many), 0.5, 'NOT MET', 'met'))
    return out


def bitmap_report(path: Path, only: str | None = None) -> str:
    """The verdicts of the last run of every bitmap cell in a results file."""
    cells: dict = {}
    for r in map(json.loads, path.read_text().splitlines()):
        if r['phase'] == 'start' and r.get('backend') == 'bitmap':
            cells[r['cell']] = []
        if r['cell'] in cells:
            cells[r['cell']].append(r)
    lines = []
    for cell, recs in cells.items():
        if only not in (None, cell):
            continue
        # Another record can follow the watchdog's: the process lives on for a moment.
        wall = next((f"{r['wall']} in {r['in_phase']}" for r in recs if r['phase'] == 'wall'), None)
        state = f'STOPPED by {wall}' if wall else 'finished' if recs[-1]['phase'] == 'done' else f"STOPPED after {recs[-1]['phase']}"
        lines.append(f"{cell}: {state}, "
                     f"{len(recs)} records, of {recs[0]['date']}")
        lines += [f"  {v['question']}: {v['value']} -> {v['verdict']}" + (f" (else: {v['would_be']})" if v['would_be'] else '')
                  for v in bitmap_verdicts(recs)]
    return '\n'.join(lines)


# -- controls ---------------------------------------------------------------- #

def bitmap_answers(cell: BitmapCell, qs: dict, n_reverse: int, more: tuple = ()) -> dict:
    """Every surface's full answers, by name. ``more``: objects that are not in the world itself."""
    from zanzibar import BitmapIds
    checks = [q for _, q in qs['checks']]
    everything = [*(f'{cell.prefix}{i}' for i in range(cell.n_objects)), *more]
    key = {n: i for i, n in enumerate(everything)}
    ids = BitmapIds('bench', lambda names: {n: key[n] for n in names})
    people = sorted({f'u{i}' for i in range(cell.w.n_users)} | {q[2] for q in checks})
    number = {n: i for i, n in enumerate(people)}
    users = BitmapIds('users', lambda names: {n: number[n] for n in names})
    out: dict = dict(check=[cell.store.check(*q) for q in checks], check_many=[], lookup={}, page={}, sql={}, reverse={})
    for i in range(0, len(checks), 200):
        out['check_many'] += cell.store.check_many(checks[i:i + 200])
    for _, user in one_of_each(qs['lookups']):
        out['lookup'][user] = {everything[i] for i in cell.lookup(user, ids=ids).bitmap()}
        listed: list = []
        cursor = None
        while cursor is not None or not listed:
            page = cell.store.lookup_page(f'user:{user}', object_type=cell.obj, relation='can_view', limit=2000, cursor=cursor)
            listed += page.names
            cursor = page.cursor
            if cursor is None:
                break
        out['page'][user] = sorted(listed)          # a list: a name that comes twice counts
        seen = cell.lookup(user)
        out['sql'][user] = set().union(*(cell.sql(seen, everything[i:i + 500]) for i in range(0, len(everything), 500)))
    for _, q in qs['reverses'][:n_reverse]:
        got = cell.store.lookup_reverse_bitmap(q[0], f'{q[1]}:{q[2]}', subject_type='user', ids=users)
        out['reverse'][q[2]] = (got.covers_all, {people[i] for i in (got.excluded_bitmap() if got.covers_all else got.bitmap())})
    return out


def one_of_each(subjects: list) -> list:
    return list({label: (label, user) for label, user in reversed(subjects)}.values())


def set_engine_answers(cell: BitmapCell, qs: dict, n_reverse: int) -> dict:
    """The same from ``SetEngine`` over the same stored tuples (small worlds only)."""
    se = SetEngine(Session(cell.eng), STORE, gen.schema_text(cell.w.world), object_wildcard_shapes=frozenset(), ops=RoaringSets)
    checks = [bool(se.check(*q)) for _, q in qs['checks']]
    out: dict = dict(check=checks, check_many=checks, lookup={}, page={}, sql={}, reverse={})
    for _, user in one_of_each(qs['lookups']):
        keys, stars, _ = result_cover(se, se.filter_result(se.lookup('...', 'user', user), cell.obj, 'can_view'))
        assert not stars
        names = {k[1] for k in keys}
        out['lookup'][user] = out['sql'][user] = names
        out['page'][user] = sorted(names)
    for _, q in qs['reverses'][:n_reverse]:
        keys, stars, excluded = result_cover(se, se.filter_result(se.lookup_reverse(*q), 'user', '...'))
        out['reverse'][q[2]] = (bool(stars), {k[1] for k in (excluded if stars else keys)})
    se.session.close()
    return out


def stored_tuples(eng) -> set:
    from sqlalchemy import select
    cols = ('subject_predicate', 'subject_type', 'subject_name', 'relation', 'object_type', 'object_name')
    with eng.connect() as c:
        return {tuple(t) for t in c.execute(select(*(getattr(RelationTuple, x) for x in cols)).where(RelationTuple.store_id == STORE))}


def judge_applied_writes(cell: BitmapCell, qs: dict) -> dict:
    """One write of every kind, all applied at once, then the questions they bear on: to the store and to
    a new ``SetEngine`` over the stored tuples, before, while they are applied and after. A write that
    is taken back before anyone asks could as well have done nothing. Returns what is wrong."""
    ops = list(dict.fromkeys(op for first in cell.first_ops.values() for op in first))
    objects = list(dict.fromkeys(raw[5] for _, raw in ops if raw[4] == cell.obj))
    users = list(dict.fromkeys(raw[2] for _, raw in ops if raw[1] == 'user' and raw[2] != '*'))
    for o in objects:                   # and one who can see it: closing it takes it off their list
        names, everyone = cell.can_see('can_view', f'{cell.obj}:{o}')
        users += [] if everyone else sorted(names - set(users))[:1]
    new = tuple(o for o in objects if not o[len(cell.prefix):].isdigit())       # a new issue: the app has a row for it too
    if new:
        with cell.eng.begin() as c:
            c.execute(app_table().insert(), [dict(key=o, created=-1 - i) for i, o in enumerate(new)])
    asked = dict(checks=[('held', q) for q in [*(raw for _, raw in ops if raw[2] != '*'),
                                               *(('...', 'user', u, 'can_view', cell.obj, o) for u in users for o in objects)]] + qs['checks'][:200],
                 lookups=[*((f'held{i}', u) for i, u in enumerate(users)), *(x for x in qs['lookups'] if x[0] in ('heavy', 'ghost'))],
                 reverses=[('held', ('can_view', cell.obj, o)) for o in objects])
    n = len(objects)
    writer = Writer('bitmap', cell.store, cell.sess)
    wrong: dict = {}
    truth, stored, changed = {}, {}, {}

    def look(when: str) -> None:
        stored[when], truth[when] = stored_tuples(cell.eng), set_engine_answers(cell, asked, n)
        if bad := differences(truth[when], bitmap_answers(cell, asked, n, new)):
            wrong[when] = bad
    look('before')
    writer.apply(ops)
    changed = dict(added={raw for op, raw, t in writer.last if op == 'add' and t}, removed={raw for op, raw, _ in writer.last if op == 'remove'})
    look('applied')
    writer.apply([('remove' if op == 'add' else 'add', raw) for op, raw in reversed(ops)])
    look('after')
    if stored['applied'] != (stored['before'] - changed['removed']) | changed['added'] or stored['after'] != stored['before']:
        wrong['the stored tuples are not the ones written'] = len(stored['applied'] ^ stored['before'])
    still = [s for s in truth['before'] if s not in differences(truth['before'], truth['applied'])]
    if still or differences(truth['before'], truth['after']):
        wrong['the writes change no answer of'] = still
    return wrong


def differences(one: dict, other: dict) -> dict:
    """``{surface: how many of its answers differ}``."""
    def n(x, y) -> int:
        return sum(p != q for p, q in zip(x, y, strict=True)) if isinstance(x, list) else sum(x[k] != y[k] for k in x | y)
    return {s: d for s in one if (d := n(one[s], other[s]))}


def run_bitmap_controls(a) -> int:
    """For each world (``--world``, or both) at ``--scale`` (0.001): the answers of every surface against
    ``SetEngine``, under both orders of names, while the routine writes are applied and after; checks against the oracle
    at f <= 0.001; two damaged views that must be seen; a delay that must show in every time. Exit 1
    when anything is wrong or a damage goes unseen."""
    Path(a.dbdir).mkdir(parents=True, exist_ok=True)
    return max(_bitmap_controls_of(a, world) for world in ([a.world] if a.world else ['jira', 'confluence']))


def _bitmap_controls_of(a, world: str) -> int:
    from sqlalchemy import delete, select
    f = a.scale or 0.001
    rc = 0
    w = gen.make_world(world, f, seed=a.seed, profile=a.profile, group_depth=a.group_depth, n_users=a.users)
    log = Log(resolve_out(a.out), dict(id=f'controls-bitmap/{world}/{a.profile}/f={f}/{a.db}', date=datetime.date.today().isoformat()))
    wd = Watchdog(log, a.rss_cap_mb, a.db_cap_mb, None, cell_limit=a.cell_limit)
    log.emit('start', rev=git_rev(), scale=f, seed=a.seed, users=a.users)
    target = bitmap_target(a, Path(a.dbdir))
    cell = BitmapCell(a, w, log, wd, target)

    def control(name: str, ok: bool, **more) -> None:
        nonlocal rc
        rc |= not ok
        log.emit('control', name=name, passed=bool(ok), **more)
    try:
        cell.seed()
        qs = (gen.team_queries if a.profile == 'team' else gen.jira_queries if world == 'jira' else gen.confluence_queries)(
            w, n_checks=min(a.checks, 2000))
        cell.build('first')
        cell.open()
        fill_app_table(cell.eng, world, cell.n_objects)
        wd.set_phase('set engine', 3600)
        truth = set_engine_answers(cell, qs, a.control_reverse)
        sizes = dict(checks=len(truth['check']), true=sum(truth['check']), visible={u: len(v) for u, v in truth['lookup'].items()},
                     reverse=len(truth['reverse']), covers_all=sum(c for c, _ in truth['reverse'].values()))

        def judge(name: str) -> None:
            wd.set_phase(name, 3600)
            bad = differences(truth, bitmap_answers(cell, qs, a.control_reverse))
            control(name, not bad, differ=bad, **sizes)
        judge('equals the set engine')
        if f <= 0.001:
            from tests.oracle import Oracle, OracleTuple
            wd.set_phase('oracle', 3600)
            stored = [getattr(RelationTuple, c) for c in ('subject_predicate', 'subject_type', 'subject_name', 'relation',
                                                          'object_type', 'object_name')]
            with cell.eng.connect() as c:
                oracle = Oracle(gen.schema_text(world), [OracleTuple(*t) for t in c.execute(select(*stored))])
            some = range(0, len(qs['checks']), max(1, len(qs['checks']) // 200))
            control('equals the oracle', all(oracle.check(*qs['checks'][i][1]) == truth['check'][i] for i in some), sample=len(some))
        cell.build('rebuild_first_mention')
        judge('equals the set engine, names in the order of first mention')
        cell.build('rebuild_schema_order')
        cell.writes()
        judge('equals the set engine, after writes that were taken back')
        wd.set_phase('applied writes', 3600)
        wrong = judge_applied_writes(cell, qs)
        control('equals the set engine, while writes are applied', not wrong, wrong=wrong, kinds=list(cell.first_ops))

        # Damage: the instrument has to see a wrong view.
        from zanzibar.bitmapengine import BmObj, BmSubj
        heavy = next(u for label, u in qs['lookups'] if label == 'heavy')
        subj, obj = BmSubj.__table__, BmObj.__table__
        lost = {'lookup': subj.c.subj_ord == cell.store._view(cell.sess).ordinal('user', heavy),
                'check': obj.c.relation.in_(('project', 'space', 'parent'))}
        cell.sess.rollback()
        for surface, rows in lost.items():
            with cell.eng.begin() as c:
                c.execute(delete(subj if surface == 'lookup' else obj).where(rows))
            bad = differences(truth, bitmap_answers(cell, qs, a.control_reverse))
            control(f'sees rows lost from the {surface} side', all(
                s in bad for s in (('lookup', 'page', 'sql') if surface == 'lookup' else ('check', 'check_many', 'reverse'))), differ=bad)
            cell.build('rebuild_schema_order')
        judge('equals the set engine, rebuilt after the damage')

        # A delay of 5 ms per statement has to be in every time, once per statement counted.
        delay = 0.005

        def wait(*_a):
            time.sleep(delay)
        event.listen(cell.eng, 'before_cursor_execute', wait)
        slow = {name: cell.repeat(fn, 2)[0] for name, fn in dict(
            lookup=lambda: cell.lookup(heavy), check=lambda: cell.store.check(*qs['checks'][0][1]),
            sql=lambda: cell.sql(cell.lookup(heavy), 'newest')).items()}
        event.remove(cell.eng, 'before_cursor_execute', wait)
        control('a delay per statement shows in the times', all(
            s['statements'] > 0 and s['p50_s'] >= delay * s['statements'] for s in slow.values()), slow=slow)
        control('the cell saw nothing wrong', not cell.wrong, wrong=cell.wrong)
        log.emit('done', rc=int(rc))
        wd.set_phase('done')
    finally:
        cell.close()
        target.cleanup()
    return int(rc)


def main() -> int:
    try:
        return _main()
    finally:
        Watchdog.stop_all()


def arg_parser() -> argparse.ArgumentParser:
    """Every option of every mode; ``full_scale_run`` reads a cell's options with it."""
    p = argparse.ArgumentParser(description='TK-314 Atlassian-tenant scale benchmark (one cell per process)')
    p.add_argument('--mode', choices=['cell', 'controls', 'controls-team', 'controls-bitmap', 'report-bitmap', 'busy-writer', 'full', 'report-full'],
                   default='cell', help='controls-bitmap, report-bitmap: see "BitmapStore cells" in the module text; busy-writer is a child of a cell')
    p.add_argument('--world', choices=['jira', 'confluence'])
    p.add_argument('--profile', choices=['open', 'scoped', 'team'], default='open')
    p.add_argument('--scale', type=float)
    p.add_argument('--group-depth', type=int, default=0, dest='group_depth')
    p.add_argument('--backend', choices=['set', 'set-py', 'graph', 'bitmap'])
    p.add_argument('--seed', type=int, default=20261206)
    p.add_argument('--users', type=int, default=1000)
    p.add_argument('--restricted-share', type=float, default=0.5, dest='restricted_share')
    p.add_argument('--overlap', type=float, default=0.6)
    p.add_argument('--checks', type=int, default=5000)
    p.add_argument('--write-reps', type=int, default=200, dest='write_reps')
    p.add_argument('--skip-lookups', action='store_true')
    p.add_argument('--skip-writes', action='store_true')
    p.add_argument('--pass', choices=['all', 'reads', 'writes'], default='all', dest='pass_',
                   help='TK-325: reads = checks + lookups + reverse (no writes); writes = build + writes only. '
                        'Separate cells, so a write that hits its time limit cannot cost the reads (default all, the TK-314 form)')
    p.add_argument('--lookup-box', type=float, default=120.0, dest='lookup_box',
                   help='cumulative seconds of lookup calls; later subjects are recorded as not run')
    p.add_argument('--reverse-box', type=float, default=60.0, dest='reverse_box')
    p.add_argument('--call-cap', type=float, default=900.0, dest='call_cap',
                   help='watchdog: one lookup call may run this long, then the cell is killed and recorded')
    p.add_argument('--rss-cap-mb', type=float, default=9000.0, dest='rss_cap_mb')
    p.add_argument('--db-cap-mb', type=float, default=9000.0, dest='db_cap_mb')
    p.add_argument('--build-cap', type=float, default=None, dest='build_cap',
                   help='watchdog: graph bulk build wall-clock cap in seconds (900; --mode full: 600 for the graph index, see full_scale.build_cap)')
    p.add_argument('--db', choices=['sqlite', 'pg'], default='sqlite',
                   help='TK-325: where the store lives; pg needs --dsn or ZANZIBAR_TEST_DSN and the live dialect is asserted')
    p.add_argument('--dsn', default=None, help='PostgreSQL DSN for --db pg (default: ZANZIBAR_TEST_DSN)')
    p.add_argument('--issue-mult', type=float, default=1.0, dest='issue_mult',
                   help='team profile: multiply every project issue count (smoke-test knob; 1.0 is the tenant)')
    p.add_argument('--sabotage', choices=['', 'helpdesk_open', 'drop_participants'], default='',
                   help='team profile generator sabotage: the expectation check must go red')
    p.add_argument('--cell-limit', type=float, default=float('inf'), dest='cell_limit',
                   help='watchdog: wall-clock seconds for the WHOLE cell; a breach is recorded (phase wall, cell_time), exit 3')
    p.add_argument('--write-box', type=float, default=120.0, dest='write_box',
                   help='team profile: seconds per write op (the watchdog allows 4x)')
    p.add_argument('--out', default=None)
    p.add_argument('--tag', default='')
    p.add_argument('--only', default='', choices=['', 'sweep', 'confluence'], help='controls: run only the sweep control, or only the Confluence controls (C2, C4)')
    p.add_argument('--dbdir', default=str(ROOT / '.scratch' / '2026-12-05c' / 'tk314-db'),
                   help='SQLite files go here (the team profile: pass a path under .scratch/, never a tracked one)')
    p.add_argument('--lookup-reps', type=int, default=5, dest='lookup_reps', help='bitmap: calls per lookup, page and SQL query')
    p.add_argument('--check-rounds', type=int, default=3, dest='check_rounds', help='bitmap: warm rounds over the check set')
    p.add_argument('--control-reverse', type=int, default=40, dest='control_reverse', help='controls-bitmap: objects asked "who can see this"')
    p.add_argument('--idle-wait', type=float, default=0.0, dest='idle_wait',
                   help='bitmap: before each timed part wait up to this many seconds for a 1-minute load under MAX_LOAD')
    p.add_argument('--free-floor-mb', type=float, default=1000.0, dest='free_floor_mb', help='bitmap: stop when the machine has less memory left')
    p.add_argument('--disk-floor-mb', type=float, default=5000.0, dest='disk_floor_mb', help='bitmap: stop when the disk of --dbdir has less left')
    p.add_argument('--keep-db', action='store_true', dest='keep_db', help='bitmap: leave the SQLite file (default: deleted at the end)')
    f = p.add_argument_group('--mode full (benchmarks/full_scale.py)')
    f.add_argument('--slow-s', type=float, default=2.0, dest='slow_s', help='a lookup is not asked again after a call that takes longer, a check or write is asked twice at most; no p95')
    f.add_argument('--sqlite-cache-mb', type=int, default=None, help='SQLite page cache of each connection, for an extra measurement (default: '
                   'SQLite\'s own 2 MB); give it records of its own (--out), a report takes the last run of a cell')
    f.add_argument('--again', action='store_true', help='run the cell even when --out says it already finished with this code and these options')
    f.add_argument('--seed-cache', default=None, dest='seed_cache',
                   help='keep the seeded database here (PostgreSQL: a database tk334_seed_<key>_<run> on the server) and copy it for each cell')
    f.add_argument('--clients', type=int, default=4, help='processes of the many-client throughput runs')
    f.add_argument('--window', type=float, default=30.0, help='seconds counted per throughput run')
    f.add_argument('--warm-up', type=float, default=5.0, dest='warm_up', help='seconds all clients already work before it')
    f.add_argument('--client-grace', type=float, default=60.0, dest='client_grace', help='an operation under way at the end may take so long, then it is cut')
    f.add_argument('--least', type=float, default=1.0, help='seconds over which the work of others is read, also beside a shorter measurement')
    f.add_argument('--opens', type=int, default=3, help='new processes that open the store')
    f.add_argument('--reverses', type=int, default=100, help='objects asked "who can see Y" and expanded')
    f.add_argument('--wide-reps', type=int, default=5, dest='wide_reps', help='repetitions of a wide write (small ones: --write-reps)')
    f.add_argument('--op-box', type=float, default=600.0, dest='op_box', help='seconds per operation and pass; what did not fit is recorded as not asked')
    f.add_argument('--stage-cap', type=float, default=7200.0, dest='stage_cap', help='seconds per stage, then it is killed and recorded')
    f.add_argument('--group-cap', type=float, default=None, dest='group_cap',
                   help='a question whose subject is a group is cut after so long (default: --call-cap)')
    f.add_argument('--wide-call-cap', type=float, default=None, dest='wide_call_cap',
                   help='a wide write is cut after so long (default: --call-cap); a longer one also lengthens the writes stage')
    f.add_argument('--wide-again-s', type=float, default=600.0, dest='wide_again_s',
                   help='the memory stage does not make a wide write again when its timed call took longer: the figure is taken from that call')
    f.add_argument('--no-throughput', action='store_true', dest='no_throughput', help='leave the throughput stage out')
    f.add_argument('--memory-alone', action='store_true', dest='memory_alone', help='also take every memory call in a process that loads for it and does not fork')
    return p


def _main() -> int:
    p = arg_parser()
    a = p.parse_args()
    if a.mode != 'full':                        # --mode full chooses by engine and stage
        a.build_cap = a.build_cap or 900.0
    if a.mode == 'busy-writer':
        return busy_writer(a)
    if a.mode == 'report-bitmap':
        if not a.out:
            p.error('--mode report-bitmap needs --out, the results file to read')
        print(bitmap_report(resolve_out(a.out)))
        return 0
    if a.mode in ('full', 'report-full'):
        from benchmarks import full_scale
        a.out = a.out or f'tk334_full_{datetime.date.today().isoformat()}.jsonl'
        if a.mode == 'report-full':
            if not resolve_out(a.out).is_file():   # an empty report would pass for a good one (TK-334)
                p.error(f'there is no record file {resolve_out(a.out)}')
            page, failed = full_scale.report_and_verdict(resolve_out(a.out))
            print(page)
            return int(failed)
        if not (a.world and a.scale and a.backend in full_scale.ENGINES) or (a.profile == 'team' and a.world != 'jira'):
            p.error('--mode full needs --world, --scale and --backend set, bitmap or graph; the team profile is Jira only')
        return full_scale.run_cell(a)
    if a.backend == 'bitmap' or a.mode == 'controls-bitmap':
        a.out = a.out or f'tk334_bitmap_{datetime.date.today().isoformat()}.jsonl'
        # Every open warns of the wildcards that go beyond OpenFGA, which both worlds use.
        warnings.filterwarnings('ignore', message='.*', category=UnprovenExtensionWarning)
    if a.mode == 'controls-bitmap':
        return run_bitmap_controls(a)
    a.out = a.out or (f'atlassian_team_{datetime.date.today().isoformat()}.jsonl' if a.profile == 'team' else DEFAULT_OUT)
    if a.mode == 'controls-team':
        return run_team_controls(a)
    if a.mode == 'controls':
        return run_controls(a)
    if a.profile == 'team' and a.world != 'jira':
        p.error('--profile team needs --world jira')
    if not (a.world and a.scale and a.backend):
        p.error('--world, --scale and --backend are required for a cell')
    return run_cell(a)


if __name__ == '__main__':
    sys.exit(main())
