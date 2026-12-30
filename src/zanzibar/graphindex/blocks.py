"""The keys of one stratum of a cascade, evaluated as blocks.

A cascade round leaves many derived keys ``(object_type, relation, object)``, and most of them
carry the same change: the same people, on other objects. Here one (relation, people) is
evaluated once, along its longer side: for each person the set of objects that admit them, or
for each object the set of people it admits, by union, intersection and difference over the
compiled plan. Keys that must be decided for everyone are taken object by object, over the same
rows.

The answers and the rows are those of ``DeltaProcessor.reconcile_subjects`` and ``reconcile``,
which stay the judge: the settle pass, the ``fixpoint`` paranoia tier and ``audit_fixpoint``
(recursive keys too) use them, never these blocks. So do the data cycles of a recursive
component, and ``backfill`` for every relation that is not recursive. Two things can differ: the
order of the outbox rows within a stratum, and at the bound on path counts, which writes are
refused.

For each piece of a stratum that fits the overlay's bound: state what will be read, read it all
together, close the overlay (``Overlay.closed``: a read of something new raises
``UndeclaredRead``), evaluate, then write: the missing object nodes together, every record, then
every edge, then the nodes nobody needs. The keys given do not read each other's answers, so any
cut is right.
"""
# Provenance: docs/tk349-blocks-in-src-2026-12-26.md; section 13 of
# docs/tk349-fastest-glue-plan-2026-12-25.md.

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING

from zanzibar.schema.boolean import (PClosureLeaf, PDerivedComputed, PDerivedUserset,
                                     PExclusion, PIntersection, PUnion)

from .core import persisted_id
from .models import Node
from .overlay import Overlay

if TYPE_CHECKING:   # processor imports this module
    from .processor import DeltaProcessor, Key, Scope, SubjectKey, _Operands

#: At most this many keys in one piece, whatever the overlay's bound.
KEYS_IN_A_PIECE = 2000

#: None: the longer side of each block is chosen. ``'across'`` (a person at a time) or
#: ``'down'`` (an object at a time) forces one, so that tests run both on every world.
SIDE: str | None = None

_EMPTY: frozenset = frozenset()


def evaluate(proc: DeltaProcessor, m: Overlay, scopes: Mapping[Key, Scope]) -> set[Key]:
    """Bring the keys of ``scopes`` up to date, each for its scope (None: everyone). The keys
    do not read one another. Returns those whose stored answer changed: the ones whose readers
    in a recursive component must be evaluated again."""
    changed: set[Key] = set()
    keys = sorted(scopes)
    top = max(1, min(KEYS_IN_A_PIECE, m.bound))     # halved for good when a piece does not fit
    at = 0
    while at < len(keys):
        m.breathe()
        size = min(top, len(keys) - at)
        while True:
            piece = _read(proc, m, {k: scopes[k] for k in keys[at:at + size]}, whole=size == 1)
            if piece is not None:
                break
            size = top = max(1, size // 2)
        with m.closed():
            changes = proc._decide_piece(piece)
        changed |= _write(proc, m, changes)
        at += size
    return changed


# --------------------------------------------------------------------------- #
# Set algebra over a plan
# --------------------------------------------------------------------------- #

def _leaf_key(node) -> tuple:
    """The name of a leaf's operands in ``DeltaProcessor._operands_of``."""
    if isinstance(node, PClosureLeaf):
        return 'closure', node.predicate
    if isinstance(node, PDerivedComputed):
        return 'derived-computed', node.relation
    if isinstance(node, PDerivedUserset):
        return 'derived-userset', node.predicate, node.subject_type, node.subject_predicate
    return 'derived-ttu', node.target_rel, node.tupleset_rel, node.parent_types


def _set_fn(node) -> Callable:
    """``node`` of a plan tree as ``leaf -> set``, ``leaf(leaf_key)`` giving the set of one
    leaf. The operators of ``schema/boolean.py::_compile_check_fn``, over sets. No set that
    ``leaf`` returns is changed."""
    if isinstance(node, PUnion):
        fns = [_set_fn(c) for c in node.children]

        def union(leaf):
            out = fns[0](leaf)
            for f in fns[1:]:
                out = out | f(leaf)
            return out
        return union
    if isinstance(node, PIntersection):
        fns = [_set_fn(c) for c in node.children]

        def both(leaf):
            out = fns[0](leaf)
            for f in fns[1:]:
                out = out & f(leaf)
            return out
        return both
    if isinstance(node, PExclusion):
        base, subtract = _set_fn(node.base), _set_fn(node.subtract)

        def but_not(leaf):
            out = base(leaf)
            return out - subtract(leaf) if out else out
        return but_not
    key = _leaf_key(node)
    return lambda leaf: leaf(key)


# --------------------------------------------------------------------------- #
# What is read
# --------------------------------------------------------------------------- #

class _Object:
    """One derived key: its operands (``leaves``, from ``_operands_of``), and after ``_resolve``
    the node ids of the operands that exist, leaf by leaf, and of the key itself."""
    __slots__ = ('key', 'leaves', 'ids', 'plain', 'derived', 'own')

    def __init__(self, key: Key, leaves: dict[tuple, _Operands]):
        self.key, self.leaves = key, leaves
        self.ids: dict[tuple, list[int]] = {}
        self.plain: set[int] = set()         # operand ids of ordinary relations (leaf families)
        self.derived: set[int] = set()       # operand ids of derived relations: they have residues
        self.own: int | None = None


class _Group:
    """The objects of one relation that carry the same scope. ``names`` None: everyone, and then
    there is one object."""

    def __init__(self, proc: DeltaProcessor, type_rel: tuple[str, str],
                 names: frozenset[SubjectKey] | None, objects: list[_Object]):
        self.plan = proc.compiled.plans[type_rel]
        self.names, self.objects = names, objects
        self.people: dict[int, tuple[str, str]] = {}      # id -> shape, of the bare subjects
        self.nodes: dict[int, Node] = {}                  # ... and their nodes
        # Subjects without a node have no row and are in no record: the stars answer for them,
        # the same for all of one shape. One negative stand-in id a shape holds them.
        self.gone: dict[int, list[SubjectKey]] = {}
        self.usersets: list[tuple[SubjectKey, Node | None]] = []
        self.stars: dict[tuple[str, str], int] = {}       # shape -> its star node


def _wanted(o: _Object) -> set[SubjectKey]:
    """The usersets that ``o``'s stored grants and parents name; they may have no node."""
    return {(rel, t, name) for leaf, ops in o.leaves.items()
            if leaf[0] in ('derived-userset', 'derived-ttu') for t, rel, name in ops.keys}


def _read(proc: DeltaProcessor, m: Overlay, scopes: Mapping[Key, Scope], *,
          whole: bool) -> _Piece | None:
    """Read together everything that deciding these keys reads, and most of what writing the
    answers does. None, and not complete, when these are more closure pairs than the bound and
    ``whole`` is not set."""
    tainted, shapes = proc.compiled.tainted, proc.subject_shapes
    m.alike.clear()         # this piece's ids only, or each question asks about all so far (TK-403)
    proc._read_structure(m, scopes)
    objects = {k: _Object(k, proc._operands_of(k)) for k in scopes}
    named: dict[tuple, list[_Object]] = {}
    everyone: list[_Object] = []
    for k, names in scopes.items():
        if names is None:
            everyone.append(objects[k])
        else:
            named.setdefault((k[0], k[1], frozenset(names)), []).append(objects[k])

    # -- the nodes: operands, the keys themselves, the stars, the named subjects --
    def node_key(k: Key) -> tuple[str, str, str, str]:
        return k[1], k[0], k[2], ''

    every_name = {s for _t, _r, names in named for s in names}
    if everyone:
        every_name = every_name.union(*(_wanted(o) for o in everyone))
    star_keys = {(t, p): (p, t, '*', 'any') for t, p in shapes}
    found = m.find([
        *dict.fromkeys(node_key(k) for o in objects.values()
                       for k in (o.key, *(k for ops in o.leaves.values() for k in ops.keys))),
        *star_keys.values(), *((*s, '') for s in every_name)])
    recorded_ids: list[int] = []
    for o in objects.values():
        for leaf, ops in o.leaves.items():
            of_leaf = o.ids[leaf] = []
            for k in ops.keys:
                n = found.get(node_key(k))
                if n is not None:
                    i = persisted_id(n)
                    of_leaf.append(i)
                    (o.derived if (k[0], k[1]) in tainted else o.plain).add(i)
        n = found.get(node_key(o.key))
        if n is not None:
            o.own = persisted_id(n)
            recorded_ids.append(o.own)
        recorded_ids += o.derived
    m.read_records(recorded_ids)

    # -- THE DEAD-NODE BARRIER (``DeltaProcessor._reconcile_subjects``) --
    groups: list[_Group] = []
    for (t, rel, names), some in named.items():
        if any((*s, '') not in found for s in names):
            m.alike |= {o.own for o in some if o.own is not None}     # asked about together
            dead = []
            for o in some:
                if (o.own is not None and (m.record(o.own).neg or m.record(o.own).upos)
                        and proc._residue_records_dead_id(*o.key)):
                    dead.append(o)
            everyone += dead
            some = [o for o in some if o not in dead]
        if some:
            groups.append(_Group(proc, (t, rel), names, some))
    if everyone:
        m.find((*s, '') for o in everyone for s in _wanted(o))      # those moved by the barrier

    # -- the closure pairs --
    def operands(o: _Object) -> set[int]:
        out = o.plain | o.derived
        if o.own is not None:
            out.add(o.own)
        return out

    for g in groups:
        for s in sorted(g.names or ()):
            n = found.get((*s, ''))
            shape = s[1], s[0]
            if shape in star_keys and star_keys[shape] in found:
                g.stars[shape] = persisted_id(found[star_keys[shape]])
            if s[0] != '...':
                g.usersets.append((s, n))
            elif n is None:
                i = next((j for j, who in g.people.items() if j < 0 and who == shape),
                         -1 - len(g.gone))
                g.gone.setdefault(i, []).append(s)
                g.people[i] = shape
            else:
                g.people[persisted_id(n)] = shape
                g.nodes[persisted_id(n)] = n
    reads = []
    for g in groups:
        subjects = {i for i in g.people if i > 0} | set(g.stars.values())
        subjects |= {persisted_id(n) for _s, n in g.usersets if n is not None}
        objs: set[int] = set().union(*(operands(o) for o in g.objects))
        reads.append((subjects, objs))
    asked = sum(len(s) * len(o) for s, o in reads)
    if asked > m.bound and not whole:
        return None
    whole_side: set[int] = set().union(*(operands(o) for o in everyone))
    if not m.read_into(whole_side, None if whole else m.bound):
        return None
    all_s: set[int] = set().union(*(s for s, _ in reads))
    all_o: set[int] = set().union(*(o for _, o in reads))
    if len(all_s) * len(all_o) <= m.bound:
        m.read_block(all_s, all_o)
    else:
        for subjects, objs in reads:
            m.read_block(subjects, objs)

    # -- for everyone: who can need a record --
    for o in everyone:
        g = _Group(proc, (o.key[0], o.key[1]), None, [o])
        ids: set[int] = set()
        if o.own is not None:
            rec = m.record(o.own)
            ids |= {p.s for p in m.direct(o.own)}
            ids |= rec.neg | rec.upos
        for i in o.plain | o.derived:
            ids |= {p.s for p in m.into(i)}
        for i in o.derived:
            rec = m.record(i)
            ids |= rec.neg | rec.upos
        for shape, key in star_keys.items():
            if key in found:
                g.stars[shape] = persisted_id(found[key])
        loaded = m.load_nodes(sorted(ids - set(g.stars.values())))
        by_name = {(n.predicate, n.type, n.name): n for n in loaded.values() if n.wildcard == ''}
        for s in sorted(_wanted(o) | by_name.keys()):
            n = by_name.get(s) or m.find(((*s, ''),)).get((*s, ''))
            if s[0] != '...':
                g.usersets.append((s, n))
            elif n is not None:
                g.people[persisted_id(n)] = s[1], s[0]
                g.nodes[persisted_id(n)] = n
        groups.append(g)

    # -- for the writes: what the objects lead to, and the pairs there --
    public = {o.own for o in objects.values() if o.own is not None}
    changing = {i for g in groups for i in g.people if i > 0}
    m.alike |= public | changing
    if m.read_out(public, m.bound) and changing:
        targets = public | {p.o for i in public for p in m.out(i)}
        if len(changing) * len(targets) <= m.bound:
            m.read_block(changing, targets)
            m.read_into(changing, m.bound)
    return _Piece(proc, m, groups)


# --------------------------------------------------------------------------- #
# What is decided
# --------------------------------------------------------------------------- #

class _Change:
    """What one key's records and edges become."""
    __slots__ = ('key', 'whole', 'stars', 'neg', 'upos', 'recording', 'userset_ids', 'add',
                 'remove', 'add_gone', 'nodes')

    def __init__(self, m: Overlay, o: _Object, g: _Group):
        self.key, self.whole, self.nodes = o.key, g.names is None, g.nodes
        rec = None if o.own is None else m.record(o.own)
        self.stars = _EMPTY if rec is None else rec.stars
        self.neg: set[int] = set() if rec is None or self.whole else set(rec.neg)
        self.upos: set[int] = set() if rec is None or self.whole else set(rec.upos)
        self.recording: list[tuple[SubjectKey, Node | None, bool]] = []    # (userset, node, neg?)
        self.userset_ids: set[int] = set()
        self.add: list[int] = []
        self.remove: list[int] = []
        self.add_gone: list[SubjectKey] = []


class _Context:
    """``check_fn`` / ``stars_fn`` of a plan for one subject on one object of a piece, over the
    rows the piece has read: the reads of ``DeltaProcessor``'s ``_SetContext``."""

    def __init__(self, m: Overlay, o: _Object, g: _Group, s: SubjectKey | None = None,
                 node: Node | None = None):
        self.m, self.o, self.g = m, o, g
        self.id = None if node is None else persisted_id(node)

    def _member(self, leaf: tuple, s: SubjectKey) -> bool:
        m, shape = self.m, (s[1], s[0])
        star = self.g.stars.get(shape)
        for i in self.o.ids[leaf]:
            if i in self.o.derived:
                rec = m.record(i)
                if self.id is not None and self.id in rec.upos:
                    return True
                if shape in rec.stars and self.id not in rec.neg:
                    return True
                continue
            for who in (self.id, star):
                if who is not None and m.to_among(who, (i,)):
                    return True
        return False

    def _stars(self, leaf: tuple) -> frozenset:
        m = self.m
        out: set[tuple[str, str]] = set()
        for i in self.o.ids[leaf]:
            if i in self.o.derived:
                out |= m.record(i).stars
            else:
                out |= {shape for shape, star in self.g.stars.items() if m.to_among(star, (i,))}
        return frozenset(out)

    def leaf_check(self, leaf_pred, s):
        return self._member(('closure', leaf_pred), s)

    def leaf_stars(self, leaf_pred):
        return self._stars(('closure', leaf_pred))

    def derived_check(self, rel, s):
        return self._member(('derived-computed', rel), s)

    def derived_stars(self, rel):
        return self._stars(('derived-computed', rel))

    def userset_check(self, leaf, t, p, s):
        key = ('derived-userset', leaf, t, p)
        return (s[0] == p and (s[1], s[2]) in self.o.leaves[key].names) or self._member(key, s)

    def userset_stars(self, leaf, t, p):
        return self._stars(('derived-userset', leaf, t, p))

    def ttu_check(self, target, ts, parent_types, s):
        key = ('derived-ttu', target, ts, parent_types)
        ops = self.o.leaves[key]
        return (s[0] == target and (s[1] in ops.star_types or (s[1], s[2]) in ops.names)
                ) or self._member(key, s)

    def ttu_stars(self, target, ts, parent_types):
        key = ('derived-ttu', target, ts, parent_types)
        return self._stars(key) | {(t, target) for t in self.o.leaves[key].star_types}


class _Piece:
    def __init__(self, proc: DeltaProcessor, m: Overlay, groups: list[_Group]):
        self.proc, self.m, self.groups = proc, m, groups

    def decide(self) -> list[_Change]:
        """Every change of the piece. Writes nothing."""
        out: list[_Change] = []
        for g in self.groups:
            out += self._decide(g)
        return sorted(out, key=lambda c: c.key)

    def _decide(self, g: _Group) -> list[_Change]:
        m = self.m
        changes: dict[Key, _Change] = {}

        def change(o: _Object) -> _Change:
            c = changes.get(o.key)
            if c is None:
                c = changes[o.key] = _Change(m, o, g)
            return c

        subjects = {i for i in g.people if i > 0} | set(g.stars.values())
        subjects |= {persisted_id(n) for _s, n in g.usersets if n is not None}
        for o in g.objects:
            m.require(subjects, o.plain | o.derived | ({o.own} if o.own is not None else set()))
        if g.names is None:
            for o in g.objects:
                change(o).stars = self.proc.compiled.plans[o.key[:2]].stars_fn(_Context(m, o, g))
        if g.people:
            across = g.names is not None and (len(g.people) <= len(g.objects) if SIDE is None
                                              else SIDE == 'across')
            (self._across if across else self._down)(g, change)
        check = g.plan.check_fn
        for o in g.objects:
            for s, node in g.usersets:
                should = check(_Context(m, o, g, s, node), s)
                rec = None if o.own is None else m.record(o.own)
                stars = (changes[o.key].stars if g.names is None
                         else _EMPTY if rec is None else rec.stars)
                covered = (s[1], s[0]) in stars
                i = None if node is None else persisted_id(node)
                in_neg = rec is not None and i in rec.neg
                in_upos = rec is not None and i in rec.upos
                neg, upos = covered and not should, should and not covered
                if g.names is not None and not (neg or upos or in_neg or in_upos):
                    continue
                c = change(o)
                if i is not None:
                    c.userset_ids.add(i)
                    c.neg.discard(i)
                    c.upos.discard(i)
                if neg or upos:
                    c.recording.append((s, node, neg))
        return list(changes.values())

    def _across(self, g: _Group, change) -> None:
        """A person at a time: the set of objects of ``g`` that admit them."""
        m, objects = self.m, g.objects
        fn = _set_fn(g.plan.tree)
        by_name = {o.key: o for o in objects}
        leaves = {_leaf_key(n) for n in g.plan.leaf_nodes}
        at: dict[tuple, dict[int, list[Key]]] = {leaf: {} for leaf in leaves}
        derived: set[int] = set()
        for o in objects:
            derived |= o.derived
            for leaf in leaves:
                for i in o.ids[leaf]:
                    at[leaf].setdefault(i, []).append(o.key)
        own = {o.own: o.key for o in objects if o.own is not None}
        stars_of: dict[Key, frozenset] = {}
        negated: dict[int, set[Key]] = {}
        for o in objects:
            if o.own is not None:
                rec = m.record(o.own)
                stars_of[o.key] = rec.stars
                for i in rec.neg:
                    negated.setdefault(i, set()).add(o.key)
        covering: dict[tuple[str, str], set[Key]] = {}
        starred: dict[tuple, tuple[set[Key], list]] = {}

        def star_part(leaf: tuple, shape) -> tuple[set[Key], list]:
            """What the stars give at one leaf: objects without exceptions, and with."""
            got = starred.get((leaf, shape))
            if got is None:
                free: set[Key] = set()
                but: list[tuple[frozenset, list[Key]]] = []
                star = g.stars.get(shape)
                for i, keys in at[leaf].items():
                    if i in derived:
                        rec = m.record(i)
                        if shape in rec.stars:
                            if rec.neg:
                                but.append((rec.neg, keys))
                            else:
                                free.update(keys)
                    elif star is not None and m.to_among(star, (i,)):
                        free.update(keys)
                got = starred[leaf, shape] = free, but
            return got

        for person, shape in g.people.items():
            cache: dict[tuple, set[Key]] = {}

            def leaf_set(leaf, person=person, shape=shape, cache=cache):
                out = cache.get(leaf)
                if out is None:
                    out = cache[leaf] = set()
                    index = at[leaf]
                    for i in m.to_among(person, index):
                        out.update(index[i])
                    free, but = star_part(leaf, shape)
                    out |= free
                    for neg, keys in but:
                        if person not in neg:
                            out.update(keys)
                return out

            should = fn(leaf_set)
            cov = covering.get(shape)
            if cov is None:
                cov = covering[shape] = {k for k, stars in stars_of.items() if shape in stars}
            held = {own[i] for i in m.to_among(person, own, direct=True)}
            want = should - cov
            for k in want - held:
                c = change(by_name[k])
                if person > 0:
                    c.add.append(person)
                else:
                    c.add_gone += g.gone[person]
            for k in held - want:
                change(by_name[k]).remove.append(person)
            if person > 0:
                wanted_neg, is_neg = cov - should, negated.get(person, _EMPTY)
                for k in wanted_neg - is_neg:
                    change(by_name[k]).neg.add(person)
                for k in is_neg - wanted_neg:
                    change(by_name[k]).neg.discard(person)

    def _down(self, g: _Group, change) -> None:
        """An object at a time: the set of the people of ``g`` it admits."""
        m = self.m
        fn = _set_fn(g.plan.tree)
        of_shape: dict[tuple[str, str], set[int]] = {}
        for i, shape in g.people.items():
            of_shape.setdefault(shape, set()).add(i)
        every = set(g.people)
        members: dict[int, set[int]] = {}
        for o in g.objects:
            def leaf_set(leaf, o=o):
                out: set[int] = set()
                ids = o.ids[leaf]
                for i in ids:
                    got = members.get(i)
                    if got is None:
                        got = members[i] = m.from_among(i, every)
                    out |= got
                for shape, who in of_shape.items():
                    if who <= out:
                        continue
                    star = g.stars.get(shape)
                    for i in ids:
                        if i in o.derived:
                            rec = m.record(i)
                            if shape in rec.stars:
                                out |= who - rec.neg
                        elif star is not None and m.to_among(star, (i,)):
                            out |= who
                return out

            should = fn(leaf_set)
            rec = None if o.own is None else m.record(o.own)
            if g.names is None:
                stars, was_neg = change(o).stars, _EMPTY
            elif rec is None:
                stars, was_neg = _EMPTY, _EMPTY
            else:
                stars, was_neg = rec.stars, rec.neg & every
            cov = set().union(*(of_shape[s] for s in stars if s in of_shape))
            held = _EMPTY if o.own is None else m.from_among(o.own, every, direct=True)
            want = should - cov
            wanted_neg = {i for i in cov - should if i > 0}
            if want != held or wanted_neg != was_neg:
                c = change(o)
                for i in want - held:
                    if i > 0:
                        c.add.append(i)
                    else:
                        c.add_gone += g.gone[i]
                c.remove += held - want
                c.neg -= was_neg
                c.neg |= wanted_neg


# --------------------------------------------------------------------------- #
# What is written
# --------------------------------------------------------------------------- #

def _create_objects(m: Overlay, changes: list[_Change]) -> None:
    """Create together the missing object nodes of the keys that are about to get an edge or a
    record, which ``idx.node`` would create one at a time (TK-403). Exactly those: a node made
    here holds an edge or a residue when ``_write`` returns, and one cut off before that is in a
    transaction that refuses to commit."""
    keys = [(rel, t, name, '') for c in changes
            if c.add or c.add_gone or c.recording or c.stars or c.neg or c.upos
            for t, rel, name in (c.key,) if name != '*']       # ``idx.node`` refuses that one
    have = m.find(keys)
    if new := [k for k in keys if k not in have]:
        m.create(new, False)


def _write(proc: DeltaProcessor, m: Overlay, changes: list[_Change]) -> set[Key]:
    """Every record, then every new edge, then every edge that goes, then the nodes nobody needs
    any more. The canonical form of ``DeltaProcessor._record_answers``, step by step.

    ⚠ No node is collected before every record of the piece is stored: a userset that one key
    drops and another records must live. All additions go before all removals: for a round a key
    can gain a person who holds no stored tuple any more, and a removal first takes their node.
    So a move at the path-count bound can be refused that one object at a time accepts.
    Collection comes last as a precaution (``tests/test_tk349_blocks.py`` has both worlds)."""
    idx, widx = proc.idx, proc.widx
    dropped: list[tuple[_Change, set[int]]] = []
    public: list[Key] = []
    moved: set[Key] = set()
    _create_objects(m, changes)
    for c in changes:
        t, rel, name = c.key
        for s, node, excluded in c.recording:
            if node is None:        # a userset that must be recorded and had no node (2a)
                node = idx.node(*s, create_if_missing=True, implicit=False)
                widx._ensure_bridges(node)
            i = persisted_id(node)
            c.userset_ids.add(i)
            (c.neg if excluded else c.upos).add(i)
            if node.implicit:       # (2d) a recorded userset is explicit
                idx.node(*s, create_if_missing=False, implicit=False)
        obj = m.find(((rel, t, name, ''),)).get((rel, t, name, ''))
        old = None if obj is None else m.record(persisted_id(obj))
        before = ((_EMPTY, _EMPTY, _EMPTY) if old is None
                  else (old.stars, old.neg, old.upos))
        changed = (c.stars, c.neg, c.upos) != before
        if changed:
            proc._store_residue(t, rel, name, c.stars, c.neg, c.upos)
            gone = (before[1] | before[2]) - (c.neg | c.upos)
            dropped.append((c, set(gone if c.whole else gone & c.userset_ids)))
        # A key that GAINS an edge has a node that stays and stays explicit (it has an incoming
        # direct edge on a derived relation): collecting and demoting it would find nothing.
        if not c.add and (changed or c.remove or c.add_gone):
            public.append(c.key)
        if changed or c.add or c.remove or c.add_gone:
            moved.add(c.key)

    for add in (True, False):
        for c in changes:
            t, rel, name = c.key
            for s in sorted(c.add_gone) if add else ():
                proc._write_derived(s, t, rel, name, add=True)
            ids = c.add if add else c.remove
            if ids:
                people = sorted((c.nodes[i] for i in ids),
                                key=lambda n: (n.predicate, n.type, n.name))
                proc._write_derived_people(people, c.key, add)

    for _c, gone_ids in dropped:
        for i in sorted(gone_ids):
            proc._gc_subject_node(i)
    for key in public:
        proc._gc_public_node(*key)
    return moved
