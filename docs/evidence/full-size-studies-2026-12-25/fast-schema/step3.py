import os
"""Private prototypes of TK-349 step 3, patched onto the shipped classes. Codes are letters:
  K  the derived edges of one object as one batch     R  the derived edges of one stratum of a round as one batch
  p  rows made in Python, sent as multi-row inserts   s  INSERT ... SELECT, only (person, object) ids are sent
  C  the closure region of a user's own edge as INSERT ... SELECT (off: shipped)"""
import inspect, textwrap
from collections import Counter
from sqlalchemy import insert, text, update, bindparam
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.orm.util import identity_key
from sqlmodel import select, col
from zanzibar.graphindex import core, processor as P, models as M
from zanzibar.graphindex.cascade_mark import note_write
from zanzibar.schema import AdmissionRejected
DP, RI = P.DeltaProcessor, core.ReachabilityIndex
N = 400                                       # pairs in one statement
STAT = Counter(); LOOP = False
chunks = lambda xs, n=N: [xs[i:i + n] for i in range(0, len(xs), n)]
E, X, ND = 'zanzibar_edge', 'zanzibar_delta_outbox', 'zanzibar_node'

def bump_refs(idx, delta):
    """reference_count += delta[id]; implicit nodes that reach 0 go."""
    s = idx.session; by = {}
    for i, d in delta.items(): by.setdefault(d, []).append(i)
    for d, ids in by.items():
        for c in chunks(sorted(ids), 900):
            s.execute(update(M.Node.__table__).where(M.Node.__table__.c.id.in_(c)).values(reference_count=M.Node.__table__.c.reference_count + d))
        for i in ids:
            n = s.identity_map.get(identity_key(M.Node, i))
            if n is not None and 'reference_count' in n.__dict__: set_committed_value(n, 'reference_count', n.reference_count + d)
    gone = sorted(i for i, d in delta.items() if d < 0)
    for c in chunks(gone, 900):
        for n in s.exec(select(M.Node).where(col(M.Node.id).in_(c)).where(M.Node.reference_count <= 0)).all():
            assert n.reference_count == 0
            if n.implicit: idx._evict_node(n); s.delete(n)
    if gone: s.flush()

def refuse(idx, fan, a, d): idx._raise_closure_fanout(fan, a, d)

def region_sql(idx, cte, params, sign, derived):
    """``cte`` defines t(s, o, c, k): pair, paths, 1 when it is the direct edge itself. Statements shared by both databases."""
    s = idx.session; p = dict(params, st=idx.store_id)
    names = ('s.type, s.name, s.predicate, o.type, o.name, o.predicate')
    out = (f'INSERT INTO {X} (store_id, subject_node_id, object_node_id, action, subject_type, subject_name, subject_predicate, object_type, '
           f'object_name, object_predicate) ')
    if sign > 0:
        big = s.execute(text(f'WITH {cte} SELECT max(e.indirect_edge_count + t.c) FROM t CROSS JOIN {E} e WHERE e.store_id=:st AND e.subject_id=t.s AND e.object_id=t.o'), p).scalar()
        if (big or 0) > core.MAX_PATH_COUNT: raise core.PathCountExceeded('path count')
        s.execute(text(out + f"WITH {cte} SELECT :st, t.s, t.o, 'ADDED', {names} FROM t CROSS JOIN {ND} s CROSS JOIN {ND} o WHERE s.id=t.s AND o.id=t.o AND NOT EXISTS "
                       f'(SELECT 1 FROM {E} e WHERE e.store_id=:st AND e.subject_id=t.s AND e.object_id=t.o) ORDER BY t.k, t.s, t.o'), p)
        s.execute(text(f'INSERT INTO {E} (store_id, subject_id, object_id, direct_edge_count, indirect_edge_count, derived) WITH {cte} '
                       f'SELECT :st, t.s, t.o, t.k, t.c, CASE WHEN t.k > 0 THEN {derived} ELSE false END FROM t WHERE true ON CONFLICT (store_id, subject_id, object_id) DO UPDATE SET '
                       f'direct_edge_count = {E}.direct_edge_count + excluded.direct_edge_count, indirect_edge_count = {E}.indirect_edge_count + '
                       f'excluded.indirect_edge_count, derived = CASE WHEN excluded.direct_edge_count > 0 AND {derived} THEN true ELSE {E}.derived END'), p)
    else:
        J = f'FROM t CROSS JOIN {E} e {{}} WHERE e.store_id=:st AND e.subject_id=t.s AND e.object_id=t.o'
        s.execute(text(out + f"WITH {cte} SELECT :st, t.s, t.o, 'REMOVED', {names} " + J.format(f'CROSS JOIN {ND} s CROSS JOIN {ND} o') +
                       ' AND e.indirect_edge_count = t.c AND s.id=t.s AND o.id=t.o ORDER BY t.k DESC, t.s, t.o'), p)
        s.execute(text(f'DELETE FROM {E} WHERE id IN (WITH {cte} SELECT e.id ' + J.format('') + ' AND e.indirect_edge_count = t.c)'), p)
        s.execute(text(f'WITH {cte} UPDATE {E} SET direct_edge_count = direct_edge_count - (SELECT t.k FROM t WHERE t.s = subject_id AND t.o = object_id), indirect_edge_count = '
                       f'indirect_edge_count - (SELECT t.c FROM t WHERE t.s = subject_id AND t.o = object_id), derived = CASE WHEN derived AND direct_edge_count = (SELECT t.k FROM t '
                       f'WHERE t.s = subject_id AND t.o = object_id) THEN false ELSE derived END WHERE id IN (SELECT e.id ' + J.format('') + ')'), p)

def descendants(idx, objects):
    D = {o: [] for o in objects}
    for c in chunks(sorted(D), 900):
        for a, b, n in idx.session.exec(select(M.Edge.subject_id, M.Edge.object_id, M.Edge.indirect_edge_count).where(M.Edge.store_id == idx.store_id).where(col(M.Edge.subject_id).in_(c))).all(): D[a].append((b, n))
    return D

def batch(proc, pairs, sign, how):
    """``pairs``: (person node id, object node id), all distinct, persons bare: nothing reaches them."""
    idx = proc.idx; s = idx.session; idx._lock_store(); s.flush(); STAT['batches'] += 1; STAT['pairs'] += len(pairs)
    proc.widx.processor_writes = True
    try: note_write(proc.widx, 'add_tuple' if sign > 0 else 'remove_tuple', derived_write=True)
    finally: proc.widx.processor_writes = False
    people = sorted({a for a, _ in pairs})
    for c in chunks(people, 900):                 # premise: A is empty
        assert s.exec(select(M.Edge.id).where(M.Edge.store_id == idx.store_id).where(col(M.Edge.object_id).in_(c)).limit(1)).first() is None
    D = descendants(idx, {o for _, o in pairs})
    if sign > 0:
        for a, o in pairs:
            if a == o or any(b == a for b, _ in D[o]): raise AdmissionRejected('cycle')
        cap = idx.max_closure_fanout
        if cap and not idx._fanout_cap_suspended.on:
            for o, ds in D.items():
                if len(ds) > cap: refuse(idx, len(ds), 0, len(ds))
    if how == 's':
        for c in chunks(pairs):
            vals = ','.join(f'({int(a)},{int(o)})' for a, o in c)
            cte = (f'pair(s,o) AS (VALUES {vals}), t(s,o,c,k) AS (SELECT s, o, CAST(sum(c) AS INTEGER), CAST(max(k) AS INTEGER) FROM (SELECT s, o, 1 AS c, 1 AS k FROM pair UNION ALL SELECT p.s, e.object_id, '
                   f'e.indirect_edge_count, 0 FROM pair p CROSS JOIN {E} e WHERE e.store_id=:st AND e.subject_id=p.o) z GROUP BY s, o)')
            region_sql(idx, cte, {}, sign, 'true')
    else:
        want = {}
        for a, o in pairs:
            for b, c, k in [(o, 1, 1)] + [(b, c, 0) for b, c in D[o]]:
                w = want.setdefault((a, b), [0, 0]); w[0] += k; w[1] += c
        old = {}
        targets = {}
        for a, b in want: targets.setdefault(b, []).append(a)
        t = M.Edge.__table__.c
        cols = (t.id, t.subject_id, t.object_id, t.direct_edge_count, t.indirect_edge_count, t.derived)
        from sqlalchemy import select as sel, tuple_
        for c in chunks(list(want)):
            if len({b for _, b in c}) == 1: q = t.object_id == c[0][1], t.subject_id.in_([a for a, _ in c])
            elif len({a for a, _ in c}) == 1: q = t.subject_id == c[0][0], t.object_id.in_([b for _, b in c])
            else: q = (tuple_(t.subject_id, t.object_id).in_(c),)
            for r in s.execute(sel(*cols).where(t.store_id == idx.store_id, *q)): old[r[1], r[2]] = r
        nodes = idx._load_nodes({i for w in want for i in w}); new, chg, dead, out = [], [], [], []
        def row(a, b, action):
            x, y = nodes[a], nodes[b]
            out.append(dict(store_id=idx.store_id, subject_node_id=a, object_node_id=b, action=action, subject_type=x.type, subject_name=x.name, subject_predicate=x.predicate,
                            object_type=y.type, object_name=y.name, object_predicate=y.predicate))
        for (a, b), (k, c) in want.items():
            r = old.get((a, b))
            if r is None:
                assert sign > 0; new.append(dict(store_id=idx.store_id, subject_id=a, object_id=b, direct_edge_count=k, indirect_edge_count=c, derived=k > 0)); row(a, b, 'ADDED'); continue
            d, n = r[3] + sign * k, r[4] + sign * c
            if n > core.MAX_PATH_COUNT: raise core.PathCountExceeded('path count')
            assert n >= d >= 0
            if n == 0: dead.append(r[0]); row(a, b, 'REMOVED')
            else: chg.append(dict(i=r[0], d=d, n=n, v=bool(d and (r[5] or (sign > 0 and k)))))
        sab = os.environ.get('STEP3_SAB')              # sabotages: the batch loses its last row of one kind
        if sab == 'new' and len(new) > 1: new.pop(); STAT['sabotaged'] += 1
        if sab == 'dead' and len(dead) > 1: dead.pop(); STAT['sabotaged'] += 1
        if sab == 'outbox' and len(out) > 1: out.pop(); STAT['sabotaged'] += 1
        if new: s.execute(insert(M.Edge), new)
        for c in chunks(dead, 900): s.execute(M.Edge.__table__.delete().where(t.id.in_(c)))
        if chg: s.connection().execute(update(M.Edge.__table__).where(t.id == bindparam('i')).values(direct_edge_count=bindparam('d'), indirect_edge_count=bindparam('n'), derived=bindparam('v')), chg)
        s.execute(insert(M.DeltaOutbox), out)
    delta = Counter()
    for a, o in pairs: delta[a] += sign; delta[o] += sign
    bump_refs(idx, delta)

def region(self, subject_id, object_id, count):
    """``_add_direct_edge_unsafe_impl`` for an edge between two nodes, any ancestors, any descendants."""
    if subject_id == object_id: return SHIP(self, subject_id, object_id, count)
    s = self.session; s.flush(); STAT['regions'] += 1
    if count > 0:
        a, d = self._closure_region_counts(subject_id, object_id); fan = a * d + a + d; cap = self.max_closure_fanout
        if self._reverse_edge_present(subject_id, object_id): raise core.InvariantViolation('Cycle detected in backward path')
        if cap and fan > cap and not self._fanout_cap_suspended.on: refuse(self, fan, a, d)
    cte = (f'a(s,c) AS (SELECT subject_id, indirect_edge_count FROM {E} WHERE store_id=:st AND object_id=:s UNION ALL SELECT CAST(:s AS INTEGER), 1), d(o,c) AS (SELECT object_id, '
           f'indirect_edge_count FROM {E} WHERE store_id=:st AND subject_id=:o UNION ALL SELECT CAST(:o AS INTEGER), 1), t(s,o,c,k) AS (SELECT a.s, d.o, a.c * d.c, CASE WHEN a.s=:s AND d.o=:o '
           f'THEN 1 ELSE 0 END FROM a CROSS JOIN d)')
    region_sql(self, cte, dict(s=subject_id, o=object_id), count, 'true' if self._writing_derived else 'false')
    bump_refs(self, {subject_id: count, object_id: count})
SHIP = RI._add_direct_edge_unsafe_impl

def finish(proc, jobs, how):
    """Write the edges of ``jobs`` [(key, edges, tail)] together, then each job's own tail."""
    for want, sign in ((True, 1), (False, -1)):
        pairs = []
        for key, edges, _ in jobs:
            t, rel, name = key; mine = [s for s, add in edges if add == want]
            if not mine: continue
            obj = proc.idx.node(rel, t, name, create_if_missing=want, implicit=False if want else None); proc.widx._ensure_bridges(obj) if want else None
            got = proc.idx._resolve_nodes([(*s, '') for s in mine])
            odd = [s for s in mine if (*s, '') not in got or any(x == s[1] for x, _ in proc.widx.schema_info.crossable_shapes)]
            for s in odd: STAT['odd'] += 1; proc._write_derived(s, t, rel, name, add=want)
            mine = [s for s in mine if s not in odd]
            pairs += [(core.persisted_id(got[*s, '']), core.persisted_id(obj)) for s in mine]
        if pairs: batch(proc, pairs, sign, how)
    for _, _, tail in jobs: tail()

def prefetch(self, ks, keys):
    """What ``_SetContext`` would read for each object of ``ks`` alone, read for all of them together, into the caches it already uses."""
    idx = self.idx; tainted = self.compiled.tainted; st = M.Edge.store_id == idx.store_id
    stored = []                                              # (cache key, leaf node key, kind, spec)
    for t, rel, n in ks:
        plan = self.compiled.plans[t, rel]
        for spec, node in zip(plan.leaves, plan.leaf_nodes):
            if spec.kind == 'derived-ttu': stored.append((('ts', t, n, node.tupleset_rel, node.parent_types), (node.tupleset_rel, t, n, '')))
            elif spec.kind == 'derived-userset': stored.append((('us', t, n, node.predicate, node.subject_type, node.subject_predicate), (node.predicate, t, n, '')))
    stored = [x for x in stored if x[0] not in self._stored_cache]
    at = idx.resolve_node_ids([k for _, k in stored]); inc = {}
    for c in chunks(sorted(set(at.values())), 900):
        for o, a in idx.session.exec(select(M.Edge.object_id, M.Edge.subject_id).where(st).where(M.Edge.direct_edge_count > 0).where(col(M.Edge.object_id).in_(c)).order_by(M.Edge.id)).all(): inc.setdefault(o, []).append(a)
    nodes = idx._load_nodes({a for v in inc.values() for a in v})
    for ck, nk in stored:
        subj = [nodes[a] for a in inc.get(at.get(nk), []) if a in nodes]
        if ck[0] == 'ts':
            subj = [n for n in subj if n.predicate == '...' and n.type in ck[4]]
            self._stored_cache[ck] = tuple((n.type, n.name) for n in subj if n.wildcard == ''), tuple(n.type for n in subj if n.wildcard == 'any')
        else: self._stored_cache[ck] = tuple(n.name for n in subj if n.wildcard == '' and (n.type, n.predicate) == ck[4:])
    want = set(ks); names = set(); mine = set()
    for k in ks:
        t, rel, n = k; plan = self.compiled.plans[t, rel]; ops = {k}
        for spec, node in zip(plan.leaves, plan.leaf_nodes):
            if spec.kind == 'closure': ops.add((t, node.predicate, n))
            elif spec.kind == 'derived-computed': ops.add((t, node.relation, n))
            elif spec.kind == 'derived-userset': ops |= {(node.subject_type, node.subject_predicate, x) for x in self.stored_userset_subjects(t, n, node.predicate, node.subject_type, node.subject_predicate)}
            else: ops |= {(a, node.target_rel, b) for a, b in self._expand_tupleset_parents(*self._stored_tupleset_subjects(t, n, node.tupleset_rel, node.parent_types))}
        want |= ops
        if keys[k] is not None: names |= keys[k]; mine |= ops
    ids = idx.resolve_node_ids([(r, t, n, '') for t, r, n in sorted(want)])
    self.widx._residue_states([k for k in sorted(want) if k[:2] in tainted])
    who = idx.resolve_node_ids([(p, t, '*', 'any') for t, p in self.subject_shapes] + [(*s, '') for s in sorted(names)])
    objs = {ids[r, t, n, ''] for t, r, n in mine if (r, t, n, '') in ids}; subs = set(who.values()); idx._pre = None
    if len(names) <= 8 and objs:
        got = {}
        for r in CR(idx, objs, subs): got.setdefault(r[0], []).append(r)
        idx._pre = objs, subs, got
CR = RI._closure_rows
def served(self, object_ids, subject_ids):
    pre = getattr(self, '_pre', None)
    if pre and subject_ids is not None and set(object_ids) <= pre[0] and set(subject_ids) <= pre[1]:
        w = set(subject_ids); return [r for o in sorted(object_ids) for r in pre[2].get(o, ()) if r[1] in w]
    return CR(self, object_ids, subject_ids)

def gc_many(self, real):
    """The three questions of ``_demote_released_node``, asked once for every object of the batch."""
    keys, self._gc = self._gc, None
    ids = self.idx.resolve_node_ids([(r, t, n, '') for t, r, n in keys]); held = set(); s = self.session; me = self.store_id
    for c in chunks(sorted(ids.values()), 900):
        held |= set(s.exec(select(M.Residue.object_node_id).where(M.Residue.store_id == me).where(col(M.Residue.object_node_id).in_(c))).all())
        held |= set(s.exec(select(M.ResidueRef.subject_node_id).where(M.ResidueRef.store_id == me).where(col(M.ResidueRef.subject_node_id).in_(c)).distinct()).all())
        held |= set(s.exec(select(M.Edge.object_id).where(M.Edge.store_id == me).where(M.Edge.direct_edge_count > 0).where(col(M.Edge.object_id).in_(c)).distinct()).all())
    for t, r, n in keys:
        i = ids.get((r, t, n, ''))
        if i is not None and i not in held: real(self, t, r, n)

def install(code):
    if 'G' in code:
        RI._closure_rows = served; real_gc = DP._gc_public_node
        def gc(self, *k):
            if self.__dict__.get('_gc') is None: return real_gc(self, *k)
            self._gc.append(k)
        DP._gc_public_node = gc
        global finish; one = finish
        def finish(proc, jobs, how): proc._gc = []; one(proc, jobs, how); gc_many(proc, real_gc)
        global LOOP; LOOP = True
    if 'M' in code:
        src = textwrap.dedent(inspect.getsource(RI._add_indirect_edges_batch_unsafe))
        a = src.index('            edge = Edge('); b = src.index('            self._emit(from_id, to_id, "ADDED", node_map)')
        src = src[:a] + '''            fresh.append(dict(store_id=self.store_id, subject_id=from_id, object_id=to_id, direct_edge_count=0, indirect_edge_count=indirect_delta, derived=False))
''' + src[b:] + '''
    if fresh:
        self.session.flush(); self.session.execute(insert(Edge), fresh)
'''
        src = src.replace('    for from_id, to_id, indirect_delta in deltas:\n', '    fresh = []\n    for from_id, to_id, indirect_delta in deltas:\n')
        ns = dict(vars(core)); exec(src, ns); RI._add_indirect_edges_batch_unsafe = ns['_add_indirect_edges_batch_unsafe']
    if 'A' in code:
        src = textwrap.dedent(inspect.getsource(DP._map_deltas_to_keys)).replace('    node_by_id: dict[int, Node | None] = {}\n', '''    _ids = {r.subject_node_id for r in rows}; _got = self.idx._load_nodes(sorted(_ids))
    node_by_id = {i: _got.get(i) for i in _ids}
''')
        ns = dict(vars(P)); exec(src, ns); DP._map_src = src; DP._map_deltas_to_keys = ns['_map_deltas_to_keys']
    how = 'p' if 'p' in code else 's' if 's' in code else None
    if 'C' in code: RI._add_direct_edge_unsafe_impl = region
    if how: edges_together(code, how)
    components(code, how)

def edges_together(code, how):
    src = textwrap.dedent(inspect.getsource(DP._record_answers))
    cut = src.index("    # (4) the edge differences"); end = src.index('    return residue_changed or bool(edges)')
    tail = src[cut:end].replace("""    for s, add in edges:
        self._write_derived(s, object_type, rel, obj_name, add=add)
""", '')
    src = src[:cut] + '    def tail():\n' + textwrap.indent(tail, '    ') + '        return\n    self._later(key, edges, tail)\n' + src[end:]
    ns = dict(vars(P)); exec(src, ns); DP._record_answers = ns['_record_answers']
    if 'R' not in code:
        DP._later = lambda self, key, edges, tail: finish(self, [(key, edges, tail)], how); return
    def later(self, key, edges, tail):
        if not self.__dict__.get('_wave') or self.compiled.plans[key[:2]].scc is not None: return finish(self, [(key, edges, tail)], how)
        self.__dict__.setdefault('_jobs', []).append((key, edges, tail))
    def drain(self):
        jobs, self._jobs = self.__dict__.get('_jobs', []), []
        if jobs: finish(self, jobs, how)
    DP._later, DP._drain = later, drain
    for name in ('_reconcile', '_reconcile_subjects'):
        real = getattr(DP, name)
        def guarded(self, t, rel, *a, real=real):
            jobs = self.__dict__.get('_jobs')
            if jobs and self.compiled.plans[jobs[0][0][:2]].stratum != self.compiled.plans[t, rel].stratum: self._drain()
            return real(self, t, rel, *a)
        setattr(DP, name, guarded)
    src = textwrap.dedent(inspect.getsource(DP._run_cascade)).replace('        self.session.flush()\n', '        self._drain(); self.session.flush()\n').replace('changed = tuple(k for k in settle_keys if self.reconcile(*k))', 'changed = tuple(k for k in settle_keys if self.reconcile(*k)); self._drain()')
    
    if LOOP:
        a = src.index('            for key in sorted(keys, key=lambda k: (stratum_of(k), k)):\n'); b = src.index('\n', a) + 1
        src = src[:a] + '            _seg = None\n' + src[a:b] + '''                if stratum_of(key) != _seg:
                    _seg = stratum_of(key); self._drain(); prefetch(self, sorted(k for k in keys if stratum_of(k) == _seg), keys)
''' + src[b:]
    ns = dict(vars(P), prefetch=prefetch); exec(src, ns); DP._run_cascade = ns['_run_cascade']
    inner = DP._run_cascade
    def scoped(self, wm):
        from contextlib import nullcontext
        self._wave, self._jobs = True, []
        try:
            with self._residue_cache_scope() if LOOP else nullcontext(): return inner(self, wm)
        finally: self._wave, self._jobs = False, []; self.idx._pre = None
    DP._run_cascade = scoped

def components(code, how):
    if 'Z' in code:                             # the over-delete of a recursive component, one batch per object
        src = textwrap.dedent(inspect.getsource(DP._clear_derived_key)); a = src.index('        for n in sorted(subjects.values()'); b = src.index('        if old_stars or old_neg')
        src = src[:a] + """        if subjects:
            finish(self, [(key, [((n.predicate, n.type, n.name), False) for n in subjects.values()], lambda: None)], how)
            changed = True
""" + src[b:]
        ns = dict(vars(P), finish=finish, how=how); exec(src, ns); DP._clear_derived_key = ns['_clear_derived_key']
    if 'N' in code:                             # step 4: solve a recursive component for the named people only
        park, solve = DP._park_scc_keys, DP._solve_scc
        def _park(self, keys, parked, settled):
            for k in keys:
                sid = self.compiled.plans[k[:2]].scc
                if sid is not None and sid not in settled:
                    cur = self._scc_names.get(sid, set()); self._scc_names[sid] = None if cur is None or keys[k] is None else cur | keys[k]
            park(self, keys, parked, settled)
        def _solve(self, sid, scheduled):
            names = self.__dict__.setdefault('_scc_names', {}).pop(sid, None)
            if names is None or any(s[0] != '...' or self._node(*s) is None for s in names): STAT['scc_whole'] += 1; return solve(self, sid, scheduled)
            STAT['scc_named'] += 1; adj = {}; queue = sorted(scheduled)
            while queue:
                k = queue.pop()
                if k not in adj: adj[k] = self._scc_dependents(k, sid); queue += adj[k]
            for k in sorted(adj):
                node = self._node(k[1], k[0], k[2]); stars, neg, upos = self._residue_state(*k); n2 = set(neg); out = []
                got = self.idx._resolve_nodes([(*s, '') for s in sorted(names)])
                held = {b for _, b, d in CR(self.idx, [node.id], [n.id for n in got.values()]) if d > 0} if node is not None and got else set()
                for s in sorted(names):
                    n = got.get((*s, ''))
                    if n is None: continue
                    if (n.type, n.predicate) in stars: n2.add(n.id)
                    elif n.id in held: out.append((s, False))
                if n2 != set(neg): self._store_residue(*k, stars, n2, set(upos))
                if out and how: finish(self, [(k, out, lambda: None)], how)
                for x, _ in out if not how else (): self._write_derived(x, *k, add=False)
            work = sorted(adj); steps = 0
            while work:
                k = work.pop(0); steps += 1; assert steps < 100000
                if self.reconcile_subjects(*k, names): work += [d for d in adj[k] if d not in work]
            for k in sorted(adj): self._gc_public_node(*k)
        DP._park_scc_keys, DP._solve_scc = _park, _solve; inner2 = DP._run_cascade
        def fresh(self, wm): self._scc_names = {}; return inner2(self, wm)
        DP._run_cascade = fresh
