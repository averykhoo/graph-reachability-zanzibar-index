"""Private prototype: the glue on the seam.  ``install()`` patches the shipped classes; every patch is used only inside an open write
call (``seam.call``), so without one the shipped code runs.  Four parts: the reads and writes of the write path answered by the
overlay; a change handed on in blocks (``mapping``, ``below``); the rounds of the cascade, each stratum evaluated a relation at a time along
the longer side (``work``, over sets.py) and written as blocks; a recursive component solved in dependency order, one batch per depth."""
import os, sys
from pathlib import Path
from collections import Counter, deque
HERE = Path(__file__).resolve().parent; sys.path[:0] = [str(HERE)]
import seam, sets
from seam import pieces, RI, DP, WI, P, OB, FAKE, STAT, SAB, NONE, NOROWS, FEW, ov, call, plain, Inc
from zanzibar.graphindex.cascade_mark import note_write
from zanzibar.schema.boolean import LeafFamily, DerivedFamily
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
        if subject_ids is None: m.load_in(objs); return [(o, s, r.d) for o in objs for s, r in m.by_o.get(o, NOROWS).items() if r.n > 0]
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
    if hasattr(WI, '_write_people'): over(WI, '_write_people')(lambda self, m, *a, **k: False)      # newer src than c1128f0: its batch is SQL of its own; False: one by one, through the overlay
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
            if self.__dict__.get('_moved') is not None: self._moved.add((t, rel), (name,), names)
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

# ------------------------------------------------------------------------------------------------ what must be evaluated, or what changed
MISSING = object()
class Scopes:
    """What must be evaluated, or what changed: ``{(type, relation): {name: scope}}``.  A scope is a frozenset of people, or None for EVERYONE; equal scopes are ONE object, so that
    whatever carries the same change can be taken together, by identity."""
    def __init__(self): self.at, self.same, self.both = {}, {}, {}
    def one(self, scope): return None if scope is None else self.same.setdefault(scope, scope)
    def add(self, k, names, scope):
        if scope is not None:
            if not scope: return
            scope = self.one(scope if type(scope) is frozenset else frozenset(scope))
        at = self.at.setdefault(k, {})
        for n in names:
            have = at.get(n, MISSING)
            if have is MISSING: at[n] = scope
            elif have is scope or have is None: pass
            elif scope is None: at[n] = None
            else:
                x = self.both.get((id(have), id(scope)))
                if x is None: x = self.both[id(have), id(scope)] = self.one(have | scope)
                at[n] = x
    def flat(self): return {(*k, n): s for k, at in self.at.items() for n, s in at.items()}
def below(self, m, changed, out, feeders):
    """The dependents of what changed, a relation at a time: each gets the scope of the object above it (``_fan_out``, and pass 2 of ``_map_deltas_to_keys``, whose comments say why each scope is enough)."""
    c = self.compiled; want = []
    for k, at in changed.at.items():
        t, r = k
        for e in (c.dependents.get(k, ()) if isinstance(c.namespace.get(k), DerivedFamily) else ()): want.append((k, at, e, 'computed' if e.via == 'computed' else e.via))
        if feeders:
            for e in c.tupleset_feeders.get(k, ()): out.add(e.dependent, at, None)              # a changed parent moves whoever the old or the new one admits
            for e in c.target_feeders.get(k, ()): want.append((k, at, e, e.via)); e.via == 'computed' or want.append((k, at, e, 'star'))
    ask = {}
    for k, at, e, via in want:
        if via == 'ttu': src = m.family('...', k[0], at); ids = [x.id for n in at if (x := src[n]) is not None]
        elif via == 'userset': src = m.family(k[1], k[0], at); ids = [x.id for n in at if (x := src[n]) is not None]
        elif via == 'star': x = m.keys([('...', k[0], '*', 'any')])['...', k[0], '*', 'any']; ids = [x.id] if x else []
        else: continue
        ask.setdefault((e.dependent[0], e.leaf if via == 'userset' else e.tupleset_rel), set()).update(ids)
    again = {}
    for tp, ids in ask.items(): again.setdefault(frozenset(ids), set()).add(tp)
    for ids, tps in again.items():
        if ids: m.reach(sorted(ids), {t for t, _ in tps}, {p for _, p in tps})                 # asked for all of them at once
    for k, at, e, via in want:
        if via == 'computed':
            by = {}
            for n, s in at.items(): by.setdefault(s, []).append(n)
            for s, ns in by.items(): out.add(e.dependent, ns, s)
            continue
        if via == 'star':
            x = m.keys([('...', k[0], '*', 'any')])['...', k[0], '*', 'any']
            if x is not None: out.add(e.dependent, m.names(x.id, e.dependent[0], e.tupleset_rel), None)
            continue
        src = m.family('...' if via == 'ttu' else k[1], k[0], at); scope = {src[n].id: s for n, s in at.items() if src[n] is not None}
        for i, names in m.leads(list(scope), e.dependent[0], e.leaf if via == 'userset' else e.tupleset_rel): out.add(e.dependent, names, scope[i])
def mapping(self, m, blocks):
    """``_map_deltas_to_keys`` on blocks: the people of a block are named once, its objects are taken a relation at a time.  Same answer: a key's scope is the union over its pairs."""
    c = self.compiled; out, changed = Scopes(), Scopes(); blocks = list(blocks); ids = {x.id for b in blocks for x in b.subs}; got = m.ids(ids); dead = [i for i in ids if got[i] is None]
    if dead:                                                            # (A) whoever still records a dead subject
        refs = m.referencing(dead); at = m.ids(o for i in dead for o in refs[i])
        for i in dead:
            for o in refs[i]:
                if at[o] is not None: out.add((at[o].type, at[o].predicate), (at[o].name,), None)
    ok, said = {}, {}
    def scope(subs):
        got = said.get(subs)
        if got is None:
            who = [(x.predicate, x.type, x.name) for x in (subs if 'mapname' not in SAB or len(subs) < 2 else subs[1:])]
            for s in who:
                if s not in ok: ok[s] = self._nameable(s)
            got = said[subs] = (frozenset(who) if all(ok[s] for s in who) else None, any(s[0] != '...' for s in who))
        return got
    for b in blocks:
        who, usersets = scope(b.subs); fams = {}
        for o in b.objs: fams.setdefault((o.type, o.predicate), []).append(o.name)
        for k, names in fams.items():
            fam = c.namespace.get(k)
            if isinstance(fam, LeafFamily):
                if '*' in names: raise P.InvariantViolation('wildcard-object delta mapped to a derived key (a wildcard-object shape the compiler should have refused reached the cascade)')
                out.add((k[0], fam.owner_relation), names, None if fam.kind == 'userset-storage' and usersets else who)
            if c.tupleset_feeders.get(k) or c.target_feeders.get(k) or c.dependents.get(k): changed.add(k, names, who)
    below(self, m, changed, out, True); return out

# ------------------------------------------------------------------------------------------------ a stratum: read together, evaluated by sets, written as blocks
class Out:
    """What an evaluation changes: ``edges`` [(gained, type, relation, person ids, people without a node, objects)], ``notes`` {(type, relation, object): (stars, neg, upos, userset records)}, ``whole`` the keys evaluated for everyone."""
    def __init__(self): self.edges, self.notes, self.whole = [], {}, set()
def stretches(self, m, todo):
    """The keys in stretches whose stored parents are read together, each with its frames: ``[{(t, rel): (frame, {name: scope})}]``."""
    top = max(1, min(2000, seam.BOUND)); units = [(k, n) for k in sorted(todo) for n in sorted(todo[k])]
    for some in pieces(units, top):
        by = {}
        for k, n in some: by.setdefault(k, []).append(n)
        yield by
def frames(self, m, by):
    asks = {}
    for (t, rel), names in by.items():
        for n in self.compiled.plans[t, rel].leaf_nodes:
            k = sets.key_of(n)
            if k[0] in ('userset', 'ttu'): asks.setdefault(t, {}).setdefault(k[1] if k[0] == 'userset' else k[2], {}).update(dict.fromkeys(names))
    for t, a in asks.items(): sets.stored(self, m, t, a)
    return {k: sets.Frame(self, m, *k, names) for k, names in by.items()}
def cut(self, m, todo):
    """The keys of one stratum (or of one depth of a component) in pieces that each read at most the bound.  They do not read each other, so any cut is right.  Named people: names times
    operands.  Everyone: the operands' sides, counted when there are many."""
    for by in stretches(self, m, todo):
        m.bound(); fs = frames(self, m, by); wide = len(self.subject_shapes); size = {}; every = [(k, n) for k, ns in by.items() for n in ns if todo[k][n] is None]
        if len(every) > FEW:
            ops = {x for k, n in every for x in [*fs[k].operands(n), (*k, n)]}; d = m.keys([(r, t, n, '') for t, r, n in ops]); have = {x: d[x[1], x[0], x[2], ''].id for x in ops if d[x[1], x[0], x[2], ''] is not None}; m.sizes(have.values(), ()); size = {x: m.ahead(i) for x, i in have.items()}
        def weigh(u):
            k, n = u; s = todo[k][n]; return sum(size.get(x, 0) for x in [*fs[k].operands(n), (*k, n)]) if s is None and size else 0 if s is None else fs[k].weight(n) * (len(s) + wide)
        units = [(k, n) for k, ns in by.items() for n in ns]; parts = m.cut(units, weigh)
        if len(parts) == 1: yield fs, by, parts[0][1]; continue
        for part, w in parts:
            some = {}
            for k, n in part: some.setdefault(k, []).append(n)
            yield None, some, w
def work(self, m, todo):
    """Evaluate ``{(type, relation): {object: scope}}``, none of which reads another, and write what changed.  Whether anything did."""
    changed = False
    for fs, by, w in cut(self, m, todo):
        epoch = m.memo; m.bound(w)
        if fs is None or m.memo is not epoch: fs = frames(self, m, by)       # forgotten in between
        changed |= write_out(self, m, evaluate(self, m, fs, todo))
    return changed
def evaluate(self, m, fs, todo):
    # ---- everything that will be read, together
    groups = []                                                         # [frame, scope, names]
    for k, f in fs.items():
        by = {}
        for n in f.names: by.setdefault(todo[k][n], []).append(n)
        groups += [[f, s, ns] for s, ns in by.items()]
    STAT['evaluations'] += len(groups); STAT['keys'] += sum(len(g[2]) for g in groups); scopes = {g[1] for g in groups if g[1] is not None}; stars = [(p, t, '*', 'any') for t, p in self.subject_shapes]
    m.keys([(r, t, n, '') for f in fs.values() for (t, r), ns in f.reads.items() for n in ns] + stars + [(*s, '') for who in scopes for s in who]); d = m.bykey; tainted = self.compiled.tainted
    m.residues([x.id for f in fs.values() for (t, r), ns in f.reads.items() if (t, r) in tainted for at in (m.fam[r, t],) for n in ns if (x := at[n]) is not None])
    gone = {s for who in scopes for s in who if d[*s, ''] is None}
    if gone:                                                            # THE DEAD-NODE BARRIER: a person without a node, and a residue that records a dead id: nothing says whose it was, so everyone
        more = []
        for g in groups:
            f, who, ns = g
            if who is None or not who & gone: continue
            at = {n: m.res[x.id] for n in ns if (x := m.fam[f.rel, f.t][n]) is not None and m.res.get(x.id) is not None}; ids = {i for r in at.values() for i in (*r[1], *r[2])}; got = m.ids(ids)
            bad = {n for n, r in at.items() if any(got[i] is None for i in (*r[1], *r[2]))}
            if bad and 'nobarrier' not in SAB: g[2] = [n for n in ns if n not in bad]; more.append([f, None, sorted(bad)])
        groups += more
    rects, whole = {}, []; star_ids = [d[k].id for k in stars if d[k] is not None]
    def reads_of(f, ns):
        if len(ns) == len(f.names): return f.ids()
        t, r = f.t, f.rel; return [x.id for n in ns for a, b, c in [(t, r, n), *f.operands(n)] if (x := m.fam[b, a][c]) is not None]
    for f, who, ns in groups:
        if ns: whole.extend(reads_of(f, ns)) if who is None else rects.setdefault(who, []).extend(reads_of(f, ns))
    if whole: m.load_in(whole)
    m.load_rects((ids, star_ids + [d[*s, ''].id for s in who if d[*s, ''] is not None]) for who, ids in rects.items())            # two lists, for ANY named scope (correction 6)
    if whole:                                                           # who reaches an operand of an object evaluated for everyone, and whom its residues name
        ids = set()
        for o in whole:
            ids.update(m.by_o.get(o, NOROWS)); r = m.res.get(o)
            if r is not None: ids |= r[1]; ids |= r[2]
        m.ids(ids); m.keys([s for f, who, ns in groups if who is None for n in ns for s in named_by(f, n)])
    # ---- and now nothing is
    out = Out(); m.closed = 'blind' not in SAB; must = m.must
    if 'blind' in SAB:
        m.must = lambda *a: None
    try:
        for f in fs.values(): f.resolve()
        for f, who, ns in groups:
            if not ns: continue
            if who is None:
                for n in ns: everyone(self, m, f, n, out)
            else: named(self, m, f, who, ns, out)
    finally:
        m.closed = False
        if 'blind' in SAB: del m.must
    return out
def named_by(f, n):
    """The usersets an object's own grants and parents name, as node keys: they may have no node."""
    return [(r, a, x, '') for l in f.many for a, r, x in l.of[n]]
def named(self, m, f, who, ns, out):
    """One (relation, change): the people of ``who`` on the objects ``ns``, once, along the longer side."""
    t, rel, d, res = f.t, f.rel, m.bykey, f.res; U, gone, usersets = {}, {}, []
    for s in who:
        if s[0] != '...': usersets.append(s); continue
        x = d[*s, '']; shape = s[1], s[0]
        if x is not None: U.setdefault(shape, set()).add(x.id)
        else:                                                           # nobody records them, so the star answers for them: one stand-in for all of a type
            i = -1 - self.subject_shapes_at(shape); U.setdefault(shape, set()).add(i); gone.setdefault(i, []).append(s)
    every = set().union(*U.values()); live = [i for i in every if i > 0]; mine = f.idof; whole = len(ns) == len(f.names); inside = None if whole else set(ns)
    if live:
        for l in f.leaves.values():
            for at in (l.plain, l.derived): at and m.must(at if whole else [i for n in ns for i in f.at(l, n) if i in at], live)
        m.must([mine[n] for n in ns if n in mine], live)
    noted = [(n, *r[:2]) for n in ns if (r := res.get(n)) is not None and (r[0] or r[1])]; fix = {}
    if (len(every) <= len(ns) if SIDE is None else SIDE == 'across'):
        STAT['across'] += len(every); gain, loss = {}, {}
        for shape, ids in U.items():
            cov = {n for n, stars, _ in noted if shape in stars}
            for i in ids:
                should = f.across(i, shape)
                if inside is not None: should = should & inside
                rows = m.by_s.get(i, NOROWS); held = {f.own[o] for o in f.own.keys() & rows.keys() if rows[o].d > 0}
                if inside is not None: held &= inside
                want = should - cov if cov else should
                if want != held:
                    if (a := want - held): gain.setdefault(frozenset(a), []).append(i)
                    if (b := held - want): loss.setdefault(frozenset(b), []).append(i)
                if i > 0:
                    for n, stars, neg in noted:
                        a = shape in stars and n not in should
                        if a != (i in neg): fix.setdefault(n, []).append((i, a))
        for how, by in ((True, gain), (False, loss)):
            for names, ids in by.items(): out.edges.append((how, t, rel, frozenset(i for i in ids if i > 0), [s for i in ids if i < 0 for s in gone[i]], sorted(names)))
    else:
        STAT['down'] += len(ns); memo = {}; notes = {n: r for n, *r in noted}; by = {}
        for n in ns:
            should = f.down(n, U, every, memo); stars, neg = notes.get(n, (NONE[0], NONE[0])); cov = set().union(*(U[x] for x in stars if x in U)) if stars else ()
            at = m.by_o.get(mine[n], NOROWS) if n in mine else NOROWS; held = {i for i in at.keys() & every if at[i].d > 0}; want = should.difference(cov) if cov else should
            if want != held:
                for how, x in ((True, want - held), (False, held - want)):
                    if x: by.setdefault((how, frozenset(x)), []).append(n)
            if n in notes:
                now = {i for i in cov if i > 0 and i not in should}; was = neg & every
                if now != was: fix[n] = [(i, True) for i in now - was] + [(i, False) for i in was - now]
        for (how, ids), names in by.items(): out.edges.append((how, t, rel, frozenset(i for i in ids if i > 0), [s for i in ids if i < 0 for s in gone[i]], names))
    for n in ns if usersets else fix:
        stars, neg, upos = res.get(n, NONE); n2 = neg
        if n in fix: n2 = set(neg); n2.difference_update(i for i, a in fix[n] if not a); n2.update(i for i, a in fix[n] if a)
        say = {}
        for s in usersets:
            y = d[*s, '']; should = f.one(n, s, y); cov = (s[1], s[0]) in stars; a, b = cov and not should, should and not cov; i = y.id if y is not None else None
            if (a or b) and i is None or i is not None and (a != (i in neg) or b != (i in upos)): say[s] = a, b
        if n2 is not neg or say: out.notes[t, rel, n] = stars, n2, upos, say
def everyone(self, m, f, n, out):
    """One object for everyone who can need a record: whoever reaches an operand, whoever a residue names, whoever holds an edge; the rest have the star's answer."""
    STAT['everyone'] += 1; t, rel = f.t, f.rel; own = f.idof.get(n); old = f.res.get(n, NONE); mine = m.by_o.get(own, NOROWS) if own is not None else NOROWS
    held = {i for i, r in mine.items() if r.d > 0}; ids = {*held, *old[1], *old[2]}
    for l in f.leaves.values():
        for o in f.at(l, n):
            m.must((o,), ()); ids.update(i for i, r in m.by_o.get(o, NOROWS).items() if r.n > 0); r = m.res[o] if o in l.derived else None
            if o not in m.full_o: raise seam.UndeclaredRead(f'who reaches node {o} was never read')
            if r is not None: ids |= r[1]; ids |= r[2]
    U, usersets = {}, dict.fromkeys(k[:3] for k in named_by(f, n))
    for i in ids:
        x = m.byid[i]
        if x is None or x.wildcard != '': continue
        if x.predicate == '...': U.setdefault((x.type, '...'), set()).add(i)
        else: usersets[x.key[:3]] = None
    every = set().union(*U.values()); should = f.down(n, U, every, {}); stars = frozenset(f.star_shapes(n)); cov = set().union(*(U[x] for x in stars if x in U))
    want = should - cov; held &= every; neg, say = cov - should, {}
    for how, x in ((True, want - held), (False, held - want)):
        if x: out.edges.append((how, t, rel, frozenset(x), [], [n]))
    for s in sorted(usersets):
        y = m.bykey[*s, '']; ok = f.one(n, s, y); c = (s[1], s[0]) in stars
        if ok != c: say[s] = c, ok
    out.whole.add((t, rel, n)); out.notes[t, rel, n] = stars, neg, frozenset(), say
def write_out(self, m, out):
    """The records, then all gains, then all losses, then the nodes nobody needs any more."""
    freed, public, idx = set(), {}, self.idx
    for (t, rel, n), (stars, neg, upos, say) in out.notes.items():
        x = m.bykey.get((rel, t, n, '')); old = (m.residues([x.id])[x.id] if x else None) or NONE; whole = (t, rel, n) in out.whole; neg, upos = set(neg), set(upos)
        for s, (a, b) in say.items():
            y = m.bykey[*s, ''] if (*s, '') in m.bykey else m.keys([(*s, '')])[*s, '']; i = y.id if y is not None else None
            if a or b:                                                  # a recorded userset lives on its record alone: explicit
                y = idx.node(*s, create_if_missing=True, implicit=False)
                if i is None: self.widx._ensure_bridges(y); i = y.id
            if i is None: continue
            (neg.add if a else neg.discard)(i); (upos.add if b else upos.discard)(i)
            if not whole and not a and not b: freed.add(i)
        if (stars, neg, upos) == old: continue
        self._store_residue(t, rel, n, stars, neg, upos); public[t, rel, n] = None
        if whole: freed |= (old[1] | old[2]) - neg - upos
    for how, t, rel, _, _, names in out.edges:
        if not how: public.update(dict.fromkeys((t, rel, n) for n in names))
    if not out.edges and not public: return False
    finish(self, m, out.edges)
    self._gc = []
    for i in sorted(freed): self._gc_subject_node(i)
    self._gc += public; gc_many(self, None); return True
def finish(self, m, edges):
    """Derived edges as blocks, all gains before all losses."""
    if not edges: return
    info = self.widx.schema_info; crossed = {t for t, _ in info.crossable_shapes}; bridged = {*info.bridged_in_shapes, *info.bridged_out_shapes}; mine = self.__dict__.get('_moved'); new = []
    for how, t, rel, ids, gone, names in edges:
        if mine is not None: mine.add((t, rel), names, frozenset(gone) | {m.byid[i].key[:3] for i in ids})
        if how: at = m.family(rel, t, names); new += [(rel, t, n, '') for n in names if at[n] is None]
    if new: m.create(list(dict.fromkeys(new)), implicit=False)
    if 'losssign' in SAB: edges = [(True, *e[1:]) for e in edges]; STAT['sabotaged'] += 1
    for want, sign in ((True, 1), (False, -1)):
        by = {}
        for how, t, rel, ids, gone, names in edges:
            if how != want: continue
            at = m.family(rel, t, names); objs = [at[n] for n in names]
            if want:
                for x in objs:
                    if x.implicit: x.implicit = False; m.touched[x.id] = x
                    if t in crossed or (t, rel) in bridged: self.widx._ensure_bridges(x)
            odd = [s for i in ids if (s := m.byid[i].key[:3])[1] in crossed] if crossed else []
            for s in (*gone, *odd):
                for n in names: STAT['odd'] += 1; self._write_derived(s, t, rel, n, add=want)
            if odd: ids = frozenset(i for i in ids if m.byid[i].type not in crossed)
            if ids: by.setdefault(ids, []).extend(x.id for x in objs)
        if by:
            self.widx.processor_writes = True
            try: note_write(self.widx, 'add_tuple' if want else 'remove_tuple', derived_write=True)
            finally: self.widx.processor_writes = False
            m.people(list(by.items()), sign)

# ------------------------------------------------------------------------------------------------ the rounds
def bumped(self, m, out):
    was, self._bumped = self._bumped, {}
    if was and 'nobump' not in SAB:
        ch = Scopes()
        for (t, r, n), s in was.items(): ch.add((t, r), (n,), s)
        below(self, m, ch, out, False)
def one(self, m, k, scope): return work(self, m, {k[:2]: {k[2]: scope if scope is None else frozenset(scope)}})
def cascade():
    DP.subject_shapes_at = lambda self, s: self.__dict__.setdefault('_shape_no', {}).setdefault(s, len(self._shape_no))
    over(DP, '_reconcile')(lambda self, m, t, rel, n: one(self, m, (t, rel, n), None))
    over(DP, '_reconcile_subjects')(lambda self, m, t, rel, n, who: one(self, m, (t, rel, n), frozenset(who)))
    over(DP, '_solve_scc')(lambda self, m, sid, scheduled: solve(self, sid, dict.fromkeys(scheduled)))
    over(DP, '_run_cascade')(run)
def run(self, m, start):
    """The shipped rounds (``DeltaProcessor._run_cascade``, whose comments give the reasons), on blocks: map what flipped, park the recursive components, evaluate stratum by stratum."""
    c = self.compiled; plans = c.plans; parked, settled = {}, set()
    if id(c) not in CHECKED and 'notables' not in SAB: sets.check_tables(self); CHECKED[id(c)] = c
    def hear():
        nonlocal start
        blocks = list(P.outbox_rows(self.session, self.store_id, start)); start = max((b.id for b in blocks), default=start); todo = mapping(self, m, blocks); bumped(self, m, todo)
        if self._tier_union is not None or '_tier_schedule' in self.__dict__: self._tier_schedule(todo.flat())
        return todo.at
    while True:
        for _ in c.strata:
            todo = hear()
            for k in [k for k in todo if plans[k].scc is not None]:
                at = todo.pop(k); sid = plans[k].scc
                if sid not in settled: parked.setdefault(sid, Scopes()).at.setdefault(k, {}); [parked[sid].add(k, (n,), s) for n, s in at.items()]
            if not todo: break
            by = {}
            for k, at in todo.items(): by.setdefault(plans[k].stratum, {})[k] = at
            for level in sorted(by):
                if 'reconcile' in self.__dict__:                        # a test watches every object: one group an object
                    for k, at in sorted(by[level].items()):
                        for n in sorted(at): self.reconcile(*k, n) if at[n] is None else self.reconcile_subjects(*k, n, set(at[n]))
                else: work(self, m, by[level])
        if not parked: break
        sid = self._next_parked_scc(parked)
        if sid in settled: raise P.InvariantViolation(f'cascade solved recursive SCC {sid} twice')
        solve(self, sid, parked.pop(sid).flat()); settled.add(sid)
    left = hear(); self._settle = None
    if not left: return
    keys = tuple(sorted((*k, n) for k, at in left.items() for n in at)); changed = tuple(k for k in keys if self.reconcile(*k)); self._settle = P.SettlePass(keys=keys, changed=changed)
    if changed: raise P.InvariantViolation(f'cascade failed to quiesce after {len(c.strata)} strata rounds; the settle pass CHANGED derived state at {list(changed)}')
    tail = hear()
    if tail: raise P.InvariantViolation(f'cascade failed to quiesce: the settle pass was a fixpoint at {list(keys)} but still emitted deltas')
CHECKED = {}; SIDE = os.environ.get('SIDE')                          # across | down: force one way of evaluating named people (the fuzz runs both)

# ------------------------------------------------------------------------------------------------ a recursive component, in dependency order
def nest(flat):
    out = {}
    for (t, r, n), s in flat.items(): out.setdefault((t, r), {})[n] = s if s is None else frozenset(s)
    return out
def solve(self, sid, waiting):
    """Evaluate the scheduled keys and, below them, only the keys an input of which changed; each key once, after every changed key it can
    depend on.  A key is READY when none of the keys above it (its transitive inputs in the component) is waiting.  Reads go UP from the
    waiting keys, never through the whole subtree.  A key above itself is on a data cycle: its cycle is cleared for the people in question
    and iterated from empty, because a pair on a cycle can hold itself up."""
    m = ov(self.idx); members = set(self.compiled.sccs[sid]); waiting = dict(waiting); STAT['solves'] += 1
    for k in waiting:
        if k[:2] not in members: raise P.InvariantViolation(f'_solve_scc({sid}): key {k} is not a member of SCC {sorted(members)}')
    inputs, above = {}, {}; rounds = 0
    def climb(ks):
        """``above[k]`` for every k of ``ks``: read level by level, everything of one level together."""
        new = [k for k in ks if k not in inputs]
        while new:
            nxt = set(); at = nest(dict.fromkeys(new))
            for by in stretches(self, m, at) if 'climbread' not in SAB else [{k: sorted(v) for k, v in at.items()}]:      # their stored parents and grants, forgotten again when there are many; only names are kept
                m.bound()
                for k, f in frames(self, m, by).items():
                    for n in f.names: inputs[*k, n] = {o for o in f.operands(n) if o[:2] in members}; nxt |= inputs[*k, n]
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
    self._moved = Scopes()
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
                if k in cyc: loops[cyc[k]] = None if waiting[k] is None or loops.get(cyc[k], 0) is None else waiting[k] | (loops.get(cyc[k]) or frozenset())
            for k in [*plain_, *(x for c in loops for x in c)]: waiting.pop(k, None)
            self._moved = Scopes(); STAT['solve_keys'] += len(plain_)
            if plain_: work(self, m, nest(plain_))
            for c, names in loops.items(): cycle(self, m, c, names)
            told, down = self._moved, Scopes(); self._moved = Scopes()
            if 'onename' in SAB:
                for at in told.at.values():
                    for n, s in at.items():
                        if s and len(s) > 1: at[n] = frozenset(sorted(s)[1:]); STAT['sabotaged'] += 1
            if 'nodirty' not in SAB: below(self, m, told, down, False)
            for k, s in down.flat().items():
                if k[:2] in members and not any(k in c for c in loops): self._schedule(waiting, k, s)
    finally: self._moved = None
def cycle(self, m, part, names):
    """The least fixpoint of the keys of one data cycle: for ``names``, or for everyone."""
    STAT['cycles'] += 1; ks = sorted(part); m.bound()
    if names is not None and any(s[0] != '...' or self._node(*s) is None for s in names): names = None
    if 'noclear' not in SAB:
        for k in ks:
            if names is None: self._clear_derived_key(k); self._moved.add(k[:2], (k[2],), None); continue
            node = self._node(k[1], k[0], k[2]); stars, neg, upos = self._residue_state(*k); n2, out = set(neg), []
            if node is None: continue
            if 'midway' not in SAB and any(self._node(*s) is None for s in names): return cycle(self, m, part, None)        # the key before took somebody's last edge and the node with it: nobody can be named by it any more, so everyone, from empty
            m.load_rect([node.id], [self._node(*s).id for s in names])
            for s in sorted(names):
                n = self._node(*s)
                if (n.type, n.predicate) in stars: n2.add(n.id)
                elif (r := m.row(n.id, node.id)) and r.d: out.append(n.id)
            if n2 != set(neg): self._store_residue(*k, stars, n2, set(upos))
            if out: finish(self, m, [(False, *k[:2], frozenset(out), [], [k[2]])]); self._gc_public_node(*k)
    work_, steps = deque(ks), 0
    while work_:
        k = work_.popleft(); steps += 1
        if steps > (len(ks) + 1) * (len(m.byid) + 10): raise P.InvariantViolation(f'recursive component did not converge (cycle {ks[:4]})')
        if one(self, m, k, names):
            told = {}; self._fan_out(k[:2], k[2], told, None)
            for x in self._scc_requeue({k: sorted(told)}, k):
                if x in part and x not in work_: work_.append(x)
    for k in ks: self._gc_public_node(*k)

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
    was = {c: dict(vars(c)) for c in (RI, DP, WI)}
    init = seam.Overlay.__init__
    def live(self, idx): init(self, idx); LIVE[:] = [m for m in LIVE if ov(m.idx) is m] + [self]
    seam.Overlay.__init__ = live
    P.outbox_rows = outbox(); reads(); cascade(); calls()
    # without an open call every method that existed is the shipped one
    for c, old in was.items():
        for name, new in list(vars(c).items()):
            a = old.get(name)
            if a is None or a is new or name in PUBLIC or not callable(a): continue
            def pick(self, *x, _a=a, _n=new, _c=c, **k): return (_a if ov(self if _c is RI else self.idx) is None else _n)(self, *x, **k)
            pick.__name__ = name; setattr(c, name, pick)
PUBLIC = {'add_tuple', 'remove_tuple', '_add_tuple_trusted', '_remove_tuple_trusted', 'add_edge', 'remove_edge', 'add_edge_by_id', 'remove_edge_by_id', 'run_cascade', 'reconcile', 'reconcile_subjects', 'reconcile_subject', 'remove_node', 'backfill', 'audit_fixpoint'}
