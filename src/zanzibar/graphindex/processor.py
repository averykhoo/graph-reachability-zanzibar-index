"""
DeltaProcessor: stratified IVM for derived (boolean) relations.

The processor consumes the closure's flips (``unheard.py``) and maintains, per derived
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

import functools
from collections import deque
from collections.abc import Collection, Iterable, Mapping
from contextlib import contextmanager
from functools import cached_property
from itertools import groupby
from typing import Any, NamedTuple, cast

from sqlmodel import select

from zanzibar._autoflush import own_autoflush
from zanzibar._interrupt import refusing_after_a_change
from zanzibar.schema.errors import InterruptedWrite
from zanzibar.schema import (CompiledBooleans, DerivedFamily, LeafFamily)
from zanzibar.schema.boolean import _tarjan_sccs

from . import blocks
from .cascade_mark import clear as _clear_cascade_owed
from .cascade_mark import keep_bumps as _keep_bumps
from .cascade_mark import kept_bumps as _kept_bumps
from .core import persisted_id
from .invariants import (InvariantViolation, PARANOIA_FIXPOINT,
                         paranoia_at_least, paranoia_level)
from . import core, pairreads, unheard
from .models import Node
from .overlay import Overlay, Record, UndeclaredRead, opened, rows_changed
from .wildcard import WildcardIndex

SubjectKey = tuple[str, str, str]      # (predicate, type, name); predicate '...' for bare
Key = tuple[str, str, str]             # (object_type, relation, object_name)
# Whom one key must be re-evaluated for: the subjects NAMED in the set, or everyone (None).
# Names, never node ids: a node can die mid-round while its person still has to be looked at.
Scope = set[SubjectKey] | None

class SettlePass(NamedTuple):
    """What ``_run_cascade``'s terminal fixpoint assertion looked at and concluded.

    ``keys`` are the derived keys still reachable from unheard flips after the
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
#   * ``closure`` VIOLATES (P). ``_SetContext`` finds its subjects in the closure rows on the
#     leaf (``Overlay.read_into``) -- the FULL TRANSITIVE CLOSURE, not the raw stored tuples.
#     A userset node reachable only transitively (``group:g1#member -> group:g2#member ->
#     doc:y#a.0``) is therefore recorded on ``doc:y`` while holding no edge on it, and
#     is deleted the moment its one real edge goes.
#   * ``derived-computed`` VIOLATES (P) too, since the 2026-07-17 Fix A lift made it read
#     the operand's residue ``upos``: it now records edge-FREE userset memberships
#     lifted out of another residue. (There ``reference_count`` happens to still protect
#     the node, but that is an accident of the current leaf set, not the stated reason --
#     so it cannot carry a GC-safety argument.)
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
# from subject id to recording residue (``residuesets.py``, maintained in
# ``Overlay._send_records``), never a leaf-kind whitelist. Both
# lookups below are now indexed seeks and neither consults a leaf kind, so the
# whitelist mechanism stays retired. The reasoning above is kept because it is what
# forbids re-introducing it: a correct whitelist would have to re-establish (P) for
# each kind, and (P) is a property of the *candidate-resolution* code, which is free
# to widen at any time (as ``closure`` and Fix A both did) without anyone noticing
# the whitelist went stale. An index has no such coupling -- it is keyed on the ids
# actually recorded, so widening candidate resolution maintains it automatically.


def _shape(pred: str, s_type: str) -> tuple[str, str]:
    return (s_type, pred)


def _check_change_tables(compiled: CompiledBooleans, declared: Collection[tuple[str, str]]) -> None:
    """Every relation a plan reads must be one whose changes the cascade hands on to that plan;
    otherwise the plan's answers go stale unseen. ``UndeclaredRead``, when a processor is built,
    for a table of the compiler that misses an entry. ``declared``: every ``(type, relation)``."""
    def told(owner: tuple[str, str], table: Mapping, at: tuple[str, str], via: str,
             **more: str) -> bool:
        return any(e.dependent == owner and e.via == via
                   and all(getattr(e, k) == v for k, v in more.items())
                   for e in table.get(at, ()))

    def family_of(at: tuple[str, str]) -> bool:
        # ``_map_deltas_to_keys`` hands a derived relation's changes on through this entry
        return isinstance(compiled.namespace.get(at), DerivedFamily)

    def need(owner: tuple[str, str], ok: bool, what: str) -> None:
        if not ok:
            name = '#'.join(owner)
            raise UndeclaredRead(f'{name} reads {what}, and no table hands a change of it on to '
                                 f'{name}')

    def stored(owner: tuple[str, str], leaf: str) -> bool:
        family = compiled.namespace.get((owner[0], leaf))
        return isinstance(family, LeafFamily) and family.owner_relation == owner[1]

    for key, plan in compiled.plans.items():
        t = key[0]
        for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True):
            if spec.kind == 'closure':
                need(key, stored(key, node.predicate), f'{t}#{node.predicate}')
            elif spec.kind == 'derived-computed':
                at = (t, node.relation)
                need(key, family_of(at) and told(key, compiled.dependents, at, 'computed'),
                     f'{t}#{node.relation}')
            elif spec.kind == 'derived-userset':
                at = (node.subject_type, node.subject_predicate)
                need(key, stored(key, node.predicate)
                     and family_of(at)
                     and told(key, compiled.dependents, at, 'userset', leaf=node.predicate),
                     f'{at[0]}#{at[1]}')
            else:
                ts = node.tupleset_rel
                need(key, told(key, compiled.tupleset_feeders, (t, ts), 'ttu', tupleset_rel=ts),
                     f'{t}#{ts}')
                for parent in node.parent_types:
                    at = (parent, node.target_rel)
                    # a parent type without that relation has nobody in it
                    if at in compiled.tainted:
                        need(key, family_of(at)
                             and told(key, compiled.dependents, at, 'ttu', tupleset_rel=ts),
                             f'{at[0]}#{at[1]}')
                    elif at in declared:
                        need(key, told(key, compiled.target_feeders, at, 'ttu', tupleset_rel=ts),
                             f'{at[0]}#{at[1]}')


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
        # pass (a SELECT of the edges + a Node IN SELECT), so the pair issued 4 SQL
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


class _Operands:
    """What one leaf of a plan reads: the relations in ``keys`` on their objects, and what
    ``_SetContext`` read for all of them together. A subject is a member when it is one of
    ANY of the keys."""

    def __init__(self, keys: Iterable[Key], star_types: Iterable[str] = ()):
        self.keys = tuple(keys)
        self.names = {(t, n) for t, _rel, n in self.keys}
        self.star_types = tuple(star_types)          # of a stored ``T:*`` parent
        self.plain: set[int] = set()                 # ids reaching an ordinary relation
        self.edges: set[int] = set()                 # ids reaching a derived relation
        self.upos: set[int] = set()
        self.plain_stars: set[tuple[str, str]] = set()
        self.starred: list[tuple[frozenset, frozenset[int]]] = []   # (stars, neg) of a residue

    def stars(self) -> frozenset:
        return frozenset(self.plain_stars).union(*(stars for stars, _neg in self.starred))


class _Reads:
    """What evaluating one derived key reads, as ``DeltaProcessor._declare`` announces it: the
    nodes of its operands and subjects, the operands' residues and closure rows. The evaluation
    does NOT go by this list: it asks for the operands of each leaf itself, so that one missing
    here raises ``UndeclaredRead``."""

    def __init__(self, proc: 'DeltaProcessor', key: Key,
                 names: Collection[SubjectKey] | None):
        self.proc, self.key, self.names = proc, key, names
        self.leaves = proc._operands_of(key)
        # No operand can hold for EVERY object (a ``T:*`` object): the compiler refuses such a
        # shape on every relation a plan reads (``_reject_object_wildcard_scope``), so there
        # is no 'all' node to read beside an operand's own.
        self.operands = sorted({key, *(k for ops in self.leaves.values() for k in ops.keys)})
        self.shapes = {(t, p) for t, p in proc.subject_shapes
                       if names is None or any((s[1], s[0]) == (t, p) for s in names)}
        # For everyone: also the userset of each stored grant, and the from-chain userset
        # subjects of TTU leaves (oracle ttu_leaf identity rule; lookup-gate X4a), which may
        # have no node.
        self.wanted: set[SubjectKey] = set(names) if names is not None else {
            *proc._from_chain_keys(key[0], key[2], proc.compiled.plans[key[0], key[1]]),
            *((r, t, n) for leaf, ops in self.leaves.items() if leaf[0] == 'derived-userset'
              for t, r, n in ops.keys)}

    def node_keys(self) -> Iterable[tuple[str, str, str, str]]:
        yield from ((r, t, n, '') for t, r, n in self.operands)
        yield from ((p, t, '*', 'any') for t, p in self.shapes)
        yield from ((*s, '') for s in self.wanted)

    def node(self, key: tuple[str, str, str, str]) -> Node | None:
        """The node with this key. Looked up one by one, never as "one of ``node_keys``": a key
        missing there must be an ``UndeclaredRead``, not a node that does not exist."""
        m = self.proc._overlay()
        if key not in m.cache:
            m.find((key,))
        return m.cache[key]

    def node_id(self, key: Key) -> int | None:
        """The id of the node of one relation on one object."""
        n = self.node((key[1], key[0], key[2], ''))
        return None if n is None else persisted_id(n)

    @cached_property
    def star_ids(self) -> dict[int, tuple[str, str]]:
        """The star node of each subject shape."""
        return {persisted_id(n): (t, p) for t, p in sorted(self.shapes)
                if (n := self.node((p, t, '*', 'any'))) is not None}

    @cached_property
    def named(self) -> set[int] | None:
        """The ids of the subjects and of their stars; None: everyone."""
        return None if self.names is None else {
            *(persisted_id(n) for s in self.names if (n := self.node((*s, ''))) is not None),
            *self.star_ids}

    @cached_property
    def objects(self) -> dict[Key, int]:
        """The node of every operand, and of the key itself."""
        return {k: i for k in self.operands if (i := self.node_id(k)) is not None}

    @cached_property
    def records(self) -> dict[Key, int]:
        """Those that are derived, so that a residue belongs to them."""
        return {k: i for k, i in self.objects.items()
                if (k[0], k[1]) in self.proc.compiled.tainted}

    def people(self) -> set[int]:
        """Everyone the rows and residues that were read name."""
        m, out = self.proc._overlay(), set[int]()
        for i in self.records.values():
            out |= m.record(i).neg | m.record(i).upos
        for _o, s, _direct in m.holding(self.objects.values(), None):
            out.add(s)
        return out - self.star_ids.keys()


class _SetContext(_EvalContext):
    """The evaluation context for MANY subjects of one object.

    What every leaf of the plan needs is DECLARED and read beforehand (``DeltaProcessor._declare``),
    for a whole piece of a cascade round in a few statements. The constructor and the plan run
    inside ``Overlay.closed``, where a read nobody declared raises ``UndeclaredRead`` instead of
    counting as "not a member". The plan's own ``check_fn`` / ``stars_fn`` run without SQL, so ``and`` /
    ``or`` / ``but not`` are the same compiled closures as for one subject, and only the reads
    of ``_EvalContext`` have a second form here. The answers are those of the moment of
    construction: take them all before writing.

    ``names`` are the subjects to evaluate. None is EVERYONE who can need a record: whoever is
    a member of some leaf by name, whoever an operand's residue excludes by name, the
    object's current edge holders and recorded subjects, and ``also``. Anybody else has the
    star's answer at every leaf, hence the star's answer, and nothing is recorded for that."""
    # Always NON-reflexive (the reconcile's reading), see ``_EvalContext``.

    def __init__(self, proc: 'DeltaProcessor', key: Key,
                 names: Collection[SubjectKey] | None):
        super().__init__(proc, key[0], key[2])
        proc._declare({key: names})
        with proc._overlay().closed():
            self._gather(_Reads(proc, key, names))

    def _gather(self, reads: '_Reads') -> None:
        """Who the subjects are and what holds for them, from the rows that were read."""
        proc, key, names = self.proc, reads.key, reads.names
        m, tainted = proc._overlay(), proc.compiled.tainted
        self._leaves, star_ids = reads.leaves, reads.star_ids
        ids = {k: reads.node_id(k) for k in
               dict.fromkeys((key, *(k for ops in self._leaves.values() for k in ops.keys)))}
        nothing: tuple[frozenset, frozenset, frozenset] = (frozenset(), frozenset(), frozenset())
        states = {}
        for k, i in ids.items():
            if (k[0], k[1]) in tainted:
                r = None if i is None else m.record(i)
                states[k] = nothing if r is None else (r.stars, r.neg, r.upos)
        self.own = states[key]
        own_id = ids[key]
        reaching: dict[int, set[int]] = {}
        self.edge_holders: set[int] = set()        # subject ids with a direct edge on the object
        for o_id, s_id, direct in m.holding([i for i in ids.values() if i is not None],
                                               reads.named):
            reaching.setdefault(o_id, set()).add(s_id)
            if o_id == own_id and direct > 0:
                self.edge_holders.add(s_id)

        recorded = set(self.edge_holders)
        if names is None:
            recorded |= self.own[1] | self.own[2]
        for ops in self._leaves.values():
            for k in ops.keys:
                hit = reaching.get(cast(int, ids[k]), set())
                if (k[0], k[1]) in tainted:
                    stars, neg, upos = states[k]
                    ops.edges |= hit
                    ops.upos |= upos
                    if stars:
                        ops.starred.append((stars, neg))
                    recorded |= neg | upos
                else:
                    ops.plain |= hit
                    ops.plain_stars |= {star_ids[i] for i in hit & star_ids.keys()}
                recorded |= hit

        # -- the subjects, with their node if they have one, in a fixed order --
        self.subjects: dict[SubjectKey, Node | None] = {}
        found: dict[SubjectKey, Node] = {}
        if names is None:
            loaded = m.load_nodes(sorted(recorded - star_ids.keys())).values()
            found = {(n.predicate, n.type, n.name): n for n in loaded if n.wildcard == ''}
        for s in sorted(reads.wanted | found.keys()):
            self.subjects[s] = found.get(s) or reads.node((*s, ''))
        self._ids = {s: persisted_id(n) for s, n in self.subjects.items() if n is not None}

    def _member(self, ops: _Operands, s: SubjectKey) -> bool:
        """``DeltaProcessor.member_check`` on any of ``ops.keys``."""
        # The exceptions of an operand count against the stars of THAT operand only: whoever
        # is blocked in one of two folders open to everyone still sees the other. So
        # ``starred`` stays a list of pairs; every other field may be pooled.
        s_id, shape = self._ids.get(s), _shape(s[0], s[1])
        if s_id is not None and (
                s_id in ops.plain or s_id in (ops.edges if s[0] == '...' else ops.upos)):
            return True
        return shape in ops.plain_stars or any(
            shape in stars and s_id not in neg for stars, neg in ops.starred)

    def leaf_check(self, leaf_pred: str, s: SubjectKey) -> bool:
        return self._member(self._leaves['closure', leaf_pred], s)

    def leaf_stars(self, leaf_pred: str) -> frozenset:
        return self._leaves['closure', leaf_pred].stars()

    def derived_check(self, rel: str, s: SubjectKey) -> bool:
        return self._member(self._leaves['derived-computed', rel], s)

    def derived_stars(self, rel: str) -> frozenset:
        return self._leaves['derived-computed', rel].stars()

    def userset_check(self, leaf: str, t: str, p: str, s: SubjectKey) -> bool:
        ops = self._leaves['derived-userset', leaf, t, p]
        # the stored grant itself is a member, see ``_EvalContext.userset_check``
        return (s[0] == p and (s[1], s[2]) in ops.names) or self._member(ops, s)

    def userset_stars(self, leaf: str, t: str, p: str) -> frozenset:
        return self._leaves['derived-userset', leaf, t, p].stars()

    def ttu_check(self, target: str, ts: str, parent_types: tuple, s: SubjectKey) -> bool:
        ops = self._leaves['derived-ttu', target, ts, parent_types]
        # the two shape rules of ``_EvalContext.ttu_check``: a stored ``T:*`` parent makes
        # every ``T:<any>#target`` a member, a stored parent ``p`` makes ``p#target`` one
        return (s[0] == target and (s[1] in ops.star_types or (s[1], s[2]) in ops.names)
                ) or self._member(ops, s)

    def ttu_stars(self, target: str, ts: str, parent_types: tuple) -> frozenset:
        ops = self._leaves['derived-ttu', target, ts, parent_types]
        return ops.stars() | {(t, target) for t in ops.star_types}


def _refused_if_cut(method):
    """An exception out of ``method`` after it changed something refuses the session's commit
    until a rollback: running it again would not finish the work (TK-357). Taking the unheard
    changes is such a change: a second run would not hear them."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        start = rows_changed(self.session), unheard.drained(self.session)
        with refusing_after_a_change(
                self.session, f'DeltaProcessor.{method.__name__}',
                lambda: (rows_changed(self.session), unheard.drained(self.session)) != start):
            return method(self, *args, **kwargs)
    return wrapper


class DeltaProcessor:
    """Maintains a ``WildcardIndex``'s derived (``and`` / ``but not``) relations.

    The graph index stores the leaf relations a write touches; every boolean relation is
    derived from them, and this processor keeps it current by re-deriving what the writes of
    the transaction changed. Build one per index as
    ``DeltaProcessor(widx, ruleset.compiled)`` and pass it as ``proc`` when you drive the
    apply step yourself; a ``Store`` builds and runs its own, so most programs never touch
    it. A pure-union schema (no ``and`` / ``but not``) needs none."""
    # Provenance (moved out of the docstring, TK123 item 14): boolean spec §5.

    def __init__(self, widx: WildcardIndex, compiled: CompiledBooleans):
        _check_change_tables(compiled, widx._declared_keys())
        self.widx = widx
        self.idx = widx.idx
        if compiled.plans:                  # what is written from here on is kept for it
            widx.idx.cascade_hears = True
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
        # The write call of the cascade or backfill under way, which checks the dependents
        # of its own bumps. Bumps made outside it are kept for the transaction.
        self._covered: Overlay | None = None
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
        # Stored-tuple enumeration memo (perf R6-10). Tri-state:
        # None = NO scope installed, so every read goes to SQL; a dict = a scope
        # is open and the enumerations below are memoized within it. Installed by
        # ``_stored_cache_scope``, whose docstring carries the correctness argument, and by
        # ``WildcardIndex._read_once`` on the private copy one lookup reads through.
        self._stored_cache: dict | None = None
        # Non-vacuity counters for the memo, read by
        # ``benchmarks/profile_r6_write.py::target_cascade``. They exist because a
        # post-fix "0 calls" is ambiguous between "the memo worked" and "the probe
        # stopped reaching the code" (instrument correction (ii),
        # benchmarks/results/R6_PROFILE_2026-08-17.md); hits/misses disambiguate.
        # Only touched while a scope is installed -- a dict increment beside a SQL
        # round trip, and zero cost on the uncached path.
        self._stored_cache_stats = {'hits': 0, 'misses': 0, 'scopes': 0, 'keys_max': 0}
        # What ``_declare`` has read: key -> scope, good while ``Overlay.epoch`` is the same.
        self._declared: dict[Key, Scope] = {}
        self._declared_at: tuple[Overlay, int] | None = None
        # TK144 (C5): the facade's derived read evaluates plans through a processor;
        # the first one built over a facade is that processor. Reads never write.
        if getattr(widx, '_self_read_proc', None) is None:
            widx._self_read_proc = self

    # ------------------------------------------------------------------ #
    # Node / state accessors (read-only; never intern on reads)
    # ------------------------------------------------------------------ #

    def _overlay(self) -> Overlay:
        """The rows of the write call under way. Everything that reconciles runs in one."""
        m = opened(self.session, self.store_id)
        if m is None:
            raise InvariantViolation('a derived relation is evaluated for a write outside a '
                                     'write call')
        return m

    def _node(self, predicate: str, e_type: str, name: str) -> Node | None:
        return self.idx.cached_concrete_node(predicate, e_type, name)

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
    # Declared reads
    # ------------------------------------------------------------------ #

    def _was_declared(self, m: Overlay, key: Key, scope: Scope | Collection[SubjectKey]) -> bool:
        if self._declared_at != (m, m.epoch):
            self._declared, self._declared_at = {}, (m, m.epoch)
            return False
        if key not in self._declared:
            return False
        have = self._declared[key]
        if have is None and scope is not None:
            # What was read for everyone holds everyone's rows, but nobody looked up the nodes
            # of subjects who had none of them.
            m.find((*s, '') for s in scope)
            return True
        return have is None or scope is not None and have.issuperset(scope)

    def _declare(self, group: Mapping[Key, Collection[SubjectKey] | None]) -> None:
        """Read together everything that evaluating the keys of ``group`` reads, each for its
        scope, and most of what writing the answers does.

        A READ THAT IS MISSING HERE is no wrong answer: the evaluation runs inside
        ``Overlay.closed`` and raises ``UndeclaredRead``. What the WRITE reads may be missing;
        it is then read when it is needed."""
        m = self._overlay()
        group = {k: names for k, names in group.items() if not self._was_declared(m, k, names)}
        if not group:
            return
        epoch = m.epoch
        # -- where the operands are: raw stored parents and grants --
        self._read_structure(m, group)
        # -- the nodes, the residues, the closure pairs --
        reads = [_Reads(self, key, names) for key, names in group.items()]
        m.find(k for r in reads for k in r.node_keys())
        m.read_records(i for r in reads for i in r.records.values())
        everyone, some = [r for r in reads if r.named is None], [r for r in reads if r.named]
        m.read_into({o for r in everyone for o in r.objects.values()})
        subjects = {i for r in some for i in cast(set, r.named)}
        objects = {o for r in some for o in r.objects.values()}
        if len(subjects) * len(objects) <= m.bound:
            m.read_block(subjects, objects)
        else:
            for r in some:
                m.read_block(cast(set, r.named), r.objects.values())
        m.load_nodes(sorted({i for r in everyone for i in r.people()}))
        # -- for the writes: what the objects lead to, and the pairs there --
        public = {r.records[r.key] for r in reads if r.key in r.records}
        m.alike = public | subjects         # replaces the last group's (TK-403)
        if m.read_out(public, m.bound) and subjects:
            targets = public | {p.o for i in public for p in m.out(i)}
            if len(subjects) * len(targets) <= m.bound:
                m.read_block(subjects, targets)
                m.read_into(subjects, m.bound)
        if m.epoch == epoch:
            self._declared.update({k: None if names is None else set(names)
                                   for k, names in group.items()})

    def _read_structure(self, m: Overlay, keys: Iterable[Key]) -> None:
        """Read the stored grants and parents that say where the operands of ``keys`` are."""
        found: dict[tuple[str, str, str, str], None] = {}
        for t, rel, name in keys:
            for spec, node in zip((plan := self.compiled.plans[t, rel]).leaves, plan.leaf_nodes,
                                  strict=True):
                if spec.kind == 'derived-userset':
                    found[node.predicate, t, name, ''] = None
                elif spec.kind == 'derived-ttu':
                    found[node.tupleset_rel, t, name, ''] = None
        if found:
            ids = [persisted_id(n) for n in m.find(found).values()]
            m.read_direct(ids)
            m.load_nodes(p.s for i in ids for p in m.direct(i))

    def _evaluate_stratum(self, scopes: Mapping[Key, Scope]) -> set[Key]:
        """Bring keys that do not read one another up to date, as blocks (``blocks.py``): the
        keys of one stratum of a cascade round, or of one level of a recursive component.
        Returns the keys whose stored answer changed. A named method: the test twin replaces
        it with one ``reconcile_subjects`` / ``reconcile`` a key."""
        return blocks.evaluate(self, self._overlay(), scopes)

    def _decide_piece(self, piece: blocks._Piece) -> list[blocks._Change]:
        """Every change of one piece of blocks, decided and not yet written. A named method:
        tests count whom it evaluates."""
        return piece.decide()

    # ------------------------------------------------------------------ #
    # Enumerations (all data-bounded: stored edges / nodes / residues only)
    # ------------------------------------------------------------------ #

    def _nodes_by_ids(self, ids) -> dict[int, Node]:
        """The live nodes with these ids, read together in place of one ``session.get`` each."""
        return self.idx._load_nodes(ids)

    def _direct_incoming(self, obj_node_id: int) -> list[int]:
        """The subject ids of the direct edges that end on a node."""
        m = opened(self.session, self.store_id)
        if m is not None:
            return [p.s for p in m.direct(obj_node_id)]
        return pairreads.direct_subjects_of(self.session, self.store_id, obj_node_id)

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
            subjects = self._direct_incoming(persisted_id(leaf_node))
            nodes = self._nodes_by_ids(subjects)
            out = []
            for i in subjects:
                n = nodes.get(i)
                if n is not None and n.wildcard == '' and (n.type, n.predicate) == (t, p):
                    out.append(n.name)
        if cache is not None:
            cache[key] = tuple(out)     # immutable snapshot
        return out

    def _operands_of(self, key: Key) -> dict[tuple, _Operands]:
        """What each leaf of ``key``'s plan reads: which relation, on which objects. Raw stored
        tuples and the compiled plan only, never an answer. ONE home, for the evaluation
        (``_SetContext``) and for the order of a recursive solve (``_scc_inputs``): a key the
        evaluation reads and the order does not know would be a stale ALLOW."""
        plan = self.compiled.plans[(key[0], key[1])]
        leaves: dict[tuple, _Operands] = {}
        for spec, node in zip(plan.leaves, plan.leaf_nodes, strict=True):
            if spec.kind == 'closure':
                leaves[spec.kind, node.predicate] = _Operands([(key[0], node.predicate, key[2])])
            elif spec.kind == 'derived-computed':
                leaves[spec.kind, node.relation] = _Operands([(key[0], node.relation, key[2])])
            elif spec.kind == 'derived-userset':
                t, p = node.subject_type, node.subject_predicate
                leaves[spec.kind, node.predicate, t, p] = _Operands(
                    (t, p, x) for x in dict.fromkeys(self.stored_userset_subjects(
                        key[0], key[2], node.predicate, t, p)))
            elif spec.kind == 'derived-ttu':
                concretes, star_types = self._stored_tupleset_subjects(
                    key[0], key[2], node.tupleset_rel, node.parent_types)
                leaves[spec.kind, node.target_rel, node.tupleset_rel,
                       node.parent_types] = _Operands(
                    ((t, node.target_rel, x) for t, x in
                     self._expand_tupleset_parents(concretes, star_types)), star_types)
            else:
                raise TypeError(f'unknown leaf kind {spec.kind!r}')
        return leaves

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
        m = opened(self.session, self.store_id)
        if m is not None:
            return m.names_of_type(t)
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
            subjects = self._direct_incoming(persisted_id(ts_node))
            nodes = self._nodes_by_ids(subjects)
            for i in subjects:
                n = nodes.get(i)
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
        # _from_chain_keys and _SetContext correct without edits. tupleset_star_types is consumed by the _EvalContext TTU methods.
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

    def _keys_referencing(self, *node_ids: int) -> list[Key]:
        """Reconcile keys of every residue whose ``neg``/``upos`` records one of these subject
        node ids -- an UNCONDITIONAL scan, on every schema.

        A recorded id is in general NOT justified by a direct edge on the recording
        object (TTU from-chain usersets and lifted userset memberships are edge-free by
        construction, lookup-gate X4/X4a/X4b; and closure leaves resolve candidates
        through the transitive closure, so they record transitively-reached subjects
        too). The recorder must therefore be findable from the id alone -- both for GC
        anchoring and for pruning when the node dies. Never gate this on the schema's
        leaf kinds; see the N3-WITHDRAWN note at the top of this module for why no
        such gate is sound.

        Served by the reverse index over residues (``residuesets.py``, keyed by the subject's
        id), not by decoding every residue in the store.
        The liveness filter is retained deliberately: a reference whose recording
        object node row is gone yields no key, exactly as the scan it replaced did,
        so ``_residue_references`` keeps its meaning."""
        with self.idx._write_call() as m:
            return m.recorders(node_ids)

    def _residue_references(self, node_id: int) -> bool:
        """``bool(_keys_referencing(node_id))``, as one existence probe."""
        with self.idx._write_call() as m:
            return m.recorded(node_id, live=True)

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

    def _write_derived_people(self, people: list[Node], key: Key, add: bool) -> None:
        """``_write_derived`` for several live subjects of one object, written together where
        the edges allow it."""
        object_type, rel, obj_name = key
        if not people:
            return
        if add:                                         # pinned, as in ``_write_derived``
            self.idx.node(rel, object_type, obj_name, create_if_missing=True, implicit=False)
        self.widx.processor_writes = True
        try:
            together = self.widx._write_people(people, rel, object_type, obj_name, add)
        finally:
            self.widx.processor_writes = False
        if not together:
            for n in people:
                self._write_derived((n.predicate, n.type, n.name), object_type, rel, obj_name,
                                    add=add)

    # ------------------------------------------------------------------ #
    # Reconciliation (§5.3 / §5.4) -- idempotent by construction
    # ------------------------------------------------------------------ #

    @contextmanager
    def _stored_cache_scope(self):
        """Install the stored-tuple enumeration memo for the duration of one
        (outermost) cascade or reconcile (perf R6-10).

        Reentrant: only the outermost entry installs it and tears it down. It MUST be -- ``run_cascade``
        wraps ``reconcile`` / ``reconcile_subjects``, so a non-reentrant scope would tear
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
        where the write call is opened and it SPANS the raw-write apply loop --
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
            self._declared_at = None            # stored tuples may have changed since
            self._stored_cache_stats['scopes'] += 1
        try:
            yield
        finally:
            if outer:
                stats = self._stored_cache_stats
                stats['keys_max'] = max(stats['keys_max'], len(self._stored_cache))
                self._stored_cache = None

    @own_autoflush(lambda self: self.session)
    @_refused_if_cut
    def reconcile_subject(self, object_type: str, rel: str, obj_name: str,
                          s: SubjectKey) -> bool:
        """Bring one subject's membership in the derived relation ``(object_type, rel)``
        on ``obj_name`` up to date. Returns True iff anything changed."""
        with self.idx._write_call(), self._stored_cache_scope():
            return self._reconcile_subject(object_type, rel, obj_name, s)

    def _reconcile_subject(self, object_type: str, rel: str, obj_name: str,
                           s: SubjectKey) -> bool:
        """The one-subject pass, which the comments of the Lean model cite: a set of one."""
        return self._reconcile_subjects(object_type, rel, obj_name, {s})

    @own_autoflush(lambda self: self.session)
    @_refused_if_cut
    def reconcile_subjects(self, object_type: str, rel: str, obj_name: str,
                           subjects: Iterable[SubjectKey]) -> bool:
        """``reconcile_subject`` for a set of subjects of one object, with a number of reads
        that does not grow with each of them. Returns True iff anything changed."""
        with self.idx._write_call(), self._stored_cache_scope():
            return self._reconcile_subjects(object_type, rel, obj_name, set(subjects))

    def _reconcile_subjects(self, object_type: str, rel: str, obj_name: str,
                            subjects: set[SubjectKey]) -> bool:
        """Cheap path: the membership representation of ``subjects`` only.

        Canonical representation (deterministic across op orders, and the space rule
        'star-only members: zero edges'):
          * star-covered subjects hold NO edge -- they are answered by the residue:
            in ``neg`` iff expr-false;
          * uncovered BARE-ENTITY subjects hold an edge iff expr-true;
          * USERSET subjects never hold edges (a userset edge leaks through the
            closure to every member, defeating pointwise exclusion -- blind-audit
            P4): uncovered ones are in ``upos`` iff expr-true.
        Returns True iff anything changed."""
        ctx = _SetContext(self, (object_type, rel, obj_name), subjects)
        gone = [s for s, n in ctx.subjects.items() if n is None]
        if gone and (ctx.own[1] or ctx.own[2]) and self._residue_records_dead_id(
                object_type, rel, obj_name):
            # THE DEAD-NODE BARRIER. A subject's node can be collected by an EARLIER key of
            # the same round, after the keys were mapped, while this residue still records
            # its id. Nothing here can tell WHICH dead id was this subject's, so the whole
            # object is recomputed, which keeps live subjects only.
            #
            # For a bare person this happens. For a USERSET (a closure leaf stores those
            # too, [T#P]) it was the proximate leak of the ZT-P0-1 escalation (zero-trust
            # review ZT-P0-2); there ``_gc_subject_node``'s guard is the first barrier and
            # this is the second. Without a dead id in the residue there is nothing to
            # repair: a subject without a node is evaluated by name like any other.
            #
            # ⚠ PREMISE: node ids are never reused (``models.py::Node`` sets
            # ``sqlite_autoincrement``; a PostgreSQL identity column does not go back;
            # pinned by tests/test_tk154_stale_lookup_ids.py). If a later node could get
            # the dead id, the id would look live here and a stranger would inherit the
            # exclusion or the membership. The node table is made by ``create_all`` with
            # AUTOINCREMENT under a name no older release used (TK-372). Docs: docs/tk349-changed-subjects-plan-2026-12-24.md section 5.
            return self._reconcile(object_type, rel, obj_name)
        return self._record_answers((object_type, rel, obj_name), ctx, None)

    def _residue_records_dead_id(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Whether this object's residue records a subject id whose node is gone. One
        indexed probe, whatever the size of the residue."""
        obj_node = self._node(rel, object_type, obj_name)
        if obj_node is None:
            return False
        with self.idx._write_call() as m:
            return m.records_dead_id(persisted_id(obj_node))

    @own_autoflush(lambda self: self.session)
    @_refused_if_cut
    def reconcile(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Recompute the derived relation ``(object_type, rel)`` on ``obj_name`` in
        full. Returns True iff anything changed (False at a fixpoint)."""
        with self.idx._write_call(), self._stored_cache_scope():
            return self._reconcile(object_type, rel, obj_name)

    def _reconcile(self, object_type: str, rel: str, obj_name: str) -> bool:
        """Full-object reconcile (§5.3): star fold, then the answer of everyone who can need a
        record. Returns True iff anything changed (I9: fixpoint ⇒ False)."""
        key = (object_type, rel, obj_name)
        plan = self.compiled.plans[(object_type, rel)]
        # (0) whom to evaluate: ``_SetContext`` lists them.
        ctx = _SetContext(self, key, None)
        # (1) stars: the pinned star×boolean fold, compiled into stars_fn.
        with self._overlay().closed():
            stars = plan.stars_fn(ctx)
        return self._record_answers(key, ctx, stars)

    def _record_answers(self, key: Key, ctx: _SetContext, new_stars: frozenset | None) -> bool:
        """Evaluate every subject of ``ctx`` and bring its record on ``key`` up to date, in
        the canonical representation of ``_reconcile_subjects``. ``new_stars`` None: the stars
        stand, and so does the record of everybody outside ``ctx``. Otherwise ``neg`` and
        ``upos`` are recomputed wholesale, which also drops ids whose node is gone."""
        object_type, rel, obj_name = key
        check = self.compiled.plans[(object_type, rel)].check_fn
        old_stars, old_neg, old_upos = ctx.own
        # (2) every answer BEFORE the first write: ``ctx`` is a snapshot
        with self._overlay().closed():
            answers = {s: bool(check(ctx, s)) for s in ctx.subjects}

        if new_stars is None:
            stars, seen = old_stars, set(ctx._ids.values())
            neg, upos = set(old_neg - seen), set(old_upos - seen)
        else:
            stars, neg, upos = new_stars, set(), set()
        edges: list[tuple[SubjectKey, bool]] = []
        for s, should in answers.items():
            sp, st, sn = s
            n, covered = ctx.subjects[s], _shape(sp, st) in stars
            if sp == '...':
                want = should and not covered
                if want != (n is not None and n.id in ctx.edge_holders):
                    edges.append((s, want))
            if should == covered or (sp == '...' and not covered):
                continue
            if n is None:
                if sp == '...':
                    continue                      # no node: exactly the star's answer
                # (2a) a from-chain userset that must be recorded and has no node. A
                # recorded from-chain subject must be NON-implicit: it survives on
                # its upos/neg residue reference alone and is collected only by
                # _gc_subject_node (step 5). Interned implicit, core's implicit-GC
                # would drop it the moment its own refcount hit 0 -- dangling the
                # residue reference and drifting the canonical form (a self-referential
                # TTU parent, where this node doubles as the target relation's own
                # node, exposed this: add-then-remove left it explicit while a fresh
                # build interned it implicit). See docs/spec-deviations.md 2026-07-13.
                n = self.idx.node(sp, st, sn, create_if_missing=True, implicit=False)
                # I3: a fresh concrete of a bridged shape must get its bridges
                self.widx._ensure_bridges(n)
            # (2b) neg = star-covered ∧ expr-false; (2c) upos = uncovered userset ∧ expr-true
            (neg if covered else upos).add(persisted_id(n))
            # (2d) promote-on-record (state-functional canonical form): every USERSET-
            #      shaped node recorded in neg/upos must be EXPLICIT, uniformly -- whether
            #      it was just interned or pre-existed as a raw-write endpoint (default
            #      implicit, core.py). A recorded subject survives on its residue reference
            #      alone; interned implicit, core's implicit-GC would drop it at rc-0,
            #      dangling the reference and drifting the canonical form vs a fresh build.
            #      Bare-entity ('...') ids are DELIBERATELY excluded: their canonical
            #      convergence rests on the implicit-GC + full-reconcile-prune dance
            #      (_map_deltas_to_keys, P4 #1), and promoting them would strand rc-0 bare
            #      nodes in neg where a fresh build has no node at all. Un-recording demotes
            #      back (_gc_subject_node / _gc_public_node). See docs/spec-deviations.md
            #      2026-07-13 + 2026-07-17.
            if sp != '...' and n.implicit:
                self.idx.node(sp, st, sn, create_if_missing=False, implicit=False)

        # (3) upsert/delete the residue iff changed.
        residue_changed = (stars, neg, upos) != (old_stars, old_neg, old_upos)
        if residue_changed:
            self._store_residue(object_type, rel, obj_name, stars, neg, upos)

        # (4) the edge differences, over BARE-ENTITY subjects (userset subjects must never
        #     hold edges -- P4).
        for s, add in edges:
            if ctx.subjects[s] is None:                         # it has no node yet
                self._write_derived(s, object_type, rel, obj_name, add=add)
        for add in (True, False):
            self._write_derived_people([n for s, want in edges if want == add
                                        and (n := ctx.subjects[s]) is not None], key, add)

        # (5) subject-node GC: ids dropped from neg/upos may have been interned
        #     solely to anchor a cross-object recording (from-chain usersets, X4a);
        #     once nothing references them they must go, or add-then-remove stops
        #     being a row-multiset round trip.
        if residue_changed:
            usersets = {i for s, i in ctx._ids.items() if s[0] != '...'}
            for nid in sorted((old_neg | old_upos) - (neg | upos)):
                if new_stars is not None or nid in usersets:
                    self._gc_subject_node(nid)

        if residue_changed or edges:
            self._gc_public_node(object_type, rel, obj_name)
        return residue_changed or bool(edges)

    def _gc_subject_node(self, node_id: int) -> None:
        """Delete a recorded-subject node that anchors nothing anymore: edge-free,
        residue-less, and referenced by no residue's neg/upos. Mirrors
        ``_gc_public_node``'s policy for processor-created state (lookup-gate X4a:
        from-chain userset nodes are interned by ``reconcile`` and must be collected
        when their recording is dropped)."""
        with self.idx._write_call() as m:
            self._gc_subject_node_locked(m, node_id)

    def _gc_subject_node_locked(self, m: Overlay, node_id: int) -> None:
        n = m.node(node_id)
        if n is None or n.wildcard != '':
            return
        if not m.record(node_id).empty or self._residue_references(node_id):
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
        n = m.node(node_id)
        if n is not None and n.reference_count == 0:
            m.kill(n)
        # I14: whichever branch ran may have removed -- or demoted into bridge-only
        # crossing-middle state -- the entity's last real node; re-normalize its
        # crossing middles (collect them when no witness remains).
        self.widx._sync_entity_middles(*entity)

    def _has_incoming_direct_edge(self, n: Node) -> bool:
        """Whether any DIRECT edge terminates on this node. On a
        derived-public family this means an active member -- I5 makes incoming direct
        edges there exclusively processor-written derived grants."""
        with self.idx._write_call() as m:
            return m.held_directly(n)

    def _any_residue_reference(self, node_id: int) -> bool:
        """Whether ANY residue's neg/upos references this node id -- an indexed
        existence probe against the reverse index (it was a complete residue scan until
        the reverse index landed).

        Kept as a separate name from ``_residue_references`` because the two callers
        ask different QUESTIONS: ``_residue_references`` gates *deletion*, this one
        gates *demotion* (a recorded userset subject must stay EXPLICIT even when its
        own edge, not the residue, is what keeps it alive). They also differ in
        extension, and always have: this one ignores whether the RECORDING object's
        node row is still live, which is the conservative direction for a demotion
        guard. (The N3 leaf-kind elision that used to be the difference was withdrawn
        2026-07-26 as unsound -- see the module-head note.)"""
        with self.idx._write_call() as m:
            return m.recorded(node_id, live=False)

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
        with self.idx._write_call() as m:
            i = persisted_id(n)
            if not m.record(i).empty or self._any_residue_reference(i):
                return
            if (n.type, n.predicate) in self.compiled.plans and self._has_incoming_direct_edge(n):
                return
            m.set_node(n, implicit=True)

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
        with self.idx._write_call() as m:
            node = self._node(rel, object_type, obj_name)
            if node is not None:
                self._gc_public_node_locked(m, node)

    def _gc_public_node_locked(self, m: Overlay, node: Node) -> None:
        # Deletable iff NOTHING remains: no edges (reference_count counts direct-edge
        # degree, and zero-degree nodes hold no closure rows), no own residue row, and
        # no residue references it as a subject (from-chain userset, X4a: deleting it
        # would dangle that id -- the recording reconcile collects it once the reference
        # is dropped).
        if (node.reference_count == 0
                and m.record(persisted_id(node)).empty
                and not self._residue_references(persisted_id(node))):
            entity = (node.type, node.name)
            m.kill(node)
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
        with self.idx._write_call() as m:
            # The processor may intern the public object node on the write path (spec §4);
            # non-implicit so residue-only objects (star coverage, zero edges) survive GC.
            node_id = persisted_id(self.idx.node(rel, object_type, obj_name,
                                                 create_if_missing=True, implicit=False))
            old = m.record(node_id)
            if old.empty and not (stars or neg or upos):
                return
            self._bump((object_type, rel, obj_name), old, stars, neg, upos)
            # The reverse index goes out with the rows, ``Overlay.send``.
            m.set_record(node_id, rel, stars, neg, upos)

    def _bump(self, key: Key, old: Record, stars: frozenset, neg: set[int],
              upos: set[int]) -> None:
        """Record, for the next round, whose answer this residue write changes on ``key``.

        Called BEFORE the record is replaced: ``old`` is what it was. Ids become names here and now, because a later key of the
        same round may collect a node.

        Everyone when the stars changed (that moves people no set lists, including people
        without a node), or when a changed id has no node left, hence no name."""
        if not self.compiled.dependents.get((key[0], key[1])):
            return                                      # nobody reads this relation
        changed = (neg ^ old.neg) | (upos ^ old.upos)
        names: Scope = None
        m = self._overlay()
        if stars == old.stars and not m.gone(changed):
            names = {m.names[i][:3] for i in changed}           # type: ignore[index]
        self._schedule(self._bumped, key, names)
        if m is not self._covered:
            self._schedule(_keep_bumps(self.session, self.store_id), key, names)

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
        #
        m = self._overlay()
        dead = m.gone({r.subject_node_id for r in rows})
        named_ok: dict[SubjectKey, bool] = {}
        m.find((*s, '') for s in {(r.subject_predicate, r.subject_type, r.subject_name)
                                  for r in rows} if s[0] != '...' and s[2] != '*')

        def nameable(s: SubjectKey) -> bool:
            if s not in named_ok:
                named_ok[s] = self._nameable(s)
            return named_ok[s]

        # (A) subject-GC residue scan, deduped by subject_node_id: the subject node
        # was GC'd in this transaction, so its recordings (from-chain / lifted userset
        # memberships, X4; transitively-reached closure-leaf concretes) are not
        # edge-justified anywhere and no other delta reaches them -- reconcile every
        # residue still holding the id, which prunes it wholesale.
        for ref_key in self._keys_referencing(*dead):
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
        self._reach_dependents(m, changed)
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

    def _keys_heard(self, m: Overlay) -> dict[Key, Scope]:
        """``_map_deltas_to_keys`` of what ``Overlay.hear`` gives, a chunk at a time, merged:
        everyone wins, names are unioned, equal unions are one object (TK-383)."""
        keys: dict[Key, Any] = {}
        shared: dict[frozenset, frozenset] = {}
        for rows in m.hear():
            for key, scope in self._map_deltas_to_keys(rows).items():
                have = keys.get(key, frozenset())
                if scope is None:
                    keys[key] = None
                elif have is not None and not have.issuperset(scope):
                    both = have.union(scope)
                    keys[key] = shared.setdefault(both, both)
        return keys

    def _nameable(self, s: SubjectKey) -> bool:
        """Whether a change for ``s`` can be handed on under its name. Not for a STAR
        (tested by name: both of its bridge nodes emit rows), which moves people no row
        lists; nor for a USERSET whose node is gone. A bare person without a node is fine:
        evaluation is by name, and the recordings of the dead id are found by arm (A) of
        ``_map_deltas_to_keys`` or by the barrier in ``_reconcile_subjects``."""
        if s[2] == '*':
            return False
        return s[0] == '...' or self._node(*s) is not None

    def _schedule(self, keys: dict[Key, Scope], key: Key, scope: Scope) -> None:
        """Merge ``scope`` into ``keys[key]``: everyone wins, names are unioned, an empty
        scope schedules nothing. Every scope that crosses from one key to another comes
        through here, so patching this ONE method to store None gives the whole-object
        cascade the tests compare with."""
        if scope is None:
            keys[key] = None
            return
        if not scope:
            return
        have = keys.get(key, set())
        if have is None or scope <= have:
            return
        keys[key] = have | scope           # a new set: one scope is shared by many keys

    def _objects_reached(self, src: Node | None, object_type: str, predicate: str
                         ) -> list[str]:
        """Names of the ``(object_type, predicate)`` nodes reachable from ``src``."""
        if src is None:
            return []
        return self._overlay().names_reached(persisted_id(src), object_type, predicate)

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

    def _reach_dependents(self, m: Overlay, changed: Iterable[Key]) -> None:
        """Read together which objects the changed ones lead to, for ``_fan_out`` and the
        target arm of ``_map_deltas_to_keys``. One that is missing here is read there."""
        sources: dict[tuple[str, str], set[tuple[str, str, str, str]]] = {}
        for t, rel, name in changed:
            for edge in self.compiled.dependents.get((t, rel), []):
                if edge.via != 'computed':
                    at = '...' if edge.via == 'ttu' else rel
                    sources.setdefault((edge.dependent[0], cast(str, edge.tupleset_rel
                                        if edge.via == 'ttu' else edge.leaf)), set()).add(
                                            (at, t, name, ''))
            for edge in self.compiled.target_feeders.get((t, rel), []):
                sources.setdefault((edge.dependent[0], cast(str, edge.tupleset_rel)), set()
                                   ).update({('...', t, name, ''), ('...', t, '*', 'any')})
        nodes = m.find(k for keys in sources.values() for k in keys)
        for (dep_t, predicate), keys in sources.items():
            m.reach((persisted_id(nodes[k]) for k in keys if k in nodes), dep_t, predicate)

    @own_autoflush(lambda self: self.session)
    @_refused_if_cut
    def run_cascade(self, txn_start_watermark: int | None = None) -> None:
        """The in-transaction cascade: per stratum round, map what changed (plus pending
        residue bumps) to keys, reconcile each, advance.

        Call it in the SAME transaction as the graph writes on a boolean schema, before
        committing. It hears every change this transaction has written through this
        ``Session`` that no earlier cascade heard, from memory and not from the outbox;
        ``txn_start_watermark`` is accepted and ignored. Changes another transaction
        committed without a cascade are not heard: ``backfill`` repairs those. A
        transaction that wrote without running it refuses to commit with
        ``CascadeNotRun``. ``zanzibar.store.Store`` does all of this for you."""
        # Implementation notes (moved out of the docstring, TK169):
        # A wrapper around ``_run_cascade``; both scopes are reentrant and both
        # close before the caller commits, so the paranoia checker reads true state.
        #
        # (1) The write call (``ReachabilityIndex._write_call``): what the cascade reads and
        # changes stays in memory until its end. Under ``advance_index`` the outer call, which
        # has the rows of the raw write too.
        #
        # (2) The stored-tuple enumeration memo, installed cascade-wide
        # because the raw stored tuples it reads cannot change inside a cascade -- the
        # full premise, and the two places it must NOT be installed or widened, are in
        # ``_stored_cache_scope``'s own docstring. Unlike (1) this one is NOT installed
        # by ``advance_index``, deliberately: that scope spans the raw-write apply loop.
        #
        # (3) The opt-in ``'fixpoint'`` paranoia tier runs AFTER both scopes close, not inside
        # them. That is the stronger question -- a memoized stored-tuple
        # enumeration cannot mask a divergence the check exists to see -- it is what
        # an earlier staleness measurement actually observed (its instrument
        # wrapped this public method), and one call site here covers all three of
        # ``_run_cascade``'s normal exits, where a check placed inside would have to be
        # repeated at each and silently skipped by the next one added. WARNING: Bound: under
        # ``advance_index`` an OUTER write call spans the apply loop, so there the
        # tier still runs inside *that* one; the tier closes its own scopes, not a
        # caller's.
        # Provenance (moved out of the docstring, TK123 item 14): the fixpoint tier is TK82;
        # the measurement is docs/tk74-staleness-net-2026-09-18.md sec 10.3.
        # Provenance (moved out of the docstring, TK123 item 14): perf N15; perf R6-10.
        # Provenance (moved out of the docstring, TK123 item 14): §5.1.
        self._tier = None
        self._tier_union = set() if paranoia_at_least(
            paranoia_level(self.session, self.store_id), PARANOIA_FIXPOINT) else None
        with self.idx._write_call() as m, self._stored_cache_scope():
            if m.partial:               # a change under the open call was cut off or undone
                raise InterruptedWrite('a graph index write call that a cascade was run in')
            for key, scope in _kept_bumps(self.session, self.store_id).items():
                self._schedule(self._bumped, key, scope)
            try:
                self._covered = m
                self._run_cascade(m)
            finally:
                self._covered = None
        self._check_cascade_fixpoint()
        # TK3: the debt is paid only on a NORMAL return -- a cascade (or fixpoint tier)
        # that raised leaves the store's cascade-owed mark armed, so the commit refuses.
        _clear_cascade_owed(self.session, self.store_id)

    def _fan_out_bumped(self, keys: dict[Key, Scope]) -> None:
        """Merge the dependents of the pending residue bumps into ``keys``, and clear them."""
        bumped, self._bumped = self._bumped, {}
        self._reach_dependents(self._overlay(), {(t, r, n): None for t, r, n in bumped})
        for (b_type, b_rel, b_name), scope in bumped.items():
            self._fan_out((b_type, b_rel), b_name, keys, scope)

    def _run_cascade(self, m: Overlay) -> None:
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
                keys = self._keys_heard(m)
                self._fan_out_bumped(keys)
                self._tier_schedule(keys)

                self._park_scc_keys(keys, parked, settled)

                if not keys:
                    break

                # settle lower strata first inside the round (idempotent either way;
                # ordering just avoids provably-stale recomputes)
                def stratum_of(key: Key) -> int:
                    return self.compiled.plans[(key[0], key[1])].stratum

                for _, group in groupby(sorted(keys, key=lambda k: (stratum_of(k), k)),
                                        key=stratum_of):
                    # keys of one stratum do not read each other's answers
                    self._evaluate_stratum({key: keys[key] for key in group})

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
            # the next wave hears the solve's flips, so dependents OUTSIDE the SCC do too

        # quiescence (§5.1): stratification guarantees the cascade drains the work it
        # SCHEDULES. It does not schedule reconcile-time node GC, and that is the gap
        # this pass closes (TK73, 2026-09-17).
        #
        # A reconcile's step (5) may collect a recorded-subject node
        # (``_gc_subject_node``). That demotes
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
        leftover = self._keys_heard(m)
        self._fan_out_bumped(leftover)
        self._settle = None
        self._tier_schedule(leftover)
        if not leftover:
            return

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

        tail = self._keys_heard(m)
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
    # Recursive SCCs (TK-312, DEC-25): least fixpoint, inputs first; a data cycle from empty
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
        with self.idx._write_call(), self._stored_cache_scope():
            obj_node = self._node(rel, object_type, obj_name)
            if obj_node is None:
                return False
            old_stars, old_neg, old_upos = self._residue_state(object_type, rel, obj_name)
            subjects = self._nodes_by_ids(self._direct_incoming(persisted_id(obj_node)))
            self._write_derived_people(
                sorted(subjects.values(), key=lambda n: (n.predicate, n.type, n.name)), key,
                add=False)
            changed = bool(subjects)
            if old_stars or old_neg or old_upos:
                self._store_residue(object_type, rel, obj_name, frozenset(), set(), set())
                changed = True
                for nid in old_neg | old_upos:
                    self._gc_subject_node(nid)
            if changed:
                self._gc_public_node(object_type, rel, obj_name)
            return changed

    def _scc_inputs(self, key: Key, sid: int) -> list[Key]:
        """The keys of the SAME recursive SCC ``sid`` that ``key`` READS: the other direction of
        ``_scc_dependents``, and by construction what its evaluation reads."""
        return sorted({k for ops in self._operands_of(key).values() for k in ops.keys
                       if (plan := self.compiled.plans.get((k[0], k[1]))) is not None
                       and plan.scc == sid})

    def _scc_parts(self, graph: dict[Key, list[Key]]) -> list[tuple[list[Key], bool]]:
        """``graph`` (key -> the keys it reads) cut into its strongly connected parts, what is
        read before its readers, each with whether it is a DATA CYCLE."""
        return [(part, len(part) > 1 or part[0] in graph[part[0]])
                for part in _tarjan_sccs(sorted(graph), graph)]

    def _scc_levels(self, graph: dict[Key, list[Key]]
                    ) -> list[list[tuple[list[Key], bool]]]:
        """The parts of ``_scc_parts`` by depth, lowest first: a part is one deeper than the
        deepest part it reads."""
        depth: dict[Key, int] = {}
        levels: dict[int, list[tuple[list[Key], bool]]] = {}
        for part, cyclic in self._scc_parts(graph):
            at = 1 + max((depth[i] for k in part for i in graph[k] if i in depth), default=-1)
            depth.update(dict.fromkeys(part, at))
            levels.setdefault(at, []).append((part, cyclic))
        return [levels[at] for at in sorted(levels)]

    def _scc_requeue(self, adj: dict, key: Key) -> list[Key]:
        """The keys of a data cycle to derive again after ``key`` changed. A named
        seam so the one-pass sabotage (``tests/test_tk312_scc_solve.py``) patches ONE
        symbol; do not inline it."""
        return adj[key]

    def _scc_told(self, readers: list[Key]) -> list[Key]:
        """The keys to evaluate because a key they read changed. A named seam, as
        ``_scc_requeue``: a reader missing here is a stale ALLOW."""
        return readers

    def _scc_wake(self, m: Overlay, sid: int, changed: list[Key], waiting: set[Key]) -> None:
        """Add to ``waiting`` what reads each key of ``changed`` inside SCC ``sid``. The
        dependents are read a chunk of keys at a time, not key by key (TK-401); the answers
        are those of ``_scc_dependents`` alone, which reads what is missing."""
        size = core.IDS_PER_STATEMENT
        for at in range(0, len(changed), size):
            m.breathe()
            part = changed[at:at + size]
            self._reach_dependents(m, part)
            for k in part:
                waiting.update(self._scc_told(self._scc_dependents(k, sid)))

    @_refused_if_cut
    def _solve_scc(self, sid: int, scheduled, *, judge: bool = False) -> None:
        """Bring recursive SCC ``sid`` to its LEAST fixpoint, given that every key whose stored
        tuples or inputs OUTSIDE the SCC changed is in ``scheduled`` (DEC-25).

        A key waits when it is scheduled or a key it reads changed. From the waiting keys the
        solve reads UP (what they read, transitively), then takes the strongly connected parts
        of what it found, in DEPTH LEVELS (``_scc_levels``): a part reads only parts of lower
        levels, so those of one level do not read one another. Level by level:

        * a part without a waiting key is left alone;
        * the waiting keys that do not read themselves are evaluated together, as blocks, each
          for everyone and IN PLACE (``_evaluate_stratum``; TK-383);
        * a DATA CYCLE (``a`` parent ``b``, ``b`` parent ``a``) is cleared whole and derived
          again from empty, key by key, because a pair on a cycle can hold itself up ("a views
          because b views because a").

        Only below a key that changed do its readers wait, so a moved page whose audience stays
        the same costs its ancestors, not its subtree.

        WHY THAT IS THE LEAST FIXPOINT, by induction over the parts, level by level. An
        evaluated part reads only final keys, so its value is the only one possible. A part left alone has
        the stored tuples it had and inputs with the values they had; the old state was the least
        fixpoint, and a least fixpoint cut down to some of its keys is the least fixpoint of
        those keys with the others held still (also when the old cycle was larger and is now
        broken: the key that lost the tuple was scheduled). So the old state must be right, as
        for every scoped pass; ``audit_fixpoint`` and ``backfill`` schedule every key.

        WHY NO KEY COMES TWICE. ``known`` is closed upwards, so a key found later is read by no
        known key: it is never above one, and never on a cycle with one.

        ``judge`` takes one part at a time, inputs first, and ``reconcile`` for each key: no
        depth level and no block. ``_audit_scc`` needs it, to judge what the blocks wrote
        (TK-383)."""
        known: dict[Key, list[Key]] = {}
        waiting: set[Key] = set(scheduled)
        for k in sorted(waiting):
            plan = self.compiled.plans.get((k[0], k[1]))
            if plan is None or plan.scc != sid:
                raise InvariantViolation(f'_solve_scc({sid}): key {k} is not a member of SCC '
                                         f'{sorted(self.compiled.sccs[sid])}')
        read: set[Key] = set()
        with self.idx._write_call() as m, self._stored_cache_scope():
            while waiting:
                again = sorted(waiting & known.keys())
                if again:
                    raise InvariantViolation(
                        f'_solve_scc({sid}): {again} read a key that was solved after them: '
                        f'the readers of a key and the inputs of a key disagree')
                found: dict[Key, list[Key]] = {}
                queue = deque(sorted(waiting))
                while queue:
                    k = queue.popleft()
                    if k not in found:
                        if k not in read:                 # one level of parents at a time
                            level = [i for i in (k, *queue) if i not in read]
                            self._read_structure(self._overlay(), level)
                            read.update(level)
                        found[k] = self._scc_inputs(k, sid)
                        queue.extend(i for i in found[k] if i not in known)
                known.update(found)
                self._reach_dependents(m, sorted(found))
                for same_depth in ([[p] for p in self._scc_parts(found)] if judge
                                   else self._scc_levels(found)):
                    together: list[Key] = []
                    for part, cyclic in same_depth:
                        if waiting.isdisjoint(part):
                            continue
                        waiting.difference_update(part)
                        if not cyclic:
                            together += part
                            continue
                        m.breathe()
                        self._declare(dict.fromkeys(part))
                        # who reads a key follows from stored tuples alone, so it may be asked
                        # before or after the key is written
                        readers = {k: self._scc_dependents(k, sid) for k in part}
                        self._solve_cycle(sid, part, readers)      # cleared: tell every reader
                        inside = set(part)
                        waiting.update(r for told in readers.values()
                                       for r in self._scc_told(told) if r not in inside)
                    if not together:
                        continue
                    changed: set[Key] = set()
                    if not judge:
                        changed = self._evaluate_stratum(dict.fromkeys(together))
                    else:
                        for k in together:
                            m.breathe()
                            if self.reconcile(*k):
                                changed.add(k)
                    self._scc_wake(m, sid, sorted(changed), waiting)

    def _solve_cycle(self, sid: int, part: list[Key], readers: dict[Key, list[Key]]) -> None:
        """Clear the keys of one data cycle and derive them again from empty, by a worklist.
        What they read outside ``part`` is final, so truth only grows and the iteration reaches
        the least fixpoint. ``InvariantViolation`` instead of a loop without end."""
        # Sorted: a residue's ``version`` counts how often it changed on the way, and the bulk
        # build takes the same steps (``closure_stream.py::ClosureBuilder._solve_cycle``).
        part = sorted(part)
        for k in part:
            self._clear_derived_key(k)
        # A fact about one subject has a derivation that passes each key at most once, so it
        # stands after as many sweeps as there are keys, and one more finds nothing to do:
        # ``n * (n + 1)`` steps. The cap leaves room above that.
        cap = (len(part) + 1) ** 2
        steps, pending, work = 0, set(part), deque(part)
        while work:
            k = work.popleft()
            pending.discard(k)
            steps += 1
            if steps > cap:
                raise InvariantViolation(
                    f'_solve_scc({sid}) did not converge within {cap} reconciles '
                    f'(data cycle {part})')
            if self.reconcile(*k):
                for d in self._scc_requeue(readers, k):
                    if d in readers and d not in pending:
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
            holders = self._direct_incoming(persisted_id(obj_node))
            nodes = self._nodes_by_ids([*holders, *sorted(neg | upos)])

            def keyed(ids, nodes=nodes):  # called in this iteration only; bound for B023
                return frozenset((nodes[i].predicate, nodes[i].type, nodes[i].name)
                                 for i in ids if i in nodes)
            state = (keyed(holders), frozenset(stars), keyed(neg), keyed(upos))
            if any(state):
                snap[key] = state
        return snap

    def _audit_scc(self, sid: int) -> None:
        """I9 for a recursive SCC: compare its derived state with a from-scratch solve, key
        by key (``judge``), never through the blocks that wrote it (TK-383). Reconciling each
        key cannot see a self-supporting cycle (it is a reconcile fixpoint), so this
        comparison is the only detector. Repairs as it detects."""
        keys = self._scc_live_keys(sid)
        before = self._scc_snapshot(keys)
        self._solve_scc(sid, keys, judge=True)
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
            names.update(self._names_of_shape(object_type, pred))

        for spec in plan.leaves:
            if not spec.positive or spec.kind in ('closure', 'derived-userset'):
                continue
            if spec.kind == 'derived-computed':
                # same-object reference: any object live under the referenced relation
                names |= self._live_keys_of(object_type, spec.predicate, _seen)
            elif spec.kind == 'derived-ttu':
                # objects holding tupleset tuples: the (T, *, tupleset_rel) family
                node = self._find_leaf_node(spec)
                names.update(self._names_of_shape(object_type, node.tupleset_rel))
        return names

    def _names_of_shape(self, object_type: str, predicate: str) -> list[str]:
        """The names of the live concrete ``(object_type, predicate)`` nodes."""
        with self.idx._write_call() as m:
            return m.names_of_shape(object_type, predicate)

    @own_autoflush(lambda self: self.session)
    @_refused_if_cut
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
        with self.idx._write_call() as m:
            try:
                self._covered = m       # it reconciles every dependent itself
                self._backfill(m, chunk_size)
            finally:
                self._covered = None
        self._bumped = {}
        _clear_cascade_owed(self.session, self.store_id)   # TK3: on a normal return only

    def _backfill(self, m: Overlay, chunk_size: int) -> None:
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
                    m.send()
            for sid in sorted(sids):
                self._solve_scc(sid, self._scc_live_keys(sid))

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
        it key by key and raises when the two differ (the same repairing-mutator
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
