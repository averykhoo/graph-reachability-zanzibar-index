"""Private patches on the step 3 prototype, one letter each.  g gc: ask only the objects that lost an edge, with an existence probe | k _keys_referencing in one join
l plain rows instead of ORM entities for reads that only need names and ids | s bare people: residue membership from residue_ref, not from the JSON lists"""
import functools
from collections import namedtuple
from sqlalchemy import select as sel, tuple_, exists
from sqlmodel import select, col
from zanzibar.graphindex import core, processor as P, models as M, wildcard as WC
import step3
RI, DP = core.ReachabilityIndex, P.DeltaProcessor
N, E, O, R, RR = (m.__table__.c for m in (M.Node, M.Edge, M.DeltaOutbox, M.Residue, M.ResidueRef))
chunks = step3.chunks
def install(code, world=None):
    if 'g' in code:
        real = step3.finish
        def finish(proc, jobs, how):
            proc._lost = {key for key, edges, _ in jobs if any(not a for _, a in edges)} | {key for key, edges, _ in jobs if not edges}
            real(proc, jobs, how)
        step3.finish = finish
        def gc_many(self, one):
            keys, self._gc = self._gc, None; keys = [k for k in keys if k in self._lost]      # an object that only gained edges is held by them
            if not keys: return
            ids = self.idx.resolve_node_ids([(r, t, n, '') for t, r, n in keys]); held = set(); s = self.session; me = self.store_id
            for c in chunks(sorted(ids.values()), 900):
                held |= {r[0] for r in s.execute(sel(N.id).where(N.id.in_(c)).where(exists().where(E.store_id == me).where(E.object_id == N.id).where(E.direct_edge_count > 0)))}
                rest = [i for i in c if i not in held]
                if rest:
                    held |= {r[0] for r in s.execute(sel(R.object_node_id).where(R.store_id == me).where(R.object_node_id.in_(rest)))}
                    held |= {r[0] for r in s.execute(sel(RR.subject_node_id).where(RR.store_id == me).where(RR.subject_node_id.in_(rest)).distinct())}
            for t, r, n in keys:
                i = ids.get((r, t, n, ''))
                if i is not None and i not in held: one(self, t, r, n)
        step3.gc_many = gc_many
        for f in ('_reconcile',): pass
    if 'k' in code:
        def refs(self, node_id):
            return [tuple(r) for r in self.session.execute(sel(N.type, N.predicate, N.name).join(M.ResidueRef.__table__, RR.object_node_id == N.id).where(RR.store_id == self.store_id).where(RR.subject_node_id == node_id).order_by(RR.object_node_id))]
        DP._keys_referencing = refs
        def any_ref(self, node_id): return self.session.execute(sel(RR.id).where(RR.store_id == self.store_id).where(RR.subject_node_id == node_id).limit(1)).first() is not None
        DP._residue_references = DP._any_residue_reference = any_ref
    if 'l' in code:
        L = namedtuple('L', 'id predicate type name wildcard implicit reference_count store_id')
        cols = (N.id, N.predicate, N.type, N.name, N.wildcard, N.implicit, N.reference_count, N.store_id)
        def load(self, ids):
            want = [i for i in dict.fromkeys(ids) if i is not None]; out = {}
            for c in chunks(want, 900):
                for r in self.session.execute(sel(*cols).where(N.store_id == self.store_id).where(N.id.in_(c))): out[r[0]] = L._make(r)
            return out
        entity = RI._load_nodes
        def cached(self, nodes):                                   # the cache must hold entities: only what is one goes in
            return remember(self, [n for n in nodes if not isinstance(n, L)])
        remember = RI._remember_nodes; RI._remember_nodes = cached
        impl = RI._add_direct_edge_unsafe_impl
        def add(self, s, o, c):
            if s != o: return impl(self, s, o, c)
            RI._load_nodes = entity
            try: return impl(self, s, o, c)
            finally: RI._load_nodes = load
        RI._add_direct_edge_unsafe_impl = add; RI._load_nodes = load
        Row = namedtuple('Row', 'id subject_node_id object_node_id subject_type subject_name subject_predicate object_type object_name object_predicate')
        oc = [getattr(O, f) for f in Row._fields]
        P.outbox_rows = lambda session, store_id, after=0: [Row._make(r) for r in session.execute(sel(*oc).where(O.store_id == store_id).where(O.id > after).order_by(O.id))]
        DP._map_deltas_to_keys.__globals__['outbox_rows'] = P.outbox_rows; DP._run_cascade.__globals__['outbox_rows'] = P.outbox_rows
        for c in DP._run_cascade.__closure__ or ():
            if callable(c.cell_contents): c.cell_contents.__globals__['outbox_rows'] = P.outbox_rows
    if 'n' in code:                                                # names under one (predicate, type) as one list, not N four-part tuples
        def resolve(self, keys):
            cache = self._node_cache; out, miss = {}, {}
            for key in dict.fromkeys(keys):
                e = cache.get(key, core._UNCACHED) if cache is not None else core._UNCACHED
                if e is core._UNCACHED: miss.setdefault((key[0], key[1], key[3]), []).append(key[2])
                elif e is not core._MISSING: out[key] = e
            for (p, t, w), names in miss.items():
                for c in chunks(names, 900):
                    found = {n.name: n for n in self.session.exec(select(M.Node).where(M.Node.store_id == self.store_id).where(col(M.Node.predicate) == p).where(col(M.Node.type) == t).where(col(M.Node.wildcard) == w).where(col(M.Node.name).in_(c)))}
                    for x in c:
                        if x in found: out[p, t, x, w] = found[x]
                        if cache is not None: cache[p, t, x, w] = found.get(x, core._MISSING)
            return out
        RI._resolve_nodes = resolve
    if 'F' in code and world.pg:
        from sqlalchemy import text
        s = world.sess
        for q in ('create index if not exists fk_s on zanzibar_edge (subject_id)', 'create index if not exists fk_o on zanzibar_edge (object_id)'): s.execute(text(q))
        s.commit()
