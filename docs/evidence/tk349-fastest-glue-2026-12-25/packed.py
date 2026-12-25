"""A toy second form of the closure table behind the same seam, to show the glue does not know the form (plan sections 4 and 8).
Two tables, one row per (person, block of 4,096 object ids) and per (object, block of 65,536 person ids); the body is the pairs with their
counts, as text.  Nothing here is meant to be fast or small: that is the full-size plan's work.
``Twin`` writes both forms, answers the glue from the blocks, compares each answer with the rows' and, after every batch, every pair with its counts."""
import json
from array import array
from collections import Counter
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, delete, insert, select, bindparam as B
import seam
from seam import Rows, STAT, pieces, many, E, N
OBJ, SUB = 12, 16
meta = MetaData()
OUT = Table('fastglue_reach_out', meta, Column('store_id', String, primary_key=True), Column('a', Integer, primary_key=True, autoincrement=False), Column('blk', Integer, primary_key=True, autoincrement=False), Column('body', Text))
INN = Table('fastglue_reach_in', meta, Column('store_id', String, primary_key=True), Column('a', Integer, primary_key=True, autoincrement=False), Column('blk', Integer, primary_key=True, autoincrement=False), Column('body', Text))
class Packed:
    def __init__(self, con, st):
        self.con, self.st = con, st; self.rows = Rows(con, st)
        meta.create_all(con)                                # asked every call: a refused first write takes the tables away again
        if con.execute(select(OUT.c.a).where(OUT.c.store_id == st).limit(1)).first() is None: self.fill()
    def fill(self):                                     # first touch only: from the rows, streamed in key order
        for T, first, second, sh in ((OUT, E.subject_id, E.object_id, OBJ), (INN, E.object_id, E.subject_id, SUB)):
            cur, body, out = None, {}, []
            for r in self.con.execute(select(first, second, E.direct_edge_count, E.indirect_edge_count, E.derived).where(E.store_id == self.st).order_by(first, second)):
                k = r[0], r[1] >> sh
                if k != cur:
                    if body: out.append(dict(store_id=self.st, a=cur[0], blk=cur[1], body=json.dumps(body)))
                    cur, body = k, {}
                    if len(out) >= 5000: self.con.execute(insert(T), out); out = []
                body[r[1]] = [r[2], r[3], int(r[4])]
            if body: out.append(dict(store_id=self.st, a=cur[0], blk=cur[1], body=json.dumps(body)))
            if out: self.con.execute(insert(T), out)
    def blocks(self, T, keys, blks=None):
        for c in pieces(keys):
            q = select(T.c.a, T.c.blk, T.c.body).where(T.c.store_id == self.st, T.c.a.in_(c)); q = q if blks is None else q.where(T.c.blk.in_(sorted(blks))); STAT['ex'] += 1
            for a, k, b in self.con.execute(q).fetchall(): yield a, k, {int(x): v for x, v in json.loads(b).items()}
    def into(self, objs, direct=False): return [(s, o, d, n, bool(v)) for o, _, b in self.blocks(INN, objs) for s, (d, n, v) in b.items() if d or not direct]
    def out(self, subs): return [(s, o, d, n, bool(v)) for s, _, b in self.blocks(OUT, subs) for o, (d, n, v) in b.items()]
    def rect(self, subs, objs):
        subs, objs = list(subs), list(objs)
        if len(subs) <= len(objs): w = set(objs); return [(s, o, d, n, bool(v)) for s, _, b in self.blocks(OUT, subs, {o >> OBJ for o in objs}) for o, (d, n, v) in b.items() if o in w]
        w = set(subs); return [(s, o, d, n, bool(v)) for o, _, b in self.blocks(INN, objs, {s >> SUB for s in subs}) for s, (d, n, v) in b.items() if s in w]
    def reach(self, subs, types, preds):
        got = self.out(subs); objs = sorted({r[1] for r in got}); at = {}
        for c in pieces(objs):
            STAT['ex'] += 1
            for i, name, t, p in self.con.execute(select(N.id, N.name, N.type, N.predicate).where(N.store_id == self.st, N.id.in_(c), N.type.in_(types), N.predicate.in_(preds))): at[i] = name, t, p
        return [(s, o, *at[o]) for s, o, *_ in got if o in at]
    def sizes(self, objs, subs): return [(i, side, n) for side, ids in ((0, objs), (1, subs)) for i, n in Counter(r[1 - side] for r in (self.out(ids) if side else self.into(ids))).items()]
    def page(self, k, after, top): return sorted((r[1], r[3]) for r in self.out([k]) if r[1] > after)[:top]
    def who(self, k): got = sorted((r[0], r[3]) for r in self.into([k])); return array('q', [a for a, _ in got]), array('q', [n for _, n in got])
    def held(self, ks): at = Counter({k: 0 for k in ks}); at.update(Counter(r[0] for r in self.out(ks) for _ in range(r[2]))); return list(at.items())
    def write(self, new, changed, dead):
        for T, sh, flip in ((OUT, OBJ, False), (INN, SUB, True)):
            by = {}
            for s, o, *v in [*new, *changed]: a, b = (o, s) if flip else (s, o); by.setdefault((a, b >> sh), {})[b] = [v[0], v[1], int(v[2])]
            for s, o in dead: a, b = (o, s) if flip else (s, o); by.setdefault((a, b >> sh), {})[b] = None
            have = {(a, k): b for a, k, b in self.blocks(T, sorted({a for a, _ in by}), {k for _, k in by}) if (a, k) in by}; rows, off = [], {}
            for k, d in by.items():
                b = {**have.get(k, {}), **d}; b = {x: v for x, v in b.items() if v is not None}
                if k in have: off.setdefault(k[1], []).append(k[0])
                if b: rows.append(dict(store_id=self.st, a=k[0], blk=k[1], body=json.dumps(b)))
            for blk, as_ in off.items():
                for c in pieces(as_): STAT['ex'] += 1; self.con.execute(delete(T).where(T.c.store_id == self.st, T.c.blk == blk, T.c.a.in_(c)))
            if rows: STAT['ex'] += 1; self.con.execute(insert(T), rows)
    def drop(self, ids): pass
    def pairs(self, T, flip): return {((x, a) if flip else (a, x), tuple(v)) for a, b in self.con.execute(select(T.c.a, T.c.body).where(T.c.store_id == self.st)) for x, v in ((int(x), v) for x, v in json.loads(b).items())}
class Twin(Packed):
    def write(self, new, changed, dead):
        self.rows.write(new, changed, dead); Packed.write(self, new, changed, dead)
        want = {((s, o), (d, n, int(v))) for s, o, d, n, v in self.con.execute(select(E.subject_id, E.object_id, E.direct_edge_count, E.indirect_edge_count, E.derived).where(E.store_id == self.st))}
        assert self.pairs(OUT, False) == want == self.pairs(INN, True), 'the packed form holds other pairs than the rows'; STAT['twin_batches'] += 1; STAT['twin_pairs'] += len(want)
def asked(name):
    def f(self, *a, **k):
        x, y = getattr(Packed, name)(self, *a, **k), getattr(self.rows, name)(*a, **k); assert sorted(map(tuple, x)) == sorted(map(tuple, y)), name; STAT['twin_reads'] += 1; return x
    return f
for n in ('into', 'out', 'rect', 'reach', 'page', 'held'): setattr(Twin, n, asked(n))
def who(self, k): x, y = Packed.who(self, k), self.rows.who(k); assert sorted(zip(*x)) == sorted(zip(*y)), 'who'; STAT['twin_reads'] += 1; return x
Twin.who = who
