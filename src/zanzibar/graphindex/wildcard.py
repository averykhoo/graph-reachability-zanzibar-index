"""
WildcardIndex: the wildcard-aware facade over ReachabilityIndex.

It materialises the interior wildcard hops as real ref-counted edges (bridges) at
write time, so that check() stays O(1): at most four point lookups on the unique
edge index, independent of data size or nesting depth. Only the two hops touching
the literal query endpoints stay virtual, covered by fixed probes.

This layer does NOT commit; sessions/transactions remain the caller's job (mirrors
ReachabilityIndex). All errors raise; on cycle rejection the caller's rollback
restores consistency.
"""
# Provenance (moved out of the docstring, TK123 item 14): spec §6/§7; §3.1.

from __future__ import annotations

import copy
import functools
import json
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from types import EllipsisType
from typing import TYPE_CHECKING, Any

from pyroaring import BitMap
from sqlalchemy import (Integer, String, and_, bindparam, cast, func, literal_column, null, or_,
                        tuple_, union_all)
from sqlalchemy import select as _select
from sqlalchemy.exc import DBAPIError
from sqlmodel import col, select

from .cascade_mark import note_write as _note_cascade_owed
from . import checkreads, pairform, pairreads
from .core import DERIVED_FAMILIES, ReachabilityIndex, _ThreadFlag, one_state, persisted_id
from .invariants import InvariantViolation
from .models import DeltaOutbox, Edge, IndexGeneration, Node, ResidueRef, Residue
from .overlay import Overlay, opened
from zanzibar._autoflush import own_autoflush
from zanzibar._interrupt import poison_unless_owned
from zanzibar.bitmap_lookup import (BitmapLookup, Codec, IdSource, LibraryIds, OrdinalScope,
                                    require_id_source,
                                    resolve_lookup)
from zanzibar.schema.tuplestr import shape_filter
from zanzibar.schema import (AdmissionRejected, IndexResourceLimit, SchemaInfo,
                               norm_pred as _norm_pred,
                               validate_node_identifiers,
                               validate_write_identifiers)

if TYPE_CHECKING:   # processor imports this module at module level
    from .processor import DeltaProcessor


@dataclass
class LookupResult:
    """What ``lookup`` / ``lookup_reverse`` return (also via ``Store``).

    * ``node_ids``: ids of ``zanzibar.graphindex.Node`` rows in this store.
      ``Store.result_keys(result)`` turns them into ``(type, name, predicate)`` keys,
      ``predicate`` being the relation or ``"..."`` for a bare subject. Intermediate usersets
      (``group:eng#member``) are included. From ``lookup_reverse``, a userset in the result
      means the userset ITSELF is an allowed subject; it is not a claim about each member
      (under ``but not banned`` a banned member stays refused), so ask ``check`` about a
      member instead of expanding the userset.
    * ``markers``: wildcard grants as ``(type, predicate, variant)``. Variant ``"any"`` is
      subject-side: from ``lookup_reverse``, ``("user", "...", "any")`` means every user (a
      ``[user:*]`` tuple). Variant ``"all"`` is object-side and appears only with
      ``object_wildcard_shapes`` (an extension): from ``lookup``, ``("doc", "reader",
      "all")`` means reader of every doc (a ``doc:*`` tuple). An ``"all"`` marker from
      ``lookup_reverse``, or an ``"any"`` marker from ``lookup``, is a by-product of how
      wildcards are stored and carries no claim on its own.
    * ``excluded_node_ids``: node ids a marker would cover but that are refused (``but not``).
      The caller subtracts them: "every user except these". ``Store.excluded_keys(result)``
      gives their keys.
    * ``implicit_keys`` / ``implicit_excluded_keys``: the same two parts for answers that
      have NO node, as ``(type, name, predicate)`` keys. OpenFGA's implicit userset
      self-relation makes ``doc:1#viewer`` a viewer of ``doc:1`` on an empty store, and the
      index never creates a node to say so. ``Store.result_keys`` / ``excluded_keys`` fold
      them in, so read a result through those.

    A subject that a marker already covers may also appear in ``node_ids``; the set
    engine's ``SetLookupResult`` leaves it out. Compare results by what they cover (the
    keys, plus every subject of a marker's shape, minus the excluded keys), not as raw sets.
    """
    node_ids: set[int] = field(default_factory=set)               # concrete results
    markers: set[tuple[str, str, str]] = field(default_factory=set)  # (type, predicate, variant) symbolic "all/any"
    # "everyone of a starred shape EXCEPT these" (boolean spec §6): concrete node ids
    # excluded from a derived relation's star coverage, from the residue's neg.
    # Additive and empty everywhere except derived lookup_reverse.
    excluded_node_ids: set[int] = field(default_factory=set)
    # TK144 (TK138 D3a): answers / exclusions with no node, as (type, name, predicate).
    implicit_keys: set[tuple[str, str, str]] = field(default_factory=set)
    implicit_excluded_keys: set[tuple[str, str, str]] = field(default_factory=set)


#: The probe of a check on rows, built once: it is every check's statement on pairs.
_ANY_ROW: Any = union_all(
    select(col(Edge.id))
    .where(Edge.store_id == bindparam('store'))
    .where(tuple_(col(Edge.subject_id), col(Edge.object_id)).in_(bindparam('keys', expanding=True)))
    .where(Edge.indirect_edge_count > 0),
    pairform.rows_guard(bindparam('store'), pairform.minus_one())).limit(1)
#: Times a lookup on the set form is read again because an id it found had no node any more.
NAMING_ATTEMPTS = 3
#: Times a read of several statements is made again when a commit moved the index under it.
LOOKUP_TRIES = 10
#: After so many of them, one read that no commit can tear (``core.one_state``).
TRIES_BEFORE_LOCK = 3
#: One lookup keeps at most this many rows of a kind to use again, then starts over.
ROWS_KEPT = 20_000


class _Kept(dict):
    """What one lookup read, bounded: full, it is emptied, and the rows are read again."""

    def __setitem__(self, key, value) -> None:
        if len(self) >= ROWS_KEPT:
            self.clear()
        super().__setitem__(key, value)


def _refused_on_size(write):
    """One tuple can be several of these calls (``RuleSet.apply``). When one is refused on
    size, the edges of the earlier ones are staged, so the commit refuses until a rollback
    (TK-357)."""
    @functools.wraps(write)
    def wrapper(self, *args):
        try:
            return write(self, *args)
        except IndexResourceLimit:
            poison_unless_owned(self.idx.session, 'WildcardIndex.add_tuple')
            raise
    return wrapper


class WildcardIndex:
    """The graph index's schema-aware layer over ``ReachabilityIndex``: writes, ``check``,
    ``lookup`` and ``lookup_reverse`` with wildcard (``user:*``) subjects and objects and
    with ``and`` / ``but not`` relations (which the delta processor maintains).

    Most programs use ``zanzibar.store.Store``, which owns one of these and keeps it in
    step with the tuple log; build one directly only to drive the graph index alone.
    """

    def __init__(self, idx: ReachabilityIndex, schema_info: SchemaInfo):
        self.idx = idx
        self.schema_info = schema_info
        idx.derived_families = frozenset(schema_info.derived_families)
        idx.session.info.setdefault(DERIVED_FAMILIES, {})[idx.store_id] = idx.derived_families
        # Mirror-side belt (F1/F2, 2026-07-17): a doubly-bridged shape -- a LITERAL
        # wildcard-userset restriction (T:*#p) that is also an object-wildcard shape --
        # admits wildcard writes whose materialized bridges form a latent w_any->w_all
        # cycle (set/graph divergence + innocent-write lockout). ``compile_ruleset``
        # rejects such SCHEMAS up front (``DoublyBridgedShapeError``), so no
        # WildcardIndex is ever built with one. We deliberately DON'T assert here: the
        # PRECISE check needs the AST to tell a literal T:*#p restriction from a
        # star-tupleset through-shape, and the AST is not available here.
        #
        # ⚠ 2026-07-26 (ZT-P5-NEW): the compile gate is NOT sufficient on its own, and
        # the old justification for that ("a through-shape is never a writable userset,
        # so it cannot mint a persistent w_any node") is FALSE. A star-tupleset
        # through-shape reaches the SAME latent cycle through the TTU REWRITE when the
        # TTU is self-referential -- but that is a property of the WRITE, not of the
        # schema: the schema it needs is exactly the legal reg11 / ``owc_star_ttu``
        # class, whose other writes are oracle-correct on both backends, so a compile
        # rejection would over-reject. The residual write-level case is caught by
        # ``_reject_star_self_edge`` below (parity mirror of ``SetEngine._would_cycle``'s
        # raw-level ``u == v`` rule). See docs/spec-deviations.md 2026-07-17 + 2026-07-26.
        # Derived-family write exclusivity (boolean spec §3.3/I5): only the delta
        # processor may write incoming direct edges on a derived-public family. The
        # processor sets this flag around its own writes.
        #
        # THREAD-SCOPED (zero-trust review ZT-P1-8e). This flag is the ENTIRE I5
        # bypass window, and as a plain instance attribute the window belonged to the
        # OBJECT, not to the thread that opened it: two threads sharing one
        # WildcardIndex meant the processor's cascade on thread A silently authorised
        # a USER write on thread B to land directly on a derived-public family. The
        # repo documents "one Session per thread" but nothing enforces it, and this is
        # the one flag whose violation costs authorization state (a derived grant
        # nobody derived, committed and invisible) rather than a DB error. Per-thread
        # storage makes the window belong to its opener; every other thread reads the
        # closed default and gets the ordinary loud I5 refusal below.
        self._processor_writes_flag = _ThreadFlag()
        # TK144 (TK138 landing 2): OpenFGA's implicit userset self-relation. A concrete
        # userset subject T:o#p is a member of its own declared node (T, o, p), outside
        # the rewrite. Nothing is materialized for it (the self tuple is refused as a
        # cycle and never stored): the untainted read uses the compile-time seed table
        # (``SchemaInfo.self_seeds``: the relations and leaf predicates the self tuple
        # would fan out to through Computed rewrites), and the derived read evaluates the
        # plan at read time (C5). ``reflexive=False`` -- the delta processor's reconcile,
        # the invariants and the I9 audit -- keeps the residue and the canonical state
        # exactly as before. A hand-built SchemaInfo has no seed table and reads
        # non-reflexively throughout.
        # Map: docs/tk138-userset-self-relation-2026-10-14.md (corrections 2026-10-17).
        seeds: dict[tuple[str, str], set[str]] = {}
        for (t, p, r1) in schema_info.self_seeds:
            seeds.setdefault((t, p), set()).add(r1)
        self._seed_index: dict[tuple[str, str], frozenset[str]] = {
            k: frozenset(v) for k, v in seeds.items()}
        # The inverse: (type, seed) -> the declared relations p whose self tuple reaches
        # the seed. A node (T, o, seed) that reaches a target makes every T:o#p a member.
        subs: dict[tuple[str, str], set[str]] = {}
        for (t, p, r1) in schema_info.self_seeds:
            subs.setdefault((t, r1), set()).add(p)
        self._sub_index: dict[tuple[str, str], frozenset[str]] = {
            k: frozenset(v) for k, v in subs.items()}
        self._reflexive_reads = bool(seeds)
        # The processor the derived read evaluates plans through (C5): the first
        # ``DeltaProcessor`` built over this facade registers itself; otherwise one is
        # built on first need from ``SchemaInfo.compiled``.
        self._self_read_proc: DeltaProcessor | None = None
        # TK-312: the reflexive derived reads in flight, so a data cycle through a
        # positive recursion (page:a parent page:b, page:b parent page:a) re-enters as
        # False instead of recursing without end (the oracle's lowlink guard in miniature).
        self._derived_read_active: set[tuple[str, str, str, str, str, str]] = set()
        # Only on the private copy ``_read_once`` makes: ``('from', id)`` -> the ids that node
        # reaches, ``('to', id)`` -> the ids of the usersets that reach it.
        self._reach: dict[tuple[str, int], Collection[int]] | None = None
        # Inside ``_at_one_moment`` on this thread; shared with the private copies.
        self._guarded = _ThreadFlag()
        # Scalar subqueries that ``_position`` reads too (``Store`` adds its cursor).
        self._also_moves: tuple[Any, ...] = ()

    @property
    def processor_writes(self) -> bool:
        """Is the CALLING thread inside the delta processor's write window?

        Only the delta processor writes the edges of a derived (boolean) relation. A
        write to one from a thread outside this window is refused, and no edge is
        marked as a derived grant, so a mis-threaded caller fails loudly instead of
        quietly writing authorization state."""
        # Provenance (moved out of the docstring, TK123 item 14): I5. Read by
        # _assert_derived_exclusivity and _derived_write_ctx; both fail CLOSED.
        return self._processor_writes_flag.on

    @processor_writes.setter
    def processor_writes(self, value: bool) -> None:
        self._processor_writes_flag.on = bool(value)

    def _assert_derived_exclusivity(self, relation: str, o_type: str) -> None:
        if self.processor_writes:
            return
        if (o_type, relation) in self.schema_info.derived_families:
            # DELIBERATELY NOT AdmissionRejected (I5 exclusivity, boolean spec §3.3):
            # a hit means the CALLER bypassed `RuleSet.apply`'s leaf routing -- a wiring
            # bug in the write path, not an inadmissible tuple. Every harness routes, so
            # a classifier must let this one propagate and fail loudly.
            raise ValueError(
                f"relation {relation!r} on {o_type} is a derived (boolean) relation; "
                f"its edges are processor-maintained -- tuples must be routed through "
                f"RuleSet.apply, which rewrites them onto the leaf families")

    # ------------------------------------------------------------------ #
    # Node resolution (position rule §1.2 + validity §3.5)
    # ------------------------------------------------------------------ #

    def _resolve(self, predicate: str | EllipsisType, entity_type: str, name: str,
                 position: str, *, create: bool) -> Node:
        """Apply the position rule and validate, returning (or creating) the node.

        subject '*' -> w_any(type, predicate); object '*' -> w_all(type, relation).
        """
        pred = _norm_pred(predicate)

        if name == '*':
            if position == 'subject':
                shape = (entity_type, pred)
                if shape not in self.schema_info.subject_wildcard_shapes:
                    # AdmissionRejected: the write names a `*` shape the schema never
                    # declared -- a correct refusal of the tuple.
                    raise AdmissionRejected(
                        f"subject wildcard {entity_type}:* (predicate {pred!r}) is not a declared "
                        f"subject-wildcard shape {shape}")
                variant = 'any'
            else:
                shape = (entity_type, pred)  # pred is the relation in object position
                if shape not in self.schema_info.object_wildcard_shapes:
                    # AdmissionRejected: ditto, object position (the set engine refuses
                    # the identical write in `_validate` step 1).
                    raise AdmissionRejected(
                        f"object wildcard {entity_type}:* (relation {pred!r}) is not a declared "
                        f"object-wildcard shape {shape}")
                variant = 'all'
            return self.idx.node(pred, entity_type, '*', create_if_missing=create,
                                 implicit=True, wildcard=variant)

        # concrete node; node() rejects a bare name=='*' (reserved, §3.5.3)
        return self.idx.node(pred, entity_type, name, create_if_missing=create)

    def _w_node(self, entity_type: str, predicate: str, variant: str, *, create: bool) -> Node | None:
        """Fetch (or create) the w_any/w_all node for a shape, or None if absent.

        ⚠ **W-node resolution is deliberately UNcached across calls (blind-audit W2),
        and that rule binds every path that resolves one, not just this function.**
        Every caching scheme tried here went stale across sessions: cached misses
        pinned probes off after another session created the w node, and cached
        positive ids turned into false POSITIVES under SQLite rowid reuse (a GC'd w
        node's id claimed by an unrelated node) plus permanent false negatives after
        w-node re-creation. Resolution is one point lookup on the unique node index --
        the same cost class as the probe it feeds. The ``Overlay`` of a write
        underneath `idx.node` is NOT an exception: it is gone before the commit.

        This paragraph lived on a `_w_id` wrapper until 2026-08-24d, when R6-6 made
        `_check_internal` resolve the w ids in its own batch and left that wrapper
        with no callers. It moved here rather than being deleted with it -- the rule
        outlived the function, which is the usual way one of these gets lost."""
        try:
            return self.idx.node(predicate, entity_type, '*', create_if_missing=create,
                                 implicit=True, wildcard=variant)
        except KeyError:
            return None

    def _bridge_degree(self, shape: tuple[str, str]) -> int:
        return ((1 if shape in self.schema_info.bridged_in_shapes else 0)
                + (1 if shape in self.schema_info.bridged_out_shapes else 0))

    def _reject_star_self_edge(self, subject: Node, obj: Node) -> None:
        """Reject a routed edge ``w_any(T,p) -> w_all(T,p)`` on the SAME shape
        (ZT-P5-NEW, 2026-07-26).

        WHY IT IS A CYCLE. The position rule (§1.2/§1.3) splits one wildcard shape into
        two ``node`` rows -- ``w_any`` (subject position) and ``w_all`` (object
        position) -- so such an edge is not a self-loop *in the edge table* and the
        core's cycle check cannot see it. It is nevertheless a cycle by CONSTRUCTION,
        because the bridges of that shape are SCHEMATIC, not data: every present **and
        future** concrete ``T:x#p`` gets ``T:x#p -> w_any(T,p)`` (in-bridge) and
        ``w_all(T,p) -> T:x#p`` (out-bridge) from ``_ensure_bridges``. So
        ``w_any(T,p) -> w_all(T,p) ->[out] T:x#p ->[in] w_any(T,p)`` closes the moment
        ANY concrete of the shape exists. Admitting the edge while the shape happens to
        have no concretes yet therefore does not avoid the cycle -- it defers it onto
        the next innocent write, which is then permanently rejected (the "detonation":
        the graph locks itself out of a grant the set engine and the oracle both allow).

        WHY HERE AND NOT AT COMPILE TIME. This is a property of the WRITE, not of the
        schema. The only schema class that can express such a write through a TTU
        rewrite is a self-referential TTU (``viewer: ... or viewer from parent``) over a
        star-restricted tupleset whose shape carries an object wildcard -- i.e. exactly
        reg11 / ``owc_star_ttu``, a LEGAL and oracle-pinned class whose every other
        write must keep working. Rejecting the schema would over-reject it (verified by
        construction, docs/spec-deviations.md 2026-07-26). The set engine agrees: it
        BUILDS this schema and rejects only the offending write, via the raw-level
        ``any(u == v for u, v in pairs)`` rule in ``_would_cycle`` -- the very same rule,
        stated on the UNSPLIT node key. This method is that rule restated for the
        position-split encoding, so the two backends implement one rule, not two rules
        that happen to agree.

        MINIMALITY. Both bridge memberships are required explicitly: without the
        in-bridge (a bare ``'...'`` predicate is never in ``bridged_in_shapes``) or
        without the out-bridge there is no schematic return path and the edge is
        harmless. Only a same-shape ``any -> all`` pair is rejected; a cross-shape
        ``w_any(A) -> w_all(B)`` needs stored data to close its loop and is left to the
        core's ordinary cycle check, which both backends already run (the reg11
        MULTI-HOP class -- pinned accepted/rejected in lockstep by
        tests/test_zt_p5_readjudication.py)."""
        if subject.wildcard != 'any' or obj.wildcard != 'all':
            return
        shape = (subject.type, subject.predicate)
        if shape != (obj.type, obj.predicate):
            return
        if (shape not in self.schema_info.bridged_in_shapes
                or shape not in self.schema_info.bridged_out_shapes):
            return
        # AdmissionRejected: a cycle refusal (the ZT-P5 star self-edge). Same rule the
        # set engine states on the unsplit node key, so both backends reject the same
        # write with the same class.
        # Provenance: ZT-P5, docs/spec-deviations.md 2026-07-26.
        raise AdmissionRejected(
            f"wildcard tuple rejected: the routed edge w_any{shape} -> w_all{shape} is a "
            f"cycle by construction -- the shape {shape} is both subject-wildcard bridged "
            f"(concrete -> w_any) and object-wildcard bridged (w_all -> concrete), so every "
            f"present-or-future concrete of that shape closes the loop "
            f"w_any -> w_all -> concrete -> w_any (the set engine rejects the same write as a "
            f"userset-topology cycle)")

    def _reject_latent_star_cycle(self, subject: Node, obj: Node) -> None:
        """Reject a routed edge that would create a PATH ``w_any(T,p) --> w_all(T,p)`` on
        a crossable shape (TK70, 2026-09-17) -- the length-n form of the rule
        ``_reject_star_self_edge`` states at length 1.

        THE ARGUMENT IS THE ONE ABOVE, WORD FOR WORD. The bridges of a crossable shape are
        SCHEMATIC, not data: ``_ensure_entity_middles`` gives every present **and future**
        entity ``x`` of type ``T`` the crossing middle ``(T,x,p)`` with both bridges (I14),
        so ``w_all -> (T,x,p) -> w_any`` exists the moment ANY entity of type ``T`` does.
        A path ``w_any --> w_all`` is therefore a cycle by construction whatever its
        length, and admitting one does not avoid the cycle -- it defers it onto whichever
        later write happens to mint an entity of type ``T``.

        THE DETONATION THIS CLOSES (`TK70`, family F2 of `TK69`). Without this check the
        deferral is real and measured. Three grant edges --
        ``w_any(folder,viewer) -> doc:d1#viewer``, ``doc:d1#viewer -> group:g#member``,
        ``group:g#member -> w_all(folder,viewer)`` -- are each admitted alone, and the
        next ordinary grant naming ANY folder (``user:u1 editor folder:f1``: no wildcard,
        no userset, not the crossable relation) is then permanently refused, because
        minting ``folder:f1``'s middle emits the out-bridge that closes the loop. Through
        ``Store`` that write is admission-validated by the set engine, lands in
        the permanent log, and wedges ``catch_up`` on every subsequent call. The measured
        map is docs/tk70-detonation-2026-09-17.md; the instrument is
        formal/probes/tk70_latent_cycle_sweep_2026-09-17.py.

        WHY THE GRANT EDGE ALONE IS ENOUGH TO CHECK, even though this runs BEFORE
        ``_ensure_bridges``. The only other edges a write adds are bridges, and neither
        direction can create a ``w_any --> w_all`` path unless one already exists: a new
        IN-bridge ``c -> w_any`` can only extend a path that already passes through
        ``w_any``, and a new OUT-bridge ``w_all -> c`` leaves ``w_all``, so any
        ``w_any --> w_all`` path through it must already have reached ``w_all``. Both
        presuppose the invariant broken, which the check itself prevents inductively. So
        the check belongs here, before any mutation, exactly like the one above.

        PARITY PARTNER. ``SetEngine._flow_reaches`` states the same rule from the other
        side: it steps ``w_all -> w_any`` for free on a crossable shape, so ANY path
        ``w_any --> w_all`` closes a loop there and ``_would_cycle`` refuses the write.
        One rule, two representations -- keep them in step.

        MINIMALITY. Only CROSSABLE shapes (bridged in AND out) are considered: with one
        bridge missing there is no schematic return path and the edge is harmless. A w
        node that does not exist yet ends the shape's test immediately -- no path can run
        through a row that is not there -- so this cannot refuse a write on a shape the
        store has never touched. The over-reject control for the legal reg11 /
        ``owc_star_ttu`` class is the probe's OVERREJECT arm (all 120 orderings of the
        same corpus minus its cycle-closing write: 0 refusals, before and after)."""
        crossable = self.schema_info.crossable_shapes
        if not crossable:
            return
        for (t, p) in sorted(crossable):
            w_any = self._w_node(t, p, 'any', create=False)
            if w_any is None:
                continue
            w_all = self._w_node(t, p, 'all', create=False)
            if w_all is None:
                continue
            if not (subject.id == w_any.id
                    or self.idx.check_reachable_by_id(persisted_id(w_any), persisted_id(subject))):
                continue
            if not (obj.id == w_all.id
                    or self.idx.check_reachable_by_id(persisted_id(obj), persisted_id(w_all))):
                continue
            # AdmissionRejected: a cycle refusal, same class and same rule as the
            # length-1 case above and as the set engine's userset-topology refusal.
            # Provenance: invariant I14; TK70 (the detonation),
            # docs/tk70-detonation-2026-09-17.md.
            raise AdmissionRejected(
                f"wildcard tuple rejected: this edge would complete a path "
                f"w_any{(t, p)} --> w_all{(t, p)}, which is a cycle by construction -- "
                f"the shape {(t, p)} is crossable (bridged in AND out), so the crossing "
                f"middle node of every present-or-future entity of type {t!r} closes "
                f"the loop w_any --> w_all -> middle -> w_any. Admitting it would defer "
                f"the refusal onto the next write that mints such an entity (the set engine "
                f"rejects the same write as a userset-topology cycle)")

    # ------------------------------------------------------------------ #
    # Bridge lifecycle (§7)
    # ------------------------------------------------------------------ #

    def _ensure_bridges(self, node: Node) -> None:
        """Lazily create the configured bridges for a concrete node, plus its
        entity's crossing middles (idempotent).

        The middle half maintains the I14 property (``src/zanzibar/graphindex/invariants.py``):

          for every crossable shape ``(T, p)`` (``SchemaInfo.crossable_shapes`` --
          bridged in AND out) and every entity name ``x`` such that the store holds
          at least one node ``(T, x, *)`` that is not itself a bridge-only middle,
          the store holds the node ``(T, x, p)`` with BOTH of its bridges.

        so the ``w_all(T,p) -> concrete -> w_any(T,p)`` crossing tracks ENTITY
        existence -- the spec's reading of §3.4's existential
        (``tests/oracle.py::instances`` witnesses it with any tuple-mentioned entity
        of type ``T``; docs/spec-deviations.md 2026-08-09). The remove-side dual is
        ``_sync_entity_middles``."""
        if node.wildcard != '':          # only concretes are bridged
            return
        self._ensure_own_bridges(node)
        self._ensure_entity_middles(node.type, node.name)

    def _ensure_own_bridges(self, node: Node) -> None:
        """The per-node half of ``_ensure_bridges``: this node's own bridge edges."""
        shape = (node.type, node.predicate)
        if shape in self.schema_info.bridged_in_shapes:
            w_any = self.idx.node(node.predicate, node.type, '*', create_if_missing=True,
                                  implicit=True, wildcard='any')
            if not self.idx.direct_edge_exists_by_id(persisted_id(node), persisted_id(w_any)):
                self.idx.add_edge_by_id(persisted_id(node), persisted_id(w_any))          # concrete -> w_any (bridge)
        if shape in self.schema_info.bridged_out_shapes:
            w_all = self.idx.node(node.predicate, node.type, '*', create_if_missing=True,
                                  implicit=True, wildcard='all')
            if not self.idx.direct_edge_exists_by_id(persisted_id(w_all), persisted_id(node)):
                self.idx.add_edge_by_id(persisted_id(w_all), persisted_id(node))          # w_all -> concrete (bridge)

    def _ensure_entity_middles(self, entity_type: str, name: str) -> None:
        """Intern the crossing middle ``(T, x, p)`` -- with both bridges -- for every
        crossable shape ``(T, p)`` of this entity's type (I14; idempotent).

        Middles are created IMPLICIT so they are exactly bridge-only state
        (``_is_bridge_middle``), collected by ``_sync_entity_middles`` when the
        entity's last real node goes. Never called for a wildcard endpoint: every
        caller guards on ``wildcard == ''``, and the ``name == '*'`` return below is
        the defensive restatement (a middle for ``'*'`` would be a concrete node
        named ``'*'``, which the encoding reserves)."""
        if name == '*':
            return
        crossable = self.schema_info.crossable_shapes
        if not crossable:
            return
        for (t, p) in sorted(crossable):
            if t != entity_type:
                continue
            mid = self.idx.node(p, entity_type, name, create_if_missing=True)
            self._ensure_own_bridges(mid)

    def _is_bridge_middle(self, node: Node) -> bool:
        """Is this node currently BRIDGE-ONLY crossing-middle state? Implicit, of a
        crossable shape, and carrying nothing but its own two bridges (I3 guarantees
        a live concrete of a crossable shape has both bridges, so
        ``reference_count == bridge degree`` means exactly "bridges only"). Such a
        node witnesses nothing for I14: it exists BECAUSE the entity does, so letting
        it witness the entity would make the middles self-sustaining garbage."""
        if node.wildcard != '' or not node.implicit:
            return False
        shape = (node.type, node.predicate)
        return (shape in self.schema_info.crossable_shapes
                and node.reference_count == self._bridge_degree(shape))

    def _entity_nodes(self, entity_type: str, name: str) -> list[Node]:
        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            return m.entity_nodes(entity_type, name)
        # As stored now: callers read the counts, which a held row keeps old (TK-391).
        return list(self.idx.session.exec(
            select(Node)
            .where(Node.store_id == self.idx.store_id)
            .where(Node.type == entity_type)
            .where(Node.name == name)
            .where(Node.wildcard == '')
            .execution_options(populate_existing=True)
        ).all())

    def _entity_has_witness(self, entity_type: str, name: str) -> bool:
        """Does the entity ``(T, x)`` still EXIST for I14 -- i.e. does the store hold
        at least one ``(T, x, *)`` node that is not itself a bridge-only middle?"""
        return any(not self._is_bridge_middle(n)
                   for n in self._entity_nodes(entity_type, name))

    def _sync_entity_middles(self, entity_type: str, name: str) -> None:
        """Re-normalize one entity's crossing middles after a removal (I14): while a
        witness remains the middles must (still) exist -- re-ensured here, which makes
        the property self-healing -- and when the entity's last real node is gone
        every remaining bridge-only middle is stripped, so implicit GC collects it
        (and any w node it alone kept alive)."""
        if name == '*':
            return
        if not any(t == entity_type for (t, _p) in self.schema_info.crossable_shapes):
            return
        if self._entity_has_witness(entity_type, name):
            self._ensure_entity_middles(entity_type, name)
            return
        for n in self._entity_nodes(entity_type, name):
            if self._is_bridge_middle(n):
                self._strip_bridges(persisted_id(n), (n.type, n.predicate))

    def _strip_bridges(self, node_id: int, shape: tuple[str, str]) -> None:
        """Remove a concrete node's bridge edges (in, then out), tolerating the
        implicit GC that the first strip may trigger."""
        entity_type, predicate = shape
        if shape in self.schema_info.bridged_in_shapes:
            w_any = self._w_node(entity_type, predicate, 'any', create=False)
            if w_any is not None and self.idx.direct_edge_exists_by_id(node_id, persisted_id(w_any)):
                self.idx.remove_edge_by_id(node_id, persisted_id(w_any))
        # re-fetch: the first removal may already have collected the node
        if self._node_by_id(node_id) is None:
            return
        if shape in self.schema_info.bridged_out_shapes:
            w_all = self._w_node(entity_type, predicate, 'all', create=False)
            if w_all is not None and self.idx.direct_edge_exists_by_id(persisted_id(w_all), node_id):
                self.idx.remove_edge_by_id(persisted_id(w_all), node_id)

    def _maybe_remove_bridges(self, node: Node) -> None:
        """If a concrete node's only remaining edges are its bridges, strip them so the
        core's implicit GC deletes it (§7.3)."""
        if node.wildcard != '':
            return
        shape = (node.type, node.predicate)
        degree = self._bridge_degree(shape)
        if degree == 0:
            return
        fresh = self._node_by_id(persisted_id(node))
        if fresh is None:
            return                                                  # already collected
        if not (fresh.implicit and fresh.reference_count == degree):
            return
        if (shape in self.schema_info.crossable_shapes
                and self._entity_has_witness(fresh.type, fresh.name)):
            # The node has become exactly the entity's crossing middle (bridge-only,
            # implicit, crossable shape). I14 requires the middle to EXIST while the
            # entity does, so it is deliberately NOT collected here; it goes when
            # ``_sync_entity_middles`` sees the entity's last real node go.
            # (``_entity_has_witness`` ignores bridge-only middles, ``fresh``
            # included, so a witness here means some OTHER real node of the entity.)
            return
        self._strip_bridges(persisted_id(fresh), shape)

    def _node_by_id(self, node_id: int) -> Node | None:
        return self.idx._load_nodes([node_id]).get(node_id)

    def _neighbour_entities(self, node_id: int) -> set[tuple[str, str]]:
        """(type, name) of every CONCRETE direct neighbour of a node (I14: the
        entities a ``remove_node`` can orphan). Empty when no shape is crossable, so
        plain schemas pay nothing."""
        if not self.schema_info.crossable_shapes:
            return set()
        with self.idx._write_call() as m:
            nodes = m.load_nodes(m.direct_degrees(node_id))
        return {(n.type, n.name) for n in nodes.values() if n.wildcard == ''}

    @own_autoflush(lambda self: self.idx.session)
    def backfill(self) -> None:
        """Ensure every existing concrete of a bridged shape has its bridges, and
        every existing entity of a crossable shape's type has its crossing middles.

        Idempotent; safe to call always. Does not create a w node for a NON-crossable
        shape that has no concrete instances (avoids orphan wildcard nodes); a
        CROSSABLE shape's w nodes arrive with its middles, i.e. exactly when an
        entity of the shape's type exists."""
        # Provenance (moved out of the docstring, TK123 item 14): §7.2 + I14.
        # The write call holds the store lock: the existence probes below are
        # check-then-act on ref-counted bridge edges (blind-audit C2).
        with self.idx._write_call() as m:
            # TK3: a backfill writes bridges and middles, which emit outbox rows the
            # derived relations must see. Before the first write, fail-closed.
            _note_cascade_owed(self, 'WildcardIndex.backfill')
            info = self.schema_info
            for shapes, variant in ((info.bridged_in_shapes, 'any'),
                                    (info.bridged_out_shapes, 'all')):
                for entity_type, predicate in shapes:
                    concretes = [persisted_id(n) for n in m.nodes_of(entity_type, predicate)]
                    if not concretes:
                        continue
                    star = persisted_id(self.idx.node(
                        predicate, entity_type, '*', create_if_missing=True, implicit=True,
                        wildcard=variant))
                    if variant == 'any':                         # concrete -> w_any
                        m.read_block(concretes, [star])
                    else:                                        # w_all -> concrete
                        m.read_block([star], concretes)
                    for c in concretes:
                        s, o = (c, star) if variant == 'any' else (star, c)
                        if not self.idx.direct_edge_exists_by_id(s, o):
                            self.idx.add_edge_by_id(s, o)
            # I14: the crossing middles track ENTITY existence -- after the bridge loops
            # above (so ``reference_count == bridge degree`` again means "bridges only"
            # and ``_is_bridge_middle`` classifies correctly on a half-migrated store),
            # intern the middle for every entity of a crossable shape's type that has at
            # least one real (non-bridge-only-middle) node.
            for entity_type in sorted({t for (t, _p) in info.crossable_shapes}):
                for x in sorted({n.name for n in m.nodes_of(entity_type)
                                 if not self._is_bridge_middle(n)}):
                    self._ensure_entity_middles(entity_type, x)

    # ------------------------------------------------------------------ #
    # Writes (§6)
    # ------------------------------------------------------------------ #

    def _derived_write_ctx(self, relation: str, o_type: str) -> bool:
        """True iff this write is the processor writing into a derived-public family
        (flags the direct edge row Edge.derived; boolean spec §4/I5)."""
        return self.processor_writes and (o_type, relation) in self.schema_info.derived_families

    @own_autoflush(lambda self: self.idx.session)
    def add_tuple(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str,
                  relation: str, object_type: str, object_name: str) -> None:
        """Add one (possibly rewrite-derived) triple as a ref-counted direct edge.

        WARNING: MULTIGRAPH SEMANTICS, deliberately: adding the same triple twice counts to
        2 and takes two removes to retire. That is load-bearing for rewrite fan-in
        (two different raw tuples may derive the same edge and must retire
        independently) -- it is NOT the raw-tuple API. Zanzibar raw tuples are a SET;
        set-semantics idempotence lives one layer up, at the tuple boundary
        (``zanzibar.store.TupleSource`` / ``Store``). Do not feed raw user
        writes here directly unless you deduplicate them yourself."""
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        validate_write_identifiers(subject_predicate, s_type, s_name, relation, o_type, o_name)
        self._add_tuple_trusted(subject_predicate, s_type, s_name, relation, o_type, o_name)

    @_refused_on_size
    def _add_tuple_trusted(self, subject_predicate: str | EllipsisType, s_type: str,
                           s_name: str, relation: str, o_type: str, o_name: str) -> None:
        """``add_tuple`` minus the ``validate_write_identifiers`` charset check (perf N9).

        TRUST CONTRACT: the caller MUST guarantee every identifier already came from
        an admission-validated raw tuple routed through ``RuleSet.apply`` -- the raw
        tuple was charset-checked at admission (``SetEngine.add_tuple`` /
        ``TupleSource``), and rewrite fan-out only ever rewrites the *relation* field
        to a compiler-generated leaf predicate ``<relation>.<index>``, which is
        charset-valid by construction (``.`` is in the identifier charset). Skipping
        the re-validation therefore changes NO accept/reject behaviour: on this path
        the check provably always passes, so it is pure redundant work. The public
        ``add_tuple`` above (used directly by tests/harness) keeps validating. The
        ONLY sanctioned caller of this trusted entry point is ``_apply_row`` in
        ``src/zanzibar/store/apply.py``; do not widen that."""
        self._assert_derived_exclusivity(relation, o_type)
        # The write call locks BEFORE the resolution, exactly like core.add_edge (blind-audit
        # C2): a concurrent remove_node in the resolve-then-mutate gap would hand us stale
        # ids, and the bridge existence probes below are check-then-act -- two
        # unserialized writers would double-count a ref-counted bridge edge.
        with self.idx._write_call():
            derived = self._derived_write_ctx(relation, o_type)
            # TK3: after the pure pre-checks, before the first mutation (_resolve interns
            # nodes): from here on a boolean-schema transaction owes a cascade.
            _note_cascade_owed(self, 'add_tuple', derived_write=derived)
            subject = self._resolve(subject_predicate, s_type, s_name, 'subject', create=True)
            obj = self._resolve(relation, o_type, o_name, 'object', create=True)

            # ZT-P5 (2026-07-26): the position-split w_any/w_all encoding hides a same-shape
            # star self-edge from the core's cycle check. Reject it here, BEFORE any bridge
            # or grant edge is written, so the offending write never mutates closure state.
            self._reject_star_self_edge(subject, obj)
            # TK70 (2026-09-17): the same rule at length n. A multi-hop path
            # w_any(T,p) --> w_all(T,p) on a crossable shape is a cycle by construction too,
            # and admitting one defers the refusal onto the next write that mints an entity
            # of type T (the "detonation"). Also before any mutation, and for the same reason.
            self._reject_latent_star_cycle(subject, obj)

            # Bridge-before-grant: cycle errors then attach to the grant (the offending write).
            self._ensure_bridges(subject)
            self._ensure_bridges(obj)

            self.idx._writing_derived = derived
            try:
                self.idx.add_edge_by_id(persisted_id(subject), persisted_id(obj))
            except AdmissionRejected as e:
                # Only the core's CYCLE REFUSAL is worded anew; the type stays.
                if 'cycle' in str(e) and (subject.wildcard != '' or obj.wildcard != ''):
                    raise AdmissionRejected(
                        "wildcard tuple rejected: a wildcard tuple whose object participates in "
                        "the wildcard's own shape forms a cycle and is unsupported by construction "
                        f"({s_type}:{s_name}#{_norm_pred(subject_predicate)} {relation} "
                        f"{o_type}:{o_name})") from e
                raise
            finally:
                self.idx._writing_derived = False

    def _written_keys(self, subject: tuple[str, str, str], obj: tuple[str, str, str]
                      ) -> Iterator[tuple[str, str, str, str]]:
        """The nodes that ``_add_tuple_trusted`` makes for one triple, in its order: the two
        ends as ``(predicate, type, name)``, then the star nodes their bridges lead to. Not the
        crossing middles."""
        ends = [(*subject, 'any' if subject[2] == '*' else ''),
                (*obj, 'all' if obj[2] == '*' else '')]
        yield from ends
        for predicate, e_type, _name, wildcard in ends:
            if wildcard == '':
                if (e_type, predicate) in self.schema_info.bridged_in_shapes:
                    yield predicate, e_type, '*', 'any'
                if (e_type, predicate) in self.schema_info.bridged_out_shapes:
                    yield predicate, e_type, '*', 'all'

    def _prepare_tuples(self, m: Overlay, triples: Sequence[tuple[bool, tuple[str, str, str],
                                                                  tuple[str, str, str]]]) -> None:
        """Read what a sequence of ``(add, subject, object)`` triples will need, all together,
        and make the nodes they add. The writes themselves follow one by one, and find what is
        not read here by themselves."""
        keys = dict.fromkeys(k for _add, s, o in triples for k in self._written_keys(s, o))
        found = m.find(keys)
        # With crossing middles a new node brings others along, and a removal in between may end
        # them, so there each write makes its own.
        new = dict.fromkeys(k for add, s, o in triples
                            if add and not self.schema_info.crossable_shapes
                            for k in self._written_keys(s, o) if k not in found)
        if new:
            _note_cascade_owed(self, 'add_tuple')
            m.create(new, True)
            found = m.find(keys)
        edges = set()
        for _add, s, o in triples:
            ends = list(self._written_keys(s, o))
            subject, obj = (found.get(k) for k in ends[:2])
            if subject is not None and obj is not None:
                edges.add((persisted_id(subject), persisted_id(obj)))
            for predicate, e_type, _star, wildcard in ends[2:]:
                star = found.get((predicate, e_type, '*', wildcard))
                for n in (subject, obj):
                    if (star is not None and n is not None and n.wildcard == ''
                            and (n.type, n.predicate) == (e_type, predicate)):
                        ids = persisted_id(n), persisted_id(star)
                        edges.add(ids if wildcard == 'any' else ids[::-1])
        self.idx._prepare(m, edges)

    def _write_people(self, people: list[Node], relation: str, o_type: str, o_name: str,
                      add: bool) -> bool:
        """``add_tuple`` or ``remove_tuple`` from each of ``people``, live and different nodes,
        to one object, written together. False, and nothing done, when the premises do not hold:
        every subject is a bare concrete that nothing reaches, and neither side's type has
        crossing middles (``_ensure_entity_middles``). Write them one by one then."""
        crossable = {t for t, _p in self.schema_info.crossable_shapes}
        if o_type in crossable or any(n.wildcard != '' or n.predicate != '...'
                                      or n.type in crossable for n in people):
            return False
        # The people are stored nodes, so their names were checked when they were written
        # (TK-401). The object's names may be a caller's: checked once, with the first of them.
        for n in people[:1]:
            validate_write_identifiers(n.predicate, n.type, n.name, relation, o_type, o_name)
        self._assert_derived_exclusivity(relation, o_type)
        with self.idx._write_call() as m:
            ids = [persisted_id(n) for n in people]
            if m.anyone_reaches(ids):
                return False
            try:
                obj = self._resolve(relation, o_type, o_name, 'object', create=add)
            except KeyError as e:
                raise AdmissionRejected('Non-existent edge cannot be removed') from e
            derived = self._derived_write_ctx(relation, o_type)
            _note_cascade_owed(self, 'add_tuple' if add else 'remove_tuple',
                               derived_write=derived)
            # A bare concrete has no bridges, and ``_reject_star_self_edge`` /
            # ``_reject_latent_star_cycle`` need a subject that is, or is reached by, a star.
            if not add:
                self.idx._writing_derived = derived
                try:
                    self.idx._change_edges_from_unreached(ids, persisted_id(obj), -1)
                finally:
                    self.idx._writing_derived = False
                self._maybe_remove_bridges(obj)
                return True
            self._ensure_bridges(obj)
            self.idx._writing_derived = derived
            try:
                self.idx._change_edges_from_unreached(ids, persisted_id(obj), 1)
            finally:
                self.idx._writing_derived = False
            return True

    @own_autoflush(lambda self: self.idx.session)
    def remove_tuple(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str,
                     relation: str, object_type: str, object_name: str) -> None:
        """Remove one (possibly rewrite-derived) triple: decrement its direct-edge count.

        WARNING: MULTIGRAPH SEMANTICS, the mirror of ``add_tuple``: a triple added twice
        takes two removes to retire, and the edge (with the closure it supports) goes
        only when its count reaches 0. This is NOT the raw-tuple API; set semantics
        live one layer up, at the tuple boundary (``zanzibar.store.TupleSource`` /
        ``Store``). Removing a triple whose endpoints were never written raises
        ``AdmissionRejected``."""
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        validate_write_identifiers(subject_predicate, s_type, s_name, relation, o_type, o_name)
        self._remove_tuple_trusted(subject_predicate, s_type, s_name, relation, o_type, o_name)

    def _remove_tuple_trusted(self, subject_predicate: str | EllipsisType, s_type: str,
                              s_name: str, relation: str, o_type: str, o_name: str) -> None:
        """``remove_tuple`` minus ``validate_write_identifiers`` (perf N9). Same TRUST
        CONTRACT as ``_add_tuple_trusted``: identifiers must originate from an
        admission-validated raw tuple routed through ``RuleSet.apply``; the skipped
        check provably always passes here, so accept/reject behaviour is unchanged.
        Sole sanctioned caller: ``_apply_row`` in ``src/zanzibar/store/apply.py``."""
        self._assert_derived_exclusivity(relation, o_type)
        with self.idx._write_call():   # which locks before the resolution (blind-audit C2)
            try:
                subject = self._resolve(subject_predicate, s_type, s_name, 'subject',
                                        create=False)
                obj = self._resolve(relation, o_type, o_name, 'object', create=False)
            except KeyError as e:
                # Same rejection family as core.remove_edge and the set engine (validity
                # parity): a remove of a never-seen endpoint is an admission rejection.
                raise AdmissionRejected('Non-existent edge cannot be removed') from e

            derived = self._derived_write_ctx(relation, o_type)
            _note_cascade_owed(self, 'remove_tuple',   # TK3: before the first mutation
                               derived_write=derived)
            self.idx._writing_derived = derived
            try:
                self.idx.remove_edge_by_id(persisted_id(subject), persisted_id(obj))
            finally:
                self.idx._writing_derived = False

            # GC bridges for concrete endpoints whose only remaining edges are their bridges.
            self._maybe_remove_bridges(subject)
            self._maybe_remove_bridges(obj)
            # I14: this removal may have retired an endpoint entity's last real node --
            # collect its crossing middles (or re-ensure them while a witness remains).
            self._sync_entity_middles(s_type, s_name)
            self._sync_entity_middles(o_type, o_name)

    @own_autoflush(lambda self: self.idx.session)
    def remove_node(self, predicate: str | EllipsisType, entity_type: str,
                    name: str) -> None:
        """Remove a node and all its edges, stripping its materialized wildcard
        bridges FIRST (explicit nodes keep bridges for as long
        as they exist; ``remove_node`` must strip them before the core removal).

        The ordering is not cosmetic: the core's node-removal shortcut retires edge
        ROWS by count math but does not decrement the neighbours' reference counts
        -- stripping bridges through ``remove_edge_by_id`` first keeps the w-node
        refcounts honest, so an orphaned w node can be implicit-GC'd instead of
        lingering with a stale count."""
        # Provenance (moved out of the docstring, TK123 item 14): spec sec remove_tuple.
        validate_node_identifiers(predicate, entity_type, name)
        if name == '*':
            # AdmissionRejected: a user-facing refusal on the public remove_node API
            # (the message names the supported alternative), not a broken store.
            raise AdmissionRejected(
                'wildcard nodes are bridge/GC-managed and cannot be removed directly '
                '(remove the grants and bridged concretes that keep them alive)')
        pred = _norm_pred(predicate)
        # derived-public nodes are processor-owned state (I5), same as their edges
        self._assert_derived_exclusivity(pred, entity_type)
        with self.idx._write_call():   # which locks before the resolution (blind-audit C2)
            self._remove_node_locked(pred, entity_type, name)

    def _remove_node_locked(self, pred: str, entity_type: str, name: str) -> None:
        try:
            node = self.idx.node(pred, entity_type, name, create_if_missing=False)
        except KeyError as e:
            # AdmissionRejected: removing a node the store never saw is a refusal.
            raise AdmissionRejected('Non-existent node cannot be removed') from e

        # TK80 (2026-09-20): a node RECORDED BY a residue (or one that OWNS a residue
        # row) cannot be removed through this API. `remove_node` runs no cascade, so
        # nothing prunes the recording, and the COMMITTED state is then a residue
        # vouching for a node id that no longer exists -- the ZT-P0-1 escalation class
        # (under SQLite rowid reuse the dead id can later repoint at another
        # principal). Observed pre-fix on committed state at the production paranoia
        # default (`off`):
        #     I6: residue neg holds a dead node id 8 on node id=3 doc:x#viewer
        #
        # AdmissionRejected, exactly like the `T:*` refusal above: a user-facing
        # refusal on a public admin API, NOT proven corruption (which is what an
        # `InvariantViolation` asserts). Conditional, not blanket: an UNREFERENCED
        # node is still removable and commits clean (control C3).
        #
        # ⚠ The placement is load-bearing: this must run BEFORE `_strip_bridges`
        # below, which can implicit-GC the node itself and take the early `return`.
        # A check after the strip can be reached too late. Nothing has been written
        # yet either (the store lock plus two reads), so the transaction is clean on
        # rollback -- I12 rejection cleanliness.
        if self._residue_records_node(persisted_id(node)):
            raise AdmissionRejected(
                "node is recorded by a derived relation's residue and cannot be "
                "removed directly (remove the tuples that record it -- the cascade "
                "prunes the recording -- then remove the node)")

        # REFUSED SHAPE (TK113, 2026-10-03b): a node whose (type, predicate) a write-time
        # rewrite straddles -- a Computed/TTU source or target, a TTU tupleset subject or
        # TTU-produced subject, a boolean routing relation or leaf -- on ANY schema.
        # WHY: `RuleSet.apply` stored a COPY of each such tuple on another node, and this
        # method deletes one node's edges and runs no rewrite, so the copies outlive (or
        # are outlived by) their originals. PROBED: on `viewer: editor`, removing
        # `doc:x#editor` left alice/bob/carol viewers (oracle: not), and removing a target
        # made later legitimate removes refuse ("Non-existent edge"). The invariants were
        # blind to both. docs/tk113-remove-node-fence-2026-10-03.md.
        # INSTEAD: remove the node's incident TUPLES through the write path
        # (`RuleSet.apply` + `remove_tuple`, then `run_cascade` on a boolean schema).
        # Placed AFTER the TK80 guard, so a residue-recorded node keeps its own message,
        # and BEFORE `_strip_bridges` (no write has happened yet; I12 cleanliness).
        if (entity_type, pred) in self.schema_info.unremovable_node_shapes:
            raise AdmissionRejected(
                f'{entity_type}:{name}#{pred} cannot be removed directly: the schema '
                f'rewrites tuples on {entity_type}#{pred} into copies on other nodes, which '
                f'remove_node cannot reach (remove its tuples through the write path '
                f'instead -- RuleSet.apply + remove_tuple, then run_cascade)')

        # TK3: every refusal above changed nothing; from here the removal retires edges
        # (and emits outbox rows), so a boolean-schema transaction owes a cascade. Armed
        # on purpose for every admitted remove_node: the fences above prove some shapes
        # stale, not the rest exact (decision: docs/tk3-cascade-ran-mark-2026-10-22.md
        # sec 4.2).
        _note_cascade_owed(self, 'remove_node',
                           derived_write=self._derived_write_ctx(pred, entity_type))
        neighbour_entities: set[tuple[str, str]] = set()
        if node.wildcard == '':
            node_id = persisted_id(node)
            # I14: capture the CONCRETE neighbour entities BEFORE the core removal
            # retires their edges -- removing this node may leave a neighbour entity
            # witness-less (its node implicit-GC'd by the neighbour-debit machinery,
            # or reduced to bridge-only middle state), orphaning its crossing middles.
            neighbour_entities = self._neighbour_entities(node_id)
            self._strip_bridges(node_id, (node.type, node.predicate))
            # stripping a bridge may already have implicit-GC'd the node
            if self._node_by_id(node_id) is None:
                self._sync_entity_middles(entity_type, name)
                return

        self.idx.remove_node(pred, entity_type, name)
        # I14: the removed node may have been its entity's last real node, and the
        # removal may have orphaned a neighbour entity too.
        self._sync_entity_middles(entity_type, name)
        for (t, x) in sorted(neighbour_entities):
            self._sync_entity_middles(t, x)

    # ------------------------------------------------------------------ #
    # Reads (§3.1)
    # ------------------------------------------------------------------ #

    def check(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str,
              relation: str, object_type: str, object_name: str) -> bool:
        """Is the subject related to the object by ``relation``?

        A compiled leaf name (``<relation>.<n>``) is an internal storage name, not a
        readable relation: querying one always answers False, like any undeclared
        name (reads deny rather than raise). Answering it would expose, e.g., the
        ``editor`` operand of ``viewer: editor but not banned`` without the
        ``but not`` applied."""
        # Provenance (moved out of the docstring, TK169): the BL-2 leaf-name fence; spec
        # deviations 2026-08-21b. Matches the oracle on undeclared
        # names (False); the set engine and Store refuse them since TK185
        # (UndeclaredTypeOrRelation), and this index stays lenient (pinned:
        # tests/test_tk185_read_refusals.py::test_wildcard_index_stays_lenient); writes are fenced by RuleSet.apply / SetEngine.add_tuple. Internal
        # readers that probe leaf names (_EvalContext.leaf_check / leaf_stars) enter via
        # _check_internal below the fence.
        s_type, s_name, o_type, o_name = subject_type, subject_name, object_type, object_name  # TK123 item 7
        if (o_type, relation) in self.schema_info.leaf_families:
            return False
        return self._check_internal(subject_predicate, s_type, s_name,
                                    relation, o_type, o_name)

    def check_many(self, requests) -> list[bool]:
        """``[self.check(*r) for r in requests]`` over six-part requests; lenient, as
        ``check`` is (no refusal of an undeclared name)."""
        return [self.check(*q) for q in requests]

    def _check_internal(self, subject_predicate: str | EllipsisType, s_type: str, s_name: str,
                        relation: str, o_type: str, o_name: str,
                        reflexive: bool = True) -> bool:
        """The probe below the leaf-name fence. ``reflexive`` (default) applies the
        implicit userset self-relation (TK144); the delta processor's reconcile, the
        invariants and the I9 audit pass ``False``, so the state they maintain and
        verify is the pre-TK144 canonical form."""
        s_pred = _norm_pred(subject_predicate)
        reflexive = reflexive and self._reflexive_reads

        # Derived (boolean) relations: edge probe + residue, no wildcard probes --
        # derived relations are never wildcard shapes; symbolic state lives in the
        # residue (boolean spec §6).
        if (o_type, relation) in self.schema_info.derived_families:
            return self._check_derived(s_pred, s_type, s_name, relation, o_type, o_name,
                                       reflexive=reflexive)

        subj_is_star = (s_name == '*')
        obj_is_star = (o_name == '*')

        # TK144 seeds (the untainted half of the self-relation). For a CONCRETE userset
        # subject T:o#p, the self tuple would put T:o#p into every (T, o, r1), r1 in
        # SupG(T, p) (``SchemaInfo.self_seeds``), and from there along every closure edge
        # out of those nodes. So: the query node is a seed key of the subject's own object
        # (the self hit), or one of the ordinary probes succeeds from a DECLARED seed node.
        # A seed SHAPE's ``w_any`` probe counts only when the entity T:o is witnessed:
        # the oracle reaches (T, o, r1) through a ``[T:*#r1]`` grant only by expanding the
        # grant over tuple-mentioned instances (``tests/oracle.py`` ``instances``), and
        # ``_entity_has_witness`` is that population's graph twin (I14). The subject's own
        # shape keeps its unconditional probe 2 below.
        seed_keys: list[tuple[str, str, str, str]] = []
        w_seed_keys: list[tuple[str, str, str, str]] = []
        if reflexive and s_pred != '...' and not subj_is_star:
            seeds = self._seed_index.get((s_type, s_pred))
            if seeds:
                if (o_type, o_name) == (s_type, s_name) and relation in seeds:
                    return True                                  # the self hit
                for r1 in sorted(seeds):
                    if r1 == s_pred or (s_type, r1) in self.schema_info.leaf_families:
                        continue                                 # own node / never a subject
                    seed_keys.append((r1, s_type, s_name, ''))
                    if (s_type, r1) in self.schema_info.subject_wildcard_shapes:
                        w_seed_keys.append((r1, s_type, '*', 'any'))

        subject_shape_declared = (s_type, s_pred) in self.schema_info.subject_wildcard_shapes
        object_shape_declared = (o_type, relation) in self.schema_info.object_wildcard_shapes

        # Resolve up to 4 node ids in ONE statement (perf R6-6): the identities are
        # independent, so they go to ``ReachabilityIndex.resolve_node_ids`` together
        # instead of paying a point SELECT each -- 4.00 node statements per check
        # became 1.00, in front of an edge probe that was already batched. A literal
        # '*' query endpoint maps to its own variant node in probe 1; a missing node
        # is simply absent from ``ids`` and drops its keys (ghosts thus retain their
        # star-probe coverage). The w-variant identities are resolved HERE, as two more
        # keys in the same batch, rather than through ``_w_node`` -- same node, same
        # answer, one fewer round trip. **W2's no-caching rule is untouched**
        # and still binds this path: ``resolve_node_ids`` holds nothing across calls,
        # reading only the ``Overlay`` of a write, which ``node`` consults too underneath
        # ``_w_node`` (see that method's docstring, which is where W2 now lives).
        subj_key = ((s_pred, s_type, '*', 'any') if subj_is_star
                    else (s_pred, s_type, s_name, ''))
        obj_key = ((relation, o_type, '*', 'all') if obj_is_star
                   else (relation, o_type, o_name, ''))
        w_any_key = ((s_pred, s_type, '*', 'any')
                     if not subj_is_star and subject_shape_declared else None)
        w_all_key = ((relation, o_type, '*', 'all')
                     if not obj_is_star and object_shape_declared else None)

        if self._reads_in_one_statement():
            want = [subj_key, obj_key]
            want += [k for k in (w_any_key, w_all_key) if k is not None]
            want += seed_keys + w_seed_keys
            at = {k: i for i, k in enumerate(want)}
            # probes 1 to 4, then the TK144 seeds, those of a ``w_any`` if T:o is witnessed
            probes = [(at[a], at[b], False)
                      for a, b in ((subj_key, obj_key), (w_any_key, obj_key),
                                   (subj_key, w_all_key), (w_any_key, w_all_key))
                      if a is not None and b is not None]
            probes += [(at[sk], at[b], sk in w_seed_keys) for sk in seed_keys + w_seed_keys
                       for b in (obj_key, w_all_key) if b is not None]
            witness = None if not w_seed_keys else {
                'wt': s_type, 'wn': s_name,
                'crossable': sorted(p for t, p in self.schema_info.crossable_shapes if t == s_type)}
            session, store = self.idx.session, self.idx.store_id
            asked = tuple(probes)
            return self.idx.read_pairs(
                lambda: checkreads.any_pair(session, store, want, asked, witness),
                lambda: checkreads.any_pair_of_sets(session, store, want, asked, witness))

        # Inside a write (the store is locked) or a ``_read_once`` copy (the position is
        # compared): the rows the caller holds answer, in several statements.
        if w_seed_keys and not self._entity_has_witness(s_type, s_name):
            w_seed_keys = []
        ids = self.idx.resolve_node_ids(
            [k for k in (subj_key, obj_key, w_any_key, w_all_key) if k is not None]
            + seed_keys + w_seed_keys)

        subj_id = ids.get(subj_key)
        obj_id = ids.get(obj_key)

        keys: list[tuple[int, int]] = []

        def key(a_id: int | None, b_id: int | None) -> None:
            if a_id is not None and b_id is not None:
                keys.append((a_id, b_id))

        key(subj_id, obj_id)                                             # probe 1
        w_any_id = None if w_any_key is None else ids.get(w_any_key)
        w_all_id = None if w_all_key is None else ids.get(w_all_key)
        key(w_any_id, obj_id)                                            # probe 2
        key(subj_id, w_all_id)                                           # probe 3
        key(w_any_id, w_all_id)                                          # probe 4
        for sk in seed_keys + w_seed_keys:                               # TK144 seeds
            seed_id = ids.get(sk)
            key(seed_id, obj_id)
            key(seed_id, w_all_id)

        if not keys:
            return False

        reach = self._reach
        if reach is not None and all(
                ('from', a) in reach or (s_pred != '...' and ('to', b) in reach)
                for a, b in keys):
            return any(b in reach['from', a] if ('from', a) in reach else a in reach['to', b]
                       for a, b in keys)

        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            return any(m.pair(a, b) is not None for a, b in keys)
        # ONE SQL round trip for all probes (boolean spec §1.14 / §6): the candidate
        # keys go into a single row-value IN with LIMIT 1.
        return self.idx.read_pairs(
            lambda: self._any_row(keys),
            lambda: pairreads.has(self.idx.session, self.idx.store_id, keys))

    def _reads_in_one_statement(self) -> bool:
        """Whether a ``check`` reads by one statement (``checkreads.py``): not inside a write
        nor on a ``_read_once`` copy, which read what they hold."""
        return (self._reach is None and self.idx._node_cache is None
                and opened(self.idx.session, self.idx.store_id) is None)

    def _any_row(self, keys: list[tuple[int, int]]) -> bool:
        """``_check_internal``'s probe on rows: is there a row for any of these pairs?"""
        row = self.idx.session.execute(
            _ANY_ROW, {'store': self.idx.store_id, 'keys': keys}).first()
        if row is None:
            return False
        if row[0] == -1:
            raise pairform._OtherForm
        return True

    # ------------------------------------------------------------------ #
    # Derived reads (boolean spec §6)
    # ------------------------------------------------------------------ #

    def _residue_state(self, relation: str, o_type: str, o_name: str
                       ) -> tuple[frozenset, set[int], set[int]]:
        """(stars, neg, upos) of the derived relation's residue; empty if no
        row/node. Read-only: never interns.

        ``neg`` / ``upos`` are fresh sets, which the caller may change."""
        node = self._get_concrete(relation, o_type, o_name)
        if node is None:
            return frozenset(), set(), set()
        m = opened(self.idx.session, self.idx.store_id)
        if m is not None:
            r = m.record(persisted_id(node))
            return r.stars, set(r.neg), set(r.upos)
        row = self.idx.session.exec(
            select(Residue)
            .where(Residue.store_id == self.idx.store_id)
            .where(Residue.object_node_id == node.id)
            .execution_options(populate_existing=True)   # a held row is old (TK-391)
        ).first()
        if row is None:
            return frozenset(), set(), set()
        return (frozenset(tuple(s) for s in json.loads(row.stars)),
                set(json.loads(row.neg)), set(json.loads(row.upos)))

    def _residue_records_node(self, node_id: int) -> bool:
        """Does any residue in this store depend on ``node_id``? (TK80 admission guard)

        True when the node OWNS a residue row (``Residue.object_node_id``) or is
        RECORDED by one (``neg | upos``, served by the ``ResidueRef`` reverse index
        under the same liveness filter the processor applies). Read-only; never interns.

        ⚠ The second clause is a deliberate MIRROR of
        ``DeltaProcessor._keys_referencing`` / ``._residue_references``
        (``src/zanzibar/graphindex/processor.py``): the indexed seek on
        ``(store_id, subject_node_id)`` plus the "the recording object node must still
        exist" filter. It is duplicated rather than imported because
        ``core -> processor -> wildcard -> core`` is a real import cycle. If
        ``_keys_referencing`` ever changes its liveness rule this must follow, which is
        why the agreement is pinned over every node of the fixture by
        ``tests/test_reg_tk80_remove_node_residue.py::test_the_guard_agrees_with_the_processor_on_every_node``.
        That pin is only as wide as its fixture, and a 2026-09-20 sweep showed the two
        clauses it cannot reach -- the LIVENESS filter (no dangling ref row exists
        there) and the ``store_id`` scoping (one store) -- so each is pinned
        separately, at the state where it is the only thing that answers, by
        ``::test_a_dangling_residue_ref_does_not_count_as_a_recording`` and
        ``::test_the_guard_is_scoped_to_its_own_store`` in the same module.

        The first clause is NOT subsumed by the second: it guards a different I6 clause
        (``residue row N references a missing node M``) and a different victim -- the
        derived-public object the residue hangs off, which is reachable through
        ``remove_node`` whenever ``processor_writes`` is on
        (``_assert_derived_exclusivity`` returns early then).
        """
        with self.idx._write_call() as m:
            return not m.record(node_id).empty or m.recorded(node_id, live=True)

    def _check_derived(self, s_pred: str, s_type: str, s_name: str,
                       relation: str, o_type: str, o_name: str,
                       reflexive: bool = True) -> bool:
        if o_name == '*':
            # object wildcards on derived relations are rejected at compile (decision
            # 15): no object-star state can exist, so the intensional query is False
            return False
        one = self._reads_in_one_statement()
        subj_key = (s_pred, s_type, s_name, '')
        obj_key = (relation, o_type, o_name, '')
        session, store = self.idx.session, self.idx.store_id
        stars: Collection[tuple[str, str]]
        neg: Collection[int]
        upos: Collection[int]

        if s_name == '*':
            # intensional: is the whole shape covered? (1 residue read)
            if one:
                _, _, stars, _, _ = checkreads.derived(session, store, [subj_key, obj_key],
                                                       False, None)
            else:
                stars, _, _ = self._residue_state(relation, o_type, o_name)
            return (s_type, s_pred) in stars

        if reflexive and self._reflexive_reads and s_pred != '...':
            # TK144 (C5), TK-356: a concrete USERSET subject is a member of itself, which
            # the residue (maintained with ``reflexive=False``) does not record. Where the
            # schema says that can change this key's answer, the plan is evaluated with a
            # reflexive context; every other key is the stored answer, read below.
            if (s_type, s_name, s_pred) == (o_type, o_name, relation):
                return True
            if self._moved(s_pred, s_type, o_type, relation,
                           own_object=(o_type, o_name) == (s_type, s_name)):
                return self._at_one_moment(lambda: self._derived_read_eval(
                    s_pred, s_type, s_name, relation, o_type, o_name))

        if s_pred != '...':
            # userset subject: edge-free membership (blind-audit P4 -- userset
            # edges would leak through the closure past members' own exclusions)
            if one:
                _, sid, stars, neg, upos = checkreads.derived(session, store, [subj_key, obj_key],
                                                              True, None)
            else:
                subj = self._get_concrete(s_pred, s_type, s_name)
                stars, neg, upos = self._residue_state(relation, o_type, o_name)
                sid = None if subj is None else subj.id
            if sid is not None and sid in upos:
                return True
            if (s_type, s_pred) not in stars:
                return False
            return sid is None or sid not in neg

        # probe 1 (the derived edge, public family), then the residue: star coverage minus
        # neg; a ghost subject has no node and thus cannot be in neg -- the stars answer alone.
        if one:
            found, sid, stars, neg, _ = self.idx.read_pairs(
                lambda: checkreads.derived(session, store, [subj_key, obj_key], True, 'rows'),
                lambda: checkreads.derived(session, store, [subj_key, obj_key], True, 'sets'))
            if found:
                return True
        else:
            subj = self._get_concrete(s_pred, s_type, s_name)
            obj = self._get_concrete(relation, o_type, o_name)
            if subj is not None and obj is not None \
                    and self.idx.check_reachable_by_id(persisted_id(subj), persisted_id(obj)):
                return True
            stars, neg, _ = self._residue_state(relation, o_type, o_name)
            sid = None if subj is None else subj.id
        if (s_type, s_pred) not in stars:
            return False
        return sid is None or sid not in neg

    def _moved(self, s_pred: str, s_type: str, o_type: str, relation: str, *,
               own_object: bool) -> bool:
        """Can the self-relation make ``T:x#p``'s answer on this derived relation differ
        from the stored one? Without the schema's analysis (a hand-built SchemaInfo) it can."""
        moves = self.schema_info.userset_moves
        return moves is None or moves.moved(s_type, s_pred, o_type, relation,
                                            own_object=own_object)

    def _moved_anywhere(self, s_pred: str, s_type: str, o_type: str | None = None,
                        relation: str | None = None) -> list[tuple[str, str]]:
        """The derived keys of one kind on which a userset of this shape has to be
        evaluated on objects other than its own."""
        return sorted((t, rel) for t, rel in self._derived_of(o_type, relation)
                      if self._moved(s_pred, s_type, t, rel, own_object=False))

    def _read_processor(self):
        """The ``DeltaProcessor`` the derived read evaluates plans through (TK144, C5).

        Read-only use: plan evaluation reads the closure, the residues and the stored
        tuples, and never writes. The first processor built over this facade registers
        itself here (``DeltaProcessor.__init__``); otherwise one is built from
        ``SchemaInfo.compiled``. The import is function-local only because ``processor``
        imports this module at module level; the package ``__init__`` has always loaded
        both, so this is a lookup, not an import-time dependency."""
        proc = self._self_read_proc
        if proc is None:
            compiled = self.schema_info.compiled
            if compiled is None:
                raise InvariantViolation(
                    'a derived relation was queried with a userset subject, but this graph '
                    'index has no compiled boolean plans to evaluate it with (its SchemaInfo '
                    'carries derived families without SchemaInfo.compiled)')
            from .processor import DeltaProcessor
            proc = DeltaProcessor(self, compiled)       # registers itself on this facade
        return proc

    def _derived_read_eval(self, s_pred: str, s_type: str, s_name: str,
                           relation: str, o_type: str, o_name: str) -> bool:
        """Evaluate a derived relation's plan for one userset subject at read time, with
        a REFLEXIVE ``_EvalContext`` (TK144, C5). The same plan the reconcile runs; only
        the context's reads differ (they apply the self-relation)."""
        proc = self._read_processor()
        from .processor import _EvalContext
        plan = proc.compiled.plans[(o_type, relation)]
        # In-progress guard (TK-312): a positive recursion over a data cycle re-enters
        # this evaluation for the same question. Path-based, nothing cached: the
        # re-entrant answer is False, the least-fixpoint reading.
        guard = (s_pred, s_type, s_name, relation, o_type, o_name)
        if guard in self._derived_read_active:
            return False
        self._derived_read_active.add(guard)
        try:
            ctx = _EvalContext(proc, o_type, o_name, reflexive=True)
            return bool(plan.check_fn(ctx, (s_pred, s_type, s_name)))
        finally:
            self._derived_read_active.discard(guard)

    def _check_fenced(self, subject_predicate: str | EllipsisType, s_type: str, s_name: str,
                      relation: str, o_type: str, o_name: str, *, reflexive: bool) -> bool:
        """``check`` with the reflexive flag exposed: the leaf-name fence, then
        ``_check_internal``. The delta processor's ``member_check`` / ``member_stars``
        read DECLARED relations through here, non-reflexively during a reconcile."""
        if (o_type, relation) in self.schema_info.leaf_families:
            return False
        return self._check_internal(subject_predicate, s_type, s_name,
                                    relation, o_type, o_name, reflexive=reflexive)

    def _get_concrete(self, predicate: str, entity_type: str, name: str) -> Node | None:
        try:
            return self.idx.node(predicate, entity_type, name, create_if_missing=False)
        except KeyError:
            return None

    def filter_result(self, res: LookupResult, entity_type: str | None = None,
                      predicate: str | None = None) -> LookupResult:
        """A copy of a ``lookup`` / ``lookup_reverse`` result keeping only the entries of
        one type and/or predicate: every node id, marker, excluded id and implicit
        key whose ``(type, predicate)`` matches every filter given. From ``lookup`` the
        entries are objects (``predicate`` is the relation); from ``lookup_reverse`` they
        are subjects (``predicate`` is ``"..."`` for a bare subject such as a user, or the
        relation of a userset). Both ``None`` returns ``res`` itself. An exclusion always
        has its marker's shape, so the filtered result still reads as "keys, plus every
        subject of a marker's shape, minus the excluded keys". Read it before the next
        write: an id whose node is gone raises ``StaleLookupIds``."""
        # Provenance: TK156 (docs/tk156-lookup-filter-2026-10-19.md D1/D2). A post-filter
        # on purpose: ``lookup`` / ``lookup_reverse`` are content-pinned anchors, and
        # filtering a computed result changes no modelled algorithm.
        matches = shape_filter('filter_result', entity_type, predicate)
        if matches is None:
            return res
        return self._filter_shapes(res, matches)

    def _filter_shapes(self, res: LookupResult, matches) -> LookupResult:
        """A copy of ``res`` keeping the entries whose ``(type, predicate)`` satisfies
        ``matches(type, predicate)``: ``filter_result``'s body, also used by
        ``Store.lookup_reverse`` to drop the subjects ``check`` refuses (TK-304)."""
        nodes = self.idx._node_facts(res.node_ids | res.excluded_node_ids)
        for field_name, ids in (('node_ids', res.node_ids),
                                ('excluded_node_ids', res.excluded_node_ids)):
            missing = sorted(i for i in ids if i not in nodes)
            if missing:
                from zanzibar.setengine.engine import StaleLookupIds
                raise StaleLookupIds(
                    field_name, missing,
                    f'they name no node in store {self.idx.store_id!r}: the lookup result '
                    f'predates a write that removed them, or it came from another store (if a '
                    f'new lookup raises this again while nothing writes, the index is damaged: '
                    f'rebuild it)')

        def keep(ids):
            return {i for i in ids if matches(nodes[i].type, nodes[i].predicate)}
        return LookupResult(
            node_ids=keep(res.node_ids),
            markers={m for m in res.markers if matches(m[0], m[1])},
            excluded_node_ids=keep(res.excluded_node_ids),
            implicit_keys={k for k in res.implicit_keys if matches(k[0], k[2])},
            implicit_excluded_keys={k for k in res.implicit_excluded_keys
                                    if matches(k[0], k[2])})

    def lookup(self, subject_predicate: str | EllipsisType, subject_type: str, subject_name: str) -> LookupResult:
        """Everything the subject can reach. Concrete targets go in node_ids; any wildcard
        node reached becomes a symbolic marker -- never enumerated to concretes.

        Derived relations contribute twice: materialised derived
        edges arrive through the ordinary reachable set, and star-covered memberships
        come from a residue scan (shape in stars and subject not in neg)."""
        # Provenance (moved out of the docstring, TK123 item 14): spec §6; boolean spec §6.
        s_type, s_name = subject_type, subject_name  # TK123 item 7
        s_pred = _norm_pred(subject_predicate)
        if self._reads_self_relation(s_pred, s_type, s_name):
            return self._read_once(lambda widx: widx._lookup(s_pred, s_type, s_name))
        if opened(self.idx.session, self.idx.store_id) is not None:
            return self._lookup(s_pred, s_type, s_name)
        # One statement reads the subject's pairs and residues together (TK-380).
        return self._in_one_statement(
            lambda: self._lookup_matching(s_pred, s_type, s_name, None, None))

    def _lookup(self, s_pred: str, s_type: str, s_name: str) -> LookupResult:
        """``lookup``'s body for a userset subject (on the private copy) and inside a
        write."""
        result = LookupResult()

        # BL-2 symmetric guard -- a CONTRACT, not a repair: no live leak exists
        # on this side (a leaf node is never a closure SUBJECT today; the
        # 2026-08-21 probe found 0 subject-position divergences in 4,833
        # comparisons). It pins the fence's symmetry so a future write path
        # cannot open a subject-side enumeration unnoticed.
        if (s_type, s_pred) in self.schema_info.leaf_families:
            return result

        if (self._reads_self_relation(s_pred, s_type, s_name)
                and not self._moved_anywhere(s_pred, s_type)):
            self._reach = None      # nothing to evaluate on other objects: keep no closure
        if s_name == '*':
            self._collect_reachable(self._w_node(s_type, s_pred, 'any', create=False), result)
        else:
            self._collect_reachable(self._get_concrete(s_pred, s_type, s_name), result)
            if (s_type, s_pred) in self.schema_info.subject_wildcard_shapes:
                self._collect_reachable(self._w_node(s_type, s_pred, 'any', create=False), result)

        if (self._reflexive_reads and s_pred != '...' and s_name != '*'
                and (s_type, s_pred) in self._seed_index):
            self._self_lookup(s_pred, s_type, s_name, result)
            return result
        if self.schema_info.derived_families:
            self._collect_residue_memberships(s_pred, s_type, s_name, result)
        return result

    def _self_lookup(self, s_pred: str, s_type: str, s_name: str, result: LookupResult,
                     o_type: str | None = None, relation: str | None = None) -> None:
        """``lookup`` for a concrete userset subject T:o#p of a declared relation, with
        OpenFGA's implicit userset self-relation (TK144). Untainted answers: the closure
        out of every declared SEED node (and of a witnessed seed shape's ``w_any``), the
        twin of the read's seed probes. Derived answers: the STORED ones, as for a person
        (TK-356), corrected by ``check`` on the subject's own object, relation by relation,
        and on every entity of the relations the schema says the self-relation can move
        elsewhere (``UsersetMoves``). A correction also drops a stored answer that ``check``
        refuses. Keys with no node go to ``implicit_keys``. ``o_type`` / ``relation`` leave
        out every object of another type or relation, before it is read or checked (TK-386);
        with them the caller has already read the stored answers."""
        kind = shape_filter('lookup', o_type, relation)
        wanted = kind or (lambda t, p: True)

        def collect(node: Node | None) -> None:
            if kind is None:
                self._collect_reachable(node, result)
            elif node is not None:
                self._collect_matching_node(node, o_type, relation, result)
        seeds = self._seed_index[(s_type, s_pred)]
        witnessed = None
        for r1 in sorted(seeds):
            if r1 == s_pred or (s_type, r1) in self.schema_info.leaf_families:
                continue
            collect(self._get_concrete(r1, s_type, s_name))
            if (s_type, r1) in self.schema_info.subject_wildcard_shapes:
                if witnessed is None:
                    witnessed = self._entity_has_witness(s_type, s_name)
                if witnessed:
                    collect(self._w_node(s_type, r1, 'any', create=False))
        if kind is None and self.schema_info.derived_families:
            self._collect_residue_memberships(s_pred, s_type, s_name, result)
        decide = [(s_type, s_name, rel) for t, rel in sorted(self._declared_keys())
                  if t == s_type and wanted(t, rel)]
        far = self._moved_anywhere(s_pred, s_type, o_type, relation)
        names = {t: self._entity_names(t) for t in sorted({t for t, _rel in far})}
        decide += [(t, name, rel) for t, rel in far for name in names[t]
                   if (t, name) != (s_type, s_name)]           # its own: decided already
        keys = {(t, name, rel) for t, name, rel in decide
                if self.check(s_pred, s_type, s_name, rel, t, name)}
        refused = [(rel, t, name, '') for t, name, rel in decide if (t, name, rel) not in keys]
        result.node_ids.difference_update(self.idx.resolve_node_ids(refused).values())
        self._add_keys(result, keys)

    def _declared_keys(self) -> frozenset[tuple[str, str]]:
        """Every declared ``(type, relation)`` (the seed table names each one)."""
        return frozenset(self._seed_index)

    def _entity_names(self, entity_type: str) -> list[str]:
        """Names of the concrete entities of a type the index holds a node for."""
        rows = self.idx.session.exec(
            select(Node.name).where(Node.store_id == self.idx.store_id)
            .where(Node.type == entity_type).where(Node.wildcard == '')
        ).all()
        return sorted({n for n in rows if n != '*'})

    def _witnessed_names(self, entity_type: str) -> list[str]:
        """Names whose entity is witnessed (``_entity_has_witness``: a node that is not a
        bridge-only middle) -- the graph twin of the oracle's ``instances``."""
        return [n for n in self._entity_names(entity_type)
                if self._entity_has_witness(entity_type, n)]

    def _add_keys(self, result: LookupResult, keys) -> None:
        """Add ``(type, name, predicate)`` answers: by node id when the node exists,
        else to ``implicit_keys``. Read-only."""
        want = [(p, t, n, '') for (t, n, p) in keys]
        ids = self.idx.resolve_node_ids(want)
        for k in want:
            nid = ids.get(k)
            if nid is not None:
                result.node_ids.add(nid)
            else:
                result.implicit_keys.add((k[1], k[2], k[0]))

    def _residues_that_can_grant(self, s_type: str, s_pred: str, s_name: str
                                 ) -> tuple[Any, Any]:
        """``(the upos column, the condition)`` for the residue rows that can grant this
        subject. ``upos`` holds userset ids alone (TK-381), so for a bare subject only a row
        with a star can, and its ``upos`` is given as empty. A userset is granted by a star or
        by ``upos``, so the other rows it needs are those ``ResidueRef`` says record it
        (TK-356)."""
        starred = col(Residue.stars) != '[]'
        if s_pred == '...':
            return literal_column("'[]'"), starred
        if s_name == '*':
            return col(Residue.upos), starred
        recording = _select(col(ResidueRef.object_node_id)).where(
            col(ResidueRef.store_id) == self.idx.store_id,
            col(ResidueRef.subject_node_id).in_(
                self._node_ids_where(s_type, s_pred, s_name, None)))
        return col(Residue.upos), or_(starred, col(Residue.object_node_id).in_(recording))

    def _collect_residue_memberships(self, s_pred: str, s_type: str, s_name: str,
                                     result: LookupResult) -> None:
        self.idx.read_pairs(
            lambda: self._membership_rows(s_pred, s_type, s_name, result),
            lambda: result.node_ids.update(pairreads.residue_grants(
                self.idx.session, self.idx.store_id, (s_type, s_pred, s_name))))

    def _membership_rows(self, s_pred: str, s_type: str, s_name: str,
                         result: LookupResult) -> None:
        """``_collect_residue_memberships`` of a store on rows, in one statement."""
        # The subject's id comes from the statement that reads its exclusions.
        subject_id = (cast(null(), Integer) if s_name == '*' else self._node_ids_where(
            s_type, s_pred, s_name, None).scalar_subquery())
        upos, grants = self._residues_that_can_grant(s_type, s_pred, s_name)
        nothing = cast(null(), String)      # typed, or PostgreSQL refuses the union
        query: Any = _select(
            col(Residue.object_node_id), col(Residue.stars), col(Residue.neg), upos, subject_id
        ).where(col(Residue.store_id) == self.idx.store_id, grants)
        # A userset also asks ``ResidueRef``, which a set store does not write: the statement
        # then asks the form too. Residue rows are alike in both.
        asks_refs = s_pred != '...' and s_name != '*'
        if asks_refs:
            query = union_all(query, pairform.rows_guard(
                self.idx.store_id, pairform.minus_one(), nothing, nothing, nothing,
                cast(null(), Integer)))
        rows: Iterable[Sequence[Any]] = self.idx.session.execute(query)
        if asks_refs:
            rows = list(rows)
            if any(row[0] == -1 for row in rows):
                raise pairform._OtherForm
        result.node_ids |= self._granted_by_residues(s_type, s_pred, rows)

    # ------------------------------------------------------------------ #
    # ``lookup`` of one object type and/or relation
    # ------------------------------------------------------------------ #

    def _lookup_filtered(self, subject_predicate: str | EllipsisType, s_type: str, s_name: str,
                         o_type: str | None, relation: str | None) -> LookupResult:
        """``filter_result(lookup(subject), o_type, relation)``, reading only what that
        keeps (TK-386). ``lookup`` itself is used inside a write call."""
        if opened(self.idx.session, self.idx.store_id) is not None:
            return self.filter_result(
                self.lookup(subject_predicate, s_type, s_name), o_type, relation)
        s_pred = _norm_pred(subject_predicate)
        if self._reads_self_relation(s_pred, s_type, s_name):
            return self._read_once(lambda widx: widx._lookup_matching(
                s_pred, s_type, s_name, o_type, relation))
        return self._in_one_statement(
            lambda: self._lookup_matching(s_pred, s_type, s_name, o_type, relation))

    def _in_one_statement(self, read: Callable[[], LookupResult]) -> LookupResult:
        """``read``, one statement unless the schema has more wildcard shapes than one asks
        for: then it is compared as any read of several (``_at_one_moment``)."""
        if len(self._wildcard_shapes()) > pairreads.KEYS_PER_STATEMENT:
            return self._at_one_moment(read)
        return read()

    def _lookup_matching(self, s_pred: str, s_type: str, s_name: str, o_type: str | None,
                         relation: str | None) -> LookupResult:
        """``_lookup``'s body for one kind of object. One statement reads the subject's pairs
        and residues together; a userset that applies the self-relation then takes
        ``_self_lookup``."""
        result = LookupResult()
        if (s_type, s_pred) in self.schema_info.leaf_families:
            return result
        star = ('any' if s_name == '*' or (s_type, s_pred) in self.schema_info.subject_wildcard_shapes
                else None)
        itself = self._reads_self_relation(s_pred, s_type, s_name)
        if itself and not self._moved_anywhere(s_pred, s_type, o_type, relation):
            self._reach = None
        self._collect_matching((s_type, s_pred, s_name), star, o_type, relation, result,
                               residues=True)
        if itself:
            self._keep_reach((s_type, s_pred, s_name), star, o_type, relation)
            self._self_lookup(s_pred, s_type, s_name, result, o_type, relation)
        return result

    def _collect_matching_node(self, node: Node, o_type: str | None, relation: str | None,
                               result: LookupResult) -> None:
        """What one node reaches, of one kind."""
        subject = (node.type, node.predicate, node.name)
        star = node.wildcard or None
        self._collect_matching(subject, star, o_type, relation, result, residues=False)
        self._keep_reach(subject, star, o_type, relation)

    def _keep_reach(self, subject: tuple[str, str, str], star: str | None,
                    o_type: str | None, relation: str | None) -> None:
        """On ``_read_once``'s private copy, when derived objects of the kind are about to be
        checked one by one: keep who the subject's nodes reach, as ``_collect_reachable``
        does, so those checks do not each read it. The caller unsets ``_reach`` when there
        are no such objects."""
        if self._reach is None:
            return
        s_type, s_pred, s_name = subject
        for node_id, in self.idx.session.execute(
                self._node_ids_where(s_type, s_pred, s_name, star)).all():
            self._reach['from', node_id] = self.idx.lookup_reachable(node_id)

    def _derived_of(self, o_type: str | None, relation: str | None) -> list[tuple[str, str]]:
        return [(t, p) for t, p in self.schema_info.derived_families
                if (o_type is None or t == o_type) and (relation is None or p == relation)]

    def _collect_matching(self, subject: tuple[str, str, str], star: str | None,
                          o_type: str | None, relation: str | None, result: LookupResult, *,
                          residues: bool) -> None:
        """Add the objects of one kind that the subject's node, its shape's wildcard node
        (``star``), or with ``residues`` a residue gives it."""
        derived = self._derived_of(o_type, relation) if residues else []
        self.idx.read_pairs(
            lambda: self._matching_rows(subject, star, o_type, relation, derived, result),
            lambda: self._matching_sets(subject, star, o_type, relation, derived, result))

    def _matching_rows(self, subject: tuple[str, str, str], star: str | None,
                       o_type: str | None, relation: str | None,
                       derived: list[tuple[str, str]], result: LookupResult) -> None:
        store = self.idx.store_id
        s_type, s_pred, s_name = subject
        # Typed, or PostgreSQL refuses the union.
        nothing, no_id = cast(null(), String), cast(null(), Integer)
        kind: list[Any] = [col(Node.store_id) == store]
        if o_type is not None:
            kind.append(col(Node.type) == o_type)
        if relation is not None:
            kind.append(col(Node.predicate) == relation)
        query: Any = _select(
            col(Node.id), col(Node.wildcard), col(Node.type), col(Node.predicate),
            nothing.label('stars'), nothing.label('neg'), nothing.label('upos'),
            no_id.label('subject_id')
        ).select_from(Edge).join(Node, col(Node.id) == col(Edge.object_id)).where(
            *kind, col(Edge.store_id) == store, col(Edge.indirect_edge_count) > 0,
            col(Edge.subject_id).in_(self._node_ids_where(s_type, s_pred, s_name, star)))
        branches: list[Any] = [query]
        if derived:
            subject_id = (no_id if s_name == '*' else self._node_ids_where(
                s_type, s_pred, s_name, None).correlate(None).scalar_subquery())
            upos, grants = self._residues_that_can_grant(s_type, s_pred, s_name)
            residue = _select(
                col(Node.id), col(Node.wildcard), col(Node.type), col(Node.predicate),
                col(Residue.stars), col(Residue.neg), upos, subject_id.label('subject_id')
            ).select_from(Residue).join(Node, col(Node.id) == col(Residue.object_node_id)).where(
                col(Residue.store_id) == store, grants)
            # Of every kind: no condition on the node, so the store's residues lead, not its
            # nodes (a node's residue is its own store's).
            if o_type is not None or relation is not None:
                residue = residue.where(
                    col(Node.store_id) == store,
                    col(Node.type).in_(sorted({t for t, _ in derived})),
                    col(Node.predicate).in_(sorted({p for _, p in derived})))
            branches.append(residue)
        branches.append(pairform.rows_guard(
            store, cast(null(), Integer), nothing, nothing, nothing, nothing, nothing, nothing,
            pairform.minus_one()))

        leaf_families = self.schema_info.leaf_families
        marked, ids, markers = False, set(), []
        residues: list[tuple] = []
        # Not held twice: a subject may reach millions of nodes.
        for (id_, wildcard, type_, predicate, stars, neg, upos,
             subject_id_) in self.idx.session.connection().execute(union_all(*branches)):
            if subject_id_ == -1:
                marked = True
            elif stars is not None:
                residues.append((id_, stars, neg, upos, subject_id_))
            elif (type_, predicate) in leaf_families:       # BL-2: leaves never surface
                continue
            elif wildcard == '':
                ids.add(id_)
            else:
                markers.append((type_, predicate, wildcard))
        if marked:
            raise pairform._OtherForm
        result.node_ids.update(ids)
        result.node_ids.update(self._granted_by_residues(s_type, s_pred, residues))
        result.markers.update(markers)

    def _matching_sets(self, subject: tuple[str, str, str], star: str | None,
                       o_type: str | None, relation: str | None,
                       derived: list[tuple[str, str]], result: LookupResult) -> None:
        """The same on pairs stored as sets, leaf families not read at all."""
        ids, markers = pairreads.reached_of(
            self.idx.session, self.idx.store_id, subject, star, o_type, relation,
            [s for s in self._wildcard_shapes()
             if (o_type is None or s[0] == o_type) and (relation is None or s[1] == relation)],
            bool(derived))
        result.node_ids.update(ids)
        result.markers.update(markers)

    def _wildcard_shapes(self) -> list[tuple[str, str, str]]:
        """Every ``(type, predicate, variant)`` a listed wildcard node can have."""
        info = self.schema_info
        shapes = sorted(
            {(t, p, 'any') for t, p in info.subject_wildcard_shapes | info.bridged_in_shapes}
            | {(t, p, 'all') for t, p in info.object_wildcard_shapes | info.bridged_out_shapes})
        return [s for s in shapes if s[:2] not in info.leaf_families]

    def lookup_reverse(self, relation: str, object_type: str, object_name: str) -> LookupResult:
        """Everything that can reach the object. Symmetric with lookup: w_all/w_any nodes
        in the reverse set become symbolic markers (e.g. 'every T#P').

        On a derived relation: concretes are the derived edges'
        subjects; the residue's stars render as the existing symbolic markers (variant
        'any': subject-side coverage) and its neg fills ``excluded_node_ids`` so
        "everyone of shape S except these" is representable without enumeration."""
        # Provenance (moved out of the docstring, TK123 item 14): boolean spec §6.
        o_type, o_name = object_type, object_name  # TK123 item 7
        return self._at_one_moment(lambda: self._lookup_reverse(relation, o_type, o_name))

    def _lookup_reverse(self, relation: str, o_type: str, o_name: str) -> LookupResult:
        """``lookup_reverse``'s body: several statements, so only under ``_at_one_moment``
        or inside a write."""
        result = LookupResult()

        # BL-2 fence, mirroring check's False (and the X2 empty-not-raise
        # precedent just below): a leaf family is storage-internal, and
        # enumerating one hands out a whole operand set -- the negative leaf
        # of `viewer: editor but not banned` enumerates everyone banned.
        if (o_type, relation) in self.schema_info.leaf_families:
            return result

        if (o_type, relation) in self.schema_info.derived_families:
            if o_name == '*':
                # object wildcards on derived relations are compile-rejected
                # (decision 15): no object-star state can exist, so mirror the
                # check path's False (P7 #3) with the empty result instead of the
                # reserved-name ValueError (lookup gate X2)
                return result
            if self._reflexive_reads:
                return self._read_once(
                    lambda widx: widx._derived_reverse(relation, o_type, o_name))
            return self._derived_reverse(relation, o_type, o_name)

        if o_name == '*':
            self._collect_reverse(self._w_node(o_type, relation, 'all', create=False), result)
        else:
            self._collect_reverse(self._get_concrete(relation, o_type, o_name), result)
            if (o_type, relation) in self.schema_info.object_wildcard_shapes:
                self._collect_reverse(self._w_node(o_type, relation, 'all', create=False), result)
        if self._reflexive_reads:
            self._add_keys(result, self._self_reverse_extra(
                [(relation, o_type, o_name)], self.idx._node_facts(result.node_ids).values(),
                result.markers))
        return result

    def _derived_reverse(self, relation: str, o_type: str, o_name: str) -> LookupResult:
        """``lookup_reverse`` of a derived relation on one concrete object."""
        result = LookupResult()
        self._collect_reverse(self._get_concrete(relation, o_type, o_name), result)
        stars, neg, upos = self._residue_state(relation, o_type, o_name)
        for (t, p) in stars:
            result.markers.add((t, p, 'any'))
        result.excluded_node_ids |= neg
        result.node_ids |= upos            # edge-free userset memberships (P4)
        if self._reflexive_reads:
            self._self_reverse_derived(relation, o_type, o_name, result)
        return result

    def _at_one_moment(self, read: Callable[[], Any]) -> Any:
        """``read()`` of several statements, answered from one moment: made again when a
        commit moved the index meanwhile and, after ``TRIES_BEFORE_LOCK`` of those, made once
        where none can (``core.one_state``: index writers wait for it). Where that cannot be
        had, refused (``StaleLookupIds``) after ``LOOKUP_TRIES``. Never returns an unverified
        answer. Inside a write (the store is locked) or inside another such call it is just
        ``read()``."""
        # Provenance: TK-318, TK-380, TK-387; a retry first, so a quiet read takes no lock.
        if self._guarded.on or opened(self.idx.session, self.idx.store_id) is not None:
            return read()
        self._guarded.on = True
        why_not = None
        try:
            for tried in range(LOOKUP_TRIES):
                if tried == TRIES_BEFORE_LOCK:
                    with one_state(self.idx.session, self.idx.store_id) as why_not:
                        if why_not is None:
                            return read()
                before = self._position()
                try:
                    answer = read()
                except DBAPIError:
                    raise
                except Exception:   # rows of two moments may not even decode
                    if self._position() == before:
                        raise
                    continue
                if self._position() == before:
                    return answer
        finally:
            self._guarded.on = False
        from zanzibar.setengine.engine import _KeptMoving
        raise _KeptMoving('node_ids', [], f'other writes changed the index during each of '
                          f'{LOOKUP_TRIES} attempts to read it, and they could not be held '
                          f'off: {why_not}')

    def _read_once(self, answer: Callable[[WildcardIndex], LookupResult]) -> LookupResult:
        """``_at_one_moment`` for a lookup that decides many usersets by a ``check`` each,
        without reading the same rows again for each of them.

        Each attempt runs on a private copy of this index that keeps what it read: nodes,
        stored parents and grants, and who reaches a node. The copy is dropped when
        the attempt returns or raises, and no other thread, session or store can reach it."""
        def attempt() -> LookupResult:
            if self._self_read_proc is None and self.schema_info.compiled is None:
                return answer(self)
            reader, proc = copy.copy(self), copy.copy(self._read_processor())
            reader.idx = proc.idx = copy.copy(self.idx)
            reader._self_read_proc, proc.widx = proc, reader
            reader._derived_read_active = set()
            proc._stored_cache_stats = dict(proc._stored_cache_stats)
            kept = reader.idx._node_cache, proc._stored_cache, reader._reach = (
                _Kept(), _Kept(), _Kept())
            try:
                return answer(reader)
            finally:    # the copies name each other, so they can outlive this call: empty them
                for rows in kept:
                    rows.clear()
        return self._at_one_moment(attempt)

    def _position(self) -> tuple[Any, ...]:
        """Moves with every commit that changes who reaches what: the newest outbox row (each
        such change writes one, and so does a rebuild) and the generation (a rebuild starts a new
        one; either alone shows a rebuild). ``_also_moves`` adds ``Store``'s cursor, which moves
        with every write applied, one that left no outbox row too."""
        store = self.idx.store_id
        newest = _select(func.max(col(DeltaOutbox.id))).where(
            col(DeltaOutbox.store_id) == store).scalar_subquery()
        generation = self._generation_query().scalar_subquery()
        return tuple(self.idx.session.execute(
            _select(newest, generation, *self._also_moves)).one())

    def _generation_query(self) -> Any:
        return _select(col(IndexGeneration.generation)).where(
            col(IndexGeneration.store_id) == self.idx.store_id)

    def _self_reverse_extra(self, targets: list[tuple[str, str, str]], reaching: Iterable[Any],
                            markers) -> set[tuple[str, str, str]]:
        """The userset members OpenFGA's self-relation adds to UNTAINTED ``targets``,
        ``(relation, type, name)`` (a leaf family included, for internal use), given
        their ordinary reverse result, nodes and markers (TK144). Exact, no ``check``
        needed: the twin of the read's seed probes. ``T:o#p`` is a member iff some seed ``r1`` of ``(T, p)`` has
        ``(T, o, r1)`` equal to the target or reaching it -- so every plain userset node
        ``(T, o, r1)`` of the reverse result, and the target itself, contributes
        ``T:o#p`` for every ``p`` it is a seed of; a userset ``w_any(T, r1)`` marker
        contributes it for every WITNESSED entity ``T:o`` (seed shapes ``r1 != p`` only:
        the marker already covers its own shape)."""
        out: set[tuple[str, str, str]] = set()
        members = [(t, n, r) for r, t, n in targets if n != '*']
        for rn in reaching:
            if rn.wildcard == '' and rn.predicate != '...':
                members.append((rn.type, rn.name, rn.predicate))
        for (t, n, r1) in members:
            for p in self._sub_index.get((t, r1), ()):
                out.add((t, n, p))
        for (t, r1, variant) in sorted(markers):
            if variant != 'any' or r1 == '...':
                continue
            subs = sorted(p for p in self._sub_index.get((t, r1), ()) if p != r1)
            if not subs:
                continue
            for n in self._witnessed_names(t):
                out.update((t, n, p) for p in subs)
        return out

    def _untainted_reverse_userset_keys(self, targets: list[tuple[str, str, str]]
                                        ) -> set[tuple[str, str, str]]:
        """Every userset member (as a key) of these untainted ``(relation, type, name)``,
        leaf families included, under the self-relation (TK144): the ordinary reverse
        closure plus ``_self_reverse_extra``. A candidate source for the derived case."""
        reached = self.idx._usersets_reaching(self.idx.resolve_node_ids(
            [(r, t, n, '') for r, t, n in targets]
            + [(r, t, '*', 'all') for r, t, _n in targets
               if (t, r) in self.schema_info.object_wildcard_shapes]).values())
        if self._reach is not None:
            for object_id, nodes in reached.items():
                self._reach['to', object_id] = set(nodes)
        found = [n for nodes in reached.values() for n in nodes.values()
                 if (n.type, n.predicate) not in self.schema_info.leaf_families]
        return ({(n.type, n.name, n.predicate) for n in found if n.wildcard == ''}
                | self._self_reverse_extra(targets, found, {
                    (n.type, n.predicate, n.wildcard) for n in found if n.wildcard != ''}))

    def _usersets_to_decide(self, relation: str, o_type: str, o_name: str
                            ) -> set[tuple[str, str, str]]:
        """A SUPERSET of the userset subjects whose membership in the derived ``(o_type,
        o_name, relation)`` can differ from the stored answer, in either direction (TK-356):
        the usersets of the object itself and, for a shape the self-relation can move on
        other objects, those ``_userset_candidates`` finds. Invariant: its size follows
        what the object reads, not the size of the store."""
        declared = self._declared_keys()
        out = {(o_type, o_name, p) for t, p in declared
               if t == o_type and (p == relation or self._moved(
                   p, t, o_type, relation, own_object=True))}
        far = {(t, p) for t, p in declared
               if self._moved(p, t, o_type, relation, own_object=False)}
        if not far:
            return out
        return out | {(t, n, p) for t, n, p in self._userset_candidates(relation, o_type, o_name)
                      if (t, p) in far}

    def _userset_candidates(self, relation: str, o_type: str, o_name: str
                            ) -> set[tuple[str, str, str]]:
        """Walk the plan down from one derived key, both polarities of every operand, and
        collect every userset member of the operands under the self-relation (TK144): a
        userset no operand is reached by answers as it would without it. A stack and not
        recursion, so data as deep as it likes is walked; each key once."""
        proc = self._read_processor()
        tainted = proc.compiled.tainted
        out: set[tuple[str, str, str]] = set()
        plain: list[tuple[str, str, str]] = []
        todo = [(relation, o_type, o_name)]
        seen: set[tuple[str, str, str]] = set()
        while todo:
            key = todo.pop()
            if key in seen:
                continue
            seen.add(key)
            rel, ot, on = key
            out.add((ot, on, rel))
            plan = proc.compiled.plans[(ot, rel)]
            for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True):
                if spec.kind == 'closure':
                    plain.append((spec.predicate, ot, on))
                elif spec.kind == 'derived-computed':
                    todo.append((spec.predicate, ot, on))
                elif spec.kind == 'derived-userset':
                    t, p = node.subject_type, node.subject_predicate
                    for xn in proc.stored_userset_subjects(ot, on, spec.predicate, t, p):
                        out.add((t, xn, p))
                        todo.append((p, t, xn))
                elif spec.kind == 'derived-ttu':
                    target = node.target_rel
                    for (pt, pn) in proc.tupleset_parents(ot, on, node.tupleset_rel,
                                                          node.parent_types):
                        out.add((pt, pn, target))
                        if (pt, target) in tainted:
                            todo.append((target, pt, pn))
                        elif (pt, target) in self._seed_index:
                            plain.append((target, pt, pn))
        return out | self._untainted_reverse_userset_keys(plain)

    def _self_reverse_derived(self, relation: str, o_type: str, o_name: str,
                              result: LookupResult) -> None:
        """Correct a derived ``lookup_reverse`` for the self-relation (TK144): every
        userset the stored answer may be wrong about is decided by ``check`` and
        moved between ``node_ids`` / ``implicit_keys`` (member) and the marker exclusions
        ``excluded_node_ids`` / ``implicit_excluded_keys`` (covered but refused)."""
        cands = self._usersets_to_decide(relation, o_type, o_name)
        markers_any = {(t, p) for (t, p, v) in result.markers if v == 'any'}
        want = sorted(cands)
        ids = self.idx.resolve_node_ids([(p, t, n, '') for (t, n, p) in want])
        for (t, n, p) in want:
            if n == '*' or p == '...':
                continue
            member = self.check(p, t, n, relation, o_type, o_name)
            covered = (t, p) in markers_any
            nid = ids.get((p, t, n, ''))
            if nid is not None:
                if member:
                    result.excluded_node_ids.discard(nid)
                    if not covered:
                        result.node_ids.add(nid)
                else:
                    result.node_ids.discard(nid)
                    if covered:
                        result.excluded_node_ids.add(nid)
            else:
                key = (t, n, p)
                if member:
                    result.implicit_excluded_keys.discard(key)
                    if not covered:
                        result.implicit_keys.add(key)
                else:
                    result.implicit_keys.discard(key)
                    if covered:
                        result.implicit_excluded_keys.add(key)

    # ------------------------------------------------------------------ #
    # Lookups of ONE shape, as a bitmap
    # ------------------------------------------------------------------ #
    # Provenance: I-plan 3.5 (docs/tk335-roaring-index-plan-2026-12-23.md), TK-380, TK-387. At
    # READ COMMITTED each statement sees its own moment: a grant to everyone and one person's
    # block, committed together between two, could show that person as allowed. So a person's
    # grants are read in ONE statement (a later one only names or numbers them), and a read of
    # several (a userset's) is compared and made again (``_at_one_moment``).

    def lookup_bitmap(self, subject_predicate: str | EllipsisType, subject_type: str,
                      subject_name: str, *, object_type: str, relation: str,
                      ids: IdSource | None = None, ops: Codec | None = None,
                      watermark: int | None = None) -> BitmapLookup:
        """Which objects of one type may the subject see, as one compressed set of integers:
        ``lookup`` for one ``(object_type, relation)``.

        The integers are the library's own unless ``ids`` says otherwise; ``ops`` is the set
        implementation that writes the bytes. An allowed name without an integer is only listed
        in ``unmapped``: a filter that ignores it leaves that row out. Like every read here it
        refuses no undeclared name: the answer is then empty. ``watermark`` is only passed on
        to the answer."""
        require_id_source('lookup_bitmap', ids)
        s_pred = _norm_pred(subject_predicate)
        if self._reads_self_relation(s_pred, subject_type, subject_name) and not self._guarded.on:
            return self._at_one_moment(lambda: self.lookup_bitmap(
                s_pred, subject_type, subject_name, object_type=object_type, relation=relation,
                ids=ids, ops=ops, watermark=watermark))
        if ids is None:
            numbered = self._forward_ordinals(s_pred, subject_type, subject_name, object_type,
                                              relation, ops, watermark)
            if numbered is not None:
                return numbered
        def by_name() -> BitmapLookup:
            names, everything = self._forward_names(s_pred, subject_type, subject_name,
                                                    object_type, relation)
            return self._as_bitmap(names, everything, set(), object_type, ids, ops, watermark)
        return self._of_one_build(ids, by_name)

    def _of_one_build(self, ids: IdSource | None,
                      answer: Callable[[], BitmapLookup]) -> BitmapLookup:
        """``answer()``, which reads names and then numbers them. In the library's integers the
        numbering must be of the build the names were read from, or a name gone since would
        have none: else it is made again, and in the end refused."""
        if ids is not None:                 # the caller's own integers
            return answer()
        session = self.idx.session
        for _ in range(NAMING_ATTEMPTS):
            built = session.execute(self._generation_query()).scalar()
            try:
                found = answer()
            except ValueError:              # a refused name had no number
                if session.execute(self._generation_query()).scalar() == built:
                    raise
                continue
            assert found.scope is not None
            if found.scope.generation == built:
                return found
        raise self._stale_ids()

    def _forward_ordinals(self, s_pred: str, s_type: str, s_name: str, o_type: str,
                          relation: str, ops: Codec | None,
                          watermark: int | None) -> BitmapLookup | None:
        """``lookup_bitmap`` in the library's own integers: from node ids to ordinals, naming
        only what has none. The numbering is of the build the ids are of; a node gone between
        the two reads, or a new build, means all is read again, and in the end a refusal. None
        for a userset subject allowed on an object that has no node, which only the names path
        can list."""
        from .id_map import GRAPH_ID_MAP, numbers_of
        session, store = self.idx.session, self.idx.store_id
        for _ in range(NAMING_ATTEMPTS):
            built = session.execute(self._generation_query()).scalar()
            if self._reads_self_relation(s_pred, s_type, s_name):
                if (s_type, s_pred) in self.schema_info.leaf_families:
                    return None
                res = self._lookup_filtered(s_pred, s_type, s_name, o_type, relation)
                if res.implicit_keys:
                    return None
                ids = BitMap(res.node_ids)
                everything = (o_type, relation, 'all') in res.markers
            else:
                ids, everything = self._forward_ids(s_pred, s_type, s_name, o_type, relation)
            generation, ordinals, nameless, gone = numbers_of(
                session, store, ids, o_type, relation)
            if not ids or (not gone and generation is not None and generation == built):
                break
        else:       # without a map at all the next step refuses, and says what to do
            if session.execute(self._generation_query()).scalar() is not None:
                raise self._stale_ids()
        if generation is None:      # nothing to number: ask the map, which refuses without one
            scope = LibraryIds(session.connection(), GRAPH_ID_MAP, store_id=store,
                               entity_type=o_type).resolve_ids([]).scope
            ordinals = ordinals[:0]
        else:
            scope = OrdinalScope(GRAPH_ID_MAP, store, o_type, generation)
        if len(set(ordinals)) != len(ordinals):
            raise InvariantViolation(f'two names of type {o_type!r} have one ordinal')
        if ops is None:
            from zanzibar.setengine.setops import DEFAULT_SETOPS
            ops = DEFAULT_SETOPS
        return BitmapLookup.from_ids(ordinals, ops, covers_all=everything, unmapped=nameless,
                                     scope=scope, watermark=watermark)

    def lookup_reverse_bitmap(self, relation: str, object_type: str, object_name: str, *,
                              subject_type: str, subject_predicate: str | EllipsisType = '...',
                              ids: IdSource | None = None, ops: Codec | None = None,
                              watermark: int | None = None) -> BitmapLookup:
        """Which subjects of one type have the relation on the object, as one compressed set of
        integers: ``lookup_reverse`` for one ``(subject_type, subject_predicate)``."""
        require_id_source('lookup_reverse_bitmap', ids)
        if (self._reflexive_reads and _norm_pred(subject_predicate) != '...'
                and not self._guarded.on):              # several statements
            return self._at_one_moment(lambda: self.lookup_reverse_bitmap(
                relation, object_type, object_name, subject_type=subject_type,
                subject_predicate=subject_predicate, ids=ids, ops=ops, watermark=watermark))
        def by_name() -> BitmapLookup:
            names, everyone, excluded = self._reverse_names(
                relation, object_type, object_name, subject_type, _norm_pred(subject_predicate))
            return self._as_bitmap(names, everyone, excluded, subject_type, ids, ops, watermark)
        return self._of_one_build(ids, by_name)

    def _as_bitmap(self, names: set[str], covers_all: bool, excluded: set[str],
                   entity_type: str, ids: IdSource | None, ops: Codec | None,
                   watermark: int | None) -> BitmapLookup:
        if ids is None:
            from .id_map import GRAPH_ID_MAP
            ids = LibraryIds(self.idx.session.connection(), GRAPH_ID_MAP,
                             store_id=self.idx.store_id, entity_type=entity_type)
        if ops is None:
            from zanzibar.setengine.setops import DEFAULT_SETOPS
            ops = DEFAULT_SETOPS
        return resolve_lookup(names, ids, ops, covers_all=covers_all, excluded=excluded,
                              watermark=watermark)

    def _node_ids_where(self, entity_type: str, predicate: str, name: str, star: str | None):
        """A query for the ids of the concrete node ``name`` and, when ``star`` names a
        variant, the shape's wildcard node. A ``'*'`` name has only the latter."""
        which = [and_(col(Node.name) == name, col(Node.wildcard) == '')] if name != '*' else []
        if star is not None:
            which.append(and_(col(Node.name) == '*', col(Node.wildcard) == star))
        # The names in a list of their own: under the ``or`` alone SQLite reads every node of
        # the type to find these two.
        names = sorted({name, '*'} if star is not None else {name})
        return _select(col(Node.id)).where(
            col(Node.store_id) == self.idx.store_id, col(Node.type) == entity_type,
            col(Node.predicate) == predicate, col(Node.name).in_(names), or_(*which))

    def _reads_self_relation(self, s_pred: str, s_type: str, s_name: str) -> bool:
        """Whether a lookup for this subject applies the userset self-relation (TK144)."""
        return (self._reflexive_reads and s_pred != '...' and s_name != '*'
                and (s_type, s_pred) in self._seed_index)

    def _forward_names(self, s_pred: str, s_type: str, s_name: str, o_type: str,
                       relation: str) -> tuple[set[str], bool]:
        """The names of the ``o_type`` objects the subject has ``relation`` on, and whether it
        has it on every object of the type. There are never exceptions to the latter: object
        wildcards under a boolean relation are refused with the schema."""
        info = self.schema_info
        if (s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families:
            return set(), False
        if self._reads_self_relation(s_pred, s_type, s_name):
            res = self._lookup_filtered(s_pred, s_type, s_name, o_type, relation)
            names, gone = pairreads.names_of(self.idx.session, self.idx.store_id,
                                             BitMap(res.node_ids), o_type, relation)
            if gone:                            # left out, an answer of another moment
                raise self._stale_ids()
            return (names | {n for _t, n, _p in res.implicit_keys},
                    (o_type, relation, 'all') in res.markers)

        star = ('any' if s_name == '*' or (s_type, s_pred) in info.subject_wildcard_shapes
                else None)
        derived = (o_type, relation) in info.derived_families
        return self.idx.read_pairs(
            lambda: self._forward_rows(s_pred, s_type, s_name, o_type, relation, star, derived,
                                       col(Node.name), String),
            lambda: self._forward_sets(s_pred, s_type, s_name, o_type, relation, star, derived))

    def _forward_ids(self, s_pred: str, s_type: str, s_name: str, o_type: str,
                     relation: str) -> tuple[BitMap, bool]:
        """``_forward_names`` by node id, for a subject that does not read the self-relation."""
        info = self.schema_info
        if (s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families:
            return BitMap(), False
        star = ('any' if s_name == '*' or (s_type, s_pred) in info.subject_wildcard_shapes
                else None)
        derived = (o_type, relation) in info.derived_families

        def rows() -> tuple[BitMap, bool]:
            found, everything = self._forward_rows(
                s_pred, s_type, s_name, o_type, relation, star, derived, col(Node.id), Integer)
            return BitMap(found), everything
        return self.idx.read_pairs(rows, lambda: self._set_ids(
            s_pred, s_type, s_name, o_type, relation, star, derived))

    def _forward_rows(self, s_pred: str, s_type: str, s_name: str, o_type: str,
                      relation: str, star: str | None, derived: bool, answer: Any,
                      answer_type: Any) -> tuple[set, bool]:
        """``_forward_names`` of pairs stored as rows, in one statement; ``answer`` is the
        node column the answer is made of."""
        store = self.idx.store_id
        # Typed, or PostgreSQL refuses the union.
        nothing, no_id = cast(null(), String), cast(null(), Integer)
        shape = (col(Node.store_id) == store, col(Node.type) == o_type,
                 col(Node.predicate) == relation)
        query: Any = _select(
            answer.label('answer'), col(Node.wildcard), nothing.label('stars'),
            nothing.label('neg'), nothing.label('upos'), no_id.label('subject_id')
        ).select_from(Edge).join(Node, col(Node.id) == col(Edge.object_id)).where(
            *shape, col(Edge.store_id) == store, col(Edge.indirect_edge_count) > 0,
            col(Edge.subject_id).in_(self._node_ids_where(s_type, s_pred, s_name, star)))
        branches: list[Any] = [query]
        if derived:
            # The subject's id comes from this statement too: "it has no node", read earlier,
            # would let a star through that now excludes it by that id.
            subject_id = (no_id if s_name == '*' else self._node_ids_where(
                s_type, s_pred, s_name, None).correlate(None).scalar_subquery())
            upos, grants = self._residues_that_can_grant(s_type, s_pred, s_name)
            branches.append(_select(
                answer, col(Node.wildcard), col(Residue.stars), col(Residue.neg), upos,
                subject_id.label('subject_id')
            ).select_from(Residue).join(Node, col(Node.id) == col(Residue.object_node_id)).where(
                *shape, col(Residue.store_id) == store, grants))
        branches.append(pairform.rows_guard(
            store, cast(null(), answer_type), nothing, nothing, nothing, nothing,
            pairform.minus_one()))

        found: set = set()
        everything = False
        residues: list[tuple] = []
        for value, wildcard, stars, neg, upos, subject_id in self.idx.session.execute(
                union_all(*branches)):
            if subject_id == -1:
                raise pairform._OtherForm
            if stars is not None:
                residues.append((value, stars, neg, upos, subject_id))
            elif wildcard == '':                                # a closure row
                found.add(value)
            elif wildcard == 'all':         # ``any`` here is a by-product and claims nothing
                everything = True
        found |= self._granted_by_residues(s_type, s_pred, residues)
        return found, everything

    def _set_ids(self, s_pred: str, s_type: str, s_name: str, o_type: str, relation: str,
                 star: str | None, derived: bool) -> tuple[BitMap, bool]:
        """The answer on pairs stored as sets, by node id, from one statement."""
        return pairreads.forward(self.idx.session, self.idx.store_id, (s_type, s_pred, s_name),
                                 star, o_type, relation, derived)

    def _forward_sets(self, s_pred: str, s_type: str, s_name: str, o_type: str,
                      relation: str, star: str | None, derived: bool) -> tuple[set[str], bool]:
        """``_forward_names`` of pairs stored as sets: one statement says which ids are
        granted, and they are named after it. An id never gets a second name; one whose node
        is gone by then means a commit landed, and all is read again, and in the end refused."""
        session, store = self.idx.session, self.idx.store_id
        for _ in range(NAMING_ATTEMPTS):
            ids, everything = self._set_ids(s_pred, s_type, s_name, o_type, relation, star,
                                            derived)
            names, gone = pairreads.names_of(session, store, ids, o_type, relation)
            if not gone:
                return names, everything
        raise self._stale_ids()

    @staticmethod
    def _stale_ids() -> Exception:
        from zanzibar.setengine.engine import StaleLookupIds
        return StaleLookupIds('node_ids', [], 'a write removed their nodes meanwhile')

    def _granted_by_residues(self, s_type: str, s_pred: str,
                             residues: Iterable[Sequence[Any]]) -> set:
        """Which objects ``(object, stars, neg, upos, subject id)`` of residues grant the
        subject, ``object`` being whatever stands for it (a name or a node id)."""
        found: set = set()
        want = [s_type, s_pred]
        # Residues mostly repeat the same few lists, and there may be one for every object.
        loads = functools.lru_cache(maxsize=1024)(json.loads)
        for obj, stars, neg, upos, subject_id in residues:
            if want in loads(stars):
                if (subject_id is None or subject_id not in loads(neg)
                        or subject_id in loads(upos)):
                    found.add(obj)
            elif subject_id is not None and subject_id in loads(upos):
                found.add(obj)
        return found

    def _reverse_names(self, relation: str, o_type: str, o_name: str, s_type: str,
                       s_pred: str) -> tuple[set[str], bool, set[str]]:
        """The names of the ``(s_type, s_pred)`` subjects with ``relation`` on the object,
        whether every subject of that shape has it, and the names that are the exceptions."""
        info = self.schema_info
        derived = (o_type, relation) in info.derived_families
        if ((s_type, s_pred) in info.leaf_families or (o_type, relation) in info.leaf_families
                or (derived and o_name == '*')):
            return set(), False, set()
        if self._reflexive_reads and s_pred != '...':
            res = self.filter_result(self.lookup_reverse(relation, o_type, o_name),
                                     s_type, s_pred)
            everyone = (s_type, s_pred, 'any') in res.markers
            excluded = self._names_of(res.excluded_node_ids) | {
                n for _t, n, _p in res.implicit_excluded_keys} if everyone else set()
            # Several statements, so a write in between can put a name in both: not allowed.
            return self._result_names(res) - excluded, everyone, excluded

        star = ('all' if o_name == '*' or (o_type, relation) in info.object_wildcard_shapes
                else None)
        return self.idx.read_pairs(
            lambda: self._reverse_rows(relation, o_type, o_name, s_type, s_pred, star, derived),
            lambda: self._reverse_sets(relation, o_type, o_name, s_type, s_pred, star, derived))

    def _reverse_rows(self, relation: str, o_type: str, o_name: str, s_type: str, s_pred: str,
                      star: str | None, derived: bool) -> tuple[set[str], bool, set[str]]:
        """``_reverse_names`` of pairs stored as rows, in one statement."""
        store = self.idx.store_id
        # Typed, or PostgreSQL refuses the union.
        nothing, no_id = cast(null(), String), cast(null(), Integer)
        query: Any = _select(
            col(Node.name), col(Node.wildcard), col(Node.type), col(Node.predicate),
            nothing.label('stars'), nothing.label('neg'), nothing.label('upos'),
            no_id.label('recorded_id')
        ).select_from(Edge).join(Node, col(Node.id) == col(Edge.subject_id)).where(
            col(Node.store_id) == store, col(Node.type) == s_type,
            col(Node.predicate) == s_pred, col(Edge.store_id) == store,
            col(Edge.indirect_edge_count) > 0,
            col(Edge.object_id).in_(self._node_ids_where(o_type, relation, o_name, star)))
        branches: list[Any] = [query]
        if derived:
            target = self._node_ids_where(o_type, relation, o_name, None)
            branches += [_select(
                nothing, nothing, nothing, nothing, col(Residue.stars), col(Residue.neg),
                col(Residue.upos), no_id
            ).where(col(Residue.store_id) == store, col(Residue.object_node_id).in_(target)),
                _select(    # the names behind the ids in ``neg`` and ``upos``
                col(Node.name), col(Node.wildcard), col(Node.type), col(Node.predicate),
                nothing, nothing, nothing, col(ResidueRef.subject_node_id)
            ).select_from(ResidueRef).join(
                Node, col(Node.id) == col(ResidueRef.subject_node_id)).where(
                col(ResidueRef.store_id) == store, col(ResidueRef.object_node_id).in_(target))]
        branches.append(pairform.rows_guard(store, *[nothing] * 7, pairform.minus_one()))

        names: set[str] = set()
        everyone = False
        refused_ids: list[int] = []
        granted_ids: list[int] = []
        recorded: dict[int, tuple[str, str, str]] = {}
        for (name, wildcard, type_, predicate, stars, neg, upos,
             recorded_id) in self.idx.session.execute(union_all(*branches)):
            if recorded_id == -1:
                raise pairform._OtherForm
            if recorded_id is not None:
                recorded[recorded_id] = (type_, name, predicate)
            elif stars is not None:
                refused_ids, granted_ids = json.loads(neg), json.loads(upos)
                everyone = everyone or [s_type, s_pred] in json.loads(stars)
            elif wildcard == '':
                names.add(name)
            elif wildcard == 'any':         # ``all`` here is a by-product and claims nothing
                everyone = True

        return self._reverse_answer(relation, o_type, o_name, s_type, s_pred, names, everyone,
                                    refused_ids, granted_ids, recorded)

    def _reverse_sets(self, relation: str, o_type: str, o_name: str, s_type: str, s_pred: str,
                      star: str | None, derived: bool) -> tuple[set[str], bool, set[str]]:
        """``_reverse_names`` of pairs stored as sets; as ``_forward_sets``, but the
        exceptions and their names come from the statement that reads the pairs."""
        session, store = self.idx.session, self.idx.store_id
        for _ in range(NAMING_ATTEMPTS):
            ids, everyone, refused_ids, granted_ids, recorded = pairreads.reverse(
                session, store, relation, o_type, o_name, star, s_type, s_pred, derived)
            names, gone = pairreads.names_of(session, store, ids, s_type, s_pred)
            if not gone and recorded.keys() >= {*refused_ids, *granted_ids}:
                break
        else:
            if gone:    # (a recorded id with no node is ``_reverse_answer``'s to report)
                raise self._stale_ids()
        return self._reverse_answer(relation, o_type, o_name, s_type, s_pred, names, everyone,
                                    refused_ids, granted_ids, recorded)

    def _reverse_answer(self, relation: str, o_type: str, o_name: str, s_type: str,
                        s_pred: str, names: set[str], everyone: bool, refused_ids: list[int],
                        granted_ids: list[int], recorded: dict[int, tuple[str, str, str]]
                        ) -> tuple[set[str], bool, set[str]]:
        """The answer of ``_reverse_names`` from what was read: the residue's ``neg`` and
        ``upos`` by name, and ``neg`` as the exceptions of a grant to everyone."""

        def named(node_ids: list[int]) -> set[str]:
            lost = [i for i in node_ids if i not in recorded]
            if lost:
                # Left out, a refused subject would be shown.
                raise InvariantViolation(
                    f'the residue of {o_type}:{o_name}#{relation} records node ids {lost} '
                    f'that name no node of the reverse index; rebuild_index repairs it')
            return {n for t, n, p in (recorded[i] for i in node_ids)
                    if (t, p) == (s_type, s_pred)}
        names |= named(granted_ids)
        # An edge wins over ``neg``, as in ``check``.
        return names, everyone, (named(refused_ids) - names if everyone else set())

    def _names_of(self, node_ids) -> set[str]:
        nodes = self.idx._node_facts(node_ids)
        gone = sorted(i for i in node_ids if i not in nodes)
        if gone:                                # dropped, an excluded name would be shown
            from zanzibar.setengine.engine import StaleLookupIds
            raise StaleLookupIds('node_ids', gone, 'a write removed their nodes meanwhile')
        return {n.name for n in nodes.values()}

    def _result_names(self, res: LookupResult) -> set[str]:
        return self._names_of(res.node_ids) | {n for _t, n, _p in res.implicit_keys}

    def _collect_reachable(self, node: Node | None, result: LookupResult) -> None:
        if node is None:
            return
        if self._reach is None and opened(self.idx.session, self.idx.store_id) is None:
            node_id = persisted_id(node)        # nothing keeps the ids: read what is listed
            self.idx.read_pairs(lambda: self._reached_rows(node_id, result),
                                lambda: self._reached_sets(node_id, result))
            return
        reachable = self.idx.lookup_reachable(persisted_id(node))
        if self._reach is not None:
            self._reach['from', persisted_id(node)] = reachable
        self._classify_ids(reachable, result)

    def _reached_rows(self, node_id: int, result: LookupResult) -> None:
        """``_classify_ids`` of everything the node reaches, on pairs stored as rows, by one
        statement of columns."""
        store = self.idx.store_id
        nothing = cast(null(), String)
        query: Any = _select(
            col(Node.id), col(Node.wildcard), col(Node.type), col(Node.predicate)
        ).select_from(Edge).join(Node, col(Node.id) == col(Edge.object_id)).where(
            col(Edge.store_id) == store, col(Edge.subject_id) == node_id,
            col(Edge.indirect_edge_count) > 0, col(Node.store_id) == store)
        guard = pairform.rows_guard(store, pairform.minus_one(), nothing, nothing, nothing)
        leaf_families = self.schema_info.leaf_families
        marked, ids, markers = False, [], []
        # Not held twice: a subject may reach millions of nodes.
        for id_, wildcard, type_, predicate in self.idx.session.connection().execute(
                union_all(query, guard)):
            if id_ == -1:
                marked = True
            elif (type_, predicate) in leaf_families:       # BL-2: leaves never surface
                continue
            elif wildcard == '':
                ids.append(id_)
            else:
                markers.append((type_, predicate, wildcard))
        if marked:
            raise pairform._OtherForm
        result.node_ids.update(ids)
        result.markers.update(markers)

    def _reached_sets(self, node_id: int, result: LookupResult) -> None:
        """The same on pairs stored as sets, leaf families not read at all."""
        info = self.schema_info
        shapes = sorted(
            {(t, p, 'any') for t, p in info.subject_wildcard_shapes | info.bridged_in_shapes}
            | {(t, p, 'all') for t, p in info.object_wildcard_shapes | info.bridged_out_shapes})
        ids, markers = pairreads.reached(
            self.idx.session, self.idx.store_id, node_id,
            [s for s in shapes if s[:2] not in info.leaf_families])
        result.node_ids.update(ids)
        result.markers.update(markers)

    def _collect_reverse(self, node: Node | None, result: LookupResult) -> None:
        if node is None:
            return
        self._classify_ids(self.idx.lookup_reverse(persisted_id(node)), result)

    def _classify_families(self, node_ids: set[int], result: LookupResult) -> set[int]:
        """``_classify_ids`` for the ids that are concrete nodes, by the families of the set
        form, without loading each node; the ids it did not settle."""
        leaf_families = self.schema_info.leaf_families
        rest = BitMap(node_ids)
        for family, ids in pairreads.families_of(
                self.idx.session, self.idx.store_id, rest).items():
            rest -= ids
            if family not in leaf_families:             # BL-2: leaf families never surface
                result.node_ids.update(ids)
        return set(rest)

    def _classify_ids(self, node_ids, result: LookupResult) -> None:
        """Classify a whole reachable/reverse id set concrete-vs-wildcard (perf N6).

        Batch-load the entire id set in one chunked ``IN`` (``idx._node_facts``,
        SQLite-bind-safe) instead of a per-id ``_node_by_id`` round trip -- K+1
        point SELECTs for K results collapse to ``ceil(K/900)`` batched SELECTs.
        The classification is byte-identical to the old per-id path, and
        a map miss (defensive parity, P7's pattern) falls back to ``_node_by_id``."""
        if self.idx.sets_form and opened(self.idx.session, self.idx.store_id) is None:
            node_ids = self._classify_families(node_ids, result)
        node_map = self.idx._node_facts(node_ids)
        leaf_families = self.schema_info.leaf_families
        for nid in node_ids:
            n = node_map.get(nid)
            if n is None:
                n = self._node_by_id(nid)
            if n is None:
                continue
            # BL-2: leaf-family nodes are storage-internal and never surface.
            # Forward lookup is the live case (the routed write puts a real
            # subject -> leaf edge in the closure, so the reachable set carried
            # the positive operand's node id -- disclosed in list-objects form
            # even for a subject the boolean guard rejects). This helper also
            # serves lookup_reverse, where the filter is a no-op today: a leaf
            # node is an edge SINK (routed writes point INTO it; the processor
            # writes derived edges subject -> derived node directly), so it
            # cannot appear in a reverse set -- kept unconditional as the same
            # contract the lookup() subject-side guard pins.
            if (n.type, n.predicate) in leaf_families:
                continue
            if n.wildcard == '':
                result.node_ids.add(nid)
            else:
                result.markers.add((n.type, n.predicate, n.wildcard))
