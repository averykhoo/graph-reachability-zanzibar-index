---
type: Task
id: TK-320
title: 'Backend acceptance parity: graph and set engine accept the same schemas (DEC-29)'
pri: NOW
state: closed
deps: [TK-312]
source: session 2026-12-05b
created: 2026-12-05
moved: 2026-12-09b
updated: 2026-12-09b
status: deprecated
closed: 2026-12-09b
---

Backend acceptance parity (DEC-29): the graph index and the set engine accept exactly the same schemas (and the same data, D10).

## Acceptance
- A parity test fails if any schema (fixtures + hypothesis generators) is accepted by one backend and refused by the other, standalone SetEngine included; sabotaged red first (docs/sabotage-procedure.md).
- Census docs/tk311-acceptance-census-2026-12-05.md D1-D10 each resolved one way: the graph learns it (D2 via TK-312), or BOTH refuse with a REFUSED SHAPE block whose message says the shape is not supported because it has no known use yet (not that it is impossible), per DEC-29.
- D3-D8 (object wildcards / star tuplesets / wildcard usersets meeting a derived relation): default both-refuse unless a use case is found (OpenFGA sample-stores survey, TK-311 follow-up).
- D10 (group#member data cycle refused on graph admission): resolve and flip tests/*::test_admission_asymmetry_is_deliberate to a parity pin.
- D1 (enable_boolean=False): decide whether the flag survives.
- Update docs/spec-deviations.md P2 item 8 and the graph-boolean-ivm-spec "survives only for decision-15 rejections" line.

## Traps
- Never narrow by editing a golden/oracle result. Fixing toward the set engine is the default (CLAUDE.md § Who decides); refusal is only for shapes with no known use.

## Log

- 2026-12-08b (claude-code/claude-opus-5-5): Rerank 2026-12-08b, owner approved the proposal (verbatim: "okay to the prioritization" ... "okay to 321 before 315"). TK-263 (lift the two scope rejections) is merged here: its two rejections are census rows D3-D8 in docs/tk311-acceptance-census-2026-12-05.md (compiler.py::_reject_object_wildcard_scope and the boolean.py wildcard-userset refusal), which this row resolves under DEC-29 (graph learns the shape, or both backends refuse it). Carry TK-263 evidence: formal/FINAL_REVIEW.md section (j), 48 real schemas, 0 rejections.
- 2026-12-09a (claude-code/claude-opus-5-5): Owner 2026-12-09 (verbatim): "Okay to 320 now, what else is next?" -- TK-320 in NOW confirmed.
- 2026-12-09b (claude-code/claude-sonnet-5-5): BUILT, uncommitted (builder claude-sonnet-5-5, 2026-12-09b). Map: docs/tk320-acceptance-parity-2026-12-09.md. D3-D8 both-refuse (no use in 50 sample stores or Atlassian fixtures), messages end with errors.py::NO_KNOWN_USE; SetEngine re-raises (D10 gone, test_admission_asymmetry_is_deliberate -> test_data_cycle_admission_is_at_parity); D2 was TK-312. PROVISIONAL call (D1): enable_boolean=False KEPT as a caller-chosen restriction that SetEngine/Store cannot reach (pinned by tests/test_tk320_acceptance_parity.py); deleting it would delete the TK113 fence pin and ~10 control uses; owner may ask for deletion. New tests/test_tk320_acceptance_parity.py sabotaged red (11 failed with the old swallow restored in process). Retired with reasons: TK116 set-vs-oracle walks on refused schemas. RED/OWED for integrator: claim_rot pins for boolean.py::_build_plan_tree and compiler.py::_reject_object_wildcard_scope (message-only change, re-read CORRESPONDENCE rows), floors/FINAL_REVIEW counts, CLAUDE.md ASK-1 gotcha line saying graph refuses / set engine accepts. Next: gate, commit.
- 2026-12-09b (claude-code/claude-sonnet-5-5): Round-4 fixes (uncommitted, nothing committed): userdocs/_ext/refused_shapes.py::OVERRIDES entry for setengine/engine.py ("__init__", 0) fingerprint 64fdcda78a49 -> a4a3cddf977e after re-reading the override text against the new INSTEAD line (override says "As described there", consistent; no text change needed). tests/test_userdocs_refused_shapes.py: 4 passed (was RED). BUILDS/verified (READ, logs in .scratch/2026-12-09b/v4/rc.txt): full grep-derived set of 121 modules (v3 set + test_tk123_equivalence_refusals, test_tk146_sabotage_profile, test_tk175_self_parent_node_recreate, test_unproven_extension_warning, test_userdocs_refused_shapes), seed 0. formal/conformance/test_conformance_enum.py alone: 9 passed (the v3 zcli rc=0xC0000142 failures were environmental). scripts/lint_gate.py: clean (rc 0). RED, all not TK-320 edits: (1) tests/test_claim_rot_gate.py 8 failed = the owed claim_rot pins (boolean.py::_build_plan_tree plus other body-changed pins incl. persistedLeaves, WildcardIndex.check, models.Edge from other work in the tree), integrator's job. (2) scripts/handoff_lint.py: 2 FAILs, docs/tk-324-verify-2026-12-08.md and docs/tk324-citation-lint-2026-12-08.md are ACTIVE-PLAN with TK-324 closed; need `context-engine doc freeze` (not mine). (3) tests/test_tk146_sabotage_profile.py::test_ci_profile_replays_stored_failure failed once in the batch (1234567 not in seen seeds), passes alone (8 passed): flaky under the batch, not believed either way. Still owed to the integrator: CLAUDE.md ASK-1 gotcha ("graph refuses, set engine accepts") still false; docs/criteria.md AC-3 cell; claim_rot pins; floors and FINAL_REVIEW.md counts. Docs: docs/tk320-acceptance-parity-2026-12-09.md, docs/tk-320-verify-2026-12-09.md. Single next action: integrator updates claim_rot pins/floors/counts, freezes TK-324 docs, runs the gate, then commits TK-320 paths.
- 2026-12-09b (claude-code/claude-sonnet-5-5): Committed bfba9aa (fast-checked, not gated). Docs: docs/tk320-acceptance-parity-2026-12-09.md, docs/tk-320-verify-2026-12-09.md. LANDED: both backends refuse the same texts, parity test tests/test_tk320_acceptance_parity.py. BUILDS: lint_gate rc=0, reader modules rc=0. RED: tests/test_claim_rot_gate.py (owed claim_rot pins, integrator); handoff_lint only the 2 TK-324 freeze complaints. Shared parser/json_frontend/oracle hunks carry TK-321 condition messages. Next: full gate (coordinator).
- 2026-12-09b (claude-code/claude-opus-5-5): closed: done in bfba9aa (+ integrate 1cac1d2); full gate + 6-seed fuzz green 2026-12-10 (gate_status COVERED). Both backends accept and refuse the same texts; D3-D8 both-refuse with NO_KNOWN_USE. PROVISIONAL: D1 keeps enable_boolean=False as a compile option only (pinned). Polish left: spec-deviations P2 item 5 still says the set engine handles such schemas 3-way; the userdocs stage title "Shapes the graph index cannot compile" now covers both backends.
  residual risk: none
