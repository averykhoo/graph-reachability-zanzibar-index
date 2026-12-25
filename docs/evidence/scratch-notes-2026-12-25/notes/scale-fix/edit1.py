p='benchmarks/closure_sets.py'; s=open(p).read()
def R(a,b,n=1):
    global s
    assert s.count(a)==n,(s.count(a),a); s=s.replace(a,b)
R("""    zanzibar_reach_family(store_id, type, predicate, chunk, body)   which ids of a 4,096 chunk are concrete nodes of one (type, relation)
""","""    zanzibar_reach_family(store_id, chunk, type, predicate, body)   which ids of a 4,096 chunk are concrete nodes of one (type, relation)
    zanzibar_reach_where(subject_id, type, predicate, block, chunks)    in which of the 60 chunks block*60 .. +59 the subject reaches a concrete
                                                    node of that relation, one bit each: a lookup of one relation reads those chunks and no others.
                                                    Not kept for the leaf relations of boolean rules, which no lookup answers.
""")
R("""neither; a row that would hold nothing is deleted. Everything runs""","""neither; a row that would hold nothing is deleted. A node id is never given to a second name, in any store of the database (``Ids``);
the reads that name ids in a later statement rest on that. Everything runs""")
R("""OUT, IN = 12, 16                                    # ids per row: 2**OUT objects, 2**IN subjects
OMASK, IMASK, OBYTES = (1 << OUT) - 1, (1 << IN) - 1, (1 << OUT) // 8
""","""def row_sizes(out=12, in_=16, block=60):
    \"\"\"Ids per row: 2**out objects, 2**in_ subjects; chunks per row of reach_where. Only tests make them smaller, so that small stores cross rows.\"\"\"
    global OUT, IN, WHERE, OMASK, IMASK, OBYTES
    OUT, IN, WHERE = out, in_, block; OMASK, IMASK, OBYTES = (1 << OUT) - 1, (1 << IN) - 1, (1 << OUT) // 8
row_sizes()
""")
R("""predicate varchar not null, chunk integer not null, '
                f'body {blob} not null, primary key(store_id, type, predicate, chunk)){tail}')""","""predicate varchar not null, chunk integer not null, '
                f'body {blob} not null, primary key(store_id, chunk, type, predicate)){tail}')
    cur.execute(f'create table zanzibar_reach_where(subject_id {i} not null, type varchar not null, predicate varchar not null, block integer not null, '
                f'chunks {i} not null, primary key(subject_id, type, predicate, block)){tail}')""")
R("'zanzibar_reach_family')\n","'zanzibar_reach_family', 'zanzibar_reach_where')\n")
R('''# ---- the builder's output ---''','''# ---- node ids ----------------------------------------------------------------------------------------------------------
class Ids:
    """Runs of node ids that nobody was ever given and nobody else can be given, in any store of the database, whatever became of the
    rows. They come from where ``zanzibar_node`` gets its own: the sequence on PostgreSQL, ``sqlite_sequence`` on SQLite. No lock is
    taken on PostgreSQL: other writers draw from the same sequence meanwhile, which only splits a run in two."""
    def __init__(self, cur, pg): self.cur, self.pg, self.drawn = cur, pg, 0
    def draw(self, n):
        """n new ids as ascending (first, last) runs, all above every id drawn before."""
        self.drawn += n; c = self.cur
        if not self.pg:                                             # the update takes the write lock before anything is read
            c.execute("update sqlite_sequence set seq=seq+? where name='zanzibar_node'", (n,))
            if not c.rowcount: c.execute("insert into sqlite_sequence(name,seq) values('zanzibar_node',?)", (n,))
            c.execute("select seq from sqlite_sequence where name='zanzibar_node'"); last = c.fetchone()[0]; return [(last - n + 1, last)]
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
        if not self.pg: self.cur.execute("update sqlite_sequence set seq=? where name='zanzibar_node'", (last,))


# ---- the builder's output ---''')
R("""    NUMBERS. The builder's own ids are ranges by relation. Names of small types keep them; every node of a large type gets the
    next free id when it is first written, so one object's nodes stand together, as single writes number them.\"\"\"
""","""    NUMBERS. The builder's own ids are ranges by relation. Names of small types keep them, moved up by ``off``; every node of a large
    type gets the next free id when it is first written, so one object's nodes stand together, as single writes number them.
    All ids come from ``Ids``. Should other writers keep splitting the run for the small types, those are numbered like the large.\"\"\"
""")
a=s.index("        self.st = defaultdict(int); self.b = None; self.chunks"); b=s.index("    def _need(self):")
s=s[:a]+'''        self.st = defaultdict(int); self.b = None; self.chunks = {}; self.bodies = {}; self.low = None; self.wall = 0; self.where = {}
        self.ids = Ids(w.cur, w.pg)
    def _bind(self, b):
        self.b = b; E = self.small_end = min(self.small_end, b.max_id); self.leaf = b.si.leaf_families
        n = max([b.WSPAN] + [x + b.cnt[b.types[f[0]]] for f, x in b.base.items() if x < E]) - 1        # builder ids 1..n are the small types'
        run = self.ids.one_run(n) if n else (1, 0)
        if run and b.max_id > 1 << 20 and n <= IMASK and run[0] >> IN != run[1] >> IN:     # keep the usual subjects in one row of reach_in
            self.ids.draw(IMASK + 1 - (run[1] + 1 & IMASK)); run = self.ids.one_run(n)
        if not run: E = self.small_end = 1; run = (1, 0); self.st['small_run_split'] = 1
        self.off = run[0] - 1; self.small_last = run[1]; self.lo = run[0]; self.runs = []; self.next = self.stop = None; self.first = None
        self.map = array('q', bytes(8 * max(0, b.max_id - E))) if b.max_id + self.off >= 1 << 31 else array('I', bytes(4 * max(0, b.max_id - E))); self.left = len(self.map)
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
                self.wall = (self.first >> OUT) + (self.small_last >= self.lo and self.small_last >> OUT == self.first >> OUT); self.floor = self.wall // WHERE    # below: small types, open to the end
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
'''+s[b:]
R("self.rc[self.fid(o)] += rc","self.rc[self.fid(o) - self.lo] += rc")
R("self.rc[self.fid(o)] += len(S)","self.rc[self.fid(o) - self.lo] += len(S)")
R("""            S = self._tr(S0); hit = (S0, S, _enc_set(S) if S.max() <= IMASK else None)""","""            S = self._tr(S0); c = S.max() >> IN; hit = (S0, S, _enc_set(_part(S, c)) if S.min() >> IN == c else None, c)""")
R("""b := enc_in(S, D, P, Q, body))); st""","""b := enc_in(S, *((D, P, Q) if not c else (D if D is True else _part(D, c), [_part(p, c) for p in P], [_part(q, c) for q in Q])), body))); st""")
R("(i, 0, b := enc_in","(i, c := hit[3], b := enc_in")
R("""                cut = lambda T: BitMap([x & IMASK for x in T if x >> IN == c])
""","""                cut = lambda T: _part(T, c)
""")
R("            if i >= self.first and i >> OUT < self.wall: raise","            if self.first is not None and i >= self.first and i >> OUT < self.wall: raise")
R("one=defaultdict(int), xor=defaultdict(int), der=0)\n","one=defaultdict(int), xor=defaultdict(int), der=0, fam=defaultdict(int))\n")
R("""        if d is None: c.der |= bit
        if n""","""        if d is None: c.der |= bit
        if o >= self.b.WSPAN: c.fam[bisect_right(self.b.fam_at, o) - 1] |= bit
        if n""")
a=s.index("    def object_done(self):"); b=s.index("    def _chunk(self, k, c):")
s=s[:a]+'''    def object_done(self):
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
'''+s[b:]
R("""        memo = {}; enc = {}
        for s in sorted""","""        memo = {}; enc = {}; W = self.where.setdefault(k // WHERE, defaultdict(lambda: defaultdict(int))); here = 1 << k % WHERE
        fam = [(f, m) for f, m in c.fam.items() if self.b.fam_keys[f] not in self.leaf]; same = {}
        for s in sorted""")
R("(m & c.der).bit_count())\n","(m & c.der).bit_count(), same.setdefault(t := tuple([f for f, g in fam if g & m]), t))\n")
R("self.rc[s] += e[2]\n","self.rc[s - self.lo] += e[2]\n            if e[3]: W[s][e[3]] |= here\n")
R("""for k in sorted(self.chunks): self._chunk(k, self.chunks[k])
        self.chunks""","""for k in sorted(self.chunks): self._chunk(k, self.chunks[k])
        self._where(); self.chunks""")
R("self.rc[i] + out_rc.get(x, 0)","self.rc[i - self.lo] + out_rc.get(x, 0)")
R("w.add('zanzibar_reach_family', 'store_id,type,predicate,chunk,body', (store, t, p, k, z))","w.add('zanzibar_reach_family', 'store_id,chunk,type,predicate,body', (store, k, t, p, z))")
R("w.flush(); st['max_id'] = self.next - 1\n","w.flush(); st['max_id'] = last = self.next - 1 if self.next else self.small_last; st['first_id'] = self.lo; st['ids_drawn'] = self.ids.drawn; self.ids.give_back(last)\n")
a=s.index("    if pg:\n        for t in ('zanzibar_node', 'zanzibar_residue'"); b=s.index("    return s, b\n",a)
s=s[:a]+s[b:]
R('''class InRow:''','''def _part(T, c):
    """The members of T in subject chunk c, counted from the start of the chunk."""
    if T and (T.max() >> IN != c or T.min() >> IN != c): T = T & BitMap(range(c << IN, c + 1 << IN)) if IN < 8 else T & _range(c << IN, c + 1 << IN)
    return T.shift(-(c << IN)) if c else T


def _range(a, b): r = BitMap(); r.add_range(a, b); return r


class InRow:''')
s=s.replace("T & BitMap(range(c << IN, c + 1 << IN)) if IN < 8 else T & _range(c << IN, c + 1 << IN)","T & _range(c << IN, c + 1 << IN)")
R("from array import array\n","from array import array\nfrom bisect import bisect_right\n")
# ---- apply
R("""        self._bits('zanzibar_reach_out', 'subject_id', add, cut)
        fa, fc""","""        fa, fc""")
R("""        if fa or fc:
            ks = sorted(fa.keys() | fc.keys()); old = {}
            for i in range(0, len(ks), 300):
                k = ks[i:i + 300]
                for t, p, c, b in self.q(f"select type,predicate,chunk,body from zanzibar_reach_family where store_id=? and (type,predicate,chunk) in ({'values ' if not self.pg else ''}{','.join(['(?,?,?)'] * len(k))})", [self.store, *(v for y in k for v in y)]): old[(t, p, c)] = b
            self._merge('zanzibar_reach_family', 'store_id,type,predicate,chunk,body', 'store_id,type,predicate,chunk', fa, fc, old, (self.store,))
        return flips
    def _bits(self, table, a, add, cut):
        if add or cut: self._merge(table, f'{a},chunk,body', f'{a},chunk', add, cut, self._pairs(table, a, add.keys() | cut.keys()), ())
""","""        # which relations the changed chunks hold, before this write: the family rows are needed to change them and to keep reach_where
        old = {}; ks = sorted({c for _, c in add.keys() | cut.keys()} | {k[0] for k in fa.keys() | fc.keys()})
        for i in range(0, len(ks), 800):
            for c, t, p, b in self.q(f"select chunk,type,predicate,body from zanzibar_reach_family where store_id=? and chunk in ({','.join('?' * len(ks[i:i + 800]))})", [self.store, *ks[i:i + 800]]): old[(c, t, p)] = b
        here = defaultdict(list)
        for k in old.keys() | fa.keys():
            if k[1:] not in self.leaf: here[k[0]].append((k[1:], (dec_out(old[k]) if k in old else 0) | fa.get(k, 0)))
        if add or cut: self._merge('zanzibar_reach_out', 'subject_id,chunk,body', 'subject_id,chunk', add, cut, self._pairs('zanzibar_reach_out', 'subject_id', add.keys() | cut.keys()), (), here)
        if fa or fc: self._merge('zanzibar_reach_family', 'store_id,chunk,type,predicate,body', 'store_id,chunk,type,predicate', fa, fc, old, (self.store,))
        return flips
    def _where(self, up, down):
        \"\"\"Set and clear bits of reach_where. Setting needs no read; the store lock orders both.\"\"\"
        t = 'zanzibar_reach_where'; key = 'subject_id=? and type=? and predicate=? and block=?'
        if up:
            self.st['statements'] += 1; q = f'insert into {t}(subject_id,type,predicate,block,chunks) values %s on conflict(subject_id,type,predicate,block) do update set chunks={t}.chunks|excluded.chunks'; L = [(*k, m) for k, m in up.items()]
            if self.pg:
                from psycopg2.extras import execute_values
                execute_values(self.cur, q, L, page_size=1000)
            else: self.cur.executemany(q % '(?,?,?,?,?)', L)
        for (s, tp, p, j), m in down.items():
            self.q2(f'update {t} set chunks=chunks-? where {key} and chunks&?=?', (m, s, tp, p, j, m, m))
            if self.cur.rowcount != 1: raise Corrupt(f'{t} {s},{tp}#{p},{j}: a bit to clear is not set')
            self.q2(f'delete from {t} where {key} and chunks=0', (s, tp, p, j))
        self.st['reach_where_rows'] += len(up) + len(down)
""")
R("F[(t, p, i >> OUT)] |= 1","F[(i >> OUT, t, p)] |= 1")
R("def _merge(self, table, cols, key, add, cut, old, pre):\n        rows, gone = [], []; memo = {}","def _merge(self, table, cols, key, add, cut, old, pre, here=None):\n        rows, gone = [], []; memo = {}; up, down = defaultdict(int), defaultdict(int)")
R("mk = (bytes(b) if b is not None else None, a, c); z = memo.get(mk)\n            if z is None:","mk = (bytes(b) if b is not None else None, a, c, k[1] if here is not None else 0); z = memo.get(mk)\n            if z is None:")
R("""                m = m & ~c | a; z = memo[mk] = enc_out(m) if m else b''
""","""                was, m = m, m & ~c | a; F = here.get(k[1], ()) if here is not None else ()
                z = memo[mk] = enc_out(m) if m else b'', [f for f, g in F if g & a and not g & was], [f for f, g in F if g & c and not g & m]
            z, fresh, over = z
            for L, D in ((fresh, up), (over, down)):
                for f in L: D[(k[0], *f, k[1] // WHERE)] |= 1 << k[1] % WHERE
""")
R("""        self._put(table, cols, key, rows, gone)
    def clear""","""        self._put(table, cols, key, rows, gone)
        if up or down: self._where(up, down)
    def clear""")
R("for t, a in (('out', 'subject_id'), ('in', 'object_id')):","for t, a in (('out', 'subject_id'), ('where', 'subject_id'), ('in', 'object_id')):")
R("def __init__(self, conn, store_id):\n        self.conn, self.store = conn, store_id;","def __init__(self, conn, store_id, leaf):\n        self.conn, self.store, self.leaf = conn, store_id, leaf;")
R('''"""Every statement on pairs. ``conn`` is''','''"""Every statement on pairs. ``leaf``: the schema's leaf relations. ``conn`` is''')
R('''"""Whole store, for tests: ({(s, o): (direct, paths)}, {(s, o)} of the other table, {(type, predicate): ids}); refuses empty rows."""
        a, b, f = {}, set(), defaultdict(set)
        for o, c, z in self.q('select object_id,chunk,body from zanzibar_reach_in'):''','''"""Whole store, for tests: ({(s, o): (direct, paths)}, {(s, o)} of the other table, {(type, predicate): ids}, {(s, type, predicate, chunk)}); refuses
        empty rows. Rows of other stores are left out by their node; ``strays`` counts rows that belong to no node at all."""
        a, b, f, w = {}, set(), defaultdict(set), set(); mine = '(select id from zanzibar_node where store_id=?)'; st = (self.store,)
        for o, c, z in self.q(f'select object_id,chunk,body from zanzibar_reach_in where object_id in {mine}', st):''')
R("from zanzibar_reach_out'):","from zanzibar_reach_out where subject_id in {mine}', st):")
R("for s, c, z in self.q('select subject_id","for s, c, z in self.q(f'select subject_id")
R("        return a, b, f\n","""        for s, t, p, j, m in self.q(f'select subject_id,type,predicate,block,chunks from zanzibar_reach_where where subject_id in {mine}', st):
            if not m: raise Corrupt(f'reach_where {s},{t}#{p},{j} is empty')
            w.update((s, t, p, j * WHERE + i) for i in bits_of(m))
        return a, b, f, w
    def strays(self): return sum(self.q(f'select count(*) from zanzibar_reach_{t} where {a} not in (select id from zanzibar_node)')[0][0] for t, a in (('out', 'subject_id'), ('where', 'subject_id'), ('in', 'object_id')))
""")
# reads
R("def reach(self): return Reach(self.session.connection(), self.store_id)","leaf = frozenset()\n    def reach(self): return Reach(self.session.connection(), self.store_id, self.leaf)")
R("""        q = (f'select o.chunk,o.body,f.body,{txt},{txt},{txt},{txt},0 from zanzibar_reach_out o join zanzibar_reach_family f on f.store_id=? and f.type=? and f.predicate=? and f.chunk=o.chunk where o.subject_id in ({me}) '
""","""        # reach_where names the chunks; each of them holds at least one answer, and its two rows are fetched by their full key
        bits = ','.join(f'({i})' for i in range(WHERE))
        q = (f'select c.chunk,(select o.body from zanzibar_reach_out o where o.subject_id=c.s and o.chunk=c.chunk),(select f.body from zanzibar_reach_family f where f.store_id=? and f.chunk=c.chunk and f.type=? and f.predicate=?),{txt},{txt},{txt},{txt},0 '
             f'from (select w.subject_id s,w.block*{WHERE}+i.column1 chunk from zanzibar_reach_where w cross join (values {bits}) i where w.subject_id in ({me}) and w.type=? and w.predicate=? and (w.chunks>>i.column1)&1=1) c '
""")
R("a = [st, o_type, relation, *my, st,","a = [st, o_type, relation, *my, o_type, relation, st,")
R("""            if fam is not None:
                g = dec_out""","""            if fam is not None or name is None and body is None:
                if fam is None or body is None: raise Corrupt(f'reach_where names chunk {k}, which is not there')
                g = dec_out""")
R("""        names = set()
        for _, n, t, p, w in node_rows(r, ids):""","""        names = set()
        if len(ids) > 900: ids = _of_family(r, ids, s_type, s_pred)
        for _, n, t, p, w in node_rows(r, ids):""")
R("def node_rows(r, ids):",'''def _of_family(r, ids, t, p):
    """Those of ``ids`` that are nodes of one relation, its stars included, before anything is named. A later statement may say so:
    an id keeps its relation for as long as it lives, and never gets another."""
    S = BitMap(ids); T = BitMap(); ks = sorted({x >> OUT for x in S})
    for i in range(0, len(ks), 800):
        for c, b in r.q(f"select chunk,body from zanzibar_reach_family where store_id=? and type=? and predicate=? and chunk in ({','.join('?' * len(ks[i:i + 800]))})", [r.store, t, p, *ks[i:i + 800]]): T.update([c << OUT | x for x in bits_of(dec_out(b))])
    T.update([i for i, in r.q("select id from zanzibar_node where store_id=? and type=? and predicate=? and name='*'", (r.store, t, p))])
    return list(S & T)


def node_rows(r, ids):''')
R("    w = SetIndex(SetReachability(session, store_id=store_id), ruleset.schema_info)\n","    w = SetIndex(SetReachability(session, store_id=store_id), ruleset.schema_info); w.idx.leaf = ruleset.schema_info.leaf_families\n")
open(p,'w').write(s)
