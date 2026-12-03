# Verification of docs/atlassian-integration-triage-2026-12-03.md (2026-12-03)

**Status: ACTIVE-PLAN** (docs/README.md §3). Independent verifier, session 2026-12-03a; did not write the
triage. Labels: READ = file/symbol read first-hand; RAN = executed on this tree (conda env python, `-I`,
`PYTHONPATH=src`, scripts `/tmp/ver3/*.py`); REASONED = inference. Line numbers rot.

## Part 1: claims re-checked

| id | claim | verdict | evidence |
|---|---|---|---|
| a | `view: (space_view or view from parent) and (unrestricted or restricted_viewer)` refused by graph, SetEngine accepts | CONFIRMED (RAN `/tmp/ver3/a.py`) | `parse_openfga_schema` -> `CyclicDerivedDependency: derived relations form a dependency cycle: [('page', 'view')]`; `SetEngine(session,'x',schema)` constructs. (The triage's table says SetEngine "not reached via the parse call"; it does accept.) |
| b | `UnprovenExtensionWarning` only for wildcard extensions; boolean-TTU-target schema warns nowhere; nothing calls `w4_fragment_report` on construction | CONFIRMED (RAN + READ) | `page viewer: extra or viewer from space`, `space.viewer: base and extra`: graph + set accept, 0 warnings, `w4_fragment_report` in_fragment=False `('computedOrDirect',)`. Control `[group:*#member]`: warns, fails `wsBare`. `grep w4_fragment_report src` hits only `schema/reports.py`, `schema/__init__.py` re-export, a `parser.py` comment: no caller. |
| c | TK-166, TK-111 closed; untokened stalled `check` falls back to set engine; token bare int, no store id; foreign refused | CONFIRMED | `task show`: TK-166 closed, TK-111 closed. READ `store/_store.py::Store._fresh_enough` (`at_least is None -> not self.index_stalled`) and `Store.check` untokened-stalled branch ("serve the set engine"); READ `store/source.py::validate_token` (non-negative int), `refuse_foreign_token` / `ForeignToken` (PK lookup of log row). RAN `pytest tests/test_tk111_stall_aware_freshness.py tests/test_tk166_foreign_token.py`: rc=0, 43 passed (incl. `test_overflow_poison_row_stalls_and_untokened_check_stops_serving_revoked_allow`: untokened check False for revoked user, `IndexStalled` on lookup). |
| d | TK-17 closed; snapshot persistence rejected in decision-log | CONFIRMED | `task show TK-17`: `HOLD . closed`. READ `docs/architecture/decision-log.md:34` "Bitmap snapshot persistence rejected (opaque, duplicates state)." |
| e | TK-264 retired by ASK-4/DEC-17 | CONFIRMED | `task show`: TK-264 SOMEDAY closed; ASK-4 closed; DEC-17 "Retire TK-264 (service wrapper): a recorded non-goal", owner "Okay to all of fables calls". |
| f | zcli fragment mode exists; TK-288 stale | CONFIRMED, one nuance | READ `formal/lean/ZanzibarProofs/Cli.lean:18` modes `spec|graph|graph-state|fragment|leaf-rules`. TK-288 (open) says "exactly three modes". Nuance: TK-288 asks for a mode deciding `NoLeafSubjects`; neither `fragment` (W4Fragment verdict) nor `leaf-rules` (rule set) is that predicate, so the row is stale in its "three modes" count, not obviously moot in its request (REASONED; not checked against `test_leaf_namespace_correspondence.py`). |
| g | set interner recycles ids; graph Node ids pinned never-reused on PG | CONFIRMED | READ `setengine/engine.py` interner `_free` list pop/append (lines ~532, 546, 582); READ `tests/test_postgres_ha.py::test_tk154_graph_node_ids_are_never_reused_on_postgresql` (exists; not run, needs a DSN). |
| h | no batch check API, no bitmap-export API in src/ | CONFIRMED | RAN grep `def (check_many|batch_check|bulk_check|check_batch|lookup_bitmap|to_bitmap|serialize*|export*bitmap*)` over `src/**/*.py`: 0 hits; no `.serialize(` / pyroaring serialize / pg_roaring use. (`_ROW_STREAM_BATCH`, per-batch caches are unrelated.) Caveat: `SetEngine.lookup` returns a result holding bitmaps internally; only a negative on a public export API is claimed. |
| i | no randomized revoke-then-tokened-read multi-replica test | CONFIRMED with caveat | The three named files are not randomized (only a `-p no:randomly` note). Caveat the triage missed: `tests/test_connectedstore_concurrency.py::test_reader_session_sees_consistent_snapshots` IS a seeded random add/remove writer (`random.Random(0)`, 30 ops) against a polling replica reader, but the reader is UNTOKENED and compares index to source, so it is not revoke-then-tokened-read. `test_connectedstore.py::test_connected_store_parity_walk` is randomized single-instance. No `at_least` + randomization + two instances test found (grep of tests with `at_least` and random/seed: only those three files, none two-instance tokened). |

## Part 2: conditional inheritance probe (RAN `/tmp/ver3/b.py`, 2026-12-03)

Tree: space s (alice,bob,carol,dave are `viewer`); p1 `root_space`=s, allowed {alice,bob}; p2 child of p1,
allowed {bob,carol}; p3 child of p2, `open: user:*`. Expected view: p1 ab, p2 b, p3 b.
Answers are read through `tests/parity.py::ParityEngine` (asserts unanimity of set:py, set:roaring and
`tests/oracle.py::Oracle` over a full grid on every add; the graph side drops out when refused).

Schema text (accepted unchanged by both checked parsers; the only edits to the brief: `space_view from
root_space` is written `viewer from root_space` because `space` declares `viewer`; `root_space` is stored on p1
only, so the space path is not a second entry point at p2/p3):

- S1: `view: (view from parent or viewer from root_space) and (open or allowed)`
- S2: `view: (view from perm_parent or viewer from root_space) and (open or allowed)`, `perm_parent` p1->p2->p3.

| case | graph accepts | SetEngine accepts | `w4_fragment_report` | answers p1 / p2 / p3 | = expected |
|---|---|---|---|---|---|
| S1 (user allowed) | NO `CyclicDerivedDependency` "[('page', 'view')]" | yes | in_fragment=False, `('computedOrDirect',)` | set:py, set:roaring, oracle all ab / b / b | yes (set side + oracle only) |
| S1 group (`group#member` allowed; g1={alice,bob}, g2={bob,carol}) | NO, same | yes | same | ab / b / b | yes |
| S2 (user allowed) | NO, same | yes | same | ab / b / b | yes |
| S2 group | NO, same | yes | same | ab / b / b | yes |
| control S1 + `root_space` also on p2 (instrument check: restriction must stop being inherited) | NO | yes | same | ab / bc / bc | matches the control's expectation, so the grid does discriminate |
| cyclic parent S1: pA.parent=pB, pB.parent=pA, both open, no root_space | NO | yes | same | alice/bob on pA, pB: all False on set:py, set:roaring, oracle | yes: least fixpoint = nobody; all three agree |
| cyclic S2 (perm_parent cycle, and a parent-less control) | NO | yes | same | all False, three-way agreement | yes |
| cyclic S1 + entry (s root_space pA, alice space viewer) | NO | yes | same | alice True on pA and pB, bob False on both, three-way agreement | yes (nonvacuous: the cycle terminates and grants via the entry) |

Findings (RAN unless noted):
1. The graph index refuses every positive-recursion-through-`and` form, S2 included: splitting the parent
   pointer (`perm_parent`) does not help, because the cycle is on `view` itself, not on the tupleset.
   No `but not` is needed to trigger it; `and` alone does (triage's table attributes it to the operator; consistent).
2. `SetEngine` and the oracle agree on all eight cases above, including the cyclic parent ones (least
   fixpoint: nobody, no hang, no exception). So an app on the set engine alone gets per-ancestor intersection
   today with correct, oracle-pinned answers; an app on `Store` cannot.
3. Not tested: scale, incremental writes/removals through the recursion, and PG. Only static tuple sets
   were checked here (REASONED: ParityEngine asserts parity after each add, so the 8 add-sequences did exercise
   the incremental path on the set sides).
4. Triage correction: its Probe table says SetEngine is "not reached via the parse call" for the literal
   Confluence view; it is reached and accepts (Part 1 a).

Sabotage/instrument control: the `root_space@p2` row flips p2/p3 from `b` to `bc`, so the answers above are
not vacuously constant; the cyclic-with-entry row flips cyclic answers from all-False to alice True, so the
"nobody" result is not a dead query. Nothing in the repo was changed except this file; `git status` shows
only the two untracked docs (the triage, and this file).
