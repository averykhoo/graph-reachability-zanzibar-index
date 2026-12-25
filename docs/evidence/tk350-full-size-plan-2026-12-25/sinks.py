from pyroaring import BitMap
import json
class Collect:
    """Everything as plain dicts keyed like the shipped tables, for exact comparison."""
    def __init__(self): self.e={}; self.r={}; self.rcin={}; self.dout={}
    def node_in(self, o, rc): self.rcin[o]=self.rcin.get(o,0)+rc
    def edges(self, o, planes, d):
        for i,p in enumerate(planes):
            for s in p:
                k=(s,o); x=self.e.get(k)
                self.e[k]=(d.get(s,0),(x[1] if x else 0)+(1<<i),False)
    def derived(self, o, S):
        for s in S:
            assert (s,o) not in self.e
            self.e[(s,o)]=(1,1,True); self.dout[s]=self.dout.get(s,0)+1
        self.rcin[o]=self.rcin.get(o,0)+len(S)
    def residue(self, o, rel, w, neg, upos): self.r[o]=(tuple(w),tuple(neg),tuple(upos),1)
    def finish(self, b):
        K={}
        def k(i):
            x=K.get(i)
            if x is None: x=K[i]=b.key_of(i)
            return x
        self.nodes={k(i):(i not in b.explicit, self.rcin.get(i,0)+b.out_rc.get(i,0)+self.dout.get(i,0)) for i in b.exists}
        self.edges_={(k(s),k(o)):v for (s,o),v in self.e.items()}
        self.res={k(o):(frozenset((k(x)[1],k(x)[0]) for x in w),frozenset(map(k,n)),frozenset(map(k,u)),v) for o,(w,n,u,v) in self.r.items()}

import sqlite3, struct, zlib
from array import array
from collections import defaultdict
SMALL = 8            # audiences up to this size are written out per object
LOOK = 6             # how many recent audiences a new one is compared with

class _Rev:
    """4,096 consecutive object ids: distinct audiences once, objects point at them, small differences beside."""
    __slots__ = ('bases', 'byid', 'small', 'big', 'xor', 'extra', 'direct', 'n')
    def __init__(self):
        self.bases = []; self.byid = {}; self.small = []; self.big = []; self.xor = {}; self.extra = []; self.direct = array('I'); self.n = 0

class _Fwd:
    __slots__ = ('small', 'maps', 'xor')
    def __init__(self): self.small = defaultdict(list); self.maps = defaultdict(list); self.xor = defaultdict(list)

class Blocks:
    """Both directions as compressed blocks: forward one bitmap per (subject, 65,536 object ids), reverse per 4,096 objects
    with audiences, direct counts and path counts above 1. Residues per 4,096 objects. Finished blocks leave memory at once."""
    def __init__(self, path=None, level=1):
        self.path = path; self.level = level
        self.db = None
        if path:
            self.db = sqlite3.connect(path, isolation_level=None)
            self.db.executescript('pragma page_size=8192; pragma journal_mode=off; pragma synchronous=off; pragma cache_size=-65536; begin;'
                'create table fwd(subject integer, chunk integer, objs blob, primary key(subject, chunk)) without rowid;'
                'create table rev(block integer primary key, body blob);'
                'create table res(block integer primary key, body blob);'
                'create table entity(type integer, ordinal integer, name text, primary key(type, ordinal)) without rowid;')
        self.rev = {}; self.fwd = {}; self.res = {}
        self.st = defaultdict(int); self.dout = defaultdict(int); self.last = {}
        self.fbuf = []
    # -- intake
    def node_in(self, o, rc): self.st['direct_mult'] += rc
    def _set(self, o, S):
        b = self.rev.get(o >> 12)
        if b is None:
            b = self.rev[o >> 12] = _Rev()
        n = len(S); b.n += n; self.st['pairs'] += n; self.st['object_nodes'] += 1
        if n <= SMALL:
            f = self._f(o >> 16)
            t = tuple(S); b.small.append((o, t))
            for s in t: f.small[s].append(o)
            return b
        k = b.byid.get(id(S))
        if k is None:
            for j in range(len(b.bases) - 1, max(-1, len(b.bases) - 1 - LOOK), -1):
                B = b.bases[j][0]
                m = S.symmetric_difference_cardinality(B)
                if m <= 16 and m * 8 <= n:
                    if m:
                        x = S ^ B; b.xor[o] = x
                        f = self._f(o >> 16)
                        for s in x: f.xor[s].append(o)
                    else: b.byid[id(S)] = j; b.bases[j][2].append(S)
                    k = j; break
            else:
                k = len(b.bases); b.byid[id(S)] = k; b.bases.append((S, [], [])); self.st['audiences'] += 1
        b.bases[k][1].append(o)
        return b
    def edges(self, o, planes, d):
        if len(planes) == 1: b = self._set(o, planes[0])
        else:
            hi = BitMap.union(*planes[1:])
            b = self._set(o, planes[0] if not hi else planes[0] | hi)
            if hi: b.extra.append((o, [planes[0] & hi] + list(planes[1:]))); self.st['pairs_count_over_1'] += len(hi)
        dd = b.direct; lo = o & 4095
        for s, m in d.items():
            if m == 1: dd.extend((lo, s))
            else: dd.extend((lo | m << 12, s))
        self.st['direct_pairs'] += len(d)
    def derived(self, o, S):
        self._set(o, S); self.st['derived_pairs'] += len(S)
        if o >= self.small_end: self.dset.add(o >> 16)
        else:
            for s in S: self.dout[s] += 1
    dset = None
    def residue(self, o, rel, w, neg, upos):
        b = self.res.get(o >> 12)
        if b is None: b = self.res[o >> 12] = ({}, [])
        k = (tuple(w), tuple(neg), tuple(upos)); i = b[0].setdefault(k, len(b[0])); b[1].append((o & 4095, i))
        self.st['residues'] += 1; self.st['residue_refs'] += len(k[1]) + len(k[2])
    def _f(self, c):
        f = self.fwd.get(c)
        if f is None: f = self.fwd[c] = _Fwd()
        return f
    # -- output
    def _write_rev(self, k, b):
        out = [struct.pack('<IIII', len(b.bases), len(b.small), len(b.xor), len(b.extra))]
        f = self._f(k >> 4)
        for S, objs, _ in b.bases:
            r = BitMap(objs)
            if len(S) > 64: S = S.copy(); S.run_optimize()
            x = S.serialize(); y = r.serialize(); out.append(struct.pack('<II', len(x), len(y))); out += (x, y)
            m = f.maps
            for s in S: m[s].append(r)
        out.append(array('H', [o & 4095 for o, t in b.small]).tobytes()); out.append(bytes([len(t) for o, t in b.small])); out.append(array('I', [s for o, t in b.small for s in t]).tobytes())
        for o, x in b.xor.items(): out.append(struct.pack('<HH', o & 4095, len(x)) + array('I', x).tobytes())
        for o, pl in b.extra:
            out.append(struct.pack('<HH', o & 4095, len(pl)))
            for p in pl: q = p.serialize(); out.append(struct.pack('<I', len(q)) + q)
        out.append(b.direct[0::2].tobytes()); out.append(b.direct[1::2].tobytes())
        z = zlib.compress(b''.join(out), self.level)
        self.st['rev_blocks'] += 1; self.st['rev_bytes'] += len(z) + 8; self.st['rev_max'] = max(self.st['rev_max'], len(z))
        if self.db: self.db.execute('insert into rev values(?,?)', (k, z))
    def _write_fwd(self, c, f):
        der = c in self.dset; rows = []
        for s in f.small.keys() | f.maps.keys() | f.xor.keys():
            m = f.maps.get(s)
            r = BitMap() if not m else m[0].copy() if len(m) == 1 else BitMap.union(*m)
            x = f.xor.get(s)
            if x: r ^= BitMap(x)
            x = f.small.get(s)
            if x: r.update(x)
            n = len(r)
            if not n: continue
            if der: self.dout[s] += n
            r.run_optimize(); z = r.serialize(); self.st['fwd_pairs'] += n; self.st['fwd_rows'] += 1; self.st['fwd_bytes'] += len(z) + 12
            rows.append((s, c, z))
        if self.db: rows.sort(); self.db.executemany('insert into fwd values(?,?,?)', rows)
    def _write_res(self, k, b):
        z = zlib.compress(json.dumps([list(b[0]), b[1]]).encode(), self.level)
        self.st['res_blocks'] += 1; self.st['res_distinct'] += len(b[0]); self.st['res_bytes'] += len(z) + 8
        if self.db: self.db.execute('insert into res values(?,?)', (k, z))
    def sweep(self, b, t):
        """Write what is finished in the families of type t (called when its ordinal passed a block edge)."""
        o = b.built[t] - b.slack
        for base in b.bigfams.get(t, ()):
            e = base + o
            for d, sh, w in ((self.rev, 12, self._write_rev), (self.res, 12, self._write_res), (self.fwd, 16, self._write_fwd)):
                k = (e >> sh) - 1
                while k >= base >> sh and k in d or (k >= base >> sh and k > (e >> sh) - 18):
                    if k in d: w(k, d.pop(k))
                    k -= 1
    def finish(self, b):
        for k in sorted(self.rev): self._write_rev(k, self.rev[k])
        self.rev.clear()
        for k in sorted(self.fwd): self._write_fwd(k, self.fwd[k])
        self.fwd.clear()
        for k in sorted(self.res): self._write_res(k, self.res[k])
        self.res.clear()
        assert self.st['fwd_pairs'] == self.st['pairs'], (self.st['fwd_pairs'], self.st['pairs'])
        self.st['nodes'] = len(b.exists); self.st['explicit'] = len(b.explicit)
        if self.db:
            self.db.executemany('insert into entity values(?,?,?)', ((b.etype[e], b.ordinal[e], b.names[e]) for e in range(len(b.names))))
            self.db.execute('commit'); self.db.close()
