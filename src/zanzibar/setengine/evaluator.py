"""
The subject-bound, set-at-a-time evaluator.

One read fixes the SUBJECT ``s`` and computes, for each relation key ``(T, r)`` it needs,
``F[(T, r)]``: the set of OBJECTS of type ``T`` on which ``s`` has ``r``, as a
``MemberSet`` over ordinals of ``T``. No candidate object is ever checked one by one: a
leaf is a union of stored rows, and ``or`` / ``and`` / ``but not`` are set operations on
the subject's own object sets, so ``but not`` is applied AFTER the union over the
subject's usersets by construction.

How a ``MemberSet`` reads here (it is transposed: the members are objects)
--------------------------------------------------------------------------
``stars`` holds ``(T, '...')`` iff ``s`` has the relation on the object ``T:*`` itself; a
GHOST object (mentioned in no tuple) answers exactly as ``T:*`` does. ``pos`` / ``neg`` are
exceptions among the known objects of ``T``: the mentioned ones, plus, for a userset
subject ``T:o#p``, its own object ``o`` even when no tuple mentions it, because the
implicit self-relation makes ``o`` answer differently from ``T:*``. An own object with no
entity row gets the ``VIRTUAL`` ordinal, which is never allocated, used only inside the read.

The leaves
----------
* ``[U]``: the row of ``s``. ``[U:*]``: the star row of the shape, for any ``s`` of type ``U``.
* ``[U#p]``: the union of the rows of every ``u`` in ``F[(U, p)]``. The exact grant to
  ``s = U:u#p`` needs no case of its own: the self-relation puts ``u`` in ``F[(U, p)]``.
* ``[U:*#p]``: the star row, if ``s`` has that shape or ``F[(U, p)]`` holds a MENTIONED
  object (a ghost never witnesses its own existence).
* ``target from ts``: the same two rules over the tupleset's rows and ``F[(P, target)]``.
  The from-chain userset ``P:p#target`` is again the self-relation.

Recursion: relation keys are evaluated in dependency order, one strongly connected
component at a time; a recursive component is iterated from empty to its least fixpoint.
Recursion through ``but not`` is refused at parse, so every component is monotone, and an
image only reads the rows of members that are new in a round.

Where the rows come from
------------------------
A ``SubjectView``: the database view of the bitmap engine (``BitmapView``), or the set
engine's in-memory ``objectview.ObjectView``. This module lives beside ``memberset`` so that
both engines can use it; it imports no SQL.

Limits: every read evaluates from scratch (no cache across reads). ``check`` here costs a
subject-bound evaluation of its relation, so ``BitmapEngine`` answers from ``objects.py`` and
keeps this one as a cross-check. A read is many statements. Beside a concurrent writer it answers from ONE state only
if they share a snapshot: give ``BitmapView`` the session that
``zanzibar.store.source.snapshot_read`` yields. In any other session it can mix two states and
allow what was allowed in neither.
"""
# Provenance: TK-332, design stage 2, design section 5.1. The pointwise rule each leaf
# transposes is tests/oracle.py::Oracle.check. Moved here from bitmapengine for TK-358.

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping
from typing import Any, NamedTuple, Protocol, TypeVar

from zanzibar.schema import (TTU, Computed, Direct, Exclusion, Intersection, Union)
from . import memberset as ms
from .memberset import MemberSet
from .setops import SetOps

STAR = -1       # ordinal sentinel in a key: the entity is the wildcard ``T:*``
# Ordinals are uint32. The top value is never allocated: it stands, inside one read, for the
# subject's own object when no tuple ever mentioned it.
VIRTUAL = 0xFFFFFFFF

RelKey = tuple[str, str]                    # (type, relation)
K = TypeVar('K', bound=Hashable)
Family = tuple[str, str, str, str]          # (obj_type, relation, subj_type, subj_pred)

# Read a whole row family with one range scan, instead of IN lists, when the members to
# fetch are at least this many AND at least this fraction of the subject type's ordinals.
# Both are guesses, not measured.
_SCAN_MIN = 64
_SCAN_FRACTION = 0.25



class Row(NamedTuple):
    """One logical bitmap row as the evaluator sees it. ``bitmap`` is a FRESH mutable set
    of the engine's ``SetOps`` kind (the caller may mutate it); ``star`` is the star flag.
    A key with no stored row reads as an empty bitmap and ``star=False``."""
    bitmap: Any
    star: bool


class SubjectView(Protocol):
    """What the evaluator reads: rows by subject, and the entities behind the ordinals."""
    #: True when a row costs no read, so it need not be kept for a second reader
    in_memory: bool

    @property
    def ops(self) -> SetOps: ...
    def ordinal(self, entity_type: str, name: str) -> int | None: ...
    def mentions(self, entity_type: str, name: str) -> int: ...
    def population(self, entity_type: str) -> Any: ...
    def next_ordinal(self, entity_type: str) -> int: ...
    def subj_rows(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                  subj_ords: Iterable[int] | None = None) -> dict[int, Row]: ...
    def subj_union(self, obj_type: str, relation: str, subj_type: str, subj_pred: str,
                   subj_ords: Iterable[int]) -> Row: ...


_NO_ROW = Row(frozenset(), False)           # sentinel: asked for, not stored


def components(deps: Mapping[K, Iterable[K]], roots: Iterable[K]
               ) -> list[tuple[tuple[K, ...], bool]]:
    """The strongly connected components ``roots`` reach, each after everything it reads, as
    ``(keys, is it a cycle)``. Tarjan's algorithm on an explicit stack: a long chain must not
    hit the interpreter's recursion limit."""
    index: dict[K, int] = {}
    low: dict[K, int] = {}
    open_: list[K] = []
    is_open: set[K] = set()
    out: list[tuple[tuple[K, ...], bool]] = []
    for root in roots:
        if root in index:
            continue
        index[root] = low[root] = len(index)
        open_.append(root)
        is_open.add(root)
        work = [(root, iter(deps[root]))]
        while work:
            key, todo = work[-1]
            dep = next(todo, None)
            if dep is None:
                work.pop()
                if work:
                    caller = work[-1][0]
                    low[caller] = min(low[caller], low[key])
                if low[key] == index[key]:
                    members: list[K] = []           # the deepest first: fewer rounds
                    while not members or members[-1] != key:
                        members.append(open_.pop())
                        is_open.discard(members[-1])
                    out.append((tuple(members), len(members) > 1 or key in deps[key]))
            elif dep not in index:
                index[dep] = low[dep] = len(index)
                open_.append(dep)
                is_open.add(dep)
                work.append((dep, iter(deps[dep])))
            elif dep in is_open:
                low[key] = min(low[key], index[dep])
    return out


class Plan:
    """What the evaluator needs of the schema: computed once per engine, no tuple data."""

    def __init__(self, ast) -> None:
        self.ast = ast
        # (T, ts) -> {parent type: does the tupleset allow the star parent ``P:*``}
        self._parents: dict[RelKey, dict[str, bool]] = {}
        self.deps: dict[RelKey, tuple[RelKey, ...]] = {
            key: tuple(sorted(self._deps_of(key[0], expr))) for key, expr in ast.items()}
        #: strongly connected components, dependencies first: (keys, is recursive)
        self.components = components(self.deps, sorted(ast))
        #: the ``Direct`` / ``Computed`` / ``TTU`` nodes of each relation
        self.leaves: dict[RelKey, list[Any]] = {}
        #: the relations whose stored rows it reads
        self.reads: dict[RelKey, tuple[str, ...]] = {}
        self._has_operator: set[RelKey] = set()         # an ``and`` or a ``but not``
        self._plain: dict[RelKey, bool] = {}
        self._allowed: dict[int, frozenset[tuple[str, str, bool]]] = {}
        for key, expr in ast.items():
            self._read_leaves(key, expr)
        #: the row families whose rows are unioned over ONE member set only
        self.one_source = self._one_source()
        #: each relation with those it takes in by name (``Computed``) on the same object
        self.same_object: dict[RelKey, tuple[str, ...]] = {
            key: self._same_object(key) for key in ast}
        steps = {key: self._to_own_type(key) for key in ast}
        #: the relations that lead up a tree: (its tuplesets, the relations asked of a parent),
        #: where the parent, of the same type, asks ITS parent in the same way
        self.climbs: dict[RelKey, tuple[tuple[str, ...], tuple[str, ...]]] = {}
        for key, by in steps.items():
            again = [(ts, target) for ts, target in sorted(by)
                     if any(ts == other for other, _ in steps[(key[0], target)])]
            if again:
                self.climbs[key] = (tuple(sorted({ts for ts, _ in again})),
                                    tuple(sorted({target for _, target in again})))

    def _one_source(self) -> frozenset[Family]:
        """A family that two member sets read (two targets ``from`` one tupleset) is left out:
        its rows are kept one by one, so that each is read once."""
        sources: dict[Family, set[RelKey]] = {}
        for (t, relation), leaves in self.leaves.items():
            for n in leaves:
                if isinstance(n, TTU):
                    for p in self.parent_types(t, n.tupleset_rel):
                        sources.setdefault((t, n.tupleset_rel, p, '...'), set()).add(
                            (p, n.target_rel))
                elif isinstance(n, Direct):
                    for r in n.restrictions:
                        if r.predicate != '...' and not r.wildcard:
                            sources.setdefault((t, relation, r.type, r.predicate), set()).add(
                                (r.type, r.predicate))
        return frozenset(f for f, read_by in sources.items() if len(read_by) == 1)

    def _same_object(self, key: RelKey) -> tuple[str, ...]:
        seen: dict[str, None] = {}
        stack = [key[1]]
        while stack:
            relation = stack.pop()
            if relation not in seen:
                seen[relation] = None
                stack += [n.relation for n in self.leaves[(key[0], relation)]
                          if isinstance(n, Computed)]
        return tuple(seen)

    def _to_own_type(self, key: RelKey) -> set[tuple[str, str]]:
        """``(tupleset, target)`` of every ``from`` on the object that can lead to an object of
        its own type."""
        t = key[0]
        return {(n.tupleset_rel, n.target_rel) for relation in self.same_object[key]
                for n in self.leaves[(t, relation)] if isinstance(n, TTU)
                and t in self.parent_types(t, n.tupleset_rel) and (t, n.target_rel) in self.ast}

    def _read_leaves(self, key: RelKey, expr) -> None:
        leaves = self.leaves[key] = []
        stack = [expr]
        while stack:
            node = stack.pop()
            if isinstance(node, Union):
                stack.extend(node.children)
            elif isinstance(node, Intersection):
                self._has_operator.add(key)
                stack.extend(node.children)
            elif isinstance(node, Exclusion):
                self._has_operator.add(key)
                stack += [node.base, node.subtract]
            else:
                leaves.append(node)
                if isinstance(node, Direct):
                    self._allowed[id(node)] = frozenset(
                        (r.type, r.predicate, r.wildcard) for r in node.restrictions)
        self.reads[key] = tuple(sorted(
            {key[1] for n in leaves if isinstance(n, Direct)}
            | {n.tupleset_rel for n in leaves if isinstance(n, TTU)}))

    def allowed(self, direct: Direct) -> frozenset[tuple[str, str, bool]]:
        """The ``(type, predicate, is a wildcard)`` restrictions of a node of this schema."""
        return self._allowed[id(direct)]

    def is_plain(self, key: RelKey) -> bool:
        """Whether nothing the relation reads has an ``and`` or a ``but not``."""
        got = self._plain.get(key)
        if got is None:
            got = self._plain[key] = not (self.needed([key]) & self._has_operator)
        return got

    def parent_types(self, obj_type: str, tupleset: str) -> dict[str, bool]:
        got = self._parents.get((obj_type, tupleset))
        if got is None:
            got = {}
            # a tupleset is a Direct or a union of Directs over bare types (TK106, TK108)
            stack = [self.ast[(obj_type, tupleset)]]
            while stack:
                node = stack.pop()
                if isinstance(node, Union):
                    stack.extend(node.children)
                elif isinstance(node, Direct):
                    for r in node.restrictions:
                        got[r.type] = got.get(r.type, False) or r.wildcard
                else:
                    raise TypeError(f'tupleset {obj_type}#{tupleset} is not direct-only')
            self._parents[(obj_type, tupleset)] = got
        return got

    def _deps_of(self, obj_type: str, expr) -> set[RelKey]:
        out: set[RelKey] = set()
        stack = [expr]
        while stack:
            node = stack.pop()
            if isinstance(node, (Union, Intersection)):
                stack.extend(node.children)
            elif isinstance(node, Exclusion):
                stack += [node.base, node.subtract]
            elif isinstance(node, Direct):
                out |= {(r.type, r.predicate) for r in node.restrictions
                        if r.predicate != '...'}
            elif isinstance(node, Computed):
                out.add((obj_type, node.relation))
            elif isinstance(node, TTU):
                # a parent type that does not declare the target contributes nothing
                out |= {(p, node.target_rel)
                        for p in self.parent_types(obj_type, node.tupleset_rel)
                        if (p, node.target_rel) in self.ast}
            else:
                raise TypeError(f'unknown AST node {node!r}')
        return out

    def needed(self, targets) -> set[RelKey]:
        """``targets`` and every relation key they read, transitively."""
        seen: set[RelKey] = set()
        stack = list(targets)
        while stack:
            key = stack.pop()
            if key not in seen:
                seen.add(key)
                stack.extend(self.deps[key])
        return seen


class _Image:
    """The running union of one row family over a growing member set."""
    __slots__ = ('done', 'objects', 'star')

    def __init__(self, ops) -> None:
        self.done = ops.new()           # members whose rows are already in ``objects``
        self.objects = ops.new()
        self.star = False


class Evaluation:
    """One subject, one read. ``run(targets)`` fills ``F`` for them and what they read."""

    def __init__(self, store: SubjectView, plan: Plan, s_pred: str, s_type: str,
                 s_name: str) -> None:
        self.store = store
        self.plan = plan
        self.ops = store.ops
        self.s_type, self.s_name, self.s_pred = s_type, s_name, s_pred
        self.F: dict[RelKey, MemberSet] = {}
        self._rows: dict[Family, dict[int, Row]] = {}
        self._scanned: set[Family] = set()
        self._images: dict[tuple[Family, RelKey], _Image] = {}
        self._universe: dict[str, Any] = {}
        self._next: dict[str, int] = {}
        #: the subject's stored ordinal; None if it was never mentioned
        self.s_ord = store.ordinal(s_type, s_name)
        #: for a concrete userset subject ``T:o#p``: the ordinal of ``o`` (maybe ``VIRTUAL``)
        self.own: int | None = None
        self.own_is_virtual = False
        self.own_is_mentioned = True
        if s_pred != '...' and s_name != '*':
            self.own_is_mentioned = store.mentions(s_type, s_name) > 0
            self.own_is_virtual = self.s_ord is None
            self.own = VIRTUAL if self.s_ord is None else self.s_ord

    # -- populations ----------------------------------------------------- #

    def _next_ordinal(self, t: str) -> int:
        if t not in self._next:
            self._next[t] = self.store.next_ordinal(t)
        return self._next[t]

    def universe(self, shape: tuple[str, str]):
        """The known objects of a type (see the module docstring). Read only when a star is
        in play: it is a scan of the type's entity rows."""
        t = shape[0]
        got = self._universe.get(t)
        if got is None:
            got = self.store.population(t)
            if self.own is not None and t == self.s_type:
                got.add(self.own)
            self._universe[t] = got
        return got

    def members(self, key: RelKey):
        """``F[key]`` as a plain set over the known objects. READ ONLY for the caller."""
        m = self.F.get(key)
        if m is None:
            return self.ops.new()       # an undeclared TTU target on this parent type
        if not m.stars:
            return m.pos
        out = self.ops.new(self.universe((key[0], '...')))
        out -= m.neg
        out |= m.pos
        return out

    def mentioned(self, key: RelKey):
        """``members(key)`` without a ghost own object: the possible witnesses."""
        got = self.members(key)
        if key[0] == self.s_type and not self.own_is_mentioned and self.own in got:
            got = self.ops.new(got)
            got.discard(self.own)
        return got

    # -- rows ------------------------------------------------------------ #

    def _fetch(self, fam: Family, wanted) -> dict[int, Row]:
        """The rows of ``fam`` bound to ``wanted`` (a superset may come back). Each stored
        row is read at most twice per evaluation, once if no range scan happens."""
        have = self._rows.setdefault(fam, {})
        if fam in self._scanned:
            return have
        missing = [i for i in wanted if i not in have]
        if not missing:
            return have
        if self._scans(fam, len(missing)):
            have.update(self.store.subj_rows(*fam))
            self._scanned.add(fam)
        else:
            have.update(self.store.subj_rows(*fam, missing))
            for i in missing:           # remember an absent row, so it is not asked again
                have.setdefault(i, _NO_ROW)
        return have

    def _scans(self, fam: Family, wanted: int) -> bool:
        return wanted >= _SCAN_MIN and wanted >= _SCAN_FRACTION * self._next_ordinal(fam[2])

    def _unions(self, fam: Family, wanted: int) -> bool:
        """Whether the image of ``fam`` may read ``wanted`` rows as one union. It may not when
        another reader wants the rows one by one (a second member set, or the subject's own
        bare grant in ``_direct``) or when they are scanned: those keep ``_fetch``'s rows. A
        view in memory is always read as a union: a second reader costs it nothing."""
        if self.store.in_memory:
            return True
        return (fam in self.plan.one_source and fam not in self._scanned
                and not (fam[3] == '...' and (fam[2], fam[3]) == (self.s_type, self.s_pred))
                and not self._scans(fam, wanted))

    def _row(self, fam: Family, ordinal: int) -> MemberSet:
        row = self._fetch(fam, (ordinal,)).get(ordinal, _NO_ROW)
        return self._as_set(fam[0], row.bitmap, row.star)

    def _as_set(self, obj_type: str, objects, star: bool) -> MemberSet:
        stars = frozenset(((obj_type, '...'),)) if star else frozenset()
        return MemberSet(self.ops.freeze(objects), stars, self.ops.freeze())

    def _image(self, fam: Family, source: RelKey) -> MemberSet:
        """Union of ``fam``'s rows over the members of ``source``, reading only the rows of
        members not seen in an earlier round of the fixpoint."""
        image = self._images.get((fam, source))
        if image is None:
            image = self._images[(fam, source)] = _Image(self.ops)
        now = self.members(source)
        if image.done - now:
            raise RuntimeError(f'{source[0]}#{source[1]} shrank during a fixpoint: the '
                               f'schema recursion is not monotone')
        fresh = now - image.done
        if fresh:
            if self._unions(fam, len(fresh)):
                got = self.store.subj_union(*fam, fresh)
                image.objects |= got.bitmap
                image.star = image.star or got.star
            else:
                rows = self._fetch(fam, fresh)
                for i in fresh:
                    row = rows.get(i, _NO_ROW)
                    if row is not _NO_ROW:
                        image.objects |= row.bitmap
                        image.star = image.star or row.star
            image.done |= fresh
        return self._as_set(fam[0], image.objects, image.star)

    # -- the schema's operators ------------------------------------------ #

    def _union(self, a: MemberSet, b: MemberSet) -> MemberSet:
        return ms.union(a, b, self.ops, self.universe)

    def _through(self, fam: Family, source: RelKey, *, concrete: bool,
                 star: bool) -> MemberSet:
        """The objects reached through ``source``: over the rows bound to its members
        (``concrete`` grants) and over the ``star`` row (``U:*#p`` grants, ``P:*``
        parents)."""
        out = ms.empty(self.ops)
        if concrete:
            out = self._union(out, self._image(fam, source))
        if star and ((self.s_type, self.s_pred) == source or self.mentioned(source)):
            out = self._union(out, self._row(fam, STAR))
        return out

    def _eval(self, expr, t: str, rel: str) -> MemberSet:
        if isinstance(expr, Union):
            out = ms.empty(self.ops)
            for child in expr.children:
                out = self._union(out, self._eval(child, t, rel))
            return out
        if isinstance(expr, Intersection):
            out = self._eval(expr.children[0], t, rel)
            for child in expr.children[1:]:
                if not out.pos and not out.stars:
                    break                                       # empty stays empty
                out = ms.intersect(out, self._eval(child, t, rel), self.ops, self.universe)
            return out
        if isinstance(expr, Exclusion):
            base = self._eval(expr.base, t, rel)
            if not base.pos and not base.stars:
                return base
            return ms.subtract(base, self._eval(expr.subtract, t, rel), self.ops,
                               self.universe)
        if isinstance(expr, Direct):
            return self._direct(expr, t, rel)
        if isinstance(expr, Computed):
            return self.F[(t, expr.relation)]
        if isinstance(expr, TTU):
            out = ms.empty(self.ops)
            for p, star in self.plan.parent_types(t, expr.tupleset_rel).items():
                out = self._union(out, self._through(
                    (t, expr.tupleset_rel, p, '...'), (p, expr.target_rel),
                    concrete=True, star=star))
            return out
        raise TypeError(f'unknown AST node {expr!r}')

    def _direct(self, direct: Direct, t: str, rel: str) -> MemberSet:
        out = ms.empty(self.ops)
        for r in direct.restrictions:
            fam = (t, rel, r.type, r.predicate)
            if r.predicate != '...':
                out = self._union(out, self._through(
                    fam, (r.type, r.predicate), concrete=not r.wildcard, star=r.wildcard))
            elif (self.s_type, self.s_pred) == (r.type, '...'):
                if r.wildcard:
                    out = self._union(out, self._row(fam, STAR))
                elif self.s_name != '*' and self.s_ord is not None:
                    out = self._union(out, self._row(fam, self.s_ord))
        return out

    # -- evaluation in dependency order ---------------------------------- #

    def _step(self, key: RelKey) -> MemberSet:
        out = self._eval(self.plan.ast[key], *key)
        if self.own is not None and key == (self.s_type, self.s_pred):
            # OpenFGA's implicit userset self-relation (TK138), outside the rewrite: no
            # ``and`` can block it and no ``but not`` can remove it.
            out = self._union(out, ms.singleton_entity(self.own, self.ops))
        return out

    def run(self, targets) -> dict[RelKey, MemberSet]:
        needed = self.plan.needed(targets)
        for keys, recursive in self.plan.components:
            if keys[0] not in needed:       # a component is needed whole or not at all
                continue
            if not recursive:
                self.F[keys[0]] = self._step(keys[0])
                continue
            for key in keys:
                self.F[key] = ms.empty(self.ops)
            changed = True
            while changed:
                changed = False
                for key in keys:
                    new = self._step(key)
                    if new != self.F[key]:
                        self.F[key] = new
                        changed = True
        return self.F


class LookupAnswer(NamedTuple):
    """``lookup`` in ordinals: the engine turns it into a ``SetLookupResult``."""
    sets: dict[RelKey, MemberSet]
    #: ``(type, VIRTUAL)`` if the subject's own object is a virtual one, else None
    virtual: tuple[str, int] | None


class Evaluator:
    """The subject-bound reads of one engine. Arguments are validated by the engine;
    ``s_pred`` is ``'...'`` for a bare subject. Reads its ``SubjectView`` only."""

    def __init__(self, store: SubjectView, plan: Plan) -> None:
        self.store = store
        self.plan = plan

    def check(self, s_pred: str, s_type: str, s_name: str, relation: str, o_type: str,
              o_name: str) -> bool:
        ev = Evaluation(self.store, self.plan, s_pred, s_type, s_name)
        got = ev.run([(o_type, relation)])[(o_type, relation)]
        star = (o_type, '...') in got.stars
        if o_name == '*':
            return star
        ordinal: int | None
        if ev.own is not None and (o_type, o_name) == (s_type, s_name):
            ordinal = ev.own
        else:
            ordinal = self.store.ordinal(o_type, o_name)
        if ordinal is None:
            return star                     # a ghost object answers as ``T:*`` does
        return got.contains_entity(ordinal, o_type)

    def lookup(self, s_pred: str, s_type: str, s_name: str,
               targets: Iterable[RelKey] | None = None) -> LookupAnswer:
        """``targets``: the relation keys to answer for (default: all). Nothing they do not
        read is evaluated, and only they are in the answer."""
        ev = Evaluation(self.store, self.plan, s_pred, s_type, s_name)
        wanted = self.plan.ast if targets is None else list(targets)
        got = ev.run(wanted)
        sets = {key: got[key] for key in wanted}
        virtual = ((s_type, ev.own) if ev.own is not None and ev.own_is_virtual else None)
        return LookupAnswer(sets, virtual)

    def lookup_ordinals(self, s_pred: str, s_type: str, s_name: str, object_type: str,
                        relation: str):
        """A fresh mutable set of the ordinals of MENTIONED objects (a star is expanded
        over them)."""
        ev = Evaluation(self.store, self.plan, s_pred, s_type, s_name)
        key = (object_type, relation)
        ev.run([key])
        return self.store.ops.new(ev.mentioned(key))
