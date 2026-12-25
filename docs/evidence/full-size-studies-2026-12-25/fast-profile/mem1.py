"""One write kept in memory and sent once (private prototype on top of the step 3 one). Mem holds, for one transaction, the node and closure rows the write read or
changed; every read of the write path asks it first, every change goes into it, and flush() sends the net change as multi-row statements before the commit.
Whoever reads the tables another way (Session.execute / exec) makes it flush first, so nobody can see an old row."""
import json, os
from collections import Counter, namedtuple
from sqlalchemy import select as sel, insert, update, delete, tuple_, bindparam, event, func, exists, literal, union_all
from sqlmodel import Session
from zanzibar.graphindex import core, processor as P, models as M, wildcard as WC, outbox as OB
from zanzibar.schema import AdmissionRejected
RI, DP, WI = core.ReachabilityIndex, P.DeltaProcessor, WC.WildcardIndex
tN, tE, tO, tR, tRR, tI = (m.__table__ for m in (M.Node, M.Edge, M.DeltaOutbox, M.Residue, M.ResidueRef, M.IndexEntity)); N, E, O, R, RR, I = (t.c for t in (tN, tE, tO, tR, tRR, tI))
SIZE = 900; FAKE = 1 << 40; STAT = Counter()
def pieces(xs, n=SIZE): xs = list(xs); return [xs[i:i + n] for i in range(0, len(xs), n)]
B = bindparam; many = lambda n: B(n, expanding=True)
NC = (N.id, N.predicate, N.type, N.name, N.wildcard, N.implicit, N.reference_count); EC = (E.subject_id, E.object_id, E.id, E.direct_edge_count, E.indirect_edge_count, E.derived)
Q_ID = sel(*NC).where(N.store_id == B('st'), N.id.in_(many('x'))); Q_KEY = sel(*NC).where(N.store_id == B('st'), tuple_(N.predicate, N.type, N.name, N.wildcard).in_(many('x')))
Q_IN = sel(*EC).where(E.store_id == B('st'), E.object_id.in_(many('x'))); Q_OUT = sel(*EC).where(E.store_id == B('st'), E.subject_id.in_(many('x')))
Q_PAIR = sel(*EC).where(E.store_id == B('st'), E.subject_id.in_(many('x')), E.object_id.in_(many('y'))); Q_DIR = Q_IN.where(E.direct_edge_count > 0)
Q_REACH = sel(N.id, N.name).join(tE, E.object_id == N.id).where(E.store_id == B('st'), E.subject_id == B('x'), E.indirect_edge_count > 0, N.type == B('t'), N.predicate == B('p'))
Q_REACHM = sel(E.subject_id, N.id, N.name).join(tE, E.object_id == N.id).where(E.store_id == B('st'), E.subject_id.in_(many('x')), E.indirect_edge_count > 0, N.type == B('t'), N.predicate == B('p'))
Q_RES = sel(R.object_node_id, R.id, R.stars, R.neg, R.upos).where(R.store_id == B('st'), R.object_node_id.in_(many('x')))
Q_REF = sel(RR.subject_node_id, RR.object_node_id).where(RR.store_id == B('st'), RR.subject_node_id.in_(many('x'))); Q_REFO = sel(RR.subject_node_id, RR.id).where(RR.store_id == B('st'), RR.object_node_id == B('x'))
Q_HELD = sel(N.id).where(N.id.in_(many('x')), exists().where(E.store_id == B('st'), E.object_id == N.id, E.direct_edge_count > 0))
Q_NAMED = sel(I.type, I.name).where(I.store_id == B('st'), tuple_(I.type, I.name).in_(many('x'))); Q_MAX = sel(I.type, func.max(I.ordinal)).where(I.store_id == B('st'), I.type.in_(many('x'))).group_by(I.type)
I_NODE = insert(tN).returning(N.id, sort_by_parameter_order=True)
U_REF = update(tN).where(N.id.in_(many('x'))).values(reference_count=N.reference_count + B('d')); U_IMP = update(tN).where(N.id.in_(many('x'))).values(implicit=B('v'))
U_EDGE = update(tE).where(E.id == B('i')).values(direct_edge_count=B('d'), indirect_edge_count=B('n'), derived=B('v')); D_EDGE = delete(tE).where(E.id.in_(many('x'))); D_NODE = delete(tN).where(N.id.in_(many('x')))
class Nd:
    __slots__ = 'id predicate type name wildcard implicit reference_count store_id imp0 ref0'.split()
    @property
    def key(self): return self.predicate, self.type, self.name, self.wildcard
Flip = namedtuple('Flip', 'id subject_node_id object_node_id action subject_type subject_name subject_predicate object_type object_name object_predicate')
Inc = namedtuple('Inc', 'subject_id direct_edge_count')
class Row:                                         # one closure row; id 0: not in the database, -1: there under an id we were not told
    __slots__ = 's o id d n v d0 n0 v0'.split()
    def __init__(self, s, o, i, d, n, v): self.s, self.o, self.id, self.d, self.n, self.v = s, o, i, d, n, v; self.d0, self.n0, self.v0 = d, n, v
class Mem:
    def __init__(self, idx):
        self.idx, self.s, self.st = idx, idx.session, idx.store_id; self.s.flush(); self.byid = {}; self.bykey = {}; self.by_o = {}; self.by_s = {}; self.full_o = set(); self.full_s = set(); self.dir_o = set(); self.dirty = {}
        self.flips = []; self.sent = 0; self.mark = None; self.gone = []; self.touched = {}; self.res = {}; self.named = set(); self.reached = {}
    def ex(self, q, p=None): STAT['ex'] += 1; return self.s.connection().execute(q, p)
    # ---- nodes
    def nd(self, r, new=False):
        x = self.byid.get(r[0])
        if x is not None: return x
        x = Nd(); x.id, x.predicate, x.type, x.name, x.wildcard, x.implicit, x.reference_count = r; x.store_id = self.st; x.imp0, x.ref0 = x.implicit, x.reference_count; self.byid[x.id] = x; self.bykey[r[1:5] if type(r) is tuple else tuple(r[1:5])] = x
        if new or (x.predicate == '...' and x.wildcard == ''): self.full_o.add(x.id)               # nothing can point at a bare entity
        if new: self.full_s.add(x.id); self.res[x.id] = None
        return x
    def ids(self, ids):
        miss = [i for i in dict.fromkeys(ids) if i not in self.byid]
        for c in pieces(miss):
            for r in self.ex(Q_ID, dict(st=self.st, x=c)): self.nd(r)
        for i in miss: self.byid.setdefault(i, None)
        return self.byid
    def keys(self, keys):
        miss = [k for k in dict.fromkeys(keys) if k not in self.bykey]
        for c in pieces(miss, SIZE // 4):
            for r in self.ex(Q_KEY, dict(st=self.st, x=c)): self.nd(r)
        for k in miss: self.bykey.setdefault(k, None)
        return self.bykey
    def create(self, keys, implicit=True):
        if self.gone: self.flush()
        ents = {(k[1], k[2]) for k in keys if k[3] == ''} - self.named
        if ents:
            have = {tuple(r) for c in pieces(sorted(ents), SIZE // 2) for r in self.ex(Q_NAMED, dict(st=self.st, x=c))}; new = sorted(ents - have); self.named |= ents
            if new:
                top = {t: m for t, m in self.ex(Q_MAX, dict(st=self.st, x=sorted({t for t, _ in new})))}; rows = []
                for t, n in new: top[t] = top.get(t, -1) + 1; rows.append(dict(store_id=self.st, type=t, name=n, ordinal=top[t]))
                self.ex(insert(tI), rows)
        got = self.ex(I_NODE, [dict(store_id=self.st, predicate=p, type=t, name=n, wildcard=w, implicit=implicit, reference_count=0) for p, t, n, w in keys]).fetchall()
        return [self.nd((i, *k, implicit, 0), new=True) for (i,), k in zip(got, keys)]
    def kill(self, x): self.byid[x.id] = None; self.bykey[x.key] = None; self.gone.append(x.id); self.touched.pop(x.id, None)
    # ---- closure rows
    def put(self, r):
        s, o, i, d, n, v = r; at = self.by_o.setdefault(o, {}); have = at.get(s)
        if have is None: have = at[s] = Row(s, o, i, d, n, bool(v)); self.by_s.setdefault(s, {})[o] = have
        return have
    def load_in(self, objs):
        for c in pieces([o for o in dict.fromkeys(objs) if o not in self.full_o]):
            for r in self.ex(Q_IN, dict(st=self.st, x=c)): self.put(r)
            self.full_o.update(c)
    def load_out(self, subs):
        for c in pieces([s for s in dict.fromkeys(subs) if s not in self.full_s]):
            for r in self.ex(Q_OUT, dict(st=self.st, x=c)): self.put(r)
            self.full_s.update(c)
    def load_direct(self, objs):
        for c in pieces([o for o in dict.fromkeys(objs) if o not in self.full_o and o not in self.dir_o]):
            for r in self.ex(Q_DIR, dict(st=self.st, x=c)): self.put(r)
            self.dir_o.update(c)
    def unknown(self, s, o): return s not in self.full_s and o not in self.full_o and s not in self.by_o.get(o, ())
    def load_pairs(self, objs, subs):
        subs = [s for s in dict.fromkeys(subs) if s not in self.full_s]; objs = [o for o in dict.fromkeys(objs) if o not in self.full_o and any(s not in self.by_o.get(o, ()) for s in subs)]
        if not objs or not subs: return
        for so in pieces(objs, SIZE // 2):
            for ss in pieces(subs, SIZE // 2):
                for r in self.ex(Q_PAIR, dict(st=self.st, x=ss, y=so)): self.put(r)
        for o in objs:
            at = self.by_o.setdefault(o, {})
            for s in subs: at.setdefault(s, None)
    def row(self, s, o):
        r = self.by_o.get(o, {}).get(s); return r if r is not None and r.n > 0 else None
    def into(self, o): self.load_in([o]); return [(s, r.n) for s, r in self.by_o.get(o, {}).items() if r is not None and r.n > 0]
    def outof(self, s): self.load_out([s]); return [(o, r.n) for o, r in self.by_s.get(s, {}).items() if r.n > 0]
    def add(self, s, o, dd, dn, derived=False):
        at = self.by_o.setdefault(o, {}); r = at.get(s)
        if r is None: r = at[s] = Row(s, o, 0, 0, 0, False); self.by_s.setdefault(s, {})[o] = r
        was = r.n; r.d += dd; r.n += dn
        if not r.n >= r.d >= 0: raise core.InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
        if r.d == 0: r.v = False
        elif derived and dd > 0: r.v = True
        self.dirty[s, o] = r
        if (was > 0) != (r.n > 0): self.flip(s, o, 'ADDED' if r.n > 0 else 'REMOVED')
    def flip(self, s, o, action):
        a, b = self.byid[s], self.byid[o]; self.flips.append(Flip(FAKE + len(self.flips), s, o, action, a.type, a.name, a.predicate, b.type, b.name, b.predicate))
    def region(self, s, o, sign):
        A, D = self.into(s), self.outof(o); return [(a, b, x * y) for a, x in A for b, y in D] + [(s, b, y) for b, y in D] + [(a, o, x) for a, x in A], A, D
    def ready(self, pairs):
        """Everything the writes of ``pairs`` will read, in as few statements as it takes."""
        self.load_in([s for s, _ in pairs]); self.load_out([o for _, o in pairs]); by = {}; who = set()
        for s, o in pairs:
            subs = frozenset([s, *(a for a, _ in self.into(s))]); objs = [o, *(b for b, _ in self.outof(o))]; by.setdefault(subs, set()).update(objs); who |= subs; who.update(objs)
        again = {}
        for subs, objs in by.items(): again.setdefault(frozenset(objs), set()).update(subs)
        for objs, subs in again.items(): self.load_pairs(objs, subs)
        self.ids(who)
    def edges(self, pairs, sign, derived):
        idx = self.idx; self.ready(pairs); cap = idx.max_closure_fanout
        for s, o in pairs:
            if s == o: raise AdmissionRejected(f'subject_id={s} equals object_id={o}: self-referential edge would create a cycle')
            if sign > 0:
                self.load_pairs([s], [o])
                if self.row(o, s): raise AdmissionRejected(f'{s} is reachable from {o}, adding this edge would create a cycle')
            else:
                r = self.row(s, o)
                if r is None or r.d == 0: raise AdmissionRejected(f'{s} has no direct edge to {o}, cannot remove nonexistent edge')
                self.add(s, o, -1, -1)
            region, A, D = self.region(s, o, sign)
            if sign > 0 and cap and not idx._fanout_cap_suspended.on:
                fan = len(A) * len(D) + len(A) + len(D)
                if fan > cap: idx._raise_closure_fanout(fan, len(A), len(D))
            if any(self.unknown(a, b) for a, b, _ in region): self.load_pairs([o, *(b for b, _ in D)], [s, *(a for a, _ in A)])
            if any(i not in self.byid for x in region for i in x[:2]): self.ids(i for x in region for i in x[:2])
            if sign > 0:
                for a, b, n in [*region, (s, o, 1)]:
                    r = self.row(a, b)
                    if (r.n if r else 0) + n > core.MAX_PATH_COUNT: raise core.PathCountExceeded('path count bound exceeded')
            for a, b, n in region: self.add(a, b, 0, sign * n)
            if sign > 0: self.add(s, o, 1, 1, derived)
            for i in (s, o):
                x = self.byid[i]; x.reference_count += sign; self.touched[i] = x
                if x.reference_count < 0: raise core.InvariantViolation('reference_count would go negative')
                if x.reference_count == 0 and x.implicit and sign < 0: self.kill(x)
    # ---- residues
    def residues(self, ids):
        miss = [i for i in dict.fromkeys(ids) if i not in self.res]
        for c in pieces(miss):
            for o, i, a, b, c2 in self.ex(Q_RES, dict(st=self.st, x=c)): self.res[o] = i, frozenset(tuple(x) for x in json.loads(a)), frozenset(json.loads(b)), frozenset(json.loads(c2))
        for i in miss: self.res.setdefault(i, None)
        return self.res
    # ---- out
    def flush(self):
        rows, self.dirty = self.dirty, {}; new, chg, dead = [], [], []; STAT['flush'] += 1
        lost = [r for r in rows.values() if r.id == -1 and (r.n == 0 or (r.d, r.n, r.v) != (r.d0, r.n0, r.v0))]
        for o in {r.o for r in lost}:
            at = {s: i for s, _, i, *_ in self.ex(Q_PAIR, dict(st=self.st, x=[r.s for r in lost if r.o == o], y=[o]))}
            for r in lost:
                if r.o == o: r.id = at[r.s]
        for r in rows.values():
            if r.id == 0:
                if r.n: new.append(r)
            elif r.n == 0: dead.append(r)
            elif (r.d, r.n, r.v) != (r.d0, r.n0, r.v0): chg.append(r)
        for c in pieces([r.id for r in dead]): self.ex(D_EDGE, dict(x=c))
        for r in dead: r.id = 0
        if chg: self.ex(U_EDGE, [dict(i=r.id, d=r.d, n=r.n, v=r.v) for r in chg])
        send(self, tE, ('store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count', 'derived'), [(self.st, r.s, r.o, r.d, r.n, r.v) for r in new])
        for r in new: r.id = -1
        for r in rows.values(): r.d0, r.n0, r.v0 = r.d, r.n, r.v
        send(self, tO, ('store_id', *Flip._fields[1:]), [(self.st, *f[1:]) for f in self.flips[self.sent:]]); self.sent = len(self.flips)
        by, imp = {}, {}
        for x in self.touched.values():
            if x.reference_count != x.ref0: by.setdefault(x.reference_count - x.ref0, []).append(x.id)
            if x.implicit != x.imp0: imp.setdefault(x.implicit, []).append(x.id)
            x.ref0, x.imp0 = x.reference_count, x.implicit
        self.touched = {}
        for d, ids in sorted(by.items()):
            for c in pieces(sorted(ids)): self.ex(U_REF, dict(d=d, x=c))
        for v, ids in imp.items():
            for c in pieces(sorted(ids)): self.ex(U_IMP, dict(v=v, x=c))
        for c in pieces(sorted(self.gone)): self.ex(D_NODE, dict(x=c))
        self.gone = []
PGT = {'store_id': 'text', 'derived': 'bool'}
def send(m, table, cols, rows):
    if not rows: return
    if RAW:
        con = m.s.connection(); q = f"INSERT INTO {table.name} ({', '.join(cols)}) "; STAT['ex'] += 1
        if con.dialect.name == 'postgresql':
            tt = lambda c: PGT.get(c) or ('int' if c.endswith('_id') or c.endswith('count') else 'text'); con.exec_driver_sql(q + 'SELECT * FROM unnest(' + ', '.join(f'%s::{tt(c)}[]' for c in cols) + ')', tuple(list(x) for x in zip(*rows)))
        else: con.exec_driver_sql(q + f"VALUES ({', '.join('?' * len(cols))})", rows)
    else: m.ex(insert(table), [dict(zip(cols, r)) for r in rows])
RAW = False
# ------------------------------------------------------------------------------------------------ the write path asks it
def mem(idx): return idx.__dict__.get('_mem')
def start(idx):
    m = mem(idx)
    if m is None:
        m = idx._mem = Mem(idx); s = idx.session; reg = s.info.setdefault('mems', [])
        if not s.info.get('mem_on'):
            s.info['mem_on'] = True; event.listen(s, 'before_commit', _commit, insert=True); event.listen(s, 'after_soft_rollback', _back); event.listen(s, 'do_orm_execute', _foreign); event.listen(s, 'after_commit', _drop)
        reg.append(idx)
    return m
def _each(s): return [i._mem for i in s.info.get('mems', []) if mem(i)]
def _commit(s):
    for m in _each(s): m.flush()
def _drop(s):
    for i in s.info.get('mems', []): i._mem = None
    s.info['mems'] = []
def _back(s, prev): _drop(s)
def _foreign(state):
    ms = _each(state.session)
    if not ms: return
    t = {getattr(x, 'name', '') for x in state.statement.get_final_froms()} if state.is_select else {getattr(getattr(state.statement, 'table', None), 'name', '')}
    if not any('zanzibar_' + k in str(t) or k in str(t) for k in ('edge', 'node', 'residue', 'outbox')): return
    STAT['foreign'] += 1
    if os.environ.get('MEMDBG'): print('FOREIGN', t)
    for m in ms: m.flush()
    if not state.is_select: _drop(state.session)
def over(cls, name):
    real = getattr(cls, name)
    def deco(f):
        def g(self, *a, **k):
            idx = self if cls is RI else self.idx; m = mem(idx)
            return real(self, *a, **k) if m is None else f(self, m, *a, **k)
        g.real = real; setattr(cls, name, g); return g
    return deco
def install(code, world=None):
    global RAW; RAW = 'r' in code
    import step3
    step3.CR = lambda idx, o, s: idx._closure_rows(o, s)
    def batch(proc, pairs, sign, how):
        proc.idx._lock_store(); mem(proc.idx).edges(pairs, sign, True)
    step3.batch = batch; step3.prefetch = prefetch; step3.gc_many = gc_many
    @over(DP, '_gc_public_node')
    def gc1(self, m, t, rel, n):
        if self.__dict__.get('_defer') is not None: self._defer.add((t, rel, n)); return
        x = m.keys([(rel, t, n, '')])[rel, t, n, '']
        if x is None: return
        if x.reference_count == 0 and self._residue_row(x.id) is None and not self._residue_references(x.id): m.kill(x); self.widx._sync_entity_middles(t, n)
        else: self._demote_released_node(x)
    step3.install('RpAGZN'); lock = RI._lock_store
    def _lock(self): lock(self); start(self)
    RI._lock_store = _lock
    @over(RI, '_closure_rows')
    def _closure_rows(self, m, object_ids, subject_ids):
        objs = sorted(object_ids)
        if subject_ids is None: m.load_in(objs); return [(o, s, r.d) for o in objs for s, r in m.by_o.get(o, {}).items() if r is not None and r.n > 0]
        subs = sorted(subject_ids); m.load_pairs(objs, subs); return [(o, s, r.d) for o in objs for at in (m.by_o.get(o),) if at for s in subs for r in (at.get(s),) if r is not None and r.n > 0]
    @over(RI, 'node')
    def node(self, m, predicate, entity_type, entity_name, *, create_if_missing, implicit=None, wildcard=''):
        k = ('...' if predicate is Ellipsis else predicate, entity_type, entity_name, wildcard); x = m.keys([k])[k]
        if x is None:
            if (entity_name == '*') != (wildcard != ''): raise ValueError('name * and wildcard go together')
            if not create_if_missing: raise KeyError(f'Node missing: {k}')
            return m.create([k], implicit is not False)[0]
        if implicit is False and x.implicit: x.implicit = False; m.touched[x.id] = x
        return x
    @over(RI, 'cached_concrete_node')
    def concrete(self, m, p, t, n): return m.keys([(p, t, n, '')])[p, t, n, '']
    @over(RI, '_db_node')
    def db(self, m, *k): return m.keys([k])[k]
    @over(RI, '_resolve_nodes')
    def resolve(self, m, keys): keys = list(keys); d = m.keys(keys); return {k: d[k] for k in keys if d[k] is not None}
    @over(RI, '_load_nodes')
    def load(self, m, ids): ids = [i for i in dict.fromkeys(ids) if i is not None]; d = m.ids(ids); return {i: d[i] for i in ids if d[i] is not None}
    over(RI, '_remember_nodes')(lambda self, m, n: None); over(RI, '_evict_node')(lambda self, m, n: None)
    over(RI, 'add_edge_by_id')(lambda self, m, s, o: m.edges([(s, o)], 1, self._writing_derived)); over(RI, 'remove_edge_by_id')(lambda self, m, s, o: m.edges([(s, o)], -1, False))
    over(RI, '_add_edge_locked')(lambda self, m, s, o: m.edges([(s, o)], 1, self._writing_derived)); over(RI, '_remove_edge_locked')(lambda self, m, s, o: m.edges([(s, o)], -1, False))
    @over(RI, 'direct_edge_exists_by_id')
    def direct(self, m, s, o): m.load_pairs([o], [s]); r = m.row(s, o); return r is not None and r.d > 0
    @over(RI, 'check_reachable_by_id')
    def reach(self, m, s, o): m.load_pairs([o], [s]); return m.row(s, o) is not None
    @over(RI, 'remove_node')
    def rm(self, m, *a): m.flush(); _drop(self.session); raise NotImplementedError('remove_node in the prototype')
    del RI.remove_node; setattr(RI, 'remove_node', rm_real(rm))
    over(WI, '_node_by_id')(lambda self, m, i: m.ids([i])[i])
    over(WI, '_entity_nodes')(lambda self, m, t, n: entity_nodes(m, t, n))
    @over(DP, '_direct_incoming')
    def incoming(self, m, o): m.load_direct([o]); return [Inc(s, r.d) for s, r in m.by_o.get(o, {}).items() if r is not None and r.d > 0]
    @over(DP, '_has_incoming_direct_edge')
    def held(self, m, o): return bool(holding(m, [o]))
    over(DP, '_residue_row')(lambda self, m, i: m.residues([i])[i])
    def refs(m, i): return [m.ids([o])[o] for _, o in sorted(self_refs(m, i))]
    def self_refs(m, i): r = [tuple(x) for x in m.ex(Q_REF, dict(st=m.st, x=[i]))]; m.ids(o for _, o in r); return r
    over(DP, '_keys_referencing')(lambda self, m, i: [(x.type, x.predicate, x.name) for x in refs(m, i) if x is not None])
    over(DP, '_any_residue_reference')(lambda self, m, i: bool(self_refs(m, i)))
    @over(DP, '_gc_subject_node')
    def gcs(self, m, i):
        x = m.ids([i])[i]
        if x is None or x.wildcard != '' or self._residue_row(i) is not None or self._residue_references(i): return
        if x.reference_count > 0: self._demote_released_node(x)
        self.widx._maybe_remove_bridges(x); y = m.byid.get(i)
        if y is not None and y.reference_count == 0: m.kill(y)
        self.widx._sync_entity_middles(x.type, x.name)
    @over(DP, '_demote_released_node')
    def demote(self, m, n):
        if n.implicit or self._residue_row(n.id) is not None or self._any_residue_reference(n.id): return
        if (n.type, n.predicate) in self.compiled.plans and self._has_incoming_direct_edge(n.id): return
        n.implicit = True; m.touched[n.id] = n
    @over(WI, '_residue_state')
    def rstate(self, m, rel, t, n):
        x = m.keys([(rel, t, n, '')])[rel, t, n, '']; r = m.residues([x.id])[x.id] if x else None
        return (frozenset(), set(), set()) if r is None else (r[1], set(r[2]), set(r[3]))
    @over(WI, '_residue_states')
    def rstates(self, m, keys):
        keys = list(keys); d = m.keys([(r, t, n, '') for t, r, n in keys]); at = {(t, r, n): d[r, t, n, ''] for t, r, n in keys}; m.residues(x.id for x in at.values() if x)
        return {k: NONE if x is None or m.res[x.id] is None else m.res[x.id][1:] for k, x in at.items()}
    @over(DP, '_store_residue')
    def store(self, m, t, rel, name, stars, neg, upos):
        x = self.idx.node(rel, t, name, create_if_missing=True, implicit=False); i = x.id; old = m.residues([i])[i]; empty = not stars and not neg and not upos
        if old is None and empty: return
        a, b, c = old[1:] if old else NONE; neg, upos = frozenset(neg), frozenset(upos)
        if self.compiled.dependents.get((t, rel)):
            names = None
            if stars == a:
                ch = (neg ^ b) | (upos ^ c); d = m.ids(ch)
                if all(d[j] is not None for j in ch): names = {(d[j].predicate, d[j].type, d[j].name) for j in ch}
            self._schedule(self._bumped, (t, rel, name), names)
        v = dict(stars=json.dumps(sorted(list(z) for z in stars)), neg=json.dumps(sorted(neg)), upos=json.dumps(sorted(upos)))
        if old is None: m.ex(insert(tR), dict(store_id=m.st, object_node_id=i, relation=rel, version=1, **v))
        elif empty: m.ex(delete(tR).where(R.store_id == m.st, R.object_node_id == i))
        else: m.ex(update(tR).where(R.store_id == m.st, R.object_node_id == i).values(version=R.version + 1, **v))
        m.res[i] = None if empty else (0, frozenset(stars), neg, upos); was, now = b | c, neg | upos
        for c2 in pieces(sorted(was - now)): m.ex(delete(tRR).where(RR.store_id == m.st, RR.object_node_id == i, RR.subject_node_id.in_(c2)))
        if now - was: m.ex(insert(tRR), [dict(store_id=m.st, subject_node_id=j, object_node_id=i) for j in sorted(now - was)])
    @over(DP, '_objects_reached')
    def reached(self, m, src, t, p):
        if src is None: return []
        key = src.id, t, p
        if key not in m.reached: m.reached[key] = {} if src.id in m.full_s else {i: n for i, n in m.ex(Q_REACH, dict(st=m.st, x=src.id, t=t, p=p))}
        out = dict(m.reached[key]); mine = m.by_s.get(src.id, {}); m.ids(mine)
        for o, r in mine.items():
            x = m.byid[o]
            if r.n == 0 or x is None: out.pop(o, None)
            elif (x.type, x.predicate) == (t, p): out[o] = x.name
        return list(out.values())
    def rows(session, store_id, after=0):
        for m in _each(session):
            if m.st == store_id:
                if after >= FAKE: return m.flips[after - FAKE + 1:]
                if m.mark and m.mark[0] == after: return m.flips[m.mark[1]:]
        return real_rows(session, store_id, after)
    real_rows, real_wm = OB.outbox_rows, OB.outbox_watermark
    def wm(session, store_id):
        w = real_wm(session, store_id)
        for m in _each(session):
            if m.st == store_id: m.mark = w, len(m.flips)
        session.info.setdefault('wm', {})[store_id] = w; return w
    OB.outbox_watermark = wm
    import zanzibar.store.apply as AP; AP.outbox_watermark = wm
    solve = DP._solve_scc
    def solved(self, sid, scheduled):
        adj, queue = {}, sorted(scheduled); names = self.__dict__.get('_scc_names', {}).get(sid); self._defer = set()
        while queue:
            k = queue.pop()
            if k not in adj: adj[k] = self._scc_dependents(k, sid); queue += adj[k]
        dep = self._scc_dependents; self._scc_dependents = lambda k, sid: adj[k]
        prefetch(self, sorted(adj), {k: names for k in adj})
        try: solve(self, sid, scheduled)
        finally: del self._scc_dependents; keys, self._defer = self._defer, None
        self._gc = sorted(keys); gc_many(self, lambda self, *k: DP._gc_public_node(self, *k))
    DP._solve_scc = solved
    fn = DP._run_cascade
    seen = set()
    def dig(f):                                    # every copy of outbox_rows the patched cascade can call
        if id(f) in seen or not hasattr(f, '__globals__'): return
        seen.add(id(f))
        if 'outbox_rows' in f.__globals__: f.__globals__['outbox_rows'] = rows
        for c in f.__closure__ or (): dig(c.cell_contents)
    dig(fn); P.outbox_rows = rows
    casc = DP.run_cascade
    def run(self, w):
        self.idx._lock_store(); m = mem(self.idx)
        if m.mark is None and not m.sent and self.session.info.get('wm', {}).get(m.st) == w: m.mark = w, 0       # read before the first write of this transaction
        return casc(self, w)
    DP.run_cascade = run
    from benchmarks import atlassian_scale_bench as BE
    if 'w' in code: BE.Writer.apply = whole
NONE = (frozenset(), frozenset(), frozenset())
def rm_real(rm): return rm
def entity_nodes(m, t, n):
    m.flush(); return [m.nd(r) for r in m.ex(sel(*NC).where(N.store_id == m.st, N.type == t, N.name == n, N.wildcard == '')).fetchall()]
def holding(m, objs):
    """Which of ``objs`` have an incoming direct edge."""
    out = {o for o in objs if any(r is not None and r.d > 0 for r in m.by_o.get(o, {}).values())}; ask = [o for o in objs if o not in out and o not in m.full_o and o not in m.dir_o]
    if ask:
        if any(r.n == 0 for r in m.dirty.values()): m.flush()
        for c in pieces(ask): out |= {r[0] for r in m.ex(Q_HELD, dict(st=m.st, x=c))}
    return out
def gc_many(self, one):
    keys, self._gc = self._gc, None; m = mem(self.idx)
    if self.__dict__.get('_defer') is not None: self._defer.update(keys); return
    if m is None or not keys: return
    d = m.keys([(r, t, n, '') for t, r, n in keys]); xs = [x for x in dict.fromkeys(d[r, t, n, ''] for t, r, n in keys) if x is not None]
    live = holding(m, [x.id for x in xs]); rest = [x for x in xs if x.id not in live]; m.residues(x.id for x in rest); rest = [x for x in rest if m.res[x.id] is None]
    ref = {r[0] for c in pieces([x.id for x in rest]) for r in m.ex(Q_REF, dict(st=m.st, x=c))} if rest else set()
    if ref: m.ids(ref)
    for x in rest:
        if x.id in ref: one(self, x.type, x.predicate, x.name); continue
        if x.reference_count == 0: m.kill(x); self.widx._sync_entity_middles(x.type, x.name)
        elif not x.implicit: x.implicit = True; m.touched[x.id] = x
def prefetch(self, ks, keys):
    """What the contexts of ``ks`` will read, for all of them together."""
    self.idx._lock_store(); m = mem(self.idx); tainted = self.compiled.tainted; stored = []
    for t, rel, n in ks:
        plan = self.compiled.plans[t, rel]
        for spec, node in zip(plan.leaves, plan.leaf_nodes):
            if spec.kind == 'derived-ttu': stored.append((node.tupleset_rel, t, n, ''))
            elif spec.kind == 'derived-userset': stored.append((node.predicate, t, n, ''))
    if stored:
        d = m.keys(stored); at = [d[k].id for k in stored if d[k] is not None]; m.load_direct(at); m.ids(s for o in at for s, r in m.by_o.get(o, {}).items() if r is not None and r.d > 0)
    names, mine, want, all_ = set(), set(), set(), set()
    for k in ks:
        t, rel, n = k; plan = self.compiled.plans[t, rel]; ops = {k}
        for spec, node in zip(plan.leaves, plan.leaf_nodes):
            if spec.kind == 'closure': ops.add((t, node.predicate, n))
            elif spec.kind == 'derived-computed': ops.add((t, node.relation, n))
            elif spec.kind == 'derived-userset': ops |= {(node.subject_type, node.subject_predicate, x) for x in self.stored_userset_subjects(t, n, node.predicate, node.subject_type, node.subject_predicate)}
            else: ops |= {(a, node.target_rel, b) for a, b in self._expand_tupleset_parents(*self._stored_tupleset_subjects(t, n, node.tupleset_rel, node.parent_types))}
        want |= ops
        if keys[k] is not None: names |= keys[k]; mine |= ops
        else: all_ |= ops
    d = m.keys([(r, t, n, '') for t, r, n in sorted(want)] + [(p, t, '*', 'any') for t, p in self.subject_shapes] + [(*s, '') for s in sorted(names)]); idof = lambda ks: [d[r, t, n, ''].id for t, r, n in ks if d[r, t, n, ''] is not None]
    m.residues(idof(k for k in want if k[:2] in tainted)); m.load_in(idof(all_))
    if names and len(names) <= 8: m.load_pairs(idof(mine), [d[k].id for k in [(p, t, '*', 'any') for t, p in self.subject_shapes] + [(*s, '') for s in names] if d[k] is not None])
def whole(self, ops):
    """Writer.apply with the nodes and rows of all its edges read, and its new nodes made, together."""
    from zanzibar.schema import Entity, RelationalTriple
    from zanzibar.graphindex.outbox import outbox_watermark
    widx, idx = self.be, self.be.idx; wm = outbox_watermark(self.sess, 'gidx'); todo = []
    for op, raw in ops:
        tr = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), Ellipsis if raw[0] == '...' else raw[0])
        todo += [(op, ('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)) for d in self.ruleset.apply(tr)]
    idx._lock_store(); m = mem(idx); K = lambda x: ((x[0], x[1], x[2], 'any' if x[2] == '*' else ''), (x[3], x[4], x[5], 'all' if x[5] == '*' else ''))
    d = m.keys(k for _, x in todo for k in K(x)); new = [k for k in dict.fromkeys(k for op, x in todo if op == 'add' for k in K(x)) if d[k] is None and k[3] == '']
    if new: m.create(new)
    m.ready([(d[a].id, d[b].id) for _, x in todo for a, b in (K(x),) if d[a] and d[b]])
    for op, x in todo: (widx.add_tuple if op == 'add' else widx.remove_tuple)(*x)
    if self.proc is not None: self.proc.run_cascade(wm)
    self.sess.commit()
