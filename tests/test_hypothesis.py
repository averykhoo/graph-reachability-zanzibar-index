"""
P8: the hypothesis campaign (boolean spec §9).

Property layer (stateless):
  * metamorphic schema pairs over identical tuple sequences -- A∖B ≡ A∖(A∧B),
    (A∪B)∖C ≡ (A∖C)∪(B∖C), the De Morgan pair -- asserted as full-grid equality
    between the paired stores on every backend (via two ParityEngines, which each
    already assert 4-way agreement internally);
  * add-then-remove restores the exact row multiset (ids ignored), residues included;
  * permutation invariance for commuting op sets;
  * replay: raw writes with no cascade, then ONE cascade over the outbox from zero,
    equals the live per-op-cascaded store;
  * parser round-trip on GENERATED schemas (parse ∘ unparse ∘ parse ≡ parse);
  * a cycle the parser refuses stays refused; positive recursion compiles (TK-312);
  * boundary: self-referential wildcard tuples (rejected shape and the accepted
    object-star self-containment) -- accept/reject parity + I12.

The add-then-remove and permutation properties run on the bitmap store too (TK-332 stage E5,
2026-12-24): the same rows after a removal, the same ANSWERS after another order (its ordinals
follow the order of first mention, so its rows may differ). The stateful machines have it through
ParityEngine, and rebuild it with the set engines.

Stateful layer: a RuleBasedStateMachine drawing weighted add/remove/check ops against
a ParityEngine over a GENERATED stratifiable schema; every accepted op already runs
unanimity + I12 + full-grid oracle parity + paranoia + the graph's I9 audit inside
the engine.

Profiles: 'ci' (fast, default) / 'deep' (HYPOTHESIS_PROFILE=deep for local/nightly) /
'sabotage' (HYPOTHESIS_PROFILE=sabotage: no example database, no replay, for runs under a
mutant); defined in tests/hypothesis_profiles.py.

Sabotage record (TK-309, 2026-12-07; `TestParityMachine` and `TestBoolStarBridgeParityMachine`
claim AC-6 of docs/criteria.md). Mutant, in process
(a pytest plugin that recompiles one method; no source file edited, core.py sha256 45ceaf84d116...
unchanged): `ReachabilityIndex._add_direct_edge_unsafe_impl` no longer debits a node's
`reference_count` on a removal (`+= count` becomes `+= max(count, 0)`). Control, `HYPOTHESIS_PROFILE=
sabotage pytest tests/test_hypothesis.py -m criterion -q --hypothesis-seed=0`: `3 passed`. Mutated,
same command, seeds 0..3 each its own run: seed 0 `1 failed, 2 passed` (TestParityMachine), seeds 1, 2
and 3 `2 failed, 1 passed` (both machines), every red an InvariantViolation with the I13 label, e.g.
`I13: reference_count 2 != direct-edge degree 0 on type='doc' store_id='pg' name='d1' implicit=True
predicate='r0' id=3 wildcard='' reference_count=2`. The deterministic remove_node test stays green
under this mutant (it removes a subject-only node), so the machines are this mutant's claimers.
"""

from typing import NamedTuple

import warnings

import pytest
from hypothesis import assume, given, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, rule
from sqlalchemy import select

from zanzibar.schema import AdmissionRejected
from zanzibar.bitmapengine.models import BmEntity, BmObj, BmStore, BmSubj
from zanzibar.graphindex.invariants import snapshot_rows
from zanzibar.graphindex.processor import DeltaProcessor
from zanzibar.graphindex.wildcard import WildcardIndex
from zanzibar.schema import (Computed, CyclicDerivedDependency, Direct,
                               DoublyBridgedShapeError, Exclusion,
                               Intersection, Restriction, TTU, Union,
                               UnsupportedByGraphIndex,
                               parse_openfga_schema, parse_schema_ast,
                               unparse_schema_ast)
from zanzibar.setengine import SetEngine
from tests.parity import ParityEngine, _BitmapSide, _fresh_session
from tests.test_processor import build

from tests.hypothesis_profiles import load_env_profile

load_env_profile()

USERS = ['u1', 'u2']
DOCS = ['d1', 'd2']
FOLDERS = ['f1']

# The pool generator's subject-name table (design doc `docs/design/generator-coverage/`
# §3 hunk 1). ``_op_pool`` used ``USERS if r.type == 'user' else DOCS``, which is correct
# only while every non-user restriction is ``doc``-typed. The moment the TTU tupleset can
# restrict a SECOND entity type that fallback emits ``folder:d1``.
#
# ⚠ The design doc calls that "a restriction-INVALID tuple" which the set engine rejects.
# It is NOT -- measured 2026-08-10: entity NAMES are free-form, so ``folder:d1`` is a
# perfectly legal tuple about a folder entity named ``d1``, and an admission-rate guard
# (which is what the design prescribes) stays GREEN over it. The real damage is quieter
# and therefore worse: the check grid queries ``folder:f1``, so every such write is
# admitted, driven, and INERT -- a "compiled but never driven" corpus. A table keyed by
# the restriction's own ``r.type`` keeps the pool and the grid on ONE universe by
# construction, and ``test_op_pool_is_schema_valid_and_co_varies_with_the_grid`` is the
# mechanical guard: it asserts the universe, not merely the admission.
TYPE_NAMES = {'user': USERS, 'doc': DOCS, 'folder': FOLDERS}


# ---------------------------------------------------------------------------
# Generated schemas: relations on `doc` built in topo order (stratifiable by
# construction), referencing only earlier relations; rendered via the unparser.
# ---------------------------------------------------------------------------

_BASE_DIRECTS = [
    (Restriction('user', '...', False),),
    (Restriction('user', '...', False), Restriction('user', '...', True)),
    (Restriction('user', '...', True),),
]

# --- the TTU tupleset grammar (item (c) of plan 1b; that plan was retired from ------ #
# --- `HANDOFF.md` on 2026-08-11 and now lives in                               ------ #
# --- `docs/history/handoff-status-2026-08.md` §1b)                             ------ #
# Until 2026-08-10 ``schema_asts`` PINNED the tupleset to
# ``{('doc','parent'): Direct((Restriction('doc','...',False),))}``, so every TTU in every
# generated schema read a plain single-type non-boolean ``parent: [doc]``. The whole
# "TTU over a structured tupleset" space was therefore unreachable BY CONSTRUCTION --
# not by seed luck, and not fixable by raising ``max_examples`` (measured:
# `docs/design/generator-coverage/README.md` §0 -- 13 of the 15 never-reached coverage
# features are that one hardcoded relation). Both 2026-08-10 divergences (RC1/RC2) came
# through it.
#
# The bodies below are Direct-leaf-only on purpose: ``compile_ruleset`` REFUSES a tupleset
# carrying computed/rewritten arms ("Zanzibar tupleset semantics read stored tuples only")
# and refuses userset restrictions on a tupleset outright, so drawing those would just
# measure the rejection path. Multi-type, subject-wildcard and union-of-Directs leaves are
# admissible and are all drawn. (Until TK106 this also said "Booleans"; see below.)
_R_DOC = Restriction('doc', '...', False)
_R_FOLDER = Restriction('folder', '...', False)
_R_DOC_STAR = Restriction('doc', '...', True)

# TK106 (2026-09-26, user decision): THREE BODIES LEFT THIS TABLE -- 'intersection'
# (``Intersection((Direct([doc, folder]), Direct([doc])))``), 'negonly-multitype'
# (``Exclusion(Direct([folder]), Direct([doc]))``, RC1's shape) and 'negonly-star'
# (``Exclusion(Direct([doc:*]), Direct([folder]))``, RC2's shape). A relation used as a TTU
# tupleset must now be DIRECT-ONLY (a Direct, or a Union of Directs), and both checked
# parsers refuse the rest with ``tupleset must be direct``
# (`src/zanzibar/schema/parser.py::_validate_tuplesets_direct`, oracle twin
# `tests/oracle.py::_validate_tuplesets_direct`) -- so ``SetEngine``, ``parse_openfga_schema``
# and ``ParityEngine`` refuse them too, and drawing them would only measure the refusal. The
# refusal itself is pinned elsewhere (`tests/genswarm.py::REJECTION_WITNESSES`, message
# ``TUPLESET_MUST_BE_DIRECT``), not here. Reason: ``from`` walks STORED tuples only, so a
# boolean/computed arm on a tupleset was silently ignored; RC1 and RC2 are unwritable now.
# Consequently the tupleset axis has NO tainted body any more, which is correct by design.
# (The pre-TK106 "NEG-ONLY TRAP" note and its guard
# ``test_negonly_tupleset_bodies_really_have_a_type_only_in_the_negative_arm`` went with them.)
_TUPLESET_BODIES = {
    # untainted (plain `parent`): the pre-2026-08-10 behaviour, kept as a stratum so the
    # new grammar cannot regress what the old one reached.
    'plain': Direct((_R_DOC,)),
    'multitype': Direct((_R_DOC, _R_FOLDER)),
    'wildcard': Direct((_R_DOC, _R_DOC_STAR)),
    'multitype-wildcard': Direct((_R_DOC, _R_FOLDER, _R_DOC_STAR)),
    # A Union of Directs -- still an AST ``Union``, so it drives the parser/unparser's Union
    # path, but it compiles UNTAINTED, exactly like ``[doc, folder]``: probed 2026-09-26,
    # ``parent: [doc] or [folder]`` -> ``compute_taint`` = {} and ``CompiledBooleans.plans``
    # = {} (also `docs/tk106-triage-2026-09-26.md` §3). Until 2026-09-26 this comment claimed it
    # was tainted ("a DERIVED predicate with storage leaves"); that was false.
    'union': Union((Direct((_R_DOC,)), Direct((_R_FOLDER,)))),
    # TK127 review follow-up of TK126 (2026-10-08): the one body WITHOUT `doc`. Every other
    # body admits doc, the type that owns every generated boolean relation, so a TTU's
    # container was always tainted and the shapes TK126 newly serves (a TTU onto a PLAIN
    # folder#r_k while doc#r_k is boolean, the OpenFGA "every type defines its own viewer"
    # idiom) were never drawn: 0 in 3000 seeded draws. `_schema_ast` declares every name
    # on folder for this body (ASK-1 refuses a TTU target undeclared on every tupleset
    # type). Pinned by `test_schema_asts_draws_the_tk126_cell`.
    'folder-only': Direct((_R_FOLDER,)),
}
_TUPLESET_KINDS = sorted(_TUPLESET_BODIES)


# --- the choice seam ------------------------------------------------------- #
# Both schema generators are written against this four-method interface instead of
# against `draw` directly, and there are two implementations of it.
#
# WHY: the 4-way-rate and coverage floors below have to measure the DISTRIBUTION a
# generator produces, which needs hundreds of independent draws. Doing that with
# `@given(st.lists(strategy, min_size=N))` does NOT work and fails in the project's
# characteristic direction -- at a small `max_examples` hypothesis emits its minimal
# buffer, every element of the list comes back IDENTICAL, and the sweep then reports a
# perfectly stable rate computed from one configuration. (Observed while writing this:
# 80 "draws" that were 80 copies of one schema.) Driving the same generator body with a
# seeded `random.Random` gives real variety and is reproducible.
#
# The seam is what keeps the instrument honest: the sweeps drive the SAME function the
# fuzzer does, not a private re-implementation that could drift into measuring a clone.

class _Choices:
    """Interface only -- see ``_HypothesisChoices`` / ``_RandomChoices``."""

    def one(self, seq):          # pick one element
        raise NotImplementedError

    def intrange(self, lo, hi):  # inclusive
        raise NotImplementedError

    def perm(self, seq):         # a permutation
        raise NotImplementedError

    def subset(self, seq):       # a frozenset subset
        raise NotImplementedError


class _HypothesisChoices(_Choices):
    def __init__(self, draw):
        self._draw = draw

    def one(self, seq):
        return self._draw(st.sampled_from(list(seq)))

    def intrange(self, lo, hi):
        return self._draw(st.integers(min_value=lo, max_value=hi))

    def perm(self, seq):
        return list(self._draw(st.permutations(list(seq))))

    def subset(self, seq):
        seq = list(seq)
        if not seq:
            return frozenset()
        return frozenset(self._draw(st.sets(st.sampled_from(seq), max_size=len(seq))))


class _RandomChoices(_Choices):
    """The deterministic driver for the rate/coverage sweeps. Seeded, so a failure is
    reproducible; NOT used by any property test."""

    def __init__(self, rng):
        self._rng = rng

    def one(self, seq):
        return self._rng.choice(list(seq))

    def intrange(self, lo, hi):
        return self._rng.randint(lo, hi)

    def perm(self, seq):
        seq = list(seq)
        self._rng.shuffle(seq)
        return seq

    def subset(self, seq):
        seq = list(seq)
        return frozenset(x for x in seq if self._rng.random() < 0.5)


def _restriction_types(expr) -> frozenset[str]:
    """Every entity type named by a bare (``'...'``-predicate) restriction anywhere in
    ``expr`` -- BOTH arms of an Exclusion. Deliberately local and total: the production
    ``_member_types`` takes only ``walk(e.base)`` for an Exclusion, which is RC1 itself,
    so reusing it here would make the instrument share its subject's defect."""
    if isinstance(expr, Direct):
        return frozenset(r.type for r in expr.restrictions if r.predicate == '...')
    if isinstance(expr, (Union, Intersection)):
        return frozenset().union(*(_restriction_types(c) for c in expr.children)) \
            if expr.children else frozenset()
    if isinstance(expr, Exclusion):
        return _restriction_types(expr.base) | _restriction_types(expr.subtract)
    return frozenset()


@st.composite
def schema_asts(draw, allow_usersets: bool = True, tupleset_kind: str | None = None,
                self_ref_motif: bool | None = None):
    """Relations on ``doc`` in topo order (stratifiable), each referencing only earlier
    relations.

    ``tupleset_kind`` (item (c), 2026-08-10) selects the body of ``parent`` -- the tupleset
    of EVERY generated TTU -- from ``_TUPLESET_BODIES`` instead of the pre-2026-08-10
    hardcoded ``[doc]``. Left as ``None`` it is DRAWN, so the campaign fuzzes multi-type,
    subject-wildcard and union-of-Directs tuplesets (boolean and neg-only-arm tuplesets
    were drawn too until TK106, 2026-09-26, which refuses them at parse time -- see the
    note above ``_TUPLESET_BODIES``). The parameter exists so a caller
    can pin one cell deterministically (see the pins below); it must never be used to
    narrow the campaign back to ``'plain'``.

    ``allow_usersets`` (G2) offers a CONCRETE userset leaf ``[doc#r_k]``. It is ON by
    default: when ``r_k`` is tainted the userset makes a schema carry userset-shaped
    subjects (``doc:X#r_k``) over a derived relation, exercising the edge-free-userset
    (``Residue.upos``) + ``_find_leaf_node`` reconcile paths and the full X4/D2/upos
    userset-subject-through-derived family. Until 2026-07-17 this leaf was OPT-IN (default
    OFF) because it tripped three then-open graph behaviours the deep hunt surfaced; ALL
    THREE are now FIXED (the ``processor._leaf_concretes`` upos lift for the derived-computed
    and derived-userset branches, plus the state-functional implicit-flag canonicalization --
    promote-on-record / demote-on-release) and pinned, so the leaf is fully fuzzed again
    (deviations 2026-07-17, "fuzzer blind-spot hardening" + the fix sub-entry):
      * the answer-benign implicit-flag CANONICAL DRIFT (a derived object node doubling as a
        self-referential userset subject) -- pinned by
        ``test_pderived_userset_self_ref_cascade_replay_drift``;
      * the graph from-chain-through-boolean-TTU-arm completeness gap -- pinned by
        ``test_lookup_oracle.py::test_graph_from_chain_userset_through_boolean_ttu_arm``;
      * the graph userset-subject-through-derived completeness gap (wildcard variant) --
        pinned by ``test_lookup_oracle.py::test_graph_userset_subject_through_derived_wildcard_gap``
        (and its granted-userset sibling ``::test_graph_userset_member_through_granted_userset_over_derived``).
    The PDerivedUserset reconcile WRITE path (upos / ``_find_leaf_node``) is additionally
    covered deterministically by ``test_pderived_userset_add_remove_deterministic_pin``.
    ``allow_usersets`` remains a knob (default ON) so a future novel divergence can re-exclude
    the narrowest class if ever needed.

    ``self_ref_motif`` (TK180, 2026-10-30): ``None`` (the default HERE) DRAWS whether the
    schema carries the self-reference motif -- see ``_SELF_REF_MOTIF_KINDS``."""
    return _schema_ast(_HypothesisChoices(draw), allow_usersets, tupleset_kind, self_ref_motif)


# --- TK180: the self-reference motif ----------------------------------------------- #
# TK175 (`docs/tk175-self-parent-node-recreate-2026-10-30.md`) needed a tupleset that
# admits its OWN type (``parent: [doc, ...]`` on ``doc``, so ``doc:d1 parent doc:d1`` is
# writable), a boolean operator AROUND a ``from`` (``r1: r0 but not (r0 from parent)``) and
# a second ``from`` over that boolean (``r2: r1 from parent``). The plain generator CAN draw
# it, but only as the product of several 1-in-5 picks, and the gate met it once, by luck.
# The motif appends three relations after 0..2 ordinary ones -- so a motif schema stays
# inside the ordinary 2..5-relation budget (3..5): a BOOLEAN ``m`` (``and`` / ``but not``
# over ordinary leaves), a boolean around a ``from`` of ``ref`` (``m`` itself 2 times in
# 3, else an earlier relation), and a ``from`` over that. Measured 2026-10-30 (probes in
# the TK180 report): the crash needs ``ref`` TAINTED (``r0: [user]`` instead of
# ``[user] and [user]`` does not reproduce) and the outer relation a PLAIN ``from``
# (``(r1 from parent) but not r0`` does not either), hence the fresh boolean and the
# 2-in-3 weight on the plain ``from``. The tupleset is drawn from the bodies that admit a CONCRETE ``doc``
# and no star (a star tupleset over a derived TTU target is the decision-15 scope drop,
# which would filter the motif out of every graph-only property).
_SELF_REF_MOTIF_TUPLESETS = ('plain', 'multitype', 'union')
_SELF_REF_MOTIF_KINDS = ('but-not-from', 'but-not-from', 'but-not-from',
                         'from-but-not', 'and-from', 'or-from')


def _self_ref_motif(ch, names: list[str], leaf):
    """``(m, boolean-around-a-from, from-over-it)``; ``leaf()`` draws an ordinary leaf
    over ``names`` (the generator's own ``expr`` at full depth)."""
    m = Intersection((leaf(), leaf())) if ch.intrange(0, 1) == 0 else Exclusion(leaf(), leaf())
    m_name = f'r{len(names)}'
    # ``ch.one`` over a weighted tuple, preferred value FIRST: hypothesis draws the first
    # element of a ``sampled_from`` (and an integer's low end) as its "simplest" value, so
    # an ``intrange(0, 2) > 0`` weight would invert under hypothesis while holding under
    # the seeded sweeps.
    ref = m_name if (not names or ch.one(('m', 'm', 'earlier')) == 'm') else ch.one(names)
    plain, ttu = Computed(ref), TTU(ref, 'parent')
    kind = ch.one(_SELF_REF_MOTIF_KINDS)
    if kind == 'but-not-from':        # TK175's shape: the node is COLLECTED on a self-parent
        a = Exclusion(plain, ttu)
    elif kind == 'from-but-not':
        a = Exclusion(ttu, Direct((Restriction('user', '...', False),)))
    elif kind == 'and-from':
        a = Intersection((plain, ttu))
    else:
        a = Union((Direct((Restriction('user', '...', False),)), ttu))
    nxt = f'r{len(names) + 1}'
    b = TTU(nxt, 'parent') if ch.one(('from', 'from', 'from-but-not')) == 'from' else Exclusion(
        TTU(nxt, 'parent'), Computed(ref))
    return m, a, b


# --- TK-322: the mixed unions the OpenFGA sample stores use ------------------------- #
# `define editor: [user] or owner or editor from parent` (ecommerce, issue-tracking,
# superadmin, modeling-guide) is ONE union carrying a Direct arm, a computed arm and a TTU
# arm; the Drive/GitHub idiom adds a userset to the Direct (`[user, group#member]`).
# Before TK-322 neither generator drew any union mixing a Direct with a computed arm, or a
# userset-bearing Direct with a TTU arm (`docs/tk322-mixed-unions-2026-12-10.md`, 0 draws in
# 20000). A FLAT n-ary union is drawn here: the binary `Union((a, b))` above reaches at most
# two arms and a userset only as its own arm. `MIXED_UNIONS = False` removes the arm (the
# sabotage knob `scripts/tk322_mixed_union_census.py --sabotage` flips).
MIXED_UNIONS = True
_MIXED_ARM_SETS = (('D', 'C'), ('Du', 'T'), ('D', 'C', 'T'), ('Du', 'C', 'T'), ('Du', 'C'))


def _mixed_union(ch, earlier: list[str]):
    """A flat ``Union`` over a Direct (``Du``: with a ``doc#r_k`` userset restriction
    merged in, ``[user, doc#r_k]``), a ``Computed`` and/or a ``TTU``, every reference to a
    name in ``earlier`` (so the draw stays stratifiable)."""
    arms = ch.one(_MIXED_ARM_SETS)
    out = []
    for arm in arms:
        if arm in ('D', 'Du'):
            rs = tuple(ch.one(_BASE_DIRECTS))
            if arm == 'Du' and ch.intrange(0, 3) == 0:
                rs = ()                    # `[doc#r_k]` alone: the D{s} signature
            if arm == 'Du':
                rs += (Restriction('doc', ch.one(earlier), False),)
            out.append(Direct(rs))
        elif arm == 'C':
            out.append(Computed(ch.one(earlier)))
        else:
            out.append(TTU(ch.one(earlier), 'parent'))
    return Union(tuple(out))


def _schema_ast(ch, allow_usersets: bool = True, tupleset_kind: str | None = None,
                self_ref_motif: bool | None = False):
    """The generator BODY, written against the ``_Choices`` interface (see there for why).
    ``schema_asts`` is the hypothesis-driven wrapper; the coverage/rate sweeps below drive
    this same function with a seeded RNG.

    ``self_ref_motif`` (TK180): ``False`` -- the default HERE, so a caller elsewhere that
    seeds this body (``tests/test_lookup_oracle.py``, ``tests/test_tk116_*``) sees the
    pre-TK180 stream byte-for-byte -- never plants it; ``True`` always does; ``None`` draws
    it with probability 1/3 (what ``schema_asts`` and this module's sweeps use)."""
    if self_ref_motif is None:
        self_ref_motif = ch.intrange(0, 2) == 0
    n = ch.intrange(0, 2) if self_ref_motif else ch.intrange(2, 5)
    names = [f'r{i}' for i in range(n)]
    if tupleset_kind is None:
        tupleset_kind = ch.one(_SELF_REF_MOTIF_TUPLESETS if self_ref_motif
                               else _TUPLESET_KINDS)
    ast = {('doc', 'parent'): _TUPLESET_BODIES[tupleset_kind]}

    def expr(i: int, depth: int):
        leaves = [Direct(ch.one(_BASE_DIRECTS))]
        if i > 0:
            ref = ch.one(names[:i])
            leaves.append(Computed(ref))
            leaves.append(TTU(ref, 'parent'))
            # G2 (deviations 2026-07-17): a CONCRETE userset restriction over an
            # EARLIER (possibly tainted) relation -- `[doc#r_k]`. When r_k is derived
            # this compiles to a PDerivedUserset and drives the edge-free-userset
            # (`Residue.upos`) + `_find_leaf_node` reconcile paths, which twice had
            # CRITICAL bugs found by review not fuzzing (deviations 2026-07-08 D2;
            # 2026-07-08 review-2 #1). Offered at modest probability so the existing
            # example distribution is not washed out.
            if allow_usersets and ch.intrange(0, 2) == 0:
                uref = ch.one(names[:i])
                leaves.append(Direct((Restriction('doc', uref, False),)))
        if depth >= 2:
            return ch.one(leaves)
        kinds = ['leaf', 'leaf', 'union', 'intersection', 'exclusion']
        if MIXED_UNIONS and i > 0:
            kinds.append('mixed')
        kind = ch.one(kinds)
        if kind == 'leaf':
            return ch.one(leaves)
        if kind == 'mixed':
            return _mixed_union(ch, names[:i])
        a, b = expr(i, depth + 1), expr(i, depth + 1)
        if kind == 'union':
            return Union((a, b))
        if kind == 'intersection':
            return Intersection((a, b))
        return Exclusion(a, b)

    for i, name in enumerate(names):
        ast[('doc', name)] = expr(i, 0)
    if self_ref_motif:
        m, a, b = _self_ref_motif(ch, names, lambda: expr(n, 2))
        names += [f'r{n}', f'r{n + 1}', f'r{n + 2}']
        ast[('doc', names[-3])], ast[('doc', names[-2])], ast[('doc', names[-1])] = m, a, b
    if 'folder' in _restriction_types(ast[('doc', 'parent')]):
        # A `folder`-typed tupleset parent is only DRIVEN if `folder` declares the
        # relation a TTU reads off it: `r0 from parent` over `folder:f1 parent doc:d1`
        # resolves to (folder, r0). Without this the folder arm compiles and is never
        # driven -- the "compiled but never driven" cell the sabotage procedure names.
        # r0 is the one name every draw has (n >= 2) and the only one a TTU can target
        # from position 1, so it is the cell-bearing choice.
        ast[('folder', names[0])] = Direct((Restriction('user', '...', False),))
    if 'doc' not in _restriction_types(ast[('doc', 'parent')]):
        # 'folder-only' (TK127 follow-up): EVERY TTU target resolves on folder alone, so
        # every name a TTU can target must be declared there (ASK-1). PLAIN on purpose: a
        # plain folder#r_k beside a boolean doc#r_k is the TK126 cell.
        for name in names:
            ast[('folder', name)] = Direct((Restriction('user', '...', False),))
    return ast


def _directs(x):
    """Every ``Direct`` leaf of an expression -- BOTH arms of an Exclusion (a subtrahend
    restriction is a writable, admissible shape and a genuine STORED tupleset parent)."""
    if isinstance(x, Direct):
        yield x
    elif isinstance(x, (Union, Intersection)):
        for c in x.children:
            yield from _directs(c)
    elif isinstance(x, Exclusion):
        yield from _directs(x.base)
        yield from _directs(x.subtract)


def _op_pool(ast):
    """Schema-valid raw tuples over the tiny universe (Direct restrictions only).

    The walk is already AST-generic; what was hardcoded was the NAME TABLE (see
    ``TYPE_NAMES``). Validity is preserved by the same argument the pre-2026-08-10 code
    relied on: every emitted candidate is derived from a declared restriction of the very
    relation it is written to, so it matches by construction -- now for any restriction
    type, not just ``user``/``doc``."""
    out = []
    for (otype, rel), e in ast.items():
        for d in _directs(e):
            for r in d.restrictions:
                names = ['*'] if r.wildcard else TYPE_NAMES[r.type]
                for sn in names:
                    for on in TYPE_NAMES[otype]:
                        out.append((r.predicate, r.type, sn, rel, otype, on))
    return sorted(set(out))


def _self_refs(pool):
    """The SELF-REFERENCES of a pool: tuples whose subject entity IS their object entity
    (same type and name), e.g. the self-parent ``doc:d1 parent doc:d1`` or the userset
    ``doc:d1#r0 r1 doc:d1``. TK180."""
    return [raw for raw in pool if (raw[1], raw[2]) == (raw[4], raw[5])]


def pool_ops(pool):
    """One op drawn from ``pool``, with the pool's self-references OVERSAMPLED (TK180).

    A plain ``sampled_from(pool)`` draws ``doc:d1 parent doc:d1`` about once per pool
    size (dozens), so TK175 -- which needs a member tuple FIRST and the self-parent AFTER
    it -- met the gate once, by luck. Half the draws come from the self-references here;
    the other branch is the whole pool, so nothing the old strategy could draw is lost.
    The pool branch is listed first, so a shrink still heads toward ordinary tuples."""
    refs = _self_refs(pool)
    if not refs:
        return st.sampled_from(pool)
    return st.one_of(st.sampled_from(pool), st.sampled_from(refs))


def _grid(ast):
    """The check grid, DERIVED from the AST's own Direct restrictions (design §3 hunk 3).

    Deliberately UNEXTENDED for BL-2: generated-schema leaf-name coverage arrives via
    ParityEngine._grid (Layer A + the post-cap floor slice), which runs on every
    accepted op of the stateful machine -- extending this grid too would be redundant.

    It used to hardcode ``('...', 'user', ...)`` subjects and ``DOCS`` objects, which is
    blind to any object type or subject shape the schema declares beyond those -- so a
    multi-type tupleset would be compiled and never queried. Values may be ``None`` (the
    deterministic pins below pass a key-only dict); such entries contribute no subject
    shapes and fall back to the legacy user subjects."""
    subject_shapes = {('user', '...')}
    for e in ast.values():
        if e is None:
            continue
        for d in _directs(e):
            for r in d.restrictions:
                subject_shapes.add((r.type, r.predicate))
    subjects = [(pred, s_type, sn)
                for (s_type, pred) in sorted(subject_shapes)
                for sn in TYPE_NAMES.get(s_type, []) + ['ghost', '*']]
    otypes = sorted({ot for (ot, _rel) in ast})
    objects = {ot: TYPE_NAMES.get(ot, []) + ['ghost' + ot[0].upper()] for ot in otypes}
    return [(sp, st_, sn, rel, ot, on)
            for (ot, rel) in sorted(ast)
            for (sp, st_, sn) in subjects
            for on in objects[ot]]


# ---------------------------------------------------------------------------
# Item (c) assurance: the tupleset grammar is admissible, driven, and NOT vacuous
# (plan 1b, retired from HANDOFF.md 2026-08-11 -> docs/history/handoff-status-2026-08.md
#  §1b; docs/design/generator-coverage/README.md §3, §4 sabotages 2/6/8)
# ---------------------------------------------------------------------------

def _ts_probe_schema(kind: str, negated: bool = False) -> str:
    """A minimal deterministic schema carrying tupleset body ``kind`` plus a TTU over it
    -- the same shape the campaign draws, assembled without hypothesis so the assertions
    below are exhaustive over ``_TUPLESET_BODIES`` rather than sampled."""
    # ``negated`` selects the TTU's POLARITY, and the two must be probed SEPARATELY.
    # Both shapes are ones `_schema_ast`'s `expr` builds (`TTU(ref, 'parent')` as a leaf,
    # and the same leaf as an Exclusion subtrahend). Probing only one mis-classifies
    # severity by a sign -- a dropped TTU parent is a false NEGATIVE under a positive TTU
    # and a false POSITIVE, i.e. an authorization FAIL-OPEN, under a negated one -- and
    # putting both in ONE schema does not fix that: the positive relation's mismatch is
    # reported first and MASKS the negated one, which is a compiled-but-never-observed
    # cell wearing the disguise of a covered one.
    ttu = TTU('r0', 'parent')
    ast = {('doc', 'parent'): _TUPLESET_BODIES[kind],
           ('doc', 'r0'): Direct((Restriction('user', '...', False),)),
           ('doc', 'r1'): (Exclusion(Direct((Restriction('user', '...', False),)), ttu)
                           if negated else ttu)}
    if 'folder' in _restriction_types(_TUPLESET_BODIES[kind]):
        ast[('folder', 'r0')] = Direct((Restriction('user', '...', False),))
    return unparse_schema_ast(ast)


# TK106 (2026-09-26): ``test_negonly_tupleset_bodies_really_have_a_type_only_in_the_negative_arm``
# was DELETED here. It was the anti-vacuity guard for the ``negonly-*`` tupleset bodies (some
# type occurs only in the subtrahend -- RC1's shape -- and is writable as a stored parent).
# Its subject no longer exists: a boolean tupleset is refused at parse time
# (`src/zanzibar/schema/parser.py::_validate_tuplesets_direct`), both ``negonly-*`` bodies left
# ``_TUPLESET_BODIES``, and the test would only have asserted that the cell is gone. Its
# 2026-08-10 sabotage record (``negonly-multitype`` -> ``Exclusion(Direct([doc, folder]),
# Direct([doc]))`` fired ``tupleset body 'negonly-multitype' has NO type that occurs only in
# the negative arm``) is history; see git for the full text.


def test_op_pool_is_schema_valid_and_co_varies_with_the_grid():
    """★ THE POOL/SCHEMA CO-VARIANCE GUARD (design §4 sabotage 8), and the reason item (c)
    is safe. Two properties, because the first one alone is NOT enough:

    (1) ADMISSION -- every candidate ``_op_pool`` emits is accepted by the set engine,
        which validates restrictions strictly (the graph admits a restriction-invalid
        tuple as a silent no-op). Measured 2026-08-10: 3550/3550 = 100.0 % over the
        deterministic sweep, and zero refusals over every tupleset kind here. Re-measured
        2026-09-26 after TK106 trimmed the tupleset table to 5 bodies: 3730/3730 =
        100.0 % (one ``SetEngine`` per ``_sweep_schema_asts`` draw, every ``_op_pool``
        candidate added in order).

    (2) UNIVERSE -- every entity a candidate writes to is an entity the CHECK GRID
        queries. A pool and a grid that disagree on the universe produce a corpus that is
        admitted, driven, and answers ``False`` everywhere: compiled and never driven.

    ⚠ (2) exists because sabotage 8 as filed in
    `docs/design/generator-coverage/README.md` DOES NOT WORK, and the design's stated
    reason for the typed table is wrong. Reverting ``_op_pool`` to
    ``names = ['*'] if r.wildcard else (USERS if r.type == 'user' else DOCS)`` emits
    ``folder:d1``, and the design predicted the set engine would refuse it as
    "restriction-INVALID". It does not: entity NAMES are free-form, so ``folder:d1`` is a
    perfectly legal tuple -- about a folder entity named ``d1`` that no query ever
    mentions. Measured 2026-08-10 with the untyped fallback restored:
        1 passed        <- the admission-only version of this test, GREEN over the defect
    The damage is silent inertness, not rejection, which is strictly harder to notice --
    so the guard has to be the universe check, and it is. RE-OBSERVED 2026-09-26 after
    TK106 removed the 'intersection' body the original record named (same sabotage, the
    untyped fallback above restored in ``_op_pool``; ``1 failed``):
        AssertionError: tupleset kind 'multitype': 4/14 candidates write to entities the
        check grid never queries, so they are admitted and inert:
        [('...', 'folder', 'd1', 'parent', 'doc', 'd1'),
         ('...', 'folder', 'd1', 'parent', 'doc', 'd2'),
         ('...', 'folder', 'd2', 'parent', 'doc', 'd1'),
         ('...', 'folder', 'd2', 'parent', 'doc', 'd2')]
    Pre-TK106 history (observed 2026-08-10; the kind no longer exists):
        AssertionError: tupleset kind 'intersection': 4/14 candidates write to entities
        the check grid never queries, so they are admitted and inert: [same 4 tuples]
    """
    for kind in _TUPLESET_KINDS:
        schema = _ts_probe_schema(kind)
        ast = parse_schema_ast(schema)
        pool = _op_pool(ast)
        assert pool, f'{kind}: empty candidate pool'
        assert any(raw[3] == 'parent' for raw in pool), f'{kind}: no `parent` candidates'

        se = SetEngine(_fresh_session(), 's', schema)
        refused = []
        for raw in pool:
            try:
                se.add_tuple(*raw)
            except AdmissionRejected:
                refused.append(raw)
        assert not refused, (
            f'tupleset kind {kind!r}: the set engine REFUSED {len(refused)}/{len(pool)} '
            f'candidates the pool claims are schema-valid: {refused[:4]}')

        grid = _grid(ast)
        known = {(q[1], q[2]) for q in grid} | {(q[4], q[5]) for q in grid}
        inert = [raw for raw in pool
                 if (raw[1], raw[2]) not in known and raw[2] != '*'
                 or (raw[4], raw[5]) not in known]
        assert not inert, (
            f'tupleset kind {kind!r}: {len(inert)}/{len(pool)} candidates write to '
            f'entities the check grid never queries, so they are admitted and inert: '
            f'{inert[:4]}')


def test_every_tupleset_kind_is_reachable_and_the_grid_queries_it():
    """Non-vacuity for the whole tupleset axis: every body in ``_TUPLESET_BODIES`` is a
    value ``schema_asts`` can draw, round-trips through the unparser, and lands in a check
    grid that actually queries ``parent`` and every object type it introduces.

    The kind list is DERIVED from the table (``_TUPLESET_KINDS = sorted(...)``), so adding
    a body without wiring it into the draw is a red test rather than a silent gap."""
    # Floor LOWERED 8 -> 5 deliberately on 2026-09-26 (TK106, user decision): the three
    # non-direct bodies ('intersection', 'negonly-multitype', 'negonly-star') are refused at
    # parse time and left ``_TUPLESET_BODIES``; the five direct-only bodies remain. Zero
    # headroom on purpose -- dropping another body must be a reviewed edit here too.
    # RAISED 5 -> 6 on 2026-10-08 (TK127 follow-up): the 'folder-only' body, zero headroom.
    assert len(_TUPLESET_KINDS) >= 6, _TUPLESET_KINDS
    for kind in _TUPLESET_KINDS:
        schema = _ts_probe_schema(kind)
        ast = parse_schema_ast(schema)
        assert ast[('doc', 'parent')] == _TUPLESET_BODIES[kind], kind
        grid = _grid(ast)
        assert any(q[3] == 'parent' for q in grid), f'{kind}: grid never queries `parent`'
        assert any(q[3] == 'r1' for q in grid), f'{kind}: grid never queries the TTU'
        for t in _restriction_types(_TUPLESET_BODIES[kind]):
            assert any(q[1] == t for q in grid), (
                f'{kind}: grid has no {t}-typed subject, so the tupleset arm that '
                f'declares it is compiled and never driven')


def test_every_tupleset_kind_is_driven_against_the_oracle():
    """★★ Was EXPECTED RED until the RC1/RC2 TTU-tupleset fix landed (RC1 2026-08-10,
    RC2 2026-08-11); it is GREEN now and stays as the regression pin. That plan item was
    retired from `HANDOFF.md` and now lives in
    `docs/history/handoff-status-2026-08.md` §1.
    This is the positive control the whole of item (c) exists to produce, and it is a
    POSITIVE PIN, not an xfail (`CLAUDE.md`; `verify.sh` carries MAX_TESTS_XFAILED=0).

    Property: for every tupleset body the generator can draw, driving the generator's OWN
    candidate pool through a ParityEngine agrees with the oracle on the generator's OWN
    check grid. Each configuration is driven with a two-tuple subset -- one stored
    ``parent`` write and one grant on the TTU's target -- because a fail-closed divergence
    is an under-grant and ANY extra granting tuple in the store masks it (this repo's own
    IIA property, commit 310fbcb; the design's full-pool variant found zero divergences
    over the same configurations).

    ★ The instrument carries its own control, which is what makes the red ATTRIBUTABLE.
    Measured 2026-08-10 at this commit, over all 8 bodies x both TTU polarities -- 12 of
    the 16 cells are GREEN, including every body the campaign could reach before this
    change, and exactly the 4 new ones are red:

        negonly-multitype / positive TTU:
            (('...','doc','d1','parent','doc','d1'), ('...','user','u1','r0','doc','d1'))
            q=('...','user','u1','r1','doc','d1') graph=False oracle=True
        negonly-multitype / negated TTU:
            (('...','doc','d1','parent','doc','d1'), ('...','user','u1','r1','doc','d1'),
             ('...','user','u1','r0','doc','d1'))
            q=('...','user','u1','r1','doc','d1') graph=True  oracle=False
        negonly-star / positive TTU:
            (('...','doc','*','parent','doc','d1'), ('...','user','u1','r0','doc','d1'))
            q=('...','user','u1','r1','doc','d1') graph=False oracle=True
        negonly-star / negated TTU:
            (('...','doc','*','parent','doc','d1'), ('...','user','u1','r1','doc','d1'),
             ('...','user','u1','r0','doc','d1'))
            q=('...','user','u1','r1','doc','d1') graph=True  oracle=False

    ``plain`` -- the PRE-2026-08-10 hardcoded body -- is green, which is the whole
    argument: the blind spot was the GRAMMAR, not the sampling budget. The four red cells
    are RC1 (a type only in the tupleset's negative arm) and RC2 (a stored ``doc:*``
    parent on a derived tupleset), each in both severity directions; both are pinned
    independently by ``tests/test_ttu_tupleset_parent_types.py``. Note the negated rows:
    ``graph=True oracle=False`` is an authorization FAIL-OPEN, and the design this work
    follows recorded that its prototype sweep could NOT reproduce that direction
    (`docs/design/generator-coverage/README.md` §6.7) -- driving both polarities as
    SEPARATE schemas is what surfaces it. When the fix lands this test goes green with no
    edit; if it needs an edit to go green, the fix is wrong.

    ⚠ TK106 (2026-09-26): everything above from "Measured 2026-08-10" down is PRE-TK106
    HISTORY. The two bodies whose cells were red -- ``negonly-multitype`` (RC1) and
    ``negonly-star`` (RC2) -- are refused at parse time now (a tupleset must be direct), so
    those four cells no longer exist and this test no longer pins RC1 or RC2. It now drives
    5 bodies x 2 polarities = 10 cells, ALL DRIVEN (none skipped as out-of-fragment;
    probed 2026-09-26). ``driven >= 2 * len(_TUPLESET_KINDS)`` derives, so it adapted.
    Re-observed sabotages, 2026-09-26, both applied IN-PROCESS by monkeypatch (the subjects
    live in files outside this change):

    * RED -- graph-only: ``zanzibar.schema.derive_schema_info`` (the module global
      ``parse_openfga_schema`` reads; the set engine's own import untouched) returns its
      ``SchemaInfo`` minus the star-tupleset through-shapes (``(S, target_rel)`` for an
      ``[S:*]`` on a tupleset) -- ``1 failed``:
          AssertionError: the generated tupleset grammar DRIVES a backend divergence on
          [('multitype-wildcard', 'negated TTU'), ('multitype-wildcard', 'positive TTU'),
           ('wildcard', 'negated TTU'), ('wildcard', 'positive TTU')]:
            wildcard / positive TTU: (('...', 'doc', '*', 'parent', 'doc', 'd1'),
                                      ('...', 'user', 'u1', 'r0', 'doc', 'd1'))
               accept/reject disagreement on add ('...', 'doc', '*', 'parent', 'doc', 'd1'):
               {'graph': False, 'set:py': True, 'set:roaring': True}
          [the other three rows carry the same accept/reject line]
      The other 6 cells (multitype, plain, union x both polarities) stay green.
    * ⚠ GREEN -- the RC2 regression re-introduced at its live processor site:
      ``DeltaProcessor._expand_tupleset_parents`` ignoring ``star_types`` (a stored ``T:*``
      parent no longer expanded into instances) -> ``1 passed``. Every remaining probe
      cell has an untainted tupleset AND an untainted TTU target (``r0: [user]``), so the
      TTU leaf is rule-routed through the star bridge and never reaches
      ``_EvalContext.ttu_check``. This test does NOT guard that processor branch any more;
      RC2's surviving pins are the direct-tupleset rewrites in
      ``tests/test_ttu_tupleset_parent_types.py`` (TK106 triage §2/§19).
    * REASONED, not sabotaged: the probe grants ``r0`` only on ``doc:d1``, so a stored
      ``folder:f1 parent doc:d1`` answers ``r1`` False on every backend whether or not the
      graph walks it -- the ``folder`` arm of multitype / multitype-wildcard / union is
      driven here but not discriminated."""
    grant = ('...', 'user', 'u1', 'r0', 'doc', 'd1')       # makes d1 an r0-member
    base = ('...', 'user', 'u1', 'r1', 'doc', 'd1')        # the negated TTU's base arm
    diverged, driven, checked = {}, 0, 0
    for kind in _TUPLESET_KINDS:
        for negated in (False, True):
            schema = _ts_probe_schema(kind, negated)
            ast = parse_schema_ast(schema)
            # Every probe cell joins the graph (10 of 10 since TK106, measured 2026-09-27);
            # the skip-on-refusal `continue` that stood here was dead, and would have hidden
            # a cell that stopped joining. A refusal now raises out of the test (TK116).
            parse_openfga_schema(schema)
            ttu_grid = [q for q in _grid(ast) if q[3] == 'r1']
            assert ttu_grid, f'{kind}: the grid never queries the TTU relation'
            # One stored-parent candidate per DISTINCT subject shape: driving `folder:f1`
            # and `doc:d1` matters (different types); `doc:d1` vs `doc:d2` does not.
            seen_shapes, parents = set(), []
            for raw in _op_pool(ast):
                if raw[3] == 'parent' and raw[4] == 'doc' and raw[5] == 'd1':
                    if (raw[0], raw[1], raw[2] == '*') not in seen_shapes:
                        seen_shapes.add((raw[0], raw[1], raw[2] == '*'))
                        parents.append(raw)
            assert parents, f'{kind}: no stored-parent candidate to drive'
            # Small subsets, deliberately: a fail-CLOSED divergence is an under-grant, so
            # any extra granting tuple supplies an alternative path and masks it.
            for p in parents:
                subset = (p, base, grant) if negated else (p, grant)
                pe = ParityEngine(schema, paranoia=False, grid_cap=150)
                try:
                    for raw in subset:
                        pe.add_tuple(*raw)
                    driven += 1
                    for q in ttu_grid:
                        pe.check(*q)
                        checked += 1
                except AssertionError as e:
                    key = (kind, 'negated TTU' if negated else 'positive TTU')
                    diverged.setdefault(key, (subset, str(e).split('\n')[0]))
                finally:
                    pe.close()
    # non-vacuity: a sweep that compared nothing reports success.
    assert driven >= 2 * len(_TUPLESET_KINDS), driven
    assert checked > 0, 'the sweep compared nothing'
    assert not diverged, (
        'the generated tupleset grammar DRIVES a backend divergence on '
        f'{sorted(diverged)}:\n' + '\n'.join(
            f'  {k[0]} / {k[1]}: {v[0]}\n     {v[1]}'
            for k, v in sorted(diverged.items())))


_SWEEP_SEEDS = (7, 19, 31)          # the sweeps below are deterministic, not sampled
_SWEEP_N = 60


def _sweep_schema_asts(n=_SWEEP_N, seeds=_SWEEP_SEEDS):
    """``n`` asts per seed from ONE rng per seed (a fresh ``Random(s)`` per draw would
    make every ast in a seed identical -- a sweep that measures one configuration and
    reports a stable rate is the house failure mode wearing an instrument's clothes)."""
    import random
    for s in seeds:
        rng = random.Random(s)
        for _ in range(n):
            yield _schema_ast(_RandomChoices(rng), self_ref_motif=None)


def test_schema_asts_draws_the_whole_tupleset_grammar():
    """The DRAW, not just the table: the sweep must realise EVERY body in
    ``_TUPLESET_BODIES`` (until TK106, 2026-09-26, that included a boolean one and a
    genuine neg-only one; both are refused at parse time now). A future
    edit that pins the tupleset back to a single body -- the literal state of the tree
    before 2026-08-10 -- fires here.

    The expected set is DERIVED from ``_TUPLESET_BODIES`` (rank 2 on the durability
    ranking: read the expectation from the source of truth, never hand-maintain it), so
    adding a body without wiring it into the draw is red rather than silently uncovered.

    Sabotage (observed 2026-08-10): restoring
    ``ast = {('doc','parent'): Direct((Restriction('doc','...',False),))}`` in
    ``_schema_ast`` -- the literal pre-2026-08-10 line:
        AssertionError: 180 draws realised only 1 of the 8 tupleset bodies; missing
        ['intersection', 'multitype', 'multitype-wildcard', 'negonly-multitype',
        'negonly-star', 'union', 'wildcard'] -- the TTU tupleset is hardcoded again
    That is pre-TK106 history (8 bodies). RE-OBSERVED 2026-09-26 on the 5-body table, same
    sabotage, ``1 failed``:
        AssertionError: 180 draws realised only 1 of the 5 tupleset bodies; missing
        ['multitype', 'multitype-wildcard', 'union', 'wildcard'] -- the TTU tupleset is
        hardcoded again
    Measured 2026-09-26, the unsabotaged sweep draws every body: multitype 32,
    multitype-wildcard 37, plain 44, union 35, wildcard 32 (of 180). Re-measured 2026-10-08
    after the 'folder-only' body (TK127): folder-only 27, multitype 31, multitype-wildcard
    30, plain 39, union 26, wildcard 27.
    """
    seen = {}
    for ast in _sweep_schema_asts():
        body = ast[('doc', 'parent')]
        for k, v in _TUPLESET_BODIES.items():
            if v == body:
                seen[k] = seen.get(k, 0) + 1
    missing = sorted(set(_TUPLESET_KINDS) - set(seen))
    assert not missing, (
        f'{_SWEEP_N * len(_SWEEP_SEEDS)} draws realised only {len(seen)} of the '
        f'{len(_TUPLESET_KINDS)} tupleset bodies; missing {missing} -- the TTU tupleset '
        f'is hardcoded again')
    # TK106 (2026-09-26): two asserts were DROPPED here -- 'no BOOLEAN tupleset body was
    # drawn' (any Union/Intersection/Exclusion body in ``seen``) and 'no NEG-ONLY tupleset
    # body was drawn' (an Exclusion whose subtrahend has a type absent from its base). A
    # boolean or neg-only tupleset is now refused at parse time
    # (`src/zanzibar/schema/parser.py::_validate_tuplesets_direct`), so the NEG-ONLY assert would be
    # unsatisfiable, and the BOOLEAN one's intent (a TAINTED tupleset was drawn) is gone:
    # the one remaining ``Union`` body, 'union', compiles untainted. The derived ``missing``
    # check above still covers every body the table holds.


# The floor's provenance: measured 2026-08-10 at this commit -- 172/200 = 86 % of drawn
# schemas compile for the graph index (and 158/180 = 88 % over the deterministic sweep
# below); the rest are the decision-15 "star tupleset over a derived TTU target" family.
# The floor is set well below the measurement so ordinary drift is not flaky, but a
# change that pushes most draws out of the graph fragment (which would make the 4-way
# campaign quietly 3-way, and the graph-only properties quietly filtered) is red.
# RE-MEASURED 2026-09-26 after TK106 trimmed ``_TUPLESET_BODIES`` to 5 direct-only bodies:
# 144/180 = 80.0 % over the deterministic sweep (was 158/180 = 88 %; the 200-draw
# hypothesis figure above was not re-measured). Joins per body: plain 44/44, multitype
# 32/32, union 35/35, multitype-wildcard 19/37, wildcard 14/32; all 36 drops are the same
# decision-15 star-tupleset family. Pinning every draw to ``'wildcard'`` gives 49 %, so the
# floor still fires on the narrowest weakening. Floor UNCHANGED at 60 %.
# RE-MEASURED 2026-10-08 after the 'folder-only' body (TK127 follow-up): 150/180 = 83 %.
# Joins per body: folder-only 27/27, plain 39/39, multitype 31/31, union 26/26,
# multitype-wildcard 15/30, wildcard 12/27. Floor UNCHANGED at 60 %.
_SCHEMA_ASTS_FOUR_WAY_FLOOR = 0.60


def test_schema_asts_four_way_rate():
    """★ The generated-schema campaign must stay MOSTLY FOUR-WAY.

    Property: a large majority of ``schema_asts`` draws compile for the graph index, so
    the ParityMachine compares four backends rather than three, and the graph-only
    properties (add/remove restoration, permutation invariance, replay-from-zero) are
    driven rather than filtered by ``_build_in_fragment``'s ``assume(False)``.

    This is the durability-rank-3 instrument the sabotage procedure prescribes: a floor
    with a stated provenance. It is self-contained (it re-draws and re-compiles here)
    precisely so it cannot land in a different ``verify.sh tests-tile`` from the machine
    it is about and then pass over counters that nothing incremented.

    Sabotage (observed 2026-08-10): making every tupleset draw the star-bearing
    ``'negonly-star'`` body -- the plausible "focus the generator on the new shape" edit:
        AssertionError: only 82/180 = 46% of generated schemas compile for the graph
        index (floor 60%); the campaign has drifted into fuzzing 3-way. Reasons:
        ["relation doc#r1: star tupleset [doc:*] on 'parent' derives the wildcard userset
        shape (doc, r0) over the derived relation doc#r0, ...", ...]
    That is pre-TK106 history: ``'negonly-star'`` is refused at parse time since TK106.
    RE-OBSERVED 2026-09-26 with the same edit on the remaining star-bearing body
    (``tupleset_kind = 'wildcard'`` in ``_schema_ast``), ``1 failed``:
        AssertionError: only 89/180 = 49% of generated schemas compile for the graph
        index (floor 60%); the campaign has drifted into fuzzing 3-way. Reasons:
        ["relation doc#r1: star tupleset [doc:*] on 'parent' derives the wildcard userset
        shape (doc, r0) over the derived relation doc#r0, which needs symbolic composition
        through residues (v1 scope hook; see spec-deviations)", ...]
    """
    joined, dropped, reasons = 0, 0, []
    for ast in _sweep_schema_asts():
        schema = unparse_schema_ast(ast)
        try:
            parse_openfga_schema(schema)
            joined += 1
        except UnsupportedByGraphIndex as e:
            dropped += 1
            reasons.append(str(e))
            _assert_recorded_scope_rejection(str(e), f'generated schema\n{schema}')
    total = joined + dropped
    assert total == _SWEEP_N * len(_SWEEP_SEEDS)
    rate = joined / total
    assert rate >= _SCHEMA_ASTS_FOUR_WAY_FLOOR, (
        f'only {joined}/{total} = {rate:.0%} of generated schemas compile for the graph '
        f'index (floor {_SCHEMA_ASTS_FOUR_WAY_FLOOR:.0%}); the campaign has drifted into '
        f'fuzzing 3-way. Reasons: {sorted(set(reasons))[:3]}')


def _is_tk126_new(ast) -> bool:
    """True when the PRE-TK126 name tests would have refused or crashed this schema, i.e.
    it is one of the shapes TK126 (2026-10-08) newly serves: an UNTAINTED relation whose
    TTU target NAME is tainted on some type (the old ``_validate_ttu_tuplesets`` test), or
    a compiled TTU Rule whose string subject predicate NAMES a derived relation (the old
    I5 guard in ``compile_boolean_schema``). The TK127 equivalence review's detector
    (``.scratch/tk127-2026-10-08/tmp-tk126-equivalence/gen_census.py``), made a helper;
    its control is ``test_tk126_new_detector_control``."""
    from zanzibar.schema import compute_taint
    from zanzibar.schema.rules import Rule
    from zanzibar.schema.syntax import _iter_ttus
    tainted = compute_taint(ast)
    names = {r for (_t, r) in tainted}
    if any(e.target_rel in names for k, x in ast.items() if k not in tainted
           for e in _iter_ttus(x)):
        return True
    try:
        rs = parse_openfga_schema(unparse_schema_ast(ast))
    except (UnsupportedByGraphIndex, CyclicDerivedDependency):
        return False
    derived = {r for (_t, r) in rs.compiled.derived_families} if rs.compiled else set()
    return any(isinstance(rf, Rule) and rf.then_pattern is not None
               and isinstance(rf.then_pattern.subject_predicate, str)
               and rf.then_pattern.subject_predicate in derived
               for rf in rs.rules_and_filters)


def test_tk126_new_detector_control():
    """Instrument control for ``_is_tk126_new``: it flags every schema TK126 newly serves
    (``tests/test_tk126_ttu_target_name_collision.py::SERVED`` minus ``C_cross``) and does
    NOT flag ``C_cross``, which compiled before TK126 too."""
    from tests.test_tk126_ttu_target_name_collision import RECURSIVE_SERVED, SERVED
    # The detector is the PRE-TK126 name test, so it cannot flag a schema served only since
    # TK-312 (positive recursion through a boolean relation): there the TTU sits INSIDE the
    # derived relation, not in an untainted one, and no I5 leaf-rule name collision arises.
    # Those are excluded by DERIVATION (a non-empty compiled ``sccs``), not by a typed list:
    # the exclusion must equal ``RECURSIVE_SERVED`` exactly, so a new recursive schema or a
    # mislabelled one turns this red.
    recursive = {n for n, s in SERVED.items()
                 if parse_openfga_schema(s).compiled.sccs}
    assert recursive == set(RECURSIVE_SERVED), recursive
    got = {n: _is_tk126_new(parse_schema_ast(s)) for n, s in SERVED.items()
           if n not in recursive}
    # ...and the detector must say so: pin it False on each recursive schema rather than
    # dropping them unchecked.
    assert all(_is_tk126_new(parse_schema_ast(SERVED[n])) is False for n in recursive)
    assert got.pop('C_cross') is False
    assert got and all(got.values()), got


# Provenance (2026-10-08, TK127 review follow-up of TK126). Before the 'folder-only' body
# the deterministic sweep drew 0 TK126-new schemas in 180 (and 0 in 3000 seeded draws,
# the reviewer's census), so the multi-seed fuzz sweep -- the gate's check for an algorithm
# change -- never exercised TK126. Cause: every tupleset body admitted `doc`, the type that
# owns every boolean relation, so the container was always tainted. Measured after:
# 9 of 180 (all 9 on the 27 folder-only draws), and 242 in the 3000-draw census. Floor 5,
# set below the measurement like the four-way floor.
_TK126_NEW_FLOOR = 5


def test_schema_asts_draws_the_tk126_cell():
    """The generated-schema campaign DRAWS the shapes TK126 newly serves (a TTU whose
    tupleset admits only types where the target is PLAIN, while a same-named relation is
    boolean on another type), so the ParityMachine and the multi-seed fuzz sweep drive
    them 4-way rather than relying on eight hand-written schemas.

    RED FIRST (2026-10-08, written before the 'folder-only' body existed, placeholder
    floor 1), literal::

        AssertionError: only 0/180 generated schemas are TK126-new (floor 1); the campaign
        no longer draws the shape TK126 serves
        1 failed, 1 passed, 30 deselected in 0.52s

    SABOTAGE on the fixed generator (``.scratch/tk127-2026-10-08/fix-tk127-sab-gen.py``,
    anchor asserted, sha256-restored; this test + the whole-grammar + four-way tests):

    * S1, the 'folder-only' entry deleted: ``1 failed, 2 passed`` --
      ``AssertionError: only 0/180 generated schemas are TK126-new (floor 5)``. The
      whole-grammar test stays green: its expectation is derived from the table.
    * S2, folder declares only ``r0`` again (the pre-existing folder branch reused):
      ``2 failed, 1 passed`` -- ``ValueError: doc#r2: 'r1' from 'parent' is an
      undeclared relation on every tupleset type ['folder']`` (ASK-1), here and in the
      four-way rate test.
    """
    hits = sum(_is_tk126_new(ast) for ast in _sweep_schema_asts())
    assert hits >= _TK126_NEW_FLOOR, (
        f'only {hits}/{_SWEEP_N * len(_SWEEP_SEEDS)} generated schemas are TK126-new '
        f'(floor {_TK126_NEW_FLOOR}); the campaign no longer draws the shape TK126 serves')


def _is_tk175_shape(ast) -> bool:
    """True when ``ast`` carries TK175's shape: a tupleset admitting ``doc`` itself (so a
    self-parent is writable), a relation ``a: ref but not (ref from parent)`` with ``ref``
    TAINTED, and a plain ``a from parent`` over it. Detector for the TK180 floor below."""
    from zanzibar.schema import compute_taint
    if 'doc' not in _restriction_types(ast[('doc', 'parent')]):
        return False
    tainted = compute_taint(ast)
    for (otype, rel), e in ast.items():
        if (otype == 'doc' and isinstance(e, Exclusion) and isinstance(e.base, Computed)
                and e.subtract == TTU(e.base.relation, 'parent')
                and ('doc', e.base.relation) in tainted
                and TTU(rel, 'parent') in ast.values()):
            return True
    return False


# Provenance (2026-10-30, TK180). Before the self-reference motif the deterministic sweep
# drew 0 of 180 schemas with TK175's shape (``_is_tk175_shape``), and the gate met TK175
# once, on a lucky draw. Measured after: 13 of 180. Floor 6, set below the measurement
# like the floors above. The same sweep, re-measured: 157/180 = 87 % four-way (floor 60 %),
# 16 TK126-new (floor 5), every tupleset body drawn (plain 35, union 36, multitype 36,
# folder-only 25, wildcard 26, multitype-wildcard 22).
_TK175_SHAPE_FLOOR = 6


def test_schema_asts_draws_the_self_reference_motif():
    """The generated-schema campaign DRAWS TK175's shape (TK180), so the ParityMachine,
    the graph-only properties and the multi-seed fuzz sweep meet self-references on a
    boolean-around-a-``from`` schema routinely instead of by luck.

    Detector control: ``tests/test_tk175_self_parent_node_recreate.py::SCHEMA`` is
    flagged, and the same schema with ``r0: [user]`` (untainted ``ref``) is not -- both
    asserted below.

    SABOTAGE (2026-10-30): ``self_ref_motif=None`` -> ``False`` in ``_sweep_schema_asts``
    (the sweep measures the pre-TK180 distribution again), ``1 failed, 4 passed``::

        AssertionError: only 0/180 generated schemas carry the TK175 self-reference
        shape (floor 6); the campaign no longer draws it
    """
    from tests.test_tk175_self_parent_node_recreate import SCHEMA
    assert _is_tk175_shape(parse_schema_ast(SCHEMA))
    assert not _is_tk175_shape(parse_schema_ast(
        SCHEMA.replace('define r0: [user] and [user]', 'define r0: [user]')))
    hits = sum(_is_tk175_shape(ast) for ast in _sweep_schema_asts())
    assert hits >= _TK175_SHAPE_FLOOR, (
        f'only {hits}/{_SWEEP_N * len(_SWEEP_SEEDS)} generated schemas carry the TK175 '
        f'self-reference shape (floor {_TK175_SHAPE_FLOOR}); the campaign no longer draws it')


# ---------------------------------------------------------------------------
# Parser round-trip on generated schemas
# ---------------------------------------------------------------------------

@given(ast=schema_asts())
def test_parser_round_trip_generated(ast):
    # usersets ON by default now -- fuzzes the unparser/parser round-trip of concrete
    # userset restrictions (G2) alongside everything else.
    assert parse_schema_ast(unparse_schema_ast(ast)) == ast


# ---------------------------------------------------------------------------
# Metamorphic schema pairs (§9): identical tuple sequences, equal grids
# ---------------------------------------------------------------------------

_PAIR_BASE = '''
type user
type doc
  relations
    define a: [user, user:*]
    define b: [user]
    define c: [user]
'''

METAMORPHIC_PAIRS = [
    # A ∖ B  ≡  A ∖ (A ∧ B)
    (_PAIR_BASE + '    define lhs: a but not b\n',
     _PAIR_BASE + '    define lhs: a but not (a and b)\n'),
    # (A ∪ B) ∖ C  ≡  (A ∖ C) ∪ (B ∖ C)
    (_PAIR_BASE + '    define lhs: (a or b) but not c\n',
     _PAIR_BASE + '    define lhs: (a but not c) or (b but not c)\n'),
    # De Morgan over a declared-star base: A ∖ (B ∪ C)  ≡  (A ∖ B) ∧ (A ∖ C)
    (_PAIR_BASE + '    define lhs: a but not (b or c)\n',
     _PAIR_BASE + '    define lhs: (a but not b) and (a but not c)\n'),
]

_PAIR_POOL = sorted(set(
    (('...', 'user', sn, rel, 'doc', on))
    for rel in ('a', 'b', 'c')
    for sn in USERS + ['*']
    for on in DOCS
) - {('...', 'user', '*', 'b', 'doc', 'd1'), ('...', 'user', '*', 'b', 'doc', 'd2'),
     ('...', 'user', '*', 'c', 'doc', 'd1'), ('...', 'user', '*', 'c', 'doc', 'd2')})


@pytest.mark.parametrize('pair', range(len(METAMORPHIC_PAIRS)))
@given(ops=st.lists(st.sampled_from(_PAIR_POOL), min_size=1, max_size=8, unique=True))
def test_metamorphic_pairs(pair, ops):
    left_schema, right_schema = METAMORPHIC_PAIRS[pair]
    left, right = ParityEngine(left_schema), ParityEngine(right_schema)
    try:
        for raw in ops:
            a, b = left.add_tuple(*raw), right.add_tuple(*raw)
            assert a == b, f'accept/reject differs between pair stores on {raw}'
        for sn in USERS + ['ghost', '*']:
            for on in DOCS + ['ghostD']:
                q = ('...', 'user', sn, 'lhs', 'doc', on)
                assert left.check(*q) == right.check(*q), q
    finally:
        left.close()
        right.close()


# ---------------------------------------------------------------------------
# Add-then-remove restores the exact row multiset; permutation invariance;
# replay-from-zero (all on generated schemas, graph backend w/ processor)
# ---------------------------------------------------------------------------

def _residues_by_name(session, widx):
    import json
    from sqlmodel import select
    from zanzibar.graphindex.models import Residue
    out = {}
    for r in session.exec(select(Residue)).all():
        node = widx._node_by_id(r.object_node_id)
        neg = frozenset((n.predicate, n.type, n.name)
                        for n in (widx._node_by_id(i) for i in json.loads(r.neg))
                        if n is not None)
        out[(node.type, node.name, r.relation)] = (r.stars, neg)
    return out


def _state(session, widx):
    return snapshot_rows(session, widx.idx.store_id), _residues_by_name(session, widx)


def _build_in_fragment(schema):
    """``tests.test_processor.build`` for a GENERATED schema, refusing to swallow anything
    but a recorded decision-15 / tupleset-scope rejection.

    These three properties are graph-only (they compare the graph against ITSELF), so
    there is no 3-way fallback: an out-of-fragment draw has to be filtered. Filtering is
    the exact move that hides coverage, so the rejection is first asserted to be a
    recorded family (never a bare compile bug), and
    ``test_schema_asts_four_way_rate`` floors how often the filter may fire."""
    try:
        return build(schema)
    except UnsupportedByGraphIndex as e:
        _assert_recorded_scope_rejection(str(e), f'generated schema\n{schema}')
        assume(False)


def _bitmap_after(schema, writes, refused):
    """A bitmap store that was given ``writes``, of which it refused ``refused``."""
    side = _BitmapSide(schema, frozenset())
    assert {raw for raw in writes if not side.apply(raw, 'add')} == set(refused)
    side.post_op()
    return side


def _bitmap_rows(side):
    """What a removal must give back: every bitmap row to the byte, the entities still mentioned
    and the digest of the tuple set. A name nobody mentions any more keeps its row, by design."""
    ent = BmEntity.__table__
    rows = [sorted(map(tuple, side.session.execute(q))) for q in (
        select(BmSubj.__table__), select(BmObj.__table__), select(BmStore.fingerprint),
        select(ent.c.type, ent.c.name, ent.c.ordinal, ent.c.mentions).where(ent.c.mentions > 0))]
    side.session.rollback()
    return rows


def _assert_bitmap_add_then_remove(ast, base, applied, extra, accepted):
    """Sabotage (2026-12-24, ``BitmapStore.verify`` OFF, ``-x --hypothesis-seed=1``), both red in
    ``test_add_then_remove_restores_row_multiset`` at the last comparison here:

    * a removal leaves the object side's bit: ``assert ([[], [('bm',..., False, ...]) == ([[], [],
      [('..., False, ...])``;
    * a removal does not count the mention down: ``assert ([[], [], [('..., False, ...]) == ([[],
      [], [('..., False, ...])``.

    And ``rebuild`` losing the star flags is red in ``BoolStarBridgeParityMachine``: ``check parity
    broken after add ('...', 'folder', '*', 'parent', 'folder', 'y'): q=('...', 'folder',
    'zz-ghost', 'parent', 'folder', 'x') bitmap:roaring check_many=False oracle=True``."""
    side = _bitmap_after(unparse_schema_ast(ast), base, set(base) - set(applied))
    grid = _grid(ast)
    before = _bitmap_rows(side), side.check_many(grid)
    assert side.apply(extra, 'add') is accepted
    if accepted:
        side.post_op()
        assert side.apply(extra, 'remove')
        side.post_op()
    assert (_bitmap_rows(side), side.check_many(grid)) == before
    side.close()


@given(ast=schema_asts(), data=st.data())
def test_add_then_remove_restores_row_multiset(ast, data):
    pool = _op_pool(ast)
    assume(pool)
    schema = unparse_schema_ast(ast)
    session, widx, proc, write = _build_in_fragment(schema)
    base = data.draw(st.lists(pool_ops(pool), max_size=5, unique=True))
    applied = []
    for raw in base:
        try:
            write('add', raw)
            applied.append(raw)
        except AdmissionRejected:
            session.rollback()
    extra = data.draw(pool_ops(pool))
    assume(extra not in applied)

    before = _state(session, widx)
    try:
        write('add', extra)
    except AdmissionRejected:
        session.rollback()
        _assert_bitmap_add_then_remove(ast, base, applied, extra, False)
        assume(False)                      # rejected op: nothing to round-trip
    _assert_bitmap_add_then_remove(ast, base, applied, extra, True)
    write('remove', extra)
    assert _state(session, widx) == before
    proc.audit_fixpoint()
    session.close()


@given(ast=schema_asts(self_ref_motif=True), data=st.data())
def test_self_reference_add_then_remove_restores_row_multiset(ast, data):
    """TK180: add-then-remove of a SELF-REFERENCE (subject entity == object entity, e.g.
    ``doc:d1 parent doc:d1``) over a state already holding tuples on that same object,
    on a schema carrying the self-reference motif (a tupleset admitting its own type, a
    boolean around a ``from``, and a ``from`` over that boolean -- ``_self_ref_motif``).
    ``test_add_then_remove_restores_row_multiset`` covers the same property over the
    whole distribution; this one spends its budget where TK175 lived.

    PROOF (2026-10-30, ``ci`` profile, the TK175 guard ``if self.session.deleted:
    self.session.flush()`` in ``src/zanzibar/graphindex/core.py::ReachabilityIndex.node``
    removed on disk and restored byte-for-byte by a script, sha256 checked), this test
    alone, ``-k self_reference_add_then_remove``:

    * guard present, ``--hypothesis-seed=1`` / ``2`` / ``3``: ``1 passed, 33 deselected``
      (1.85s / 2.37s / 2.24s);
    * guard removed, ``--hypothesis-seed=1`` .. ``6``: ``1 failed, 33 deselected`` every
      time (3.6s - 6.7s), each with::

        sqlalchemy.exc.IntegrityError: (sqlite3.IntegrityError) UNIQUE constraint failed:
        zanzibar_node.store_id, zanzibar_node.predicate, zanzibar_node.type,
        zanzibar_node.name, zanzibar_node.wildcard
        [parameters: ('test', 'r1', 'doc', 'd1', '', 0, 0)]

      shrunk (seed 1) to TK175's own schema -- ``parent: [doc]``, ``r0: [user] and
      [user]``, ``r1: r0 but not (r0 from parent)``, ``r2: r1 from parent`` -- with
      ``Draw 1: ('...', 'doc', 'd1', 'parent', 'doc', 'd1')`` and both ``r0`` grants on
      ``doc:d1`` kept.

    Before TK180 neither this test nor the motif existed, and the pool bias alone (no
    motif) found TK175 on 1 of seeds 1-6 across the four graph-only/stateful properties
    (in-memory sabotage, exploration). Two traps met on the way, both fixed above: an
    ``intrange(0, 2) > 0`` weight and a keep-on-``True`` boolean INVERT under hypothesis
    (its simplest value is the low end / ``False``); with them the drafts crashed in ~5-13 %
    of examples (probe, 200 examples) and found TK175 on only 4 of seeds 1-8.
    """
    pool = _op_pool(ast)
    refs = _self_refs(pool)
    assume(refs)
    schema = unparse_schema_ast(ast)
    session, widx, proc, write = _build_in_fragment(schema)
    extra = data.draw(st.sampled_from(refs))
    # The grants on the self-reference's OWN object, each kept or not: TK175 needed a
    # member there FIRST (so the boolean's node exists), which the self-reference then
    # collects and re-interns. A ``lists(sampled_from(pool))`` base names the one grant
    # on the one relation the motif reads in ~1 example of 20 (measured below).
    grants = [raw for raw in pool if raw[4:] == extra[4:] and raw[1] == 'user']
    base = [raw for raw in grants if not data.draw(st.booleans())]   # simplest = keep
    base += data.draw(st.lists(pool_ops(pool), max_size=3, unique=True))
    applied = []
    for raw in base:
        if raw == extra:
            continue
        try:
            write('add', raw)
            applied.append(raw)
        except AdmissionRejected:
            session.rollback()

    before = _state(session, widx)
    try:
        write('add', extra)
    except AdmissionRejected:
        session.rollback()
        _assert_bitmap_add_then_remove(ast, [r for r in base if r != extra], applied, extra, False)
        assume(False)                      # rejected op: nothing to round-trip
    _assert_bitmap_add_then_remove(ast, [r for r in base if r != extra], applied, extra, True)
    write('remove', extra)
    assert _state(session, widx) == before
    proc.audit_fixpoint()
    session.close()


@given(ast=schema_asts(), data=st.data())
def test_permutation_invariance(ast, data):
    pool = _op_pool(ast)
    assume(pool)
    ops = data.draw(st.lists(pool_ops(pool), min_size=2, max_size=6, unique=True))
    perm = data.draw(st.permutations(ops))
    schema = unparse_schema_ast(ast)

    states = []
    for sequence in (ops, perm):
        session, widx, proc, write = _build_in_fragment(schema)
        rejected = set()
        for raw in sequence:
            try:
                write('add', raw)
            except AdmissionRejected:
                session.rollback()
                rejected.add(raw)
        states.append((_state(session, widx), frozenset(rejected)))
        proc.audit_fixpoint()
        session.close()
    grid = _grid(ast)
    answers = []
    for sequence, state in zip((ops, perm), states, strict=True):
        side = _bitmap_after(schema, sequence, state[1])
        answers.append(side.check_many(grid))
        side.close()
    # commuting op sets: if both orders accepted the same subset, states must match
    assume(states[0][1] == states[1][1])
    assert states[0][0] == states[1][0]
    assert answers[0] == answers[1]


# Draws include the G2 concrete-userset leaf (usersets ON by default): a derived object node
# can double as a self-referential userset SUBJECT node. That once caused an ANSWER-BENIGN
# single-node implicit-flag drift between the live cascade and the bulk replay-from-zero;
# FIXED 2026-07-17 by the state-functional implicit-flag canonicalization (promote-on-record /
# demote-on-release), so the two builds now converge EXACTLY. Pinned deterministically by
# ``test_pderived_userset_self_ref_cascade_replay_drift`` below.
def _replay_stores(schema, accepted):
    """The two from-zero rebuilds of one accepted op sequence: raw leaf writes with NO
    cascade, then (a) ONE ``run_cascade(0)`` over the whole outbox, or (b) ``backfill()``
    (the bootstrap / repair path, TK-312: SCC-aware). Returns ``[(name, session, widx)]``;
    each store has been audited (I9) before it is returned."""
    from zanzibar.schema import Entity, RelationalTriple
    from tests.wildcard_helpers import make_wildcard_index
    rs = parse_openfga_schema(schema)
    out = []
    for name in ('cascade', 'backfill'):
        session, widx = make_wildcard_index(rs.schema_info, store_id='test')
        for raw in accepted:
            sp = Ellipsis if raw[0] == '...' else raw[0]
            triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
            for d in rs.apply(triple):
                widx.add_tuple('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                               d.subject.type, d.subject.name,
                               d.relation, d.object.type, d.object.name)
        proc = DeltaProcessor(widx, rs.compiled)
        if name == 'cascade':
            proc.run_cascade(0)
        else:
            proc.backfill()
        session.commit()
        proc.audit_fixpoint()
        out.append((name, session, widx))
    return out


@given(ast=schema_asts(), data=st.data())
def test_cascade_replay_from_zero(ast, data):
    """Raw leaf writes with NO cascade, then one cascade over the whole outbox -- or one
    ``backfill()`` (TK-312) -- equals the live store that cascaded after every op (§9
    replay)."""
    pool = _op_pool(ast)
    assume(pool)
    ops = data.draw(st.lists(pool_ops(pool), min_size=1, max_size=6, unique=True))
    schema = unparse_schema_ast(ast)

    live_session, live_widx, live_proc, live_write = _build_in_fragment(schema)
    accepted = []
    for raw in ops:
        try:
            live_write('add', raw)
            accepted.append(raw)
        except AdmissionRejected:
            live_session.rollback()

    live_state = _state(live_session, live_widx)
    for name, session, widx in _replay_stores(schema, accepted):
        assert live_state == _state(session, widx), f'{name} replay diverged from the live store'
        session.close()
    live_session.close()


# REGRESSION PIN (2026-07-17): the promote-on-record fix (processor _reconcile step 2d +
# bulk_backfill mirror) makes the implicit flag state-functional, so live cascade and bulk
# replay now converge exactly. Was a strict xfail (deviations 2026-07-17 sub-entry); flipped
# when the fix landed.
def test_pderived_userset_self_ref_cascade_replay_drift():
    """MINIMAL repro of the drift that ``test_cascade_replay_from_zero`` excludes usersets
    to dodge. Schema: a derived ``r0`` (intersection), ``r1`` with a CONCRETE userset over
    r0 (``[doc#r0]``), and a TTU ``r4: r0 from parent``. Writes: a self-referential parent
    ``doc:d1 parent doc:d1`` and the userset tuple ``doc:d1#r0 r1 doc:d1``.

    Node ``(r0, doc, d1)`` is BOTH r0's derived-public node AND the userset subject
    ``doc:d1#r0``. Before the fix, the live cascade's transient r0 edge promoted it to
    ``implicit=False`` ("explicit is sticky", core.py) while bulk replay-from-zero interned
    it fresh at the default ``implicit=True`` -- an answer-benign one-flag canonical drift.
    The promote-on-record fix (both paths now pin every userset-shaped RECORDED subject
    explicit) makes the flag state-functional, so the two builds converge EXACTLY. This
    pins that convergence (state equality below) plus the standing answer-benignity."""
    from zanzibar.schema import Entity, RelationalTriple
    from tests.wildcard_helpers import make_wildcard_index
    from tests.oracle import Oracle, OracleTuple
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define parent: [doc]\n'
              '    define r0: [user] and [user]\n'
              '    define r1: [user] or [doc#r0]\n'
              '    define r4: r0 from parent\n')
    writes = [('...', 'doc', 'd1', 'parent', 'doc', 'd1'),
              ('r0', 'doc', 'd1', 'r1', 'doc', 'd1')]

    live_session, live_widx, live_proc, live_write = build(schema)
    for raw in writes:
        try:
            live_write('add', raw)
        except AdmissionRejected:
            live_session.rollback()

    rs = parse_openfga_schema(schema)
    bulk_session, bulk_widx = make_wildcard_index(rs.schema_info, store_id='test')
    for raw in writes:
        sp = Ellipsis if raw[0] == '...' else raw[0]
        triple = RelationalTriple(Entity(raw[1], raw[2]), raw[3], Entity(raw[4], raw[5]), sp)
        for d in rs.apply(triple):
            bulk_widx.add_tuple('...' if d.subject_predicate is Ellipsis else d.subject_predicate,
                                d.subject.type, d.subject.name,
                                d.relation, d.object.type, d.object.name)
    bulk_proc = DeltaProcessor(bulk_widx, rs.compiled)
    bulk_proc.run_cascade(0)
    bulk_session.commit()
    bulk_proc.audit_fixpoint()

    # ANSWER-BENIGNITY (these hold): every check agrees with the oracle on BOTH builds.
    oracle = Oracle(schema, [OracleTuple(*r) for r in writes])
    grid = _grid({k: None for k in (('doc', 'parent'), ('doc', 'r0'),
                                    ('doc', 'r1'), ('doc', 'r4'))})
    for q in grid:
        assert live_widx.check(*q) == oracle.check(*q)
        assert bulk_widx.check(*q) == oracle.check(*q)

    # Canonical STATE now converges exactly (the fix: promote-on-record).
    try:
        assert _state(live_session, live_widx) == _state(bulk_session, bulk_widx)
    finally:
        live_session.close()
        bulk_session.close()


# ---------------------------------------------------------------------------
# Cyclic boolean schemas are refused at compile (§9)
# ---------------------------------------------------------------------------

#: TK-312 (2026-12-08): recursion through the BASE of a `but not` is positive and now COMPILES
#: (it was the first entry of the refused list); only a cycle the parser refuses stays here.
_POSITIVE_RECURSIVE_SCHEMA = '''
type user
type doc
  relations
    define parent: [doc]
    define blocked: [user]
    define viewer: ([user] or viewer from parent) but not blocked
'''

_CYCLIC_SCHEMAS = [
    '''
type user
type doc
  relations
    define b: [user]
    define x: y but not b
    define y: x or [user]
''',
]


@pytest.mark.parametrize('schema', _CYCLIC_SCHEMAS)
def test_cyclic_boolean_schema_refused(schema):
    with pytest.raises(ValueError, match='cycle'):
        parse_openfga_schema(schema)


def test_positive_recursive_boolean_schema_compiles_since_tk312():
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        rs = parse_openfga_schema(_POSITIVE_RECURSIVE_SCHEMA)
    assert rs.compiled.sccs == ((('doc', 'viewer'),),)


# ---------------------------------------------------------------------------
# TK-312 step 5: POSITIVE-RECURSIVE schemas, generated and driven (2026-12-08)
#
# ``schema_asts`` references only EARLIER relations, so it can never draw a derived relation
# that depends on itself. Until TK-312 that was the point (the compiler refused the shape and
# ``_SCOPE_REJECTION_FAMILIES`` carried 'cycle' to excuse the drop); now the graph index
# solves such a relation as a least fixpoint, so the shape needs its OWN generator, and a
# graph drop for it is a failure. The family: the Confluence "view from parent" motif,
#     view: (entry or view from parent [or view from parent2]) and ok       (shape 'and')
#     view: entry or (view from parent and ok)                              (shape 'inner')
# optionally a two-relation SCC (``a`` through ``b from parent``, ``b`` through
# ``a from parent2``), a star-bearing arm (``[user, user:*]`` on entry and / or ok) and a
# negative edge OUT of the SCC (``final: view but not blocked``, which is legal: the
# negation sits in a higher stratum, not inside the loop). Subjects are users, objects are
# docs; every parent tuple, the self-parent and data cycles included, is in the pool.
# ---------------------------------------------------------------------------

_REC_USERS = ['u1', 'u2']
_REC_DOCS = ['d1', 'd2', 'd3']


class _RecSchema(NamedTuple):
    text: str
    rels: tuple          # the derived relations a query may name
    pool: tuple          # schema-valid raw tuples
    parents: tuple       # the raw parent / parent2 tuples (data-cycle material)
    flavour: str         # for failure messages


def _rec_schema(shape: str, mutual: bool, second: bool, star_entry: bool, star_ok: bool,
                negate: bool) -> _RecSchema:
    second = second or mutual           # the mutual SCC needs its second link
    ent = '[user, user:*]' if star_entry else '[user]'
    okr = '[user, user:*]' if star_ok else '[user]'
    lines = ['type user', 'type doc', '  relations', '    define parent: [doc]']
    if second:
        lines.append('    define parent2: [doc]')
    lines += [f'    define entry: {ent}', f'    define ok: {okr}']
    if negate:
        lines.append('    define blocked: [user]')
    if mutual:
        body_a = '(entry or b from parent) and ok' if shape == 'and' else 'entry or (b from parent and ok)'
        body_b = '(entry or a from parent2) and ok' if shape == 'and' else 'entry or (a from parent2 and ok)'
        lines += [f'    define a: {body_a}', f'    define b: {body_b}']
        rels = ['a', 'b']
        top = 'a'
    else:
        arms = 'view from parent' + (' or view from parent2' if second else '')
        body = f'(entry or {arms}) and ok' if shape == 'and' else f'entry or (({arms}) and ok)'
        lines.append(f'    define view: {body}')
        rels = ['view']
        top = 'view'
    if negate:
        lines.append(f'    define final: {top} but not blocked')
        rels.append('final')
    users = _REC_USERS + ['*']
    pool, parents = [], []
    for rel, star in (('entry', star_entry), ('ok', star_ok), ('blocked', False)):
        if rel == 'blocked' and not negate:
            continue
        for u in (users if star else _REC_USERS):
            for d in _REC_DOCS:
                pool.append(('...', 'user', u, rel, 'doc', d))
    for link in (['parent', 'parent2'] if second else ['parent']):
        for child in _REC_DOCS:
            for par in _REC_DOCS:
                t = ('...', 'doc', par, link, 'doc', child)
                pool.append(t)
                parents.append(t)
    flavour = (f'shape={shape} mutual={mutual} second={second} star_entry={star_entry} '
               f'star_ok={star_ok} negate={negate}')
    return _RecSchema('\n'.join(lines) + '\n', tuple(rels), tuple(pool), tuple(parents), flavour)


@st.composite
def recursive_schemas(draw) -> _RecSchema:
    """A positive-recursive boolean schema (see the section header). ``shape`` and the
    simplest-first booleans lead, so a shrink heads for the plain Confluence motif."""
    return _rec_schema(
        shape=draw(st.sampled_from(('and', 'inner'))),
        mutual=draw(st.booleans()),
        second=draw(st.booleans()),
        star_entry=draw(st.booleans()),
        star_ok=draw(st.booleans()),
        negate=draw(st.booleans()))


def _rec_ops(rs: _RecSchema):
    """One op from the recursive pool; the parent tuples (self-parent and data cycles) are
    oversampled the way ``pool_ops`` oversamples self-references."""
    return st.one_of(st.sampled_from(rs.pool), st.sampled_from(rs.parents))


def _rec_grid(rs: _RecSchema):
    return [('...', 'user', u, rel, 'doc', d)
            for u in _REC_USERS for rel in rs.rels for d in _REC_DOCS]


def test_recursive_schema_family_compiles_four_way():
    """Every flavour of the generator's family compiles AND keeps the graph index in the
    matrix (the generator's promise, asserted exhaustively over its finite domain)."""
    import itertools
    seen_scc = 0
    for shape, mutual, second, se, so, neg in itertools.product(
            ('and', 'inner'), (False, True), (False, True), (False, True), (False, True),
            (False, True)):
        rs = _rec_schema(shape, mutual, second, se, so, neg)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            compiled = parse_openfga_schema(rs.text)
        assert compiled.compiled.sccs, f'{rs.flavour}: no recursive SCC compiled\n{rs.text}'
        seen_scc += 1
        pe = ParityEngine(rs.text, grid_cap=20)
        try:
            assert pe.graph is not None, f'{rs.flavour}: graph dropped: {pe.graph_drop_reason}'
        finally:
            pe.close()
    assert seen_scc == 64


def test_cycle_is_not_a_recorded_scope_rejection():
    """The instrument pin for TK-312 step 5: a graph drop that names a derived-dependency
    cycle is NOT one of the recorded scope families any more."""
    with pytest.raises(AssertionError, match='UNRECOGNISED'):
        _assert_recorded_scope_rejection(
            'CyclicDerivedDependency: derived relations form a dependency cycle through '
            '`but not`: [...]', 'synthetic')


def test_sabotage_readding_a_stratify_refusal_fails_the_scope_check(monkeypatch):
    """TK-312 sabotage 3, hypothesis half. Re-add the removed refusal (``_stratify`` raises
    ``CyclicDerivedDependency`` for ANY recursive SCC) and a generated positive-recursive
    schema must make the graph drop, and ``_assert_recorded_scope_rejection`` must go RED
    on that drop (its message: 'UNRECOGNISED reason'). The control, in the same test, is
    the honest tree: the same schema keeps the graph side and ``pe.graph_drop_reason`` is
    ``None``.

    LITERAL OBSERVED OUTPUT (2026-12-08, a pytest plugin patching ``boolean._stratify`` to
    raise on any recursive SCC, i.e. the old refusal re-added): control (honest tree) 6
    passed, rc 0; sabotaged ``4 failed, 2 passed``, red:
    ``test_recursive_schema_family_compiles_four_way``,
    ``test_recursive_cascade_replay_from_zero_and_backfill``,
    ``TestRecursiveParityMachine::runTest`` (setup assertion, ``UNRECOGNISED reason``
    from ``_assert_recorded_scope_rejection``) and
    ``test_positive_recursive_boolean_schema_compiles_since_tk312``.
    A ``backfill()`` that skips SCC solving: ``test_cascade_replay_from_zero`` and
    ``test_recursive_cascade_replay_from_zero_and_backfill`` red (``CascadeNotRun``, 2
    failed, 4 passed). HONEST LIMIT: ``_clear_derived_key`` made a no-op stayed GREEN at the
    ``ci`` profile (6 passed; the ``deep`` profile did not finish in 10 min), so the stateful
    machine does NOT own that sabotage: ``tests/test_tk312_scc_solve.py`` and
    ``tests/test_tk312_scc_cascade.py::test_data_cycle_world`` do.
    (``test_tk312_stratify.py`` holds the other half.)"""
    import zanzibar.schema.boolean as boolean_mod
    rs = _rec_schema('and', False, False, False, False, False)
    pe = ParityEngine(rs.text, grid_cap=20)
    assert pe.graph is not None and pe.graph_drop_reason is None          # control
    pe.close()

    real = boolean_mod._stratify

    def refusing(plans):
        strata, sccs = real(plans)
        if sccs:
            raise CyclicDerivedDependency(f'derived relations form a dependency cycle: {sccs}')
        return strata, sccs

    monkeypatch.setattr(boolean_mod, '_stratify', refusing)
    # Since TK-320 (DEC-29) a graph refusal is no longer a 3-way DROP the matrix tolerates:
    # every backend refuses the schema, so ParityEngine raises it (stronger than the
    # 'UNRECOGNISED' red this test used to demand, and that red is still pinned below).
    with pytest.raises(CyclicDerivedDependency) as ei:
        ParityEngine(rs.text, grid_cap=20)
    with pytest.raises(AssertionError, match='UNRECOGNISED'):
        _assert_recorded_scope_rejection(f'{type(ei.value).__name__}: {ei.value}', rs.flavour)


@given(rs=recursive_schemas(), data=st.data())
def test_recursive_cascade_replay_from_zero_and_backfill(rs, data):
    """Positive-recursive schemas: the live store (cascade after every op, data cycles and
    self-parents included) equals both from-zero rebuilds, one ``run_cascade(0)`` over the
    whole outbox and ``backfill()``, row for row, and each rebuild passes the I9 audit
    (``audit_fixpoint`` re-solves an SCC from scratch, so a self-supporting cycle fails)."""
    ops = data.draw(st.lists(_rec_ops(rs), min_size=1, max_size=8, unique=True))
    session, widx, proc, write = build(rs.text)
    accepted = []
    for raw in ops:
        try:
            write('add', raw)
            accepted.append(raw)
        except AdmissionRejected:
            session.rollback()
    state = _state(session, widx)
    for name, s2, w2 in _replay_stores(rs.text, accepted):
        assert state == _state(s2, w2), f'{name} replay diverged: {rs.flavour}'
        s2.close()
    proc.audit_fixpoint()
    session.close()


class RecursiveParityMachine(RuleBasedStateMachine):
    """``ParityMachine`` for the positive-recursive family: every accepted op runs 4-way
    unanimity, I12, full-grid oracle parity, paranoia and the I9 audit (ParityEngine), and
    the rules walk the shapes the cascade must get right: adding parent tuples (the
    self-parent and 2- and 3-cycles included), restriction (``ok``) and entry tuples,
    removing ANY live tuple (an entry inside a data cycle is the over-delete case: nobody
    may stay a member because the cycle supports itself), and RE-ADDING a removed tuple of
    each kind. Setup refuses to fuzz 3-way: a graph drop is checked as a recorded scope
    family and then, because no family covers a recursive schema, fails outright."""

    @initialize(rs=recursive_schemas())
    def setup(self, rs):
        self.rs = rs
        self.grid = _rec_grid(rs)
        self.pe = ParityEngine(rs.text, grid_cap=150)
        if self.pe.graph is None:
            _assert_recorded_scope_rejection(self.pe.graph_drop_reason,
                                             f'recursive schema\n{rs.text}')
        assert self.pe.graph is not None, (
            f'{rs.flavour}: the graph index dropped a positive-recursive schema: '
            f'{self.pe.graph_drop_reason}')
        self.live: list = []
        self.removed: list = []

    def _add(self, raw):
        if self.pe.add_tuple(*raw):
            self.live.append(raw)
            if raw in self.removed:
                self.removed.remove(raw)

    @rule(data=st.data())
    def add(self, data):
        self._add(data.draw(_rec_ops(self.rs)))

    @rule(data=st.data())
    def add_parent(self, data):
        self._add(data.draw(st.sampled_from(self.rs.parents)))

    @rule(data=st.data())
    def add_self_parent(self, data):
        selfs = [t for t in self.rs.parents if t[2] == t[5]]
        self._add(data.draw(st.sampled_from(selfs)))

    @rule(data=st.data())
    def add_restriction_or_entry(self, data):
        plain = [t for t in self.rs.pool if t not in self.rs.parents]
        self._add(data.draw(st.sampled_from(plain)))

    @rule(data=st.data())
    def remove(self, data):
        if not self.live:
            return
        raw = data.draw(st.sampled_from(sorted(set(self.live))))
        if self.pe.remove_tuple(*raw):
            self.live.remove(raw)
            self.removed.append(raw)

    @rule(data=st.data())
    def readd(self, data):
        if not self.removed:
            return
        self._add(data.draw(st.sampled_from(sorted(set(self.removed)))))

    @rule(data=st.data())
    def check(self, data):
        self.pe.check(*data.draw(st.sampled_from(self.grid)))

    def teardown(self):
        if hasattr(self, 'pe'):
            self.pe.close()


TestRecursiveParityMachine = RecursiveParityMachine.TestCase


# ---------------------------------------------------------------------------
# Boundary generators (§9): self-referential wildcard tuples, both orientations
# ---------------------------------------------------------------------------

_WC_SCHEMA = '''
type user
type group
  relations
    define member: [user, group#member, group:*#member]
'''


def test_self_referential_wildcard_rejected_with_parity_and_i12():
    """`group:*#member member group:g` closes the w_any bridge loop: both live
    engines must reject identically and leave their rows untouched (I12)."""
    pe = ParityEngine(_WC_SCHEMA)
    pe.add_tuple('...', 'user', 'u1', 'member', 'group', 'g1')
    accepted = pe.add_tuple('member', 'group', '*', 'member', 'group', 'g1')
    assert accepted is False, 'the self-referential wildcard tuple must be rejected'
    assert pe.check('...', 'user', 'u1', 'member', 'group', 'g1') is True
    pe.close()


def test_object_star_self_containment_accepted():
    """`folder:X contains folder:*` (X contains itself) is representable and true,
    with no cycle -- subject-role and object-role are different nodes (§7)."""
    schema = '''
type folder
  relations
    define contains: [folder]
'''
    pe = ParityEngine(schema, object_wildcard_shapes=frozenset({('folder', 'contains')}))
    assert pe.add_tuple('...', 'folder', 'x', 'contains', 'folder', '*') is True
    assert pe.check('...', 'folder', 'x', 'contains', 'folder', 'x') is True
    pe.close()


# ---------------------------------------------------------------------------
# Item 4 (deviations 2026-07-17): targeted deterministic pins, independent of the
# generators, for two paths the blind-spot audit flagged.
# ---------------------------------------------------------------------------

def test_owc_propagates_through_computed_hop():
    """Item 4a: an object-wildcard shape declared on ``w`` propagates through the Computed
    rewrite ``v: w`` onto ``(doc, v)`` -- the type-agnostic wildcard-relation branch of
    ``_expand_object_wildcard_shapes`` the audit flagged. Verified empirically and pinned:
    expansion adds ``(doc, v)`` to ``object_wildcard_shapes``, and an object-star write on
    the SOURCE shape ``w`` (whose rewrite lands a star-object tuple on ``v``) is accepted
    UNANIMOUSLY across backends, with the wildcard grant flowing through ``v: w`` (check
    True on all). It does NOT land in the doubly-bridged intersection -- ``v`` is Computed,
    so there is no writable ``doc:*#v`` restriction -- so it compiles rather than rejecting
    (contrast the reg12 doubly-bridged rejections)."""
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define w: [user, doc]\n'
              '    define v: w\n')
    owc = frozenset({('doc', 'w')})
    rs = parse_openfga_schema(schema, object_wildcard_shapes=owc)
    assert ('doc', 'v') in rs.schema_info.object_wildcard_shapes, \
        'expansion must propagate the OWC shape through the Computed hop onto (doc, v)'
    pe = ParityEngine(schema, object_wildcard_shapes=owc, grid_cap=150)
    try:
        # object-star on the source shape w (accept/reject unanimity asserted internally)
        assert pe.add_tuple('...', 'doc', 'y', 'w', 'doc', '*') is True
        # the wildcard grant flows through v: w onto an arbitrary object (check unanimity)
        assert pe.check('...', 'doc', 'y', 'v', 'doc', 'q') is True
        assert pe.check('...', 'doc', 'y', 'w', 'doc', 'q') is True
        for side in pe.set_sides:
            assert side.se._ghost_hop_fired is False
    finally:
        pe.close()


def test_pderived_userset_add_remove_deterministic_pin():
    """Item 4b: a handwritten boolean schema with a CONCRETE userset ``[doc#p]`` where
    ``p`` is TAINTED (``p: editor but not blocked``). Adding then removing the userset
    tuple ``doc:d1#p q doc:d2`` restores the EXACT row multiset (residues included), the
    grid answers match the oracle while it is present (userset subject and lifted-member
    queries included), and ``audit_fixpoint`` (I9) holds. Drives the PDerivedUserset
    ``upos`` / ``_find_leaf_node`` reconcile path deterministically -- the path with two
    historical CRITICAL bugs found by review not fuzzing (deviations 2026-07-08 D2;
    2026-07-08 review-2 #1)."""
    from tests.oracle import Oracle, OracleTuple
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define blocked: [user]\n'
              '    define editor: [user]\n'
              '    define p: editor but not blocked\n'
              '    define q: [user, doc#p]\n')
    session, widx, proc, write = build(schema)
    write('add', ('...', 'user', 'u1', 'editor', 'doc', 'd1'))    # d1 is a p-member via editor
    before = _state(session, widx)

    write('add', ('p', 'doc', 'd1', 'q', 'doc', 'd2'))            # userset: doc:d1#p is q of d2
    present = [('...', 'user', 'u1', 'editor', 'doc', 'd1'),
               ('p', 'doc', 'd1', 'q', 'doc', 'd2')]
    oracle = Oracle(schema, [OracleTuple(*r) for r in present])
    ast_keys = {('doc', r): None for r in ('blocked', 'editor', 'p', 'q')}
    grid = _grid(ast_keys) + [
        ('p', 'doc', 'd1', 'q', 'doc', 'd2'),                     # userset subject IS a q-member
        ('...', 'user', 'u1', 'q', 'doc', 'd2'),                  # lifted member of the userset
    ]
    for query in grid:
        assert widx.check(*query) == oracle.check(*query), query
    proc.audit_fixpoint()                                          # I9 while present

    write('remove', ('p', 'doc', 'd1', 'q', 'doc', 'd2'))
    assert _state(session, widx) == before, 'add/remove of the userset tuple must restore state'
    proc.audit_fixpoint()                                          # I9 after
    session.close()


def test_graph_remove_node_invariants_and_answers():
    """Item 5 (G5, deviations 2026-07-17): ``WildcardIndex.remove_node`` on a live node --
    the surface with the CRITICAL neighbour-refcount bug (I13, deviations 2026-07-08). The
    set engine has NO node-level removal, so remove_node cannot fan out through ParityEngine
    (no cross-backend equivalent); it is pinned here on the graph surface that exists.
    Removing a pure-subject node (``user:u2``) must (a) keep all wildcard invariants I1-I13
    incl. the refcount==direct-degree check, and (b) leave the check grid equal to an oracle
    rebuilt over exactly the raw tuples NOT incident to the removed node (remove_node ==
    dropping every incident tuple, for a subject-only node)."""
    from tests.parity import _GraphSide
    from tests.wildcard_helpers import assert_wildcard_invariants
    from tests.oracle import Oracle, OracleTuple
    schema = ('type user\n'
              'type group\n'
              '  relations\n'
              '    define member: [user, group#member, group:*#member]\n')
    rs = parse_openfga_schema(schema)
    gs = _GraphSide(rs, paranoia=True)
    tuples = [('...', 'user', 'u1', 'member', 'group', 'g1'),
              ('...', 'user', 'u2', 'member', 'group', 'g1'),
              ('member', 'group', 'g1', 'member', 'group', 'g2')]
    try:
        for t in tuples:
            assert gs.apply(t, 'add') is True
        gs.widx.remove_node('...', 'user', 'u2')
        gs.session.commit()
        assert_wildcard_invariants(gs.widx)                       # I1..I13 (incl. refcount)
        remaining = [t for t in tuples
                     if not (t[0] == '...' and t[1] == 'user' and t[2] == 'u2')]
        oracle = Oracle(schema, [OracleTuple(*r) for r in remaining])
        for u in ('u1', 'u2'):
            for g in ('g1', 'g2'):
                q = ('...', 'user', u, 'member', 'group', g)
                assert gs.widx.check(*q) == oracle.check(*q), q
    finally:
        gs.close()


# ---------------------------------------------------------------------------
# Stateful: weighted ops against a ParityEngine over a generated schema (§9)
# ---------------------------------------------------------------------------

class ParityMachine(RuleBasedStateMachine):
    """Every accepted op already runs 4-way unanimity, I12, full-grid oracle parity,
    per-commit paranoia (I1-I7, I10, §8.3), and the graph's I9 audit -- the rules
    just drive the walk.

    Draws include the G2 concrete-userset leaf (usersets ON by default; deviations
    2026-07-17). ParityEngine's grid derives subjects from Direct restrictions, so the
    `[doc#r_k]` leaf makes it CHECK userset-shaped subjects (`doc:X#r_k`) against every
    derived relation -- the X4/D2/upos userset-subject-through-derived family. Those graph
    ★ 2026-08-10: the tupleset of every generated TTU is now DRAWN (item (c)), not pinned
    to ``parent: [doc]``. That change alone makes this machine find a live divergence it
    could not previously express at ANY budget -- observed at ``--hypothesis-seed=53``,
    ``ci`` profile, on a ONE-write walk:

        AssertionError: check parity broken after add ('...','doc','d1','parent','doc','d1'):
            q=('r0','doc','d1','r1','doc','d1') graph=False oracle=True
        state.setup(ast={('doc','parent'): Exclusion(Direct([folder]), Direct([doc])),
                         ('doc','r0'): Direct([user]),
                         ('doc','r1'): Union((TTU('r0','parent'), Direct([doc#r0]))),
                         ('folder','r0'): Direct([user])})

    That schema is RC1's shape ASSEMBLED BY THE GENERATOR, not transcribed from the bug
    report. Seeds 7/19/31/71 do not reach it and 53/97 do, so the stateful machine alone
    is a sample; ``test_every_tupleset_kind_is_driven_against_the_oracle`` is the
    deterministic version of the same claim. (Pre-TK106 history: since 2026-09-26 that
    Exclusion tupleset is refused at parse time and the generator can no longer draw it.)

    completeness gaps are now FIXED (the `processor._leaf_concretes` upos lift) and pinned:
    ``test_lookup_oracle.py::test_graph_from_chain_userset_through_boolean_ttu_arm``,
    ``::test_graph_userset_subject_through_derived_wildcard_gap``, and
    ``::test_graph_userset_member_through_granted_userset_over_derived``. The PDerivedUserset
    reconcile WRITE path is additionally covered deterministically by
    ``test_pderived_userset_add_remove_deterministic_pin``."""

    @initialize(ast=schema_asts())
    def setup(self, ast):
        self.ast = ast
        self.pool = _op_pool(ast)
        self.grid = _grid(ast)
        # A drawn tupleset (item (c)) can cross a star restriction with a derived TTU
        # target, which is a decision-15 scope rejection. Measured 2026-08-10: 28/200 draws
        # (14 %). Until TK-320 ParityEngine then set graph=None and this machine fuzzed
        # 3-way; since DEC-29 every backend refuses the schema, so the example is rejected
        # (``assume``), but only as a recorded scope family, and
        # `test_schema_asts_four_way_rate` floors how often it may happen.
        schema = unparse_schema_ast(ast)
        try:
            self.pe = ParityEngine(schema, grid_cap=150)
        except (UnsupportedByGraphIndex, CyclicDerivedDependency) as e:
            _assert_recorded_scope_rejection(f'{type(e).__name__}: {e}',
                                             f'generated schema\n{schema}')
            assume(False)
        self.live: list = []

    @rule(data=st.data())
    def add(self, data):
        if not self.pool:
            return
        raw = data.draw(pool_ops(self.pool))
        if self.pe.add_tuple(*raw):
            self.live.append(raw)

    @rule(data=st.data())
    def remove(self, data):
        if not self.live:
            return
        raw = data.draw(st.sampled_from(sorted(set(self.live))))
        if self.pe.remove_tuple(*raw):
            self.live.remove(raw)

    @rule(data=st.data())
    def check(self, data):
        if self.grid:
            self.pe.check(*data.draw(st.sampled_from(self.grid)))

    def teardown(self):
        if hasattr(self, 'pe'):
            self.pe.close()


# Criterion AC-6 (docs/criteria.md): every op runs unanimity, I12, full-grid oracle parity, paranoia (the full checker) and the I9 audit.
TestParityMachine = pytest.mark.criterion("AC-6")(ParityMachine.TestCase)


# ---------------------------------------------------------------------------
# Star-bridge shape class (regressions reg9/reg10/reg11; deviations 2026-07-16).
#
# The multi-hop star-bridge accept/reject divergence (set engine accepted a
# bridge-mediated cycle the graph rejects) hid from the fuzzer because the stock
# ``schema_asts`` generator CANNOT build the shape: it emits only user-typed Direct
# leaves over a single ``doc`` type -- no same-type star tupleset parent and no
# wildcard-userset-over-shape. This dedicated generator emits the whole class --
#     define parent: [T, T:*]                 # star tupleset parent (in/out bridge feeder)
#     define A: [user, T:*#A, T#B]            # self-referential wildcard userset over A
#     define B: [user] or A from parent       # a TTU routing back into the shape
# -- and fuzzes the write-time cycle-admission surface where the bug lived, driven
# through a ParityEngine whose per-op accept/reject-parity assertion (parity.py) is
# exactly what fires on a bridge divergence. Verified during authoring: blinding the
# set engine's bridge awareness (``_flow_reaches`` -> no bridges) makes both the
# deterministic pin and this machine reproduce the reg10 disagreement.
#
# The candidate pool is schema-VALID by construction (subjects match a declared type
# restriction) -- like every other corpus here. This is deliberate: the graph backend
# admits a restriction-invalid tuple as a silent no-op (empty rewrite fan-out) while the
# set engine strictly rejects it, a long-standing by-design admission asymmetry the
# corpora avoid; feeding invalid tuples would trip accept/reject parity on that unrelated
# axis rather than on the bridge shape under test.
# ---------------------------------------------------------------------------

_SB_TYPES = ['folder', 'doc']
_SB_RELS = ['admin', 'viewer', 'editor', 'owner']
_SB_OBJS = ['x', 'y']
_SB_USERS = ['u1']


def _star_bridge_schema(T: str, A: str, B: str) -> str:
    """The star-bridge template. ``A == B`` selects the SELF-REFERENTIAL TTU variant.

    ZT-P5-NEW (2026-07-26) -- the generator blind spot this closes. The two-relation
    form below can never express a TTU whose head and TARGET are the same relation
    (``B: … or A from parent`` with ``A != B``), which is precondition (ii) of the
    2026-07-26 accept/reject divergence + detonation; the other precondition (an
    object wildcard on the star-restricted tupleset shape) the generator already drew.
    Their CONJUNCTION was generated by nothing in ``tests/`` or ``formal/conformance/``,
    which is why a live bug survived every fuzz sweep.

    The self-referential arm deliberately DROPS the literal ``T:*#A`` wildcard-userset
    restriction. Keeping it would make ``(T, A)`` doubly bridged the moment
    ``(T,'parent')`` is object-wildcarded, so ``compile_ruleset`` would reject the
    schema (``DoublyBridgedShapeError``) and the machine would skip every
    self-referential config -- i.e. the blind spot would stay open under a new name.
    Without it the shape is exactly reg11 / ``owc_star_ttu``: legal, compilable, and
    the one that carries the write-level latent cycle."""
    if A == B:
        return (f'type user\n'
                f'type {T}\n'
                f'  relations\n'
                f'    define parent: [{T}, {T}:*]\n'
                f'    define {A}: [user, {T}#{A}] or {A} from parent\n')
    return (f'type user\n'
            f'type {T}\n'
            f'  relations\n'
            f'    define parent: [{T}, {T}:*]\n'
            f'    define {A}: [user, {T}:*#{A}, {T}#{B}]\n'
            f'    define {B}: [user] or {A} from parent\n')


def _star_bridge_pool(T, A, B, owc):
    """Schema-VALID raw tuples for the star-bridge schema (subject matches a declared
    restriction). Covers the reg9/reg10/reg11 admission instances:
      * ``T:* parent T:x``         -- subject-star parent (reg9/reg10 in-bridge feeder)
      * ``T:x parent T:*``         -- object-star parent (reg11 out-bridge feeder), valid
                                      only when (T,'parent') is an object-wildcard shape
      * ``T:x#B  A  T:y``          -- the userset grant that closes the reg10 cycle
      * ``T:*#A  A  T:y``          -- the self-referential wildcard userset (reg9 family)
    plus direct user grants and, per declared object-wildcard shape, the T:* object
    variants (extra out-bridge coverage)."""
    out = set()

    def objects_for(rel):
        objs = [(T, o) for o in _SB_OBJS]
        if (T, rel) in owc:
            objs.append((T, '*'))
        return objs

    for (ot, on) in objects_for('parent'):          # parent: [T, T:*]
        for x in _SB_OBJS:
            out.add(('...', T, x, 'parent', ot, on))
        out.add(('...', T, '*', 'parent', ot, on))
    for (ot, on) in objects_for(A):                  # A: [user, T:*#A, T#B]
        for u in _SB_USERS:
            out.add(('...', 'user', u, A, ot, on))
        if A != B:
            # the literal T:*#A restriction exists only in the A != B template
            # (_star_bridge_schema); emitting it for the self-referential variant
            # would put a restriction-INVALID tuple in a pool that is schema-valid
            # by construction (see the docstring's admission-asymmetry note).
            out.add((A, T, '*', A, ot, on))          # T:*#A  (self-ref wildcard userset)
        for x in _SB_OBJS:
            out.add((B, T, x, A, ot, on))            # T:x#B  (routes via the TTU)
    for (ot, on) in objects_for(B):                  # B: [user] (the "A from parent" arm is a rule)
        for u in _SB_USERS:
            out.add(('...', 'user', u, B, ot, on))
    return sorted(out)


@st.composite
def star_bridge_configs(draw):
    """A star-bridge schema (T, A/B, possibly EQUAL) + a drawn object-wildcard-shape
    subset + the matching valid-tuple pool. Non-doubly-bridged configs keep the graph
    4-way (asserted in the machine's setup), so a graph/set admission divergence is
    actually compared; doubly-bridged configs are asserted rejected on both backends
    and skipped.

    ZT-P5-NEW (2026-07-26): ``B`` is drawn from the FULL relation set, so ~1 draw in 4
    yields ``A == B`` -- the SELF-REFERENTIAL TTU (``A: … or A from parent``) that the
    old ``B != A`` draw made unreachable. Crossed with the ``(T,'parent')`` object
    wildcard the domain below already offered, that is precisely the conjunction which
    hid a live accept/reject divergence + graph detonation from every previous sweep
    (see ``_star_bridge_schema`` and tests/test_zt_p5_readjudication.py).

    TK77 (2026-09-19e) -- the CROSSABILITY re-weighting, and what it corrects. The
    census that asked for it (docs/tk77-crossable-census-2026-09-19.md section 5/7.3)
    called the crossable arm *"simply rare"*. It is not: MEASURED over 300 draws at
    hypothesis seeds 0/1/2, this strategy drew crossable configs at **10.7%** of draws
    on all three seeds -- exactly its closed-domain fraction 24/224, i.e. hypothesis was
    already sampling it about uniformly. The module's 3-crossable-parses-in-644 is a
    CONSUMER-budget figure (how many examples the star-bridge machines get), not a
    weighting one, which is why the deterministic pin below and not this draw is what
    moves the acceptance column. What the re-weighting does buy, MEASURED 2026-09-19e at
    300 draws / seed 0 (``formal/probes/tk77_generator_reach_2026-09-19.py reweight``):

        variant                    crossable/draws   compiled/draws   A==B draws
        live (before)                    10.7%            43.7%            40
        + ``B == A`` bias                21.3%            52.3%            80
        + owc-includes-target bias       21.3%            50.7%            72
        BOTH (landed)                    41.0%            69.0%           137

    The ``compiled`` column is the half that is easy to miss: **56%** of the old draws
    were doubly bridged, so the machine spent more than half its example budget
    asserting a rejection and then skipping. That rejection is real coverage (the F1/F2
    axis, deviations 2026-07-17) and is still drawn ~31% of the time, which is ample;
    what it should not be is the MAJORITY case."""
    T = draw(st.sampled_from(_SB_TYPES))
    A = draw(st.sampled_from(_SB_RELS))
    # TK77 (2026-09-19e), half of the crossability re-weighting: draw ``B == A``
    # outright half the time instead of hoping for it at 1/4. The self-referential arm
    # is the ONLY compilable-and-crossable one (the ``A != B`` template keeps the
    # literal ``T:*#A``, so an owc on its through-shape is doubly bridged and refused),
    # and it is also the arm that is not skipped -- see the docstring table.
    B = A if draw(st.booleans()) else draw(st.sampled_from(_SB_RELS))
    # Object-wildcard shapes are drawn over ``parent`` (out-bridge feeder, reg11), ``B``
    # (the TTU target -- its w_all node gets the out-bridge) AND ``A`` (deviations
    # 2026-07-17: this is the previously-excluded F1/F2 axis). ``A`` carries the literal
    # ``T:*#A`` wildcard-userset restriction, so an object wildcard on it makes ``(T, A)``
    # a DOUBLY-BRIDGED shape -- which the compiler now rejects with
    # ``DoublyBridgedShapeError`` on BOTH backends (the third decision-15 scope rejection).
    # The machine's setup asserts that consistent rejection and skips such a config; all
    # other configs proceed exactly as before. Widening the domain here fuzzes the F1/F2
    # boundary that the previous ``{parent, B}``-only domain left uncovered.
    owc_domain = sorted({(T, 'parent'), (T, A), (T, B)})   # A == B collapses to 2
    drawn = set(draw(st.sets(st.sampled_from(owc_domain),
                             max_size=len(owc_domain))))
    # TK77 (2026-09-19e), the other half: on the self-referential arm force the TTU
    # TARGET in half the time. ``(T, B)`` is the star tupleset's through-shape there
    # (``derive_schema_info`` folds in ``(restriction_type, ttu.target_rel)``), so
    # ``crossable_shapes`` is non-empty exactly when it is declared -- that is the I14
    # ``w_all -> concrete -> w_any`` crossing, and nothing but ``st.sets``' bias toward
    # small subsets was keeping it rare.
    if A == B and draw(st.booleans()):
        drawn.add((T, B))
    owc = frozenset(drawn)
    return _star_bridge_schema(T, A, B), owc, _star_bridge_pool(T, A, B, owc)


# ---------------------------------------------------------------------------
# Shared helpers for the star-bridge machines (deviations 2026-07-17):
#   * doubly-bridged configs must reject identically on both backends;
#   * a check grid derived from the config's own valid-tuple pool (D4/G1);
#   * a ParityEngine builder that skips (after asserting rejection) doubly-bridged
#     configs and otherwise returns a live engine.
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# The graph-drop CONTRACT (2026-08-10).
#
# (HISTORY, 2026-08-10; since TK-320 / DEC-29 the drop is a REFUSAL, tests/parity.py raises.)
# `ParityEngine` used to degrade to 3-way (oracle + both set engines) whenever the graph index
# refused a schema, and it did so SILENTLY -- which is how `BoolStarBridgeParityMachine`
# ran 269 of 400 boolean draws with no graph index at all and reported green. Every
# generator in this file now either promises 4-way and asserts it, or declares the draw
# out-of-fragment and asserts the drop is one of the recorded decision-15 / tupleset-scope
# families below. An UNRECOGNISED refusal is a regression, not a smaller matrix.
#
# The substrings are the compiler's own message families, kept short so a reworded
# message still matches while a NEW rejection class does not.
# ---------------------------------------------------------------------------

_SCOPE_REJECTION_FAMILIES = (
    'star tupleset',                    # star tupleset over a derived TTU target
    'wildcard userset restriction',     # [T:*#r] over a derived relation
    'object-wildcard shape',            # decision-15: OWC touching a derived relation
    'tupleset ',                        # tupleset scope (userset / rewritten arms)
    # TK-312 (2026-12-08): 'cycle' is GONE. Positive recursion through derived relations
    # compiles for the graph index, so a graph drop for a cycle is now a regression
    # (only a cycle through `but not` is refused, and the parser refuses it first).
)


def _assert_recorded_scope_rejection(reason: str, context: str) -> None:
    """A graph drop is acceptable ONLY as one of the recorded scope families."""
    assert reason, f'{context}: graph dropped with no recorded reason'
    assert any(f in reason for f in _SCOPE_REJECTION_FAMILIES), (
        f'{context}: the graph index refused this schema with an UNRECOGNISED reason, so '
        f'the matrix silently shrank to 3-way instead of comparing anything: {reason}')


def _assert_doubly_bridged_rejected(schema, owc):
    """A doubly-bridged config must raise ``DoublyBridgedShapeError`` at CONSTRUCTION on
    BOTH backends -- the state is unconstructible everywhere (deviations 2026-07-17), so
    graph and set engine reject identically rather than one degrading."""
    with pytest.raises(DoublyBridgedShapeError):
        parse_openfga_schema(schema, object_wildcard_shapes=owc)
    with pytest.raises(DoublyBridgedShapeError):
        SetEngine(_fresh_session(), 'w', schema, object_wildcard_shapes=owc)


def _parity_or_skip_doubly_bridged(schema, owc, *, grid_cap=150):
    """Build a ParityEngine for a star-bridge config. If the config is doubly-bridged,
    ParityEngine construction re-raises ``DoublyBridgedShapeError`` (the set side refuses
    it -- parity.py); assert BOTH backends reject and return None so the machine skips.
    Since TK-320 (DEC-29) every decision-15 scope refusal is the same: ParityEngine raises
    it (the set engines refuse too), and the config is skipped after asserting the
    standalone set engine refuses with the same type."""
    try:
        return ParityEngine(schema, object_wildcard_shapes=owc, grid_cap=grid_cap)
    except DoublyBridgedShapeError:
        _assert_doubly_bridged_rejected(schema, owc)
        return None
    except (UnsupportedByGraphIndex, CyclicDerivedDependency) as e:
        _assert_recorded_scope_rejection(f'{type(e).__name__}: {e}', 'star-bridge config')
        with pytest.raises(type(e)):
            SetEngine(_fresh_session(), 'w', schema, object_wildcard_shapes=owc)
        return None


def _sb_grid(pool, extra_rels=()):
    """A check grid drawn from the config's OWN pool: subjects (+ ghost/'*') x relations
    x objects (+ ghost). ParityEngine.check asserts cross-backend equality per query.

    ``extra_rels`` carries relations that appear in NO pool tuple because they have no
    Direct arm (the downstream boolean ``C``). Without it the pool-derived relation list
    silently omits exactly the relation the config exists to exercise."""
    subjects = sorted({(t[0], t[1], t[2]) for t in pool}
                      | {('...', 'user', 'ghost'), ('...', 'user', '*')})
    otypes = sorted({t[4] for t in pool})
    objects = sorted({(t[4], t[5]) for t in pool} | {(ot, 'ghostO') for ot in otypes})
    rels = sorted({t[3] for t in pool} | set(extra_rels))
    return [(sp, s_t, sn, rel, ot, on)
            for (sp, s_t, sn) in subjects for rel in rels for (ot, on) in objects]


def test_star_bridge_class_deterministic_pin():
    """Deterministic guard that the star-bridge class stays closed regardless of
    hypothesis sampling: apply the whole valid pool for the canonical reg10 config
    (folder/admin/viewer, all three object-wildcard shapes) through a ParityEngine.
    The pool contains the reg9/reg10/reg11 instances; ParityEngine asserts accept/reject
    + full-grid parity on every op, and the sequence includes real bridge REJECTIONS (so
    the bridge branch is exercised, not merely bypassed). Authoring check: blinding the
    set engine's bridge awareness makes this fire the reg10 accept/reject disagreement."""
    T, A, B = 'folder', 'admin', 'viewer'
    owc = frozenset({(T, 'parent'), (T, B)})   # in-bridge (parent star) + out-bridge (B's w_all)
    pool = _star_bridge_pool(T, A, B, owc)
    pe = ParityEngine(_star_bridge_schema(T, A, B), object_wildcard_shapes=owc, grid_cap=150)
    assert pe.graph is not None, 'star-bridge schema must stay 4-way (graph must join)'
    try:
        decisions = [pe.add_tuple(*t) for t in pool]
    finally:
        pe.close()
    assert any(decisions) and not all(decisions), (
        'expected the pool to exercise BOTH accepts and bridge-cycle rejections; '
        f'got {sum(decisions)}/{len(decisions)} accepted')


def test_star_bridge_self_referential_ttu_deterministic_pin():
    """ZT-P5-NEW (2026-07-26): the SELF-REFERENTIAL star-bridge config, pinned
    deterministically so the class is covered regardless of hypothesis sampling.

    ``A == B`` gives ``A: [user, T#A] or A from parent`` over a star-restricted
    ``parent`` whose shape is object-wildcarded -- the exact conjunction the old
    ``B != A`` draw made ungeneratable, and the one under which the graph used to
    ACCEPT ``T:* parent T:*`` (routing ``w_any(T,A) -> w_all(T,A)``) while the set
    engine rejected it, then permanently locked itself out of every later concrete
    ``A`` grant. ParityEngine asserts accept/reject unanimity + full-grid oracle
    parity + paranoia on EVERY op, so a regression fires here, not three sweeps later.
    """
    T, A = 'folder', 'admin'
    owc = frozenset({(T, 'parent')})
    schema = _star_bridge_schema(T, A, A)
    assert f'or {A} from parent' in schema and f'{T}:*#{A}' not in schema, schema
    pool = _star_bridge_pool(T, A, A, owc)
    star_star = ('...', T, '*', 'parent', T, '*')
    assert star_star in pool, 'the pool must still contain the dangerous write'
    pe = _parity_or_skip_doubly_bridged(schema, owc)
    assert pe is not None, (
        'the self-referential config must COMPILE -- if it starts raising '
        'DoublyBridgedShapeError the blind spot has reopened under a new name')
    try:
        assert pe.add_tuple(*star_star) is False, (
            'the same-shape w_any -> w_all write must be rejected unanimously')
        decisions = [pe.add_tuple(*t) for t in pool]
        for side in pe.set_sides:
            assert side.se._ghost_hop_fired is False
    finally:
        pe.close()
    assert any(decisions), f'pool exercised no accepted ops (0/{len(decisions)})'


def test_star_bridge_crossing_middle_remove_deterministic_pin():
    """TK77 (2026-09-19e): the REMOVE side of the I14 crossing middle, on a GENERATED
    star-bridge config -- the arm this module had ZERO reach into.

    WHY A DETERMINISTIC PIN AND NOT A HEAVIER DRAW. The acceptance target TK77 set is the
    REMOVE column (``WildcardIndex._sync_entity_middles``, census section 7.4), and the
    census measured this module at ``_sync/EFF`` **0** while ``_ensure/EFF`` was 34-40:
    crossable configs WERE being compiled and driven, but never through a removal. No
    change to ``star_bridge_configs``' weighting can fix that honestly -- a sampled count
    can be zero on the next seed, and `CLAUDE.md`'s durability ranking puts a permanent
    test above a distribution tweak. The re-weighting above widens the fuzz; this pin is
    what makes the column non-zero every run.

    ``owc = {(T,'parent')}`` alone is already crossable here, and that is worth stating
    because it is not obvious from the declaration: ``_expand_object_wildcard_shapes``
    propagates the tupleset shape onto the TTU head, so ``(T, A)`` -- the star tupleset's
    through-shape on the self-referential arm -- ends up in BOTH bridge sets. The
    ``assert crossable`` below is therefore a mechanical refusal, not decoration: an empty
    ``crossable_shapes`` makes every I14 path a silent no-op, so this test would pass while
    measuring nothing (census section 7, the trap on items (1)/(2)).

    MEASURED 2026-09-19e, this test alone: 4 of 15 pool tuples accepted, 4 removed, exact
    row-multiset round trip, middles present for ``folder:x``/``folder:y`` after the adds
    and gone after the removes, and **8** effective ``_sync_entity_middles`` calls (the
    module booked 0 before). SWEPT by
    ``formal/probes/tk77_generator_reach_sweep_2026-09-19.py``: this pin is what reddens
    on ``N0`` (its own claim inverted), ``N3`` (its config made non-crossable) and ``N4``
    (adds but never removes).

    ⚠ WHAT THIS PIN DOES **NOT** CATCH, from that sweep's ``N5``: dropping
    ``remove_edge``'s OBJECT-endpoint ``_sync_entity_middles`` call
    (``src/zanzibar/graphindex/wildcard.py``) leaves this test GREEN -- the surviving subject-side call
    and the bridge GC still collect the middles for this sequence, so the round trip and
    the effective count both hold. That call site is pinned by
    ``tests/test_wildcard_property.py::test_middle_sync_record_excludes_the_wildcard_entity``
    instead -- and NOT by ``tests/test_i14_crossing_middles.py``, which also stays green
    on it. This pin's claim is that the remove side is REACHED and round-trips, not that
    every call site on it is necessary.
    """
    T, A = 'folder', 'admin'
    owc = frozenset({(T, 'parent')})
    schema = _star_bridge_schema(T, A, A)
    crossable = parse_openfga_schema(
        schema, object_wildcard_shapes=owc).schema_info.crossable_shapes
    assert crossable, (
        'this config must be CROSSABLE or the test measures nothing -- an empty '
        'crossable_shapes makes _ensure/_sync_entity_middles silent no-ops')
    pool = _star_bridge_pool(T, A, A, owc)

    effective: list = []
    original = WildcardIndex._sync_entity_middles

    def counted(self, entity_type, name):
        # The guard is `_sync_entity_middles`' own first line; counting CALLS instead
        # would report coverage on every schema in the suite (census section 6).
        if any(t == entity_type for (t, _p) in self.schema_info.crossable_shapes):
            effective.append((entity_type, name))
        return original(self, entity_type, name)

    pe = _parity_or_skip_doubly_bridged(schema, owc)
    assert pe is not None, 'the self-referential config must COMPILE'
    WildcardIndex._sync_entity_middles = counted
    try:
        widx = pe.graph.widx
        before = pe.graph.snapshot()
        accepted = [t for t in pool if pe.add_tuple(*t)]
        assert accepted, f'pool exercised no accepted ops (0/{len(pool)})'
        middled = [x for x in _SB_OBJS if widx._get_concrete(A, T, x) is not None]
        assert middled, (
            'no crossing middle was interned on a crossable store after '
            f'{len(accepted)} accepted writes -- I14 never ran')
        for raw in reversed(accepted):
            assert pe.remove_tuple(*raw), f'accepted write was not removable: {raw}'
        assert [x for x in _SB_OBJS if widx._get_concrete(A, T, x) is not None] == [], \
            'crossing middles outlived their entities (the I14 GC direction)'
        assert pe.graph.snapshot() == before, \
            'add-then-remove must restore the row multiset exactly'
    finally:
        WildcardIndex._sync_entity_middles = original
        pe.close()
    assert effective, (
        'no EFFECTIVE _sync_entity_middles call on a crossable store -- the remove side '
        'of I14 was not reached, which is the hole TK77 was filed about')


class StarBridgeParityMachine(RuleBasedStateMachine):
    """Weighted add/remove/check/rebuild ops over a GENERATED star-bridge schema, driven
    through a ParityEngine (4-way: graph + both set engines + oracle). Every accepted op
    runs unanimity + I12 + full-grid oracle parity + paranoia inside the engine; the point
    here is the ADMISSION sequence -- order-dependent bridge cycles (reg10 is W1-then-W2)
    only surface when writes interleave, which the stock ParityMachine can't build.

    Doubly-bridged configs (OWC over ``(T, A)``, the F1/F2 axis) are asserted rejected on
    both backends at construction and then skipped (deviations 2026-07-17). The set-engine
    ghost-hop safeguard is asserted never-fired in teardown (it is unreachable for any
    constructible engine)."""

    @initialize(cfg=star_bridge_configs())
    def setup(self, cfg):
        schema, owc, pool = cfg
        self.pool = pool
        self.pe = _parity_or_skip_doubly_bridged(schema, owc)
        if self.pe is None:
            return                              # doubly-bridged: rejected + skipped
        # 4-way is the invariant that makes this catch graph/set divergences; a legal
        # star-bridge config is pure-union, so if the graph ever drops here, fail loudly
        # rather than fuzz 3-way blind.
        assert self.pe.graph is not None, 'legal star-bridge schema unexpectedly dropped the graph'
        self.grid = _sb_grid(pool)
        self.live: list = []

    @rule(data=st.data())
    def add(self, data):
        if self.pe is None:
            return
        raw = data.draw(st.sampled_from(self.pool))
        if self.pe.add_tuple(*raw):
            self.live.append(raw)

    @rule(data=st.data())
    def remove(self, data):
        if self.pe is None or not self.live:
            return
        raw = data.draw(st.sampled_from(sorted(set(self.live))))
        if self.pe.remove_tuple(*raw):
            self.live.remove(raw)

    @rule(data=st.data())
    def check(self, data):
        """D4 (deviations 2026-07-17): an explicit check rule. The machine relied on
        ParityEngine's post-write grid parity, which SAMPLES the grid (cap 150); a drawn
        check asserts cross-backend equality on a query of the harness's choosing."""
        if self.pe is None:
            return
        self.pe.check(*data.draw(st.sampled_from(self.grid)))

    @rule(data=st.data())
    def rebuild_sets(self, data):
        """G5 (deviations 2026-07-17): rebuild each set engine, and the bitmap store, from its
        RelationTuple log (spec §6.5 replay) and assert the check grid is unchanged. Low frequency."""
        if self.pe is None or data.draw(st.integers(min_value=0, max_value=3)) != 0:
            return
        qs = data.draw(st.lists(st.sampled_from(self.grid), min_size=1, max_size=6,
                                unique=True))
        for name, eng in [(b.name, b.se) for b in self.pe.set_sides] + [
                (self.pe.bitmap.name, self.pe.bitmap.store)]:
            before = [eng.check(*q) for q in qs]
            eng.rebuild()
            assert [eng.check(*q) for q in qs] == before, \
                f'{name} check grid changed after rebuild'

    def teardown(self):
        pe = getattr(self, 'pe', None)
        if pe is not None:
            for side in pe.set_sides:
                assert side.se._ghost_hop_fired is False, \
                    'set-engine ghost hop fired on a constructible star-bridge schema'
            pe.close()


TestStarBridgeParityMachine = StarBridgeParityMachine.TestCase


# ---------------------------------------------------------------------------
# G1 (deviations 2026-07-17): booleans x star-bridge. The audit's headline blind
# spot -- ``schema_asts`` fuzzes booleans but only bare user subjects, while
# ``star_bridge_configs`` fuzzes wildcards/usersets/bridges but is provably pure-union.
# Their PRODUCT (where every historical bug lived) was covered only by handwritten pins.
# This generator crosses the star-bridge template with a boolean arm on ``B``:
#     define parent: [T, T:*]
#     define blk:    [user]
#     define A:      [user, T:*#A, T#B]                     # self-ref wildcard userset
#     define B:      ([user] or A from parent) but not blk # boolean over the bridge target
# plus a drawn OWC subset that MAY hit the doubly-bridged ``(T, A)`` intersection. A draw
# that compiles runs a ParityEngine (4-way; since DEC-29 / TK-320 a boolean B that hits
# owc-on-derived is refused by every backend, not run 3-way); a draw that rejects is
# asserted consistent per each backend's contract (DoublyBridgedShapeError on BOTH; other
# scope rejections: every backend refuses -- ParityEngine's own behavior, reused here).
# ---------------------------------------------------------------------------

_BOOL_B_OPS = ['but not', 'and', 'or']     # 'or' keeps B pure-union (graph stays 4-way)

# --- WHERE THE BOOLEAN ARM SITS, and why it is now drawn ------------------- #
# ★★ MEASURED 2026-08-10, and it is worse than the 12 % the design doc recorded.
# Enumerating the ENTIRE old config space (2 types x 24 relation permutations x 3 ops x
# every OWC subset = 1536 configs, compile-only) gives:
#
#     UNSUP 768 / OK 384 / DOUBLY 384
#     ... and every one of the 768 UNSUP configs is `b_op in ('and', 'but not')`,
#         i.e. EVERY boolean config, for EVERY object-wildcard subset including the
#         empty one.
#
# and sampling the strategy the way hypothesis does (400 draws, seed 0) gives
#
#     ('boolean',    '3-way') 269      ('pure-union', '4-way') 51
#     ('pure-union', 'SKIP')   80      4-way draws that are BOOLEAN: 0
#
# So the machine whose docstring calls itself "booleans x star-bridge -- the audit's
# headline blind spot" had run the graph index on ZERO boolean draws, ever. Its 13 %
# 4-way draws are exactly the `or` ones, where there is no boolean at all. Because
# `ParityEngine` sets `graph = None` on a scope rejection, all 269 boolean draws fuzzed
# 3-way -- oracle + two set engines -- and reported green.
#
# The cause is structural, not a sampling accident. With the boolean ON THE BRIDGE TARGET
# (`B: (...) but not blk`), `B` is derived, `A`'s `[T#B]` restriction taints `A` too, and
# the star tupleset `[T:*]` on `parent` then derives a wildcard userset over a derived
# relation -- a decision-15 scope rejection that no OWC choice can avoid:
#     "relation T#B: star tupleset [T:*] on 'parent' derives the wildcard userset shape
#      (T, A) over the derived relation T#A, which needs symbolic composition through
#      residues"
# Adding `assert self.pe.graph is not None` (its sibling machine's guard) would therefore
# have turned 67 % of draws RED, which is why the honest fix is a GRAMMAR change and not
# an assertion: draw WHERE the boolean sits.
#
#   'target'     -- today's template. `B` itself is boolean. PROVABLY out of the graph
#                   fragment for every non-`or` op (768/768 above), so it is drawn only in
#                   the deliberate scope-boundary stratum, where the REJECTION is the
#                   asserted contract.
#   'downstream' -- `B` stays pure-union (the bridge, the star tupleset and the wildcard
#                   usersets all survive) and a FOURTH relation carries the boolean over
#                   it: `C: B <op> blk`. Measured in-fragment for every op at owc = {}
#                   (144/144 configs; see test_bool_star_bridge_in_fragment_stratum_is_
#                   exhaustively_four_way, which re-derives that exhaustively at run time).
#                   This is the boolean x star-bridge cross the machine claimed to fuzz.
#
# Honest limit, measured and NOT papered over: an object wildcard cannot coexist with a
# boolean here at all -- `_expand_object_wildcard_shapes` propagates any OWC on
# parent/A/B/blk onto the derived `C`'s leaf predicates, which decision-15 refuses. So an
# in-fragment boolean draw carries `owc = frozenset()` BY CONSTRUCTION. That is a real
# scope boundary of the backend, not a generator choice, and the boundary stratum is what
# keeps asserting it.
_BOOL_ARM_PLACEMENTS = ['target', 'downstream']


def _bool_star_bridge_schema(T, A, B, blk, b_op, C=None) -> str:
    """The boolean x star-bridge template. ``C`` selects the placement: ``None`` puts the
    boolean arm on the bridge TARGET ``B`` (the pre-2026-08-10 template, out of the graph
    fragment for every non-``or`` op); a relation name puts it DOWNSTREAM of a pure-union
    ``B``, which keeps the whole bridge shape and stays 4-way."""
    if C is not None:
        return (f'type user\n'
                f'type {T}\n'
                f'  relations\n'
                f'    define parent: [{T}, {T}:*]\n'
                f'    define {blk}: [user]\n'
                f'    define {A}: [user, {T}:*#{A}, {T}#{B}]\n'
                f'    define {B}: [user] or {A} from parent\n'
                f'    define {C}: {B} {b_op} {blk}\n')
    if b_op == 'or':
        bdef = f'[user] or {A} from parent'
    else:
        bdef = f'([user] or {A} from parent) {b_op} {blk}'
    return (f'type user\n'
            f'type {T}\n'
            f'  relations\n'
            f'    define parent: [{T}, {T}:*]\n'
            f'    define {blk}: [user]\n'
            f'    define {A}: [user, {T}:*#{A}, {T}#{B}]\n'
            f'    define {B}: {bdef}\n')


def _bool_star_bridge_pool(T, A, B, blk, owc):
    """The star-bridge pool (parent/A/B) plus ``blk`` user grants (incl. the object-star
    variant when ``(T, blk)`` is an object-wildcard shape)."""
    out = set(_star_bridge_pool(T, A, B, owc))
    blk_objs = [(T, o) for o in _SB_OBJS]
    if (T, blk) in owc:
        blk_objs.append((T, '*'))
    for u in _SB_USERS:
        for (ot, on) in blk_objs:
            out.add(('...', 'user', u, blk, ot, on))
    return sorted(out)


def _bool_star_bridge_config(T, A, B, blk, C, b_op, owc, *, in_fragment):
    """Assemble one config. Factored out of the strategy so the deterministic exhaustive
    enumerator below covers the SAME constructor the fuzzer uses -- an enumerator over a
    private copy of the template would be a check that verifies a clone of its subject."""
    schema = _bool_star_bridge_schema(T, A, B, blk, b_op, C)
    pool = _bool_star_bridge_pool(T, A, B, blk, owc)
    # `C` is fully derived (no Direct arm), so nothing can be WRITTEN to it -- and
    # `_sb_grid` derives its relation list from the pool, so without this it would be
    # compiled and never queried: the "compiled but never driven" cell by name.
    extra_rels = (C,) if C is not None else ()
    return _BSBConfig(schema, owc, pool, in_fragment, extra_rels)


def _bsb_in_fragment_config(T, A, B, blk, C, b_op, owc):
    """★ THE IN-FRAGMENT CONSTRUCTION -- the single definition of "this draw promises the
    graph index joins". The fuzzing strategy AND the exhaustive enumerator below both call
    THIS function; an enumerator with its own copy of the placement rule would verify a
    clone of the generator rather than the generator, which is precisely how a check ends
    up green over a subject that changed underneath it.

    ``or`` keeps the whole schema pure-union, so any OWC subset avoiding the doubly-bridged
    (T, A) shape is fine. A boolean op must go DOWNSTREAM of the bridge target and must
    carry no object wildcard at all (measured; see ``_BOOL_ARM_PLACEMENTS``)."""
    if b_op == 'or':
        return _bool_star_bridge_config(T, A, B, blk, None, b_op, owc, in_fragment=True)
    return _bool_star_bridge_config(T, A, B, blk, C, b_op, frozenset(), in_fragment=True)


class _BSBConfig(NamedTuple):
    schema: str
    owc: frozenset
    pool: list
    in_fragment: bool          # the draw PROMISES the graph index joins (4-way)
    extra_rels: tuple


@st.composite
def bool_star_bridge_configs(draw):
    """A boolean x star-bridge config, drawn in one of two declared strata.

    ★ ``in_fragment`` (3 draws in 4) -- the config is constructed so the graph index
    MUST join, and ``BoolStarBridgeParityMachine.setup`` asserts it does. Two thirds of
    those carry a real boolean arm (downstream of a pure-union bridge target), which is
    the cell that had never once been compared against the graph index. See the
    ``_BOOL_ARM_PLACEMENTS`` block above for the measurement that forced this.

    ``not in_fragment`` (1 draw in 4) -- today's unconstrained draw over the full OWC
    domain and the ``target`` placement, kept BECAUSE it is mostly out of fragment: it is
    what keeps the decision-15 / doubly-bridged REJECTION contract fuzzed. The machine
    asserts the rejection is one of the recorded scope families rather than letting an
    arbitrary compile failure quietly shrink the matrix.

    ``intrange(0, 3) == 3`` selects the boundary stratum, so hypothesis' shrink target
    (0) is an in-fragment 4-way draw -- a shrunk counterexample stays maximally compared.
    """
    return _bool_star_bridge_draw(_HypothesisChoices(draw))


def _bool_star_bridge_draw(ch) -> '_BSBConfig':
    """The draw BODY, against the ``_Choices`` seam so the rate floor below measures this
    generator rather than a copy of it."""
    T = ch.one(_SB_TYPES)
    rels = ch.perm(_SB_RELS)
    A, B, blk, C = rels[0], rels[1], rels[2], rels[3]
    b_op = ch.one(_BOOL_B_OPS)
    boundary = ch.intrange(0, 3) == 3

    if not boundary:
        # pure union: the graph joins for any OWC subset that avoids the doubly-bridged
        # (T, A) shape, so the wildcard axis stays fuzzed. (Ignored for boolean ops.)
        return _bsb_in_fragment_config(T, A, B, blk, C, b_op,
                                       ch.subset([(T, 'parent'), (T, blk), (T, B)]))

    # the scope-boundary stratum: the pre-2026-08-10 draw, verbatim.
    owc_domain = [(T, 'parent'), (T, A), (T, blk)]
    if b_op == 'or':
        owc_domain.append((T, B))
    return _bool_star_bridge_config(T, A, B, blk, None, b_op, ch.subset(owc_domain),
                                    in_fragment=False)


def test_bool_star_bridge_deterministic_pin():
    """Deterministic guard that the boolean x star-bridge cross stays closed regardless of
    hypothesis sampling: the canonical config (folder / admin=A / viewer=B / blocked, B an
    exclusion) with OWC over ``parent`` applied through a ParityEngine. The pool contains
    the star-bridge admission instances AND the boolean storage/routed leaves, so
    ParityEngine asserts accept/reject unanimity + full-grid parity + I9/paranoia on EVERY
    op (it raises on any divergence). Note: unlike the pure-union star-bridge pin, the
    bridge CYCLES here dissolve -- with B (viewer) boolean, admin's ``folder#viewer`` arm
    is a PDerivedUserset rather than a closure edge, so the reg9/reg10 closure cycles never
    materialize and the whole pool is accepted UNANIMOUSLY. The property is that agreement,
    not the presence of rejections; the ghost hop must never fire.

    ★ CORRECTED 2026-08-10, FLIPPED 2026-12-09 (TK-320). This pin ran 3-way until DEC-29:
    with the boolean on the bridge TARGET the graph index refuses the schema outright, and
    "the boolean x star-bridge cross stays closed" was a claim about the oracle and two set
    engines only. Now every backend refuses it, so the pin is the refusal itself. The drop
    was ASSERTED and named rather than silent from 2026-08-10, and
    ``test_bool_star_bridge_four_way_deterministic_pin`` below is its 4-way companion --
    the same cross with the boolean placed downstream, where the graph does join. Do not
    delete either: this one pins the SCOPE REJECTION, that one pins the COMPARISON."""
    T, A, B, blk = 'folder', 'admin', 'viewer', 'blocked'
    schema = _bool_star_bridge_schema(T, A, B, blk, 'but not')
    owc = frozenset({(T, 'parent')})
    pool = _bool_star_bridge_pool(T, A, B, blk, owc)
    # TK-320 (DEC-29, 2026-12-09): this config is a decision-15 scope refusal, and since
    # DEC-29 EVERY backend refuses it. The old body drove it through the set engines and the
    # oracle only (3-way); that run has no subject left, because no set engine is built on
    # the schema. The pin is now the refusal, on all three entry points, with the message the
    # owner asked for (no known use yet); the 4-way comparison is the companion below.
    assert pool, 'the canonical config has a write pool'
    with pytest.raises(UnsupportedByGraphIndex, match='no known use yet') as graph_ei:
        parse_openfga_schema(schema, object_wildcard_shapes=owc)
    _assert_recorded_scope_rejection(str(graph_ei.value), 'boolean-on-target pin')
    with pytest.raises(UnsupportedByGraphIndex) as set_ei:
        SetEngine(_fresh_session(), 'w', schema, object_wildcard_shapes=owc)
    assert str(set_ei.value) == str(graph_ei.value)
    assert _parity_or_skip_doubly_bridged(schema, owc) is None


def test_bool_star_bridge_four_way_deterministic_pin():
    """★ The boolean x star-bridge cross, ACTUALLY COMPARED AGAINST THE GRAPH INDEX.

    Property guarded: a schema that keeps every star-bridge feature (a star tupleset
    ``parent: [T, T:*]``, a self-referential wildcard userset ``T:*#A``, a TTU
    ``A from parent``) AND carries a boolean arm is evaluated by all four backends in
    lockstep -- accept/reject unanimity, I12, full-grid oracle parity, paranoia and the
    graph's I9 audit, on every op.

    Until 2026-08-10 NOTHING in this repo compared that cross against the graph: the
    boolean was always placed on the bridge target, which is a decision-15 scope rejection
    (768/768 configs, enumerated), so `BoolStarBridgeParityMachine` ran 0 boolean 4-way
    draws out of 400 and `test_bool_star_bridge_deterministic_pin` ran 3-way.

    Sabotage (observed): deleting the `assert pe.graph is not None` below and reverting
    the generator's `downstream` placement restores exactly the old silent 3-way state --
    which is why the assertion, not a docstring, is the artifact here."""
    T, A, B, blk, C = 'folder', 'admin', 'viewer', 'blocked', 'owner'
    schema = _bool_star_bridge_schema(T, A, B, blk, 'but not', C)
    assert f'define {C}: {B} but not {blk}' in schema, schema
    pool = _bool_star_bridge_pool(T, A, B, blk, frozenset())
    pe = _parity_or_skip_doubly_bridged(schema, frozenset())
    assert pe is not None, 'the downstream-boolean star-bridge config must compile'
    try:
        assert pe.graph is not None, (
            'the graph index dropped the downstream-boolean star-bridge config: '
            f'{pe.graph_drop_reason}\n{schema}')
        decisions = [pe.add_tuple(*t) for t in pool]     # ParityEngine asserts parity per op
        # non-vacuity: the derived relation C must actually be QUERIED, and by a grid that
        # knows about it (a pool-derived relation list omits C -- it has no Direct arm).
        grid = _sb_grid(pool, (C,))
        assert any(q[3] == C for q in grid), 'grid never queries the boolean relation'
        for q in grid:
            if q[3] == C:
                pe.check(*q)
        for side in pe.set_sides:
            assert side.se._ghost_hop_fired is False
    finally:
        pe.close()
    assert any(decisions), f'pool exercised no accepted ops (0/{len(decisions)})'


class BoolStarBridgeParityMachine(RuleBasedStateMachine):
    """Weighted add/remove/check/rebuild ops over a GENERATED boolean star-bridge schema,
    driven through a ParityEngine. Crosses the bridge-admission axis with boolean arms
    (and/but not on B): every accepted op runs unanimity + I12 + full-grid oracle parity +
    paranoia + (when the graph joins) I9. Doubly-bridged configs are asserted rejected on
    both backends and skipped; the ghost hop is asserted never-fired in teardown."""

    @initialize(cfg=bool_star_bridge_configs())
    def setup(self, cfg):
        self.pool = cfg.pool
        self.pe = _parity_or_skip_doubly_bridged(cfg.schema, cfg.owc)
        if self.pe is None:
            # doubly-bridged: rejected on BOTH backends (asserted) and skipped. Only the
            # boundary stratum may produce this -- an in-fragment draw that turns out
            # doubly bridged is a generator bug, not a smaller run.
            assert not cfg.in_fragment, (
                'an in_fragment draw was refused as doubly bridged; the 4-way promise '
                f'in bool_star_bridge_configs is broken:\n{cfg.schema}')
            return
        # ★ THE ASSERTION THIS MACHINE NEVER HAD. Measured 2026-08-10: 269/400 draws
        # raised UnsupportedByGraphIndex, ParityEngine set graph=None, and the machine
        # fuzzed 3-way -- oracle + two set engines, no graph index -- while reporting
        # green; only 51/400 were 4-way and NONE of those carried a boolean arm. Its
        # sibling StarBridgeParityMachine has asserted this since it was written.
        if cfg.in_fragment:
            assert self.pe.graph is not None, (
                'an in_fragment boolean star-bridge draw DROPPED the graph index, so this '
                'machine would have fuzzed 3-way and reported green: '
                f'{self.pe.graph_drop_reason}\n{cfg.schema}')
        elif self.pe.graph is None:
            _assert_recorded_scope_rejection(
                self.pe.graph_drop_reason, 'bool star-bridge boundary draw')
        self.grid = _sb_grid(cfg.pool, cfg.extra_rels)
        self.live: list = []

    @rule(data=st.data())
    def add(self, data):
        if self.pe is None:
            return
        raw = data.draw(st.sampled_from(self.pool))
        if self.pe.add_tuple(*raw):
            self.live.append(raw)

    @rule(data=st.data())
    def remove(self, data):
        if self.pe is None or not self.live:
            return
        raw = data.draw(st.sampled_from(sorted(set(self.live))))
        if self.pe.remove_tuple(*raw):
            self.live.remove(raw)

    @rule(data=st.data())
    def check(self, data):
        if self.pe is None:
            return
        self.pe.check(*data.draw(st.sampled_from(self.grid)))

    @rule(data=st.data())
    def rebuild_sets(self, data):
        if self.pe is None or data.draw(st.integers(min_value=0, max_value=3)) != 0:
            return
        qs = data.draw(st.lists(st.sampled_from(self.grid), min_size=1, max_size=6,
                                unique=True))
        for name, eng in [(b.name, b.se) for b in self.pe.set_sides] + [
                (self.pe.bitmap.name, self.pe.bitmap.store)]:
            before = [eng.check(*q) for q in qs]
            eng.rebuild()
            assert [eng.check(*q) for q in qs] == before, \
                f'{name} check grid changed after rebuild'

    def teardown(self):
        pe = getattr(self, 'pe', None)
        if pe is not None:
            for side in pe.set_sides:
                assert side.se._ghost_hop_fired is False, \
                    'set-engine ghost hop fired on a constructible boolean star-bridge schema'
            pe.close()


TestBoolStarBridgeParityMachine = pytest.mark.criterion("AC-6")(BoolStarBridgeParityMachine.TestCase)


# ---------------------------------------------------------------------------
# ★★ THE 4-WAY FLOOR for the boolean x star-bridge machine (2026-08-10).
#
# `BoolStarBridgeParityMachine` cannot be allowed to run mostly-3-way and report green
# again. Two instruments, deliberately of different kinds:
#
#   * an EXHAUSTIVE, deterministic statement about the in-fragment config space (rank 1 on
#     `docs/sabotage-procedure.md`'s durability ranking -- it is a complete claim about a
#     closed space, not a sample), which also carries the REJECTION WITNESS for the
#     placement that is out of fragment, so relaxing the scope check revokes the exemption
#     automatically instead of minting a silent blind spot;
#   * a RATE FLOOR over the actual strategy (rank 3 -- a floor with a stated provenance),
#     which is what catches a future edit to the stratum weights.
#
# Both are self-contained: they re-draw and re-compile inside the test body rather than
# reading module-level counters. `verify.sh` partitions `tests/` into tiles by collection
# index, so a counter incremented by the machine and asserted by a separate test can land
# in a DIFFERENT TILE and assert over zeros -- an assurance step that fails by passing, by
# construction.
# ---------------------------------------------------------------------------

def test_bool_star_bridge_in_fragment_stratum_is_exhaustively_four_way():
    """★ Exhaustive over the whole in-fragment config space: every configuration the
    ``in_fragment`` stratum of ``bool_star_bridge_configs`` can produce is accepted by the
    graph index, and two thirds of them carry a real boolean arm.

    Measured 2026-08-10 (this enumeration, run at authoring time):
        in-fragment configs enumerated: 144   graph joined: 144   boolean: 96

    It also carries the REJECTION WITNESS for the other placement: with the boolean on the
    bridge TARGET the compiler must refuse, for every OWC subset -- enumerated at 768/768
    when this was written. If that scope hook is ever lifted, `pytest.raises` fails here
    and the exemption is revoked rather than silently becoming a new blind spot.

    Sabotage (observed 2026-08-10): reverting `bool_star_bridge_configs` so the in-fragment
    stratum uses the `target` placement for boolean ops -- the one-line "simplification" a
    future contributor would make -- fires the first assertion:
        AssertionError: the in_fragment stratum promised 4-way and the graph index REFUSED
        24 of 144 configs. First: relation folder#viewer: star tupleset [folder:*] on
        'parent' derives the wildcard userset shape (folder, admin) over the derived
        relation folder#admin, ...
    """
    import itertools
    joined, refused, boolean = 0, [], 0
    for T in _SB_TYPES:
        for rels in itertools.permutations(_SB_RELS):
            A, B, blk, C = rels
            for b_op in _BOOL_B_OPS:
                boolean += (b_op != 'or')
                cfg = _bsb_in_fragment_config(       # the generator's OWN construction
                    T, A, B, blk, C, b_op,
                    frozenset({(T, 'parent'), (T, blk), (T, B)}))
                assert cfg.in_fragment
                try:
                    parse_openfga_schema(cfg.schema, object_wildcard_shapes=cfg.owc)
                    joined += 1
                except (UnsupportedByGraphIndex, ValueError) as e:
                    # UnsupportedByGraphIndex is a ValueError since TK164 (2026-10-23); it
                    # was not before, which is why it is still named here explicitly:
                    # catching only ValueError then let the sabotage escape as a raw
                    # traceback instead of the diagnostic below.
                    refused.append(f'{type(e).__name__}: {e}')
    total = joined + len(refused)
    assert total == 144, f'the in-fragment config space changed size: {total} != 144'
    assert not refused, (
        f'the in_fragment stratum promised 4-way and the graph index REFUSED '
        f'{len(refused)} of {total} configs. First: {refused[0]}')
    assert boolean == 96, boolean
    assert set(_BOOL_ARM_PLACEMENTS) == {'target', 'downstream'}, _BOOL_ARM_PLACEMENTS

    # the rejection witness for the `target` placement under a boolean op
    for T in _SB_TYPES:
        A, B, blk = _SB_RELS[0], _SB_RELS[1], _SB_RELS[2]
        for b_op in ('and', 'but not'):
            for owc in (frozenset(), frozenset({(T, 'parent')}), frozenset({(T, blk)})):
                with pytest.raises(UnsupportedByGraphIndex) as ei:
                    parse_openfga_schema(
                        _bool_star_bridge_schema(T, A, B, blk, b_op),
                        object_wildcard_shapes=owc)
                _assert_recorded_scope_rejection(str(ei.value), 'target-placement witness')


# Provenance for the floors below: measured 2026-08-10 by sampling
# `bool_star_bridge_configs` 400 times at hypothesis seed 0.
#   BEFORE this change: 4-way 51/400 (13 %), 3-way 269/400 (67 %), skipped 80/400 (20 %),
#                       and 4-way draws carrying a boolean arm: 0.
#   AFTER:              4-way ~77 %, of which ~2/3 carry a boolean arm.
# The floors are set below the measurement so ordinary sampling noise is not flaky, but
# well above the BEFORE state so the regression that motivated this work cannot return.
_BSB_FOUR_WAY_FLOOR = 0.55
_BSB_BOOLEAN_FOUR_WAY_FLOOR = 0.30


def test_bool_star_bridge_generator_four_way_rate():
    """★ The measured property: this generator must MOSTLY run the graph index, and must
    run it on draws that carry a boolean arm.

    Before 2026-08-10 the honest description of ``BoolStarBridgeParityMachine`` was: 13 %
    of draws 4-way, 67 % silently graph-less, and *zero* draws in which a boolean arm was
    ever compared against the graph index -- while the generator's own header called
    itself "the audit's headline blind spot" closer.

    Sabotage (observed 2026-08-10): deleting the `if not boundary:` branch of
    ``bool_star_bridge_configs`` -- i.e. restoring the pre-2026-08-10 draw, which is the
    narrowest plausible weakening because it looks like removing dead stratification --
    fires it:
        AssertionError: only 9/80 = 11% of draws run the graph index (floor 55%); this
        machine is fuzzing 3-way and reporting green
    """
    import random
    cfgs = []
    for s in _SWEEP_SEEDS:
        rng = random.Random(s)          # ONE rng per seed: a fresh Random(s) per draw
        for _ in range(_SWEEP_N):       # would make every config in the seed identical
            cfgs.append(_bool_star_bridge_draw(_RandomChoices(rng)))
    assert len({c.schema for c in cfgs}) > 10, (
        'the sweep produced almost no distinct configs, so every rate below is computed '
        'from one draw -- the instrument, not the subject, is broken')
    four_way, three_way, skipped, boolean_four_way = 0, 0, 0, 0
    for cfg in cfgs:
        boolean = ' but not ' in cfg.schema or ' and ' in cfg.schema
        try:
            parse_openfga_schema(cfg.schema, object_wildcard_shapes=cfg.owc)
            four_way += 1
            boolean_four_way += bool(boolean)
        except DoublyBridgedShapeError:
            skipped += 1
            assert not cfg.in_fragment, 'in_fragment draw was doubly bridged'
        except (UnsupportedByGraphIndex, CyclicDerivedDependency) as e:
            three_way += 1
            assert not cfg.in_fragment, (
                f'in_fragment draw DROPPED the graph: {e}\n{cfg.schema}')
            _assert_recorded_scope_rejection(str(e), 'boundary-stratum draw')
    total = len(cfgs)
    rate = four_way / total
    assert rate >= _BSB_FOUR_WAY_FLOOR, (
        f'only {four_way}/{total} = {rate:.0%} of draws run the graph index '
        f'(floor {_BSB_FOUR_WAY_FLOOR:.0%}); this machine is fuzzing 3-way and '
        f'reporting green')
    brate = boolean_four_way / total
    assert brate >= _BSB_BOOLEAN_FOUR_WAY_FLOOR, (
        f'only {boolean_four_way}/{total} = {brate:.0%} of draws compare a BOOLEAN arm '
        f'against the graph index (floor {_BSB_BOOLEAN_FOUR_WAY_FLOOR:.0%}); the '
        f'"booleans x star-bridge" cross this generator exists for is back to 0 %')
    # NEGATIVE CONTROL / non-vacuity: the scope-boundary stratum must still fire, or the
    # rejection contract above is asserted over nothing and the decision-15 boundary stops
    # being fuzzed at all. 1 draw in 4 is the boundary stratum; ~85 % of those reject.
    assert three_way + skipped >= 5, (
        f'the scope-boundary stratum produced only {three_way + skipped}/{total} '
        f'rejections; the decision-15 / doubly-bridged contract is no longer exercised')


# ---------------------------------------------------------------------------
# TK-311: the reference Atlassian worlds as hypothesis POOLS (random subsets, random order,
# then removals), every op under the ParityEngine's unanimity + I12 + full-grid oracle parity.
# Both run 4-way since TK-312 (Confluence was graph-refused, CyclicDerivedDependency, and ran
# 3-way; the graph now solves its recursive page.can_view SCC); Jira runs on its slice (the whole world is too slow
# for per-op full-grid parity: tests/test_tk311_atlassian_fixtures.py::jira_slice's note).
# Deliberately NOT touching `_SCOPE_REJECTION_FAMILIES`: these schemas are hand-written and
# their drop reason is asserted EXACTLY, not tolerated through the generated-schema allowlist.
# The lookup-surface twin of this pool is `tests/test_lookup_hypothesis.py` (`_CORPORA`).
# ---------------------------------------------------------------------------

def _atlassian_pools():
    from pathlib import Path
    from tests.atlassian_worlds import CONFLUENCE_WORLD, jira_slice
    d = Path(__file__).parent / 'fga_schemas'
    return {'confluence': ((d / 'confluence.fga').read_text(encoding='utf-8'), CONFLUENCE_WORLD),
            'jira_slice': ((d / 'jira.fga').read_text(encoding='utf-8'), jira_slice())}


_ATLASSIAN_POOLS = _atlassian_pools()


@pytest.mark.parametrize('name', sorted(_ATLASSIAN_POOLS))
@given(data=st.data())
def test_atlassian_world_pool_parity(name, data):
    schema, world = _ATLASSIAN_POOLS[name]
    ops = data.draw(st.lists(st.sampled_from(world), min_size=1, max_size=5, unique=True))
    pe = ParityEngine(schema, grid_cap=40)
    try:
        assert pe.graph is not None and pe.graph_drop_reason is None     # 4-way, both worlds
        for raw in ops:
            assert pe.add_tuple(*raw), f'world tuple rejected: {raw}'
        for raw in reversed(ops[: max(1, len(ops) // 2)]):
            assert pe.remove_tuple(*raw), f'removal rejected: {raw}'
    finally:
        pe.close()


def test_schema_asts_draws_the_tk322_mixed_unions():
    """TK-322: the sweep draws a flat union mixing a Direct with a computed arm and/or a
    TTU arm (the OpenFGA `[user] or owner or editor from parent` idiom), including the
    userset-bearing Direct. The signatures come from ``scripts/tk322_mixed_union_census.py``
    (single source: the census and this pin read one function).

    SABOTAGE (observed 2026-12-10): ``MIXED_UNIONS = False`` (the literal pre-TK-322 draw)
    -> the census prints 0 for all seven signatures on both generators and this test fails
    with ``AssertionError: 180 draws never drew ['U(C,D{u},T)', 'U(C,D{s,u},T)', 'U(C,D{s,u,w},T)', 'U(C,D{s,u})', 'U(C,D{s},T)', 'U(D{s,u},T)', 'U(C,D{s,u,w})']`` (see
    ``docs/tk322-mixed-unions-2026-12-10.md`` for the literal output)."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
    from tk322_mixed_union_census import TARGETS, signature
    seen = {}
    total = 0
    for ast in _sweep_schema_asts():
        total += 1
        for e in ast.values():
            sig = signature(e)
            if sig:
                seen[sig] = seen.get(sig, 0) + 1
    missing = [t for t in TARGETS if t not in seen]
    assert not missing, f'{total} draws never drew {missing}'
