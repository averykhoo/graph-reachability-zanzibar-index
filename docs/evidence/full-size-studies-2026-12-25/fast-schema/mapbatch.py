"""Private prototype: the cascade finds the objects that hang off all changed objects with two statements a round (nodes, then children), not two per object."""
import inspect, textwrap; from sqlmodel import select, col; from zanzibar.graphindex import processor as P; from zanzibar.graphindex.models import Node, Edge
DP = P.DeltaProcessor
def chunks(x, n=400):
    x = sorted(x)
    for i in range(0, len(x), n): yield x[i:i + n]
def prime(self, changed):
    want = {}                                       # (predicate, type) of the source node -> names
    rels = set()
    for (t, r, name), scope in changed.items():
        for e in [*self.compiled.dependents.get((t, r), []), *self.compiled.target_feeders.get((t, r), [])]:
            if e.via == 'computed': continue
            key = (r, t) if e.via == 'userset' else ('...', t)
            want.setdefault(key, set()).add(name); rels.add((e.dependent[0], e.leaf if e.via == 'userset' else e.tupleset_rel))
    self._pn, self._pr = {}, {}
    if sum(map(len, want.values())) < 3: self._pn = self._pr = None; return
    nodes = {}
    for (pred, t), names in want.items():
        for n in names: self._pn[pred, t, n] = None
        for part in chunks(names):
            for n in self.session.exec(select(Node).where(Node.store_id == self.store_id, Node.type == t, Node.predicate == pred, Node.wildcard == '', col(Node.name).in_(part))): self._pn[pred, t, n.name] = n; nodes[n.id] = n
    self._pr = {(i, *r): [] for i in nodes for r in rels}
    for part in chunks(nodes):
        for s, t, p, n in self.session.exec(select(Edge.subject_id, Node.type, Node.predicate, Node.name).join(Edge, col(Edge.object_id) == col(Node.id)).where(Edge.store_id == self.store_id, col(Edge.subject_id).in_(part), Edge.indirect_edge_count > 0, col(Node.predicate).in_(sorted({p for _, p in rels})), col(Node.type).in_(sorted({t for t, _ in rels})))):
            if (s, t, p) in self._pr: self._pr[s, t, p].append(n)
def install():
    src = getattr(DP, '_map_src', None) or textwrap.dedent(inspect.getsource(DP._map_deltas_to_keys))
    src = src.replace("    for (o_type, o_pred, o_name), scope in changed.items():\n", "    prime(self, changed)\n    for (o_type, o_pred, o_name), scope in changed.items():\n").replace("(self._node('...', o_type, o_name), scope)", "(self._pnode('...', o_type, o_name), scope)")
    assert 'prime(self' in src and '_pnode' in src; ns = dict(vars(P), prime=prime); exec(src, ns); real = ns['_map_deltas_to_keys']
    def mapper(self, rows):
        self._pn = self._pr = None
        try: return real(self, rows)
        finally: self._pn = self._pr = None
    DP._map_deltas_to_keys = mapper; DP._pn = DP._pr = None
    def _pnode(self, p, t, n):
        if self._pn is not None and (p, t, n) in self._pn: return self._pn[p, t, n]
        return self._node(p, t, n)
    DP._pnode = _pnode; one = DP._objects_reached
    def _objects_reached(self, src, t, p):
        if src is not None and self._pr is not None and (src.id, t, p) in self._pr: return self._pr[src.id, t, p]
        return one(self, src, t, p)
    DP._objects_reached = _objects_reached
    src = textwrap.dedent(inspect.getsource(DP._fan_out)) if DP._fan_out.__globals__ is vars(P) else None
    src = src.replace('self._node(', 'self._pnode('); ns = dict(vars(P)); exec(src, ns); DP._fan_out = ns['_fan_out']; DP._fan_src = src
