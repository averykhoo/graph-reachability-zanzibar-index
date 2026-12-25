"""Private prototype (TK-349, plan docs/tk349-fastest-glue-plan-2026-12-25.md sections 2 and 3): the storage seam.

Two layers.  ``Overlay`` is one write call kept in memory: the rows it read (with a record of which sides are known whole), the
rows it changed, the flips, the nodes and the residues.  Under it a small backend that owns every statement on closure pairs:
``Rows`` is today's edge table; ``packed.py`` has a toy second form.  The glue asks the overlay only.

The unit is a BLOCK, a set of subjects times a set of objects, with a sign: a change goes in as blocks (``people``, ``bump``) and the pairs that flipped
come out as blocks (``Block``); a pair exists by itself only as the row the storage keeps.

The three rules of the plan's section 2.  (a) No other statement touches these tables while a call is open: ``GUARD`` makes the
engine refuse one (it sees Core and raw text too).  (b) The overlay lives for one call (``call``) and is sent before the call
returns.  (c) Its own reads answer from pending rows first.  Patched onto c1128f0's classes; without an open call every method is
the shipped one, so audits run shipped code."""
import json, os
from array import array
from collections import Counter, namedtuple
from contextlib import contextmanager
from sqlalchemy import select as sel, insert, update, delete, tuple_, bindparam as B, event, func, and_, literal_column
from zanzibar.graphindex import core, processor as P, models as M, wildcard as WC, outbox as OB
from zanzibar.schema import AdmissionRejected
RI, DP, WI = core.ReachabilityIndex, P.DeltaProcessor, WC.WildcardIndex
tN, tE, tO, tR, tRR, tI = (m.__table__ for m in (M.Node, M.Edge, M.DeltaOutbox, M.Residue, M.ResidueRef, M.IndexEntity))
N, E, R, RR, I = (t.c for t in (tN, tE, tR, tRR, tI))
SIZE, FAKE, STAT = 900, 1 << 40, Counter()
BOUND = int(os.environ.get('SEAM_BOUND', 50_000))      # pairs one piece of work may read or change; more is cut into pieces, sent and forgotten between them (``bound``)
GUARD = bool(os.environ.get('SEAM_GUARD'))
SAB = set(filter(None, os.environ.get('SEAM_SAB', '').split(',')))          # deliberate breaks: witness.py, fuzz.py
FEW = 8                                                # up to so many named people are answered leaf by leaf, more as sets
def pieces(xs, n=SIZE): xs = list(xs); return [xs[i:i + n] for i in range(0, len(xs), n)]
many = lambda n: B(n, expanding=True)
class SeamBypassed(AssertionError): pass

RAW = bool(os.environ.get('SEAM_RAW'))                 # driver text, measured apart: the two bulk inserts (one array a column on PostgreSQL, one tuple a row on SQLite), and on PostgreSQL ``out`` and SET LOCAL jit = off
def bulk(con, table, cols, rows):
    STAT['ex'] += 1
    if not RAW: con.execute(insert(table), [dict(zip(cols, r)) for r in rows]); return
    q = f"INSERT INTO {table.name} ({', '.join(cols)}) "
    if con.dialect.name == 'postgresql':
        kind = lambda c: {'INTEGER': 'int', 'BIGINT': 'bigint', 'BOOLEAN': 'bool'}.get(str(table.c[c].type), 'text'); con.exec_driver_sql(q + 'SELECT * FROM unnest(' + ', '.join(f'%s::{kind(c)}[]' for c in cols) + ')', tuple(map(list, zip(*rows))))
    else: con.exec_driver_sql(q + f"VALUES ({', '.join('?' * len(cols))})", rows)
PAIR = ('store_id', 'subject_id', 'object_id', 'direct_edge_count', 'indirect_edge_count', 'derived')
# ------------------------------------------------------------------------------------------------ the storage, first form
class Rows:
    """Closure pairs as rows of ``zanzibar_edge``.  A row read is ``(subject, object, direct, paths, derived)``."""
    COLS = (E.subject_id, E.object_id, E.direct_edge_count, E.indirect_edge_count, E.derived)
    IN = sel(*COLS).where(E.store_id == B('st'), E.object_id.in_(many('x'))); OUT = sel(*COLS).where(E.store_id == B('st'), E.subject_id.in_(many('x')))
    DIR = IN.where(E.direct_edge_count > 0); RECT = sel(*COLS).where(E.store_id == B('st'), E.subject_id.in_(many('x')), E.object_id.in_(many('y')))
    REACH = sel(E.subject_id, N.id, N.name, N.type, N.predicate).join(tE, E.object_id == N.id).where(E.store_id == B('st'), E.subject_id.in_(many('x')), N.type.in_(many('t')), N.predicate.in_(many('p')))
    KEY = and_(E.store_id == B('st'), E.subject_id == B('s'), E.object_id == B('o'))
    UPD = update(tE).where(KEY).values(direct_edge_count=B('d'), indirect_edge_count=B('n'), derived=B('v'))
    DEL = delete(tE).where(KEY)
    def __init__(self, con, st): self.con, self.st = con, st
    def ex(self, q, **p): STAT['ex'] += 1; return self.con.execute(q, dict(st=self.st, **p))
    def into(self, objs, direct=False): return [r for c in pieces(objs) for r in self.ex(self.DIR if direct else self.IN, x=c).fetchall()]
    COUNT = lambda far, a: sel(N.id, far, sel(func.count()).select_from(tE).where(E.store_id == B('st'), a == N.id).correlate(tN).scalar_subquery()).where(N.id.in_(many(f'x{far}')))
    SIZES = COUNT(literal_column('0'), E.object_id).union_all(COUNT(literal_column('1'), E.subject_id))
    def sizes(self, objs, subs):
        """``[(id, side, pairs)]``: how many pairs point at each of ``objs`` (side 0) and leave each of ``subs`` (side 1), counted on the index and not read."""
        a, b = pieces(objs), pieces(subs); return [r for i in range(max(len(a), len(b))) for r in self.ex(self.SIZES, x0=a[i] if i < len(a) else [], x1=b[i] if i < len(b) else []).fetchall()]
    PAGE = sel(E.object_id, E.indirect_edge_count).where(E.store_id == B('st'), E.subject_id == B('k'), E.object_id > B('after')).order_by(E.object_id).limit(B('top'))
    def page(self, k, after, top): return self.ex(self.PAGE, k=k, after=after, top=top).fetchall()        # one stretch of what ``k`` leads to, by id: the unique index (store, subject, object) in its own order
    WHO = sel(E.subject_id, E.indirect_edge_count).where(E.store_id == B('st'), E.object_id == B('k'))
    def who(self, k):
        """Everybody who reaches ``k``: ``(ids, path counts)``, 16 bytes a person.  NOT paged by id: no index has (store, object, subject) in order, and ORDER BY
        subject LIMIT made both databases walk the pairs of the whole store (plan section 12).  Without an order it is one probe of (store, object), as ``into`` is; streamed, and closed before anything is written."""
        a, n = array('q'), array('q')
        if 'idpage' in SAB:
            q = sel(E.subject_id, E.indirect_edge_count).where(E.store_id == B('st'), E.object_id == B('k'), E.subject_id > B('after')).order_by(E.subject_id).limit(300); got = [(-1, 0)]
            while got: got = self.ex(q, k=k, after=got[-1][0]).fetchall(); a.extend(r[0] for r in got); n.extend(r[1] for r in got)
            return a, n
        STAT['ex'] += 1
        with self.con.execute(self.WHO, dict(st=self.st, k=k), execution_options=dict(stream_results=True, max_row_buffer=5000)) as got:
            for part in got.partitions(5000): a.extend(r[0] for r in part); n.extend(r[1] for r in part)
        return a, n
    HELD = sel(N.id, sel(func.coalesce(func.sum(E.direct_edge_count), 0)).select_from(tE).where(E.store_id == B('st'), E.subject_id == N.id).correlate(tN).scalar_subquery()).where(N.id.in_(many('x')))
    def held(self, ks): return [r for c in pieces(ks) for r in self.ex(self.HELD, x=c)]        # ``[(id, sum of the direct counts of what it leads to)]``, one index probe an id
    LATERAL = 'SELECT e.* FROM unnest(%s::int[]) k, LATERAL (SELECT subject_id, object_id, direct_edge_count, indirect_edge_count, derived FROM zanzibar_edge WHERE store_id = %s AND subject_id = k OFFSET 0) e'
    def out(self, subs):
        """With 900 ids in the list PostgreSQL expects each to lead to as much as the average source and reads the WHOLE edge table; one index probe an id, spelled out, cannot."""
        if RAW and self.con.dialect.name == 'postgresql': STAT['ex'] += 1; return self.con.exec_driver_sql(self.LATERAL, (list(subs), self.st)).fetchall()
        return [r for c in pieces(subs) for r in self.ex(self.OUT, x=c).fetchall()]
    def rect(self, subs, objs): return [r for a in pieces(subs, SIZE // 2) for b in pieces(objs, SIZE // 2) for r in self.ex(self.RECT, x=a, y=b).fetchall()]
    def reach(self, subs, types, preds): return [r for c in pieces(subs) for r in self.ex(self.REACH, x=c, t=types, p=preds).fetchall()]
    def write(self, new, changed, dead):
        """ONE batch: lists of (subject, object, direct, paths, derived), and (subject, object) for the dead."""
        dead = list(blocks_of(dead)); lone = [(s, o) for ss, os_ in dead if len(dead) > 8 and len(ss) * len(os_) < 3 for s in ss for o in os_]
        if lone: STAT['ex'] += 1; self.con.execute(self.DEL, [dict(st=self.st, s=s, o=o) for s, o in lone]); dead = [(ss, os_) for ss, os_ in dead if len(ss) * len(os_) > 2]     # pairs that share neither side: by key, as ``UPD``
        for subs, objs in dead:               # a removal is a block too: one statement each, exact because every pair of it is dead
            for x in pieces(objs, SIZE // 2):
                for y in pieces(subs, SIZE // 2): self.ex(delete(tE).where(E.store_id == B('st'), E.object_id.in_(many('a')), E.subject_id.in_(many('b'))), a=x, b=y)
        if changed: STAT['ex'] += 1; self.con.execute(self.UPD, [dict(st=self.st, s=s, o=o, d=d, n=n, v=v) for s, o, d, n, v in changed])
        if new: bulk(self.con, tE, PAIR, [(self.st, *r) for r in new])
    def drop(self, ids): pass                           # a dead node has no direct edge, hence no pair
BACKEND = Rows

# ------------------------------------------------------------------------------------------------ one write call in memory
NC = (N.id, N.predicate, N.type, N.name, N.wildcard, N.implicit, N.reference_count)
Q_ID = sel(*NC).where(N.store_id == B('st'), N.id.in_(many('x'))); Q_KEY = sel(*NC).where(N.store_id == B('st'), tuple_(N.predicate, N.type, N.name, N.wildcard).in_(many('x')))
Q_FAM = sel(*NC).where(N.store_id == B('st'), N.predicate == B('p'), N.type == B('t'), N.wildcard == B('w'), N.name.in_(many('x')))
Q_ENT = sel(*NC).where(N.store_id == B('st'), N.type == B('t'), N.name == B('n'), N.wildcard == ''); Q_TYPE = sel(N.id, N.name).where(N.store_id == B('st'), N.type == B('t'), N.wildcard == '')
Q_RES = sel(R.object_node_id, R.stars, R.neg, R.upos).where(R.store_id == B('st'), R.object_node_id.in_(many('x')))
Q_REF = sel(RR.subject_node_id, RR.object_node_id).where(RR.store_id == B('st'), RR.subject_node_id.in_(many('x')))
Q_ONE = sel(N.id, sel(func.min(RR.object_node_id)).where(RR.store_id == B('st'), RR.subject_node_id == N.id, RR.object_node_id.not_in(many('off'))).correlate(tN).scalar_subquery()).where(N.id.in_(many('x')))     # one index probe a person, however many residues name them
Q_NAMED = sel(I.type, I.name).where(I.store_id == B('st'), I.type == B('t'), I.name.in_(many('x'))); Q_MAX = sel(I.type, func.max(I.ordinal)).where(I.store_id == B('st'), I.type.in_(many('x'))).group_by(I.type)
I_NODE = insert(tN).returning(N.id, sort_by_parameter_order=True); D_NODE = delete(tN).where(N.id.in_(many('x')))
U_REF = update(tN).where(N.id.in_(many('x'))).values(reference_count=N.reference_count + B('d')); U_IMP = update(tN).where(N.id.in_(many('x'))).values(implicit=B('v'))
class Nd:
    __slots__ = 'id predicate type name wildcard implicit reference_count store_id imp0 ref0'.split()
    @property
    def key(self): return self.predicate, self.type, self.name, self.wildcard
    @property
    def person(self): return self.predicate == '...' and self.wildcard == ''
Block = namedtuple('Block', 'id gained subs objs')           # every pair of ``subs`` x ``objs`` (nodes) flipped, all the same way; ``id`` its place in the write, not an outbox id
Inc = namedtuple('Inc', 'subject_id direct_edge_count')
NONE = (frozenset(), frozenset(), frozenset()); NOROWS = {}
class Row:
    __slots__ = 's o d n v d0 n0 v0 p'.split()          # the same three as stored; n0 == 0: not stored; p: on the pending list
    def __init__(self, s, o, d, n, v, stored):
        self.s = s; self.o = o; self.d = d; self.n = n; self.v = v; self.p = False
        if stored: self.d0 = d; self.n0 = n; self.v0 = v
        else: self.d0 = self.n0 = 0; self.v0 = False
def blocks_of(pairs):
    """(subject, object, *rest) as blocks ``(subjects, objects, *rest)``: exact, grouped along the side that is shorter."""
    kinds = {}
    for s, o, *rest in pairs: kinds.setdefault(tuple(rest), []).append((s, o))
    for rest, ps in kinds.items():
        by_o, by_s, groups = {}, {}, {}
        for s, o in ps: by_o.setdefault(o, []).append(s); by_s.setdefault(s, []).append(o)
        per_object = len(by_o) <= len(by_s)
        for a, bs in (by_o if per_object else by_s).items(): groups.setdefault(tuple(sorted(bs)), []).append(a)
        for bs, as_ in groups.items(): yield (bs, as_, *rest) if per_object else (as_, bs, *rest)
class UndeclaredRead(core.InvariantViolation): pass
class Overlay:
    def __init__(self, idx):
        self.idx, self.s, self.st = idx, idx.session, idx.store_id; self.s.flush(); self.con = self.s.connection(); self.store = BACKEND(self.con, self.st)
        self.closed = False; self.gone, self.touched, self.on, self.off, self.dirty, self.pin, self.pout = [], {}, {}, {}, [], Counter(), Counter(); self.flips, self.pairs, self.sent, self.wm0, self.first, self.marks, self.ends = [], 0, 0, None, None, [], array('q'); self.forget()
    def forget(self):
        """Everything read goes, nodes and residues too.  Only with nothing pending (at the start, or after ``send``): what is read again is what was written."""
        assert not (self.dirty or self.touched or self.gone or self.on or self.off); self.byid, self.bykey, self.fam, self.res, self.res0, self.refs, self.one, self.named, self.nin, self.nout = {}, {}, {}, {}, {}, {}, {}, set(), {}, {}
        if self.pairs > 4 * BOUND:                                      # ``ends``: how many pairs the spilt blocks hold up to and with each
            was = self.ends[-1] if self.ends else 0
            for b in self.flips: was += len(b.subs) * len(b.objs); self.ends.append(was)
            self.marks.append((was - 1, shipped(OB_WM, self.s, self.st))); self.flips = []; self.pairs = self.sent = 0; STAT['spills'] += 1
        self.by_o, self.by_s, self.full_o, self.full_s, self.dir_o, self.reached, self.loaded = {}, {}, set(), set(), set(), {}, 0; self.rect_s, self.rect_o, self.memo = {}, {}, {}      # rectangles read, along the side that was longer; ``memo``: what the glue derives from rows, to be forgotten with them
    def asked(self, miss, what):
        """Every place that reads because something is not in memory comes through here first."""
        if miss and self.closed: raise UndeclaredRead(f'{what} read during an evaluation, and not declared before it: {list(miss)[:4]}')
        return miss
    def must(self, objs, subs):
        """Refuse unless every pair of ``subs`` x ``objs`` was read: a row that is not in memory is then a row that does not exist."""
        rest = [o for o in objs if o not in self.full_o]
        if not rest: return
        for s in subs:
            if s in self.full_s: continue
            seen = self.rect_s.get(s, NOROWS); left = [o for o in rest if o not in seen and s not in self.rect_o.get(o, NOROWS) and s not in self.by_o.get(o, NOROWS)]
            if left: raise UndeclaredRead(f'who reaches {left[:4]} was never read for node {s}')
    def star(self, shape):
        k = (shape[1], shape[0], '*', 'any'); x = self.bykey[k] if k in self.bykey else self.keys([k])[k]; return None if x is None else x.id
    @property
    def spilt(self): return len(self.ends)
    def ex(self, q, p=None): STAT['ex'] += 1; return self.con.execute(q, p)
    def bound(self, more=0):
        """Called where nobody holds a row, before a piece of ``more`` pairs: if it would not fit, send what is pending and forget what was read."""
        STAT['peak_pending'] = max(STAT['peak_pending'], len(self.dirty)); STAT['peak_read'] = max(STAT['peak_read'], self.loaded)
        if len(self.dirty) + more > BOUND and self.dirty or self.loaded + more > 4 * BOUND and self.loaded: STAT['early'] += 1; self.send(); self.forget()
    @staticmethod
    def cut(xs, weigh):
        """``xs`` in order, in pieces of at most ``BOUND`` pairs (one element may be more): ``[(piece, pairs)]``."""
        out, cur, w = [], [], 0
        for x in xs:
            k = weigh(x)
            if cur and w + k > BOUND and 'nobound' not in SAB: out.append((cur, w)); cur, w = [], 0
            cur.append(x); w += k
        return [*out, (cur, w)] if cur else out
    # ---- nodes
    def nd(self, r, new=False):
        x = self.byid.get(r[0])
        if x is not None or r[0] in self.byid: return x             # None: dead in this call
        x = Nd(); x.id, x.predicate, x.type, x.name, x.wildcard, x.implicit, x.reference_count = r; x.store_id = self.st; x.imp0, x.ref0 = x.implicit, x.reference_count; self.byid[x.id] = x; self.bykey[x.key] = x
        if x.wildcard == '': self.fam.setdefault((x.predicate, x.type), {})[x.name] = x
        if new: self.full_o.add(x.id); self.full_s.add(x.id); self.res[x.id] = self.res0[x.id] = None; self.refs[x.id] = set()
        return x
    def ids(self, ids):
        miss = self.asked([i for i in dict.fromkeys(ids) if i not in self.byid], 'a node')
        for c in pieces(miss):
            for r in self.ex(Q_ID, dict(st=self.st, x=c)).fetchall(): self.nd(r)
        for i in miss: self.byid.setdefault(i, None)
        return self.byid
    def keys(self, keys):
        fam = {}; miss = self.asked([k for k in dict.fromkeys(keys) if k not in self.bykey], 'a node')
        for k in miss: fam.setdefault((k[0], k[1], k[3]), []).append(k)
        few = [k for ks in fam.values() if len(ks) < 5 for k in ks]                # a list of names per family; 4-part tuples only for a handful (TK-349 profile: 27 against 1 ms on PostgreSQL)
        for c in pieces(few, 60):
            for r in self.ex(Q_KEY, dict(st=self.st, x=c)).fetchall(): self.nd(r)
        for (p, t, w), ks in fam.items():
            if len(ks) >= 5:
                for c in pieces([k[2] for k in ks]):
                    for r in self.ex(Q_FAM, dict(st=self.st, p=p, t=t, w=w, x=c)).fetchall(): self.nd(r)
        for k in miss:
            if self.bykey.setdefault(k, None) is None and k[3] == '': self.fam.setdefault((k[0], k[1]), {})[k[2]] = None
        return self.bykey
    def family(self, p, t, names):
        """``{name: node or None}`` of one relation: at least ``names`` are in it."""
        at = self.fam.setdefault((p, t), {}); miss = [n for n in names if n not in at]
        if miss: self.keys([(p, t, n, '') for n in miss])
        return at
    def create(self, keys, implicit=True):
        dead = {k for _, k in self.gone}
        if any(k in dead for k in keys): self.send()                                # the name is taken until its dead node is deleted
        ents = {(k[1], k[2]) for k in keys if k[3] == ''} - self.named
        if ents:
            by = {}
            for t, n in sorted(ents): by.setdefault(t, []).append(n)
            have = {tuple(r) for t, ns in by.items() for c in pieces(ns) for r in self.ex(Q_NAMED, dict(st=self.st, t=t, x=c))}; new = sorted(ents - have); self.named |= ents
            if new:
                top = {t: m for t, m in self.ex(Q_MAX, dict(st=self.st, x=sorted({t for t, _ in new})))}; rows = []
                for t, n in new: top[t] = top.get(t, -1) + 1; rows.append(dict(store_id=self.st, type=t, name=n, ordinal=top[t]))
                self.ex(insert(tI), rows)
        rows = [dict(store_id=self.st, predicate=p, type=t, name=n, wildcard=w, implicit=implicit, reference_count=0) for p, t, n, w in keys]
        if len(rows) > 8 and self.con.dialect.name == 'sqlite':                     # SQLAlchemy sends INSERT ... RETURNING row by row there: insert, then ask for the ids
            self.ex(insert(tN), rows); fam, at = {}, {}
            for p, t, n, w in keys: fam.setdefault((p, t, w), []).append(n)
            for (p, t, w), ns in fam.items():
                for c in pieces(ns): at.update({(p, t, r[3], w): r[0] for r in self.ex(Q_FAM, dict(st=self.st, p=p, t=t, w=w, x=c))})
            got = [(at[k],) for k in map(tuple, keys)]
        else: got = self.ex(I_NODE, rows).fetchall()
        for g in self.guards(): self.tell_node(g, keys)
        return [self.nd((i, *k, implicit, 0), new=True) for (i,), k in zip(got, keys)]
    def kill(self, x):
        self.byid[x.id] = None; self.bykey[x.key] = None
        if x.wildcard == '': self.fam[x.predicate, x.type][x.name] = None
        self.gone.append((x.id, x.key)); self.touched.pop(x.id, None)
        for g in self.guards(): self.tell_node(g, [x.key])
    def entity(self, t, n):
        for r in self.ex(Q_ENT, dict(st=self.st, t=t, n=n)).fetchall(): self.nd(r)
        return [x for k, x in list(self.bykey.items()) if x is not None and k[1] == t and k[2] == n and k[3] == '']
    # ---- closure rows
    def put(self, rows):
        by_o, by_s = self.by_o, self.by_s; self.loaded += len(rows); STAT['peak_read'] = max(STAT['peak_read'], self.loaded)
        for s, o, d, n, v in rows:
            at = by_o.get(o)
            if at is None: at = by_o[o] = {}
            if s not in at:                                              # one that is there may be pending: it wins.  After ``forget`` nothing is pending
                to = by_s.get(s)
                if to is None: to = by_s[s] = {}
                at[s] = to[o] = Row(s, o, d, n, bool(v), True)
    def load_in(self, objs):
        ask = self.asked([o for o in dict.fromkeys(objs) if o not in self.full_o], 'a side')
        if ask: self.put(self.store.into(ask)); self.full_o.update(ask)
    def load_out(self, subs):
        ask = self.asked([s for s in dict.fromkeys(subs) if s not in self.full_s], 'a side')
        if ask: self.put(self.store.out(ask)); self.full_s.update(ask)
    def load_direct(self, objs):
        ask = self.asked([o for o in dict.fromkeys(objs) if o not in self.full_o and o not in self.dir_o], 'a side')
        if ask: self.put(self.store.into(ask, direct=True)); self.dir_o.update(ask)
    def unknown(self, s, o): return not (s in self.full_s or o in self.full_o or o in self.rect_s.get(s, NOROWS) or s in self.rect_o.get(o, NOROWS) or s in self.by_o.get(o, NOROWS))
    def load_rect(self, objs, subs):
        """The rows of ``subs`` x ``objs``: ALWAYS two lists, never a list of pairs (correction 1 of the plan's section 3).  What was read is remembered as a rectangle, absent pairs with it."""
        subs = [s for s in dict.fromkeys(subs) if s not in self.full_s]; objs = [o for o in dict.fromkeys(objs) if o not in self.full_o]
        if len(subs) * len(objs) <= 64: objs = [o for o in objs if any(self.unknown(s, o) for s in subs)]
        elif len(subs) <= len(objs):
            seen = None
            for s in subs: x = self.rect_s.get(s) or set(); seen = x if seen is None else seen & x
            objs = [o for o in objs if o not in seen]
        else:
            if self.rect_o: ask = set(subs); objs = [o for o in objs if o not in self.rect_o or not ask <= self.rect_o[o]]
        if not subs or not objs: return
        self.asked(objs, 'a rectangle'); got = self.store.rect(subs, objs); self.put(got); self.loaded += len(subs) * len(objs) - len(got)      # an absent pair counts too
        if len(subs) <= len(objs):
            for s in subs: self.rect_s.setdefault(s, set()).update(objs)
        else:
            for o in objs: self.rect_o.setdefault(o, set()).update(subs)
    def load_rects(self, asked):
        """Several rectangles ``(objects, subjects)``.  Many small ones (each edge another person and another object) are read as one that covers them, up to ``top`` pairs with the absent ones."""
        top, xs, ys = min(1024, BOUND // 16), set(), set()
        for objs, subs in asked:
            if len(objs) * len(subs) > top // 8 or 'apart' in SAB: self.load_rect(objs, subs); continue
            a, b = xs.union(subs), ys.union(objs)
            if len(a) * len(b) > top: self.load_rect(ys, xs); a, b = set(subs), set(objs)
            xs, ys = a, b
        self.load_rect(ys, xs)
    def row(self, s, o): r = self.by_o.get(o, NOROWS).get(s); return r if r is not None and (r.n > 0 or 'row_stale' in SAB and r.n0 > 0) else None
    def into(self, o): self.load_in([o]); return [(s, r.n) for s, r in self.by_o.get(o, NOROWS).items() if r.n > 0]
    def outof(self, s): self.load_out([s]); return [(o, r.n) for o, r in self.by_s.get(s, NOROWS).items() if r.n > 0]
    def direct(self, o): return [(s, r.d) for s, r in self.by_o.get(o, NOROWS).items() if r.d > 0]
    def holding(self, objs):
        """Which of ``objs`` have an incoming direct edge now.  A node's reference count is its direct edges in and out, and the write already
        read what the object leads to, so this is arithmetic: asking the table would count edges removed in this call, or read a whole audience."""
        objs = list(dict.fromkeys(objs)); d = self.ids(objs); live = [o for o in objs if d[o] is not None and d[o].reference_count > 0]
        if 'heldread' in SAB: self.load_out(live)
        ask = [o for o in live if o not in self.full_s]; stored = dict(self.store.held(ask)) if ask else {}; mine = lambda o: self.by_s.get(o, NOROWS).values()        # not read whole (any more): summed by the database, plus what is pending
        return {o for o in live if d[o].reference_count > (stored[o] + sum(r.d - r.d0 for r in mine(o)) if o in stored else sum(r.d for r in mine(o)))}
    def bump(self, A, D, sign, derived=False):
        """One block of change, all of it read before: every pair of ``A`` [(subject, paths)] x ``D`` [(object, paths, 1 when each of ``A`` holds it directly)] gains or loses
        the product of the paths.  The pairs that flipped are reported as blocks: for each of the shorter side the set of the longer, equal sets together."""
        across = len(A) <= len(D); far = self.by_s if across else self.by_o; near = self.by_o if across else self.by_s; up, down, dirty = {}, {}, self.dirty
        outer, inner = ([(a, x, 0) for a, x in A], D) if across else (D, [(a, x, 0) for a, x in A])
        for p, x, dp in outer:
            at = far.get(p); on, off = [], []
            if at is None: at = far[p] = {}
            for q, y, dq in inner:
                r = at.get(q)
                if r is None:
                    r = at[q] = Row(p, q, 0, 0, False, False) if across else Row(q, p, 0, 0, False, False); to = near.get(q)
                    if to is None: to = near[q] = {}
                    to[p] = r
                was = r.n; r.n = n = was + sign * x * y
                if dp or dq:
                    r.d += sign
                    if r.d == 0: r.v = False
                    elif derived and sign > 0: r.v = True
                if not n >= r.d >= 0: raise core.InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
                if not r.p: r.p = True; dirty.append(r)
                if not was: on.append(q)
                elif not n: off.append(q)
            if on: up.setdefault(tuple(on), []).append(p)
            if off: down.setdefault(tuple(off), []).append(p)
        for sets, k in ((up, 1), (down, -1)):
            if 'lostsign' in SAB and k < 0: k = 1; STAT['sabotaged'] += 1
            for qs, ps in sets.items(): self.report(ps if across else qs, qs if across else ps, k)
    def report(self, subs, objs, k):
        for ids, n, pend, have in ((subs, len(objs) * k, self.pout, self.nout), (objs, len(subs) * k, self.pin, self.nin)):
            for i in ids:
                pend[i] += n
                if i in have: have[i] += n
        self.flips.append(Block(FAKE + self.spilt + len(self.flips), k > 0, tuple(self.byid[i] for i in subs), tuple(self.byid[i] for i in objs))); self.pairs += len(subs) * len(objs)
    def direct_by(self, s, o, sign, derived):
        r = self.by_o[o][s]; r.d += sign
        if r.d == 0: r.v = False
        elif derived and sign > 0: r.v = True
        if not (r.n >= r.d or sign < 0) or r.d < 0: raise core.InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
        if not r.p: r.p = True; self.dirty.append(r)
    def sizes(self, objs, subs):
        """Count, without reading them, the sides nobody read yet; pairs pending in this call are added, and later changes are counted in ``change``."""
        a = [i for i in dict.fromkeys(objs) if i not in self.full_o and i not in self.nin]; b = [i for i in dict.fromkeys(subs) if i not in self.full_s and i not in self.nout]
        if a or b:
            for i in a: self.nin[i] = self.pin[i]
            for i in b: self.nout[i] = self.pout[i]
            for i, side, n in self.store.sizes(a, b): (self.nout if side else self.nin)[i] += n
    def ahead(self, o):
        """How many reach ``o``.  Never by reading them: a count dropped by ``forget`` is taken again."""
        if o not in self.nin and o not in self.full_o and 'recount' not in SAB: self.sizes([o], ())
        return self.nin[o] if o in self.nin else len(self.into(o))
    def behind(self, s):
        if s not in self.nout and s not in self.full_s and 'recount' not in SAB: self.sizes((), [s])
        return self.nout[s] if s in self.nout else len(self.outof(s))
    def capped(self, a, d):
        """The fan-out limit, from the two counts: before a side or a pair is read."""
        fan, cap, idx = a * d + a + d, self.idx.max_closure_fanout, self.idx
        if cap and fan > cap:
            if not idx._fanout_cap_suspended.on: idx._raise_closure_fanout(fan, a, d)
            core._log.warning('closure fan-out cap exceeded on a replayed row, materialised anyway: %d closure rows over the limit of %d for store %r', fan, cap, self.st)
    def limits(self, A, D):
        """The path limit over a whole block, before its first change."""
        D = {b: y for b, y, *_ in D}; top = max(D.values(), default=0)
        for a, x in A:
            if x * top > core.MAX_PATH_COUNT: self.too_many(x * top)
            at = self.by_s.get(a)
            if at:
                for b in at.keys() & D.keys():
                    if at[b].n + x * D[b] > core.MAX_PATH_COUNT: self.too_many(at[b].n + x * D[b])
    @staticmethod
    def too_many(n): raise core.PathCountExceeded(f'path count bound exceeded: {n} distinct derivation paths')
    def count(self, i, by):
        x = self.byid.get(i) or self.ids([i])[i]; x.reference_count += by; self.touched[i] = x
        if x.reference_count < 0: raise core.InvariantViolation('reference_count would go negative')
        if x.reference_count == 0 and x.implicit and by < 0: self.kill(x)
    def ready(self, pairs):
        """Everything the edges ``pairs`` will read, in as few statements as it takes."""
        self.load_in([s for s, _ in pairs]); self.load_out([o for _, o in pairs]); by, who, again = {}, set(), {}
        for s, o in pairs:
            subs = frozenset([s, *(a for a, _ in self.into(s))]); objs = [o, *(b for b, _ in self.outof(o))]; by.setdefault(subs, set()).update(objs); who |= subs; who.update(objs)
        for subs, objs in by.items(): again.setdefault(frozenset(objs), set()).update(subs)
        self.load_rects(again.items())
        self.ids(who)
    def weight(self, s, o): a, d = self.ahead(s), self.behind(o); return a * d + a + d + 1
    def prepare(self, pairs):
        """The user's edges of one write: count their sides together, and if all of it fits read it together.  What does not fit, or is refused, is not read here."""
        self.sizes([s for s, _ in pairs], [o for _, o in pairs]); w = [self.weight(*p) for p in pairs]; cap = self.idx.max_closure_fanout
        if sum(w) <= BOUND and not (cap and any(x > cap + 1 for x in w)): self.ready(pairs)
    def edges(self, pairs, sign, derived):
        if self.memo and 'oldmemo' not in SAB: self.memo = {}           # stored parents and grants a cascade of this same call kept: these edges may change them
        self.sizes([s for s, _ in pairs], [o for _, o in pairs]); cap = self.idx.max_closure_fanout if sign > 0 and not self.idx._fanout_cap_suspended.on else 0
        for part, w in self.cut(pairs, lambda p: self.weight(*p)):
            self.bound(w)
            if 'recount' not in SAB: self.sizes([s for s, _ in part], [o for _, o in part])                 # ``bound`` may have forgotten the counts: together again, not one by one
            planned = [self.weight(*p) for p in part]; self.ready([p for p, x in zip(part, planned) if x <= BOUND and not (cap and x > cap + 1)])
            for (s, o), was in zip(part, planned):
                now = self.weight(s, o)
                if now > was and 'grown' not in SAB: self.bound(now)                                        # an edge before it in this batch has made it larger than it was when the pieces were cut
                self.edge(s, o, sign, derived)
    def edge(self, s, o, sign, derived):
        if s == o: raise AdmissionRejected(f'subject_id={s} equals object_id={o}: self-referential edge would create a cycle')
        if sign > 0:
            self.load_rect([s], [o])
            if self.row(o, s): raise AdmissionRejected(f'subject_id={s} is reachable from object_id={o}, adding this edge would create a cycle')
            if 'latecap' not in SAB: self.capped(self.ahead(s), self.behind(o))
        else:
            self.load_rect([o], [s]); r = self.row(s, o)
            if r is None or r.d == 0: raise AdmissionRejected(f'subject_id={s} has no direct edge to object_id={o}, cannot remove nonexistent edge')
        if self.weight(s, o) > BOUND and 'nobound' not in SAB: return self.wide(s, o, sign, derived)
        A, D = [*self.into(s), (s, 1)], [*((b, y, 0) for b, y in self.outof(o)), (o, 1, 0)]                     # who reaches ``s`` x what ``o`` leads to, both with themselves
        self.load_rect([b for b, _, _ in D], [a for a, _ in A]); self.ids(i for x in (A, D) for i, *_ in x)
        if sign > 0: self.limits(A, D); self.bump(A, D, 1); self.direct_by(s, o, 1, derived)
        else: self.direct_by(s, o, -1, False); self.bump(A, D, -1)
        self.count(s, sign); self.count(o, sign)
    def stretches(self, k, top):
        """What ``k`` leads to in stretches, ``k`` itself first (one path): asked of the tables, so only with nothing pending on it.  This edge changes no pair of its own two sides."""
        first, after = [(k, 1)], -1
        while True:
            got = self.store.page(k, after, top); page = [*first, *map(tuple, got)]; first = []
            if page: yield page
            if len(got) < top: return
            after = got[-1][0]
    def wide(self, s, o, sign, derived):
        """An edge whose region is larger than the bound: the same pairs, a rectangle at a time, each read, changed, sent and forgotten.  A limit on path
        counts met half way raises after part was sent, as any refusal after an earlier edge of the same write does: the caller rolls back."""
        STAT['wide'] += 1; side = min(self.ahead(s) + 1, 300)
        if sign < 0: self.load_rect([o], [s]); self.ids([s, o]); self.direct_by(s, o, -1, False); self.bump([(s, 1)], [(o, 1, 0)], -1)
        self.send(); self.forget()
        ids, paths = self.store.who(s); ids.append(s); paths.append(1)
        for i in range(0, len(ids), side):
            A = list(zip(ids[i:i + side], paths[i:i + side]))
            for D in self.stretches(o, max(1, BOUND // (2 * side))):
                self.bound(len(A) * len(D)); self.load_rect([b for b, _ in D], [a for a, _ in A]); self.ids(i for x in (A, D) for i, _ in x); todo = [(A, [(b, y, 0) for b, y in D])]
                if any(a == s for a, _ in A) and any(b == o for b, _ in D): todo = [([x for x in A if x[0] != s], todo[0][1]), ([(s, 1)], [x for x in todo[0][1] if x[0] != o])]       # the edge itself is counted apart
                for a, d in todo:
                    if a and d: sign < 0 or self.limits(a, d); self.bump(a, d, sign)
        self.bound(1)
        if sign > 0: self.load_rect([o], [s]); self.ids([s, o]); self.limits([(s, 1)], [(o, 1)]); self.bump([(s, 1)], [(o, 1, 0)], 1); self.direct_by(s, o, 1, derived)
        self.count(s, sign); self.count(o, sign)
    def people(self, blocks, sign):
        """Derived edges, as blocks ``(people, objects)`` that share no pair.  Nothing points at a person, so no ancestors and no cycle, and one write never changes what an object leads to."""
        objs = list(dict.fromkeys(o for _, os_ in blocks for o in os_)); self.sizes((), objs)
        if sign > 0 and (cap := self.idx.max_closure_fanout):
            for o in objs:
                if (d := self.behind(o)) > cap: self.capped(0, d)
        units = []                                                      # (people, one object), so narrow that one fits
        for ss, os_ in blocks:
            for o in os_:
                w = self.behind(o) + 1
                for part in [ss] if len(ss) * w <= BOUND or 'nobound' in SAB else pieces(ss, max(1, BOUND // w)): units.append((tuple(part), o, len(part) * w))
        for part, w in self.cut(units, lambda u: u[2]):
            if w > BOUND and 'nobound' not in SAB:                     # one pair by itself
                for (s,), o, _ in part:
                    self.load_rect([o], [s]); r = self.row(s, o)
                    if sign < 0 and not (r and r.d): self.no_edge(s, o)
                    self.nin.setdefault(s, 0); self.wide(s, o, sign, True)
                continue
            self.bound(w); same = {}
            for ss, o, _ in part: same.setdefault(ss, []).append(o)
            self.people_(list(same.items()), sign)
    @staticmethod
    def no_edge(s, o): raise AdmissionRejected(f'subject_id={s} has no direct edge to object_id={o}, cannot remove nonexistent edge')
    def people_(self, blocks, sign):
        self.load_out(dict.fromkeys(o for _, os_ in blocks for o in os_)); todo = []
        for ss, os_ in blocks:
            to = Counter(os_)
            for o in os_:
                if self.by_s.get(o):
                    for b, n in self.outof(o): to[b] += n
            mine = set(os_); self.load_rect(to, ss); self.ids([*to, *ss]); todo.append(([(s, 1) for s in ss], [(b, y, b in mine) for b, y in to.items()], os_))
        if sign > 0:                                                    # one pair can be reached through several of these edges: summed, then compared
            if len({s for ss, _ in blocks for s in ss}) == sum(len(ss) for ss, _ in blocks) or 'pairlimit' in SAB:
                for A, D, _ in todo: self.limits(A, [(b, 1) for b, _, _ in D] if 'pairlimit' in SAB else D)
            else:
                more = {}
                for A, D, _ in todo:
                    for s, _ in A: at = more.setdefault(s, Counter()); [at.update({b: y}) for b, y, _ in D]
                for s, at in more.items(): self.limits([(s, 1)], list(at.items()))
        for A, D, os_ in todo:
            if sign < 0:
                for s, _ in A:
                    at = self.by_s.get(s, NOROWS)
                    for o in os_:
                        if o not in at or not at[o].d: self.no_edge(s, o)
            self.bump(A, D, sign, True)
            for s, _ in A: self.count(s, sign * len(os_))
            for o in os_: self.count(o, sign * len(A))
    # ---- what an object leads to, by name
    def reach(self, srcs, types, preds):
        """``{(source id, type, predicate): [names]}`` for all of them at once."""
        srcs = [s for s in dict.fromkeys(srcs) if s not in self.full_s]; at = [self.reached.setdefault((t, p), {}) for t in types for p in preds]; ask = [s for s in srcs if any(s not in x for x in at)]
        if ask:
            for x in at:
                for s in ask: x.setdefault(s, NOROWS)
            for s, o, name, t, p in self.store.reach(ask, sorted(types), sorted(preds)):
                x = self.reached[t, p]
                if not x[s]: x[s] = {}
                x[s][o] = name
    def names(self, src, t, p):
        if src not in self.full_s: self.reach([src], [t], [p])
        out = dict(self.reached.get((t, p), NOROWS).get(src, NOROWS)); mine = self.by_s.get(src, NOROWS)
        if src in self.full_s: self.ids(mine)
        for o, r in mine.items():
            x = self.byid.get(o)
            if 'seam_read' in SAB: continue
            if r.n == 0: out.pop(o, None)
            elif o not in out:
                if x is None: x = self.ids([o])[o]
                if x is not None and (x.type, x.predicate) == (t, p): out[o] = x.name
        return list(out.values())
    def leads(self, srcs, t, p):
        """``[(source, names)]`` for the sources that lead to anything of that kind; most lead to nothing."""
        self.reach(srcs, [t], [p]); at = self.reached[t, p]
        for s in srcs:
            if at.get(s) or s in self.by_s:
                got = self.names(s, t, p)
                if got: yield s, got
    # ---- residues: (stars, neg, upos) or None; the people they name, both ways
    def residues(self, ids):
        miss = self.asked([i for i in dict.fromkeys(ids) if i not in self.res], 'a residue'); seen = {}                     # most residues of a site read alike
        for c in pieces(miss):
            for o, *cols in self.ex(Q_RES, dict(st=self.st, x=c)).fetchall():
                a, b, c2 = [seen[x] if x in seen else seen.setdefault(x, frozenset(tuple(y) if type(y) is list else y for y in json.loads(x))) for x in cols]; self.res[o] = self.res0[o] = a, b, c2
        for i in miss:
            if i not in self.res: self.res[i] = self.res0[i] = None
        return self.res
    def referencing(self, ids):
        """``{person: the objects whose residue names them}``, pending residues included."""
        miss = [i for i in dict.fromkeys(ids) if i not in self.refs]
        for i in miss: self.refs[i] = set()
        for c in pieces(miss):
            for s, o in self.ex(Q_REF, dict(st=self.st, x=c)): self.refs[s].add(o)
        if miss:
            m = set(miss)
            for o, now in self.res.items():
                was = self.res0[o]
                if now is not was:
                    a, b = (was[1] | was[2] if was else frozenset()), (now[1] | now[2] if now else frozenset())
                    for i in m & (a - b): self.refs[i].discard(o)
                    for i in m & (b - a): self.refs[i].add(o)
        return self.refs
    def mentioned(self, ids):
        """``{person: does ANY residue name them}``, pending residues included, at one index probe a person: reading them all grows with the site."""
        out, ask = {}, []
        for i in dict.fromkeys(ids):
            if i in self.refs: out[i] = bool(self.refs[i])
            elif self.on.get(i): out[i] = True
            elif i in self.one and (self.one[i] is None or self.one[i] not in self.off.get(i, ())): out[i] = self.one[i] is not None
            else: ask.append(i)
        if ask and len(set().union(*(self.off.get(i, ()) for i in ask))) > SIZE: self.send_residues()
        off = sorted(set().union(*(self.off.get(i, ()) for i in ask))) if 'staleref' not in SAB else []; rest = set(ask)
        for c in pieces(ask):
            for i, o in self.ex(Q_ONE, dict(st=self.st, x=c, off=off)):
                if o is not None or not off: self.one[i] = o; out[i] = o is not None; rest.discard(i)
        if rest:                                                       # every residue that names them is one of those changed in this call, so these reads are small
            got = self.referencing(rest)
            for i in rest: out[i] = bool(got[i])
        return out
    def set_residue(self, o, new):
        was = self.residues([o])[o]; self.res[o] = new; a, b = (was[1] | was[2] if was else frozenset()), (new[1] | new[2] if new else frozenset())
        for ids, mine, other in ((a - b, self.off, self.on), (b - a, self.on, self.off)):
            for i in ids:                                              # ``on`` and ``off``: the pending difference to what is stored
                if o in other.get(i, ()): other[i].discard(o)
                else: mine.setdefault(i, set()).add(o)
                if i in self.refs: (self.refs[i].add if mine is self.on else self.refs[i].discard)(o)
    # ---- the paranoia guard is told what goes out: it watches ORM rows, and these are not
    def guards(self): g = self.s.info.get('paranoia_guards', NOROWS).get(self.st); return [g] if g is not None else []
    @staticmethod
    def tell_node(g, keys):
        ts = g._crossable_types()
        for _, t, n, w in keys:
            if t in ts: g.i14_entities.add((t, n)) if w == '' else g.i14_types.add(t)
    # ---- out
    def rows_after(self, after, real):
        """What flipped above ``after``, sent or not: blocks.  ``after`` is a place in this call, or an outbox id.  The id is what a caller holds who wrote first and
        then opened a call for the cascade alone (``run_cascade(watermark)``, as ``Store`` does): then the answer is the rows of those writes AND everything this call flipped, spilt blocks too."""
        if after >= FAKE or after == self.wm0:
            k = after - FAKE + 1 if after >= FAKE else 0; return self.flips[k - self.spilt:] if k >= self.spilt else Spilt(self, k)
        if 'spiltlost' in SAB: return [*map(told, [x for x in shipped(real, self.s, self.st, after) if self.first is None or x.id <= self.first]), *self.flips]
        return Since(self, after)
    def send(self, last=False):
        """The net change as one batch.  Order: closure rows and residues before the nodes they point at are deleted."""
        STAT['send'] += 1; STAT['peak_pending'] = max(STAT['peak_pending'], len(self.dirty)); rows, self.dirty = self.dirty, []; self.pin.clear(); self.pout.clear(); new, chg, dead = [], [], []
        if not last and self.first is None and len(self.flips) > self.sent: self.first = self.wm0 if self.wm0 is not None else shipped(OB_WM, self.s, self.st)
        for r in rows:
            r.p = False
            if r.n0 == 0:
                if r.n: new.append((r.s, r.o, r.d, r.n, r.v))
            elif r.n == 0: dead.append((r.s, r.o))
            elif (r.d, r.n, r.v) != (r.d0, r.n0, r.v0): chg.append((r.s, r.o, r.d, r.n, r.v))
            r.d0, r.n0, r.v0 = r.d, r.n, r.v
        for g in self.guards():
            for s, o in dead: g.touched.setdefault((s, o), True)
            for s, o, *_ in new: g.touched.setdefault((s, o), False)
        if 'send_new' in SAB and len(new) > 1: new.pop(); STAT['sabotaged'] += 1
        if 'send_dead' in SAB and dead: dead.pop(); STAT['sabotaged'] += 1
        if new or chg or dead: self.store.write(new, chg, dead); STAT['new'] += len(new); STAT['chg'] += len(chg); STAT['dead'] += len(dead)
        flips = self.flips[self.sent:]; self.sent = len(self.flips)
        if 'send_outbox' in SAB and len(flips) > 1: flips.pop(); STAT['sabotaged'] += 1
        if 'send_outbox' in SAB and flips and len(flips[-1].subs) > 1: flips[-1] = flips[-1]._replace(subs=flips[-1].subs[1:]); STAT['sabotaged'] += 1
        if flips: bulk(self.con, tO, OUTCOLS, [(st, i, j, act, *a, *b) for f in flips for st, act in ((self.st, 'ADDED' if f.gained else 'REMOVED'),) for os_ in ([(o.id, (o.type, o.name, o.predicate)) for o in f.objs],) for s in f.subs for i, a in ((s.id, (s.type, s.name, s.predicate)),) for j, b in os_])
        self.send_residues()
        by, imp = {}, {}
        for x in self.touched.values():
            if x.reference_count != x.ref0: by.setdefault(x.reference_count - x.ref0, []).append(x.id)
            if x.implicit != x.imp0: imp.setdefault(x.implicit, []).append(x.id)
            x.ref0, x.imp0 = x.reference_count, x.implicit
        for d, ids in sorted(by.items()):
            for c in pieces(sorted(ids)): self.ex(U_REF, dict(d=d, x=c))
        for v, ids in imp.items():
            for c in pieces(sorted(ids)): self.ex(U_IMP, dict(v=v, x=c))
        gone = sorted(i for i, _ in self.gone)
        if gone:
            self.store.drop(gone)
            for c in pieces(gone): self.ex(D_NODE, dict(x=c))
        stale = {*self.touched, *gone}; self.touched, self.gone = {}, []
        for o in list(self.s.identity_map.values()) if len(self.s.identity_map) else ():           # ORM objects a caller still holds
            if type(o).__name__ == 'Node' and o.__dict__.get('id') in stale or type(o).__name__ in ('Edge', 'Residue'): self.s.expire(o)
        if self.idx._node_cache: self.idx._node_cache.clear()
    def send_residues(self):
        add, off, gone, names_off, names_on = [], [], [], {}, []
        for i in (*self.on, *self.off): self.one.pop(i, None)
        self.on, self.off = {}, {}
        for o, now in self.res.items():
            was = self.res0[o]
            if now is was or now == was: self.res0[o] = now; continue
            a, b = (was[1] | was[2] if was else frozenset()), (now[1] | now[2] if now else frozenset())
            if now is None: gone.append(o)
            else:
                v = dict(stars=json.dumps(sorted(list(z) for z in now[0])), neg=json.dumps(sorted(now[1])), upos=json.dumps(sorted(now[2])))
                if was is None: add.append(dict(store_id=self.st, object_node_id=o, relation=self.byid[o].predicate, version=1, **v))
                else: off.append(dict(x=o, a=v['stars'], b=v['neg'], c=v['upos']))
            if a - b: names_off.setdefault(frozenset(a - b), []).append(o)
            names_on += [dict(store_id=self.st, subject_node_id=i, object_node_id=o) for i in sorted(b - a)]; self.res0[o] = now
        for c in pieces(gone): self.ex(delete(tR).where(R.store_id == self.st, R.object_node_id.in_(c)))
        if off: self.ex(update(tR).where(R.store_id == self.st, R.object_node_id == B('x')).values(version=R.version + 1, stars=B('a'), neg=B('b'), upos=B('c')), off)
        if add: self.ex(insert(tR), add)
        if len(names_off) > 8:                                          # as in ``Rows.write``: names that share no object go by key
            lone = [dict(st=self.st, a=o, b=i) for who, objs in names_off.items() if len(who) * len(objs) < 3 for i in who for o in objs]; names_off = {w: os_ for w, os_ in names_off.items() if len(w) * len(os_) > 2}
            if lone: self.ex(delete(tRR).where(RR.store_id == B('st'), RR.object_node_id == B('a'), RR.subject_node_id == B('b')), lone)
        for who, objs in names_off.items():
            for c in pieces(sorted(who), SIZE // 2):
                for d in pieces(sorted(objs), SIZE // 2): self.ex(delete(tRR).where(RR.store_id == self.st, RR.object_node_id.in_(d), RR.subject_node_id.in_(c)))
        if names_on: self.ex(insert(tRR), names_on)
OB_WM = OB.outbox_watermark
OUTCOLS = ('store_id', 'subject_node_id', 'object_node_id', 'action', 'subject_type', 'subject_name', 'subject_predicate', 'object_type', 'object_name', 'object_predicate')
def named(i, t, n, p): x = Nd(); x.id, x.type, x.name, x.predicate, x.wildcard = i, t, n, p, ''; return x
def told(r): return Block(r.id, r.action == 'ADDED', (named(r.subject_node_id, r.subject_type, r.subject_name, r.subject_predicate),), (named(r.object_node_id, r.object_type, r.object_name, r.object_predicate),))

class Spilt:
    """The blocks from number ``k`` on when some of them are only in the outbox table any more: its rows read again a stretch at a time, on every pass over them."""
    Q = sel(tO.c.id, *(tO.c[n] for n in OUTCOLS[1:])).where(tO.c.store_id == B('st'), tO.c.id > B('after')).order_by(tO.c.id).limit(B('top'))
    def __init__(self, m, k): self.m, self.k, self.end, self.tail, self.last = m, m.ends[k - 1] if k else 0, m.ends[-1], m.flips[:], FAKE + m.spilt - 1
    def __iter__(self):
        m = self.m; pos, after = max(((p, i) for p, i in [(-1, m.first), *m.marks] if p < self.k), default=(-1, m.first)); pos += 1
        while pos < self.end:
            got = m.ex(self.Q, dict(st=m.st, after=after, top=min(5000, self.end - pos))).fetchall(); after = got[-1][0]; yield from self.blocks(got[max(0, self.k - pos):], self.last); pos += len(got)
        yield from self.tail
    @staticmethod
    def blocks(rows, at):
        by, seen = {}, {}
        for r in rows: seen.setdefault(r[1], named(r[1], *r[4:7])); by.setdefault((r[2], r[3], *r[7:]), []).append(r[1])
        for (o, act, *on), ss in by.items(): yield Block(at, act == 'ADDED', tuple(seen[s] for s in ss), (named(o, *on),))
class Since:
    """Everything above the outbox id ``after``: the rows sent before this call and the rows of its spilt blocks, both read from the table a stretch at a time, then the blocks still in memory.
    Too much is safe (a key evaluated again gives the same answer), too little is a wrong answer: an ``after`` taken in the middle of a call gets all blocks in memory."""
    def __init__(self, m, after): self.m, self.after, self.tail = m, after, m.flips[:]; self.upto = m.marks[-1][1] if m.marks else m.first
    def __iter__(self):
        m, after, last = self.m, self.after, FAKE + self.m.spilt - 1 if self.m.spilt else None
        while self.upto is None or after < self.upto:
            got = [r for r in m.ex(Spilt.Q, dict(st=m.st, after=after, top=5000)).fetchall() if self.upto is None or r[0] <= self.upto]
            if got: after = got[-1][0]; yield from Spilt.blocks(got, after if last is None else last)
            if len(got) < 5000: break
        yield from self.tail
# ------------------------------------------------------------------------------------------------ the call
def ov(idx): return idx.__dict__.get('_ov')
@contextmanager
def call(idx):
    """One write call: everything inside reads and writes the overlay; it is sent before the call returns.  Reentrant."""
    if ov(idx) is not None or idx.__dict__.get('_plain'): yield; return
    idx._lock_store(); m = idx._ov = Overlay(idx); STAT['calls'] += 1
    if RAW and m.con.dialect.name == 'postgresql': m.con.exec_driver_sql('SET LOCAL jit = off')      # the planner's row guess for the spelled-out probes is high enough to compile them
    if GUARD: guard_engine(idx.session.get_bind()); OPEN.append(m)
    try:
        with idx.session.no_autoflush: yield
        m.send(last=True)
    finally:
        idx._ov = None
        if GUARD: OPEN.pop()
@contextmanager
def plain(idx):
    """Shipped code on the shipped tables (remove_node, backfills, audits): never inside a call."""
    assert ov(idx) is None, 'shipped path inside a write call'
    was = idx.__dict__.get('_plain'); idx._plain = True
    try: yield
    finally: idx._plain = was; idx.session.flush()
def guard_engine(engine):
    """Rule (a) as a refusal: with a call open, only the overlay's own connection wrapper may name these tables."""
    if engine in GUARDED: return
    GUARDED.add(engine)
    @event.listens_for(engine, 'before_cursor_execute')
    def _see(conn, cur, sql, params, ctx, many):
        if not OPEN or PASS: return
        import sys
        f = sys._getframe(1)
        while f is not None:
            n = f.f_code.co_filename
            if n.endswith(('/seam.py', '/packed.py')): return
            if 'zanzibar/graphindex' in n or n.endswith(('/glue.py', '/step3.py')) or n == '<string>': break
            f = f.f_back
        if any(k in sql for k in ('zanzibar_edge', 'zanzibar_node', 'zanzibar_residue', 'zanzibar_delta_outbox')): STAT['bypass'] += 1; raise SeamBypassed(sql[:300])
GUARDED, OPEN, PASS = set(), [], []
def shipped(f, *a):
    """A shipped outbox read the overlay asked for itself."""
    PASS.append(1)
    try: return f(*a)
    finally: PASS.pop()
