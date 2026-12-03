# Atlassian-like app on this library: triage of a downstream to-do list (2026-12-03)

**Status: ACTIVE-PLAN** (docs/README.md §3). Written 2026-12-03 by a read-only auditor
(session 2026-12-03a). Nothing in the repo other than this file was changed.

**Provenance labels.** READ = first-hand read of the file/symbol named. RAN = executed by the
auditor on this tree (conda env python, `PYTHONPATH=src`, `-I`) on 2026-12-03. REASONED = inference,
not checked against a run. UNVERIFIED = not checked. Line numbers are dated 2026-12-03 and rot.
Board states are from `context-engine task show` on 2026-12-03.

**Scope column.** IN = belongs in this library. APP = belongs in the downstream app.
BOTH = the library owes a hook, the app owes the body.

## Correction 2026-12-03: deny-propagation encodings

RAN 2026-12-03 (`/tmp/aud2/p.py`, `q.py`; conda env python, `PYTHONPATH=src`, `-I`; the four-user
tree: space s, p1 restricted {alice,bob}, p2 child of p1 restricted {bob,carol}, p3 child of p2
unrestricted; all four users are space viewers; expected view: p1 {alice,bob}, p2 {bob}, p3 {bob}).
Answers read per backend through `tests/parity.py::ParityEngine` sides (graph, `set:py`,
`set:roaring`) and `ParityEngine._oracle()`. Restricted pages store `restricted: [user:*]` plus `allowed`.

| candidate | graph accepts | set engine accepts | `w4_fragment_report` | answers p1 / p2 / p3 | = expected |
|---|---|---|---|---|---|
| A `blocked: (restricted but not allowed) or blocked from parent`; `view: space_view but not blocked` | NO: `CyclicDerivedDependency` "derived relations form a dependency cycle: [('page', 'blocked')]" (message: "recursion through a relation that uses `and` / `but not`"; "the exclusion then applies only at the object queried, not at every level") | yes | in_fragment=False, failures `computedOrDirect`, `computedOnlyOperands` | set:py, set:roaring, oracle all ab / b / b (no graph side) | set engine + oracle yes; graph unavailable |
| B split: `local_block: restricted but not allowed`; `blocked: local_block or blocked from parent`; `view: space_view but not blocked` | NO: same `CyclicDerivedDependency` on `('page','blocked')` (blocked is tainted via local_block, so still a boolean cycle) | yes | False, failures `computedOrDirect`, `computedOnlyOperands`, `twoStrata` | set:py, set:roaring, oracle ab / b / b | set engine + oracle yes; graph unavailable |
| B2 control (the only graph-legal local form): `view: space_view but not local_block`, no recursion | yes | yes | True | graph, both set engines, oracle all ab / bc / abcd | NO (p2 gives carol, p3 gives everyone: the restriction is not inherited) |
| C pure-union with stored denials | see below | | | | |
| D literal: stored `no_access: [user, group#member]`; `inh_no: no_access or inh_no from parent`; `inh_acc: access or inh_acc from parent` (`access: [user, group#member] or viewer from space`); `view: inh_acc but not inh_no` | yes | yes | True (schema-only and with the store) | graph, set:py, set:roaring, oracle all ab / b / b, when the app writes no_access = complement of allowed (p1: carol,dave; p2: alice,dave) | yes |

**C (REASONED, backed by D's run).** A pure-union recursion needs the denial set stored as explicit
tuples. `denied: [user, user:*]` with `inh_denied: denied or inh_denied from parent` and
`view: space_view but not inh_denied` is D under another name (same fragment, same result). No variant
exists that needs no per-level difference AND no explicit complement: "restricted but not allowed" is a
difference, so it either runs inside the recursion (A/B: graph refuses) or runs in the app that writes
the complement tuples (C/D). A wildcard denial `user:*` at p cannot be narrowed by `allowed` without
`but not`, so the stored-denial form can only list the complement users.

**D vs per-ancestor intersection (REASONED, plus the one run above).** `inh_no` at page P is the union
of no_access over all ancestors-or-self, and `inh_acc but not inh_no` removes every user denied at any
ancestor, so the result is (space/ancestor access) minus the union of per-ancestor denials. If no_access(A)
= Users minus allowed(A) for every restricted A, then the union of denials = Users minus the intersection
of allowed sets, which IS per-ancestor intersection. It holds only while the app maintains that
complement: a user added to the space later has no no_access tuple at p1/p2 and so can view them (fails
open); adding to `allowed` must delete the no_access tuple; removing from `allowed` must write one;
group members come and go, so a `group#member` allowed set cannot be complemented with tuples at all
without expanding it per user. If the app writes only an explicit deny list (not the complement), D is a
deny-list model, not Confluence's allow-list model.

Corrections to the earlier probe table: none of A/B changes its rows. A/B are SetEngine-only (SetEngine
ignores the stratification check; `ParityEngine` degrades to 3-way with `graph_drop_reason` set). The
earlier line "the in-fragment encoding is D (plain inherited relation then one operator)" is a different
D (it applies the restriction only at the queried page, cf. B2 above); this section's D is the owner's
literal no_access/inh_no reading.

## Probe: the Confluence view rule (RAN 2026-12-03, `/tmp/aud/try.py`, `try2.py`)

| schema variant | parses (graph) | SetEngine | Store (graph) | `w4_fragment_report` | warning |
|---|---|---|---|---|---|
| `view: (space_view or view from parent) and (unrestricted or restricted_viewer)` | **REFUSED**: `CyclicDerivedDependency` "derived relations form a dependency cycle: [('page','view')]" | not reached via the parse call | refused | n/a | n/a |
| same, with `but not (restricted but not restricted_viewer)` | **REFUSED**, same error | n/a | refused | n/a | n/a |
| flat: `view: space_view and (unrestricted or restricted_viewer)` | ok | ok | ok | `in_fragment=True` | none |
| plain recursion then operator: `inherited: space_view or inherited from parent` + `view: inherited and (unrestricted or restricted_viewer)` | ok | ok | ok | `in_fragment=True` | none |
| TK-126 B/C style: `space#viewer` boolean, `page#viewer: extra or viewer from space` | ok | ok | ok | `in_fragment=False`, failures `('computedOrDirect',)` | **none** |
| `view: viewer from space and (unrestricted or restricted_viewer)` (TTU as a direct `and` operand) | ok | ok | ok | `in_fragment=False`, failures `('computedOrDirect',)` | **none** |

The refusal message itself says "`SetEngine` on its own accepts it" and advises "recurse on a plain relation
and apply the operator on top" (READ, `src/zanzibar/schema/parser.py` cycle refusal, text printed by the run).
Consequence (REASONED): TRUE per-ancestor intersection (every ancestor's restriction must admit the user)
cannot be written as `view from parent and ...`; the in-fragment encoding is D (a plain inherited
relation, then one operator on top), which applies the restriction only at the page asked about, not at each ancestor.
An app that needs per-ancestor intersection must precompute the effective restriction into stored tuples
(app side) or accept the set engine only. This is the single most important correction to the list.

---

## Item 1. Stable resource ids: interner recycles ids; persisted never-reused int32 per object

- VERDICT: **PARTLY**. The set-engine claim is accurate; the framing leaves out that the graph side already has stable ids.
- Covering rows: none for a new id space. Related: TK-154 (closed; stale lookup ids refused, `StaleLookupIds`), TK-17 (HOLD, closed/deprecated; its text says no public surface returns interner ids).
- Evidence: READ `src/zanzibar/setengine/engine.py` (interner: `_free`, `_next`, line ~532-582 on 2026-12-03; `SetLookupResult` docstring: "the interner recycles int32 handles, so an id means nothing to another engine instance"). READ `LookupResult` (`graphindex/wildcard.py`): `node_ids` are `Node` row ids in this store, which `tests/test_postgres_ha.py::test_tk154_graph_node_ids_are_never_reused_on_postgresql` pins as never reused on PostgreSQL. CLAUDE.md "Set-engine ids are recycled int32 ... the `(type, name, predicate)` key is the stable surrogate".
- Scope: BOTH. The library has an explicit position (the key is the surrogate; ids are instance-local). A persisted app-assigned int space is app-side (map `(type,name)` to the app's own int). A library-side persisted id would conflict with that position and with DEC-2/decision-log "memory tracks live entities".

## Item 2. `lookup_bitmap(subject, object_type, relation)` -> serialized roaring; pg_roaringbitmap round-trip

- VERDICT: **ACCURATE as a statement of a missing feature** (no such API); the round-trip is UNVERIFIED.
- Covering rows: none.
- Evidence: READ `grep -rn "pg_roaring|roaringbitmap|serialize" src` finds only lock-serialization comments in `graphindex/core.py`; no bitmap export. `Store.lookup` returns `LookupResult` (node_ids set + markers + exclusions), not a bitmap. pyroaring is a hard dependency (CLAUDE.md "Deps"), so the serialization exists in the dependency; compatibility with pg_roaringbitmap is UNVERIFIED (portable roaring format is documented as cross-language; not run here).
- Scope: APP mostly. Needs item 1 first (ids must be stable and global). Markers/exclusions (wildcards, `but not`) mean a bare bitmap over-grants unless the exclusion bitmap travels with it (READ `SetLookupResult` docstring: "a marker sent without its exclusions over-grants").

## Item 3. Batch check

- VERDICT: **ACCURATE** (not present).
- Covering rows: none.
- Evidence: READ grep of `src`, `docs/`, `tasks/` for batch/bulk-check names (`check_many`, `batch_check`, `bulk_check`): zero API hits (only an unrelated TK-111 text). `Store.check` is single-decision (`src/zanzibar/store/_store.py::Store.check`).
- Scope: IN (small, a loop over the O(1) probe sharing one freshness test) or APP (a loop). Cheap either way; REASONED.

## Item 4. Opaque HTTP-safe token carrying store id (close TK-166); finish TK-111 so untokened check cannot serve a stale ALLOW

- VERDICT: **PARTLY / largely outdated.** TK-166 and TK-111 are both CLOSED, and the "stale ALLOW" half is no longer true for a stalled index.
- Covering rows: TK-166 (NEXT, **closed**: refuse a foreign-store token); TK-111 (NOW, **closed**; brief "read fail-open FIXED 2026-10-02b (stall marker)"); TK-121 (stall recovery, test `tests/test_tk121_stall_recovery.py`).
- Evidence:
  - READ `src/zanzibar/store/source.py::refuse_foreign_token` + `ForeignToken`: a token is a bare non-negative `int` (a `TupleLog` id, `validate_token`); on every tokened read one PK lookup refuses a token whose log row belongs to another store. So the token is HTTP-safe (an int) but is NOT opaque and does not carry the store id; the store is recovered by lookup. The list's "token carrying store id" is a design alternative to TK-166's chosen fix, not an open gap. Out of scope per decision-log: "cross-store tokens (X6 - store-local)".
  - READ `Store._fresh_enough`: `at_least is None` -> `return not self.index_stalled`. READ `Store.check`: an untokened read on a stalled index falls back to the set engine ("serve the set engine as fresh as this snapshot allows"). READ `Store._require_index_freshness`: untokened lookup on a stalled index raises `IndexStalled`. So CLAUDE.md is right and the list is wrong on a STALLED index.
  - What stays true (by design, READ the comment in `_fresh_enough`): an untokened read is documented as BOUNDED-stale while the async index merely lags (spec §2.5). A caller that needs read-your-writes passes the write's token. Under the sync schedule there is no lag. "No stale ALLOW" for an app means: always pass tokens, or run sync.
  - RESIDUAL in TK-111's own log: on async, a path-count overflow poison row stalls permanently; reads stay correct; recovery is TK-121 (closed).
- Scope: IN (done). A signed/opaque wrapper for HTTP is APP (encode the int plus store id at the sidecar).

## Item 5. Lookup perf: "set-engine lookup re-runs check with a fresh memo per candidate (91.4%)", "lookup builds full ORM rows (32.7%)"

- VERDICT: **ACCURATE** (both figures are real, but they are round-6 profile numbers from 2026-08-17, on benchmark schemas, and the audit warns against landing from them).
- Covering rows: TK-228 (LATER, open; alias R6-1; the 91.4% row, titled exactly as quoted); TK-231 (SOMEDAY, open; alias R6-5; the 32.7% / 22,410 ORM rows row, graph `lookup_reachable`/`lookup_reverse`). Also TK-230 (SOMEDAY, boolean graph lookup residue full-scan, 30.1%).
- Evidence: READ `docs/perf-round6-audit-2026-08.md` line 71 (R6-1: "74.1 `check` calls per `lookup`, 91.4% of lookup wall time ... lookup degrades 2.5x from scale 400->1600") and line 69 (R6-5: "22,410 ORM rows built (32.7% of profiled time)"). Both row bodies carry the trap that 91.4% proves `check` DOMINATES, not that sharing eliminates; the naive shared memo was REFUTED by counterexample. Note the 32.7% is the GRAPH lookup, the 91.4% is the SET-ENGINE lookup; the list conflates neither, but a reader should not add them.
- Scope: IN (perf of lookup), but CLAUDE.md says "perf is deprioritized"; TK-228 requires a motivating measurement on the new workload before landing (docs/perf-next-round.md reopening rule). Item 6's fixture would be that measurement.

## Item 6. Realistic benchmark fixture (1k users, nested groups, ~1M issues, hundreds of k pages with restrictions)

- VERDICT: **ACCURATE** that none exists at that shape; existing benchmarks are smaller and synthetic.
- Covering rows: none for the fixture. Existing infrastructure: `benchmarks/scale_bench.py` (real fixture schemas at increasing sizes, build/RSS/read throughput), `benchmarks/bulk_scale_bench.py` (graph via `build_index(bulk=True)` at 10^4-10^5 tuples), `benchmarks/fanout_cost_bench.py` (TK-150 write cost). READ headers 2026-12-03.
- Evidence: READ the three benchmark docstrings. A ~1M-issue graph closure is beyond the measured 10^5 range (REASONED); CLOSURE memory wall "~1M rows" for the ORM batch writer is documented in TK-159 and `docs/closure-fanout-cost-2026-10-14.md`.
- Scope: BOTH. The fixture generator is app-shaped (APP), the harness exists (IN). Cold rebuild is item 7.

## Item 7. Cold start: TK-17 bulk bitmap load; reconsider snapshot persistence (currently a non-goal)

- VERDICT: **PARTLY / WRONG on the row state.** TK-17 is CLOSED (deprecated), not an open lead. Snapshot persistence IS a recorded rejection.
- Covering rows: TK-17 (HOLD, **closed 2026-08-29b**: "CLOSED as already carried"; it was an UNVERIFIED lead A1 with no measurement; filing a new row with a measurement is what the repo's reopening rule asks); TK-265 (SOMEDAY, tuple-log compaction, mentions bootstrap-from-snapshot as a hook).
- Evidence: READ `tasks/TK-17-*.md` frontmatter `state: closed status: deprecated`. READ `docs/architecture/decision-log.md` line 34: "Bitmap snapshot persistence rejected (opaque, duplicates state)." Also DEC-9 (non-goals) lists "snapshot ('at exactly') reads", which is a DIFFERENT thing (read semantics), so the list's "currently a non-goal" is true only via the decision-log line, not DEC-9. Decision-log line ~104: "bootstrap-from-snapshot keeps builds independent of log length" refers to `build_index` (graph bulk bootstrap), not a set-engine bitmap dump.
- Scope: IN for the replay speed-up (the set engine rebuilds by replay on every open: `SetEngine.rebuild`). A snapshot would contradict a recorded design choice; REASONED that it needs an owner/decision call.

## Item 8. Bulk-merge write path for importing millions of tuples

- VERDICT: **ACCURATE**.
- Covering rows: TK-266 (SOMEDAY, open; alias SD-4; sketch `docs/architecture/bulk-merge-design.md`, "SKETCH, unbuilt ... revisit only on a concrete large-batch ingest need"). Related: TK-159 (SOMEDAY, Core bulk insert for the closure batch).
- Evidence: READ the design doc header: the shipped paths are incremental `advance_index` and from-empty `bulk_build`/`bulk_backfill`, the latter "REFUSES a non-empty store". An initial Atlassian import into an EMPTY store can already use `build_index(bulk=True)` (READ `src/zanzibar/store/build.py`, doc `p13-bulk-build-design.md` cited there); a merge into a populated store cannot.
- Scope: IN. The list's "concrete large-batch ingest need" is precisely the trigger the row names.

## Item 9. Churn cost: moving a large page subtree, big group membership change

- VERDICT: **ACCURATE** (no measurement of those two workloads; the general write cost is measured).
- Covering rows: none dedicated. Context: TK-159, TK-150 doc `docs/closure-fanout-cost-2026-10-14.md` (cost of ONE admitted write that makes N closure rows; ~4.6 KB RAM per closure row, memory wall ~1M rows); the `ZANZIBAR_MAX_CLOSURE_FANOUT` cap refuses a too-large single add (CLAUDE.md "Operational knobs").
- Evidence: READ benchmark headers and the doc's table columns. A subtree move is remove + add of one parent edge; its cost is the closure fan-out of the affected region (REASONED). The fan-out cap means a very large group join can be REFUSED, not just slow; an app must plan for `ClosureFanoutExceeded`.
- Scope: IN as a benchmark/doc deliverable; the schema-shape decisions are APP.

## Item 10. Reference Jira schema (global perms, project roles, permission schemes, issue security levels, nested groups, anon via `user:*`)

- VERDICT: **ACCURATE** that no Jira schema exists; **PARTLY** for the Confluence/Jira-adjacent side: `tests/fga_schemas/confluence.fga` (organization/space/page/project/ticket; `can_view: owner or can_view_pages from space`, no restrictions, no recursion, no booleans) and `gdrive.fga`, `github.fga` already exist as differential fixtures. READ 2026-12-03.
- Covering rows: none. READ `grep -rli "atlassian|jira|confluence"`: only that fixture name and unrelated Lean `RemoveConfluence` hits; no design doc for Atlassian.
- Evidence: anon via `user:*` is supported: bare `[T:*]` is standard OpenFGA and stays silent (READ `compiler.py::unproven_extensions` docstring). Nested groups (`group#member` recursion) are the library's core case. Object wildcards (`folder:*`) are an extension and warn.
- Scope: APP (schema design) with the library as the consumer; a worked example under `docs/` or `examples/` would be BOTH.

## Item 11. Reference Confluence schema; "confirm both backends accept recursive-parent + intersection"

- Existing: `tests/fga_schemas/confluence.fga` is a restriction-free sketch (READ), so the restricted-view rule is new work.
- VERDICT: **WRONG as phrased.** The direct form does NOT parse for the graph index (see Probe table, RAN 2026-12-03). The set engine accepts it; `Store` does not.
- Covering rows: none for a Confluence schema. The relevant limit is the derived-dependency-cycle refusal (CLAUDE.md: "derived-dependency cycles raise `ValueError`"; the error class is `CyclicDerivedDependency`); TK-126 (LATER, closed) is a different limit.
- Evidence: RAN `parse_openfga_schema` on `view: (space_view or view from parent) and (unrestricted or restricted_viewer)` -> `CyclicDerivedDependency ... [('page','view')]`. Accepted forms: flat intersection (C) and plain-recursion-then-operator (D), both `in_fragment=True`, both backends. `from parent` itself works when the target is a plain relation (D). The tupleset (`parent`) must be direct-only (CLAUDE.md, TK-106), which `parent: [page]` satisfies.
- Semantic caveat (REASONED): D applies the restriction at the asked page only. Real Confluence: an ancestor's view restriction narrows all descendants. That needs per-ancestor boolean evaluation inside a recursion, which the graph index refuses. Options: app materializes "effective restricted_viewer" tuples on restriction/move; or use the set engine only for this relation.
- Scope: APP for the schema; whether the library should lift the cycle refusal is a design call (a lift would be a Lean-scope change; TK-258 "remaining fragment leaves" / TK-133 are the nearest rows).

## Item 12. Differential harness vs Data Center answers

- VERDICT: **ACCURATE** (none; separate package).
- Covering rows: none. Reusable parts: the independent oracle `tests/oracle.py` and `tests/parity.py::ParityEngine` are tests, not shipped API.
- Scope: APP (needs Atlassian's answers). The library's contribution is only a stable way to run its oracle on a schema + tuple set; REASONED.

## Item 13. Sidecar HTTP/gRPC service (check, batch check, bitmap lookup, write, watch; readiness; 2+ replicas)

- VERDICT: **ACCURATE as a missing feature, but it contradicts a recorded owner decision for THIS repo.**
- Covering rows: TK-264 (a real service wrapper), **retired** by owner via ASK-4 -> DEC-17 (2026-11-21, ACCEPTED): "a recorded non-goal". TK-261 (SOMEDAY, open) is the multi-instance model, not the service.
- Evidence: READ `tasks/ASK-4-*.md` ("recommend retire: a recorded non-goal, no consumer"; answered DEC-17 "Okay to all of fables calls"). The store is "a plain callable API". Replicas tailing one log ARE built (`catch_up_evaluator`, `Store.catch_up`; READ CLAUDE.md "Concurrency", `tests/test_connectedstore_multi_instance.py`).
- Scope: APP. The ASK-4 premise was "no consumer"; an Atlassian app is now a consumer, so the owner may reopen, but that is the owner's call (REASONED), not an implied yes.

## Item 14. Agent pattern: agent session intersect acting user; audience-subset helper via `lookup_reverse` bitmaps

- VERDICT: **PARTLY** (`lookup_reverse` exists; the helper and bitmap output do not).
- Covering rows: none.
- Evidence: READ `Store.lookup_reverse` (`src/zanzibar/store/_store.py`, def ~line 1081-1089 on 2026-12-03), `SetEngine.lookup_reverse` (`engine.py` ~1922), `WildcardIndex.lookup_reverse` (`wildcard.py` ~1335). Intersection of two principals is two checks (AND in the app) or a boolean relation in the schema (`and` is supported; a schema can model `agent_session` as a subject whose access is `acting_user and agent_allowed`).
- Scope: APP (policy), small library helper optional.

## Item 15. Explain ("why can X see Y?") on expand (TK-155)

- VERDICT: **PARTLY.** TK-155 is CLOSED and delivered `Store.expand`; it returns members, not a derivation path.
- Covering rows: TK-155 (NOW, **closed**; "Store.expand: Zanzibar Expand on the composed store, returning keys"). Explanation/proof-path: none.
- Evidence: READ `Store.expand` (`_store.py` ~1127-1133) and `SetEngine.expand` (`engine.py` ~1702); TK-155 text: returns a `MemberSet` reading "pos + stars - neg". Expand answers "who", not "through which edges". A why-path is a new feature (REASONED).
- Scope: BOTH. A path-returning explain is IN only if the owner wants it; a UI is APP.

## Item 16. Port only after profiling

- VERDICT: **ACCURATE as advice**; consistent with the repo's rule ("every item still needs a motivating measurement", `docs/perf-next-round.md`; CLAUDE.md "perf is deprioritized"). No row; this is a process statement. Scope: n/a.

## Item 17. Run Jira/Confluence schemas through `zcli mode="fragment"`

- VERDICT: **PARTLY.** The mode exists, but the Python twin is the operator-facing tool and needs no Lean toolchain.
- Covering rows: none needed. TK-288 (LATER, open) is **stale**: it says zcli has "exactly three modes (spec / graph / graph-state)" and proposes a "fourth mode", but `Cli.lean` already lists five.
- Evidence: READ `formal/lean/ZanzibarProofs/Cli.lean` lines 18, 87, 102, 115: modes `"spec" | "graph" | "graph-state" | "fragment" | "leaf-rules"`; `formal/conformance/runner.py::FRAGMENT_KEYS` parses fragment output. RAN `zanzibar.schema.w4_fragment_report(schema)` returns `in_fragment` and `failures` per schema in-process (Probe table). `reports.py` states it is differential-pinned to `zcli mode="fragment"` by `formal/conformance/test_conformance_fragment.py`. The `zcli` binary needs a `lake build zcli` (Lean toolchain in `~/.elan/bin`), so an app should call the Python report.
- Scope: APP uses the Python report. TK-288 should be corrected or closed by the board owner (flag only).

## Item 18. Out-of-fragment schemas fail/log loudly in production; per-schema conscious choice

- VERDICT: **ACCURATE as a gap.** Today nothing warns for most out-of-fragment shapes.
- Covering rows: none for a warning. ASK-2 (answered; keeps the wildcard extensions, with the warning). TK-133 / TK-306 / TK-251 are proof-widening, not warning rows.
- Evidence: READ `compiler.py::UnprovenExtensionWarning` and `unproven_extensions`: it fires ONLY for three features: wildcard usersets `[T:*#p]`, star tuplesets, and object wildcards. RAN: the TK-126 B/C style schema and the `viewer from space and ...` schema are `in_fragment=False` yet raise NO warning in `parse_openfga_schema`, `SetEngine`, or `Store`. READ `reports.py` header: `w4_fragment_report` "REPORTS scope and changes no behaviour: nothing calls it on a write path."
- Scope: BOTH. The check is one call (`w4_fragment_report(...).in_fragment`) at app startup, APP side today; a library-level opt-in strict mode would be IN and is a design call (it narrows nothing, only warns).

## Item 19. Differential tests for read surfaces on real schemas + imported tuples (lookup and lookup_reverse)

- VERDICT: **PARTLY.** The machinery exists on fixture schemas; it is not run on app schemas.
- Covering rows: TK-142 (closed), TK-148 (NEXT, open: forward `SetEngine.lookup` exclusion drop caught only by scripted pins), TK-145 (LATER, open: `TestLookupSurfaceMachine` catches a `lookup_reverse` exclusion drop in ~half of ci runs), TK-305 (NEXT, open: lookup-filter asymmetry notes).
- Evidence: READ `tests/test_lookup_oracle.py` (45 test functions on 2026-12-03; module docstring: brute-force oracle reference for `lookup` / `lookup_reverse` / `expand` over BOTH backends, seeded random adds AND removals), `tests/test_lookup_hypothesis.py`, `tests/test_tk139_lookup_reverse_exclusions.py`, `tests/test_tk156_lookup_filter.py`, `tests/test_tk154_stale_lookup_ids.py`.
- Scope: IN for the harness (parametrizable by schema); running it on the app's schemas is APP.

## Item 20. Multi-instance consistency test: two replicas tailing one log, randomized writes, tokened reads, no stale ALLOW after revoke

- VERDICT: **PARTLY.** Deterministic cross-instance tests exist; a randomized revoke-then-tokened-read stress does not.
- Covering rows: TK-261 (SOMEDAY, open; TLA+ concurrency layer, formal not test), TK-160 (LATER, flaky observer in the PG lock test), TK-79-era `tests/test_tk79_outbox_replica.py`.
- Evidence: READ `tests/test_connectedstore_multi_instance.py` (13 tests on 2026-12-03, e.g. `test_cross_instance_token_read`, `test_stale_read_bogus_future_token`, `test_tail_parity`, `test_concurrent_multi_instance_writers_converge`); `tests/test_postgres_ha.py` (17 tests, e.g. `test_read_your_writes_across_two_instances`, `test_stale_read_on_an_unreachable_token`, `test_log_gap_finds_a_row_committed_out_of_id_order`; skipped without `ZANZIBAR_TEST_DSN`, a hard error under `ZANZIBAR_PG_REQUIRED=1`). A grep for `random|hypothesis|seed` in the three multi-instance files found only the `-p no:randomly` note, so none is randomized (RAN grep). No test asserts "no stale ALLOW after revoke across instances" with randomization.
- Scope: IN.

## Item 21. Data Center differential as main correctness evidence; proofs for core only

- VERDICT: **ACCURATE as a stance, and consistent with the repo.** The repo already treats differential evidence as the net outside the proved fragment (`reports.py` header: "its correctness rests on the differential net (matrix, oracle, conformance), not on a theorem"). The oracle (`tests/oracle.py`) is the referee between the two backends; the repo's "equivalence" goal is graph == set engine, not == Atlassian.
- Covering rows: none. Scope: APP (the Data Center side).

---

## Gaps

### G1. "Read paths (lookup, lookup_reverse, expand) not modelled in Lean; 'model the read surfaces in Lean' still open"
- VERDICT: **ACCURATE.** TK-262 (SOMEDAY, open; alias P19), "model the read surfaces (`lookup` / `lookup_reverse` / `expand`) in Lean". READ `tasks/TK-262`. Check surface is proved; lookups are pinned by `tests/test_lookup_oracle.py` only. Scope: IN.

### G2. "Python pinned not proved (README says so)"
- VERDICT: **ACCURATE.** CLAUDE.md: "The Lean proofs verify algorithm-twins of the Python"; TK-310 (SOMEDAY, open) "Python-to-Lean code pins ... as the route to a proven-equivalent G-1"; DEC-23 "G1 is an attempt". README wording UNVERIFIED (not opened). Scope: IN.

### G3. "Graph index proved only in a fragment; Confluence page model = from parent over boolean relation = TK-126 B/C shape, served but outside W4Fragment; widening is TK-133 (SOMEDAY, XL)"
- VERDICT: **PARTLY.** TK-133 is SOMEDAY, open, XL-described: ACCURATE; TK-126 B/C served-but-outside-`W4Fragment` (field `term`): ACCURATE per the row text. But the Confluence recursion `view from parent` over the SAME boolean relation is not the TK-126 B/C shape: it is refused outright (Probe table, `CyclicDerivedDependency`). TK-126 B/C are TTUs to a boolean NAME defined on ANOTHER type. My RAN F-variant came back with failure `computedOrDirect`, not `term`, so which Lean field a given app schema trips must be read from `w4_fragment_report`, not assumed. TK-126 itself is closed (LATER).

### G4. "Schemas outside fragment accepted without warning ('scope pin measures 7 of 10 fields SILENT')"
- VERDICT: **ACCURATE.** READ `src/zanzibar/schema/reports.py` header: "Seven of its ten fields are SILENT in the backends (`formal/conformance/test_w4fragment_scope_pin.py::W4FRAGMENT_SCOPE`)". TK-288 text: "LOUD 0 / MIXED 3 / SILENT 7". RAN: two out-of-fragment schemas produced zero warnings. See Item 18. `docs/goal-census-2026-09-22.md:219` repeats it.

### G5. "Concurrency / multi-instance unmodelled (TLA+ phase never started)"
- VERDICT: **ACCURATE.** TK-261 (SOMEDAY, open; alias P18) "the concurrency / multi-instance layer -- the never-started TLA+ phase". Concurrency is covered by tests only (`tests/test_postgres_ha.py`, `tests/test_connectedstore_multi_instance.py`).

### G6. "Residue.version has no formal model"
- VERDICT: **ACCURATE.** TK-11 (SOMEDAY, open): "Residue.version (I7) is modelled by nothing formal". Related TK-50 (HOLD, `_bumped` residue-version channel with no Lean model). READ `src/zanzibar/graphindex/models.py::Residue`, `processor.py::DeltaProcessor._store_residue`, `invariants.py::_check_residue_rows`.

---

## Surprises (claims that are wrong or stale)

1. Item 11 / G3: recursive `view from parent` over a boolean relation is REFUSED by the graph index (and so `Store`); only `SetEngine` alone accepts it. RAN.
2. Item 4: TK-111 and TK-166 are both CLOSED; an untokened `check` on a stalled index falls back to the set engine and untokened lookups raise `IndexStalled`; the token is a bare int, deliberately store-local, with foreign tokens refused by lookup.
3. Item 7: TK-17 is closed/deprecated; snapshot persistence is rejected in `decision-log.md`, not in DEC-9.
4. Item 13: a service wrapper (TK-264) was retired by the owner as a recorded non-goal (DEC-17); reopening is the owner's call.
5. Item 17: zcli already has `mode="fragment"`; TK-288 is stale in claiming three modes.
6. Item 18: `UnprovenExtensionWarning` covers only the three wildcard extensions; out-of-fragment boolean/TTU shapes are silent.

## Open calls

- Per-ancestor intersection for Confluence: precompute effective restrictions in the app (cheap, unproven), or ask the owner to lift the derived-cycle refusal (a Lean-scope change; big)? Not settled here.
- Whether an opt-in strict mode (warn or raise when `w4_fragment_report(...).in_fragment` is False) belongs in the library; costs a behaviour surface, narrows nothing.
- Whether the owner reopens the retired service-wrapper non-goal now that a consumer exists (DEC-17 was "no consumer").
- Whether a persisted never-reused id is a library feature (contradicts the "key is the surrogate" position) or app-side.
