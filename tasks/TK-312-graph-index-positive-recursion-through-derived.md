---
type: Task
id: TK-312
title: 'Graph index: positive recursion through derived relations (SCC fixpoint cascade)'
pri: NEXT
state: closed
deps: [TK-311]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-08b
updated: 2026-12-08b
status: deprecated
closed: 2026-12-08b
---

Graph index: positive recursion through derived relations (size L; XL if Lean modelled).

## What
Let a derived (boolean) relation depend positively on itself or its SCC (Confluence "view from parent" with and/but-not): SCC least-fixpoint cascade; over-delete + re-derive (DRed without counting) on revoke; data cycles (page:a parent page:b, page:b parent page:a) stay legal; oracle-pinned. Design: plan §4 and the PROVISIONAL decision linked to this row.
- src/zanzibar/schema/boolean.py::_stratify: Tarjan SCCs instead of Kahn; refuse only SCCs with a negative edge (second line behind parser.py::_validate_stratified_negation); reword the REFUSED SHAPE block.
- src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade: per-SCC fixpoint, frontier-bounded; backfill and audit_fixpoint walk SCCs.
- Revoke: clear the downstream region, recompute as least fixpoint from base facts plus region boundary.
- Lean gap: add an entry to formal/CORRESPONDENCE.md §7.1 (cascade-model gaps); keep modelled symbol names so the lean phase anchors still resolve. Modelling it in Lean is a separate SOMEDAY row/note on TK-258.

## Why
The one shape where the backends disagree on the owner's schema; equivalence is the primary consideration (CLAUDE.md Who decides; DEC-24).

## Acceptance
- Row B's refusal pin flips to a 4-way matrix run (both SetOps, I9-audited per op).
- tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES loses 'cycle'; generator produces positive-recursive schemas; stateful ParityEngine machine includes from-parent recursion with data cycles.
- Sabotage: skip the region clear -> data-cycle test red; one-pass cascade -> two-level restriction red; re-add a _stratify refusal -> _assert_recorded_scope_rejection red. Literal output in docstrings.
- Full gate green incl. fuzz sweep (algorithm change).

## Deps
B.

## Read first
docs/atlassian-integration-plan-2026-12-03.md §4 (design), §5-6; docs/atlassian-integration-verify-2026-12-03.md; docs/sabotage-procedure.md.

## Traps
- Recomputing from persisted sibling state is unsound on cyclic data without the over-delete step.
- Do not edit CLAUDE.md or amend DEC-8 as part of this row (owner's call).

## Log

- 2026-12-08b (claude-code/claude-sonnet-5-5): PARKED (2026-12-08b), verdict after 3 verify rounds: SOUND-WITH-FIXES, not SOUND. LANDED UNCOMMITTED in tree: src/zanzibar/schema/boolean.py (Tarjan _stratify), schema/compiler.py, errors.py, parser.py, graphindex/processor.py, wildcard.py, bulk_build.py, store/build.py; tests/test_tk312_scc_cascade.py, test_tk312_scc_solve.py, test_tk312_stratify.py (new) plus edits to existing tests; formal/CORRESPONDENCE.md, verify.sh, FINAL_REVIEW.md, correspondence_anchor_pin.txt. Docs: docs/tk312-scc-fixpoint-plan-2026-12-08.md, docs/tk-312-verify-2026-12-08.md. BUILDS: the 3 tk312 test modules, 61 passed (rc 0, bare pytest). NOT RUN: verify.sh gate, fuzz sweep, doc_counts --check (coordinator owns). RED/OWED (R3-1): lookup_reverse on chain world (schema 'view: (entry and ok) or view from parent', entry/ok: [user, page#entry], chain a->b->c, tuples page:b#entry ok page:b and page:c#entry ok page:c) is unpinned; _derived_reverse_candidates root _seen matching on (relation,o_type) only is a possible unsoundness. Fixes: (1) add fixed test in tests/test_tk312_scc_cascade.py comparing graph lookup_reverse keys (_graph_lookup_reverse_keys) to both set engines per page, asserting ('page','b','entry') in keys for page a; (2) permanent monkeypatch sabotage test per .scratch/2026-12-08b/r3/sab_seen.py, literal output in docstring; (3) optional lookup_reverse rule in tests/test_hypothesis.py::RecursiveParityMachine. Then re-run doc_counts --check (MIN_TESTS_ALL moves), time Confluence-heavy tiles, full verify.sh + fuzz, commit with TK-312. NEXT ACTION: write the R3-1 test and sabotage pin, and fix the product code if the lookup comparison is red.
- 2026-12-08b (claude-code/claude-sonnet-5-5): 2026-12-08b r2 (UNCOMMITTED, nothing committed). In tree: TK-312 work (schema/*, graphindex/{processor,wildcard,bulk_build}.py, store/build.py, many tests, docs/tk312-scc-fixpoint-plan-2026-12-08.md, docs/tk-312-verify-2026-12-08.md). This round: R3R2-1 fixed: tests/test_tk126_ttu_target_name_collision.py::RECURSIVE_SERVED added; formal/conformance/test_conformance_leaf_rules.py::test_tk126_copies_match_their_source now asserts the excluded keys equal the SERVED entries with non-empty compiled.sccs, and corpus copy == SERVED minus them. Sabotage: RECURSIVE_SERVED cut to B_multi -> rc 1 (AssertionError {'B_multi','D_self'} == {'B_multi'}); corpus key C dropped -> rc 1; both restored by byte copy; module 80 passed rc 0. Verify doc line 266 'Four tests' reworded; handoff_lint.py clean rc 0. RED: none known. NOT yet run: doc_counts --generate then --check, full phased gate (lean, conf-tile 1-5, tests-tile 1-4, context-engine lint), fuzz sweep. Next action: doc_counts --generate/--check, then the phased gate, fuzz, then commit by path.
- 2026-12-08b (claude-code/claude-sonnet-5-5): LANDED 63be586 (local, unpushed). BUILDS: fast-checked per commit message; handoff_lint clean (15 checks). RED: none known. Next: full gate + fuzz sweep (coordinator), then close.
- 2026-12-08b (claude-code/claude-sonnet-5-5): Fix round 6 (uncommitted, gate NOT re-run). Doc: docs/tk312-scc-fixpoint-plan-2026-12-08.md section "Fix round 6". LANDED: GRAPHADMISSION_SCOPE['strat'] is MIXED (shadowed_by computedOrDirect|directArmsBare: a TTU loop fails only computedOrDirect, a userset loop only directArmsBare, both measured); positive-cycle probes (ttu, userset) put back as ADMITTED + SHADOWED; count pin LOUD 12 / MIXED 2; anchor pin regenerated (1 anchor); CORRESPONDENCE.md 'other twelve' sentence and section 7.1 twoStrata reason corrected; tk126 control now pins is False on recursive schemas. Sabotaged each guard, red as expected. GREEN: pin module 71, fragment module (532 with it), claim_rot --check, handoff_lint. RED/UNKNOWN: full gate not run (CORRESPONDENCE.md edit stales lean). NEXT: re-verify with a fresh agent, then run lean + all tiles + context-engine lint, then commit by path.
- 2026-12-08b (claude-code/claude-sonnet-5-5): State 2026-12-09 (fix round 6 review fixes): 63be586 committed, gate RED/UNRUN; tree holds uncommitted fix-round 5/6 changes (CORRESPONDENCE.md, FINAL_REVIEW.md, graphadmission scope probes/pin, correspondence_anchor_pin.txt, verify.sh, tests/test_hypothesis.py). Docs: docs/tk-312-verify-2026-12-08.md (Fix round 5 review), docs/tk312-scc-fixpoint-plan-2026-12-08.md (correction added at top: twoStrata claim false; truth is computedOrDirect/directArmsBare). Review nits fixed: dropped 'again' in test_graphadmission_scope_pin.py docstring, plan-doc correction, TK-258 comment appended. RED/owed: lean stale (md edits), full phased verify.sh not run, context-engine lint not run, fuzz sweep not run. Next action: run bash formal/verify.sh lean first, then conf-tile/tests-tile phases one per command, lint, fuzz; then commit by path.
- 2026-12-08b (claude-code/claude-sonnet-5-5): LANDED 0b361e2 (positive-cycle probes restored as ADMITTED; strat row MIXED; fast-checked). next: gate stale phases
- 2026-12-08b (claude-code/claude-sonnet-5-5): LANDED f039484: lint_gate clean (B023 benign, F401 x3 removed), 73 tests fast-checked. Next: full gate (lean 4h onward), then close. Not pushed.
- 2026-12-08b (claude-code/claude-opus-5-5): closed: positive recursion through derived relations: Tarjan SCC stratify, per-SCC least-fixpoint cascade with over-delete + re-derive, SCC audit vs from-scratch solve (63be586, 0b361e2, f039484); 7 verify rounds; full ten-phase gate COVERED on f039484 + fuzz sweep seeds 7 19 31 53 71 97 all five modules green (2026-12-09, .scratch evidence summarised in docs/tk-312-verify-2026-12-08.md)
  residual risk: RISK-19
