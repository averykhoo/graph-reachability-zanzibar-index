"""State-level graph conformance — the canonical-state extractors (G1,
FINAL_REVIEW §4(a)).

Two extractors producing THE SAME representation-neutral canonical form:

  * `python_graph_state` — drive the real `WildcardIndex` + `DeltaProcessor`
    through the synchronous v1 write path (exactly as `graphindex_answers` /
    `test_conformance_graph.py` do — same `graphindex_drive` helper), then read
    the final SQL state (`Node` / `Edge` / `Residue` rows) back out.
  * `lean_graph_state` — run `zcli` mode `"graph-state"` (the `graphRun` fold of
    the `ReachedBy` chain's own constructors, `GraphIndex/Exec.lean` +
    `Cli.lean`) and parse its canonical JSON.

Canonical form::

    {"edges":    frozenset of (subj_key, obj_key),
     "residues": {(obj_type, obj_name, relation):
                      (stars, neg, upos)}}         # three frozensets

with node keys the SYMBOLIC `(type, name, predicate, wildcard)` 4-tuples
(`wildcard` in `''`/`'any'`/`'all'` — the `Node.wildcard` encoding, which the
Lean side maps its `Variant` onto), `stars` a frozenset of `(type, predicate)`
shapes, and `neg`/`upos` frozensets of `(type, name, predicate)` subject
triples (Python node ids decoded through `Node`).

The encodings differ BY DESIGN (HANDOFF item 1), so the comparison applies the
following documented projections — nothing else is dropped, and a mismatch
outside these classes fails the gate:

  P1 **Closure rows.** Python materializes the transitive closure as `Edge`
     rows; the Lean model computes reachability on demand from direct edges
     only. Projection: keep only rows with `direct_edge_count > 0` — the
     closure is a FUNCTION of the direct set, so equality of the direct sets
     pins the closure too (and check-parity over the shared grid observes it).
  P2 **Wildcard bridges.** Python materializes bridge edges (`concrete →
     w_any` in-bridges and `w_all → concrete` out-bridges,
     `wildcard.py:_ensure_bridges`) so `check` stays O(1); the Lean model
     never creates them — its read probes the `w_any`/`w_all` endpoints
     directly (`probeNonDerived`, `State.lean`). The model creates NO edge
     into a `w_any` node and NO edge out of a `w_all` node (grant edges run
     `w_any → object` and `subject → w_all`), so the bridge classes are
     exactly identifiable: drop Python direct edges whose TARGET is a `w_any`
     node or whose SOURCE is a `w_all` node.
     Honesty note (probed 2026-07-12; RE-MEASURED 2026-07-27 over the 21
     then-current corpora — 447 raw edge rows, 0 dropped; RE-MEASURED
     2026-07-29 over the 23 corpora then in `GRAPH_FRAGMENT` — 477 raw edge
     rows, P2 dropped 0; **RE-MEASURED AGAIN 2026-08-09 over the 25 corpora
     then in the fragment, after `reconvergent_diamond`/`reconvergent_derived`
     landed — `graph_fragment_ledger()` reports 498 raw edge rows, P2 dropped
     0 of them**, and the compiled `bridged_in_shapes`/`bridged_out_shapes`
     are EMPTY on every one of those 25):
     bridges arise only for wildcard-userset / object-wildcard shapes,
     both outside `W4Fragment`, so P2 still never fires; it is kept (and
     documented) for robustness if the corpus set ever widens, not because it
     is load-bearing today. Re-measure this when `GRAPH_FRAGMENT` grows — the
     claim is only as current as the corpus set it was measured over, which is
     how it went stale at 19 and again at 21.
  P3 **Multiplicity — NARROWED 2026-07-29 to the DERIVED arm only; the
     untainted arm is now compared EXACTLY.** This projection used to read
     "Python ref-counts a repeated direct edge in one row
     (`direct_edge_count = 2`); the model's edge list repeats the pair. Both
     sides compare as SETS (the Lean dump already deduplicates)" — i.e. it
     asserted the two multiplicities CORRESPOND and only the representation
     differs, and dropped both. That was wrong in two ways, and it is the
     adjudication of `CORRESPONDENCE.md` §7.2.

     **(a) The claim is false on the derived arm.** Python writes a
     processor-derived edge by a presence DIFF —
     `src/zanzibar/graphindex/processor.py::DeltaProcessor._reconcile_subject` computes
     `want_edge and not has_edge` — so a re-derived edge changes NOTHING and
     `direct_edge_count` on such a row is always 0 or 1. The Lean model has no
     presence test (`GraphIndex/Write.lean::admitEdge` is `(a != b) && !reach b a`;
     `GraphIndex/State.lean::addEdge` conses unconditionally) and its cascade
     re-enumerates every existing holder (`GraphIndex/CascadeEnum.lean::edgeHolders`),
     so it adds one copy each time a subject is re-evaluated with a true answer. Since
     2026-12-25 (`TK-349`) only the subjects a round changed are re-evaluated; before
     that everyone was, and before 2026-09-05b every existing copy counted as one more
     candidate, so the multiplicity compounded per cascade leg.

     **(b) The drop was hiding a correspondence that HOLDS.** On edges whose
     target relation is NOT derived, the model's list multiplicity and Python's
     `direct_edge_count` agree exactly — including the genuinely non-unit case
     (`nary_union` routes `alice` onto the untainted `any_of` from all three
     arms: both sides say 3). Dropping that was pure lost assurance.

     Projection as it now stands: compare `direct_edge_count`-weighted
     multiplicity EXACTLY on every edge whose target relation is untainted, and
     drop it only on edges into a derived (boolean-tainted) relation, where it
     is a declared model artifact. The dropped quantity is not un-gated — it is
     pinned per corpus against a golden by
     `test_conformance_state.py::test_derived_arm_multiplicity_ledger`, so the
     artifact's SHAPE is now a checked quantity rather than an invisible one.

     **Measured 2026-07-29**, over the 23 corpora then in `GRAPH_FRAGMENT`: of
     the 171 edges then compared, **153 were untainted-arm and agreed exactly**
     (152 at multiplicity 1, one at 3) and **18 were derived-arm and all
     diverged** —
     Python uniformly 1, Lean 4 … **1013** (`two_stratum_cascade`). Note the
     Lean growth is worse than the `1 → 2 → 4 → 8` recorded in
     `CORRESPONDENCE.md` §7.2 when the finding was filed: with several
     candidates at a key it compounds superlinearly. **That growth is gone**: re-measured
     2026-12-25, all 22 derived-arm rows are 1 on both sides. The exemption stays, because
     two writes about one subject still give the model 2 copies
     (`test_conformance_state.py::test_edge_counts_channel_is_not_clamped`).

     The exemption is decided from the SCHEMA (`zanzibar.schema.compute_taint`),
     not from `Edge.derived`, so a mis-set flag cannot silently move the
     boundary — and the two classifications are cross-checked against each other
     (`_classify_edges`), which is itself a new I5-adjacent pin.
  P4 **Empty residues.** Python deletes an all-empty residue row
     (`processor._store_residue`: "empty residues are deleted, never
     stored"); the Lean model stores possibly-empty rows
     (`reconcileResidueKey`, read-equivalent via `getD Residue.empty`). The
     Lean dump emits its rows RAW so the divergence stays observable;
     `lean_graph_state` applies the documented drop here.
  P5 **Nodes are not compared.** Python GCs implicit nodes at refcount 0 and
     the processor GCs derived-public anchors; the model never removes a node
     (and never creates bridge endpoints' `w` nodes). Node sets differ by
     design; the state gate compares what nodes MEAN — edges and residues.
     **Precisely what P5 costs (ZT-P4-5(c), measured 2026-07-27).** It is not
     "the Lean model has no nodes": `GraphIndex/State.lean::GraphState` HAS a
     `nodes : List NodeKey` field. Three separate facts make it uncomparable:
     (i) zcli's `"graph-state"` dump emits only `edges` and `residues`
     (`Cli.lean::stateJson` has no node key), so no node data crosses the seam
     at all; (ii) even if it did, the model never GCs while Python does, so
     node-SET equality is false by design — the gate would have to compare a
     projection, and any projection weak enough to hold is implied by the edge
     and residue equality already asserted; (iii) there is no comparable node
     PROPERTY — Python's `Node.implicit` and `Node.reference_count` have no
     counterpart in Lean's `NodeKey` (which is just `(type, name, pred,
     variant)`). Quantified (2026-07-27, over the corpora then in the
     fragment): of **235** `Node` rows, **194** were
     endpoints/references of the COMPARED state and so
     pinned implicitly by the edge+residue equality; the remaining **41** are
     invisible to this gate entirely — they exist only to carry P1-dropped
     closure rows. (That 41 is as measured 2026-07-27, when P6 also dropped
     leaf-family edges; P6 retired 2026-09-05, so some of those nodes are now
     endpoints of COMPARED rows and the live figure will be lower.)
     What IS gated instead, and Python-side only:
     `test_conformance_state.py::test_python_nodes_are_all_justified` (no orphan
     node rows; 0 orphans measured across every in-fragment corpus). Node FLAG
     behaviour remains, in `CORRESPONDENCE.md` §7's words, "invisible to the
     gate by construction" — the concession is now quantified, and repeated in
     `FINAL_REVIEW.md` §3 / `ARCHITECTURE.md` §6.
  P6 **RETIRED 2026-09-05.** Was the leaf-family storage split: Python's
     compiler routes a boolean def's storage onto `<relation>.<index>` leaf
     families and the model wrote public names, so leaf-named edges were
     dropped before comparison (76 rows on the 25-corpus fragment when
     retired). Board row `P3` (leg 7, step 4c-ii + step 7) re-pointed the
     model's logged write path onto the same leaf-routed closure
     (`GraphIndex/LeafRules.lean::GraphState.writeRulesRaw` wired into
     `Cascade.lean::GraphState.writeLoggedRules`), so those rows are now
     compared; there is no dotted-relation filter left in `_edge_projection`.

  P7 **`Residue.version` is dropped** (declared 2026-07-27, ZT-P4-5(b); it
     was being dropped SILENTLY before, which is the thing this projection
     fixes — an undeclared exclusion is indistinguishable from an oversight).
     `src/zanzibar/graphindex/models.py::Residue` carries a `version` column, incremented by
     `src/zanzibar/graphindex/processor.py::DeltaProcessor._store_residue` on every changing
     reconcile and checked for monotonicity by invariant **I7**
     (`src/zanzibar/graphindex/invariants.py::_check_residue_rows`).
     **Reason it cannot be compared: the Lean model has no such field.**
     `GraphIndex/State.lean::Residue` is `⟨stars, neg, upos⟩` — its doc comment
     says so in as many words ("whose `version` column has NO Lean
     counterpart") — and `grep -rn 'version' lean/ZanzibarProofs/GraphIndex/`
     finds only that comment. There is no monotone counter anywhere in the
     model to compare against, so this is a MODELLING GAP, not a
     representation difference like P1–P5 (the other five, since P6 retired
     2026-09-05): unlike those, no argument recovers
     the dropped information from what remains. It is recorded as such in
     `CORRESPONDENCE.md` §7.2, and the consequence is stated there and here:
     **I7 is gated by nothing formal.** Its only pins are Python-side —
     `src/zanzibar/graphindex/invariants.py` under paranoia mode in `tests/`. Concretely, the
     `version` values this gate throws away are real data: measured 2026-07-27,
     the 11 residue rows then in the curated state gate carried versions 2 and 3
     (and the `residue_rich` corpus's rows 4 and 5), i.e. the counter is
     genuinely advancing and genuinely unobserved here.

Anything NOT projected — the direct grant/rewrite edge set (including
rule-routed fan-out and processor-written derived edges) and every non-empty
residue's stars/neg/upos — must be EQUAL, per corpus. This gate found P6 on
its first run (state-level divergence with full check-parity): the state gate
demonstrably fails on representation drift the verdict gate cannot see.
"""

from __future__ import annotations

import json

from sqlmodel import select

from formal.conformance import runner
from formal.conformance.backends import graphindex_drive
from formal.conformance.encode import build_request

NodeKey = tuple  # (type, name, predicate, wildcard)
SubjKey = tuple  # (type, name, predicate)


def derived_relations(schema_text: str) -> frozenset:
    """The `(type, relation)` pairs that compile to DERIVED (boolean-tainted)
    predicates — the P3 multiplicity exemption boundary.

    Read from the SCHEMA via `zanzibar.schema.compute_taint`, deliberately not
    from `Edge.derived`: the exemption must not be movable by the very flag a
    divergence would corrupt. `_classify_edges` cross-checks the two.
    """
    from zanzibar.schema import compute_taint, parse_schema_ast

    return compute_taint(parse_schema_ast(schema_text))


# --------------------------------------------------------------------------- #
# Python side
# --------------------------------------------------------------------------- #

def _edge_projection(nodes: dict, e) -> str | None:
    """Which projection drops this raw `Edge` row — `"P1"`/`"P2"` — or
    `None` if the row survives to be compared.

    **THE single implementation of the edge-side projection cascade.** Both
    `extract_sql_state` (which keeps the survivors) and `projection_ledger`
    (which counts the drops) route through it, so a published drop count cannot
    describe a different filter than the gate actually applies. That is not a
    stylistic preference: the count is only worth publishing if breaking the
    filter breaks the count, and two implementations would drift into exactly
    the "reports a number nobody checks" shape this pin exists to kill.

    Order is load-bearing and matches the historical cascade: P1 is decided
    before the node lookup, so a closure-only row is dropped without touching
    `nodes` (preserved from the pre-2026-08-05 inline form, which never looked
    up endpoints for a P1 row).
    """
    if e.direct_edge_count <= 0:
        return "P1"                                     # closure-only row
    subj, obj = nodes[e.subject_id], nodes[e.object_id]
    if obj[3] == "any" or subj[3] == "all":
        return "P2"                                     # bridge edge
    return None


def projection_ledger(session, store_id: str) -> dict[str, int]:
    """Count, for ONE store, how many raw rows each projection drops.

    Returns `raw` / `P1` / `P2` / `compared` (edges, and `P1+P2+compared == raw`
    by construction) plus `nodes` (raw `Node` rows, all of
    which P5 drops) and `residues` (rows kept — residues are keyed on the public
    relation, so no edge projection touches them).

    WHY THIS IS A FUNCTION AND NOT A COMMENT. These figures were prose for two
    years, restated in three places, and every copy went stale: the 2026-07-27
    measurement (21 corpora, 447 raw, 62 by P6, 154 compared) was still being
    quoted on 2026-08-05 against a 23-corpus set whose real figures were then
    477 raw, 73 by P6, 171 compared. The recipe to re-derive them lived only in a
    docstring as an English description of a `python -c` invocation. It is now
    executable, aggregated by `graph_fragment_ledger`, and pinned by
    `doc_counts.py` — `ZT-P3-5`'s "a quoted count is not just stale, it is
    unenforced" applied to the one number that measures the gate's own blindness.
    """
    from zanzibar.graphindex.models import Node, Residue
    from zanzibar.graphindex.pairstore import iter_pairs

    nodes: dict[int, NodeKey] = {
        n.id: (n.type, n.name, n.predicate, n.wildcard)
        for n in session.exec(
            select(Node).where(Node.store_id == store_id)).all()
    }
    out = {"raw": 0, "P1": 0, "P2": 0, "compared": 0,
           "nodes": len(nodes), "residues": 0}
    for e in iter_pairs(session, store_id):
        out["raw"] += 1
        reason = _edge_projection(nodes, e)
        out[reason if reason is not None else "compared"] += 1
    out["residues"] = len(session.exec(
        select(Residue).where(Residue.store_id == store_id)).all())

    if out["P1"] + out["P2"] + out["compared"] != out["raw"]:
        raise AssertionError(                           # cannot happen; pinned anyway
            f"projection_ledger: drops+compared != raw for {store_id}: {out}")
    return out


def graph_fragment_ledger() -> dict[str, int]:
    """`projection_ledger` summed over every in-fragment corpus, freshly driven.

    This is the executable form of the recipe `test_conformance_state.py` used to
    describe in English ("drive `graphindex_drive` over `sorted(GRAPH_FRAGMENT)`
    and apply `extract_sql_state`'s own filters"). Deterministic — the corpora are
    fixed and the drive is add-only — which is what lets `doc_counts --check`
    compare it by exact string equality.

    Costs a few seconds — it drives every `GRAPH_FRAGMENT` corpus with real
    graph-index writes, paranoia mode ON. No corpus count here on purpose
    (`ZT-P3-5` / HANDOFF "Rhythm" 3b): the current per-projection totals
    live in `FINAL_REVIEW.md`'s generated counts block, machine-checked by
    `verify.sh` step 4e via `doc_counts --check`.
    """
    from formal.conformance.backends import graphindex_drive
    from formal.conformance.corpus import GRAPH_FRAGMENT, SCHEMAS

    total = {"corpora": 0, "raw": 0, "P1": 0, "P2": 0,
             "compared": 0, "nodes": 0, "residues": 0}
    for name in sorted(GRAPH_FRAGMENT):
        schema_text, tuples, object_wildcards = SCHEMAS[name]
        session, _widx, store_id = graphindex_drive(
            schema_text, tuples, object_wildcards)
        try:
            one = projection_ledger(session, store_id)
        finally:
            session.close()
        total["corpora"] += 1
        for k, v in one.items():
            total[k] += v
    return total


def extract_sql_state(session, store_id: str) -> dict:
    """Read the canonical state off the SQL tables (projections P1–P2, P5, P7 —
    P6 retired 2026-09-05;
    P3 is applied by `diff_states`, which needs the schema's taint set).

    `edge_counts` carries `direct_edge_count`-weighted multiplicity for the same
    keys as `edges`; `derived_flag` records `Edge.derived` per key so the
    schema-driven P3 exemption can be cross-checked against it (`None` on a
    store whose pairs are compressed sets, which keeps no flag).
    """
    from zanzibar.graphindex.models import Node, Residue
    from zanzibar.graphindex.pairstore import iter_pairs

    nodes: dict[int, NodeKey] = {
        n.id: (n.type, n.name, n.predicate, n.wildcard)
        for n in session.exec(
            select(Node).where(Node.store_id == store_id)).all()
    }

    edges = set()
    edge_counts: dict[tuple, int] = {}
    derived_flag: dict[tuple, bool] = {}
    for e in iter_pairs(session, store_id):
        # P1 (closure-only) / P2 (bridge). The cascade
        # lives in `_edge_projection` so `projection_ledger` counts exactly the
        # rows this drops — see that function's docstring.
        if _edge_projection(nodes, e) is not None:
            continue
        subj, obj = nodes[e.subject_id], nodes[e.object_id]
        edges.add((subj, obj))
        # P3: multiplicity is KEPT here and compared exactly on the untainted
        # arm; `diff_states` applies the derived-arm drop.
        edge_counts[(subj, obj)] = (edge_counts.get((subj, obj), 0)
                                    + e.direct_edge_count)
        # ``None``: a store in the set form keeps no flag.
        derived_flag[(subj, obj)] = (None if e.derived is None else
                                     bool(derived_flag.get((subj, obj))) or e.derived)

    residues: dict[tuple, tuple] = {}
    for r in session.exec(
            select(Residue).where(Residue.store_id == store_id)).all():
        obj = nodes.get(r.object_node_id)
        if obj is None:
            raise AssertionError(
                f"residue row {r.id} references missing node {r.object_node_id} "
                f"(dangling id — extraction cannot be trusted)")
        stars = frozenset((t, p) for (t, p) in json.loads(r.stars))

        def _subjects(ids_json: str, field: str, r=r) -> frozenset:  # bind loop var (B023)
            out = set()
            for nid in json.loads(ids_json):
                n = nodes.get(nid)
                if n is None:
                    raise AssertionError(
                        f"residue row {r.id} {field} references missing node "
                        f"{nid} (dangling id)")
                out.add((n[0], n[1], n[2]))
            return frozenset(out)

        key = (obj[0], obj[1], r.relation)
        # P7: `r.version` is deliberately NOT part of the canonical form — Lean's
        # `Residue` has no such field, so there is nothing to compare it to. See
        # the P7 paragraph in the module docstring; I7 is gated Python-side only.
        residues[key] = (stars, _subjects(r.neg, "neg"),
                         _subjects(r.upos, "upos"))

    return {"edges": frozenset(edges), "edge_counts": edge_counts,
            "derived_flag": derived_flag, "residues": residues}


def python_graph_state(schema_text: str, tuples, object_wildcards=()) -> dict:
    """Drive the real graph index over the corpus, extract the final state."""
    session, _widx, store_id = graphindex_drive(schema_text, tuples,
                                                object_wildcards)
    try:
        return extract_sql_state(session, store_id)
    finally:
        session.close()


def python_bulk_graph_state(schema_text: str, tuples, object_wildcards=()) -> dict:
    """BULK-BUILD the real graph index from the corpus as a tuple snapshot
    (`backends.bulk_build_drive` -> `store.build_index(bulk=True)` ->
    `src/zanzibar/graphindex/bulk_build.py`), then extract the SAME canonical state as
    `python_graph_state` — same `extract_sql_state`, same projections P1/P2/P5/P7.

    Board row `P17`. The two Python extractors differ ONLY in how the index came
    to exist: `python_graph_state` grows it write-by-write through the logged
    path the Lean `ReachedBy` chain models; this one constructs the final state
    in one offline pass, which no Lean constructor describes. Their canonical
    states are compared EXACTLY — multiplicity on BOTH arms — by
    `test_conformance_bulk_state.py`, and the bulk state is diffed against the
    Lean model directly under the usual projections.

    Out of scope here, by design: the outbox. The bulk path writes exactly one
    `SNAPSHOT` row for the whole build, whereas the incremental path's outbox is
    a per-write delta history; neither is part of the
    canonical state this gate compares (Lean's `graph-state` dump has no outbox
    channel).
    """
    from formal.conformance.backends import bulk_build_drive

    session, _widx, store_id = bulk_build_drive(schema_text, tuples,
                                                object_wildcards)
    try:
        return extract_sql_state(session, store_id)
    finally:
        session.close()


# --------------------------------------------------------------------------- #
# Lean side
# --------------------------------------------------------------------------- #

def lean_graph_state(schema_text: str, tuples, object_wildcards=()) -> dict:
    """Run zcli mode "graph-state" on the corpus and parse the canonical form.

    Applies projection P4 here (drop all-empty residue rows): the Lean dump
    emits its stored-but-empty rows raw, so the model/Python divergence is
    observable upstream of this documented drop.
    """
    raw = runner.run_state(build_request(schema_text, tuples, [],
                                         object_wildcards, mode="graph-state"))
    edges = frozenset(
        (tuple(subj), tuple(obj)) for subj, obj in raw["edges"])
    edge_counts: dict[tuple, int] = {}
    for (subj, obj), n in raw["edgeCounts"]:
        edge_counts[(tuple(subj), tuple(obj))] = n
    if set(edge_counts) != set(edges):
        raise AssertionError(
            "zcli edgeCounts / edges disagree on the key set — the multiplicity "
            "channel is not describing the same edges as the set channel "
            f"(only-counts={sorted(set(edge_counts) - set(edges))}, "
            f"only-edges={sorted(set(edges) - set(edge_counts))})")
    residues: dict[tuple, tuple] = {}
    for (ot, on, rel), stars, neg, upos in raw["residues"]:
        stars_s = frozenset((t, p) for (t, p) in stars)
        neg_s = frozenset((t, n, p) for (t, n, p) in neg)
        upos_s = frozenset((t, n, p) for (t, n, p) in upos)
        if not (stars_s or neg_s or upos_s):
            continue                                    # P4: empty row
        key = (ot, on, rel)
        if key in residues:
            raise AssertionError(f"duplicate residue key in zcli dump: {key}")
        residues[key] = (stars_s, neg_s, upos_s)
    return {"edges": edges, "edge_counts": edge_counts, "residues": residues}


# --------------------------------------------------------------------------- #
# The diff
# --------------------------------------------------------------------------- #

def _classify_edges(py: dict, tainted: frozenset) -> dict:
    """Split compared edge keys into derived-arm / untainted-arm by SCHEMA taint,
    cross-checking the classification against Python's own `Edge.derived` flag.

    The two must agree: I5 makes the delta processor the only writer of incoming
    direct edges on derived-public families, and users' raw writes are routed onto
    `<rel>.<n>` leaf families. A disagreement means either the taint computation
    or the `derived` flag is wrong, and either way the P3 exemption boundary is
    not where this module claims it is — so it raises rather than silently
    exempting the wrong set.

    **⚠ Corrected 2026-08-08; P6 RETIRED 2026-09-05.** This paragraph used to end
    the leaf-family clause with "**which P6 already dropped**", i.e. it justified
    the agreement by saying leaf rows never reach this function. That was
    load-bearing-sounding and FALSE as an explanation, and it would have become
    actively misleading the moment P6 retired
    (`formal/history/leaf-family-split-scope-2026-08-05.md` §6/§7 step 2) — which
    has now happened: leaf rows DO reach this function. The agreement never
    depended on P6; it is STRUCTURAL, on both sides:

      * a leaf family is registered in `RuleSet.compiled.leaf_families`, NOT in
        `schema_info.derived_families`, and `WildcardIndex._derived_write_ctx`
        (`src/zanzibar/graphindex/wildcard.py`) gates the `derived` stamp on `derived_families`
        membership under `processor_writes` — so a leaf row is `derived=False`
        structurally, and would be even if the processor wrote it; and
      * `derived_relations` -> `compute_taint(parse_schema_ast(...))` ranges over
        DECLARED relations, where `.` is reserved
        (`src/zanzibar/schema/errors.py::validate_write_identifiers` and the parser's
        relation-name check) — so a dotted pair can never enter the taint set.

    Both predicates are therefore False on every leaf row, and cannot disagree.
    Measured 2026-08-08 by removing the P6 branch AHEAD of time, over the 23
    corpora then in the fragment: all 23 classified with **0 raises**, all 73
    then-newly-surviving leaf keys landing in the untainted arm. That measurement
    refuted the scope doc's "it raises on disagreement — settle this before
    deleting the filter" as a hazard for THIS class of row, and it is superseded
    by the live tree: P6 retired 2026-09-05, so the 25-corpus fragment's 76 leaf
    rows now run through this function for real.
    Per the house preference for a mechanical refusal over a doc paragraph, the
    structural claim is pinned by
    `test_conformance_state.py::test_leaf_rows_are_structurally_untainted`.
    """
    derived, untainted, bad = set(), set(), []
    for key in py["edge_counts"]:
        obj = key[1]
        by_schema = (obj[0], obj[2]) in tainted
        by_flag = py["derived_flag"].get(key, False)
        if by_flag is not None and by_schema != by_flag:
            bad.append((key, by_schema, by_flag))
        (derived if by_schema else untainted).add(key)
    if bad:
        raise AssertionError(
            "P3 edge classification disagreement (schema taint vs "
            "Edge.derived) — the multiplicity exemption boundary is not "
            "where extractor.py claims:\n" + "\n".join(
                f"  {k[0]} -> {k[1]}: by_schema={s} by_flag={f}"
                for k, s, f in sorted(bad)))
    return {"derived": derived, "untainted": untainted}


def diff_states(lean: dict, py: dict, tainted: frozenset) -> str | None:
    """Symmetric-difference diff of two canonical states; None iff equal.

    `tainted` is the schema's derived `(type, relation)` pairs, from
    `derived_relations`; it drives projection P3 as narrowed 2026-07-29 — edge
    MULTIPLICITY is compared exactly on the untainted arm and dropped only on the
    derived arm.

    **It is REQUIRED, deliberately.** Defaulting it to `None` would mean a new
    caller that forgot it silently got the pre-2026-07-29 set-only comparison
    back — i.e. this gate quietly reopening the exact blind spot it was narrowed
    to close, at full green. That is this repo's house failure mode
    (`docs/sabotage-procedure.md`), so the signature refuses rather than the
    docstring warning.
    """
    lines: list[str] = []

    only_lean = sorted(lean["edges"] - py["edges"])
    only_py = sorted(py["edges"] - lean["edges"])
    for e in only_lean:
        lines.append(f"  edge only in LEAN model : {e[0]} -> {e[1]}")
    for e in only_py:
        lines.append(f"  edge only in PYTHON     : {e[0]} -> {e[1]}")

    arms = _classify_edges(py, tainted)
    for key in sorted(arms["untainted"] & set(lean["edge_counts"])):
        lv, pv = lean["edge_counts"][key], py["edge_counts"][key]
        if lv != pv:
            lines.append(
                f"  edge MULTIPLICITY (untainted arm, P3) {key[0]} -> "
                f"{key[1]}: lean={lv} python={pv}")

    lkeys, pkeys = set(lean["residues"]), set(py["residues"])
    for k in sorted(lkeys - pkeys):
        lines.append(f"  residue only in LEAN model : {k} = {lean['residues'][k]}")
    for k in sorted(pkeys - lkeys):
        lines.append(f"  residue only in PYTHON     : {k} = {py['residues'][k]}")
    for k in sorted(lkeys & pkeys):
        lres, pres = lean["residues"][k], py["residues"][k]
        for field, lv, pv in zip(("stars", "neg", "upos"), lres, pres, strict=True):
            if lv != pv:
                lines.append(
                    f"  residue {k} field {field}: "
                    f"only-lean={sorted(lv - pv)} only-python={sorted(pv - lv)}")

    return "\n".join(lines) if lines else None
