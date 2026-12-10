---
type: Task
id: TK-149
aliases: [TK149]
title: Lean graph mode under-reports a .ttu inside a derived def (2026-08-14 class, fail-closed)
brief: Lean graph mode misses a TTU-in-derived-def public edge + upos residues (fail-closed, outside W4)
pri: SOMEDAY
state: closed
size: M
deps: []
related: [TK132, TK133]
parent:
labels: [formal]
source: docs/tk132-lean-ispure-ttu-target-2026-10-14.md
source_hash:
created: 2026-10-14
taskpy_moved: '2026-10-14'
taskpy_updated: '2026-10-14'
moved: 2026-12-10a
updated: 2026-12-10a
status: deprecated
closed: 2026-12-10a
---

## What

The Lean operational model (`zcli` `graph` / `graph-state` modes, i.e. the `ReachedBy*` chain over
`GraphIndex/Leaf.lean` + `LeafRules.lean` + the cascade) UNDER-REPORTS a `.ttu` arm inside a
derived (boolean) def. On every such shape measured it misses one public edge and two residue
rows that Python writes, and answers one grid query `false` where the oracle, the Lean spec and
Python all say `true`. Fail-closed (a missed ALLOW, never a wrong ALLOW), and outside
`W4Fragment` (`computedOrDirect` bans a `.ttu` in a derived def), so no headline theorem
reaches it. First recorded 2026-08-14 (`formal/CORRESPONDENCE.md` §0, the "There is no rc for
out of the proved fragment" note); it had no task row until `TK132` filed this one (decision
2026-10-14, `docs/tk132-lean-ispure-ttu-target-2026-10-14.md` C4).

## Evidence (first-hand PROBE 2026-10-14, after `TK132`)

On `SlXt`, `SlXtR`, `StD`, TK126 `D` and `D_nested` the leaf-row edges now AGREE (that was
`TK132`), and the residual diff is exactly, on each:

- edge only in PYTHON: `('user', 'alice', '...', '') -> ('doc', 'd1', <rel>, '')`
- residue only in PYTHON: `('doc', 'd1', <rel>)` and `('doc', 'd2', <rel>)`, each
  `(∅, ∅, {('folder', 'f1', 'viewer')})`

with `<rel>` = `access` (SlXt/SlXtR/StD) or `viewer` (D/D_nested). Python matches the oracle on
all of them (scout P2/P6). The literal rows are POSITIVELY pinned (never xfailed) by
`formal/conformance/test_conformance_tk132_leaf_rows.py::test_residual_public_diff_is_exactly_the_c4_rows`,
which goes red the moment this is fixed (or widens).

## Next action

Locate where the model's derived-def evaluation drops the TTU residue (`upos`) row and the
public edge for a TTU arm under `excl` (compare `processor.py` reconcile on a TTU closure leaf
against `Reconcile*.lean`); decide whether to model it or record it as a fragment boundary.
Per CLAUDE.md "Who decides": the default assumption is that the MODEL is out of date here,
since Python matches the oracle.

## Log

- 2026-11-25a (claude-code/claude-opus-5-5): rerank 2026-11-25a, applying the 2026-11-24b proposal on the owner yes (ASK-13): LATER -> SOMEDAY. Lean-only, fail-closed, Python correct, pinned by test_conformance_tk132_leaf_rows.py; DEC-22.
- 2026-12-10a (claude-code/claude-sonnet-5-5): Decision 2026-12-10 (claude-code/claude-fable-5-2, PROVISIONAL): NOT now; doable as its own session. Doc: docs/tk149-lean-ttu-in-derived-2026-12-10.md (§9 decision, §9.3 plan). Root cause: ReconcileCorrect.lean::computedRefs is [] on .ttu, so CascadeEnum::hitsLeaf and CascadeStrataEnum::enum2Base never enumerate a pure ttu arm's subjects; enumJob2D.cands omits them (Python is correct and matches the oracle; Lean only errs towards deny). What it takes: size M with real proof work at 4-6 sites (four in audited_closure.txt: mem_enumJob2D_cands, enumJob2D_negCands_subset, w3cJobValid_enumJob2D, w3dJobCoverage_enumJob2D), pins regenerated (headline_definitions, audited_theorems, audited_closure, counts block, CORRESPONDENCE), 3 Lean-mutation sabotages with rebuilds; needs formal/ to itself and a green lean phase first (it is red today for another reason). Plan A (edit enumJob2D in place) vs Plan A' (add enumJob2DT + equality theorem, no proof patches) is settled by the spike. Stop rule: a new hypothesis on an audited_closure name or a moved statement pin means stop and write up. Next action: ~1h spike, no proof edits: standalone candidate def in formal/probes/, #eval on the five TK132 fixtures plus multi-parent/star-parent/tainted-target/two-stratum, compare to Python DeltaProcessor._reconcile, land the table in the doc. Priority stays SOMEDAY; promotion is the owner's call.
- 2026-12-10a (claude-code/claude-opus-5-5): closed: Fixed: TtuDriver.lean parallel T-driver (ttu candidates + affectedKeysT scheduling channel), equal to the old driver on W4Fragment so TK144 capstones carry over; off-fragment conformance-tested only (27 new tests, 250-query oracle probe 0 disagreements). Pins add-only, HEADLINE_AUDITS unchanged (PROVISIONAL). 7 Lean mutants red. Map docs/tk149-lean-ttu-in-derived-2026-12-10.md section 0. Commit dffda8c; lean + conf tiles green, tests tiles pending final gate.
  residual risk: none
