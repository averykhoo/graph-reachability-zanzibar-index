p='src/zanzibar/graphindex/wildcard.py'
s=open(p).read()
def rep(a,b,n=1):
    global s
    assert s.count(a)>=1, a
    s=s.replace(a,b,n)
def cut(start, end, new):
    global s
    a=s.index(start); b=s.index(end, a+1)
    s=s[:a]+new+s[b:]
cut('        # Per-reconcile residue read cache (perf P3).','        # TK144 (TK138 landing 2): OpenFGA','')
rep('''The per-batch N15 `_node_cache`
        underneath `idx.node` is NOT an exception: it never survives a commit.''','''The ``Overlay`` of a write
        underneath `idx.node` is NOT an exception: it is gone before the commit.''')
cut('    def _entity_nodes(self, entity_type','    def _entity_has_witness','''    def _entity_nodes(self, entity_type: str, name: str) -> list[Node]:
        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            return m.entity_nodes(entity_type, name)
        return list(self.idx.session.exec(
            select(Node)
            .where(Node.store_id == self.idx.store_id)
            .where(Node.type == entity_type)
            .where(Node.name == name)
            .where(Node.wildcard == '')
        ).all())

''')
cut('    def _node_by_id(self','    def _neighbour_entities','''    def _node_by_id(self, node_id: int) -> Node | None:
        return self.idx._load_nodes([node_id]).get(node_id)

''')
cut('        pairs = self.idx.session.exec(\n            select(Edge.subject_id, Edge.object_id)','    @own_autoflush','''        with self.idx._write_call() as m:
            nodes = m.load_nodes(m.direct_degrees(node_id))
        return {(n.type, n.name) for n in nodes.values() if n.wildcard == ''}

''')
# backfill
cut('        # Serialize against live writers: the existence probes below are\n        # check-then-act on ref-counted','    # ------------------------------------------------------------------ #\n    # Writes (§6)','''        # The write call holds the store lock: the existence probes below are
        # check-then-act on ref-counted bridge edges (blind-audit C2).
        with self.idx._write_call() as m:
            # TK3: a backfill writes bridges and middles, which emit outbox rows the
            # derived relations must see. Before the first write, fail-closed.
            _note_cascade_owed(self, 'WildcardIndex.backfill')
            info = self.schema_info
            for shapes, variant in ((info.bridged_in_shapes, 'any'),
                                    (info.bridged_out_shapes, 'all')):
                for entity_type, predicate in shapes:
                    concretes = [persisted_id(n) for n in m.nodes_of(entity_type, predicate)]
                    if not concretes:
                        continue
                    star = persisted_id(self.idx.node(
                        predicate, entity_type, '*', create_if_missing=True, implicit=True,
                        wildcard=variant))
                    if variant == 'any':                         # concrete -> w_any
                        m.read_block(concretes, [star])
                    else:                                        # w_all -> concrete
                        m.read_block([star], concretes)
                    for c in concretes:
                        s, o = (c, star) if variant == 'any' else (star, c)
                        if not self.idx.direct_edge_exists_by_id(s, o):
                            self.idx.add_edge_by_id(s, o)
            # I14: the crossing middles track ENTITY existence -- after the bridge loops
            # above (so ``reference_count == bridge degree`` again means "bridges only"
            # and ``_is_bridge_middle`` classifies correctly on a half-migrated store),
            # intern the middle for every entity of a crossable shape's type that has at
            # least one real (non-bridge-only-middle) node.
            for entity_type in sorted({t for (t, _p) in info.crossable_shapes}):
                for x in sorted({n.name for n in m.nodes_of(entity_type)
                                 if not self._is_bridge_middle(n)}):
                    self._ensure_entity_middles(entity_type, x)

''')
# add trusted
a=s.index('''        # Lock BEFORE resolution, exactly like core.add_edge (blind-audit C2)''')
b=s.index('    def _write_people(', a)
s=s[:a]+'''        # The write call locks BEFORE the resolution, exactly like core.add_edge (blind-audit
        # C2): a concurrent remove_node in the resolve-then-mutate gap would hand us stale
        # ids, and the bridge existence probes below are check-then-act -- two
        # unserialized writers would double-count a ref-counted bridge edge.
        with self.idx._write_call():
            derived = self._derived_write_ctx(relation, o_type)
            # TK3: after the pure pre-checks, before the first mutation (_resolve interns
            # nodes): from here on a boolean-schema transaction owes a cascade.
            _note_cascade_owed(self, 'add_tuple', derived_write=derived)
            subject = self._resolve(subject_predicate, s_type, s_name, 'subject', create=True)
            obj = self._resolve(relation, o_type, o_name, 'object', create=True)

            # ZT-P5 (2026-07-26): the position-split w_any/w_all encoding hides a same-shape
            # star self-edge from the core's cycle check. Reject it here, BEFORE any bridge
            # or grant edge is written, so the offending write never mutates closure state.
            self._reject_star_self_edge(subject, obj)
            # TK70 (2026-09-17): the same rule at length n. A multi-hop path
            # w_any(T,p) --> w_all(T,p) on a crossable shape is a cycle by construction too,
            # and admitting one defers the refusal onto the next write that mints an entity
            # of type T (the "detonation"). Also before any mutation, and for the same reason.
            self._reject_latent_star_cycle(subject, obj)

            # Bridge-before-grant: cycle errors then attach to the grant (the offending write).
            self._ensure_bridges(subject)
            self._ensure_bridges(obj)

            self.idx._writing_derived = derived
            try:
                self.idx.add_edge_by_id(persisted_id(subject), persisted_id(obj))
            except AdmissionRejected as e:
                # Only the core's CYCLE REFUSAL is worded anew; the type stays.
                if 'cycle' in str(e) and (subject.wildcard != '' or obj.wildcard != ''):
                    raise AdmissionRejected(
                        "wildcard tuple rejected: a wildcard tuple whose object participates in "
                        "the wildcard's own shape forms a cycle and is unsupported by construction "
                        f"({s_type}:{s_name}#{_norm_pred(subject_predicate)} {relation} "
                        f"{o_type}:{o_name})") from e
                raise
            finally:
                self.idx._writing_derived = False

    def _written_keys(self, subject: tuple[str, str, str], obj: tuple[str, str, str]
                      ) -> Iterator[tuple[str, str, str, str]]:
        """The nodes that ``_add_tuple_trusted`` makes for one triple, in its order: the two
        ends as ``(predicate, type, name)``, then the star nodes their bridges lead to. Not the
        crossing middles."""
        ends = [(*subject, 'any' if subject[2] == '*' else ''),
                (*obj, 'all' if obj[2] == '*' else '')]
        yield from ends
        for predicate, e_type, _name, wildcard in ends:
            if wildcard == '':
                if (e_type, predicate) in self.schema_info.bridged_in_shapes:
                    yield predicate, e_type, '*', 'any'
                if (e_type, predicate) in self.schema_info.bridged_out_shapes:
                    yield predicate, e_type, '*', 'all'

    def _prepare_tuples(self, m: Overlay, triples: Sequence[tuple[bool, tuple[str, str, str],
                                                                  tuple[str, str, str]]]) -> None:
        """Read what a sequence of ``(add, subject, object)`` triples will need, all together,
        and make the nodes they add. The writes themselves follow one by one, and find what is
        not read here by themselves."""
        keys = dict.fromkeys(k for _add, s, o in triples for k in self._written_keys(s, o))
        found = m.find(keys)
        # With crossing middles a new node brings others along, and a removal in between may end
        # them, so there each write makes its own.
        new = dict.fromkeys(k for add, s, o in triples
                            if add and not self.schema_info.crossable_shapes
                            for k in self._written_keys(s, o) if k not in found)
        if new:
            _note_cascade_owed(self, 'add_tuple')
            m.create(new, True)
            found = m.find(keys)
        edges = set()
        for _add, s, o in triples:
            ends = list(self._written_keys(s, o))
            subject, obj = (found.get(k) for k in ends[:2])
            if subject is not None and obj is not None:
                edges.add((persisted_id(subject), persisted_id(obj)))
            for predicate, e_type, _star, wildcard in ends[2:]:
                star = found.get((predicate, e_type, '*', wildcard))
                for n in (subject, obj):
                    if (star is not None and n is not None and n.wildcard == ''
                            and (n.type, n.predicate) == (e_type, predicate)):
                        ids = persisted_id(n), persisted_id(star)
                        edges.add(ids if wildcard == 'any' else ids[::-1])
        self.idx._prepare(m, edges)

'''+s[b:]
rep('''        self.idx._lock_store()
        ids = [persisted_id(n) for n in people]
        if self.idx._any_reached(ids):
            return False
        try:
            obj = self._resolve(relation, o_type, o_name, 'object', create=add)
        except KeyError as e:
            raise AdmissionRejected('Non-existent edge cannot be removed') from e
        derived = self._derived_write_ctx(relation, o_type)
        _note_cascade_owed(self, 'add_tuple' if add else 'remove_tuple', derived_write=derived)
        # A bare concrete has no bridges, and ``_reject_star_self_edge`` /
        # ``_reject_latent_star_cycle`` need a subject that is, or is reached by, a star.
        if not add:
            self.idx._change_edges_from_unreached(ids, persisted_id(obj), -1)
            self._maybe_remove_bridges(obj)
            return True
        self._ensure_bridges(obj)
        self.idx._writing_derived = derived
        try:
            self.idx._change_edges_from_unreached(ids, persisted_id(obj), 1)
        finally:
            self.idx._writing_derived = False
        return True
''','''        with self.idx._write_call() as m:
            ids = [persisted_id(n) for n in people]
            if m.anyone_reaches(ids):
                return False
            try:
                obj = self._resolve(relation, o_type, o_name, 'object', create=add)
            except KeyError as e:
                raise AdmissionRejected('Non-existent edge cannot be removed') from e
            derived = self._derived_write_ctx(relation, o_type)
            _note_cascade_owed(self, 'add_tuple' if add else 'remove_tuple',
                               derived_write=derived)
            # A bare concrete has no bridges, and ``_reject_star_self_edge`` /
            # ``_reject_latent_star_cycle`` need a subject that is, or is reached by, a star.
            if not add:
                self.idx._change_edges_from_unreached(ids, persisted_id(obj), -1)
                self._maybe_remove_bridges(obj)
                return True
            self._ensure_bridges(obj)
            self.idx._writing_derived = derived
            try:
                self.idx._change_edges_from_unreached(ids, persisted_id(obj), 1)
            finally:
                self.idx._writing_derived = False
            return True
''')
rep('''        self.idx._lock_store()   # lock before resolution (blind-audit C2)
        try:
            subject = self._resolve(subject_predicate, s_type, s_name, 'subject', create=False)
            obj = self._resolve(relation, o_type, o_name, 'object', create=False)
        except KeyError as e:
            # Same rejection family as core.remove_edge and the set engine (validity
            # parity): a remove of a never-seen endpoint is an admission rejection.
            raise AdmissionRejected('Non-existent edge cannot be removed') from e

        _note_cascade_owed(self, 'remove_tuple',   # TK3: before the first mutation
                           derived_write=self._derived_write_ctx(relation, o_type))
        self.idx.remove_edge_by_id(persisted_id(subject), persisted_id(obj))

        # GC bridges for concrete endpoints whose only remaining edges are their bridges.
        self._maybe_remove_bridges(subject)
        self._maybe_remove_bridges(obj)
        # I14: this removal may have retired an endpoint entity's last real node --
        # collect its crossing middles (or re-ensure them while a witness remains).
        self._sync_entity_middles(s_type, s_name)
        self._sync_entity_middles(o_type, o_name)
''','''        with self.idx._write_call():   # which locks before the resolution (blind-audit C2)
            try:
                subject = self._resolve(subject_predicate, s_type, s_name, 'subject',
                                        create=False)
                obj = self._resolve(relation, o_type, o_name, 'object', create=False)
            except KeyError as e:
                # Same rejection family as core.remove_edge and the set engine (validity
                # parity): a remove of a never-seen endpoint is an admission rejection.
                raise AdmissionRejected('Non-existent edge cannot be removed') from e

            _note_cascade_owed(self, 'remove_tuple',   # TK3: before the first mutation
                               derived_write=self._derived_write_ctx(relation, o_type))
            self.idx.remove_edge_by_id(persisted_id(subject), persisted_id(obj))

            # GC bridges for concrete endpoints whose only remaining edges are their bridges.
            self._maybe_remove_bridges(subject)
            self._maybe_remove_bridges(obj)
            # I14: this removal may have retired an endpoint entity's last real node --
            # collect its crossing middles (or re-ensure them while a witness remains).
            self._sync_entity_middles(s_type, s_name)
            self._sync_entity_middles(o_type, o_name)
''')
# remove_node: split into wrapper + body
rep('''        self._assert_derived_exclusivity(pred, entity_type)
        self.idx._lock_store()   # lock before resolution (blind-audit C2)
        try:
            node = self.idx.node''','''        self._assert_derived_exclusivity(pred, entity_type)
        with self.idx._write_call():   # which locks before the resolution (blind-audit C2)
            self._remove_node_locked(pred, entity_type, name)

    def _remove_node_locked(self, pred: str, entity_type: str, name: str) -> None:
        try:
            node = self.idx.node''')
# residue reads
cut('        When a per-reconcile cache is installed (perf P3)','    def _residue_records_node','''        ``neg`` / ``upos`` are fresh sets, which the caller may change."""
        node = self._get_concrete(relation, o_type, o_name)
        if node is None:
            return frozenset(), set(), set()
        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            r = m.record(persisted_id(node))
            return r.stars, set(r.neg), set(r.upos)
        row = self.idx.session.exec(
            select(Residue)
            .where(Residue.store_id == self.idx.store_id)
            .where(Residue.object_node_id == node.id)
        ).first()
        if row is None:
            return frozenset(), set(), set()
        return (frozenset(tuple(s) for s in json.loads(row.stars)),
                set(json.loads(row.neg)), set(json.loads(row.upos)))

''')
cut('        s = self.idx.session\n        sid = self.idx.store_id\n        if s.exec(','    def _check_derived','''        with self.idx._write_call() as m:
            return not m.record(node_id).empty or m.recorded(node_id, live=True)

''')
rep('''reading only the N15 batch cache that ``node`` already consulted underneath
        # ``_w_node``''','''reading only the ``Overlay`` of a write, which ``node`` consults too underneath
        # ``_w_node``''')
rep('''        # per-batch cache, one fewer round trip.''','''        # answer, one fewer round trip.''')
rep('''from . import core
from .core import ReachabilityIndex, _ThreadFlag, persisted_id
''','''from .core import ReachabilityIndex, _ThreadFlag, persisted_id
''')
rep('''from .models import Edge, Node, ResidueRef, Residue
''','''from .models import Edge, Node, ResidueRef, Residue
from .overlay import Overlay, opened
''')
rep('''import json
from dataclasses''','''import json
from collections.abc import Iterator, Sequence
from dataclasses''')
open(p,'w').write(s)
