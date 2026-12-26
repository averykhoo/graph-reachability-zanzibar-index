p='src/zanzibar/graphindex/core.py'
s=open(p).read()
def cut(start, end, new):
    global s
    a=s.index(start); b=s.index(end, a+1)
    s=s[:a]+new+s[b:]
cut('class _CacheSentinel(Enum):', '_FOLLOWS_SAVEPOINTS = ', '')
s=s.replace('# it expects many rows for each: measured, 0.4 s for a page of 1,000 people.','# it expects many rows for each.')
s=s.replace('''        # One index probe for each id. A list of ids makes the planner read the whole table when
        # it expects many rows for each.
''','''        # One index probe for each id: given a list, the planner reads the whole table when it
        # expects many rows for each id (docs/tk349-fastest-glue-plan-2026-12-25.md section 10).
''')
s=s.replace('''def insert_rows(session: Session, table''','''def rows_of_block(session: Session, columns: Sequence[Any], one: ColumnElement,
                  other: ColumnElement, ones: Sequence[int], others: Sequence[int],
                  *where: Any) -> Iterator[Row]:
    """``columns`` of every row whose ``one`` is in ``ones`` and whose ``other`` in ``others``."""
    conn, query = session.connection(), sa_select(*columns).where(*where)
    if not is_sqlite(session):
        yield from conn.execute(query.where(
            one == any_(cast_to(list(ones), ARRAY(one.type))),
            other == any_(cast_to(list(others), ARRAY(other.type)))))
        return
    size = IDS_PER_STATEMENT // 2
    for i in range(0, len(ones), size):
        for j in range(0, len(others), size):
            yield from conn.execute(query.where(one.in_(ones[i:i + size]),
                                                other.in_(others[j:j + size])))


def insert_rows(session: Session, table''',1)

# --- __init__ : buffer and cache
cut('        # Outbox emit buffer (perf N16)', '    @property\n    def _writing_derived', '')
cut('    @contextmanager\n    def _node_cache_scope(self):', '    def _lock_store(self) -> None:', '''    @contextmanager
    def _write_call(self) -> Iterator[Overlay]:
        """One write: takes the store lock, then keeps everything the write reads and changes in
        an ``Overlay`` (``overlay.py``) and sends it to the database when the outermost call
        ends. Every method below that changes something runs in one; ``advance_index`` and
        ``run_cascade`` open one around all they do."""
        m = opened(self.session, self.store_id)
        if m is not None:
            yield m
            return
        self._lock_store()                      # before the first read
        with write_call(self.session, self.store_id) as m:
            yield m

    def _load_nodes(self, ids: Iterable[int]) -> dict[int, Node]:
        """The live nodes with these ids, a bounded number per statement."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.load_nodes(ids)
        want = list(dict.fromkeys(ids))
        out: dict[int, Node] = {}
        for start in range(0, len(want), IDS_PER_STATEMENT):
            for n in self.session.exec(
                    select(Node).where(Node.store_id == self.store_id)
                    .where(col(Node.id).in_(want[start:start + IDS_PER_STATEMENT]))):
                out[persisted_id(n)] = n
        return out

''')
cut('    def _add_db_edges_unsafe(\n', '    # Not ``own_autoflush``: with ``create_if_missing=False``', '''    def _render_node(self, node_id: int) -> str:
        """A node id as ``type:name`` / ``type:name#predicate`` for an error message.
        One read, on a refusal path only; an id with no row renders as ``node <id>``."""
        # TK123 item 13: refusals used to print raw node row ids, meaningless to a user.
        n = self._load_nodes([node_id]).get(node_id)
        if n is None:
            return f'node {node_id}'
        text = f'{n.type}:{n.name}' + ('' if n.predicate == '...' else f'#{n.predicate}')
        return text + (f' ({n.wildcard} wildcard)' if n.wildcard else '')

    def _raise_path_count(self, from_id: int, to_id: int, new: int) -> NoReturn:
        raise PathCountExceeded(
            f'path count bound exceeded: this edge would give closure row '
            f'{self._render_node(from_id)} -> {self._render_node(to_id)} '
            f'{new} distinct derivation paths, over '
            f'the storage limit of {MAX_PATH_COUNT} for store '
            f'{self.store_id!r}. The count is exact (removals decrement '
            f'it), so it cannot saturate; restructure the grant graph so '
            f'fewer parallel paths reach the same pair')

    def _raise_closure_fanout(self, fanout: int, n_anc: int, n_desc: int) -> NoReturn:
        # ClosureFanoutExceeded (an AdmissionRejected subclass), like the cycle
        # refusals: a correct refusal of THIS write, classifiable by every harness
        # that already handles rejection -- not an InvariantViolation, because
        # nothing is corrupt. The SUBCLASS matters: `zanzibar.store.apply` promotes
        # every other ValueError to InvariantViolation("corruption") on the replay
        # path, and must not do that here -- admission cannot predict this cap, so
        # a refusal during replay is a resource limit, not a parity bug.
        raise ClosureFanoutExceeded(
            f'closure fan-out cap exceeded: this write would add {fanout} '
            f'permission-closure rows ({n_anc} ancestors x {n_desc} descendants + '
            f'fringes), over the limit of {self.max_closure_fanout} for store '
            f'{self.store_id!r}. Raise the limit with the {MAX_CLOSURE_FANOUT_ENV} '
            f'environment variable (0 disables it), or split the grant -- this '
            f'write would hold the store write lock for its whole expansion')

    # ------------------------------------------------------------------ #
    # Changing edges. ``above`` / ``below`` are ``(node id, paths)`` of everything that reaches
    # an edge's subject and of everything its object reaches.
    # ------------------------------------------------------------------ #

    def _row_limit(self, m: Overlay) -> int:
        """How many rows of one side of an edge may be read before they are counted: the
        fan-out cap refuses an edge with more, and above the bound nothing is kept."""
        cap = 0 if self._fanout_cap_suspended.on else self.max_closure_fanout
        return min(cap, m.bound) if cap else m.bound

    def _prepare(self, m: Overlay, edges: Collection[tuple[int, int]]) -> None:
        """Read what changing these ``(subject id, object id)`` edges takes, for all of them
        together: the nodes, who reaches the subjects, what the objects reach, and the pairs
        between the two. Only a saving: whatever is not read here is read when it is needed."""
        subjects, objects = {s for s, _ in edges}, {o for _, o in edges}
        m.load_nodes([*subjects, *objects])
        limit = self._row_limit(m)
        if not (m.read_into(subjects, limit) and m.read_out(objects, limit)):
            return
        subjects.update(p.s for o in subjects.copy() for p in m.into(o))
        objects.update(p.o for s in objects.copy() for p in m.out(s))
        if len(subjects) * len(objects) <= m.bound:
            m.read_block(subjects, objects)

    def _closure_region_counts(self, subject_id: int, object_id: int) -> tuple[int, int]:
        """``(how many nodes reach the subject, how many the object reaches)``, from memory
        when these pairs were read, otherwise one statement and no row."""
        # TK158: a refused write must not load what it is refused for (26.86 s at a million
        # ancestors, docs/tk158-cheap-fanout-refusal-2026-10-22.md sec 1d).
        with self._write_call() as m:
            m.read_sizes((subject_id,), (object_id,))
            return m.size_into(subject_id), m.size_out(object_id)

    def _region(self, m: Overlay, subject_id: int, object_id: int, count: int
                ) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]:
        """``above`` and ``below`` of one edge, after the cycle guard and the fan-out cap.

        THE CAP (ZT-P1-6a) refuses an edge that would add more closure rows than this index
        allows: ``|above| * |below| + |above| + |below|``, which is exact, since the subject is
        never above itself nor the object below itself. It is asked before anything is changed,
        and before more rows are read than it allows (TK158).

        The bound is on GROWTH: an edge REMOVAL is never capped. A cap that refused removes
        would make an over-large region permanently unshrinkable. NOT "revocations are exempt"
        (TK112, 2026-10-03b): under ``but not`` a revocation is an ADD, and those ARE capped on
        the sync path, like any add. That is not a fail-open: the refusal is loud and atomic
        (the write is absent from the log, the set engine and the index alike). It is a
        SYNC-ADMISSION bound: inside ``fanout_cap_suspended`` (the async apply step and the
        non-bulk ``build_index``, which replay already-committed rows) it logs instead of
        refusing. Decision: docs/tk111-stall-aware-freshness-2026-10-02.md sec 7. Not capped
        either: ``bulk_build.py``, which never comes here."""
        cap = self.max_closure_fanout if count > 0 else 0
        counted = None
        if cap and not self._fanout_cap_suspended.on:
            limit = self._row_limit(m)
            m.read_into((subject_id,), limit)
            m.read_out((object_id,), limit)
            n_anc, n_desc = counted = self._closure_region_counts(subject_id, object_id)
            fanout = n_anc * n_desc + n_anc + n_desc
            if fanout > cap:
                if m.pair(object_id, subject_id) is not None:       # the cycle is named first
                    raise InvariantViolation('Cycle detected in backward path')
                self._raise_closure_fanout(fanout, n_anc, n_desc)
        above, below = m.paths_into(subject_id), m.paths_out(object_id)
        if counted is not None and counted != (len(above), len(below)):
            raise InvariantViolation(
                f'closure region count mismatch: count(*) gave {counted}, the loaded region '
                f'has {(len(above), len(below))}')
        # SECURITY-CRITICAL: the only cycle guard on this (bridge) path. As `raise`, not
        # `assert`: under `python -O` an assert vanishes and the expansion proceeds on a cyclic
        # graph: unbounded path counts, permanent phantom reachability, a stale ALLOW
        # (blind-audit C3; zero-trust review 2026-07-26, ZT-P1-2).
        if any(i == object_id for i, _ in above):
            raise InvariantViolation('Cycle detected in backward path')
        if any(i == subject_id for i, _ in below):
            raise InvariantViolation('Cycle detected in forward path')
        fanout = len(above) * len(below) + len(above) + len(below)
        if cap and fanout > cap:
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows (%d ancestors x %d '
                'descendants + fringes) over the limit of %d for store %r',
                fanout, len(above), len(below), cap, self.store_id)
        return above, below

    def _check_path_counts(self, m: Overlay, blocks: list[tuple[list[tuple[int, int]],
                                                               list[tuple[int, int]]]]) -> None:
        """THE PATH-COUNT BOUND (TK111): refuse, before the first change, an addition that would
        push a closure row past ``MAX_PATH_COUNT``. The blocks touch different pairs. Removals
        only shrink a count, so they do not come here."""
        blocks = [b for b in blocks if b[0] and b[1]]
        rows = sum(len(subs) * len(objs) for subs, objs in blocks)
        added = max(max(n for _, n in subs) * max(n for _, n in objs) for subs, objs in blocks)
        if rows <= m.bound:
            m.room(rows)
            for subs, objs in blocks:
                m.read_block([i for i, _ in subs], [i for i, _ in objs])
            largest = m.most_paths                  # of every pair read so far
        elif added <= MAX_PATH_COUNT:
            m.send()
            largest = max(m.largest_stored([i for i, _ in subs], [i for i, _ in objs])
                          for subs, objs in blocks)
        else:
            largest = 0
        if added + largest <= MAX_PATH_COUNT:
            return
        for subs, objs in blocks:                   # near the limit: one pair at a time
            for some, others in _pieces(subs, objs, m.bound):
                m.room(len(some) * len(others))
                m.read_block([i for i, _ in some], [i for i, _ in others])
                for s, by in some:
                    for o, to in others:
                        p = m.pair(s, o)
                        new = by * to + (0 if p is None else p.n)
                        if new > MAX_PATH_COUNT:
                            self._raise_path_count(s, o, new)

    def _change_paths(self, m: Overlay, subjects: list[tuple[int, int]],
                      objects: list[tuple[int, int]], sign: int) -> None:
        """``Overlay.change_block``, in pieces that fit the bound."""
        if subjects and objects:
            for some, others in _pieces(subjects, objects, m.bound):
                m.room(len(some) * len(others))
                m.change_block(some, others, sign)

    def _add_direct_edge_unsafe(self, subject_id: int, object_id: int, count: int) -> None:
        """One direct edge more (``count`` 1) or fewer (-1), with everything that follows from
        it: the closure rows, their flips, the ``reference_count`` of both nodes, and implicit
        nodes left without an edge. ``subject_id == object_id`` with -1 removes the node and
        all its edges.

        Each closure row holds how many paths there are. The new edge adds
        ``paths(a -> subject) * paths(object -> d)`` for every pair above and below it, and its
        own row; a removal takes the same numbers off again. Nothing is changed before the last
        refusal. The flips come in this order: the pairs across, those of the subject, those of
        the object, and the edge itself last when it is added, first when it goes."""
        if count not in (-1, 1):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')
        with self._write_call() as m:
            if subject_id == object_id:
                if count != -1:
                    # DELIBERATELY NOT AdmissionRejected: an internal-contract failure (no
                    # user write can reach it), so it must stay a bug signal.
                    raise ValueError('node-removal shortcut only supports count == -1')
                self._remove_node_unsafe(m, subject_id)
                return
            above, below = self._region(m, subject_id, object_id, count)
            this, that = [(subject_id, 1)], [(object_id, 1)]
            blocks = [(above, below), (this, below), (above, that)]
            if count > 0:
                self._check_path_counts(m, [*blocks, (this, that)])
            derived = self._writing_derived
            with m.one_change():
                if count < 0:
                    m.change_direct(subject_id, object_id, count, derived)
                for subs, objs in blocks:
                    self._change_paths(m, subs, objs, count)
                if count > 0:
                    m.change_direct(subject_id, object_id, count, derived)
                for node in m.load_nodes((subject_id, object_id)).values():
                    m.set_node(node, count)

    def _remove_node_unsafe(self, m: Overlay, node_id: int) -> None:
        """Remove a node with every edge that touches it: the paths through it, then its own
        rows, then one count off each neighbour per direct edge (blind-audit C1: without it
        every neighbour keeps an inflated ``reference_count``, which defeats the GC of bridges
        and public nodes), then the node."""
        above, below = m.paths_into(node_id), m.paths_out(node_id)
        debits = m.direct_degrees(node_id)
        neighbours = m.load_nodes(debits)
        node = m.node(node_id)
        this = [(node_id, 1)]
        with m.one_change():
            self._change_paths(m, above, below, -1)
            for subs, objs in ((this, below), (above, this)):
                if subs and objs:
                    for some, others in _pieces(subs, objs, m.bound):
                        m.room(len(some) * len(others))
                        m.clear_block([i for i, _ in some], [i for i, _ in others])
            for other_id, debit in debits.items():
                other = neighbours.get(other_id)
                if other is not None:
                    if other.reference_count < debit:
                        raise InvariantViolation('reference_count would go negative '
                                                 '(neighbour debit exceeds count)')
                    m.set_node(other, -debit)
            if node is not None:
                m.kill(node)

''')

cut('        # Per-batch resolution cache (perf N15). Serve/record', '    def _db_node(self, predicate', '''        key = (predicate, entity_type, entity_name, wildcard)
        m = opened(self.session, self.store_id)
        found = self._db_node(*key) if m is None else m.find([key]).get(key)
        # explicit is sticky: an implicit node can be promoted to explicit, never
        # demoted (the processor's residue anchoring depends on this)
        promote = implicit is False and found is not None and found.implicit
        if found is not None and not promote:
            return found
        if found is None and not create_if_missing:
            raise KeyError(f'Node missing: {predicate=}, {entity_type=}, {entity_name=}')
        if m is None:
            with self._write_call():                # again, under the store lock
                return self.node(predicate, entity_type, entity_name,
                                 create_if_missing=create_if_missing, implicit=implicit,
                                 wildcard=wildcard)
        if found is not None:
            m.set_node(found, implicit=False)
            return found
        # New nodes are implicit unless the caller says otherwise: ``implicit=None`` too.
        return m.create([key], implicit is not False)[0]

''')
cut('        """The raw ``Node`` identity SELECT shared by', '        return self.session.exec(\n            select(Node)', '''        """The node as stored, by its identity; for use outside a write."""
''')
cut('        """Read-only, cache-aware resolution of a CONCRETE node', '    def resolve_node_ids', '''        """The CONCRETE node (``wildcard == ''``) or ``None``. Never creates, never promotes."""
        key = (predicate, entity_type, name, '')
        m = opened(self.session, self.store_id)
        return self._db_node(*key) if m is None else m.find([key]).get(key)

''')
s=s.replace('''their wildcard variants) before it can probe an edge; this resolves them with
        one row-value ``IN`` instead of one SELECT each. It serves and populates the
        same per-batch node cache as ``node`` / ``cached_concrete_node``, so only
        genuine cache misses reach SQL.
''','''their wildcard variants) before it can probe an edge; this resolves them with
        one row-value ``IN`` instead of one SELECT each. Inside a write only what the
        write has not read yet reaches SQL.
''')
cut('        """``resolve_node_ids``, with the node rows themselves."""', '    def _require_live_nodes', '''        """``resolve_node_ids``, with the node rows themselves."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.find(keys)
        out: dict[tuple[str, str, str, str], Node] = {}
        misses = list(dict.fromkeys(keys))              # subject and object can coincide
        size = IDS_PER_STATEMENT // 4                   # four parameters a key
        for start in range(0, len(misses), size):
            for n in self.session.exec(
                    select(Node)
                    .where(Node.store_id == self.store_id)
                    .where(tuple_(col(Node.predicate), col(Node.type), col(Node.name),
                                  col(Node.wildcard)).in_(misses[start:start + size]))):
                out[n.predicate, n.type, n.name, n.wildcard] = n
        return out

''')
cut('    def _require_live_nodes', '    def _add_edge_locked', '''    def _require_live_nodes(self, m: Overlay, *node_ids: int) -> None:
        """Both endpoints must still exist, read under the store lock: a stale id from a
        resolution before it, racing a concurrent ``remove_node``, would otherwise insert a
        dangling edge (blind-audit C2)."""
        live = m.load_nodes(node_ids)
        for nid in node_ids:
            if nid not in live:
                # DELIBERATELY NOT AdmissionRejected: a stale id reaching the row writer
                # is a liveness/locking failure, not a refusal of the user's write.
                raise ValueError(f'node id {nid} no longer exists (concurrent removal?)')

''')
cut('        triple = self.session.exec(\n            select(Edge)\n            .where(Edge.store_id == self.store_id)\n            .where(Edge.subject_id == object_id)', '    @own_autoflush(lambda self: self.session)\n    def add_edge_by_id', '''        with self._write_call() as m:
            self._prepare(m, [(subject_id, object_id)])
            if m.pair(object_id, subject_id) is not None:
                # AdmissionRejected: the reverse-reachability pre-check -- admitting this
                # edge would close a cycle. A correct refusal of the write.
                raise AdmissionRejected(
                    f'{subject_id=} is reachable from {object_id=}, adding this edge would '
                    f'create a cycle')
            self._add_direct_edge_unsafe(subject_id, object_id, 1)

''')
cut('        self._lock_store()\n        self._require_live_nodes(subject_id, object_id)\n        self._add_edge_locked', '    def _raise_no_direct_edge', '''        with self._write_call() as m:
            self._require_live_nodes(m, subject_id, object_id)
            self._add_edge_locked(subject_id, object_id)

    def _paths_below(self, m: Overlay, subject_id: int, object_id: int, count: int
                     ) -> list[tuple[int, int]]:
        """``below`` for changing edges to ``object_id`` from ``subject_id`` and others that
        nothing reaches. Each edge ADDED adds one closure row per entry, so the fan-out cap is
        asked once, for one edge, before anything is changed, and no more rows are read than it
        allows. A removal is never capped."""
        cap = self.max_closure_fanout if count > 0 else 0
        if cap and not self._fanout_cap_suspended.on:
            m.read_out((object_id,), self._row_limit(m))
            if m.size_out(object_id) > cap:
                n_anc, n_desc = self._closure_region_counts(subject_id, object_id)
                self._raise_closure_fanout(n_anc * n_desc + n_anc + n_desc, n_anc, n_desc)
        below = m.paths_out(object_id)
        if cap and len(below) > cap:
            _log.warning(
                'closure fan-out cap exceeded on a replayed row (async apply or '
                'build_index), materialised anyway: %d closure rows per edge over the limit '
                'of %d for store %r', len(below), cap, self.store_id)
        return below

    def _change_edges_from_unreached(self, subject_ids: Sequence[int], object_id: int,
                                     count: int) -> None:
        """``add_edge_by_id`` (``count`` 1) or ``remove_edge_by_id`` (-1) from each of
        ``subject_ids`` to ONE object, changed as one block: the same refusals, the same final
        rows and the same outbox rows as one edge at a time. Nothing is changed before the last
        refusal.

        The caller names each subject once and has asked ``Overlay.anyone_reaches`` about them.
        So no subject has an ancestor: each edge touches only the subject's own rows on the
        object and on what the object reaches, no two edges touch the same row, and no edge can
        close a cycle.

        The fan-out cap is a bound on ONE edge, and stays that: a bound on the sum would refuse
        a set of edges that is admitted one by one."""
        # Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md section 11 (3a).
        if count not in (-1, 1):
            raise InvariantViolation('direct-edge delta must be exactly -1 or +1')
        with self._write_call() as m:
            below = self._paths_below(m, subject_ids[0], object_id, count)
            self._require_live_nodes(m, *subject_ids, object_id)
            nodes, target = m.load_nodes(subject_ids), m.load_nodes((object_id,))[object_id]
            that, derived = [(object_id, 1)], self._writing_derived
            targets = [*(i for i, _ in below), object_id]
            size = max(1, m.bound // len(targets))
            pieces = [subject_ids[i:i + size] for i in range(0, len(subject_ids), size)]
            if count > 0:
                self._check_path_counts(m, [([(s, 1) for s in subject_ids], [*below, *that])])
            for some in pieces if count < 0 else ():
                if len(some) * len(targets) <= m.bound:
                    m.room(len(some) * len(targets))
                    m.read_block(some, targets)
                for s in some:
                    p = m.pair(s, object_id)
                    if p is None or p.d == 0:
                        self._raise_no_direct_edge(s, object_id)
            with m.one_change():
                for some in pieces:
                    if len(some) * len(targets) <= m.bound:
                        m.room(len(some) * len(targets))
                        m.read_block(some, targets)
                    for s in some:
                        if count < 0:
                            m.change_direct(s, object_id, count, derived)
                        self._change_paths(m, [(s, 1)], below, count)
                        if count > 0:
                            m.change_direct(s, object_id, count, derived)
                    for s in some:
                        m.set_node(nodes[s], count)
                m.set_node(target, count * len(subject_ids))

''')
cut('        triple = self.session.exec(\n            select(Edge)\n            .where(Edge.store_id == self.store_id)\n            .where(Edge.subject_id == subject_id)\n            .where(Edge.object_id == object_id)\n        ).first()\n\n        if triple is None or', '    @own_autoflush(lambda self: self.session)\n    def remove_edge_by_id', '''        with self._write_call() as m:
            self._prepare(m, [(subject_id, object_id)])
            p = m.pair(subject_id, object_id)
            if p is None or p.d == 0:
                # AdmissionRejected: same family as 'Non-existent edge cannot be removed'
                # (that one is the node-resolution miss; this one is the edge-row miss).
                # Validity parity with the set engine's 'non-existent tuple cannot be
                # removed'.
                self._raise_no_direct_edge(subject_id, object_id)
            self._add_direct_edge_unsafe(subject_id, object_id, -1)

''')
s=s.replace('''        self._lock_store()   # serialize the ref-counted closure mutation (held until commit)
        self._require_live_nodes(subject_id, object_id)
        self._remove_edge_locked(subject_id, object_id)
''','''        with self._write_call() as m:
            self._require_live_nodes(m, subject_id, object_id)
            self._remove_edge_locked(subject_id, object_id)
''')
s=s.replace('''        """The edge point lookup only: is object reachable from subject?"""
''','''        """The edge point lookup only: is object reachable from subject?"""
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.pair(subject_id, object_id) is not None
''')
s=s.replace('''        """Whether a *direct* edge row exists (used by the facade for idempotent bridges)."""
''','''        """Whether a *direct* edge row exists (used by the facade for idempotent bridges)."""
        m = opened(self.session, self.store_id)
        if m is not None:
            p = m.pair(subject_id, object_id)
            return p is not None and p.d > 0
''')
s=s.replace('''        self._lock_store()   # lock BEFORE resolution: a concurrent remove_node in the
        # resolve-then-mutate gap would hand us stale ids (blind-audit C2)
        _subject = self.node(subject_predicate, subject_type, subject_name, create_if_missing=True)
        _object = self.node(relation, object_type, object_name, create_if_missing=True)
        # resolved under the lock: live by construction, no re-verification round trip
        self._add_edge_locked(persisted_id(_subject), persisted_id(_object))
''','''        with self._write_call():    # which locks BEFORE the resolution: a concurrent remove_node
            # in the resolve-then-mutate gap would hand us stale ids (blind-audit C2)
            _subject = self.node(subject_predicate, subject_type, subject_name,
                                 create_if_missing=True)
            _object = self.node(relation, object_type, object_name, create_if_missing=True)
            self._add_edge_locked(persisted_id(_subject), persisted_id(_object))
''')
cut('        self._lock_store()   # lock before resolution (blind-audit C2)\n        try:\n            _subject = self.node', '    @own_autoflush(lambda self: self.session)\n    def remove_node', '''        with self._write_call():    # which locks before the resolution (blind-audit C2)
            try:
                _subject = self.node(subject_predicate, subject_type, subject_name,
                                     create_if_missing=False)
                _object = self.node(relation, object_type, object_name, create_if_missing=False)
            except KeyError as e:
                # AdmissionRejected: an endpoint the store never saw -- removing what is
                # not there is a correct refusal (validity parity with the set engine).
                raise AdmissionRejected('Non-existent edge cannot be removed') from e
            self._remove_edge_locked(persisted_id(_subject), persisted_id(_object))

''')
cut('        self._lock_store()   # serialize node deletion', '    def check_reachable(self', '''        with self._write_call() as m:
            node_id = persisted_id(self.node(predicate, entity_type, entity_name,
                                             create_if_missing=False))
            self._add_direct_edge_unsafe(node_id, node_id, -1)
            # The last barrier between `remove_node` and a dangling edge row, on a table whose
            # foreign keys SQLite does not enforce. As `raise`, not `assert` (ZT-P1-2).
            if m.size_into(node_id) or m.size_out(node_id):
                raise InvariantViolation(
                    f'remove_node left a dangling edge row referencing deleted node {node_id} '
                    f'-- path-count corruption')

''')
cut('    def _closure_rows(self', '    def lookup_reachable', '')
s=s.replace('''        """Ids of every node reachable from node ``subject_id``."""
''','''        """Ids of every node reachable from node ``subject_id``."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return {p.o for p in m.out(subject_id)}
''')
s=s.replace('''        """Ids of every node that can reach node ``object_id``."""
''','''        """Ids of every node that can reach node ``object_id``."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return {p.s for p in m.into(object_id)}
''')
s=s.replace('''class ReachabilityIndex:
''','''def _pieces(subjects: list[tuple[int, int]], objects: list[tuple[int, int]], bound: int
            ) -> Iterator[tuple[list[tuple[int, int]], list[tuple[int, int]]]]:
    """A block cut into blocks of at most ``bound`` pairs, subject after subject."""
    size = max(1, bound // len(objects))
    for i in range(0, len(subjects), size):
        for j in range(0, len(objects), bound):
            yield subjects[i:i + size], objects[j:j + bound]


class ReachabilityIndex:
''',1)
# imports
s=s.replace('from collections.abc import Iterable, Iterator, Sequence\n','from collections.abc import Collection, Iterable, Iterator, Sequence\n')
s=s.replace('from enum import Enum\n','')
s=s.replace('from typing import Final, NoReturn, Protocol, cast\n','from typing import Any, NoReturn, Protocol, cast\n')
cut('from sqlalchemy import (CursorResult','from sqlalchemy.exc','''from sqlalchemy import (ARRAY, ColumnElement, CursorResult, Engine, Row, Table, any_, bindparam,
                        cast as cast_to, column, delete, event, func, insert, literal_column,
                        select as sa_select, true, tuple_, update)
''')
s=s.replace('from sqlalchemy.orm.attributes import set_committed_value\nfrom sqlalchemy.orm.util import identity_key\n','')
s=s.replace('from zanzibar.graphindex.multiset import MultiSet\n','')
s=s.replace('from .invariants import InvariantViolation, note_edge_flips\n','from .invariants import InvariantViolation\n')
s=s.replace('''from zanzibar.schema.errors import ZanzibarError

_log =''','''from .overlay import Overlay, opened, write_call
from zanzibar.schema.errors import ZanzibarError

_log =''')
open(p,'w').write(s)
