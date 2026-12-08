# TK-312 plan: positive recursion through derived relations (SCC fixpoint cascade) (2026-12-08)

**Status: ACTIVE-PLAN** (docs/README.md §3), opened 2026-12-08 (session 2026-12-08b) for `TK-312`; freeze when TK-312 closes. Written by the planner agent (claude-sonnet-5-5); nothing in the repo was changed except this file. Corrections are appended dated at the top. Design authority: `DEC-25` (ACCEPTED, `docs/decisions/DEC-25-graph-index-positive-recursion-scc-fixpoint.md`) and `docs/atlassian-integration-plan-2026-12-03.md` §4; this doc turns them into a build order. Provenance labels: **READ** = read first-hand this session in the named `file::symbol`; **REASONED** = inference, not run; **UNVERIFIED** = not checked. Line numbers are dated 2026-12-08 and rot.

**Correction 2026-12-09 (fix round 6 review):** the section 7.1 text quoted below (around line 142) claims `W4Fragment.twoStrata` already excludes the shape. That claim is FALSE and was dropped from `formal/CORRESPONDENCE.md` 7.1; the true boundary is `computedOrDirect` / `directArmsBare`. Only the "Fix round 6" section at the bottom carries the corrected text.

## 0. What the plan found that the row and DEC-25 do not say

1. **READ: the read path recurses too, and would loop on a data cycle.** `src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval` (the TK144 reflexive userset read) evaluates the plan with a reflexive `_EvalContext`, whose `derived_check` re-enters `_check_derived` and so `_derived_read_eval` for the parent. With `page:a parent page:b`, `page:b parent page:a` and a USERSET subject that is a `RecursionError` (REASONED from the code path; step 3 proves it with a test before the guard). The same holds for `::_derived_reverse_candidates`, whose docstring says "strata bound the recursion" (the comment becomes false). Both need an in-progress guard (section 3.5). The row names neither.
2. **READ: `rounds = len(strata)` cannot just be raised.** `processor.py::DeltaProcessor._run_cascade` is a global wave: every round maps ALL new outbox rows to keys and reconciles them in stratum order. In a recursive SCC a transient over-grant (computed from a stale lower stratum) is self-supporting through the cycle and survives the later retraction. So the SCC must not be reconciled until everything below it has drained (section 3.2). "Loop more rounds" is unsound on revokes, not only slow.
3. **READ: `audit_fixpoint` and `_check_cascade_fixpoint` cannot see the bug this feature exists to prevent.** A self-supporting cycle ("a views because b views because a") IS a reconcile-fixpoint (reconcile of each key returns False), so I9 passes on a state that is not the least fixpoint. The audit for an SCC must compare against a from-scratch solve (section 3.6).
4. **READ: `build_index(bulk=True)` is the DEFAULT constructor**, and `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill.run` mirrors exactly one reconcile per key per stratum with no fixpoint. On a recursive schema it would produce a wrong store silently. Needs a decision (section 3.7, Open calls).
5. **READ: `tests/test_blind_audit_regressions.py::_CYCLIC_SET_SCHEMA` depends on the graph REFUSING the schema** (its `x2` line; the comment above says that while the graph can compile the schema, the set engine refuses the group-membership cycle the memo repro needs). After TK-312 `x2` compiles, so that repro needs a different graph-refused feature (a decision-15 scope refusal). Two tests (`test_setengine_memo_not_poisoned_by_revisit_guard`, `test_parity_engine_constructible_on_cyclic_boolean_schema`) go red for a reason unrelated to the feature.
6. **READ: `tests/genswarm.py`'s rejection witness `'cyclic-derived-dependency'` is `a: ([user] but not blk) or a from parent`.** That is positive recursion, exactly what TK-312 lifts. The witness (and its twin entry in `tests/test_tk116_oracle_only_setengine.py`) must go, and `tests/test_generator_coverage.py::test_every_rejection_witness_family_is_actually_exercised_by_the_enumerator` will call a stale family stale.
7. **READ: an emptied registry is a skip.** `tests/test_schema.py::test_graph_refused_fga_files_are_boolean_and_refused` is `parametrize(sorted(GRAPH_REFUSED))`; an empty parametrize list is `1 skipped` and the gate takes zero skips. Deleting the only registry entry requires deleting or reshaping that test in the same step.

## 1. File::symbol map (READ; line numbers 2026-12-08)

| area | symbol | role / change |
|---|---|---|
| compile | `src/zanzibar/schema/boolean.py::_stratify` (:701) | Kahn to Tarjan SCC over the condensation; the final `raise` is the refusal |
| compile | `::_cycle_members` (:757) | already a Tarjan walk over a stuck subgraph; reuse the SCC walk, do not duplicate |
| compile | `::_plan_deps_and_fanout` (:654) | builds `Plan.deps` WITHOUT polarity; needs a negative-edge set |
| compile | `::Plan` (:262), `::CompiledBooleans` (:279), `::DependentEdge` (:251) | new fields (3.1) |
| compile | `::compile_boolean_schema` (~:832) | the single `_stratify(plans)` call site |
| parse | `src/zanzibar/schema/parser.py::_validate_stratified_negation` (:767) | first line of defence; its polarity rule ("anywhere inside the subtract, at any depth") is the spec for `neg_deps` |
| errors | `src/zanzibar/schema/errors.py::CyclicDerivedDependency` (:357) | survives as the class; message reworded |
| processor | `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` (:1504) | outer park/solve loop (3.2) |
| processor | `::_map_deltas_to_keys` (:1308), `::_fan_out` (:1424) | `_fan_out` is the same-SCC dependents enumerator (3.3); mapping unchanged |
| processor | `::_reconcile` (:872), `::_reconcile_subject`, `::_write_derived` (:624), `::_store_residue` (:1244), `::_gc_subject_node` (:1015), `::_gc_public_node` (:1210) | unchanged; `_clear_derived_key` mirrors `_reconcile` steps (3)-(5) |
| processor | `::backfill` (:1714), `::audit_fixpoint` (:1735), `::_live_keys_of` (:1676) | SCC-aware (3.6) |
| processor | `::_check_cascade_fixpoint` (:1634), `::_tier_schedule` | unchanged; docstring says it is blind to a non-least fixpoint |
| processor | module docstring ("Evaluation context: no recursion anywhere ...") | reword |
| read path | `src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval` (:1143), `::_derived_reverse_candidates` (:1430), `::_self_reverse_derived` (:1463) | in-progress guards (3.5) |
| bulk | `src/zanzibar/graphindex/bulk_backfill.py::_BulkBackfill.run` (:765), `src/zanzibar/store/build.py::_materialise` (:290), `src/zanzibar/graphindex/bulk_build.py` (:251, the `_BulkBackfill(...)` call) | fallback (3.7) |
| set side | `src/zanzibar/setengine/engine.py` (:733, `except (UnsupportedByGraphIndex, CyclicDerivedDependency)`) | unchanged; still right for hand-built ASTs |
| test infra | `tests/parity.py` (:175), `tests/genswarm.py` (:1085), `tests/test_hypothesis.py` (:899, :1581, :2563) | the `except CyclicDerivedDependency` arms stay (a refusal is still possible); the recorded-scope allowlist loses `'cycle'` |
| oracle | `tests/oracle.py::Oracle.check` (lowlink memo guard) | the referee; no change (REASONED from plan §2, not re-read here) |

## 2. The semantics being pinned

READ (the verify doc, `docs/atlassian-integration-verify-2026-12-03.md` Part 2, RAN there): the set engines and the oracle agree on all eight recursive-`and` cases, including cyclic parents (least fixpoint: nobody, no hang) and the cyclic-with-entry case (alice True on both pages). That table is the target the graph must reproduce; each row becomes a graph-backed test.

REASONED: least fixpoint, positive only. Inside an SCC every edge is positive; every edge from outside (lower strata, untainted relations, stored tuples) is fixed while the SCC is solved. Per-subject truth is then monotone in sibling-SCC truth, so iterating from the empty state converges to the least fixpoint. UNVERIFIED sub-claim: the RESIDUE representation (`stars`, `neg`, `upos`) is not itself monotone (a sibling's `neg` shrinks as truth grows), only the truth it encodes is. The plan relies on truth monotonicity; I9 plus oracle parity are what check it, and a star-bearing recursive schema is part of step 5's generator on purpose.

## 3. The design

### 3.1 Compile (`boolean.py`)

- `_plan_deps_and_fanout` returns `deps` as today plus `neg_deps: frozenset[key]`: a dep is negative iff the reference sits anywhere under a `PExclusion.subtract` (mirror `parser.py::_validate_stratified_negation`: any depth, no parity). New `Plan.neg_deps` (default `frozenset()`).
- `_stratify(plans)` returns strata and SCCs. Tarjan over `plan.deps` restricted to `plans`. Condensation order is the strata order: all members of an SCC share ONE stratum number (`Plan.stratum`); acyclic singletons get exactly today's numbers, so `compiled.strata` is byte-identical for every in-fragment schema (the `len(compiled.strata)` pins in `formal/conformance/test_conformance_nary_strata.py` do not move). `compiled.strata` keeps its shape (`list[list[key]]`); an SCC's members appear together in one stratum list.
- New `CompiledBooleans.sccs: tuple[tuple[key, ...], ...]` (recursive SCCs only: size >= 2 or a self-dependency), each sorted; new `Plan.scc: int | None` (index into `sccs`; None when non-recursive). Neither enters the compiled-RuleSet snapshot (`tests/test_compile_snapshot.py::_canonical_ruleset` serialises only `rules_and_filters` and `schema_info`, READ), so no existing golden moves.
- Refusal: an SCC with any `neg_deps` edge whose target is in the same SCC raises `CyclicDerivedDependency`. Reword the `REFUSED SHAPE` / `WHY` / `INSTEAD` block above the `raise` (enforced by `tests/test_refused_shape_comments.py`) to "recursion through `but not`": WHY it has no single meaning (the parser's comment), INSTEAD the parser's rewrite (`blocked` as a plain recursion, `viewer: [user] but not blocked`). The class name survives; the message stops saying Store cannot evaluate recursion through `and` / `but not`.
- `compiler.py` (docstring near :480) and `parser.py` (comments near :591, :778, :835) say the graph refuses a derived cycle at compile; reword.

### 3.2 The cascade (`processor.py::DeltaProcessor._run_cascade`)

In-fragment behaviour must not change (Lean models `runCascade2`; `formal/CORRESPONDENCE.md` quotes `rounds = len(self.compiled.strata)`). So keep the existing `for _ in range(rounds)` wave loop, the `rounds` budget and the terminal settle pass as they are, and wrap them:

```
parked: dict[int, set[Key]] = {}     # scc index -> scheduled keys
settled: set[int] = set()
while True:
    <existing wave loop; one new step after _map_deltas_to_keys, the bumped fan-out and
     _tier_schedule: move every key whose plan.scc is not None out of `keys`:
        scc in settled -> drop;   else -> parked[scc].add(key)>
    if not parked: break
    sid = min(parked, key=lambda s: stratum of sccs[s])      # lowest stratum first
    self._solve_scc(sid, parked.pop(sid))
    settled.add(sid)
<existing quiesce / settle pass>
```

With no recursive SCC `parked` is always empty, the `while` runs once and the path is today's. The solve's own outbox rows are mapped by the NEXT wave loop (its `frontier_start` is the pre-solve cursor), so dependents OUTSIDE the SCC hear about the solve, and keys INSIDE the solved SCC are dropped by the `settled` rule (REASONED: a solved SCC cannot legitimately be re-scheduled in the same cascade, because it is solved only after every lower stratum drained and its own rows are the only later rows that reach it). The drop is the one place a bug could hide, so the terminal settle pass (reconcile leftover keys once, raise on any change) is deliberately NOT filtered: a shadow key at a least fixpoint reconciles to False, a genuinely stale one raises.

### 3.3 `_solve_scc(sid, scheduled)` (new, `processor.py`)

1. **Region.** `R` = closure of `scheduled` under same-SCC dependents. `_scc_dependents(key)` calls `_fan_out((type, rel), name, scratch, full)` and keeps keys whose `plans[(t, r)].scc == sid`. BFS with a visited set: a data cycle (`a parent b`, `b parent a`) revisits, though the closure itself is acyclic because a bare `...` node and a `parent` node differ (READ, the `ttu` arm of `_fan_out`). Subject-scoped schedulings are upgraded to full-object.
2. **Over-delete.** `_clear_derived_key(key)` for each key in `R`: remove every derived incoming edge of `(rel, type, name)` through `_write_derived(add=False)`; store the empty residue through `_store_residue`; `_gc_subject_node` over the dropped `neg | upos` ids; `_gc_public_node`. It mirrors `_reconcile` steps (3)-(5), so the canonical form (the add-then-remove row-multiset round trip) is preserved.
3. **Re-derive.** Worklist over `R` (sorted, deterministic): `changed = self.reconcile(*k)`; if changed, enqueue `_scc_dependents(k)` within `R`. Reads of keys outside `R` hit unchanged persisted state (section 2). Terminates because truth only grows and is finite; add a defensive cap (suggested `(len(R) + 1) * (node-row count of the store + 1)`, UNVERIFIED sizing) that raises `InvariantViolation` rather than loop.
4. No new locking (`_lock_store` already serialises the cascade).

Cost is O(|R|) per solve, adds included. The plan's "adds are semi-naive" shortcut is NOT taken in v1: a reconcile that kept a self-supporting edge is indistinguishable from an unchanged one, so "no deletion observed" proves nothing. TK-316 (churn benchmark) decides whether a counting refinement is worth it.

### 3.4 Caches (REASONED, builder to confirm)

`run_cascade` already wraps `_run_cascade` in `idx._node_cache_scope()` and `_stored_cache_scope()`. `_clear_derived_key` deletes edges and may GC nodes inside that scope exactly as `_reconcile` step (5) already does; step 2's tests must include a clear-then-recompute where a node is GC'd mid-solve (the node cache negative-caches absent probes). The stored-tuple memo stays valid because raw tuples cannot change inside a cascade.

### 3.5 Read-path guards (`wildcard.py`)

- `_derived_read_eval`: keep a per-facade in-progress set of `(o_type, o_name, relation, subject)`; on re-entry return False and cache nothing (a path-based visited set; sound for a positive least fixpoint, the oracle's lowlink guard in miniature). Pop in `finally`.
- `_derived_reverse_candidates`: thread a `seen` set of `(relation, o_type, o_name)` through its three recursive calls; fix the "strata bound the recursion" comment.
- Both are reachable only with `_reflexive_reads` and a USERSET subject; the test needs a `parent` data cycle and a query subject such as `group:g#member`, on both `check` and `lookup_reverse`.

### 3.6 Backfill and audit

- `backfill()`: per stratum, plain relations as today; for each recursive SCC in the stratum, `_solve_scc(sid, <all live keys of every member relation>)` (clear first: a no-op on a fresh store, the over-delete on a repair). `_live_keys_of` recurses through `derived-computed` leaves; add a visited guard (a computed cycle is parse-refused by ASK-1, so it is defensive: one line, one test).
- `audit_fixpoint()`: plain keys as today. For a recursive SCC: snapshot the derived state of its live keys by node KEY (never id: ids are recycled), run the from-scratch solve, compare, raise `InvariantViolation` on a difference. This keeps the documented "repairing mutator" contract and is the only detector of a self-supporting stale state (section 0 item 3). `_check_cascade_fixpoint` keeps reconcile-fixpoint semantics; say so in its docstring.

### 3.7 Bulk build (decision in Open calls; recommendation)

`store/build.py::_materialise` takes the incremental constructor when `compiled.sccs` is non-empty, and `BuildReport.constructor` says `'incremental'` (the label stays honest, so the "bulk path ran 0 times" trap in that class's comment is not reintroduced). Pin: `build_index` on the Confluence fixture reports `'incremental'` and equals the oracle; a plain boolean schema still reports `'bulk'`. An in-memory SCC solve for the bulk path is a LATER row.

### 3.8 Set engine and oracle

No change. Both already compute the least fixpoint; the graph is the side being fixed (CLAUDE.md § Who decides).

## 4. Every call site that must change, by step

| step | files |
|---|---|
| 1 | `src/zanzibar/schema/boolean.py`; tests `tests/test_tk312_stratify.py` (new) |
| 2 | `src/zanzibar/graphindex/processor.py` (`_scc_dependents`, `_clear_derived_key`, `_solve_scc`, `backfill`, `audit_fixpoint`, `_live_keys_of`); tests `tests/test_tk312_scc_solve.py` (new) |
| 3 | `processor.py::_run_cascade`, `wildcard.py::_derived_read_eval` and `::_derived_reverse_candidates`, `store/build.py::_materialise`; tests `tests/test_tk312_scc_cascade.py` (new) |
| 4 (the flip) | remove the gate; `tests/fga_graph_refused.py`; `tests/test_schema.py::test_graph_refused_fga_files_are_boolean_and_refused` and `COMPILING_BOOLEAN_FGA_FILES`; `tests/test_compile_snapshot.py` plus a new golden `tests/snapshots/compiled_ruleset/confluence.fga.txt` (`ZANZIBAR_UPDATE_SNAPSHOTS=1`, documented in `docs/spec-deviations.md`); `tests/test_integration.py::test_integration_confluence_refused_by_graph`; `tests/test_tk311_atlassian_fixtures.py` (`confluence` fixture to `with_graph=True`, `_C_BACKENDS` gains `'graph'`, `test_confluence_graph_refusal_is_a_positive_pin`, `test_confluence_parity_engine_degrades_to_three_way_and_agrees_on_every_row`, the registry partition test); `tests/test_hypothesis.py::test_atlassian_world_pool_parity` and its header comment; `tests/test_irrelevant_alternatives.py::test_iia_graph_refused_confluence_runs_set_side_and_catches_a_flip` (`allow_graph_absent`); `tests/test_lookup_oracle.py::test_lookup_oracle_atlassian_confluence_world` (its `gate.graph is None` assertion is the tripwire); `tests/test_out_of_fragment_warning.py::test_strict_preempts_a_derived_cycle_but_not_by_default` (`DERIVED_CYCLE` near :145: check whether it is positive recursion; if so it needs a hand-built negative twin); `tests/test_blind_audit_regressions.py::_CYCLIC_SET_SCHEMA` and its two tests; `tests/genswarm.py` and `tests/test_tk116_oracle_only_setengine.py` witness; `tests/test_generator_coverage.py`; the `*.fga` glob consumers that skipped refused fixtures (`tests/test_schema_shapes.py` near :256 and :667, `tests/test_star_admitting_intersection.py` near :132 and :496) now score `confluence.fga`, so their census figures may move |
| 5 | `tests/test_hypothesis.py` (`_SCOPE_REJECTION_FAMILIES` drops `'cycle'`; generator; stateful machine); `tests/genswarm.py` only if the swarm generator should emit recursion |
| 6 | `formal/CORRESPONDENCE.md` §7.1 and the row naming `stratify_*` (line ~251); `docs/specs/graph-boolean-ivm-spec.md` §1.9; `docs/spec-deviations.md`; processor module docstring; sabotage docstrings; `docs/architecture/overview.md` if it states "no recursion" |

## 5. Tests to flip and to add

**Flip (positive pin to positive result, never an xfail):** every file in the step-4 row. Each refusal pin becomes the graph-backed assertion: Confluence compiles; `ParityEngine(C_SCHEMA).graph is not None`; all 53 `CONFLUENCE_ROWS` pass for `graph` as for `oracle` and `set:*`; `audit_fixpoint()` clean at the end (as `_Answerers` does for Jira); the matrix run is 4-way under both `SetOps` with I9 audited per op (`tests/test_matrix.py::GraphBackend`, paranoia ON).

**Add (new files, all against `tests/oracle.py::Oracle` and both `SetOps`):**
- `tests/test_tk312_stratify.py`: `strata` and `stratum` byte-identical to the pre-change output for every `tests/fga_schemas/*.fga` (capture the old output BEFORE editing: this is the in-fragment no-regression pin); a positive SCC accepted with `sccs` / `Plan.scc` set; a hand-built `plans` dict with a negative intra-SCC edge raises `CyclicDerivedDependency` with "but not" in the message; a negative edge ACROSS SCCs is fine.
- `tests/test_tk312_scc_solve.py`: the verify doc's eight cases as graph tests (restriction chain, group list, `perm_parent` split, `root_space` control, cyclic parent, cyclic plus entry); data cycle `a parent b`, `b parent a`, with and without an entry; self-parent `a parent a`; revoke of the entry inside a data cycle (the over-delete case: after removal nobody is a member, not "a because b because a"); revoke of a mid-chain restriction (two-level); add after revoke; `backfill()` on a `bulk=False` build equals the incrementally built store (row multiset); `audit_fixpoint()` detects a hand-planted self-supporting cycle (plant it with `_write_derived` on both members, expect `InvariantViolation`).
- `tests/test_tk312_scc_cascade.py`: the same worlds through `Store` and `ParityEngine` op by op; a multi-relation SCC (`a` via `b from parent`, `b` via `a from parent2`, both under `and`); two SCCs at different strata with the lower feeding the higher; an SCC fed by a lower derived relation that flips (the park-until-lower-drained rule); the reflexive userset read on a data cycle for `check` and `lookup_reverse`; `build_index` reports `'incremental'` on a recursive schema and `'bulk'` on a plain boolean one.
- `tests/test_hypothesis.py`: see step 5.

## 6. The three sabotages from the row, plus three this plan adds

Each is a permanent sabotage test where the repo's pattern allows (mutate through `monkeypatch`, never a file edit), with the LITERAL observed output pasted into its docstring and the commit message (`docs/sabotage-procedure.md`); control the instrument too: run the honest tree first and record the green.

1. **Skip the region clear** (`_clear_derived_key` becomes a no-op): the data-cycle revoke test must go red ("a views because b views because a" survives the entry's removal; the oracle says nobody).
2. **One-pass cascade** (`_solve_scc`'s worklist runs each region key once, no re-enqueue): the two-level restriction test must go red.
3. **Re-add a `_stratify` refusal** (raise `CyclicDerivedDependency` for any SCC): `tests/test_hypothesis.py::_assert_recorded_scope_rejection` must go red on a generated positive-recursive schema, and `tests/test_tk312_stratify.py` must go red.
4. (added) **Drop the `settled` filter, or let `_solve_scc` re-park its own SCC**: a nonterminating cascade must end in `InvariantViolation`, not hang.
5. (added) **Remove the `audit_fixpoint` from-scratch comparison**: the planted self-supporting cycle must then be missed (the control for section 0 item 3: the comparison is the detector).
6. (added) **Remove the read-path guard**: `RecursionError` on the reflexive userset read over a data cycle.

## 7. `formal/CORRESPONDENCE.md` §7.1 entry (text to land in step 6)

Add a bullet at the top of §7.1, dated, in the file's existing style:

> **NEW 2026-12-08 (`TK-312`, `DEC-25`) - positive recursion through derived relations has no Lean model.** `src/zanzibar/schema/boolean.py::_stratify` now accepts a strongly connected component of derived relations whose internal edges are all positive (it refuses an SCC with a `but not` edge, behind `src/zanzibar/schema/parser.py::_validate_stratified_negation`), and `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade` solves each such SCC as a least fixpoint after its lower strata drain (over-delete the downstream region, then re-derive). Lean's `Spec/Stratify.lean::stratify_*` (T0b, "stratification = no derived cycle") therefore describes a STRICTER compiler than the shipped one on recursive schemas, and `GraphIndex/CascadeStrata.lean::runCascade2` has no SCC branch. Nothing proved becomes false: `W4Fragment.twoStrata` already excludes any derived relation that depends on a tainted one (`src/zanzibar/schema/reports.py::w4_fragment_report`, `'twoStrata'`), the shape stays outside the proved fragment, and for every in-fragment schema `_run_cascade` runs the unchanged one-pass wave (the park loop is empty). `formal/conformance/test_conformance_fragment.py` keeps `w4_fragment_report` and the Lean `W4Fragment` decider agreeing the shape is out. `::DeltaProcessor.audit_fixpoint` additionally compares a recursive SCC against a from-scratch solve (a self-supporting cycle is a reconcile-fixpoint, so I9 alone cannot see it); that has no Lean counterpart. Modelling the SCC fixpoint is the XL leg: a SOMEDAY note on `TK-258` (whose `twoStrata` cap this is), not part of TK-312.

Also add one sentence to the row naming `stratify_*` (line ~251) pointing at this entry. Keep every modelled symbol name (`_stratify`, `_run_cascade`, `run_cascade`, `backfill`, `audit_fixpoint`) so `verify.sh lean`'s anchor resolution still passes; name the new symbols (`_solve_scc`, `_clear_derived_key`) in prose only, or anchor them only after checking the `lean` phase resolves them. UNVERIFIED: the `lean` phase was not run by the planner (the coordinator runs the gate).

## 8. Build steps (each: one agent, fresh context, tree importable, its own targeted tests green)

**Step 1 - compile layer behind a gate.** Implement 3.1. The processor cannot evaluate an SCC yet, so keep the refusal live in production: a module-level `_ALLOW_POSITIVE_SCC = False` in `boolean.py`, consulted only at the raise site, so `compile_boolean_schema` is unchanged for every caller and no existing test moves. `tests/test_tk312_stratify.py` monkeypatches it True to test acceptance and calls `_stratify` on hand-built plans. Capture the pre-change `strata` / `stratum` of every fixture first. Targeted: `pytest tests/test_tk312_stratify.py tests/test_schema.py tests/test_refused_shape_comments.py tests/test_compile_snapshot.py -q`. Sabotage 3's `_stratify` half lands here.

**Step 2 - processor primitives and offline paths.** `_scc_dependents`, `_clear_derived_key`, `_solve_scc`, SCC-aware `backfill` and `audit_fixpoint`, the `_live_keys_of` guard (3.3, 3.6). Tests (`tests/test_tk312_scc_solve.py`) monkeypatch the gate True, build stores with `build_index(bulk=False)` plus `backfill()`, and drive `_solve_scc` directly; unreachable from a default compile, so the cascade is unchanged. Sabotages 1, 2, 5 land here. Targeted: the new file plus the existing cascade, backfill and bulk-build modules (grep the exact names: `tests/test_cascade_fixpoint_tier.py`, `tests/test_cascade_quiesce_gc.py`, `tests/test_bulk_build.py`).

**Step 3 - cascade, read-path guards, bulk fallback.** 3.2, 3.5, 3.7 (gate still monkeypatched in the new tests). `tests/test_tk312_scc_cascade.py` runs the worlds op by op through `ParityEngine` and `Store` with paranoia ON. Sabotages 4 and 6 land here. In-fragment no-regression: `tests/test_matrix.py`, `tests/test_cascade_quiesce_gc.py`, `tests/test_cascade_fixpoint_tier.py`, `tests/test_lookup_oracle.py` all unchanged and green.

**Step 4 - the flip.** Delete `_ALLOW_POSITIVE_SCC`; the negative-edge rule becomes the real refusal; reword the processor, compiler and parser comments (3.1). Flip every file in the step-4 row; generate the Confluence golden deliberately (`ZANZIBAR_UPDATE_SNAPSHOTS=1`, one fixture, review that the diff is the one new file); fix the two `_CYCLIC_SET_SCHEMA` tests (choose a graph-refused decision-15 feature as the replacement trigger) and the genswarm / tk116 / coverage witnesses; reshape or delete the empty-parametrize test. Run the modules listed in the step-4 row. Expect census numbers in the schema-shape and star-admitting consumers to move: record the new figures from the tests' own output and `--collect-only`, never lower a floor.

**Step 5 - the generator and the stateful machine.** `tests/test_hypothesis.py`: `_SCOPE_REJECTION_FAMILIES` loses `'cycle'`; add positive-recursive schema generation (a derived relation with `rel from parent` under `and`, an optional second parent link, an optional star-bearing arm) so a graph drop for a cycle is now a failure; add `from parent` recursion with data cycles (self-parent included) to the stateful `ParityEngine` machine, with add / remove / re-add of parent tuples, restriction tuples and the entry tuple; the cascade replay-from-zero property covers `backfill`. Sabotage 3's hypothesis half. Then the fuzz sweep (algorithm change): the six-seed sweep of `docs/gate-runbook.md` (`--hypothesis-seed=N`, never `HYPOTHESIS_SEED`), one phase per command, logs to `mktemp`, exit codes without a pipe.

**Step 6 - records.** The CORRESPONDENCE entry (section 7), `docs/specs/graph-boolean-ivm-spec.md` §1.9 (the "no cycles" statement becomes "no cycle through a negative edge; positive SCCs are solved as least fixpoints"), `docs/spec-deviations.md` (the Confluence golden, the bulk fallback), the processor module docstring, sabotage docstrings with the literal outputs from steps 1-5, a `context-engine task comment TK-258` note about modelling the SCC fixpoint, and a `docs/context-engine-feedback.md` entry only if the engine caused friction. Then the coordinator runs the full gate (`formal/verify.sh` one phase per command, then `context-engine lint`) and the fuzz sweep, and commits.

## 9. Open calls (design calls this plan could not settle)

1. **Bulk build on a recursive schema.** (a) Fall back to the incremental constructor and label it honestly (recommended: small and correct; costs `build_index` speed on exactly the large Confluence-shaped stores TK-314 measured, where the incremental path for Jira at 1,000 tickets did not finish in 500 s). (b) Implement an in-memory SCC solve in `_BulkBackfill` (a fresh build needs no over-delete; costs a second implementation of the fixpoint and its differential identity gate). (c) Refuse `bulk=True` on a recursive schema (a mechanical refusal, but `bulk=True` is the default, so the plain call breaks). The row does not list this.
2. **Always re-derive, or take an add-only fast path.** v1 clears and recomputes the whole downstream region for every scheduled SCC key, adds included (O(subtree) per write on Confluence). A fast path needs a sound "this delta can only grow" test, and the plan found none cheaper than the solve. Costs: a slow write path now against a counting refinement later; TK-316 decides.
3. **Where the SCC solve sits relative to the wave.** The plan parks SCC keys and solves them between wave loops (in-fragment path untouched, Lean-compatible). The alternative, a stratum-ordered single pass for all keys, is simpler to reason about but rewrites the modelled cascade and voids the in-fragment argument in section 7.
4. **`audit_fixpoint`'s from-scratch comparison repairs as it detects** (it ends in the solved state). Option: restore the pre-audit rows on a mismatch so a diagnosis call leaves no trace; costs a second snapshot/restore path, where the contract today is "call it inside a transaction you roll back".
5. **The defensive solve cap** (3.3 item 3) is UNVERIFIED sizing; a wrong cap is either a false `InvariantViolation` on a big region or a long hang.

## Step 1 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

Provenance: READ / RAN first-hand this session unless marked. UNCOMMITTED (coordinator commits).

**Changed**
- `src/zanzibar/schema/boolean.py::Plan` gains `neg_deps: frozenset = frozenset()` and `scc: int | None = None`; `::CompiledBooleans.sccs: tuple = ()`.
- `::_plan_deps_and_fanout` now returns `(deps, neg_deps)`; a dep is negative iff read anywhere under a `PExclusion.subtract` (any depth, no parity; the parser's rule).
- `::_stratify` is Tarjan (`::_tarjan_sccs`, new) plus longest-path level over the condensation; returns `(strata, sccs)`, sets `Plan.stratum` / `Plan.scc`. Kahn is gone; `::_cycle_members` is kept (now unused by `_stratify`; delete or reuse in step 4, UNVERIFIED that nothing else wants it: grep showed only `_stratify` called it).
- Gate: module constant `_ALLOW_POSITIVE_SCC = False`. False refuses EVERY recursive SCC (message byte-identical, list = members of all recursive SCCs, as before); True refuses only SCCs with an intra-SCC negative edge and names only those. The `REFUSED SHAPE` block above the `raise` is reworded to "recursion through `but not`". The exception MESSAGE text is deliberately unchanged (`tests/test_tk135_cycle_message.py` pins substrings); step 4 rewords it with the flip.
- `userdocs/_ext/refused_shapes.py::OVERRIDES["schema/boolean.py"][("_stratify", 0)]`: fingerprint only updated (`abc3565d7c4f` -> `a71f6f643aaa`); the hand-written text is still TRUE while the gate is shut (every recursion is refused). Step 4 must rewrite that entry's text with the flip. Not in the plan's file list; flagged because the docs build goes red on any comment edit.
- New `tests/test_tk312_stratify.py` (25 tests): `PRE_CHANGE_STRATA` literal for all 17 fixtures captured from the Kahn pass BEFORE the edit (`.scratch/2026-12-08b/tk312_baseline.json`; after-edit capture `cmp` identical, rc 0), per-fixture strata/stratum/sccs, hand-built plans (diamond, SCC sharing a stratum, self-loop, refusal gate shut, negative intra-SCC edge refused with the gate open, negative edge leaving an SCC accepted, only the bad SCC named), confluence.fga accepted with the gate open (`sccs == ((page, can_view),)`, stratum 2), `neg_deps` polarity on jira.fga.

**Ran** (rc captured without a pipe): `pytest tests/test_tk312_stratify.py tests/test_schema.py tests/test_refused_shape_comments.py tests/test_compile_snapshot.py tests/test_tk135_cycle_message.py tests/test_userdocs_refused_shapes.py tests/test_tk311_atlassian_fixtures.py` -> first run 455 passed, 1 failed (userdocs fingerprint, expected), after the fingerprint edit `test_userdocs_refused_shapes.py` 4 passed rc 0; `test_tk312_stratify.py` alone 25 passed rc 0. `formal/verify.sh` NOT run (coordinator).

**Sabotage** (2026-12-08, `.scratch/2026-12-08b/sab1.py`, anchor asserted once, file restored, sha256 identical before/after), each red on `tests/test_tk312_stratify.py`: S1 intra-SCC negative check -> `return False`: 1 failed, 21 passed; S2 condensation level `+1` -> `+0`: 1 failed, 1 passed (-x); S3 subtrahend polarity never negative: 1 failed, 24 passed; S4 `Plan.scc` never set: 1 failed, 19 passed.

**Deferred / for later steps:** exception message wording and the userdocs override text (step 4); `_cycle_members` dead code; `formal/CORRESPONDENCE.md` / Lean anchors not touched (`len(compiled.strata)` unchanged for in-fragment schemas, verified by the pin).

## Step 2 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

Provenance: READ / RAN first-hand this session. UNCOMMITTED (coordinator commits). The cascade (`_run_cascade`) is unchanged.

**Changed** (all `src/zanzibar/graphindex/processor.py` unless noted)
- `DeltaProcessor._scc_dependents(key, sid)`: `_fan_out` filtered to `plans[...].scc == sid`, sorted.
- `::_scc_live_keys(sid)`: every live key of every member relation (backfill and audit use it).
- `::_clear_derived_key(key)`: drops every direct incoming derived edge via `_write_derived(add=False)`, stores the empty residue, `_gc_subject_node` over the old `neg | upos`, `_gc_public_node`; mirrors `_reconcile` steps (3)-(5); returns whether anything was dropped; idempotent.
- `::_solve_scc(sid, scheduled)`: region closure (BFS with visited set; dependents precomputed once into `adj` BEFORE the clear, they depend only on raw tuples), over-delete, worklist `reconcile` re-derive with re-enqueue of region dependents on change, defensive cap `(len(region)+1) * (node rows + 1)` raising `InvariantViolation`; a scheduled key outside the SCC raises `InvariantViolation`. `::_scc_requeue(adj, key)` is the named seam for the one-pass sabotage (like `_tier_schedule`; do not inline).
- `::backfill`: per stratum, plain relations as before, each recursive SCC solved over `_scc_live_keys`. `::audit_fixpoint`: plain keys as before, each SCC through `::_audit_scc(sid)` (snapshot by node KEY via `::_scc_snapshot`, from-scratch `_solve_scc`, raise `InvariantViolation` "... is not the least fixpoint ..." on a difference; repairs as it detects, docstring says so). `::_check_cascade_fixpoint` untouched (still reconcile-fixpoint only).
- `::_live_keys_of(..., _seen=frozenset())`: visited guard on the `derived-computed` recursion.
- Imports: `deque`, `sqlmodel.func`.
- New `tests/test_tk312_scc_solve.py`: gate monkeypatched True (autouse), `World` = `build_index(bulk=False)` (its backfill is the SCC one) + `DeltaProcessor`, raw leaf writes through `ruleset.apply`, `_solve_scc` driven by hand, every scenario checked against `tests/oracle.py::Oracle` AND row-for-row against a fresh build (`snapshot_rows`). Covers: `_scc_dependents`; data cycle with/without entry; self-parent; revoke inside a cycle (over-delete) then re-grant; two-level restriction with a child that sorts before its parent (one in-order pass cannot get it right); star entry through a cycle; backfill idempotence on a closed chain; clear idempotence; planted self-supporting cycle (control: per-key reconcile is a fixpoint on it, `audit_fixpoint` raises and repairs); non-member refusal; defensive cap; `_live_keys_of` guard (monkeypatched self-reference).

**Ran** (rc captured without a pipe): `pytest tests/test_tk312_scc_solve.py` 18 passed rc 0 (`--collect-only`: 18). Regression set `test_tk312_scc_solve test_tk312_stratify test_cascade_fixpoint_tier test_cascade_quiesce_gc test_bulk_build test_reg_tk92_bulk_rel_term test_matrix`: 100 passed rc 0. `formal/verify.sh` NOT run (coordinator).

**Sabotage** (permanent tests; world built honestly, one symbol patched, scenario must fail; control = sibling test green):
- S1 `_clear_derived_key` -> no-op: `AssertionError: alice must not view a after the entry is revoked`.
- S2 `_scc_requeue` -> `[]` (one pass): `AssertionError: alice must view x again (two levels below the grant)`. First attempt patched BEFORE the build and failed on a precondition instead (the backfill itself went one-pass): the instrument was fixed to build first.
- S5 `_scc_snapshot` -> `{}`: planted cycle undetected, `Failed: DID NOT RAISE InvariantViolation`.

**Deferred / notes for step 3+**
- `_solve_scc` leaves its outbox rows and `_bumped` entries for the next wave loop (step 3 maps them); tests drive it without a cascade and never commit.
- Not done here (by the plan's step split): processor module docstring ("no recursion anywhere") reword, `CORRESPONDENCE.md` entry (step 6); `_cycle_members` still dead.
- UNVERIFIED: the cap sizing (the plan's own open call 5); the cap only fires in a test that forces `reconcile` to always report change.

## Step 3 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

Provenance: READ / RAN first-hand this session. UNCOMMITTED (coordinator commits).

**Changed**
- `src/zanzibar/graphindex/processor.py::DeltaProcessor._run_cascade`: the wave loop is wrapped in `while True` (park/solve). New `::_park_scc_keys(keys, parked, settled)` (a named seam, like `_tier_schedule`) moves every key whose `plan.scc` is set out of `keys` (parked per SCC, or dropped when the SCC is in `settled`); it runs after `_tier_schedule`, so the fixpoint tier still sees the parked keys as scheduled. `::_next_parked_scc` picks the lowest stratum (ties by index), also a seam. After the wave: `_solve_scc(sid, parked.pop(sid))`, `settled.add(sid)`, flush. New bound: a parked SCC already in `settled` raises `InvariantViolation('cascade solved recursive SCC N twice ...')` instead of looping. With no recursive SCC `parked` is empty, the outer loop runs once, the wave and the terminal settle pass are byte-for-byte today's.
- `src/zanzibar/graphindex/wildcard.py::WildcardIndex._derived_read_eval`: in-progress guard `_derived_read_active` (set of `(s_pred, s_type, s_name, relation, o_type, o_name)`, path-based, nothing cached, popped in `finally`); a re-entry answers False. `::_derived_reverse_candidates` takes `_seen` (targets `(relation, type, name)` walked in this call tree) and threads it through its three recursive calls; docstring no longer says strata bound the recursion.
- `src/zanzibar/store/build.py::_materialise`: `bulk and compiled.sccs` falls back to the incremental constructor, so `BuildReport.constructor` says `'incremental'` (open call 1(a)).
- New `tests/test_tk312_scc_cascade.py`: worlds op by op through `ParityEngine` (paranoia on, both SetOps, oracle) and `Store` (paranoia `fixpoint`): data cycle / revoke inside it / self-parent, two-level restriction, multi-relation SCC (`a`/`b`), two SCCs at different strata (shared `ok` so one write parks both), SCC fed by a lower derived relation that flips, plain boolean schema never parks, userset read and `lookup_reverse` on a data cycle, `build_index` constructor labels.

**Ran** (rc captured without a pipe): `test_tk312_scc_cascade` 15 passed rc 0. Regression set `test_tk312_scc_cascade test_tk312_scc_solve test_tk312_stratify test_matrix test_cascade_quiesce_gc test_cascade_fixpoint_tier test_lookup_oracle test_bulk_build test_reg_tk92_bulk_rel_term`: 170 passed rc 0 (413 s). `test_connectedstore_build test_tk138_userset_self_relation`: with the new file 32 passed rc 0. `formal/verify.sh` NOT run (coordinator).

**Sabotage** (permanent tests; literal output in the test module docstring; each has a green control)
- S4 `_park_scc_keys` ignoring `settled`: `InvariantViolation: cascade solved recursive SCC 0 twice`. First attempt used an entry write with no residue and DID NOT RAISE (a residue-free solve emits no row that maps back to its own keys); the instrument was fixed to a star entry/ok (a residue bump re-schedules the SCC).
- S4b `_next_parked_scc` highest-first: `InvariantViolation: I9: recursive SCC [('page','v2')] is not the least fixpoint ...`. First attempt (entry write) did not park both SCCs at once and DID NOT RAISE; the instrument was fixed so one `ok` write parks v1 and v2 together.
- S6 `_derived_read_active` never records: `RecursionError` on the userset `check` over a data cycle. S6b `_derived_reverse_candidates` wrapper dropping `_seen`: `RecursionError` from `lookup_reverse`. The plan's section 0 item 1 prediction (RecursionError, previously REASONED) is now RAN.

**Notes / deferred**
- The plan's claim in 3.2 that the solve's own outbox rows re-reach its keys was only partly right: rows from a residue-free solve map to nothing; the re-scheduling comes from `_bumped` residue entries. The `settled` drop is still needed, and its bound is the new `solved ... twice` raise.
- Nothing is red. Still gated: `compile_boolean_schema` refuses recursion in production (step 4 flips it). Cascade-wide caches: `_solve_scc` ran inside `_node_cache_scope`/`_stored_cache_scope` in every test above with paranoia on; no stale-cache failure seen (3.4 confirmed by test, not by proof).
- Processor module docstring, CORRESPONDENCE entry: step 6.

## Step 4 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

Provenance: READ / RAN first-hand this session unless marked. UNCOMMITTED (coordinator commits). Notes: `.scratch/2026-12-08b/TK-312-step4.md`.

**Changed (src)**
- `src/zanzibar/schema/boolean.py`: `_ALLOW_POSITIVE_SCC` DELETED; `::_stratify` refuses only an SCC with an intra-SCC negative edge; the `REFUSED SHAPE` block and the `CyclicDerivedDependency` message are reworded to "a dependency cycle through `but not`" (the old "SetEngine on its own accepts it" sentence is gone; the message regex `dependency cycle through `but not`: [...]` replaces `dependency cycle: [...]`). `::_cycle_members` (dead since step 1) DELETED. `compile_boolean_schema` docstring reworded.
- `src/zanzibar/graphindex/processor.py` module docstring ("no recursion anywhere" -> SCC solve) and the cycle-rejection comment in the derived-write path reworded; `src/zanzibar/schema/compiler.py::compile_ruleset` docstring, `errors.py::CyclicDerivedDependency` docstring, `parser.py::_validate_ast_consistency` / `::_validate_stratified_negation` docstrings reworded.
- `userdocs/_ext/refused_shapes.py::OVERRIDES["schema/boolean.py"][("_stratify", 0)]`: text rewritten to the negation-only refusal, fingerprint `f622d33d0590` (the docs build is red on any comment edit; `tests/test_userdocs_refused_shapes.py` + `tests/test_refused_shape_comments.py`: 41 passed rc 0).

**Changed (tests)**
- `tests/fga_graph_refused.py::GRAPH_REFUSED` is now `{}` (module kept as the seam). Consumers that parametrized over it were reshaped into ONE looping test each (an empty parametrize is a skip): `tests/test_schema.py::test_graph_refused_fga_files_are_boolean_and_refused`, `formal/conformance/test_conformance_leaf_rules.py::test_graph_refused_fga_fixtures_are_excluded_by_a_pinned_refusal` (NOT in the plan's file list; found by grep). Both assert `GRAPH_REFUSED == {}` and that `confluence.fga` is a compiling fixture / a sweep source.
- Golden: `tests/snapshots/compiled_ruleset/confluence.fga.txt` generated deliberately (`ZANZIBAR_UPDATE_SNAPSHOTS=1 pytest tests/test_compile_snapshot.py`: 16 passed, 1 skipped = the generation run itself; `git status` showed exactly one new snapshot file; the plain re-run is green with no skip).
- `tests/test_tk311_atlassian_fixtures.py`: `confluence` fixture `with_graph=True`, `_C_BACKENDS` gains `'graph'`, `test_confluence_graph_refusal_is_a_positive_pin` -> `test_confluence_compiles_for_the_graph_as_a_recursive_scc` (`sccs == ((('page','can_view'),),)`), `test_confluence_parity_engine_degrades_to_three_way...` -> `test_confluence_parity_engine_runs_four_way_and_agrees_on_every_row`, partition test asserts `== {}`.
- `tests/test_hypothesis.py::test_atlassian_world_pool_parity` (graph present for both worlds), `tests/test_lookup_oracle.py::test_lookup_oracle_atlassian_confluence_world` (tripwire inverted: `gate.graph is not None`) and `::test_lookup_oracle_atlassian_confluence_tamper_is_caught`, `tests/test_lookup_hypothesis.py::_GRAPH_ABSENT_CORPORA = frozenset()` (the machine's `(gate.graph is None) == (corpus in ...)` assertion keeps it honest), `tests/test_irrelevant_alternatives.py::test_iia_confluence_runs_four_way_and_catches_a_set_side_flip`, `tests/test_integration.py::test_integration_confluence_compiles_for_graph`.
- `tests/test_out_of_fragment_warning.py::test_strict_preempts_a_derived_cycle_but_not_by_default`: `DERIVED_CYCLE` IS positive recursion (RAN: it parses with an `UnprovenExtensionWarning` and compiles). A negation-loop twin cannot be driven through the parser (RAN: `SchemaError: recursion through negation`, no warning, before the compile), so the pin became "non-strict warns and compiles (`sccs == ((('group','member'),),)`); strict refuses first with the same field list".
- `tests/test_blind_audit_regressions.py::_CYCLIC_SET_SCHEMA`: trigger replaced by a wildcard userset over a derived relation (`doc.w: [group:*#active]`, `group.active: member but not banned`: `UnsupportedByGraphIndex`, the decision-15 family, the same shape as `tests/test_tk116_oracle_only_setengine.py`'s `wildcard-userset-over-derived`); `test_parity_engine_constructible_on_cyclic_boolean_schema` asserts `graph_drop_reason.startswith('UnsupportedByGraphIndex')`. 126 passed with `test_out_of_fragment_warning` + `test_integration`, rc 0.
- Witnesses: `tests/genswarm.py::REJECTION_WITNESSES` and `tests/test_tk116_oracle_only_setengine.py::WITNESSES` lose `cyclic-derived-dependency`. The `_stratify` raise site still exists, so the tk116 census (`test_every_graph_refusal_site_has_a_witness`, zero headroom) gets an `UNREACHABLE` entry, `_stratify: recursion through `but not``. `tests/test_generator_coverage.py` needed no edit (it derives from `REJECTION_WITNESSES`). Run: `test_tk135_cycle_message test_tk116_oracle_only_setengine test_generator_coverage` 75 passed rc 0 (547 s on a loaded machine).
- `tests/test_tk135_cycle_message.py` REWRITTEN: the trial's folder schema is now positive recursion and compiles (pinned); the message-content tests drive `_stratify` on hand-built `Plan`s with a negative self-edge. `tests/test_tk312_stratify.py` / `_scc_solve.py` / `_scc_cascade.py`: the gate fixture and `_ALLOW_POSITIVE_SCC` monkeypatches removed; the "gate shut" test became `test_a_positive_scc_is_accepted_and_the_gate_symbol_is_gone`; `confluence.fga` pinned in `PRE_CHANGE_STRATA` with a post-change capture (Kahn refused it; 25 passed rc 0).

**Census figures that moved (RAN, never lowered a floor)**
- `tests/test_schema_shapes.py`: `confluence` joined the glob and `{boolean_wildcards, confluence, demorgans_reverse, jira}` each scored subsumed. Measured `.scratch/2026-12-08b/probe_sub.py`: dropping the four together loses 0 features, 16 pairs; every subset containing `confluence` loses 2-10 pairs, those without it lose 0. So they are a MASKED group, not retirement candidates: `MASKED_PAIRS` (was empty) gets the group, guard `tests/test_tk311_atlassian_fixtures.py::test_confluence_row_counts`. 30 passed rc 0.
- `tests/test_star_admitting_intersection.py`: the census raised `_TtuChild` on `confluence.fga` (intersection with a TTU child, as `jira.fga`); `CENSUS_EXEMPT` gains it. `test_the_pair_is_not_dead_weight_in_the_corpus_vocabulary` measured 0 pairs lost with confluence in the corpus: it now drops `jira` AND `confluence` with the pair (`>= 6` still holds). 12 passed rc 0.
- `formal/conformance/test_conformance_leaf_rules.py::test_python_side_sabotages_are_caught` (a): `fga:confluence.fga` now also goes red under the merged-leaf sabotage (literal output in the docstring); that test passed alone, 87 other tests in the two leaf-conformance modules passed. The floors `MIN_MATCHED_NONEMPTY_LEAF` / `MIN_FGA_FIXTURES` are `>=` and were NOT touched (could be ratcheted up by the coordinator: UNVERIFIED how far the live count moved).

**Sabotage (2026-12-08, instrument: a pytest plugin in `.scratch/2026-12-08b/plug/refuse_all_scc.py` wrapping `boolean._stratify` to raise on any recursive SCC, i.e. re-adding the removed gate; control = the same modules green unpatched)**: `10 failed, 171 passed` over `test_compile_snapshot test_schema test_integration test_tk135_cycle_message test_out_of_fragment_warning test_tk312_stratify`; incl. `test_compiled_ruleset_matches_snapshot[confluence.fga]`, `test_integration_confluence_compiles_for_graph`, `test_the_trials_folder_schema_is_positive_recursion_and_compiles_since_tk312`.

**Ran** (targeted; the long modules ran 3-way concurrently on a machine loaded by other repos, so they are SLOW): see the end of this section for the long-run results.

**Observation to carry (RAN, `.scratch/2026-12-08b/probe_conf.py`)**: loading the 123-tuple Confluence world into the graph (paranoia off) took ~75 s on the loaded machine, because every scheduled SCC key clears and re-derives its whole downstream region (open call 2). Any 4-way Confluence test (`test_tk311...[graph-*]`, `test_lookup_oracle_atlassian_confluence_world`, the IIA and hypothesis legs, the conformance sweep) is minutes, not seconds; a tile that holds them may approach the 600 s command cap. UNVERIFIED: tile timings (coordinator runs the gate). TK-316 (counting / add-only fast path) is the lever.

**Not done / deferred**: `formal/CORRESPONDENCE.md`, `docs/specs/graph-boolean-ivm-spec.md` §1.9, `docs/spec-deviations.md` (golden, bulk fallback), sabotage docstring literals (step 6); `tests/test_hypothesis.py::_SCOPE_REJECTION_FAMILIES` `'cycle'` and `test_cyclic_boolean_schema_refused` (line ~1374: UNVERIFIED whether it is red now; step 5 owns it); `benchmarks/atlassian_scale_bench.py` still records `REFUSED (TK-312)` for Confluence (TK-314 re-measure is a later row).

**Step 4 addenda (2026-12-08, later the same session; RAN unless marked)**
- `tests/test_hypothesis.py::test_cyclic_boolean_schema_refused`: its first parametrized schema (recursion through the base of a `but not`) is positive recursion and compiled, so the case moved to `_POSITIVE_RECURSIVE_SCHEMA` with `test_positive_recursive_boolean_schema_compiles_since_tk312` (2 passed rc 0 with the kept refused case). `_SCOPE_REJECTION_FAMILIES` `'cycle'` is STEP 5's.
- COST (RAN, measured on a machine loaded by other repos, so times are upper-ish): the 4-way Confluence world is far too heavy for per-op full-grid gates. `ParityEngine(C_SCHEMA, grid_cap=40)` over the whole world: ~200 s for 45 of 123 tuples, ~10 s/op and rising, did not finish in an hour; so `tests/test_tk311_atlassian_fixtures.py::test_confluence_parity_engine_runs_four_way_on_a_world_prefix` loads a 20-tuple prefix (`_PE_PREFIX`) and answers every row query unanimously; the table itself is compared on the whole world, 4-way, by `test_confluence_doc_rows[graph-*]` / `test_confluence_reasoned_rows[graph-*]` (graph loaded with the whole world, `audit_fixpoint()` once at the end). `tests/test_lookup_oracle.py::_Gate` gained `with_graph=True`: the whole-world set-side Confluence lookup tests pass `with_graph=False` (cost cut, not a refusal) and the new `test_lookup_oracle_atlassian_confluence_world_prefix_four_way` runs the graph on a 20-tuple prefix (76 s measured); the whole world through the graph's surface battery did not finish in 580 s. Loading the 123-tuple world into a bare `GraphBackend` costs ~55 s with paranoia on, ~75 s off (probe, loaded machine). The lever is TK-316 (counting / add-only fast path) and open call 2; a gate tile holding these tests should be timed by the coordinator (UNVERIFIED).
- A first concurrent run of the long modules with the pre-fix versions of those two tests was killed after hours without finishing (sixth-hand evidence only: the processes were alive, CPU-starved by other repos' jobs; no hang was proven). It is NOT a result.

**Step 4 closing runs (2026-12-08, session 2026-12-08b; RAN first-hand, rc captured without a pipe; logs `.scratch/2026-12-08b/s4quick`, `run_f.log`, `run_g.log`, `s4rest/`)**
- `_ALLOW_POSITIVE_SCC` is gone from `src/` and `tests/` except as the negative pin (`tests/test_tk312_stratify.py` asserts `not hasattr(boolean, '_ALLOW_POSITIVE_SCC')`) and docstring history; grep confirmed.
- `test_schema test_schema_shapes test_star_admitting_intersection test_compile_snapshot test_integration test_out_of_fragment_warning test_blind_audit_regressions test_tk135_cycle_message test_tk312_stratify test_refused_shape_comments test_userdocs_refused_shapes`: 282 passed, rc 0.
- `tests/test_tk311_atlassian_fixtures.py`: 397 passed, rc 0 (143 s, `run_f.log`).
- `tests/test_lookup_oracle.py tests/test_irrelevant_alternatives.py -k confluence`: 4 passed, rc 0, but 4413 s (1h13m) on a loaded machine (`run_g.log`): the graph-backed Confluence legs are the cost the Step 4 addendum predicted (open call 2 / TK-316). The coordinator must time the gate tiles holding them.
- `tests/test_hypothesis.py -k "atlassian or cyclic or positive_recursive"`: 4 passed, rc 0. `formal/conformance/test_conformance_leaf_rules.py -k "sabotages or graph_refused"`: 2 passed, rc 0 (an earlier whole-module run had `test_python_side_sabotages_are_caught` red, 1 failed 105 passed, before its docstring/expectation was fixed; the fixed test passes alone, the whole module was not re-run in full).
- NOT re-run in full this pass: whole `tests/test_lookup_oracle.py` / `test_irrelevant_alternatives.py` (only `-k confluence`), whole `tests/test_hypothesis.py`, whole conformance leaf-rules module. `formal/verify.sh` not run (coordinator).
- `tests/test_lookup_hypothesis.py`: 18 passed, rc 0 (1103 s).

## Step 5 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

All first-hand READ (runs below). Nothing committed; `formal/verify.sh` not run. Only `tests/test_hypothesis.py` changed.

**Changed (`tests/test_hypothesis.py`)**
- `_SCOPE_REJECTION_FAMILIES` loses `'cycle'` (a comment records why). A graph drop naming a derived-dependency cycle is now an `UNRECOGNISED reason` failure in `_assert_recorded_scope_rejection`.
- New `_replay_stores(schema, accepted)`: the two from-zero rebuilds (one `run_cascade(0)`; `backfill()`), each `audit_fixpoint`-ed. `test_cascade_replay_from_zero` now compares the live store with BOTH (backfill coverage; in-fragment schemas converge row for row, no exception needed).
- New recursive family: `_rec_schema` / `recursive_schemas` (shapes `(entry or view from parent [or view from parent2]) and ok` and `entry or ((...) and ok)`; optional two-relation SCC `a`/`b`; optional star arm on `entry` / `ok`; optional `final: view but not blocked`, a negative edge OUT of the SCC). Pool = every user x doc entry/ok/blocked tuple plus every parent tuple over d1..d3 (self-parent and 2-/3-cycles), parent tuples oversampled (`_rec_ops`).
- New tests: `test_recursive_schema_family_compiles_four_way` (all 64 flavours: SCC compiled, graph kept), `test_cycle_is_not_a_recorded_scope_rejection`, `test_sabotage_readding_a_stratify_refusal_fails_the_scope_check`, `test_recursive_cascade_replay_from_zero_and_backfill` (@given), `RecursiveParityMachine` / `TestRecursiveParityMachine` (rules: add, add_parent, add_self_parent, add_restriction_or_entry, remove, readd, check; setup asserts the graph is NOT dropped, via `_assert_recorded_scope_rejection` first).

**Runs** (py: conda env `graph-reachability-zanzibar-index`; rc without a pipe)
- Targeted `-k "recursive or cycle_is_not or stratify_refusal or replay_from_zero"`: 7 passed, rc 0 (after fixing an unparenthesised `or`/`and` in the 'inner' shape). The module count is whatever `--collect-only` says.
- Six-seed sweep of the whole module, `--hypothesis-seed=N`, `ci` profile, one seed per run, logs `.scratch/2026-12-08b/sweep-seed<N>.log`: seed 7 rc 0 41 passed 285 s; 19 rc 0 324 s; 31 rc 0 509 s; 53 rc 0 636 s; 71 rc 0 334 s; 97 rc 0 359 s. Durations differ, so the seeds really varied.

**Sabotage (pytest plugin, `.scratch/2026-12-08b/plug/sab5.py`, `SAB=<mode>`)**
- Control (honest tree): 6 passed rc 0.
- Sabotage 3, hypothesis half: `_stratify` re-refuses any SCC -> `4 failed, 2 passed`: `test_recursive_schema_family_compiles_four_way`, `test_recursive_cascade_replay_from_zero_and_backfill`, `TestRecursiveParityMachine::runTest` (setup assertion, `_assert_recorded_scope_rejection` message), plus `test_positive_recursive_boolean_schema_compiles_since_tk312`. The permanent monkeypatch test above also pins it.
- `backfill()` that skips SCC solving -> `test_cascade_replay_from_zero` and `test_recursive_cascade_replay_from_zero_and_backfill` red (CascadeNotRun, 2 failed 4 passed): the backfill leg is live.
- `_clear_derived_key` no-op (sabotage 1): the new tests stayed GREEN at the `ci` profile (6 passed), and the `deep` profile did not finish in 10 min (killed). The machine's `ci` budget (12 examples x 8 steps) does not reliably reach the data-cycle revoke; sabotage 1 stays owned by `tests/test_tk312_scc_solve.py` / `test_tk312_scc_cascade.py::test_data_cycle_world`. NOT covered by the stateful machine at `ci`.

**Deferred / not done**: step 6 records; sabotage docstring literals for the new tests are in this section, not yet in the test docstrings (step 6). `RecursiveParityMachine` is not tagged with a criterion marker.

## Step 6 LANDED (2026-12-08, session 2026-12-08b, claude-sonnet-5-5)

All first-hand RAN/READ. UNCOMMITTED; `formal/verify.sh` NOT run (coordinator).

**Changed**
- `formal/CORRESPONDENCE.md` §7.1: new first bullet "NEW 2026-12-08 (`TK-312`, `DEC-25`)" (plan §7 text plus the `backfill` / `_materialise` bulk-fallback sentence; `_solve_scc`, `_clear_derived_key`, `_scc_dependents` named in prose only); the `stratify_*` row (~:251) gains a sentence pointing at it. A first draft used a bare `::DeltaProcessor.audit_fixpoint` and `anchor_check.py` resolved it against the wrong file; fixed with a full path.
- `formal/correspondence_anchor_pin.txt`: regenerated (`claim_rot.py --generate`) after re-reading the 17 cited rows (`_run_cascade`, `audit_fixpoint`, `backfill`, `_derived_read_eval`, `Plan`, `CompiledBooleans`, `_plan_deps_and_fanout`, `_stratify`, `compile_boolean_schema`, `_materialise`); none is now false (`rounds = len(strata)` still true), the new gap is the §7.1 entry.
- `formal/FINAL_REVIEW.md` counts block regenerated (`doc_counts --generate`): the figures live in that block, `--check` rc 0. Re-run `--check` if TK-324 adds tests before the gate.
- `docs/specs/graph-boolean-ivm-spec.md`: §1 item 9 amended in place (dated, original text kept in brackets), §5.x evaluator-guard sentence, I8.
- `docs/spec-deviations.md`: new top entry "2026-12-08 TK-312" (spec amendment, `confluence.fga.txt` golden, bulk fallback, write cost).
- Processor module docstring: already reworded in step 4 (READ, left as is). `docs/architecture/overview.md` states no "no recursion": untouched.
- Sabotage literals pasted into docstrings: `tests/test_tk312_stratify.py` (S1-S4 and the step-4 refuse-all run), `tests/test_hypothesis.py::test_sabotage_readding_a_stratify_refusal_fails_the_scope_check` (step 5 incl. the honest limit that `_clear_derived_key` no-op stays green at `ci`). Steps 2 and 3 literals were already in their module docstrings.
- `context-engine task comment TK-258`: SCC fixpoint to be modelled later (SOMEDAY, XL).

**Ran (rc without a pipe)**: `anchor_check.py` rc 0 (874 resolved); `claim_rot.py --check` rc 0 (555/555 bodies); `doc_counts --check` rc 0; `pytest test_tk312_stratify -k stratify + test_hypothesis -k readding` rc 0; `test_handoff_lint_count_guard test_compile_snapshot test_refused_shape_comments` rc 0.

**Owed to coordinator**: full `verify.sh` phases (lean pins the new CORRESPONDENCE text), `context-engine lint`, fuzz sweep (steps 5 ran six seeds), time the Confluence-heavy tiles (steps 4 notes), then commit by path.

## Fix round 1 (2026-12-08, claude-sonnet-5-5), answering `docs/tk-312-verify-2026-12-08.md` round 1

All labels RAN first-hand unless noted; interpreter the repo conda env; notes in `.scratch/2026-12-08b/TK-312-fix-r1.md` (not the record).

1. **Bulk refusal.** `src/zanzibar/graphindex/bulk_build.py::bulk_build` raises `ValueError` when `ruleset.compiled.sccs` is non-empty.
   Test `tests/test_tk312_scc_cascade.py::test_bulk_build_refuses_a_recursive_schema_called_directly` (control: plain boolean schema builds).
   Sabotage (`compiled.sccs` -> `compiled.sccs and False`): `Failed: DID NOT RAISE ValueError`, 1 failed; restored.
2. **Derived-userset recursion.** `::test_group_nesting_world_with_removals` (`member: ([user] or [group#member]) and ok`; nested, mutually
   nested, self-nested groups, removal of the only base fact while the cycles stand, then the nesting and the `ok` gate), through
   `ParityEngine` (4-way, I9 per op). `::test_sabotage_group_nesting_without_the_clear_is_caught` patches `_clear_derived_key` to a no-op:
   `AssertionError: check parity broken after remove ('...', 'user', 'u1', 'member', 'group', 'g1') ... graph=True oracle=False`.
   Note: a first draft that removed the nesting tuples BEFORE the base fact stayed green under the sabotage (the cycles were already
   gone); the order matters and is pinned.
3. **lookup_reverse test.** `::test_userset_lookup_reverse_on_a_data_cycle` now compares the graph's node KEYS to both set engines' `result_keys`.
   The one-id difference before the entry tuple is the reflexive self userset `page:o#view` (set engine) vs nothing (graph). RAN on a
   NON-recursive `view: entry and ok` with the same tuples: the same difference, so it is OLDER behaviour, unrelated to TK-312; the test allows
   it only for the pre-entry state. Sabotage (graph `lookup_reverse` drops one subject): RED.
4. **Read-path guard documented.** Dated note in `docs/specs/graph-boolean-ivm-spec.md` §5 (write-side evaluator raises; the read path
   `WildcardIndex._derived_read_eval` returns False on a revisit = least fixpoint) and a paragraph in `docs/spec-deviations.md` 2026-12-08 TK-312.
5. **Coordinator items.** (1) `formal/verify.sh` belongs in the TK-312 commit: floors regenerated (`doc_counts --generate`): MIN_CONF_ALL 1252,
   MIN_CONF_REST 1102, MIN_TESTS_ALL 4633 (the increase over the verifier's figure is this round's added tests; the tree showed no TK-324 tests at
   measure time). `claim_rot --generate` re-pinned `bulk_build` (BODY CHANGED; the CORRESPONDENCE.md rows 1144 and 2157 describe the fanout cap and
   the Phase-B mirror, still true). `anchor_check` 876/876. (2) Tile timing is NOT measured here; owed to the coordinator before relying on the phased gate.

## Fix round 2 (2026-12-08, claude-sonnet-5-5), answering `docs/tk-312-verify-2026-12-08.md` round 2

All RAN first-hand with the repo conda env; notes in `.scratch/2026-12-08b/TK-312-fix-r2.md` (not the record).

- **CORRECTION to round 1, item 3 (dated 2026-12-08).** Round 1 said the pre-entry difference (graph `set()` vs set engine `{('page','a','view')}`)
  was "OLDER behaviour, unrelated to TK-312". That divergence does not exist: `tests/test_tk312_scc_cascade.py::_graph_lookup_reverse_keys` built the
  graph's keys from `res.node_ids` only and dropped `res.implicit_keys` (`zanzibar.graphindex.wildcard` `LookupResult.implicit_keys`), where the
  reflexive self userset arrives. The helper produced the difference. This round supersedes round 1's remark.
- **R2-1 test.** The helper now returns node keys plus `res.implicit_keys` and asserts `res.excluded_node_ids` and `res.implicit_excluded_keys`
  are empty. `::test_userset_lookup_reverse_on_a_data_cycle` has no pre-entry exception: graph keys equal both set engines' `result_keys` in both
  states (pre-entry `{('page', o, 'view')}`). Docstring rewritten. Sabotage (`| set(res.implicit_keys)` removed from the helper): RED,
  `assert set() == {('page', 'a', 'view')}`; restored, 18 passed (rc 0).
- **Nit.** `::test_bulk_build_refuses_a_recursive_schema_called_directly` docstring now says the sabotage changed the condition to
  `compiled.sccs and False` (as round 1 item 1 states), not that the block was deleted.
- **Coordinator, unchanged**: time the Confluence-heavy tiles, full `verify.sh` gate and fuzz sweep; commit `formal/verify.sh`,
  `formal/FINAL_REVIEW.md`, `formal/correspondence_anchor_pin.txt` with TK-312; re-run `doc_counts --check` if TK-324 adds tests. Test count unchanged
  by this round (no test added or removed).

## Fix round 3 (2026-12-08, claude-sonnet-5-5), answering `docs/tk-312-verify-2026-12-08.md` round 3 and the red full gate

Provenance: every row is READ first-hand (test body, then the shape's parse result through `parse_openfga_schema`), not taken from the gate
log. No product behaviour was changed except two message strings (below). Logs: `.scratch/2026-12-08b/r2/`.

**R3-1 (verifier, test gap).** `tests/test_tk312_scc_cascade.py::test_lookup_reverse_on_a_recursive_chain_keeps_userset_members` (the probe's chain
world, graph keys == both set engines' on a, b, c, and `page:b#entry`, `page:c#entry` asserted present) and
`::test_sabotage_seen_keyed_on_type_only_loses_userset_members` (a permanent pin: with `_seen` matching on `(relation, o_type)` the comparison must
find `('a', [], [('page','b','entry'), ('page','c','entry')])`). Sabotage, product-level (plugin `.scratch/2026-12-08b/r2/sab_seen.py`, `-p sab_seen`):
the chain test is RED, `Extra items in the left set: ('page', 'b', 'entry') ('page', 'c', 'entry')`, 1 failed; honest tree green.

### Classification of every red test of the full gate

Rule applied: a test is a FLIP when the shape it pinned as refused is POSITIVE derived recursion (no negative edge in the cycle), which TK-312
lifts by design; it is a REGRESSION when the shape has a negative edge or is refused by `_validate_ast_consistency`. Every shape below was
re-parsed on this tree; no test was a regression.

| test id | verdict | evidence | change |
|---|---|---|---|
| `formal/conformance/test_graphadmission_scope_pin.py::test_schema_probe_outcome_still_holds[strat/derived-cycle]` | FLIP (probe schema `a: ([user] but not x) or a from parent` is positive recursion, the `but not` subtracts `x`) | now ADMITTED | probe in `graphadmission_scope_probes.py` replaced by a cycle THROUGH a subtrahend (`a: [user] but not a from parent`), recorded `SchemaError` (parse-time `_validate_stratified_negation`; `_stratify`'s `CyclicDerivedDependency` is reachable only from a hand-built AST); `strat` row evidence and note, and the literal-output docstring line, updated. Sabotage: parse-time check no-op -> RED `parse_openfga_schema now gives CyclicDerivedDependency, recorded SchemaError` |
| `tests/test_boolean_compile.py::test_derived_dependency_cycle_is_compile_error` | FLIP (`([user] or viewer from parent) but not blocked`) | DID NOT RAISE | renamed `..._cycle_through_negation_is_compile_error` over a negative cycle (`recursion through negation`), plus new positive pin `test_positive_derived_recursion_compiles_into_a_scc` (one SCC `{doc#viewer}`). Sabotage: red under `sab_nostrat` |
| `tests/test_tk126_ttu_target_name_collision.py::test_boolean_recursion_neighbours_stay_a_cycle_refusal[B_multi]` | FLIP: `viewer: reader but not banned`, `reader: [user] or viewer from parent`, `parent: [folder, doc]`; the loop viewer -> reader -> viewer runs through the BASE of the `but not`, `banned` is not in the loop | `parse_openfga_schema` ADMITTED | `B_multi` and `D_self` MOVED into `SERVED`, so they now run through every positive section (compile, 4-way ParityEngine walk, six construction paths vs the oracle, lookup surfaces) with scripts that exercise a doc -> doc parent chain and a data cycle; `build_index` bulk expectation is `incremental` for a schema with `compiled.sccs` (by design). The refusal test became `test_boolean_recursion_through_negation_stays_a_cycle_refusal` over `B_multi_neg` / `D_self_neg` (the recursion moved under the `but not`), asserting parse-time `SchemaError` and `CyclicDerivedDependency` from `compile_ruleset` on the unchecked AST |
| `...::test_boolean_recursion_neighbours_stay_a_cycle_refusal[D_self]` | FLIP (`([user] or viewer from parent) but not banned`) | ADMITTED | as above |
| `tests/test_parity_engine.py::test_parity_grid_has_no_leaf_targets_when_leaf_families_is_empty` | FLIP of its INSTRUMENT, intent kept: it needed ANY graph-refused schema to exercise the 3-way degrade; its positive derived cycle is now served | `assert pe3.graph is None` failed | degrading schema is now `tests/test_blind_audit_regressions.py::_CYCLIC_SET_SCHEMA` (wildcard userset over a derived relation, `UnsupportedByGraphIndex`, as that module's X7 test already uses); asserts the drop reason too |
| `tests/test_tk123_no_internal_refs.py::test_runtime_strings_carry_no_internal_refs` | PRODUCT message fix (not a flip) | two `I9` strings in `DeltaProcessor._audit_scc` | the `I9: ` prefix and the "per-key I9" wording removed from the `InvariantViolation` text; the only assertion on that text is `tests/test_tk312_scc_solve.py`, which matches the phrase 'least fixpoint'; that phrase is still in the new message, so it still passes (verifier, 2026-12-08; earlier "nothing asserts" was loose) |
| `tests/test_userdocs_examples.py::test_page_examples_run[explanation/boolean-operators.md]`, `[explanation/semantics-vs-openfga.md]`, `[reference/schema-language.md]`, `[how-to/rewrite-refused-shape.md]`, `[how-to/errors.md]`, `::test_all_pages_in_one_shared_directory` | FLIP (every page showed `([user] or viewer from parent) but not blocked` / `member: [user, group#member] but not banned` as `CyclicDerivedDependency`) | examples print `accepted` / `False` | pages rewritten to the new truth: positive recursion accepted (a worked Store example with a block at a middle folder in `boolean-operators.md`), recursion through the subtrahend refused with `SchemaError` (`recursion through negation`), `CyclicDerivedDependency` documented as the hand-built-AST refusal; link anchor `#recursion-through-a-but-not-subtrahend`; also `two-backends.md`, `patterns.md`, `port-openfga.md`, `reference/exceptions.md`, `reference/api/schema.md` and the README strata bullet |

Sabotage lines (RAN, 2026-12-08): `sab_nostrat` (parser check a no-op) and `sab_nostrat2` (`_stratify` swallows its refusal), the negation test red under
both, literal in its docstring; `sab_seen` as above. Handoff lint: `scripts/handoff_lint.py` clean after removing the quoted test counts from
`docs/tk-312-verify-2026-12-08.md` and this file.

Owed to the coordinator: this round ADDS tests (floors are `-ge`, so nothing red), so `formal.conformance.doc_counts --generate` / `--check` must be re-run
before the gate (the generated block in `formal/FINAL_REVIEW.md` is stale), and the Confluence-heavy tile timing, full gate and fuzz sweep stay owed.

## Fix round 4 (2026-12-08, claude-sonnet-5-5), answering R3R2-1 and the handoff lint

Coordinator's call, recorded PROVISIONAL: recursive schemas stay OUT of the Lean leaf-rule corpus (the Lean model has no SCC cascade); `formal/CORRESPONDENCE.md` section 7.1 records the gap.
- **R3R2-1 (READ, fixed).** `tests/test_tk126_ttu_target_name_collision.py::RECURSIVE_SERVED` (`B_multi`, `D_self`). `formal/conformance/test_conformance_leaf_rules.py::test_tk126_copies_match_their_source` computes the SERVED entries whose compiled RuleSet has non-empty `sccs`, asserts they equal `RECURSIVE_SERVED`, and asserts `corpus.py::TK126_SERVED_SCHEMAS` equals SERVED minus them. Sabotage RAN, both red, restored: adding `'B'` to `RECURSIVE_SERVED` gave `assert {'B_multi', 'D_self'} == {'B', 'B_multi', 'D_self'}`; dropping `"B"` from the corpus copy gave `assert {'C': ...} == {'B': ...}`.
- **Lint (READ).** `docs/tk-312-verify-2026-12-08.md` "Fix round 3 review 1": the bare test count was already absent from the tree; a dated bracketed note was added. `scripts/handoff_lint.py` rc 0, "clean (15 checks)".
- **Counts.** `doc_counts --generate` rc 0 (ratcheted `MIN_TESTS_ALL` 4633 -> 4646), `--check` rc 0.
- Owed to the coordinator: full gate and fuzz sweep (not run here); nothing committed.

## Fix round 5 (2026-12-09, claude-sonnet-5-5), answering the red full gate (claim-rot pin, `test_tk126_new_detector_control`)

Coordinator's task text; both calls PROVISIONAL (agent's own).

- **Claim-rot (READ).** 63be586 changed the body of `formal/conformance/test_graphadmission_scope_pin.py::GRAPHADMISSION_SCOPE` (`strat` evidence now `src/zanzibar/schema/parser.py::_validate_stratified_negation`, note reworded). The claim it anchors, `formal/CORRESPONDENCE.md` line 184 ("the other twelve are refused by Python or shadowed by a `W4Fragment` field"), is STILL TRUE: the dict still has 14 fields, 13 `LOUD` and one `MIXED` (`storeValid`), and `strat` stays `LOUD` (a cycle through a `but not` subtrahend is still refused). No claim text changed. The "class-shell" failure, `tests/test_claim_rot_gate.py::test_B_class_is_pinned_at_its_shell`, was collateral: it expects exactly one discrepancy (`models.py::Edge`) and saw two; `src/zanzibar/graphindex/models.py` is untouched by 63be586. Regenerated with `python formal/conformance/claim_rot.py --generate`.
- **`test_tk126_new_detector_control` (READ + probe).** `tests/test_hypothesis.py::_is_tk126_new` is the PRE-TK126 name test: (1) an UNTAINTED relation holding a TTU whose target NAME is tainted somewhere, or (2) a compiled TTU Rule whose string subject predicate names a derived relation. For `B_multi` and `D_self` (`tests/test_tk126_ttu_target_name_collision.py`) both are False: probed, `compiled.sccs` is `((doc#reader, doc#viewer),)` / `((doc#viewer),)`, the TTU sits inside the tainted relation itself (branch 1 looks only at untainted containers), and no leaf Rule carries a derived subject predicate (branch 2). They were never refused by the name tests, only by `CyclicDerivedDependency` until TK-312, so they are not "newly served by TK126" and the detector does not miss a shape it owns. DECISION: the detector stays; the control now skips them. It derives the excluded set from `parse_openfga_schema(s).compiled.sccs` and asserts it EQUALS `RECURSIVE_SERVED`, so a new or mislabelled recursive schema is red rather than silently skipped.
- **Sabotage (RAN 2026-12-09).** (a) the derivation made empty (`if False`): `AssertionError: set()` / `assert set() == {'B_multi', 'D_self'}`. (b) detector made to flag nothing (both branches `False and ...`): `AssertionError: {'B': False, 'C': False, 'D': False, 'D_nested': False, ...}` at `assert got and all(got.values()), got` (the pre-existing instrument control still bites). Both restored.
- Nothing committed; no `verify.sh` run.

## Fix round 6 (2026-12-09, builder claude-sonnet-5-5; code uncommitted, gate not re-run)

Answers the round-5 UNSOUND verdict (`docs/tk-312-verify-2026-12-08.md`). Provenance: first-hand RAN unless marked.

- `formal/conformance/test_graphadmission_scope_pin.py::GRAPHADMISSION_SCOPE['strat']` is now MIXED, `shadowed_by: "computedOrDirect|directArmsBare"`. No single `W4Fragment` field covers every silent-half input, MEASURED with `w4_fragment_report`: a TTU loop (`a: ([user] but not x) or a from parent`) fails only `computedOrDirect`; a userset loop (`viewer: [user, doc#viewer] but not x`) fails only `directArmsBare`. REASONED in general: a cycle of derived relations needs a non-computed edge (an all-computed cycle is refused at parse, ASK-1), whose source is a derived relation with a from-clause or a `[T#p]` arm. The pin now accepts `a|b` and checks each probe against its own field.
- `formal/conformance/graphadmission_scope_probes.py`: probes `strat/positive-cycle-ttu` and `strat/positive-cycle-userset` (ADMITTED) put back beside the raising `strat/derived-cycle`; both in `SHADOWED`. Count pin now LOUD 12 / MIXED 2 / SILENT 0.
- `formal/correspondence_anchor_pin.txt` regenerated after that re-adjudication (1 anchor changed: `GRAPHADMISSION_SCOPE`); `claim_rot.py --check` rc 0.
- `formal/CORRESPONDENCE.md`: the "other twelve" sentence now names `strat` as shadowed, not refused; the §7.1 TK-312 entry no longer says `twoStrata` excludes the shape (it holds on both loops, because it counts only computed refs, not TTU targets); the reason is `computedOrDirect` / `directArmsBare`.
- `tests/test_hypothesis.py::test_tk126_new_detector_control` pins `_is_tk126_new(...) is False` on every recursive schema.
- Sabotage (literal): shadowed claim for the userset probe set to `computedOrDirect`: rc 1, `FAILED test_mixed_silent_half_is_shadowed_by_w4fragment[strat/positive-cycle-userset]`. Row reverted to LOUD: rc 1, 4 failed (`test_the_classification_ratio_is_the_finding`, `test_classification_agrees_with_its_probes[strat]`, both shadowed tests). Nit pin flipped to `is True`: rc 1. All restored; 71 passed in the pin module, 532 passed with `test_conformance_fragment.py`.
- NOT RUN: the full gate (lean phase is staled by the CORRESPONDENCE.md edit).

### Fix round 6, step 0: the coverage question (2026-12-09, claude-sonnet-5-5; RAN first-hand, probe `.scratch/2026-12-08b/r5/probe_cov.py`, log `probe_cov.log`)

Question: is EVERY admitted positive derived cycle outside `W4Fragment` through `computedOrDirect` or `directArmsBare`? Answer: yes; no overclaim found.

- **REASONED (general shape).** A derived cycle is a cycle among tainted relations (taint propagates along computed, TTU and userset dependencies, so every member is tainted; MEASURED: an untainted-looking `r: [doc#a]` on the loop is tainted and still fails `directArmsBare`). A cycle of computed refs alone is refused at parse time (ASK-1), so it holds an edge of another kind, and that edge sits in a tainted relation: a TTU (`x from p`) fails `computedOrDirect`, a stored userset `[T#p]` fails `directArmsBare`. A cycle through `and` / `but not` changes neither fact.
- **Hand probes (MEASURED, `w4_fragment_report(...).failures`):** userset-only `viewer: [user, doc#viewer] but not x` -> `directArmsBare`; `and` only `a: [user] and (a from parent)` -> `computedOrDirect`; TTU only `a: ([user] but not x) or a from parent` -> `computedOrDirect`; userset through a second relation `r: [doc#a]`, `a: r but not x` -> `directArmsBare`, `computedOnlyOperands`, `noUnionDirects`; same with `a: [user] and r` -> same three; a cross-type userset loop `a: [user, folder#b]` / `b: [user, doc#a]` is refused (SchemaError), not admitted.
- **Random sweep (MEASURED, seed 7, 30000 schemas of 1-3 relations over `[user]`, `[user, doc#r]`, `r`, `r from parent`, wildcards, nested `or`/`and`/`but not`):** 15659 admitted, 5523 with a non-empty `compiled.sccs`; first failing field `computedOrDirect` 3097, `directArmsBare` 2426; **in_fragment=True on 0**. Multi-relation SCCs are inside that sweep. The Confluence/Jira fixtures contain no positive derived cycle (UNVERIFIED beyond that they are not in `sccs`-bearing probes; the sweep, not the fixture, is the evidence).
- Not covered: relations on several types with `parent: [folder]`-style cross-type TTU loops beyond the two-type hand probe; REASONED to fall under the same argument.

- Round 6 verification (2026-12-09, RAN): scope pin 71 passed; `tests/test_claim_rot_gate.py` 42 passed; `tests/test_hypothesis.py` 41 passed; `tests/test_tk126_ttu_target_name_collision.py` 58 passed; `claim_rot.py --check` rc 0; `handoff_lint` clean (15 checks). `doc_counts --check` was rc 1 (stale for the two probes added in round 6), so `--generate` ran (MIN_CONF_ALL 1252 -> 1264, MIN_CONF_REST 1102 -> 1114; `formal/FINAL_REVIEW.md`, `formal/verify.sh`), then `--check` rc 0. Sabotage, `strat` put back to LOUD (`.scratch/2026-12-08b/r5/sab.log`): rc 1, `4 failed, 67 passed`, incl. `AssertionError: strat is LOUD but these probes are ADMITTED: ['strat/positive-cycle-ttu', 'strat/positive-cycle-userset']`; file restored, sha256 equal. Full gate not run.

## Fix round 7 (2026-12-09, claude-sonnet-5-5): the red lean step 4h (ruff B023, F401)

Provenance: first-hand READ of the code, then `scripts/lint_gate.py` re-run (clean).

- B023 at `src/zanzibar/graphindex/processor.py::DeltaProcessor._scc_snapshot`: the inner
  `keyed` closure read the loop variable `nodes`. It is defined and called (three calls)
  inside the same loop iteration, never stored, returned or deferred, so it was BENIGN (no
  wrong set was ever used; no failing test is possible). `nodes` is now bound as a default
  argument so the lint is honest. No `# noqa`.
- F401: removed the unused `CyclicDerivedDependency` import from
  `tests/test_tk116_oracle_only_setengine.py` (other mentions are a docstring and a regex
  string), and the unused `import zanzibar.schema.boolean as boolean` from
  `tests/test_tk312_scc_cascade.py` and `tests/test_tk312_scc_solve.py` (no `boolean.` use).
- Re-ran: `scripts/lint_gate.py` exit 0 (ruff + mypy clean); the four named test modules pass.
  Not committed; `verify.sh` not run.
