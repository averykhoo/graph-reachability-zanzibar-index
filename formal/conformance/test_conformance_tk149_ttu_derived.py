"""`TK-149`: a `.ttu` arm inside a derived (boolean) def, Lean operational driver vs Python.

Until 2026-12-11 the Lean driver (`zcli` modes `graph` / `graph-state`) UNDER-REPORTED this
shape: it had no candidate source and no scheduling channel for a TTU member of a derived
def, so it missed the public edge and the `upos` residue rows Python writes (the 2026-08-14
class, `formal/CORRESPONDENCE.md` section 0; fail-closed, outside `W4Fragment`). Python
matched the oracle throughout. `TK-149` added the TTU-widened driver
`formal/lean/ZanzibarProofs/GraphIndex/TtuDriver.lean` (`graphRunT`, `graphRunOpsT`,
`drainedBT`), which `Cli.lean` now runs, and which is PROVED equal to the old driver on the
fragment (`graphRunAuxT_eq`, `graphRunOpsAuxT_eq`, `drainedBT_eq`).

WHAT THIS MODULE COMPARES. For each fixture, the final graph STATE of both sides: the edge
SET and the residue rows (`extractor.lean_graph_state`'s projection: P4 drops all-empty
rows). Not the edge multiplicities: the model adds one copy of a derived edge each time its
subject is re-evaluated with a true answer (`CORRESPONDENCE.md` section 7.2 item 6, a recorded
divergence with its own ledger in `test_conformance_state.py`); the T candidates inherit that.

THESE SHAPES ARE OUTSIDE `W4Fragment` (`computedOrDirect` bans `.ttu` in a derived def), so
no theorem relates the two sides here. This module is the only evidence that they agree, and
it says so: agreement on these fixtures, not on the shape class.

SABOTAGE RECORD, Lean side, against the REAL zcli (2026-12-11): each mutant edited
`TtuDriver.lean`, rebuilt zcli (rc 0), ran this module + `test_conformance_tk132_leaf_rows.py`,
then restored the file byte-identical and rebuilt (`38 passed`). Literal `test_state_equal`
red sets (every mutant also reddens the sabotage test below through its baseline assert):

    M2 no parent `residueNamed` in `derivedTtuCands` (the fail-open guard: on `parent_neg` it
       drops `bob` from `neg`, so an excluded user rides the stars) -- `6 failed, 32 passed`:
        parent_neg, parent_neg_order2, parent_upos, parent_upos_order2, parent_upos_remove
    M1 no from-chain subject in `derivedTtuCands` -- `12 failed, 26 passed`:
        parent_neg, parent_neg_order2, parent_upos, parent_upos_order2, tainted_order2,
        tainted_target, three_strata, parent_neg_remove, parent_upos_remove, tainted_remove
        (+ TK132 `StD`)
    M5 no leaf-cone own key (`ttuKeysOf` (a)) -- `9 failed, 29 passed`:
        parent_upos, probe1_order2, three_strata, two_stratum, two_ttu_same_tupleset,
        remove_grant (+ TK132 `SlXt`, `SlXtR`)
    MS the whole scheduling channel (compiled `affectedKeysT` = `affectedKeys`, via
       `@[implemented_by]`, since the proofs restate the body) -- `16 failed, 22 passed`:
        parent_neg_order2, parent_upos, parent_upos_order2, probe1_order2, tainted_target,
        three_strata, two_stratum, two_ttu_same_tupleset, parent_neg_remove,
        parent_upos_remove, remove_grant, tainted_remove (+ TK132 `SlXt`, `SlXtR`, `StD`)
    MC candidates reverted to the computedRefs-only enumeration (compiled `enumJob2DT` =
       `enumJob2D`) -- `28 failed, 10 passed`: 21 of 24 `test_state_equal` cases (all but
       inter_ttu, neg_ttu, mixed_inter_direct), the `star_parent` pin, and all five TK132 cases

The spike's scratch-driver sweep (M3 target feeder, M4 tupleset feeder, M6 reachers of the
parent's target node; 2026-12-10) is in `docs/tk149-lean-ttu-in-derived-2026-12-10.md` §0.3.
The five `TK132` fixtures are compared in `test_conformance_tk132_leaf_rows.py`.

SABOTAGE, permanent (`test_python_from_chain_sabotage_reddens_exactly_the_derived_targets`):
with Python's from-chain subjects (`blocks.py::_wanted`) left out, the states must differ on
EXACTLY the fixtures whose TTU target is derived, and stay equal on the rest. It shows the
equality is a measurement that can fail, and on which rows.

STILL DIVERGENT, positively pinned (never xfailed): `star_parent`
(`test_star_parent_residual_is_exactly_one_bridge_edge`).
"""
from __future__ import annotations

import warnings

import pytest

from formal.conformance import runner
from formal.conformance.backends import graphindex_drive_ops
from formal.conformance.encode import build_request
from formal.conformance.extractor import (extract_sql_state, lean_graph_state,
                                          python_graph_state)
from tests.oracle import t
from zanzibar.graphindex import blocks
from zanzibar.graphindex.processor import DeltaProcessor

_HEAD = 'model\n  schema 1.1\n'

#: `viewer` UNDERIVED on the parent type: the TTU arm is a pure closure leaf (`access.0`).
_PURE = _HEAD + """type user
type group
  relations
    define member: [user]
type folder
  relations
    define viewer: [user%s]
type doc
  relations
    define parent: [folder%s]
    define member: [user]
    define banned: [user]
    define access: %s
"""


def _pure(access: str, viewer_extra: str = "", parent_extra: str = "") -> str:
    return _PURE % (viewer_extra, parent_extra, access)


#: `viewer` DERIVED on the parent type: Python plan kind `derived-ttu`, no leaf index.
_TAINTED = _HEAD + """type user
type folder
  relations
    define e: [user]
    define b: [user]
    define viewer: e but not b
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define access: viewer from parent but not banned
"""

#: Derived target whose positive operand takes a star grant and a stored userset.
_TAINTED_US = _HEAD + """type user
type group
  relations
    define member: [user]
type folder
  relations
    define e: [user, user:*, group#member]
    define b: [user]
    define viewer: e but not b
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define access: viewer from parent but not banned
"""

_THREE = _HEAD + """type user
type folder
  relations
    define e0: [user]
    define b0: [user]
    define e: e0 but not b0
    define b: [user]
    define viewer: e but not b
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define access: viewer from parent but not banned
"""

_TWO = _HEAD + """type user
type folder
  relations
    define viewer: [user]
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define locked: [user]
    define access: viewer from parent but not banned
    define open: access but not locked
"""

#: One parent tuple puts TWO edges on one path (`TK-349`): alice -> f1#t1 -> d1#r1 -> f1#t2.
_TWO_EDGES = _HEAD + """type user
type folder
  relations
    define t1: [user]
    define t2: [doc#r1]
type doc
  relations
    define parent: [folder]
    define banned: [user]
    define r1: t1 from parent
    define r2: t2 from parent
    define access: r2 but not banned
"""

_A = t('...', 'user', 'alice', 'viewer', 'folder', 'f1')
_F1D1 = t('...', 'folder', 'f1', 'parent', 'doc', 'd1')
_F1D2 = t('...', 'folder', 'f1', 'parent', 'doc', 'd2')
_BAN2 = t('...', 'user', 'alice', 'banned', 'doc', 'd2')
_G = t('member', 'group', 'g1', 'e', 'folder', 'f1')
_CM = t('...', 'user', 'carol', 'member', 'group', 'g1')
_STAR = t('...', 'user', '*', 'e', 'folder', 'f1')
_BB = t('...', 'user', 'bob', 'b', 'folder', 'f1')
_AE = t('...', 'user', 'alice', 'e', 'folder', 'f1')
_BE = t('...', 'user', 'bob', 'e', 'folder', 'f1')

_BUT_NOT = "viewer from parent but not banned"

#: name -> (schema, tuples in write order). Add-only.
FIXTURES: dict[str, tuple[str, list]] = {
    "probe1_full": (_pure(_BUT_NOT), [_A, _F1D1, _F1D2, _BAN2]),
    "probe1_order2": (_pure(_BUT_NOT), [_F1D1, _A]),
    "attribution": (_pure("(viewer from parent or member) but not banned"),
                    [_A, _F1D1, t('...', 'user', 'bob', 'member', 'doc', 'd1')]),
    "multi_parent": (_pure(_BUT_NOT),
                     [_A, _F1D1, t('...', 'folder', 'f2', 'parent', 'doc', 'd1'),
                      t('...', 'user', 'bob', 'viewer', 'folder', 'f2'),
                      t('...', 'user', 'bob', 'banned', 'doc', 'd1')]),
    "userset_member": (_pure(_BUT_NOT, viewer_extra=", group#member"),
                       [t('member', 'group', 'g1', 'viewer', 'folder', 'f1'), _CM, _F1D1,
                        t('...', 'user', 'dave', 'member', 'group', 'g1'),
                        t('...', 'user', 'dave', 'banned', 'doc', 'd1')]),
    "star_viewer": (_pure(_BUT_NOT, viewer_extra=", user:*"),
                    [t('...', 'user', '*', 'viewer', 'folder', 'f1'), _F1D1, _A,
                     t('...', 'user', 'bob', 'banned', 'doc', 'd1')]),
    "inter_ttu": (_pure("viewer from parent and member"),
                  [_A, _F1D1, t('...', 'user', 'alice', 'member', 'doc', 'd1'),
                   t('...', 'user', 'bob', 'member', 'doc', 'd1')]),
    "neg_ttu": (_pure("member but not viewer from parent"),
                [_A, _F1D1, t('...', 'user', 'alice', 'member', 'doc', 'd1'),
                 t('...', 'user', 'bob', 'member', 'doc', 'd1')]),
    "two_ttu_same_tupleset": (
        _pure("(viewer from parent or viewer from parent) but not banned"), [_F1D1, _A]),
    "mixed_inter_direct": (_pure("[user] and viewer from parent"),
                           [_F1D1, _A, t('...', 'user', 'alice', 'access', 'doc', 'd1'),
                            t('...', 'user', 'bob', 'access', 'doc', 'd1')]),
    "two_stratum": (_TWO, [_A, _F1D1, t('...', 'user', 'bob', 'viewer', 'folder', 'f1'),
                           t('...', 'user', 'bob', 'locked', 'doc', 'd1')]),
    "tainted_target": (_TAINTED, [_AE, _F1D1, _BE, _BB]),
    "tainted_order2": (_TAINTED, [_F1D1, _AE, _BE, _BB,
                                  t('...', 'user', 'alice', 'banned', 'doc', 'd1')]),
    "parent_upos": (_TAINTED_US, [_G, _CM, _F1D1]),
    "parent_upos_order2": (_TAINTED_US, [_F1D1, _CM, _G]),
    "parent_neg": (_TAINTED_US, [_STAR, _BB, _F1D1,
                                 t('...', 'user', 'dave', 'banned', 'doc', 'd1')]),
    "parent_neg_order2": (_TAINTED_US, [_F1D1, _STAR, _BB]),
    "three_strata": (_THREE, [t('...', 'user', 'alice', 'e0', 'folder', 'f1'), _F1D1]),
}

#: name -> (schema, op stream). Each ends on a REMOVE-affected state.
OP_STREAMS: dict[str, tuple[str, list]] = {
    "remove_grant": (_pure(_BUT_NOT),
                     [("add", _A), ("add", _F1D1),
                      ("add", t('...', 'user', 'bob', 'viewer', 'folder', 'f1')),
                      ("remove", _A)]),
    "remove_parent": (_pure(_BUT_NOT),
                      [("add", _A), ("add", _F1D1), ("add", _F1D2), ("remove", _F1D1)]),
    "remove_ban": (_pure(_BUT_NOT),
                   [("add", _F1D1), ("add", _A),
                    ("add", t('...', 'user', 'alice', 'banned', 'doc', 'd1')),
                    ("remove", t('...', 'user', 'alice', 'banned', 'doc', 'd1'))]),
    "tainted_remove": (_TAINTED, [("add", _AE), ("add", _F1D1), ("add", _BE),
                                  ("remove", _AE), ("add", _BB)]),
    "parent_upos_remove": (_TAINTED_US, [("add", _G), ("add", _CM), ("add", _F1D1),
                                         ("remove", _CM)]),
    "parent_neg_remove": (_TAINTED_US, [("add", _STAR), ("add", _BB), ("add", _F1D1),
                                        ("remove", _BB)]),
    # `TK-349`: whom a key is re-evaluated for. A changed parent moves people its row does
    # not name; one of several readers leaves; one retraction takes two edges of one path.
    "tainted_parent_leaves": (_TAINTED, [("add", _AE), ("add", _BE), ("add", _F1D1),
                                         ("add", _F1D2), ("remove", _F1D1)]),
    "tainted_parent_moves": (_TAINTED, [("add", _AE), ("add", _F1D1),
                                        ("add", t('...', 'user', 'bob', 'e', 'folder', 'f2')),
                                        ("add", t('...', 'folder', 'f2', 'parent', 'doc', 'd1')),
                                        ("remove", _F1D1)]),
    "one_reader_leaves": (_TAINTED_US, [("add", _G), ("add", _CM),
                                        ("add", t('...', 'user', 'dave', 'member', 'group', 'g1')),
                                        ("add", _F1D1), ("add", _F1D2), ("remove", _CM)]),
    "two_edges_of_one_path": (_TWO_EDGES, [("add", t('...', 'user', 'alice', 't1', 'folder', 'f1')),
                                           ("add", t('r1', 'doc', 'd1', 't2', 'folder', 'f1')),
                                           ("add", _F1D1), ("add", _F1D2), ("remove", _F1D1)]),
}

#: The fixtures whose TTU target is DERIVED on the parent type (schemas `_TAINTED`,
#: `_TAINTED_US`, `_THREE`): the ones Python's from-chain subjects contribute to.
_DERIVED_TARGET = frozenset({
    "tainted_target", "tainted_order2", "parent_upos", "parent_upos_order2", "parent_neg",
    "parent_neg_order2", "three_strata", "tainted_remove", "parent_upos_remove",
    "parent_neg_remove", "tainted_parent_leaves", "tainted_parent_moves", "one_reader_leaves"})

_STAR_PARENT = (_pure(_BUT_NOT, parent_extra=", folder:*"),
                [_A, t('...', 'folder', '*', 'parent', 'doc', 'd1')])

ALL = sorted(FIXTURES) + sorted(OP_STREAMS)


def _require_zcli() -> None:
    try:
        runner.zcli_path()
    except runner.ZcliUnavailable:
        pytest.skip("zcli not built (run `lake build zcli` in formal/lean)")


def _lean_ops_state(schema: str, ops: list) -> dict:
    """`extractor.lean_graph_state`'s projection, for an op stream (that helper takes
    tuples only)."""
    raw = runner.run_state(build_request(schema, [], [], (), mode="graph-state", ops=ops))
    edges = frozenset((tuple(s), tuple(o)) for s, o in raw["edges"])
    residues: dict[tuple, tuple] = {}
    for (ot, on, rel), stars, neg, upos in raw["residues"]:
        row = (frozenset((a, b) for (a, b) in stars),
               frozenset((a, b, c) for (a, b, c) in neg),
               frozenset((a, b, c) for (a, b, c) in upos))
        if any(row):                                    # P4: empty row
            assert (ot, on, rel) not in residues
            residues[(ot, on, rel)] = row
    return {"edges": edges, "residues": residues}


def _lean(name: str) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if name in FIXTURES:
            return lean_graph_state(*FIXTURES[name])
        return _lean_ops_state(*OP_STREAMS[name])


def _python(name: str) -> dict:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if name in FIXTURES:
            return python_graph_state(*FIXTURES[name])
        session, _widx, _proc, store_id, _accepted = graphindex_drive_ops(*OP_STREAMS[name])
        try:
            return extract_sql_state(session, store_id)
        finally:
            session.close()


def _diff(lean: dict, py: dict) -> str | None:
    only_lean = sorted(lean["edges"] - py["edges"])
    only_py = sorted(py["edges"] - lean["edges"])
    res = sorted(k for k in set(lean["residues"]) | set(py["residues"])
                 if lean["residues"].get(k) != py["residues"].get(k))
    if not (only_lean or only_py or res):
        return None
    return (f"only-lean edges={only_lean} only-python edges={only_py} "
            f"residue rows that differ={[(k, lean['residues'].get(k), py['residues'].get(k)) for k in res]}")


def test_fixture_tables_are_disjoint_and_named():
    assert not set(FIXTURES) & set(OP_STREAMS)
    assert _DERIVED_TARGET <= set(ALL)
    assert len(ALL) == 28


@pytest.mark.parametrize("name", ALL)
def test_state_equal(name):
    """Edge set and residue rows are EQUAL, and the comparison is not vacuous: Python wrote
    at least one row (edge or residue) on a derived relation of `doc`.

    Sabotage 2026-12-25 (`TK-349`), in the compiled driver (`TtuDriver.lean::scopeOfT`), literal:
    without its `tuplesetRow` exception, `13 failed, 19 passed` (12 shapes here with a derived
    target, plus the sabotage test's baseline). With each key given only the scope of its OWN
    rows, `2 failed, 30 passed`: `two_edges_of_one_path: only-lean edges=[(('user', 'alice',
    '...', ''), ('doc', 'd1', 'access', ''))]`, a stale ALLOW, and that baseline."""
    _require_zcli()
    lean, py = _lean(name), _python(name)
    derived = {"access", "open"}
    assert (any(e[1][0] == "doc" and e[1][2] in derived for e in py["edges"])
            or any(k[0] == "doc" and k[2] in derived for k in py["residues"])), (
        f"{name}: Python wrote nothing on a derived doc relation (vacuous fixture)")
    d = _diff(lean, py)
    assert d is None, f"{name}: {d}"


def test_star_parent_residual_is_exactly_one_bridge_edge():
    """POSITIVE pin of what still differs under a STAR tupleset parent (`parent: [folder,
    folder:*]`, stored `folder:* parent doc:d1`; outside `TtuStarFree`). The public edge and
    the residues agree; the model keeps one bridge edge Python's projection does not show.
    Red if that changes either way."""
    _require_zcli()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        lean, py = lean_graph_state(*_STAR_PARENT), python_graph_state(*_STAR_PARENT)
    assert sorted(lean["edges"] - py["edges"]) == [
        (('folder', 'f1', 'viewer', ''), ('folder', '*', 'viewer', 'any'))]
    assert sorted(py["edges"] - lean["edges"]) == []
    assert lean["residues"] == py["residues"]
    assert (('user', 'alice', '...', ''), ('doc', 'd1', 'access', '')) in lean["edges"]


def test_python_from_chain_sabotage_reddens_exactly_the_derived_targets(monkeypatch):
    """Permanent sabotage of the INSTRUMENT: with Python's from-chain
    subjects left out, the two states differ on EXACTLY `_DERIVED_TARGET` and stay equal elsewhere.

    Observed 2026-12-10 (against the scratch T-driver, before the fix landed), RED set:
    tainted_target, tainted_order2, tainted_remove, parent_upos, parent_upos_order2,
    parent_neg, parent_neg_order2, three_strata, parent_upos_remove, parent_neg_remove.
    Re-observed 2026-12-11 against the real zcli: this test passes, so the red set is
    exactly that one.
    2026-12-26: `TK-349` moved the cascade to `blocks.py`, which names these subjects in
    `_wanted`; patching `DeltaProcessor._from_chain_keys` alone then reddened nothing
    (`assert set() == {'one_reader_..._order2', ...}`, gate run 51984669394). Both are patched."""
    _require_zcli()
    lean = {n: _lean(n) for n in ALL}
    assert [n for n in ALL if _diff(lean[n], _python(n))] == []        # baseline
    with monkeypatch.context() as m:
        m.setattr(DeltaProcessor, "_from_chain_keys", lambda self, *a, **k: [])
        m.setattr(blocks, "_wanted", lambda o: {
            (rel, t, name) for leaf, ops in o.leaves.items()
            if leaf[0] == "derived-userset" for t, rel, name in ops.keys})
        red = {n for n in ALL if _diff(lean[n], _python(n)) is not None}
    assert red == set(_DERIVED_TARGET), sorted(red ^ set(_DERIVED_TARGET))
    assert [n for n in ALL if _diff(lean[n], _python(n))] == []        # patch undone


_A_OR = _HEAD + """type user
type doc
  relations
    define a: [user]
    define b: [user]
    define c: [user]
    define access: a or (b but not c)
"""


def test_model_reconciles_the_changed_subjects_only():
    """`TK-349`: the driver re-evaluates a dirty object for the round's changed subjects, not
    for everyone. The edge SET cannot show that (a whole-object pass ends in the same set), but
    the model's multiplicity can: it adds one copy of a derived edge each time the subject is
    re-evaluated with a true answer (`CORRESPONDENCE.md` section 7.2 item 6). Alice is
    evaluated once and then left alone by two writes about bob; bob twice, by his own two.

    Sabotage 2026-12-25, `scopeOfT` returning everyone, literal: `assert {'alice': 3, 'bob': 2}
    == {'alice': 1, 'bob': 2}`, and nothing else in this module red."""
    _require_zcli()

    def access_counts(tuples: list) -> dict:
        counts = lean_graph_state(_A_OR, tuples)["edge_counts"]
        return {s[1]: n for (s, o), n in counts.items() if o[2] == "access"}

    alice = t('...', 'user', 'alice', 'a', 'doc', 'd1')
    bob = [t('...', 'user', 'bob', rel, 'doc', 'd1') for rel in ('a', 'b')]
    assert access_counts([alice, *bob]) == {"alice": 1, "bob": 2}
