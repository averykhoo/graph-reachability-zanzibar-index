"""Where OpenFGA's userset self-relation can change the stored answer of an ``and`` / ``but not``
relation, found from the schema alone.

``UsersetMoves`` answers, for a userset shape ``(T, p)`` and a relation ``(T2, r)``: can
``T:o#p`` get a different answer because ``T:o#p`` is a member of itself? Invariant: it may say
yes too often, never too seldom (a missed yes can let an excluded group through).
"""
# Provenance: TK-356; the repaired analysis and its evidence:
# docs/evidence/tk356-stored-group-answers-2026-12-27/check/README.md.
from .syntax import Computed, Exclusion, Expr, Intersection, SchemaAST, TTU, Union, _iter_directs

Key = tuple[str, str]                   # (object type, relation)

_OWN = 1            # differs on the subject's own object
_FAR = 2            # can differ on any object


class UsersetMoves:
    """The keys the self-relation can move, per userset shape; each shape is worked out once."""

    def __init__(self, ast: SchemaAST):
        self._ast = dict(ast)
        self._parents = {
            key: tuple(sorted({r.type for d in _iter_directs(e) for r in d.restrictions}))
            for key, e in self._ast.items()}
        readers: dict[Key, set[Key]] = {}
        for (t, rel), expr in self._ast.items():
            for ref in self._refs(expr, t):
                readers.setdefault(ref, set()).add((t, rel))
        self._readers = readers
        self._shapes: dict[Key, dict[Key, int]] = {}

    def moved(self, s_type: str, s_pred: str, o_type: str, relation: str, *,
              own_object: bool) -> bool:
        """Must ``T:x#p`` be evaluated on ``(o_type, relation)``, not read as stored?
        ``own_object``: the object asked about is ``T:x`` itself. A shape the schema does not
        declare is always evaluated."""
        shape = (s_type, s_pred)
        if shape not in self._ast:
            return True
        flags = self._of(shape).get((o_type, relation), 0)
        return bool(flags) if own_object else bool(flags & _FAR)

    def _refs(self, expr: Expr, at: str):
        """Every key ``expr``, on an object of type ``at``, reads."""
        if isinstance(expr, (Union, Intersection)):
            for child in expr.children:
                yield from self._refs(child, at)
        elif isinstance(expr, Exclusion):
            yield from self._refs(expr.base, at)
            yield from self._refs(expr.subtract, at)
        elif isinstance(expr, Computed):
            yield at, expr.relation
        elif isinstance(expr, TTU):
            for parent in self._parents.get((at, expr.tupleset_rel), ()):
                yield parent, expr.target_rel
        else:
            for r in expr.restrictions:
                if r.predicate != '...':
                    yield r.type, r.predicate

    def _can_hold(self, expr: Expr, at: str, possible: set[Key]) -> bool:
        """Can a subject whose possible memberships are ``possible`` satisfy ``expr`` at all?"""
        if isinstance(expr, Union):
            return any(self._can_hold(c, at, possible) for c in expr.children)
        if isinstance(expr, Intersection):
            return all(self._can_hold(c, at, possible) for c in expr.children)
        if isinstance(expr, Exclusion):
            return self._can_hold(expr.base, at, possible)
        return any(ref in possible for ref in self._refs(expr, at))

    def _travels(self, ref: Key, shape: Key, flags: int) -> bool:
        """Does a difference at ``ref`` reach a reader that names an object?"""
        return ref != shape or bool(flags & _FAR)

    def _of(self, shape: Key) -> dict[Key, int]:
        done = self._shapes.get(shape)
        if done is None:
            done = self._shapes[shape] = self._work_out(shape)
        return done

    def _work_out(self, shape: Key) -> dict[Key, int]:
        # Every key a subject of this shape could belong to, on any data (a least fixpoint).
        possible = {shape}
        todo = list(self._readers.get(shape, ()))
        while todo:
            key = todo.pop()
            if key not in possible and self._can_hold(self._ast[key], key[0], possible):
                possible.add(key)
                todo += self._readers.get(key, ())

        flags: dict[Key, int] = {shape: _OWN}

        def moves(expr: Expr, at: str) -> int:
            if isinstance(expr, Computed):
                return flags.get((at, expr.relation), 0)
            if isinstance(expr, Union):
                out = 0
                for c in expr.children:
                    out |= moves(c, at)
                return out
            if isinstance(expr, (Intersection, Exclusion)):
                if not self._can_hold(expr, at, possible):
                    return 0
                out = 0
                for c in (expr.children if isinstance(expr, Intersection)
                          else (expr.base, expr.subtract)):
                    out |= moves(c, at)
                return out
            # A grant or a parent names another object. One that names the subject itself is
            # true with and without the rule, so the shape's own key counts only once it has
            # moved on some other object.
            for ref in self._refs(expr, at):
                got = flags.get(ref, 0)
                if got and self._travels(ref, shape, got):
                    return _FAR
            return 0

        todo = list(self._readers.get(shape, ()))
        while todo:
            key = todo.pop()
            old = flags.get(key, 0)
            new = old | moves(self._ast[key], key[0])
            if new != old:
                flags[key] = new
                todo += self._readers.get(key, ())
        return flags
