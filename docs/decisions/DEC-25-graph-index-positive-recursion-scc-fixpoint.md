---
type: Decision
id: DEC-25
title: 'Graph index positive recursion: SCC fixpoint cascade with over-delete and re-derive on revoke'
actor: claude-code/claude-opus-5-5
decision_status: ACCEPTED
decided: 2026-12-03
session: 2026-12-03a
body_sha: sha256:09a296d5424dccc1dd3c1d1877e8476d56957ba566fb622688e3529c779111e9
tasks: [TK-312]
accepted_by: claude-code/claude-opus-5-5
covered_by: DEC-26
---

Design call for TK-312 (positive recursion through derived relations in the graph index), by claude-code/claude-opus-5-5 from the fable plan, docs/atlassian-integration-plan-2026-12-03.md section 4. PROVISIONAL, not an owner decision; it serves DEC-24.

Decision. Lift the refusal of positive-only SCCs of derived relations in src/zanzibar/schema/boolean.py::_stratify (Tarjan SCCs replace Kahn; singletons keep today's strata; an SCC with a negative edge stays refused as a second line behind parser.py::_validate_stratified_negation). In src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade iterate each SCC to a least fixpoint (frontier-bounded; backfill and audit_fixpoint walk SCCs too). Adds are semi-naive and monotone. Revokes use over-delete then re-derive (DRed without counting): clear the downstream region of the changed key, recompute it as a least fixpoint from base facts and the region boundary; correct for arbitrary data including legal data cycles, cost O(region). Counting is the v2 refinement only if the churn benchmark (TK-316) says so.

Equivalence pin. Row TK-311's fixtures run 4-way in tests/test_matrix.py; 'cycle' leaves tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES; the generator and the stateful ParityEngine machine gain positive recursion with data cycles; sabotages (skip region clear, one-pass cascade, re-add a refusal) must go red.

Lean. Logged, not modelled: formal/CORRESPONDENCE.md section 7.1 entry; W4Fragment.twoStrata keeps the shape outside the proved fragment, and in-fragment behaviour is unchanged.

Rejected alternatives. (a) Lift the refusal only for tree-shaped data by refusing a parent cycle at write time: changes admission semantics the oracle lacks, a new divergence to close the old one. (b) Materialise the recursion as closure edges in ReachabilityIndex: and cannot be a closure edge, so the closure would describe something other than membership. (c) App-side precomputation: fails open on later space joins, cannot complement a group, and is a tolerated workaround that makes the backends differ by design.
