"""Three storage shapes for the graph index closure, in ordinary tables of SQLite and PostgreSQL, measured side by side.

A prototype outside the package: nothing in ``src/`` imports it.

- ``Today``: the shipped ``zanzibar_edge`` table, its DDL taken from the shipped model.
- ``Slim``: the same rows without the surrogate key and the store id (a node id already belongs to one store).
- ``Blocks``: sorted pairs, delta coded and compressed about 4,096 at a time, once per direction, plus a table of recent
  changes that every read consults and ``merge`` folds in.

Commands (this repo on PYTHONPATH, root and ``src``)::

    python -m benchmarks.closure_blocks_probe build   WORLD DIR            the world through the shipped bulk build
    python -m benchmarks.closure_blocks_probe capture WORLD DIR            routine writes through the shipped index
    python -m benchmarks.closure_blocks_probe measure WORLD DIR SHAPE DB   one shape, one process; DB is 'sqlite' or a DSN
    python -m benchmarks.closure_blocks_probe sizes   WORLD DIR DB         layout variants, bytes per pair only
    python -m benchmarks.closure_blocks_probe stream  WORLD DIR DB         many cloned issue adds with merges in between

Counts, bytes and CPU time only; no wall-clock time.
"""
# Provenance: TK-350; results and the decision in docs/tk350-smaller-closure-2026-12-24.md, controls in
# tests/test_tk350_closure_blocks.py. The worlds and routine writes are benchmarks/tk345_closure_blobs.py's.
from __future__ import annotations

import json
import os
import random
import re
import resource
import shutil
import sqlite3
import sys
import time
import zlib
from array import array
from bisect import bisect_right
from itertools import accumulate, islice
from operator import sub
from pathlib import Path

BITS = 31                                   # node ids are int4 on PostgreSQL
LOW = (1 << BITS) - 1
WAY = 1 << 2 * BITS                         # the top bit: 0 = by subject, 1 = by object; a key is at most 63 bits
BLOCK = 4096
STORE = 'gidx'
PLAIN = (0, 1, False)                       # one derivation path, no direct tuple: most pairs


# ---------------------------------------------------------------------------
# The block codec
# ---------------------------------------------------------------------------

def _planes(xs) -> bytes:
    raw = array('I', xs).tobytes()          # little endian; the four byte planes compress better apart
    return raw[0::4] + raw[1::4] + raw[2::4] + raw[3::4]


def _unplanes(buf: bytes) -> array:
    n = len(buf) // 4
    raw = bytearray(len(buf))
    for i in range(4):
        raw[i::4] = buf[i * n:(i + 1) * n]
    out = array('I')
    out.frombytes(raw)
    return out


def encode(items: list) -> bytes:
    """``[(key, (direct, paths, derived))]``, keys ascending -> one payload."""
    heads, runs, lows, codes, states = [], [], [], [], {}
    prev = -1
    low = 0
    for key, state in items:
        head, this = key >> BITS, key & LOW
        if head != prev:
            heads.append(head)
            runs.append(0)
            prev, low = head, 0
        runs[-1] += 1
        lows.append(this - low)
        low = this
        codes.append(states.setdefault(tuple(state), len(states)))
    gaps = heads[:1] + list(map(sub, heads[1:], heads))
    table = json.dumps([[int(x) for x in s] for s in states], separators=(',', ':')).encode()
    packed = bytes(codes) if len(states) <= 256 else _planes(codes)
    return zlib.compress(b''.join((_planes((len(heads), len(lows), len(table))), _planes(gaps), _planes(runs), table,
                                   _planes(lows), packed)), 6)


def decode(payload: bytes, lo: int = 0, hi: int = 1 << 63) -> list:
    """The ``(key, state)`` pairs of a block with ``lo <= key <= hi``. Only the runs in range are rebuilt."""
    buf = zlib.decompress(payload)
    n_heads, n, n_table = _unplanes(buf[:12])
    at = 12 + 4 * n_heads
    heads = list(accumulate(_unplanes(buf[12:at])))
    ends = list(accumulate(_unplanes(buf[at:at + 4 * n_heads])))
    at += 4 * n_heads
    states = [(d, p, bool(x)) for d, p, x in json.loads(buf[at:at + n_table])]
    at += n_table
    lows = _unplanes(buf[at:at + 4 * n])
    codes = buf[at + 4 * n:]
    if len(states) > 256:
        codes = _unplanes(codes)
    out = []
    for i in range(max(0, bisect_right(heads, (lo >> BITS) - 1)), bisect_right(heads, hi >> BITS)):
        start, end = ends[i - 1] if i else 0, ends[i]
        base = heads[i] << BITS
        out += [(base | x, states[c]) for x, c in zip(accumulate(lows[start:end]), codes[start:end])]
    if out and (out[0][0] < lo or out[-1][0] > hi):
        out = [p for p in out if lo <= p[0] <= hi]
    return out


def keys_of(s: int, o: int) -> tuple[int, int]:
    return s << BITS | o, WAY | o << BITS | s


# ---------------------------------------------------------------------------
# A database that counts
# ---------------------------------------------------------------------------

class Db:
    """One connection: ``?`` parameters on both databases, every statement counted."""

    def __init__(self, target: str, path: Path | None = None):
        self.pg = target != 'sqlite'
        self.target, self.path, self.statements = target, path, 0
        if self.pg:
            import psycopg2
            self.con = psycopg2.connect(target)
        else:
            self.con = sqlite3.connect(str(path), isolation_level=None)
            self.con.execute('pragma journal_mode=wal')
            self.con.execute('pragma synchronous=off')

    def again(self) -> 'Db':
        return Db(self.target, self.path)

    def sql(self, q: str) -> str:
        return q.replace('?', '%s').replace('BLOB', 'bytea').replace('INT8', 'bigint') if self.pg else q.replace('INT8', 'integer')

    def run(self, q: str, params=()) -> list:
        self.statements += 1
        cur = self.con.cursor()
        cur.execute(self.sql(q), params)
        return cur.fetchall() if cur.description else []

    def many(self, q: str, rows) -> None:
        """``q`` ends in ``values ?`` or in a condition on one row."""
        rows = iter(rows)
        while chunk := list(islice(rows, 1000)):
            self.statements += 1
            if self.pg and 'values ?' in q:
                from psycopg2.extras import execute_values
                execute_values(self.con.cursor(), q.replace('?', '%s'), chunk, page_size=1000)
            elif self.pg:
                from psycopg2.extras import execute_batch
                execute_batch(self.con.cursor(), self.sql(q), chunk, page_size=1000)
            else:
                self.con.executemany(q.replace('values ?', f"values ({','.join('?' * len(chunk[0]))})"), chunk)

    def begin(self) -> None:
        if not self.pg:
            self.con.execute('begin immediate')

    def commit(self) -> None:
        self.con.commit()

    def tidy(self, tables) -> None:
        """The compact form: VACUUM, on PostgreSQL VACUUM FULL, and fresh statistics."""
        self.commit()
        if self.pg:
            self.con.autocommit = True
            for t in tables:
                self.run(f'vacuum (full, analyze) {t}')
                self.run(f'vacuum {t}')                      # sets the visibility map, as autovacuum would
            self.con.autocommit = False
        else:
            self.con.execute('vacuum')
            self.con.execute('analyze')
            self.con.execute('pragma wal_checkpoint(truncate)')

    def size(self, tables) -> dict:
        """Bytes of every table (with TOAST) and index, by name."""
        out = {}
        for t in tables:
            if self.pg:
                out[t] = self.run('select pg_table_size(cast(? as regclass))', (t,))[0][0]
                out.update(self.run('select cast(indexrelid as regclass)::text, pg_relation_size(indexrelid) from pg_index '
                                    'where indrelid = cast(? as regclass)', (t,)))
            else:
                out.update(self.run('select name, sum(pgsize) from dbstat where name in '
                                    '(select name from sqlite_schema where tbl_name = ?) group by name', (t,)))
        self.commit()
        return {k: int(v) for k, v in out.items()}

    def log_position(self) -> int:
        """Bytes sent to the write-ahead log so far. ``log_reset`` first on SQLite, where it is the log file's size."""
        if self.pg:
            return int(self.run("select pg_current_wal_insert_lsn() - '0/0'")[0][0])
        return Path(f'{self.path}-wal').stat().st_size

    def log_reset(self) -> None:
        """A checkpoint. With ``full_page_writes`` on, PostgreSQL then logs a whole page the first time each is touched."""
        self.con.cursor().execute('checkpoint' if self.pg else 'pragma wal_checkpoint(truncate)')

    @property
    def label(self) -> str:
        if not self.pg:
            return 'sqlite'
        return 'postgresql' + ('-fpw' if self.run('show full_page_writes')[0][0] == 'on' else '')

    def cpu(self) -> float:
        """CPU seconds of this process, plus the server process that serves it on PostgreSQL."""
        mine = time.process_time()
        if not self.pg:
            return mine
        fields = Path(f'/proc/{self.con.get_backend_pid()}/stat').read_text().rsplit(')', 1)[1].split()
        return mine + (int(fields[11]) + int(fields[12])) / os.sysconf('SC_CLK_TCK')


# ---------------------------------------------------------------------------
# The three shapes
# ---------------------------------------------------------------------------
# Rows are ``(subject, object, direct, paths, derived)``, sorted. A change is ``(subject, object, old, new)`` where old
# and new are ``(direct, paths, derived)`` or None for "no such pair".

class Rows:
    """What ``Today`` and ``Slim`` share: one row per pair."""

    def __init__(self, db: Db):
        self.db = db

    def check(self, s: int, o: int) -> bool:
        return bool(self.db.run(f'select 1 from {self.table} where {self.mine}subject_id = ? and object_id = ? and {self.paths} > 0',
                                (*self.me, s, o)))

    def see(self, s: int) -> set:
        """What ``s`` reaches."""
        return {n for n, in self.db.run(f'select object_id from {self.table} where {self.mine}subject_id = ?{self.live}', (*self.me, s))}

    def who(self, o: int) -> set:
        return {n for n, in self.db.run(f'select subject_id from {self.table} where {self.mine}object_id = ?{self.live}', (*self.me, o))}

    def everything(self, way: int = 0) -> list:
        """Every row, read through one direction."""
        return self.part(way, 0, LOW)

    def part(self, way: int, lo: int, hi: int) -> list:
        """The rows whose subject (way 0) or object (way 1) is in ``lo..hi``."""
        return sorted((s, o, d, p, bool(x)) for s, o, d, p, x in self.db.run(
            f"select subject_id, object_id, {self.state} from {self.table} where {self.mine}{('subject_id', 'object_id')[way]} "
            'between ? and ?', (*self.me, lo, hi)))

    def states(self, pairs: list) -> dict:
        """The state of many pairs, 400 per statement: what the shipped index reads before it writes."""
        out = {}
        for i in range(0, len(pairs), 400):
            chunk = pairs[i:i + 400]
            values = ','.join(['(?, ?)'] * len(chunk))
            for s, o, d, p, x in self.db.run(f'select subject_id, object_id, {self.state} from {self.table} where {self.mine}'
                                             f'(subject_id, object_id) in (values {values})', (*self.me, *(v for q in chunk for v in q))):
                out[s, o] = (d, p, bool(x))
        return out

    def apply(self, changes: list) -> int:
        """Write the changes (no commit); returns the rows written."""
        here = f'where {self.mine}subject_id = ? and object_id = ?'
        self.db.many(f'delete from {self.table} {here}', [(*self.me, s, o) for s, o, _, new in changes if new is None])
        self.db.many(self.insert, [self.row(s, o, *new) for s, o, old, new in changes if old is None and new is not None])
        self.db.many(f'update {self.table} set {self.set} {here}',
                     [(*self.values(*new), *self.me, s, o) for s, o, old, new in changes if old is not None and new is not None])
        return len(changes)

    def merge(self, least: int = 1) -> dict:
        return dict(blocks=0, changes=0)


class Today(Rows):
    tables = ('zanzibar_edge',)
    table, mine, me = 'zanzibar_edge', 'store_id = ? and ', (STORE,)
    live = ' and indirect_edge_count > 0'     # as the shipped lookups ask
    paths, state = 'indirect_edge_count', 'direct_edge_count, indirect_edge_count, derived'
    set = 'direct_edge_count = ?, indirect_edge_count = ?, derived = ?'
    insert = ('insert into zanzibar_edge (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, derived) '
              'values ?')

    @staticmethod
    def values(d, p, x):
        return d, p, bool(x)

    def row(self, s, o, d, p, x):
        return STORE, s, o, d, p, bool(x)

    def create(self) -> None:
        from sqlalchemy.dialects import postgresql, sqlite
        from sqlalchemy.schema import CreateIndex, CreateTable

        from zanzibar.graphindex.models import Edge
        dialect = (postgresql if self.db.pg else sqlite).dialect()
        table = Edge.__table__
        for ddl in (CreateTable(table, include_foreign_key_constraints=[]), *map(CreateIndex, table.indexes)):
            self.db.run(str(ddl.compile(dialect=dialect)))

    def load(self, by_subject, by_object=None) -> None:
        self.db.many(self.insert, (self.row(*r) for r in by_subject))


class Slim(Rows):
    live = ''                               # a row with no path is never stored, so an index alone can answer a lookup
    tables = ('closure_slim',)
    table, mine, me = 'closure_slim', '', ()
    paths, state, set = 'paths', 'direct, paths, derived', 'direct = ?, paths = ?, derived = ?'
    insert = 'insert into closure_slim (subject_id, object_id, direct, paths, derived) values ?'
    second, null = 'object_id, subject_id', ' not null'

    @staticmethod
    def values(d, p, x):
        return d, p, bool(x)

    def row(self, s, o, d, p, x):
        return s, o, *self.values(d, p, x)

    def create(self) -> None:
        self.db.run(f'create table closure_slim (subject_id integer not null, object_id integer not null, direct integer{self.null}, '
                    f'paths integer{self.null}, derived boolean{self.null}, primary key (subject_id, object_id))' +
                    ('' if self.db.pg else ' without rowid'))
        self.db.run(f'create index ix_closure_slim_object on closure_slim ({self.second})')

    load = Today.load


class SlimNarrow(Slim):
    """The second index on the object alone. PostgreSQL then stores each object once; a lookup by object visits the table."""
    second = 'object_id'


class SlimNull(SlimNarrow):
    """The same, and a plain pair (one path, no direct tuple) stores its counts as NULL, which PostgreSQL keeps in a bitmap
    that costs nothing here."""
    paths = 'coalesce(paths, 1)'
    state = 'coalesce(direct, 0), coalesce(paths, 1), coalesce(derived, false)'
    null = ''

    @staticmethod
    def values(d, p, x):
        return (None, None, None) if (d, p, bool(x)) == PLAIN else (d, p, bool(x))


class Blocks:
    """Compressed blocks and the changes since their last merge.

    ``closure_block.first`` is the lowest key a block may hold: a block covers every key from its ``first`` up to the next
    block's. One block per direction starts at the lowest key of that direction and is never dropped, so every key has a home.
    ``closure_change`` holds the ABSOLUTE state of a pair since then, once per direction; ``paths`` 0 means the pair is gone.
    A read takes both in ONE statement: on PostgreSQL two statements see two snapshots, and a merge committed between them
    would hide a removal.
    """
    tables = ('closure_block', 'closure_change')

    def __init__(self, db: Db, size: int = BLOCK):
        self.db, self.size = db, size

    def create(self) -> None:
        self.db.run('create table closure_block (store_id varchar not null, first INT8 not null, n integer not null, '
                    'payload BLOB not null, primary key (store_id, first))')
        self.db.run('create table closure_change (store_id varchar not null, pair INT8 not null, direct integer not null, '
                    'paths integer not null, derived boolean not null, primary key (store_id, pair))' +
                    ('' if self.db.pg else ' without rowid'))
        if self.db.pg:                       # already compressed
            self.db.run('alter table closure_block alter column payload set storage external')

    def _put(self, blocks) -> None:
        self.db.many('insert into closure_block (store_id, first, n, payload) values ?',
                     ((STORE, first, len(items), encode(items)) for first, items in blocks))

    def load(self, by_subject, by_object) -> None:
        """Both orders are streams: one block of each is in memory at a time."""
        for way, rows in ((0, by_subject), (1, by_object)):
            rows, first = iter(rows), way * WAY
            while chunk := list(islice(rows, self.size)):
                items = [(keys_of(r[0], r[1])[way], (r[2], r[3], bool(r[4]))) for r in chunk]
                self._put([(first if first is not None else items[0][0], items)])
                first = None
            if first is not None:
                self._put([(first, [])])

    READ = ('select first, payload, 0, 0, false from closure_block where store_id = ? and first <= ? and first >= '
            '(select max(first) from closure_block where store_id = ? and first <= ?) '
            'union all select pair, null, direct, paths, derived from closure_change where store_id = ? and pair between ? and ?')

    def _range(self, lo: int, hi: int) -> dict:
        """``{key: state}`` for ``lo <= key <= hi``."""
        found, late = [], {}
        for key, payload, d, p, x in self.db.run(self.READ, (STORE, hi, STORE, lo, STORE, lo, hi)):
            if payload is not None:
                found += decode(payload, lo, hi)
            else:
                late[key] = (d, p, bool(x)) if p else None
        out = dict(found)
        for key, state in late.items():
            if state is None:
                out.pop(key, None)
            else:
                out[key] = state
        return out

    def check(self, s: int, o: int) -> bool:
        key = keys_of(s, o)[0]
        return bool(self._range(key, key))

    def _side(self, way: int, node: int) -> dict:
        """``{other node: state}`` of one node in one direction."""
        lo = way * WAY | node << BITS
        return {k & LOW: v for k, v in self._range(lo, lo | LOW).items()}

    def see(self, s: int) -> set:
        return set(self._side(0, s))

    def who(self, o: int) -> set:
        return set(self._side(1, o))

    def everything(self, way: int = 0) -> list:
        return self.part(way, 0, LOW)

    def part(self, way: int, lo: int, hi: int) -> list:
        out = []
        for key, state in self._range(way * WAY | lo << BITS, way * WAY | hi << BITS | LOW).items():
            a, b = key >> BITS & LOW, key & LOW
            out.append((b, a, *state) if way else (a, b, *state))
        return sorted(out)

    def states(self, pairs: list) -> dict:
        """Whole keys of the narrow side, one statement per key."""
        subjects, objects = {s for s, _ in pairs}, {o for _, o in pairs}
        by_object = len(objects) < len(subjects)
        sides = {n: self._side(int(by_object), n) for n in (objects if by_object else subjects)}
        found = (((s, o), (sides[o].get(s) if by_object else sides[s].get(o))) for s, o in pairs)
        return {q: v for q, v in found if v}

    def apply(self, changes: list) -> int:
        rows = sorted((STORE, key, *(new or (0, 0, False))) for s, o, _, new in changes for key in keys_of(s, o))
        self.db.many('insert into closure_change (store_id, pair, direct, paths, derived) values ? on conflict (store_id, pair) '
                     'do update set direct = excluded.direct, paths = excluded.paths, derived = excluded.derived', rows)
        return len(rows)

    def pending(self) -> int:
        return self.db.run('select count(*) from closure_change where store_id = ?', (STORE,))[0][0]

    def merge(self, least: int = 1) -> dict:
        """Fold the changes into every block that has at least ``least`` of them. The caller holds the store's write lock and
        commits; each block is complete in itself, so a merge may stop after any block."""
        firsts = [r[0] for r in self.db.run('select first from closure_block where store_id = ? order by first', (STORE,))]
        waiting: dict[int, int] = {}
        for key, in self.db.run('select pair from closure_change where store_id = ?', (STORE,)):
            i = bisect_right(firsts, key) - 1
            waiting[i] = waiting.get(i, 0) + 1
        done = dict(blocks=0, changes=0, pairs=0)
        for i in sorted(waiting):
            if waiting[i] < least:
                continue
            first, last = firsts[i], firsts[i + 1] - 1 if i + 1 < len(firsts) else (1 << 63) - 1
            items = sorted(self._range(first, last).items())
            chunks = [items] if len(items) <= 2 * self.size else [items[j:j + self.size] for j in range(0, len(items), self.size)]
            self.db.run('delete from closure_block where store_id = ? and first = ?', (STORE, first))
            if items or first in (0, WAY):
                self._put((first if j == 0 else c[0][0], c) for j, c in enumerate(chunks))
            self.db.run('delete from closure_change where store_id = ? and pair between ? and ?', (STORE, first, last))
            done['blocks'] += len(chunks)
            done['changes'] += waiting[i]
            done['pairs'] += len(items)
        return done


class SmallBlocks(Blocks):
    """A quarter of the block size: less to decode per check, less compression."""

    def __init__(self, db: Db, size: int = BLOCK // 4):
        super().__init__(db, size)


SHAPES = {'today': Today, 'slim': Slim, 'slim-narrow': SlimNarrow, 'slim-null': SlimNull, 'blocks': Blocks,
          'blocks-small': SmallBlocks}


# ---------------------------------------------------------------------------
# Worlds and writes, through the shipped index
# ---------------------------------------------------------------------------

SEED = 20261206
WORLDS = {
    'scoped-100i': ('jira', 'scoped', 1e-4, 1000, {}),
    'scoped-300i': ('jira', 'scoped', 3e-4, 1000, {}),
    'scoped-1000i': ('jira', 'scoped', 1e-3, 1000, {}),
    'team-m0.003': ('jira', 'team', 1.0, 1000, {'issue_mult': 0.003}),
    'team-m0.01': ('jira', 'team', 1.0, 1000, {'issue_mult': 0.01}),
    'open-u40': ('jira', 'open', 1e-5, 40, {}),
    'confluence-100u': ('confluence', 'open', 2e-4, 100, {}),
    'confluence-300u': ('confluence', 'open', 2e-4, 300, {}),
}
KINDS = ('add_ordinary_issue', 'set_level', 'add_team_member', 'revoke_team_member')


def make_tuples(name: str):
    from benchmarks import atlassian_scale_gen as gen
    world, profile, f, users, knobs = WORLDS[name]
    w = gen.make_world(world, f, seed=SEED, profile=profile, n_users=users, **knobs)
    return w, list(gen.generate(w))


def build(name: str, d: Path) -> None:
    """The world through the shipped bulk build, into ``d/base.sqlite``."""
    from sqlmodel import Session

    from benchmarks import atlassian_scale_gen as gen
    from benchmarks.atlassian_scale_bench import make_engine, seed
    from zanzibar.store import build_index
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / 'building.sqlite'
    tmp.unlink(missing_ok=True)
    w, tuples = make_tuples(name)
    eng = make_engine(tmp)
    seed(eng, 'src', gen.schema_text(w.world), tuples)
    before, cpu = peak_mb(), time.process_time()
    with Session(eng) as s:
        build_index(s, 'src', index_store_id='gidx', bulk=True)
    eng.dispose()
    cpu, after = time.process_time() - cpu, peak_mb()
    tmp.rename(d / 'base.sqlite')
    con = sqlite3.connect(d / 'base.sqlite')
    n = con.execute('select count(*) from zanzibar_edge').fetchone()[0]
    con.close()
    (d / 'build.json').write_text(json.dumps(dict(world=name, counts=w.counts, tuples=len(tuples), pairs=n,
                                                  build_cpu_s=round(cpu, 1),
                                                  peak_mb_before=before, peak_mb=after)))
    print(name, n, 'pairs', flush=True)


def confluence_plan(w, tuples: set) -> list:
    """Routine Confluence writes: a new open page under a parent, a view restriction on a page, a group member."""
    import random
    r = random.Random(SEED + 7)
    ix = w.index
    tops = [g for g in ix.groups if len(ix.group_users[g]) < len(ix.users)]
    children = {p for p in ix.p_parent if p >= 0}
    leaves = [p for p in range(ix.n_pages) if p not in ix.p_list and p not in children]
    out = []
    for i in range(3):
        par = r.randrange(ix.n_pages)
        new = f'PW{i}'
        out.append(('add_page', i, [('add', t) for t in (
            ('...', 'space', f'SP{ix.p_space[par]}', 'home_space', 'page', new), ('...', 'page', f'PG{par}', 'parent', 'page', new),
            *(('...', who, '*', rel, 'page', new) for rel in ('view_open', 'edit_open') for who in ('user', 'anonymous')))]))
        page = f'PG{r.choice(leaves)}'
        out.append(('restrict_page', i, [('remove', ('...', who, '*', 'view_open', 'page', page)) for who in ('user', 'anonymous')] +
                    [('add', ('...', 'user', u, 'restricted_viewer', 'page', page)) for u in r.sample(ix.users, 2)]))
        g = r.choice(tops)
        u = r.choice([u for u in ix.users if ('...', 'user', u, 'member', 'group', g) not in tuples])
        out.append(('add_team_member', i, [('add', ('...', 'user', u, 'member', 'group', g))]))
        g, u = r.choice([(t[5], t[2]) for t in sorted(tuples) if t[3:5] == ('member', 'group') and t[1] == 'user'])
        out.append(('revoke_team_member', i, [('remove', ('...', 'user', u, 'member', 'group', g))]))
    return out


def watch_edges(sess) -> set:
    """The set that fills with the ``(subject, object)`` of every closure row this SQLite session writes."""
    touched: set = set()
    dbapi = sess.connection().connection.dbapi_connection
    dbapi.create_function('probe_touch', 2, lambda s, o: touched.add((s, o)))
    for op, row in (('insert', 'new'), ('update', 'new'), ('delete', 'old')):
        dbapi.execute(f'create temp trigger probe_{op} after {op} on main.zanzibar_edge '
                      f'begin select probe_touch({row}.subject_id, {row}.object_id); end')
    return touched


def capture(name: str, d: Path, targets: int = 3) -> None:
    """Run each routine write through the shipped index on a copy; keep the pairs it changed, old and new state."""
    from benchmarks import atlassian_scale_gen as gen
    from benchmarks import tk345_closure_blobs as tk
    from zanzibar.schema import parse_openfga_schema
    w, tuples = make_tuples(name)
    tuples = set(tuples)
    ruleset = parse_openfga_schema(gen.schema_text(w.world))
    plan = confluence_plan(w, tuples) if w.world == 'confluence' else [j[:3] for j in tk.write_plan(w, tuples) if j[0] in KINDS]
    out = []
    state = 'select direct_edge_count, indirect_edge_count, derived from zanzibar_edge where subject_id = ? and object_id = ?'
    for kind, target, ops in plan:
        if target >= int(targets):
            continue
        work = d / 'work.sqlite'
        shutil.copyfile(d / 'base.sqlite', work)
        eng, sess, meter, writer = tk.open_meter(work, ruleset)
        touched = watch_edges(sess)
        cpu = time.process_time()
        meter.reset()
        writer.apply(ops)
        gross = {op: meter.rows['edge', op] for op in ('insert', 'update', 'delete')}
        sess.close()
        eng.dispose()
        old, new = sqlite3.connect(d / 'base.sqlite'), sqlite3.connect(work)
        changes = []
        for pair in sorted(touched):
            b, a = old.execute(state, pair).fetchone(), new.execute(state, pair).fetchone()
            if a != b:
                changes.append([*pair, b, a])
        old.close()
        new.close()
        out.append(dict(kind=kind, target=target, ops=ops, gross=gross, statements=meter.statements, changes=changes))
        (d / 'writes.json').write_text(json.dumps(out))
        print(name, kind, target, gross, 'changed', len(changes), 'cpu', round(time.process_time() - cpu, 1), flush=True)
    work.unlink()


# ---------------------------------------------------------------------------
# Measuring
# ---------------------------------------------------------------------------

EDGES = 'select subject_id, object_id, direct_edge_count, indirect_edge_count, derived from zanzibar_edge'


def world_rows(d: Path, way: int = 0):
    con = sqlite3.connect(d / 'base.sqlite')
    con.execute('pragma temp_store=file')
    yield from con.execute(f"{EDGES} order by {('subject_id, object_id', 'object_id, subject_id')[way]}")
    con.close()


def open_shape(name: str, target: str, d: Path, **kw):
    """The shape on an empty database: a new SQLite file, or its own tables dropped and made again."""
    path = d / f'shape-{name}.sqlite'
    for suffix in ('', '-wal', '-shm') if target == 'sqlite' else ():
        Path(f'{path}{suffix}').unlink(missing_ok=True)
    db = Db(target, path)
    shape = SHAPES[name](db, **kw)
    if db.pg:
        for t in shape.tables:
            db.run(f'drop table if exists {t}')
    shape.create()
    db.commit()
    return shape


def peak_mb() -> float:
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)


def _file_bytes_read() -> int:
    return int(re.search(r'rchar: (\d+)', Path('/proc/self/io').read_text()).group(1))


def _pages_seen(db: Db) -> int:
    db.run('select pg_stat_force_next_flush()')
    db.commit()
    parts = ' + '.join(f'coalesce({c}_blks_{k}, 0)' for c in ('heap', 'idx', 'toast', 'tidx') for k in ('read', 'hit'))
    n = db.run(f'select sum({parts}) from pg_statio_user_tables')[0][0]
    db.commit()
    return int(n)


def read_cost(shape, ask) -> tuple[int, int]:
    """(statements, bytes of database pages) for one question. SQLite: what a connection with an empty cache reads from the
    file, its opening reads taken off. PostgreSQL: buffer pages of the shape's tables, TOAST and indexes, cached or not."""
    if shape.db.pg:
        db = shape.db
        before = _pages_seen(db)
        db.statements = 0
        ask(shape)
        n = db.statements
        return n, (_pages_seen(db) - before) * 8192
    db = shape.db.again()
    fresh = type(shape)(db)
    db.con.execute('select count(*) from sqlite_schema').fetchall()
    a = _file_bytes_read()
    b = _file_bytes_read()
    db.statements = 0
    ask(fresh)
    out = db.statements, _file_bytes_read() - b - (b - a)
    db.con.close()
    return out


def questions(d: Path) -> dict:
    """People, ``can_view`` objects, and an even mix of allowed and denied (person, object) pairs."""
    con = sqlite3.connect(d / 'base.sqlite')
    r = random.Random(SEED)
    people = [n for n, in con.execute("select id from zanzibar_node where store_id = ? and type = 'user' and predicate = '...' "
                                      "and wildcard = '' order by id", (STORE,))]
    objects = [n for n, in con.execute("select id from zanzibar_node where store_id = ? and type in ('ticket', 'page') and "
                                       "predicate = 'can_view' and wildcard = '' order by id", (STORE,))]
    have = con.execute
    yes, no = [], []
    for _ in range(200_000):
        q = r.choice(people), r.choice(objects)
        hit = have('select 1 from zanzibar_edge where store_id = ? and subject_id = ? and object_id = ?', (STORE, *q)).fetchone()
        side = yes if hit else no
        if len(side) < 100:
            side.append(q)
        if len(yes) == len(no) == 100:
            break
    con.close()
    return dict(check=[(q, True) for q in yes] + [(q, False) for q in no],
                see=r.sample(people, min(40, len(people))), who=r.sample(objects, min(40, len(objects))))


def measure_reads(shape, qs: dict) -> dict:
    asks = dict(check=[lambda sh, q=q: sh.check(*q) for q, _ in qs['check']],
                see=[lambda sh, q=q: sh.see(q) for q in qs['see']], who=[lambda sh, q=q: sh.who(q) for q in qs['who']])
    assert [f(shape) for f in asks['check']] == [want for _, want in qs['check']], 'a check is wrong'
    out = {}
    for kind, fs in asks.items():
        costs = [read_cost(shape, f) for f in fs[::4 if kind == 'check' else 1]]
        rounds = 10 if kind == 'check' else 3
        cpu = shape.db.cpu()
        for _ in range(rounds):
            for f in fs:
                f(shape)
        cpu = (shape.db.cpu() - cpu) / rounds / len(fs)
        out[kind] = dict(statements=max(n for n, _ in costs), bytes=round(sum(b for _, b in costs) / len(costs)), cpu_us=round(cpu * 1e6))
        if kind != 'check':
            out[kind]['answers'] = round(sum(len(f(shape)) for f in fs) / len(fs), 1)
    return out


def assert_same(shape, d: Path, changes: dict | None = None) -> int:
    """Both directions of the shape against the built closure plus ``changes`` ``{(s, o): state or None}``, 64 slices each."""
    con = sqlite3.connect(d / 'base.sqlite')
    top = max(con.execute('select max(id) from zanzibar_node').fetchone()[0], *(n for q in (changes or {(0, 0): None}) for n in q))
    step, total = top // 64 + 1, 0
    for way, column in enumerate(('subject_id', 'object_id')):
        late: dict = {}
        for q, state in (changes or {}).items():
            late.setdefault(q[way] // step, []).append((q, state))
        for i in range(64):
            lo, hi = i * step, i * step + step - 1
            want = {(s, o): (n, p, bool(x)) for s, o, n, p, x in con.execute(
                f'{EDGES} where store_id = ? and {column} between ? and ?', (STORE, lo, hi))}
            for q, state in late.get(i, ()):
                if state is None:
                    want.pop(q, None)
                else:
                    want[q] = tuple(state)
            got = {(r[0], r[1]): r[2:] for r in shape.part(way, lo, hi)}
            assert got == want, f'way {way}, nodes {lo}-{hi}: {len(got.items() ^ want.items())} differences from the shipped rows'
            total += len(want)
    con.close()
    return total // 2


def load_writes(d: Path) -> list:
    out = json.loads((d / 'writes.json').read_text())
    for w in out:
        w['changes'] = [(s, o, old and (old[0], old[1], bool(old[2])), new and (new[0], new[1], bool(new[2])))
                        for s, o, old, new in w['changes']]
    return out


def write_cost(shape, act) -> dict:
    db = shape.db
    db.log_reset()
    start, cpu, db.statements = db.log_position(), db.cpu(), 0
    db.begin()
    got = act()
    n = db.statements
    db.commit()
    return dict(result=got, statements=n, log_bytes=db.log_position() - start, cpu_ms=round((db.cpu() - cpu) * 1e3, 1))


def measure(world: str, d: Path, name: str, target: str) -> dict:
    shape = open_shape(name, target, d)
    db = shape.db
    rec: dict = dict(world=world, shape=name, db=db.label)
    out = d / f"measure-{name}-{rec['db']}.json"
    idle = peak_mb()
    con = sqlite3.connect(d / 'base.sqlite')
    pairs = con.execute('select count(*) from zanzibar_edge').fetchone()[0]
    con.close()
    db.begin()
    cpu = db.cpu()
    shape.load(world_rows(d), world_rows(d, 1))
    db.commit()
    rec['load'] = dict(pairs=pairs, cpu_s=round(db.cpu() - cpu, 1), peak_mb=peak_mb(), idle_mb=idle)
    db.tidy(shape.tables)
    sizes = db.size(shape.tables)
    rec['bytes'], rec['bytes_per_pair'] = sizes, round(sum(sizes.values()) / pairs, 3)
    rec['reads'] = measure_reads(shape, questions(d))
    out.write_text(json.dumps(rec))
    rec['writes'] = []
    for w in load_writes(d):
        ch = w['changes']
        if not ch:
            continue
        pairs_ = [(s, o) for s, o, _, _ in ch]
        before = write_cost(shape, lambda: shape.states(pairs_))
        assert before.pop('result') == {(s, o): old for s, o, old, _ in ch if old}, 'the old states are wrong'
        done = write_cost(shape, lambda: shape.apply(ch))
        r = random.Random(len(ch))
        for s, o, _, new in r.sample(ch, min(200, len(ch))):        # between the write and its merge
            assert shape.check(s, o) == bool(new), f'{s} -> {o} is wrong right after the write'
        merged = write_cost(shape, shape.merge)
        for s, o, _, new in r.sample(ch, min(200, len(ch))):
            assert shape.check(s, o) == bool(new), f'{s} -> {o} is wrong after the merge'
        rec['writes'].append(dict(kind=w['kind'], target=w['target'], changed=len(ch), shipped_gross=sum(w['gross'].values()),
                                  shipped_statements=w['statements'], read_old=before, apply=done, merge=merged))
        write_cost(shape, lambda: shape.apply([(s, o, new, old) for s, o, old, new in ch]))
        write_cost(shape, shape.merge)
        out.write_text(json.dumps(rec))
    rec['same_pairs'] = assert_same(shape, d)
    db.commit()
    db.tidy(shape.tables)
    rec['bytes_per_pair_after_writes'] = round(sum(db.size(shape.tables).values()) / pairs, 3)
    rec['peak_mb'] = peak_mb()
    out.write_text(json.dumps(rec))
    print(json.dumps(rec), flush=True)
    return rec


def outbox_bytes(d: Path, target: str) -> int:
    """The delta outbox as the bulk build leaves it, in the shipped table: one row per pair, kept until somebody prunes it."""
    from sqlalchemy.dialects import postgresql, sqlite
    from sqlalchemy.schema import CreateIndex, CreateTable

    from zanzibar.graphindex.models import DeltaOutbox
    path = d / 'shape-outbox.sqlite'
    path.unlink(missing_ok=True)
    db, table = Db(target, path), DeltaOutbox.__table__
    db.run(f'drop table if exists {table.name}')
    for ddl in (CreateTable(table), *map(CreateIndex, table.indexes)):
        db.run(str(ddl.compile(dialect=(postgresql if db.pg else sqlite).dialect())))
    con = sqlite3.connect(d / 'base.sqlite')
    names = ', '.join(c.name for c in table.columns)
    db.begin()
    db.many(f'insert into {table.name} ({names}) values ?', con.execute(f'select {names} from {table.name} order by id'))
    db.tidy([table.name])
    return sum(db.size([table.name]).values())


def sizes(world: str, d: Path, target: str) -> dict:
    """Bytes per pair of the layout variants, and of blocks whose node ids were handed out in random order."""
    con = sqlite3.connect(d / 'base.sqlite')
    pairs, top = con.execute('select (select count(*) from zanzibar_edge), (select max(id) from zanzibar_node)').fetchone()
    con.close()
    new_id = list(range(1, top + 1))
    random.Random(SEED).shuffle(new_id)
    out: dict = dict(world=world, pairs=pairs)
    plans = [(n, {}, None) for n in ('today', 'slim', 'slim-narrow', 'slim-null') if target != 'sqlite' or n in ('today', 'slim')]
    plans += [('blocks', dict(size=n), None) for n in (1024, 4096, 16384)] + [('blocks', {}, new_id)]
    for name, kw, ids in plans:
        shape = open_shape(name, target, d, **kw)
        by = [world_rows(d), world_rows(d, 1)]
        if ids:
            rows = [(ids[s - 1], ids[o - 1], *rest) for s, o, *rest in world_rows(d)]
            by = [iter(sorted(rows)), iter(sorted(rows, key=lambda q: (q[1], q[0])))]
            del rows
        out['db'] = shape.db.label
        shape.db.begin()
        shape.load(*by)
        shape.db.tidy(shape.tables)
        label = name + ''.join(f'-{v}' for v in kw.values()) + ('-random-ids' if ids else '')
        out[label] = round(sum(shape.db.size(shape.tables).values()) / pairs, 3)
        shape.db.con.close()
        print(world, label, out[label], flush=True)
    out['outbox'] = round(outbox_bytes(d, target) / pairs, 3)
    print(world, 'outbox', out['outbox'], flush=True)
    (d / f"sizes-{out['db']}.json").write_text(json.dumps(out))
    return out


def clone_issue(write: dict, top: int, n: int) -> list:
    """The pairs a captured issue add created, again, for issue number ``n``: ids above ``top`` (its new nodes) move on."""
    def moved(i):
        return i if i <= top else i + n * 64
    return [(moved(s), moved(o), None, new) for s, o, old, new in write['changes'] if old is None and max(s, o) > top]


def stream(world: str, d: Path, target: str, issues: int = 200, every: int = 10) -> list:
    """``issues`` new issues in a row, every fifth one taken back later, for each shape. ``Blocks`` merges every ``every``
    issues, only the blocks where at least ``least`` changes wait."""
    adds = [w for w in load_writes(d) if w['kind'] in ('add_ordinary_issue', 'add_page') and w['changes']]
    con = sqlite3.connect(d / 'base.sqlite')
    top = con.execute('select max(id) from zanzibar_node').fetchone()[0]
    con.close()
    qs = questions(d)
    out = []
    for name, least in (('today', 0), ('slim', 0), ('blocks', 1), ('blocks', 64), ('blocks', 256)):
        shape = open_shape(name, target, d)
        db = shape.db
        db.begin()
        shape.load(world_rows(d), world_rows(d, 1))
        db.tidy(shape.tables)
        state: dict = {}
        rec: dict = dict(world=world, db=db.label, shape=name, least=least, issues=issues, changed=0,
                         rows=0, write_log=0, write_cpu_ms=0.0, merge_log=0, merge_cpu_ms=0.0, blocks=0, recoded_pairs=0, pending=[])
        for n in range(issues):
            ch = clone_issue(adds[n % len(adds)], top, n)
            if n % 5 == 4:                  # take an earlier issue back in the same transaction
                ch += [(s, o, new, None) for s, o, _, new in clone_issue(adds[(n - 4) % len(adds)], top, n - 4)]
            done = write_cost(shape, lambda: shape.apply(ch))
            state.update({(s, o): new for s, o, _, new in ch})
            rec['changed'] += len(ch)
            rec['rows'] += done['result']
            rec['write_log'] += done['log_bytes']
            rec['write_cpu_ms'] += done['cpu_ms']
            for s, o, _, new in random.Random(n).sample(ch, 10):
                assert shape.check(s, o) == bool(new), f'{s} -> {o} is wrong between the write and its merge'
            if name == 'blocks' and n % every == every - 1:
                m = write_cost(shape, lambda: shape.merge(least))
                rec['merge_log'] += m['log_bytes']
                rec['merge_cpu_ms'] += m['cpu_ms']
                rec['blocks'] += m['result']['blocks']
                rec['recoded_pairs'] += m['result']['pairs']
                rec['pending'].append(shape.pending())
        rec['reads_after'] = measure_reads(shape, dict(qs, see=qs['see'][:20], who=qs['who'][:20]))
        rec['same_pairs'] = assert_same(shape, d, state)
        rec['bytes_per_pair_untidied'] = round(sum(db.size(shape.tables).values()) / rec['same_pairs'], 3)
        db.tidy(shape.tables)
        rec['bytes'] = db.size(shape.tables)
        rec['bytes_per_pair'] = round(sum(rec['bytes'].values()) / rec['same_pairs'], 3)
        rec['peak_mb'] = peak_mb()
        db.con.close()
        out.append(rec)
        (d / f"stream-{rec['db']}.json").write_text(json.dumps(out))
        print(json.dumps(rec), flush=True)
    return out


if __name__ == '__main__':
    command, world_name, folder, *rest = sys.argv[1:]
    dict(build=build, capture=capture, measure=measure, sizes=sizes, stream=stream)[command](world_name, Path(folder), *rest)
