"""Private prototype (TK-349, plan docs/tk349-fastest-glue-plan-2026-12-25.md sections 2 and 3): the storage seam.

Two layers.  ``Overlay`` is one write call kept in memory: the rows it read (with a record of which sides are known whole), the
rows it changed, the flips, the nodes and the residues.  Under it a small backend that owns every statement on closure pairs:
``Rows`` is today's edge table; ``packed.py`` has a toy second form.  The glue asks the overlay only.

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
    def __init__(self, con, st): self.con, self.st = con, st
    def ex(self, q, **p): STAT['ex'] += 1; return self.con.execute(q, dict(st=self.st, **p))
    def into(self, objs, direct=False): return [r for c in pieces(objs) for r in self.ex(self.DIR if direct else self.IN, x=c)]
    COUNT = lambda far, a: sel(N.id, far, sel(func.count()).select_from(tE).where(E.store_id == B('st'), a == N.id).correlate(tN).scalar_subquery()).where(N.id.in_(many(f'x{far}')))
    SIZES = COUNT(literal_column('0'), E.object_id).union_all(COUNT(literal_column('1'), E.subject_id))
    def sizes(self, objs, subs):
        """``[(id, side, pairs)]``: how many pairs point at each of ``objs`` (side 0) and leave each of ``subs`` (side 1), counted on the index and not read."""
        a, b = pieces(objs), pieces(subs); return [r for i in range(max(len(a), len(b))) for r in self.ex(self.SIZES, x0=a[i] if i < len(a) else [], x1=b[i] if i < len(b) else [])]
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
        return [r for c in pieces(subs) for r in self.ex(self.OUT, x=c)]
    def rect(self, subs, objs): return [r for a in pieces(subs, SIZE // 2) for b in pieces(objs, SIZE // 2) for r in self.ex(self.RECT, x=a, y=b)]
    def reach(self, subs, types, preds): return [r for c in pieces(subs) for r in self.ex(self.REACH, x=c, t=types, p=preds)]
    def write(self, new, changed, dead):
        """ONE batch: lists of (subject, object, direct, paths, derived), and (subject, object) for the dead."""
        by_o, by_s = {}, {}                             # a removal is a rectangle too: one statement per object or per person, whichever are fewer
        for s, o in dead: by_o.setdefault(o, []).append(s); by_s.setdefault(s, []).append(o)
        groups = {}; per_object = len(by_o) <= len(by_s); a_col, b_col = (E.object_id, E.subject_id) if per_object else (E.subject_id, E.object_id)
        for a, bs in (by_o if per_object else by_s).items(): groups.setdefault(tuple(sorted(bs)), []).append(a)
        for bs, as_ in groups.items():                  # equal other sides go together: exact, because every pair of the rectangle is dead
            for x in pieces(as_, SIZE // 2):
                for y in pieces(bs, SIZE // 2): self.ex(delete(tE).where(E.store_id == B('st'), a_col.in_(many('a')), b_col.in_(many('b'))), a=x, b=y)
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
Flip = namedtuple('Flip', 'id subject_node_id object_node_id action subject_type subject_name subject_predicate object_type object_name object_predicate')
Inc = namedtuple('Inc', 'subject_id direct_edge_count')
NONE = (frozenset(), frozenset(), frozenset()); NOROWS = {}
class Row:
    __slots__ = 's o d n v d0 n0 v0'.split()            # the same three as stored; n0 == 0: not stored
    def __init__(self, s, o, d, n, v, stored): self.s, self.o, self.d, self.n, self.v = s, o, d, n, v; self.d0, self.n0, self.v0 = (d, n, v) if stored else (0, 0, False)
class Overlay:
    def __init__(self, idx):
        self.idx, self.s, self.st = idx, idx.session, idx.store_id; self.s.flush(); self.con = self.s.connection(); self.store = BACKEND(self.con, self.st)
        self.gone, self.touched, self.on, self.off, self.dirty, self.pin, self.pout = [], {}, {}, {}, {}, Counter(), Counter(); self.flips, self.sent, self.wm0, self.first, self.spilt, self.marks = [], 0, None, None, 0, []; self.forget()
    def forget(self):
        """Everything read goes, nodes and residues too.  Only with nothing pending (at the start, or after ``send``): what is read again is what was written."""
        assert not (self.dirty or self.touched or self.gone or self.on or self.off); self.byid, self.bykey, self.res, self.res0, self.refs, self.one, self.named, self.nin, self.nout = {}, {}, {}, {}, {}, {}, set(), {}, {}
        if len(self.flips) > 4 * BOUND: self.marks.append((self.spilt + len(self.flips) - 1, shipped(OB_WM, self.s, self.st))); self.spilt += len(self.flips); self.flips = []; self.sent = 0; STAT['spills'] += 1
        self.by_o, self.by_s, self.full_o, self.full_s, self.dir_o, self.reached, self.loaded = {}, {}, set(), set(), set(), {}, 0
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
        if new: self.full_o.add(x.id); self.full_s.add(x.id); self.res[x.id] = self.res0[x.id] = None; self.refs[x.id] = set()
        return x
    def ids(self, ids):
        miss = [i for i in dict.fromkeys(ids) if i not in self.byid]
        for c in pieces(miss):
            for r in self.ex(Q_ID, dict(st=self.st, x=c)): self.nd(r)
        for i in miss: self.byid.setdefault(i, None)
        return self.byid
    def keys(self, keys):
        fam = {}; miss = [k for k in dict.fromkeys(keys) if k not in self.bykey]
        for k in miss: fam.setdefault((k[0], k[1], k[3]), []).append(k)
        few = [k for ks in fam.values() if len(ks) < 5 for k in ks]                # a list of names per family; 4-part tuples only for a handful (TK-349 profile: 27 against 1 ms on PostgreSQL)
        for c in pieces(few, 60):
            for r in self.ex(Q_KEY, dict(st=self.st, x=c)): self.nd(r)
        for (p, t, w), ks in fam.items():
            if len(ks) >= 5:
                for c in pieces([k[2] for k in ks]):
                    for r in self.ex(Q_FAM, dict(st=self.st, p=p, t=t, w=w, x=c)): self.nd(r)
        for k in miss: self.bykey.setdefault(k, None)
        return self.bykey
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
        got = self.ex(I_NODE, [dict(store_id=self.st, predicate=p, type=t, name=n, wildcard=w, implicit=implicit, reference_count=0) for p, t, n, w in keys]).fetchall()
        for g in self.guards(): self.tell_node(g, keys)
        return [self.nd((i, *k, implicit, 0), new=True) for (i,), k in zip(got, keys)]
    def kill(self, x):
        self.byid[x.id] = None; self.bykey[x.key] = None; self.gone.append((x.id, x.key)); self.touched.pop(x.id, None)
        for g in self.guards(): self.tell_node(g, [x.key])
    def entity(self, t, n):
        for r in self.ex(Q_ENT, dict(st=self.st, t=t, n=n)).fetchall(): self.nd(r)
        return [x for k, x in list(self.bykey.items()) if x is not None and k[1] == t and k[2] == n and k[3] == '']
    # ---- closure rows
    def put(self, rows):
        by_o, by_s, dirty = self.by_o, self.by_s, self.dirty; self.loaded += len(rows); STAT['peak_read'] = max(STAT['peak_read'], self.loaded)
        for s, o, d, n, v in rows:
            at = by_o.get(o)
            if at is None: at = by_o[o] = {}
            if at.get(s) is None:
                if (s, o) in dirty: r = dirty[s, o]                                   # only after ``forget``: the pending row wins
                else: r = Row(s, o, d, n, bool(v), True)
                at[s] = r; by_s.setdefault(s, {})[o] = r
    def load_in(self, objs):
        ask = [o for o in dict.fromkeys(objs) if o not in self.full_o]
        if ask: self.put(self.store.into(ask)); self.full_o.update(ask)
    def load_out(self, subs):
        ask = [s for s in dict.fromkeys(subs) if s not in self.full_s]
        if ask: self.put(self.store.out(ask)); self.full_s.update(ask)
    def load_direct(self, objs):
        ask = [o for o in dict.fromkeys(objs) if o not in self.full_o and o not in self.dir_o]
        if ask: self.put(self.store.into(ask, direct=True)); self.dir_o.update(ask)
    def unknown(self, s, o): return s not in self.full_s and o not in self.full_o and s not in self.by_o.get(o, NOROWS)
    def load_rect(self, objs, subs):
        """The rows of ``subs`` x ``objs``: ALWAYS two lists, never a list of pairs (correction 1 of the plan's section 3)."""
        subs = [s for s in dict.fromkeys(subs) if s not in self.full_s]
        if not subs: return
        objs = [o for o in dict.fromkeys(objs) if o not in self.full_o and any(s not in self.by_o.get(o, NOROWS) for s in subs)]
        if not objs: return
        got = self.store.rect(subs, objs); self.put(got); self.loaded += len(subs) * len(objs) - len(got)      # an absent pair is remembered too
        for o in objs:
            at = self.by_o.setdefault(o, {})
            for s in subs: at.setdefault(s, None)
    def row(self, s, o): r = self.by_o.get(o, NOROWS).get(s); return r if r is not None and (r.n > 0 or 'row_stale' in SAB and r.n0 > 0) else None
    def into(self, o): self.load_in([o]); return [(s, r.n) for s, r in self.by_o.get(o, NOROWS).items() if r is not None and r.n > 0]
    def outof(self, s): self.load_out([s]); return [(o, r.n) for o, r in self.by_s.get(s, NOROWS).items() if r.n > 0]
    def direct(self, o): return [(s, r.d) for s, r in self.by_o.get(o, NOROWS).items() if r is not None and r.d > 0]
    def holding(self, objs):
        """Which of ``objs`` have an incoming direct edge now.  A node's reference count is its direct edges in and out, and the write already
        read what the object leads to, so this is arithmetic: asking the table would count edges removed in this call, or read a whole audience."""
        objs = list(dict.fromkeys(objs)); d = self.ids(objs); live = [o for o in objs if d[o] is not None and d[o].reference_count > 0]
        if 'heldread' in SAB: self.load_out(live)
        ask = [o for o in live if o not in self.full_s]; stored = dict(self.store.held(ask)) if ask else {}; mine = lambda o: self.by_s.get(o, NOROWS).values()        # not read whole (any more): summed by the database, plus what is pending
        return {o for o in live if d[o].reference_count > (stored[o] + sum(r.d - r.d0 for r in mine(o)) if o in stored else sum(r.d for r in mine(o)))}
    def change(self, s, o, dd, dn, derived=False):
        at = self.by_o.get(o)
        if at is None: at = self.by_o[o] = {}
        r = at.get(s)
        if r is None:
            r = self.dirty.get((s, o)) or Row(s, o, 0, 0, False, False); at[s] = r; self.by_s.setdefault(s, {})[o] = r
        was = r.n; r.d += dd; r.n += dn
        if (was > 0) != (r.n > 0):
            k = 1 if r.n > 0 else -1; self.pin[o] += k; self.pout[s] += k
            if o in self.nin: self.nin[o] += k
            if s in self.nout: self.nout[s] += k
        if not r.n >= r.d >= 0: raise core.InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
        if r.d == 0: r.v = False
        elif derived and dd > 0: r.v = True
        self.dirty[s, o] = r
        if (was > 0) != (r.n > 0):
            a, b = self.byid[s], self.byid[o]; self.flips.append(Flip(FAKE + self.spilt + len(self.flips), s, o, 'ADDED' if r.n > 0 else 'REMOVED', a.type, a.name, a.predicate, b.type, b.name, b.predicate))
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
    def limit(self, s, o, n):
        r = self.row(s, o); was = r.n if r else 0
        if was + n > core.MAX_PATH_COUNT: raise core.PathCountExceeded(f'path count bound exceeded: {was + n} distinct derivation paths')
    def count(self, i, sign):
        x = self.byid.get(i) or self.ids([i])[i]; x.reference_count += sign; self.touched[i] = x
        if x.reference_count < 0: raise core.InvariantViolation('reference_count would go negative')
        if x.reference_count == 0 and x.implicit and sign < 0: self.kill(x)
    def ready(self, pairs):
        """Everything the edges ``pairs`` will read, in as few statements as it takes."""
        self.load_in([s for s, _ in pairs]); self.load_out([o for _, o in pairs]); by, who, again = {}, set(), {}
        for s, o in pairs:
            subs = frozenset([s, *(a for a, _ in self.into(s))]); objs = [o, *(b for b, _ in self.outof(o))]; by.setdefault(subs, set()).update(objs); who |= subs; who.update(objs)
        for subs, objs in by.items(): again.setdefault(frozenset(objs), set()).update(subs)
        for objs, subs in again.items(): self.load_rect(objs, subs)
        self.ids(who)
    def weight(self, s, o): a, d = self.ahead(s), self.behind(o); return a * d + a + d + 1
    def prepare(self, pairs):
        """The user's edges of one write: count their sides together, and if all of it fits read it together.  What does not fit, or is refused, is not read here."""
        self.sizes([s for s, _ in pairs], [o for _, o in pairs]); w = [self.weight(*p) for p in pairs]; cap = self.idx.max_closure_fanout
        if sum(w) <= BOUND and not (cap and any(x > cap + 1 for x in w)): self.ready(pairs)
    def edges(self, pairs, sign, derived):
        if derived and all((x := self.byid.get(s)) is not None and x.person for s, _ in pairs): return self.people(pairs, sign)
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
        A, D = self.into(s), self.outof(o); region = [(a, b, x * y) for a, x in A for b, y in D] + [(s, b, y) for b, y in D] + [(a, o, x) for a, x in A]
        if any(self.unknown(a, b) for a, b, _ in region): self.load_rect([o, *(b for b, _ in D)], [s, *(a for a, _ in A)])
        self.ids([s, o]); self.apply(region, sign, (s, o, derived))
    def apply(self, region, sign, direct=None):
        """One edge's region: distinct pairs, all read.  The path limit is asked of all of them before the first is changed."""
        self.ids(i for x in region for i in x[:2])
        if sign > 0:
            for a, b, n in region: self.limit(a, b, n)
            if direct: self.limit(*direct[:2], 1)
        elif direct: self.change(*direct[:2], -1, -1)
        for a, b, n in region: self.change(a, b, 0, sign * n)
        if direct:
            s, o, derived = direct
            if sign > 0: self.change(s, o, 1, 1, derived)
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
        if sign < 0: self.load_rect([o], [s]); self.ids([s, o]); self.change(s, o, -1, -1)
        self.send(); self.forget()
        ids, paths = self.store.who(s); ids.append(s); paths.append(1)
        for i in range(0, len(ids), side):
            A = list(zip(ids[i:i + side], paths[i:i + side]))
            for D in self.stretches(o, max(1, BOUND // (2 * side))):
                region = [(a, b, x * y) for a, x in A for b, y in D if (a, b) != (s, o)]; self.bound(len(region)); self.load_rect([b for b, _ in D], [a for a, _ in A]); self.apply(region, sign)
        self.bound(1)
        if sign > 0: self.load_rect([o], [s]); self.ids([s, o]); self.limit(s, o, 1); self.change(s, o, 1, 1, derived)
        self.count(s, sign); self.count(o, sign)
    def people(self, pairs, sign):
        """``edges`` for people: nothing points at them, so no ancestors and no cycle, and one write never changes what an object leads to."""
        objs = list(dict.fromkeys(o for _, o in pairs)); self.sizes((), objs)
        if sign > 0:
            for o in objs: self.capped(0, self.behind(o))
        for part, w in self.cut(pairs, lambda p: self.behind(p[1]) + 1):
            if w > BOUND and 'nobound' not in SAB:                     # one pair by itself
                for s, o in part:
                    self.load_rect([o], [s]); r = self.row(s, o)
                    if sign < 0 and not (r and r.d): raise AdmissionRejected(f'subject_id={s} has no direct edge to object_id={o}, cannot remove nonexistent edge')
                    self.nin.setdefault(s, 0); self.wide(s, o, sign, True)
            else: self.bound(w); self.people_(part, sign)
    def people_(self, pairs, sign):
        objs = list(dict.fromkeys(o for _, o in pairs)); self.load_out(objs); D = {o: self.outof(o) for o in objs}; by, same = {}, {}
        for s, o in pairs: by.setdefault(o, []).append(s)
        for o, ss in by.items(): same.setdefault(tuple(ss), []).append(o)
        for ss, os_ in same.items(): self.load_rect([*os_, *{b for o in os_ for b, _ in D[o]}], ss)
        self.ids([*(b for ds in D.values() for b, _ in ds), *(i for p in pairs for i in p)])
        if sign > 0:                                                    # one pair can be reached through several of these edges: summed, then compared
            more = Counter()
            for s, o in pairs:
                more[s, o] += 1
                for b, n in D[o]: more[s, b] = n if 'pairlimit' in SAB else more[s, b] + n
            for (s, b), n in more.items(): self.limit(s, b, n)
        for s, o in pairs:
            if sign < 0 and not ((r := self.row(s, o)) and r.d): raise AdmissionRejected(f'subject_id={s} has no direct edge to object_id={o}, cannot remove nonexistent edge')
            self.change(s, o, sign, sign, True)
            for b, n in D[o]: self.change(s, b, 0, sign * n)
            self.count(s, sign); self.count(o, sign)
    # ---- what an object leads to, by name
    def reach(self, srcs, types, preds):
        """``{(source id, type, predicate): [names]}`` for all of them at once."""
        srcs = list(dict.fromkeys(srcs)); ask = [s for s in srcs if s not in self.full_s and any((s, t, p) not in self.reached for t in types for p in preds)]
        if ask:
            for s in ask:
                for t in types:
                    for p in preds: self.reached.setdefault((s, t, p), {})
            for s, o, name, t, p in self.store.reach(ask, sorted(types), sorted(preds)): self.reached[s, t, p][o] = name
    def names(self, src, t, p):
        if src not in self.full_s: self.reach([src], [t], [p])
        out = dict(self.reached.get((src, t, p), NOROWS)); mine = self.by_s.get(src, NOROWS)
        if src in self.full_s: self.ids(mine)
        for o, r in mine.items():
            x = self.byid.get(o)
            if 'seam_read' in SAB: continue
            if r.n == 0: out.pop(o, None)
            elif o not in out:
                if x is None: x = self.ids([o])[o]
                if x is not None and (x.type, x.predicate) == (t, p): out[o] = x.name
        return list(out.values())
    # ---- residues: (stars, neg, upos) or None; the people they name, both ways
    def residues(self, ids):
        miss = [i for i in dict.fromkeys(ids) if i not in self.res]
        for c in pieces(miss):
            for o, a, b, c2 in self.ex(Q_RES, dict(st=self.st, x=c)): self.res[o] = self.res0[o] = frozenset(tuple(x) for x in json.loads(a)), frozenset(json.loads(b)), frozenset(json.loads(c2))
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
        """The outbox rows above ``after``, sent or not."""
        if after >= FAKE or after == self.wm0:
            k = after - FAKE + 1 if after >= FAKE else 0; return self.flips[k - self.spilt:] if k >= self.spilt else Spilt(self, k)
        old = [x for x in shipped(real, self.s, self.st, after) if self.first is None or x.id <= self.first]
        return [*old, *self.flips]
    def send(self, last=False):
        """The net change as one batch.  Order: closure rows and residues before the nodes they point at are deleted."""
        STAT['send'] += 1; STAT['peak_pending'] = max(STAT['peak_pending'], len(self.dirty)); rows, self.dirty = self.dirty, {}; self.pin.clear(); self.pout.clear(); new, chg, dead = [], [], []
        if not last and self.first is None and len(self.flips) > self.sent: self.first = self.wm0 if self.wm0 is not None else shipped(OB_WM, self.s, self.st)
        for r in rows.values():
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
        if flips: bulk(self.con, tO, OUTCOLS, [(self.st, *f[1:]) for f in flips])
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
        for who, objs in names_off.items():
            for c in pieces(sorted(who), SIZE // 2):
                for d in pieces(sorted(objs), SIZE // 2): self.ex(delete(tRR).where(RR.store_id == self.st, RR.object_node_id.in_(d), RR.subject_node_id.in_(c)))
        if names_on: self.ex(insert(tRR), names_on)
OB_WM = OB.outbox_watermark
OUTCOLS = ('store_id', *Flip._fields[1:])

class Spilt:
    """The flips from position ``k`` on when some of them are only in the outbox table any more: read again a stretch at a time, on every pass over them."""
    Q = sel(tO.c.id, *(tO.c[n] for n in OUTCOLS[1:])).where(tO.c.store_id == B('st'), tO.c.id > B('after')).order_by(tO.c.id).limit(B('top'))
    def __init__(self, m, k): self.m, self.k, self.end, self.tail = m, k, m.spilt, m.flips[:]
    def __iter__(self):
        m = self.m; pos, after = max(((p, i) for p, i in [(-1, m.first), *m.marks] if p < self.k), default=(-1, m.first)); pos += 1
        while pos < self.end:
            for r in m.ex(self.Q, dict(st=m.st, after=after, top=min(5000, self.end - pos))).fetchall():
                after = r[0]
                if pos >= self.k: yield Flip(FAKE + pos, *r[1:])
                pos += 1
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
