# Execution plan: NEXT + LATER rows after TK-314 / TK-323 (2026-12-06)

**Status: ACTIVE-PLAN** (docs/README.md §3), the coordinator's batch plan for the rows after TK-323; freeze when its last batch lands. Moved from `.scratch/2026-12-05c/triage/` on 2026-12-06 (session 2026-12-05c); the per-area triage notes follow as appendices.

**Correction 2026-12-06 (coordinator, DEC-33):** the per-row loop below says a full `verify.sh` per row. Under DEC-33 a row is committed on a fast check (the touched modules' tests, plus `lean` for md/Lean edits, message says "fast-checked"); the full phased gate runs once per batch and before every push, and at once for algorithm, locking/PG, `verify.sh`, floor or golden changes. TK-319 (task/doc-only changes need not re-run all ten phases) moves earlier for the same reason.

---


Provenance: REASONED from the triage JSON and `.scratch/2026-12-05c/triage/*.md`, plus a
first-hand READ of `pri:` lines in `tasks/` (TK-146, TK-308, TK-312, TK-313 = NEXT; TK-148,
TK-309 = LATER). No row was re-verified beyond that.

Preconditions: TK-314 is gated, committed (and pushed with its watcher, if the owner allows), and
then TK-323 is committed. **Nothing below starts before TK-323 lands.** All of these rows share
the one tree and the serial gate. Rows that touch TK-323's files (`tests/fga_schemas/`,
`tests/atlassian_worlds.py`) are TK-312 (fga_schemas/) and TK-316 (Atlassian bench). Both sit
well after it.

Per-row loop (the coordinator rule): build agent -> separate verify agent -> fix -> full
`verify.sh` (10 phases, one per command) + `context-engine lint` -> `context-engine commit` ->
`task close` with a comment. The coordinator reviews between batches.

## Batches in order

### Batch 1: gate de-risk, small, no algorithm change
| row | size | why here | acceptance |
|---|---|---|---|
| TK-146 | S | NEXT #1. It unblocks TK-145, TK-148 and TK-309, and it closes a fake-catch hole in every later sabotage. | A `HYPOTHESIS_PROFILE=sabotage` profile (database=None, no Phase.reuse) is registered in `test_hypothesis.py` and `test_lookup_hypothesis.py` and named in `sabotage-procedure.md`. Demo: `ci` replays a stored failure and `sabotage` does not. Removing database=None turns the demo red. |
| TK-306 | S | A docs-only addition to CORRESPONDENCE §7. It shares the lean re-gate with TK-307. | A §7 standing-limit entry for un-widened `W4Fragment.ttuStarFree`, with every anchor resolving and `lean` green. A sabotage cite of a nonexistent symbol turns the anchor check red. |
| TK-307 | M | Docs and stale-cite fixes. It shares the md re-gate. | The README §2 exemption rule carries no restated count. SEMANTICS.md:377 and ARCHITECTURE.md:277 cites are fixed and the boolean.py comment corrected. Each cited symbol greps in src. Re-gate lean. |
| TK-288 | S | Re-scoped: the premise is stale because zcli already emits `noLeafSubjects`. What is left is re-pointing the test. | `test_leaf_namespace_correspondence.py` differs against Lean's `admission.noLeafSubjects` over the corpus, and its stale docstring is fixed. Flipping `_not_leaf_name` turns it red. |

### Batch 2: hypothesis-dependent test rows (need TK-146)
| row | size | why here | acceptance |
|---|---|---|---|
| TK-145 | M | Uses the sabotage profile right away. | Catch rate under G1 and M1 over 8 or more runs with database=None, then either made deterministic or recorded, with number and date, in the `TestLookupSurfaceMachine` docstring. |
| TK-148 | M | Dep TK-146. The board says LATER but its log says NEXT. | A seeded set-only walk over the owc witnesses goes red under F1, with a `set_forward_excl>0` tripwire that is itself sabotaged red. Positive pins only. Regenerate the doc_counts block and floors. |
| TK-305 | S | Five small independent cleanups that fill the batch. | Each of the five is resolved or documented. Reverting each fix turns its new test or pin red. The `wildcard.py` content pin is moved on purpose. |

### Batch 3: CI rows. One owner-permitted push proves all three.
| row | size | why here | acceptance |
|---|---|---|---|
| TK-308 | S | NEXT (DEC-22). | `fuzz.yml` has a push trigger and no schedule, and its header cites DEC-22. CLAUDE.md and gate-runbook §3 are updated. A pushed SHA shows a fuzz run with a watcher verdict. A red module fails the run. |
| TK-301 | S | Same file family (`gate.yml`). | An engine install-and-lint job at ref 8e253bb..., plus a test pinning ref equality with CLAUDE.md. A corrupted record on a scratch branch fails the job. |
| TK-34 | M | Also edits `gate.yml`. Its ratio measurement feeds TK-228. | `benchmarks/canary.py` compares index against set engine with a generous ratio and is not a verify.sh phase. A planted 2x slowdown fires, and the literal output goes in the docstring. |
These are sequential inside one agent because TK-301 and TK-34 both edit `gate.yml`. The push and its CI proof wait for the owner's word, so the rows can commit locally and the "CI proof" half of their acceptance stays owed until the push.

### Batch 4: NEXT warning row + criterion markers
| row | size | why here | acceptance |
|---|---|---|---|
| TK-313 | M | NEXT, no deps. It edits `pytest.ini`, as TK-309 does, so the two run back to back. | Every construction path warns for `in_fragment=False` and names the failing fields. In-fragment schemas stay silent and strict mode raises. Existing warning and fragment tests stay green. Silencing the warning turns the pin red. The first decision is the message prefix versus a pytest.ini filter (otherwise the fixtures flood). |
| TK-309 | L | Dep TK-146. It wants the TK-313 `pytest.ini` state settled first. | A `criterion` marker under `--strict-markers` with collect-only counts unchanged. Each AC is set tested through an engine op only after a recorded sabotage was seen red (AC-6 must break one of I1-I14). |

### Batch 5: TK-312 alone (XL, algorithm change)
| row | size | why here | acceptance |
|---|---|---|---|
| TK-312 | XL | NEXT. It unblocks TK-320 and TK-316, touches `fga_schemas/` (so it must follow TK-323), and touches genswarm and test_hypothesis (so it goes before TK-322). | The refusal pin flips to the 4-way matrix (both SetOps, I9 per op). `_SCOPE_REJECTION_FAMILIES` loses 'cycle'. The stateful machine gets from-parent data cycles. Skipping the region clear, a one-pass cascade, and re-adding the `_stratify` refusal each go red. Full gate + fuzz sweep, and a CORRESPONDENCE §7 gap entry. Split it into reviewable sub-commits: SCC strata, then the fixpoint cascade, then backfill, then generators. |

### Batch 6: rows unblocked by TK-312
| row | size | why here | acceptance |
|---|---|---|---|
| TK-320 | L | Dep TK-312 (DEC-29). | A parity test that goes red when one backend accepts a schema and the other refuses it, sabotaged red first. D1-D10 are each resolved. D10 flips to a parity pin. A fuzz sweep if any case is learned. |
| TK-322 | L | Shares the generator files with TK-312, so it follows it. New draws may expose divergences, and TK-312 now accepts more of them. | A census shows D+C, D{u}+T and D+C+T drawn, and the doc records it. Disabling the mix makes them disappear from the census. Then a fuzz sweep; on a divergence, fix the Python. |
| TK-316 | M | Deps TK-314 and TK-312. | A dated results table, a verdict on counting/DRed, and the instrument control. A deliberately slowed write shows in the numbers. |

### Batch 7: PostgreSQL leg (one `pg_local.sh` container for the whole batch, stopped at batch end)
| row | size | why here | acceptance |
|---|---|---|---|
| TK-160 | S | PG, small. | An Event handshake, the >=5 floor kept, and repeated first-hand PG runs. Removing the handshake or the lock goes red. |
| TK-317 | M | PG. | A randomized multi-replica revoke -> tokened read, green on SQLite in the gate and on PG with `ZANZIBAR_PG_REQUIRED=1`. Removing catch-up-under-lock goes red. |
| TK-315 | M | No PG itself, but it is TK-318's prerequisite. | `check_many == [check(x)]` on both backends, tokened, untokened and stalled. Foreign-token refusal per batch. Swapping or dropping an element goes red. CHANGELOG entry. |
| TK-318 | L | Dep TK-315. PG round-trip. | `lookup_bitmap(ids=map) ==` mapped `lookup()` on both backends, exclusions included. The pg_roaringbitmap round-trip is green (first check it installs in the container). Dropping exclusions goes red. |

### Batch 8: formal/Lean
| row | size | why here | acceptance |
|---|---|---|---|
| TK-54 | M | Lean-only. It re-measures `MIN_SCANNED_LEAN_FILES`, so it gets its own batch, away from the count-moving test rows. | Scratch4cii is deleted, or renamed with a docstring. No dangling anchors. Floor and job count re-measured. `lean` green. A dangling anchor goes red. |
| TK-103 | M | Lean probe plus a report. | A tracked IN/OUT split of audited names against the union closure of the 8 headlines. Probe controls: `P4Bridge.bridge_holds_Sw` is OUT, plus one known-IN name. |

### Batch 9: long tail
| row | size | why here | acceptance |
|---|---|---|---|
| TK-321 | L | Moves to just after Batch 1 if the owner promotes it (see the questions below). It needs a network clone and a first-hand LICENSE read. | A pinned copy or subset at 6802b4d covering 36 models with 1417/220/108 assertions, plus 14 condition stores as a pinned counted skip. Inverted expectations go red. DEC-30 refusal messages. |
| TK-228 | L | Algorithm change, gated on TK-34's numbers. Step 1 is a measurement only. | Redundancy measured and recorded first. A two-tier memo only if that is motivated. Lookup oracle gate and fuzz sweep green, plus a CORRESPONDENCE §7 entry. A naive shared memo on the x/y counterexample goes red. |
| TK-319 | L | Gate machinery, so it runs last, when no other row is mid-gate. It would cut the cost of records-only commits for future sessions. | A reader census in a tracked doc. Dropping a reader makes scope_guard fail. A records-only change is COVERED after lean plus readers, while a code change still needs all ten phases. The push rule is recorded as PROVISIONAL. |

## Owner questions (phrased as goals and priorities)
1. **TK-266 (bulk-merge, XL):** "Do you have, or expect, a real large-batch ingest into an existing big index? If not, I will park TK-266 as SOMEDAY. If yes, I will write the full design after reading TK-314's numbers." Its own design note says to build it only for a concrete need.
2. **TK-302 (user stories):** "In your own words, what should this library let a user (an app developer) do? Here are the four draft goals, G-1 to G-4." Stories must carry the owner's words, so an agent cannot write them.
3. **TK-321 vs TK-308** (already pending from last session): should the OpenFGA sample-store conformance test become NEXT (I would run it right after Batch 1), or stay LATER?
4. **Push permission for Batch 3:** each of TK-308, TK-301 and TK-34 is only proven by a CI run on a pushed commit. "May I push once Batch 3 is gated, with the CI watcher running?"

## Close-as-done
None. Every row was confirmed still open by a grep in triage. TK-288's premise is partly stale; it is re-scoped (Batch 1), not closed.

## Effort estimate (honest)
Assumes about 1 h of serial gate per row, plus build and verify time. Sizing in this repo has come in LOW, so read these as lower bounds.
- S x7 (146, 306, 288, 305, 308, 301, 160): about 2 h each, so about 14 h.
- M x10 (307, 145, 148, 34, 313, 316, 317, 315, 54, 103): about 4 h each, so about 40 h.
- L x7 (309, 320, 322, 318, 321, 228, 319): about 8 h each, so about 56 h.
- XL TK-312: 20-30 h (algorithm change, Lean gap entry, fuzz sweep, likely several fix rounds).
- **Total: about 130-140 agent-hours for 25 autonomous rows**, of which about 25-30 h is serial gate time alone. Fuzz sweeps for 312, 320, 322 and 228 add more. That is several sessions, not one. The owner-blocked TK-266 and TK-302 are excluded.

## Open calls
- **Gate per row or per batch.** Per row (the stated loop) costs about 25 gate-hours but gives a clean resume point per row. Per batch saves about 15 h, but one red row then holds the batch's commits back, and the coordinator review has to separate whose change is red. Recommendation: per row for code rows; Batch 1's md-only rows (306, 307) may share one gate.
- **TK-148 and TK-309 priority drift** (board LATER, row log NEXT). Either promote them with `task promote` (cheap, PROVISIONAL), or leave them LATER and run them in the planned order anyway. Only the label differs.
- **TK-319 timing.** Run early: every later records-only commit becomes cheaper, but changing gate machinery under 20 queued rows risks every gate verdict that follows. Run last (as planned): this session pays full gates throughout.
- **TK-312 granularity.** One XL commit is simplest to gate but hardest to verify. Sub-commits each need a green gate, so 3-4 gate-hours more, but each piece gets an independent verifier.
- **TK-228 go/no-go** depends on TK-34's ratio. If TK-34 shows the index well inside the bound, TK-228 may close after its measurement step with no code change.

## Appendix: triage notes, tests (verbatim)

# Triage: TK-146, TK-145, TK-148, TK-322, TK-309 (2026-12-06, read-only, READ first-hand)

Shared fact: ci profile registered identically in tests/test_hypothesis.py and tests/test_lookup_hypothesis.py
(`Phase.explicit, Phase.reuse, Phase.generate, Phase.shrink`, no `database=None`); deep profile has no phases arg (default also reuses DB).
.github/workflows/fuzz.yml runs both modules with HYPOTHESIS_PROFILE input -> profile change reaches CI.

## TK-146 (NEXT) - still relevant, not done. S. Autonomous. Not algorithm change, no PG.
Evidence: no profile sets database=None; Phase.reuse in ci. docs/sabotage-procedure.md has no replay/database line (grep).
Plan: add 'sabotage' profile (database=None, no reuse) in BOTH modules (shared helper better), env HYPOTHESIS_PROFILE=sabotage, document in sabotage-procedure.md. Demo: stored failure present, sabotage profile does not replay.
Files: tests/test_hypothesis.py, tests/test_lookup_hypothesis.py, docs/sabotage-procedure.md, maybe tests/conftest.py. Adding a profile adds no tests.
## TK-145 (LATER) - still relevant. M (measurement-heavy: >=8 runs x G1 and M1 mutants, database=None). Autonomous.
Option (a) document rate is cheapest; (b)/(c) change machine. Dep: TK-146 (use sabotage profile). Files: tests/test_lookup_hypothesis.py, docs/tk142-... Shares file with TK-146 and TK-148 -> sequence.
## TK-148 (LATER on board; log says NEXT #2 - board state differs from log text, show says LATER) - still relevant. M. Autonomous.
Evidence: tests/test_lookup_oracle.py::_Gate.set_forward_excl counted only (lines ~610-661), no assert. Candidate walk via tests/test_tk116_oracle_only_setengine.py::WITNESSES/_witness_pool + test_lookup_oracle.py::_run_gate(allow_graph_absent=True). Needs mutant F1 run with database=None (dep TK-146). Adds tests (floors only rise, ok; but MIN floors equal live count -> new tests need floor bump? adding free per CLAUDE.md, though doc_counts block FINAL_REVIEW.md regenerates).
Files: tests/test_tk116_oracle_only_setengine.py (or new test), tests/test_lookup_oracle.py, formal/FINAL_REVIEW.md counts, formal/verify.sh floors.
## TK-322 (LATER) - still relevant (survey doc lists signatures never drawn). L. Autonomous (no owner voice).
Measure: swarm_schema_asts at tests/genswarm.py:428, _sweep_schema_asts tests/test_hypothesis.py:747; need census script. Changes generators -> changes draws -> may shake out real divergences (graph refuses D+C+T mixes? then it is a Python fix = scope explosion; ties to TK-312). Not an engine algorithm change itself but needs fuzz sweep after. Dep: none hard; TK-312 related. Files: tests/genswarm.py, tests/test_hypothesis.py, docs/tk311-openfga-samples-survey-2026-12-05.md.
## TK-309 (LATER on board; log says NEXT #1) - still relevant. L (6 criteria x sabotage + docs). Autonomous (criteria owner-accepted DEC-22).
Evidence: pytest.ini has --strict-markers and no `markers =` entry; no `mark.criterion` in tests/formal; docs/criteria.md all `planned`. Dep: TK-146 (stated). AC-3/AC-4 candidate tests unconfirmed. AC-6 sabotage must break an invariant I1-I14. Collect-only count must not change.
Files: pytest.ini, tests/test_matrix.py, tests/test_lookup_oracle.py, tests/test_p23_parser_refusal_parity.py, tests/test_refused_shape_comments.py, tests/test_tk122_release_metadata.py, tests/test_hypothesis.py, docs/criteria.md (via engine op), context.toml.

## Appendix: triage notes, ci (verbatim)

# Triage ci/gate rows (2026-12-06, READ first-hand; sizes REASONED)
- TK-308 open. fuzz.yml header still says on-demand (2026-10-07), only workflow_dispatch/workflow_call; no push. S. Files: .github/workflows/fuzz.yml, CLAUDE.md (Running things), docs/gate-runbook.md sec3. Needs a push to close (owner permission) + watcher. Sweep ~26 min sequential locally; matrix is 5 modules x 6 seeds.
- TK-34 open. benchmarks/canary.py absent; gate-runbook ~752 proposal. M. New benchmarks/canary.py + workflow job (CI config, own change) + sabotage test. Machine-relative ratio index vs set engine. Needs push to prove.
- TK-301 open. gate.yml has no engine job. Ref to pin is CLAUDE.md's 8e253bb06120... (task body's refs stale). S-M. gate.yml + a test holding the two refs equal. Needs push to prove red/green.
- TK-319 open. context.toml [gate.scopes.all] only, command=[]; scripts/gate_status.py::CODE_SCOPE_MD_KEEP exists. L (2026-12-06: 21 test files read tasks/HANDOFF; guard+sabotage+push rule). Files: context.toml, scripts/gate_status.py, tests/test_gate_status.py, docs/gate-runbook.md, CLAUDE.md. Touches gate machinery: coordinate with whoever holds the gate.
- TK-160 open. tests/test_postgres_ha.py::test_lock_discipline_keeps_log_commits_in_id_order: observer started before writers but still no handshake; assert len(samples)>=5. S. PG leg required.
- TK-317 open. No randomized replica test exists (tests/test_connectedstore_concurrency.py, test_tk79_outbox_replica.py are nearest). M. PG leg required.

## Appendix: triage notes, graph (verbatim)

# Triage: TK-312, TK-320, TK-316, TK-266, TK-315, TK-318 (read-only, 2026-12-06)
All rows still relevant; none done. Evidence READ first-hand (task show, grep).
- TK-312 XL, algorithm change, autonomous. boolean.py::_stratify is still Kahn (L693); only helper Tarjan is the stuck-subgraph reporter (L752). processor.py::DeltaProcessor._run_cascade L1504, backfill L1714, audit_fixpoint L1735 unchanged. test_hypothesis.py::_SCOPE_REJECTION_FAMILIES L1798 still has 'cycle'. Touch: schema/boolean.py, graphindex/processor.py, bulk_backfill.py (strata x7), wildcard.py, tests/test_hypothesis.py, genswarm.py, test_matrix.py, test_cascade_fixpoint_tier.py, test_boolean_compile.py, fga_schemas/, CORRESPONDENCE.md 7.1. Lean gap logged only.
- TK-320 L, after 312, autonomous (DEC-29 delegates; D10 resolve = fix toward set engine). Needs a census D1-D10 resolution; D2 via 312. Touch: setengine/engine.py (~725 compile catch), compiler.py, tests/test_tk116_oracle_only_setengine.py, spec-deviations.md. Algorithm change only for D10/D2 parts.
- TK-316 M, blocked on TK-314 (bench harness benchmarks/atlassian_scale_*.py uncommitted) + TK-312 for graph-side every-level encoding; perm_parent+set side can run earlier. No PG.
- TK-266 XL, blocked on TK-314 result; design doc docs/architecture/bulk-merge-design.md is a SKETCH, full design owed, needs Lean twin + differential identity gate. Gating "concrete ingest need" is a priority call: read TK-314 results doc first; if bench shows no need, owner chooses to keep SOMEDAY-like.
- TK-315 M, none: grep for check_many in src = 0 hits. Touch: store/_store.py, setengine/engine.py, graphindex, tests/parity.py. Not algorithm change (API).
- TK-318 L, dep 315; setops.py, memberset.py, pg roaring round trip needs PG leg.

## Appendix: triage notes, formal (verbatim)

# Triage formal rows (2026-12-06, read-only; provenance: first-hand READ unless noted)

## TK-54 Scratch4cii.lean (S-M, autonomous, Lean)
- Still live: formal/lean/ZanzibarProofs/GraphIndex/Scratch4cii.lean (960 lines, tracked), imported at formal/lean/ZanzibarProofs.lean:105.
- Not a pure delete: git grep shows Scratch4cii cited in Leaf.lean (5), LeafRules.lean (4), CascadeStable.lean (1); session-log says 4 of its declarations are CORRESPONDENCE-anchored (UNVERIFIED which). Delete needs those refs retargeted/removed; rename needs the same plus audited_theorems.txt check (no direct hit there).
- MIN_SCANNED_LEAN_FILES=64 at formal/verify.sh:814 (move on delete; re-measure). Job count also moves. Needs verify.sh lean (gate lock held elsewhere now).
## TK-103 audited names vs headline closure (M, autonomous, Lean probe + pin)
- Not done: formal/probes/p14_collapse_closure_2026-09-23.lean (87 lines) only does collapse family; no tracked file states the split. formal/audited_theorems.txt = 761 lines.
- Work: extend probe to union closure of 8 headlines, intersect with audited names, controls both ways, write report doc (and optionally a pin). Probe lives outside lake package: no gate change unless pinned. Run needs built oleans (lake env lean).
## TK-288 fifth/fourth zcli mode (S, autonomous, Lean+py test)
- Row premise stale (row's own log says so): Cli.lean emits admission object incl noLeafSubjects (Cli.lean ~354 "admission"; test_conformance_fragment.py::test_lean_admission_verdict_matches_the_prediction, GA_FIELDS includes noLeafSubjects line 356).
- Residual: formal/conformance/test_leaf_namespace_correspondence.py docstring (l.23-36) still says three modes/hand mirror. Work: diff Python mirror (_not_leaf_name/_ttu_targets) vs Lean's noLeafSubjects verdict over its corpus, or re-point; fix docstring wording. Likely NO Lean change. Needs lake build zcli present (not rebuilt unless Cli.lean edited). Traps: do not call machine-checked until diff exists; sabotage it.
## TK-306 CORRESPONDENCE §7 ttuStarFree limit (S, autonomous, docs only)
- Not done as a declared standing limit: formal/CORRESPONDENCE.md line 1223 says "separate, still-owed step", also 406, 1538-1545, 1635. Add one §7 entry (7.1/7.3 region) stating the limit: W4Fragment.ttuStarFree un-widened; Python serves star-tupleset TTU shape unproven (also ASK-2 UnprovenExtensionWarning covers star tuplesets). Then verify.sh lean (anchors; any file::symbol cited must exist). Editing *.md stales lean verdict. Shares CORRESPONDENCE.md with TK-54 maybe.
## TK-313 warn out-of-fragment (S-M, autonomous; Python)
- Not done: src/zanzibar/schema/reports.py::w4_fragment_report exists (l.136, in_fragment property l.61); only compiler.py::_warn_unproven_extensions (l.205, called from derive_schema_info l.152) warns. Construction paths: derive_schema_info is called at compiler.py:817 and setengine/engine.py:704; also graph-index/Store paths (UNVERIFIED, trace).
- Cost: reports.py imports parser+boolean; compiler must import reports (check cycle). Warning needs the AST and store half (empty store => schema half only).
- Trap CONFIRMED: pytest.ini filterwarnings only ignores messages prefixed "UNPROVEN"; a new warning would flood hundreds of fixtures unless it reuses that prefix or gets a new ignore line (ignore line is a pytest.ini edit). Strict mode needs an opt-in knob (env/arg) design: autonomous.
- Not an algorithm change; no PG leg. Files disjoint from TK-312 ideally but compiler.py is shared with TK-312/TK-323?

## Appendix: triage notes, misc (verbatim)

# Triage misc (read-only, 2026-12-06)
TK-228: LATER; SetEngine.lookup still per-candidate check (engine.py). Not done. Size L (first step S: measure redundancy vs brute force TK-34). Algorithm change (set engine lookup memo; Lean sec7 entry). Autonomous yes. Files: setengine/engine.py, CORRESPONDENCE.md sec7, benchmarks.
TK-302: docs/stories has only index.md; charter/criteria exist. Needs owner words -> needs-owner.
TK-305: all 5 sub-items still present (wildcard.py:869 comment, engine.py result_keys docstring, schema_io ensure_schema, expand o_type msg). Size S-M. Autonomous yes. Wildcard.py pin must be moved.
TK-307: SEMANTICS.md:377 and ARCHITECTURE.md:277 stale cites still present (0 src hits); docs/README.md sec2 'Not yet adjudicated' still present line 102. Size M. Autonomous yes (adjudication is doc policy; delegated).
TK-321: no test for sample-stores exists; survey doc exists; clone gone from scratch; LICENSE UNVERIFIED. Size M-L. Autonomous yes (fetch clone needs network; vendoring depends on license -> fallback hand transcribe). Parser condition message already partly says; needs 'why/instead' text (parser.py::_reject_conditional_restriction + oracle twin).
