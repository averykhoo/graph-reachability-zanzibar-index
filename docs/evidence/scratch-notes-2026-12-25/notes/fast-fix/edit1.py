import re
p='seam.py'; s=open(p).read()
def sub(a,b,n=1):
    global s
    assert s.count(a)==n,(a[:80],s.count(a)); s=s.replace(a,b)
sub("""BOUND = int(os.environ.get('SEAM_BOUND', 50_000))      # pending rows after which the overlay sends early; loaded rows: 10 times that
""","""BOUND = int(os.environ.get('SEAM_BOUND', 50_000))      # pairs one piece of work may read or change; more is cut into pieces, sent and forgotten between them (``bound``)
""")
sub("""    def into(self, objs, direct=False): return [r for c in pieces(objs) for r in self.ex(self.DIR if direct else self.IN, x=c)]
""","""    def into(self, objs, direct=False): return [r for c in pieces(objs) for r in self.ex(self.DIR if direct else self.IN, x=c)]
    COUNT = lambda far, a: sel(N.id, far, sel(func.count()).select_from(tE).where(E.store_id == B('st'), a == N.id).correlate(tN).scalar_subquery()).where(N.id.in_(many(f'x{far}')))
    SIZES = COUNT(literal_column('0'), E.object_id).union_all(COUNT(literal_column('1'), E.subject_id))
    def sizes(self, objs, subs):
        \"\"\"``[(id, side, pairs)]``: how many pairs point at each of ``objs`` (side 0) and leave each of ``subs`` (side 1), counted on the index and not read.\"\"\"
        a, b = pieces(objs), pieces(subs); return [r for i in range(max(len(a), len(b))) for r in self.ex(self.SIZES, x0=a[i] if i < len(a) else [], x1=b[i] if i < len(b) else [])]
    PAGE = [sel(far, E.indirect_edge_count).where(E.store_id == B('st'), near == B('k'), far > B('after')).order_by(far).limit(B('top')) for near, far in ((E.object_id, E.subject_id), (E.subject_id, E.object_id))]
    def page(self, k, side, after, top): return self.ex(self.PAGE[side], k=k, after=after, top=top).fetchall()        # one stretch of one side, by id
    HELD = sel(func.coalesce(func.sum(E.direct_edge_count), 0)).where(E.store_id == B('st'), E.subject_id == B('k'))
    def held(self, k): return self.ex(self.HELD, k=k).scalar()
""")
sub("event, func, and_\n","event, func, and_, literal_column\n")
sub("""Q_NAMED = sel(""","""Q_ONE = sel(N.id, sel(func.min(RR.object_node_id)).where(RR.store_id == B('st'), RR.subject_node_id == N.id, RR.object_node_id.not_in(many('off'))).correlate(tN).scalar_subquery()).where(N.id.in_(many('x')))     # one index probe a person, however many residues name them
Q_NAMED = sel(""")
sub("self.refs = {}; self.dirty = {}; self.forget()","self.refs, self.one, self.on, self.off = {}, {}, {}, {}; self.dirty = {}; self.nin, self.nout, self.pin, self.pout = {}, {}, Counter(), Counter(); self.forget()")
a=s.index("    def bound(self):"); b=s.index("    # ---- nodes\n"); s=s[:a]+'''    def bound(self, more=0):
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
'''+s[b:]
sub("""        was = r.n; r.d += dd; r.n += dn
""","""        was = r.n; r.d += dd; r.n += dn
        if (was > 0) != (r.n > 0):
            k = 1 if r.n > 0 else -1; self.pin[o] += k; self.pout[s] += k
            if o in self.nin: self.nin[o] += k
            if s in self.nout: self.nout[s] += k
""")
sub("""    def limit(self, s, o, n):
""","""    def sizes(self, objs, subs):
        \"\"\"Count, without reading them, the sides nobody read yet; pairs pending in this call are added, and later changes are counted in ``change``.\"\"\"
        a = [i for i in dict.fromkeys(objs) if i not in self.full_o and i not in self.nin]; b = [i for i in dict.fromkeys(subs) if i not in self.full_s and i not in self.nout]
        if a or b:
            for i in a: self.nin[i] = self.pin[i]
            for i in b: self.nout[i] = self.pout[i]
            for i, side, n in self.store.sizes(a, b): (self.nout if side else self.nin)[i] += n
    def ahead(self, o): return self.nin[o] if o in self.nin else len(self.into(o))
    def behind(self, s): return self.nout[s] if s in self.nout else len(self.outof(s))
    def capped(self, a, d):
        \"\"\"The fan-out limit, from the two counts: before a side or a pair is read.\"\"\"
        fan, cap, idx = a * d + a + d, self.idx.max_closure_fanout, self.idx
        if cap and fan > cap:
            if not idx._fanout_cap_suspended.on: idx._raise_closure_fanout(fan, a, d)
            core._log.warning('closure fan-out cap exceeded on a replayed row, materialised anyway: %d closure rows over the limit of %d for store %r', fan, cap, self.st)
    def limit(self, s, o, n):
""")
a=s.index("    def edges(self, pairs, sign, derived):"); b=s.index("    # ---- what an object leads to, by name\n"); s=s[:a]+'''    def weight(self, s, o): a, d = self.ahead(s), self.behind(o); return a * d + a + d + 1
    def prepare(self, pairs):
        """The user's edges of one write: count their sides together, and if all of it fits read it together.  What does not fit, or is refused, is not read here."""
        self.sizes([s for s, _ in pairs], [o for _, o in pairs]); w = [self.weight(*p) for p in pairs]; cap = self.idx.max_closure_fanout
        if sum(w) <= BOUND and not (cap and any(x > cap + 1 for x in w)): self.ready(pairs)
    def edges(self, pairs, sign, derived):
        if derived and all((x := self.byid.get(s)) is not None and x.person for s, _ in pairs): return self.people(pairs, sign)
        self.sizes([s for s, _ in pairs], [o for _, o in pairs]); cap = self.idx.max_closure_fanout if sign > 0 and not self.idx._fanout_cap_suspended.on else 0
        for part, w in self.cut(pairs, lambda p: self.weight(*p)):
            self.bound(w); self.ready([p for p in part if (x := self.weight(*p)) <= BOUND and not (cap and x > cap + 1)])
            for s, o in part: self.edge(s, o, sign, derived)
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
    def pages(self, k, side, top):
        """One side of ``k`` in stretches, ``k`` itself first (one path): asked of the tables, so only with nothing pending on it.  This edge changes no pair of its own two sides."""
        first, after = [(k, 1)], -1
        while True:
            got = self.store.page(k, side, after, top); page = [*first, *map(tuple, got)]; first = []
            if page: yield page
            if len(got) < top: return
            after = got[-1][0]
    def wide(self, s, o, sign, derived):
        """An edge whose region is larger than the bound: the same pairs, a rectangle at a time, each read, changed, sent and forgotten.  A limit on path
        counts met half way raises after part was sent, as any refusal after an earlier edge of the same write does: the caller rolls back."""
        STAT['wide'] += 1; self.bound(BOUND + 1); self.ids([s, o])
        if self.dirty: self.send(); self.forget()
        side = min(self.ahead(s) + 1, 300)
        if sign < 0: self.load_rect([o], [s]); self.change(s, o, -1, -1); self.send(); self.forget()
        for A in self.pages(s, 0, side):
            for D in self.pages(o, 1, max(1, BOUND // (2 * side))):
                region = [(a, b, x * y) for a, x in A for b, y in D if (a, b) != (s, o)]; self.bound(len(region)); self.load_rect([b for b, _ in D], [a for a, _ in A]); self.apply(region, sign)
        self.bound(1)
        if sign > 0: self.load_rect([o], [s]); self.limit(s, o, 1); self.change(s, o, 1, 1, derived)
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
        self.ids(b for ds in D.values() for b, _ in ds)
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
'''+s[b:]
sub("""        objs = list(dict.fromkeys(objs)); d = self.ids(objs); live = [o for o in objs if d[o] is not None and d[o].reference_count > 0]; self.load_out(live)
        return {o for o in live if d[o].reference_count > sum(r.d for r in self.by_s.get(o, NOROWS).values())}
""","""        objs = list(dict.fromkeys(objs)); d = self.ids(objs); live = [o for o in objs if d[o] is not None and d[o].reference_count > 0]
        big = {o for o in live if o not in self.full_s and self.nout.get(o, 0) > BOUND}; self.load_out(o for o in live if o not in big); mine = lambda o: self.by_s.get(o, NOROWS).values()
        return {o for o in live if d[o].reference_count > (self.store.held(o) + sum(r.d - r.d0 for r in mine(o)) if o in big else sum(r.d for r in mine(o)))}
""")
sub("""    def set_residue(self, o, new):
        was = self.residues([o])[o]; self.res[o] = new; a, b = (was[1] | was[2] if was else frozenset()), (new[1] | new[2] if new else frozenset())
        for i in a - b:
            if i in self.refs: self.refs[i].discard(o)
        for i in b - a:
            if i in self.refs: self.refs[i].add(o)
""","""    def mentioned(self, ids):
        \"\"\"``{person: does ANY residue name them}``, pending residues included, at one index probe a person: reading them all grows with the site.\"\"\"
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
""")
sub("""        STAT['send'] += 1; rows, self.dirty = self.dirty, {}; new""","""        STAT['send'] += 1; STAT['peak_pending'] = max(STAT['peak_pending'], len(self.dirty)); rows, self.dirty = self.dirty, {}; self.pin.clear(); self.pout.clear(); new""")
sub("""        add, off, gone, names_off, names_on = [], [], [], {}, []
""","""        add, off, gone, names_off, names_on = [], [], [], {}, []
        for i in (*self.on, *self.off): self.one.pop(i, None)
        self.on, self.off = {}, {}
""")
open(p,'w').write(s)
p='glue.py'; s=open(p).read()
sub("""    def _(self, m, i): r = m.referencing([i])[i]; d = m.ids(r); return any(d[o] is not None for o in r)
""","""    def _(self, m, i): return m.mentioned([i])[i]                       # an object with a residue is never deleted, so any will do
""")
sub("lambda self, m, i: bool(m.referencing([i])[i])","lambda self, m, i: m.mentioned([i])[i]")
sub("rest = [x for x in rest if m.res[x.id] is None]; m.referencing([x.id for x in rest])","rest = [x for x in rest if m.res[x.id] is None]; said = m.mentioned([x.id for x in rest])")
sub("        if m.refs[x.id]: self._gc_public_node","        if said[x.id]: self._gc_public_node")
sub("        m.ready([(d[a].id, d[b].id) for","        m.prepare([(d[a].id, d[b].id) for")
sub("m = ov(self.idx); tainted = self.compiled.tainted; ks = sorted(ks); m.bound(); structure(self, m, ks);","m = ov(self.idx); tainted = self.compiled.tainted; ks = sorted(ks); structure(self, m, ks);")
sub("class Lean:\n",'''def cut(self, ks, keys):
    """The keys of one stratum (or of one depth of a component) in pieces that each read at most the bound.  They do not read each other, and the shipped
    loop writes each before it reads the next, so any cut is right.  Named people: names times operands.  Everyone: the operands' sides, counted when there are many."""
    m = ov(self.idx); ks = sorted(ks)
    for some in pieces(ks, 2000):
        m.bound(); structure(self, m, some); ops = {k: operands(self, k) | {k} for k in some}; every = [k for k in some if keys[k] is None]; size = {}
        if len(every) > FEW:
            at = {x: (x[1], x[0], x[2], '') for k in every for x in ops[k]}; d = m.keys(at.values()); have = {x: d[a].id for x, a in at.items() if d[a] is not None}; m.sizes(have.values(), ()); size = {x: m.ahead(i) for x, i in have.items()}
        for part, w in m.cut(some, lambda k: sum(size.get(x, 0) for x in ops[k]) if keys[k] is None else len(ops[k]) * (len(keys[k]) + len(self.subject_shapes))): yield part, w
def stage(self, ks, keys):
    """The stratum loop asks for a whole stratum before its first key; here only the first piece is read, and ``step`` reads the next when a key of it comes up."""
    self._stage, self._here = cut(self, ks, keys), set(); self._keys = keys
def step(self, k):
    while self.__dict__.get('_stage') is not None and k not in self._here:
        part = next(self._stage, None)
        if part is None: self._stage = None; return
        self._drain(); ov(self.idx).bound(part[1]); prefetch(self, part[0], self._keys); self._here = set(part[0])
class Lean:
''')
sub("from seam import RI,","from seam import pieces, RI,")
sub("step3.prefetch, step3.gc_many = batch, prefetch, gc_many","step3.prefetch, step3.gc_many = batch, stage, gc_many")
sub("""            if plain_:
                prefetch(self, plain_, plain_)
                for k in sorted(plain_): self.reconcile(*k) if plain_[k] is None else self.reconcile_subjects(*k, plain_[k])
                self._drain()
""","""            for part, w in cut(self, plain_, plain_):
                m.bound(w); prefetch(self, part, plain_)
                for k in part: self.reconcile(*k) if plain_[k] is None else self.reconcile_subjects(*k, plain_[k])
                self._drain()
""")
sub("    STAT['cycles'] += 1; ks = sorted(part)\n","    STAT['cycles'] += 1; ks = sorted(part); m.bound()\n")
sub("    for n in ('run_cascade', 'reconcile', 'reconcile_subjects', 'reconcile_subject'): as_call(DP, n, call)\n","""    for n in ('run_cascade', 'reconcile', 'reconcile_subjects', 'reconcile_subject'): as_call(DP, n, call)
    for n in ('reconcile', 'reconcile_subjects'):
        def staged(self, t, rel, name, *a, real=getattr(DP, n)): step(self, (t, rel, name)); return real(self, t, rel, name, *a)
        staged.__name__ = n; setattr(DP, n, staged)
""")
open(p,'w').write(s)
p='packed.py'; s=open(p).read()
sub("    def write(self, new, changed, dead):\n        for T, sh","""    def sizes(self, objs, subs): return [(i, side, n) for side, ids in ((0, objs), (1, subs)) for i, n in Counter(r[1 - side] for r in (self.out(ids) if side else self.into(ids))).items()]
    def page(self, k, side, after, top): return sorted((r[side], r[3]) for r in (self.out([k]) if side else self.into([k])) if r[side] > after)[:top]
    def held(self, k): return sum(r[2] for r in self.out([k]))
    def write(self, new, changed, dead):
        for T, sh""")
sub('import json\n','import json\nfrom collections import Counter\n')
sub("for n in ('into', 'out', 'rect', 'reach'):","for n in ('into', 'out', 'rect', 'reach', 'page'):")
open(p,'w').write(s)
