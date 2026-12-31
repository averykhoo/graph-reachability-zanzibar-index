# R6 triple plan: TK-233 + TK-234 + TK-238 (I10 scoping, per-source BFS, gated outbox emission), 2026-12-22

FROZEN 2026-12-31 (session 2026-12-26a): below, the doc as it stood

**Corrections, 2026-12-23 (TK-339, which built step 2, T3 and step 4; PROBED unless marked). They win over the body.**
- §3.3's rule is WRONG after a savepoint rollback. "Recorded as inserted and exists now" fails a healthy commit when a
  pair was deleted and re-inserted in the savepoint, and "recorded as deleted and absent now" when it was inserted and
  deleted. Built instead: a NET rule, was the row present at the FIRST recorded event against present now
  (`invariants.py::ParanoiaGuard.touched`). It also runs under `verify_all`, where §3.3 said to skip it.
- §3.2 "emptied only by a ROOT commit" is WRONG for `touched`: kept past a root rollback, it failed every later commit
  once another session had committed the same flip and pruned. It is emptied when the root transaction ends, however it
  ends; `verify_all` is still emptied only by a root commit.
- §3.2 `note_bulk_write` was not needed: a `do_orm_execute` listener sees `bulk_build`'s Core insert, so the
  content-pinned `bulk_build` body is untouched and nothing is owed to the `lean` pins.
- §3.2 "every closure row as the worklist" finds ghosts, not MISSING rows. The worklist also takes (a, c) for each
  direct edge a -> b and closure row b -> c.
- T3 "I2 fires first at commit" holds only for its real-cycle half; the no-cycle half reaches the delta verifier.
- Still open: a closure row the writer FORGETS, with no claim and no flush of its own, commits unchecked (§3.4 item 2
  narrows this). And a `residue` guard raised to full after `rebuild_index` refuses every commit, because `wm` does not
  advance at `residue`; it was so before TK-339 (`invariants.py::ParanoiaGuard.after_commit`).

**ACTIVE-PLAN, opened 2026-12-22 (session 2026-12-22a), for `TK-233`, `TK-234`, `TK-238` (old ids `R6-7`, `R6-8`, `R6-16`). The body is provenance, not a living status.**
Live state is the three task rows (`context-engine task show TK-238`). Corrections append **dated at the top**,
never edited into the body. Freeze when all three rows close. Owner word: `DEC-41` ("Promote the three"), for gate
and test iteration speed; the primary goal stays that the graph index and the set engine answer identically.

Author: planner agent (claude-opus-5-6). Nothing is built. Labels: **READ** = read first-hand 2026-12-22 on `ab3fea9`
(plus uncommitted edits by others to `formal/verify.sh` and `formal/conformance/doc_counts.py`); **PROBED** = run
first-hand 2026-12-22 (small scripts, no pytest, no benchmark; literal output in §8); **REASONED** = inference;
**UNVERIFIED** = not checked. Any line number is dated 2026-12-22.

## 0. The design in short

1. **238.** `ReachabilityIndex` gets a constructor flag `emit_deltas: bool = True`. Only
   `store/schema_io.py::open_graph_index` turns it off, when the compiled schema has no derived relation. A
   `DeltaProcessor` with plans refuses to be built over an index that does not emit. `bulk_build` follows the same rule.
2. **The checker's worklist stops depending on emission.** At the full tier `ParanoiaGuard` records every `Edge` row
   the session inserts or deletes, from the `after_flush` hook it already has. It verifies those pairs AND the outbox
   claims. With emission off, the first source alone still names every flip.
3. **A new completeness clause.** On a schema with derived relations, a recorded flip with no outbox row fails the
   commit. That guards 238's worst failure: a boolean store that silently stopped emitting, so revocations do not cascade.
4. **234.** One BFS per distinct source, collecting NEIGHBOURS. The whole reachable set of that source is then
   compared with its closure rows, which is stricter than today at almost no extra cost.
5. **233.** I10 reads rows above the guard's floor. The floor starts at 0, so each guard still reads the existing
   outbox once. Direct callers keep the whole scan.
6. **Lean: do not change the model.** Log a `CORRESPONDENCE.md` §7.1 gap, backed by two small additive theorems that
   already type-check in a probe (§5).

## 1. What the plan found that the rows do not say

1. **PROBED: today's verifier is vacuous with emission off.** A ghost closure row (no direct path) fails the commit
   when its outbox row exists, and COMMITS when `_flush_outbox` is stubbed out. The rows' central danger is real.
2. **PROBED: the pin that claims to cover the wiring does not.**
   `tests/test_outbox.py::test_paranoia_runs_delta_verifier_per_commit` plants a row without endpoint names, so I10
   (`missing denormalized endpoints`) raises before the delta verifier runs, and the test has no `match=`. Removing the
   verifier call from `ParanoiaGuard.before_commit` would leave it green (REASONED). With endpoints filled in, the
   failure is the intended `delta-scoped: ...`. Fix this pin FIRST (step 1).
3. **READ: neither existing verifier pin covers the `(s, s)` trap.** `test_delta_verifier_catches_seeded_closure_bug`
   and `::test_delta_verifier_catches_false_removal_claim` use distinct endpoints, so both stay green under the
   seen-set mutant. The TK-234 row's advice to sabotage against those two is not enough.
4. **READ: a published user page breaks.** `userdocs/how-to/prune-outbox.md` runs a PURE-UNION schema and prints 5, 4
   and 1 outbox rows; `tests/test_userdocs_examples.py` executes it. After 238 it would print 0.
5. **READ: the 20.7% headline is mostly 238's, not 233's.** The profile's `paranoia` target runs `gdrive`, which has no
   derived relation. With emission off its outbox is empty and I10 costs nothing there. 233 then pays only on BOOLEAN
   schemas, which nobody has profiled.
6. **REASONED: only 238 and the new worklist are truly inseparable.** 233 and 234 are each sound with emission
   unchanged. We still take all three in one session as the rows require, as separate commits, so any one can be reverted.
7. **READ: the flush hook would not see a bulk build.** `bulk_build` writes `Edge` through Core `insert`, which fires
   no ORM flush record. The guard needs an explicit "verify everything" signal there (§3.2).

## 2. Census: who writes and who reads the outbox

### 2.1 Emit sites (READ)

| site | note |
|---|---|
| `graphindex/core.py::ReachabilityIndex._add_db_edges_unsafe` | 3 `_emit` calls |
| `core.py::ReachabilityIndex._add_indirect_edges_batch_unsafe` | 3 `_emit` calls |
| `core.py::ReachabilityIndex._flush_outbox` | the one INSERT; sole caller `::_add_direct_edge_unsafe` |
| `graphindex/bulk_build.py::bulk_build` Phase W (3) | Core INSERT, one `ADDED` row per closure pair; bypasses `_emit` |

`bulk_backfill.py` has no emit site of its own. Bridges, middles and processor writes all go through `core.py`.

### 2.2 Consumers, and what happens when an untainted store has no rows

| consumer | effect |
|---|---|
| `processor.py::DeltaProcessor._run_cascade` | Never built by `Store`, `build_index` or `advance_index` without plans. On a BOOLEAN store, missing rows would mean stale derived state: the fail-open. Guarded in §3.1 and §3.3 |
| `invariants.py::verify_outbox_deltas` via `ParanoiaGuard.before_commit` | **Goes vacuous** (PROBED). Fixed in §3.2 |
| `invariants.py::_check_outbox_sanity` | Vacuous but harmless: no stream, nothing to be malformed |
| `ParanoiaGuard.wm` | Stays constant; correct |
| `store/apply.py::advance_index` | Reads the watermark only when `proc` is set; no change. Sync and async (`catch_up`) share this step |
| `store/build.py::build_index`, `::rebuild_index` | Never read rows. Old rows are left alone, as today |
| `outbox.py::prune_outbox` | Returns 0 or prunes leftovers; keeps the head row. Contract unchanged |
| `outbox.py::drain_deltas` | No caller in `src/`; tests and outside users only. See Open calls |
| `graphindex/cascade_mark.py` | Never reads the outbox (its docstring says so) |
| HA replicas, PostgreSQL | `TupleSource.catch_up_evaluator` tails `TupleLog`, not the outbox. `tests/test_postgres_ha.py` does not read it |
| Conformance | `formal/conformance/backends.py` reads the watermark only to pass to a cascade; the extractor leaves the outbox out by design |
| `benchmarks/profile_r6_write.py`, `fanout_cost_bench.py` | Report row counts. Their "1.00 row per edge" becomes 0 for gated stores |

### 2.3 Tests that read rows

- Bare `ReachabilityIndex`, so unaffected by the default: `test_outbox.py`, `test_outbox_retention.py`,
  `test_graphindex.py`, `test_reg17_closure_fanout_cap.py`, `test_tk111_path_count_bound.py` (READ: constructors).
- Boolean schema, so unaffected: `test_tk79_outbox_replica.py`, `test_tk121_stall_recovery.py` (the rebuild test),
  `test_tk123_pypi_page.py` (its schema has `banned`), `test_boolean_compile.py`, `test_invariants_derived.py`.
- `test_bulk_build.py::_outbox_proj` compares incremental with bulk on every corpus. It stays green only if BOTH paths
  are gated alike; on pure corpora it then compares empty with empty, so step 5 adds an explicit count assertion.
- `test_i14_crossing_middles.py` counts rows inside a reconcile: UNVERIFIED that every schema it uses is boolean. Run it.
- `userdocs/how-to/prune-outbox.md`: breaks (§1.4).

### 2.4 Existing stores, mixed versions, direct use

- **Existing pure-union store:** old rows stay and nothing reads them; one `prune_outbox` call removes all but the
  head. No migration. The stored schema is write-once, so such a store can never become boolean later.
- **Rolling deploy (PostgreSQL):** an old process still emits on the shared store, a new one does not. Harmless with no
  consumer. A new process at the full tier still checks the old one's rows as claims.
- **`ReachabilityIndex` used directly, no schema:** emits, as today.
- **`WildcardIndex` + `DeltaProcessor` by hand** (`userdocs/how-to/backends-direct.md`): the index keeps the default.

## 3. The design

### 3.1 The gate (238)

- **Condition:** `SchemaInfo.needs_delta_stream`, a new read-only property = `bool(self.derived_families)`.
  `schema/boolean.py` fills `derived_families` from the same namespace the plans come from (READ). A test pins the
  equality with `bool(compiled.plans)`; the constructor refusal below makes any mismatch loud.
- **How it reaches `core.py`:** `ReachabilityIndex(session, store_id, *, max_closure_fanout=None, emit_deltas=True)`,
  stored privately and exposed as a read-only property. `open_graph_index` passes
  `emit_deltas=ruleset.schema_info.needs_delta_stream`. `Store`, `build_index` and `rebuild_index` all open through it.
- **Default: emit.** An unknown schema, a hand-built `SchemaInfo` or a bare index behaves as today.
- **Where it acts:** the first line of `_emit`. The buffer stays empty, `_flush_outbox` returns early, and the node
  lookups for the denormalised names are skipped too. `node_map` is still needed by the write tail: do not remove it.
- **Refusal:** `DeltaProcessor.__init__` raises `ValueError` when `compiled.plans` is non-empty and the index does not
  emit. The text says why (it would never see a change) and the fix (`emit_deltas=True`).
- **Do NOT gate on the paranoia level.** It is per session, can be raised in place, and is invisible to other
  processes. It would also make the tests exercise a different write path from production.
- **`bulk_build`** skips Phase W (3) when `not schema_info.needs_delta_stream`.
- **Test helper:** `tests/wildcard_helpers.py::make_wildcard_index(..., emit_deltas=None)`, where `None` means
  `schema_info.needs_delta_stream`, so the matrix, `ParityEngine` and conformance run what ships.
- **Auto-prune is DROPPED.** The audit suggested an opt-in auto-prune for boolean stores. `decision-log.md` lists it as
  deferred, the safe cursor is the minimum over all consumers (the guard's included), and it buys the gate nothing.

### 3.2 How the checker still sees every flip on an ungated schema

`ParanoiaGuard.note_flush` (already on `after_flush`) gains a first step at the full tier and above: for this store,
add `(subject_id, object_id)` of each `Edge` in `sess.new` or `sess.deleted` to `self.touched`.

- **PROBED:** over three adds and one remove on a pure-union schema, the recorded flips equal the outbox rows as a
  multiset (10 = 10).
- **Why flush and not a second list filled by `_emit`:** a flush record is the row actually written. It does not trust
  the code under test to report itself, so it also catches a write that forgot to emit.
- **Pairs only, no claimed action.** The check is "BFS agrees with the closure row". A store with no stream has no claim
  to compare.
- **Rollback safety.** PROBED: a savepoint rollback leaves its pairs in the set. That is harmless, because a stale pair
  is checked against current rows. The set is emptied only by a ROOT commit, beside `i14_entities`, for the same reason.
- **Bulk writes.** A `verify_all` flag on the guard makes the next check use every closure row as the worklist.
  `bulk_build` sets it through a new `invariants.py::note_bulk_write(session, store_id)`, a no-op without a guard.
  `raise_to` sets it too when it crosses into the full tier, because earlier flushes went unrecorded.
- **`before_commit`** passes `touched` / `verify_all` with `self.wm`. The verifier must return early only when BOTH
  sources are empty; today's `if not rows: return` is exactly the line that would make it vacuous.

### 3.3 The completeness clause

When `schema_info.needs_delta_stream`, for each touched pair with no outbox row above `wm`:

- recorded as inserted, and the closure row exists now: fail;
- recorded as deleted, and the closure row is absent now: fail.

So `touched` keeps which kinds it saw per pair. Testing against current rows is what makes rolled-back entries safe:
a rolled-back insert has no row, a rolled-back delete still has one. Skip the clause under `verify_all` (Core inserts).
Message prefix: `delta-scoped: closure flip not in the outbox`.

This reads the durable schema fact, not the index flag, so a wrong flag cannot also silence its own check.
UNVERIFIED: whether an existing test writes `Edge` rows by hand on a boolean schema and commits at the full tier. The
census in §2.3 found hand-planted edges in `test_parity_engine.py`, `test_outbox.py`, `test_cascade_quiesce_gc.py` and
`test_tk118_residue_i14.py`; run them at step 4.

### 3.4 One BFS per source (234)

For each distinct source `s`: walk direct edges and collect every NEIGHBOUR reached into `reach`. Track visited nodes
separately. Never seed `reach` with `s`. Then:

1. for each worklist pair of `s`: today's comparisons, with today's messages;
2. `reach` must equal the set of objects with a positive closure row from `s`. This is new: it catches a missing row
   that nothing claimed, **but only for a source already in the worklist**. A forgotten row from an ANCESTOR of the
   written edge, with no other flip from that ancestor, stays invisible, as today.

Load edges as a four-column select, not entities. Hold one source's set at a time.

**The `(s, s)` trap.** Today `bfs_reaches(s, s)` is true only through a real cycle. If `reach` contains `s` by
construction, a corrupt `(s, s)` closure row with an `ADDED` claim reads as consistent and passes. With comparison 2
the same mistake fails every healthy commit, so it becomes loud; the permanent pin (T3) still covers comparison 1 alone.

### 3.5 I10 scoping (233)

- `_check_outbox_sanity(session, store_id, after_id=0)` and
  `check_invariants(..., *, outbox_after_id: int = 0)`; five-column select.
- The guard passes `self.i10_floor`: 0 at install, set to `self.wm` in `after_commit` where `wm` is set. Both the
  pre-commit and post-commit passes use it.
- **Direct callers that must keep the whole scan** (they do, by default): `wildcard_helpers.assert_wildcard_invariants`
  (matrix and property tests), `test_bulk_build.py`, `test_invariants_derived.py`, `test_parity_engine.py`,
  `test_residue_ref_index.py`, `test_reg_tk80_*`, `test_zt_p5_readjudication.py`, `test_wildcard_remove_node.py`,
  `test_i14_crossing_middles.py`. `GraphBackend.post_op` calls the helper after every op, so **the matrix keeps paying
  the whole scan** and gains less than the profile suggests (READ).
- **What is lost:** re-detection of a row that was valid when committed and was edited in place afterwards. No code
  path updates outbox rows (READ: one INSERT each in `core.py` and `bulk_build.py`, one DELETE in `prune_outbox`). Rows
  that predate the guard are still read once, because the floor starts at 0.

## 4. Waves, ownership, steps

One implementing agent, one session, sequential commits: the steps share `invariants.py`. A second agent verifies.
**Not ours:** `formal/verify.sh`, `conftest.py`, tests about pytest configuration, `formal/conformance/doc_counts.py`.

| wave | files |
|---|---|
| W0 measure | `benchmarks/profile_r6_write.py` |
| W1 checker | `src/zanzibar/graphindex/invariants.py`, `tests/test_outbox.py`, new `tests/test_r6_triple_checker.py` |
| W2 gate | `graphindex/core.py`, `processor.py`, `bulk_build.py`, `schema/rules.py`, `store/schema_io.py`, `tests/wildcard_helpers.py`, `tests/test_bulk_build.py`, new `tests/test_tk238_emission_gate.py` |
| W3 Lean and docs | `formal/lean/ZanzibarProofs/GraphIndex/Cascade.lean`, `Audit.lean`, `formal/audited_theorems.txt`, `formal/CORRESPONDENCE.md`, user and architecture docs, `CHANGELOG.md` |

1. **W0.** Add a boolean arm to the `paranoia` target (demorgans, a cascade before each commit). Run §6 and record the
   numbers at the top of this doc. Apply the drop rules BEFORE writing code.
2. **W1, first commit.** Repair `test_paranoia_runs_delta_verifier_per_commit`: fill the endpoints, add
   `match='delta-scoped'`. Sabotage S1.
3. **W1, 234.** §3.4 with tests T2-T4.
4. **W1, worklist.** §3.2 and §3.3 with T5-T9, while emission is still always on. Every existing test must stay green:
   this is the control showing the new worklist agrees with the old one.
5. **W1, 233.** §3.5 with T10-T11.
6. **W2.** §3.1 with T12-T17. The gate goes in only after step 4 is committed and sabotaged. Never the reverse.
7. **W3.** §5 and the documents below.
8. Re-measure, record before and after, run the gate and the fuzz sweep, verifier agent, close the rows.

Documents to change in W3: `userdocs/how-to/prune-outbox.md` (use a schema with `but not`, re-derive the printed
counts), `userdocs/explanation/limits.md`, `userdocs/explanation/boolean-operators.md`, `userdocs/reference/tables.md`,
`userdocs/reference/api/graphindex.md` (new argument), `CHANGELOG.md` § Unreleased (Changed), `README.md` (the deltas
row), `docs/architecture/graph-index.md`, `docs/architecture/verification.md`, `docs/spec-deviations.md` (boolean spec
§4 says every emission point inserts a row), `docs/perf-next-round.md`, and the docstrings of `DeltaOutbox`,
`check_invariants`, `install_paranoia` and the `invariants.py` module (its `O(pairs x edges)` line).

## 4.1 Tests to add

| id | test | asserts |
|---|---|---|
| T1 | repaired `test_paranoia_runs_delta_verifier_per_commit` | the commit fails with `delta-scoped` |
| T2 | `test_verifier_walks_once_per_source` | adjacency walks = distinct sources, not pairs, on a 4 x 4 hub |
| T3 | `test_self_pair_is_reachable_only_through_a_cycle` | planted `(s, s)` row plus `ADDED` claim, no cycle: fails. Real cycle: `(s, s)` counts as reachable. Calls the verifier directly, since I2 fires first at commit |
| T4 | `test_missing_row_from_a_touched_source_is_caught_without_a_claim` | with `g1 -> doc` present, write the row `alice -> g1` but forget `alice -> doc`, and claim only the first: fails. (Forgetting an ancestor's row instead would not be caught, §3.4) |
| T5 | `test_ungated_schema_flips_are_still_verified` | emission OFF, ghost closure row, commit: `delta-scoped`. **The permanent anti-vacuity test** |
| T6 | `test_ungated_schema_removed_row_is_verified` | emission OFF, a still-supported closure row deleted, commit: `delta-scoped` |
| T7 | `test_worklist_equals_outbox_when_emitting` | touched pairs = outbox pairs over a mixed add / remove / node-removal walk, and the count is above 0 |
| T8 | `test_rolled_back_flips_do_not_fail_the_next_commit` | savepoint and root rollback, on pure and boolean schemas |
| T9 | `test_boolean_flip_without_a_row_is_refused` | boolean schema, `_flush_outbox` stubbed: `not in the outbox` |
| T10 | `test_guard_i10_sees_rows_above_the_floor` | malformed row in this transaction: `I10`, on the SECOND guarded commit |
| T11 | `test_first_guarded_commit_reads_the_old_outbox` and `test_direct_check_reads_the_whole_outbox` | old malformed row caught once by a new guard, and always by a direct call |
| T12 | `test_needs_delta_stream_matches_plans` | equality over every fixture schema, with both values present |
| T13 | `test_store_on_pure_union_writes_no_outbox_rows` | 0 rows and more than 0 edges; the boolean twin has more than 0 rows |
| T14 | `test_bare_index_still_emits` | the default |
| T15 | `test_processor_refuses_a_silent_index` | `ValueError` naming `emit_deltas` |
| T16 | `test_bulk_and_incremental_gate_alike` | per corpus: rows above 0 exactly when the schema is boolean |
| T17 | `test_bulk_build_under_a_full_guard_is_verified` | pure schema, corrupt one bulk row, commit: `delta-scoped` |
| T18 | `test_existing_outbox_on_a_pure_store_is_left_alone` | reopen a store holding old rows: write, prune and check all work |

## 4.2 Sabotage: weakening, then expected red

Follow `docs/sabotage-procedure.md`; record the literal output in the test docstring and the commit message.

| id | weakening | expected red |
|---|---|---|
| S1 | delete the `verify_outbox_deltas` call in `before_commit` | T1. Run it against the OLD pin too: expected GREEN, which proves §1.2 |
| S2 | seed `reach` with the source, comparison 2 removed | T3. Control: both older pins stay GREEN |
| S3 | seed `reach` with the source, comparison 2 present | any healthy full-tier commit |
| S4 | drop comparison 2 | T4 only |
| S5 | restore `if not rows: return` ahead of the touched pairs | T5, T6 |
| S6 | record only `sess.new` | T6, T7 |
| S7 | empty `touched` on a savepoint release instead of the root commit | T8 variant: outer write, savepoint release, then corruption must still fail |
| S8 | the completeness clause reads the index flag instead of the schema | T9 with an index built `emit_deltas=False` |
| S9 | I10 floor off by one flush: use the current watermark, not the committed one | T10 |
| S10 | floor starts at `wm` | T11 first half |
| S11 | gate inverted; and separately, gate always off | T13; and T9, T13, T15 plus the matrix boolean stores |
| S12 | `bulk_build` ungated; and separately, `note_bulk_write` removed | T16; T17 |

Instrument control: under S5 also assert that the test's store has more than 0 closure edges and 0 outbox rows.

## 5. Lean: the hypothesis, and the recommendation

**The census hypothesis is half right.** With emission gated on "no derived key", the logged and unlogged writes do
become equal on such schemas; that holds by definition of the gate. **But nothing collapses.**

- READ: `Cascade.lean::writeLoggedRules_evalEq` already gives equality on everything a read consults, for EVERY schema.
  The two differ only in the outbox, which the gate would remove for untainted schemas alone.
- READ: every chain and headline theorem (`ReachedByW3d`, `ReachedByW3d2`, `FullScope.lean`) quantifies over a general
  `S`. The tainted branch still needs both definitions and every lemma about them. No branch is retired; one is added.
- READ: `CascadeStable.lean::writeLoggedRules_edge_delta` (audited: `formal/audited_theorems.txt`) says each new edge
  has an outbox row. Under a gate that is FALSE on untainted schemas, so its statement would need a new hypothesis, as
  would its retraction dual. The consumers I read (`::writeLeg_reach_stable`, `::removeLeg_reach_stable`) do carry
  `isDerived S (dt, R) = true`, so the repair is possible.

| option | cost |
|---|---|
| **A. Logged gap plus two additive theorems (RECOMMENDED)** | About 25 lines, proofs already checked. A §7.1 entry, the audit and content pins. Hours, mostly the `lean` phase |
| B. Gate the model | `writeLoggedRules` and `removeLoggedRules` change; both are in `headline_definitions.txt` and `correspondence_anchor_pin.txt`. A case split at each of the ~14 sites that unfold them, one audited statement weakened, and `cascadeKeys` consumers re-checked. REASONED: 1-3 sessions. No theorem about answers gets stronger |

**Recommend A.** The model then emits MORE than the code, on schemas where nothing can read the extra rows. The added
theorems say exactly that, so the gap is proved harmless, not merely asserted:

- `cascadeKeys_nil_of_noDerived`: if no key of `S` is derived, `cascadeKeys S σ = []` for every state. No row, emitted
  or not, schedules any work.
- `writeLoggedRules_evalEq` (exists): the read-visible state is the same with and without the rows.

**PROBED:** `cascadeKeys_nil_of_noDerived` and a gated write's `EvalEq` with today's model compile (`lake env lean`,
rc=0; axioms `propext`, `Classical.choice`, `Quot.sound`). The source is in §8, ready to paste.

**Content pins (READ).** `formal/correspondence_anchor_pin.txt` hashes Python bodies too: `_emit`,
`_check_outbox_sanity`, `check_invariants`, `bulk_build`, and the class shells of `ReachabilityIndex` and `DeltaOutbox`.
233 and 238 change several of these, so `verify.sh lean` step 4d2 goes red on purpose. Re-read the citing rows, write the
§7.1 entry, and only then run `python formal/conformance/claim_rot.py --generate`. This is owed under option A or B.

The §7.1 entry covers all three rows: (a) `_emit` is conditional and `writeLoggedRules` is not; (b)
`_check_outbox_sanity`, mapped to `State.lean::Quiescent`, is scoped by the guard and whole for direct callers; (c)
`bulk_build` follows the same gate. TK-234 owes nothing: neither symbol is anchored. Extend the §4 rows for `_emit` and
`DeltaOutbox` with a pointer.

## 6. Is it still worth it? Measure first

The profile is from 2026-08-17 and used 336 tuples on a pure-union schema. Run these alone on an idle machine, from the
repo root, with the env's python (`$PY`), before and after:

```bash
export PYTHONPATH="src;."    # Windows separator; use ":" on Linux
$PY -m benchmarks.profile_r6_write --target paranoia --scale 20 --commit-every 1      # same as 2026-08-17
$PY -m benchmarks.profile_r6_write --target graph-write --scale 150                   # same as 2026-08-17
# after step 1 adds the boolean arm:
$PY -m benchmarks.profile_r6_write --target paranoia-bool --bool-scale 20 --commit-every 1
# what decides it: share of REAL test time
$PY -m cProfile -o .scratch/r6-triple/suite.prof -m pytest \
  tests/test_matrix.py tests/test_hypothesis.py tests/test_wildcard_property.py -q -p no:cacheprovider --hypothesis-seed=7
$PY -c "import pstats; pstats.Stats('.scratch/r6-triple/suite.prof').sort_stats('cumtime').print_stats('invariants|_emit|_flush_outbox|bulk_build')"
```

The last run is long: run it in the background. Also take plain wall time of those three modules, twice, before and
after, with a fixed `--hypothesis-seed=7`.

| measured (share of the suite profile) | action |
|---|---|
| `_check_outbox_sanity` under 2% | drop 233's scoping, keep only the column select. No §7 note for it |
| `verify_outbox_deltas` under 2% | still do §3.4: the worklist needs that function rewritten anyway. Claim no speed win |
| `_emit` + `_flush_outbox` under 3% of the suite AND under 10% of `graph-write` | **drop 238, and with it §3.2, §3.3 and §5.** Land 233 and 234 alone, with a recorded decision to break the triple |
| all three together under 5% of the suite | stop; close the rows as measured and declined; the time is better spent on TK-331's tiers |
| new checker slower than the old by over 5% after step 4 | drop comparison 2 first, then the completeness clause's extra lookups |

REASONED expectation: 234 helps most tests a little; 233 helps long boolean walks; 238 helps `Store` users more than
the gate (half the rows written, and a table that no longer grows). Most test stores live for few commits, so the 14x
growth figure will not appear in the suite. **UNVERIFIED until measured; do not quote it.**

## 7. Obligations

- Fast check per commit: `test_outbox.py`, `test_outbox_retention.py`, `test_invariants_derived.py`,
  `test_invariants_docstring_matches_body.py`, `test_parity_engine.py`, `test_paranoia_wiring.py`, `test_matrix.py`,
  `test_bulk_build.py`, `test_i14_crossing_middles.py`, `test_tk79_outbox_replica.py`, `test_tk118_residue_i14.py`,
  `test_tk121_stall_recovery.py`, `test_tk163_post_commit_violation.py`, `test_tk170_savepoint_paranoia.py`,
  `test_userdocs_examples.py`, plus the new files.
- **Full gate before any push:** every `verify.sh` phase. 238 changes a modelled algorithm, so gate at once.
- **Fuzz sweep:** six seeds (`7 19 31 53 71 97`) by `--hypothesis-seed`, over the modules in
  `.github/workflows/fuzz.yml`, plus `HYPOTHESIS_PROFILE=deep` on one stateful `ParityEngine` node.
- **PostgreSQL leg** (`scripts/pg_local.sh start`, `ZANZIBAR_TEST_DSN`): owed. No locking changes, but the guard's
  watermark logic runs against other writers there.
- New tests move the live counts: regenerate the `FINAL_REVIEW.md` block. Raising floors belongs to whoever owns
  `verify.sh` at that time.
- No golden, oracle or snapshot edit is expected. If one goes red, stop: the change is wrong.

**Risks, largest first.** (1) A boolean store stops emitting and revocations go stale: §3.1 refusal, §3.3 clause, T9,
T15. (2) The checker goes quiet: T5-T7, S5, S6. (3) An outside reader of the outbox on a pure-union store loses its
stream: Open call 1. (4) Another checker rewrite bug that only shows on corrupt state: T3, S2.

## 8. Probe record (2026-12-22)

`.scratch/r6-triple/probe_flush.py`, rc=0, literal output:

```
plans False derived frozenset()
flush flips == outbox rows (multiset): True 10 10
savepoint rollback leaves flush entries: 1 outbox delta 0
pin as written : store='test' [pre-commit] I10: outbox row 11 missing denormalized endpoints
with endpoints : store='test' [pre-commit] delta-scoped: outbox claims ADDED for (4 -> 1) but BFS reachability is False
ghost row, emitting : store='test' [pre-commit] delta-scoped: closure row disagrees with direct-edge BFS for (3 -> 2): bfs=False row=True
ghost row, gated    : COMMITTED (vacuous)
```

The gated arm stubbed `ReachabilityIndex._flush_outbox`; the ghost was an ORM `Edge` with direct 0 and indirect 1.

Lean probe, `lake env lean GateProbe.lean`, rc=0 (a first run hit a 110 s limit while loading; the second finished):

```lean
theorem affectedKeys_nil_of_noDerived {S : Schema} {σ : GraphState} {d : Delta}
    (h : ∀ k, isDerived S k = false) : affectedKeys S σ d = [] := by
  unfold affectedKeys
  have h1 : publicOfLeaf S d.node.type d.node.pred = none := by
    unfold publicOfLeaf; rw [h]; simp
  rw [h1]
  simp only [ite_self, List.nil_append]
  rw [List.flatMap_eq_nil_iff]
  intro v _
  split
  · rfl
  · rw [List.filterMap_eq_nil_iff]
    intro k _
    simp [h k]

theorem cascadeKeys_nil_of_noDerived {S : Schema} (σ : GraphState)
    (h : ∀ k, isDerived S k = false) : cascadeKeys S σ = [] := by
  unfold cascadeKeys
  rw [List.flatMap_eq_nil_iff]
  intro d _
  exact affectedKeys_nil_of_noDerived h
```

The probe also proved `EvalEq (σ.writeLoggedRules S t) (σ.writeGated S t)`, where `writeGated` is `writeLoggedRules` if
some key is derived and `writeRulesRaw` otherwise; the proof is one use of `writeLoggedRules_evalEq`.

## Open calls

1. **Should a pure-union `Store` offer a way to keep the outbox stream?** The outbox table and `drain_deltas` are
   visible to users of 0.1.3, and someone may tail them on a pure-union store. I found no evidence of such a user.
   - (a) No option; say so in the CHANGELOG as a behaviour change. Cost: that user must build the index by hand with
     `emit_deltas=True`. **My lean**, because the decision log already defers exposing deltas to outside consumers.
   - (b) `Store(..., emit_deltas=None)`. Cost: a public argument, its docs, its entry in the argument census, and a
     setting that must match across every process that writes the store.
2. **Release timing.** 238 changes what a published table holds, while 233 and 234 are internal. Either ship 238 in the
   next minor version with the CHANGELOG note, or hold it back from a patch release. Cost of holding: the commits need
   separate branches. My lean: next minor, no split.
