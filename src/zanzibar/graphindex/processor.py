"""
DeltaProcessor: stratified IVM for derived (boolean) relations.

The processor consumes the closure's own outbox stream and maintains, per derived
relation, (a) materialised derived edges for concretely-supported members and (b) a
per-object ``Residue`` symbolic record ``(stars, neg)``. Deltas are invalidation
signals, never state transfers: every reconcile recomputes membership from committed
base state and reconciles idempotently.

Synchronous v1: ``run_cascade`` is called inside the writing transaction, after the
raw write's leaf edges + closure maintenance, before commit. ``_lock_store`` already
serializes the whole cascade; no new locking.

Evaluation context: closure-leaves are wildcard-aware point probes, derived leaves read
persisted edge+residue state of strictly earlier strata; a relation in a recursive SCC
(positive recursion, ``TK-312``) is solved as a least fixpoint instead (``_solve_scc``).
A processor write that the core rejects as a cycle is a HARD failure
(``InvariantViolation``), never an op rejection: a derived edge follows a data edge, and
data cycles (``a`` parent ``b``, ``b`` parent ``a``) never reach the closure as a cycle
of derived writes, so a hit means a corrupted store.
"""
# Provenance (moved out of the docstring, TK123 item 14): boolean spec §5; boolean spec §7.

from __future__ import annotations

import json
from collections import deque
from contextlib import contextmanager
from typing import NamedTuple, cast

from sqlmodel import col, func, select

from zanzibar._autoflush import own_autoflush
from zanzibar.schema import (CompiledBooleans, DerivedFamily, LeafFamily)

from .cascade_mark import clear as _clear_cascade_owed
from .core import persisted_id
from .invariants import (InvariantViolation, PARANOIA_FIXPOINT,
                         paranoia_at_least, paranoia_level)
from .models import Edge, Node, ResidueRef, Residue
from .outbox import outbox_rows
from .wildcard import WildcardIndex

SubjectKey = tuple[str, str, str]      # (predicate, type, name); predicate '...' for bare
Key = tuple[str, str, str]             # (object_type, relation, object_name)
# Whom one key must be re-evaluated for: the subjects NAMED in the set, or everyone (None).
# Names, never node ids: a node can die mid-round while its person still has to be looked at.
Scope = set[SubjectKey] | None

# A scope of more names than this becomes "everyone" when it crosses to a dependent key: past
# some size one whole-object pass is cheaper than so many per-subject ones. A limit on COST
# only, every value is correct. The names of a key's OWN leaf are not limited: a batch that
# adds 100 people to an object 10,000 can see must not re-evaluate the 10,000.
# Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md section 6 (its set-read step
# makes the limit unnecessary).
SCOPE_LIMIT = 64


class SettlePass(NamedTuple):
    """What ``_run_cascade``'s terminal fixpoint assertion looked at and concluded.

    ``keys`` are the derived keys still reachable from undrained outbox rows after the
    budgeted rounds; ``changed`` is the subset whose reconcile was NOT a fixpoint, which
    is the genuine-staleness signal the cascade raises on. A cascade that drained
    cleanly records None, not an empty pass."""
    # Provenance (moved out of the docstring, TK123 item 14): TK73, docs/tk73-cascade-quiesce-
    # gc-2026-09-17.md.
    keys: tuple[Key, ...]
    changed: tuple[Key, ...]


class FixpointTier(NamedTuple):
    """What the opt-in ``'fixpoint'`` paranoia tier looked at and concluded.

    ``keys`` is the cascade's SCHEDULED-key union -- every key placed in
    ``_run_cascade``'s per-round ``keys`` map, plus the terminal ``leftover`` -- and
    ``changed`` is the subset whose re-reconcile was NOT a fixpoint, i.e. the keys the
    cascade left stale. A cascade that ran with the tier OFF records None, not an empty
    pass, so a test can tell "the tier ran and found nothing" from "the tier never ran".

    WARNING: Reading this is the ONLY way to observe the tier's verdict after the fact:
    ``reconcile`` is a REPAIRING mutator, so calling it again returns False both on
    state that was already a fixpoint and on state the tier just repaired."""
    # Provenance (moved out of the docstring, TK123 item 14): TK82, docs/tk82-cascade-
    # fixpoint-tier-2026-09-19.md.
    # Provenance (moved out of the docstring, TK123 item 14): TK82.
    keys: tuple[Key, ...]
    changed: tuple[Key, ...]

# N3 WITHDRAWN 2026-07-26 (zero-trust review ZT-P0-1) -- DO NOT RE-INTRODUCE.
#
# ``_keys_referencing`` used to be elided on schemas whose every leaf kind was in a
# ``_RESIDUE_LOCAL_LEAF_KINDS = {'closure', 'derived-computed'}`` whitelist. The
# elision was UNSOUND and produced an authorization escalation (regression pin:
# ``tests/test_reg14_residue_gc_elision.py``).
#
# The property the GC guard needs, stated precisely -- for every leaf kind L, every
# object O, and every subject id i that reconciling a plan containing L can write into
# ``residue(O).neg`` / ``residue(O).upos``:
#
#     (P)  i's node holds a DIRECT-EDGE-justified position on O -- i.e. O's own
#          ``reference_count`` accounting keeps i's node alive independently of the
#          recording, so deleting i on ``reference_count == 0`` cannot dangle it.
#
# Only under (P) may GC skip looking for recorders, because only under (P) does
# refcount alone dominate the residue reference. The withdrawn comment justified the
# whitelist with a DIFFERENT property -- "the recording is not cross-object" -- and
# treated the two as interchangeable. They are not, and (P) is the strictly stronger
# one:
#
#   * ``closure`` VIOLATES (P). ``_leaf_concretes(kind='closure')`` resolves its
#     candidates through ``_incoming_concretes`` -> ``idx.lookup_reverse`` -- the FULL
#     TRANSITIVE CLOSURE, not the raw stored tuples the old comment claimed. A userset
#     node reachable only transitively (``group:g1#member -> group:g2#member ->
#     doc:y#a.0``) is therefore recorded on ``doc:y`` while holding no edge on it, and
#     is deleted the moment its one real edge goes.
#   * ``derived-computed`` VIOLATES (P) too, since the 2026-07-17 Fix A lift added
#     ``_ttu_target_upos_nodes`` to its branch: it now records edge-FREE userset
#     memberships lifted out of another residue. (There ``reference_count`` happens to
#     still protect the node, but that is an accident of the current leaf set, not the
#     stated reason -- so it cannot carry a GC-safety argument.)
#
# Every remaining kind (``derived-ttu`` / ``derived-userset``; ``derived-tupleset-ttu``
# too, until TK107 deleted it) records from-chain (X4a) or lifted (X4b) usersets that are
# edge-free by construction. So NO leaf kind satisfies (P): the safe residual whitelist
# is EMPTY and the mechanism had nothing left to gate. ``_keys_referencing`` now always
# scans. It was never the saving it looked like anyway -- ``_any_residue_reference``
# already runs the identical full ``Residue`` scan, with the same per-row JSON decode,
# on every node-release path on every schema (see ``_demote_released_node``).
#
# The scan DID have to get cheaper, and it got the answer this note named: an INDEX
# from subject id to recording residue (``ResidueRef``, maintained in
# ``_store_residue`` via ``_sync_residue_refs``), never a leaf-kind whitelist. Both
# lookups below are now indexed seeks and neither consults a leaf kind, so the
# whitelist mechanism stays retired. The reasoning above is kept because it is what
# forbids re-introducing it: a correct whitelist would have to re-establish (P) for
# each kind, and (P) is a property of the *candidate-resolution* code, which is free
# to widen at any time (as ``closure`` and Fix A both did) without anyone noticing
# the whitelist went stale. An index has no such coupling -- it is keyed on the ids
# actually recorded, so widening candidate resolution maintains it automatically.


def _shape(pred: str, s_type: str) -> tuple[str, str]:
    return (s_type, pred)


class _EvalContext:
    """Plan-evaluation context bound to one (store, object). Implements the leaf
    callbacks the compiled ``check_fn`` / ``stars_fn`` closures dispatch to.

    ``reflexive`` (TK144) selects which semantics the reads apply. The reconcile, the
    I9 audit and every invariant evaluate NON-reflexively (the default), so the residue
    and the canonical state are exactly the pre-TK144 ones. The public derived read
    (``WildcardIndex._derived_read_eval``, challenge C5) evaluates the SAME plan with
    ``reflexive=True``: every leaf, derived operand and TTU target is then read with
    OpenFGA's implicit userset self-relation applied."""

    def __init__(self, proc: 'DeltaProcessor', object_type: str, obj_name: str,
                 reflexive: bool = False):
        self.proc = proc
        self.object_type = object_type
        self.obj_name = obj_name
        self.reflexive = reflexive

    # -- closure leaves (wildcard-aware; star-under-boolean composes per §7) --

    # BL-2: these two are the ONLY internal readers that probe the facade with a
    # LEAF PREDICATE name and legitimately expect real grants -- every compiled
    # boolean plan reads its operands through them. They must therefore enter
    # BELOW the public entry's leaf-name fence (`WildcardIndex._check_internal`,
    # not `.check`): the fenced entry answers False for every leaf family, which
    # would zero ALL boolean evaluation. `member_check` / `member_stars` below
    # only ever receive DECLARED relations and stay on the public `check`.

    def leaf_check(self, leaf_pred: str, s: SubjectKey) -> bool:
        sp, st, sn = s
        return self.proc.widx._check_internal(sp, st, sn, leaf_pred, self.object_type,
                                              self.obj_name, reflexive=self.reflexive)

    def leaf_stars(self, leaf_pred: str) -> frozenset:
        widx = self.proc.widx
        return frozenset(
            (t, p) for (t, p) in self.proc.subject_shapes
            if widx._check_internal(p, t, '*', leaf_pred, self.object_type, self.obj_name,
                                    reflexive=self.reflexive))

    # -- derived-computed leaves (same object) --

    def derived_check(self, rel: str, s: SubjectKey) -> bool:
        return self.proc.derived_check(self.object_type, rel, self.obj_name, s,
                                       reflexive=self.reflexive)

    def derived_stars(self, rel: str) -> frozenset:
        return self.proc.residue_stars(self.object_type, rel, self.obj_name)

    # -- derived-userset leaves: ∃ stored userset x on the storage leaf: s ∈ P(x) --

    def userset_check(self, leaf: str, t: str, p: str, s: SubjectKey) -> bool:
        sp, st, sn = s
        stored = self.proc.stored_userset_subjects(self.object_type, self.obj_name, leaf, t, p)
        # "this exact userset is granted" (Zanzibar/oracle direct_leaf semantics --
        # blind-audit): the stored userset row itself is a member, regardless of its
        # own membership set
        if (st, sp) == (t, p) and sn in stored:
            return True
        for x_name in stored:
            if self.proc.derived_check(t, p, x_name, s, reflexive=self.reflexive):
                return True
        return False

    def userset_stars(self, leaf: str, t: str, p: str) -> frozenset:
        out: frozenset = frozenset()
        for x_name in self.proc.stored_userset_subjects(self.object_type, self.obj_name, leaf, t, p):
            out |= self.proc.residue_stars(t, p, x_name)
        return out

    # -- derived-target TTU (untainted tupleset): ∃ tupleset-parent: derived target --

    def ttu_check(self, target: str, ts: str, parent_types: tuple, s: SubjectKey) -> bool:
        sp, st, sn = s
        # ONE stored-tuple enumeration for BOTH halves (perf R6-10 step A). This used
        # to call ``tupleset_star_types`` and then ``tupleset_parents`` with identical
        # arguments; each bottoms out in its own full ``_stored_tupleset_subjects``
        # pass (an Edge SELECT + a Node IN SELECT), so the pair issued 4 SQL
        # statements where 2 suffice. The star expansion stays LAZY -- the star arm
        # below returns before ``_expand_tupleset_parents`` (and therefore before
        # ``_instances_of_type``) runs, exactly as the two-call form did.
        concretes, star_types = self.proc._stored_tupleset_subjects(
            self.object_type, self.obj_name, ts, parent_types)
        # STAR-parent shape rule (RC2; oracle ttu_leaf's `pn == '*'` arm, and
        # src/zanzibar/setengine/engine.py::ttu_leaf): a stored `T:*` tupleset tuple makes EVERY
        # userset of shape (T, target) a member, whatever its name -- the ∃-expansion
        # over instances cannot express that, and folding it in is what the
        # star-expansion inside `tupleset_parents` deliberately leaves to this arm.
        for pt in star_types:
            if (st, sp) == (pt, target):
                return True
        for (pt, pn) in self.proc._expand_tupleset_parents(concretes, star_types):
            # from-chain identity rule (oracle ttu_leaf; lookup-gate X4a): a stored
            # tupleset parent p makes the userset p#target itself a member,
            # regardless of the target relation's own content -- the exact analogue
            # of the untainted path's materialized rewrite edge
            if (sp, st, sn) == (target, pt, pn):
                return True
            if self.proc.member_check(pt, target, pn, s, reflexive=self.reflexive):
                return True
        return False

    def ttu_stars(self, target: str, ts: str, parent_types: tuple) -> frozenset:
        # one enumeration for both halves -- see ttu_check (perf R6-10 step A)
        concretes, star_types = self.proc._stored_tupleset_subjects(
            self.object_type, self.obj_name, ts, parent_types)
        # the star-parent shape itself (RC2), mirroring `ms.star((pt, target))` at
        # src/zanzibar/setengine/engine.py::ttu_expand
        out: frozenset = frozenset((pt, target) for pt in star_types)
        for (pt, pn) in self.proc._expand_tupleset_parents(concretes, star_types):
            out |= self.proc.member_stars(pt, target, pn)
        return out

class DeltaProcessor:
    """Maintains a ``WildcardIndex``'s derived (``and`` / ``but not``) relations.

    The graph index stores the leaf relations a write touches; every boolean relation is
    derived from them, and this processor keeps it current by reading the index's outbox
    and re-deriving what changed. Build one per index as
    ``DeltaProcessor(widx, ruleset.compiled)`` and pass it as ``proc`` when you drive the
    apply step yourself; a ``Store`` builds and runs its own, so most programs never touch
    it. A pure-union schema (no ``and`` / ``but not``) needs none."""
    # Provenance (moved out of the docstring, TK123 item 14): boolean spec §5.

    def __init__(self, widx: WildcardIndex, compiled: CompiledBooleans):
        self.widx = widx
        self.idx = widx.idx
        self.session = widx.idx.session
        self.store_id = widx.idx.store_id
        self.compiled = compiled
        self.subject_shapes = sorted(widx.schema_info.subject_wildcard_shapes)
        # spec -> plan-tree node, by identity (blind-audit P2: two same-target TTU
        # leaves carry EQUAL specs, so the pairing must be positional/identity,
        # never by name). Built once; specs stay alive on their Plan's tuples.
        self._leaf_node_by_spec = {
            id(spec): node
            for plan in compiled.plans.values()
            for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True)
        }
        # residue bumps of the current round, consumed by the cascade as extra
        # invalidations for the next round (spec §5.2: version bumps enqueue the same
        # dependent keys; they emit no outbox rows). Key -> the subjects whose recorded
        # answer changed there, unioned over the round's bumps of that key.
        self._bumped: dict[Key, Scope] = {}
        # Last cascade's settle pass, or None if it drained without one (TK73). This is
        # the ONLY way to observe that the fixpoint assertion actually ran and what it
        # concluded: ``reconcile`` is a REPAIRING mutator, so a test that calls it after
        # the fact cannot distinguish "was already a fixpoint" from "was stale and I
        # just fixed it" -- the second call returns False either way. Read by
        # ``tests/test_cascade_quiesce_gc.py``.
        self._settle: SettlePass | None = None
        # TK82's opt-in per-cascade I9 tier. ``_tier_union`` is tri-state exactly like
        # the caches below: None = the tier is OFF for this cascade and the scheduling
        # sites cost one ``is not None`` test; a set = the tier is armed and collecting.
        # ``_tier`` is last cascade's verdict (None if it never ran).
        self._tier_union: set[Key] | None = None
        self._tier: FixpointTier | None = None
        # Stored-tuple enumeration memo (perf R6-10). Tri-state, exactly like
        # ``ReachabilityIndex._node_cache`` (N15) and ``WildcardIndex._residue_cache``
        # (P3): None = NO scope installed, so every read goes to SQL; a dict = a scope
        # is open and the enumerations below are memoized within it. Installed by
        # ``_stored_cache_scope``, whose docstring carries the correctness argument.
        self._stored_cache: dict | None = None
        # Non-vacuity counters for the memo, read by
        # ``benchmarks/profile_r6_write.py::target_cascade``. They exist because a
        # post-fix "0 calls" is ambiguous between "the memo worked" and "the probe
        # stopped reaching the code" (instrument correction (ii),
        # benchmarks/results/R6_PROFILE_2026-08-17.md); hits/misses disambiguate.
        # Only touched while a scope is installed -- a dict increment beside a SQL
        # round trip, and zero cost on the uncached path.
        self._stored_cache_stats = {'hits': 0, 'misses': 0, 'scopes': 0, 'keys_max': 0}
        # TK144 (C5): the facade's derived read evaluates plans through a processor;
        # the first one built over a facade is that processor. Reads never write.
        if getattr(widx, '_self_read_proc', None) is None:
            widx._self_read_proc = self

    # ------------------------------------------------------------------ #
    # Node / state accessors (read-only; never intern on reads)
    # ------------------------------------------------------------------ #

    def _node(self, predicate: str, e_type: str, name: str) -> Node | None:
        # Route concrete resolution through the shared per-batch cache (perf N15):
        # identical single point SELECT when no batch cache is installed, but during a
        # cascade the same subject/object/leaf concretes are re-resolved dozens of times
        # (leaf_check probes, residue reads, reconcile) -- this collapses them.
        return self.idx.cached_concrete_node(predicate, e_type, name)

    def _residue_row(self, object_node_id: int) -> Residue | None:
        return self.session.exec(
            select(Residue).where(Residue.store_id == self.store_id)
            .where(Residue.object_node_id == object_node_id)
        ).first()

    def _residue_state(self, object_type: str, rel: str, obj_name: str
                       ) -> tuple[frozenset, set[int], set[int]]:
        return self.widx._residue_state(rel, object_type, obj_name)

    def residue_stars(self, object_type: str, rel: str, obj_name: str) -> frozenset:
        """The ``(subject_type, predicate)`` star shapes recorded as members of the
        derived relation ``(object_type, rel)`` on object ``obj_name``."""
        return self._residue_state(object_type, rel, obj_name)[0]

    def derived_check(self, object_type: str, rel: str, obj_name: str, s: SubjectKey,
                      reflexive: bool = False) -> bool:
        """The derived membership check: edge probe + residue (point reads).

        Shares one implementation with the ``WildcardIndex.check`` read path, so the
        two cannot drift apart. ``reflexive`` applies OpenFGA's implicit userset
        self-relation (``T:o#p`` is a member of ``T:o#p``); it defaults to False, the
        reading the processor maintains derived state under."""
        # Delegates to the facade's _check_derived (reflexive: see _EvalContext).
        # Provenance (moved out of the docstring, TK123 item 14): boolean spec sec 6; the upos
        # rule is blind-audit P4. The reflexive flag: TK144 (TK138 landing 2, C5).
        sp, st, sn = s
        return self.widx._check_derived(sp, st, sn, rel, object_type, obj_name,
                                        reflexive=reflexive)

    def member_check(self, object_type: str, rel: str, obj_name: str, s: SubjectKey,
                     reflexive: bool = False) -> bool:
        """Membership in (object_type, rel) -- derived (edge+residue) when tainted,
        plain wildcard-aware closure check otherwise (behind the public leaf-name
        fence). ``reflexive`` as in ``derived_check``."""
        if (object_type, rel) in self.compiled.tainted:
            return self.derived_check(object_type, rel, obj_name, s, reflexive=reflexive)
        sp, st, sn = s
        return self.widx._check_fenced(sp, st, sn, rel, object_type, obj_name,
                                       reflexive=reflexive)

    def member_stars(self, object_type: str, rel: str, obj_name: str) -> frozenset:
        """The ``(subject_type, predicate)`` star shapes that are members of
        ``(object_type, rel)`` on object ``obj_name``, derived or not; the companion
        of ``member_check``."""
        # Star subjects never take the self-relation (D1), so this reads the same
        # either way; it stays non-reflexive, the reconcile's reading.
        if (object_type, rel) in self.compiled.tainted:
            return self.residue_stars(object_type, rel, obj_name)
        return frozenset(
            (t, p) for (t, p) in self.subject_shapes
            if self.widx._check_fenced(p, t, '*', rel, object_type, obj_name,
                                       reflexive=False))

    # ------------------------------------------------------------------ #
    # Enumerations (all data-bounded: stored edges / nodes / residues only)
    # ------------------------------------------------------------------ #

    def _incoming_concretes(self, obj_node_id: int) -> list[Node]:
        """Concrete subject nodes reaching obj (markers excluded)."""
        ids = self.idx.lookup_reverse(obj_node_id)
        if not ids:
            return []
        nodes = self.session.exec(
            select(Node).where(Node.store_id == self.store_id)
            .where(col(Node.id).in_(ids))
        ).all()
        return [n for n in nodes if n.wildcard == '']

    def _nodes_by_ids(self, ids) -> dict[int, Node]:
        """Batch-load nodes by id in one ``IN`` query, replacing per-id
        ``session.get`` N+1 loops. Already-loaded rows come from the identity map,
        so the returned instances are identical to what ``session.get`` would hand
        back per id -- this only collapses the round trips for the cold ids."""
        want = [i for i in dict.fromkeys(ids) if i is not None]
        if not want:
            return {}
        rows = self.session.exec(
            select(Node).where(Node.store_id == self.store_id)
            .where(col(Node.id).in_(want))
        ).all()
        return {persisted_id(n): n for n in rows}

    def _direct_incoming(self, obj_node_id: int) -> list[Edge]:
        return list(self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id)
            .where(Edge.object_id == obj_node_id)
            .where(Edge.direct_edge_count > 0)
        ).all())

    def stored_userset_subjects(self, object_type: str, obj_name: str, leaf: str,
                                t: str, p: str) -> list[str]:
        """Names x of userset subjects (t, x, p) holding a stored tuple on the storage
        leaf (obj, leaf). Memoized for the duration of a cascade or reconcile, during
        which stored tuples cannot change."""
        # Provenance (moved out of the docstring, TK123 item 14): perf R6-10. The memo is
        # _stored_cache_scope; its docstring says why a cascade/reconcile-scoped memo is exact.
        cache = self._stored_cache
        key = ('us', object_type, obj_name, leaf, t, p)
        if cache is not None:
            hit = cache.get(key)
            if hit is not None:
                self._stored_cache_stats['hits'] += 1
                return list(hit)        # fresh list: callers must never see each other's
            self._stored_cache_stats['misses'] += 1
        leaf_node = self._node(leaf, object_type, obj_name)
        if leaf_node is None:
            out: list[str] = []
        else:
            edges = self._direct_incoming(persisted_id(leaf_node))
            nodes = self._nodes_by_ids(e.subject_id for e in edges)
            out = []
            for e in edges:
                n = nodes.get(e.subject_id)
                if n is not None and n.wildcard == '' and (n.type, n.predicate) == (t, p):
                    out.append(n.name)
        if cache is not None:
            cache[key] = tuple(out)     # immutable snapshot
        return out

    def _instances_of_type(self, t: str) -> list[str]:
        """Concrete instance names of a type, for the strict ∀⇒∃ expansion of a STAR
        tupleset parent (RC2). The graph twin of ``SetEngine._instances_of_type``
        (src/zanzibar/setengine/engine.py) and of the oracle's ``instances`` (tests/oracle.py):
        TUPLE-MENTIONED names only.

        The graph interns a concrete node only on a write path -- reads resolve through
        ``cached_concrete_node`` and never create -- so the interned concrete nodes of a
        type ARE its tuple-mentioned names. That is what makes this the right source and
        a query endpoint an illegal one: a ghost would "exist" because somebody asked
        about it (blind-audit O3), which is the ∀⇒∃ strictness both other backends keep.

        Rare path: only reached when a stored ``T:*`` tupleset tuple exists."""
        rows = self.session.exec(
            select(Node.name).where(Node.store_id == self.store_id)
            .where(Node.type == t).where(Node.wildcard == '')
        ).all()
        return sorted({n for n in rows if n != '*'})

    def _stored_tupleset_subjects(self, object_type: str, obj_name: str, ts: str,
                                  parent_types: tuple) -> tuple[list, list]:
        """The stored tupleset tuples on ``(obj, ts)``, split by subject shape:
        ``(concrete parents, star parent types)``.

        The split exists because the two carry DIFFERENT semantics (oracle ``ttu_leaf``,
        tests/oracle.py): a concrete parent ``p`` contributes ``p`` alone, while a star
        parent ``T:*`` contributes (a) the SHAPE ``(T, target_rel)`` unconditionally and
        (b) an ∃-expansion over every instance of ``T``. Collapsing them -- returning
        ``(T, '*')`` as if it were a parent name -- is the naive fix that crashes:
        ``('T','*')`` is not expressible as a concrete node (core.py:913 rejects
        ``name=='*'`` with an empty ``wildcard``), so ``_from_chain_keys`` detonates in
        ``_reconcile`` and the write is reported as an admission REJECTION.

        Memoized inside an open ``_stored_cache_scope`` (perf R6-10): this was 59.8% of
        incremental boolean write time, two uncached SELECTs (``_direct_incoming`` +
        ``_nodes_by_ids``) re-issued once per candidate per leaf for arguments that are
        constant across a cascade. The memo stops at THIS level deliberately -- the
        star expansion above it stays live; see ``_stored_cache_scope`` and
        ``_expand_tupleset_parents``."""
        cache = self._stored_cache
        key = ('ts', object_type, obj_name, ts, parent_types)
        if cache is not None:
            hit = cache.get(key)
            if hit is not None:
                self._stored_cache_stats['hits'] += 1
                # fresh mutable lists off an immutable snapshot: no caller can mutate
                # another caller's result (``_expand_tupleset_parents`` copies today,
                # but do not rely on that staying true)
                return list(hit[0]), list(hit[1])
            self._stored_cache_stats['misses'] += 1
        concretes: list[tuple[str, str]] = []
        star_types: list[str] = []
        ts_node = self._node(ts, object_type, obj_name)
        if ts_node is not None:
            edges = self._direct_incoming(persisted_id(ts_node))
            nodes = self._nodes_by_ids(e.subject_id for e in edges)
            for e in edges:
                n = nodes.get(e.subject_id)
                if n is None or n.predicate != '...' or n.type not in parent_types:
                    continue
                if n.wildcard == '':
                    concretes.append((n.type, n.name))
                elif n.wildcard == 'any':  # 'all' is object-position; never a subject
                    star_types.append(n.type)
        if cache is not None:
            cache[key] = (tuple(concretes), tuple(star_types))
        return concretes, star_types

    def tupleset_parents(self, object_type: str, obj_name: str, ts: str,
                         parent_types: tuple) -> list[tuple[str, str]]:
        """Entity parents p with a stored tupleset tuple (p, ts, obj). Only STORED
        tupleset tuples count (the Zanzibar ``x from parent`` semantics); computed
        members of the tupleset never do.

        A stored ``T:*`` parent expands here to every concrete instance of ``T``, since
        each instance really is a parent. The part the expansion cannot express, "the
        shape ``(T, target_rel)`` is a member whatever its name", is reported
        separately by ``tupleset_star_types``."""
        # Provenance (moved out of the docstring, TK169): the TTU semantics are pinned by
        # the oracle's ttu_leaf; the star expansion is RC2, and is what makes
        # _from_chain_keys, _leaf_concretes and _derived_leaf_neg_ids correct without
        # edits. tupleset_star_types is consumed by the _EvalContext TTU methods.
        return self._expand_tupleset_parents(
            *self._stored_tupleset_subjects(object_type, obj_name, ts, parent_types))

    def _expand_tupleset_parents(self, concretes: list, star_types: list
                                 ) -> list[tuple[str, str]]:
        """The RC2 star-expansion half of ``tupleset_parents``, split out so a caller
        that already holds a ``_stored_tupleset_subjects`` result can derive the parent
        list without re-issuing the two SELECTs (perf R6-10 step A).

        ⚠ Deliberately NOT memoized, and neither is ``_instances_of_type``: the
        expansion reads the GLOBAL Node table, which legitimately changes inside one
        reconcile (``_reconcile`` step 2a interns from-chain subjects with
        ``create_if_missing=True``; step 5 ``_gc_subject_node`` deletes). Freezing it
        is a live correctness bug on RC2 star-tupleset schemas -- and no benchmark
        workload stores a ``T:*`` tupleset parent, so no profile can catch that
        mistake.

        ⚠ The net is ``tests/test_stored_cache_scope.py::
        test_star_expansion_is_not_frozen_by_the_memo`` -- and ONLY that test. It is
        tempting to name ``tests/test_ttu_tupleset_parent_types.py`` here (an earlier
        draft did), but that was falsified by sabotage: memoizing this expansion leaves
        all 12 of its tests green, and all 12 of ``tests/test_matrix.py`` too. Those
        modules pin that a star parent IS expanded, never that the expansion stays
        LIVE across a mid-reconcile intern."""
        out = list(concretes)
        for pt in star_types:
            out.extend((pt, inst) for inst in self._instances_of_type(pt))
        return list(dict.fromkeys(out))

    def tupleset_star_types(self, object_type: str, obj_name: str, ts: str,
                            parent_types: tuple) -> list[str]:
        """Types T with a stored ``T:*`` tupleset tuple on ``(obj, ts)``."""
        return self._stored_tupleset_subjects(object_type, obj_name, ts, parent_types)[1]

    def _keys_referencing(self, node_id: int) -> list[Key]:
        """Reconcile keys of every residue whose ``neg``/``upos`` records this subject
        node id -- an UNCONDITIONAL scan, on every schema.

        A recorded id is in general NOT justified by a direct edge on the recording
        object (TTU from-chain usersets and lifted userset memberships are edge-free by
        construction, lookup-gate X4/X4a/X4b; and closure leaves resolve candidates
        through the transitive closure, so they record transitively-reached subjects
        too). The recorder must therefore be findable from the id alone -- both for GC
        anchoring and for pruning when the node dies. Never gate this on the schema's
        leaf kinds; see the N3-WITHDRAWN note at the top of this module for why no
        such gate is sound.

        Served by the ``ResidueRef`` reverse index (an indexed seek on
        ``(store_id, subject_node_id)``), not by decoding every residue in the store.
        The liveness filter is retained deliberately: a reference whose recording
        object node row is gone yields no key, exactly as the scan it replaced did,
        so ``_residue_references`` keeps its meaning."""
        out: list[Key] = []
        rows = self.session.exec(
            select(ResidueRef)
            .where(ResidueRef.store_id == self.store_id)
            .where(ResidueRef.subject_node_id == node_id)
            .order_by(ResidueRef.object_node_id)      # type: ignore[arg-type]
        ).all()
        for row in rows:
            obj = self.session.get(Node, row.object_node_id)
            if obj is not None:
                out.append((obj.type, obj.predicate, obj.name))
        return out

    def _residue_references(self, node_id: int) -> bool:
        return bool(self._keys_referencing(node_id))

    def _from_chain_keys(self, object_type: str, obj_name: str, plan) -> list[SubjectKey]:
        """The from-chain userset subjects of every TTU leaf (any polarity): one key
        ``(target_rel, parent_type, parent_name)`` per stored tupleset parent (oracle
        ttu_leaf identity rule; lookup-gate X4a). Key-level -- the subjects need not
        have nodes."""
        keys: dict[SubjectKey, None] = {}
        for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True):
            if spec.kind != 'derived-ttu':
                continue
            parents = self.tupleset_parents(object_type, obj_name,
                                            node.tupleset_rel, node.parent_types)
            for (pt, pn) in parents:
                keys[(node.target_rel, pt, pn)] = None
        return list(keys)

    def _ttu_target_upos_nodes(self, parents: list[tuple[str, str]], target: str
                               ) -> list[Node]:
        """Live userset-shaped members recorded in a tainted TTU target's residues
        (``upos``): usersets hold no edges (P4), so the dependent's enumeration must
        read them from the parents' residues, not the closure (lookup-gate X4b)."""
        out: list[Node] = []
        for (pt, pn) in parents:
            if (pt, target) not in self.compiled.tainted:
                continue
            upos_ids = self._residue_state(pt, target, pn)[2]
            nodes = self._nodes_by_ids(upos_ids)
            for nid in upos_ids:
                n = nodes.get(nid)
                if n is not None:
                    out.append(n)
        return out

    # ------------------------------------------------------------------ #
    # Derived writes (through the ordinary façade path, processor-flagged)
    # ------------------------------------------------------------------ #

    def _write_derived(self, s: SubjectKey, object_type: str, rel: str, obj_name: str,
                       add: bool) -> None:
        sp, st, sn = s
        if add:
            # Pin the derived-public node non-implicit: it anchors the residue row and
            # must survive its last edge's removal (implicit GC would orphan the
            # residue; see spec-deviations P4).
            self.idx.node(rel, object_type, obj_name, create_if_missing=True, implicit=False)
        self.widx.processor_writes = True
        try:
            if add:
                self.widx.add_tuple(sp, st, sn, rel, object_type, obj_name)
            else:
                self.widx.remove_tuple(sp, st, sn, rel, object_type, obj_name)
        except ValueError as e:
            if 'cycle' in str(e):
                # A derived write never closes a closure cycle (recursion lives in the
                # SCC solve, not in the edges); hitting the core's
                # cycle rejection here means a corrupted store -- hard failure, never
                # an op rejection (boolean spec §7).
                raise InvariantViolation(
                    f'derived write would close a cycle -- corrupted store or broken '
                    f'stratification: {s} -> ({object_type}, {rel}, {obj_name})') from e
            raise
        finally:
            self.widx.processor_writes = False

    # ------------------------------------------------------------------ #
    # Reconciliation (§5.3 / §5.4) -- idempotent by construction
    # ------------------------------------------------------------------ #

    @contextmanager
    def _residue_cache_scope(self):
        """Install a per-reconcile residue read cache on the façade for the duration
        of one (outermost) reconcile (perf P3). Reentrant: a full-object reconcile's
        nested ``reconcile_subject`` calls share the same cache; only the outermost
        entry tears it down. Correctness rests on ``_store_residue`` invalidating the
        key it writes, so a post-write read of the object's own residue never sees the
        pre-write snapshot (see ``WildcardIndex._residue_cache``)."""
        outer = self.widx._residue_cache is None
        if outer:
            self.widx._residue_cache = {}
        try:
            yield
        finally:
            if outer:
                self.widx._residue_cache = None

    @contextmanager
    def _stored_cache_scope(self):
        """Install the stored-tuple enumeration memo for the duration of one
        (outermost) cascade or reconcile (perf R6-10).

        Reentrant, structurally identical to ``_residue_cache_scope``: outer-flag
        install, only the outermost entry tears it down. It MUST be -- ``run_cascade``
        wraps ``reconcile`` / ``reconcile_subject``, ``reconcile_subject`` escalates
        into ``_reconcile`` (the ``s_node is None`` branch), and ``_reconcile`` step 4
        nests ``_reconcile_subject`` inside itself, so a non-reentrant scope would tear
        the cache down under its own caller.

        THE CONSTANCY PREMISE (this IS the correctness argument -- read it before
        widening what the memo covers or where it is installed):

        The two memoized reads -- ``_stored_tupleset_subjects`` and
        ``stored_userset_subjects`` -- enumerate DIRECT incoming edges on STORAGE-leaf
        families, i.e. raw admitted user writes. Those cannot change inside one
        cascade:

          * raw writes PRECEDE the cascade. ``src/zanzibar/store/apply.py::advance_index``
            runs its whole ``_apply_row`` loop before ``proc.run_cascade(wm)``, and
            ``tests/test_matrix.py::GraphBackend.apply`` does the same (synchronous v1).
          * the cascade's own writes go somewhere else. ``_write_derived`` writes only
            the PUBLIC derived family (``WildcardIndex.processor_writes``), which is
            invariant I5: incoming direct edges on a derived-public family are
            processor-written exclusively, and no storage leaf is one. Derived-public
            names are declared relation names; storage-leaf predicates are
            ``<relation>.<index>`` (``.`` is reserved), and an untainted tupleset
            relation is never a derived-public name either.
          * the bridge/GC machinery cannot move either answer. ``_ensure_own_bridges``
            (the ONLY bridge-edge writer, reached from ``_ensure_bridges`` /
            ``_ensure_entity_middles``) creates exactly two edge shapes:
            ``w_all(T, p) -> concrete`` and ``concrete -> w_any(T, p)``. Neither can be
            an incoming edge that either reader accepts: the ``w_all`` subject has a
            relation name for its ``predicate``, so ``_stored_tupleset_subjects``'s
            ``n.predicate != '...'`` skip drops it and ``stored_userset_subjects``'s
            ``n.wildcard == ''`` test drops it; and the ``concrete -> w_any`` edge's
            OBJECT is a wildcard node, never a ts/leaf node. The precise claim is
            therefore: **the bridge machinery never creates an edge whose subject is a
            ``w_any`` node or a bare (``'...'``) concrete** — the ``w_any``-subject case
            because ``_ensure_own_bridges`` only ever puts a ``w_any`` in OBJECT
            position, and the bare-concrete case because
            ``SchemaInfo.bridged_in_shapes`` excludes ``(T, '...')`` outright, so a bare
            concrete never receives an out-bridge at all.
            ⚠ Do NOT weaken this to "nothing ever creates an edge out of a ``w_any``
            node" (as an earlier draft of this docstring did). That is FALSE, and
            refuted by the very function this premise justifies: the ``elif
            n.wildcard == 'any'`` arm of ``_stored_tupleset_subjects`` exists precisely
            to read edges whose subject is a ``w_any`` node — a raw ``T:*`` tupleset
            write creates one (RC2). Those come from RAW writes, which precede the
            cascade, which is why the premise still holds.
            And a node holding stored tupleset/userset edges has
            ``reference_count > 0``, so ``_gc_subject_node`` (which deletes only at 0)
            cannot remove it mid-cascade.

        ⚠ NEGATIVE results are cached too, and that needs its own argument.
        ``_stored_tupleset_subjects`` returns ``([], [])`` when ``_node(ts, ...)`` is
        None, and that node CAN be interned mid-cascade:
        ``WildcardIndex._ensure_entity_middles`` (I14 crossing middles, reached from
        ``add_tuple`` -> ``_ensure_bridges``) interns ``(p, T, x)`` for every crossable
        shape. It is benign TODAY because a freshly interned middle carries nothing but
        its own two bridges, and both bridge subjects are excluded by the filters named
        above -- so the answer is still ``([], [])``. That argument is three hops deep
        and is exactly the kind that rots: if the middle machinery ever grows an edge
        whose subject is a bare (``'...'``) concrete or a ``w_any`` node, this memo
        starts serving a stale empty answer. The pin is
        ``tests/test_stored_cache_scope.py``.

        ⚠ DO NOT install this in ``src/zanzibar/store/apply.py::advance_index``. That is
        where the N15 node cache lives and its scope SPANS the raw-write apply loop --
        a stored-tuple memo there would outlive writes that change the very edges it
        caches, which is a silent wrong-answer authorization bug, not a crash.

        ⚠ DO NOT extend the memo to ``tupleset_parents`` / ``tupleset_star_types``
        (nor to the ``derived_stored_*`` pair they had until TK107): they fan a star
        parent through ``_instances_of_type``, which reads the global Node table, and
        that table legitimately changes mid-reconcile. See
        ``_expand_tupleset_parents``."""
        outer = self._stored_cache is None
        if outer:
            self._stored_cache = {}
            self._stored_cache_stats['scopes'] += 1
        try:
            yield
        finally:
            if outer:
                stats = self._stored_cache_stats
                stats['keys_max'] = max(stats['keys_max'], len(self._stored_cache))
                self._stored_cache = None

    @own_autoflush(lambda self: self.session)
    def reconcile_subject(self, object_type: str, rel: str, obj_name: str,
                          s: SubjectKey) -> bool:
        """Bring one subject's membership in the derived relation ``(object_type, rel)``
        on ``obj_name`` up to date. Returns True iff anything changed."""
        with self._residue_cache_scope(), self._stored_cache_scope():
            return self._reconcile_subject(object_type, rel, obj_name, s)

    def _reconcile_subject(self, object_type: str, rel: str, obj_name: str,
                           s: SubjectKey) -> bool:
        """Cheap path: reconcile one subject's membership representation.

        Canonical representation (deterministic across op orders, and the space rule
        'star-only members: zero edges'):
          * star-covered subjects hold NO edge -- they are answered by the residue:
            in ``neg`` iff expr-false;
          * uncovered BARE-ENTITY subjects hold an edge iff expr-true;
          * USERSET subjects never hold edges (a userset edge leaks through the
            closure to every member, defeating pointwise exclusion -- blind-audit
            P4): uncovered ones are in ``upos`` iff expr-true.
        Returns True iff anything changed."""
        plan = self.compiled.plans[(object_type, rel)]
        ctx = _EvalContext(self, object_type, obj_name)
        should = bool(plan.check_fn(ctx, s))

        sp, st, sn = s
        changed = False

        stars, neg, upos = self._residue_state(object_type, rel, obj_name)
        covered = _shape(sp, st) in stars
        s_node = self._node(sp, st, sn)

        if sp != '...':
            # userset subject: recorded in upos, never as an edge (P4).
            #
            # REACHABLE from the cascade -- corrected 2026-07-26 (zero-trust review
            # ZT-P0-2). The previous comment here claimed this branch was unreachable,
            # reasoning that _map_deltas_to_keys forces userset-subject deltas on
            # 'userset-storage' leaves to a full reconcile and that 'closure' leaves can
            # never see a userset-subject flip because "their stored subjects are bare".
            # That last step is FALSE: a closure leaf's stored subjects include stored
            # USERSETS ([T#P] restrictions), so a closure-leaf delta with
            # ``s_pred != '...'`` routes straight here via the ``subject(key, ...)``
            # branch. It is exactly the path the ZT-P0-1 escalation ran down: removing
            # ``group:g1#member -> group:g2#member`` produces closure-leaf deltas whose
            # subject is the userset ``group:g1#member`` on BOTH doc:x#a.0 and
            # doc:y#a.0, and both keys take this cheap path in one cascade round.
            #
            # ``s_node is None`` (below) was the proximate leak in that bug: with the
            # node already deleted by an earlier key of the same round, the recording
            # block was skipped wholesale and the earlier key's stale id was never
            # pruned. The primary fix is upstream -- _gc_subject_node's guard now really
            # scans (N3 withdrawn), so the node cannot be deleted while this residue
            # still records it. The escalation below is the SECOND barrier: reconciling
            # by name cannot prune an id whose node is gone, so hand the key to the
            # full-object path, which recomputes neg/upos wholesale from live candidates
            # and drops dead ids by construction. Same policy _map_deltas_to_keys
            # already applies when the subject node is missing at MAP time; this covers
            # the node disappearing mid-round, after the map was built.
            if s_node is None:
                return self._reconcile(object_type, rel, obj_name)
            want_upos = should and not covered
            want_neg = covered and not should
            if want_upos != (s_node.id in upos) or want_neg != (s_node.id in neg):
                (upos.add if want_upos else upos.discard)(persisted_id(s_node))
                (neg.add if want_neg else neg.discard)(persisted_id(s_node))
                self._store_residue(object_type, rel, obj_name, stars, neg, upos)
                changed = True
                if want_upos or want_neg:
                    # promote-on-record (state-functional form; mirrors _reconcile
                    # step 2d): a recorded userset subject must be explicit, or
                    # core's implicit-GC drops it at rc-0 and dangles the residue
                    # reference. The cheap path records here too, so it must promote.
                    if s_node.wildcard == '' and s_node.implicit:
                        self.idx.node(s_node.predicate, s_node.type, s_node.name,
                                      create_if_missing=False, implicit=False)
                else:
                    self._gc_subject_node(persisted_id(s_node))
            if changed:
                self._gc_public_node(object_type, rel, obj_name)
            return changed

        if s_node is None and (neg or upos) and self._residue_records_dead_id(
                object_type, rel, obj_name):
            # THE DEAD-NODE BARRIER (the bare twin of the escalation above). A bare
            # subject's node can be collected by an EARLIER key of the same round, after
            # the keys were mapped, while this residue still records its id. Nothing here
            # can tell WHICH dead id was this subject's, so the whole object is
            # recomputed, which keeps live candidates only.
            #
            # ⚠ PREMISE: node ids are never reused (``models.py::Node`` sets
            # ``sqlite_autoincrement``; a PostgreSQL identity column does not go back;
            # pinned by tests/test_tk154_stale_lookup_ids.py). If a later node could get
            # the dead id, the id would look live here and a stranger would inherit the
            # exclusion or the membership. ``Store`` refuses an old SQLite table without
            # AUTOINCREMENT (``TablesOutdated``); a bare ``WildcardIndex`` over one is not
            # covered. Docs: docs/tk349-changed-subjects-plan-2026-12-24.md section 5.
            return self._reconcile(object_type, rel, obj_name)

        want_edge = should and not covered
        obj_node = self._node(rel, object_type, obj_name)
        has_edge = (s_node is not None and obj_node is not None
                    and self.idx.direct_edge_exists_by_id(persisted_id(s_node), persisted_id(obj_node)))

        if want_edge and not has_edge:
            self._write_derived(s, object_type, rel, obj_name, add=True)
            changed = True
        elif not want_edge and has_edge:
            self._write_derived(s, object_type, rel, obj_name, add=False)
            changed = True

        # neg maintenance for this subject: star-covered ∧ expr-false ⇔ in neg.
        if s_node is not None:
            want_neg = covered and not should
            if want_neg != (s_node.id in neg):
                (neg.add if want_neg else neg.discard)(persisted_id(s_node))
                self._store_residue(object_type, rel, obj_name, stars, neg, upos)
                changed = True
        if changed:
            self._gc_public_node(object_type, rel, obj_name)
        return changed

    def _residue_records_dead_id(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Whether this object's residue records a subject id whose node is gone. One
        indexed probe, whatever the size of the residue."""
        obj_node = self._node(rel, object_type, obj_name)
        if obj_node is None:
            return False
        return self.session.exec(
            select(ResidueRef.subject_node_id)
            .where(ResidueRef.store_id == self.store_id)
            .where(ResidueRef.object_node_id == persisted_id(obj_node))
            .where(~select(Node.id).where(Node.id == ResidueRef.subject_node_id).exists())
        ).first() is not None

    @own_autoflush(lambda self: self.session)
    def reconcile(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Recompute the derived relation ``(object_type, rel)`` on ``obj_name`` in
        full. Returns True iff anything changed (False at a fixpoint)."""
        with self._residue_cache_scope(), self._stored_cache_scope():
            return self._reconcile(object_type, rel, obj_name)

    def _reconcile(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Full-object reconcile (§5.3): star fold, neg recompute, residue upsert,
        edge audit. Returns True iff anything changed (I9: fixpoint ⇒ False)."""
        plan = self.compiled.plans[(object_type, rel)]
        ctx = _EvalContext(self, object_type, obj_name)

        # (1) stars: the pinned star×boolean fold, compiled into stars_fn.
        stars = plan.stars_fn(ctx)

        # (2) neg candidates: concrete members of every negative-polarity leaf ∪ neg
        #     sets of every referenced derived leaf (any kind -- exclusions propagate
        #     up through residues); then neg = star-covered ∧ expr-false.
        candidates: dict[int, Node] = {}
        n: Node | None    # one name across the loops below; some bind Optional lookups
        for spec in plan.leaves:
            if spec.positive:
                continue
            for n in self._leaf_concretes(object_type, obj_name, spec):
                candidates[persisted_id(n)] = n
        for spec in plan.leaves:
            neg_ids = self._derived_leaf_neg_ids(object_type, obj_name, spec)
            nodes = self._nodes_by_ids(neg_ids)
            for nid in neg_ids:
                n = nodes.get(nid)
                if n is not None:
                    candidates[persisted_id(n)] = n

        # (2a) from-chain userset subjects of TTU leaves (oracle ttu_leaf identity
        #      rule; lookup-gate X4a). Evaluated by KEY -- a from-chain userset may
        #      have no node. A node is interned ONLY when the outcome must be
        #      recorded (upos: true+uncovered / neg: false+covered); the two
        #      residue-free outcomes are already answered exactly by the read path
        #      (covered+true -> stars, uncovered+false -> miss).
        for s in self._from_chain_keys(object_type, obj_name, plan):
            sp, st, sn = s
            n = self._node(sp, st, sn)
            if n is None:
                covered = _shape(sp, st) in stars
                should = bool(plan.check_fn(ctx, s))
                if should == covered:
                    continue
                # A recorded from-chain subject must be NON-implicit: it survives on
                # its upos/neg residue reference alone and is collected only by
                # _gc_subject_node (step 5). Interned implicit, core's implicit-GC
                # would drop it the moment its own refcount hit 0 -- dangling the
                # residue reference and drifting the canonical form (a self-referential
                # TTU parent, where this node doubles as the target relation's own
                # node, exposed this: add-then-remove left it explicit while a fresh
                # build interned it implicit). See docs/spec-deviations.md 2026-07-13.
                # NOTE: this fresh-intern covers only from-chain subjects that have NO
                # node yet; a PRE-EXISTING recorded node (e.g. a raw-write endpoint,
                # interned implicit) is promoted uniformly by the state-functional
                # promote pass after step 2c below (2026-07-17 generalization).
                n = self.idx.node(sp, st, sn, create_if_missing=True, implicit=False)
                # I3: a fresh concrete of a bridged shape must get its bridges
                self.widx._ensure_bridges(n)
            candidates[persisted_id(n)] = n

        neg: set[int] = set()
        for nid, n in candidates.items():
            if _shape(n.predicate, n.type) not in stars:
                continue
            if not plan.check_fn(ctx, (n.predicate, n.type, n.name)):
                neg.add(nid)

        # (2b) audit set: current derived incoming concretes ∪ concretes of every
        #      positive leaf ∪ step-2 candidates ∪ current upos members.
        audit: dict[int, Node] = dict(candidates)
        obj_node = self._node(rel, object_type, obj_name)
        if obj_node is not None:
            for n in self._incoming_concretes(persisted_id(obj_node)):
                audit[persisted_id(n)] = n
        for spec in plan.leaves:
            if not spec.positive:
                continue
            for n in self._leaf_concretes(object_type, obj_name, spec):
                audit[persisted_id(n)] = n
        old_stars, old_neg, old_upos = self._residue_state(object_type, rel, obj_name)
        upos_nodes = self._nodes_by_ids(old_upos)
        for nid in old_upos:
            n = upos_nodes.get(nid)
            if n is not None:
                audit[persisted_id(n)] = n

        # (2c) upos: userset-shaped audit members, recomputed wholesale (blind-audit
        #      P4 -- userset memberships are edge-free; wholesale recompute prunes
        #      stale ids the same way neg's does).
        upos: set[int] = set()
        for nid, n in audit.items():
            if n.predicate == '...' or n.wildcard != '':
                continue
            if _shape(n.predicate, n.type) in stars:
                continue                        # covered: answered by stars/neg
            if plan.check_fn(ctx, (n.predicate, n.type, n.name)):
                upos.add(nid)

        # (2d) promote-on-record (state-functional canonical form): every USERSET-
        #      shaped node recorded in neg/upos must be EXPLICIT, uniformly -- whether
        #      reconcile freshly interned it (step 2a) or it pre-existed as a raw-write
        #      endpoint (default implicit, core.py). A recorded subject survives on its
        #      residue reference alone; interned implicit, core's implicit-GC would drop
        #      it at rc-0, dangling the reference and drifting the canonical form vs a
        #      fresh build (which path -- parent-tuple-first vs grant-first -- ran first
        #      otherwise decided the flag). Bare-entity ('...') ids are DELIBERATELY
        #      excluded: their canonical convergence rests on the implicit-GC + full-
        #      reconcile-prune dance (_map_deltas_to_keys, P4 #1), and promoting them
        #      would strand rc-0 bare nodes in neg where a fresh build has no node at
        #      all. Un-recording demotes back (_gc_subject_node / _gc_public_node). See
        #      docs/spec-deviations.md 2026-07-13 + 2026-07-17.
        for nid in (neg | upos):
            n = audit.get(nid) or candidates.get(nid)
            if n is not None and n.predicate != '...' and n.wildcard == '' and n.implicit:
                # the node provably exists (audit/candidates member) -> create_if_missing
                # =False surfaces a bug rather than masking it by creating.
                self.idx.node(n.predicate, n.type, n.name,
                              create_if_missing=False, implicit=False)   # sticky promote

        # (3) upsert/delete the residue iff changed.
        residue_changed = (stars != old_stars) or (neg != old_neg) or (upos != old_upos)
        if residue_changed:
            self._store_residue(object_type, rel, obj_name, stars, neg, upos)

        # (4) edge audit over BARE-ENTITY subjects (userset subjects were settled in
        #     2c and must never hold edges -- P4).
        edges_changed = False
        for n in audit.values():
            if n.predicate != '...':
                continue
            edges_changed |= self._reconcile_subject(
                object_type, rel, obj_name, (n.predicate, n.type, n.name))

        # (5) subject-node GC: ids dropped from neg/upos may have been interned
        #     solely to anchor a cross-object recording (from-chain usersets, X4a);
        #     once nothing references them they must go, or add-then-remove stops
        #     being a row-multiset round trip.
        if residue_changed:
            for nid in (old_neg | old_upos) - (neg | upos):
                self._gc_subject_node(nid)

        if residue_changed or edges_changed:
            self._gc_public_node(object_type, rel, obj_name)
        return residue_changed or edges_changed

    def _gc_subject_node(self, node_id: int) -> None:
        """Delete a recorded-subject node that anchors nothing anymore: edge-free,
        residue-less, and referenced by no residue's neg/upos. Mirrors
        ``_gc_public_node``'s policy for processor-created state (lookup-gate X4a:
        from-chain userset nodes are interned by ``reconcile`` and must be collected
        when their recording is dropped)."""
        n = self.session.get(Node, node_id)
        if n is None or n.store_id != self.store_id or n.wildcard != '':
            return
        if self._residue_row(persisted_id(n)) is not None or self._residue_references(persisted_id(n)):
            return
        entity = (n.type, n.name)
        # DEMOTE BEFORE STRIP (BL-1, docs/spec-deviations.md 2026-08-21). The node
        # survives here on an unrelated reference (e.g. a raw grant tuple, or -- the
        # leak -- its own in-bridge): its recording was just dropped, so demote it back
        # to implicit, because a fresh build interns it implicit and leaving it explicit
        # would drift the canonical form (Edit 2). This ORDER is load-bearing, not
        # incidental: ``_maybe_remove_bridges``' guard is ``implicit and
        # reference_count == degree``, and a released userset subject is still EXPLICIT
        # from the add-cascade's step-2d promotion, so stripping first was a GUARANTEED
        # no-op on exactly the path that needed it and nothing re-checked afterwards.
        # ⚠ The strip guard is NOT the thing to relax -- ``remove_node``'s "explicit
        # nodes keep bridges for as long as they exist" policy depends on it; what was
        # missing is this demote landing first, so the node is no longer explicit when
        # the strip asks. Both orders are otherwise identical: when the node is already
        # implicit the demote returns immediately, and when it stays explicit (a
        # canonical reason still holds) the strip no-ops exactly as it did before.
        if n.reference_count > 0:
            self._demote_released_node(n)
        # strip pure-bridge scaffolding (implicit GC then collects the node)
        self.widx._maybe_remove_bridges(n)
        n = self.session.get(Node, node_id)
        if n is not None and n.reference_count == 0:
            self.idx._evict_node(n)             # N15: evict before delete
            self.session.delete(n)
        # I14: whichever branch ran may have removed -- or demoted into bridge-only
        # crossing-middle state -- the entity's last real node; re-normalize its
        # crossing middles (collect them when no witness remains).
        self.widx._sync_entity_middles(*entity)

    def _has_incoming_direct_edge(self, node_id: int) -> bool:
        """Whether any DIRECT edge terminates on this node (limit-1 probe). On a
        derived-public family this means an active member -- I5 makes incoming direct
        edges there exclusively processor-written derived grants."""
        return self.session.exec(
            select(Edge).where(Edge.store_id == self.store_id)
            .where(Edge.object_id == node_id)
            .where(Edge.direct_edge_count > 0)
        ).first() is not None

    def _any_residue_reference(self, node_id: int) -> bool:
        """Whether ANY residue's neg/upos references this node id -- an indexed
        existence probe against ``ResidueRef`` (it was a complete residue scan until
        the reverse index landed).

        Kept as a separate name from ``_residue_references`` because the two callers
        ask different QUESTIONS: ``_residue_references`` gates *deletion*, this one
        gates *demotion* (a recorded userset subject must stay EXPLICIT even when its
        own edge, not the residue, is what keeps it alive). They also differ in
        extension, and always have: this one ignores whether the RECORDING object's
        node row is still live, which is the conservative direction for a demotion
        guard. (The N3 leaf-kind elision that used to be the difference was withdrawn
        2026-07-26 as unsound -- see the module-head note.)"""
        return self.session.exec(
            select(ResidueRef)
            .where(ResidueRef.store_id == self.store_id)
            .where(ResidueRef.subject_node_id == node_id)
        ).first() is not None

    def _demote_released_node(self, n: Node) -> None:
        """Demote a surviving node back to ``implicit=True`` once its recording is
        dropped, unless a canonical explicit-reason still holds. This is a DELIBERATE,
        documented exception to core's "explicit is sticky" rule (core.py), owned by
        the processor at exactly the two lifecycle points where recordings are dropped
        (_gc_subject_node / _gc_public_node). Without it, a node recorded-then-un-
        recorded that survives on an unrelated reference stays stuck explicit while a
        fresh build interns it implicit (hysteresis drift).

        State-functional canonical form: a node is EXPLICIT iff it has its OWN residue
        row, OR is referenced by ANY residue's neg/upos (local or cross-object), OR is an
        active derived-public node with an incoming direct edge (matching _write_derived's
        / _store_residue's pinning -- a public node holding derived edges is explicit in a
        fresh build too). Self-contained (re-checks all three reasons via a COMPLETE
        residue scan), so either call site is a one-liner regardless of what it already
        established."""
        if n.implicit:
            return
        if self._residue_row(persisted_id(n)) is not None:
            return
        if self._any_residue_reference(persisted_id(n)):
            return
        if (n.type, n.predicate) in self.compiled.plans and self._has_incoming_direct_edge(persisted_id(n)):
            return
        n.implicit = True
        self.session.add(n)

    def _derived_leaf_neg_ids(self, object_type: str, obj_name: str, spec) -> set[int]:
        """The neg sets of one referenced derived leaf (§5.3 step 2): exclusions
        recorded in lower-strata residues must surface as candidates here, or a
        star-covered-but-excluded subject would silently ride this relation's stars."""
        if spec.kind == 'closure':
            return set()
        if spec.kind == 'derived-computed':
            return self._residue_state(object_type, spec.predicate, obj_name)[1]
        if spec.kind == 'derived-userset':
            # stored usersets x of (t, p): pull residue(x, p).neg
            out: set[int] = set()
            tree_node = self._find_leaf_node(spec)
            for x in self.stored_userset_subjects(object_type, obj_name, spec.predicate,
                                                  tree_node.subject_type,
                                                  tree_node.subject_predicate):
                out |= self._residue_state(tree_node.subject_type,
                                           tree_node.subject_predicate, x)[1]
            return out
        if spec.kind == 'derived-ttu':
            node = self._find_leaf_node(spec)
            out = set()
            for (pt, pn) in self.tupleset_parents(object_type, obj_name,
                                                  node.tupleset_rel, node.parent_types):
                if (pt, node.target_rel) in self.compiled.tainted:
                    out |= self._residue_state(pt, node.target_rel, pn)[1]
            return out
        raise TypeError(f'unknown leaf kind {spec.kind!r}')

    def _leaf_concretes(self, object_type: str, obj_name: str, spec) -> list[Node]:
        """Concrete members, on this object, of one plan leaf (any kind)."""
        if spec.kind == 'closure':
            # storage family: reverse concretes on the leaf node (closure includes
            # members flowing through userset nodes and processor-written derived edges)
            leaf_node = self._node(spec.predicate, object_type, obj_name)
            return [] if leaf_node is None else self._incoming_concretes(persisted_id(leaf_node))
        if spec.kind == 'derived-userset':
            # storage family: edge-justified incoming concretes on the leaf node, PLUS
            # -- for each stored userset X granted on this leaf ([T#P], P derived) --
            # the members of P(X). Those are userset-shaped memberships of a tainted
            # target: edge-free (P4), recorded only in X's residue upos, so lift them
            # here or the dependent never sees them (closes the
            # userset-subject-through-derived lookup-gate divergence, 2026-07-17;
            # analog of the X4b TTU lift below).
            leaf_node = self._node(spec.predicate, object_type, obj_name)
            out: dict[int, Node] = {}
            if leaf_node is not None:
                for n in self._incoming_concretes(persisted_id(leaf_node)):
                    out[persisted_id(n)] = n
            tree_node = self._find_leaf_node(spec)
            for x in self.stored_userset_subjects(object_type, obj_name, spec.predicate,
                                                  tree_node.subject_type,
                                                  tree_node.subject_predicate):
                for n in self._ttu_target_upos_nodes([(tree_node.subject_type, x)],
                                                     tree_node.subject_predicate):
                    out[persisted_id(n)] = n
            return list(out.values())
        if spec.kind == 'derived-computed':
            # edge-justified incoming concretes of the aliased relation's public node,
            # PLUS its edge-free userset memberships: a Computed alias over a tainted
            # relation reads that relation's residue upos (P4), so lift it here or the
            # alias never sees userset-shaped members (closes the
            # from-chain-through-computed-alias lookup-gate divergence, 2026-07-17;
            # analog of the X4b TTU lift below).
            d_node = self._node(spec.predicate, object_type, obj_name)
            out = {}
            if d_node is not None:
                for n in self._incoming_concretes(persisted_id(d_node)):
                    out[persisted_id(n)] = n
            for n in self._ttu_target_upos_nodes([(object_type, obj_name)], spec.predicate):
                out[persisted_id(n)] = n
            return list(out.values())
        if spec.kind == 'derived-ttu':
            node = self._find_leaf_node(spec)
            out = {}
            parents = self.tupleset_parents(object_type, obj_name,
                                            node.tupleset_rel, node.parent_types)
            for (pt, pn) in parents:
                p_node = self._node(node.target_rel, pt, pn)
                if p_node is not None:
                    for n in self._incoming_concretes(persisted_id(p_node)):
                        out[persisted_id(n)] = n
            # userset members of tainted targets are edge-free (P4): lift them from
            # the parents' residue upos, or the dependent never sees them (X4b)
            for n in self._ttu_target_upos_nodes(parents, node.target_rel):
                out[persisted_id(n)] = n
            return list(out.values())
        raise TypeError(f'unknown leaf kind {spec.kind!r}')

    def _find_leaf_node(self, spec):
        """The plan-tree node for a leaf spec, via the compile-time index-aligned
        pairing (blind-audit P2: reconstructing this by name resolved two
        same-target TTU leaves to the same node, silently dropping one tupleset's
        parents -- and audit_fixpoint shared the blindness). Identity match: specs
        handed to us always come from a plan's own ``leaves`` tuple."""
        node = self._leaf_node_by_spec.get(id(spec))
        if node is None:
            raise AssertionError(f'plan node not found for leaf {spec}')
        return node

    def _gc_public_node(self, object_type: str, rel: str, obj_name: str) -> None:
        """Processor-managed lifecycle for the pinned derived-public node: it is
        created non-implicit (it anchors the residue row and must survive its last
        edge's removal), so the processor deletes it itself once NOTHING remains --
        no residue row and no edges (reference_count counts direct edges, and a node
        with zero direct edges can hold no closure rows either). Keeps add-then-remove
        an exact row-multiset round trip."""
        node = self._node(rel, object_type, obj_name)
        if node is None:
            return
        # Deletable iff NOTHING remains: no edges (reference_count counts direct-edge
        # degree, and zero-degree nodes hold no closure rows), no own residue row, and
        # no residue references it as a subject (from-chain userset, X4a: deleting it
        # would dangle that id -- the recording reconcile collects it once the reference
        # is dropped).
        if (node.reference_count == 0
                and self._residue_row(persisted_id(node)) is None
                and not self._residue_references(persisted_id(node))):
            entity = (node.type, node.name)
            self.idx._evict_node(node)          # N15: evict before delete
            self.session.delete(node)
            # I14: the public node may have been its entity's last real node --
            # collect the entity's crossing middles if no witness remains. (The
            # demote branch below cannot orphan the entity: the surviving public
            # node is itself a witness -- derived families are never crossable.)
            self.widx._sync_entity_middles(*entity)
            return
        # survives -> demote back to implicit unless a canonical explicit-reason still
        # holds (own residue row / residue reference / active derived-public with an
        # incoming direct edge). Edit 2: without this a public node that shed its last
        # member but survives on an unrelated reference stays stuck explicit vs a fresh
        # build's implicit intern.
        self._demote_released_node(node)

    def _store_residue(self, object_type: str, rel: str, obj_name: str,
                       stars: frozenset, neg: set[int], upos: set[int]) -> None:
        """Upsert/delete the residue row; bump version; record the bump for dependent
        invalidation. Empty residues are deleted, never stored (spec §4)."""
        # The processor may intern the public object node on the write path (spec §4);
        # non-implicit so residue-only objects (star coverage, zero edges) survive GC.
        node = self.idx.node(rel, object_type, obj_name, create_if_missing=True, implicit=False)
        # Invalidate the per-reconcile residue cache for the key being written (perf
        # P3): the object's own residue is read (via the direct ``_residue_state``
        # calls) both before and after this write within one reconcile, so a stale
        # cached snapshot must never survive the mutation.
        if self.widx._residue_cache is not None:
            self.widx._residue_cache.pop((object_type, rel, obj_name), None)
        node_id = persisted_id(node)
        row = self._residue_row(node_id)
        empty = not stars and not neg and not upos
        if row is None and empty:
            return
        self._bump((object_type, rel, obj_name), row, stars, neg, upos)
        if row is None:
            self.session.add(Residue(
                store_id=self.store_id, object_node_id=node_id, relation=rel,
                stars=json.dumps(sorted([list(s) for s in stars])),
                neg=json.dumps(sorted(neg)), upos=json.dumps(sorted(upos)), version=1))
        elif empty:
            self.session.delete(row)
        else:
            row.stars = json.dumps(sorted([list(s) for s in stars]))
            row.neg = json.dumps(sorted(neg))
            row.upos = json.dumps(sorted(upos))
            row.version += 1
            self.session.add(row)
        # Maintain the reverse index in the same statement block as the row it
        # indexes: this is the ONLY live-path writer of Residue, so it is the only
        # place the index can go stale. (The early return above is safe -- no row
        # existed and none was written, so there is nothing to index.)
        self._sync_residue_refs(persisted_id(node), set() if empty else (neg | upos))

    def _bump(self, key: Key, row: Residue | None, stars: frozenset, neg: set[int],
              upos: set[int]) -> None:
        """Record, for the next round, whose answer this residue write changes on ``key``.

        Called BEFORE the row is overwritten, and compares against the STORED row: the
        callers edit the sets they were handed in place, so any other "old" value may
        already be the new one. Ids become names here and now, because a later key of the
        same round may collect a node.

        Everyone when the stars changed (that moves people no set lists, including people
        without a node), when a changed id has no node left, hence no name, or when more
        than ``SCOPE_LIMIT`` ids changed."""
        if not self.compiled.dependents.get((key[0], key[1])):
            return                                      # nobody reads this relation
        old_stars, old_neg, old_upos = (frozenset(), set(), set()) if row is None else (
            frozenset(tuple(x) for x in json.loads(row.stars)),
            set(json.loads(row.neg)), set(json.loads(row.upos)))
        changed = (neg ^ old_neg) | (upos ^ old_upos)
        names: Scope = None
        if stars == old_stars and len(changed) <= SCOPE_LIMIT:
            nodes = self._nodes_by_ids(changed)
            if len(nodes) == len(changed):
                names = {(n.predicate, n.type, n.name) for n in nodes.values()}
        self._schedule(self._bumped, key, names)

    def _sync_residue_refs(self, object_node_id: int, subjects: set[int]) -> None:
        """Bring one residue's ``ResidueRef`` rows to exactly ``subjects``.

        Diffed against the rows that exist rather than delete-all-then-reinsert, so a
        reconcile that rewrites a residue without changing its recorded set costs no
        writes. Cost is O(rows for this object), never O(store).
        """
        existing = {
            r.subject_node_id: r
            for r in self.session.exec(
                select(ResidueRef)
                .where(ResidueRef.store_id == self.store_id)
                .where(ResidueRef.object_node_id == object_node_id)).all()
        }
        for sid, row in existing.items():
            if sid not in subjects:
                self.session.delete(row)
        for sid in sorted(subjects - set(existing)):
            self.session.add(ResidueRef(store_id=self.store_id,
                                          subject_node_id=sid,
                                          object_node_id=object_node_id))

    # ------------------------------------------------------------------ #
    # Delta → key mapping (§5.2) + cascade loop (§5.1)
    # ------------------------------------------------------------------ #

    def _map_deltas_to_keys(self, rows) -> dict[Key, Scope]:
        """Coalesced invalidation map: key -> the subjects to re-evaluate there, or None
        for everyone (a full-object reconcile).

        WHY NAMES ARE ENOUGH. A plan reads its operands pointwise: with the structure of a
        key (its stored parents and grants) and the stars of its operands unchanged, the
        answer for ``s`` depends only on the operands' answers for the same ``s``. The
        closure emits one row per (subject, object) pair that flipped, while it flips, so
        the rows on an object name everyone whose reach of it changed. Where a premise
        fails, or a change has no name, the scope is EVERYONE; that is always correct, so
        it is also the answer to any doubt. A name that is MISSED stays stale for good (no
        later write heals it): do not narrow an arm below without a witness in
        ``tests/test_tk349_named_scopes.py``."""
        # Provenance: docs/tk349-changed-subjects-plan-2026-12-24.md sections 2 to 4.
        keys: dict[Key, Scope] = {}

        # P6: the closure emits O(ancestors x descendants) rows, so the per-row work is
        # kept to naming the subject, and every lookup is memoized for this call (it
        # mutates no node or residue state, so the memo is exact). The dependents of an
        # object are found ONCE, in the second pass, with the UNION of its rows' subjects.
        # ⚠ Two passes, never one: fanning an object out at its first row would drop every
        # later row's subject.
        node_by_id: dict[int, Node | None] = {}

        def get_by_id(nid: int) -> Node | None:
            if nid not in node_by_id:
                node_by_id[nid] = self.session.get(Node, nid)
            return node_by_id[nid]

        named_ok: dict[SubjectKey, bool] = {}

        def nameable(s: SubjectKey) -> bool:
            if s not in named_ok:
                named_ok[s] = self._nameable(s)
            return named_ok[s]

        # (A) subject-GC residue scan, deduped by subject_node_id: the subject node
        # was GC'd in this transaction, so its recordings (from-chain / lifted userset
        # memberships, X4; transitively-reached closure-leaf concretes) are not
        # edge-justified anywhere and no other delta reaches them -- reconcile every
        # residue still holding the id, which prunes it wholesale.
        for nid in {r.subject_node_id for r in rows}:
            if get_by_id(nid) is None:
                for ref_key in self._keys_referencing(nid):
                    self._schedule(keys, ref_key, None)

        # -- pass 1, per row: the leaf's own key, and whose reach of the object changed --
        changed: dict[Key, Scope] = {}
        for r in rows:
            # endpoints come from the row's denormalized columns: the node rows may
            # already be GC'd within this transaction, and the mapping must survive that
            o_type, o_name, o_pred = r.object_type, r.object_name, r.object_predicate
            s = (r.subject_predicate, r.subject_type, r.subject_name)
            fam = self.compiled.namespace.get((o_type, o_pred))
            if isinstance(fam, LeafFamily):
                # `raise`, not `assert`: survives `python -O` (ZT-P1-2, 2026-07-26).
                if o_name == '*':
                    # Provenance: the decision-15 scope family (compiler.py::_reject_object_wildcard_scope).
                    raise InvariantViolation(
                        'wildcard-object delta mapped to a derived key (a wildcard-object '
                        'shape the compiler should have refused reached the cascade)')
                key = (o_type, fam.owner_relation, o_name)
                if fam.kind == 'userset-storage' and s[0] != '...':
                    # a stored userset tuple arrived/left: the dependent's stars
                    # (userset_stars) and neg candidates change, and star-covered
                    # members of the userset hold no edges to invalidate them --
                    # the cheap path left order-dependent stale state (blind-audit
                    # P3: symbolic in effect, so full-object like §5.4)
                    keys[key] = None
                elif not nameable(s):
                    keys[key] = None       # symbolic delta: §5.4 full-object rule
                else:
                    named = keys.setdefault(key, set())
                    if named is not None:
                        named.add(s)
            obj = (o_type, o_pred, o_name)
            on_obj = changed.setdefault(obj, set())    # tupleset feeders need no names
            if on_obj is not None and (
                    isinstance(fam, DerivedFamily)
                    or (o_type, o_pred) in self.compiled.target_feeders):
                if nameable(s):
                    on_obj.add(s)
                else:
                    changed[obj] = None

        # -- pass 2, once per object: its dependents, for everybody pass 1 collected --
        for (o_type, o_pred, o_name), scope in changed.items():
            if isinstance(self.compiled.namespace.get((o_type, o_pred)), DerivedFamily):
                self._fan_out((o_type, o_pred), o_name, keys, scope)
            # a tupleset tuple appeared/vanished: the dependent on the SAME object, always
            # for EVERYONE -- the row's subject is the PARENT, and a changed parent moves
            # whoever the old or the new one admits (a Confluence page that stops
            # inheriting is this arm).
            for edge in self.compiled.tupleset_feeders.get((o_type, o_pred), []):
                self._schedule(keys, (edge.dependent[0], edge.dependent[1], o_name), None)
            for edge in self.compiled.target_feeders.get((o_type, o_pred), []):
                # delta on an (untainted) TTU target relation
                dep_t, dep_r = edge.dependent
                # 'ttu' only (a mixed-type untainted target of a PDerivedTTU): the
                # 'tupleset-ttu' kind went with TK107.
                # dependents = objects holding a tupleset tuple from this entity -- or a
                # STAR one of this entity's type, which hangs off w_any and so is
                # invisible from the entity alone (RC2). Omitting the star source is a
                # silent STALENESS bug, not a missing feature: a later delta on some
                # ``T:x`` would invalidate nothing, and the dependent would stay stale
                # until an unrelated write happened to reconcile it. Through a star
                # parent it is EVERYONE: this very write may be what makes the entity one
                # of the parents, and no row reports that.
                for src, scope_there in (
                        (self._node('...', o_type, o_name), scope),
                        (self.widx._w_node(o_type, '...', 'any', create=False), None)):
                    for name in self._objects_reached(
                            src, dep_t, cast(str, edge.tupleset_rel)):
                        self._schedule(keys, (dep_t, dep_r, name), scope_there)
        return keys

    def _nameable(self, s: SubjectKey) -> bool:
        """Whether a change for ``s`` can be handed on under its name. Not for a STAR
        (tested by name: both of its bridge nodes emit rows), which moves people no row
        lists; nor for a USERSET whose node is gone. A bare person without a node is fine:
        evaluation is by name, and the recordings of the dead id are found by arm (A) of
        ``_map_deltas_to_keys`` or by the barrier in ``_reconcile_subject``."""
        if s[2] == '*':
            return False
        return s[0] == '...' or self._node(*s) is not None

    def _schedule(self, keys: dict[Key, Scope], key: Key, scope: Scope) -> None:
        """Merge ``scope`` into ``keys[key]``: everyone wins, names are unioned, an empty
        scope schedules nothing, and a union past ``SCOPE_LIMIT`` becomes everyone. Every
        scope that crosses from one key to another comes through here, so patching this
        ONE method to store None gives the whole-object cascade the tests compare with."""
        if scope is None:
            keys[key] = None
            return
        if not scope:
            return
        have = keys.get(key, set())
        if have is None or scope <= have:
            return
        both = have | scope                # a new set: one scope is shared by many keys
        keys[key] = None if len(both) > SCOPE_LIMIT else both

    def _objects_reached(self, src: Node | None, object_type: str, predicate: str
                         ) -> list[str]:
        """Names of the ``(object_type, predicate)`` nodes reachable from ``src``."""
        if src is None:
            return []
        return list(self.session.exec(
            select(Node.name)
            .join(Edge, col(Edge.object_id) == col(Node.id))
            .where(Edge.store_id == self.store_id)
            .where(Edge.subject_id == persisted_id(src))
            .where(Edge.indirect_edge_count > 0)
            .where(Node.type == object_type).where(Node.predicate == predicate)
        ).all())

    def _fan_out(self, source: tuple[str, str], obj_name: str,
                 keys: dict[Key, Scope], scope: Scope) -> None:
        """Dependent invalidations for a change of derived (source) @ obj (§5.2), for the
        same ``scope``: every arm reads the source pointwise.

        ⚠ Through a userset grant (``doc#leaf <- folder:f#viewer``) the grant is only the
        ADDRESS of the dependent. The scope stays the changed MEMBERS of
        ``folder:f#viewer``; never replace them by that userset."""
        for edge in self.compiled.dependents.get(source, []):
            dep_t, dep_r = edge.dependent
            if edge.via == 'computed':
                self._schedule(keys, (dep_t, dep_r, obj_name), scope)
                continue
            if edge.via == 'ttu':
                # dependents = objects holding a tupleset tuple FROM this object
                src, predicate = self._node('...', source[0], obj_name), edge.tupleset_rel
            elif edge.via == 'userset':
                # dependents = objects granted-to by this userset node's stored tuples
                src, predicate = self._node(source[1], source[0], obj_name), edge.leaf
            else:
                raise AssertionError(f'unknown dependency via {edge.via!r}')
            for name in self._objects_reached(src, dep_t, cast(str, predicate)):
                self._schedule(keys, (dep_t, dep_r, name), scope)

    @own_autoflush(lambda self: self.session)
    def run_cascade(self, txn_start_watermark: int) -> None:
        """The in-transaction cascade: per stratum round, map the frontier's
        deltas (plus pending residue bumps) to keys, reconcile each, advance.

        Call it in the SAME transaction as the graph writes on a boolean schema, before
        committing, with ``txn_start_watermark`` the ``outbox_watermark(session,
        store_id)`` read before the first write. A transaction that wrote without
        running it refuses to commit with ``CascadeNotRun``. ``zanzibar.store.Store``
        does all of this for you."""
        # Implementation notes (moved out of the docstring, TK169):
        # A TWO-CACHE wrapper around ``_run_cascade``; both scopes are reentrant and both
        # close before the caller commits, so the paranoia checker reads true state.
        #
        # (1) The per-batch node-resolution cache: the cascade re-resolves the
        # same concrete subject/object/leaf nodes across every reconcile, leaf probe and
        # residue read of a round, so one scope over the whole cascade collapses the
        # ``node`` SELECTs (with negative caching for the many absent probes). Being
        # reentrant, under ``advance_index`` (which installs its own outer scope) it is a
        # no-op, and under a standalone ``run_cascade`` (test-matrix GraphBackend) it is
        # the outermost -- exercised under paranoia either way. See
        # ``ReachabilityIndex._node_cache_scope``.
        #
        # (2) The stored-tuple enumeration memo, installed cascade-wide
        # because the raw stored tuples it reads cannot change inside a cascade -- the
        # full premise, and the two places it must NOT be installed or widened, are in
        # ``_stored_cache_scope``'s own docstring. Unlike (1) this one is NOT installed
        # by ``advance_index``, deliberately: that scope spans the raw-write apply loop.
        #
        # (3) The opt-in ``'fixpoint'`` paranoia tier runs AFTER both scopes close, not inside
        # them. That is the stronger question -- a memoized node resolution or stored-tuple
        # enumeration cannot mask a divergence the check exists to see -- it is what
        # an earlier staleness measurement actually observed (its instrument
        # wrapped this public method), and one call site here covers all three of
        # ``_run_cascade``'s normal exits, where a check placed inside would have to be
        # repeated at each and silently skipped by the next one added. WARNING: Bound: under
        # ``advance_index`` an OUTER node-cache scope spans the apply loop, so there the
        # tier still runs inside *that* one; the tier closes its own scopes, not a
        # caller's.
        # Provenance (moved out of the docstring, TK123 item 14): the fixpoint tier is TK82;
        # the measurement is docs/tk74-staleness-net-2026-09-18.md sec 10.3.
        # Provenance (moved out of the docstring, TK123 item 14): perf N15; perf R6-10.
        # Provenance (moved out of the docstring, TK123 item 14): §5.1.
        self._tier = None
        self._tier_union = set() if paranoia_at_least(
            paranoia_level(self.session, self.store_id), PARANOIA_FIXPOINT) else None
        with self.idx._node_cache_scope(), self._stored_cache_scope():
            self._run_cascade(txn_start_watermark)
        self._check_cascade_fixpoint()
        # TK3: the debt is paid only on a NORMAL return -- a cascade (or fixpoint tier)
        # that raised leaves the store's cascade-owed mark armed, so the commit refuses.
        _clear_cascade_owed(self.session, self.store_id)

    def _fan_out_bumped(self, keys: dict[Key, Scope]) -> None:
        """Merge the dependents of the pending residue bumps into ``keys``, and clear them."""
        bumped, self._bumped = self._bumped, {}
        for (b_type, b_rel, b_name), scope in bumped.items():
            self._fan_out((b_type, b_rel), b_name, keys, scope)

    def _run_cascade(self, txn_start_watermark: int) -> None:
        self.session.flush()
        frontier_start = txn_start_watermark
        rounds = len(self.compiled.strata)

        # TK-312 park/solve loop (DEC-25; plan section 3.2). A key of a recursive SCC is
        # PARKED, never reconciled in the wave: a transient over-grant computed from a
        # stale lower stratum is self-supporting through the cycle and would survive its
        # own retraction. The lowest-stratum parked SCC is solved once the wave has
        # drained everything below it, then its own keys are dropped from later waves
        # (``settled``). With no recursive SCC ``parked`` stays empty, the loop runs
        # once and this is the unchanged one-pass wave (the Lean-modelled path).
        parked: dict[int, set[Key]] = {}
        settled: set[int] = set()
        while True:
            for _ in range(rounds):
                rows = outbox_rows(self.session, self.store_id, frontier_start)
                frontier_start = max((persisted_id(r) for r in rows), default=frontier_start)

                keys = self._map_deltas_to_keys(rows)
                self._fan_out_bumped(keys)
                self._tier_schedule(keys)

                self._park_scc_keys(keys, parked, settled)

                if not keys:
                    break

                # settle lower strata first inside the round (idempotent either way;
                # ordering just avoids provably-stale recomputes)
                def stratum_of(key: Key) -> int:
                    return self.compiled.plans[(key[0], key[1])].stratum

                for key in sorted(keys, key=lambda k: (stratum_of(k), k)):
                    object_type, rel, obj_name = key
                    subjects = keys[key]
                    if subjects is None:
                        self.reconcile(object_type, rel, obj_name)
                    else:
                        for s in sorted(subjects):
                            self.reconcile_subject(object_type, rel, obj_name, s)
                self.session.flush()

            if not parked:
                break
            sid = self._next_parked_scc(parked)
            if sid in settled:
                # unreachable while ``_park_scc_keys`` drops a settled SCC's keys: raise
                # rather than loop (the solve's own rows would re-park it forever)
                raise InvariantViolation(
                    f'cascade solved recursive SCC {sid} twice (its own keys were '
                    f're-parked after the solve: {sorted(parked[sid])})')
            self._solve_scc(sid, parked.pop(sid))
            settled.add(sid)
            # the solve's outbox rows sit above ``frontier_start``: the next wave maps
            # them, so dependents OUTSIDE the SCC hear about it
            self.session.flush()

        # quiescence (§5.1): stratification guarantees the cascade drains the work it
        # SCHEDULES. It does not schedule reconcile-time node GC, and that is the gap
        # this pass closes (TK73, 2026-09-17).
        #
        # A reconcile's step (5) may collect a recorded-subject node
        # (``_gc_subject_node``; ``_reconcile_subject`` has its own call). That demotes
        # the node and hands it to ``WildcardIndex._maybe_remove_bridges``, whose strip
        # contracts ref-counted closure edges and EMITS outbox rows -- after this
        # round's frontier snapshot was taken, and on the last budgeted round there is
        # no further round to drain them. Those rows are honest, balanced retractions
        # (an external ``drain_deltas`` replica must see them -- without them it keeps
        # the GC'd node's pairs, which a recycled SQLite id then inherits; pinned by
        # tests/test_tk79_outbox_replica.py, TK79), but they are membership-
        # NEUTRAL, so the derived key they map back to is already at its fixpoint.
        #
        # The old check tested a SYNTACTIC proxy -- "no outbox row above the final
        # frontier maps to a derived key" -- for the SEMANTIC property it wants: "no
        # derived key is stale". Late GC emission makes the two come apart. So ASK THE
        # SEMANTIC QUESTION directly: reconcile each leftover key once and require that
        # reconcile to be a FIXPOINT (the I9 property, §8.2). A key that was genuinely
        # stale reports ``changed`` and still raises; a key that is merely the shadow of
        # a neutral retraction reports False and the cascade is done.
        #
        # ⚠ The budget (``rounds``) is DELIBERATELY unchanged. ``rounds + 1`` also makes
        # this witness green -- and that is exactly why it was rejected: under a
        # sabotage that makes the leftover key GENUINELY stale, the extra round silently
        # REPAIRS it and reports success, while this pass raises. A fix that absorbs the
        # failure it is supposed to detect is an assurance step that fails by passing.
        # Evidence and the rejected alternatives: docs/tk73-cascade-quiesce-gc-2026-09-17.md.
        rows = outbox_rows(self.session, self.store_id, frontier_start)
        leftover = self._map_deltas_to_keys(rows)
        self._fan_out_bumped(leftover)
        self._settle = None
        self._tier_schedule(leftover)
        if not leftover:
            return

        settle_start = max((persisted_id(r) for r in rows), default=frontier_start)
        settle_keys = tuple(sorted(leftover))
        # Full-object reconcile even for subject-scoped leftovers: it recomputes
        # neg/upos wholesale, so it is the strictly stronger fixpoint question. Never run
        # it scoped: here it JUDGES the scopes, and a missed name must raise.
        changed = tuple(k for k in settle_keys if self.reconcile(*k))
        self._settle = SettlePass(keys=settle_keys, changed=changed)
        if changed:
            raise InvariantViolation(
                f'cascade failed to quiesce after {rounds} strata rounds; the settle '
                f'pass CHANGED derived state at {list(changed)} -- those keys were '
                f'genuinely stale (leftover keys: {list(settle_keys)})')

        self.session.flush()
        tail = self._map_deltas_to_keys(
            outbox_rows(self.session, self.store_id, settle_start))
        self._fan_out_bumped(tail)
        if tail:
            # Unobserved in practice: a fixpoint reconcile writes nothing, so it emits
            # nothing. Raise rather than loop -- an unbounded drain has no termination
            # argument here, because the extra pass runs a full reconcile that can
            # itself write and emit. A witness for this arm is a bug to understand.
            raise InvariantViolation(
                f'cascade failed to quiesce after {rounds} strata rounds; the settle '
                f'pass was a fixpoint at {list(settle_keys)} but still emitted deltas mapping '
                f'to {sorted(tail)}')

    # ------------------------------------------------------------------ #
    # The opt-in per-cascade I9 tier (TK82, paranoia level 'fixpoint')
    # ------------------------------------------------------------------ #

    def _park_scc_keys(self, keys: dict, parked: dict, settled: set) -> None:
        """Move every scheduled key of a recursive SCC out of ``keys``: into ``parked``
        for its SCC, or (SCC already solved this cascade) dropped. A named method so the
        permanent sabotage (``tests/test_tk312_scc_cascade.py``) can patch ONE symbol."""
        for key in [k for k in keys if self.compiled.plans[(k[0], k[1])].scc is not None]:
            del keys[key]
            sid = self.compiled.plans[(key[0], key[1])].scc
            if sid not in settled:
                parked.setdefault(sid, set()).add(key)

    def _next_parked_scc(self, parked: dict) -> int:
        """The parked SCC to solve next: the lowest stratum (ties by index)."""
        return min(parked, key=lambda s: (
            self.compiled.plans[self.compiled.sccs[s][0]].stratum, s))

    def _tier_schedule(self, keys) -> None:
        """Record keys the cascade has just SCHEDULED, for the fixpoint tier.

        ⚠ THE SIDE THIS READS FROM IS THE WHOLE DESIGN, and it is not observable by any
        clean-traffic measurement. On unmutated traffic the scheduled union and the
        dispatched (reconciled) set are BYTE-IDENTICAL -- ``union_minus_dispatched = 0``
        over 3,744 clean cascades (2026-09-18c) -- so the right and the wrong source cost
        the same, produce the same union and the same zero false-positive rate. Only
        fault injection separates them: the key of a SKIPPED reconcile is absent from the
        dispatched set *by construction*, because its reconcile is precisely what did not
        run, so a tier sourced from the execution side ships DEAD (measured: raises on
        0 of 43 genuinely-wrong arms, against 43 of 43 for this one).

        Called from the scheduling sites only -- after ``_map_deltas_to_keys`` plus the
        bumped fan-out in each round, and on the terminal ``leftover``. It is a named
        method rather than an inline ``update`` so the permanent sabotage
        (``tests/test_cascade_fixpoint_tier.py::test_sabotage_reconciled_union_ships_dead``)
        can re-source the union from the execution side by patching ONE symbol, which is
        the refactor this design chooses against. Do not inline it.
        """
        if self._tier_union is not None:
            self._tier_union.update(keys)

    def _check_cascade_fixpoint(self) -> None:
        """I9 over the cascade's scheduled-key union: every key the cascade scheduled
        must now re-reconcile to a fixpoint (boolean spec §8.2 I9; TK82).

        Runs only at paranoia ``'fixpoint'``; ``_tier_union is None`` otherwise, and this
        is a single test per cascade. Detects EXECUTION-side misses -- a scheduled
        reconcile that did not run, or ran wrong. A key never scheduled at all is out of
        scope by construction; ``audit_fixpoint`` is the detector for that class, at
        O(live derived keys) rather than O(cascade work).

        ⚠ Do NOT write "the tier is a subset of ``audit_fixpoint``". The per-cascade
        ratio of union size to ``audit_fixpoint`` scope EXCEEDS 1 (max 2.0 measured
        2026-09-18c): the union is scheduled from deltas, so it can hold keys whose
        object has just gone dead and left ``_live_keys_of``'s enumeration -- keys
        ``audit_fixpoint`` would never visit.

        Like the settle pass this repairs as it detects (``reconcile`` is a mutator) and
        then raises, so the caller's rollback is what restores the pre-write state.
        """
        union, self._tier_union = self._tier_union, None
        if union is None:
            return
        keys = tuple(sorted(union))
        # Full-object reconcile even for subject-scoped schedulings: it recomputes
        # neg/upos wholesale, so it is the strictly stronger fixpoint question (the
        # settle pass takes the same decision for the same reason).
        changed = tuple(k for k in keys if self.reconcile(*k))
        self._tier = FixpointTier(keys=keys, changed=changed)
        # A fixpoint reconcile writes nothing, so it bumps nothing; on the changed path
        # we raise and the transaction is dead either way. Clearing keeps a caller that
        # swallows the violation from carrying this cascade's bumps into the next one.
        self._bumped = {}
        if changed:
            raise InvariantViolation(
                f'I9: the cascade left derived state STALE at {list(changed)} -- '
                f'the re-reconcile of its SCHEDULED keys was not a fixpoint '
                f'(scheduled union: {list(keys)})')

    # ------------------------------------------------------------------ #
    # Recursive SCCs (TK-312, DEC-25): least-fixpoint solve, over-delete + re-derive
    # ------------------------------------------------------------------ #

    def _scc_dependents(self, key: Key, sid: int) -> list[Key]:
        """The keys that read ``key`` and sit in the SAME recursive SCC ``sid``:
        ``_fan_out``'s invalidations, filtered to the SCC. Sorted (deterministic)."""
        out: dict[Key, Scope] = {}
        self._fan_out((key[0], key[1]), key[2], out, None)
        return sorted(k for k in out
                      if self.compiled.plans[(k[0], k[1])].scc == sid)

    def _scc_live_keys(self, sid: int) -> set[Key]:
        """Every live key of every member relation of SCC ``sid`` (backfill / audit)."""
        return {(t, r, n) for (t, r) in self.compiled.sccs[sid]
                for n in self._live_keys_of(t, r)}

    def _clear_derived_key(self, key: Key) -> bool:
        """Drop ALL derived state of ``key``: every derived incoming edge, the residue,
        the recorded-subject nodes the residue anchored, the public node. This is
        ``_reconcile`` steps (3)-(5) with the target state EMPTY, so the canonical form
        (an add-then-remove row-multiset round trip) is preserved. Returns True iff
        anything was dropped."""
        object_type, rel, obj_name = key
        with self._residue_cache_scope(), self._stored_cache_scope():
            obj_node = self._node(rel, object_type, obj_name)
            if obj_node is None:
                return False
            changed = False
            old_stars, old_neg, old_upos = self._residue_state(object_type, rel, obj_name)
            subjects = self._nodes_by_ids(
                e.subject_id for e in self._direct_incoming(persisted_id(obj_node)))
            for n in sorted(subjects.values(),
                            key=lambda n: (n.predicate, n.type, n.name)):
                self._write_derived((n.predicate, n.type, n.name), object_type, rel,
                                    obj_name, add=False)
                changed = True
            if old_stars or old_neg or old_upos:
                self._store_residue(object_type, rel, obj_name, frozenset(), set(), set())
                changed = True
                for nid in old_neg | old_upos:
                    self._gc_subject_node(nid)
            if changed:
                self._gc_public_node(object_type, rel, obj_name)
            return changed

    def _scc_requeue(self, adj: dict, key: Key) -> list[Key]:
        """The region keys to re-derive after ``key`` changed during a solve. A named
        seam so the one-pass sabotage (``tests/test_tk312_scc_solve.py``) patches ONE
        symbol; do not inline it."""
        return adj[key]

    def _solve_scc(self, sid: int, scheduled) -> None:
        """Solve recursive SCC ``sid`` as a LEAST fixpoint for the ``scheduled`` keys and
        everything downstream of them inside the SCC (DEC-25; plan section 3.3).

        1. REGION: the closure of ``scheduled`` under same-SCC dependents (a visited set:
           a data cycle revisits).
        2. OVER-DELETE: ``_clear_derived_key`` for every region key. Re-deriving from the
           persisted state instead is unsound on cyclic data: a self-supporting cycle
           keeps itself alive ("a views because b views because a").
        3. RE-DERIVE: a worklist of ``reconcile`` over the region; a key that changed
           re-enqueues its region dependents. Keys outside the region are fixed while it
           is solved (lower strata and the rest of the SCC are unchanged), so truth only
           grows from the empty state and the iteration reaches the least fixpoint.
           A defensive cap raises ``InvariantViolation`` instead of looping.
        """
        members = set(self.compiled.sccs[sid])
        adj: dict[Key, list[Key]] = {}
        queue = deque(sorted(scheduled))
        while queue:
            k = queue.popleft()
            if k in adj:
                continue
            if (k[0], k[1]) not in members:
                raise InvariantViolation(
                    f'_solve_scc({sid}): key {k} is not a member of SCC {sorted(members)}')
            adj[k] = self._scc_dependents(k, sid)
            queue.extend(d for d in adj[k] if d not in adj)
        region = sorted(adj)

        for k in region:                                  # over-delete
            self._clear_derived_key(k)

        node_rows = self.session.exec(
            select(func.count()).select_from(Node).where(Node.store_id == self.store_id)
        ).one()
        cap = (len(region) + 1) * (node_rows + 1)
        pending = set(region)
        work = deque(region)
        steps = 0
        while work:
            k = work.popleft()
            pending.discard(k)
            steps += 1
            if steps > cap:
                raise InvariantViolation(
                    f'_solve_scc({sid}) did not converge within {cap} reconciles '
                    f'(region {region})')
            if self.reconcile(*k):
                for d in self._scc_requeue(adj, k):
                    if d not in pending:
                        pending.add(d)
                        work.append(d)

    def _scc_snapshot(self, keys) -> dict:
        """Derived state of ``keys`` by node KEY (never id: ids are recycled): the
        incoming derived edge subjects and the residue, ids resolved to keys."""
        snap: dict = {}
        for key in sorted(keys):
            object_type, rel, obj_name = key
            obj_node = self._node(rel, object_type, obj_name)
            if obj_node is None:
                continue
            stars, neg, upos = self._residue_state(object_type, rel, obj_name)
            nodes = self._nodes_by_ids(
                [e.subject_id for e in self._direct_incoming(persisted_id(obj_node))]
                + sorted(neg | upos))

            def keyed(ids, nodes=nodes):  # called in this iteration only; bound for B023
                return frozenset((nodes[i].predicate, nodes[i].type, nodes[i].name)
                                 for i in ids if i in nodes)
            edges = keyed(e.subject_id for e in self._direct_incoming(persisted_id(obj_node)))
            state = (edges, frozenset(stars), keyed(neg), keyed(upos))
            if any(state):
                snap[key] = state
        return snap

    def _audit_scc(self, sid: int) -> None:
        """I9 for a recursive SCC: compare its derived state with a from-scratch solve.
        Reconciling each key cannot see a self-supporting cycle (it is a reconcile
        fixpoint), so this comparison is the only detector. Repairs as it detects."""
        keys = self._scc_live_keys(sid)
        before = self._scc_snapshot(keys)
        self._solve_scc(sid, keys)
        after = self._scc_snapshot(keys)
        if before != after:
            diff = sorted(k for k in set(before) | set(after)
                          if before.get(k) != after.get(k))
            raise InvariantViolation(
                f'recursive SCC {sorted(self.compiled.sccs[sid])} is not the least '
                f'fixpoint -- a from-scratch solve differs at {diff} (a self-supporting '
                f'cycle is a reconcile-fixpoint that a per-key reconcile cannot see)')

    # ------------------------------------------------------------------ #
    # Backfill / bootstrap (§5.5)
    # ------------------------------------------------------------------ #

    def _live_keys_of(self, object_type: str, rel: str,
                      _seen: frozenset = frozenset()) -> set[str]:
        """Object names with any state under (object_type, rel): positive-leaf family
        nodes (subtrahends never generate candidates, only filter), the public node
        family, plus -- for derived leaves with no storage family of their own --
        the objects discoverable through what they read: tupleset-tuple families for
        TTU leaves, the referenced relation's own live keys for computed references.
        (Live maintenance reaches those objects via dependents-invalidation; backfill
        must reach them by enumeration.)

        ``_seen`` is the visited guard (TK-312): the relations whose enumeration is in
        progress up the ``derived-computed`` recursion. A computed-reference cycle is
        refused at parse time (ASK-1), so this is defensive; a revisit adds nothing."""
        if (object_type, rel) in _seen:
            return set()
        _seen = _seen | {(object_type, rel)}
        names: set[str] = set()
        plan = self.compiled.plans[(object_type, rel)]
        preds = [rel] + [spec.predicate for spec in plan.leaves
                         if spec.positive and spec.kind in ('closure', 'derived-userset')]
        for pred in preds:
            rows = self.session.exec(
                select(Node).where(Node.store_id == self.store_id)
                .where(Node.type == object_type).where(Node.predicate == pred)
                .where(Node.wildcard == '')
            ).all()
            names.update(n.name for n in rows)

        for spec in plan.leaves:
            if not spec.positive or spec.kind in ('closure', 'derived-userset'):
                continue
            if spec.kind == 'derived-computed':
                # same-object reference: any object live under the referenced relation
                names |= self._live_keys_of(object_type, spec.predicate, _seen)
            elif spec.kind == 'derived-ttu':
                # objects holding tupleset tuples: the (T, *, tupleset_rel) family
                node = self._find_leaf_node(spec)
                rows = self.session.exec(
                    select(Node).where(Node.store_id == self.store_id)
                    .where(Node.type == object_type)
                    .where(Node.predicate == node.tupleset_rel)
                    .where(Node.wildcard == '')
                ).all()
                names.update(n.name for n in rows)
        return names

    @own_autoflush(lambda self: self.session)
    def backfill(self, chunk_size: int = 200) -> None:
        """Bootstrap/repair derived state from existing leaf data: per stratum
        in topo order, reconcile every object with any positive-leaf state. Chunked,
        idempotent, mirroring the wildcard ``backfill()`` precedent; doubles as the
        recovery path when ``audit_fixpoint`` finds an inconsistent key."""
        # Provenance (moved out of the docstring, TK123 item 14): the I9 invariant.
        # Provenance (moved out of the docstring, TK123 item 14): §5.5.
        # TK-312: a relation inside a recursive SCC is not reconciled once per key (one
        # pass would leave a half-derived cycle); each SCC of the stratum is SOLVED, as a
        # least fixpoint over every live key of its members. The stratum's plain
        # relations and its SCCs never depend on each other (one stratum, no edge).
        for stratum in self.compiled.strata:
            sids: set[int] = set()
            for (object_type, rel) in stratum:
                scc = self.compiled.plans[(object_type, rel)].scc
                if scc is not None:
                    sids.add(scc)
                    continue
                names = sorted(self._live_keys_of(object_type, rel))
                for i in range(0, len(names), chunk_size):
                    for obj_name in names[i:i + chunk_size]:
                        self.reconcile(object_type, rel, obj_name)
                    self.session.flush()
            for sid in sorted(sids):
                self._solve_scc(sid, self._scc_live_keys(sid))
                self.session.flush()
        self._bumped = {}
        _clear_cascade_owed(self.session, self.store_id)   # TK3: on a normal return only

    # ------------------------------------------------------------------ #
    # I9 fixpoint audit (§8.2)
    # ------------------------------------------------------------------ #

    @own_autoflush(lambda self: self.session)
    def audit_fixpoint(self) -> None:
        """Assert that reconciling every live derived key produces zero changes. On a hit,
        ``backfill()`` is the recovery path.

        Contract -- this is a REPAIRING MUTATOR, not a read-only
        check. It walks strata in topo order and calls ``reconcile`` on each live
        derived key; on the FIRST key whose reconcile changed anything it has ALREADY
        WRITTEN that key's repair, then raises ``InvariantViolation``. Every later key
        is left untouched (neither checked nor repaired). So:

          * for DIAGNOSIS, call it inside a transaction the caller ROLLS BACK -- a
            raise then means "at least one key was stale", nothing more;
          * for REPAIR, call ``backfill()`` (reconciles every live derived key, no
            raise) and COMMIT; committing after an ``audit_fixpoint`` raise keeps
            the first stale key's repair and leaves every later stale key stale;
          * never swallow the exception: that silently repairs the first stale key
            and reports nothing.

        Cost is O(live derived keys in the store), unbounded by the size of any write,
        so it is never a write-path default and is deliberately absent from the
        paranoia ladder. Missed reconciles inside a cascade are caught per cascade by
        the ``'fixpoint'`` paranoia level; a key that was never SCHEDULED is outside
        that check by construction, and this audit is the only detector for that
        class. On the composed system it is reached via ``Store.proc`` (``None`` when
        the schema has no boolean relation).

        A recursive SCC (TK-312) is audited differently: a self-supporting cycle ("a
        views because b views because a") IS a reconcile-fixpoint, so reconciling its
        keys cannot see it. ``_audit_scc`` snapshots the SCC's derived state, re-solves
        it from scratch and raises when the two differ (the same repairing-mutator
        contract: the solved state is what remains).
        """
        # Provenance (moved out of the docstring, TK123 item 14): invariant I9.
        # (TK169) The per-cascade check is _check_cascade_fixpoint; _bumped is cleared
        # only on the clean path. No library code calls this; the test suite does.
        # Provenance (moved out of the docstring, TK123 item 14): §5.5; TK85, 2026-10-13.
        for stratum in self.compiled.strata:
            sids: set[int] = set()
            for (object_type, rel) in stratum:
                scc = self.compiled.plans[(object_type, rel)].scc
                if scc is not None:
                    sids.add(scc)
                    continue
                for obj_name in sorted(self._live_keys_of(object_type, rel)):
                    if self.reconcile(object_type, rel, obj_name):
                        raise InvariantViolation(
                            f'I9: reconcile of ({object_type}, {rel}, {obj_name}) was '
                            f'not a fixpoint -- derived state was stale')
            for sid in sorted(sids):
                self._audit_scc(sid)
        self._bumped = {}
