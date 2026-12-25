"""Private prototype: the glue on the seam.  ``install()`` patches the shipped classes; every patch is used only inside an open write
call (``seam.call``), so without one the shipped code runs.  Three parts: the reads and writes of the write path answered by the
overlay; one batch per stratum (the 3a + 3b prototype's cascade loop, ``../tk349-step3-shape-2026-12-25/step3.py``, on the overlay);
a recursive component solved in dependency order, for the named people, one batch per depth (plan section 4, steps 2 and 4)."""
import os, sys
from pathlib import Path
from collections import Counter, deque
HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE), str(HERE.parent / 'tk349-step3-shape-2026-12-25')]
import seam
from seam import pieces, RI, DP, WI, P, WC, OB, FAKE, STAT, SAB, NONE, NOROWS, FEW, ov, call, plain, Inc
from zanzibar.graphindex.cascade_mark import note_write
def over(cls, name):
    real = getattr(cls, name)
    def deco(f):
        def g(self, *a, **k):
            m = ov(self if cls is RI else self.idx); return real(self, *a, **k) if m is None else f(self, m, *a, **k)
        setattr(cls, name, g); return g
    return deco

# ------------------------------------------------------------------------------------------------ shipped reads and writes, asked of the overlay
def reads():
    @over(RI, '_closure_rows')
    def _(self, m, object_ids, subject_ids):
        objs = sorted(object_ids)
        if subject_ids is None: m.load_in(objs); return [(o, s, r.d) for o in objs for s, r in m.by_o.get(o, NOROWS).items() if r is not None and r.n > 0]
        subs = sorted(subject_ids); m.load_rect(objs, subs); return [(o, s, r.d) for o in objs for at in (m.by_o.get(o),) if at for s in subs for r in (at.get(s),) if r is not None and r.n > 0]
    @over(RI, 'node')
    def _(self, m, predicate, entity_type, entity_name, *, create_if_missing, implicit=None, wildcard=''):
        k = ('...' if predicate is Ellipsis else predicate, entity_type, entity_name, wildcard); x = m.keys([k])[k]
        if (entity_name == '*') != (wildcard != '') or wildcard not in ('', 'any', 'all'): raise ValueError("name=='*' and a non-empty wildcard must go together")
        if x is None:
            if not create_if_missing: raise KeyError(f'Node missing: {k}')
            return m.create([k], implicit is not False)[0]
        if implicit is False and x.implicit: x.implicit = False; m.touched[x.id] = x
        return x
    over(RI, 'cached_concrete_node')(lambda self, m, p, t, n: m.keys([(p, t, n, '')])[p, t, n, ''])
    over(RI, '_db_node')(lambda self, m, *k: m.keys([k])[k])
    @over(RI, '_resolve_nodes')
    def _(self, m, keys): keys = list(keys); d = m.keys(keys); return {k: d[k] for k in keys if d[k] is not None}
    @over(RI, '_load_nodes')
    def _(self, m, ids): ids = [i for i in dict.fromkeys(ids) if i is not None]; d = m.ids(ids); return {i: d[i] for i in ids if d[i] is not None}
    over(RI, '_remember_nodes')(lambda self, m, n: None); over(RI, '_evict_node')(lambda self, m, n: None)
    for name, sign in (('add_edge_by_id', 1), ('_add_edge_locked', 1), ('remove_edge_by_id', -1), ('_remove_edge_locked', -1)):
        def edge(self, m, s, o, sign=sign):
            d = m.ids([s, o])
            for i in (s, o):
                if d[i] is None: raise ValueError(f'node id {i} no longer exists (concurrent removal?)')
            m.edges([(s, o)], sign, sign > 0 and self._writing_derived)
        over(RI, name)(edge)
    @over(RI, 'direct_edge_exists_by_id')
    def _(self, m, s, o): m.load_rect([o], [s]); r = m.row(s, o); return r is not None and r.d > 0
    @over(RI, 'check_reachable_by_id')
    def _(self, m, s, o): m.load_rect([o], [s]); return m.row(s, o) is not None
    over(WI, '_node_by_id')(lambda self, m, i: m.ids([i])[i]); over(WI, '_entity_nodes')(lambda self, m, t, n: m.entity(t, n))
    @over(DP, '_instances_of_type')
    def _(self, m, t): return sorted({n for i, n in m.ex(seam.Q_TYPE, dict(st=m.st, t=t)) if m.byid.get(i, 1) is not None and n != '*'})
    @over(DP, '_direct_incoming')
    def _(self, m, o): m.load_direct([o]); return [Inc(s, d) for s, d in m.direct(o)]
    over(DP, '_has_incoming_direct_edge')(lambda self, m, o: bool(m.holding([o])))
    # -- residues
    over(DP, '_residue_row')(lambda self, m, i: m.residues([i])[i])
    @over(DP, '_residue_references')
    def _(self, m, i): return m.mentioned([i])[i]                       # an object with a residue is never deleted, so any will do
    @over(DP, '_keys_referencing')
    def _(self, m, i): r = sorted(m.referencing([i])[i]); d = m.ids(r); return [(d[o].type, d[o].predicate, d[o].name) for o in r if d[o] is not None]
    over(DP, '_any_residue_reference')(lambda self, m, i: m.mentioned([i])[i])
    @over(DP, '_residue_records_dead_id')
    def _(self, m, t, rel, n):
        x = m.keys([(rel, t, n, '')])[rel, t, n, '']; r = x and m.residues([x.id])[x.id]
        if not r: return False
        ids = [*r[1], *r[2]]; d = m.ids(ids); return any(d[i] is None for i in ids)
    @over(WI, '_residue_state')
    def _(self, m, rel, t, n):
        x = m.keys([(rel, t, n, '')])[rel, t, n, '']; r = m.residues([x.id])[x.id] if x else None
        return (frozenset(), set(), set()) if r is None else (r[0], set(r[1]), set(r[2]))
    @over(WI, '_residue_states')
    def _(self, m, keys):
        keys = list(keys); d = m.keys([(r, t, n, '') for t, r, n in keys]); at = {(t, r, n): d[r, t, n, ''] for t, r, n in keys}; m.residues(x.id for x in at.values() if x)
        return {k: NONE if x is None or m.res[x.id] is None else m.res[x.id] for k, x in at.items()}
    @over(DP, '_store_residue')
    def _(self, m, t, rel, name, stars, neg, upos):
        x = self.idx.node(rel, t, name, create_if_missing=True, implicit=False); old = m.residues([x.id])[x.id]; new = (frozenset(stars), frozenset(neg), frozenset(upos)); new = new if any(new) else None
        if old is None and new is None: return
        a, b, c = old or NONE; stars, neg, upos = new or NONE
        if self.compiled.dependents.get((t, rel)) or self.__dict__.get('_moved') is not None:
            names = None
            if stars == a:
                ch = (neg ^ b) | (upos ^ c); d = m.ids(ch)
                if all(d[j] is not None for j in ch): names = {d[j].key[:3] for j in ch}
            if self.compiled.dependents.get((t, rel)): self._schedule(self._bumped, (t, rel, name), names)
            if self.__dict__.get('_moved') is not None: moved(self, (t, rel, name), names)
        m.set_residue(x.id, new)
    # -- nodes that die
    @over(DP, '_gc_subject_node')
    def _(self, m, i):
        x = m.ids([i])[i]
        if x is None or x.wildcard != '' or self._residue_row(i) is not None or self._residue_references(i): return
        if x.reference_count > 0: self._demote_released_node(x)
        self.widx._maybe_remove_bridges(x); y = m.ids([i])[i]
        if y is not None and y.reference_count == 0: m.kill(y)
        self.widx._sync_entity_middles(x.type, x.name)
    @over(DP, '_demote_released_node')
    def _(self, m, n):
        if n.implicit or self._residue_row(n.id) is not None or self._any_residue_reference(n.id): return
        if (n.type, n.predicate) in self.compiled.plans and self._has_incoming_direct_edge(n.id): return
        n.implicit = True; m.touched[n.id] = n
    @over(DP, '_gc_public_node')
    def _(self, m, t, rel, n):
        if self.__dict__.get('_gc') is not None: self._gc.append((t, rel, n)); return
        x = m.keys([(rel, t, n, '')])[rel, t, n, '']
        if x is None: return
        if x.reference_count == 0 and self._residue_row(x.id) is None and not self._residue_references(x.id): m.kill(x); self.widx._sync_entity_middles(t, n)
        else: self._demote_released_node(x)
    @over(DP, '_objects_reached')
    def _(self, m, src, t, p): return [] if src is None else m.names(src.id, t, p)
def gc_many(self, one):
    """The three questions of ``_gc_public_node``, asked once for every object of the batch."""
    keys, self._gc = self._gc, None; m = ov(self.idx)
    if not keys: return
    d = m.keys([(r, t, n, '') for t, r, n in keys]); xs = [x for x in dict.fromkeys(d[r, t, n, ''] for t, r, n in keys) if x is not None]
    live = m.holding([x.id for x in xs]); rest = [x for x in xs if x.id not in live]; m.residues(x.id for x in rest); rest = [x for x in rest if m.res[x.id] is None]; said = m.mentioned([x.id for x in rest])
    for x in rest:
        x = m.ids([x.id])[x.id]                                     # a write of the turn before may have forgotten it
        if x is None: continue
        if said[x.id]: self._gc_public_node(x.type, x.predicate, x.name)
        elif x.reference_count == 0: m.kill(x); self.widx._sync_entity_middles(x.type, x.name)
        elif not x.implicit: x.implicit = True; m.touched[x.id] = x

# ------------------------------------------------------------------------------------------------ evaluation: what many keys will read, together; a few people leaf by leaf
def operands(self, k):
    """The keys the plan of ``k`` reads, given its stored parents and grants (already in memory after ``structure``)."""
    t, rel, n = k; plan = self.compiled.plans[t, rel]; ops = set()
    for spec, node in zip(plan.leaves, plan.leaf_nodes):
        if spec.kind == 'closure': ops.add((t, node.predicate, n))
        elif spec.kind == 'derived-computed': ops.add((t, node.relation, n))
        elif spec.kind == 'derived-userset': ops |= {(node.subject_type, node.subject_predicate, x) for x in self.stored_userset_subjects(t, n, node.predicate, node.subject_type, node.subject_predicate)}
        else: ops |= {(a, node.target_rel, b) for a, b in self._expand_tupleset_parents(*self._stored_tupleset_subjects(t, n, node.tupleset_rel, node.parent_types))}
    return ops
def structure(self, m, ks):
    """Read the stored parents and grants of ``ks`` together."""
    at = []
    for t, rel, n in ks:
        plan = self.compiled.plans[t, rel]
        for spec, node in zip(plan.leaves, plan.leaf_nodes):
            if spec.kind == 'derived-ttu': at.append((node.tupleset_rel, t, n, ''))
            elif spec.kind == 'derived-userset': at.append((node.predicate, t, n, ''))
    if at: d = m.keys(at); o = [d[k].id for k in at if d[k] is not None]; m.load_direct(o); m.ids(s for x in o for s, _ in m.direct(x))
def prefetch(self, ks, keys):
    m = ov(self.idx); tainted = self.compiled.tainted; ks = sorted(ks); structure(self, m, ks); groups, everyone, want = {}, set(), set()
    for k in ks:
        ops = operands(self, k) | {k}; want |= ops
        if keys[k] is None: everyone |= ops
        else: groups.setdefault(frozenset(keys[k]), set()).update(ops)
    stars = [(p, t, '*', 'any') for t, p in self.subject_shapes]; names = set().union(*groups) if groups else set()
    d = m.keys([(r, t, n, '') for t, r, n in sorted(want)] + stars + [(*s, '') for s in sorted(names)]); idof = lambda xs: [d[r, t, n, ''].id for t, r, n in xs if d[r, t, n, ''] is not None]
    m.residues(idof(k for k in want if k[:2] in tainted)); m.load_in(idof(everyone))
    for who, ops in groups.items(): m.load_rect(idof(ops), [d[k].id for k in [*stars, *((*s, '') for s in who)] if d[k] is not None])      # a rectangle for ANY named scope (correction 6)
def stretch(): return max(1, min(2000, seam.BOUND))                 # keys whose stored parents are read together
def cut(self, ks, keys):
    """The keys of one stratum (or of one depth of a component) in pieces that each read at most the bound.  They do not read each other, and the shipped
    loop writes each before it reads the next, so any cut is right.  Named people: names times operands.  Everyone: the operands' sides, counted when there are many."""
    m = ov(self.idx); ks = sorted(ks)
    for some in pieces(ks, stretch()):
        m.bound(); structure(self, m, some); ops = {k: operands(self, k) | {k} for k in some}; every = [k for k in some if keys[k] is None]; size = {}
        if len(every) > FEW:
            at = {x: (x[1], x[0], x[2], '') for k in every for x in ops[k]}; d = m.keys(at.values()); have = {x: d[a].id for x, a in at.items() if d[a] is not None}; m.sizes(have.values(), ()); size = {x: m.ahead(i) for x, i in have.items()}
        for part, w in m.cut(some, lambda k: sum(size.get(x, 0) for x in ops[k]) if keys[k] is None else len(ops[k]) * (len(keys[k]) + len(self.subject_shapes))): yield part, w
def stage(self, ks, keys):
    """The stratum loop asks for a whole stratum before its first key; here only the first piece is read, and ``step`` reads the next when a key of it comes up."""
    self._stage, self._here, self._keys, self._mine = cut(self, ks, keys), set(), keys, ov(self.idx)
def step(self, k):
    while self.__dict__.get('_stage') is not None and self._mine is ov(self.idx) and k not in self._here:
        part = next(self._stage, None)
        if part is None: self._stage = None; return
        self._drain(); ov(self.idx).bound(part[1]); prefetch(self, part[0], self._keys); self._here = set(part[0])
        if ov(self.idx).marks: self._stored_cache.clear()
class Lean:
    """The answers of a few named subjects of one object, asked of the rows in memory, leaf by leaf, as far as the plan needs them."""
    __slots__ = 'p m t n'.split()
    def __init__(self, p, m, key): self.p, self.m, self.t, self.n = p, m, key[0], key[2]
    def holds(self, x, y):
        m = self.m; at = m.by_o.get(x.id, NOROWS)
        if y.id not in at and m.unknown(y.id, x.id): m.load_rect([x.id], [y.id]); at = m.by_o.get(x.id, NOROWS)
        r = at.get(y.id); return r is not None and (r.n > 0 or 'row_stale' in SAB and r.n0 > 0)
    def member(self, t, r, n, s):
        m = self.m; k = (r, t, n, ''); x = m.bykey[k] if k in m.bykey else m.keys([k])[k]
        if x is None: return False
        sk = (*s, ''); y = m.bykey[sk] if sk in m.bykey else m.keys([sk])[sk]; st = (s[1], s[0])
        if (t, r) in self.p.compiled.tainted:
            res = m.residues([x.id])[x.id]
            if y is not None:
                if s[0] == '...':
                    if self.holds(x, y): return True
                elif res is not None and y.id in res[2]: return True
            return res is not None and st in res[0] and (y is None or y.id not in res[1])
        if y is not None and self.holds(x, y): return True
        if st not in self.p.subject_shapes: return False
        k = (s[0], st[0], '*', 'any'); z = m.keys([k])[k]; return z is not None and self.holds(x, z)
    def leaf_check(self, leaf, s): return self.member(self.t, leaf, self.n, s)
    derived_check = leaf_check
    def userset_check(self, leaf, t, p, s):
        xs = self.p.stored_userset_subjects(self.t, self.n, leaf, t, p); return (s[0] == p and s[1] == t and s[2] in xs) or any(self.member(t, p, x, s) for x in xs)
    def ttu_check(self, target, ts, types, s):
        con, stars = self.p._stored_tupleset_subjects(self.t, self.n, ts, types); ps = self.p._expand_tupleset_parents(con, stars) if stars else con
        return (s[0] == target and (s[1] in stars or (s[1], s[2]) in ps)) or any(self.member(a, target, b, s) for a, b in ps)
def few():
    @over(DP, '_reconcile_subjects')
    def _(self, m, t, rel, name, subjects):
        if len(subjects) > FEW: return WIDE(self, t, rel, name, subjects)
        key = t, rel, name; x = m.keys([(rel, t, name, '')])[rel, t, name, '']; stars, neg, upos = (m.residues([x.id])[x.id] if x else None) or NONE; d = m.keys([(*s, '') for s in subjects])
        if (neg or upos) and any(d[*s, ''] is None for s in subjects) and self._residue_records_dead_id(t, rel, name): return self._reconcile(t, rel, name)       # the dead-node barrier
        ctx = Lean(self, m, key); check = self.compiled.plans[t, rel].check_fn; edges, n2, u2, freed = [], None, None, []
        for s in sorted(subjects):
            y = d[*s, '']; should = bool(check(ctx, s)); covered = (s[1], s[0]) in stars; i = y.id if y is not None else None
            if s[0] == '...':
                r = None if y is None or x is None else (m.load_rect([x.id], [i]) or m.row(i, x.id)); want = should and not covered
                if want != (r is not None and r.d > 0): edges.append((s, want))
                if y is None: continue
            a, b = covered and not should, s[0] != '...' and should and not covered
            if (a or b) and s[0] != '...':
                y = self.idx.node(*s, create_if_missing=True, implicit=False)
                if i is None: self.widx._ensure_bridges(y); i = y.id
            if i is not None and (a != (i in neg) or b != (i in upos)):
                if n2 is None: n2, u2 = set(neg), set(upos)
                (n2.add if a else n2.discard)(i); (u2.add if b else u2.discard)(i)
                if s[0] != '...' and not a and not b: freed.append(i)
        if n2 is not None: self._store_residue(t, rel, name, stars, n2, u2)
        if n2 is None and not edges: return False
        def tail():
            for i in sorted(freed): self._gc_subject_node(i)
            self._gc_public_node(t, rel, name)
        self._later(key, edges, tail); return True
def prime(self, changed):
    """Pass 2 of ``_map_deltas_to_keys`` asks what hangs off each changed object: read it for all of them at once."""
    m = ov(self.idx)
    if m is None or not changed: return
    want = []
    for t, r, name in changed:
        for e in self.compiled.dependents.get((t, r), ()):
            if e.via == 'ttu': want.append((('...', t, name, ''), e.dependent[0], e.tupleset_rel))
            elif e.via == 'userset': want.append(((r, t, name, ''), e.dependent[0], e.leaf))
        for e in self.compiled.target_feeders.get((t, r), ()):
            if e.via != 'computed': want += [((('...', t, name, '')), e.dependent[0], e.tupleset_rel), (('...', t, '*', 'any'), e.dependent[0], e.tupleset_rel)]
    d = m.keys(k for k, _, _ in want); by = {}
    for k, t, p in want:
        if d[k] is not None: by.setdefault((t, p), set()).add(d[k].id)
    again = {}
    for tp, ids in by.items(): again.setdefault(frozenset(ids), set()).add(tp)
    for ids, tps in again.items(): m.reach(sorted(ids), {t for t, _ in tps}, {p for _, p in tps})

# ------------------------------------------------------------------------------------------------ one batch per stratum: step3.py's loop with the overlay under it
def stratum():
    import step3
    def batch(proc, pairs, sign, how):
        proc.widx.processor_writes = True
        try: note_write(proc.widx, 'add_tuple' if sign > 0 else 'remove_tuple', derived_write=True)
        finally: proc.widx.processor_writes = False
        ov(proc.idx).edges(pairs, sign, True)
    step3.CR = lambda idx, o, s: idx._closure_rows(o, s); step3.batch, step3.prefetch, step3.gc_many = batch, stage, gc_many
    real, closure = DP._gc_public_node, RI._closure_rows; step3.install('RpAG'); DP._gc_public_node, RI._closure_rows = real, closure
    done = step3.finish
    def finish(proc, jobs, how):
        """The batch's new public nodes are made together; the names that moved are kept for the ordered solve."""
        m = ov(proc.idx); keys = [(k[1], k[0], k[2], '') for k, es, _ in jobs if any(a for _, a in es)]; d = m.keys(keys); new = [k for k in dict.fromkeys(keys) if d[k] is None]
        if new: m.create(new, implicit=False)
        if proc.__dict__.get('_moved') is not None:
            for k, es, _ in jobs: moved(proc, k, {s for s, _ in es})
        done(proc, jobs, how)
    step3.finish = finish
def moved(proc, k, names):
    have = proc._moved.get(k, set()); proc._moved[k] = None if names is None or have is None else have | names

# ------------------------------------------------------------------------------------------------ a recursive component, in dependency order
def solve(self, sid, scheduled):
    """Evaluate the scheduled keys and, below them, only the keys an input of which changed; each key once, after every changed key it can
    depend on.  A key is READY when none of the keys above it (its transitive inputs in the component) is waiting.  Reads go UP from the
    waiting keys, never through the whole subtree.  A key above itself is on a data cycle: its cycle is cleared for the people in question
    and iterated from empty, because a pair on a cycle can hold itself up."""
    m = ov(self.idx); members = set(self.compiled.sccs[sid]); given = self.__dict__.get('_scc_scope', {}).pop(sid, {}); waiting = {k: given.get(k) for k in scheduled}; STAT['solves'] += 1
    for k in waiting:
        if k[:2] not in members: raise P.InvariantViolation(f'_solve_scc({sid}): key {k} is not a member of SCC {sorted(members)}')
    inputs, above = {}, {}; rounds = 0
    def climb(ks):
        """``above[k]`` for every k of ``ks``: read level by level, everything of one level together."""
        new = [k for k in ks if k not in inputs]
        while new:
            nxt = set()
            for some in pieces(new, stretch()) if 'climbread' not in SAB else [new]:      # their stored parents and grants, forgotten again when there are many; only names are kept
                m.bound(); structure(self, m, some)
                for k in some: inputs[k] = {o for o in operands(self, k) if o[:2] in members}; nxt |= inputs[k]
            new = sorted(k for k in nxt if k not in inputs)
        for k in ks:
            if k in above: continue
            seen, todo = set(), list(inputs[k])
            while todo:
                x = todo.pop()
                if x in seen: continue
                seen.add(x)
                if x in above: seen |= above[x]
                else: todo += inputs[x]
            above[k] = seen
    self._moved = {}; self._batching = True
    try:
        while waiting:
            rounds += 1; climb(sorted(waiting)); STAT['solve_rounds'] += 1
            cyc = {}
            for k in waiting:
                if k in above[k] and 'nocycle' not in SAB: climb(sorted(above[k])); cyc[k] = frozenset(x for x in above[k] if k in above[x])
            if 'noorder' in SAB: ready = list(waiting)
            else: ready = [k for k in waiting if not (above[k] - cyc.get(k, {k})).intersection(waiting)]
            assert ready, 'no key is ready'
            plain_, loops = {k: waiting[k] for k in ready if k not in cyc}, {}
            for k in ready:
                if k in cyc: loops[cyc[k]] = None if waiting[k] is None or loops.get(cyc[k], 0) is None else waiting[k] | (loops.get(cyc[k]) or set())
            for k in [*plain_, *(x for c in loops for x in c)]: waiting.pop(k, None)
            self._moved = {}; STAT['solve_keys'] += len(plain_)
            for part, w in cut(self, plain_, plain_):
                m.bound(w); prefetch(self, part, plain_)
                for k in part: self.reconcile(*k) if plain_[k] is None else self.reconcile_subjects(*k, plain_[k])
                self._drain()
            for c, names in loops.items(): cycle(self, m, c, names)
            told = {k: s for k, s in self._moved.items() if s is None or s}; self._moved = {}; prime(self, told); below = {}
            for k, s in told.items():
                if 'nodirty' in SAB: break
                if 'onename' in SAB and s and len(s) > 1: s = set(sorted(s)[1:]); STAT['sabotaged'] += 1
                self._fan_out(k[:2], k[2], below, s)
            for k, s in below.items():
                if k[:2] in members and not any(k in c for c in loops): self._schedule(waiting, k, s)
    finally: self._moved = None; self._batching = False
def cycle(self, m, part, names):
    """The least fixpoint of the keys of one data cycle: for ``names``, or for everyone."""
    STAT['cycles'] += 1; ks = sorted(part); m.bound()
    if names is not None and any(s[0] != '...' or self._node(*s) is None for s in names): names = None
    prefetch(self, ks, dict.fromkeys(ks, names)); before = {}
    if 'noclear' not in SAB:
        for k in ks:
            if names is None: self._clear_derived_key(k); moved(self, k, None); continue
            node = self._node(k[1], k[0], k[2]); stars, neg, upos = self._residue_state(*k); n2, out = set(neg), []
            if node is None: continue
            for s in sorted(names):
                n = self._node(*s)
                if (n.type, n.predicate) in stars: n2.add(n.id)
                elif (m.load_rect([node.id], [n.id]) or m.row(n.id, node.id)) and m.row(n.id, node.id).d: out.append((s, False))
            if n2 != set(neg): self._store_residue(*k, stars, n2, set(upos))
            if out: self._later(k, out, lambda k=k: self._gc_public_node(*k))
        self._drain()
    work, steps = deque(ks), 0
    while work:
        k = work.popleft(); steps += 1; before = self._moved; self._moved = {}
        if steps > (len(ks) + 1) * (len(m.byid) + 10): raise P.InvariantViolation(f'recursive component did not converge (cycle {ks[:4]})')
        changed = self.reconcile(*k) if names is None else self.reconcile_subjects(*k, names); self._drain(); now, self._moved = self._moved, before
        for x, s in now.items(): moved(self, x, s)
        if changed:
            below = {}; self._fan_out(k[:2], k[2], below, None)
            for x in self._scc_requeue({k: sorted(below)}, k):
                if x in part and x not in work: work.append(x)
    for k in ks: self._gc_public_node(*k)
def component():
    over(DP, '_solve_scc')(lambda self, m, sid, scheduled: solve(self, sid, scheduled))
    park = DP._park_scc_keys
    def _park(self, keys, parked, settled):
        if ov(self.idx) is not None:
            for k in keys:
                sid = self.compiled.plans[k[:2]].scc
                if sid is not None and sid not in settled:
                    at = self.__dict__.setdefault('_scc_scope', {}).setdefault(sid, {}); at[k] = None if keys[k] is None or at.get(k, 0) is None else (at.get(k) or set()) | keys[k]
        park(self, keys, parked, settled)
    DP._park_scc_keys = _park

# ------------------------------------------------------------------------------------------------ the write call
def triples(ruleset, ops):
    from zanzibar.schema import Entity, RelationalTriple
    for op, raw in ops:
        for d in ruleset.apply(RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), Ellipsis if raw[0] == '...' else raw[0])):
            yield op, ('...' if d.subject_predicate is Ellipsis else d.subject_predicate, d.subject.type, d.subject.name, d.relation, d.object.type, d.object.name)
def write(widx, proc, ruleset, ops):
    """All edges of one write and their cascade as ONE call; what the edges read is read, and their new nodes made, together."""
    with call(widx.idx):
        m = ov(widx.idx); wm = OB.outbox_watermark(m.s, m.st); todo = list(triples(ruleset, ops)); K = lambda x: ((x[0], x[1], x[2], 'any' if x[2] == '*' else ''), (x[3], x[4], x[5], 'all' if x[5] == '*' else ''))
        d = m.keys(k for _, x in todo for k in K(x)); new = [k for k in dict.fromkeys(k for op, x in todo if op == 'add' for k in K(x)) if d[k] is None and k[3] == '']
        if new: m.create(new)
        m.prepare([(d[a].id, d[b].id) for _, x in todo for a, b in (K(x),) if d[a] and d[b]])
        for op, x in todo: (widx.add_tuple if op == 'add' else widx.remove_tuple)(*x)
        if proc is not None: proc.run_cascade(wm)
def calls():
    """Every public write is a call of its own; ``write`` makes one of a whole write.  Whatever is not rewritten runs shipped."""
    def as_call(cls, name, how):
        real = getattr(cls, name)
        def f(self, *a, **k):
            with how(self if cls is RI else self.idx): return real(self, *a, **k)
        f.__name__ = name; setattr(cls, name, f)
    for n in ('add_tuple', 'remove_tuple', '_add_tuple_trusted', '_remove_tuple_trusted'): as_call(WI, n, call)
    for n in ('add_edge', 'remove_edge', 'add_edge_by_id', 'remove_edge_by_id'): as_call(RI, n, call)
    for n in ('run_cascade', 'reconcile', 'reconcile_subjects', 'reconcile_subject'): as_call(DP, n, call)
    for n in ('reconcile', 'reconcile_subjects'):
        def staged(self, t, rel, name, *a, real=getattr(DP, n)): step(self, (t, rel, name)); return real(self, t, rel, name, *a)
        staged.__name__ = n; setattr(DP, n, staged)
    as_call(RI, 'remove_node', plain); as_call(WI, 'remove_node', plain); as_call(WI, 'backfill', plain); as_call(DP, 'backfill', plain); as_call(DP, 'audit_fixpoint', plain)
def outbox():
    real_rows, real_wm = OB.outbox_rows, OB.outbox_watermark
    def rows(session, store_id, after=0):
        m = opened(session, store_id); return real_rows(session, store_id, after) if m is None else m.rows_after(after, real_rows)
    def wm(session, store_id):
        m = opened(session, store_id); w = real_wm(session, store_id) if m is None else seam.shipped(real_wm, session, store_id)
        if m is not None and not m.flips and not m.spilt: m.wm0 = w
        return w
    OB.outbox_watermark = wm; seam.OB_WM = real_wm
    from zanzibar.store import apply as AP; AP.outbox_watermark = wm
    return rows
LIVE = []
def opened(session, store_id): return next((m for m in LIVE if m.s is session and m.st == store_id and ov(m.idx) is m), None)

def install():
    global WIDE
    was = {c: dict(vars(c)) for c in (RI, DP, WI)}
    init = seam.Overlay.__init__
    def live(self, idx): init(self, idx); LIVE[:] = [m for m in LIVE if ov(m.idx) is m] + [self]
    seam.Overlay.__init__ = live
    rows = outbox(); reads(); stratum()
    # the rows of a round come from the overlay, in every copy of the function the step 3 loop made
    seen = set()
    def dig(f):
        if id(f) in seen or not hasattr(f, '__globals__'): return
        seen.add(id(f))
        if 'outbox_rows' in f.__globals__: f.__globals__['outbox_rows'] = rows
        for c in f.__closure__ or (): dig(c.cell_contents)
    dig(DP._run_cascade); P.outbox_rows = rows
    text = MAP(); ns = dict(vars(P), prime=prime, outbox_rows=rows, ov=ov); exec(text, ns); DP._map_deltas_to_keys = ns['_map_deltas_to_keys']
    bumped = DP._fan_out_bumped
    def _bumped(self, keys): prime(self, self._bumped); bumped(self, keys)
    DP._fan_out_bumped = _bumped
    later = DP._later
    def _later(self, key, edges, tail):
        if self.__dict__.get('_batching'): self.__dict__.setdefault('_jobs', []).append((key, edges, tail)); return
        later(self, key, edges, tail)
    DP._later = _later
    WIDE = DP._reconcile_subjects; few(); component(); calls()
    # without an open call every method that existed is the shipped one
    for c, old in was.items():
        for name, new in list(vars(c).items()):
            a = old.get(name)
            if a is None or a is new or name in PUBLIC or not callable(a): continue
            def pick(self, *x, _a=a, _n=new, _c=c, **k): return (_a if ov(self if _c is RI else self.idx) is None else _n)(self, *x, **k)
            pick.__name__ = name; setattr(c, name, pick)
PUBLIC = {'add_tuple', 'remove_tuple', '_add_tuple_trusted', '_remove_tuple_trusted', 'add_edge', 'remove_edge', 'add_edge_by_id', 'remove_edge_by_id', 'run_cascade', 'reconcile', 'reconcile_subjects', 'reconcile_subject', 'remove_node', 'backfill', 'audit_fixpoint'}
def MAP():
    import inspect, textwrap
    s = textwrap.dedent(inspect.getsource(SHIP_MAP)); a = '    node_by_id: dict[int, Node | None] = {}\n'; b = '    for (o_type, o_pred, o_name), scope in changed.items():\n'; assert s.count(a) == s.count(b) == 1
    s = s.replace(a, '    _ids = {r.subject_node_id for r in rows}; _got = self.idx._load_nodes(sorted(_ids)); node_by_id = {i: _got.get(i) for i in _ids}\n    if ov(self.idx): ov(self.idx).referencing([i for i in _ids if node_by_id[i] is None])\n')
    return s.replace(b, '    prime(self, changed)\n' + b)
SHIP_MAP = DP._map_deltas_to_keys
