p='src/zanzibar/graphindex/processor.py'
s=open(p).read()
def rep(a,b,n=1):
    global s
    assert s.count(a)>=1, a
    s=s.replace(a,b,n)
def cut(start, end, new):
    global s
    a=s.index(start); b=s.index(end, a+1)
    s=s[:a]+new+s[b:]
# --- _SetContext
rep('''        super().__init__(proc, key[0], key[2])
        idx, tainted = proc.idx, proc.compiled.tainted
''','''        super().__init__(proc, key[0], key[2])
        m, tainted = proc._overlay(), proc.compiled.tainted
''')
rep('''        nodes = idx._resolve_nodes(
''','''        nodes = m.find(
''')
cut("        states = proc.widx._residue_states(",'        reaching: dict','''        records = {k: ids[k[1], k[0], k[2], ''] for k in sorted(keys)
                   if (k[0], k[1]) in tainted and (k[1], k[0], k[2], '') in ids}
        m.read_records(records.values())
        states = {k: (r.stars, r.neg, r.upos) for k, i in records.items() if (r := m.record(i))}
        nothing: tuple[frozenset, frozenset, frozenset] = (frozenset(), frozenset(), frozenset())
        self.own = states.get(key, nothing)
        own_id = records.get(key)
        node_ids = {ids[r, t, n, ''] for t, r, n in keys if (r, t, n, '') in ids}
''')
rep('proc.idx._closure_rows(node_ids, named)','m.holding(node_ids, named)')
rep('stars, neg, upos = states[t, r, n]','stars, neg, upos = states.get((t, r, n), nothing)')
rep('''            loaded = idx._load_nodes(sorted(recorded - star_ids.keys())).values()
            idx._remember_nodes(loaded)
            found =''','''            loaded = m.load_nodes(sorted(recorded - star_ids.keys())).values()
            found =''')
# --- accessors
cut('    def _node(self, predicate','    def _residue_state(self','''    def _overlay(self) -> Overlay:
        """The rows of the write call under way. Everything that reconciles runs in one."""
        m = opened(self.session, self.store_id)
        if m is None:
            raise InvariantViolation('a derived relation is evaluated for a write outside a '
                                     'write call')
        return m

    def _node(self, predicate: str, e_type: str, name: str) -> Node | None:
        return self.idx.cached_concrete_node(predicate, e_type, name)

''')
cut('    def _direct_incoming(self','    def stored_userset_subjects','''    def _direct_incoming(self, obj_node_id: int) -> list[int]:
        """The subject ids of the direct edges that end on a node."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return [p.s for p in m.direct(obj_node_id)]
        return list(self.session.exec(
            select(Edge.subject_id).where(Edge.store_id == self.store_id)
            .where(Edge.object_id == obj_node_id)
            .where(Edge.direct_edge_count > 0)
        ).all())

''')
rep('''            edges = self._direct_incoming(persisted_id(leaf_node))
            nodes = self._nodes_by_ids(e.subject_id for e in edges)
            out = []
            for e in edges:
                n = nodes.get(e.subject_id)
''','''            subjects = self._direct_incoming(persisted_id(leaf_node))
            nodes = self._nodes_by_ids(subjects)
            out = []
            for i in subjects:
                n = nodes.get(i)
''')
rep('''            edges = self._direct_incoming(persisted_id(ts_node))
            nodes = self._nodes_by_ids(e.subject_id for e in edges)
            for e in edges:
                n = nodes.get(e.subject_id)
''','''            subjects = self._direct_incoming(persisted_id(ts_node))
            nodes = self._nodes_by_ids(subjects)
            for i in subjects:
                n = nodes.get(i)
''')
rep('''        rows = self.session.exec(
            select(Node.name).where(Node.store_id == self.store_id)
            .where(Node.type == t).where(Node.wildcard == '')
        ).all()
''','''        m = opened(self.session, self.store_id)
        if m is not None:
            return m.names_of_type(t)
        rows = self.session.exec(
            select(Node.name).where(Node.store_id == self.store_id)
            .where(Node.type == t).where(Node.wildcard == '')
        ).all()
''')
cut('        out: dict[Key, None] = {}\n        for i in range(0, len(node_ids)','    def _residue_references','''        with self.idx._write_call() as m:
            return m.recorders(node_ids)

''')
rep('''    def _residue_references(self, node_id: int) -> bool:
        return bool(self._keys_referencing(node_id))
''','''    def _residue_references(self, node_id: int) -> bool:
        """``bool(_keys_referencing(node_id))``, as one existence probe."""
        with self.idx._write_call() as m:
            return m.recorded(node_id, live=True)
''')
# --- scopes
cut('    @contextmanager\n    def _residue_cache_scope','    @contextmanager\n    def _stored_cache_scope','')
s=s.replace('with self._residue_cache_scope(), self._stored_cache_scope():','with self.idx._write_call(), self._stored_cache_scope():')
rep("Reentrant, structurally identical to ``_residue_cache_scope``: outer-flag\n        install, only the outermost entry tears it down.","Reentrant: only the outermost entry installs it and tears it down.")
cut('        return self.session.exec(\n            select(ResidueRef.subject_node_id)','    @own_autoflush','''        with self.idx._write_call() as m:
            return m.records_dead_id(persisted_id(obj_node))

''')
# --- gc
rep('''        n = self.session.get(Node, node_id)
        if n is None or n.store_id != self.store_id or n.wildcard != '':
            return
        if self._residue_row(persisted_id(n)) is not None or self._residue_references(persisted_id(n)):
            return
        entity''','''        with self.idx._write_call() as m:
            self._gc_subject_node_locked(m, node_id)

    def _gc_subject_node_locked(self, m: Overlay, node_id: int) -> None:
        n = m.node(node_id)
        if n is None or n.wildcard != '':
            return
        if not m.record(node_id).empty or self._residue_references(node_id):
            return
        entity''')
rep('''        n = self.session.get(Node, node_id)
        if n is not None and n.reference_count == 0:
            self.idx._evict_node(n)             # N15: evict before delete
            self.session.delete(n)
''','''        n = m.node(node_id)
        if n is not None and n.reference_count == 0:
            m.kill(n)
''')
cut('    def _has_incoming_direct_edge','    def _any_residue_reference','''    def _has_incoming_direct_edge(self, n: Node) -> bool:
        """Whether any DIRECT edge terminates on this node. On a
        derived-public family this means an active member -- I5 makes incoming direct
        edges there exclusively processor-written derived grants."""
        with self.idx._write_call() as m:
            return m.held_directly(n)

''')
cut('        return self.session.exec(\n            select(ResidueRef)\n','    def _demote_released_node','''        with self.idx._write_call() as m:
            return m.recorded(node_id, live=False)

''')
cut('        if self._residue_row(persisted_id(n)) is not None:\n            return\n        if self._any','    def _find_leaf_node','''        with self.idx._write_call() as m:
            i = persisted_id(n)
            if not m.record(i).empty or self._any_residue_reference(i):
                return
            if (n.type, n.predicate) in self.compiled.plans and self._has_incoming_direct_edge(n):
                return
            m.set_node(n, implicit=True)

''')
rep('''        node = self._node(rel, object_type, obj_name)
        if node is None:
            return
        # Deletable''','''        with self.idx._write_call() as m:
            node = self._node(rel, object_type, obj_name)
            if node is not None:
                self._gc_public_node_locked(m, node)

    def _gc_public_node_locked(self, m: Overlay, node: Node) -> None:
        # Deletable''')
rep('''                and self._residue_row(persisted_id(node)) is None
''','''                and m.record(persisted_id(node)).empty
''')
rep('''            self.idx._evict_node(node)          # N15: evict before delete
            self.session.delete(node)
''','''            m.kill(node)
''')
# --- store residue
cut('        # The processor may intern the public object node on the write path (spec §4);','    def _bump(self','''        with self.idx._write_call() as m:
            # The processor may intern the public object node on the write path (spec §4);
            # non-implicit so residue-only objects (star coverage, zero edges) survive GC.
            node_id = persisted_id(self.idx.node(rel, object_type, obj_name,
                                                 create_if_missing=True, implicit=False))
            old = m.record(node_id)
            if old.empty and not (stars or neg or upos):
                return
            self._bump((object_type, rel, obj_name), old, stars, neg, upos)
            # The reverse index (``ResidueRef``) goes out with the rows, ``Overlay.send``.
            m.set_record(node_id, rel, stars, neg, upos)

''')
rep('def _bump(self, key: Key, row: Residue | None, stars','def _bump(self, key: Key, old: Record, stars')
rep('''        Called BEFORE the row is overwritten, and compares against the STORED row: the
        callers edit the sets they were handed in place, so any other "old" value may
        already be the new one. Ids''','''        Called BEFORE the record is replaced: ``old`` is what it was. Ids''')
cut('        old_stars, old_neg, old_upos = (frozenset(), set(), set()) if row','        self._schedule(self._bumped, key, names)','''        changed = (neg ^ old.neg) | (upos ^ old.upos)
        names: Scope = None
        if stars == old.stars:
            m = self._overlay()
            if not m.gone(changed):
                names = {m.names[i][:3] for i in changed}       # type: ignore[index]
''')
cut('    def _sync_residue_refs','    # ------------------------------------------------------------------ #\n    # Delta → key','')
# --- mapping
cut('        # The subjects the session does not hold are read together','        # (A) subject-GC','''        m = self._overlay()
        dead = m.gone({r.subject_node_id for r in rows})
        named_ok: dict[SubjectKey, bool] = {}
        m.find((*s, '') for s in {(r.subject_predicate, r.subject_type, r.subject_name)
                                  for r in rows} if s[0] != '...' and s[2] != '*')

        def nameable(s: SubjectKey) -> bool:
            if s not in named_ok:
                named_ok[s] = self._nameable(s)
            return named_ok[s]

''')
rep('''        for ref_key in self._keys_referencing(*sorted(
                nid for nid in ids if get_by_id(nid) is None)):
''','''        for ref_key in self._keys_referencing(*dead):
''')
rep('''        return list(self.session.exec(
            select(Node.name)
            .join(Edge, col(Edge.object_id) == col(Node.id))
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == persisted_id(src))
            .where(Edge.indirect_edge_count > 0)
            .where(Node.type == object_type).where(Node.predicate == predicate)
        ).all())
''','''        return self._overlay().names_reached(persisted_id(src), object_type, predicate)
''')
# --- cascade
rep('''        # A TWO-CACHE wrapper around ``_run_cascade``; both scopes are reentrant and both
        # close before the caller commits, so the paranoia checker reads true state.
        #''','''        # A wrapper around ``_run_cascade``; both scopes are reentrant and both
        # close before the caller commits, so the paranoia checker reads true state.
        #''')
cut('        # (1) The per-batch node-resolution cache','        # (2) The stored-tuple','''        # (1) The write call (``ReachabilityIndex._write_call``): what the cascade reads and
        # changes stays in memory until its end. Under ``advance_index`` the outer call, which
        # has the rows of the raw write too.
        #
''')
rep('''        # (3) The opt-in ``'fixpoint'`` paranoia tier runs AFTER both scopes close, not inside
        # them. That is the stronger question -- a memoized node resolution or stored-tuple
        # enumeration cannot mask''','''        # (3) The opt-in ``'fixpoint'`` paranoia tier runs AFTER both scopes close, not inside
        # them. That is the stronger question -- a memoized stored-tuple
        # enumeration cannot mask''')
rep('''        # ``advance_index`` an OUTER node-cache scope spans the apply loop, so there the''','''        # ``advance_index`` an OUTER write call spans the apply loop, so there the''')
rep('''        with self.idx._node_cache_scope(), self._stored_cache_scope():
            self._run_cascade(txn_start_watermark)
        self''','''        with self.idx._write_call() as m, self._stored_cache_scope():
            m.listen(txn_start_watermark)
            try:
                self._run_cascade(m)
            finally:
                m.deaf()
        self''')
rep('def _run_cascade(self, txn_start_watermark: int) -> None:\n        self.session.flush()\n        frontier_start = txn_start_watermark\n','def _run_cascade(self, m: Overlay) -> None:\n')
rep('''                rows = outbox_rows(self.session, self.store_id, frontier_start)
                frontier_start = max((persisted_id(r) for r in rows), default=frontier_start)

                keys = self._map_deltas_to_keys(rows)
''','''                keys = self._map_deltas_to_keys(m.hear())
''')
rep('''                        self.reconcile_subjects(object_type, rel, obj_name, subjects)
                self.session.flush()
''','''                        self.reconcile_subjects(object_type, rel, obj_name, subjects)
''')
rep('''            # the solve's outbox rows sit above ``frontier_start``: the next wave maps
            # them, so dependents OUTSIDE the SCC hear about it
            self.session.flush()
''','''            # the next wave hears the solve's flips, so dependents OUTSIDE the SCC do too
''')
rep('''        rows = outbox_rows(self.session, self.store_id, frontier_start)
        leftover = self._map_deltas_to_keys(rows)
''','''        leftover = self._map_deltas_to_keys(m.hear())
''')
rep('''        settle_start = max((persisted_id(r) for r in rows), default=frontier_start)
''','')
rep('''        self.session.flush()
        tail = self._map_deltas_to_keys(
            outbox_rows(self.session, self.store_id, settle_start))
''','''        tail = self._map_deltas_to_keys(m.hear())
''')
rep('''            subjects = self._nodes_by_ids(
                e.subject_id for e in self._direct_incoming(persisted_id(obj_node)))
''','''            subjects = self._nodes_by_ids(self._direct_incoming(persisted_id(obj_node)))
''')
rep('''            nodes = self._nodes_by_ids(
                [e.subject_id for e in self._direct_incoming(persisted_id(obj_node))]
                + sorted(neg | upos))
''','''            holders = self._direct_incoming(persisted_id(obj_node))
            nodes = self._nodes_by_ids([*holders, *sorted(neg | upos)])
''')
rep('''            edges = keyed(e.subject_id for e in self._direct_incoming(persisted_id(obj_node)))
            state = (edges,''','''            state = (keyed(holders),''')
rep('''        for pred in preds:
            rows = self.session.exec(
                select(Node).where(Node.store_id == self.store_id)
                .where(Node.type == object_type).where(Node.predicate == pred)
                .where(Node.wildcard == '')
            ).all()
            names.update(n.name for n in rows)
''','''        for pred in preds:
            names.update(self._names_of_shape(object_type, pred))
''')
rep('''                rows = self.session.exec(
                    select(Node).where(Node.store_id == self.store_id)
                    .where(Node.type == object_type)
                    .where(Node.predicate == node.tupleset_rel)
                    .where(Node.wildcard == '')
                ).all()
                names.update(n.name for n in rows)
        return names
''','''                names.update(self._names_of_shape(object_type, node.tupleset_rel))
        return names

    def _names_of_shape(self, object_type: str, predicate: str) -> list[str]:
        """The names of the live concrete ``(object_type, predicate)`` nodes."""
        with self.idx._write_call() as m:
            return m.names_of_shape(object_type, predicate)
''')
# backfill/audit bodies in a write call: rename
rep('''        for stratum in self.compiled.strata:
            sids: set[int] = set()
            for (object_type, rel) in stratum:
                scc = self.compiled.plans[(object_type, rel)].scc
                if scc is not None:
                    sids.add(scc)
                    continue
                names = sorted''','''        with self.idx._write_call(), self._stored_cache_scope():
            self._backfill()
        self._bumped = {}
        _clear_cascade_owed(self.session, self.store_id)   # TK3: on a normal return only

    def _backfill(self) -> None:
        for stratum in self.compiled.strata:
            sids: set[int] = set()
            for (object_type, rel) in stratum:
                scc = self.compiled.plans[(object_type, rel)].scc
                if scc is not None:
                    sids.add(scc)
                    continue
                names = sorted''')
rep('''                for i in range(0, len(names), chunk_size):
                    for obj_name in names[i:i + chunk_size]:
                        self.reconcile(object_type, rel, obj_name)
                    self.session.flush()
            for sid in sorted(sids):
                self._solve_scc(sid, self._scc_live_keys(sid))
                self.session.flush()
        self._bumped = {}
        _clear_cascade_owed(self.session, self.store_id)   # TK3: on a normal return only
''','''                for obj_name in names:
                    self.reconcile(object_type, rel, obj_name)
            for sid in sorted(sids):
                self._solve_scc(sid, self._scc_live_keys(sid))
''')
open(p,'w').write(s)

p='src/zanzibar/graphindex/overlay.py'
s=open(p).read()
rep('''    def names_of_type(self,''','''    def names_of_shape(self, entity_type: str, predicate: str) -> list[str]:
        """The names of the live concrete nodes of one relation (or of bare entities)."""
        self._reading('the nodes of a type', [entity_type])
        return [n for i, n in self.session.connection().execute(
            select(_node.c.id, _node.c.name).where(
                _node.c.store_id == self.store_id, _node.c.type == entity_type,
                _node.c.predicate == predicate, _node.c.wildcard == ''))
            if i not in self.dead]

    def names_of_type(self,''')
rep('''    def entity_nodes(self, entity_type''','''    def gone(self, ids: Iterable[int]) -> list[int]:
        """The ids among these whose node does not exist (any more)."""
        ids = sorted(set(ids))
        self.know(ids)
        return [i for i in ids if i in self.killed or self.names[i] is None]

    def entity_nodes(self, entity_type''')
open(p,'w').write(s)

p='src/zanzibar/graphindex/wildcard.py'
s=open(p).read()
rep('''        # ONE SQL round trip for all probes (boolean spec''','''        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            return any(m.pair(a, b) is not None for a, b in keys)
        # ONE SQL round trip for all probes (boolean spec''')
open(p,'w').write(s)

p='src/zanzibar/store/apply.py'
s=open(p).read()
rep('''    widx.idx._lock_store()
    session.refresh(cursor)
''','''    widx.idx._lock_store()
    session.refresh(cursor)       # before the write call, which wants no statement of others
''')
cut('    # The cascade replays the outbox rows these applies write','    # ZT-P1-5: advance to the CONTIGUOUS','''    # One write call for the whole batch AND its cascade: what they read and change stays in
    # memory, and goes to the database together when it ends (``graphindex/overlay.py``). It is
    # over before the CALLER commits (advance_index never commits; exactly-once is the
    # caller's, §2.6).
    with widx.idx._write_call() as m:
        # The cascade replays the flips these applies make, so the watermark must be captured
        # BEFORE the apply loop. Only the delta processor consumes it -- pure-union stores
        # (proc is None) never cascade, so skip the SELECT entirely for them.
        wm = m.watermark() if proc is not None else None
        routed = [_routed(row, ruleset) for row in rows]
        widx._prepare_tuples(m, [(row.op == 'ADD', s, o) for row, ends in zip(
            rows, routed, strict=True) for s, o in ends])
        for row, ends in zip(rows, routed, strict=True):
            try:
                _apply_row(row, ends, widx)
            except Exception as e:
                _attach_failing_row(e, row)    # TK123 item 13
                raise
        if proc is not None:
            proc.run_cascade(cast(int, wm))     # wm is set whenever proc is
''')
cut('def _apply_row(','    # Trusted graph-write fast path','''NodeEnd = tuple[str, str, str]                  # (predicate, type, name)


def _routed(row: TupleLog, ruleset: RuleSet) -> list[tuple[NodeEnd, NodeEnd]]:
    """The ``(subject, object)`` pairs one log row stands for, after the rewrite fan-out."""
    sp = Ellipsis if row.subject_predicate == '...' else row.subject_predicate
    triple = RelationalTriple(Entity(row.subject_type, row.subject_name), row.relation,
                              Entity(row.object_type, row.object_name), sp)
    return [((_norm(d.subject_predicate), d.subject.type, d.subject.name),
             (d.relation, d.object.type, d.object.name)) for d in ruleset.apply(triple)]


def _apply_row(row: TupleLog, ends: list[tuple[NodeEnd, NodeEnd]], widx: WildcardIndex) -> None:
    """Write the pairs of one log row (``_routed``) into the index."""
''')
rep('''        for d in ruleset.apply(triple):
            fn(_norm(d.subject_predicate), d.subject.type, d.subject.name,
               d.relation, d.object.type, d.object.name)
''','''        for (sp, st, sn), (relation, ot, on) in ends:
            fn(sp, st, sn, relation, ot, on)
''')
rep('from zanzibar.graphindex.outbox import outbox_watermark\n','')
open(p,'w').write(s)
p='src/zanzibar/store/_store.py'
s=open(p).read()
rep('''        idx._node_cache = widx._residue_cache = None
        idx._outbox_buffer = []
''','''        self.session.info.pop('zanzibar_overlays', None)
''')
open(p,'w').write(s)
