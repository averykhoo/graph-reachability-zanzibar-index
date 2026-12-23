"""TK-314 Atlassian-tenant scale benchmark: ONE cell per process.

Plan: docs/tk314-scale-benchmark-2026-12-06.md. A cell is (world, profile, scale f,
group_depth, backend). Results append to a NEW jsonl under ``benchmarks/results/`` (one
JSON line per phase, so a watchdog kill keeps everything measured before it).

    python -m benchmarks.atlassian_scale_bench --world jira --profile open --scale 0.01 --backend set
    python -m benchmarks.atlassian_scale_bench --world jira --profile open --scale 0.0002 --backend graph
    python -m benchmarks.atlassian_scale_bench --mode controls          # plan section 4

``--backend`` is ``set`` (roaring), ``set-py`` or ``graph``. Confluence on ``graph`` is
REFUSED by the schema compiler (CyclicDerivedDependency, TK-312): the cell records that
refusal as its result, it is never skipped silently.

Differences from ``bulk_scale_bench.py`` (which stays untouched, frozen evidence): the seed
store is an ON-DISK SQLite file written by chunked Core inserts (so the set engine's RSS is
its own, not the seed rows'); latencies are per-call lists, not rates; a watchdog thread
kills the process on an RSS / DB-size / wall-clock breach and records it as a result (exit
code 3); the check mix is stratified and asserted. Writes use ``PRAGMA synchronous=OFF``
(the question is engine compute, not fsync). paranoia=False everywhere.
"""

from __future__ import annotations

import argparse
import datetime
import gc
import hashlib
import json
import os
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import event, text
from sqlmodel import Session, SQLModel, create_engine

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

    def emit(self, phase: str, **kw) -> None:
        rec = dict(cell=self.cell['id'], phase=phase, date=self.cell.get('date', TODAY))
        rec.update(self.base)
        rec.update(kw)
        self.out.parent.mkdir(parents=True, exist_ok=True)
        with self.out.open('a') as fh:
            fh.write(json.dumps(rec, default=str) + '\n')
        print(f'[{phase}] ' + json.dumps(kw, default=str)[:400], flush=True)


class Watchdog(threading.Thread):
    """Polls RSS, DB size and a per-phase deadline every second; on a breach appends a
    ``wall`` record and ``os._exit(3)``. The caller sets the phase with ``set_phase``."""

    def __init__(self, log: Log, rss_cap_mb: float, db_cap_mb: float, db_path: Path | None,
                 cell_limit: float = float('inf')):
        super().__init__(daemon=True)
        self.log, self.rss_cap, self.db_cap, self.db_path = log, rss_cap_mb, db_cap_mb, db_path
        self.phase, self.deadline, self.extra = 'init', float('inf'), {}
        self.cell_deadline = time.monotonic() + cell_limit      # TK-325: a wall-clock limit for the WHOLE cell
        self.start()

    def set_phase(self, name: str, seconds: float = float('inf'), **extra) -> None:
        self.phase, self.deadline, self.extra = name, time.monotonic() + seconds, extra

    def run(self) -> None:
        while True:
            time.sleep(1.0)
            rss = rss_mb('current') or 0.0
            db = (self.db_path.stat().st_size / 1048576.0) if (self.db_path and self.db_path.exists()) else 0.0
            why = None
            if rss > self.rss_cap:
                why = 'rss'
            elif db > self.db_cap:
                why = 'db_size'
            elif time.monotonic() > self.deadline:
                why = 'time'
            elif time.monotonic() > self.cell_deadline:
                why = 'cell_time'
            if why:
                self.log.emit('wall', wall=why, in_phase=self.phase, rss_mb=round(rss, 1),
                              peak_mb=round(rss_mb('peak') or 0, 1), db_mb=round(db, 1), **self.extra)
                os._exit(3)


# ---------------------------------------------------------------------------
# Seeding and backends
# ---------------------------------------------------------------------------

def make_engine(path: Path):
    eng = create_engine(f'sqlite:///{path}')

    @event.listens_for(eng, 'connect')
    def _pragma(dbapi, _):  # noqa: ANN001
        c = dbapi.cursor()
        c.execute('PRAGMA synchronous=OFF')
        c.execute('PRAGMA journal_mode=MEMORY')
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
            eng = make_engine(self.path)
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
            return round(self.path.stat().st_size / 1048576, 1) if self.path.exists() else 0.0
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

def phase_checks(be, qs: list, w: gen.World, log: Log, wd: Watchdog, expect: dict | None = None) -> dict:
    classes = [c for c, _ in qs]
    queries = [q for _, q in qs]
    wd.set_phase('checks', 1800)
    cold, ans = [], []
    for q in queries:
        t0 = time.perf_counter_ns()
        a = bool(be.check(*q))
        cold.append(time.perf_counter_ns() - t0)
        ans.append(a)
    warm_runs = []
    for _ in range(3):
        run = []
        for q in queries:
            t0 = time.perf_counter_ns()
            be.check(*q)
            run.append(time.perf_counter_ns() - t0)
        warm_runs.append(run)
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
    add_ns, rem_ns = [], []
    t_start = time.perf_counter()
    for i in range(reps):
        t0 = time.perf_counter_ns()
        add_fn(i)
        add_ns.append(time.perf_counter_ns() - t0)
        t0 = time.perf_counter_ns()
        rem_fn(i)
        rem_ns.append(time.perf_counter_ns() - t0)
        if time.perf_counter() - t_start > box:
            break
    log.emit('write', op=name, reps=len(add_ns), apply=lat_stats(add_ns), revert=lat_stats(rem_ns),
             boxed=len(add_ns) < reps)


class Writer:
    """Apply a list of ('add'|'remove', raw) in one transaction, per backend."""

    def __init__(self, backend: str, be, sess, ruleset=None, proc=None):
        self.backend, self.be, self.sess, self.ruleset, self.proc = backend, be, sess, ruleset, proc

    def apply(self, ops: list) -> None:
        if self.backend.startswith('set'):
            for op, raw in ops:
                (self.be.add_tuple if op == 'add' else self.be.remove_tuple)(*raw)
            self.sess.commit()
            return
        from zanzibar.graphindex.outbox import outbox_watermark
        from zanzibar.schema import Entity, RelationalTriple
        wm = outbox_watermark(self.sess, 'gidx')
        for op, raw in ops:
            sp = Ellipsis if raw[0] == '...' else raw[0]
            tr = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
            fn = self.be.add_tuple if op == 'add' else self.be.remove_tuple
            for d in self.ruleset.apply(tr):
                fn('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type,
                   d.subject.name, d.relation, d.object.type, d.object.name)
        if self.proc is not None:
            self.proc.run_cascade(wm)
        self.sess.commit()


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
                  for t in ('zanzibar_edge',)}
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
    return Target('sqlite', dbdir)


def run_cell(a) -> int:
    team = a.profile == 'team'
    w = gen.make_world(a.world, a.scale, seed=a.seed, profile=a.profile, group_depth=a.group_depth,
                       n_users=a.users, **({'restricted_share': a.restricted_share, 'overlap': a.overlap}
                                           if a.world == 'confluence' else team_knobs(a) if team else {}))
    cid = f'{a.world}/{a.profile}/f={a.scale}/d={a.group_depth}/{a.backend}' + (f'/{a.tag}' if a.tag else '')
    if team:
        cid += (f'/{a.pass_}' if a.pass_ != 'all' else '') + f'/{a.db}' + (f'/mult={a.issue_mult}' if a.issue_mult != 1.0 else '') + (f'/sab={a.sabotage}' if a.sabotage else '')
    cell = dict(id=cid, **(dict(date=datetime.date.today().isoformat()) if team else {}))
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
             graph_status='REFUSED (TK-312)' if (a.world == 'confluence') else 'runs')
    schema = gen.schema_text(a.world)
    try:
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


def main() -> int:
    p = argparse.ArgumentParser(description='TK-314 Atlassian-tenant scale benchmark (one cell per process)')
    p.add_argument('--mode', choices=['cell', 'controls', 'controls-team'], default='cell')
    p.add_argument('--world', choices=['jira', 'confluence'])
    p.add_argument('--profile', choices=['open', 'scoped', 'team'], default='open')
    p.add_argument('--scale', type=float)
    p.add_argument('--group-depth', type=int, default=0, dest='group_depth')
    p.add_argument('--backend', choices=['set', 'set-py', 'graph'])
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
    p.add_argument('--build-cap', type=float, default=900.0, dest='build_cap',
                   help='watchdog: graph bulk build wall-clock cap in seconds (plan section 3: 15 minutes)')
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
    a = p.parse_args()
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
