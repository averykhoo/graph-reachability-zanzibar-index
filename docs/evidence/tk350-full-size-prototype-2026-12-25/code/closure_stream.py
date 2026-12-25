"""Prototype streaming closure builder (TK-28, TK-350): integer ids, one subject set per object node.

Copied from docs/evidence/tk350-full-size-plan-2026-12-25/sb.py (its tests: that folder's README and
docs/evidence/full-size-studies-2026-12-25); here the sink also hears when an object is complete, and numbers
the nodes itself (benchmarks/closure_sets.py::SetSink). Outside the package on purpose.
"""
from array import array
from collections import defaultdict
from bisect import bisect_right
from pyroaring import BitMap
from zanzibar.schema import Entity, RelationalTriple
from zanzibar.schema.boolean import (PClosureLeaf, PDerivedComputed, PDerivedTTU, PDerivedUserset,
                                     PExclusion, PIntersection, PUnion)

EMPTY = BitMap()
CHUNK_BITS = 16
MAX_PATH = 2**31 - 1


class Unsupported(Exception):
    pass


# ---- set algebra that hands back an operand unchanged when it can (so equal audiences stay ONE object) ----
def U(a, b):
    if a is b or not b:
        return a
    if not a or a.issubset(b):
        return b
    if b.issubset(a):
        return a
    return a | b


def I(a, b):
    if a is b:
        return a
    if not a or not b:
        return EMPTY
    r = a & b
    n = len(r)
    if n == len(a):
        return a
    if n == len(b):
        return b
    return r


def D(a, b):
    if not a or not b or a.isdisjoint(b):
        return a
    return a - b


# ---- exact path counts, bit-sliced: count(s) = sum of 2**i over the planes i that hold s ----
def add_planes(x, y):
    """x + y; planes are never mutated."""
    if not x:
        return y
    if not y:
        return x
    if len(x) == 1 and len(y) == 1 and x[0].isdisjoint(y[0]):
        return (x[0] | y[0],)
    out, carry = [], EMPTY
    for i in range(max(len(x), len(y))):
        a = x[i] if i < len(x) else EMPTY
        b = y[i] if i < len(y) else EMPTY
        ab = a ^ b
        out.append(ab ^ carry)
        carry = (a & b) | (ab & carry)
    if carry:
        out.append(carry)
    return tuple(out)


def mul_planes(x, m):
    out, sh = (), 0
    while m:
        if m & 1:
            out = add_planes(out, (EMPTY,) * sh + x)
        m >>= 1
        sh += 1
    return out


def exist(planes):
    if len(planes) == 1:
        return planes[0]
    return BitMap.union(*planes)


class Builder:
    def __init__(self, ruleset, schema_info, sink, order='lifo', progress=None):
        self.rs, self.si, self.sink = ruleset, schema_info, sink
        self.compiled = ruleset.compiled
        self.plans = self.compiled.plans if self.compiled else {}
        self.progress = progress
        self.st = defaultdict(int)

    # -- load: names to ints, facts to (route, subject entity, object entity) -------------------
    def load(self, rows):
        types, ents, names, etype = {}, {}, [], array('h')
        def ent(t, n):
            k = types.get(t)
            if k is None:
                k = types[t] = len(types); ents[k] = {}; 
            d = ents[k]
            e = d.get(n)
            if e is None:
                e = d[n] = len(names); names.append(n); etype.append(k)
            return e
        routes, rlist = {}, []
        f_r, f_s, f_o = array('H'), array('i'), array('i')
        for sp, st, sn, rel, ot, on in rows:
            k = (sp, st, sn == '*', rel, ot, on == '*')
            r = routes.get(k)
            if r is None:
                r = routes[k] = len(rlist); rlist.append((k, self._route(k)))
            f_r.append(r); f_s.append(ent(st, sn) if sn != '*' else -1 - types.setdefault(st, self._newtype(types, ents)))
            f_o.append(ent(ot, on) if on != '*' else -1 - types.setdefault(ot, self._newtype(types, ents)))
        self.types = types; self.tname = [None] * len(types)
        for t, i in types.items():
            self.tname[i] = t
        self.names, self.etype, self.rlist = names, etype, rlist
        self.f = (f_r, f_s, f_o)
        del ents
        self.st['facts'] = len(f_r); self.st['entities'] = len(names)

    @staticmethod
    def _newtype(types, ents):
        ents.setdefault(len(types), {})
        return len(types)

    def _route(self, k):
        sp, st, sstar, rel, ot, ostar = k
        t = RelationalTriple(Entity(st, '*' if sstar else 's'), rel, Entity(ot, '*' if ostar else 'o'),
                             Ellipsis if sp == '...' else sp)
        out = []
        for d in self.rs.apply(t):
            p = d.subject_predicate
            p = '...' if (p is Ellipsis or p is None) else p
            out.append((p, d.relation))
            assert d.subject.type == st and d.object.type == ot
            if sstar and (st, p) not in self.si.subject_wildcard_shapes:
                raise ValueError(f'subject wildcard {st}:*#{p} not declared')
            if ostar and (ot, d.relation) not in self.si.object_wildcard_shapes:
                raise ValueError(f'object wildcard {ot}:*#{d.relation} not declared')
        return tuple(out)

    # -- order: entity graph, topological, last-in first-out so that a parent's children follow it ---
    def plan(self):
        f_r, f_s, f_o = self.f
        n = len(self.names); nt = len(self.types)
        si = self.si
        # pseudo entities: per type, ALL (object star), ANY (subject star), INST (all instances of a type)
        self.P_ALL, self.P_ANY, self.P_INST = n, n + nt, n + 2 * nt
        N = n + 3 * nt
        self.any_shapes = defaultdict(list); self.all_shapes = defaultdict(list)
        for (t, p) in si.bridged_in_shapes:
            if t in self.types: self.any_shapes[self.types[t]].append(p)
        for (t, p) in si.bridged_out_shapes:
            if t in self.types: self.all_shapes[self.types[t]].append(p)
        star_ts = set()
        for plan in self.plans.values():
            for nd in plan.leaf_nodes:
                if isinstance(nd, PDerivedTTU):
                    star_ts.add((plan.key[0], nd.tupleset_rel))
        inst_used = [False] * nt
        edges_extra = []
        # out-degree / in-degree of the fact graph
        outd = array('i', bytes(4 * (N + 1))); indeg = array('i', bytes(4 * N)); facts_of = array('i', bytes(4 * (N + 1)))
        src = array('i', bytes(4 * len(f_r))); dst = array('i', bytes(4 * len(f_r)))
        for i in range(len(f_r)):
            s, o = f_s[i], f_o[i]
            if s < 0:
                k = self.rlist[f_r[i]][0]
                t = -1 - s
                if (k[4], k[3]) in star_ts and k[0] == '...':
                    inst_used[t] = True
                    edges_extra.append((self.P_INST + t, o if o >= 0 else self.P_ALL - 1 - o))
                s = self.P_ANY + t
            if o < 0:
                o = self.P_ALL - 1 - o
            src[i] = s; dst[i] = o
            outd[s] += 1; indeg[o] += 1; facts_of[o] += 1
        for e in range(n):
            t = self.etype[e]
            if self.any_shapes.get(t): edges_extra.append((e, self.P_ANY + t))
            if self.all_shapes.get(t): edges_extra.append((self.P_ALL + t, e))
            if inst_used[t]: edges_extra.append((e, self.P_INST + t))
        for s, o in edges_extra:
            outd[s] += 1; indeg[o] += 1
        # CSR by source (out) and by object (facts)
        start = array('i', bytes(4 * (N + 1))); acc = 0
        for v in range(N):
            start[v] = acc; acc += outd[v]
        start[N] = acc
        pos = array('i', start); adj = array('i', bytes(4 * acc))
        for i in range(len(src)):
            s = src[i]; adj[pos[s]] = dst[i]; pos[s] += 1
        for s, o in edges_extra:
            adj[pos[s]] = o; pos[s] += 1
        fstart = array('i', bytes(4 * (N + 1))); acc = 0
        for v in range(N):
            fstart[v] = acc; acc += facts_of[v]
        fstart[N] = acc
        pos = array('i', fstart); fidx = array('i', bytes(4 * acc))
        for i in range(len(dst)):
            o = dst[i]; fidx[pos[o]] = i; pos[o] += 1
        del pos, src, dst
        self.uses = outd        # dependents not yet built, per entity
        self.fstart, self.fidx = fstart, fidx
        self.adj, self.astart = adj, start
        # sources: plain subjects first, those with many dependents last
        order = array('i'); groups = {}
        stack = sorted((v for v in range(N) if indeg[v] == 0), key=lambda v: (start[v + 1] - start[v] > 0, -v))
        def drain():
            while stack:
                v = stack.pop(); order.append(v)
                for j in range(start[v], start[v + 1]):
                    o = adj[j]; indeg[o] -= 1
                    if indeg[o] == 0: stack.append(o)
        drain()
        if len(order) < N:
            done = bytearray(N)
            for v in order: done[v] = 1
            for comp in self._sccs([v for v in range(N) if not done[v]], done):
                if len(comp) == 1:
                    order.append(comp[0])
                    v = comp[0]
                    if any(adj[j] == v for j in range(start[v], start[v + 1])): groups[v] = comp
                else:
                    groups[comp[0]] = comp; order.append(comp[0])
            self.st['entity_groups'] = len(groups); self.st['largest_group'] = max((len(c) for c in groups.values()), default=0)
        self.order, self.groups = order, groups
        self.star_ts = star_ts

    def _sccs(self, vs, done):
        """Tarjan, iterative, over the entities left by the plain order; yields sources first."""
        adj, start = self.adj, self.astart
        idx, low, on, st, out, c = {}, {}, set(), [], [], 0
        for root in vs:
            if root in idx: continue
            work = [(root, start[root])]; idx[root] = low[root] = c; c += 1; st.append(root); on.add(root)
            while work:
                v, j = work[-1]
                if j < start[v + 1]:
                    work[-1] = (v, j + 1); w = adj[j]
                    if done[w]: continue
                    if w not in idx:
                        idx[w] = low[w] = c; c += 1; st.append(w); on.add(w); work.append((w, start[w]))
                    elif w in on: low[v] = min(low[v], idx[w])
                else:
                    work.pop()
                    if work: low[work[-1][0]] = min(low[work[-1][0]], low[v])
                    if low[v] == idx[v]:
                        comp = []
                        while True:
                            w = st.pop(); on.discard(w); comp.append(w)
                            if w == v: break
                        out.append(comp)
        return reversed(out)

    # -- ids: wildcard nodes first, then one range per (type, predicate), objects in build order ---
    def layout(self):
        n = len(self.names); nt = len(self.types); si = self.si
        self.ordinal = array('i', bytes(4 * n)); cnt = [0] * nt
        for v in self.order:
            for e in (self.groups.get(v) or (v,)):
                if e < n:
                    t = self.etype[e]; self.ordinal[e] = cnt[t]; cnt[t] += 1
        self.cnt = cnt
        fams = set()
        for k, outs in self.rlist:
            sp, st, ss, rel, ot, os_ = k
            for p, r in outs:
                fams.add((st, p)); fams.add((ot, r))
        for f in si.bridged_out_shapes | si.bridged_in_shapes: fams.add(f)
        for plan in self.plans.values():
            t = plan.key[0]; fams.add(plan.key)
            for spec, nd in zip(plan.leaves, plan.leaf_nodes):
                if isinstance(nd, PDerivedTTU):
                    for pt in nd.parent_types: fams.add((pt, nd.target_rel))
        fams = sorted((f for f in fams if f[0] in self.types), key=lambda f: (self.types[f[0]], f[1]))
        self.w_any, self.w_all, self.wkey = {}, {}, {}
        nid = 1
        shapes = set(si.subject_wildcard_shapes)
        for plan in self.plans.values():
            for nd in plan.leaf_nodes:
                if isinstance(nd, PDerivedTTU): shapes |= {(pt, nd.target_rel) for pt in nd.parent_types}
        for (t, p) in sorted(shapes):
            self.w_any[(t, p)] = nid; self.wkey[nid] = (p, t, '*', 'any'); nid += 1
        wa = nid
        for (t, p) in sorted(si.object_wildcard_shapes):
            self.w_all[(t, p)] = nid; self.wkey[nid] = (p, t, '*', 'all'); nid += 1
        self.WANY = BitMap(range(1, wa)); self.WALL = BitMap(range(wa, nid)); self.WSPAN = nid
        self.base = {}; self.fam_at = []; self.fam_keys = []
        half = 1 << (CHUNK_BITS - 1)
        for f in sorted(fams, key=lambda f: cnt[self.types[f[0]]]):
            c = cnt[self.types[f[0]]]
            if c >= half: nid = ((nid >> CHUNK_BITS) + 1) << CHUNK_BITS
            self.base[f] = nid; self.fam_at.append(nid); self.fam_keys.append(f); nid += c
        self.max_id = nid
        if nid >= 1 << 32: raise Unsupported('more than 2**32 node ids')
        self.BARE = BitMap(); self.USET = BitMap()
        for f, b in self.base.items():
            (self.BARE if f[1] == '...' else self.USET).add_range(b, b + cnt[self.types[f[0]]])
        self.exists = BitMap(); self.explicit = BitMap()
        self.out_rc = {}
        # A star stands for the WHOLE id range of its shape. A name no operand mentions gets the same
        # answer as the star itself, so it can never end up listed on its own.
        self.uni = {w: self._range(f) for f, w in self.w_any.items()}
        for u in self.uni.values(): u.run_optimize()
        # bridged shapes ([T:*#p] and object stars) need every one of their nodes known up front
        br = set(si.bridged_in_shapes) | set(si.bridged_out_shapes)
        if br:
            f_r, f_s, f_o = self.f; ordn = self.ordinal
            for i in range(len(f_r)):
                k, outs = self.rlist[f_r[i]]
                for p, r in outs:
                    if not k[2] and (k[1], p) in br: self.exists.add(self.base[(k[1], p)] + ordn[f_s[i]])
                    if not k[5] and (k[4], r) in br: self.exists.add(self.base[(k[4], r)] + ordn[f_o[i]])
            for f in si.crossable_shapes: self.exists |= self._range(f)
            self.bridged = [self._range(f) for f in br]; self.pre = [r & self.exists for r in self.bridged]
        else: self.bridged = self.pre = []
        # what a finished object must leave behind for later ones
        keep = defaultdict(set)
        for k, outs in self.rlist:
            for p, _ in outs:
                if p != '...': keep[k[1]].add(p)
        for (t, p) in si.bridged_in_shapes:
            if t in self.types: keep[t].add(p)          # read by the shape's own star node
        self.keepS = {self.types[t]: [(self.base[(t, p)]) for p in ps] for t, ps in keep.items()}
        keepM = defaultdict(set)
        for plan in self.plans.values():
            for nd in plan.leaf_nodes:
                if isinstance(nd, PDerivedTTU):
                    for pt in nd.parent_types: keepM[pt].add(nd.target_rel)
                elif isinstance(nd, PDerivedUserset): keepM[nd.subject_type].add(nd.subject_predicate)
        self.keepM = {self.types[t]: {p: self.base[(t, p)] for p in ps} for t, ps in keepM.items() if t in self.types}
        self.keepSp = {self.types[t]: ps for t, ps in keep.items()}
        self.S = {}      # node id -> planes of (itself + everything that reaches it), only if anything does
        self.M = {}      # node id -> members as a plan sees them (derived or plain target)
        self.star_cache = {}
        self.routes = []
        for k, outs in self.rlist:
            sp, st, ss, rel, ot, os_ = k
            self.routes.append((rel, sp == '...', self.types[st], ss, tuple(
                (r, self.w_any[(st, p)] if ss else self.base[(st, p)]) for p, r in outs)))
        # plans per type, in stratum order, compiled to set evaluators
        self.tplans = defaultdict(list)
        if self.compiled:
            for stratum in self.compiled.strata:
                for key in stratum:
                    if key[0] in self.types:
                        self.tplans[self.types[key[0]]].append((key[1], self.compiled.plans[key], self._compile(self.compiled.plans[key].tree, key[0])))
        for key in self.plans:
            for sh in si.object_wildcard_shapes:
                if sh == key or sh[0] == key[0] and sh[1].startswith(key[1] + '.'): raise Unsupported('object wildcard on a boolean relation')
        self.tainted = self.compiled.tainted if self.compiled else frozenset()

    def _range(self, f):
        r = BitMap()
        if f in self.base: r.add_range(self.base[f], self.base[f] + self.cnt[self.types[f[0]]])
        return r

    def key_of(self, nid):
        if nid < self.WSPAN: return self.wkey[nid]
        i = bisect_right(self.fam_at, nid) - 1
        t, p = self.fam_keys[i]
        return (p, t, self._ordname(self.types[t], nid - self.fam_at[i]), '')

    def _ordname(self, t, o):
        if not hasattr(self, '_byord'):
            self._byord = [[None] * c for c in self.cnt]
            for e, nm in enumerate(self.names): self._byord[self.etype[e]][self.ordinal[e]] = nm
        return self._byord[t][o]

    # -- plan trees to set evaluators; ctx is the object being built ---------------------------------
    def _compile(self, nd, otype):
        if isinstance(nd, PClosureLeaf):
            p = nd.predicate
            return lambda c: c.leaf(p)
        if isinstance(nd, PDerivedComputed):
            r = nd.relation
            return lambda c: c.mem.get(r, EMPTY)
        if isinstance(nd, PDerivedUserset):
            p, t, sp = nd.predicate, nd.subject_type, nd.subject_predicate
            b = self.base.get((t, sp))
            def us(c):
                out = EMPTY
                for v, _ in c.preds.get(p, {}).items():
                    out = U(U(out, self.M.get(v) or EMPTY), BitMap((v,)))
                return out
            return us
        if isinstance(nd, PDerivedTTU):
            ts, tr = nd.tupleset_rel, nd.target_rel
            bases = {self.types[pt]: self.base[(pt, tr)] for pt in nd.parent_types if pt in self.types}
            stars = {self.types[pt]: self.w_any.get((pt, tr)) for pt in nd.parent_types if pt in self.types}
            def ttu(c):
                out = EMPTY; me = []
                for t, o in c.parents.get(ts, ()):
                    b = bases.get(t)
                    if b is None: continue
                    if o < 0:
                        me.append(stars[t])
                        for x in range(self.cnt[t]):
                            me.append(b + x); m = self.M.get(b + x)
                            if m is not None: out = U(out, m)
                    else:
                        me.append(b + o); m = self.M.get(b + o)
                        if m is not None: out = U(out, m)
                return U(out, BitMap(me)) if me else out
            return ttu
        ch = [self._compile(x, otype) for x in (nd.children if isinstance(nd, (PUnion, PIntersection)) else (nd.base, nd.subtract))]
        if isinstance(nd, PUnion):
            def un(c):
                out = ch[0](c)
                for f in ch[1:]: out = U(out, f(c))
                return out
            return un
        if isinstance(nd, PIntersection):
            def inn(c):
                out = ch[0](c)
                for f in ch[1:]:
                    if not out: return out
                    out = I(out, f(c))
                return out
            return inn
        a, b = ch
        return lambda c: D(a(c), b(c))

    def as_members(self, E):
        """A closure set as a plan sees it: a bare star stands for every known name of its type."""
        if self.WALL and not E.isdisjoint(self.WALL): E = E - self.WALL
        if E.isdisjoint(self.WANY): return E
        k = id(E); got = self.star_cache.get(k)
        if got is not None: return got[1]
        out = E
        for w in E & self.WANY: out = U(out, self.uni[w])
        if len(self.star_cache) > 4096: self.star_cache.clear()
        self.star_cache[k] = (E, out)
        return out

    # -- build -------------------------------------------------------------------------------------
    def run(self):
        n = len(self.names); nt = len(self.types)
        bin_ = {t: ps for t, ps in self.any_shapes.items()}
        cross = defaultdict(list)
        for (t, p) in self.si.crossable_shapes:
            if t in self.types: cross[self.types[t]].append(p)
        self.cross = cross
        done = 0; ordn = self.ordinal; et = self.etype
        half = 1 << (CHUNK_BITS - 1)
        self.built = [0] * nt; self.slack = self.st['largest_group']; sweep = getattr(self.sink, 'sweep', None); object_done = getattr(self.sink, 'object_done', None)
        self.sink.dset = set(); self.sink.small_end = min((b for f, b in self.base.items() if self.cnt[self.types[f[0]]] >= half), default=1 << 33)
        self.bigfams = {t: [b for f, b in self.base.items() if self.types[f[0]] == t] for t in range(nt) if self.cnt[t] >= half}
        for v in self.order:
            g = self.groups.get(v)
            if g is not None:
                self._group([self._ctx(e) for e in g])
                for e in g: self._release(e)
            else:
                c = self._ctx(v)
                if c is not None: self._object(c)
                self._release(v)
            done += 1
            if object_done: object_done()
            if v < n:
                t = et[v]
                if t in self.bigfams:
                    self.built[t] = o = ordn[v] + 1
                    if sweep and not o & 4095: sweep(self, t)
            if self.progress and not done & 0xFFFF: self.progress(done, len(self.order), self)
        self._finish()

    def _release(self, v):
        """This entity is built: give back what its inputs held for it, and drop it if nobody waits."""
        n = len(self.names); uses = self.uses
        f_s = self.f[1]
        def dec(e):
            uses[e] -= 1
            if uses[e] == 0: self._drop(e)
        for j in range(self.fstart[v], self.fstart[v + 1]):
            s = f_s[self.fidx[j]]
            if s >= 0: dec(s)
        if uses[v] == 0: self._drop(v)

    def _drop(self, e):
        if e >= len(self.names): return
        t = self.etype[e]
        if self.any_shapes.get(t) or t in self.inst_types: return   # read again by the type's own star node
        o = self.ordinal[e]
        for b in self.keepS.get(t, ()): self.S.pop(b + o, None)
        for b in self.keepM.get(t, {}).values(): self.M.pop(b + o, None)

    class Ctx:
        __slots__ = ('b', 't', 'o', 'preds', 'parents', 'mem', 'In', 'star')
        def leaf(self, p):
            pl = self.In.get(p)
            return self.b.as_members(exist(pl)) if pl else EMPTY

    def _ctx(self, v):
        n = len(self.names); nt = len(self.types)
        c = self.Ctx(); c.b = self; c.preds = preds = {}; c.parents = {}; c.mem = {}; c.In = {}; c.star = False
        if v >= self.P_INST: return None
        if v >= self.P_ANY:                 # T:*#p, reached from every existing T:x#p
            t = v - self.P_ANY; c.t, c.o, c.star = t, -1, 'any'
            for p in self.any_shapes.get(t, ()):
                r = self._range((self.tname[t], p)) & self.exists
                preds[p] = {x: 1 for x in r}
            return c if preds else None
        if v >= self.P_ALL: c.t, c.o, c.star = v - self.P_ALL, -1, 'all'
        else: c.t, c.o = self.etype[v], self.ordinal[v]
        f_r, f_s, _ = self.f; routes = self.routes; ordn = self.ordinal
        for j in range(self.fstart[v], self.fstart[v + 1]):
            i = self.fidx[j]; s = f_s[i]
            rel, bare, st, ss, outs = routes[f_r[i]]
            for r, b in outs:
                x = b if ss else b + ordn[s]
                d = preds.get(r)
                if d is None: preds[r] = {x: 1}
                else: d[x] = d.get(x, 0) + 1
            if bare: c.parents.setdefault(rel, []).append((st, -1 if ss else ordn[s]))
        if c.star == 'all': return c if preds else None
        t = c.t; tn = self.tname[t]
        for p in self.cross.get(t, ()): preds.setdefault(p, {})
        for p in self.all_shapes.get(t, ()):
            if p in preds or (self.base[(tn, p)] + c.o) in self.exists:
                preds.setdefault(p, {})[self.w_all[(tn, p)]] = 1
        # a node of this object that is only named as a subject later still needs its w_all bridge
        return c

    def _plain(self, c, r, d):
        """Everything that reaches (c, r), with path counts, from its direct edges."""
        S = self.S
        if len(d) == 1:
            (x, m), = d.items()
            pl = S.get(x)
            if pl is None: pl = (BitMap((x,)),)
            if m > 1: pl = mul_planes(pl, m)
        else:
            pl = (); ones = []
            for x, m in d.items():
                q = S.get(x)
                if q is None and m == 1: ones.append(x)
                else:
                    if q is None: q = (BitMap((x,)),)
                    pl = add_planes(pl, mul_planes(q, m) if m > 1 else q)
            if ones: pl = add_planes(pl, (BitMap(ones),))
        c.In[r] = pl

    def _node(self, c, r):
        if c.star: return (self.w_any if c.star == 'any' else self.w_all)[(self.tname[c.t], r)]
        return self.base[(self.tname[c.t], r)] + c.o

    def _emit_plain(self, c, r, d):
        pl = c.In[r]; oid = self._node(c, r)
        if pl:
            if len(pl) > 31 and any(pl[31:]): raise OverflowError('path count bound')
            rc = 0; out = self.out_rc
            for x, m in d.items():
                rc += m; out[x] = out.get(x, 0) + m
                if x < self.WSPAN or x not in self.exists: self.exists.add(x)
            self.sink.node_in(oid, rc)
            self.sink.edges(oid, pl, d)
        self.exists.add(oid)

    def _keep(self, c, r, pl, M=None):
        if c.star:
            if pl: self.S[self._node(c, r)] = add_planes(pl, (BitMap((self._node(c, r),)),))
            return
        t = c.t
        if r in self.keepSp.get(t, ()) and pl:
            v = self.base[(self.tname[t], r)] + c.o
            self.S[v] = add_planes(pl, (BitMap((v,)),))
        km = self.keepM.get(t)
        if km and r in km:
            if M is None: M = self.as_members(exist(pl)) if pl else EMPTY
            if M: self.M[km[r] + c.o] = M

    def _emit_derived(self, c, rel, M):
        """Split the members of a derived node into edges, stars, exceptions and edge-free usersets."""
        w = M & self.WANY if not M.isdisjoint(self.WANY) else EMPTY
        edges = I(M, self.BARE); upos = I(M, self.USET); neg = EMPTY
        for x in w:
            u = self.uni[x]
            edges = D(edges, u); upos = D(upos, u); neg = U(neg, D(u, M))
        oid = self.base[(self.tname[c.t], rel)] + c.o
        if edges or w or neg or upos:
            self.exists.add(oid); self.explicit.add(oid)
            for q in (upos, I(neg, self.USET)):
                if q and not q.issubset(self.explicit): self.exists |= q; self.explicit |= q
            if w or neg or upos: self.sink.residue(oid, rel, w, neg, upos)
        if edges: self.sink.derived(oid, edges)
        c.In[rel] = (edges,) if edges else ()

    def _object(self, c):
        for r, d in c.preds.items():
            if d:
                self._plain(c, r, d); self._emit_plain(c, r, d); self._keep(c, r, c.In[r])
            else: self.exists.add(self._node(c, r))
        if c.star: return
        for rel, plan, ev in self.tplans.get(c.t, ()):
            M = ev(c)
            c.mem[rel] = M
            if M: self._emit_derived(c, rel, M); self._keep(c, rel, c.In[rel], M)

    # -- entities that depend on each other: node-level order, least fixpoint where that is a cycle too --
    def _group(self, cs):
        cs = [c for c in cs if c is not None]
        self.st['grouped_entities'] += len(cs)
        own = {}
        for i, c in enumerate(cs):
            if c.star:
                for r in c.preds: own[self._node(c, r)] = (i, r, None)
                continue
            for r in c.preds: own[self._node(c, r)] = (i, r, None)
            for rel, plan, ev in self.tplans.get(c.t, ()): own[self.base[(self.tname[c.t], rel)] + c.o] = (i, rel, (plan, ev))
        deps = {}
        for v, (i, r, p) in own.items():
            c = cs[i]; ds = []
            if p is None: ds = [x for x in c.preds[r] if x in own]
            else:
                tn = self.tname[c.t]
                for spec, nd in zip(p[0].leaves, p[0].leaf_nodes):
                    if isinstance(nd, (PClosureLeaf, PDerivedUserset)):
                        b = self.base.get((tn, spec.predicate))
                        if b is not None: ds.append(b + c.o)
                        if isinstance(nd, PDerivedUserset): ds += list(c.preds.get(nd.predicate, ()))
                    elif isinstance(nd, PDerivedComputed): ds.append(self.base[(tn, nd.relation)] + c.o)
                    else:
                        for t, o in c.parents.get(nd.tupleset_rel, ()):
                            f = (self.tname[t], nd.target_rel)
                            if self.tname[t] in nd.parent_types:
                                if o < 0: ds += [self.base[f] + x for x in range(self.cnt[t])]
                                else: ds.append(self.base[f] + o)
                ds = [x for x in ds if x in own]
            deps[v] = ds
        for comp in tarjan(deps):
            if len(comp) == 1 and comp[0] not in deps[comp[0]]:
                self._one(cs, own[comp[0]])
                continue
            self.st['fixpoints'] += 1; self.st['fixpoint_nodes'] += len(comp)
            derived = [own[v] for v in comp if own[v][2] is not None]; plain = [own[v] for v in comp if own[v][2] is None]
            if not derived: raise ValueError('the direct graph is cyclic')
            # semi-naive is not needed at these sizes: re-evaluate until nothing changes
            while True:
                ch = False; self.st['fixpoint_rounds'] += 1
                for i, r, (plan, ev) in derived:
                    c = cs[i]; M = ev(c)
                    if M != c.mem.get(r, EMPTY):
                        ch = True; c.mem[r] = M; self.M[self.base[(self.tname[c.t], r)] + c.o] = M
                if not ch: break
            for it in derived: self._one(cs, it)
            for it in plain: self._one(cs, it)

    def _one(self, cs, it):
        i, r, p = it; c = cs[i]
        if p is None:
            d = c.preds[r]
            if d: self._plain(c, r, d); self._emit_plain(c, r, d); self._keep(c, r, c.In[r])
            else: self.exists.add(self._node(c, r))
        else:
            M = p[1](c); c.mem[r] = M
            if M: self._emit_derived(c, r, M); self._keep(c, r, c.In[r], M)

    def _finish(self):
        if any((r & self.exists) != p for r, p in zip(self.bridged, self.pre)):
            raise Unsupported('a from-chain userset of a bridged shape appeared after its bridge')
        self.sink.finish(self)

    def build(self, rows):
        self.load(rows); self.plan()
        self.inst_types = {v for v in range(len(self.types)) if any(
            k[2] and self.types[k[1]] == v and (k[4], k[3]) in self.star_ts for k, _ in self.rlist)}
        self.layout(); self.run()
        return self


def tarjan(deps):
    """SCCs of {node: [what it needs]}, needs first."""
    idx, low, on, st, c = {}, {}, set(), [], 0
    for root in deps:
        if root in idx: continue
        work = [(root, iter(deps[root]))]; idx[root] = low[root] = c; c += 1; st.append(root); on.add(root)
        while work:
            v, it = work[-1]
            for w in it:
                if w not in idx:
                    idx[w] = low[w] = c; c += 1; st.append(w); on.add(w); work.append((w, iter(deps[w]))); break
                if w in on: low[v] = min(low[v], idx[w])
            else:
                work.pop()
                if work: low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == idx[v]:
                    comp = []
                    while True:
                        w = st.pop(); on.discard(w); comp.append(w)
                        if w == v: break
                    yield comp

def is_derived(self, nid):
    return nid >= self.WSPAN and self.fam_keys[bisect_right(self.fam_at, nid) - 1] in self.plans
Builder.is_derived = is_derived
