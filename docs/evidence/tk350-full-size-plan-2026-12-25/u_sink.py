"""Measure rows updated in place: out(subject, chunk of 2**SUB object ids) and into(object), no shared sets.
Wraps scale-builder's Blocks (kept only for its forward assembly and its own counters)."""
import sqlite3, os
from collections import defaultdict
from pyroaring import BitMap
from sinks import Blocks
SUB = int(os.environ.get('SUB', '12'))

class InPlace(Blocks):
    def __init__(self, path=None):
        super().__init__(None)
        self.u = defaultdict(int); self.memo = {}; self.udb = None; self.ibuf = []; self.hist = defaultdict(int)
        if path:
            self.udb = sqlite3.connect(path, isolation_level=None)
            self.udb.executescript('pragma page_size=8192; pragma journal_mode=off; pragma synchronous=off; pragma cache_size=-65536; begin;'
                'create table c_out(subject integer, chunk integer, body blob, primary key(subject, chunk)) without rowid;'
                'create table c_in(object integer primary key, body blob, extra blob);')
    def _body(self, S):
        k = (id(S), len(S)); z = self.memo.get(k)
        if z is None:
            if len(self.memo) > 400000: self.memo.clear()
            T = S
            if len(S) > 64: T = S.copy(); T.run_optimize()
            z = self.memo[k] = T.serialize()
        return z
    def _in(self, o, S, extra):
        z = self._body(S); u = self.u
        u['in_rows'] += 1; u['in_bytes'] += len(z); u['in_extra_bytes'] += len(extra); u['in_pairs'] += len(S)
        self.hist[min(len(z) + len(extra), 1 << 14).bit_length()] += 1
        if self.udb:
            self.ibuf.append((o, z, extra or None))
            if len(self.ibuf) >= 20000: self.udb.executemany('insert into c_in values(?,?,?)', self.ibuf); self.ibuf.clear()
    def edges(self, o, planes, d):
        super().edges(o, planes, d)
        S = planes[0] if len(planes) == 1 else BitMap.union(*planes)
        ex = b''
        if len(d) != len(S) or any(m != 1 for m in d.values()):       # a direct plane, and counts above 1
            D = BitMap(d.keys()); ex = D.serialize(); self.u['in_direct_planes'] += 1
            for m in d.values():
                if m != 1: ex += b'......'; self.u['direct_over_1'] += 1
        else: ex = b'\x01'
        if len(planes) > 1:
            for p in planes[1:]: ex += p.serialize()
            self.u['in_count_planes'] += 1
        self._in(o, S, ex)
    def derived(self, o, S):
        super().derived(o, S); self._in(o, S, b'')
    def _write_fwd(self, c, f):
        u = self.u; rows = []; base = c << 16; step = 1 << SUB; n16 = 1 << (16 - SUB)
        for s in f.small.keys() | f.maps.keys() | f.xor.keys():
            m = f.maps.get(s)
            r = BitMap() if not m else m[0].copy() if len(m) == 1 else BitMap.union(*m)
            x = f.xor.get(s)
            if x: r ^= BitMap(x)
            x = f.small.get(s)
            if x: r.update(x)
            n = len(r)
            if not n: continue
            self.st['fwd_pairs'] += n
            r2 = r.copy(); r2.run_optimize(); u['out16_rows'] += 1; u['out16_bytes'] += len(r2.serialize())
            prev = 0
            for k in range(1, n16 + 1):
                cnt = r.rank(base + k * step - 1)
                if cnt > prev:
                    sub = r[prev:cnt]; sub.run_optimize(); z = sub.serialize()
                    u['out_rows'] += 1; u['out_bytes'] += len(z); u['out_max'] = max(u['out_max'], len(z))
                    rows.append((s, (base >> SUB) + k - 1, z)); prev = cnt
                    if prev == n: break
        if self.udb: rows.sort(); self.udb.executemany('insert into c_out values(?,?,?)', rows)
    def _write_rev(self, k, b):
        f = self._f(k >> 4); m = f.maps
        for S, objs, _ in b.bases:
            r = BitMap(objs)
            for s in S: m[s].append(r)
    def _write_res(self, k, b): pass
    def finish(self, b):
        super().finish(b)
        if self.udb:
            self.udb.executemany('insert into c_in values(?,?,?)', self.ibuf); self.udb.execute('commit'); self.udb.close()
