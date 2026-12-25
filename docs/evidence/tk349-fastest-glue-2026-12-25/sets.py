"""Private prototype: the evaluation of one relation for many objects and many people at once, by set algebra along the longer side.
Few people and many objects: for each person the set of OBJECTS that admit them (``across``).  Few objects and many people: for each object the set of PEOPLE
it admits (``down``).  Both walk the compiled plan with union, intersection and difference; only the leaves know which side is held.
What the plan reads is DECLARED first (``Frame.reads``) and read together; then the seam is closed (``Overlay.closed``) and an operand that was not read raises
``UndeclaredRead``: an answer is never made from a row nobody looked for."""
from seam import SAB, STAT, NONE, NOROWS, UndeclaredRead
from zanzibar.schema.boolean import PClosureLeaf, PDerivedComputed, PDerivedUserset, PDerivedTTU, PUnion, PIntersection, PExclusion, LeafFamily
EMPTY = frozenset()
def nobody(what):
    if 'blind' not in SAB: raise UndeclaredRead(what)
    STAT['sabotaged'] += 1                                              # sabotage: whatever was not read is answered as empty
def key_of(n):
    if isinstance(n, PClosureLeaf): return 'closure', n.predicate
    if isinstance(n, PDerivedComputed): return 'computed', n.relation
    if isinstance(n, PDerivedUserset): return 'userset', n.predicate, n.subject_type, n.subject_predicate
    return 'ttu', n.target_rel, n.tupleset_rel, n.parent_types
def compiled(n):
    """The plan as set algebra over whatever the leaves return.  A result may be shared between leaves: no caller changes one."""
    if isinstance(n, PUnion):
        fs = [compiled(c) for c in n.children]
        def union(g):
            out = fs[0](g)
            for f in fs[1:]: out = out | f(g)
            return out
        return union
    if isinstance(n, PIntersection):
        fs = [compiled(c) for c in n.children]
        def both(g):
            out = fs[0](g)
            for f in fs[1:]:
                if not out: break
                out = out & f(g)
            return out
        return both
    if isinstance(n, PExclusion):
        a, b = compiled(n.base), compiled(n.subtract)
        def but(g): x = a(g); return x - b(g) if x and 'nobut' not in SAB else x
        return but
    k = key_of(n); return lambda g: g(k)
PLANS = {}
def plan_fn(plan):
    got = PLANS.get(id(plan))
    if got is None or got[0] is not plan: got = PLANS[id(plan)] = plan, compiled(plan.tree)
    return got[1]
def check_tables(self):
    """Every relation a plan reads must be one whose changes are handed on to that plan; otherwise its answer would go stale unseen.  Asked once a schema."""
    c = self.compiled; declared = self.widx._declared_keys()
    for (t, rel), plan in c.plans.items():
        def need(ok, what):
            if not ok: raise UndeclaredRead(f'{t}#{rel} reads {what}, and no table hands a change of it on to {t}#{rel}')
        for n in plan.leaf_nodes:
            k = key_of(n); told = lambda at, via: any(e.dependent == (t, rel) and e.via == via for e in c.dependents.get(at, ()))
            if k[0] == 'closure': f = c.namespace.get((t, k[1])); need(isinstance(f, LeafFamily) and f.owner_relation == rel, f'{t}#{k[1]}')
            elif k[0] == 'computed': need(told((t, k[1]), 'computed') if (t, k[1]) in c.tainted else any(e.dependent == (t, rel) and e.via == 'computed' for e in c.target_feeders.get((t, k[1]), ())), f'{t}#{k[1]}')      # the second: by reference, a plan reads the ordinary relation itself
            elif k[0] == 'userset': f = c.namespace.get((t, k[1])); need(told(k[2:], 'userset') and isinstance(f, LeafFamily) and f.owner_relation == rel, f'{k[2]}#{k[3]}')
            else:
                need(any(e.dependent == (t, rel) for e in c.tupleset_feeders.get((t, k[2]), ())), f'{t}#{k[2]}')
                for a in k[3]:                                         # a parent type without that relation has nobody in it: nothing to hand on
                    if (a, k[1]) in c.tainted: need(told((a, k[1]), 'ttu'), f'{a}#{k[1]}')
                    elif (a, k[1]) in declared: need(any(e.dependent == (t, rel) for e in c.target_feeders.get((a, k[1]), ())), f'{a}#{k[1]}')
def stored(self, m, t, asks):
    """The stored parents and grants of many objects of one type, read together and kept until the seam forgets: ``asks`` {leaf relation: names}."""
    ks = [(p, t, n, '') for p, ns in asks.items() for n in ns if n not in m.memo.setdefault(('stored', t, p), {})]
    if not ks: return
    d = m.keys(ks); m.load_direct([x.id for k in ks if (x := d[k]) is not None]); m.ids(s for k in ks if d[k] is not None for s, _ in m.direct(d[k].id))
    for k in ks:
        x = d[k]; m.memo['stored', t, k[0]][k[2]] = [] if x is None else [y for s, _ in m.direct(x.id) if (y := m.byid[s]) is not None]
class Leaf:
    """One leaf of a plan for the objects of a frame.  ``of``: {object: its operands [(type, relation, name)]}, None when every object has exactly one, itself.  ``stars``: {object: types of a stored ``T:*`` parent}."""
    __slots__ = 'key fam of stars plain derived back free exact'.split()
class Frame:
    """The objects ``names`` of one relation and what its plan reads for them."""
    def __init__(self, self_, m, t, rel, names):
        self.p, self.m, self.t, self.rel, self.names, self.plan = self_, m, t, rel, names, self_.compiled.plans[t, rel]; self.tainted = self_.compiled.tainted; self.leaves = {}; self.reads = {(t, rel): set(names)}; self.const = 1; many = []
        for n in self.plan.leaf_nodes:
            k = key_of(n)
            if k in self.leaves: continue
            f = self.leaves[k] = Leaf(); f.key, f.of, f.stars, f.fam = k, None, {}, None
            if k[0] in ('closure', 'computed'):
                f.fam = t, k[1]; self.const += 1
                if not ('undeclared' in SAB and k[0] == 'computed'): self.reads.setdefault(f.fam, set()).update(names)
                else: STAT['sabotaged'] += 1
                continue
            at = m.memo['stored', t, k[1] if k[0] == 'userset' else k[2]]; f.of = {}
            if k[0] == 'userset':
                for n_ in names:
                    f.of[n_] = xs = [(k[2], k[3], y.name) for y in at[n_] if y.wildcard == '' and y.type == k[2] and y.predicate == k[3]]
            else:
                live = {}
                for n_ in names:
                    f.of[n_] = xs = [(y.type, k[1], y.name) for y in at[n_] if y.predicate == '...' and y.wildcard == '' and y.type in k[3]]
                    st = [y.type for y in at[n_] if y.predicate == '...' and y.wildcard == 'any' and y.type in k[3]]
                    if st:
                        f.stars[n_] = st
                        for a in st:
                            if a not in live: live[a] = self_._instances_of_type(a)
                            xs += [(a, k[1], x) for x in live[a]]
                        f.of[n_] = list(dict.fromkeys(xs))
            if 'oneparent' in SAB:
                for n_ in names: f.of[n_] = f.of[n_][:1]
            for xs in f.of.values():
                for a, r, x in xs: self.reads.setdefault((a, r), set()).add(x)
            many.append(f)
        self.many = many
    def weight(self, n): return self.const + sum(len(f.of[n]) for f in self.many)
    def operands(self, n): return [(*f.fam, n) if f.of is None else x for f in self.leaves.values() for x in ([None] if f.of is None else f.of[n])]
    def resolve(self):
        """Nodes and residues are in memory now: ids instead of names.  ``plain`` and ``derived``: {operand id: the objects that read it}; ``back``: {object: operand ids}."""
        m = self.m; fam = m.fam; look = {}
        own = fam.get((self.rel, self.t), NOROWS); self.own = {}
        for n in self.names:
            x = own.get(n, 0)
            if x == 0: x = nobody(f'{self.t}#{self.rel}: {n} was not looked up')
            if x is not None: self.own[x.id] = n
        self.idof = {n: i for i, n in self.own.items()}
        self.res = {n: r for i, n in self.own.items() if (r := m.res[i]) is not None}
        for f in self.leaves.values():
            f.plain, f.derived, f.back, f.free, f.exact = {}, {}, None, {}, {}
            if f.of is None:
                at = fam.get((f.fam[1], f.fam[0]), NOROWS); to = f.derived if f.fam in self.tainted else f.plain
                for n in self.names:
                    x = at.get(n, 0)
                    if x == 0: x = nobody(f'{self.t}#{self.rel} reads {f.fam} of {n}: not looked up')
                    if x is not None: to[x.id] = n
            else:
                f.back = {}
                for n, xs in f.of.items():
                    ids = f.back[n] = []
                    for a, r, x in xs:
                        i = look.get((a, r, x), 0)
                        if i == 0:
                            y = fam.get((r, a), NOROWS).get(x, 0)
                            if y == 0: y = nobody(f'{self.t}#{self.rel} reads {(a, r, x)}: not looked up')
                            i = look[a, r, x] = None if y is None else y.id
                        if i is not None: ids.append(i); (f.derived if (a, r) in self.tainted else f.plain).setdefault(i, []).append(n)
        return self
    def ids(self):
        fam = self.m.fam; out = []
        for (t, r), xs in self.reads.items():
            if 'unread' in SAB and (t, r) != (self.t, self.rel): STAT['sabotaged'] += 1; continue
            at = fam[r, t]; out += [x.id for n in xs if (x := at[n]) is not None]
        return out
    # ---- what stars give at one leaf, for one shape of subject: the objects it covers without exception, and those with exceptions
    def starred(self, f, shape):
        got = f.free.get(shape)
        if got is None:
            m = self.m; one = f.of is None; free, but = set(), []; z = m.star(shape) if shape in self.p.subject_shapes else None
            if z is not None and f.plain:
                m.must(f.plain, (z,)); rows = m.by_s.get(z, NOROWS)
                for o in f.plain.keys() & rows.keys():
                    if rows[o].n > 0: free.add(f.plain[o]) if one else free.update(f.plain[o])
            for o, ns in f.derived.items():
                r = m.res.get(o, 0)
                if r == 0: r = nobody(f'the residue of node {o} was not read')
                if r is not None and shape in r[0]:
                    if r[1] and 'negignored' not in SAB: but.append((r[1], (ns,) if one else ns))
                    else: free.add(ns) if one else free.update(ns)
            got = f.free[shape] = free, but
        return got
    # ---- a person at a time: sets of objects
    def across(self, i, shape):
        m = self.m; rows = (m.by_o if 'side' in SAB else m.by_s).get(i, NOROWS)
        if 'row_stale' in SAB: rows = {o: Was(r) for o, r in rows.items()}
        def leaf(k):
            f = self.leaves[k]; out = set()
            for at in (f.plain, f.derived):
                hit = at.keys() & rows.keys()
                if not hit: continue
                if f.of is None: out.update([at[o] for o in hit if rows[o].n > 0])
                else:
                    for o in hit:
                        if rows[o].n > 0: out.update(at[o])
            free, but = self.starred(f, shape)
            if free: out |= free
            for neg, ns in but:
                if i not in neg: out.update(ns)
            return out
        return plan_fn(self.plan)(leaf)
    # ---- an object at a time: sets of people.  ``U``: {shape: the ids asked about}, ``every`` their union
    def members(self, o, every, memo):
        got = memo.get(o)
        if got is None:
            at = self.m.by_o.get(o, NOROWS)
            if 'row_stale' in SAB: at = {s: Was(r) for s, r in at.items()}
            got = memo[o] = {s for s in at.keys() & every if at[s].n > 0}
        return got
    def down(self, n, U, every, memo):
        m = self.m
        def leaf(k):
            f = self.leaves[k]; ids = self.at(f, n)
            if len(ids) == 1 and ids[0] in f.plain: out = self.members(ids[0], every, memo)
            else: out = set().union(*(self.members(o, every, memo) for o in ids))
            for shape, who in U.items():
                if who <= out: continue
                z = m.star(shape) if shape in self.p.subject_shapes else None
                for o in ids:
                    if o in f.derived:
                        r = m.res.get(o, 0)
                        if r == 0: r = nobody(f'the residue of node {o} was not read')
                        if r is not None and shape in r[0]: out = out | (who - r[1] if r[1] and 'negignored' not in SAB else who)
                    elif z is not None and (r := m.by_o.get(o, NOROWS).get(z)) is not None and r.n > 0: out = out | who
            return out
        return plan_fn(self.plan)(leaf)
    def at(self, f, n):
        """The operand ids of one object at one leaf."""
        if f.back is None:
            x = self.m.fam[f.fam[1], f.fam[0]][n] if 'blind' not in SAB else self.m.fam.get((f.fam[1], f.fam[0]), NOROWS).get(n); return () if x is None else (x.id,)
        return f.back[n]
    def star_shapes(self, n):
        """The star fold of one object."""
        m = self.m; shapes = [(s, z) for s in self.p.subject_shapes if (z := m.star(s)) is not None]
        def leaf(k):
            f = self.leaves[k]; out = {(a, k[1]) for a in f.stars.get(n, ())}
            for o in self.at(f, n):
                if o in f.derived:
                    r = m.res.get(o) if 'blind' in SAB else m.res[o]
                    if r is not None: out |= r[0]
                else:
                    at = m.by_o.get(o, NOROWS); out |= {s for s, z in shapes if (r := at.get(z)) is not None and r.n > 0}
            return out
        return plan_fn(self.plan)(leaf)
    # ---- a userset, by itself: it is named by grants and parents, and never holds a derived edge
    def one(self, n, s, y):
        m = self.m; shape = s[1], s[0]
        def leaf(k):
            f = self.leaves[k]
            if k[0] == 'userset' and shape == k[2:] or k[0] == 'ttu' and s[0] == k[1]:
                if s[1] in f.stars.get(n, ()) or (s[1], s[0], s[2]) in f.of[n]: return HERE
            z = m.star(shape) if shape in self.p.subject_shapes else None
            for o in self.at(f, n):
                if o in f.derived:
                    r = m.res.get(o) if 'blind' in SAB else m.res[o]
                    if r is None: continue
                    if y is not None and y.id in r[2] or shape in r[0] and (y is None or y.id not in r[1]): return HERE
                    continue
                at = m.by_o.get(o, NOROWS)
                for i in (y.id if y is not None else None, z):
                    if i is not None:
                        m.must((o,), (i,))
                        if (r := at.get(i)) is not None and r.n > 0: return HERE
            return EMPTY
        return bool(plan_fn(self.plan)(leaf))
HERE = frozenset('x')
class Was:                                                              # sabotage: a row removed in this call still counts
    def __init__(self, r): self.n = max(r.n, r.n0)
