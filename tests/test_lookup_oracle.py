"""
Brute-force oracle-lookup parity gate.

The check surface is pinned 3/4-way by the matrix and property suites, but the
*lookup* read surfaces (``lookup`` / ``lookup_reverse`` / ``expand``) had NO
independent reference: the oracle is check-only and the ParityEngine serves lookups
from a single "richest live backend" with no unanimity (deviations log #3, P1 #2).
A lookup that leaks or drops an object is a wrong authorization answer nothing
would catch. This module closes that gap by composing the oracle's pointwise
``check`` into a brute-force lookup reference over the candidate universe:

    oracle_lookup(subject, rel, T)   = {n | oracle.check(subject, rel, T:n)}
    oracle_reverse(rel, T:n)         = {u | oracle.check(u,       rel, T:n)}

and asserting BOTH backends' lookup surfaces against it after every accepted op of
seeded randomized walks (adds AND removals, drained to the empty store -- removal
is where these surfaces were least tested).

Exact properties asserted (O = the independent oracle; the candidate grid is
schema-derived: subjects from Direct-restriction + TTU from-chain shapes x
{names, ghost, '*'}, objects from declared (type, relation) x {names, ghost, '*'}):

Graph index (``WildcardIndex``) -- exact (two-sided) surfaces:
  G1  lookup exactness: for every candidate object, [object's public node in
      ``node_ids``  or  (o_type, rel, 'all') in ``markers``] == O; a '*' object is
      covered by the 'all' marker alone (intensional).
  G2  lookup soundness sweep: every returned node id whose (type, predicate) is a
      declared relation is O-true for the subject, and NO internal '.'-leaf-family
      storage node ever appears in a forward result. ⚠ TIGHTENED 2026-08-21 (BL-2):
      this used to be a tolerated skip ("appear by design; callers filter by
      shape"), and that skip is part of how the leaf-name read leak stayed
      invisible to this gate -- its grids hold only DECLARED relations, so the
      skip was the one place a leaf node crossed the checkers. Forward results now
      carry the same no-leaf assertion the G4 reverse sweep always had; the
      deterministic minimal repro lives in tests/test_reg18_leaf_name_read_leak.py.
  G3  lookup_reverse exactness: for every candidate subject, [subject node in
      ``node_ids``  or  ((s_type, s_pred, 'any') in markers and subject node not in
      ``excluded_node_ids``)] == O; a '*' subject is covered by the 'any' marker
      alone. Variant-'all' markers in reverse results (and 'any' in forward) are
      bridge-topology artifacts with no pointwise claim -- ignored.
  G4  lookup_reverse sweeps: every node id maps to an O-true subject; every
      ``excluded_node_ids`` entry is marker-covered AND O-false (the neg
      semantics); no '.'-leaf node ever leaks into reverse results.

Set engine (both ``SetOps``) -- exact where the representation is, one-sided where
it drops information:
  S1  expand pointwise exactness: MemberSet coverage (pos wins; else shape in
      stars and id not in neg; uninterned subjects by shape-in-stars) == O, for
      EVERY candidate subject (userset-shaped included since the X3 fix: an
      oracle-true userset subject is always interned or star-covered). Star
      shapes are exact both ways ('*' subjects: shape in stars == O).
  S2  expand component sweeps: every ``pos`` id is O-true; every ``neg`` id is
      star-covered (its own shape in ``stars``) AND O-false.
  S3  lookup_reverse is the exact render of expand (node_ids == pos, markers ==
      stars, excluded_node_ids == neg; engine.py lookup_reverse) => two-sided like
      G3/G4: every node id O-true; every excluded id is marker-covered, concrete and
      O-false; for every candidate subject, [in node_ids  or  (marker-covered and
      not excluded)] == O. TIGHTENED 2026-10-13 (TK139): this used to be one-sided,
      calling marker-covered-but-O-false LEGAL ("the documented neg-dropping
      render"), and that tolerance is how a `[user:*] but not banned` list-users
      result reading "every user, no exceptions" stayed green
      (docs/tk139-lookup-reverse-exclusions-2026-10-13.md).
      Sabotage 2026-10-13 (engine.py lookup_reverse fix line -> ``pass``): red in
      test_lookup_oracle_dense_boolean with "set.lookup_reverse('viewer', 'doc',
      'd1') [py]: excluded_node_ids set() != expand.neg {7}"; with that structural
      equality ALSO disabled, the oracle half alone went red: "... vs oracle on
      subject (...,user,u1): set=True oracle=False (node_ids, or a marker minus
      excluded_node_ids)". The generated-schema gate (6 examples, ci profile) did
      NOT catch it; dense_boolean and test_tamper_set_reverse_is_caught did.
      CORRECTED 2026-10-14 (TK142): that sabotage ran only this module's gates. The
      gates HERE missed it because none of their states had an exclusion: zero of
      4,564 S3 calls across the fixed gates saw a non-empty ``expand.neg``, and the
      graph's G3/G4 exclusion half went just as unexercised, so a graph
      ``lookup_reverse`` that dropped its exclusions was missed by EVERY seeded broad
      gate (the hypothesis LookupSurfaceMachine caught it in about half of ci runs).
      The set-side drop WAS caught by a broad gate elsewhere, by seed luck (a set-only walk
      over graph-refused generated schemas, retired by TK-320 when the set engine began
      refusing those schemas too).
      Now caught deterministically on both backends by gate_boolean[4],
      gate_demorgans_reverse[12] and gate_generated_schemas_exclusion_witness, each with
      a ``_Gate`` shape-counter tripwire that goes red if its walk stops reaching an
      exclusion (docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md).
  S4  forward lookup (check-backed): every node id and every marker is O-true
      (markers against the intensional '*'-object query); exact two-sided over
      ALL candidates -- tuple-anchored object keys are write-time interned
      (§6.4 reverse-dependency interning, the X1 fix), and star-object truth is
      carried exactly by the intensional markers MINUS ``excluded_node_ids``
      (TK116, 2026-10-04: every excluded id is concrete, marker-covered and O-false).
      TK185 step 4 (2026-11-20, DEC-16): a candidate subject that names an undeclared
      subject relation (a from-chain userset ``folder#r1`` when ``folder`` declares no
      ``r1``; decided from the AST by ``_undeclared_subject``) is no longer asked for an
      answer: ``SetEngine.lookup`` must REFUSE it with ``UndeclaredTypeOrRelation``, one
      message across ``SetOps`` (``_set_lookup_refusal``). The graph index stays lenient
      and still answers it against the oracle (G1/G2); S1-S3 still classify it as a
      member. Deterministic reach:
      ``test_lookup_oracle_gate_undeclared_from_chain_subject_refused``.
      TK-304 (2026-11-23, docs/tk304-prune-undeclared-usersets-2026-11-23.md D1): S1-S3
      no longer classify it as a member. The set side's ``expand`` / ``lookup_reverse``
      never LIST a subject ``check`` refuses (``_listed``: such a subject's reference is
      False, whatever the oracle says; the oracle is not edited). The lenient graph index
      still lists it, so G3/G4 still pin it against the oracle. Deterministic reach:
      ``test_lookup_oracle_gate_undeclared_from_chain_userset_unlisted``.

Bitmap store (``BitmapStore``, TK-332 stage E5, 2026-12-24) -- through its front door, by name:
  B1  lookup: every key is concrete, declared and O-true; every marker is O-true of the '*' object;
      every excluded key is concrete, marker-covered and O-false; and over EVERY candidate
      object, [key, or marker-covered and not excluded] == O.
  B2  expand / lookup_reverse: the two give the same three parts, and the same four rules hold over
      every candidate subject (under ``_listed``, like S1-S3).
  An undeclared subject is refused with the set engines' own message. What shows that these
  read the stored bitmaps: ``test_tamper_bitmap_rows_and_results_are_caught``.

Genuine-divergence inventory (each was a wrong/undefined read answer when
found; FIXED entries are pinned as plain regression tests below, open ones as
strict xfails -- NOT worked around; see the tests for full repros):
  X1  FIXED (2026-07-13; plain regression test below). Set forward ``lookup``
      dropped objects reachable ONLY via TTU whose (type, name, relation) key
      was never interned. Fixed per spec set-engine §6.4: writes intern each
      tuple's reverse-dependent object keys (Computed chains + TTU tuplesets),
      and lookup renders intensional markers per declared relation, so S4 is
      now exact two-sided over the whole candidate grid.
  X2  FIXED (2026-07-13; plain regression test below). Graph ``lookup_reverse``
      on a derived relation with o_name='*' raised ValueError (wildcard.py
      _get_concrete -> core.node reserved-name guard) where ``check`` answers
      False (P7 #3) and the set engine returns empty. Fixed: the derived branch
      now short-circuits o_name='*' to the empty result (decision 15: no
      object-star state can exist), so the gate's grid asserts derived
      '*'-object reverse lookups like every other object.
  X3  FIXED (2026-07-13; plain regression test below). Set ``expand`` /
      ``lookup_reverse`` could not represent an O-true from-chain userset
      subject that was never interned (no id existed). Fixed by write-time
      interning of the from-chain userset key (subject, target_rel) on every
      stored tupleset tuple; the gate's S1/S3 completeness no longer skips
      userset-shaped subjects -- uninterned subjects are asserted exactly via
      star coverage.
  X4  FIXED (2026-07-13; plain regression tests below). CHECK-level divergence
      (found by this gate, wider than lookups): on a DERIVED TTU, userset-shaped
      subjects whose truth flows through a stored tupleset parent answered False
      on the graph where the oracle and BOTH set engines answer True. Two
      flavors: (a) the from-chain userset itself (oracle ttu_leaf identity
      rule) -- after ``doc:d1 parent doc:d2``,
      check('viewer','doc','d1','inherited','doc','d2') was graph-False; and
      (b) userset membership lifted through the parent's target -- after
      ``group:g1#member editor doc:d2`` + ``doc:d2 parent doc:d1``,
      check('member','group','g1','inherited','doc','d1') was graph-False.
      Fixed in the delta processor (the boolean spec is silent on both shapes;
      the oracle is the pin): ttu_check/tupleset_ttu_check implement the
      from-chain identity rule, and reconcile enumerates from-chain userset
      keys (interning a node only when the outcome must be recorded) plus the
      tainted targets' residue ``upos`` members, so the dependent's residue is
      complete for userset subjects and the ``check``/lookup surfaces answer
      them exactly. The walks no longer skip any (subject, object) pair --
      everything is strict.

A tamper suite proves the gate can fail: corrupted results (leaked id, dropped
id, cleared exclusions, dropped neg) must each trip the checkers.

Sabotage record (TK-309, 2026-12-07; this module claims AC-2 of docs/criteria.md). Mutant, in
process (a pytest plugin, no source file edited): `SetEngine.lookup_reverse` returns its result
with `excluded_node_ids` and `implicit_excluded_keys` emptied (the dropped-exclusions shape).
Control, same command without the plugin: `55 passed`. Mutated, `HYPOTHESIS_PROFILE=sabotage
pytest tests/test_lookup_oracle.py -v --hypothesis-seed=0`: `7 failed, 48 passed`, rc 1: the seeded
deterministic gates `test_lookup_oracle_gate_boolean[4]` (`Failed: lookup/oracle divergence
(seed=4): set.lookup_reverse('viewer', 'doc', 'd1') [py]: excluded_node_ids set() != expand.neg
{0}`), `..._gate_demorgans_reverse[12]` and `..._exclusion_witness`, plus `test_lookup_oracle_dense_boolean`,
`test_lookup_oracle_atlassian_jira_slice` and the two `test_tamper_set_reverse_is_caught`; so the
gate is not red only through its own tamper instruments.
"""

import os
import random

import pytest
from sqlalchemy import delete
from hypothesis import HealthCheck, assume, given, settings, strategies as st

# Deep-aware cap for the (expensive, brute-force-referenced) generated-schema gate: a real
# hunt under HYPOTHESIS_PROFILE=deep, a cheap safety net otherwise.
_GATE_MAX_EXAMPLES = 30 if os.environ.get('HYPOTHESIS_PROFILE') == 'deep' else 6

from zanzibar import UndeclaredTypeOrRelation
from zanzibar.bitmapengine.models import BmObj, BmSubj
from zanzibar.setengine import ALL_SETOPS, SetEngine
from zanzibar.setengine.memberset import MemberSet
from zanzibar.schema import (Direct, TTU, Union, Intersection, Exclusion, Computed, Restriction,
                               parse_openfga_schema, parse_schema_ast,
                               derive_schema_info, unparse_schema_ast,
                               UnsupportedByGraphIndex, CyclicDerivedDependency,
                               DoublyBridgedShapeError,
                               wildcard_userset_restriction_shapes)
from tests.oracle import Oracle, OracleTuple
from tests.parity import _BitmapSide, _GraphSide, _SetSide, GHOST_NAME, _fresh_session
from tests.test_hypothesis import (schema_asts, _op_pool, _schema_ast, _RandomChoices,
                                   _TUPLESET_KINDS)
from tests.genswarm import match_rejection
from tests.test_matrix import _boolean_pool, _demorgan_pool
from tests.test_wildcard_property import OBJECT_WC, _candidate_raw_tuples

# Criterion AC-2 (docs/criteria.md): the whole module is the lookup-oracle gate.
pytestmark = pytest.mark.criterion("AC-2")


# ---------------------------------------------------------------------------
# Candidate grid, derived from the schema AST + the pool's names
# ---------------------------------------------------------------------------

def _iter_exprs(expr):
    yield expr
    if isinstance(expr, (Union, Intersection)):
        for c in expr.children:
            yield from _iter_exprs(c)
    elif isinstance(expr, Exclusion):
        yield from _iter_exprs(expr.base)
        yield from _iter_exprs(expr.subtract)


def _names_by_type(pool):
    names = {}
    for (_sp, stype, sn, _rel, ot, on) in pool:
        if sn != '*':
            names.setdefault(stype, set()).add(sn)
        if on != '*':
            names.setdefault(ot, set()).add(on)
    return names


def _subject_candidates(ast, names):
    """(pred, type, name) subjects: Direct-restriction shapes + TTU from-chain
    userset shapes, each over {<=2 pool names, ghost, '*'}."""
    shapes = set()
    for (o_type, _rel), expr in ast.items():
        for node in _iter_exprs(expr):
            if isinstance(node, Direct):
                for r in node.restrictions:
                    shapes.add((r.type, r.predicate))
            elif isinstance(node, TTU):
                tupleset = ast.get((o_type, node.tupleset_rel))
                if tupleset is None:
                    continue
                for leaf in _iter_exprs(tupleset):
                    if isinstance(leaf, Direct):
                        for r in leaf.restrictions:
                            shapes.add((r.type, node.target_rel))
    # TK144 (challenge C2): EVERY declared (T, r) is a userset subject candidate -- the
    # implicit userset self-relation reaches usersets no restriction names (model C's
    # group:1#admin), and a grid without them cannot see a backend that enumerates only
    # own-object keys. Widened 2026-10-17 (TK144 review) from "every relation of a type
    # that already has a userset shape": the rule applies to every declared type, and
    # 58/240 generated schemas then still lacked some declared (T, r). Adds candidates,
    # relaxes nothing. Sabotage (2026-10-17, this module, ``SAB144=S20``: the set
    # engine's self hit only on types a ``[T#r]`` restriction names): ``21 failed, 29
    # passed``; with the instrument control G0 (this line reverted) ``18 failed`` -- the
    # widening alone adds test_reg3_owc_nonwildcard_userset_lift, test_reg6_shape_chaining
    # and test_reg7_ghost_subject_via_subject_star, e.g. ``set.lookup('viewer', 'doc',
    # 'd1') [py] vs oracle on viewer doc:d1: set=False oracle=True``.
    shapes.update(ast)
    subjects = []
    for (t, p) in sorted(shapes):
        for n in sorted(names.get(t, set()))[:2] + [GHOST_NAME, '*']:
            subjects.append((p, t, n))
    return subjects


def _object_candidates(ast, names):
    """(relation, type, name) objects: every declared relation over
    {<=2 pool names, ghost, '*'}."""
    objects = []
    for (t, rel) in sorted(ast):
        for n in sorted(names.get(t, set()))[:2] + [GHOST_NAME, '*']:
            objects.append((rel, t, n))
    return objects


def _declared_types(ast):
    """Every type the AST names: object types of declared relations plus every Direct
    restriction's type (a relation-less ``type user`` appears only there)."""
    return {t for (t, _) in ast} | {r.type for expr in ast.values()
                                    for node in _iter_exprs(expr) if isinstance(node, Direct)
                                    for r in node.restrictions}


def _undeclared_subject(ast, types, subject):
    """TK185 step 4 (DEC-16 sec 2): does a read with this ``(pred, type, name)`` subject
    name an undeclared type or subject relation? Decided from the AST here, independently
    of the engine's validator (``schema/readcheck.py``), as
    ``tests/parity.py::ParityEngine._undeclared`` does: a from-chain userset
    ``folder#r1`` built by ``_subject_candidates`` from ``r1 from parent`` is undeclared
    when ``folder`` declares no ``r1``."""
    sp, st, _ = subject
    return st not in types or (sp not in (None, '...') and (st, sp) not in ast)


# ---------------------------------------------------------------------------
# Graph-side checkers (take the result so the tamper tests can corrupt it)
# ---------------------------------------------------------------------------

def _gnode_id(widx, pred, entity_type, name, ids=None):
    """The node id, or None. ``ids`` is the caller's memo for ONE state of ONE index: never
    keep it past a write, a remembered "no such node" lets a check pass (TK-331)."""
    key = (pred, entity_type, name)
    if ids is not None and key in ids:
        return ids[key]
    try:
        nid = widx.idx.node(pred, entity_type, name, create_if_missing=False).id
    except KeyError:
        nid = None
    if ids is not None:
        ids[key] = nid
    return nid


def _is_leaf_pred(pred: str) -> bool:
    """Internal leaf-family storage predicate (``rel.idx``). NOT the bare-entity
    sentinel ``'...'``, which also contains dots."""
    return pred != '...' and '.' in pred


def _check_graph_forward(widx, ast, oc, subject, objects, res, ids=None):
    sp, st, sn = subject
    for nid in res.node_ids:                                    # G2 soundness sweep
        node = widx._node_by_id(nid)
        assert node is not None, f'graph.lookup{subject}: dead node id {nid}'
        assert not _is_leaf_pred(node.predicate), (
            f'graph.lookup{subject}: internal leaf-family storage node '
            f'{node.type}:{node.name}#{node.predicate} leaked into a forward result '
            f'(BL-2: leaf families are storage-internal; this was a tolerated skip '
            f'until 2026-08-21 -- see tests/test_reg18_leaf_name_read_leak.py)')
        if (node.type, node.predicate) not in ast:
            continue                        # non-relation internal node (e.g. middles)
        assert oc(sp, st, sn, node.predicate, node.type, node.name), (
            f'graph.lookup{subject} leaked {node.type}:{node.name}#{node.predicate} '
            f'(oracle says no access)')
    for (t, n, p) in res.implicit_keys:                         # G2, the key channel (TK144)
        assert not _is_leaf_pred(p) and n != '*', (
            f'graph.lookup{subject}: implicit key {t}:{n}#{p} is a leaf family or a star')
        assert _gnode_id(widx, p, t, n, ids) is None, (
            f'graph.lookup{subject}: implicit key {t}:{n}#{p} HAS a node (ids carry those)')
        assert oc(sp, st, sn, p, t, n), (
            f'graph.lookup{subject} leaked implicit {t}:{n}#{p} (oracle says no access)')
    assert not res.implicit_excluded_keys, (
        f'graph.lookup{subject}: forward results carry no exclusions, got '
        f'{res.implicit_excluded_keys}')
    for (rel, ot, on) in objects:                               # G1 exactness
        expected = oc(sp, st, sn, rel, ot, on)
        marker = (ot, rel, 'all') in res.markers
        if on == '*':
            got = marker
        else:
            nid = _gnode_id(widx, rel, ot, on, ids)
            got = ((nid is not None and nid in res.node_ids)
                   or (ot, on, rel) in res.implicit_keys or marker)
        assert got == expected, (
            f'graph.lookup{subject} vs oracle on {rel} {ot}:{on}: '
            f'graph={got} oracle={expected}')


def _check_graph_reverse(widx, oc, subjects, obj, res, ids=None):
    rel, ot, on = obj
    markers_any = {(t, p) for (t, p, v) in res.markers if v == 'any'}
    for nid in res.node_ids:                                    # G4 soundness sweep
        node = widx._node_by_id(nid)
        assert node is not None, f'graph.lookup_reverse{obj}: dead node id {nid}'
        assert not _is_leaf_pred(node.predicate), (
            f'graph.lookup_reverse{obj}: internal leaf node '
            f'{node.type}:{node.name}#{node.predicate} leaked into a reverse result')
        assert oc(node.predicate, node.type, node.name, rel, ot, on), (
            f'graph.lookup_reverse{obj} leaked subject '
            f'{node.type}:{node.name}#{node.predicate} (oracle says no access)')
    for nid in res.excluded_node_ids:                           # G4 neg sweep
        node = widx._node_by_id(nid)
        assert node is not None, f'graph.lookup_reverse{obj}: dead excluded id {nid}'
        assert (node.type, node.predicate) in markers_any, (
            f'graph.lookup_reverse{obj}: excluded {node.type}:{node.name} is not '
            f'covered by any marker (neg outside starred shapes)')
        assert not oc(node.predicate, node.type, node.name, rel, ot, on), (
            f'graph.lookup_reverse{obj}: excluded subject {node.type}:{node.name}'
            f'#{node.predicate} is oracle-TRUE (wrong exclusion)')
    for (t, n, p) in res.implicit_keys:                         # G4, key channel (TK144)
        assert not _is_leaf_pred(p) and n != '*' and p != '...', (
            f'graph.lookup_reverse{obj}: implicit key {t}:{n}#{p} is not a concrete userset')
        assert _gnode_id(widx, p, t, n, ids) is None, (
            f'graph.lookup_reverse{obj}: implicit key {t}:{n}#{p} HAS a node')
        assert oc(p, t, n, rel, ot, on), (
            f'graph.lookup_reverse{obj} leaked implicit subject {t}:{n}#{p}')
    for (t, n, p) in res.implicit_excluded_keys:
        assert (t, p) in markers_any and _gnode_id(widx, p, t, n, ids) is None, (
            f'graph.lookup_reverse{obj}: implicit exclusion {t}:{n}#{p} is marker-'
            f'uncovered or has a node')
        assert not oc(p, t, n, rel, ot, on), (
            f'graph.lookup_reverse{obj}: implicit exclusion {t}:{n}#{p} is oracle-TRUE')
    for (sp, stype, sn) in subjects:                               # G3 exactness
        expected = oc(sp, stype, sn, rel, ot, on)
        if sn == '*':
            got = (stype, sp) in markers_any
        else:
            nid = _gnode_id(widx, sp, stype, sn, ids)
            got = ((nid is not None and nid in res.node_ids)
                   or (stype, sn, sp) in res.implicit_keys) or (
                (stype, sp) in markers_any
                and not (nid is not None and nid in res.excluded_node_ids)
                and (stype, sn, sp) not in res.implicit_excluded_keys)
        assert got == expected, (
            f'graph.lookup_reverse{obj} vs oracle on subject ({sp},{stype},{sn}): '
            f'graph={got} oracle={expected}')


# ---------------------------------------------------------------------------
# Set-side checkers
# ---------------------------------------------------------------------------

def _listed(oc, unlisted):
    """TK-304: the set side's reference oracle. A subject ``unlisted`` says ``check``
    refuses (an undeclared subject relation) is never LISTED by ``expand`` /
    ``lookup_reverse``, whatever the oracle says of it; every other subject is the oracle's
    answer. ``unlisted`` is ``None`` for the tamper tests' direct calls (plain oracle)."""
    if unlisted is None:
        return oc

    def ref(sp, st, sn, *obj):
        return False if unlisted((sp, st, sn)) else oc(sp, st, sn, *obj)
    return ref


def _check_set_expand(se, oc, subjects, obj, m, unlisted=None):
    rel, ot, on = obj
    oc = _listed(oc, unlisted)
    for uid in m.pos:                                           # S2 pos sweep
        t, n, p = se.interner.key(uid)
        assert oc(p, t, n, rel, ot, on), (
            f'set.expand{obj} [{se.ops.name}]: pos member {t}:{n}#{p} is oracle-false')
    for uid in m.neg:                                           # S2 neg sweep
        t, n, p = se.interner.key(uid)
        assert (t, p) in m.stars, (
            f'set.expand{obj} [{se.ops.name}]: neg member {t}:{n}#{p} outside stars')
        assert not oc(p, t, n, rel, ot, on), (
            f'set.expand{obj} [{se.ops.name}]: neg member {t}:{n}#{p} is oracle-TRUE')
    for (t, n, p) in m.ipos:                                    # S2, key channel (TK144)
        assert se.interner.get(t, n, p) is None and n != '*' and p != '...', (
            f'set.expand{obj} [{se.ops.name}]: ipos key {t}:{n}#{p} is interned or not a '
            f'concrete userset')
        assert (t, p) not in m.stars and oc(p, t, n, rel, ot, on), (
            f'set.expand{obj} [{se.ops.name}]: ipos key {t}:{n}#{p} is star-covered or '
            f'oracle-false')
    for (t, n, p) in m.ineg:
        assert se.interner.get(t, n, p) is None and (t, p) in m.stars, (
            f'set.expand{obj} [{se.ops.name}]: ineg key {t}:{n}#{p} is interned or outside stars')
        assert not oc(p, t, n, rel, ot, on), (
            f'set.expand{obj} [{se.ops.name}]: ineg key {t}:{n}#{p} is oracle-TRUE')
    for (sp, stype, sn) in subjects:                               # S1 exactness
        expected = oc(sp, stype, sn, rel, ot, on)
        if sn == '*':
            got = (stype, sp) in m.stars
            assert got == expected, (
                f'set.expand{obj} [{se.ops.name}] star shape ({stype},{sp}): '
                f'stars={got} oracle={expected}')
            continue
        uid = se.interner.get(stype, sn, sp)
        if uid is None:
            # uninterned subject (entity or userset): star coverage, or -- since TK144 --
            # the KEY channel: OpenFGA's implicit userset self-relation makes an
            # uninterned userset a member (on an empty store, ``doc:d1#viewer`` of
            # ``doc:d1``), and ``expand`` never interns on read, so it lists such keys in
            # ``ipos`` / excludes them in ``ineg``. Before TK144 (the X3 fix) every
            # oracle-true userset subject was interned or star-covered.
            got = m.contains_key((stype, sn, sp))
        elif sp == '...':
            got = m.contains_entity(uid, stype)
        else:
            got = m.contains_userset(uid, (stype, sp))
        assert got == expected, (
            f'set.expand{obj} [{se.ops.name}] vs oracle on subject ({sp},{stype},{sn}): '
            f'set={got} oracle={expected}')


def _check_set_reverse(se, oc, subjects, obj, m, res, unlisted=None):
    rel, ot, on = obj
    oc = _listed(oc, unlisted)
    # S3: the exact render of expand (TK139: neg carried as excluded_node_ids)
    assert res.node_ids == set(m.pos), (
        f'set.lookup_reverse{obj} [{se.ops.name}]: node_ids != expand.pos')
    assert res.markers == set(m.stars), (
        f'set.lookup_reverse{obj} [{se.ops.name}]: markers != expand.stars')
    assert res.excluded_node_ids == set(m.neg), (
        f'set.lookup_reverse{obj} [{se.ops.name}]: excluded_node_ids '
        f'{res.excluded_node_ids} != expand.neg {set(m.neg)}')
    assert res.implicit_keys == set(m.ipos) and res.implicit_excluded_keys == set(m.ineg), (
        f'set.lookup_reverse{obj} [{se.ops.name}]: the key channel != expand.ipos/ineg')
    for (t, n, p) in res.implicit_keys:                         # key channel (TK144)
        assert oc(p, t, n, rel, ot, on), (
            f'set.lookup_reverse{obj} [{se.ops.name}] leaked implicit {t}:{n}#{p}')
    for (t, n, p) in res.implicit_excluded_keys:
        assert (t, p) in res.markers and not oc(p, t, n, rel, ot, on), (
            f'set.lookup_reverse{obj} [{se.ops.name}] implicit exclusion {t}:{n}#{p} is '
            f'marker-uncovered or oracle-true')
    for nid in res.node_ids:                                    # soundness
        t, n, p = se.interner.key(nid)
        assert oc(p, t, n, rel, ot, on), (
            f'set.lookup_reverse{obj} [{se.ops.name}] leaked {t}:{n}#{p}')
    for nid in res.excluded_node_ids:                           # exclusion soundness
        t, n, p = se.interner.key(nid)
        assert n != '*' and (t, p) in res.markers and not oc(p, t, n, rel, ot, on), (
            f'set.lookup_reverse{obj} [{se.ops.name}] excluded {t}:{n}#{p}, which is '
            f'star-only, marker-uncovered, or oracle-true')
    for (sp, stype, sn) in subjects:                               # two-sided exactness
        expected = oc(sp, stype, sn, rel, ot, on)
        if sn == '*':
            got = (stype, sp) in res.markers
        else:
            uid = se.interner.get(stype, sn, sp)
            got = ((uid is not None and uid in res.node_ids)
                   or (stype, sn, sp) in res.implicit_keys) or (
                (stype, sp) in res.markers
                and not (uid is not None and uid in res.excluded_node_ids)
                and (stype, sn, sp) not in res.implicit_excluded_keys)
        assert got == expected, (
            f'set.lookup_reverse{obj} [{se.ops.name}] vs oracle on subject '
            f'({sp},{stype},{sn}): set={got} oracle={expected} (node_ids, or a marker '
            f'minus excluded_node_ids)')


def _check_set_forward(se, oc, subject, objects, res):
    sp, st, sn = subject
    for nid in res.node_ids:                                    # S4 soundness
        t, n, p = se.interner.key(nid)
        assert oc(sp, st, sn, p, t, n), (
            f'set.lookup{subject} [{se.ops.name}] leaked {t}:{n}#{p}')
    for (t, p) in res.markers:                                  # S4 marker soundness
        assert oc(sp, st, sn, p, t, '*'), (
            f'set.lookup{subject} [{se.ops.name}]: marker ({t},{p}) is oracle-false '
            f'for the intensional star-object query')
    for nid in res.excluded_node_ids:                           # S4 exclusion soundness
        t, n, p = se.interner.key(nid)
        assert n != '*' and (t, p) in res.markers and not oc(sp, st, sn, p, t, n), (
            f'set.lookup{subject} [{se.ops.name}] excluded {t}:{n}#{p}, which is '
            f'star-only, marker-uncovered, or oracle-true')
    for (t, n, p) in res.implicit_keys:                         # key channel (TK144)
        assert se.interner.get(t, n, p) is None and oc(sp, st, sn, p, t, n), (
            f'set.lookup{subject} [{se.ops.name}] implicit {t}:{n}#{p} is interned or '
            f'oracle-false')
    for (t, n, p) in res.implicit_excluded_keys:
        assert (se.interner.get(t, n, p) is None and (t, p) in res.markers
                and not oc(sp, st, sn, p, t, n)), (
            f'set.lookup{subject} [{se.ops.name}] implicit exclusion {t}:{n}#{p} is '
            f'interned, marker-uncovered or oracle-true')
    for (rel, ot, on) in objects:
        expected = oc(sp, st, sn, rel, ot, on)
        if on == '*':
            got = (ot, rel) in res.markers
            assert got == expected, (
                f'set.lookup{subject} [{se.ops.name}] star object ({ot},{rel}): '
                f'marker={got} oracle={expected}')
            continue
        nid = se.interner.get(ot, on, rel)
        # TK116: a marker covers every object EXCEPT its excluded ids (a `but not` under
        # an object wildcard, graph-refused schemas only).
        covered = ((nid is not None and nid in res.node_ids)
                   or (ot, on, rel) in res.implicit_keys) or (
            (ot, rel) in res.markers and nid not in res.excluded_node_ids
            and (ot, on, rel) not in res.implicit_excluded_keys)
        # Exact over ALL candidates since the X1 fix: every tuple-anchored object
        # key is write-time interned (TTU/Computed reverse deps included), and the
        # only remaining truth source for an uninterned key is star-object
        # coverage, which the intensional markers carry exactly.
        assert covered == expected, (
            f'set.lookup{subject} [{se.ops.name}] vs oracle on {rel} {ot}:{on}: '
            f'set={covered} oracle={expected}')


# ---------------------------------------------------------------------------
# Bitmap-side checkers (B1, B2): by NAME, as a caller of ``BitmapStore`` sees a result
# ---------------------------------------------------------------------------

def _check_bitmap_parts(what, truth, declared, candidates, keys, markers, excluded):
    """One result of three parts against ``truth(type, name, predicate)``. ``candidates`` are
    ``(type, name, predicate)`` keys, a name of ``'*'`` asking for the marker."""
    for (t, n, p) in keys:
        assert n != '*' and declared(t, p), f'{what}: {t}:{n}#{p} is a star or undeclared'
        assert truth(t, n, p), f'{what} leaked {t}:{n}#{p} (oracle says no access)'
    for (t, p) in markers:
        assert declared(t, p) and truth(t, '*', p), f'{what}: marker ({t},{p}) is oracle-false'
    for (t, n, p) in excluded:
        assert n != '*' and (t, p) in markers and (t, n, p) not in keys, (
            f'{what} excluded {t}:{n}#{p}, which is star-only, listed or marker-uncovered')
        assert not truth(t, n, p), f'{what} excluded {t}:{n}#{p}, which is oracle-TRUE'
    for (t, n, p) in candidates:
        expected = truth(t, n, p)
        got = (t, p) in markers if n == '*' else (t, n, p) in keys or (
            (t, p) in markers and (t, n, p) not in excluded)
        assert got == expected, (
            f'{what} vs oracle on {t}:{n}#{p}: bitmap={got} oracle={expected}')


def _check_bitmap_forward(store, ast, oc, subject, objects, res):
    _check_bitmap_parts(
        f'bitmap.lookup{subject}', lambda t, n, p: oc(*subject, p, t, n),
        lambda t, p: (t, p) in ast, [(ot, on, rel) for (rel, ot, on) in objects],
        store.result_keys(res), res.markers, store.excluded_keys(res))


def _check_bitmap_reverse(store, ast, oc, subjects, obj, unlisted):
    m, res = store.expand(*obj), store.lookup_reverse(*obj)
    parts = store.result_keys(res), res.markers, store.excluded_keys(res)
    assert (m.keys, m.markers, m.excluded_keys) == parts, (
        f'bitmap.lookup_reverse{obj} != expand: {parts} != {m}')
    oc = _listed(oc, unlisted)
    _check_bitmap_parts(
        f'bitmap.lookup_reverse{obj}', lambda t, n, p: oc(p, t, n, *obj),
        lambda t, p: p == '...' or (t, p) in ast,
        [(st, sn, sp) for (sp, st, sn) in subjects], *parts)
    return parts


# ---------------------------------------------------------------------------
# The gate: seeded walk (adds + removals, drained to empty), asserting all
# surfaces on all backends against the oracle after every accepted op
# ---------------------------------------------------------------------------

def _set_lookup_refusal(se, subject):
    """TK185 step 4: ``se.lookup(*subject)`` on an undeclared subject must raise
    ``UndeclaredTypeOrRelation`` naming the subject; returns the message (compared across
    ``SetOps`` by the caller). An answer instead of the refusal is an AssertionError."""
    sp, st, _ = subject
    try:
        got = se.lookup(*subject)
    except UndeclaredTypeOrRelation as e:
        assert (e.method, e.role, e.type_name) == ('lookup', 'subject', st), (
            f'set.lookup{subject} [{se.ops.name}] refused with the wrong attributes: '
            f'{(e.method, e.role, e.type_name, e.relation)}')
        return str(e)
    raise AssertionError(f'set.lookup{subject} [{se.ops.name}] answered {got!r}; a read '
                         f'naming an undeclared subject relation must raise '
                         f'UndeclaredTypeOrRelation (DEC-16)')


class _Gate:
    """Graph + both set engines + the bitmap store in lockstep, with the full lookup-surface-vs-oracle
    assertion battery runnable at any state."""

    def __init__(self, schema, object_wc, pool, *, allow_graph_absent=False, with_graph=True):
        self.schema = schema
        try:
            if not with_graph:
                # TK-312: an explicit cost cut for a world too large to run through the graph's
                # surface battery (the Confluence world; see its test), NOT a refusal.
                raise UnsupportedByGraphIndex('graph side switched off by the caller')
            ruleset = parse_openfga_schema(schema, object_wildcard_shapes=object_wc)
            self.graph = _GraphSide(ruleset, paranoia=True)
        except (UnsupportedByGraphIndex, CyclicDerivedDependency):
            # TK116: a graph-refused schema still runs on the set engine, with the oracle
            # as its only cross-check -- so check the SET surfaces rather than skip it.
            # Opt-in: a caller that expects the graph must still see the refusal.
            if not allow_graph_absent and with_graph:
                raise
            self.graph = None
        self.sets = [_SetSide(schema, object_wc, ops) for ops in ALL_SETOPS]
        self.bitmap = _BitmapSide(schema, object_wc)
        self.ast = parse_schema_ast(schema)
        names = _names_by_type(pool)
        self.subjects = _subject_candidates(self.ast, names)
        self.objects = _object_candidates(self.ast, names)
        # TK185 step 4 (2026-11-20, DEC-16): a set-side read naming an undeclared subject
        # relation is REFUSED (UndeclaredTypeOrRelation). The from-chain candidates can be
        # undeclared on their type, so the set-side forward lookup of those subjects is a
        # pinned refusal (one message across SetOps), counted in ``set_lookup_refused``;
        # the lenient graph index still answers them against the oracle (G1/G2), and the
        # reverse surfaces still classify them (they are never a read's argument there).
        types = _declared_types(self.ast)
        self.undeclared_subjects = frozenset(
            s for s in self.subjects if _undeclared_subject(self.ast, types, s))
        self.set_lookup_refused = 0
        # TK-304 (docs/tk304-prune-undeclared-usersets-2026-11-23.md D1): the set side's
        # expand / lookup_reverse never LIST a subject check() refuses; decided from the AST,
        # on any (pred, type, name), by the same independent ``_undeclared_subject``
        self.unlisted = lambda subj: _undeclared_subject(self.ast, types, subj)
        self.set_unlisted_true = 0
        self.derived = (self.graph.widx.schema_info.derived_families if self.graph
                        else frozenset())
        self.present: set[tuple] = set()
        self.history: list[tuple] = []
        self.set_checks = 0         # non-vacuity: set-side surface batteries actually run
        # TK142 shape counters (reach, not correctness): how often the battery actually saw
        # an EXCLUSION. S3/G3/G4's exclusion halves only bite on a state where some
        # `expand(obj).neg` is non-empty, and on 2026-10-14 zero of 4,564 S3 calls across
        # the fixed gates had one, so a dropped `lookup_reverse` exclusion stayed green
        # (docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md). Gates that exist to cover
        # exclusions assert these are > 0, so a seed or pool drift that loses the shape is
        # a red with instructions, never a silent loss.
        #   set_reverse_neg              set-side expand(obj) with a non-empty neg (S3 runs)
        #   set_reverse_neg_graph_joined the same, counted only while the graph is joined:
        #                                the INDEPENDENT instrument for the graph half
        #   graph_reverse_excl           graph lookup_reverse with non-empty excluded_node_ids
        #                                (the subject's own output, so a corroborator only)
        #   set_forward_excl             set-side forward lookup with non-empty
        #                                excluded_node_ids (was asserted > 0 per refused owc
        #                                family by the TK116 module until TK-320 retired
        #                                that walk with the schemas it ran on)
        self.set_reverse_neg = 0
        self.set_reverse_neg_graph_joined = 0
        self.graph_reverse_excl = 0
        self.set_forward_excl = 0
        # the bitmap store's own counters, the same two shapes and its refusals
        self.bitmap_checks = self.bitmap_reverse_excl = self.bitmap_lookup_refused = 0

    def apply(self, op, raw):
        first = self.graph or self.sets[0]
        ok = first.apply(raw, op)
        for side in [*self.sets, self.bitmap]:
            if side is first:
                continue
            ok_s = side.apply(raw, op)
            assert ok_s == ok, (
                f'accept/reject divergence on {op} {raw}: graph={ok} {side.name}={ok_s}')
        if ok:
            (self.present.add if op == 'add' else self.present.discard)(raw)
            self.history.append((op, raw))
        return ok

    def assert_surfaces(self, context=''):
        oracle = Oracle(self.schema, [OracleTuple(*r) for r in self.present])
        memo = {}

        def oc(*q):
            if q not in memo:
                memo[q] = oracle.check(*q)
            return memo[q]

        ids: dict = {}      # node ids of this state only (``_gnode_id``)
        try:
            for subject in self.subjects if self.graph else ():
                _check_graph_forward(self.graph.widx, self.ast, oc, subject, self.objects,
                                     self.graph.widx.lookup(*subject), ids)
            for obj in self.objects if self.graph else ():
                res = self.graph.widx.lookup_reverse(*obj)
                if res.excluded_node_ids:
                    self.graph_reverse_excl += 1
                _check_graph_reverse(self.graph.widx, oc, self.subjects, obj, res, ids)
            refusals: dict = {}
            for side in self.sets:
                se = side.se
                self.set_checks += 1
                for subject in self.subjects:
                    if subject in self.undeclared_subjects:
                        refusals.setdefault(subject, set()).add(
                            _set_lookup_refusal(se, subject))
                        self.set_lookup_refused += 1
                        continue
                    res = se.lookup(*subject)
                    if res.excluded_node_ids:
                        self.set_forward_excl += 1
                    _check_set_forward(se, oc, subject, self.objects, res)
                for obj in self.objects:
                    m = se.expand(*obj)
                    if len(set(m.neg)):
                        self.set_reverse_neg += 1
                        if self.graph:
                            self.set_reverse_neg_graph_joined += 1
                    _check_set_expand(se, oc, self.subjects, obj, m, self.unlisted)
                    _check_set_reverse(se, oc, self.subjects, obj, m,
                                       se.lookup_reverse(*obj), self.unlisted)
                    # TK-304 reach counter: an oracle-true subject the set side must NOT
                    # list (so the pruning half of S1/S3 had something to catch)
                    self.set_unlisted_true += sum(
                        1 for s in self.undeclared_subjects if oc(*s, *obj))
            store = self.bitmap.store
            self.bitmap_checks += 1
            for subject in self.subjects:
                if subject in self.undeclared_subjects:
                    refusals.setdefault(subject, set()).add(_set_lookup_refusal(store, subject))
                    self.bitmap_lookup_refused += 1
                else:
                    _check_bitmap_forward(store, self.ast, oc, subject, self.objects,
                                          store.lookup(*subject))
            for obj in self.objects:
                _keys, _markers, excluded = _check_bitmap_reverse(
                    store, self.ast, oc, self.subjects, obj, self.unlisted)
                self.bitmap_reverse_excl += bool(excluded)
            for subject, messages in refusals.items():
                assert len(messages) == 1, (
                    f'the strict sides refuse lookup{subject} differently: {messages}')
        except AssertionError as e:
            pytest.fail(f'lookup/oracle divergence ({context}): {e}\nhistory:\n'
                        + '\n'.join(f'  {op} {raw}' for op, raw in self.history))

    def close(self):
        if self.graph:
            self.graph.close()
        for side in [*self.sets, self.bitmap]:
            side.close()


def _run_gate(schema, object_wc, pool, seed, walk_steps, *, allow_graph_absent=False,
              on_apply=None):
    gate = _Gate(schema, object_wc, pool, allow_graph_absent=allow_graph_absent)
    rng = random.Random(seed)
    present = gate.present

    def apply_all(op, raw):
        ok = gate.apply(op, raw)
        if on_apply is not None:
            on_apply(op, raw, ok)
        return ok

    def assert_state():
        gate.assert_surfaces(context=f'seed={seed}')

    for _ in range(walk_steps):
        cands = [r for r in pool if r not in present]
        if not present or (cands and rng.random() < 0.75):
            op, raw = 'add', rng.choice(cands)
        else:
            op, raw = 'remove', rng.choice(sorted(present))
        if apply_all(op, raw):
            assert_state()

    # drain to empty: removals are where the lookup surfaces were least tested
    while present:
        apply_all('remove', rng.choice(sorted(present)))
        assert_state()

    gate.close()
    return gate          # TK142: the shape counters stay readable after close()


def _assert_exclusions_reached(gate, where, recipe):
    """TK142 tripwire: a gate that exists to cover the exclusion halves of S3 and G3/G4
    must actually visit a state with an exclusion, on EVERY backend. Counts, not
    correctness: the oracle battery does the catching, this proves it had something to
    catch. ``recipe`` says how to re-pick when a pool or walk drift loses the shape."""
    assert gate.set_reverse_neg > 0 and gate.set_reverse_neg_graph_joined > 0 \
        and gate.graph_reverse_excl > 0 and gate.bitmap_reverse_excl > 0, (
            f'TK142 tripwire ({where}): the walk never reached an exclusion state '
            f'(set_reverse_neg={gate.set_reverse_neg}, set_reverse_neg_graph_joined='
            f'{gate.set_reverse_neg_graph_joined}, graph_reverse_excl='
            f'{gate.graph_reverse_excl}, bitmap_reverse_excl={gate.bitmap_reverse_excl}), so a '
            f'dropped lookup_reverse exclusion on some backend would stay green here. Do NOT '
            f'delete this assertion; re-pick: '
            f'{recipe} (docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md section 4.1).')


@pytest.mark.parametrize('seed', [0, 1])
def test_lookup_oracle_gate_wildcards(load_fga_schema, seed):
    """Pure-union wildcard schema: subject stars, userset stars, object wildcards,
    TTU from-chains, recursive group membership."""
    _run_gate(load_fga_schema('wildcards.fga'), OBJECT_WC,
              _candidate_raw_tuples(), seed, walk_steps=8)


# TK142: the boolean-gate seeds whose 8-step walk reaches an exclusion state (a `user:*
# public doc:dN` grant plus a `blocked` on the same doc). Seeds 0 and 1 reach none, even
# at 24 steps (docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md section 4.1); they stay
# for the states they have always covered.
_BOOLEAN_EXCLUSION_SEEDS = frozenset({4})


@pytest.mark.parametrize('seed', sorted({0, 1} | _BOOLEAN_EXCLUSION_SEEDS))
def test_lookup_oracle_gate_boolean(load_fga_schema, seed):
    """Boolean fixture: exclusion (viewer), intersection (restricted), TTU over a
    derived relation (inherited) -- residues, markers and excluded_node_ids live.

    TK142 (2026-10-14): seed 4 added, because seeds 0 and 1 never visit a state with a
    non-empty ``expand.neg`` (0 of 1,536 S3 calls), so the exclusion halves of S3 and G3/G4
    never bit here. On a seed in ``_BOOLEAN_EXCLUSION_SEEDS`` the walk must reach one on
    both backends (``_assert_exclusions_reached``). Measured 2026-10-14 on seed 4:
    set_reverse_neg=6, graph_reverse_excl=3.

    Sabotage, observed 2026-10-14 on ``[4]`` (docs/sabotage-procedure.md):
    * M1, ``SetEngine.lookup_reverse`` leaves ``excluded_node_ids`` empty (the pre-TK139
      body): ``lookup/oracle divergence (seed=4): set.lookup_reverse('viewer', 'doc',
      'd1') [py]: excluded_node_ids set() != expand.neg {0}``. With S3's structural
      equality also neutralised, the oracle half alone: ``set.lookup_reverse('viewer',
      'doc', 'd1') [py] vs oracle on subject (...,user,u1): set=True oracle=False``.
    * G1, ``WildcardIndex.lookup_reverse`` clears ``excluded_node_ids``: ``lookup/oracle
      divergence (seed=4): graph.lookup_reverse('viewer', 'doc', 'd1') vs oracle on
      subject (...,user,u1): graph=True oracle=False``.
    * Under both, ``[0]`` and ``[1]`` stay GREEN (the gap this closes).
    * Tripwire live, ``_BOOLEAN_EXCLUSION_SEEDS = frozenset({0})``: ``TK142 tripwire
      (gate_boolean seed=0): the walk never reached an exclusion state
      (set_reverse_neg=0, set_reverse_neg_graph_joined=0, graph_reverse_excl=0) ...``.
    """
    gate = _run_gate(load_fga_schema('boolean_wildcards.fga'), frozenset(),
                     _boolean_pool(), seed, walk_steps=8)
    if seed in _BOOLEAN_EXCLUSION_SEEDS:
        _assert_exclusions_reached(
            gate, f'gate_boolean seed={seed}',
            'replay _run_gate\'s rng over seeds 0..11 on the set engine alone and pick a '
            'seed whose walk has a non-empty expand(obj).neg (the scout\'s p3 recipe)')


# TK142: the demorgans walk length that must reach an exclusion state (seed 0). The 6-step
# walk reaches none; it stays for its drain states.
_DEMORGANS_EXCLUSION_STEPS = 12


@pytest.mark.parametrize('walk_steps', sorted({6, _DEMORGANS_EXCLUSION_STEPS}))
def test_lookup_oracle_gate_demorgans_reverse(load_fga_schema, walk_steps):
    """Nested exclusions + TTU-over-derived chains (demorgans_reverse.fga).

    TK142 (2026-10-14): the 6-step walk (kept, for its drain states) never visits a state
    with a non-empty ``expand.neg`` (0 of 700 S3 calls): it adds ``doc:dc1 labels attr:at1``
    and ``doc:* _all_docs cond:c1`` (the wrong object type), never ``doc:* _all_docs
    attr:at1``. The 12-step walk keeps the 6-step walk as a prefix and must reach an
    exclusion on both backends (``_assert_exclusions_reached``). Measured 2026-10-14 at 12
    steps: set_reverse_neg=8, graph_reverse_excl=4; every seed 0..11 reaches the shape at 12
    steps, so the choice is robust to small drift.

    Sabotage, observed 2026-10-14 on ``[12]`` (docs/sabotage-procedure.md):
    * M1 (exclusions dropped by ``SetEngine.lookup_reverse``): ``lookup/oracle divergence
      (seed=0): set.lookup_reverse('does_not_label', 'attr', 'at1') [py]:
      excluded_node_ids set() != expand.neg {9}``; oracle half alone (structural equality
      neutralised): ``... [py] vs oracle on subject (...,doc,dc1): set=True oracle=False``.
    * G1 (cleared by ``WildcardIndex.lookup_reverse``): ``lookup/oracle divergence
      (seed=0): graph.lookup_reverse('does_not_label', 'attr', 'at1') vs oracle on subject
      (...,doc,dc1): graph=True oracle=False``.
    * Under both, ``[6]`` stays GREEN (the gap this closes).
    * Tripwire live, ``_DEMORGANS_EXCLUSION_STEPS = 6``: ``TK142 tripwire
      (gate_demorgans_reverse walk_steps=6): the walk never reached an exclusion state
      (set_reverse_neg=0, set_reverse_neg_graph_joined=0, graph_reverse_excl=0) ...``.
    """
    schema = load_fga_schema('demorgans_reverse.fga')
    gate = _run_gate(schema, frozenset(), _demorgan_pool(schema), seed=0,
                     walk_steps=walk_steps)
    if walk_steps == _DEMORGANS_EXCLUSION_STEPS:
        _assert_exclusions_reached(
            gate, f'gate_demorgans_reverse walk_steps={walk_steps}',
            'raise walk_steps, or replay _run_gate\'s rng on the set engine alone to find '
            'a seed whose walk has a non-empty expand(obj).neg (the scout\'s p3 recipe)')


# ---------------------------------------------------------------------------
# G4 (deviations 2026-07-17): the lookup-surface battery over GENERATED schemas
# (schema_asts, with the G2 concrete-userset leaf) instead of only the 5 handwritten
# fixtures with fixed seeds. A drawn op sequence is applied through the gate's graph +
# both set backends, and the full two-sided surface battery runs after every accepted op.
# Low example count: the brute-force oracle reference is expensive, so this is a safety
# net, not a load test.
#
# ⚠ CORRECTED 2026-08-10. This block used to read "Object wildcards are not used
# (schema_asts never emits them), so the graph always joins". That stopped being true the
# moment ``schema_asts`` began DRAWING the TTU tupleset (plan item 1b (c)): the tupleset can
# now carry ``[doc:*]``, and a star tupleset over a derived TTU target is a decision-15 scope
# refusal (``UnsupportedByGraphIndex``). This test then died on gate construction. It is an
# INTERMITTENT failure -- no profile here sets ``derandomize``, so whether a run hits it
# depends on the draw, and the first full-suite run after (c) landed passed by luck.
# The refusal is now caught and asserted to be a RECORDED rejection family (genswarm's
# ``match_rejection``), never swallowed, and ``test_..._graph_join_rate`` below floors how
# often the gate actually runs -- because a test that skips every draw reports success.
#
# Fuzzes the FULL generated schema space (usersets ON, TTU-in-boolean-arm ON). Until
# 2026-07-17 this gate excluded userset leaves + TTU boolean arms (`allow_usersets=False`,
# `ttu_in_boolean=False`) to dodge a graph completeness gap in the X4/D2/upos family:
# userset-subject membership was not fully propagated through a derived relation (graph=False
# where set + oracle=True), needing a userset subject, a derived relation referencing the
# relation that holds the userset, and -- in one variant -- a wildcard star arm or a TTU
# boolean arm. That gap is now FIXED (the ``processor._leaf_concretes`` upos lift, both the
# derived-computed and derived-userset branches) and pinned by strict regression tests
# ``test_graph_from_chain_userset_through_boolean_ttu_arm``,
# ``test_graph_userset_subject_through_derived_wildcard_gap``, and
# ``test_graph_userset_member_through_granted_userset_over_derived`` below, so the exclusion
# is retired. The gate now fuzzes booleans, Computed, whole-definition + boolean-arm TTU, AND
# userset leaves over generated derived schemas on the lookup surfaces (deviations 2026-07-17).
# ---------------------------------------------------------------------------

@settings(max_examples=_GATE_MAX_EXAMPLES, deadline=None,
          suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(ast=schema_asts(), data=st.data())
def test_lookup_oracle_gate_generated_schemas(ast, data):
    pool = _op_pool(ast)
    assume(pool)
    schema = unparse_schema_ast(ast)
    ops = data.draw(st.lists(st.sampled_from(pool), min_size=1, max_size=4, unique=True))
    try:
        gate = _Gate(schema, frozenset(), pool)
    except UnsupportedByGraphIndex as exc:
        # A drawn star tupleset can put the graph out of fragment (see the block comment).
        # Assert the refusal is one of the RECORDED families rather than swallowing it: an
        # unrecognised rejection is a real finding and must fail here, not vanish into an
        # `assume`. The join rate is floored by the test below.
        assert match_rejection(exc) is not None, (
            f'UNRECORDED graph scope rejection on a generated schema -- this is either a '
            f'new rejection family that belongs in genswarm.REJECTION_WITNESSES, or a '
            f'genuine compile bug. Do not silence it.\nschema:\n{schema}\nexc: {exc}')
        # TK-320 (DEC-29, 2026-12-09): the set engine refuses a graph-refused schema too
        # (it used to run it with the oracle as its only cross-check, TK116), so there is
        # no set-only gate to drive: assert the refusal is shared, then skip the draw.
        with pytest.raises(UnsupportedByGraphIndex):
            SetEngine(_fresh_session(), 'g', schema)
        assume(False)
    try:
        gate.assert_surfaces(context='generated: initial')
        for raw in ops:
            if gate.apply('add', raw):
                gate.assert_surfaces(context=f'generated: after add {raw}')
        for raw in list(gate.present):
            if gate.apply('remove', raw):
                gate.assert_surfaces(context=f'generated: after remove {raw}')
    finally:
        gate.close()


def test_lookup_oracle_gate_generated_schemas_graph_join_rate():
    """★ The non-vacuity floor for the gate above: it must actually RUN, not just skip.

    The gate now returns early when a drawn schema is out of the graph's fragment. That is
    correct -- but a test that returns early on EVERY draw passes while asserting nothing,
    which is this repo's named house failure mode. So measure the rate directly, driving
    ``_schema_ast`` through the seeded ``_RandomChoices`` seam (the SAME body
    ``schema_asts`` uses, not a copy of it -- a copy would drift and the floor would then
    be measuring the wrong generator).

    Provenance, measured 2026-08-10 over these exact 240 seeds: **join 195/240 = 81%**.
    The sweep is fully deterministic (seeded ``random.Random(seed)`` for seed in range(240)),
    so there is NO draw noise and the floor can sit close to the observed value instead of
    being padded down into uselessness.

    ⚠ **The floor was first written at 40% and that was wrong** -- worth recording, because
    the error is instructive rather than embarrassing. 40% is unreachable by any plausible
    weakening: pinning every draw to the WORST tupleset kind still joins 46%, so the floor
    could not have failed and would have been a check with no content. Per-kind join rates,
    120 seeds each: ``plain``/``union``/``intersection``/``multitype``/``negonly-multitype``
    100%, ``wildcard``/``multitype-wildcard`` 50%, ``negonly-star`` 49%.

    Sabotage (docs/sabotage-procedure.md) -- narrowest plausible weakening is pinning the
    tupleset to its most-rejected kind, which is what an over-eager (c) change would do.
    Literal observed output at the 60% floor:

        AssertionError: only 112/240 = 46% of generated schemas join the graph index
        (floor 60%); test_lookup_oracle_gate_generated_schemas is skipping most draws
        and asserting nothing

    Do not lower this floor to make a change pass; find out why the fragment shrank.

    ⚠ TK106 (2026-09-26): the provenance, per-kind rates and sabotage above are PRE-TK106
    HISTORY. ``intersection`` / ``negonly-multitype`` / ``negonly-star`` left
    ``tests/test_hypothesis.py::_TUPLESET_BODIES`` (a tupleset must be direct; refused at
    parse time). RE-MEASURED 2026-09-26 over the same 240 seeds on the 5-body table:
    **join 185/240 = 77%**, rejected 55 (all recorded star-tupleset families), 0 empty
    pools. Per-kind, 120 seeds each with the tupleset pinned: ``plain`` / ``multitype`` /
    ``union`` 100%, ``wildcard`` / ``multitype-wildcard`` 60/120 = 50%. The floor stays at
    60% and ``rejected > 0`` still holds via the two star bodies. RE-OBSERVED sabotage,
    2026-09-26, pinning every draw to ``'wildcard'`` (``tupleset_kind = 'wildcard'`` in
    ``_schema_ast``), ``1 failed``:

        AssertionError: only 116/240 = 48% of generated schemas join the graph index
        (floor 60%); test_lookup_oracle_gate_generated_schemas is skipping most draws
        and asserting nothing
    """
    joined = rejected = 0
    for seed in range(240):
        ast = _schema_ast(_RandomChoices(random.Random(seed)))
        pool = _op_pool(ast)
        if not pool:
            continue
        schema = unparse_schema_ast(ast)
        try:
            gate = _Gate(schema, frozenset(), pool)
        except UnsupportedByGraphIndex as exc:
            assert match_rejection(exc) is not None, (
                f'UNRECORDED graph scope rejection: {exc}\nschema:\n{schema}')
            rejected += 1
            continue
        gate.close()
        joined += 1

    total = joined + rejected
    assert total > 0, 'vacuous: no generated schema produced a non-empty op pool'
    pct = 100 * joined // total
    assert pct >= 60, (
        f'only {joined}/{total} = {pct}% of generated schemas join the graph index '
        f'(floor 60%); test_lookup_oracle_gate_generated_schemas is skipping most '
        f'draws and asserting nothing')
    assert rejected > 0, (
        f'all {total} draws joined, so the rejection branch above is never exercised and '
        f'its match_rejection assertion is dead code -- the tupleset draw should be '
        f'producing out-of-fragment star tuplesets. Did {_TUPLESET_KINDS} shrink?')


def _exclusion_witness(schema, pool, objects):
    """TK142: the first two-op WITNESS of an exclusion state in ``pool``, or None.

    A witness is one star tuple ``s`` and one concrete tuple ``c`` on the same object
    ``(type, name)`` such that, with both added, some set-side ``expand(obj).neg`` is
    non-empty. The search runs on a fresh PySets set engine alone and leaves it empty. It
    reads ``expand``, never ``lookup_reverse``, so it is independent of the surfaces the
    witness then exercises: a mutant that drops a ``lookup_reverse`` exclusion does not
    change which witnesses are found, and one that loses ``expand.neg`` finds none, which
    the caller's count tripwire turns into a loud red."""
    side = _SetSide(schema, frozenset(), ALL_SETOPS[0])
    try:
        for s in (r for r in pool if r[2] == '*'):
            for c in pool:
                if c[2] == '*' or (c[4], c[5]) != (s[4], s[5]):
                    continue
                ok_s = side.apply(s, 'add')
                ok_c = side.apply(c, 'add')
                hit = ok_s and ok_c and any(len(set(side.se.expand(*o).neg))
                                            for o in objects)
                if ok_c:
                    side.apply(c, 'remove')
                if ok_s:
                    side.apply(s, 'remove')
                if hit:
                    return s, c
    finally:
        side.close()
    return None


# TK142: how many GRAPH-JOINED generated schemas with an exclusion witness the test below
# must exercise. Seeds 11 and 28 today (2026-10-14); a graph-refused seed (4) is skipped
# after asserting the set engine refuses it too (TK-320; it ran set-only until 2026-12-09).
_WITNESS_JOINED_WANT = 2


def test_lookup_oracle_gate_generated_schemas_exclusion_witness():
    """★ TK142: the full lookup battery on GENERATED schemas, at a state that carries an
    exclusion, deterministically.

    ``test_lookup_oracle_gate_generated_schemas`` (6 hypothesis examples) reaches a
    non-empty ``expand.neg`` about once in 240 draws, and only 18/240 generated schemas have
    ANY two-op state with one (docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md section
    4.2), so the exclusion halves of S3 and G3/G4 were effectively untested on generated
    schemas. This walks the SAME generator body (``_schema_ast`` through the seeded
    ``_RandomChoices`` seam, as the join-rate floor above does), searches each schema for an
    exclusion witness (``_exclusion_witness``), and on every witness runs
    ``_Gate.assert_surfaces`` (graph when it joins, both SetOps, oracle two-sided) after
    ``add s``, ``add c``, ``remove c``, ``remove s``. It stops after
    ``_WITNESS_JOINED_WANT`` graph-joined witnesses.

    Tripwires: that many graph-joined witnesses were found, and summed over them the set
    side saw a ``neg`` while the graph was joined (the independent instrument) and the graph
    returned a non-empty ``excluded_node_ids``. Measured 2026-10-14: witnesses at seeds 4
    (graph refused), 11 and 28 (graph joined).

    Sabotage, observed 2026-10-14 (docs/sabotage-procedure.md):
    * M1 (exclusions dropped by ``SetEngine.lookup_reverse``), red at the refused witness:
      ``lookup/oracle divergence (witness seed=4 add ('...', 'user', 'u1', 'r0', 'doc',
      'd1')): set.lookup_reverse('r1', 'doc', 'd1') [py]: excluded_node_ids set() !=
      expand.neg {2}``; oracle half alone (structural equality neutralised): ``...
      set.lookup_reverse('r1', 'doc', 'd1') [py] vs oracle on subject (...,user,u1):
      set=True oracle=False (node_ids, or a marker minus excluded_node_ids)``.
    * G1 (cleared by ``WildcardIndex.lookup_reverse``), seed 4 passes (graph refused) and
      the first joined witness is red: ``lookup/oracle divergence (witness seed=11 add
      ('...', 'user', 'u1', 'r3', 'doc', 'd1')): graph.lookup_reverse('r3', 'doc', 'd1')
      vs oracle on subject (...,user,u1): graph=True oracle=False``.
    * Tripwire live, the search refusing every pair (``c[2] == '*'`` -> ``!=``): ``TK142
      tripwire: only 0 graph-joined generated schemas with an exclusion witness in 240
      seeds (want 2; refused witnesses []) ...``.
    * Tripwire live, the op sequence dropping the concrete tuple (``add s, remove s``):
      ``TK142 tripwire: the graph-joined witnesses [11, 28] reached no exclusion state
      (set_reverse_neg_graph_joined=0, graph_reverse_excl=0), so the graph half went
      unexercised.``
    """
    joined, refused = [], []
    neg_joined = graph_excl = 0
    for seed in range(240):
        if len(joined) >= _WITNESS_JOINED_WANT:
            break
        ast = _schema_ast(_RandomChoices(random.Random(seed)))
        pool = _op_pool(ast)
        if not pool:
            continue
        schema = unparse_schema_ast(ast)
        objects = _object_candidates(parse_schema_ast(schema), _names_by_type(pool))
        try:
            parse_openfga_schema(schema)
        except UnsupportedByGraphIndex as exc:
            assert match_rejection(exc) is not None, (
                f'UNRECORDED graph scope rejection: {exc}\nschema:\n{schema}')
            # TK-320 (DEC-29): a refused schema is refused by the set engine too, so no
            # witness search or set-only run exists for it (it ran set-only until
            # 2026-12-09, seed 4); record the shared refusal and move on.
            with pytest.raises(UnsupportedByGraphIndex):
                SetEngine(_fresh_session(), 'g', schema)
            refused.append((seed,))
            continue
        witness = _exclusion_witness(schema, pool, objects)
        if witness is None:
            continue
        gate = _Gate(schema, frozenset(), pool)
        s, c = witness
        try:
            for op, raw in (('add', s), ('add', c), ('remove', c), ('remove', s)):
                assert gate.apply(op, raw), f'witness seed={seed}: {op} {raw} rejected'
                gate.assert_surfaces(context=f'witness seed={seed} {op} {raw}')
        finally:
            gate.close()
        assert not gate.present, f'witness seed={seed}: the store did not drain'
        joined.append((seed, s, c))
        neg_joined += gate.set_reverse_neg_graph_joined
        graph_excl += gate.graph_reverse_excl

    assert len(joined) >= _WITNESS_JOINED_WANT, (
        f'TK142 tripwire: only {len(joined)} graph-joined generated schemas with an '
        f'exclusion witness in 240 seeds (want {_WITNESS_JOINED_WANT}; refused witnesses '
        f'{[w[0] for w in refused]}). The generator or the set engine\'s neg lost the '
        f'starred-exclusion shape; find out which before touching this number.')
    assert neg_joined > 0 and graph_excl > 0, (
        f'TK142 tripwire: the graph-joined witnesses {[w[0] for w in joined]} reached no '
        f'exclusion state (set_reverse_neg_graph_joined={neg_joined}, '
        f'graph_reverse_excl={graph_excl}), so the graph half went unexercised.')


# TK185 step 4 (2026-11-20): a from-chain userset undeclared on its type. ``r2: r1 from
# parent`` with ``parent: [doc, folder]`` makes ``_subject_candidates`` build ``folder#r1``,
# and ``folder`` declares only ``r0`` (the shape the generated-schema gate drew first).
_UNDECLARED_FROM_CHAIN_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define r0: [user]
type doc
  relations
    define parent: [doc, folder]
    define r1: [user]
    define r2: r1 from parent
"""


def test_lookup_oracle_gate_undeclared_from_chain_subject_refused():
    """TK185 step 4 (2026-11-20, DEC-16): the gate's set-side forward lookup of a
    from-chain userset undeclared on its type is a PINNED REFUSAL on both ``SetOps`` (one
    message, ``role='subject'``), while the lenient graph index still answers it against the
    oracle and every declared subject keeps the full S4 battery. The generated-schema gate
    meets this shape only on some draws, so this is its deterministic reach: the gate must
    have refused exactly the undeclared candidates, at every state, and nothing else.

    Sabotage, observed 2026-11-20 (docs/sabotage-procedure.md; test file edited, restored
    byte-identical, product untouched):

    * ``UndeclaredTypeOrRelation`` in ``_set_lookup_refusal``'s ``except`` -> ``KeyError``
      (``-k "undeclared_from_chain or generated_schemas"``): ``3 failed, 1 passed``, this
      test, ``test_lookup_oracle_gate_generated_schemas`` and ``..._exclusion_witness``,
      each ``zanzibar.schema.errors.UndeclaredTypeOrRelation: lookup() names an undeclared
      subject relation folder#r1: type 'folder' declares no relation 'r1'; it declares r0``.
    * ``_undeclared_subject`` over-wide (every non-bare predicate routed to the refusal
      path, so a DECLARED subject is asked to refuse): ``1 failed``, ``set.lookup('parent',
      'doc', 'd1') [py] answered SetLookupResult(node_ids=set(), markers=set(),
      excluded_node_ids=set(), implicit_keys={('doc', 'd1', 'parent')},
      implicit_excluded_keys=set()); a read naming an undeclared subject relation must
      raise UndeclaredTypeOrRelation (DEC-16)`` -- the helper fails on an answer.
    """
    pool = [('...', 'user', 'u1', 'r1', 'doc', 'd1'),
            ('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
            ('...', 'doc', 'd2', 'parent', 'doc', 'd1'),
            ('...', 'user', 'u1', 'r1', 'doc', 'd2')]
    gate = _run_gate(_UNDECLARED_FROM_CHAIN_SCHEMA, frozenset(), pool, seed=0, walk_steps=6)
    assert gate.graph is not None
    assert {s[:2] for s in gate.undeclared_subjects} == {('r1', 'folder')}, (
        gate.undeclared_subjects)
    # anti-vacuity: the declared from-chain twin doc#r1 is still a lookup candidate
    assert any(s[:2] == ('r1', 'doc') for s in gate.subjects)
    # every state x every SetOps x every undeclared candidate was refused, nothing more
    per_battery = len(gate.undeclared_subjects) * len(ALL_SETOPS)
    assert gate.set_lookup_refused > 0 and gate.set_lookup_refused % per_battery == 0
    assert gate.set_lookup_refused == per_battery * (gate.set_checks // len(ALL_SETOPS))
    assert gate.bitmap_lookup_refused == len(gate.undeclared_subjects) * gate.bitmap_checks > 0



def test_lookup_oracle_gate_undeclared_from_chain_userset_unlisted():
    """TK-304 (2026-11-23): with ``folder:f1`` a parent of ``doc:d1``, the TTU ``r2: r1 from
    parent`` reaches the userset ``folder:f1#r1``, which ``folder`` does not declare. The
    oracle calls it a member of ``doc:d1#r2``; ``check`` refuses it (DEC-16), so the set
    side's ``expand`` / ``lookup_reverse`` must NOT list it (S1-S3 under ``_listed``) while
    the lenient graph index still does (G3 against the oracle). The random walk of the test
    above never adds that parent tuple at its seed (READ 2026-11-23: its history holds only
    the ``doc`` parent), so this one applies it deterministically and drains.

    Sabotage: see ``tests/test_tk304_undeclared_userset_listing.py``'s docstring.
    """
    pool = [('...', 'user', 'u1', 'r1', 'doc', 'd1'),
            ('...', 'folder', 'f1', 'parent', 'doc', 'd1'),
            ('...', 'doc', 'd2', 'parent', 'doc', 'd1'),
            ('...', 'user', 'u1', 'r1', 'doc', 'd2')]
    gate = _Gate(_UNDECLARED_FROM_CHAIN_SCHEMA, frozenset(), pool)
    assert gate.graph is not None
    for raw in pool:
        assert gate.apply('add', raw)
        gate.assert_surfaces(context=f'add {raw}')
    folder_userset = gate.graph.widx.idx.node('r1', 'folder', 'f1', create_if_missing=False)
    # instrument control: the lenient graph index DOES list the undeclared userset ...
    assert folder_userset.id in gate.graph.widx.lookup_reverse('r2', 'doc', 'd1').node_ids
    # ... and the oracle-true, set-unlisted case was met on every SetOps
    assert gate.set_unlisted_true >= len(ALL_SETOPS), gate.set_unlisted_true
    for raw in reversed(pool):
        assert gate.apply('remove', raw)
        gate.assert_surfaces(context=f'remove {raw}')
    gate.close()


# ---------------------------------------------------------------------------
# N17 corpus: object-wildcard shapes + a STAR-able tupleset ([folder, folder:*]
# parent) + TTU from-chains + a boolean relation, all live at once. This is the
# constellation the N17 wildcard-bridge walk exists for -- the owc shape feeds a
# TTU whose tupleset parent can itself be a star (`folder:*`), the exact triple
# combo the reverse walk cannot reach without the star-parent cross. Kept
# graph-acceptable: the boolean `restricted` uses a separate `editor` arm, so the
# object-wildcard shape closure never lands on a derived family (owc-on-derived
# is a decision-15 graph refusal), letting `_Gate` run the graph backend too.
# ---------------------------------------------------------------------------

OWC_STAR_TTU_SHAPES = frozenset({('folder', 'viewer'), ('doc', 'viewer')})


def _owc_star_ttu_pool() -> list[tuple]:
    """Schema-valid raw tuples for ``owc_star_ttu.fga`` over a small universe,
    combining object wildcards (viewer of ``folder:*``/``doc:*``), a star-able
    tupleset (``folder:*`` as a ``parent`` subject), group usersets, TTU chains and
    the boolean ``restricted``."""
    USERS = ['u1', 'u2']
    FOLDERS = ['f1', 'f2']
    DOCS = ['d1']
    viewer_objs = [('folder', f) for f in FOLDERS] + [('doc', d) for d in DOCS]
    viewer_objs_wc = viewer_objs + [('folder', '*'), ('doc', '*')]
    out = []
    # group membership
    for u in USERS:
        out.append(('...', 'user', u, 'member', 'group', 'g1'))
    # editor + blocked (the boolean's arms; blocked also mentions instances)
    for (ot, on) in viewer_objs:
        for u in USERS:
            out.append(('...', 'user', u, 'editor', ot, on))
        out.append(('member', 'group', 'g1', 'editor', ot, on))
        out.append(('...', 'user', 'u1', 'blocked', ot, on))
    # viewer grants incl. subject-star + object-wildcard objects + group usersets
    for (ot, on) in viewer_objs_wc:
        for u in USERS:
            out.append(('...', 'user', u, 'viewer', ot, on))
        out.append(('...', 'user', '*', 'viewer', ot, on))
        out.append(('member', 'group', 'g1', 'viewer', ot, on))
    # parent hierarchy incl. the STAR tupleset parent (folder:* is a parent)
    out.append(('...', 'folder', 'f1', 'parent', 'folder', 'f2'))
    for d in DOCS:
        out.append(('...', 'folder', 'f1', 'parent', 'doc', d))
        out.append(('...', 'folder', '*', 'parent', 'doc', d))       # star parent
    out.append(('...', 'folder', '*', 'parent', 'folder', 'f2'))     # star parent
    return out


@pytest.mark.parametrize('seed', [0, 1])
def test_lookup_oracle_gate_owc_star_ttu(load_fga_schema, seed):
    """N17 corpus (owc shapes + star tupleset + TTU + boolean), 4-backend two-sided
    vs the oracle after every op -- the fixed-fixture net for the bridge walk."""
    _run_gate(load_fga_schema('owc_star_ttu.fga'), OWC_STAR_TTU_SHAPES,
              _owc_star_ttu_pool(), seed, walk_steps=6)


# ---------------------------------------------------------------------------
# Dense scripted states: the seeded walks may miss specific residue/bridge
# constellations, so these pin them deterministically (attack-first finding:
# an injected neg-drop in the graph's forward residue scan survived the walks
# because no seed had combined a star grant with an exclusion on one object).
# TK142 (2026-10-14): the same class recurred for lookup_reverse exclusions; the seeded
# walks that exist to cover it now carry a _Gate shape-counter tripwire
# (_assert_exclusions_reached), so a walk that stops reaching the shape goes red.
# ---------------------------------------------------------------------------

def _run_scripted(schema, object_wc, script):
    gate = _Gate(schema, object_wc, [raw for _op, raw in script])
    for i, (op, raw) in enumerate(script):
        assert gate.apply(op, raw), f'script step {i}: {op} {raw} rejected'
        gate.assert_surfaces(context=f'script step {i}')
    gate.close()


def test_lookup_oracle_dense_boolean(load_fga_schema):
    """Star coverage + exclusion + upos + derived TTU live simultaneously, then
    removed one by one: neg-subtraction and residue-shrink paths always run."""
    _run_scripted(load_fga_schema('boolean_wildcards.fga'), frozenset(), [
        ('add', ('...', 'user', '*', 'public', 'doc', 'd1')),
        ('add', ('...', 'user', '*', 'public', 'doc', 'd2')),
        ('add', ('...', 'user', 'u1', 'blocked', 'doc', 'd1')),   # neg on starred d1
        ('add', ('...', 'user', 'u2', 'editor', 'doc', 'd1')),
        ('add', ('member', 'group', 'g1', 'editor', 'doc', 'd2')),  # upos candidate
        ('add', ('...', 'user', 'u1', 'member', 'group', 'g1')),
        ('add', ('...', 'doc', 'd2', 'parent', 'doc', 'd1')),     # derived TTU feed
        ('remove', ('...', 'user', '*', 'public', 'doc', 'd2')),  # star retires
        ('remove', ('...', 'user', 'u1', 'blocked', 'doc', 'd1')),  # neg retires
        ('remove', ('...', 'user', 'u2', 'editor', 'doc', 'd1')),
        ('remove', ('...', 'doc', 'd2', 'parent', 'doc', 'd1')),
    ])


def test_lookup_oracle_dense_wildcards(load_fga_schema):
    """Subject stars, userset stars, object wildcards and a TTU chain live at
    once, then removed: bridge/w-node GC paths always run."""
    _run_scripted(load_fga_schema('wildcards.fga'), OBJECT_WC, [
        ('add', ('...', 'user', 'u1', 'viewer', 'folder', 'f1')),
        ('add', ('...', 'user', '*', 'viewer', 'folder', 'f1')),  # star + concrete
        ('add', ('member', 'group', '*', 'viewer', 'document', 'd2')),
        ('add', ('...', 'user', 'u2', 'member', 'group', 'g1')),
        ('add', ('...', 'folder', 'f1', 'parent', 'document', 'd1')),  # TTU chain
        ('add', ('...', 'user', 'u1', 'viewer', 'document', '*')),     # object wildcard
        ('add', ('member', 'group', 'g1', 'viewer', 'folder', 'f2')),
        ('remove', ('...', 'user', '*', 'viewer', 'folder', 'f1')),
        ('remove', ('...', 'user', 'u1', 'viewer', 'document', '*')),
        ('remove', ('...', 'folder', 'f1', 'parent', 'document', 'd1')),
        ('remove', ('member', 'group', '*', 'viewer', 'document', 'd2')),
    ])


# ---------------------------------------------------------------------------
# Tamper suite: prove the gate can fail (permanent attack-first evidence)
# ---------------------------------------------------------------------------

def _boolean_reverse_fixture():
    """viewer d1 = star-covered minus alice; bob holds a concrete editor edge."""
    from tests.test_processor import build
    session, widx, proc, write = build('''
        type user
        type doc
          relations
            define public: [user:*]
            define blocked: [user]
            define editor: [user]
            define viewer: (public but not blocked) or editor
    ''')
    write('add', ('...', 'user', '*', 'public', 'doc', 'd1'))
    write('add', ('...', 'user', 'alice', 'blocked', 'doc', 'd1'))
    write('add', ('...', 'user', 'bob', 'editor', 'doc', 'd1'))
    present = [('...', 'user', '*', 'public', 'doc', 'd1'),
               ('...', 'user', 'alice', 'blocked', 'doc', 'd1'),
               ('...', 'user', 'bob', 'editor', 'doc', 'd1')]
    oracle = Oracle('''
        type user
        type doc
          relations
            define public: [user:*]
            define blocked: [user]
            define editor: [user]
            define viewer: (public but not blocked) or editor
    ''', [OracleTuple(*r) for r in present])
    subjects = [('...', 'user', 'alice'), ('...', 'user', 'bob'),
                ('...', 'user', GHOST_NAME), ('...', 'user', '*')]
    return session, widx, oracle.check, subjects


def test_gate_node_ids_do_not_outlive_a_state(load_fga_schema):
    """TK-331: the battery asked on the empty store, then after a write that creates nodes.
    An id memo kept from the first state says "no such node" for the new ones, and goes red."""
    gate = _Gate(load_fga_schema('boolean_wildcards.fga'), frozenset(), _boolean_pool())
    try:
        gate.assert_surfaces(context='empty')
        assert gate.apply('add', ('...', 'user', 'u1', 'editor', 'doc', 'd1'))
        gate.assert_surfaces(context='after the write')
    finally:
        gate.close()


def test_tamper_graph_reverse_is_caught():
    session, widx, oc, subjects = _boolean_reverse_fixture()
    obj = ('viewer', 'doc', 'd1')
    res = widx.lookup_reverse(*obj)
    _check_graph_reverse(widx, oc, subjects, obj, res)          # honest result passes

    alice = widx.idx.node('...', 'user', 'alice', create_if_missing=False)

    leak = widx.lookup_reverse(*obj)                            # leaked subject
    leak.node_ids.add(alice.id)
    with pytest.raises(AssertionError):
        _check_graph_reverse(widx, oc, subjects, obj, leak)

    negdrop = widx.lookup_reverse(*obj)                         # skipped neg subtraction
    negdrop.excluded_node_ids.clear()
    with pytest.raises(AssertionError):
        _check_graph_reverse(widx, oc, subjects, obj, negdrop)

    obj_e = ('editor', 'doc', 'd1')                             # dropped concrete subject
    drop = widx.lookup_reverse(*obj_e)
    bob = widx.idx.node('...', 'user', 'bob', create_if_missing=False)
    drop.node_ids.discard(bob.id)
    with pytest.raises(AssertionError):
        _check_graph_reverse(widx, oc, subjects, obj_e, drop)
    session.close()


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_tamper_set_expand_is_caught(ops):
    from sqlmodel import Session, SQLModel, create_engine
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    schema = '''
        type user
        type doc
          relations
            define public: [user, user:*]
            define blocked: [user]
            define viewer: public but not blocked
    '''
    se = SetEngine(session, 'w', schema, ops=ops)
    se.add_tuple('...', 'user', '*', 'public', 'doc', 'd1')
    se.add_tuple('...', 'user', 'alice', 'blocked', 'doc', 'd1')
    se.add_tuple('...', 'user', 'bob', 'public', 'doc', 'd2')   # interns bob
    session.commit()
    oracle = Oracle(schema, [
        OracleTuple('...', 'user', '*', 'public', 'doc', 'd1'),
        OracleTuple('...', 'user', 'alice', 'blocked', 'doc', 'd1'),
        OracleTuple('...', 'user', 'bob', 'public', 'doc', 'd2')])
    subjects = [('...', 'user', 'alice'), ('...', 'user', 'bob'),
                ('...', 'user', GHOST_NAME), ('...', 'user', '*')]
    obj = ('viewer', 'doc', 'd1')

    m = se.expand(*obj)
    _check_set_expand(se, oracle.check, subjects, obj, m)       # honest result passes

    tampered = MemberSet(m.pos, m.stars, se.ops.freeze())       # drop the neg set
    with pytest.raises(AssertionError):
        _check_set_expand(se, oracle.check, subjects, obj, tampered)
    session.close()


@pytest.mark.parametrize('ops', ALL_SETOPS, ids=lambda o: o.name)
def test_tamper_set_reverse_is_caught(ops):
    """TK139: S3 must catch a ``lookup_reverse`` that drops ``excluded_node_ids``
    even when the MemberSet it is compared with ALSO lacks the neg -- i.e. by the
    oracle exactness, not only by the ``excluded_node_ids == expand.neg`` structural
    equality. The second tamper is exactly the pre-TK139 render (``[user:*]`` marker,
    nothing excluded), which the old one-sided S3 called LEGAL."""
    from sqlmodel import Session, SQLModel, create_engine
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    schema = '''
        type user
        type doc
          relations
            define public: [user, user:*]
            define blocked: [user]
            define viewer: public but not blocked
    '''
    se = SetEngine(session, 'w', schema, ops=ops)
    se.add_tuple('...', 'user', '*', 'public', 'doc', 'd1')
    se.add_tuple('...', 'user', 'alice', 'blocked', 'doc', 'd1')
    se.add_tuple('...', 'user', 'bob', 'public', 'doc', 'd2')   # interns bob
    session.commit()
    oracle = Oracle(schema, [
        OracleTuple('...', 'user', '*', 'public', 'doc', 'd1'),
        OracleTuple('...', 'user', 'alice', 'blocked', 'doc', 'd1'),
        OracleTuple('...', 'user', 'bob', 'public', 'doc', 'd2')])
    subjects = [('...', 'user', 'alice'), ('...', 'user', 'bob'),
                ('...', 'user', GHOST_NAME), ('...', 'user', '*')]
    obj = ('viewer', 'doc', 'd1')

    m = se.expand(*obj)
    res = se.lookup_reverse(*obj)
    alice = se.interner.get('user', 'alice', '...')
    assert res.excluded_node_ids == {alice}, 'anti-vacuity: the honest result excludes alice'
    _check_set_reverse(se, oracle.check, subjects, obj, m, res)  # honest result passes

    dropped = se.lookup_reverse(*obj)                            # neg dropped from result
    dropped.excluded_node_ids.clear()
    with pytest.raises(AssertionError, match='excluded_node_ids'):
        _check_set_reverse(se, oracle.check, subjects, obj, m, dropped)

    no_neg = MemberSet(m.pos, m.stars, se.ops.freeze())          # ... and from the expand
    with pytest.raises(AssertionError, match=r"vs oracle on subject \(\.\.\.,user,alice\)"):
        _check_set_reverse(se, oracle.check, subjects, obj, no_neg, dropped)

    bogus = se.lookup_reverse(*obj)                              # wrong exclusion (bob)
    bogus.excluded_node_ids.add(se.interner.get('user', 'bob', '...'))
    with pytest.raises(AssertionError):
        _check_set_reverse(se, oracle.check, subjects, obj,
                           MemberSet(m.pos, m.stars, se.ops.freeze(bogus.excluded_node_ids)),
                           bogus)
    session.close()


# ---------------------------------------------------------------------------
# Genuine divergences found by this gate. Open ones are strict xfails (do NOT
# delete or relax them to make a refactor pass -- fix the underlying surface,
# then flip them); fixed ones stay as plain regression pins of the exact repro.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('what, seen', [
    # a stored bitmap is gone (tuple, log and header untouched), and u1 is no longer blocked
    (BmSubj, r"bitmap\.lookup\('\.\.\.', 'user', 'u1'\)"),
    (BmObj, r"bitmap\.lookup_reverse\('blocked', 'doc', 'd1'\)"),
    # the rows are right, the result is not
    ('result_keys', r'bitmap\.lookup\(.* vs oracle on .*: bitmap=False oracle=True'),
    ('excluded_keys', r'bitmap\.lookup_reverse.* != expand')],
    ids=['subject side row', 'object side row', 'dropped keys', 'dropped exclusions'])
def test_tamper_bitmap_rows_and_results_are_caught(load_fga_schema, monkeypatch, what, seen):
    """The battery reads the STORED bitmaps and both halves of a result (``_Gate`` never calls
    ``BitmapStore.verify``).

    Sabotage of the bitmap store under the seeded gates (2026-12-24, one mutant at a time, this
    module with ``-x --hypothesis-seed=1`` and without its tamper tests; unmutated: green)::

        ``but not`` subtracts nothing in ``lookup``, gate_boolean[4]
          bitmap.lookup('...', 'user', 'u1') leaked doc:d1#viewer (oracle says no access)
        ... in ``expand`` / ``lookup_reverse``, the same test
          bitmap.lookup_reverse('viewer', 'doc', 'd1') vs oracle on user:u1#...: bitmap=True
          oracle=False
        ``excluded_keys`` returns nothing, the same test
          bitmap.lookup_reverse('viewer', 'doc', 'd1') != expand: ({...}, {('user', '...')}, set())
        an object forgets what is granted on ``T:*``, gate_wildcards[0]
          bitmap.lookup_reverse('viewer', 'folder', 'f1') vs oracle on group:g1#member:
          bitmap=False oracle=True
        a removal leaves the bit on the subject side, or on the object side, gate_wildcards[0]
          bitmap.lookup('...', 'user', 'u1') leaked document:d2#viewer (oracle says no access)
          bitmap.lookup_reverse('viewer', 'document', 'd2') leaked user:u1#... (oracle says ...
        admission looks for no cycle, test_reg9_same_type_star_parent_accept_reject_parity
          bitmap:roaring accepted the same-type star parent
    """
    pool = [('...', 'user', '*', 'public', 'doc', 'd1'), ('...', 'user', 'u1', 'blocked', 'doc', 'd1')]
    gate = _Gate(load_fga_schema('boolean_wildcards.fga'), frozenset(), pool)
    for raw in pool:
        assert gate.apply('add', raw)
    gate.assert_surfaces(context='honest control')
    assert gate.bitmap_reverse_excl > 0
    if isinstance(what, str):
        monkeypatch.setattr(gate.bitmap.store, what, lambda res: set())
    else:
        row = what.__table__
        gone = gate.bitmap.session.execute(delete(row).where(row.c.relation == 'blocked'))
        assert gone.rowcount == 1
        gate.bitmap.session.commit()
    with pytest.raises(pytest.fail.Exception, match=seen):
        gate.assert_surfaces(context='tampered')
    gate.close()


def test_set_lookup_forward_ttu_completeness_gap(load_fga_schema):
    """Regression pin for the FIXED gap X1: forward lookup used to enumerate
    candidates from the interned keys only, silently dropping objects reachable
    ONLY via TTU (whose (type,name,relation) key no tuple ever interned) even
    though check() and the graph both answer True. Fixed per spec set-engine
    §6.4 (reverse propagation), realized as write-time reverse-dependency
    interning in ``_apply_add``: the tupleset tuple now interns the dependent
    object key, so the semi-join enumerates and returns it."""
    from sqlmodel import Session, SQLModel, create_engine
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    se = SetEngine(session, 'w', load_fga_schema('wildcards.fga'))
    se.add_tuple('...', 'user', 'u1', 'viewer', 'folder', 'f1')
    se.add_tuple('...', 'folder', 'f1', 'parent', 'document', 'd1')
    session.commit()

    assert se.check('...', 'user', 'u1', 'viewer', 'document', 'd1') is True
    res = se.lookup('...', 'user', 'u1')
    reached = {se.interner.key(i) for i in res.node_ids}
    assert ('document', 'd1', 'viewer') in reached or ('document', 'viewer') in res.markers, \
        'forward lookup dropped a TTU-reachable object that check() grants'


def test_graph_reverse_star_object_on_derived_is_empty(load_fga_schema):
    """Regression pin for the FIXED gap X2: WildcardIndex.lookup_reverse on a
    derived relation with o_name='*' raised ValueError (_get_concrete ->
    core.node reserved-name guard) instead of the empty result that check()
    (False, deviations P7 #3) and the set engine (empty SetLookupResult) give for
    the same query. Fixed: the derived branch short-circuits o_name='*' to the
    empty result (decision 15: no object-star state can exist)."""
    from tests.test_processor import build
    session, widx, proc, write = build(load_fga_schema('boolean_wildcards.fga'))
    write('add', ('...', 'user', '*', 'public', 'doc', 'd1'))
    res = widx.lookup_reverse('viewer', 'doc', '*')
    assert res.node_ids == set() and res.markers == set() \
        and res.excluded_node_ids == set()
    session.close()


def test_set_reverse_uninterned_from_chain_userset(load_fga_schema):
    """Regression pin for the FIXED gap X3: expand/lookup_reverse could not
    represent an oracle-true from-chain userset subject because no interned id
    existed for (folder,f1,viewer) when only the parent tuple was stored --
    while check() answered it True via the from-chain rule (engine.py ttu_leaf)
    and the graph lookup_reverse returned its node. Fixed by write-time
    interning of the from-chain userset key (``_apply_add``'s §6.4
    chain-target interning): ``ttu_expand``'s existing singleton path now
    always finds the id, so ``pos`` carries the subject."""
    from sqlmodel import Session, SQLModel, create_engine
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    se = SetEngine(session, 'w', load_fga_schema('wildcards.fga'))
    se.add_tuple('...', 'folder', 'f1', 'parent', 'document', 'd1')
    session.commit()

    assert se.check('viewer', 'folder', 'f1', 'viewer', 'document', 'd1') is True
    res = se.lookup_reverse('viewer', 'document', 'd1')
    reached = {se.interner.key(i) for i in res.node_ids}
    assert ('folder', 'f1', 'viewer') in reached, \
        'lookup_reverse dropped the oracle-true from-chain userset subject'


def test_graph_check_from_chain_userset_on_derived_ttu(load_fga_schema):
    """Regression pin for the FIXED divergence X4a (check-level): on a derived
    TTU, the graph answered the from-chain userset subject itself False where
    the oracle and BOTH set engines answer True (the Zanzibar from-chain rule:
    a stored tupleset parent p makes p#target_rel reach the object; oracle
    ttu_leaf, setengine ttu_leaf) -- while the graph's own UNTAINTED TTU path
    answers the analogous query True via the rewrite edge. Fixed: the delta
    processor's ttu_check/tupleset_ttu_check implement the identity rule, and
    reconcile records node-less from-chain usersets in the residue (interning
    the subject node) so the read surfaces answer them exactly. The removal
    leg pins the round trip: the recording and its anchoring node retire with
    the parent tuple."""
    from tests.test_processor import build
    session, widx, proc, write = build(load_fga_schema('boolean_wildcards.fga'))
    write('add', ('...', 'doc', 'd1', 'parent', 'doc', 'd2'))
    assert widx.check('viewer', 'doc', 'd1', 'inherited', 'doc', 'd2') is True
    # the from-chain subject also appears on the lookup surfaces (G3 exactness)
    subj = widx.idx.node('viewer', 'doc', 'd1', create_if_missing=False)
    assert subj.id in widx.lookup_reverse('inherited', 'doc', 'd2').node_ids
    # and retires with the parent tuple (row-multiset round trip)
    write('remove', ('...', 'doc', 'd1', 'parent', 'doc', 'd2'))
    assert widx.check('viewer', 'doc', 'd1', 'inherited', 'doc', 'd2') is False
    session.close()


def test_graph_check_from_chain_userset_demorgans_reverse(load_fga_schema):
    """The demorgans_reverse.fga reproduction of X4a: a from-chain userset over
    a chain of nested exclusions. After ``role:r1 assigned user:b``,
    check('access','role','r1','access','user','b') was graph-False /
    oracle-True / set-True."""
    from tests.test_processor import build
    session, widx, proc, write = build(load_fga_schema('demorgans_reverse.fga'))
    write('add', ('...', 'role', 'r1', 'assigned', 'user', 'b'))
    assert widx.check('access', 'role', 'r1', 'access', 'user', 'b') is True
    session.close()


def test_graph_check_userset_membership_through_derived_ttu(load_fga_schema):
    """Regression pin for the FIXED divergence X4b (check-level): a userset
    membership was not lifted through a derived TTU. With group:g1#member
    granted editor on doc:d2 and doc:d2 a parent of doc:d1, the graph answered
    check('member','group','g1','viewer','doc','d2') True but the 'inherited'
    query on doc:d1 False; the oracle and both set engines answer True. Fixed:
    the dependent's reconcile now lifts the tainted target's residue ``upos``
    members (edge-free userset memberships, P4) into its own audit set, so its
    ``upos`` receives cross-object userset memberships."""
    from tests.test_processor import build
    session, widx, proc, write = build(load_fga_schema('boolean_wildcards.fga'))
    write('add', ('member', 'group', 'g1', 'editor', 'doc', 'd2'))
    write('add', ('...', 'doc', 'd2', 'parent', 'doc', 'd1'))
    assert widx.check('member', 'group', 'g1', 'viewer', 'doc', 'd2') is True
    # membership flows through the stored parent (oracle + both set engines)
    assert widx.check('member', 'group', 'g1', 'inherited', 'doc', 'd1') is True
    # and retires with the parent tuple
    write('remove', ('...', 'doc', 'd2', 'parent', 'doc', 'd1'))
    assert widx.check('member', 'group', 'g1', 'inherited', 'doc', 'd1') is False
    session.close()


def test_graph_from_chain_userset_through_boolean_ttu_arm():
    """Regression pin for the FIXED from-chain-through-computed-alias divergence
    (X4 family; found by the G4 generated-schema gate, filed 2026-07-17, fixed same
    day). After ``doc:d1 parent doc:d1``, ``doc:d1#r0`` is a member of ``r2`` where
    ``r1: (r0 from parent) and (r0 from parent)`` and ``r2: r1``: the from-chain identity
    rule (a stored tupleset parent ``p`` makes ``p#r0`` a member of ``r0 from parent``)
    grants it, so set engines + oracle answer True.

    The graph already applied that identity for a BARE derived-TTU relation (X4a) and for
    the boolean ``r1`` queried DIRECTLY, but ``check('r0','doc','d1','r2','doc','d1')``
    answered graph=False on exactly this combination: a Computed alias (``r2: r1``) reading
    a boolean relation whose arm is a direct TTU. Root cause: the ``derived-computed``
    branch of ``processor._leaf_concretes`` pulled only edge-justified incoming concretes
    of the aliased relation and never lifted its edge-free userset memberships (residue
    ``upos``, P4), so the from-chain userset the boolean arm computes on the fly never
    reached the alias's audit set. Fixed by the ``_leaf_concretes`` upos lift (the
    ``derived-computed`` branch now merges ``_ttu_target_upos_nodes`` for the aliased
    relation, symmetric to the X4b TTU lift). The direct-TTU arm and the outer Computed
    alias are both load-bearing (either alone is graph-correct)."""
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define parent: [doc]\n'
              '    define r0: [user]\n'
              '    define r1: (r0 from parent) and (r0 from parent)\n'
              '    define r2: r1\n')
    rs = parse_openfga_schema(schema)
    graph = _GraphSide(rs, paranoia=True)
    sets = [_SetSide(schema, frozenset(), ops) for ops in ALL_SETOPS] \
        + [_BitmapSide(schema, frozenset())]
    write = ('...', 'doc', 'd1', 'parent', 'doc', 'd1')
    query = ('r0', 'doc', 'd1', 'r2', 'doc', 'd1')
    try:
        assert graph.apply(write, 'add') is True
        for s in sets:
            assert s.apply(write, 'add') is True
        oracle = Oracle(schema, [OracleTuple(*write)])
        # The from-chain userset subject IS granted by set engines and the oracle:
        assert oracle.check(*query) is True
        for s in sets:
            assert s.check(query) is True
        # Fixed by the _leaf_concretes upos lift (derived-computed branch):
        assert graph.widx.check(*query) is True
    finally:
        graph.close()
        for s in sets:
            s.close()


def test_graph_userset_subject_through_derived_wildcard_gap():
    """Regression pin for the FIXED userset-subject-through-derived divergence (X4/D2/upos
    family; found by the G4 generated-schema gate + the deep ParityMachine hunt, filed
    2026-07-17, fixed same day). Repro: ``r0`` a wildcard/exclusion relation,
    ``r1: r0 or ([user] or [doc#r0])`` (so a userset subject ``doc:d1#r0`` can be STORED on
    r1 via the ``[doc#r0]`` arm), and ``r3: r1 but not [doc#r1] or [doc#r1]``. After the
    shown writes, ``check('r0','doc','d1','r3','doc','d2')`` answered graph=False where both
    set engines + oracle answer True -- the graph did not lift the userset-subject
    membership of ``r1`` into the dependent ``r3``.

    Root cause: the ``derived-userset`` branch of ``processor._leaf_concretes`` pulled only
    edge-justified incoming concretes on the storage leaf; the members of ``P(X)`` for a
    stored userset ``X`` (here the members of ``r1(doc:d1)`` reached through the ``[doc#r1]``
    arm) are edge-free userset memberships (residue ``upos``, P4) and were never lifted. The
    complex ``r0`` is load-bearing (with ``r0: [user]`` the graph was already correct),
    isolating the userset-subject × wildcard × derived interaction. Fixed by the
    ``_leaf_concretes`` upos lift (the ``derived-userset`` branch now merges
    ``_ttu_target_upos_nodes`` for each stored userset's residue, symmetric to the X4b TTU
    lift). The write ORDER is preserved from the reduced hunter finding.

    TK137 (2026-10-14) refuses ``but not`` beside ``or`` at one level, so ``r0`` and ``r3``
    are written with the parentheses of the reading the old parser gave them (``but not``
    bound loosest): ``r0: ([user:*] or [user:*]) but not (...)``,
    ``r3: r1 but not ([doc#r1] or [doc#r1])``. The AST assertion below is the AST HEAD
    ``0b09687``'s parser built from the old unparenthesised text (first-hand PROBE, TK137
    builder, ``probe_old_ast.py``: old text under the old parser and new text under the new
    parser printed byte-identical sorted ASTs, ``EQUAL``), so this pin still tests the same
    schema."""
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define r0: ([user:*] or [user:*]) but not ([user:*] but not [user, user:*])\n'
              '    define r1: r0 or ([user] or [doc#r0])\n'
              '    define r3: r1 but not ([doc#r1] or [doc#r1])\n')
    star, user = Restriction('user', '...', True), Restriction('user', '...', False)
    doc_r1 = Direct((Restriction('doc', 'r1', False),))
    assert parse_schema_ast(schema) == {
        ('doc', 'r0'): Exclusion(Union((Direct((star,)), Direct((star,)))),
                                 Exclusion(Direct((star,)), Direct((user, star)))),
        ('doc', 'r1'): Union((Computed('r0'), Union((Direct((user,)),
                                                     Direct((Restriction('doc', 'r0', False),)))))),
        ('doc', 'r3'): Exclusion(Computed('r1'), Union((doc_r1, doc_r1))),
    }
    writes = [('...', 'user', 'u1', 'r0', 'doc', 'd2'),
              ('...', 'user', 'u1', 'r1', 'doc', 'd1'),
              ('r0', 'doc', 'd1', 'r1', 'doc', 'd2')]     # doc:d1#r0 stored on r1
    query = ('r0', 'doc', 'd1', 'r3', 'doc', 'd2')        # is doc:d1#r0 a member of r3@d2?
    rs = parse_openfga_schema(schema)
    graph = _GraphSide(rs, paranoia=True)
    sets = [_SetSide(schema, frozenset(), ops) for ops in ALL_SETOPS] \
        + [_BitmapSide(schema, frozenset())]
    try:
        for w in writes:
            assert graph.apply(w, 'add') is True
            for s in sets:
                assert s.apply(w, 'add') is True
        oracle = Oracle(schema, [OracleTuple(*w) for w in writes])
        assert oracle.check(*query) is True
        for s in sets:
            assert s.check(query) is True
        # Fixed by the _leaf_concretes upos lift (derived-userset branch):
        assert graph.widx.check(*query) is True
    finally:
        graph.close()
        for s in sets:
            s.close()


def test_graph_userset_member_through_granted_userset_over_derived():
    """Regression pin for the FIXED userset-member-through-granted-userset-over-derived
    divergence (X4/upos family; found while root-causing the two pins above, filed +
    fixed 2026-07-17). A chain of granted usersets over derived relations:
    ``r0: [user] and [user]``, ``r1: [user] or [doc#r0]``, ``r3: [user] or [doc#r1]``. With
    ``doc:d1#r0`` stored on r1@dx and ``doc:dx#r1`` stored on r3@dy, ``doc:d1#r0`` is a
    member of ``r3@dy`` (it is a member of the granted userset ``doc:dx#r1``, whose
    membership is the edge-free userset set of the derived ``r1``), so oracle + both set
    engines answer True.

    The graph answered False in BOTH write orders: the ``derived-userset`` branch of
    ``processor._leaf_concretes`` never lifted ``P(X)`` for the stored userset ``X`` (edge-
    free residue ``upos``, P4). Fixed by the same ``_leaf_concretes`` upos lift that closed
    the two pins above; pinned in both write orders (fresh backends per order) because the
    gap was state-dependent."""
    schema = ('type user\n'
              'type doc\n'
              '  relations\n'
              '    define r0: [user] and [user]\n'
              '    define r1: [user] or [doc#r0]\n'
              '    define r3: [user] or [doc#r1]\n')
    writes = [('r0', 'doc', 'd1', 'r1', 'doc', 'dx'),    # doc:d1#r0 stored on r1@dx
              ('r1', 'doc', 'dx', 'r3', 'doc', 'dy')]     # doc:dx#r1 stored on r3@dy
    query = ('r0', 'doc', 'd1', 'r3', 'doc', 'dy')        # member of a granted userset over derived r1
    for order in ([0, 1], [1, 0]):
        rs = parse_openfga_schema(schema)
        graph = _GraphSide(rs, paranoia=True)
        sets = [_SetSide(schema, frozenset(), ops) for ops in ALL_SETOPS] \
            + [_BitmapSide(schema, frozenset())]
        try:
            for i in order:
                assert graph.apply(writes[i], 'add') is True
                for s in sets:
                    assert s.apply(writes[i], 'add') is True
            oracle = Oracle(schema, [OracleTuple(*w) for w in writes])
            assert oracle.check(*query) is True
            for s in sets:
                assert s.check(query) is True
            # Fixed by the _leaf_concretes upos lift (derived-userset branch):
            assert graph.widx.check(*query) is True
        finally:
            graph.close()
            for s in sets:
                s.close()


# ---------------------------------------------------------------------------
# N17 handwritten regressions: the star-parent / object-wildcard-bridge walk
# scenarios, pinned as SetEngine-vs-oracle forward-lookup exactness (the same
# two-sided S4 checker the gate uses). Several use object wildcards feeding a
# boolean arm -- a decision-15 graph refusal -- so they are set-engine-only (the
# oracle is the independent reference). Constructed after the fixed X-scenarios
# above; do NOT relax these (they pin genuine walk completeness).
# ---------------------------------------------------------------------------

def _assert_set_forward_vs_oracle(schema, object_wc, tuples, *, subjects=None):
    """Build a ``SetEngine`` on ``tuples`` under BOTH ``SetOps``, and a ``BitmapStore``, and
    assert the forward ``lookup`` surface exactly two-sided against the oracle over the
    schema-derived candidate grid (reusing the gate's ``_check_set_forward``)."""
    from sqlmodel import Session, SQLModel, create_engine
    ast = parse_schema_ast(schema)
    names = _names_by_type(tuples)
    subj_grid = subjects if subjects is not None else _subject_candidates(ast, names)
    objects = _object_candidates(ast, names)
    oracle = Oracle(schema, [OracleTuple(*t) for t in tuples])
    memo: dict = {}

    def oc(*q):
        if q not in memo:
            memo[q] = oracle.check(*q)
        return memo[q]

    for ops in ALL_SETOPS:
        engine = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            se = SetEngine(session, 'w', schema, object_wildcard_shapes=object_wc, ops=ops)
            for t in tuples:
                se.add_tuple(*t)
            session.commit()
            for subj in subj_grid:
                _check_set_forward(se, oc, subj, objects, se.lookup(*subj))

    bitmap = _BitmapSide(schema, object_wc)
    for t in tuples:
        assert bitmap.apply(t, 'add'), f'the bitmap store refused {t}'
    for subj in subj_grid:
        _check_bitmap_forward(bitmap.store, ast, oc, subj, objects, bitmap.store.lookup(*subj))
    bitmap.close()


def _forward_keys(schema, object_wc, tuples, subject, ops=None):
    """(node_id key set, markers, interner-getter) for one forward lookup -- lets a
    regression pin that a concrete surfaces via ``node_ids`` (not just a marker)."""
    from sqlmodel import Session, SQLModel, create_engine
    ops = ops or ALL_SETOPS[0]
    engine = create_engine('sqlite:///:memory:')
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    se = SetEngine(session, 'w', schema, object_wildcard_shapes=object_wc, ops=ops)
    for t in tuples:
        se.add_tuple(*t)
    session.commit()
    res = se.lookup(*subject)
    keys = {se.interner.key(i) for i in res.node_ids}
    interned = se.interner.get
    return keys, res.markers, interned


_STAR_PARENT_SCHEMA = '''
type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder, folder:*]
    define viewer: [user] or viewer from parent
'''


def test_reg1_star_bare_parent_from_chain():
    """(1) Commit-1 H3 star-bare fold: a star parent ``folder:* parent doc:d1``
    makes every folder a parent of doc:d1, so a subject that is a viewer of one
    concrete folder inherits viewer on doc:d1. The walk dropped it because
    ``_reverse_neighbors`` folded only the CONCRETE bare parent, not the star bare.
    owc-free schema (the walk ran here even pre-N17)."""
    tuples = [('...', 'folder', '*', 'parent', 'doc', 'd1'),
              ('...', 'user', 'alice', 'viewer', 'folder', 'f1')]
    _assert_set_forward_vs_oracle(_STAR_PARENT_SCHEMA, frozenset(), tuples)
    keys, markers, _ = _forward_keys(_STAR_PARENT_SCHEMA, frozenset(), tuples,
                                     ('...', 'user', 'alice'))
    assert ('doc', 'd1', 'viewer') in keys and ('doc', 'viewer') not in markers


_OWC_TTU_SCHEMA = '''
type user
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, user:*] or viewer from parent
type doc
  relations
    define parent: [folder, folder:*]
    define viewer: [user, user:*] or viewer from parent
'''
_OWC_TTU_SHAPES = frozenset({('folder', 'viewer'), ('doc', 'viewer')})


def test_reg2_owc_ttu_downstream_two_hops():
    """(2) The original owc x TTU bug shape, now WALKED: an object-wildcard grant
    ``alice viewer folder:*`` makes alice a viewer of every concrete folder, and a
    stored ``folder:f1 parent doc:d1`` inherits that onto doc:d1#viewer (2 hops:
    folder:* star node -> bridged folder:f1#viewer -> doc:d1#viewer)."""
    tuples = [('...', 'user', 'alice', 'viewer', 'folder', '*'),      # owc grant
              ('...', 'folder', 'f1', 'parent', 'doc', 'd1')]
    _assert_set_forward_vs_oracle(_OWC_TTU_SCHEMA, _OWC_TTU_SHAPES, tuples)
    keys, _, _ = _forward_keys(_OWC_TTU_SCHEMA, _OWC_TTU_SHAPES, tuples,
                               ('...', 'user', 'alice'))
    assert ('doc', 'd1', 'viewer') in keys


_OWC_LIFT_SCHEMA = '''
type user
type folder
  relations
    define viewer: [user, user:*]
type doc
  relations
    define editor: [folder#viewer]
'''


def test_reg3_owc_nonwildcard_userset_lift():
    """(3) owc x NON-wildcard userset lift: a stored ``folder:f1#viewer editor
    doc:d1`` lifts folder:f1#viewer's members onto doc:d1#editor, and alice's ONLY
    route into folder:f1#viewer is the object wildcard ``alice viewer folder:*``.
    The bridge enqueues the interned folder:f1#viewer (ids_of_shape), then H1
    fan-in reaches doc:d1#editor."""
    tuples = [('...', 'user', 'alice', 'viewer', 'folder', '*'),          # owc grant
              ('viewer', 'folder', 'f1', 'editor', 'doc', 'd1')]          # userset lift
    _assert_set_forward_vs_oracle(_OWC_LIFT_SCHEMA, frozenset({('folder', 'viewer')}), tuples)
    keys, _, _ = _forward_keys(_OWC_LIFT_SCHEMA, frozenset({('folder', 'viewer')}),
                               tuples, ('...', 'user', 'alice'))
    assert ('doc', 'd1', 'editor') in keys


_OWC_BOOL_SCHEMA = '''
type user
type folder
  relations
    define parent: [folder, folder:*]
    define blocked: [user]
    define public: [user]
    define viewer: [user, user:*] or viewer from parent
    define both: viewer and public
type doc
  relations
    define parent: [folder, folder:*]
    define blocked: [user]
    define viewer: [user, user:*] or viewer from parent
    define guarded: viewer but not blocked
'''
_OWC_BOOL_SHAPES = frozenset({('folder', 'viewer'), ('doc', 'viewer')})

#: ``_OWC_BOOL_SCHEMA`` without its derived relations (``both``, ``guarded``) and the ``public``
#: arm they read: the same owc x star-parent x TTU shape, SERVED by every backend. reg5 and reg8
#: assert on ``viewer`` only, so they lose nothing by it (TK-320: the full schema is refused).
_OWC_PLAIN_SCHEMA = _OWC_BOOL_SCHEMA.replace('    define public: [user]\n', '').replace(
    '    define both: viewer and public\n', '').replace(
    '    define guarded: viewer but not blocked\n', '')
assert 'both' not in _OWC_PLAIN_SCHEMA and 'guarded' not in _OWC_PLAIN_SCHEMA


def test_reg4a_reg4b_owc_boolean_arms_are_refused_by_every_backend():
    """(4a, 4b) FLIPPED by TK-320 (DEC-29, 2026-12-09). These two were set-engine-only lookup
    regressions: an object-wildcard grant feeding an intersection arm (``both = viewer and
    public``) and an exclusion arm (``guarded = viewer but not blocked``), driven on the set
    engine because the graph refused the schema (owc closing onto a derived relation). Both
    backends refuse it now (no known use yet), so there is no set-engine run to regress: the
    pin is the shared refusal, message included. Their tuples are kept, unchanged, as the
    script a future lift of the family would drive again (``_assert_set_forward_vs_oracle``)."""
    from tests.test_tk320_acceptance_parity import assert_same_acceptance
    assert assert_same_acceptance(_OWC_BOOL_SCHEMA, _OWC_BOOL_SHAPES,
                                  context='reg4a/reg4b') == 'refused'
    with pytest.raises(UnsupportedByGraphIndex, match='no known use yet'):
        SetEngine(_fresh_session(), 'w', _OWC_BOOL_SCHEMA,
                  object_wildcard_shapes=_OWC_BOOL_SHAPES)


def test_reg5_triple_combo_star_parent_cross_no_concrete():
    """(5) Triple combo owc x star-parent x TTU with NO concrete (folder,X,viewer)
    interned -- exercises the bridge's star-parent cross (step 2). folder:f1 is
    mentioned only via a ``blocked`` tuple, so folder:f1#viewer is never interned;
    the ONLY route to doc:d1#viewer is the star-parent cross over member_of of the
    star bare folder:* crossed with the doc TTU."""
    tuples = [('...', 'user', 'alice', 'viewer', 'folder', '*'),   # owc grant
              ('...', 'folder', '*', 'parent', 'doc', 'd1'),       # star bare parent
              ('...', 'user', 'x', 'blocked', 'folder', 'f1')]     # mention f1 (no viewer intern)
    _assert_set_forward_vs_oracle(_OWC_PLAIN_SCHEMA, _OWC_BOOL_SHAPES, tuples)
    keys, _, interned = _forward_keys(_OWC_PLAIN_SCHEMA, _OWC_BOOL_SHAPES, tuples,
                                      ('...', 'user', 'alice'))
    assert interned('folder', 'f1', 'viewer') is None              # step-2, not step-1
    assert ('doc', 'd1', 'viewer') in keys


_OWC_CHAIN_SCHEMA = '''
type user
type folder
  relations
    define viewer: [user, user:*]
type doc
  relations
    define viewer: [user, user:*, folder#viewer]
'''
_OWC_CHAIN_SHAPES = frozenset({('folder', 'viewer'), ('doc', 'viewer')})


def test_reg6_shape_chaining():
    """(6) Shape chaining: the shape-1 injection (owc ``alice viewer folder:*``)
    makes alice a member of the stored userset ``folder:f1#viewer``, which is granted
    viewer on the doc wildcard object (shape-2's star). Reaching doc:*#viewer must
    fire the DOC bridge, surfacing the mentioned concrete doc:d1#viewer."""
    tuples = [('...', 'user', 'alice', 'viewer', 'folder', '*'),        # shape-1 owc
              ('viewer', 'folder', 'f1', 'viewer', 'doc', '*'),         # userset -> doc:* (shape-2)
              ('...', 'user', 'z', 'viewer', 'doc', 'd1')]              # mention doc:d1
    _assert_set_forward_vs_oracle(_OWC_CHAIN_SCHEMA, _OWC_CHAIN_SHAPES, tuples)
    keys, _, _ = _forward_keys(_OWC_CHAIN_SCHEMA, _OWC_CHAIN_SHAPES, tuples,
                               ('...', 'user', 'alice'))
    assert ('doc', 'd1', 'viewer') in keys


_OWC_GHOST_SCHEMA = '''
type user
type folder
  relations
    define viewer: [user, user:*]
'''


def test_reg7_ghost_subject_via_subject_star():
    """(7) A ghost (uninterned) subject covered only by a ``[user:*]`` subject-wildcard
    grant, on an owc schema: ``user:* viewer folder:f1`` makes every user (including a
    ghost) a viewer of folder:f1. The seed resolves the ghost's star sibling
    (user:* bare) via ``_reverse_neighbors_key`` H1 star coverage."""
    tuples = [('...', 'user', '*', 'viewer', 'folder', 'f1')]
    _assert_set_forward_vs_oracle(_OWC_GHOST_SCHEMA, frozenset({('folder', 'viewer')}), tuples)
    keys, markers, _ = _forward_keys(_OWC_GHOST_SCHEMA, frozenset({('folder', 'viewer')}),
                                     tuples, ('...', 'user', 'zz-ghost-user'))
    assert ('folder', 'f1', 'viewer') in keys


def test_reg8_bridge_tuple_add_remove_roundtrip():
    """(8) add -> assert -> remove -> assert: the walk is stateless, so removing the
    bridge tuples (which releases the interner refs and scrubs ids_of_shape /
    member_of) must leave the walk surfacing nothing. Pins interner-release /
    ids_of_shape maintenance on the star-parent cross state (regression 5)."""
    from sqlmodel import Session, SQLModel, create_engine
    add_tuples = [('...', 'user', 'alice', 'viewer', 'folder', '*'),
                  ('...', 'folder', '*', 'parent', 'doc', 'd1'),
                  ('...', 'user', 'x', 'blocked', 'folder', 'f1')]
    for ops in ALL_SETOPS:
        engine = create_engine('sqlite:///:memory:')
        SQLModel.metadata.create_all(engine)
        with Session(engine) as session:
            se = SetEngine(session, 'w', _OWC_PLAIN_SCHEMA,
                           object_wildcard_shapes=_OWC_BOOL_SHAPES, ops=ops)
            for t in add_tuples:
                se.add_tuple(*t)
            session.commit()
            res = se.lookup('...', 'user', 'alice')
            assert ('doc', 'd1', 'viewer') in {se.interner.key(i) for i in res.node_ids}
            for t in add_tuples:
                se.remove_tuple(*t)
            session.commit()
            res2 = se.lookup('...', 'user', 'alice')
            assert res2.node_ids == set() and res2.markers == set()
            # interner fully drained (no leaked bridge/dep candidate ids)
            assert se.interner.get('doc', 'd1', 'viewer') is None
            assert se.interner.get('folder', '*', '...') is None


def test_reg9_same_type_star_parent_accept_reject_parity(load_fga_schema):
    """(9) Accept/reject parity on star tupleset parents (found by the seed-7 fuzz
    sweep on the owc_star_ttu corpus). A SAME-TYPE star parent (`folder:* parent
    folder:f2`) routes via the TTU rewrite's through-shape to `folder:*#viewer
    viewer folder:f2` -- a wildcard tuple whose object participates in the
    wildcard's own shape, which the graph rejects by construction (in-bridge +
    grant = two-cycle). The set engine's raw-level same-shape check could not see
    it (the raw subject is bare), so it ACCEPTED -- an accept/reject divergence.
    Pins: both backends reject same-type, both accept cross-type."""
    from tests.test_matrix import GraphBackend, SetBackend
    schema = load_fga_schema('owc_star_ttu.fga')
    same_type = ('...', 'folder', '*', 'parent', 'folder', 'f2')
    cross_type = ('...', 'folder', '*', 'parent', 'doc', 'd1')
    backends = [GraphBackend(schema, OWC_STAR_TTU_SHAPES)] + [
        SetBackend(schema, OWC_STAR_TTU_SHAPES, ops) for ops in ALL_SETOPS] + [
        _BitmapSide(schema, OWC_STAR_TTU_SHAPES)]
    try:
        for b in backends:
            assert b.apply(same_type, 'add') is False, (
                f'{b.name} accepted the same-type star parent (routed same-shape '
                f'wildcard self-reference; graph rejects it by construction)')
            assert b.apply(cross_type, 'add') is True, (
                f'{b.name} rejected the acyclic cross-type star parent')
    finally:
        for b in backends:
            b.close()


REG10_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define parent: [folder, folder:*]
    define admin: [user, folder:*#admin, folder#viewer]
    define viewer: [user] or admin from parent
"""


def test_reg10_multihop_star_bridge_cycle_accept_reject_parity():
    """(10) MULTI-HOP generalization of reg9: a cycle that closes only through a
    materialized subject-wildcard IN-bridge. W1 (`folder:* parent folder:c`) mints the
    derived edge `w_any(folder,admin) -> folder:c#viewer` (via the TTU rewrite); W2
    (`folder:c#viewer admin folder:y`) adds `folder:c#viewer -> folder:y#admin`. The
    shape (folder, admin) is a subject-wildcard USERSET shape, so the concrete
    `folder:y#admin` carries an IN-bridge to `w_any(folder,admin)`, closing
    `folder:c#viewer -> folder:y#admin ->[in-bridge] w_any(folder,admin) ->
    folder:c#viewer`. The graph REJECTS W2 as a cycle; the set engine's flow graph is
    now bridge-aware (mirrors src/zanzibar/graphindex/wildcard.py `_ensure_bridges`) so it rejects it
    too. Pins accept/reject parity (no ParityEngine): both backends reject W2 after W1,
    and an acyclic control (W1 present, a DIFFERENT viewer subject that never returns to
    the loop) is accepted by both."""
    from tests.test_matrix import GraphBackend, SetBackend
    W1 = ('...', 'folder', '*', 'parent', 'folder', 'c')       # folder:*  parent  folder:c
    W2 = ('viewer', 'folder', 'c', 'admin', 'folder', 'y')     # folder:c#viewer admin folder:y (cycle)
    # Acyclic control: same W1, but the admin grant is FROM a different viewer subject
    # (folder:d#viewer). Its IN-bridge still reaches w_any(folder,admin) -> folder:c#viewer,
    # but folder:c#viewer never returns to folder:d#viewer, so no loop closes.
    CTRL = ('viewer', 'folder', 'd', 'admin', 'folder', 'y')   # folder:d#viewer admin folder:y (acyclic)

    for W2_case, expect, label in ((W2, False, 'cycle'), (CTRL, True, 'acyclic control')):
        backends = [GraphBackend(REG10_SCHEMA)] + [
            SetBackend(REG10_SCHEMA, frozenset(), ops) for ops in ALL_SETOPS] + [
            _BitmapSide(REG10_SCHEMA, frozenset())]
        try:
            for b in backends:
                assert b.apply(W1, 'add') is True, (
                    f'{b.name} rejected the star parent W1 ({label} case)')
                assert b.apply(W2_case, 'add') is expect, (
                    f'{b.name} disagreed on the {label} admin grant '
                    f'(expected {"accept" if expect else "reject"})')
        finally:
            for b in backends:
                b.close()


# The object-wildcard / OUT-bridge analog of reg10. Where reg10 closes a cycle through
# a subject-wildcard IN-bridge (concrete -> w_any), this closes one through an
# object-wildcard OUT-bridge (w_all -> concrete). Object wildcards have no DSL syntax, so
# the shape is enabled via ``object_wildcard_shapes``: ``(folder, parent)`` lets a tuple's
# OBJECT be ``folder:*`` and ``(folder, viewer)`` gives ``w_all(folder, viewer)`` its
# out-bridges to concrete viewer nodes.
REG11_OWC_SHAPES = frozenset({('folder', 'viewer'), ('folder', 'parent')})
REG11_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user] or viewer from parent
"""


def test_reg11_out_bridge_object_wildcard_self_cycle_accept_reject_parity():
    """(11) The OUT-bridge mirror of reg10 (object-wildcard analog). Writing
    ``folder:a parent folder:*`` routes via the ``viewer from parent`` TTU to the derived
    edge ``folder:a#viewer -> folder:*#viewer``; the star object ``folder:*#viewer`` is an
    OBJECT-wildcard shape, so it carries a materialized OUT-bridge
    ``w_all(folder,viewer) -> folder:a#viewer``, closing the two-cycle
    ``folder:a#viewer -> w_all(folder,viewer) ->[out-bridge] folder:a#viewer``. The graph
    REJECTS it; the set engine's flow graph is now OUT-bridge-aware (``_flow_reaches``
    steps ``w_all(T,p) -> concrete`` for ``bridged_out_shapes``) so it rejects it too --
    without that branch the set engine ACCEPTS while the graph rejects (verified: blinding
    ``bridged_out_shapes`` to empty flips this write to accepted). Pins accept/reject
    parity on the out-bridge branch (reg10 exercises only the in-bridge branch), plus an
    acyclic control (a concrete parent ``folder:a parent folder:b`` -- no star object, no
    bridge) accepted by both.

    Note: only this SINGLE-hop out-bridge self-cycle is realizable; the multi-hop
    generalization of reg10 is unreachable in this direction. Any derived edge INTO
    ``w_all(T,p)`` is minted by a ``T:x <tupleset> T:*`` write whose own subject is a
    same-shape concrete ``T:x#p``, which the out-bridge immediately reaches back -- so such
    a write always self-cycles at admission and can never persist for a later write to
    build a longer loop on (verified: writing ``folder:b parent folder:a`` first, then
    ``folder:a parent folder:*`` is still rejected on the second write, by both backends)."""
    from tests.test_matrix import GraphBackend, SetBackend
    W_OUT = ('...', 'folder', 'a', 'parent', 'folder', '*')   # object star -> out-bridge self-cycle
    CTRL = ('...', 'folder', 'a', 'parent', 'folder', 'b')    # concrete parent -> acyclic

    for W_case, expect, label in ((W_OUT, False, 'out-bridge cycle'),
                                  (CTRL, True, 'acyclic control')):
        backends = [GraphBackend(REG11_SCHEMA, REG11_OWC_SHAPES)] + [
            SetBackend(REG11_SCHEMA, REG11_OWC_SHAPES, ops) for ops in ALL_SETOPS] + [
            _BitmapSide(REG11_SCHEMA, REG11_OWC_SHAPES)]
        try:
            for b in backends:
                assert b.apply(W_case, 'add') is expect, (
                    f'{b.name} disagreed on the {label} parent write '
                    f'(expected {"accept" if expect else "reject"})')
        finally:
            for b in backends:
                b.close()


# ===========================================================================
# reg12 -- doubly-bridged shape rejection (F1/F2 CLOSED, 2026-07-17)
# ===========================================================================
#
# The star-bridge fuzzer surfaced two latent divergences (docs/spec-deviations.md
# 2026-07-16 "two new latent OWC divergences" + the 2026-07-17 CLOSED entry). Both
# need a shape (T,p) that is SIMULTANEOUSLY a wildcard-userset shape (a `T:*#p`
# restriction -> bridged_in_shapes) and an object-wildcard shape (bridged_out_shapes)
# -- the "doubly-bridged" precondition. When such a shape exists, wildcard writes
# materialize a `w_any(T,p) -> w_all(T,p)` path; every present-or-future concrete node
# of that shape carries both bridges (concrete->w_any in, w_all->concrete out), so the
# path is a latent CYCLE:
#   * F1: graph `check` returns False where set + oracle say True (completeness gap);
#   * F2: graph accepts a wildcard self-reference the set engine rejects;
#   * DETONATION (both): after the wildcard write is accepted, the graph's _ensure_bridges
#     closes the cycle, so every later INNOCENT concrete write of that shape is
#     permanently graph-REJECTED (set + oracle accept) -- a 3rd divergence and the
#     reason the state must be unconstructible, not merely papered over at read time.
# Fix: reject at COMPILE (DoublyBridgedShapeError, the third decision-15 scope
# rejection; OpenFGA supports neither wildcard usersets nor object-wildcard tuple
# objects). BOTH backends must reject identically -- the graph via parse_openfga_schema,
# the set engine by re-raising the subclass (the other scope rejections it swallows into
# an oracle-only mode; this one it must refuse). See docs/spec-deviations.md 2026-07-17.

def _assert_doubly_bridged_rejected(schema, owc, expect_shape):
    """Both backends must raise DoublyBridgedShapeError at CONSTRUCTION."""
    from tests.test_matrix import _fresh_session
    # DoublyBridgedShapeError is a subclass of UnsupportedByGraphIndex, so external
    # graph-optional catchers still degrade -- but it is its OWN type so the set engine
    # can re-raise it (both backends reject identically).
    assert issubclass(DoublyBridgedShapeError, UnsupportedByGraphIndex)
    with pytest.raises(DoublyBridgedShapeError, match=expect_shape):
        parse_openfga_schema(schema, object_wildcard_shapes=owc)
    with pytest.raises(DoublyBridgedShapeError, match=expect_shape):
        SetEngine(_fresh_session(), 'w', schema, object_wildcard_shapes=owc)


# --- F1: the graph-incomplete + detonation repro ---
F1_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, folder:*#viewer, folder#admin]
    define admin: [user] or viewer from parent
"""
F1_OWC = frozenset({('folder', 'parent'), ('folder', 'viewer')})


def test_reg12_f1_doubly_bridged_rejected_both_backends():
    """F1: `(folder, viewer)` is declared both a wildcard-userset shape (folder:*#viewer)
    and an object-wildcard shape (F1_OWC). The compiler also propagates (folder, admin)
    into object_wildcard_shapes (TTU head), but (folder, viewer) is already doubly-bridged
    at declaration. Both backends reject at construction."""
    _assert_doubly_bridged_rejected(F1_SCHEMA, F1_OWC, r'folder, viewer')


# --- F2: the graph-over-permissive + detonation repro ---
F2_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define viewer: [user]
    define admin: [user, folder:*#admin, folder#viewer]
"""
F2_OWC = frozenset({('folder', 'admin')})


def test_reg12_f2_doubly_bridged_rejected_both_backends():
    """F2: `(folder, admin)` is both a wildcard-userset shape (folder:*#admin) and a
    declared object-wildcard shape. Both backends reject at construction."""
    _assert_doubly_bridged_rejected(F2_SCHEMA, F2_OWC, r'folder, admin')


# --- Propagation-derived: the user never declares the intersecting shape ---
# `viewer` carries the folder:*#viewer wildcard userset (so (folder,viewer) is a
# wildcard-userset shape); the user declares object-wildcard ONLY on (folder,parent).
# `_expand_object_wildcard_shapes` closes the OWC set over the `viewer from parent` TTU
# head, ADDING (folder,viewer) to object_wildcard_shapes -- which makes it doubly-bridged
# even though the user never asked for an object wildcard on viewer.
P_SCHEMA = """model
  schema 1.1
type user
type folder
  relations
    define parent: [folder, folder:*]
    define viewer: [user, folder:*#viewer] or viewer from parent
"""
P_OWC = frozenset({('folder', 'parent')})


def test_reg12_propagation_derived_doubly_bridged_rejected():
    """The intersection is created by compiler PROPAGATION, not by the user. Verify
    empirically that expansion puts (folder, viewer) into object_wildcard_shapes, and
    that both backends then reject."""
    # Unexpanded derive: the intersection does NOT yet exist (bridged_out is parent-only).
    ast = parse_schema_ast(P_SCHEMA)
    raw = derive_schema_info(ast, P_OWC)
    assert ('folder', 'viewer') in raw.bridged_in_shapes
    assert ('folder', 'viewer') not in raw.object_wildcard_shapes
    assert not (frozenset(raw.bridged_in_shapes) & frozenset(raw.bridged_out_shapes)), (
        'unexpanded schema_info must NOT be doubly-bridged -- the intersection is '
        'purely propagation-derived (proving the check must run post-expansion)')
    # Both backends reject after expansion propagates (folder, viewer) into the OWC set.
    _assert_doubly_bridged_rejected(P_SCHEMA, P_OWC, r'folder, viewer')


# --- Negative controls: rich-but-legal star-bridge schemas still compile ---
def test_reg12_negative_controls_reg10_reg11_not_doubly_bridged():
    """reg10 (subject-wildcard IN-bridge, no OWC) and reg11 (object-wildcard OUT-bridge,
    OWC declared) are legal star-bridge schemas: their doubly-bridged set is EMPTY, so
    they compile fine on both backends (their existing reg10/reg11 parity tests still
    pass). The doubly-bridged LEFT FACTOR is the set of LITERAL wildcard-userset
    restrictions (writable T:*#p), NOT the full bridged_in_shapes:

      * reg10's (folder, admin) IS a literal wildcard-userset (folder:*#admin) but has
        no object wildcard (OWC empty) -> intersection empty.
      * reg11 has NO literal wildcard-userset restriction at all -- its (folder, viewer)
        lands in bridged_in only as a STAR-TUPLESET THROUGH-SHAPE (from [folder:*] on the
        TTU tupleset `parent`), which the USER cannot write directly, so the danger is
        not a property of the SCHEMA. Using the full bridged_in_shapes here would
        over-reject reg11 (verified: bridged_in ∩ bridged_out is NON-empty for reg11,
        but the narrow literal-restriction ∩ bridged_out is empty).

    ⚠ CORRECTION (ZT-P5-NEW, 2026-07-26). This docstring used to add "...and cannot mint
    a persistent w_any node, so it does not detonate". FALSE: on reg11's SELF-REFERENTIAL
    TTU the rewrite mints exactly that node from `folder:* parent folder:*`, and it did
    detonate. That is a WRITE-level cycle, rejected at write time by
    `WildcardIndex._reject_star_self_edge`; the compile gate's left factor is still
    correct as-is, because widening it would delete this legal class (whose other writes
    are pinned right here). See docs/spec-deviations.md 2026-07-26 and
    tests/test_zt_p5_readjudication.py."""
    # reg10: literal wildcard-userset (folder, admin), but no OWC -> empty intersection.
    rs10 = parse_openfga_schema(REG10_SCHEMA, object_wildcard_shapes=frozenset())
    si10 = rs10.schema_info
    lit10 = wildcard_userset_restriction_shapes(parse_schema_ast(REG10_SCHEMA))
    assert ('folder', 'admin') in lit10                            # literal T:*#admin
    assert not (lit10 & frozenset(si10.bridged_out_shapes))
    # reg11: NO literal wildcard-userset -> empty intersection despite the coarse overlap.
    rs11 = parse_openfga_schema(REG11_SCHEMA, object_wildcard_shapes=REG11_OWC_SHAPES)
    si11 = rs11.schema_info
    lit11 = wildcard_userset_restriction_shapes(parse_schema_ast(REG11_SCHEMA))
    assert lit11 == frozenset()                                    # no writable T:*#p
    assert not (lit11 & frozenset(si11.bridged_out_shapes))
    # The coarse bridged_in ∩ bridged_out IS non-empty for reg11 -- documenting why the
    # narrow left factor is required (the reg11 test must keep passing).
    assert ('folder', 'viewer') in (frozenset(si11.bridged_in_shapes)
                                    & frozenset(si11.bridged_out_shapes))


# --- The ghost-hop safeguard never fires on legal schemas ---
def test_reg12_ghost_hop_never_fires_on_legal_star_bridges():
    """The set-engine flow-graph ghost hop (w_all->w_any for doubly-bridged shapes) is a
    defense-in-depth safeguard: post-rejection its trigger set is always empty. Build
    SetEngines on the rich-but-legal reg10/reg11 star-bridge schemas, replay their write
    sequences (including the rejected cycle-forming writes, which is exactly when the flow
    reachability walk runs), and assert the ghost hop NEVER fired and doubly_bridged is
    empty."""
    from tests.test_matrix import _fresh_session
    # reg10: subject-wildcard IN-bridge class, no OWC.
    for ops in ALL_SETOPS:
        se = SetEngine(_fresh_session(), 'w', REG10_SCHEMA, ops=ops)
        assert se.doubly_bridged == frozenset()
        se.add_tuple('...', 'folder', '*', 'parent', 'folder', 'c')     # W1 accepted
        with pytest.raises(ValueError):
            se.add_tuple('viewer', 'folder', 'c', 'admin', 'folder', 'y')  # W2 cycle-rejected
        assert se._ghost_hop_fired is False
    # reg11: object-wildcard OUT-bridge class, OWC declared.
    for ops in ALL_SETOPS:
        se = SetEngine(_fresh_session(), 'w', REG11_SCHEMA,
                       object_wildcard_shapes=REG11_OWC_SHAPES, ops=ops)
        assert se.doubly_bridged == frozenset()
        with pytest.raises(ValueError):
            se.add_tuple('...', 'folder', 'a', 'parent', 'folder', '*')  # out-bridge cycle-rejected
        se.add_tuple('...', 'folder', 'a', 'parent', 'folder', 'b')      # acyclic control accepted
        assert se._ghost_hop_fired is False


# ===========================================================================
# reg13 -- no-restriction-match write: accept/reject parity (2026-07-17)
# ===========================================================================
#
# Scout-flagged accept/reject divergence: `group:*#member editor doc:d1` -- a
# WILDCARD-userset subject (group:*#member) against a CONCRETE [group#member]
# restriction -- was ACCEPTED by the graph backend and REJECTED by the set engine.
#
# Root cause (adjudicated): a general graph-admission wart, NOT specific to wildcard
# usersets. `RuleSet.apply` (the graph's raw-write routing) SILENTLY DROPPED any raw
# tuple matching no declared type restriction (the pure-union `else: return` branch),
# so the graph harnesses (GraphBackend/_GraphSide) reported True having written
# nothing -- a VACUOUS accept. The set engine's `_validate` step 2 RAISES ValueError
# on the same tuple. Same class as the derived-family branch of `RuleSet.apply`, which
# already RAISED. Answers were never affected (0 routed triples, 0 stored rows, every
# downstream check False on all backends) -- purely a unanimity break, for ANY
# no-restriction-match write (wrong subject type / predicate, wildcard userset under a
# concrete restriction, nonexistent relation, ...).
#
# Adjudication: the set engine's rejection is correct (OpenFGA rejects a tuple matching
# no type restriction; the answer -- no grant -- is what both backends already agreed
# on). The graph should reject too. Fix (src/zanzibar/schema/ `RuleSet.apply`): the
# pure-union no-match branch RAISES ValueError for schema-derived rulesets (schema_info
# is not None), mirroring the set engine; hand-built rulesets keep silent-drop filter
# semantics. See docs/spec-deviations.md 2026-07-17.

REG13_TAINTED_SCHEMA = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define editor: [user, group#member]
    define viewer: (editor) or editor
"""  # `viewer` boolean-taints `editor`; editor's restriction stays concrete [group#member]

REG13_DECLARED_STAR_SCHEMA = """model
  schema 1.1
type user
type group
  relations
    define member: [user, group#member]
type doc
  relations
    define editor: [user, group#member, group:*#member]
"""  # declares the wildcard userset [group:*#member] -> group:*#member is admissible

REG13_USERSTAR_SCHEMA = """model
  schema 1.1
type user
type doc
  relations
    define public: [user:*]
    define blocked: [user]
"""  # public declares [user:*]; blocked does not


def _reg13_unanimous(schema, raw, expect, owc=frozenset()):
    """Every backend (graph + both set ops) must agree accept/reject on `raw`."""
    from tests.test_matrix import GraphBackend, SetBackend
    backends = [GraphBackend(schema, owc)] + [
        SetBackend(schema, owc, ops) for ops in ALL_SETOPS] + [
        _BitmapSide(schema, owc)]
    try:
        for b in backends:
            got = b.apply(raw, 'add')
            assert got is expect, (
                f'{b.name} {"accepted" if got else "rejected"} {raw} '
                f'(expected {"accept" if expect else "reject"})')
    finally:
        for b in backends:
            b.close()


def test_reg13_wildcard_userset_under_concrete_restriction_rejected_both():
    """Prong 1 (the reported divergence): group:*#member (wildcard userset) against a
    concrete [group#member] restriction on a boolean-tainted `editor` is REJECTED by
    BOTH backends. Pre-fix: graph accepted (silent drop) / set rejected."""
    _reg13_unanimous(REG13_TAINTED_SCHEMA,
                     ('member', 'group', '*', 'editor', 'doc', 'd1'), False)


def test_reg13_no_restriction_match_variants_rejected_both():
    """The divergence class is general -- ANY no-restriction-match raw write is rejected
    by both backends (not just the wildcard-userset instance): wrong subject type, wrong
    userset predicate, bare write to a userset-only shape, nonexistent relation."""
    for raw in (
        ('foo', 'doc', 'x', 'editor', 'doc', 'd1'),      # wrong subject type (userset)
        ('...', 'doc', 'x', 'editor', 'doc', 'd1'),      # wrong subject type (bare)
        ('admin', 'group', 'g', 'editor', 'doc', 'd1'),  # wrong userset predicate
        ('...', 'group', 'g', 'editor', 'doc', 'd1'),    # bare subject, no [group] restriction
        ('...', 'user', 'alice', 'bogus', 'doc', 'd1'),  # nonexistent relation
    ):
        _reg13_unanimous(REG13_TAINTED_SCHEMA, raw, False)


def test_reg13_valid_writes_still_accepted_both():
    """Guard: real writes matching a declared restriction stay ACCEPTED by both
    backends (the fix rejects only no-match tuples, not valid ones)."""
    for raw in (
        ('...', 'user', 'alice', 'editor', 'doc', 'd1'),   # [user]
        ('member', 'group', 'g', 'editor', 'doc', 'd1'),   # [group#member]
    ):
        _reg13_unanimous(REG13_TAINTED_SCHEMA, raw, True)


def test_reg13_declared_wildcard_userset_accepted_both():
    """Prong 2: when [group:*#member] IS declared, group:*#member is ADMISSIBLE and both
    backends ACCEPT it (the reg10/reg11 bridged-in shape family -- must stay unchanged)."""
    _reg13_unanimous(REG13_DECLARED_STAR_SCHEMA,
                     ('member', 'group', '*', 'editor', 'doc', 'd1'), True)


def test_reg13_plain_user_star_sentinel_behavior_unchanged():
    """Prong 3: plain user:* subject behavior is unchanged -- accepted where [user:*] is
    declared (`public`), rejected where it is not (`blocked`), on both backends."""
    _reg13_unanimous(REG13_USERSTAR_SCHEMA,
                     ('...', 'user', '*', 'public', 'doc', 'd1'), True)
    _reg13_unanimous(REG13_USERSTAR_SCHEMA,
                     ('...', 'user', '*', 'blocked', 'doc', 'd1'), False)


# ---------------------------------------------------------------------------
# TK-311: the reference Confluence / Jira fixtures through the lookup-surface gate
# (absorbs candidate K: differential lookup / lookup_reverse / expand over IMPORTED tuples, the
# doc-derived worlds of tests/atlassian_worlds.py, against the independent oracle).
# ---------------------------------------------------------------------------

def test_lookup_oracle_atlassian_confluence_world(load_fga_schema):
    """The WHOLE Confluence world (the TK-323 DC world; figures dropped, they
    went stale when the world grew) on the set engine under both SetOps, then three removals that change the
    answers (a view-list entry, the parent edge, a marker). SET-SIDE ONLY, on purpose: the
    graph index took no part until TK-312 (``CyclicDerivedDependency``); since 2026-12-08 it
    compiles this schema (the recursive SCC ``page.can_view``) and is exercised 4-way by
    ``test_lookup_oracle_atlassian_confluence_world_prefix_four_way`` below, but the whole
    world through the graph's surface battery is out of reach: measured 2026-12-08, a
    20-tuple PREFIX costs 76 s (234 subjects x 216 objects, paranoia on) and the whole world
    did not finish in the 580 s command cap. ``with_graph=False`` is that cost cut."""
    from tests.atlassian_worlds import CONFLUENCE_WORLD
    gate = _Gate(load_fga_schema('confluence.fga'), frozenset(), CONFLUENCE_WORLD, with_graph=False)
    assert gate.graph is None
    for raw in CONFLUENCE_WORLD:
        assert gate.apply('add', raw), f'world tuple rejected: {raw}'
    gate.assert_surfaces(context='confluence world')
    assert gate.set_checks >= 2                       # both SetOps ran the battery
    for raw in [('...', 'user', 'alice', 'restricted_viewer', 'page', 'C'),
                ('...', 'page', 'B', 'parent', 'page', 'C'),
                ('...', 'user', '*', 'view_open', 'page', 'A')]:
        assert gate.apply('remove', raw), f'removal rejected: {raw}'
        gate.assert_surfaces(context=f'after removing {raw}')
    gate.close()


def test_lookup_oracle_atlassian_confluence_world_prefix_four_way(load_fga_schema):
    """TK-312: the graph index joins the Confluence lookup-surface gate on a PREFIX of the world
    (the first 20 tuples, ~76 s measured 2026-12-08 on a loaded machine; the whole world does
    not finish in 580 s): graph + both SetOps against the oracle, paranoia on, one removal of
    the prefix's last tuple afterwards."""
    from tests.atlassian_worlds import CONFLUENCE_WORLD
    world = CONFLUENCE_WORLD[:20]
    assert len(world) == 20
    gate = _Gate(load_fga_schema('confluence.fga'), frozenset(), CONFLUENCE_WORLD)
    assert gate.graph is not None, 'TK-312: confluence.fga must run 4-way (graph joined)'
    for raw in world:
        assert gate.apply('add', raw), f'world tuple rejected: {raw}'
    gate.assert_surfaces(context='confluence world prefix')
    assert gate.apply('remove', world[-1])
    gate.assert_surfaces(context='confluence world prefix minus its last tuple')
    gate.close()


def test_lookup_oracle_atlassian_jira_slice(load_fga_schema):
    """A SLICE of the Jira world (``jira_slice``: the Browse + security-level core, rows J1 J4
    J10 J11) on graph + both set engines. The whole world is not run here: with the graph in
    and paranoia on, ``assert_surfaces`` over the full world did not finish in 115 s (measured
    2026-12-05c, 223 subjects x 198 objects), against 41 s for the slice (185 x 163). The
    full world is covered 4-way on ``check`` by tests/test_tk311_atlassian_fixtures.py."""
    from tests.atlassian_worlds import jira_slice
    world = jira_slice()
    gate = _Gate(load_fga_schema('jira.fga'), frozenset(), world)
    assert gate.graph is not None                     # jira.fga is graph-servable
    for raw in world:
        assert gate.apply('add', raw), f'slice tuple rejected: {raw}'
    gate.assert_surfaces(context='jira slice')
    gate.close()


def test_lookup_oracle_atlassian_confluence_tamper_is_caught(load_fga_schema):
    """Instrument control for the Confluence world gate above (sabotage procedure: a gate that
    has only ever passed is unverified): ``expand`` of ``page:A#can_view`` on the first set
    engine is made to drop its whole ``pos`` set, and ``assert_surfaces`` must go red. Literal
    observed output (2026-12-05c), the tampered run::

        Failed: lookup/oracle divergence (tampered): set.expand('can_view', 'page', 'A') [py]
        vs oracle on subject (admin,organization,org1): set=False oracle=True

    The honest control run before it passes; the assertion below is the permanent form."""
    from tests.atlassian_worlds import CONFLUENCE_WORLD
    gate = _Gate(load_fga_schema('confluence.fga'), frozenset(), CONFLUENCE_WORLD, with_graph=False)
    for raw in CONFLUENCE_WORLD:
        assert gate.apply('add', raw)
    gate.assert_surfaces(context='honest control')    # the honest world passes first
    se = gate.sets[0].se
    real = se.expand
    target = ('can_view', 'page', 'A')
    dropped = []

    def tampered(*obj):
        m = real(*obj)
        if obj == target and len(set(m.pos)):
            dropped.append(len(set(m.pos)))
            return MemberSet(se.ops.freeze(), m.stars, m.neg)
        return m

    se.expand = tampered
    with pytest.raises(pytest.fail.Exception):
        gate.assert_surfaces(context='tampered')
    assert dropped, 'the tamper never fired: page:A#can_view has no pos members, re-pick'
    gate.close()
