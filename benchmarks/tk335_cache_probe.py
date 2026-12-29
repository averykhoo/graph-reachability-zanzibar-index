"""TK-335: is a per-subject bitmap cache that DELETES rows on a write worth building? Measurements M1 and M2.

    python -m benchmarks.tk335_cache_probe --all --outdir DIR [--dsn DSN]    # every world, one process each
    python -m benchmarks.tk335_cache_probe --world open-u40 --out x.json     # one world (this one is a smoke test)
    python -m benchmarks.tk335_cache_probe --report FILE.json ...            # tables, and what each number decides

Design: docs/tk335-roaring-index-plan-2026-12-23.md sections 3.3, 3.7 and 6; what flips:
docs/roaring-build-plan-2026-12-23.md section 3, row M-G. There is no cache yet and no product code is changed.

**M1, the cold fill.** ``Store.lookup_bitmap`` of ``ticket#can_view`` for the person who sees most and for the median
person, with paranoia off and at ``residue``. Cold means a new connection each time; the operating system (and the
PostgreSQL server) still has the pages in memory. The answer is also used in the SQL filter "newest 50 allowed" and
timed there, and it must be exactly the answer read off the index tables, or the run stops.

**M2, what a write costs the cache.** Every person has a cached row. Each write goes through ``Store.catch_up`` (one
write, one index transaction); the two places where the cache would hook in are watched, and section 3.3's rule says
which rows they would delete. All answers before and after are compared: a changed answer whose row the rule would have
kept is a stale row. One stale row, in any world on either database, finished or not, leaves no cache verdict but
``RULE UNSOUND``: keeping the bitmap and rechecking uses the same rule to know what changed. The time the watching takes is subtracted from the write's.

**The hit rate** is worked out from the measured write times and deleted rows (``hit_rate``), not from live readers:
one writer busy a given share of the time, people searching at random moments, the rules of section 3.4. A read is a
hit when its row exists; a deleted row goes at the commit; nobody fills while a write runs; a fill whose row a new
write deletes is lost. Reads never slow each other down or the writer, and a fill is as slow as M1's median
person, so a real hit rate can only be lower.

**Choices the plan left open, fixed 2026-12-23 before any measured run** (agent's calls, PROVISIONAL):

- The plan names writer shares but not how often a person searches, and the hit rate depends on both. The verdict uses one
  search a minute per person (``SEARCH_EVERY_S``); every 10 s and every 10 minutes are shown beside it, and so is the
  break-even: the search interval at which half the reads hit.
- The writes are the routine kinds of the TK-345 count in equal numbers, all targets in turn. Each kind alone is shown too.
  A scoped world has no project that everyone sees, so there that kind does not exist.
- One write is all tuples of an issue in one ``catch_up``, as in the TK-314 bench. A store in the default ``sync`` mode takes one
  transaction per tuple, so it would delete at least as many rows. Writes run at paranoia ``residue``.
- "Cold fill" in the M2 rule is the median person's, at the slower of the two tiers. The largest world of each profile
  decides, and one that flips is enough. While it is not finished the verdict is ``NOT DECIDED``, with what the largest
  finished world says so far beside it. M1 does not need the writes: "is a live answer fast enough" uses a world whose
  M1 is complete on a quiet machine, even if its writes were stopped.

**The full run** (an idle machine, 1-minute load under 1.5, nothing else running). The numbers come from
docs/tk314-scale-results-2026-12-06.md (another machine, SQLite), so they are estimates:

    PYTHONPATH=$PWD:$PWD/src python -m benchmarks.tk335_cache_probe --all --outdir benchmarks/results/tk335-sqlite
    PYTHONPATH=$PWD:$PWD/src python -m benchmarks.tk335_cache_probe --all --outdir benchmarks/results/tk335-pg \\
        --dsn postgresql+psycopg2://postgres@127.0.0.1:5432/scratch
    PYTHONPATH=$PWD:$PWD/src python -m benchmarks.tk335_cache_probe --report benchmarks/results/tk335-*/*.json

- Memory: about 3.5 GB at the peak (building ``scoped-2000``; 2.5 GB for ``open-1000``). A world is stopped at 6 GB.
- Disk: keep 5 GB free (estimated: about 1 GB of tables and as much write-ahead log); its database is deleted when it ends.
- Time per database: builds 15 to 30 minutes in all. Then 15 writes a world: 10 to 60 s for an issue or a level, up to 10
  minutes or more for one team change (it took 34 s at 50 issues in a trial on a shared machine, and grows with the issues).
  So 1.5 to 4 hours is likely, PostgreSQL the longer. No write starts after ``--limit-s`` (2 hours a world), and a world is
  killed at 1.5 times that, so 15 hours is the most.
- The result of a world is rewritten after every step, so a killed run keeps every finished step. Running ``--all`` again skips
  finished worlds and keeps an unfinished file as ``NAME.partial-N.json``; its page covers every file in the directory, those too.
- A large world stopped by the time box leaves the cache verdict open. Run that world again with a longer one, for example
  ``--all --worlds open-1000 --limit-s 21600`` and the same ``--outdir``; it starts from the beginning.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import subprocess
import sys
import tempfile
import time
import warnings
from bisect import bisect_right
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pyroaring import BitMap
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, event, select, text
from sqlalchemy.orm import aliased
from sqlmodel import Session

from benchmarks import atlassian_scale_gen as gen
from benchmarks._harness import rss_mb
from benchmarks.atlassian_scale_bench import Target, live_dialect, seed
from benchmarks.bitmap_lookup_probe import free_gb, load1
from zanzibar import Store, UnprovenExtensionWarning, join_allowed
from zanzibar.graphindex.models import Node, Residue
from zanzibar.graphindex.pairstore import stored_pairs
from zanzibar.graphindex.overlay import Overlay

SID = 'probe'
SEED = 20261206                     # the seed of the TK-345 count, whose writes these are
TARGETS = 3
ROUTINE = ('add_ordinary_issue', 'add_public_issue', 'add_team_member', 'revoke_team_member', 'set_level')
SHAPE = ('ticket', 'can_view')
TIERS = ('off', 'residue')
REPS = 5

# Pre-set: the first four by the plans (I-plan section 6, build plan section 3), the rest here. Never changed after a
# number was seen.
MIN_HIT = 0.50
SHARE = 0.10
FILL_FLIPS = 0.10
FILL_MAX = 0.50
SHARES = (0.01, 0.10, 0.50)
SEARCH_EVERY_S = 60.0
SEARCHES = (10.0, 60.0, 600.0)
MAX_LOAD = 1.5                      # before the start; afterwards this process adds 1
SAMPLE = 200                        # people simulated
ROUNDS = 20                         # writes of each kind, counted after as many that are not

# name -> (profile, f, n_users, issue_mult), smallest first
WORLDS: dict[str, tuple] = {
    'open-200': ('open', 2e-4, 1000, None),
    'scoped-200': ('scoped', 2e-4, 1000, None),
    'open-1000': ('open', 1e-3, 1000, None),
    'scoped-2000': ('scoped', 2e-3, 1000, None),
}
# Never judged. The team world is a small tenant whose people see only their projects; the other two are smoke tests.
EXTRA_WORLDS: dict[str, tuple] = {
    'extra-team': ('team', 0.003, 1000, 0.3),
    'open-u40': ('open', 1e-5, 40, None),
    'scoped-u40': ('scoped', 1e-5, 40, None),
}
LARGEST = {profile: name for name, (profile, *_) in WORLDS.items()}         # a verdict is final only on these
DEFAULT_RUN = ('open-200', 'scoped-200', 'extra-team', 'open-1000', 'scoped-2000')

APP = MetaData()
TICKETS = Table('tk335_ticket', APP, Column('key', String, primary_key=True), Column('created', Integer, index=True))


# ---------------------------------------------------------------------------
# The drop rule (section 3.3), watched at the two places the cache would hook in
# ---------------------------------------------------------------------------

class DropMeter:
    """Which cached rows a write would delete. ``edge`` and ``residue`` hold, per rule, the objects that changed for each
    ``(subject type, name, predicate, object type, relation)``. The name ``*`` means every subject of that type and
    predicate; the type None means every subject there is (an id that no longer names a node)."""

    def __init__(self, store):
        self.store = store
        self.idx, self.proc = store.widx.idx, store.proc
        self.reset()
        real_flush, session = Overlay._send_flips, store.session

        def flush(m):
            if m.session is session and m.store_id == self.idx.store_id:
                t0 = time.perf_counter()
                m.know(i for s, o, _ in m.flips for i in (s, o))
                for s, o, _ in m.flips:
                    a, b = m.names[s], m.names[o]
                    self._note(self.edge, (a[1], a[2], a[0]), (b[1], b[0]), b[2])
                self.hook_s += time.perf_counter() - t0
            real_flush(m)
        Overlay._send_flips = flush
        if self.proc is None:
            return
        assert self.proc.idx is self.idx
        real_store = self.proc._store_residue

        def store_residue(object_type, rel, obj_name, stars, neg, upos):
            t0 = time.perf_counter()
            old_stars, old_neg, old_upos = self.proc._residue_state(object_type, rel, obj_name)
            for s_type, s_pred in old_stars ^ stars:
                self._note(self.residue, (s_type, '*', s_pred), (object_type, rel), obj_name)
            for node_id in (old_neg ^ neg) | (old_upos ^ upos):
                node = self.idx.session.get(Node, node_id)
                subject = (None, '*', None) if node is None else (node.type, node.name, node.predicate)
                self._note(self.residue, subject, (object_type, rel), obj_name)
            self.hook_s += time.perf_counter() - t0
            real_store(object_type, rel, obj_name, stars, neg, upos)
        self.proc._store_residue = store_residue

    def reset(self) -> None:
        self.edge: dict[tuple, set] = {}
        self.residue: dict[tuple, set] = {}
        self.hook_s = 0.0

    @staticmethod
    def _note(into: dict, subject: tuple, shape: tuple, obj: str) -> None:
        into.setdefault((*subject, *shape), set()).add(obj)

    def dropped(self, subjects, shape: tuple, rules=('edge', 'residue')) -> dict[tuple, set]:
        """``{subject: changed objects}`` for the cached rows ``(subject, shape)`` that would be deleted."""
        out: dict[tuple, set] = {}
        for s_type, s_name, s_pred in subjects:
            hit: set = set()
            for rule in rules:
                notes = getattr(self, rule)
                for subject in ((s_type, s_name, s_pred), (s_type, '*', s_pred), (None, '*', None)):
                    hit |= notes.get((*subject, *shape), set())
            if hit:
                out[s_type, s_name, s_pred] = hit
        return out

    def write(self, ops: list) -> tuple[float, float]:
        """Log the tuples, then bring the index up to date in one transaction. Returns the seconds of both, the second
        without the time spent watching."""
        t0 = time.perf_counter()
        for op, raw in ops:
            (self.store.add_tuple if op == 'add' else self.store.remove_tuple)(*raw)
        t1 = time.perf_counter()
        self.reset()
        applied = self.store.catch_up()
        t2 = time.perf_counter()
        assert applied == len(ops), f'{applied} log rows applied for {len(ops)} tuples'
        assert self.store.widx.idx is self.idx and self.store.proc is self.proc, 'the store replaced what is watched'
        return t1 - t0, t2 - t1 - self.hook_s


def write_plan(w, tuples: set) -> list:
    """``[(kind, target, [(op, raw)], [(op, raw) that takes it back])]``, target by target with the routine kinds
    first, so a run stopped early still covers many kinds. The operations are those of
    ``atlassian_scale_bench.py::phase_writes_team`` and ``phase_writes``."""
    r = random.Random(SEED + 7)
    ix, team = w.index, w.profile == 'team'
    users, names = ix.users, ix.groups

    def three(xs) -> list:
        xs = list(xs)
        return r.sample(xs, TARGETS) if len(xs) >= TARGETS else [xs[i % len(xs)] for i in range(TARGETS)] if xs else []

    def issue(p, t, reporter, assignee):
        return [('...', 'project', f'P{p}', 'project', 'ticket', t), ('...', 'user', reporter, 'reporter', 'ticket', t),
                ('...', 'user', assignee, 'assignee', 'ticket', t)]

    def person(p):
        return r.choice(sorted({u for g in ix.proj_teams[p] for u in ix.group_users[g]}) if team else users)

    plan: dict[str, list] = {}
    ordinary = [p for p, k in enumerate(ix.proj_kind) if k == 'ordinary'] if team else range(ix.n_projects)
    plan['add_ordinary_issue'] = [issue(p, f'TW{i}', person(p), person(p)) for i, p in enumerate(three(ordinary))]
    if team:
        public = [ix.pub_project]
    else:
        schemes = {t[5] for t in tuples if t[:5] == ('member', 'organization', 'J', 'browse_grant', 'permission_scheme')}
        public = sorted(int(t[5][1:]) for t in tuples if t[3] == 'scheme' and t[2] in schemes)
    plan['add_public_issue'] = [issue(p, f'TP{i}', r.choice(users), r.choice(users)) for i, p in enumerate(three(public))]
    plan['add_team_member'] = [[('...', 'user', r.choice([u for u in users if u not in ix.group_users[g]]), 'member', 'group', g)]
                               for g in three(names)]
    plan['revoke_team_member'] = [[('...', 'user', r.choice(ix.group_users[g]), 'member', 'group', g)] for g in three(names)]
    plan['set_level'] = [[('...', 'security_level', 'L0', 'security_level', 'ticket', f'T{t}'),
                          ('...', 'user', '*', 'has_level', 'ticket', f'T{t}'),
                          ('...', 'anonymous', '*', 'has_level', 'ticket', f'T{t}')]
                         for t in three([t for t in range(ix.n_issues) if t not in ix.t_level])]
    # not routine: reported only
    plan['add_project_role_member'] = [
        [('...', 'user', r.choice([u for u in users if ('...', 'user', u, 'role_developers', 'project', f'P{p}') not in tuples]),
          'role_developers', 'project', f'P{p}')] for p in three(range(ix.n_projects))]
    if team:
        others = [u for u in users if u not in ix.hd_agents]
        plan['add_helpdesk_issue'] = [
            issue(ix.hd_project, f'TH{i}', r.choice(users), r.choice(ix.hd_agents)) +
            [('...', 'user', u, 'assignee', 'ticket', f'TH{i}') for u in r.sample(others, 3)] for i in range(TARGETS)]
        plan['add_helpdesk_participant'] = [
            [('...', 'user', r.choice([u for u in others if ('...', 'user', u, 'assignee', 'ticket', f'T{t}') not in tuples]),
              'assignee', 'ticket', f'T{t}')] for t in three(range(*ix.proj_range[ix.hd_project]))]
        plan['share_project_with_team'] = [
            [('member', 'group', r.choice([g for g in names if g not in ix.proj_teams[p]]), 'role_developers', 'project', f'P{p}')]
            for p in three(ordinary)]
    out = []
    for kinds in (ROUTINE, [k for k in plan if k not in ROUTINE]):
        for i in range(TARGETS):
            for kind in kinds:
                if i < len(plan[kind]):
                    add, remove = ([(op, raw) for raw in plan[kind][i]] for op in ('add', 'remove'))
                    out.append((kind, i, remove, add) if kind == 'revoke_team_member' else (kind, i, add, remove))
    return out


def all_answers(session, people: list, shape: tuple, number: dict) -> dict[str, BitMap]:
    """What every person (``user:<name>``) may see, read off the index tables in one pass, not through ``lookup``.
    ``number`` gives each object name an integer and grows; the name ``*`` stands for every object of the type."""
    s, o = aliased(Node), aliased(Node)

    def num(name: str) -> int:
        return number.setdefault(name, len(number))
    everyone = BitMap()
    own: dict[str, BitMap] = {p: BitMap() for p in people}
    without: dict[str, BitMap] = {p: BitMap() for p in people}
    who = {i: n for i, n in session.execute(select(s.id, s.name).where(
        s.store_id == SID, s.type == 'user', s.predicate == '...', s.wildcard == ''))}
    at = (o.store_id == SID, o.type == shape[0], o.predicate == shape[1])
    subjects = {i: (n, w) for i, n, w in session.execute(select(s.id, s.name, s.wildcard).where(
        s.store_id == SID, s.type == 'user', s.predicate == '...'))}
    objects = {i: (n, w) for i, n, w in session.execute(select(o.id, o.name, o.wildcard).where(*at))}
    for pair in stored_pairs(session, SID):
        if pair.subject_id not in subjects or pair.object_id not in objects:
            continue
        (s_name, s_star), (o_name, o_star) = subjects[pair.subject_id], objects[pair.object_id]
        if o_star not in ('', 'all'):
            continue
        if s_star == 'any':
            everyone.add(num(o_name))
        elif s_star == '' and s_name in own:
            own[s_name].add(num(o_name))
    r = Residue.__table__.c
    starred = BitMap()
    for o_name, stars, neg, upos in session.execute(
            select(o.name, r.stars, r.neg, r.upos).select_from(Residue.__table__).join(o, o.id == r.object_node_id)
            .where(*at, r.store_id == SID)):
        n = num(o_name)
        if ['user', '...'] in json.loads(stars):
            starred.add(n)
            for i in json.loads(neg):
                if who.get(i) in without:
                    without[who[i]].add(n)
        for i in json.loads(upos):
            if who.get(i) in own:
                own[who[i]].add(n)
    return {p: own[p] | everyone | (starred - without[p]) for p in people}


# ---------------------------------------------------------------------------
# The hit rate (pure)
# ---------------------------------------------------------------------------

def hit_rate(writes: list, people: int, share: float, every_s: float, fill_s: float, *, rounds: int = ROUNDS,
             seed: int = SEED, sample: int = SAMPLE) -> float:
    """The share of reads that find their row, with ``writes`` = ``[(seconds, dropped people)]`` repeated ``rounds`` times
    to warm up and ``rounds`` times counted. Everyone's row is there at the outset, and a person no write concerns keeps it. Before each write of ``d`` seconds the writer rests ``d * (1 - share) / share``.
    Each person reads at random moments, on average every ``every_s``.

    Reads at random moments find the row as often as the row is there, so this adds up the time each person's row is
    there. Only the read that fills an empty row is drawn: it needs the lock free, and ``fill_s`` later the row is there,
    unless a write that deletes it has begun by then."""
    begins, ends, drops = [], [], []
    t = 0.0
    for d, who in list(writes) * (2 * rounds):
        t += d * (1 - share) / share
        begins.append(t)
        t += d
        ends.append(t)
        drops.append(who)
    start, stop = ends[len(ends) // 2 - 1], ends[-1]
    r = random.Random(seed)
    chosen = range(people) if people <= sample else r.sample(range(people), sample)
    there = 0.0
    for person in chosen:
        mine = [i for i, who in enumerate(drops) if person in who]
        if not mine:
            there += stop - start
            continue
        starts = [begins[i] for i in mine]
        t = ends[mine[0]]                           # inside the warm-up: every write occurs in each round
        while t < stop:
            t += r.expovariate(1 / every_s)
            i = bisect_right(begins, t) - 1
            if i >= 0 and t < ends[i]:              # a write is running: answered live, nothing kept
                t = ends[i]
                continue
            k = bisect_right(starts, t)
            gone = ends[mine[k]] if k < len(mine) else stop
            if k == len(mine) or t + fill_s < starts[k]:
                there += max(0.0, min(gone, stop) - max(t + fill_s, start))
            t = gone
    return there / (len(chosen) * (stop - start))


def break_even(writes: list, people: int, share: float, fill_s: float) -> float | None:
    """How rarely, in seconds, a person may search before fewer than ``MIN_HIT`` of the reads hit. None: even constant
    searching does not reach it. inf: a search a day still does."""
    lo, hi = 0.001, 86400.0
    if hit_rate(writes, people, share, lo, fill_s) < MIN_HIT:
        return None
    if hit_rate(writes, people, share, hi, fill_s) >= MIN_HIT:
        return float('inf')
    for _ in range(20):
        mid = (lo * hi) ** 0.5
        if hit_rate(writes, people, share, mid, fill_s) >= MIN_HIT:
            lo = mid
        else:
            hi = mid
    return lo


# ---------------------------------------------------------------------------
# One world
# ---------------------------------------------------------------------------

def wal_engine(path: Path):
    """SQLite as a server would use it: a file in WAL mode, every commit synced (the default)."""
    eng = create_engine(f'sqlite:///{path}', connect_args={'timeout': 60})

    @event.listens_for(eng, 'connect')
    def _wal(dbapi, _):
        dbapi.execute('PRAGMA journal_mode=WAL')
    return eng


def build(eng, tuples: list, schema: str) -> Store:
    """Load the tuples and adopt them as a ``Store`` with a bulk-built index, plus the application's own ticket table."""
    seed(eng, SID, schema, tuples, record=False)
    store, _ = Store.adopt(Session(eng), SID, schema=schema, bulk=True, sync=False, paranoia='off')
    APP.create_all(eng)
    keys = sorted({t[5] for t in tuples if t[4] == SHAPE[0]}, key=lambda k: (len(k), k))
    with eng.begin() as con:
        con.execute(TICKETS.insert(), [dict(key=k, created=i) for i, k in enumerate(keys)])
    if eng.dialect.name == 'postgresql':
        with eng.connect().execution_options(isolation_level='AUTOCOMMIT') as con:
            con.execute(text('ANALYZE'))
    return store


def pick(answers: dict) -> dict[str, str]:
    """The person who sees most, and the one in the middle."""
    order = sorted(answers, key=lambda p: (len(answers[p]), p))
    return dict(widest=order[-1], median=order[len(order) // 2])


def measure_fill(eng, tier: str, person: str, expected: set, reps: int = REPS) -> dict:
    """M1 for one person at one paranoia tier, in seconds."""
    with Session(eng) as s:
        store = Store(s, SID, sync=False, paranoia=tier)
        assert store.paranoia == tier
        fills, newest = [], []
        for _ in range(reps):
            s.rollback()
            eng.dispose()                       # the next statement opens a new connection, with an empty page cache
            s.connection()
            t0 = time.perf_counter()
            got = store.lookup_bitmap('...', 'user', person, object_type=SHAPE[0], relation=SHAPE[1])
            t1 = time.perf_counter()
            allowed = join_allowed(TICKETS.c.key, got, s.connection())
            top = s.execute(select(TICKETS.c.key).where(allowed).order_by(TICKETS.c.created.desc()).limit(50)).scalars().all()
            t2 = time.perf_counter()
            fills.append(t1 - t0)
            newest.append(t2 - t1)
        seen = set(s.execute(select(TICKETS.c.key).where(allowed)).scalars())
        assert seen == expected and not got.unmapped, \
            f'{person}: lookup_bitmap and the index tables disagree on {sorted(seen ^ expected)[:5]}, unmapped {got.unmapped[:5]}'
        assert set(top) <= expected and len(top) == min(50, len(expected))
        t0 = time.perf_counter()
        store.lookup('...', 'user', person, object_type=SHAPE[0], relation=SHAPE[1])
        lookup_s = time.perf_counter() - t0
    return dict(tier=tier, visible=len(expected), fill_s=median(fills), fills=fills, newest50_s=median(newest), lookup_s=lookup_s,
                payload_bytes=len(got.ids))


def median(xs) -> float:
    xs = sorted(xs)
    return xs[len(xs) // 2]


def run_world(name: str, out: Path, workdir: Path, dsn: str | None = None, *, limit_s: float = 7200.0,
              write_tier: str = 'residue', all_kinds: bool = False) -> dict:
    """One world: build, M1, then every planned write. ``out`` is rewritten after each step."""
    profile, f, n_users, mult = {**WORLDS, **EXTRA_WORLDS}[name]
    began = time.monotonic()
    rec: dict = dict(name=name, extra=name in EXTRA_WORLDS, profile=profile, status='starting',
                     dialect='postgresql' if dsn else 'sqlite', write_tier=write_tier, load=[], m1=[], writes=[])

    def save(status: str) -> None:
        rec['status'] = status
        rec['load'].append((status, load1()))
        rec['elapsed_s'] = round(time.monotonic() - began, 1)
        rec['peak_rss_mb'] = round(rss_mb('peak') or 0.0, 1)
        tmp = out.with_suffix('.tmp')
        tmp.write_text(json.dumps(rec, indent=1))
        tmp.replace(out)
        print(f'{name}: {status}', flush=True)

    save('starting')
    place = None
    if dsn:
        place = Target('pg', workdir, dsn)
        place.begin(name)
        rec['pg_schema'] = place.schema_name
        save('created its schema')                  # so that whoever kills this process can drop it
        eng = place.engine()
    else:
        eng = wal_engine(workdir / 'world.sqlite')
    session = None
    try:
        rec.update(live_dialect(eng))           # read off the connection, never off what was asked for
        save('building')
        w = gen.make_world('jira', f, seed=SEED, profile=profile, n_users=n_users, **({} if mult is None else {'issue_mult': mult}))
        tuples = list(gen.generate(w))
        t0 = time.perf_counter()
        store = build(eng, tuples, gen.schema_text('jira'))
        rec['build_s'] = round(time.perf_counter() - t0, 2)
        session = store.session
        people = list(w.index.users)
        with Session(eng) as s:
            rows = sum(1 for _ in stored_pairs(s, SID))
        rec.update(people=len(people), tuples=len(tuples), world=dict(w.counts), closure_rows=rows)
        save('reading every answer')
        number: dict[str, int] = {}
        before = all_answers(session, people, SHAPE, number)
        session.close()

        def named(bits: BitMap) -> set:
            back = {n: k for k, n in number.items()}
            return {back[n] for n in bits}
        for tier in TIERS:
            for who, person in pick(before).items():
                save(f'M1: {who} person, paranoia {tier}')
                rec['m1'].append(dict(who=who, person=person, **measure_fill(eng, tier, person, named(before[person]))))

        session = Session(eng)
        store = Store(session, SID, sync=False, paranoia=write_tier)
        meter = DropMeter(store)
        jobs = [(k, t, add) for k, t, add, _ in write_plan(w, set(tuples)) if all_kinds or k in ROUTINE]
        rec['planned'] = [(k, t) for k, t, _ in jobs]
        subjects = [('user', p, '...') for p in people]
        for n, (kind, target, ops) in enumerate(jobs):
            if time.monotonic() - began > limit_s:
                save(f'STOPPED (time box) before write {n + 1} of {len(jobs)}')
                return rec
            save(f'M2: write {n + 1} of {len(jobs)}, {kind} {target}')
            source_s, seconds = meter.write(ops)
            dropped = meter.dropped(subjects, SHAPE)
            after = all_answers(session, people, SHAPE, number)
            session.rollback()
            changed = {('user', p, '...') for p in people if before[p] != after[p]}
            objects = sorted(map(len, dropped.values()))
            rec['writes'].append(dict(
                kind=kind, target=target, ops=ops, seconds=seconds, source_s=source_s, hook_s=meter.hook_s,
                dropped=[i for i, s in enumerate(subjects) if s in dropped],
                by_edge_rule=len(meter.dropped(subjects, SHAPE, ('edge',))),
                by_residue_rule=len(meter.dropped(subjects, SHAPE, ('residue',))),
                changed=len(changed), missed=sorted(s[1] for s in changed - dropped.keys()),
                objects_per_row=[median(objects), objects[-1]] if objects else [0, 0]))
            before = after
        save('complete')
        return rec
    finally:
        if session is not None:
            session.close()
        eng.dispose()
        if place is not None:
            place.cleanup()


# ---------------------------------------------------------------------------
# What the numbers decide
# ---------------------------------------------------------------------------

def fill_of(world: dict, who: str = 'median') -> float | None:
    """M1: the slower tier's median time for that person; None until both tiers are in."""
    got = {m['tier']: m['fill_s'] for m in world['m1'] if m['who'] == who}
    return max(got.values()) if set(got) == set(TIERS) else None


def stream(world: dict, kinds=ROUTINE) -> list:
    """The writes in the order the writer repeats them: one of each kind in turn, every target used equally often."""
    by = {k: [(x['seconds'], frozenset(x['dropped'])) for x in world['writes'] if x['kind'] == k] for k in kinds}
    by = {k: v for k, v in by.items() if v}
    turns = math.lcm(*map(len, by.values()))
    return [v[i % len(v)] for i in range(turns) for v in by.values()]


def hits(world: dict, share: float = SHARE, every_s: float = SEARCH_EVERY_S, kinds=ROUTINE) -> float | None:
    writes, fill = stream(world, kinds), fill_of(world)
    return hit_rate(writes, world['people'], share, every_s, fill) if writes and fill is not None else None


def _busy(load: list) -> list[str]:
    loads = [x for _, x in load]
    if any(x is None for x in loads):
        return ['the machine load is unknown']
    if loads and (loads[0] > MAX_LOAD or max(loads) > MAX_LOAD + 1):
        return [f'the machine was busy (load {loads[0]} at the start, up to {max(loads)})']
    return []


def unusable_m1(world: dict) -> list[str]:
    """Why this world's M1 cannot be judged. What happened after M1, a time box or a stale row, does not matter to it."""
    if fill_of(world) is None:
        return ['M1 is missing']
    last = max((i for i, (status, _) in enumerate(world['load']) if status.startswith('M1:')), default=len(world['load']))
    return _busy(world['load'][:last + 2])          # the step after the last M1 step was logged when that one ended


def stale_row(world: dict) -> str | None:
    """The first write whose changed answer the drop rule would have kept. True of the rule whatever the load or the status."""
    for x in world['writes']:
        if x['missed']:
            return f'THE DROP RULE IS UNSOUND: {x["kind"]} {x["target"]} changed the answer of {x["missed"][0]} and kept the row'
    return None


def unusable(world: dict) -> list[str]:
    """Why this world's M2 cannot be judged; empty when all of the world can."""
    why = []
    if world['status'] != 'complete':
        why.append(world['status'])
    done = {x['kind'] for x in world['writes']}
    for kind in dict.fromkeys(k for k, _ in world.get('planned', [(k, 0) for k in ROUTINE])):
        if kind in ROUTINE and kind not in done:
            why.append(f'{kind} is missing')
    if fill_of(world) is None:
        why.append('M1 is missing')
    if stale := stale_row(world):
        why.append(stale)
    return why + _busy(world['load'])


def _verdict(largest: dict, bad, yes: str, no: str) -> tuple[str, str | None]:
    """``(verdict, what it is so far)`` for ``{profile: largest judged world}``: ``bad`` in one profile is enough for ``no``,
    ``yes`` needs both, and only a world in ``LARGEST`` counts. The second part is None when the first is final."""
    def on(worlds: dict) -> str:
        return no if any(map(bad, worlds.values())) else yes if len(worlds) == len(LARGEST) else 'NOT DECIDED'
    final = on({p: w for p, w in largest.items() if w['name'] == LARGEST[p]})
    return final, on(largest) if final == 'NOT DECIDED' else None


def decide(worlds: list, every_run: list = ()) -> dict:
    """The M-G row of the build plan and the M1 row of I-plan section 6, for worlds of ONE database. A stale row in any of
    ``every_run`` (the other database, the smoke tests) counts as well: the rule is the same everywhere."""
    named = [w for w in worlds if not w['extra']]
    skipped = [f'{w["name"]}: {reason}' for w in named for reason in unusable(w)]
    stale = list(dict.fromkeys(f'{w["name"]}, {w["dialect"]}: {x}' for w in [*worlds, *every_run] if (x := stale_row(w))))

    def largest(reasons) -> dict:
        out = {}
        for profile in LARGEST:
            fit = [w for w in named if w['profile'] == profile and not reasons(w)]
            if fit:
                out[profile] = max(fit, key=lambda w: (w['world']['issues'], w['status'] == 'complete'))
        return out

    def flips(w: dict, **kw) -> bool:
        return hits(w, **kw) < MIN_HIT and fill_of(w) > FILL_FLIPS
    m1, m2 = largest(unusable_m1), largest(unusable)
    enough, enough_so_far = _verdict(m1, lambda w: fill_of(w) > FILL_MAX, 'YES', 'NO')
    cache, cache_so_far = _verdict(m2, flips, 'DELETE', 'KEEP AND RECHECK')
    if stale:
        cache, cache_so_far = 'RULE UNSOUND', None
    why = [f'{w["name"]}: cold fill {fill_of(w):.3f} s for the median person (too slow over {FILL_MAX:g} s)' for w in m1.values()]
    notes = [f'the {what} waits for {name}, which has no result that can be judged' for what, got, verdict in
             (('answer on live reads', m1, enough), ('cache verdict', m2, cache)) if verdict == 'NOT DECIDED'
             for profile, name in LARGEST.items() if profile not in got or got[profile]['name'] != name]
    for w in m2.values():
        fill, hit, wide, flip = fill_of(w), hits(w), fill_of(w, 'widest'), flips(w)
        alone = {k: hits(w, kinds=(k,)) for k in ROUTINE if any(x['kind'] == k for x in w['writes'])}
        low, high = min(alone, key=alone.get), max(alone, key=alone.get)
        why.append(f'{w["name"]}: hit rate {hit:.0%} at a {SHARE:.0%} writer share (flips under {MIN_HIT:.0%}), cold fill '
                   f'{fill:.3f} s for the median person (flips over {FILL_FLIPS:g} s); one kind of write alone: from '
                   f'{alone[low]:.0%} ({low}) to {alone[high]:.0%} ({high})')
        if not flip and hit < MIN_HIT and wide > FILL_FLIPS:
            notes.append(f'{w["name"]}: the person who sees most ({wide:.3f} s) would flip it')
        for every in SEARCHES:
            if flips(w, every_s=every) != flip:
                notes.append(f'{w["name"]}: with a search every {every:g} s the answer is the other one')
        for kind in alone:
            if flips(w, kinds=(kind,)) != flip:
                notes.append(f'{w["name"]}: with {kind} alone ({alone[kind]:.0%}) the answer is the other one')
    return dict(cache=cache, cache_so_far=cache_so_far, enough=enough, enough_so_far=enough_so_far, stale=stale,
                judged=[w['name'] for w in m2.values()], judged_m1=[w['name'] for w in m1.values()], why=why, notes=notes, skipped=skipped)


MEANING = {
    'RULE UNSOUND': 'build neither form of the cache on this rule: a write changed an answer and section 3.3 kept its row, which '
                    'could be a stale ALLOW; correct the rule in the I-plan and run everything again',
    'KEEP AND RECHECK': 'G3 and G4 build "keep the bitmap, recheck changed objects" instead of delete; correct the I-plan and '
                        'attack it again first',
    'DELETE': 'G3 and G4 build the delete rule as designed (D3 stands)',
    'NOT DECIDED': 'G3 waits: finish the worlds named below on an idle machine',
}
ENOUGH = {
    'NO': f'over {FILL_MAX:g} s for the median person: the cache alone does not meet DEC-42, so build the D3 runner-up or serve '
          'this from the bitmap engine',
    'YES': f'at most {FILL_MAX:g} s for the median person: a miss answered live is within DEC-42',
    'NOT DECIDED': 'the largest world of each profile has no M1 yet',
}


def report(worlds: list) -> str:
    def pct(x) -> str:
        return '-' if x is None else f'{x:.0%}'

    out = ['| world | database | status | people / issues | closure rows | build s | peak MB | load at start, highest |', '|---' * 8 + '|']
    for w in worlds:
        loads = [x for _, x in w['load'] if x is not None] or [None]
        size = f'{w["people"]} / {w["world"]["issues"]} | {w["closure_rows"]:,} | {w["build_s"]}' if 'world' in w else ' | | '
        out.append(f'| {w["name"]} | {w["dialect"]} | {w["status"]} | {size} | {w.get("peak_rss_mb", "")} | {loads[0]}, {max(loads, key=lambda x: x or 0)} |')
    out += ['', '**M1.** Seconds, middle of the repetitions.', '',
            '| world | database | person | sees | paranoia | cold fill | slowest | newest 50 in SQL | plain lookup |', '|---' * 9 + '|']
    for w in worlds:
        for m in w['m1']:
            out.append(f'| {w["name"]} | {w["dialect"]} | {m["who"]} | {m["visible"]:,} | {m["tier"]} | {m["fill_s"]:.4f} | {max(m["fills"]):.4f} '
                       f'| {m["newest50_s"]:.4f} | {m["lookup_s"]:.4f} |')
    out += ['', '**M2.** Cached rows deleted, for each target of the kind.', '',
            '| world | database | write | rows deleted | of | answers changed | by edge rule | by residue rule | objects to recheck, worst middle / most '
            '| index seconds | paranoia | log seconds |', '|---' * 12 + '|']
    for w in worlds:
        for kind in dict.fromkeys(x['kind'] for x in w['writes']):
            ws = [x for x in w['writes'] if x['kind'] == kind]

            def each(f, ws=ws) -> str:
                return ' / '.join(str(f(x)) for x in ws)
            out.append(f'| {w["name"]} | {w["dialect"]} | {kind} | {each(lambda x: len(x["dropped"]))} | {w["people"]} | {each(lambda x: x["changed"])} '
                       f'| {each(lambda x: x["by_edge_rule"])} | {each(lambda x: x["by_residue_rule"])} '
                       f'| {max(x["objects_per_row"][0] for x in ws)} / {max(x["objects_per_row"][1] for x in ws)} '
                       f'| {each(lambda x: format(x["seconds"], ".3f"))} | {w["write_tier"]} | {each(lambda x: format(x["source_s"], ".3f"))} |')
    out += ['', '**M2.** Hit rate, worked out from the two tables above.', '',
            '| world | database | writes | a search every | ' + ' | '.join(f'writer busy {s:.0%}' for s in SHARES) + ' |', '|---' * (4 + len(SHARES)) + '|']
    for w in worlds:
        if not stream(w) or fill_of(w) is None:
            continue
        for every in SEARCHES:
            out.append(f'| {w["name"]} | {w["dialect"]} | routine mix | {every:g} s | ' + ' | '.join(pct(hits(w, s, every)) for s in SHARES) + ' |')
        for kind in dict.fromkeys(x['kind'] for x in w['writes']):
            out.append(f'| {w["name"]} | {w["dialect"]} | only {kind} | {SEARCH_EVERY_S:g} s | '
                       + ' | '.join(pct(hits(w, s, kinds=(kind,))) for s in SHARES) + ' |')
        even = break_even(stream(w), w['people'], SHARE, fill_of(w))
        out.append(f'| {w["name"]} | {w["dialect"]} | routine mix | break-even at {SHARE:.0%}: '
                   + ('never' if even is None else 'always over 50%' if even == float('inf') else f'{even:.3g} s') + ' |' + ' |' * len(SHARES))
    for dialect in dict.fromkeys(w['dialect'] for w in worlds):
        d = decide([w for w in worlds if w['dialect'] == dialect], worlds)

        def so_far(x: str | None) -> str:
            return '' if x in (None, 'NOT DECIDED') else f' So far, on smaller worlds or one profile, not final: {x}.'
        out += ['', f'**What the numbers decide, {dialect}** (M1 judged on {", ".join(d["judged_m1"]) or "nothing"}; M2 on '
                f'{", ".join(d["judged"]) or "nothing"})', '',
                f'- M1 AND M2, hit rate at a {SHARE:.0%} writer share and cold fill: **{d["cache"]}**. {MEANING[d["cache"]]}.'
                + so_far(d['cache_so_far']),
                f'- M1, is a live answer fast enough: **{d["enough"]}**. {ENOUGH[d["enough"]]}.' + so_far(d['enough_so_far'])]
        out += [f'- STALE {x}' for x in d['stale']] + [f'- {x}' for x in d['why']] + [f'- NOTE {x}' for x in d['notes']]
        out += [f'- M2 NOT JUDGED {x}' for x in d['skipped']]
    return '\n'.join(out)


# ---------------------------------------------------------------------------
# Every world, one child process each
# ---------------------------------------------------------------------------

def _put_aside(out: Path) -> None:
    n = 1
    while (to := out.with_name(f'{out.stem}.partial-{n}.json')).exists():
        n += 1
    out.replace(to)


def run_all(names, outdir: Path, dsn: str | None, limit_s: float, rss_cap_mb: float, free_floor_gb: float, idle_wait_s: float = 600.0) -> list:
    """Each unfinished world in its own process. One past the time box finishes its write and stops; one that is still
    running half a box later, or passes a memory limit, is killed. What it measured stays in its file."""
    outdir.mkdir(parents=True, exist_ok=True)
    worlds = []
    dialect = 'postgresql' if dsn else 'sqlite'
    for name in names:
        out = outdir / f'{name}.json'
        if out.exists():
            old = json.loads(out.read_text())
            if old['dialect'] != dialect:
                raise SystemExit(f'{out} holds a {old["dialect"]} run: use another --outdir')
            if old['status'] == 'complete':
                print(f'{name}: already complete, kept', flush=True)
                worlds.append(old)
                continue
            _put_aside(out)
        until = time.monotonic() + idle_wait_s
        while (load1() or 0.0) > MAX_LOAD and time.monotonic() < until:
            time.sleep(5.0)
        with tempfile.TemporaryDirectory(dir=outdir) as work:
            env = dict(os.environ, PYTHONPATH=f'{ROOT}{os.pathsep}{ROOT / "src"}')
            if dsn:
                env['TK335_DSN'] = dsn                      # not on the command line: it may hold a password
            child = subprocess.Popen([sys.executable, '-m', 'benchmarks.tk335_cache_probe', '--world', name, '--out', str(out),
                                      '--workdir', work, '--limit-s', str(limit_s)], cwd=ROOT, env=env)
            deadline, stopped = time.monotonic() + limit_s * 1.5, None
            try:
                while child.poll() is None and not stopped:
                    time.sleep(1.0)
                    free = free_gb()
                    if time.monotonic() > deadline:
                        stopped = 'time box'
                    elif _rss_mb(child.pid) > rss_cap_mb:
                        stopped = 'memory cap'
                    elif free is not None and free < free_floor_gb:
                        stopped = 'machine short of memory'
            finally:
                if child.poll() is None:
                    child.kill()
                rc = child.wait()
                if rc and dsn and out.exists():             # the child may not have cleaned up after itself
                    _drop_schema(dsn, json.loads(out.read_text()).get('pg_schema'))
        rec = json.loads(out.read_text()) if out.exists() else dict(
            name=name, extra=name in EXTRA_WORLDS, profile={**WORLDS, **EXTRA_WORLDS}[name][0], dialect=dialect, status='not started',
            load=[], m1=[], writes=[])
        if rec['status'] != 'complete' and not rec['status'].startswith('STOPPED'):
            rec['status'] = f'STOPPED ({stopped or f"exit code {rc}"}) while {rec["status"]}'
            out.write_text(json.dumps(rec, indent=1))
            print(f'{name}: {rec["status"]}', flush=True)
        worlds.append(rec)
    return worlds


def _drop_schema(dsn: str, schema: str | None) -> None:
    if schema:
        eng = create_engine(dsn, isolation_level='AUTOCOMMIT')
        with eng.connect() as con:
            con.execute(text(f'drop schema if exists {schema} cascade'))
        eng.dispose()


def _rss_mb(pid: int) -> float:
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 0.0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--all', action='store_true', help=f'{", ".join(DEFAULT_RUN)}: one child process each')
    ap.add_argument('--worlds', nargs='*', choices=[*WORLDS, *EXTRA_WORLDS], help='with --all: only these')
    ap.add_argument('--world', choices=[*WORLDS, *EXTRA_WORLDS])
    ap.add_argument('--out', type=Path)
    ap.add_argument('--outdir', type=Path)
    ap.add_argument('--workdir', type=Path)
    ap.add_argument('--dsn', default=os.environ.get('TK335_DSN'), help='a PostgreSQL scratch database; without it, a SQLite file')
    ap.add_argument('--write-tier', choices=TIERS, default='residue', help='paranoia during the writes')
    ap.add_argument('--all-kinds', action='store_true', help='with --world: also the writes that are not routine')
    ap.add_argument('--limit-s', type=float, default=7200.0, help='per world: no write starts after this')
    ap.add_argument('--rss-cap-mb', type=float, default=6000.0)
    ap.add_argument('--free-floor-gb', type=float, default=2.0)
    ap.add_argument('--report', nargs='+', type=Path, help='result files')
    a = ap.parse_args(argv)
    warnings.filterwarnings('ignore', category=UnprovenExtensionWarning)      # the Jira schema; once per store opened
    if a.report:
        print(report([json.loads(p.read_text()) for p in a.report]))
    elif a.all:
        if not a.outdir:
            ap.error('--all needs --outdir')
        if a.all_kinds or a.write_tier != 'residue':
            ap.error('--all-kinds and --write-tier go with --world')
        run_all(a.worlds or DEFAULT_RUN, a.outdir.resolve(), a.dsn, a.limit_s, a.rss_cap_mb, a.free_floor_gb)
        # Every file there, the ones put aside too: a stale row an earlier run saw must not drop out of the verdict.
        print(report([json.loads(p.read_text()) for p in sorted(a.outdir.glob('*.json'))]))
    elif a.world:
        if not a.out:
            ap.error('--world needs --out')
        with tempfile.TemporaryDirectory(dir=a.workdir) as work:
            run_world(a.world, a.out.resolve(), Path(work), a.dsn, limit_s=a.limit_s, write_tier=a.write_tier, all_kinds=a.all_kinds)
    else:
        ap.error('nothing to do: --all, --world or --report')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
