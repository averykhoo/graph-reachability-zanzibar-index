"""Private prototype: all `and` / `but not` relations of ONE object that read each other are evaluated in one step, from one set of reads.
Install after step3.install('RpMAG...') (one write per level). Needs tree c1 (c1128f0) + patch1."""
import inspect, textwrap
from collections import Counter
from sqlalchemy import inspect as sa_inspect
from zanzibar.graphindex import processor as P
from zanzibar.schema.boolean import PDerivedComputed, PDerivedTTU, PDerivedUserset
DP = P.DeltaProcessor; STAT = Counter()

def groups(compiled):
    """key -> group id, and the level of each group. In a group: same type, linked by a same-object reference, no recursion."""
    plans = compiled.plans; parent = {k: k for k in plans}
    def find(k):
        while parent[k] != k: k = parent[k]
        return k
    first = {}
    for k, p in plans.items():                              # a recursive component is one unit
        if p.scc is not None: parent[find(k)] = find(first.setdefault(p.scc, k))
    def levels():
        reads = {}
        for k, p in plans.items():
            for d in p.deps:
                if find(d) != find(k): reads.setdefault(find(k), set()).add(find(d))
        # an object of one type reading ANOTHER object of the same group would need the group before itself
        for k, p in plans.items():
            for n in p.leaf_nodes:
                ds = [(t, n.target_rel) for t in n.parent_types] if isinstance(n, PDerivedTTU) else [(n.subject_type, n.subject_predicate)] if isinstance(n, PDerivedUserset) else []
                if any(d in plans and find(d) == find(k) and (p.scc is None or plans[d].scc != p.scc) for d in ds): return None
        lv, busy = {}, set()
        def level(g):
            if g in lv: return lv[g]
            if g in busy: raise RecursionError
            busy.add(g); lv[g] = 1 + max((level(d) for d in reads.get(g, ())), default=-1); return lv[g]
        try:
            for k in plans: level(find(k))
        except RecursionError: return None
        return lv
    for k, p in sorted(plans.items()):
        for n in p.leaf_nodes:
            if isinstance(n, PDerivedComputed) and (k[0], n.relation) in plans:
                d = (k[0], n.relation)
                if p.scc is not None or plans[d].scc is not None or find(d) == find(k): continue
                old = dict(parent); parent[find(k)] = find(d)
                if levels() is None: parent.clear(); parent.update(old)
    lv = levels(); return {k: find(k) for k in plans}, {k: lv[find(k)] for k in plans}

class Fused(P._SetContext):
    """The reads of several relations ``rels`` of one object together."""
    def __init__(self, proc, t, name, rels, names):
        plans = proc.compiled.plans; inside = set(rels); leaves = {}
        for rel in rels:
            p = plans[t, rel]
            for spec, node in zip(p.leaves, p.leaf_nodes):
                if spec.kind == 'derived-computed' and node.relation in inside: continue
                leaves[spec.kind, node] = (spec, node)
        class Plan: pass
        pl = Plan(); pl.leaves = tuple(s for s, _ in leaves.values()); pl.leaf_nodes = tuple(n for _, n in leaves.values())
        also = []
        if names is None:
            also = proc._from_chain_keys(t, name, pl)
        self._extra = [(t, r, name) for r in rels[1:]]; self.mem = {}; self.memstars = {}
        real = plans[t, rels[0]]; plans[t, rels[0]] = pl
        try: super().__init__(proc, (t, rels[0], name), names, also)
        finally: plans[t, rels[0]] = real
    def derived_check(self, rel, s): return self.mem[rel][s] if rel in self.mem else super().derived_check(rel, s)
    def derived_stars(self, rel): return self.memstars[rel] if rel in self.memstars else super().derived_stars(rel)

def patched_init():
    """``_SetContext.__init__`` that also reads the own records of ``self._extra`` keys: one copy per relation in ``owns``."""
    src = textwrap.dedent(inspect.getsource(P._SetContext.__init__)).replace('super().__init__(', 'P._EvalContext.__init__(self, ')
    src = src.replace("keys = {key, *(k", "more = getattr(self, '_extra', []); keys = {key, *more, *(k")
    src = src.replace("    self.own = states[key]\n", "    self.own = states[key]; self.owns = {k[1]: states[k] for k in (key, *more)}; self.holders = {k[1]: set() for k in (key, *more)}\n")
    src = src.replace("    own_id = ids.get((key[1], key[0], key[2], ''))\n", "    own_id = ids.get((key[1], key[0], key[2], '')); at = {ids[k[1], k[0], k[2], '']: k[1] for k in (key, *more) if (k[1], k[0], k[2], '') in ids}\n")
    src = src.replace("        if o_id == own_id and direct > 0:\n            self.edge_holders.add(s_id)\n", "        if o_id == own_id and direct > 0:\n            self.edge_holders.add(s_id)\n        if o_id in at and direct > 0: self.holders[at[o_id]].add(s_id)\n")
    src = src.replace("    recorded = set(self.edge_holders)\n    if names is None:\n        recorded |= self.own[1] | self.own[2]\n", "    recorded = set().union(*self.holders.values())\n    if names is None:\n        for o in self.owns.values(): recorded |= o[1] | o[2]\n")
    assert src.count('self.holders') == 3 and 'more = ' in src and 'at = ' in src, src
    ns = dict(vars(P), P=P); exec(src, ns); return ns['__init__']

def together(self, t, name, scopes):
    """``scopes``: rel -> scope, the scheduled relations and everything of the group that reads them, in stratum order."""
    plans = self.compiled.plans; rels = list(scopes); whole = any(s is None for s in scopes.values())
    names = None if whole else set().union(*scopes.values()); STAT['groups'] += 1; STAT['whole' if whole else 'named'] += 1
    ctx = Fused(self, t, name, rels, names)
    if names is not None and any(n is None for n in ctx.subjects.values()) and any((ctx.owns[r][1] or ctx.owns[r][2]) and self._residue_records_dead_id(t, r, name) for r in rels):
        names = None; ctx = Fused(self, t, name, rels, None)                 # the dead-node barrier
    todo = []
    for r in rels:                                                          # every answer before the first write
        p = plans[t, r]; stars = p.stars_fn(ctx) if names is None else ctx.owns[r][0]
        ctx.memstars[r] = frozenset(stars); ctx.mem[r] = {s: bool(p.check_fn(ctx, s)) for s in ctx.subjects}; STAT['answers'] += len(ctx.subjects)
        todo.append((r, stars if names is None else None))
    changed = False
    for r, stars in todo:
        for s, n in ctx.subjects.items():
            if n is not None and (sa_inspect(n).deleted or sa_inspect(n).detached): ctx.subjects[s] = None; ctx._ids.pop(s, None)
        ctx.own, ctx.edge_holders = ctx.owns[r], ctx.holders[r]
        changed |= bool(self._record_answers((t, r, name), ctx, stars))
    return changed

def install():
    P._SetContext.__init__ = patched_init()
    init = DP.__init__
    def __init__(self, widx, compiled):
        init(self, widx, compiled)
        self._group, self._level = groups(compiled); plans = compiled.plans
        self._down = {}                                      # rel -> the relations of its group that read it, by same-object reference
        for k in plans:
            seen, todo = set(), [k]
            while todo:
                x = todo.pop()
                for e in compiled.dependents.get(x, []):
                    d = e.dependent
                    if e.via == 'computed' and self._group[d] == self._group[k] and d not in seen: seen.add(d); todo.append(d)
            self._down[k] = seen
    DP.__init__ = __init__
    src = getattr(DP, '_fan_src', None) or textwrap.dedent(inspect.getsource(DP._fan_out)); src = src.replace("        if edge.via == 'computed':\n", "        if edge.via == 'computed' and self._group[edge.dependent] == self._group[source] and self.compiled.plans[source].scc is None and self.__dict__.get('_fusing'):\n            continue\n        if edge.via == 'computed':\n")
    ns = dict(vars(P)); exec(src, ns); DP._fan_out = ns['_fan_out']
    import step3
    def run(self, wm):
        self.session.flush(); frontier = wm; plans = self.compiled.plans; parked, settled = {}, set()
        rounds = max(self._level.values(), default=-1) + 1; self._fusing = True
        while True:
            for _ in range(rounds):
                rows = P.outbox_rows(self.session, self.store_id, frontier); frontier = max((r.id for r in rows), default=frontier); STAT['rows'] += len(rows)
                keys = self._map_deltas_to_keys(rows); self._fan_out_bumped(keys); self._tier_schedule(keys); self._park_scc_keys(keys, parked, settled)
                if not keys: break
                STAT['rounds'] += 1; objs = {}
                for (t, r, n), scope in keys.items():
                    o = objs.setdefault((self._level[t, r], t, self._group[t, r], n), {})
                    for d in {(t, r)} | self._down[t, r]: self._schedule(o, d[1], scope)
                for lv in sorted({k[0] for k in objs}):
                    self._drain(); mine = {k: v for k, v in objs.items() if k[0] == lv}
                    flat = {(k[1], r, k[3]): sc for k, v in mine.items() for r, sc in v.items()}
                    step3.prefetch(self, sorted(flat), flat)
                    for (_, t, _g, n), scopes in sorted(mine.items(), key=lambda x: (x[0][1], x[0][3])):
                        together(self, t, n, dict(sorted(scopes.items(), key=lambda x: (plans[t, x[0]].stratum, x[0]))))
                self._drain(); self.session.flush()
            if not parked: break
            sid = self._next_parked_scc(parked); assert sid not in settled
            self._solve_scc(sid, parked.pop(sid)); settled.add(sid); self._drain(); self.session.flush()
        self._settle = None
        rows = P.outbox_rows(self.session, self.store_id, frontier); left = self._map_deltas_to_keys(rows); self._fan_out_bumped(left); self._tier_schedule(left)
        if left:
            changed = tuple(k for k in sorted(left) if self.reconcile(*k)); self._drain(); self._settle = P.SettlePass(keys=tuple(sorted(left)), changed=changed)
            if changed: raise P.InvariantViolation(f'fused cascade failed to quiesce; the settle pass CHANGED derived state at {list(changed)}')
    from contextlib import nullcontext
    named = DP._run_cascade
    def scoped(self, wm):
        self._wave, self._jobs = True, []; self._scc_names = {}
        try:
            with self._residue_cache_scope(): return run(self, wm)
        finally: self._wave, self._jobs = False, []; self.idx._pre = None; self._fusing = False
    DP._run_cascade = scoped
