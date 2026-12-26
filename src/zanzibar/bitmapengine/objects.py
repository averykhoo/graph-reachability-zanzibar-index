"""
The object-bound, set-at-a-time evaluator: ``check``, ``check_many`` and "who can".

One read fixes an OBJECT KEY ``(T, o, r)``: relation ``r`` on object ``o`` of type ``T``. Its
CONE is every object key its answer depends on: other relations of ``o``, the usersets stored
on it, its parents, and so on. The cone is walked breadth first from object to object. A step
reads everything its objects need (their ``zanzibar_bm_obj`` rows, plus those of ``T:*``) in one
statement, or a few when they are many; and when the objects are in a tree (the parents of a
page), the next step reads all that is above them at once, however deep. Then the cone is
evaluated component by component, dependencies first; a component that is a cycle in the data
is iterated from empty until nothing changes. Recursion through ``but not`` is refused at
parse, so that is the least fixpoint.

Two kinds of value go through the same walk (``_Subjects``, ``_Truth``):

* the SUBJECTS of a key, for ``members``: per subject shape ``(type, predicate)`` a ``Part``;
* one TRUTH VALUE per key, for a fixed subject, for ``check``.

A ``Part`` is the listed ordinals, or, once a wildcard covers the shape, everything EXCEPT the
listed ordinals. The two forms are closed under ``or`` / ``and`` / ``but not``, so ``user:*``
never costs a read of the users. A subject no tuple mentions answers as ``U:*`` does, which is
what the second form says of it.

Ordinals
--------
An object no tuple mentions has no rows of its own, so it answers as ``T:*`` does, with one
exception: the implicit self-relation makes ``T:o#r`` a member of ``(T, o, r)``. Where that can
matter, ``o`` goes by ``VIRTUAL``, which is never allocated; elsewhere by ``STAR``.
A wildcard userset ``[U:*#p]`` and a star parent ``U:*`` stand for every MENTIONED object of
``U``: an object nobody mentions is no witness of its own existence.

The userset ``P:p#target`` that ``target from ts`` reaches on a parent type which does not
declare ``target`` is left out: it has no members, and every read refuses to name it. So every
shape in an answer is one ``check`` takes back as a subject.

Limits: every read evaluates from scratch. A read is many statements, and beside a concurrent
writer it answers from ONE state only when they share a snapshot: give ``BitmapView`` the session
that ``zanzibar.store.source.snapshot_read`` yields.
"""
# Provenance: TK-332, docs/tk332-finish-plan-2026-12-23.md D8 (the shape its probe P1 ran), with
# the listed / all-but-listed form in place of the probe's bitmap over the known ordinals. The
# pointwise rule each leaf transposes is tests/oracle.py::Oracle.check. ``disagreements`` is BI3.
# One statement per step, and what was tried and left out: docs/roaring-faster-check-2026-12-24.md.

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import Any, NamedTuple

from zanzibar.schema import TTU, Computed, Direct, Exclusion, Intersection, Union
from zanzibar.setengine import evaluator as ev_mod
from zanzibar.setengine.evaluator import Evaluation, Plan, RelKey, components
from .models import STAR, VIRTUAL
from .storage import OBJ, Arm, BitmapView, Row, Shapes

Key = tuple[str, int, str]                  # (type, ordinal, relation)
Shape = tuple[str, str]                     # (type, predicate); '...' for a bare entity
_SubjectKey = tuple[str, str, int]          # (type, predicate, ordinal)
Request = tuple[str, str, str, str, str, str]   # check's six parts, the predicate normalised


class Part(NamedTuple):
    """The members of one subject shape: ``ids``, or with ``star`` everything but ``ids``."""
    star: bool
    ids: Any                                # a FrozSet of ordinals


# What is wanted of more objects than this is not put in one statement with anything else:
# PostgreSQL runs a large UNION ALL with parallel workers, and starting them takes longer than
# the read.
_FEW = 50

Members = dict[Shape, Part]                 # a shape with no member is absent


class _Subjects:
    """Values are ``Members``: who has the relation."""

    def __init__(self, ops) -> None:
        self.ops = ops

    def own(self, key: Key) -> Members:
        return {} if key[1] == STAR else {
            (key[0], key[2]): Part(False, self.ops.freeze((key[1],)))}

    def stored(self, shape: Shape, ordinals) -> Members:
        return {shape: Part(False, ordinals)}

    def star(self, shape: Shape) -> Members:
        return {shape: Part(True, self.ops.freeze())}

    def union(self, values: Iterable[Members]) -> Members:
        listed: dict[Shape, Any] = {}
        missing: dict[Shape, Any] = {}      # of a starred shape: in none of its parts so far
        for value in values:
            for shape, (star, ids) in value.items():
                if not star:
                    if shape not in listed:
                        listed[shape] = self.ops.new()
                    listed[shape] |= ids
                elif shape in missing:
                    missing[shape] &= ids
                else:
                    missing[shape] = self.ops.new(ids)
        out = {}
        for shape, ids in listed.items():
            if shape in missing:
                missing[shape] -= ids
            elif ids:
                out[shape] = Part(False, self.ops.freeze(ids))
        for shape, ids in missing.items():
            out[shape] = Part(True, self.ops.freeze(ids))
        return out

    def _tidy(self, shape: Shape, star: bool, ids) -> Members:
        return {shape: Part(star, self.ops.freeze(ids))} if star or ids else {}

    def intersect(self, a: Members, b: Members) -> Members:
        out: Members = {}
        for shape in a.keys() & b.keys():
            (xs, x), (ys, y) = a[shape], b[shape]
            out |= self._tidy(shape, xs and ys,
                              x | y if xs and ys else y - x if xs else x - y if ys else x & y)
        return out

    def subtract(self, a: Members, b: Members) -> Members:
        out: Members = {}
        for shape, (xs, x) in a.items():
            if shape not in b:
                out[shape] = a[shape]
                continue
            ys, y = b[shape]
            out |= self._tidy(shape, xs and not ys,
                              y - x if xs and ys else x | y if xs else x & y if ys else x - y)
        return out


class _Truth:
    """Values are booleans: does ONE subject have the relation."""

    def __init__(self, shape: Shape, ordinal: int) -> None:
        self.shape = shape
        self.ordinal = ordinal                          # STAR, VIRTUAL or stored
        self.key = (shape[0], ordinal, shape[1])

    def own(self, key: Key) -> bool:
        return key == self.key and self.ordinal != STAR

    def stored(self, shape: Shape, ordinals) -> bool:
        return shape == self.shape and self.ordinal != STAR and self.ordinal in ordinals

    def star(self, shape: Shape) -> bool:
        return shape == self.shape

    def union(self, values: Iterable[bool]) -> bool:
        return any(values)

    def intersect(self, a: bool, b: bool) -> bool:
        return a and b

    def subtract(self, a: bool, b: bool) -> bool:
        return a and not b


class Cone:
    """The object keys some roots depend on, and the rows they read. No subject in it: one cone
    serves any number of subjects. Lives inside one read."""

    def __init__(self, view: BitmapView, plan: Plan) -> None:
        self.view = view
        self.plan = plan
        self.deps: dict[Key, tuple[Key, ...]] = {}
        self._rows: dict[RelKey, dict[int, dict[Shape, Row]]] = {}
        self._scanned: set[RelKey] = set()
        self._merged: dict[Key, dict[Shape, Row]] = {}
        self._instances: dict[str, list[int]] = {}
        self._size: dict[str, int] = {}
        self._tops: set[tuple[str, tuple[str, ...]]] = set()

    # -- rows ------------------------------------------------------------ #

    def instances(self, t: str) -> list[int]:
        """Every MENTIONED object of a type: what ``t:*`` stands for in a userset or a parent."""
        got = self._instances.get(t)
        if got is None:
            got = self._instances[t] = sorted(self.view.population(t))
        return got

    def _fetch(self, keys: Iterable[Key]) -> None:
        """The rows the keys read, and those of ``T:*``. One statement for everything, except
        what is wanted of more than ``_FEW`` objects: that is one of its own (several over 500
        objects), or a range scan of the relation when it is a good part of the type."""
        need: dict[RelKey, set[int]] = {}
        for t, o, rel in keys:
            for read in self.plan.reads[(t, rel)]:
                need.setdefault((t, read), {STAR}).add(o)
        # relations of a type that are wanted of the same objects go together
        arms: dict[tuple[str, tuple[int, ...]], list[str]] = {}
        for fam, ordinals in need.items():
            have = self._rows.setdefault(fam, {})
            if fam in self._scanned:
                continue
            missing = sorted(i for i in ordinals if i not in have and i != VIRTUAL)
            if not missing:
                continue
            for i in missing:
                have[i] = {}
            if self._is_scan(fam[0], len(missing)):
                self._scanned.add(fam)
                for (o, u, p), row in self.view._scan(
                        OBJ, {'obj_type': fam[0], 'relation': fam[1]}).items():
                    have.setdefault(o, {})[(u, p)] = row
            else:
                arms.setdefault((fam[0], tuple(missing)), []).append(fam[1])
        few: list[Arm] = []
        for (t, wanted), relations in arms.items():
            arm = (t, relations, wanted)
            if len(wanted) > _FEW:
                self._take(self.view.obj_many([arm]))
            else:
                few.append(arm)
        self._take(self.view.obj_many(few))

    def _take(self, got: dict[tuple[str, str, int], Shapes]) -> None:
        for (t, relation, o), shapes in got.items():
            self._rows[(t, relation)][o] = shapes

    def _ahead(self, frontier: Iterable[Key]) -> Iterator[Key]:
        """What the keys will ask of the objects above them in a tree of their own type, so that
        a deep tree is read in one step. It changes only WHEN rows are read: an answer still goes
        from parent to parent, by the rows, and what this did not foresee is read later."""
        for (t, rel), (tuplesets, targets) in self.plan.climbs.items():
            if (t, tuplesets[0]) in self._scanned:
                continue
            have = self._rows.get((t, tuplesets[0]), {})
            start = [o for of, o, r in frontier
                     if (of, r) == (t, rel) and o not in have and o != VIRTUAL]
            if start and (t, tuplesets) not in self._tops:
                above = self.view.ancestors(t, tuplesets, start)
                if not above:
                    self._tops.add((t, tuplesets))      # not worth asking again in this read
                yield from ((t, o, r) for target in targets
                            for r in self.plan.same_object[(t, target)] for o in above)

    def _is_scan(self, t: str, wanted: int) -> bool:
        if wanted < ev_mod._SCAN_MIN:
            return False
        if t not in self._size:
            self._size[t] = self.view.next_ordinal(t)
        return wanted >= ev_mod._SCAN_FRACTION * self._size[t]

    def rows(self, t: str, o: int, rel: str) -> dict[Shape, Row]:
        """What is stored on the object, by subject shape: its own rows and those of ``t:*``."""
        key = (t, o, rel)
        got = self._merged.get(key)
        if got is None:
            have = self._rows[(t, rel)]
            got = dict(have.get(STAR, {}))
            for shape, row in (have.get(o, {}) if o != STAR else {}).items():
                other = got.get(shape)
                got[shape] = row if other is None else Row(row.bitmap | other.bitmap,
                                                           row.star or other.star)
            self._merged[key] = got
        return got

    # -- the leaves ------------------------------------------------------ #

    def usersets(self, direct: Direct, key: Key) -> Iterator[Key]:
        """The keys whose members a ``Direct`` arm lets in."""
        allowed = self.plan.allowed(direct)
        for (u, p), row in self.rows(*key).items():
            if p == '...':
                continue
            if (u, p, False) in allowed:
                yield from ((u, i, p) for i in row.bitmap)
            if row.star and (u, p, True) in allowed:
                yield from ((u, i, p) for i in self.instances(u))

    def parents(self, ttu: TTU, key: Key) -> Iterator[Key]:
        for (p, _pred), row in self.rows(key[0], key[1], ttu.tupleset_rel).items():
            if (p, ttu.target_rel) not in self.plan.ast:
                continue
            yield from ((p, i, ttu.target_rel) for i in row.bitmap)
            if row.star:
                yield from ((p, i, ttu.target_rel) for i in self.instances(p))

    def granted(self, alg, leaf, key: Key) -> Iterator[Any]:
        """The values a leaf gets from its own rows, before any other key is asked. The grant
        to a stored userset ``U:u#p`` itself is not here: it is ``u``'s self-relation."""
        if isinstance(leaf, Direct):
            allowed = self.plan.allowed(leaf)
            for shape, row in self.rows(*key).items():
                if shape[1] == '...' and (*shape, False) in allowed and row.bitmap:
                    yield alg.stored(shape, row.bitmap)
                if row.star and (*shape, True) in allowed:
                    yield alg.star(shape)
        elif isinstance(leaf, TTU):
            for (p, _pred), row in self.rows(key[0], key[1], leaf.tupleset_rel).items():
                if row.star and (p, leaf.target_rel) in self.plan.ast:
                    yield alg.star((p, leaf.target_rel))

    # -- the walk -------------------------------------------------------- #

    def grow(self, roots: Iterable[Key], hit: _Truth | None = None) -> bool:
        """Walk everything ``roots`` depend on. With ``hit``: stop, and say True, as soon as a
        key's own rows let that subject in; right only where nothing can take it away again."""
        frontier = [k for k in dict.fromkeys(roots) if k not in self.deps]
        ahead: list[Key] = []                   # nothing at first: many objects have no parent
        while frontier:
            # with what they take in by name, so that one object is read once
            layer = [k for k in dict.fromkeys(
                (t, o, r) for t, o, rel in frontier for r in self.plan.same_object[(t, rel)])
                if k not in self.deps]
            self._fetch([*layer, *ahead])
            if hit is not None and any(
                    hit.own(k) or any(self.granted(hit, leaf, k))
                    for k in layer for leaf in self.plan.leaves[(k[0], k[2])]):
                return True
            found: dict[Key, None] = {}
            for key in layer:
                self.deps[key] = got = tuple(dict.fromkeys(self._reads(key)))
                found.update(dict.fromkeys(got))
            frontier = [k for k in found if k not in self.deps]
            ahead = list(self._ahead(frontier))
            if hit is None:
                # Walked now, so that what THEY name is read together too. One that is in fact not
                # above a root does no harm: ``evaluate`` starts at the roots. A ``hit`` on one
                # would, so there only the rows are read ahead.
                frontier = list(dict.fromkeys([*frontier, *(k for k in ahead if k not in self.deps)]))
        return False

    def _reads(self, key: Key) -> Iterator[Key]:
        t, o, rel = key
        for leaf in self.plan.leaves[(t, rel)]:
            if isinstance(leaf, Computed):
                yield (t, o, leaf.relation)
            elif isinstance(leaf, Direct):
                yield from self.usersets(leaf, key)
            else:
                yield from self.parents(leaf, key)

    # -- evaluation ------------------------------------------------------ #

    def evaluate(self, alg, roots: Iterable[Key]) -> dict[Key, Any]:
        """The value of every key the roots depend on, themselves included. ``grow`` first."""
        values: dict[Key, Any] = {}

        def step(key: Key):
            return alg.union((alg.own(key), self._eval(self.plan.ast[(key[0], key[2])], key,
                                                       alg, values)))

        for keys, recursive in components(self.deps, roots):
            if not recursive:
                values[keys[0]] = step(keys[0])
                continue
            for key in keys:
                values[key] = alg.union(())
            changed = True
            while changed:
                changed = False
                for key in keys:
                    new = step(key)
                    if new != values[key]:
                        values[key] = new
                        changed = True
        return values

    def _eval(self, expr, key: Key, alg, values: dict[Key, Any]):
        if isinstance(expr, Union):
            return alg.union(self._eval(child, key, alg, values) for child in expr.children)
        if isinstance(expr, Intersection):
            out = self._eval(expr.children[0], key, alg, values)
            for child in expr.children[1:]:
                if not out:
                    break                                       # empty stays empty
                out = alg.intersect(out, self._eval(child, key, alg, values))
            return out
        if isinstance(expr, Exclusion):
            base = self._eval(expr.base, key, alg, values)
            return base and alg.subtract(base, self._eval(expr.subtract, key, alg, values))
        if isinstance(expr, Computed):
            return values[(key[0], key[1], expr.relation)]

        def parts() -> Iterator[Any]:
            yield from self.granted(alg, expr, key)
            reads = self.usersets if isinstance(expr, Direct) else self.parents
            yield from (values[k] for k in reads(expr, key))
        return alg.union(parts())


class ObjectEvaluator:
    """The object-bound reads of one ``BitmapEngine``. Arguments are validated by the engine;
    a bare subject's predicate is ``'...'``. Reads the ``zanzibar_bm_*`` tables only."""

    def __init__(self, view: BitmapView, plan: Plan) -> None:
        self.view = view
        self.plan = plan

    def check_many(self, requests: Sequence[Request]) -> list[bool]:
        """One answer per request, in order, from one cone over all their objects."""
        names: dict[str, set[str]] = {}
        for _p, st, sn, _r, ot, on in requests:
            names.setdefault(st, set()).add(sn)
            names.setdefault(ot, set()).add(on)
        known = self.view.ordinals_of({t: of_type - {'*'} for t, of_type in names.items()})

        roots: list[Key] = []
        subjects: dict[_SubjectKey, list[int]] = {}
        for i, (sp, st, sn, rel, ot, on) in enumerate(requests):
            subject = STAR if sn == '*' else known.get((st, sn), VIRTUAL)
            # an object nobody mentions is told from ``ot:*`` by its own subject only
            other = VIRTUAL if (ot, on) == (st, sn) and on != '*' else STAR
            roots.append((ot, known.get((ot, on), other), rel))
            subjects.setdefault((st, sp, subject), []).append(i)

        cone = Cone(self.view, self.plan)
        if len(requests) == 1 and self.plan.is_plain((roots[0][0], roots[0][2])):
            ((st, sp, subject),) = subjects
            return [cone.grow(roots, _Truth((st, sp), subject))]
        cone.grow(roots)
        out = [False] * len(requests)
        for (st, sp, subject), asked in subjects.items():
            values = cone.evaluate(_Truth((st, sp), subject), [roots[i] for i in asked])
            for i in asked:
                out[i] = values[roots[i]]
        return out

    def members(self, relation: str, o_type: str, o_name: str) -> Members:
        """Everyone who has the relation on the object, by shape. The object's own ordinal is
        ``VIRTUAL`` in the answer when no tuple ever mentioned it."""
        ordinal = self.view.ordinal(o_type, o_name)
        root = (o_type, VIRTUAL if ordinal is None else ordinal, relation)
        cone = Cone(self.view, self.plan)
        cone.grow([root])
        return cone.evaluate(_Subjects(self.view.ops), [root])[root]

    def disagreements(self, sample: int, absent: str) -> tuple[int, list[str]]:
        """Ask the three ways of answering the same questions, and return how many were asked
        and where they differ: ``members`` and ``check`` here, and the subject-bound evaluator.

        Objects and subjects: the first and last ``sample`` mentioned ones of every type,
        ``T:*``, and ``absent``, a name no tuple mentions. They are compared at EVERY key of the
        cone, not at its roots only: a root can hide a key that is wrong."""
        types = sorted({t for t, _r in self.plan.ast}
                       | {r[0] for leaves in self.plan.leaves.values() for leaf in leaves
                          if isinstance(leaf, Direct) for r in self.plan.allowed(leaf)})
        picked: dict[str, dict[int, str]] = {}
        for t in types:
            all_ = sorted(self.view.population(t))
            picked[t] = {**self.view.names(t, all_[:sample] + all_[-sample:] if sample else ()),
                         STAR: '*', VIRTUAL: absent}
        cone = Cone(self.view, self.plan)
        cone.grow((t, o, rel) for t, rel in self.plan.ast for o in picked[t])
        members = cone.evaluate(_Subjects(self.view.ops), cone.deps)
        asked, wrong = 0, []
        for t in types:
            for pred in ['...', *sorted(r for of, r in self.plan.ast if of == t)]:
                for ordinal, name in picked[t].items():
                    truth = cone.evaluate(_Truth((t, pred), ordinal), cone.deps)
                    forward = Evaluation(self.view, self.plan, pred, t, name)
                    sets = forward.run(self.plan.ast)
                    for key, value in truth.items():
                        ot, o, rel = key
                        part = members[key].get((t, pred))
                        listed = part is not None and (
                            part.star if ordinal == STAR else (ordinal in part.ids) != part.star)
                        got = sets[(ot, rel)]
                        # no stand-in object other than the subject's own exists over there
                        bound = ((ot, '...') in got.stars if o == STAR or (o == VIRTUAL and ot != t)
                                 else got.contains_entity(o, ot))
                        asked += 1
                        if not value == listed == bound:
                            wrong.append(f'{t}:{name}#{pred} on {ot}:<{o}>#{rel}: check {value}, '
                                         f'members {listed}, subject-bound {bound}')
        return asked, wrong
