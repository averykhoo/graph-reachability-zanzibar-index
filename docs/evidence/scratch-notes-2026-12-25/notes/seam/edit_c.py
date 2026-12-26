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
rep('''    The constructor reads what every leaf of the plan needs, for all subjects together: the
    stored parents and grants, then one read each for the nodes, the residues and the closure
    rows. After that the plan's''','''    What every leaf of the plan needs is DECLARED and read beforehand (``DeltaProcessor._declare``),
    for a whole piece of a cascade round in a few statements. The constructor and the plan run
    inside ``Overlay.closed``, where a read nobody declared raises ``UndeclaredRead`` instead of
    counting as "not a member". The plan's''')
rep('''closures as for one subject, and only the reads
    of''','''closures as for one subject, and only the reads
    of''')
cut('''    def __init__(self, proc: 'DeltaProcessor', key: Key, names: Collection[SubjectKey] | None,
                 also''','''        reaching: dict[int, set[int]] = {}''','''    def __init__(self, proc: 'DeltaProcessor', key: Key,
                 names: Collection[SubjectKey] | None):
        super().__init__(proc, key[0], key[2])
        proc._declare({key: names})
        with proc._overlay().closed():
            self._gather(_Reads(proc, key, names))

    def _gather(self, reads: '_Reads') -> None:
        """Who the subjects are and what holds for them, from the rows that were read."""
        proc, key, names, ids = self.proc, reads.key, reads.names, reads.ids
        m, tainted = proc._overlay(), proc.compiled.tainted
        self._leaves, nodes, star_ids = reads.leaves, reads.nodes, reads.star_ids
        states = {k: (e.stars, e.neg, e.upos) for k, i in reads.records.items()
                  for e in (m.record(i),)}
        nothing: tuple[frozenset, frozenset, frozenset] = (frozenset(), frozenset(), frozenset())
        self.own = states.get(key, nothing)
        own_id = reads.records.get(key)
''')
rep('m.holding(node_ids, named)','m.holding(reads.objects, reads.named)')
rep('sorted(wanted | found.keys())','sorted(reads.wanted | found.keys())')
rep('''class _SetContext(_EvalContext):''','''class _Reads:
    """What evaluating one derived key reads: the ids of its operands' nodes, of their residues
    and of the subjects. The one list both the declaration and the evaluation go by."""

    def __init__(self, proc: 'DeltaProcessor', key: Key,
                 names: Collection[SubjectKey] | None):
        self.proc, self.key, self.names = proc, key, names
        self.leaves = proc._operands_of(key)
        # No operand can hold for EVERY object (a ``T:*`` object): the compiler refuses such a
        # shape on every relation a plan reads (``_reject_object_wildcard_scope``), so there
        # is no 'all' node to read beside an operand's own.
        self.operands = sorted({key, *(k for ops in self.leaves.values() for k in ops.keys)})
        self.shapes = {(t, p) for t, p in proc.subject_shapes
                       if names is None or any((s[1], s[0]) == (t, p) for s in names)}
        # For everyone: also the userset of each stored grant, and the from-chain userset
        # subjects of TTU leaves (oracle ttu_leaf identity rule; lookup-gate X4a), which may
        # have no node.
        self.wanted: set[SubjectKey] = set(names) if names is not None else {
            *proc._from_chain_keys(key[0], key[2], proc.compiled.plans[key[0], key[1]]),
            *((r, t, n) for leaf, ops in self.leaves.items() if leaf[0] == 'derived-userset'
              for t, r, n in ops.keys)}

    def node_keys(self) -> Iterable[tuple[str, str, str, str]]:
        yield from ((r, t, n, '') for t, r, n in self.operands)
        yield from ((p, t, '*', 'any') for t, p in self.shapes)
        yield from ((*s, '') for s in self.wanted)

    @cached_property
    def nodes(self) -> dict[tuple[str, str, str, str], Node]:
        return self.proc._overlay().find(self.node_keys())

    @cached_property
    def ids(self) -> dict[tuple[str, str, str, str], int]:
        return {k: persisted_id(n) for k, n in self.nodes.items()}

    @cached_property
    def star_ids(self) -> dict[int, tuple[str, str]]:
        """The star node of each subject shape."""
        return {self.ids[p, t, '*', 'any']: (t, p) for t, p in sorted(self.shapes)
                if (p, t, '*', 'any') in self.ids}

    @cached_property
    def named(self) -> set[int] | None:
        """The ids of the subjects and of their stars; None: everyone."""
        return None if self.names is None else {
            *(self.ids[(*s, '')] for s in self.names if (*s, '') in self.ids), *self.star_ids}

    @cached_property
    def records(self) -> dict[Key, int]:
        """The node of every derived operand, and of the key itself."""
        return {k: self.ids[k[1], k[0], k[2], ''] for k in self.operands
                if (k[0], k[1]) in self.proc.compiled.tainted
                and (k[1], k[0], k[2], '') in self.ids}

    @cached_property
    def objects(self) -> set[int]:
        """The node of every operand, and of the key itself."""
        return {self.ids[r, t, n, ''] for t, r, n in self.operands if (r, t, n, '') in self.ids}

    def people(self) -> set[int]:
        """Everyone the rows and residues that were read name."""
        m, out = self.proc._overlay(), set()
        for i in self.records.values():
            out |= m.record(i).neg | m.record(i).upos
        for _o, s, _direct in m.holding(self.objects, None):
            out.add(s)
        return out - self.star_ids.keys()


class _SetContext(_EvalContext):''')
# processor: declare
rep('''        # TK144 (C5): the facade's derived read evaluates''','''        # What ``_declare`` has read: key -> scope, good while ``Overlay.epoch`` is the same.
        self._declared: dict[Key, Scope] = {}
        self._declared_at: tuple[Overlay, int] | None = None
        # TK144 (C5): the facade's derived read evaluates''')
rep('''    # ------------------------------------------------------------------ #
    # Enumerations (all data-bounded''','''    # ------------------------------------------------------------------ #
    # Declared reads
    # ------------------------------------------------------------------ #

    def _was_declared(self, m: Overlay, key: Key, scope: Scope | Collection[SubjectKey]) -> bool:
        if self._declared_at != (m, m.epoch):
            self._declared, self._declared_at = {}, (m, m.epoch)
            return False
        if key not in self._declared:
            return False
        have = self._declared[key]
        return have is None or scope is not None and have.issuperset(scope)

    def _declare(self, group: Mapping[Key, Collection[SubjectKey] | None],
                 *, whole: bool = True) -> bool:
        """Read together everything that evaluating the keys of ``group`` reads, each for its
        scope, and most of what writing the answers does. False, and not complete, when these
        are more closure pairs than the bound and ``whole`` is not set.

        A READ THAT IS MISSING HERE is no wrong answer: the evaluation runs inside
        ``Overlay.closed`` and raises ``UndeclaredRead``. What the WRITE reads may be missing;
        it is then read when it is needed."""
        m = self._overlay()
        group = {k: names for k, names in group.items() if not self._was_declared(m, k, names)}
        if not group:
            return True
        epoch, at_most = m.epoch, None if whole else m.bound
        # -- where the operands are: raw stored parents and grants --
        self._read_structure(m, group)
        # -- the nodes, the residues, the closure pairs --
        reads = [_Reads(self, key, names) for key, names in group.items()]
        m.find(k for r in reads for k in r.node_keys())
        m.read_records(i for r in reads for i in r.records.values())
        everyone, some = [r for r in reads if r.named is None], [r for r in reads if r.named]
        if not m.read_into({o for r in everyone for o in r.objects}, at_most):
            return False
        subjects = {i for r in some for i in cast(set, r.named)}
        objects = {o for r in some for o in r.objects}
        if len(subjects) * len(objects) <= m.bound:
            m.read_block(subjects, objects)
        else:
            for r in some:
                m.read_block(cast(set, r.named), r.objects)
        m.load_nodes(sorted({i for r in everyone for i in r.people()}))
        # -- for the writes: what the objects lead to, and the pairs there --
        public = {r.records[r.key] for r in reads if r.key in r.records}
        m.alike |= public | subjects
        if m.read_out(public, m.bound) and subjects:
            targets = public | {p.o for i in public for p in m.out(i)}
            if len(subjects) * len(targets) <= m.bound:
                m.read_block(subjects, targets)
                m.read_into(subjects, m.bound)
        if m.epoch == epoch:
            self._declared.update({k: None if names is None else frozenset(names)
                                   for k, names in group.items()})
        return True

    def _read_structure(self, m: Overlay, keys: Iterable[Key]) -> None:
        """Read the stored grants and parents that say where the operands of ``keys`` are."""
        found: dict[tuple[str, str, str, str], None] = {}
        for t, rel, name in keys:
            for spec, node in zip((plan := self.compiled.plans[t, rel]).leaves, plan.leaf_nodes,
                                  strict=True):
                if spec.kind == 'derived-userset':
                    found[node.predicate, t, name, ''] = None
                elif spec.kind == 'derived-ttu':
                    found[node.tupleset_rel, t, name, ''] = None
        if found:
            ids = [persisted_id(n) for n in m.find(found).values()]
            m.read_direct(ids)
            m.load_nodes(p.s for i in ids for p in m.direct(i))

    def _declare_pieces(self, keys: list[Key], scopes: Mapping[Key, Scope]) -> Iterator[Key]:
        """``keys`` in their order, each after what its evaluation reads was read: together for
        as many keys as fit the bound."""
        m, at, size = self._overlay(), 0, len(keys)
        while at < len(keys):
            m.breathe()
            while not self._declare({k: scopes[k] for k in keys[at:at + size]},
                                    whole=size == 1):
                size = max(1, size // 2)
            yield from keys[at:at + size]
            at += size

    # ------------------------------------------------------------------ #
    # Enumerations (all data-bounded''')
rep('''                for key in sorted(keys, key=lambda k: (stratum_of(k), k)):
                    object_type, rel, obj_name = key
                    subjects = keys[key]
                    if subjects is None:
                        self.reconcile(object_type, rel, obj_name)
                    else:
                        self.reconcile_subjects(object_type, rel, obj_name, subjects)
''','''                for _, group in groupby(sorted(keys, key=lambda k: (stratum_of(k), k)),
                                        key=stratum_of):
                    # keys of one stratum do not read each other's answers
                    for key in self._declare_pieces(list(group), keys):
                        object_type, rel, obj_name = key
                        subjects = keys[key]
                        if subjects is None:
                            self.reconcile(object_type, rel, obj_name)
                        else:
                            self.reconcile_subjects(object_type, rel, obj_name, subjects)
''')
rep('''        # (0) whom to evaluate: ``_SetContext`` lists them; added here are the from-chain
        #     userset subjects of TTU leaves (oracle ttu_leaf identity rule; lookup-gate
        #     X4a), which may have no node.
        ctx = _SetContext(self, key, None, also=self._from_chain_keys(object_type, obj_name, plan))
        # (1) stars: the pinned star×boolean fold, compiled into stars_fn.
        return self._record_answers(key, ctx, plan.stars_fn(ctx))
''','''        # (0) whom to evaluate: ``_SetContext`` lists them.
        ctx = _SetContext(self, key, None)
        # (1) stars: the pinned star×boolean fold, compiled into stars_fn.
        with self._overlay().closed():
            stars = plan.stars_fn(ctx)
        return self._record_answers(key, ctx, stars)
''')
rep('''        answers = {s: bool(check(ctx, s)) for s in ctx.subjects}
''','''        with self._overlay().closed():
            answers = {s: bool(check(ctx, s)) for s in ctx.subjects}
''')
# reach batching
rep('''        # -- pass 2, once per object: its dependents, for everybody pass 1 collected --
''','''        # -- pass 2, once per object: its dependents, for everybody pass 1 collected --
        self._reach_dependents(m, changed)
''')
rep('''        bumped, self._bumped = self._bumped, {}
''','''        bumped, self._bumped = self._bumped, {}
        self._reach_dependents(self._overlay(), {(t, r, n): None for t, r, n in bumped})
''')
rep('''    @own_autoflush(lambda self: self.session)
    def run_cascade(''','''    def _reach_dependents(self, m: Overlay, changed: Iterable[Key]) -> None:
        """Read together which objects the changed ones lead to, for ``_fan_out`` and the
        target arm of ``_map_deltas_to_keys``. One that is missing here is read there."""
        sources: dict[tuple[str, str], set[tuple[str, str, str, str]]] = {}
        for t, rel, name in changed:
            for edge in self.compiled.dependents.get((t, rel), []):
                if edge.via != 'computed':
                    at = '...' if edge.via == 'ttu' else rel
                    sources.setdefault((edge.dependent[0], cast(str, edge.tupleset_rel
                                        if edge.via == 'ttu' else edge.leaf)), set()).add(
                                            (at, t, name, ''))
            for edge in self.compiled.target_feeders.get((t, rel), []):
                sources.setdefault((edge.dependent[0], cast(str, edge.tupleset_rel)), set()
                                   ).update({('...', t, name, ''), ('...', t, '*', 'any')})
        nodes = m.find(k for keys in sources.values() for k in keys)
        for (dep_t, predicate), keys in sources.items():
            m.reach((persisted_id(nodes[k]) for k in keys if k in nodes), dep_t, predicate)

    @own_autoflush(lambda self: self.session)
    def run_cascade(''')
# scc
rep('''                    if k not in found:
                        found[k] = self._scc_inputs(k, sid)
                        queue.extend(i for i in found[k] if i not in known)
''','''                    if k not in found:
                        if k not in read:                 # one level of parents at a time
                            level = [i for i in (k, *queue) if i not in read]
                            self._read_structure(self._overlay(), level)
                            read.update(level)
                        found[k] = self._scc_inputs(k, sid)
                        queue.extend(i for i in found[k] if i not in known)
''')
rep('''        with self._stored_cache_scope():
            while waiting:
''','''        read: set[Key] = set()
        with self.idx._write_call() as m, self._stored_cache_scope():
            while waiting:
''')
rep('''                    waiting.difference_update(part)
''','''                    m.breathe()
                    if not all(self._was_declared(m, k, None) for k in part):
                        # with every other key known to wait, or by itself when that is too much
                        if not self._declare(dict.fromkeys(
                                [*part, *sorted((waiting & found.keys()) - set(part))]),
                                whole=False):
                            self._declare(dict.fromkeys(part))
                    waiting.difference_update(part)
''')
rep('from collections.abc import Collection, Iterable\nfrom contextlib import contextmanager\n','from collections.abc import Collection, Iterable, Iterator, Mapping\nfrom contextlib import contextmanager\nfrom functools import cached_property\nfrom itertools import groupby\n')
open(p,'w').write(s)
