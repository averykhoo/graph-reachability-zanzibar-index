"""TK-345: would the graph index's closure be cheaper as counting bitmaps? COUNTS AND BYTES ONLY.

    python -m benchmarks.tk345_closure_blobs --all --outdir DIR      # every world, smallest first
    python -m benchmarks.tk345_closure_blobs --world team-f0.003-m0.05 --out x.json
    python -m benchmarks.tk345_closure_blobs --report FILE.json ...  # table and verdict

Design and pre-set thresholds: docs/tk335-roaring-index-plan-2026-12-23.md section 4.2. Results:
docs/tk345-closure-blobs-2026-12-23.md. No product code is changed: single writes are applied to the
shipped index, and what a blob-shaped closure WOULD have had to write is worked out from the closure
rows before and after. No time is recorded anywhere, so load on the machine does not matter.

**The blob form.** For each direction (``s2o`` subject to objects, ``o2s`` object to subjects), node and
block (neighbour id >> 16) one roaring bitmap of the neighbours' low 16 bits, per KIND:

- ``exist``      the pair is in the closure (``indirect_edge_count`` > 0; that column is the TOTAL number of paths)
- ``count.K``    binary digit K of (paths - 1); absent while every pair has one path
- ``direct``     the pair has a direct edge
- ``direct.K``   binary digit K of (direct edges - 1); absent unless one pair holds several direct edges

``Edge.derived`` is not represented (section 4.3 keeps direct edges as rows for it).

**Choices the design left open, fixed before the first large run.** A kind is judged by its WORST target,
and ``blobs`` is the sum over both directions and all kinds; the count of ``exist`` blobs alone, the most
favourable reading for GO, is reported beside it. Every world gets all five routine kinds: ``set_level`` is
not in ``phase_writes_team``, so the operation of ``phase_writes`` is used there; in the open worlds a "public"
issue is one in a project whose scheme grants browse to the whole organization (what the team profile calls
public). Gross row-writes come from TEMP triggers, not from statement text, because one batched INSERT
carries many rows. With fewer than two completed worlds there is NO VERDICT.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import event
from sqlmodel import Session

from benchmarks import atlassian_scale_gen as gen
from zanzibar.setengine import RoaringSets
from zanzibar.setengine.models import RelationTuple

SEED = 20261206
BLOCK_BITS = 16
LOW = (1 << BLOCK_BITS) - 1
DIRECTIONS = ('s2o', 'o2s')
TARGETS = 3
ROUTINE = ('add_ordinary_issue', 'add_public_issue', 'add_team_member', 'revoke_team_member', 'set_level')
# Pre-set in section 4.2 (2026-12-23). Never changed after a number was seen.
MIN_FALL = 10.0
MAX_REST = 0.20
MIN_STORAGE_FALL = 10.0
FALLBACK_ROW_BYTES = 162.0          # TK-325: 130 MB for 801k closure rows, other tables included

# name -> (profile, f, n_users, issue_mult). Section 4.2's list, in the order they are run.
WORLDS: dict[str, tuple] = {
    'open-u40': ('open', 1e-5, 40, None),
    'open-u120': ('open', 1e-5, 120, None),
    'open-u360': ('open', 1e-5, 360, None),
    'team-f0.003-m0.05': ('team', 0.003, 1000, 0.05),
    'team-f0.003-m0.3': ('team', 0.003, 1000, 0.3),
    'team-f0.01-m0.3': ('team', 0.01, 1000, 0.3),
    'team-f0.02-m0.3': ('team', 0.02, 1000, 0.3),
    'team-f0.003-m1.0': ('team', 0.003, 1000, 1.0),
}
# NOT in section 4.2: every team world above has 30 people (``gen.TEAM_MIN_USERS`` clamps 1000 * f), so
# none of them grows people. This one does. Reported, never used for the verdict.
EXTRA_WORLDS: dict[str, tuple] = {
    'extra-team-f0.06-m0.05': ('team', 0.06, 1000, 0.05),
}


# ---------------------------------------------------------------------------
# The blob form (pure)
# ---------------------------------------------------------------------------
# A closure is ``{subject << 32 | object: (direct_edge_count, indirect_edge_count)}``.

class BlobMismatch(AssertionError):
    """The blobs do not decode to the closure rows they were built from."""


def pair(subject: int, obj: int) -> int:
    return subject << 32 | obj


def _digits(value: int):
    k = 0
    while value:
        if value & 1:
            yield k
        value >>= 1
        k += 1


def _kinds(direct: int, paths: int) -> list[str]:
    kinds = ['exist'] + [f'count.{k}' for k in _digits(paths - 1)]
    if direct:
        kinds += ['direct'] + [f'direct.{k}' for k in _digits(direct - 1)]
    return kinds


def build_blobs(closure: dict) -> dict:
    """``{(direction, kind, node, block): serialized bitmap}`` for the whole closure."""
    lists: dict[tuple, list] = {}
    memo: dict[tuple, list[str]] = {}
    for key, counts in closure.items():
        s, o = key >> 32, key & 0xFFFFFFFF
        kinds = memo.get(counts)
        if kinds is None:
            kinds = memo[counts] = _kinds(*counts)
        for kind in kinds:
            lists.setdefault(('s2o', kind, s, o >> BLOCK_BITS), []).append(o & LOW)
            lists.setdefault(('o2s', kind, o, s >> BLOCK_BITS), []).append(s & LOW)
    return {key: RoaringSets.serialize(RoaringSets.new(lows)) for key, lows in lists.items()}


def decode(blobs: dict, direction: str) -> dict:
    """The closure ONE direction's blobs stand for."""
    paths: dict[int, int] = {}
    direct: dict[int, int] = {}
    extra: list[tuple] = []
    for (way, kind, node, block), payload in blobs.items():
        if way != direction:
            continue
        for low in RoaringSets.deserialize(payload):
            other = block << BLOCK_BITS | low
            key = pair(node, other) if direction == 's2o' else pair(other, node)
            if kind == 'exist':
                paths[key] = paths.get(key, 0) + 1
            elif kind == 'direct':
                direct[key] = direct.get(key, 0) + 1
            else:
                name, digit = kind.split('.')
                extra.append((name, key, 1 << int(digit)))
    for name, key, value in extra:
        into = paths if name == 'count' else direct
        into[key] = into.get(key, 0) + value
    return {key: (direct.get(key, 0), n) for key, n in paths.items()}


def assert_blobs_equal_rows(blobs: dict, closure: dict, where: str) -> None:
    for direction in DIRECTIONS:
        got = decode(blobs, direction)
        if got != closure:
            wrong = [k for k in got.keys() | closure.keys() if got.get(k) != closure.get(k)]
            k = min(wrong)
            raise BlobMismatch(f'{where}: {direction} blobs differ from the closure rows on {len(wrong)} of '
                               f'{len(closure)} pairs; first {k >> 32}->{k & 0xFFFFFFFF}: blobs say '
                               f'{got.get(k)}, row says {closure.get(k)} (direct, paths)')


def changed_pairs(before: dict, after: dict) -> set:
    return {k for k, _ in before.items() ^ after.items()}


def changed_blobs(before: dict, after: dict) -> set:
    return {k for k, _ in before.items() ^ after.items()}


def blob_counts(keys) -> dict:
    """Changed blobs per direction and kind."""
    out: dict = {d: {} for d in DIRECTIONS}
    for direction, kind, _, _ in keys:
        out[direction][kind] = out[direction].get(kind, 0) + 1
    return out


def scatter(node_id: int) -> int:
    """A bijection of the 32-bit ids that puts neighbours in different blocks."""
    return node_id * 2654435761 & 0xFFFFFFFF


def remap(closure: dict, ids) -> dict:
    return {pair(ids(k >> 32), ids(k & 0xFFFFFFFF)): v for k, v in closure.items()}


def scattered_fall(before: dict, after: dict) -> dict:
    """CONTROL: closure rows changed / (node, block) places changed, per direction, with ids scattered.
    Every changed pair then has a block to itself, so this must be near 1."""
    pairs = changed_pairs(before, after)
    if not pairs:
        return {}
    keys = changed_blobs(*(build_blobs(remap({k: c[k] for k in pairs if k in c}, scatter)) for c in (before, after)))
    return {d: len(pairs) / len({(n, b) for way, _, n, b in keys if way == d}) for d in DIRECTIONS}


# ---------------------------------------------------------------------------
# Id orders and storage
# ---------------------------------------------------------------------------

def grouped_ids(nodes: list, project_of: dict, moved: float = 0.0, seed: int = SEED) -> dict:
    """New ids with each project in its own aligned power-of-two range (like an IP subnet), biggest
    first, inside it by (type, predicate, name). ``nodes`` is ``[(id, type, name, predicate)]``. With
    ``moved`` that share of issues was numbered while it still belonged to another project (decay)."""
    where = dict(project_of)
    projects = sorted(set(project_of.values()))
    if moved:
        r = random.Random(seed)
        tickets = sorted(where)
        for t in r.sample(tickets, int(round(moved * len(tickets)))):
            where[t] = r.choice([p for p in projects if p != where[t]])
    groups: dict = {}
    for nid, typ, name, pred in nodes:
        home = name if typ == 'project' else where.get(name) if typ == 'ticket' else None
        groups.setdefault(home, []).append((typ, pred, name, nid))
    out, base = {}, 1
    for home in sorted(groups, key=lambda g: (-len(groups[g]), str(g))):
        size = 1 << (len(groups[home]) - 1).bit_length()
        base = (base + size - 1) // size * size
        for i, row in enumerate(sorted(groups[home])):
            out[row[3]] = base + i
        base += size
    return out


def stored_blob_bytes(blobs: dict) -> int | None:
    """Pages used when the blobs are kept in the table section 4.3 sketches, its key index included."""
    con = sqlite3.connect(':memory:')
    con.execute('create table closure_blob (id integer primary key, store_id text not null, direction integer not null, '
                'node_id integer not null, slice text not null, block integer not null, payload blob not null, '
                'unique (store_id, direction, node_id, slice, block))')
    con.executemany('insert into closure_blob (store_id, direction, node_id, slice, block, payload) values (?,?,?,?,?,?)',
                    (('gidx', DIRECTIONS.index(d), n, k, b, blobs[d, k, n, b])
                     for d, k, n, b in sorted(blobs, key=lambda x: (x[0], x[2], x[1], x[3]))))
    try:
        return table_bytes(con, 'closure_blob')
    finally:
        con.close()


def table_bytes(con, table: str) -> int | None:
    """Pages of a table and all its indexes; None where SQLite was built without ``dbstat``."""
    try:
        return con.execute('select sum(pgsize) from dbstat where name in '
                           '(select name from sqlite_schema where tbl_name = ?)', (table,)).fetchone()[0]
    except sqlite3.OperationalError:
        return None


def world_shape(con, closure: dict, blobs: dict, project_of: dict) -> dict:
    """Item 6 of section 4.2: once per world, before any write."""
    exist = [len(RoaringSets.deserialize(p)) for (_, kind, _, _), p in blobs.items() if kind == 'exist']
    exist.sort()
    nodes = con.execute("select id, type, name, predicate from zanzibar_node_v2 where store_id = 'gidx'").fetchall()
    orders = {'as_built': blobs}
    for name, ids in (('grouped', grouped_ids(nodes, project_of).__getitem__),
                      ('grouped_10pct_moved', grouped_ids(nodes, project_of, moved=0.10).__getitem__),
                      ('scattered', scatter)):
        orders[name] = build_blobs(remap(closure, ids))
    edge_bytes = table_bytes(con, 'zanzibar_edge_v2')
    return dict(
        nodes=len(nodes), max_node_id=max(n[0] for n in nodes), closure_rows=len(closure),
        direct_rows=sum(1 for d, _ in closure.values() if d),
        path_counts={str(k): v for k, v in sorted(Counter(c for _, c in closure.values()).items())},
        direct_counts={str(k): v for k, v in sorted(Counter(d for d, _ in closure.values() if d).items())},
        pairs_per_exist_blob=dict(blobs=len(exist), median=exist[len(exist) // 2], max=exist[-1],
                                  mean=round(sum(exist) / len(exist), 2)),
        order_payload_bytes={n: sum(map(len, b.values())) for n, b in orders.items()},
        order_blobs={n: len(b) for n, b in orders.items()},
        exist_payload_bytes={d: sum(len(p) for k, p in blobs.items() if k[:2] == (d, 'exist')) for d in DIRECTIONS},
        row_storage_bytes=edge_bytes, blob_storage_bytes=stored_blob_bytes(blobs),
        row_bytes=edge_bytes / len(closure) if edge_bytes else FALLBACK_ROW_BYTES,
        row_bytes_source='dbstat' if edge_bytes else 'TK-325 upper bound')


# ---------------------------------------------------------------------------
# Counting one write
# ---------------------------------------------------------------------------

TALLIED = {'zanzibar_edge_v2': 'edge', 'zanzibar_delta_outbox_v2': 'outbox', 'zanzibar_residue_v2': 'residue',
           'zanzibar_residue_ref_v2': 'residue_ref'}


def read_closure(path: Path) -> dict:
    con = sqlite3.connect(path)
    memo: dict = {}
    try:
        return {s << 32 | o: memo.setdefault((d, i), (d, i)) for s, o, d, i in con.execute(
            "select subject_id, object_id, direct_edge_count, indirect_edge_count from zanzibar_edge_v2 where store_id = 'gidx'")}
    finally:
        con.close()


class Meter:
    """Counts what one write does, on an engine whose tables already exist: every row written (TEMP triggers, so
    a batched statement counts each of its rows), every statement, and whether it was issued under
    ``ReachabilityIndex._add_direct_edge_unsafe`` or while the closure and outbox rows of a write call are sent
    (since 2026-12-25 the rows go out when the call ends). Create it before the engine's first connection."""

    def __init__(self, engine, path: Path):
        self.path = path
        self.inside = 0
        self.reset()

        @event.listens_for(engine, 'connect')
        def _install(dbapi, _):
            dbapi.create_function('tk345_tally', 2, self._row)
            for table, short in TALLIED.items():
                for op in ('insert', 'update', 'delete'):
                    dbapi.execute(f'create temp trigger tk345_{short}_{op} after {op} on main.{table} '
                                  f"begin select tk345_tally('{short}', '{op}'); end")

        @event.listens_for(engine, 'before_cursor_execute')
        def _statement(_conn, _cur, statement, _params, _ctx, _many):
            self.statements += 1
            if not self.inside:
                self.outside += 1
                if statement.lstrip().split(None, 1)[0].upper() != 'SELECT' and 'zanzibar_edge_v2' in statement:
                    self.edge_outside += 1

    def reset(self) -> None:
        self.rows: Counter = Counter()
        self.statements = self.outside = self.edge_outside = self.reconciles = 0

    def _row(self, table, op):
        self.rows[table, op] += 1

    def attach(self, idx, proc=None) -> None:
        def counted(real):
            def closure_update(*a, **kw):
                self.inside += 1
                try:
                    return real(*a, **kw)
                finally:
                    self.inside -= 1
            return closure_update
        idx._add_direct_edge_unsafe = counted(idx._add_direct_edge_unsafe)
        real_call = idx._write_call

        @contextmanager
        def write_call():
            with real_call() as m:
                for name in ('_send_edges', '_insert_edges', '_send_flips'):
                    if name not in vars(m):             # a call inside a call shares its overlay
                        setattr(m, name, counted(getattr(m, name)))
                yield m
        idx._write_call = write_call
        if proc is not None:
            real_record = proc._record_answers

            def record(key, ctx, stars):        # people whose membership is evaluated
                self.reconciles += sum(1 for s in ctx.subjects if s[0] == '...')
                return real_record(key, ctx, stars)
            proc._record_answers = record
            real_decide = proc._decide_piece

            def decide(piece):              # the same, for the people of a block
                for g in piece.groups:
                    names = g.names if g.names is not None else (
                        [('...',)] * len(g.people) + [s for s, _ in g.usersets])
                    self.reconciles += sum(1 for s in names if s[0] == '...') * len(g.objects)
                return real_decide(piece)
            proc._decide_piece = decide

    def measure(self, before: dict, before_blobs: dict, write) -> tuple[dict, dict, dict]:
        """Run ``write`` (which commits) and return (counts, closure after, blobs after)."""
        self.reset()
        write()
        edge = {op: self.rows['edge', op] for op in ('insert', 'update', 'delete')}
        after = read_closure(self.path)
        after_blobs = build_blobs(after)
        assert_blobs_equal_rows(after_blobs, after, 'after the write')
        pairs = changed_pairs(before, after)
        gross = sum(edge.values())
        assert gross >= len(pairs) and edge['insert'] - edge['delete'] == len(after) - len(before), \
            f'the row tally {edge} does not explain {len(before)} -> {len(after)} rows, {len(pairs)} changed'
        keys = changed_blobs(before_blobs, after_blobs)
        by = blob_counts(keys)
        fall = scattered_fall(before, after)
        assert all(1.0 <= x <= 1.1 for x in fall.values()), f'scattered ids must give about 1 row per blob, got {fall}'
        return dict(
            rows=dict(inserted=len(after.keys() - before.keys()), deleted=len(before.keys() - after.keys()),
                      updated=len(before.keys() & after.keys() & pairs), changed=len(pairs), gross=gross),
            blobs=dict(total=len(keys), exist=sum(by[d].get('exist', 0) for d in DIRECTIONS), by=by),
            changed_bytes=sum(len(after_blobs.get(k, b'')) for k in keys),
            statements=self.statements, statements_outside=self.outside, edge_writes_outside=self.edge_outside,
            outbox=sum(self.rows['outbox', op] for op in ('insert', 'update', 'delete')),
            residue=sum(self.rows['residue', op] for op in ('insert', 'update', 'delete')),
            residue_ref=sum(self.rows['residue_ref', op] for op in ('insert', 'update', 'delete')),
            reconcile_subject=self.reconciles,
            scattered_rows_per_blob={d: round(x, 4) for d, x in fall.items()}), after, after_blobs


# ---------------------------------------------------------------------------
# The writes
# ---------------------------------------------------------------------------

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


def _as_rows(session, store_id: str) -> None:
    """Make ``store_id`` an empty index that keeps a row for each pair: this tool measures the
    closure as rows, and no public call makes such a store (a new one keeps sets)."""
    from zanzibar.graphindex.models import IndexStore
    from zanzibar.graphindex.pairform import start_in_rows_form
    session.add(IndexStore(id=store_id))
    session.flush()
    start_in_rows_form(session, store_id)
    session.commit()


def build_world(name: str, workdir: Path):
    """Generate, seed and bulk-build one world. Returns (world, tuples, database file, compiled RuleSet)."""
    from benchmarks.atlassian_scale_bench import make_engine, seed
    from zanzibar.store import build_index
    profile, f, n_users, mult = {**WORLDS, **EXTRA_WORLDS}[name]
    w = gen.make_world('jira', f, seed=SEED, profile=profile, n_users=n_users, **({} if mult is None else {'issue_mult': mult}))
    tuples = list(gen.generate(w))
    base = workdir / 'base.sqlite'
    eng = make_engine(base)
    seed(eng, 'src', gen.schema_text('jira'), tuples)
    with Session(eng) as s:
        _as_rows(s, 'gidx')
        ruleset = build_index(s, 'src', index_store_id='gidx', bulk=True).ruleset
    eng.dispose()
    return w, set(tuples), base, ruleset


def open_meter(path: Path, ruleset):
    """A copy of the world opened for writing: (engine, session, Meter, Writer)."""
    from benchmarks.atlassian_scale_bench import Writer, make_engine
    from zanzibar.graphindex.processor import DeltaProcessor
    from zanzibar.store.schema_io import open_graph_index
    eng = make_engine(path)
    meter = Meter(eng, path)
    sess = Session(eng)
    widx, _ = open_graph_index(sess, 'gidx', ruleset=ruleset)      # no invariant hooks: paranoia is off
    proc = DeltaProcessor(widx, ruleset.compiled)
    meter.attach(widx.idx, proc)
    return eng, sess, meter, Writer('graph', widx, sess, ruleset, proc)


def zero_columns(counts: dict) -> dict:
    """Every number in a write's record that must be 0 when the write changed nothing (the statement
    counts are excluded: an empty write may still read)."""
    return dict(counts['rows'], blobs=counts['blobs']['total'], **{k: counts[k] for k in (
        'changed_bytes', 'outbox', 'residue', 'residue_ref', 'reconcile_subject')})


def run_world(name: str, out: Path, workdir: Path) -> dict:
    """One world: shape, the control write that changes nothing, then every planned write on a fresh copy.
    ``out`` is rewritten after each write, so a stopped run keeps what it has."""
    rec: dict = dict(name=name, extra=name in EXTRA_WORLDS, status='building', writes=[])

    def save(status: str) -> None:
        rec['status'] = status
        tmp = out.with_suffix('.tmp')
        tmp.write_text(json.dumps(rec, indent=1))
        tmp.replace(out)
        print(f'{name}: {status}', flush=True)

    save('building')
    w, tuples, base, ruleset = build_world(name, workdir)
    rec.update(tuples=len(tuples), world=w.counts, profile=w.profile)
    save('counting the built index')
    before = read_closure(base)
    blobs = build_blobs(before)
    assert_blobs_equal_rows(blobs, before, 'before any write')
    con = sqlite3.connect(base)
    project_of = {n: p for p, n in con.execute(
        f"select subject_name, object_name from {RelationTuple.__tablename__} where relation = 'project' and object_type = 'ticket'")}
    rec['shape'] = world_shape(con, before, blobs, project_of)
    con.close()
    work = workdir / 'work.sqlite'
    jobs = [('nothing', 0, [], [])] + write_plan(w, tuples)
    for n, (kind, target, ops, back) in enumerate(jobs):
        save(f'writing {n + 1} of {len(jobs)}: {kind} {target}')
        shutil.copyfile(base, work)
        eng, sess, meter, writer = open_meter(work, ruleset)
        try:
            counts, after, after_blobs = meter.measure(before, blobs, partial(writer.apply, ops))
            if kind == 'nothing':
                assert not any(zero_columns(counts).values()), f'a write that changes nothing was counted: {counts}'
                rec['nothing'] = counts
                continue
            rec['writes'].append(dict(kind=kind, target=target, step='apply', ops=ops, **counts))
            save(f'taking back {n + 1} of {len(jobs)}: {kind} {target}')
            undone, _, _ = meter.measure(after, after_blobs, partial(writer.apply, back))
            rec['writes'].append(dict(kind=kind, target=target, step='take_back', ops=back, **undone))
        finally:
            sess.close()
            eng.dispose()
    save('complete')
    return rec


# ---------------------------------------------------------------------------
# Verdict
# ---------------------------------------------------------------------------

def exist_only_fall(writes: list) -> float | None:
    """Worst gross rows / ``exist`` blobs, over the writes that change any: the reading most favourable to GO."""
    return min((x['rows']['gross'] / x['blobs']['exist'] for x in writes if x['blobs']['exist']), default=None)


def judge_world(world: dict) -> tuple[dict, list[str]]:
    """Per routine kind the WORST of its targets, and every reason this world does not support GO."""
    rows: dict = {}
    why: list[str] = []
    for kind in ROUTINE:
        ws = [x for x in world['writes'] if x['kind'] == kind and x['step'] == 'apply']
        if len({x['target'] for x in ws}) < TARGETS:
            why.append(f'{world["name"]}: {kind} is missing ({len(ws)} of {TARGETS} targets)')
            continue
        idle = [x for x in ws if not x['blobs']['total'] or not x['statements']]
        if idle:
            why.append(f'{world["name"]}: {kind} target {idle[0]["target"]} changed nothing, so it shows nothing')
            continue
        fall = min(x['rows']['gross'] / x['blobs']['total'] for x in ws)
        by = max(x['changed_bytes'] / (x['rows']['gross'] * world['shape']['row_bytes']) for x in ws)
        rest = max(x['statements_outside'] / x['statements'] for x in ws)
        rows[kind] = dict(fall=fall, bytes_ratio=by, rest=rest,
                          fall_exist_only=exist_only_fall(ws))
        if fall < MIN_FALL:
            why.append(f'{world["name"]}: {kind} rows / blobs {fall:.2f} is under {MIN_FALL:g}')
        if by > 1.0:
            why.append(f'{world["name"]}: {kind} changed blob bytes are {by:.2f} of the row bytes they replace')
        if rest > MAX_REST:
            why.append(f'{world["name"]}: {kind} rest {rest:.2f} is over {MAX_REST:.2f}')
    return rows, why


def storage_fall(world: dict) -> float | None:
    shape = world.get('shape') or {}
    if not shape.get('row_storage_bytes') or not shape.get('blob_storage_bytes'):
        return None
    return shape['row_storage_bytes'] / shape['blob_storage_bytes']


def decide(worlds: list) -> dict:
    """Section 4.2's verdict, from counts alone. Extra worlds are ignored. A world that was stopped is
    listed as missing and never judged; a world that says it is complete but lacks a routine kind fails."""
    named = [w for w in worlds if not w.get('extra')]
    done = sorted((w for w in named if w['status'] == 'complete'), key=lambda w: w['shape']['closure_rows'])
    missing = [f'{w["name"]}: {w["status"]}' for w in named if w['status'] != 'complete']
    used = done[-2:]
    if len(used) < 2:
        return dict(verdict='NO VERDICT', used=[w['name'] for w in used], why=['fewer than two completed worlds'], missing=missing)
    why = [reason for w in used for reason in judge_world(w)[1]]
    falls = [storage_fall(w) for w in named if w.get('shape')]
    if not why:
        verdict = 'GO'
    elif all(x is not None and x >= MIN_STORAGE_FALL for x in falls):
        verdict = 'STORAGE ONLY'
    else:
        verdict = 'NO-GO'
    return dict(verdict=verdict, used=[w['name'] for w in used], why=why, missing=missing)


def report(worlds: list) -> str:
    """Markdown tables and the verdict."""
    out = ['| world | status | people | issues | closure rows | direct | max paths | row bytes each | rows on disk | blobs on disk | fall |',
           '|---|---|---|---|---|---|---|---|---|---|---|']
    for w in worlds:
        s = w.get('shape')
        if not s:
            out.append(f'| {w["name"]} | {w["status"]} |' + ' |' * 9)
            continue
        fall = storage_fall(w)
        out.append(f'| {w["name"]} | {w["status"]} | {w["world"]["users"]} | {w["world"]["issues"]} | {s["closure_rows"]:,} | {s["direct_rows"]:,} '
                   f'| {max(map(int, s["path_counts"]))} | {s["row_bytes"]:.0f} | {s["row_storage_bytes"]:,} | {s["blob_storage_bytes"]:,} | {fall:.1f}x |')
    out += ['', '| world | write | gross rows | rows changed | blobs s2o + o2s (exist) | all blobs | worst fall | worst fall, exist only | '
            'bytes / row bytes | rest | statements | outbox | residue | reconciles |', '|---' * 14 + '|']
    for w in worlds:
        kinds = list(dict.fromkeys((x['kind'], x['step']) for x in w['writes']))
        for kind, step in kinds:
            ws = [x for x in w['writes'] if (x['kind'], x['step']) == (kind, step)]

            def each(f, ws=ws):
                return ' / '.join(f'{f(x):,}' for x in ws)
            exist = ' / '.join('{}+{}'.format(*(x['blobs']['by'][d].get('exist', 0) for d in DIRECTIONS)) for x in ws)
            out.append(f'| {w["name"]} | {kind}{"" if step == "apply" else ", taken back"} | {each(lambda x: x["rows"]["gross"])} '
                       f'| {each(lambda x: x["rows"]["changed"])} | {exist} | {each(lambda x: x["blobs"]["total"])} '
                       f'| {min(x["rows"]["gross"] / max(1, x["blobs"]["total"]) for x in ws):.2f} '
                       f'| {"-" if (e := exist_only_fall(ws)) is None else format(e, ".2f")} '
                       f'| {max(x["changed_bytes"] / max(1, x["rows"]["gross"] * w["shape"]["row_bytes"]) for x in ws):.2f} '
                       f'| {max(x["statements_outside"] / max(1, x["statements"]) for x in ws):.2f} | {each(lambda x: x["statements"])} '
                       f'| {each(lambda x: x["outbox"])} | {each(lambda x: x["residue"])} | {each(lambda x: x["reconcile_subject"])} |')
    out += ['', '| world | blobs / payload bytes as built | grouped by project | grouped, 10% moved | scattered |', '|---|---|---|---|---|']
    for w in worlds:
        if w.get('shape'):
            s = w['shape']
            out.append(f'| {w["name"]} |' + ''.join(f' {s["order_blobs"][o]:,} / {s["order_payload_bytes"][o]:,} |' for o in (
                'as_built', 'grouped', 'grouped_10pct_moved', 'scattered')))
    d = decide(worlds)
    out += ['', f'VERDICT: {d["verdict"]} (judged on {", ".join(d["used"]) or "nothing"})', '']
    out += [f'- {x}' for x in d['why']] + [f'- missing: {x}' for x in d['missing']]
    return '\n'.join(out)


# ---------------------------------------------------------------------------
# Running every world, one child process each
# ---------------------------------------------------------------------------

def _kb(path: str, field: str) -> int:
    for line in Path(path).read_text().splitlines():
        if line.startswith(field + ':'):
            return int(line.split()[1])
    return 0


def run_all(names: list, outdir: Path, limit_s: float, rss_cap_mb: float, free_floor_mb: float) -> list:
    """Each world in its own process; one that passes the time box or a memory limit is stopped and reported
    as missing, with whatever writes it finished."""
    outdir.mkdir(parents=True, exist_ok=True)
    worlds = []
    for name in names:
        out = outdir / f'{name}.json'
        out.unlink(missing_ok=True)
        with tempfile.TemporaryDirectory(dir=outdir) as work:
            child = subprocess.Popen([sys.executable, '-m', 'benchmarks.tk345_closure_blobs', '--world', name, '--out', str(out),
                                      '--workdir', work], cwd=ROOT, env=dict(os.environ, PYTHONPATH=f'{ROOT}{os.pathsep}{ROOT / "src"}'))
            deadline, stopped = time.monotonic() + limit_s, None
            while child.poll() is None and not stopped:
                time.sleep(1.0)
                try:
                    rss = _kb(f'/proc/{child.pid}/status', 'VmRSS')
                except OSError:
                    continue
                if time.monotonic() > deadline:
                    stopped = 'time box'
                elif rss > rss_cap_mb * 1024:
                    stopped = 'memory cap'
                elif _kb('/proc/meminfo', 'MemAvailable') < free_floor_mb * 1024:
                    stopped = 'machine short of memory'
            if stopped:
                child.kill()
            rc = child.wait()
        rec = json.loads(out.read_text()) if out.exists() else dict(name=name, status='not started', writes=[])
        if rec['status'] != 'complete':
            rec['status'] = f'STOPPED ({stopped or f"exit code {rc}"}) while {rec["status"]}'
            out.write_text(json.dumps(rec, indent=1))
            print(f'{name}: {rec["status"]}', flush=True)
        worlds.append(rec)
    return worlds


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--all', action='store_true', help='every world of section 4.2, one child process each')
    ap.add_argument('--worlds', nargs='*', help='with --all: only these')
    ap.add_argument('--world', choices=[*WORLDS, *EXTRA_WORLDS])
    ap.add_argument('--out', type=Path)
    ap.add_argument('--outdir', type=Path)
    ap.add_argument('--workdir', type=Path)
    ap.add_argument('--limit-s', type=float, default=1200.0)
    ap.add_argument('--rss-cap-mb', type=float, default=6000.0)
    ap.add_argument('--free-floor-mb', type=float, default=3000.0)
    ap.add_argument('--report', nargs='+', type=Path, help='result files: one world each, or a JSON list of worlds')
    a = ap.parse_args(argv)
    if a.report:
        worlds: list = []
        for p in a.report:
            got = json.loads(p.read_text())
            worlds += got if isinstance(got, list) else [got]
        print(report(worlds))
    elif a.all:
        if not a.outdir:
            ap.error('--all needs --outdir')
        print(report(run_all(a.worlds or list(WORLDS), a.outdir.resolve(), a.limit_s, a.rss_cap_mb, a.free_floor_mb)))
    elif a.world:
        if not a.out:
            ap.error('--world needs --out')
        with tempfile.TemporaryDirectory(dir=a.workdir) as work:
            run_world(a.world, a.out, Path(work))
    else:
        ap.error('nothing to do: --all, --world or --report')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
