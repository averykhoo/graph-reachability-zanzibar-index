"""The closure of a whole tuple store, worked out one object at a time.

``ClosureBuilder`` reads the stored tuples and says, for every node of the graph index, who
reaches it: every pair with its direct count and its path count, the residue of every boolean
relation, and which nodes there are. It runs no SQL and knows no table; ``bulk_build.py`` feeds
it and writes what it says.

* **Numbers for names.** Tuples become integers. ``RuleSet.apply`` looks at types, relations and
  whether a name is ``*``, never at the name, so it is asked once per such combination (a
  *route*), not once per tuple.
* **Order.** An object is built after every object its tuples mention, last ready first, so that a
  project's issues follow the project. A node number is the start of its (type, relation) range
  plus the object's place in that order.
* **One set per object node.** Who reaches a node is the union of the sets of its direct
  subjects. A union that adds nothing hands the old set on, so objects with the same audience
  share one set in memory.
* **Exact path counts.** The count of a subject is kept in binary over several sets (*planes*):
  plane ``i`` holds the subjects whose count has bit ``i``. Adding two of them is a ripple carry.
  Where every count is 1 there is one plane.
* **Booleans on whole sets.** ``or``, ``and``, ``but not`` are union, intersection, difference.
  In the set a plan works on, a star is its wildcard node TOGETHER WITH every known name of that
  type, so an exception to a star is a name the difference took away.
* **Recursion.** An acyclic page tree needs nothing: parents come first. Objects that really form
  a cycle are built together, and their boolean relations repeated until nothing changes.
  ``but not`` never closes such a cycle (the parser refuses it), so the sets only grow and the
  end is the least fixpoint.
* **Forgetting.** What later objects need of an object is dropped with its last reader.

Memory therefore goes with the tuples and the nodes, not with the pairs.

Sets come from a ``SetOps`` (``RoaringSets`` where ``pyroaring`` is installed). The builder uses
only what a bitmap and a builtin ``set`` share, and never looks which one it has.
"""
# Provenance: TK-28; docs/tk28-streaming-builder-2026-12-25.md. The prototype and its full-size
# runs: docs/tk350-full-size-plan-2026-12-25.md (branch wt/scale).

from __future__ import annotations

from array import array
from bisect import bisect_right
from collections import defaultdict, deque
from functools import reduce
from operator import or_
from typing import TYPE_CHECKING, Any, Callable, Hashable, Iterable, Iterator, Protocol, TypeVar

from zanzibar.schema import Entity, RelationalTriple, RuleSet, norm_pred
from zanzibar.schema.boolean import (PClosureLeaf, PDerivedComputed, PDerivedTTU, PDerivedUserset,
                                     PExclusion, PIntersection, PUnion)
from zanzibar.schema.errors import PathCountExceeded
from zanzibar.setengine.setops import DEFAULT_SETOPS, SetOps

from .invariants import InvariantViolation

if TYPE_CHECKING:
    from zanzibar.schema import SchemaInfo

#: A set of node numbers, of whatever type the ``SetOps`` makes. Never changed once handed on:
#: many nodes share one.
IdSet = Any
Planes = tuple[IdSet, ...]
_Node = TypeVar('_Node', bound=Hashable)
#: ``(subject predicate, subject type, subject name, relation, object type, object name)``
Fact = tuple[str, str, str, str, str, str]

#: Ranges of large relations start at a multiple of this, so that the containers of a roaring
#: bitmap never mix two relations.
_CONTAINER = 1 << 16
#: How many different sets ``spread`` and ``counted`` remember at once.
_SHARED_SETS = 4096


class Sink(Protocol):
    """What the builder tells about, in node numbers of its own (``ClosureBuilder.nodes``)."""

    def pairs(self, node: int, planes: Planes, direct: dict[int, int] | None) -> None:
        """Everybody who reaches ``node``, once per node that anybody reaches. ``direct`` holds
        the direct counts. None: the node is a boolean relation, and each pair is one direct
        edge of the processor's kind."""

    def residue(self, node: int, relation: str, stars: list[tuple[str, str]], neg: IdSet,
                upos: IdSet, version: int) -> None:
        """The residue of a boolean relation, once per node that has one."""

    def restart(self) -> None:
        """Forget everything: the build begins again."""


# ---- set algebra that hands an operand back when it can, so that equal audiences stay ONE set ----

def _union(a: IdSet, b: IdSet) -> IdSet:
    if a is b or not b:
        return a
    if not a or a.issubset(b):
        return b
    if b.issubset(a):
        return a
    return a | b


def _intersection(a: IdSet, b: IdSet) -> IdSet:
    if a is b or not a:
        return a
    if not b:
        return b
    both = a & b
    if len(both) == len(a):
        return a
    if len(both) == len(b):
        return b
    return both


def _difference(a: IdSet, b: IdSet) -> IdSet:
    if not a or not b or a.isdisjoint(b):
        return a
    return a - b


# ---- counts in binary over sets ----

def add_planes(x: Planes, y: Planes) -> Planes:
    """The counts of ``x`` plus the counts of ``y``."""
    if not x:
        return y
    if not y:
        return x
    if len(x) == 1 and len(y) == 1 and x[0].isdisjoint(y[0]):
        return (x[0] | y[0],)
    out = []
    carry = x[0] & y[0]
    out.append(x[0] ^ y[0])
    for i in range(1, max(len(x), len(y))):
        if i < len(x) and i < len(y):
            a, b = x[i], y[i]
            half = a ^ b
            out.append(half ^ carry)
            carry = (a & b) | (half & carry)
        else:
            a = x[i] if i < len(x) else y[i]
            out.append(a ^ carry)
            carry = a & carry
    if carry:
        out.append(carry)
    return tuple(out)


def times(x: Planes, n: int, nobody: IdSet) -> Planes:
    """The counts of ``x``, each taken ``n`` times. ``nobody``: an empty set."""
    out: Planes = ()
    shift = 0
    while n:
        if n & 1:
            out = add_planes(out, (nobody,) * shift + x)
        n >>= 1
        shift += 1
    return out


def everybody(planes: Planes) -> IdSet:
    """The subjects with any count at all."""
    return planes[0] if len(planes) == 1 else reduce(or_, planes)


def largest_count(planes: Planes) -> int:
    """The highest count of any subject."""
    best, among = 0, None
    for i in range(len(planes) - 1, -1, -1):
        left = planes[i] if among is None else planes[i] & among
        if left:
            best, among = best | (1 << i), left
    return best


def strong_components(needs: dict[_Node, list[_Node]]) -> Iterator[list[_Node]]:
    """The strongly connected parts of ``{node: [what it needs]}``, what is needed first."""
    index: dict[_Node, int] = {}
    low: dict[_Node, int] = {}
    waiting: set[_Node] = set()
    stack: list[_Node] = []
    for root in needs:
        if root in index:
            continue
        index[root] = low[root] = len(index)
        stack.append(root)
        waiting.add(root)
        work = [(root, iter(needs[root]))]
        while work:
            v, rest = work[-1]
            for w in rest:
                if w not in index:
                    index[w] = low[w] = len(index)
                    stack.append(w)
                    waiting.add(w)
                    work.append((w, iter(needs[w])))
                    break
                if w in waiting:
                    low[v] = min(low[v], index[w])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[v])
                if low[v] == index[v]:
                    part = []
                    while True:
                        w = stack.pop()
                        waiting.discard(w)
                        part.append(w)
                        if w == v:
                            break
                    yield part


class _Late(Exception):
    """Nodes turned up that should have had a bridge from the start (``_check_bridges``)."""

    def __init__(self, nodes: IdSet):
        super().__init__()
        self.nodes = nodes


class _Object:
    """One object while it is built."""

    __slots__ = ('type', 'place', 'star', 'direct', 'parents', 'members', 'reached')

    def __init__(self, type_: int, place: int, star: str):
        self.type = type_
        self.place = place                              # its place among the objects of its type
        self.star = star                                # '', or 'any' / 'all' for a ``*`` object
        self.direct: dict[str, dict[int, int]] = {}     # relation -> {direct subject: count}
        self.parents: dict[str, list[tuple[int, int]]] = {}  # tupleset -> [(type, place)], -1: ``*``
        self.members: dict[str, IdSet] = {}             # boolean relation -> as a plan sees it
        self.reached: dict[str, Planes] = {}            # relation -> everybody who reaches it


class ClosureBuilder:
    """See the module docstring. ``load`` the tuples, ``run`` into a sink, then read ``nodes``."""

    def __init__(self, ruleset: RuleSet, schema_info: 'SchemaInfo', ops: SetOps | None = None):
        self.ruleset, self.info = ruleset, schema_info
        self.new: Callable[..., IdSet] = (ops or DEFAULT_SETOPS).new
        self.nobody = self.new()
        compiled = ruleset.compiled
        self.plans = compiled.plans if compiled is not None else {}
        self.strata = compiled.strata if compiled is not None else []
        #: (object type, tupleset) of every ``x from tupleset`` a plan evaluates by itself
        self.plan_tuplesets = {(plan.key[0], leaf.tupleset_rel) for plan in self.plans.values()
                               for leaf in plan.leaf_nodes if isinstance(leaf, PDerivedTTU)}
        self.known_late: IdSet = self.new()

    # ------------------------------------------------------------------ #
    # The tuples, as integers
    # ------------------------------------------------------------------ #

    def load(self, facts: Iterable[Fact]) -> None:
        """Read the stored tuples. Refuses, as the tuple-by-tuple load does, a tuple the schema
        does not admit, an undeclared ``*``, and a tuple whose two ends are one node."""
        types: dict[str, int] = {}
        entities: list[dict[str, int]] = []             # per type: name -> entity
        names: list[str] = []
        entity_type = array('i')
        routes: dict[tuple, int] = {}
        self.routes: list[tuple] = []                   # (key, ((subject pred, relation), ...))
        may_loop: list[bool] = []
        fact_route, fact_subject, fact_object = array('i'), array('i'), array('i')

        def type_of(name: str) -> int:
            t = types.get(name)
            if t is None:
                t = types[name] = len(types)
                entities.append({})
            return t

        def end(type_name: str, name: str) -> int:
            """The entity, or ``-1 - type`` for ``*``."""
            t = type_of(type_name)
            if name == '*':
                return -1 - t
            e = entities[t].get(name)
            if e is None:
                e = entities[t][name] = len(names)
                names.append(name)
                entity_type.append(t)
            return e

        for fact in facts:
            pred, s_type, s_name, relation, o_type, o_name = fact
            key = (pred, s_type, s_name == '*', relation, o_type, o_name == '*')
            r = routes.get(key)
            if r is None:
                ends = self._route(fact)
                r = routes[key] = len(self.routes)
                self.routes.append((key, ends))
                may_loop.append(s_type == o_type and s_name != '*' and o_name != '*'
                                and any(p == rel for p, rel in ends))
            if may_loop[r] and s_name == o_name:
                raise InvariantViolation(
                    f'bulk_build: self-referential edge {o_type}:{o_name}#{relation} would create '
                    f'a cycle')
            fact_route.append(r)
            fact_subject.append(end(s_type, s_name))
            fact_object.append(end(o_type, o_name))
        self.types = types
        self.type_names = list(types)
        self.names, self.entity_type = names, entity_type
        self.facts = (fact_route, fact_subject, fact_object)

    def _route(self, fact: Fact) -> tuple[tuple[str, str], ...]:
        """The edges a tuple of this kind stands for, as (subject predicate, relation). Asked
        with the first tuple of its kind, so that a refusal can name it."""
        pred, s_type, s_name, relation, o_type, o_name = fact
        triple = RelationalTriple(Entity(s_type, s_name), relation, Entity(o_type, o_name),
                                  Ellipsis if pred == '...' else pred)
        out = []
        for d in self.ruleset.apply(triple):
            p, rel = norm_pred(d.subject_predicate), norm_pred(d.relation)
            if s_name == '*' and (s_type, p) not in self.info.subject_wildcard_shapes:
                raise ValueError(
                    f"subject wildcard {s_type}:* (predicate {p!r}) is not a declared "
                    f"subject-wildcard shape {(s_type, p)}")
            if o_name == '*' and (o_type, rel) not in self.info.object_wildcard_shapes:
                raise ValueError(
                    f"object wildcard {o_type}:* (relation {rel!r}) is not a declared "
                    f"object-wildcard shape {(o_type, rel)}")
            out.append((p, rel))
        return tuple(sorted(out))

    # ------------------------------------------------------------------ #
    # The order
    # ------------------------------------------------------------------ #

    def _plan_order(self) -> None:
        """What is built before what. Beside the entities there are three pseudo-objects per
        type: its ``*`` as an object (ALL), its ``*`` as a userset subject, which every instance
        reaches (ANY), and "all its instances are built" (INST, for a ``T:*`` parent that a plan
        reads)."""
        fact_route, fact_subject, fact_object = self.facts
        n, n_types = len(self.names), len(self.types)
        self.ALL, self.ANY, self.INST = n, n + n_types, n + 2 * n_types
        total = n + 3 * n_types
        self.any_shapes: dict[int, list[str]] = defaultdict(list)
        self.all_shapes: dict[int, list[str]] = defaultdict(list)
        for shapes, by_type in ((self.info.bridged_in_shapes, self.any_shapes),
                                (self.info.bridged_out_shapes, self.all_shapes)):
            for type_name, p in sorted(shapes):
                if type_name in self.types:
                    by_type[self.types[type_name]].append(p)
        reads_instances = [k[2] and k[0] == '...' and (k[4], k[3]) in self.plan_tuplesets
                           for k, _ in self.routes]
        self.instances_read = {self.types[k[1]] for (k, _), yes in
                               zip(self.routes, reads_instances, strict=True) if yes}

        zeros = bytes(4 * (total + 1))
        n_out, n_in, n_facts = array('i', zeros), array('i', zeros), array('i', zeros)
        source, target = array('i'), array('i')
        extra: list[tuple[int, int]] = []
        for r, s, o in zip(fact_route, fact_subject, fact_object, strict=True):
            if o < 0:
                o = self.ALL - 1 - o
            if s < 0:
                if reads_instances[r]:
                    extra.append((self.INST - 1 - s, o))
                s = self.ANY - 1 - s
            source.append(s)
            target.append(o)
            n_out[s] += 1
            n_in[o] += 1
            n_facts[o] += 1
        if self.any_shapes or self.all_shapes or self.instances_read:
            for e, t in enumerate(self.entity_type):
                if t in self.any_shapes:
                    extra.append((e, self.ANY + t))
                if t in self.all_shapes:
                    extra.append((self.ALL + t, e))
                if t in self.instances_read:
                    extra.append((e, self.INST + t))
        for s, o in extra:
            n_out[s] += 1
            n_in[o] += 1

        def starts(counts: array) -> array:
            out, at = array('i'), 0
            for c in counts:
                out.append(at)
                at += c
            return out                                  # one more entry than objects: the end

        start = starts(n_out)
        readers, at = array('i', bytes(4 * start[total])), array('i', start)
        for s, o in zip(source, target, strict=True):
            readers[at[s]] = o
            at[s] += 1
        for s, o in extra:
            readers[at[s]] = o
            at[s] += 1
        self.fact_start = starts(n_facts)
        self.fact_at, at = array('i', bytes(4 * len(target))), array('i', self.fact_start)
        for i, o in enumerate(target):
            self.fact_at[at[o]] = i
            at[o] += 1
        self.unread = n_out                             # readers of an entity not built yet

        order, groups = array('i'), {}
        # Those that nobody mentions first: they are popped last-in first-out.
        ready = sorted((v for v in range(total) if n_in[v] == 0),
                       key=lambda v: (start[v + 1] > start[v], -v))
        while ready:
            v = ready.pop()
            order.append(v)
            for j in range(start[v], start[v + 1]):
                o = readers[j]
                n_in[o] -= 1
                if n_in[o] == 0:
                    ready.append(o)
        if len(order) < total:                          # the rest is on a cycle or behind one
            done = bytearray(total)
            for v in order:
                done[v] = 1
            left = {v: [w for w in readers[start[v]:start[v + 1]] if not done[w]]
                    for v in range(total) if not done[v]}
            # ``strong_components`` gives what a node points at first: here, the readers.
            for part in reversed(list(strong_components(left))):
                order.append(part[0])
                if len(part) > 1 or part[0] in left[part[0]]:
                    groups[part[0]] = part
        self.order, self.groups = order, groups

    # ------------------------------------------------------------------ #
    # The numbers
    # ------------------------------------------------------------------ #

    def _number_nodes(self) -> None:
        """Give every node that could exist a number: wildcard nodes, then one range per
        (type, relation), the objects of a range in build order."""
        n, info = len(self.names), self.info
        self.place = array('i', bytes(4 * n))
        self.at_place = [array('i') for _ in self.types]        # per type: place -> entity
        for v in self.order:
            for e in self.groups.get(v) or (v,):
                if e < n:
                    t = self.entity_type[e]
                    self.place[e] = len(self.at_place[t])
                    self.at_place[t].append(e)

        ttus = [leaf for plan in self.plans.values() for leaf in plan.leaf_nodes
                if isinstance(leaf, PDerivedTTU)]
        ttu_targets = {(t, leaf.target_rel) for leaf in ttus for t in leaf.parent_types}
        families = {*info.bridged_in_shapes, *info.bridged_out_shapes, *self.plans, *ttu_targets}
        for key, ends in self.routes:
            for p, relation in ends:
                families |= {(key[1], p), (key[4], relation)}

        self.any_node: dict[tuple[str, str], int] = {}
        self.all_node: dict[tuple[str, str], int] = {}
        self.star_keys: list[tuple[str, str, str]] = [('', '', '')]     # number -> (pred, type, side)
        for side, shapes, nodes in (
                ('any', set(info.subject_wildcard_shapes) | ttu_targets, self.any_node),
                ('all', set(info.object_wildcard_shapes), self.all_node)):
            for type_name, p in sorted(shapes):
                nodes[type_name, p] = len(self.star_keys)
                self.star_keys.append((p, type_name, side))
        self.any_nodes = self.new(self.any_node.values())
        self.all_nodes = self.new(self.all_node.values())
        self.n_stars = number = len(self.star_keys)

        self.base: dict[tuple[str, str], int] = {}
        self.family_starts: list[int] = []
        self.family_keys: list[tuple[str, str]] = []
        self.people, self.usersets = self.new(), self.new()
        for f in sorted((f for f in families if f[0] in self.types),
                        key=lambda f: (len(self.at_place[self.types[f[0]]]), f)):
            size = len(self.at_place[self.types[f[0]]])
            if size >= _CONTAINER // 2:
                number = -(-number // _CONTAINER) * _CONTAINER
            self.base[f] = number
            self.family_starts.append(number)
            self.family_keys.append(f)
            number += size
        self.n_numbers = number
        if number > 1 << 32:
            raise OverflowError(f'bulk_build: {number} node numbers, over the 2**32 of a bitmap')
        for f in self.family_keys:
            if f[1] == '...':
                self.people = self.people | self._range(f)
            else:
                self.usersets = self.usersets | self._range(f)
        # What a star stands for: every name of its type. A name that no operand mentions gets the
        # star's own answer everywhere, so it never ends up in a record of its own.
        self.stands_for = {node: self._range(f) for f, node in self.any_node.items()}

        #: per route: (relation, is the subject bare, its type, is it ``*``,
        #:             ((relation of the edge, number of its subject, or start of its range), ...))
        self.edges_of = [
            (key[3], key[0] == '...', self.types[key[1]], key[2],
             tuple((relation, self.any_node[key[1], p] if key[2] else self.base[key[1], p])
                   for p, relation in ends))
            for key, ends in self.routes]
        self._choose_what_to_keep()

    def _range(self, family: tuple[str, str]) -> IdSet:
        start = self.base.get(family)
        if start is None:
            return self.new()
        return self.new(range(start, start + len(self.at_place[self.types[family[0]]])))

    def _choose_what_to_keep(self) -> None:
        """Per type, the relations a later object can ask a finished one about: ``keep_reach``
        when they stand in a tuple as a userset, ``keep_members`` when a plan reads them."""
        reach: dict[str, set[str]] = defaultdict(set)
        members: dict[str, set[str]] = defaultdict(set)
        for key, ends in self.routes:
            reach[key[1]] |= {p for p, _ in ends if p != '...'}
        for t, p in self.info.bridged_in_shapes:
            reach[t].add(p)
        for plan in self.plans.values():
            for leaf in plan.leaf_nodes:
                if isinstance(leaf, PDerivedTTU):
                    for t in leaf.parent_types:
                        members[t].add(leaf.target_rel)
                elif isinstance(leaf, PDerivedUserset):
                    members[leaf.subject_type].add(leaf.subject_predicate)
        self.keep_reach, self.keep_members = (
            {self.types[t]: {p: self.base[t, p] for p in sorted(ps)}
             for t, ps in kept.items() if t in self.types} for kept in (reach, members))

    def nodes(self, order: Iterable[int] | None = None
              ) -> Iterator[tuple[int, str, str, str, str, bool, int]]:
        """Every node of the index: (number, predicate, type, name, wildcard, implicit, number
        of direct edges at it). After ``run``. ``order``: every number of ``exists`` once, in
        the order wanted (default: ascending)."""
        for node in sorted(self.exists) if order is None else order:
            yield (node, *self._name(node), node not in self.explicit, self.references[node])

    def _name(self, node: int) -> tuple[str, str, str, str]:
        """(predicate, type, name, wildcard) of a node."""
        if node < self.n_stars:
            pred, type_, side = self.star_keys[node]
            return pred, type_, '*', side
        i = bisect_right(self.family_starts, node) - 1
        type_, pred = self.family_keys[i]
        entity = self.at_place[self.types[type_]][node - self.family_starts[i]]
        return pred, type_, self.names[entity], ''

    # ------------------------------------------------------------------ #
    # The build
    # ------------------------------------------------------------------ #

    def run(self, sink: Sink) -> None:
        """Work everything out, telling ``sink`` as it goes."""
        self._plan_order()
        self._number_nodes()
        self.evaluators: dict[int, list[tuple[str, Callable[[_Object], IdSet]]]] = {
            number: [(relation, self._compile(self.plans[t, relation].tree))
                     for relation in self._boolean_relations(t)]
            for t, number in self.types.items()}
        self.sink = sink
        while True:
            try:
                self._build_all()
                return
            except _Late as late:
                sink.restart()
                self.known_late = self.known_late | late.nodes

    def _boolean_relations(self, type_name: str) -> list[str]:
        """The boolean relations of a type, each after those it reads on the SAME object. The
        strata do not say that: relations that are recursive together (``inherited: view from
        parent``, ``view: owner or inherited``) are one stratum, in no order. On one object they
        never go round in a circle (the parsers refuse a cycle of computed relations)."""
        reads = {relation: [leaf.relation for leaf in self.plans[t, relation].leaf_nodes
                            if isinstance(leaf, PDerivedComputed)]
                 for stratum in self.strata for t, relation in stratum if t == type_name}
        return [relation for part in strong_components(reads) for relation in part]

    def _build_all(self) -> None:
        self.unbuilt_readers = array('i', self.unread)
        self.reach: dict[int, Planes] = {}      # node -> itself and everybody who reaches it
        self.member: dict[int, IdSet] = {}      # node -> its members as a plan sees them
        self.spread: dict[int, tuple[IdSet, IdSet]] = {}
        self.star_parents: dict[tuple[str, str], IdSet] = {}
        self.references = array('i', bytes(4 * self.n_numbers))
        self.counted: dict[int, tuple[IdSet, int]] = {}
        self.exists, self.explicit = self.new(), self.new()
        self.rounds = 0                         # evaluations inside data cycles, for tests
        self._find_bridged_nodes()
        for v in self.order:
            group = self.groups.get(v)
            if group is None:
                built = self._gather(v)
                if built is not None:
                    self._build_object(built)
                self._release(v)
            else:
                self._build_group([o for o in map(self._gather, group) if o is not None])
                for e in group:
                    self._release(e)
        self._count_references()
        self._check_bridges()

    # -- bridges ----------------------------------------------------------------------------

    def _find_bridged_nodes(self) -> None:
        """A bridge joins a ``*`` node with EVERY node of its shape, so those have to be known
        before the first one is built: the ends of the stored tuples, and for a shape a path can
        cross one node per entity (``SchemaInfo.crossable_shapes``)."""
        shapes = {*self.info.bridged_in_shapes, *self.info.bridged_out_shapes}
        self.bridged = [(r := self._range(f), r) for f in sorted(shapes) if f in self.base]
        if not self.bridged:
            return
        found = set()
        for r, s, o in zip(*self.facts, strict=True):
            key, ends = self.routes[r]
            for p, relation in ends:
                if s >= 0 and (key[1], p) in shapes:
                    found.add(self.base[key[1], p] + self.place[s])
                if o >= 0 and (key[4], relation) in shapes:
                    found.add(self.base[key[4], relation] + self.place[o])
        self.exists = self.new(found) | self.known_late
        for f in self.info.crossable_shapes:
            self.exists = self.exists | self._range(f)
        self.bridged = [(whole, whole & self.exists) for whole, _ in self.bridged]
        self.exists = self.new(self.exists)             # changed in place from here on

    def _check_bridges(self) -> None:
        """A boolean relation can record a userset that stands in no tuple (``folder:f#viewer``
        for a page in ``f``). When its shape has bridges it needed one from the start, so the
        build begins again with it known. Its bridge changes who IT reaches, never the answer it
        was recorded for, so the second time finds the same nodes."""
        late = self.new()
        for whole, known in self.bridged:
            late = late | ((whole & self.exists) - known)
        if late:
            raise _Late(late)
        if not self.known_late.issubset(self.explicit):
            raise InvariantViolation('bulk_build: a userset recorded in the first pass was not '
                                     'recorded in the second')

    # -- one object ---------------------------------------------------------------------------

    def _gather(self, v: int) -> _Object | None:
        """The direct subjects of every relation of an object, from its tuples and bridges."""
        if v >= self.INST:
            return None
        if v >= self.ANY:
            t = v - self.ANY
            star = _Object(t, -1, 'any')
            for p in self.any_shapes.get(t, ()):
                there = self._range((self.type_names[t], p)) & self.exists
                if there:
                    star.direct[p] = dict.fromkeys(there, 1)
            return star
        if v >= self.ALL:
            obj = _Object(v - self.ALL, -1, 'all')
        else:
            obj = _Object(self.entity_type[v], self.place[v], '')
        fact_route, fact_subject, _ = self.facts
        direct = obj.direct
        for j in range(self.fact_start[v], self.fact_start[v + 1]):
            i = self.fact_at[j]
            s = fact_subject[i]
            relation, bare, s_type, star_subject, edges = self.edges_of[fact_route[i]]
            place = -1 if star_subject else self.place[s]
            for r, start in edges:
                subject = start if star_subject else start + place
                into = direct.setdefault(r, {})
                into[subject] = into.get(subject, 0) + 1
            if bare:
                obj.parents.setdefault(relation, []).append((s_type, place))
        if not obj.star:
            type_name = self.type_names[obj.type]
            for p in self.all_shapes.get(obj.type, ()):
                if p in direct or self.base[type_name, p] + obj.place in self.exists:
                    direct.setdefault(p, {})[self.all_node[type_name, p]] = 1
        return obj

    def _node(self, obj: _Object, relation: str) -> int:
        key = (self.type_names[obj.type], relation)
        if obj.star:
            return (self.any_node if obj.star == 'any' else self.all_node)[key]
        return self.base[key] + obj.place

    def _build_object(self, obj: _Object) -> None:
        for relation in obj.direct:
            self._build_plain(obj, relation)
        if not obj.star:
            for relation, evaluate in self.evaluators.get(obj.type, ()):
                members = obj.members[relation] = evaluate(obj)
                if members:
                    self._build_boolean(obj, relation, members, self._split(members), 1)

    def _build_plain(self, obj: _Object, relation: str) -> None:
        """An ordinary relation, or the stored part of a boolean one."""
        direct, node = obj.direct[relation], self._node(obj, relation)
        planes: Planes = ()
        alone = []
        for subject, n in direct.items():
            above = self.reach.get(subject)
            if above is None and n == 1:
                alone.append(subject)
            else:
                if above is None:
                    above = (self.new((subject,)),)
                planes = add_planes(planes, above if n == 1 else times(above, n, self.nobody))
        if alone:
            planes = add_planes(planes, (self.new(alone),))
        self._refuse_overflow(planes, node)
        obj.reached[relation] = planes
        for subject, n in direct.items():
            self.references[subject] += n
            self.references[node] += n
            if subject not in self.exists:
                self.exists.add(subject)
        self.exists.add(node)
        self.sink.pairs(node, planes, direct)
        self._keep(obj, relation, node, None)

    def _refuse_overflow(self, planes: Planes, node: int) -> None:
        # Read at call time: the two constructors must never disagree on the bound.
        from . import core
        if (1 << len(planes)) - 1 <= core.MAX_PATH_COUNT:
            return
        most = largest_count(planes)
        if most > core.MAX_PATH_COUNT:
            pred, type_, name, _ = self._name(node)
            raise PathCountExceeded(
                f'path count bound exceeded: the bulk build would give a closure row to '
                f'{type_}:{name}#{pred} {most} distinct derivation paths, over the storage limit '
                f'of {core.MAX_PATH_COUNT}')

    def _keep(self, obj: _Object, relation: str, node: int, members: IdSet | None) -> None:
        """Leave behind what a later object can ask for."""
        planes = obj.reached[relation]
        if obj.star:
            if planes:
                self.reach[node] = add_planes(planes, (self.new((node,)),))
            return
        if planes and relation in self.keep_reach.get(obj.type, ()):
            self.reach[node] = add_planes(planes, (self.new((node,)),))
        if relation in self.keep_members.get(obj.type, ()):
            if members is None:
                members = self._as_members(everybody(planes)) if planes else None
            if members:
                self.member[node] = members

    def _release(self, v: int) -> None:
        """``v`` is built: whatever nobody waits for any more is forgotten."""
        fact_subject, left = self.facts[1], self.unbuilt_readers
        for j in range(self.fact_start[v], self.fact_start[v + 1]):
            s = fact_subject[self.fact_at[j]]
            if s >= 0:
                left[s] -= 1
                if left[s] == 0:
                    self._forget(s)
        if v < len(self.names) and left[v] == 0:
            self._forget(v)

    def _forget(self, e: int) -> None:
        # Not reached for a type whose pseudo-objects read it: they count as readers (``unread``)
        # that never finish.
        t, place = self.entity_type[e], self.place[e]
        for base in self.keep_reach.get(t, {}).values():
            self.reach.pop(base + place, None)
        for base in self.keep_members.get(t, {}).values():
            self.member.pop(base + place, None)

    # -- boolean relations ----------------------------------------------------------------------

    def _as_members(self, reached: IdSet) -> IdSet:
        """A set of the closure as a plan sees it: a star brings every name it stands for."""
        if not reached.isdisjoint(self.all_nodes):
            reached = reached - self.all_nodes
        if reached.isdisjoint(self.any_nodes):
            return reached
        # Many objects share one audience, and must go on sharing one set. The entry holds
        # the set itself, so its ``id`` cannot pass to another one meanwhile.
        key = id(reached)
        got = self.spread.get(key)
        if got is not None:
            return got[1]
        out = reached
        for star in reached & self.any_nodes:
            out = _union(out, self.stands_for[star])
        if len(self.spread) >= _SHARED_SETS:
            self.spread.clear()
        self.spread[key] = (reached, out)
        return out

    def _compile(self, tree) -> Callable[[_Object], IdSet]:
        """A plan as a function from an object to its members."""
        if isinstance(tree, PClosureLeaf):
            leaf = tree.predicate

            def closure(obj: _Object) -> IdSet:
                planes = obj.reached.get(leaf)
                return self._as_members(everybody(planes)) if planes else self.nobody
            return closure
        if isinstance(tree, PDerivedComputed):
            relation = tree.relation
            # Not ``get``: a relation read before it is worked out must stop the build. Taken for
            # empty, it would allow what a ``but not`` over it denies.
            return lambda obj: obj.members[relation]
        if isinstance(tree, PDerivedUserset):
            storage = tree.predicate

            def userset(obj: _Object) -> IdSet:
                stored = obj.direct.get(storage)
                if not stored:
                    return self.nobody
                out = self.new(stored)                  # the granted userset itself is a member
                for node in stored:
                    out = _union(out, self.member.get(node, self.nobody))
                return out
            return userset
        if isinstance(tree, PDerivedTTU):
            return self._compile_ttu(tree)
        if isinstance(tree, PExclusion):
            base, subtract = self._compile(tree.base), self._compile(tree.subtract)
            return lambda obj: _difference(base(obj), subtract(obj))
        if not isinstance(tree, (PUnion, PIntersection)):
            raise TypeError(f'unknown plan node {tree!r}')
        arms = [self._compile(arm) for arm in tree.children]
        combine = _union if isinstance(tree, PUnion) else _intersection
        return lambda obj: reduce(combine, (arm(obj) for arm in arms))

    def _compile_ttu(self, tree: PDerivedTTU) -> Callable[[_Object], IdSet]:
        tupleset, target = tree.tupleset_rel, tree.target_rel
        start = {self.types[t]: self.base[t, target] for t in tree.parent_types if t in self.types}

        def all_parents(t: int) -> IdSet:
            """The parent is ``T:*``: the target's members on every ``T`` there is, and every
            ``T:<any>#target`` itself, known or not."""
            shape = (self.type_names[t], target)
            got = self.star_parents.get(shape)
            if got is None:
                got = self._range(shape) | self.new((self.any_node[shape],))
                for node in self._range(shape):
                    got = _union(got, self.member.get(node, self.nobody))
                # They are all final: the target is an ordinary relation (the compiler refuses a
                # star parent over a boolean one), and every ``T`` comes before this object.
                self.star_parents[shape] = got
            return got

        def ttu(obj: _Object) -> IdSet:
            out, themselves = self.nobody, []
            for t, place in obj.parents.get(tupleset, ()):
                if t not in start:
                    continue
                if place < 0:
                    out = _union(out, all_parents(t))
                else:
                    node = start[t] + place
                    themselves.append(node)             # ``folder:f#viewer`` is a member of itself
                    out = _union(out, self.member.get(node, self.nobody))
            return _union(out, self.new(themselves)) if themselves else out
        return ttu

    def _split(self, members: IdSet) -> tuple[IdSet, IdSet, IdSet, IdSet]:
        """Members in the canonical record: ``(edges, stars, neg, upos)``. A person not covered
        by a star gets an edge; a covered name that is NOT a member is an exception (``neg``);
        a userset not covered is listed (``upos``), never an edge."""
        stars = members & self.any_nodes
        edges, upos = _intersection(members, self.people), _intersection(members, self.usersets)
        neg = self.nobody
        for star in stars:
            covered = self.stands_for[star]
            edges, upos = _difference(edges, covered), _difference(upos, covered)
            neg = _union(neg, _difference(covered, members))
        return edges, stars, neg, upos

    def _build_boolean(self, obj: _Object, relation: str, members: IdSet, split: tuple,
                       version: int) -> None:
        edges, stars, neg, upos = split
        node = self._node(obj, relation)
        self.exists.add(node)
        self.explicit.add(node)
        if stars or neg or upos:
            for recorded in (upos, neg & self.usersets):
                if not recorded.issubset(self.explicit):
                    self.exists |= recorded
                    self.explicit |= recorded
            self.sink.residue(node, relation,
                              [(self.star_keys[s][1], self.star_keys[s][0]) for s in stars],
                              neg, upos, version)
        obj.reached[relation] = (edges,) if edges else ()
        if edges:
            self.references[node] += len(edges)
            # each subject has one direct edge here: counted per DIFFERENT set, at the end
            seen = self.counted.get(id(edges))
            if seen is None and len(self.counted) >= _SHARED_SETS:
                self._count_references()
            self.counted[id(edges)] = (edges, 1 if seen is None else seen[1] + 1)
            self.sink.pairs(node, (edges,), None)
        self._keep(obj, relation, node, members)

    def _count_references(self) -> None:
        for edges, n in self.counted.values():
            for subject in edges:
                self.references[subject] += n
        self.counted.clear()

    # ------------------------------------------------------------------ #
    # Objects that depend on each other
    # ------------------------------------------------------------------ #

    def _build_group(self, objects: list[_Object]) -> None:
        """Objects on a cycle of tuples. Mostly it is no cycle of NODES (``a`` is in ``b``'s
        ``parent``, ``b`` in ``a``'s ``related``), so order the nodes; what is left as a cycle
        there is solved."""
        nodes: dict[int, tuple[_Object, str, Callable[[_Object], IdSet] | None]] = {}
        for obj in objects:
            for relation in obj.direct:
                nodes[self._node(obj, relation)] = (obj, relation, None)
            if not obj.star:
                for relation, evaluate in self.evaluators.get(obj.type, ()):
                    nodes[self._node(obj, relation)] = (obj, relation, evaluate)
        needs = {}
        for node, (obj, relation, plan) in nodes.items():
            read = (obj.direct[relation] if plan is None
                    else self._read_by_plan(obj, relation))
            needs[node] = [x for x in read if x in nodes]
        for part in strong_components(needs):
            if len(part) > 1 or part[0] in needs[part[0]]:
                self._solve_cycle({v: nodes[v] for v in part}, needs)
            else:
                self._build_node(*nodes[part[0]])

    def _read_by_plan(self, obj: _Object, relation: str) -> list[int]:
        """The nodes a boolean relation reads on this object and on others."""
        type_name = self.type_names[obj.type]
        out: list[int] = []
        for leaf in self.plans[type_name, relation].leaf_nodes:
            if isinstance(leaf, PDerivedTTU):
                for t, place in obj.parents.get(leaf.tupleset_rel, ()):
                    shape = (self.type_names[t], leaf.target_rel)
                    if shape[0] in leaf.parent_types:
                        out.extend(self._range(shape) if place < 0
                                   else (self.base[shape] + place,))
                continue
            name = leaf.relation if isinstance(leaf, PDerivedComputed) else leaf.predicate
            if (type_name, name) in self.base:
                out.append(self.base[type_name, name] + obj.place)
            if isinstance(leaf, PDerivedUserset):
                out.extend(obj.direct.get(leaf.predicate, ()))
        return out

    def _build_node(self, obj: _Object, relation: str,
                    evaluate: Callable[[_Object], IdSet] | None) -> None:
        if evaluate is None:
            self._build_plain(obj, relation)
            return
        members = obj.members[relation] = evaluate(obj)
        if members:
            self._build_boolean(obj, relation, members, self._split(members), 1)

    def _solve_cycle(self, part: dict[int, tuple], needs: dict[int, list[int]]) -> None:
        """The least fixpoint of boolean relations that read each other through stored tuples:
        begin with nobody and evaluate again whatever reads a node that changed.

        The steps are those of ``DeltaProcessor._solve_cycle``, in the same order, because a
        residue's ``version`` counts how often it changed on the way."""
        def key(node: int) -> tuple[str, str, str]:
            relation, type_, name, _ = self._name(node)
            return type_, relation, name

        boolean = sorted((v for v, (_o, _r, evaluate) in part.items() if evaluate is not None),
                         key=key)
        if not boolean:
            raise InvariantViolation(
                'bulk_build: the routed direct graph is cyclic -- the tuple log is '
                'admission-validated acyclic, so this is corruption')
        readers: dict[int, list[int]] = {v: [] for v in boolean}
        for v in boolean:
            # a granted userset is read through its storage node, which is in the part too
            for x in dict.fromkeys(needs[v]):
                if x in readers:
                    readers[x].append(v)
        nothing = (self.nobody,) * 4
        state = {v: (nothing, 0) for v in boolean}
        for v in boolean:
            part[v][0].members[part[v][1]] = self.nobody
        waiting, work = set(boolean), deque(boolean)
        steps, cap = 0, (len(boolean) + 1) ** 2
        while work:
            v = work.popleft()
            waiting.discard(v)
            steps += 1
            if steps > cap:
                raise InvariantViolation(f'bulk_build: a data cycle of {len(boolean)} boolean '
                                         f'relations did not settle within {cap} evaluations')
            obj, relation, evaluate = part[v]
            members = evaluate(obj)
            old, version = state[v]
            new = self._split(members)
            if new == old:
                continue
            if new[1:] != old[1:]:
                version = version + 1 if any(new[1:]) else 0
            state[v] = (new, version)
            obj.members[relation] = members
            if relation in self.keep_members.get(obj.type, ()):
                self.member[v] = members
            for reader in self._told(readers[v]):
                if reader not in waiting:
                    waiting.add(reader)
                    work.append(reader)
        self.rounds += steps
        for v in boolean:
            obj, relation, _ = part[v]
            split, version = state[v]
            if any(split):
                self._build_boolean(obj, relation, obj.members[relation], split, version)
        for obj, relation, evaluate in part.values():
            if evaluate is None:
                self._build_plain(obj, relation)

    def _told(self, readers: list[int]) -> list[int]:
        """The relations of a cycle to evaluate again because one they read changed. A named
        seam: a test empties it to see the comparison go red."""
        return readers
