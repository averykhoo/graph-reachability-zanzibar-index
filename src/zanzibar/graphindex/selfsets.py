"""Which objects a userset ``T:x#p`` has a derived relation on, worked out as SETS.

For the relations where OpenFGA's userset self-relation can change the stored answer on other
objects, ``lookup`` asks here once per relation instead of ``check`` once per object. The
compiled plan is applied to sets of object names: union, intersection, difference, and for
``from`` and userset grants the children of the members of the set below. Invariant: the set
for ``(type, relation)`` holds exactly the names ``n`` for which the reflexive ``check`` on
``type:n`` is True. The leaf rules are those of ``processor._EvalContext``.
"""
# Provenance: TK-384; docs/evidence/tk384-organization-lookup-2026-12-31/README.md.

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from pyroaring import BitMap

from zanzibar.schema.boolean import (PClosureLeaf, PDerivedComputed, PDerivedUserset,
                                     PExclusion, PIntersection, PUnion)

from . import pairreads

if TYPE_CHECKING:   # wildcard imports this module
    from .wildcard import WildcardIndex

Key = tuple[str, str]                               # (object type, relation)
NodeKey = tuple[str, str, str, str]                 # (predicate, type, name, wildcard)


class SelfSets:
    """The sets for one concrete userset subject, each read and worked out once. Only reads;
    the caller holds the position of the index still (``WildcardIndex._read_once``)."""

    def __init__(self, widx: WildcardIndex, s_pred: str, s_type: str, s_name: str):
        self.widx, self.s_pred, self.s_type, self.s_name = widx, s_pred, s_type, s_name
        self.subject = (s_pred, s_type, s_name)
        self.compiled = widx._read_processor().compiled
        self.session, self.store = widx.idx.session, widx.idx.store_id
        self._sets: dict[Key, set[str]] = {}
        self._reach: dict[int, BitMap] = {}
        self._own: dict[Key, bool] = {}
        self._mine: BitMap | None = None                    # ids the subject reaches
        self._granted: BitMap | None = None                 # ids the residues give it
        self._mentioned: bool | None = None                 # a tuple names its own object

    def objects(self, t: str, rel: str) -> set[str]:
        """The names of the ``t`` objects the subject has ``rel`` on, its own among them where
        it IS that userset. Not to be changed."""
        key = t, rel
        got = self._sets.get(key)
        if got is not None:
            return got
        if key not in self.compiled.tainted:
            got = self._sets[key] = self._closure(t, rel)
        elif not self._far(key):
            got = self._sets[key] = self._patched(key, self._residue_names(key))
        elif self.compiled.plans[key].scc is None:
            got = self._sets[key] = self._patched(key, self._evaluate(key))
        else:
            self._solve(self.compiled.sccs[self.compiled.plans[key].scc])
            got = self._sets[key]
        return got

    def _far(self, key: Key) -> bool:
        return self.widx._moved(self.s_pred, self.s_type, *key, own_object=False)

    def _solve(self, members) -> None:
        """A recursive component: from empty sets, evaluate until nothing is added. Nothing
        under a ``but not`` is in its own component, so the sets only grow."""
        far = [k for k in members if self._far(k)]
        for key in far:
            self._sets[key] = set()
        for key in members:
            if key not in far:
                self.objects(*key)
        grew = True
        while grew:
            grew = False
            for key in far:
                new = self._patched(key, self._evaluate(key))
                if not new <= self._sets[key]:
                    self._sets[key] = self._sets[key] | new
                    grew = True

    def _patched(self, key: Key, names: set[str]) -> set[str]:
        """``names`` with the subject's own object decided by ``check``: there the
        self-relation can change a key that it changes nowhere else."""
        t, rel = key
        if t != self.s_type:
            return names
        own = self._own.get(key)
        if own is None:
            own = self._own[key] = self.widx.check(self.s_pred, self.s_type, self.s_name,
                                                   rel, t, self.s_name)
        return names | {self.s_name} if own else names - {self.s_name}

    # -- the plan --

    def _evaluate(self, key: Key) -> set[str]:
        return self._node(key[0], self.compiled.plans[key].tree)

    def _node(self, t: str, node) -> set[str]:
        if isinstance(node, PUnion):
            return set().union(*(self._node(t, c) for c in node.children))
        if isinstance(node, PIntersection):
            out = self._node(t, node.children[0])
            for child in node.children[1:]:
                if not out:
                    break
                out = out & self._node(t, child)
            return out
        if isinstance(node, PExclusion):
            out = self._node(t, node.base)
            return out - self._node(t, node.subtract) if out else out
        if isinstance(node, PClosureLeaf):
            return self._closure(t, node.predicate)
        if isinstance(node, PDerivedComputed):
            return self.objects(t, node.relation)
        if isinstance(node, PDerivedUserset):
            st, sp = node.subject_type, node.subject_predicate
            held = self.objects(st, sp)
            return self._children([(sp, st, x, '') for x in held], t, node.predicate)
        # ``target from tupleset``: the children of the parents that hold the target (the
        # subject's own ``T:x`` among them where it is that userset).
        keys: list[NodeKey] = []
        for pt in node.parent_types:
            held = self.objects(pt, node.target_rel)
            keys += [('...', pt, y, '') for y in held]
            if self._star_holds(pt, node.target_rel, held):
                keys.append(('...', pt, '*', 'any'))
        return self._children(keys, t, node.tupleset_rel)

    def _star_holds(self, pt: str, target: str, held: set[str]) -> bool:
        """Does a stored ``pt:*`` parent hold ``target``, whose holders are ``held``? As
        ``check`` has it (``_EvalContext.ttu_check``): always for a userset of the subject's
        own shape, else only through an instance, a name that has a node. The subject's own
        name can be in ``held`` and have none; every other name was read from a node."""
        if (pt, target) == (self.s_type, self.s_pred):
            return True
        if pt != self.s_type or self.s_name not in held:
            return bool(held)
        if len(held) > 1:
            return True
        if self._mentioned is None:                         # one query, however often asked
            self._mentioned = bool(self.widx._entity_nodes(pt, self.s_name))
        return self._mentioned

    # -- the rows --

    def _reached(self, node_ids: Iterable[int]) -> BitMap:
        """What any of these nodes reaches. Those not read before are read together."""
        want = list(node_ids)
        new = sorted({i for i in want if i not in self._reach})
        if new:
            self._reach.update(pairreads.objects_of_each(self.session, self.store, new))
        return BitMap().union(*(self._reach[i] for i in want))

    def _names(self, ids: BitMap, t: str, rel: str) -> set[str]:
        """The names of those ``ids`` that are concrete ``(t, rel)`` nodes."""
        if ids:
            ids = pairreads.of_family(self.session, self.store, ids, t, rel)
        if not ids:
            return set()
        names, gone = pairreads.names_of(self.session, self.store, ids, t, rel)
        if gone:
            raise self.widx._stale_ids()
        return names

    def _children(self, parents: list[NodeKey], t: str, rel: str) -> set[str]:
        """The names of the ``(t, rel)`` nodes these nodes reach: for a userset storage leaf
        and for a tupleset, the objects that hold one of them in a stored tuple."""
        if not parents:
            return set()
        ids = self._reached(self.widx.idx.resolve_node_ids(parents).values())
        return self._names(ids, t, rel)

    def _closure(self, t: str, rel: str) -> set[str]:
        """An ordinary relation or leaf: what the subject's own nodes reach (the probes of
        ``WildcardIndex._check_internal``), and its own object if the self-relation puts it
        there."""
        if self._mine is None:
            self._mine = self._reached(
                self.widx._self_nodes(self.s_pred, self.s_type, self.s_name))
        out = self._names(self._mine, t, rel)
        if t == self.s_type and rel in self.widx._seed_index.get((self.s_type, self.s_pred), ()):
            out = out | {self.s_name}
        return out

    def _residue_names(self, key: Key) -> set[str]:
        """The stored answer of a derived relation."""
        if self._granted is None:
            self._granted = pairreads.residue_grants(self.session, self.store,
                                                     (self.s_type, self.s_pred, self.s_name))
        return self._names(self._granted, *key)
