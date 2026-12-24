"""
Which writes the bitmap engine accepts, decided from its own tables.

``Admission`` accepts and refuses exactly what ``SetEngine.add_tuple`` / ``remove_tuple``
accept and refuse, with the same exception types and messages, and without holding the
store's tuples in memory. It is built once from the compiled schema; every question goes to
the ``BitmapView`` it is given. It writes nothing and remembers nothing about the tuples, so
a rollback, a savepoint or an interrupt leaves nothing here to repair.

The caller's part: the view must hold every stored tuple, and no other writer may change the
store between the answer and the write it is for (hold the store's write locks first). A store
with no view reads as an empty one here; ``BitmapView.apply_add`` / ``apply_remove`` refuse it.

The cycle question
------------------
A stored tuple is also some edges between nodes ``(type, name, predicate)``: the edges the
graph index would store, which are the tuple itself and what the rewrite rules make of it. A
write is refused when one of its edges ``u -> v`` would close a loop, that is when ``v``
already reaches ``u``. The rules never change a tuple's two entities, so which edges a tuple
gives depends only on its family (object type, relation, subject type, subject predicate, star
subject or not) and is worked out once per family, from placeholder names.

1. The families alone give a graph over shapes ``(type, predicate)``. When the shape of ``v``
   cannot reach the shape of ``u`` there, no loop is possible and nothing is read. Most
   grants end here.
2. Otherwise the stored rows are walked from BOTH ends, one set of nodes per round, only
   through shapes that lie between the two; the end with the smaller set moves. It stops when
   the two sets meet (a loop) or one end has nowhere left to go (none). So moving a large
   subtree reads about as much as its new ancestor chain, not the subtree.

Wildcards are steps between nodes of one shape. ``T:*#p`` is two nodes: ANY, where it is a
subject, and ALL, where it is an object. Every concrete ``T:x#p`` steps to ANY (when a
``[T:*#p]`` exists), ALL steps to every concrete ``T:x#p`` (when object wildcards are declared
for it). "Every" includes the ones no tuple mentions yet, so where both hold ALL reaches ANY in
an empty store too: the next ``T:x`` to be mentioned would close the loop.
"""
# Provenance: TK-332, docs/tk332-finish-plan-2026-12-23.md D4, P3 and P4 (stage E3); the twin is
# setengine/engine.py (_add_tuple_direct, _remove_tuple_direct, _validate, _would_cycle,
# _flow_reaches), the referee tests/test_bitmap_admission.py. The unmentioned ones: TK69, TK70.

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from zanzibar.schema import AdmissionRejected, Entity, RelationalTriple, RuleSet, norm_pred
from zanzibar.schema.errors import reject_ellipsis_predicate
from zanzibar.schema.syntax import _iter_directs, tuple_text
from zanzibar.schema.tuplestr import _TUPLE_LONG, require_parts
from .models import STAR
from .storage import BitmapView, Row

Shape = tuple[str, str]                         # (type, predicate)
Pairs = tuple[tuple[str, str], ...]             # (subject predicate, object relation) per edge

# Members of a node set besides ordinals (which are >= 0). A node set is ``{shape: members}``.
ANY = -1            # T:*#p as a subject
ALL = -2            # T:*#p as an object
EVERY = -3          # every concrete T:x#p, mentioned or not (never spelled out)
NEW_SUBJECT = -4    # the write's own entity, when no tuple ever mentioned it
NEW_OBJECT = -5
Nodes = dict[Shape, set[int]]
Node = tuple[Shape, int]


class _Family(NamedTuple):
    """The stored rows of one ``(object type, relation, subject type, subject predicate)``,
    and the edges one tuple gives, for a concrete subject and for the star subject."""
    obj_type: str
    relation: str
    subj_type: str
    subj_pred: str
    concrete: Pairs
    star: Pairs


def _concrete(member: int) -> bool:
    return member >= 0 or member in (NEW_SUBJECT, NEW_OBJECT)


class Admission:
    """The admission rules of one compiled schema. ``ast`` and ``ruleset`` must come from the
    same schema and object-wildcard shapes; the ruleset from ``compile_ruleset`` /
    ``parse_openfga_schema``, whose refusals decide which schemas are served at all."""

    def __init__(self, ast: Mapping, ruleset: RuleSet):
        if ruleset.schema_info is None:
            raise ValueError('Admission needs a RuleSet compiled from a schema')
        info = ruleset.schema_info
        self._ruleset = ruleset
        self._object_wildcards = info.object_wildcard_shapes
        self._bridged_in = info.bridged_in_shapes
        self._bridged_out = info.bridged_out_shapes
        self._pairs: dict[tuple[str, str, str, str, bool], Pairs] = {}
        for (obj_type, relation), expr in ast.items():
            for direct in _iter_directs(expr):
                for r in direct.restrictions:
                    key = (obj_type, relation, r.type, r.predicate, r.wildcard)
                    if key not in self._pairs:
                        self._pairs[key] = self._edges_of(
                            r.predicate, r.type, '*' if r.wildcard else 'x', relation,
                            obj_type, 'y')
        #: shape -> the families with an edge out of it (into it)
        self._out: dict[Shape, list[_Family]] = defaultdict(list)
        self._in: dict[Shape, list[_Family]] = defaultdict(list)
        step: dict[Shape, set[Shape]] = defaultdict(set)
        for ot, rel, st, sp in dict.fromkeys(key[:4] for key in self._pairs):
            fam = _Family(ot, rel, st, sp, self._pairs.get((ot, rel, st, sp, False), ()),
                          self._pairs.get((ot, rel, st, sp, True), ()))
            edges = {((st, frm), (ot, to)) for frm, to in fam.concrete + fam.star}
            for u, v in edges:
                step[u].add(v)
            for u in {u for u, _ in edges}:
                self._out[u].append(fam)
            for v in {v for _, v in edges}:
                self._in[v].append(fam)
        self._reach: dict[Shape, frozenset[Shape]] = {
            s: _closure(s, step) for s in set(self._out) | set(self._in)}

    def _edges_of(self, s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
                  o_name: str) -> Pairs:
        """The edges of one tuple. Raises ``AdmissionRejected`` when no declared type
        restriction admits it: ``RuleSet.apply`` is that check, for every backend."""
        raw = RelationalTriple(
            subject=Entity(s_type, s_name), relation=relation, object=Entity(o_type, o_name),
            subject_predicate=Ellipsis if s_pred == '...' else s_pred)
        out = set()
        for edge in self._ruleset.apply(raw):
            if (edge.subject, edge.object) != (raw.subject, raw.object):
                raise RuntimeError(f'a rewrite of {raw} names other entities ({edge}): the '
                                   f'cycle check cannot be answered per family')
            out.add((norm_pred(edge.subject_predicate), edge.relation))
        return tuple(sorted(out))

    # ------------------------------------------------------------------ #
    # The two questions
    # ------------------------------------------------------------------ #

    def admit_add(self, view: BitmapView, subject_predicate, subject_type: str,
                  subject_name: str, relation: str, object_type: str, object_name: str) -> bool:
        """May this tuple be added? True: write it. False: it is stored already, change
        nothing. Raises ``AdmissionRejected`` as ``SetEngine.add_tuple`` does."""
        raw = (subject_predicate, subject_type, subject_name, relation, object_type,
               object_name)
        require_parts('add_tuple', _TUPLE_LONG, raw)
        reject_ellipsis_predicate(subject_predicate, 'add_tuple', write=True)
        s_ord, o_ord = _ordinals(view, *raw)
        if _stored(view, *raw, s_ord, o_ord):
            return False
        self._validate(view, *raw, s_ord, o_ord)
        return True

    def admit_remove(self, view: BitmapView, subject_predicate, subject_type: str,
                     subject_name: str, relation: str, object_type: str,
                     object_name: str) -> None:
        """Return if this tuple may be removed: it is stored. Otherwise raise
        ``AdmissionRejected`` as ``SetEngine.remove_tuple`` does."""
        raw = (subject_predicate, subject_type, subject_name, relation, object_type,
               object_name)
        require_parts('remove_tuple', _TUPLE_LONG, raw)
        reject_ellipsis_predicate(subject_predicate, 'remove_tuple', write=True)
        if not _stored(view, *raw, *_ordinals(view, *raw)):
            subject = f'{subject_type}:{subject_name}' + (
                '' if subject_predicate == '...' else f'#{subject_predicate}')
            raise AdmissionRejected(
                f'non-existent tuple cannot be removed: {subject} {relation} '
                f'{object_type}:{object_name} is not stored')

    def admit_kind(self, subject_predicate: str, subject_type: str, subject_name: str,
                   relation: str, object_type: str, object_name: str) -> None:
        """Raise ``AdmissionRejected`` when the schema admits no tuple like this one, whatever else
        is stored: the first two refusals of an add. The answer is the same for every tuple with
        the same types, relation and predicate and with ``*`` in the same places."""
        self._kind_edges(subject_predicate, subject_type, subject_name, relation, object_type,
                         object_name)

    def _kind_edges(self, s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
                    o_name: str) -> Pairs:
        pairs = self._edges_of(s_pred, s_type, s_name, relation, o_type, o_name)
        if o_name == '*' and (o_type, relation) not in self._object_wildcards:
            raise AdmissionRejected(
                f"object wildcard {o_type}:* (relation {relation!r}) is not a declared "
                f"object-wildcard shape")
        return pairs

    def _validate(self, view: BitmapView, s_pred: str, s_type: str, s_name: str,
                  relation: str, o_type: str, o_name: str, s_ord: int | None,
                  o_ord: int | None) -> None:
        """The three refusals of an add, in the order ``SetEngine`` raises them: the type
        restrictions come first, because it expands the tuple before it validates it."""
        pairs = self._kind_edges(s_pred, s_type, s_name, relation, o_type, o_name)
        if self._would_cycle(view, pairs, s_pred, s_type, s_name, relation, o_type, o_name,
                             s_ord, o_ord):
            raise AdmissionRejected(
                f"tuple {tuple_text(s_pred, s_type, s_name, relation, o_type, o_name)} would "
                f"create a cycle in the userset membership topology: with it, "
                f"{o_type}:{o_name} would end up inside itself (a group in its own members, "
                f"or an object that is its own ancestor through a recursive 'from'). "
                f"Instead, leave this tuple out, or remove the tuple that closes the loop")

    # ------------------------------------------------------------------ #
    # The cycle question
    # ------------------------------------------------------------------ #

    def _would_cycle(self, view: BitmapView, pairs: Pairs, s_pred: str, s_type: str,
                     s_name: str, relation: str, o_type: str, o_name: str, s_ord: int | None,
                     o_ord: int | None) -> bool:
        # ``SetEngine`` first looks for an edge onto itself and for a star userset on an object
        # of its own shape. The walk finds both: the ends meet at once, or one step later.
        asked = [(frm, to) for frm, to in pairs
                 if (s_type, frm) in self._reach[(o_type, to)]]
        if not asked:
            return False
        s = ANY if s_name == '*' else NEW_SUBJECT if s_ord is None else s_ord
        o = ALL if o_name == '*' else NEW_OBJECT if o_ord is None else o_ord
        if o == NEW_OBJECT and (s_type, s_name) == (o_type, o_name):
            o = s                                   # one new entity on both sides
        walk = _Walk(self, view, [((s_type, frm), (o_type, to)) for frm, to in pairs], s, o)
        return any(walk.reaches(((o_type, to), o), ((s_type, frm), s)) for frm, to in asked)


class _Walk:
    """The walks for one write: its own edges (``tentative``, all from member ``s`` to member
    ``o``) count as stored, and a row read for one walk serves the next."""

    def __init__(self, rules: Admission, view: BitmapView,
                 tentative: list[tuple[Shape, Shape]], s: int, o: int):
        self.rules = rules
        self.view = view
        self.tentative = tentative
        self.s = s
        self.o = o
        self._rows: dict[tuple[bool, _Family], dict[int, Row | None]] = {}
        self._whole: set[tuple[bool, _Family]] = set()

    def reaches(self, src: Node, dst: Node) -> bool:
        """Is there a path from ``src`` to ``dst``? The step lists are in the module docstring."""
        reach = self.rules._reach
        keep = {x for x in reach[src[0]] if dst[0] in reach[x]}
        ends: list[tuple[Nodes, Nodes]] = [
            ({src[0]: {src[1]}}, {src[0]: {src[1]}}), ({dst[0]: {dst[1]}}, {dst[0]: {dst[1]}})]
        if _meet(ends[0][0], ends[1][0]):
            return True
        while True:
            side = 0 if _size(ends[0][1]) <= _size(ends[1][1]) else 1
            seen, front = ends[side]
            fresh: Nodes = {}
            for shape, members in self._next(front, keep, forward=side == 0).items():
                new = members - seen.get(shape, set())
                if new:
                    fresh[shape] = new
                    seen.setdefault(shape, set()).update(new)
            if not fresh:
                return False                    # this end is used up, and never met the other
            if _meet(fresh, ends[1 - side][0]):
                return True
            ends[side] = (seen, fresh)

    def _next(self, front: Nodes, keep: set[Shape], *, forward: bool) -> Nodes:
        """Every node one step ahead of ``front`` (or one step behind it)."""
        out: Nodes = defaultdict(set)
        for shape, members in front.items():
            concretes = {m for m in members if _concrete(m)}
            every = EVERY in members
            for u, v in self.tentative:
                here, there = ((u, self.s), (v, self.o)) if forward else ((v, self.o), (u, self.s))
                if here[0] == shape and there[0] in keep and (
                        here[1] in members or every and _concrete(here[1])):
                    out[there[0]].add(there[1])
            if concretes or every:              # a concrete's own wildcard step
                if forward and shape in self.rules._bridged_in:
                    out[shape].add(ANY)
                elif not forward and shape in self.rules._bridged_out:
                    out[shape].add(ALL)
            if forward and ALL in members or not forward and ANY in members:
                if shape in (self.rules._bridged_out if forward else self.rules._bridged_in):
                    out[shape].add(EVERY)
            if forward:
                self._ahead(shape, concretes, every, ANY in members, keep, out)
            else:
                self._behind(shape, concretes, every, ALL in members, keep, out)
        return out

    def _ahead(self, shape: Shape, concretes: set[int], every: bool, star: bool,
               keep: set[Shape], out: Nodes) -> None:
        """The stored edges out of nodes of one shape."""
        for fam in self.rules._out[shape]:
            to_c = [(fam.obj_type, to) for frm, to in fam.concrete
                    if frm == shape[1] and (fam.obj_type, to) in keep]
            to_s = [(fam.obj_type, to) for frm, to in fam.star
                    if frm == shape[1] and (fam.obj_type, to) in keep]
            wanted = ({m for m in concretes if m >= 0} if to_c else set()) | (
                {STAR} if star and to_s else set())
            for key, row in self._read(True, fam, wanted, whole=every and bool(to_c)):
                targets = to_s if key == STAR else to_c
                if key == STAR and not star:
                    continue
                for target in targets:
                    out[target].update(row.bitmap)
                    if row.star:
                        out[target].add(ALL)

    def _behind(self, shape: Shape, concretes: set[int], every: bool, star: bool,
                keep: set[Shape], out: Nodes) -> None:
        """The stored edges into nodes of one shape."""
        for fam in self.rules._in[shape]:
            from_c = [(fam.subj_type, frm) for frm, to in fam.concrete
                      if to == shape[1] and (fam.subj_type, frm) in keep]
            from_s = [(fam.subj_type, frm) for frm, to in fam.star
                      if to == shape[1] and (fam.subj_type, frm) in keep]
            if not from_c and not from_s:
                continue
            wanted = {m for m in concretes if m >= 0} | ({STAR} if star else set())
            for key, row in self._read(False, fam, wanted, whole=every):
                if key == STAR and not star:
                    continue
                for source in from_c:
                    out[source].update(row.bitmap)
                if row.star:
                    for source in from_s:
                        out[source].add(ANY)

    def _read(self, forward: bool, fam: _Family, ordinals: set[int], *, whole: bool
              ) -> Iterable[tuple[int, Row]]:
        """The stored rows of a family by its near end: those of ``ordinals``, or all."""
        slot = (forward, fam)
        known = self._rows.setdefault(slot, {})
        if slot not in self._whole:
            missing = None if whole else ordinals - known.keys()
            if missing is None or missing:
                if forward:
                    got = self.view.subj_rows(fam.obj_type, fam.relation, fam.subj_type,
                                              fam.subj_pred, missing)
                else:
                    got = self.view.obj_rows(fam.obj_type, fam.relation, fam.subj_type,
                                             fam.subj_pred, missing)
                known.update(dict.fromkeys(missing or ()))
                known.update(got)
                if whole:
                    self._whole.add(slot)
        keys = list(known) if whole else ordinals
        return [(k, row) for k in keys if (row := known.get(k)) is not None]


def _closure(start: Shape, step: Mapping[Shape, set[Shape]]) -> frozenset[Shape]:
    seen: set[Shape] = set()
    stack = [start]
    while stack:
        shape = stack.pop()
        if shape not in seen:
            seen.add(shape)
            stack.extend(step.get(shape, ()))
    return frozenset(seen)


def _size(front: Nodes) -> float:
    """How much a round from this set reads: ``EVERY`` is a whole family, so it goes last."""
    return sum(float('inf') if EVERY in members else len(members)
               for members in front.values())


def _meet(some: Nodes, others: Nodes) -> bool:
    """Do two node sets share a node? ``EVERY`` holds each concrete node of its shape."""
    for shape, a in some.items():
        b = others.get(shape)
        if b and (not a.isdisjoint(b) or EVERY in a and any(map(_concrete, b))
                  or EVERY in b and any(map(_concrete, a))):
            return True
    return False


def _ordinals(view: BitmapView, s_pred: str, s_type: str, s_name: str, relation: str,
              o_type: str, o_name: str) -> tuple[int | None, int | None]:
    """The ordinals of the tuple's subject and object: ``STAR`` for ``'*'``, None if no tuple
    ever mentioned the name."""
    names: dict[str, set[str]] = defaultdict(set)
    for t, n in ((s_type, s_name), (o_type, o_name)):
        if n != '*':
            names[t].add(n)
    got = {t: view.ordinals(t, ns) for t, ns in names.items()}
    return (STAR if s_name == '*' else got[s_type].get(s_name),
            STAR if o_name == '*' else got[o_type].get(o_name))


def _stored(view: BitmapView, s_pred: str, s_type: str, s_name: str, relation: str,
            o_type: str, o_name: str, s_ord: int | None, o_ord: int | None) -> bool:
    if s_ord is None or o_ord is None:
        return False
    row = view.subj_row(o_type, relation, s_type, s_pred, s_ord)
    return row.star if o_ord == STAR else o_ord in row.bitmap
