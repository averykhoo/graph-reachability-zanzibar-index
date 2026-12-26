p='src/zanzibar/graphindex/overlay.py'
s=open(p).read()
def rep(a,b,n=1):
    global s
    assert s.count(a)>=1, a
    s=s.replace(a,b,n)
def cut(start, end, new):
    global s
    a=s.index(start); b=s.index(end, a+1)
    s=s[:a]+new+s[b:]
cut('def opened(', '@contextmanager\ndef write_call', '''def _open_ones(session: Session) -> list[Overlay]:
    # One of an earlier transaction can be left over when two interrupts cut a call off.
    return [m for m in session.info.get(_OVERLAYS, {}).values()
            if m.txn is session.get_transaction()]


def opened(session: Session, store_id: str) -> Overlay | None:
    """The overlay of the write call under way on this store and session."""
    overlays = session.info.get(_OVERLAYS)
    m = overlays.get(store_id) if overlays else None
    return m if m is not None and m.txn is session.get_transaction() else None


def _before_statement(state: Any) -> None:
    """Somebody runs a statement on the session while a call is open: the database must hold
    the rows that wait, and after a write of theirs nothing we have read can be relied on."""
    for m in _open_ones(state.session):
        if not m._ours:
            m.foreign += 1
            m.send()
            if not state.is_select:
                m.forget()


def _before_commit(session: Session) -> None:
    for m in _open_ones(session):
        if m.waiting:
            raise InvariantViolation(
                f'commit inside an open write call of store {m.store_id!r}: '
                f'{len(m.changed)} closure rows were not sent yet')


''')
rep('def write_call(session: Session, store_id: str, cache: dict) -> Iterator[Overlay]:','def write_call(session: Session, store_id: str) -> Iterator[Overlay]:')
rep('''    outer = opened(session, store_id)
    if outer is not None:
        yield outer
        return
    if session.new''','''    if session.new''')
rep('the outermost ``with`` block ends."""','the ``with`` block ends. The\n    caller holds the store lock, and has asked ``opened`` first."""')
rep('m = Overlay(session, store_id, cache, writes=True)','m = Overlay(session, store_id)')
rep('            if not m.torn:\n','            if not (m.torn or m.partial):\n')
cut('    """See the module docstring. ``writes`` False','        self.bound = ','''    """See the module docstring."""

    def __init__(self, session: Session, store_id: str):
        self.session, self.store_id = session, store_id
        self.txn = session.get_transaction()
''')
rep('''        self.held = 0                                    # pairs in memory
''','''        self.held = 0                                    # pairs in memory
        self.most_paths = 0                              # no pair in memory ever had more
''')
rep('''        self.nodes: dict[int, Node | None] = {}
''','''        self.cache: dict[NodeKey, Node | None] = {}      # None: there is no such node
        self.nodes: dict[int, Node | None] = {}
''')
rep('''        self.node_was: dict[int, tuple[int, bool]] = {}  # (reference count, implicit) stored
        self.dead: dict[int, Node] = {}
''','''        self.node_was: dict[int, tuple[int, bool]] = {}  # (reference count, implicit) stored
        self.node_now: dict[int, tuple[int, bool]] = {}  # the same, waiting
        self.dead: dict[int, Node] = {}                  # waiting to be deleted
        self.killed: set[int] = set()                    # every node this call removed
''')
rep('''        self.made: set[int] = set()                      # ids of nodes this call created
''','''        self.made: set[int] = set()                      # created since the last ``send``
''')
rep('''        self.records_changed: set[int] = set()
''','''        self.records_changed: set[int] = set()
        self.reborn: list[int] = []                      # emptied and filled again: a new row
''')
rep('''        self.torn = False
        self.epoch''','''        self.torn = False                                # cut off inside one change of memory
        self.partial = False                             # an edge is not finished
        self.epoch''')
rep('''            of_o[s] = p
            self.held += 1
        self.most_held''','''            of_o[s] = p
            self.held += 1
            if n > self.most_paths:
                self.most_paths = n
        self.most_held''')
cut("        size = core.IDS_PER_STATEMENT // 2\n        for some, objs in want.items():", "    def pair(self", '''        for some, objs in want.items():
            self._add(core.rows_of_block(
                self.session, _PAIR, _edge.c.subject_id, _edge.c.object_id, sorted(some),
                sorted(objs), _edge.c.store_id == self.store_id))
            for o in objs:
                self.asked.setdefault(o, []).append(some)

    def anyone_reaches(self, objects: Iterable[int]) -> bool:
        """Whether a pair ends on any of these nodes."""
        objects = list(objects)
        return not self.read_into(objects, self.bound) or any(
            p.n > 0 for o in objects for p in self.by_o.get(o, {}).values())

''')
rep('''    # -- counts, sums and names the database can give without the rows --
''','''    def direct_degrees(self, node_id: int) -> dict[int, int]:
        """How many direct edges join this node and each other one."""
        if node_id in self.full_s and node_id in self.full_o:
            rows = sorted((p for p in (*self.by_o.get(node_id, {}).values(),
                                       *self.by_s.get(node_id, {}).values()) if p.d > 0),
                          key=lambda p: p.at)
            pairs: Iterable[Any] = [(p.s, p.o, p.d) for p in rows]
        else:
            self.send()
            pairs = self.session.connection().execute(
                select(*_PAIR[1:4]).where(
                    _edge.c.store_id == self.store_id, _edge.c.direct_edge_count > 0,
                    (_edge.c.subject_id == node_id) | (_edge.c.object_id == node_id))
                .order_by(_edge.c.id))
        out: dict[int, int] = {}
        for s, o, d in pairs:
            other = s if o == node_id else o
            out[other] = out.get(other, 0) + d
        return out

    # -- counts, sums and names the database can give without the rows --
''')
rep('''        p.d, p.n, p.v = d, n, v
        if n == 0 and p.n0 == 0:''','''        p.d, p.n, p.v = d, n, v
        if n > self.most_paths:
            self.most_paths = n
        if n == 0 and p.n0 == 0:''')
cut('    def change_direct(','    def largest_stored','''    @contextmanager
    def one_change(self) -> Iterator[None]:
        """Changes that only make sense together. Cut off inside, they are never sent, and what
        a ``send`` has written of them must be rolled back."""
        self.partial = True
        yield
        self.partial = False                             # not after an exception

    def _done(self) -> None:
        self.torn = False
        self.most_waiting = max(self.most_waiting, len(self.changed))
        self.most_held = max(self.most_held, self.held)

    def change_direct(self, s: int, o: int, count: int, derived: bool) -> None:
        """``count`` more direct edges, each one path, on one pair."""
        self.read_block((s,), (o,))
        self.torn = True
        p = self._get(s, o)
        d, n = p.d + count, p.n + count
        if not (n >= d >= 0):
            raise InvariantViolation('I1 violated: indirect_edge_count < direct_edge_count')
        # The flag follows the direct edge: a pair that only keeps a path is not a derived grant.
        self._set(p, d, n, d > 0 and (p.v or (derived and count > 0)))
        self._done()

    def change_block(self, subjects: list[tuple[int, int]], objects: list[tuple[int, int]],
                     sign: int) -> None:
        """``paths(subject) * paths(object) * sign`` more paths on every pair of a block of
        ``(id, paths)``. No direct edge is touched. The caller has made ``room``."""
        self.read_block([s for s, _ in subjects], [o for o, _ in objects])
        self.torn = True
        for s, by in subjects:
            for o, to in objects:
                p = self._get(s, o)
                n = p.n + by * to * sign
                if n < p.d or n < 0:
                    raise InvariantViolation(
                        f'I1 violated: closure row node {s} -> node {o} would have {p.d} direct '
                        f'edges and {n} paths')
                self._set(p, p.d, n, p.v and p.d > 0)
        self._done()

    def clear_block(self, subjects: list[int], objects: list[int]) -> None:
        """No path and no edge any more between the nodes of a block."""
        self.read_block(subjects, objects)
        self.torn = True
        for s in subjects:
            for o in objects:
                p = self.by_s.get(s, {}).get(o)
                if p is not None and p.n > 0:
                    self._set(p, 0, 0, False)
        self._done()

''')
rep('''        self.names[i] = (n.predicate, n.type, n.name, n.wildcard)
''','''        self.names[i] = key = (n.predicate, n.type, n.name, n.wildcard)
        self.cache[key] = n
''')
cut('        query = select(Node).where(_node.c.store_id == self.store_id, *where)\n','    def load_nodes','''        with self.ours():
            found = list(self.session.execute(
                select(Node).where(_node.c.store_id == self.store_id, *where)
                .execution_options(populate_existing=True)).scalars())
        found = [n for n in found if n.id not in self.dead]
        for n in found:
            waits = self.node_now.get(core.persisted_id(n))
            if waits is not None:                        # what waits is newer than what is stored
                set_committed_value(n, 'reference_count', waits[0])
                set_committed_value(n, 'implicit', waits[1])
            self._keep(n)
        return found

''')
s=s.replace('_node_now','node_now')
rep('''            for node in found:
                cache[node.predicate, node.type, node.name, node.wildcard] = node
''','')
rep('''                _node.c.type == entity_type, _node.c.name == name, _node.c.wildcard == '')}
            if self.writes:
                self.entities[entity_type, name] = have
''','''                _node.c.type == entity_type, _node.c.name == name, _node.c.wildcard == '')}
            self.entities[entity_type, name] = have
''')
rep('''            if self.writes:
                self.instances[entity_type] = have
''','''            self.instances[entity_type] = have
''')
rep('''            self._keep(node)
            self.cache[k] = node
''','''            self._keep(node)
''')
rep('for k, node in zip(keys, made, strict=True):','for node in made:')
cut('        by_type: dict[str, list[str]] = {}','    def set_node','''        by_type: dict[str, list[str]] = {}
        for t, n in entities:
            by_type.setdefault(t, []).append(n)
        have: set[tuple[str, str]] = set()
        last: dict[str, int] = {}
        size, new = core.IDS_PER_STATEMENT // 4, []
        parts = [(t, names[i:i + size]) for t, names in by_type.items()
                 for i in range(0, len(names), size)]
        for i in range(0, len(parts), 3):                # the last ordinal and the names there are
            for t, name, most in self.session.connection().execute(union_all(*(
                    q for t, names in parts[i:i + 3] for q in (
                        select(_entity.c.type, _entity.c.name, _entity.c.ordinal).where(
                            _entity.c.store_id == self.store_id, _entity.c.type == t,
                            _entity.c.name.in_(names)),
                        select(literal(t, String), literal(None, String),
                               select(func.max(_entity.c.ordinal)).where(
                                   _entity.c.store_id == self.store_id, _entity.c.type == t)
                               .scalar_subquery()))))):
                if name is not None:
                    have.add((t, name))
                elif most is not None:
                    last[t] = most
        for t, names in by_type.items():
            for n in names:
                if (t, n) not in have:
                    last[t] = last.get(t, -1) + 1
                    new.append((self.store_id, t, n, last[t]))
        core.insert_rows(self.session, _entity, ('store_id', 'type', 'name', 'ordinal'), new)

''')
rep('''        self.dead[i] = node
        self.dead_keys.add(key)''','''        self.dead[i] = node
        self.killed.add(i)
        self.dead_keys.add(key)''')
rep('''        old = self.record(object_node_id)
        new = Record(''','''        old = self.record(object_node_id)
        if old.empty and old.stored:
            self.reborn.append(object_node_id)
            old.stored = False
        new = Record(''')
rep('''        if not ids.isdisjoint(self.dead):
            return True''','''        if not ids.isdisjoint(self.killed):
            return True''')
rep('''    def listen(self, start''','''    def deaf(self) -> None:
        """The cascade is over."""
        self.heard, self.heard_id = 0, None
        self.mark = None

    def listen(self, start''')
rep('''        rows += [self._flip(*f) for f in self.flips[self.heard:]]
''','''        new = self.flips[self.heard:]
        self.know(i for s, o, _ in new for i in (s, o))
        rows += [self._flip(*f) for f in new]
''')
rep('''        return bool(self.torn or self.changed''','''        return bool(self.torn or self.partial or self.changed''')
rep('''        if self.torn or not self.writes:
''','''        if self.torn:
''')
rep('''        self.torn = False
        self.recorder.clear()''','''        self.torn = False
        self.made.clear()                                # they have rows of their own now
        self.recorder.clear()''')
rep('''        dead = [o for o in objects if now[o].stored and now[o].empty]
''','''        dead = [*self.reborn, *(o for o in objects if now[o].stored and now[o].empty)]
''')
rep('''        # ``made`` nodes have rows of their own from now on
        self.made.difference_update(objects)
        for i in {s for r in now.values() for s in r.neg | r.upos}:
            self.made.discard(i)
        self.records_changed.clear()
''','''        self.records_changed.clear()
        self.reborn.clear()
''')
rep('''        def put(flips: list[tuple[int, int, bool]]) -> None:
''','''        self.know(i for s, o, _ in self.flips for i in (s, o))

        def put(flips: list[tuple[int, int, bool]]) -> None:
''')
rep('''        self.by_s.clear()
        self.by_o.clear()''','''        self.cache.clear()
        self.nodes.clear()
        self.names.clear()
        self.by_s.clear()
        self.by_o.clear()''')
rep('from sqlalchemy import event, func, insert, literal, select, tuple_, union_all','from sqlalchemy import String, event, func, literal, select, tuple_, union_all')
open(p,'w').write(s)

p='src/zanzibar/_interrupt.py'
s=open(p).read()
rep('''        _end(session, mark)
        raise
    except BaseException:
        mark.broken = True
        raise
    _end(session, mark)
    return result
''','''        if not mark.broken:                         # ``poison`` leaves it standing
            _end(session, mark)
        raise
    except BaseException:
        mark.broken = True
        raise
    _end(session, mark)
    return result


def poison(session: Session, name: str) -> None:
    """From now on ``session``'s commit is refused, until it is rolled back: rows of a write
    that was given up may be in its transaction."""
    mark = standing(session)
    if mark is None:
        mark = Mark(name, False, session)
        _put(session, mark)
    mark.broken = True
''')
open(p,'w').write(s)

p='src/zanzibar/graphindex/invariants.py'
s=open(p).read()
rep('''class _violations_tagged:''','''def note_node_writes(session: Session, store_id: str, nodes: Iterable[Node]) -> None:
    """Tell the store's guard, if there is one, which nodes a Core statement just updated, as a
    flush of ``Node`` objects does by itself: the entity of a concrete one is checked at the
    commit (I14). The count of a wildcard node moves with every bridge and is not a touch."""
    guard = session.info.get('paranoia_guards', {}).get(store_id)
    if guard is not None and guard.level != PARANOIA_OFF:
        types = guard._crossable_types()
        guard.i14_entities.update((n.type, n.name) for n in nodes
                                  if n.wildcard == '' and n.type in types)


class _violations_tagged:''')
open(p,'w').write(s)
