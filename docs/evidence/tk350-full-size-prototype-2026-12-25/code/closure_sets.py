"""PROTOTYPE of the closure as sets in rows updated in place (docs/tk350-full-size-plan-2026-12-25.md, row 0). Outside src/ on purpose.

    zanzibar_reach_out(subject_id, chunk, body)     every object the subject reaches among ids chunk*4096 .. +4095
    zanzibar_reach_in(object_id, chunk, body)       every subject that reaches the object among ids chunk*65536 .. +65535,
                                                    with the direct and path counts: the ONLY home of the counts
    zanzibar_reach_family(store_id, chunk, type, predicate, body)   which ids of a 4,096 chunk are concrete nodes of one (type, relation)
    zanzibar_reach_where(subject_id, type, predicate, block, chunks)    in which of the 60 chunks block*60 .. +59 the subject reaches a concrete
                                                    node of that relation, one bit each: a lookup of one relation reads those chunks and no others.
                                                    Not kept for the leaf relations of boolean rules, which no lookup answers.

Nodes, residues, residue references and entity numbers stay in the library's own tables. A pair is in both reach tables or in
neither; a row that would hold nothing is deleted. A node id is never given to a second name, in any store of the database (``Ids``);
the reads that name ids in a later statement rest on that. Everything runs on the caller's connection, in the caller's transaction.
The form also needs one index on a table that published stores already have, which ``create_all`` never adds: ``STAR_INDEX_SQL``.
``build`` and ``open_sets`` refuse without it (``require_star_index``).
"""
from __future__ import annotations
import inspect, io, json, re, struct, tempfile, textwrap, zlib
from array import array
from bisect import bisect_right
from collections import defaultdict
from types import SimpleNamespace
from pyroaring import BitMap
from sqlalchemy import text as sql
from zanzibar.graphindex import core as _core, processor as _proc, wildcard as _wild

def row_sizes(out=12, in_=16, block=60):
    """Ids per row: 2**out objects, 2**in_ subjects; chunks per row of reach_where. Only tests make them smaller, so that small stores cross rows."""
    global OUT, IN, WHERE, OMASK, IMASK, OBYTES
    OUT, IN, WHERE = out, in_, block; OMASK, IMASK, OBYTES = (1 << OUT) - 1, (1 << IN) - 1, (1 << OUT) // 8
row_sizes()


class Corrupt(RuntimeError):
    """The two reach tables disagree, or a count would go below zero."""


# ---- bodies ---------------------------------------------------------------------------------------------------------
def enc_out(m: int) -> bytes:
    """A set of 0..4095, given as the bits of an int: a list, or the deflated bit string, or the bit string."""
    n = m.bit_count()
    if n <= 6: return b'L' + array('H', bits_of(m)).tobytes()
    b = m.to_bytes(OBYTES, 'little'); z = zlib.compress(b, 6, -15)
    if n <= 200 and 2 * n <= len(z): return b'L' + array('H', bits_of(m)).tobytes()
    return b'Z' + z if len(z) < OBYTES else b'B' + b


def dec_out(b) -> int:
    b = bytes(b); t = b[0]
    if t == 90: return int.from_bytes(zlib.decompress(b[1:], -15, OBYTES), 'little')
    if t == 66: return int.from_bytes(b[1:], 'little')
    m = 0
    for x in array('H', b[1:]): m |= 1 << x
    return m


def out_has(b, bit: int) -> bool:
    b = bytes(b); t = b[0]
    if t == 90: return bool(zlib.decompress(b[1:], -15, OBYTES)[bit >> 3] >> (bit & 7) & 1)
    if t == 66: return bool(b[1 + (bit >> 3)] >> (bit & 7) & 1)
    return bit in array('H', b[1:])


def bits_of(m: int) -> list:
    out = []
    while m:
        x = m & -m; out.append(x.bit_length() - 1); m ^= x
    return out


def _enc_set(S) -> bytes:
    n = len(S)
    if n > 8:
        S = S.copy(); S.run_optimize(); r = S.serialize()
        if n > 254 or len(r) < 2 * n: return b'\xff' + r
    return bytes((n,)) + array('H', S).tobytes()


def _dec_set(b: bytes) -> BitMap:
    return BitMap.deserialize(b[1:]) if b[0] == 255 else BitMap(array('I', array('H', b[1:])))


def _part(T, c):
    """The members of T in subject chunk c, counted from the start of the chunk."""
    if T and (T.max() >> IN != c or T.min() >> IN != c): T = T & _range(c << IN, c + 1 << IN)
    return T.shift(-(c << IN)) if c else T


def _range(a, b): r = BitMap(); r.add_range(a, b); return r


class InRow:
    """One row of reach_in: S who reaches the object, D who is linked directly; P and Q hold (path count - 1) and
    (direct count - 1) in binary, one set per bit."""
    __slots__ = ('S', 'D', 'P', 'Q')
    def __init__(self, S=None, D=None, P=None, Q=None): self.S = S if S is not None else BitMap(); self.D = D if D is not None else BitMap(); self.P = P or []; self.Q = Q or []
    def get(self, s):
        if s not in self.S: return (0, 0)
        d = 0
        if s in self.D: d = 1 + sum(1 << i for i, p in enumerate(self.Q) if s in p)
        return d, 1 + sum(1 << i for i, p in enumerate(self.P) if s in p)
    def _planes(self, L, s, v):
        for i, p in enumerate(L):
            if v >> i & 1: p.add(s)
            else: p.discard(s)
        for i in range(len(L), v.bit_length()): L.append(BitMap([s] if v >> i & 1 else []))
        while L and not L[-1]: L.pop()
    def put(self, s, d, p):
        if p < d or d < 0: raise Corrupt(f'direct count {d}, path count {p}')
        (self.S.add if p else self.S.discard)(s); (self.D.add if d else self.D.discard)(s)
        self._planes(self.P, s, max(p - 1, 0)); self._planes(self.Q, s, max(d - 1, 0))


def enc_in(S, D, P=(), Q=(), sbody=None) -> bytes:
    """D: a set, or True when it is all of S. P, Q: planes of (count - 1)."""
    parts = []
    if D is True or (len(D) == len(S)): mode = 1
    elif not D: mode = 0
    else: mode = 2; parts.append(_enc_set(D))
    parts += [_enc_set(p) for p in P]; parts += [_enc_set(q) for q in Q]
    head = bytes((mode | len(P) << 2 | (128 if Q else 0),)) + (bytes((len(Q),)) if Q else b'')
    return head + b''.join(struct.pack('<H', len(x)) + x for x in parts) + (sbody or _enc_set(S))


def dec_in(b) -> InRow:
    b = bytes(b); h = b[0]; at = 1; nq = 0
    if h & 128: nq = b[1]; at = 2
    np = h >> 2 & 31; sets = []
    for _ in range((h & 3 == 2) + np + nq):
        n, = struct.unpack_from('<H', b, at); sets.append(_dec_set(b[at + 2:at + 2 + n])); at += 2 + n
    S = _dec_set(b[at:]); D = sets.pop(0) if h & 3 == 2 else S.copy() if h & 3 else BitMap()
    return InRow(S, D, sets[:np], sets[np:])


# ---- tables ---------------------------------------------------------------------------------------------------------
def create(cur, pg, index=True):
    """The four tables; and the index, unless this is an upgrade, where it is a step of its own."""
    blob = 'bytea' if pg else 'blob'; tail = '' if pg else ' without rowid'; i = 'bigint' if pg else 'integer'
    cur.execute(f'create table zanzibar_reach_out(subject_id {i} not null, chunk integer not null, body {blob} not null, primary key(subject_id, chunk)){tail}')
    cur.execute(f'create table zanzibar_reach_in(object_id {i} not null, chunk integer not null, body {blob} not null, primary key(object_id, chunk)){tail}')
    cur.execute(f'create table zanzibar_reach_family(store_id varchar not null, type varchar not null, predicate varchar not null, chunk integer not null, '
                f'body {blob} not null, primary key(store_id, chunk, type, predicate)){tail}')
    cur.execute(f'create table zanzibar_reach_where(subject_id {i} not null, type varchar not null, predicate varchar not null, block integer not null, '
                f'chunks {i} not null, primary key(subject_id, type, predicate, block)){tail}')
    if index: cur.execute(STAR_INDEX_SQL['sqlite'])                  # inside a transaction, so without ``concurrently``
TABLES = ('zanzibar_reach_out', 'zanzibar_reach_in', 'zanzibar_reach_family', 'zanzibar_reach_where')


# ---- the index on a table that is already there -----------------------------------------------------------------------
STAR_INDEX = 'ix_zanzibar_residue_star'
_ON = f"index if not exists {STAR_INDEX} on zanzibar_residue (store_id, relation, object_node_id) where stars <> '[]'"
#: The upgrade step, word for word. On PostgreSQL outside a transaction: it does not stop writers. Both can be run again.
STAR_INDEX_SQL = {'sqlite': 'create ' + _ON, 'postgresql': _ON.replace('index', 'create index concurrently', 1)}


class IndexNotCreated(RuntimeError):
    """The new form is refused: a lookup of a boolean relation would read every residue of the relation. Answers would be right."""


def star_index_fault(cur, pg):
    """None, or what is wrong. ``if not exists`` looks at the name alone, so the definition is checked too; and on PostgreSQL a
    ``concurrently`` that was broken off leaves an index of the right name that no query may use."""
    squeeze = lambda x: re.sub(r'::text|[()\s"]', '', x or '').lower(); want = "stars<>'[]'"
    if pg:
        cur.execute("select i.indisvalid and i.indisready,array(select pg_get_indexdef(i.indexrelid,k,true) from generate_series(1,i.indnatts) k order by k),pg_get_expr(i.indpred,i.indrelid),m.amname "
                    "from pg_index i join pg_class c on c.oid=i.indexrelid join pg_am m on m.oid=c.relam where i.indrelid=to_regclass('zanzibar_residue') and c.relname=%s", (STAR_INDEX,))
        x = cur.fetchone()
        if x is None: return 'is missing'
        if not x[0]: return 'was not finished (invalid)'
        return None if [squeeze(c) for c in x[1]] == ['store_id', 'relation', 'object_node_id'] and squeeze(x[2]) == want and x[3] == 'btree' else 'has another definition'
    cur.execute("select sql from sqlite_master where type='index' and tbl_name='zanzibar_residue' and name=?", (STAR_INDEX,)); x = cur.fetchone()
    if x is None: return 'is missing'
    return None if squeeze(x[0]) == 'createindex' + STAR_INDEX + 'onzanzibar_residuestore_id,relation,object_node_idwhere' + want else 'has another definition'


def require_star_index(cur, pg):
    fault = star_index_fault(cur, pg)
    if fault:
        how = STAR_INDEX_SQL['postgresql' if pg else 'sqlite']; gone = '' if fault == 'is missing' else f"drop index {'concurrently ' if pg else ''}{STAR_INDEX}; "
        raise IndexNotCreated(f"index {STAR_INDEX} on zanzibar_residue {fault}, and create_all does not mend that. Run{', outside a transaction' if pg else ''}: {gone}{how}")


class Writer:
    """Buffered bulk rows on one DBAPI cursor: executemany on SQLite, COPY on PostgreSQL. A node's counts are known only at the
    end, and PostgreSQL checks the foreign keys of today's tables: rows that point at nodes wait in a file until ``flush``."""
    WAIT = ('zanzibar_residue', 'zanzibar_edge')
    def __init__(self, cur, pg, n=20000): self.cur, self.pg, self.n = cur, pg, n; self.buf = defaultdict(list); self.rows = defaultdict(int); self.late = {}
    def add(self, table, cols, row):
        b = self.buf[(table, cols)]; b.append(row)
        if len(b) >= self.n: self._put(table, cols, b); b.clear()
    def flush(self):
        for (t, c), b in self.buf.items():
            if b: self._put(t, c, b); b.clear()
        for (t, c), f in self.late.items(): f.seek(0); self.cur.copy_expert(f'copy {t}({c}) from stdin', f, 1 << 20); f.close()
        self.late.clear()
    def _put(self, t, c, b):
        self.rows[t] += len(b)
        if not self.pg: self.cur.executemany(f"insert into {t}({c}) values({','.join('?' * len(b[0]))})", b); return
        esc = lambda x: '\\\\x' + x.hex() if type(x) is bytes else str(x) if type(x) is not str else x.replace('\\', '\\\\') if '\\' in x else x
        x = ''.join(['\t'.join(map(esc, r)) + '\n' for r in b])
        if t in self.WAIT: self.late.setdefault((t, c), None) or self.late.__setitem__((t, c), tempfile.TemporaryFile('w+')); self.late[(t, c)].write(x)
        else: self.cur.copy_expert(f'copy {t}({c}) from stdin', io.StringIO(x))


# ---- node ids ----------------------------------------------------------------------------------------------------------
class Ids:
    """Runs of node ids that nobody was ever given and nobody else can be given, in any store of the database, whatever became of the
    rows. They come from where ``zanzibar_node`` gets its own: the sequence on PostgreSQL, ``sqlite_sequence`` on SQLite. No lock is
    taken on PostgreSQL: other writers draw from the same sequence meanwhile, which only splits a run in two."""
    def __init__(self, cur, pg): self.cur, self.pg, self.drawn, self.lowest = cur, pg, 0, 0
    def draw(self, n):
        """n new ids as ascending (first, last) runs, all above every id drawn before."""
        self.drawn += n; c = self.cur
        if not self.pg:                                             # the update takes the write lock before anything is read
            c.execute("update sqlite_sequence set seq=seq+? where name='zanzibar_node'", (n,))
            if not c.rowcount: c.execute("insert into sqlite_sequence(name,seq) values('zanzibar_node',?)", (n,))
            c.execute("select seq from sqlite_sequence where name='zanzibar_node'"); last = c.fetchone()[0]; self.lowest = self.lowest or last - n; return [(last - n + 1, last)]
        c.execute("select min(v),max(v),case when max(v)-min(v)+1>count(*) then array_agg(v) end from (select nextval(pg_get_serial_sequence('zanzibar_node','id')) v from generate_series(1,%s)) x", (n,))
        a, b, split = c.fetchone()
        if split is None: return [(a, b)]
        runs = []
        for v in sorted(split):
            if runs and runs[-1][1] + 1 == v: runs[-1][1] = v
            else: runs.append([v, v])
        return [tuple(r) for r in runs]
    def one_run(self, n, tries=4):
        """n ids in one run, or None when other writers keep cutting in."""
        for _ in range(tries):
            r = self.draw(n)
            if len(r) == 1: return r[0]
    def give_back(self, last):
        """SQLite only, where the file is ours until the commit: the ids above ``last`` were never used."""
        if not self.pg and self.drawn: self.cur.execute("update sqlite_sequence set seq=? where name='zanzibar_node'", (max(last, self.lowest),))


# ---- the builder's output -------------------------------------------------------------------------------------------
class SetSink:
    """Takes finished objects from ``closure_stream.Builder`` and writes the three tables, nodes, residues and entity numbers.

    NUMBERS. The builder's own ids are ranges by relation. Names of small types keep them, moved up by ``off``; every node of a large
    type gets the next free id when it is first written, so one object's nodes stand together, as single writes number them.
    All ids come from ``Ids``. Should other writers keep splitting the run for the small types, those are numbered like the large."""
    def __init__(self, w: Writer, store_id: str, edges=False):
        self.w, self.store, self.with_edges = w, store_id, edges
        self.st = defaultdict(int); self.b = None; self.chunks = {}; self.bodies = {}; self.low = None; self.wall = 0; self.where = {}
        self.ids = Ids(w.cur, w.pg)
    def _bind(self, b):
        self.b = b; E = self.small_end = min(self.small_end, b.max_id); self.leaf = b.si.leaf_families
        n = max([b.WSPAN] + [x + b.cnt[b.types[f[0]]] for f, x in b.base.items() if x < E]) - 1        # builder ids 1..n are the small types'
        run = self.ids.one_run(n) if n else (1, 0)
        if run and b.max_id > 1 << 20 and n <= IMASK and run[0] >> IN != run[1] >> IN:     # keep the usual subjects in one row of reach_in
            self.ids.draw(IMASK + 1 - (run[1] + 1 & IMASK)); run = self.ids.one_run(n)
        if not run: E = self.small_end = 1; run = (1, 0); self.st['small_run_split'] = 1
        self.off = run[0] - 1; self.small_last = run[1]; self.lo = run[0]; self.runs = []; self.next = self.stop = None; self.first = None
        self.map = array('I', bytes(4 * max(0, b.max_id - E))); self.left = len(self.map)
        self.rc = array('i', bytes(4 * (run[1] - run[0] + 1))); self.low = BitMap(); self.low.add_range(0, E)
    dset = None                                                     # set by the builder, unused here
    def _new(self):
        if self.next is None or self.next > self.stop:
            if not self.runs: self.runs = self.ids.draw(max(1, min(65536, self.left)))
            self.next, self.stop = self.runs.pop(0)
            if self.stop >= 1 << 32: raise Corrupt('more than 2**32 node ids')
            if self.first is None:
                self.first = self.next
                if self.small_last < self.lo: self.lo = self.next
                self.wall = self.start = (self.first >> OUT) + (self.small_last >= self.lo and self.small_last >> OUT == self.first >> OUT); self.floor = self.wall // WHERE    # below: small types, open to the end
            self.rc.extend([0] * (self.next - self.lo - len(self.rc)))
        i = self.next; self.next += 1; self.left -= 1; self.rc.append(0); return i
    def fid(self, x):
        if x < self.small_end: return x + self.off
        i = self.map[x - self.small_end]
        if not i: i = self.map[x - self.small_end] = self._new()
        return i
    def _tr(self, S):
        if not S or S.max() < self.small_end: return S.shift(self.off) if S and self.off else S
        T = (S & self.low).shift(self.off); T.update([self.fid(x) for x in S - self.low]); return T
    def _need(self):
        if self.low is None: self._bind(self.builder)
    def node_in(self, o, rc): self._need(); self.rc[self.fid(o) - self.lo] += rc
    # one object: S who reaches it (builder ids), D direct counts or None when derived, pl planes of path counts
    def edges(self, o, pl, d): self._object(o, pl[0] if len(pl) == 1 else BitMap.union(*pl), d, pl)
    def derived(self, o, S): self._need(); self.rc[self.fid(o) - self.lo] += len(S); self._object(o, S, None, None)
    def _object(self, o, S0, d, pl):
        self._need(); i = self.fid(o); st = self.st; n = len(S0); st['pairs'] += n; st['object_nodes'] += 1
        hit = self.bodies.get(id(S0))
        if hit is None:
            S = self._tr(S0); c = S.max() >> IN; hit = (S0, S, _enc_set(_part(S, c)) if S.min() >> IN == c else None, c)
            if len(self.bodies) > 50000: self.bodies.clear()
            self.bodies[id(S0)] = hit
        S, body = hit[1], hit[2]; P = Q = ()
        if d is None: D = True
        else:
            D = True if len(d) == n else BitMap([self.fid(x) for x in d])
            for x, m in d.items():
                if m > 1: Q = [BitMap([self.fid(x) for x, m in d.items() if m - 1 >> k & 1]) for k in range((max(d.values()) - 1).bit_length())]; st['direct_over_1'] += len(Q); break
            if len(pl) > 1:                                         # planes of count - 1, from planes of count
                over = BitMap.union(*pl[1:])
                if over:
                    c = {x: sum(1 << k for k, p in enumerate(pl) if x in p) - 1 for x in over}; st['paths_over_1'] += len(c)
                    P = [BitMap([self.fid(x) for x, v in c.items() if v >> k & 1]) for k in range(max(c.values()).bit_length())]
        w = self.w
        if body is not None: w.add('zanzibar_reach_in', 'object_id,chunk,body', (i, c := hit[3], b := enc_in(S, *((D, P, Q) if not c else (D if D is True else _part(D, c), [_part(p, c) for p in P], [_part(q, c) for q in Q])), body))); st['in_rows'] += 1; st['in_bytes'] += len(b)
        else:
            for c in sorted({x >> IN for x in S}):
                cut = lambda T: _part(T, c)
                p2 = [cut(p) for p in P]; q2 = [cut(q) for q in Q]
                while p2 and not p2[-1]: p2.pop()
                while q2 and not q2[-1]: q2.pop()
                w.add('zanzibar_reach_in', 'object_id,chunk,body', (i, c, b := enc_in(cut(S), True if D is True else cut(D), p2, q2))); st['in_rows'] += 1; st['in_bytes'] += len(b)
        if self.with_edges:
            r = InRow(S, S if D is True else D, P, Q)
            for s in S: x = r.get(s); w.add('zanzibar_edge', 'store_id,subject_id,object_id,direct_edge_count,indirect_edge_count,derived', (self.store, s, i, x[0], x[1], d is None))
        # the other direction: one open chunk of 4,096 objects, as distinct audiences
        c = self.chunks.get(i >> OUT)
        if c is None:
            if self.first is not None and self.start <= i >> OUT < self.wall: raise Corrupt(f'object {i} arrived after its chunk was written')
            c = self.chunks[i >> OUT] = SimpleNamespace(base=[], ids={}, one=defaultdict(int), xor=defaultdict(int), der=0, fam=defaultdict(int))
        bit = 1 << (i & OMASK)
        if d is None: c.der |= bit
        if o >= self.b.WSPAN: c.fam[bisect_right(self.b.fam_at, o) - 1] |= bit
        if n <= 8:
            for s in S: c.one[s] |= bit
            return
        k = c.ids.get(id(S))
        if k is None:
            for j in range(len(c.base) - 1, max(-1, len(c.base) - 9), -1):
                m = S.symmetric_difference_cardinality(c.base[j][0])
                if m <= 16 and m * 8 <= n:
                    if m:
                        for s in S ^ c.base[j][0]: c.xor[s] ^= bit
                        c.base[j][1] |= bit; return
                    k = j; break
            else: k = len(c.base); c.base.append([S, 0]); st['audiences'] += 1
            c.ids[id(S)] = k; c.base[k].append(S)
        c.base[k][1] |= bit
    def residue(self, o, rel, stars, neg, upos):
        self._need(); i = self.fid(o); key = self.b.wkey; w = self.w; neg = sorted(self._tr(neg)); upos = sorted(self._tr(upos))
        w.add('zanzibar_residue', 'store_id,object_node_id,relation,stars,neg,upos,version', (self.store, i, rel, json.dumps(sorted([key[x][1], key[x][0]] for x in stars)), json.dumps(neg), json.dumps(upos), 1))
        for x in {*neg, *upos}: w.add('zanzibar_residue_ref', 'store_id,subject_node_id,object_node_id', (self.store, x, i))
        self.st['residues'] += 1; self.st['residue_refs'] += len(neg) + len(upos)
    def object_done(self):
        if self.low is None or self.first is None: return
        now = self.next >> OUT
        if now <= self.wall: return
        for k in [k for k in self.chunks if self.wall <= k < now]: self._chunk(k, self.chunks.pop(k))
        self.wall = now; self._where(now // WHERE)
    def _where(self, now=None):
        """Write the finished rows of reach_where: blocks from ``floor`` to ``now``, or all."""
        for j in sorted(j for j in self.where if now is None or self.floor < j < now):
            for s, got in sorted(self.where.pop(j).items()):
                out = defaultdict(int)
                for fams, chunks in got.items():
                    for f in fams: out[f] |= chunks
                for f, m in out.items(): self.w.add('zanzibar_reach_where', 'subject_id,type,predicate,block,chunks', (s, *self.b.fam_keys[f], j, m)); self.st['where_rows'] += 1
    def _chunk(self, k, c):
        sig = defaultdict(list); st = self.st
        for j, b in enumerate(c.base):
            for s in b[0]: sig[s].append(j)
        memo = {}; enc = {}; W = self.where.setdefault(k // WHERE, defaultdict(lambda: defaultdict(int))); here = 1 << k % WHERE
        fam = [(f, m) for f, m in c.fam.items() if self.b.fam_keys[f] not in self.leaf]; same = {}
        for s in sorted(sig.keys() | c.one.keys() | c.xor.keys()):
            t = tuple(sig.get(s, ())); m = memo.get(t)
            if m is None:
                m = 0
                for j in t: m |= c.base[j][1]
                memo[t] = m
            m = m ^ c.xor.get(s, 0) | c.one.get(s, 0)
            if not m: continue
            e = enc.get(m)
            if e is None: e = enc[m] = (enc_out(m), m.bit_count(), (m & c.der).bit_count(), same.setdefault(t := tuple([f for f, g in fam if g & m]), t))
            st['out_rows'] += 1; st['out_bytes'] += len(e[0]); st['out_pairs'] += e[1]; self.rc[s - self.lo] += e[2]
            if e[3]: W[s][e[3]] |= here
            self.w.add('zanzibar_reach_out', 'subject_id,chunk,body', (s, k, e[0]))
        st['out_distinct'] += len(enc)
    def finish(self, b):
        self._need()
        for k in sorted(self.chunks): self._chunk(k, self.chunks[k])
        self._where(); self.chunks.clear(); self.bodies.clear(); st = self.st
        if st['out_pairs'] != st['pairs']: raise Corrupt((st['out_pairs'], st['pairs']))
        fam = {}; byt = defaultdict(list); ex, expl, w, store = b.exists, b.explicit, self.w, self.store; NC = 'id,store_id,predicate,type,name,wildcard,implicit,reference_count'
        out_rc = b.out_rc; tf = (lambda v: 't' if v else 'f') if w.pg else bool
        for f, base in b.base.items(): byt[f[0]].append((base, f[1]))
        def node(x, p, t, nm, wc):
            i = self.fid(x); st['nodes'] += 1
            w.add('zanzibar_node', NC, (i, store, p, t, nm, wc, tf(x not in expl), self.rc[i - self.lo] + out_rc.get(x, 0)))
            if not wc:
                m = fam.get((t, p, i >> OUT))
                if m is None: m = fam[(t, p, i >> OUT)] = bytearray(OBYTES)
                m[(i & OMASK) >> 3] |= 1 << (i & 7)
        for x in b.wkey:
            if x in ex: node(x, *b.wkey[x])
        for t, fs in byt.items():
            names = [None] * b.cnt[b.types[t]]; ti = b.types[t]
            for e, nm in enumerate(b.names):
                if b.etype[e] == ti: names[b.ordinal[e]] = nm
            have = []
            for o, nm in enumerate(names):
                k = st['nodes']
                for base, p in fs:
                    if base + o in ex: node(base + o, p, t, nm, '')
                if st['nodes'] > k: have.append(nm)
            for k, nm in enumerate(sorted(have)): w.add('zanzibar_index_entity', 'store_id,type,name,ordinal', (store, t, nm, k))
        for (t, p, k), m in sorted(fam.items()):
            z = enc_out(int.from_bytes(m, 'little')); st['family_rows'] += 1; st['family_bytes'] += len(z)
            w.add('zanzibar_reach_family', 'store_id,chunk,type,predicate,body', (store, k, t, p, z))
        w.flush(); st['max_id'] = last = self.next - 1 if self.next else self.small_last; st['first_id'] = self.lo; st['ids_drawn'] = self.ids.drawn; self.ids.give_back(last)


def build(cur, pg, store_id, ruleset, rows, edges=False, progress=None):
    """Write the whole index of ``rows`` (six-part facts, in log order) through ``cur``. The caller commits."""
    from benchmarks.closure_stream import Builder
    require_star_index(cur, pg)
    s = SetSink(Writer(cur, pg), store_id, edges); b = Builder(ruleset, ruleset.schema_info, s, progress=progress); s.builder = b
    b.build(rows)
    if s.low is None: s.finish(b)
    return s, b


# ---- the seam: get, out, into, apply, drop ----------------------------------------------------------------------------
class Reach:
    """Every statement on pairs. ``leaf``: the schema's leaf relations. ``conn`` is a SQLAlchemy connection already in the caller's transaction."""
    def __init__(self, conn, store_id, leaf):
        self.conn, self.store, self.leaf = conn, store_id, leaf; self.pg = conn.dialect.name == 'postgresql'; self.st = defaultdict(int)
        self.cur = conn.connection.cursor(); self.p = '%s' if self.pg else '?'
    def q(self, s, args=()):
        self.st['statements'] += 1; self.cur.execute(s.replace('?', '%s') if self.pg else s, args); return self.cur.fetchall()
    def lock(self): self.conn.execute(sql('select id from zanzibar_store where id=:i for update' if self.pg else 'update zanzibar_store set id=id where id=:i'), {'i': self.store})
    def _pairs(self, table, a, keys):
        """Rows of (a, chunk) keys, grouped by whichever part has fewer values so that each statement is one index range."""
        A = defaultdict(list); C = defaultdict(list)
        for x, c in keys: A[x].append(c); C[c].append(x)
        out = {}
        G, one, many = (C, 'chunk', a) if len(C) <= len(A) else (A, a, 'chunk')
        if min(len(A), len(C)) > 4:                                 # scattered: row values
            keys = list(keys)
            for i in range(0, len(keys), 400):
                k = keys[i:i + 400]
                for x, c, b in self.q(f"with k(x,c) as (values {','.join(['(?,?)'] * len(k))}) select t.{a},t.chunk,t.body from k cross join {table} t where t.{a}=k.x and t.chunk=k.c", [v for y in k for v in y]): out[(x, c)] = b
            return out
        for g, m in G.items():
            for i in range(0, len(m), 800):
                k = m[i:i + 800]
                for x, c, b in self.q(f"select {a},chunk,body from {table} where {one}=? and {many} in ({','.join('?' * len(k))})", [g, *k]): out[(x, c)] = b
        return out
    def has(self, keys):
        """Any of these (subject, object) pairs? One statement, one row per pair at most."""
        k = {(s, o >> OUT) for s, o in keys}
        if not k: return False
        rows = self.q(' union all '.join(['select subject_id,chunk,body from zanzibar_reach_out where subject_id=? and chunk=?'] * len(k)), [v for y in k for v in y])
        got = {(s, c): b for s, c, b in rows}
        return any((b := got.get((s, o >> OUT))) is not None and out_has(b, o & OMASK) for s, o in keys)
    def get(self, s, o):
        r = self.q('select body from zanzibar_reach_in where object_id=? and chunk=?', (o, s >> IN)); return dec_in(r[0][0]).get(s & IMASK) if r else (0, 0)
    def out(self, s):
        return [c << OUT | x for c, b in self.q('select chunk,body from zanzibar_reach_out where subject_id=?', (s,)) for x in bits_of(dec_out(b))]
    def into(self, o, counts=False):
        out = {}
        for c, b in self.q('select chunk,body from zanzibar_reach_in where object_id=?', (o,)):
            r = dec_in(b)
            for x in r.S: out[c << IN | x] = r.get(x) if counts else None
        return out
    def _put(self, table, cols, key, rows, gone):
        n = len(cols.split(','))
        if gone:
            ks = key.split(',')
            for k in gone: self.q2(f"delete from {table} where {' and '.join(x + '=?' for x in ks)}", k)
        if rows:
            up = f' on conflict({key}) do update set body=excluded.body'; self.st['statements'] += 1
            if self.pg:
                from psycopg2.extras import execute_values
                execute_values(self.cur, f'insert into {table}({cols}) values %s{up}', rows, page_size=1000)
            else: self.cur.executemany(f"insert into {table}({cols}) values({','.join('?' * n)}){up}", rows)
        self.st[table[9:] + '_rows'] += len(rows) + len(gone); self.st['bytes'] += sum(len(r[-1]) for r in rows)
    def q2(self, s, args): self.st['statements'] += 1; self.cur.execute(s.replace('?', '%s') if self.pg else s, args)
    def apply(self, changes, born=(), died=()):
        """changes: {(subject, object): (change of direct count, change of path count)}. born, died: (id, type, predicate) of
        concrete nodes. Returns the pairs that appeared (+1) or went (-1). THE CALLER HOLDS THE STORE LOCK."""
        per = defaultdict(list)
        for (s, o), x in changes.items(): per[(o, s >> IN)].append((s, x))
        old = self._pairs('zanzibar_reach_in', 'object_id', per.keys()); rows, gone, flips = [], [], {}
        for k, ch in per.items():
            b = old.get(k); r = dec_in(b) if b is not None else InRow(); o = k[0]
            for s, (dd, dp) in ch:
                l = s & IMASK; d, p = r.get(l); nd, np = d + dd, p + dp
                if np < 0 or nd < 0: raise Corrupt(f'pair {s}->{o}: counts {d},{p} change by {dd},{dp}')
                r.put(l, nd, np)
                if bool(p) != bool(np): flips[(s, o)] = 1 if np else -1
            if r.S: rows.append((*k, enc_in(r.S, r.D, r.P, r.Q)))
            else: gone.append(k)
        self._put('zanzibar_reach_in', 'object_id,chunk,body', 'object_id,chunk', rows, gone)
        add = defaultdict(int); cut = defaultdict(int)
        for (s, o), v in flips.items(): (add if v > 0 else cut)[(s, o >> OUT)] |= 1 << (o & OMASK)
        fa, fc = defaultdict(int), defaultdict(int)
        for L, F in ((born, fa), (died, fc)):
            for i, t, p in L: F[(i >> OUT, t, p)] |= 1 << (i & OMASK)
        # which relations the changed chunks hold, before this write: the family rows are needed to change them and to keep reach_where
        old = {}; ks = sorted({c for _, c in add.keys() | cut.keys()} | {k[0] for k in fa.keys() | fc.keys()})
        for i in range(0, len(ks), 800):
            for c, t, p, b in self.q(f"select chunk,type,predicate,body from zanzibar_reach_family where store_id=? and chunk in ({','.join('?' * len(ks[i:i + 800]))})", [self.store, *ks[i:i + 800]]): old[(c, t, p)] = bytes(b)
        here = defaultdict(list); masks = {b: dec_out(b) for b in set(old.values())}
        for k in old.keys() | fa.keys():
            if k[1:] not in self.leaf: here[k[0]].append((k[1:], (masks[old[k]] if k in old else 0) | fa.get(k, 0)))
        if add or cut: self._merge('zanzibar_reach_out', 'subject_id,chunk,body', 'subject_id,chunk', add, cut, self._pairs('zanzibar_reach_out', 'subject_id', add.keys() | cut.keys()), (), here)
        if fa or fc: self._merge('zanzibar_reach_family', 'store_id,chunk,type,predicate,body', 'store_id,chunk,type,predicate', fa, fc, old, (self.store,))
        return flips
    def _where(self, up, down):
        """Set and clear bits of reach_where. Setting needs no read; the store lock orders both."""
        t = 'zanzibar_reach_where'; key = 'subject_id=? and type=? and predicate=? and block=?'
        if up:
            self.st['statements'] += 1; q = f'insert into {t}(subject_id,type,predicate,block,chunks) values %s on conflict(subject_id,type,predicate,block) do update set chunks={t}.chunks|excluded.chunks'; L = [(*k, m) for k, m in up.items()]
            if self.pg:
                from psycopg2.extras import execute_values
                execute_values(self.cur, q, L, page_size=1000)
            else: self.cur.executemany(q % '(?,?,?,?,?)', L)
        L = [(*k, m) for k, m in down.items()]
        for i in range(0, len(L), 1000):
            part = L[i:i + 1000]; self.st['statements'] += 2
            if self.pg:
                from psycopg2.extras import execute_values
                on = f'{t}.subject_id=v.s and {t}.type=v.t and {t}.predicate=v.p and {t}.block=v.j'
                execute_values(self.cur, f'update {t} set chunks={t}.chunks-v.m from (values %s) v(s,t,p,j,m) where {on} and {t}.chunks&v.m=v.m', part, page_size=1000); n = self.cur.rowcount
                execute_values(self.cur, f'delete from {t} using (values %s) v(s,t,p,j) where {on} and {t}.chunks=0', [x[:4] for x in part], page_size=1000)
            else:
                self.cur.executemany(f'update {t} set chunks=chunks-?5 where subject_id=?1 and type=?2 and predicate=?3 and block=?4 and chunks&?5=?5', part); n = self.cur.rowcount
                self.cur.executemany(f'delete from {t} where {key} and chunks=0', [x[:4] for x in part])
            if n != len(part): raise Corrupt(f'{t}: a bit to clear is not set')
        self.st['reach_where_rows'] += len(up) + len(down)
    def _merge(self, table, cols, key, add, cut, old, pre, here=None):
        rows, gone = [], []; memo = {}; up, down = defaultdict(int), defaultdict(int)
        for k in add.keys() | cut.keys():
            b = old.get(k); a, c = add.get(k, 0), cut.get(k, 0); mk = (bytes(b) if b is not None else None, a, c, k[1] if here is not None else 0); z = memo.get(mk)
            if z is None:
                m = dec_out(b) if b is not None else 0
                if m & a or c & ~m: raise Corrupt(f'{table} {k}: a change does not fit what is stored')
                was, m = m, m & ~c | a; F = here.get(k[1], ()) if here is not None else ()
                z = memo[mk] = enc_out(m) if m else b'', [f for f, g in F if g & a and not g & was], [f for f, g in F if g & c and not g & m]
            z, fresh, over = z
            for L, D in ((fresh, up), (over, down)):
                for f in L: D[(k[0], *f, k[1] // WHERE)] |= 1 << k[1] % WHERE
            if z: rows.append((*pre, *k, z))
            else: gone.append((*pre, *k))
        self._put(table, cols, key, rows, gone)
        if up or down: self._where(up, down)
    def clear(self):
        """Every row of the store, by its nodes (before zanzibar_node is emptied)."""
        for t, a in (('out', 'subject_id'), ('where', 'subject_id'), ('in', 'object_id')): self.q2(f'delete from zanzibar_reach_{t} where {a} in (select id from zanzibar_node where store_id=?)', (self.store,))
        self.q2('delete from zanzibar_reach_family where store_id=?', (self.store,))
    def everything(self, whole=False):
        """Whole store, for tests: ({(s, o): (direct, paths)}, {(s, o)} of the other table, {(type, predicate): ids}, {(s, type, predicate, chunk)}); refuses
        empty rows. Rows of other stores are left out by their node, unless ``whole``; ``strays`` counts rows that belong to no node at all."""
        a, b, f, w = {}, set(), defaultdict(set), set(); st = () if whole else (self.store,); mine = lambda k: '' if whole else f' where {k} in (select id from zanzibar_node where store_id=?)'
        for o, c, z in self.q(f'select object_id,chunk,body from zanzibar_reach_in{mine("object_id")}', st):
            r = dec_in(z)
            if not r.S or not r.D <= r.S or any(not p <= r.S for p in r.P) or any(not q <= r.D for q in r.Q): raise Corrupt(f'reach_in {o},{c}')
            for s in r.S: a[(c << IN | s, o)] = r.get(s)
        for s, c, z in self.q(f'select subject_id,chunk,body from zanzibar_reach_out{mine("subject_id")}', st):
            m = dec_out(z)
            if not m: raise Corrupt(f'reach_out {s},{c} is empty')
            b.update((s, c << OUT | x) for x in bits_of(m))
        for t, p, c, z in self.q('select type,predicate,chunk,body from zanzibar_reach_family where store_id=?', (self.store,)): f[(t, p)].update(c << OUT | x for x in bits_of(dec_out(z)))
        for s, t, p, j, m in self.q(f'select subject_id,type,predicate,block,chunks from zanzibar_reach_where{mine("subject_id")}', st):
            if not m: raise Corrupt(f'reach_where {s},{t}#{p},{j} is empty')
            w.update((s, t, p, j * WHERE + i) for i in bits_of(m))
        return a, b, f, w
    def strays(self): return sum(self.q(f'select count(*) from zanzibar_reach_{t} where {a} not in (select id from zanzibar_node)')[0][0] for t, a in (('out', 'subject_id'), ('where', 'subject_id'), ('in', 'object_id')))


# ---- the shipped readers, with only their statements on pairs replaced -------------------------------------------------
def _patched(fn, old, new):
    src = textwrap.dedent(inspect.getsource(fn)); i = src.index(old[0]); j = src.index(old[1], i) + len(old[1])
    if src.count(old[0]) != 1: raise RuntimeError('the shipped reader changed')
    ns = dict(vars(_wild)); exec(src[:i] + new + src[j:], ns); return ns[fn.__name__]


class SetReachability(_core.ReachabilityIndex):
    """Reads pairs from the sets. Writing through it is refused: a prototype."""
    leaf = frozenset()
    def reach(self): return Reach(self.session.connection(), self.store_id, self.leaf)
    def any_pair(self, keys): return self.reach().has(keys)
    def check_reachable_by_id(self, s, o): return self.reach().has([(s, o)])
    def direct_edge_exists_by_id(self, s, o): return self.reach().get(s, o)[0] > 0
    def lookup_reachable(self, s): return set(self.reach().out(s))
    def lookup_reverse(self, o): return set(self.reach().into(o))
    def add_edge_by_id(self, *a, **k): raise NotImplementedError
    remove_edge_by_id = _add_direct_edge_unsafe = add_edge_by_id


class SetIndex(_wild.WildcardIndex):
    _check_internal = _patched(_wild.WildcardIndex._check_internal, ('row = self.idx.session.exec(', 'return row is not None'), 'return self.idx.any_pair(keys)')

    def _forward_names(self, s_pred, s_type, s_name, o_type, relation):
        info = self.schema_info
        if (s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families: return set(), False
        if self._reflexive_reads and s_pred != '...' and s_name != '*' and (s_type, s_pred) in self._seed_index:
            return super()._forward_names(s_pred, s_type, s_name, o_type, relation)      # goes through lookup and check
        r = self.idx.reach(); star = 'any' if s_name == '*' or (s_type, s_pred) in info.subject_wildcard_shapes else None
        me, my = _node_ids(self.idx.store_id, s_type, s_pred, s_name, star)
        blob = 'null::bytea' if r.pg else 'null'; txt = 'null::varchar' if r.pg else 'null'; st = self.idx.store_id
        # reach_where names the chunks; each of them holds at least one answer, and its two rows are fetched by their full key
        bits = ','.join(f'({i})' for i in range(WHERE))
        q = (f'select c.chunk,(select o.body from zanzibar_reach_out o where o.subject_id=c.s and o.chunk=c.chunk),(select f.body from zanzibar_reach_family f where f.store_id=? and f.chunk=c.chunk and f.type=? and f.predicate=?),{txt},{txt},{txt},{txt},0 '
             f'from (select w.subject_id s,w.block*{WHERE}+i.column1 chunk from zanzibar_reach_where w cross join (values {bits}) i where w.subject_id in ({me}) and w.type=? and w.predicate=? and (w.chunks>>i.column1)&1=1) c '
             f"union all select w.id,o.body,{blob},{txt},{txt},{txt},{txt},0 from zanzibar_node w join zanzibar_reach_out o on o.chunk=w.id/{1 << OUT} where w.store_id=? and w.type=? and w.predicate=? and w.name='*' and w.wildcard='all' and o.subject_id in ({me})")
        a = [st, o_type, relation, *my, o_type, relation, st, o_type, relation, *my]
        if (o_type, relation) in info.derived_families:
            sid, sa = _node_ids(st, s_type, s_pred, s_name, None) if s_name != '*' else ('select null::int' if r.pg else 'select null', [])
            # objects a star covers, from the partial index; objects that name this userset, from the reference table. A bare
            # subject is never in ``upos``, so nothing else can grant, and the cost follows the answer, not the store.
            res = f' union all select 0,{blob},{blob},n.name,x.stars,x.neg,x.upos,({sid}) from zanzibar_residue x join zanzibar_node n on n.id=x.object_node_id where x.store_id=? and x.relation=? and n.type=?'
            q += res + " and x.stars<>'[]'"; a += [*sa, st, relation, o_type]
            if s_pred != '...' and s_name != '*':
                q += res + f' and x.object_node_id in (select object_node_id from zanzibar_residue_ref where store_id=? and subject_node_id in ({sid}))'; a += [*sa, st, relation, o_type, st, *sa]
        ids, names, everything, want, fsize = [], set(), False, [s_type, s_pred], 0
        for k, body, fam, name, stars, neg, upos, sub in r.q(q, a):
            if fam is not None or name is None and body is None:
                if fam is None or body is None: raise Corrupt(f'reach_where names chunk {k}, which is not there')
                g = dec_out(fam); fsize += g.bit_count(); m = dec_out(body) & g; ids.extend(k << OUT | x for x in bits_of(m))
            elif body is not None: everything = everything or out_has(body, k & OMASK)
            elif want in json.loads(stars):
                if sub is None or sub not in json.loads(neg) or sub in json.loads(upos): names.add(name)
            elif sub is not None and sub in json.loads(upos): names.add(name)
        # Most of the relation: read it once instead of name by name. fsize is only the relation's size inside the chunks that hold an
        # answer; what the whole of it holds is counted no further than three times the answers, so the cost still follows them.
        if len(ids) > 5000 and fsize <= 3 * len(ids) and r.q("select count(*) from (select 1 from zanzibar_node where store_id=? and predicate=? and type=? and wildcard='' limit ?) x", (st, relation, o_type, 3 * len(ids) + 1))[0][0] <= 3 * len(ids):
            I = BitMap(ids); names.update(n for i, n in r.q("select id,name from zanzibar_node where store_id=? and predicate=? and type=? and wildcard=''", (st, relation, o_type)) if i in I)
        else: names.update(n for _, n, _, _, _ in node_rows(r, ids))
        return names, everything

    def _reverse_names(self, relation, o_type, o_name, s_type, s_pred):
        info = self.schema_info; derived = (o_type, relation) in info.derived_families
        if (s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families or derived and o_name == '*': return set(), False, set()
        if self._reflexive_reads and s_pred != '...': return super()._reverse_names(relation, o_type, o_name, s_type, s_pred)
        r = self.idx.reach(); st = self.idx.store_id; blob = 'null::bytea' if r.pg else 'null'; txt = 'null::varchar' if r.pg else 'null'
        star = 'all' if o_name == '*' or (o_type, relation) in info.object_wildcard_shapes else None
        me, my = _node_ids(st, o_type, relation, o_name, star)
        q = f'select 0,chunk,body,{txt},{txt},{txt},{txt},{txt} from zanzibar_reach_in where object_id in ({me})'; a = [*my]
        if derived:
            tg, ta = _node_ids(st, o_type, relation, o_name, None)
            q += (f' union all select 1,0,{blob},stars,neg,upos,{txt},{txt} from zanzibar_residue where store_id=? and object_node_id in ({tg})'
                  f' union all select 2,n.id,{blob},n.type,n.predicate,n.name,{txt},{txt} from zanzibar_residue_ref f join zanzibar_node n on n.id=f.subject_node_id where f.store_id=? and f.object_node_id in ({tg})')
            a += [st, *ta, st, *ta]
        ids, everyone, neg, upos, rec = [], False, [], [], {}
        for kind, k, body, x, y, z, _, _ in r.q(q, a):
            if kind == 0: ids.extend(k << IN | s for s in dec_in(body).S)
            elif kind == 1: neg, upos = json.loads(y), json.loads(z); everyone = [s_type, s_pred] in json.loads(x)
            else: rec[k] = (x, y, z)
        names = set()
        if len(ids) > 900: ids = _of_family(r, ids, s_type, s_pred)
        for _, n, t, p, w in node_rows(r, ids):
            if (t, p) == (s_type, s_pred):
                if w == '': names.add(n)
                elif w == 'any': everyone = True
        named = lambda L: {rec[i][2] for i in L if rec[i][:2] == (s_type, s_pred)}       # a missing name is a KeyError: refuse
        names |= named(upos); return names, everyone, (named(neg) - names if everyone else set())


def _node_ids(store, t, p, name, star):
    w, a = [], [store, t, p]
    if name != '*': w.append("(name=? and wildcard='')"); a.append(name)
    if star: w.append("(name='*' and wildcard=?)"); a.append(star)
    return f"select id from zanzibar_node where store_id=? and type=? and predicate=? and ({' or '.join(w)})", a


def _of_family(r, ids, t, p):
    """Those of ``ids`` that are nodes of one relation, its stars included, before anything is named. A later statement may say so:
    an id keeps its relation for as long as it lives, and never gets another."""
    S = BitMap(ids); T = BitMap(); ks = sorted({x >> OUT for x in S})
    for i in range(0, len(ks), 800):
        for c, b in r.q(f"select chunk,body from zanzibar_reach_family where store_id=? and type=? and predicate=? and chunk in ({','.join('?' * len(ks[i:i + 800]))})", [r.store, t, p, *ks[i:i + 800]]): T.update([c << OUT | x for x in bits_of(dec_out(b))])
    T.update([i for i, in r.q("select id from zanzibar_node where store_id=? and type=? and predicate=? and name='*'", (r.store, t, p))])
    return list(S & T)


def node_rows(r, ids):
    """(id, name, type, predicate, wildcard) of the ids; a node that is gone is left out (an id never names a second node)."""
    out = []
    for i in range(0, len(ids), 900):
        k = ids[i:i + 900]; out += r.q(f"select id,name,type,predicate,wildcard from zanzibar_node where id in ({','.join('?' * len(k))})", k)
    return out


class SetProcessor(_proc.DeltaProcessor):
    """Used only to evaluate a boolean relation for a userset subject at read time."""
    def _direct_incoming(self, o): return [SimpleNamespace(subject_id=s) for s, (d, _) in self.idx.reach().into(o, True).items() if d]
    def _has_incoming_direct_edge(self, o): return bool(self._direct_incoming(o))


def open_sets(session, store_id, ruleset):
    con = session.connection(); require_star_index(con.connection.cursor(), con.dialect.name == 'postgresql')
    w = SetIndex(SetReachability(session, store_id=store_id), ruleset.schema_info); w.idx.leaf = ruleset.schema_info.leaf_families
    if ruleset.compiled and ruleset.compiled.plans: SetProcessor(w, ruleset.compiled)
    return w
