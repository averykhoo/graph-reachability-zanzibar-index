# Census of the suite with every graph store in the set form, 2026-12-27 (TK-372 step S5)

> **FROZEN**, 2026-12-27. Tree `5bdc713` (`wt/refsets`), SQLite, no DSN, Python 3.13. No source or test was changed; the form was
> forced from outside. By an agent of session 2026-12-26a. Verdict: **S9 must not flip the default yet: one defect of the set form.**

Labels: **RUN** (executed), **REASONED** (from reading the message and the code, not run separately). Short paths under `src/zanzibar/`.

## 1. The defect (class c), RUN

**The set form leaves a dead node id in a residue when a subject loses its last tuple and is made again in the same transaction.**
Cause: `graphindex/residuesets.py::_owned` keeps only ids that are still nodes, so `::objects_naming` (through
`overlay.py::Overlay._recorders_stored`) cannot say who records a DEAD subject, and `processor.py::DeltaProcessor._map_deltas_to_keys`
does not recompute that object. The other healer, `_reconcile_subjects` (the dead-node barrier), is skipped because the reborn node
exists. The rows form finds the ref by `(store_id, subject_node_id)` with no node needed.

Minimal case (public API only):

```python
S = """model
  schema 1.1
type user
type page
  relations
    define entry: [user, user:*]
    define blocked: [user]
    define view: entry but not blocked
"""
st = Store(s, 'st', schema=S, sync=False, paranoia=P)
st.add_tuple('user:*', 'entry', 'page:p'); st.add_tuple('user:a', 'blocked', 'page:p'); st.catch_up()
st.remove_tuple('user:a', 'blocked', 'page:p'); st.add_tuple('user:a', 'blocked', 'page:p'); st.catch_up()
```

| paranoia | rows form | set form |
|---|---|---|
| `off` | residue `neg = [a]` | `neg = [dead 4, a]`; `lookup_reverse('view','page:p')` raises `StaleLookupIds`, `lookup_reverse_bitmap` raises `InvariantViolation` |
| `residue` | fine | `catch_up` refused (`I6: residue neg holds a dead node id`), index STALLED, every retry fails |
| `full` | fine | the same, refused by the audit of `zanzibar_residue_by_subject` |

- A `sync=True` writer hits it too, when it applies another writer's backlog: under `residue` its own UNRELATED write
  (`user:b blocked page:q`) is refused. A later write that recomputes the object (removing `a`) heals it (RUN); so should `rebuild_index`, which rewrites
  every residue (REASONED).
- **No wrong answer seen**: `check` is right in the minimal case (node ids are not reused). Random search, set form, paranoia off,
  against the oracle (`check` for people and usersets, `lookup_reverse` raises, residue ids): about 400 worlds (usersets asked in the last 190), 0 stale ALLOW, 0 wrong
  deny; 2 of 45 worlds of the narrowest pool showed the dead id. Not a proof that none exists.
- With `_owned` replaced by the identity from outside, the minimal case is right and the 19 witness-world tests of
  `test_tk349_overlay` and `test_tk349_blocks` pass. That is a diagnosis, not a proposed fix (the rows by subject carry no store id).
- Through the audit's whole-database dead-id rule (TK-388 item 2), one store damaged this way also refuses the commits of OTHER
  stores under `full` (seen in the probe).
- 13 failing tests are this: `test_tk349_overlay::test_every_world_is_right_at_every_bound_and_by_every_route` (6),
  `test_tk349_blocks` witness worlds (5) and `test_each_broken_rule_of_the_blocks_is_seen` (2).
- Probes: `probes/p3.py` (table above), `p5.py` (sync writer), `p7.py` (bitmap lookups), `p4.py` (bypass), `fz*.py` (search).

## 2. The forcing and its control, RUN

`force/sitecustomize.py`, on `PYTHONPATH` so that child interpreters get it: a new `IndexStore` row is born marked; a store locked
without a row gets a marked row, an unmarked row is marked; `bulk_build` defaults to `pair_sets=True`; `rebuild_index` no longer
unmarks. No reader or checker is patched (unlike `docs/evidence/tk370-pair-writes-2026-12-26/force_sets.py`, older than TK-371).

- Switch on: 12,789 `(test, store)` pairs forced, in 183 of 275 modules; 12,258 written as sets; **0 written in the row form** (no
  write lock ever read an unmarked row). Per module: `forcing.tsv`.
- Switch off (the 44 re-runs, and the smoke script): **0 forced**. The smoke script writes `zanzibar_edge` with the switch off and
  `zanzibar_reach_out` with it on, through build, incremental rebuild and bulk rebuild.
- 92 modules forced nothing and wrote no edge row (no graph store, or none written).

## 3. Totals, RUN

275 modules (all of `tests/` and `formal/conformance/` but `test_tasktool`, `test_tk334*`, `test_tk362*`, `test_tk363*`), one pytest
each, two at a time, no time-out. 9,144 tests: **271 failed, 0 errors, 764 skipped**. 8 of the 271 fail without the forcing too, so
**263 are caused by the form**, in 42 modules: (a) 245, (b) 5, (c) 13.

The 8 that are red on this tree anyway (re-run plain, without the plugin): `test_tk349_set_evaluation::test_each_weakened_set_is_seen`
(3), `test_tk349_ordered_solve::test_each_broken_rule_is_seen[a_cycle_is_derived_in_one_pass]`, `test_tk349_blocks::
test_each_broken_rule_is_seen_in_a_small_world` (2 userset cases), `test_tk349_named_scopes::test_each_missed_name_is_a_wrong_answer[
name_the_parent_of_a_changed_parent_tuple]`, `test_tk365_pairstore::test_the_moved_tests_read_the_pairs_through_the_reader`
(`_MOVED` lacks `test_tk382_ref_sets`). Whether CI is red on them was not looked at.

## 4. Class (b): a guard the set form does not have

**TK-388, known: only the processor may write a direct edge into a derived relation.** RUN (`probes/p6.py`): on a set store
`st.widx.idx.add_edge('...','user','evil','can_view','doc','1')` commits under `residue` AND `full`, and `check` is True. Rows refuse
it under `full` only (`residue` commits there too). It protects against a bug or a bypass of `WildcardIndex`'s own guard. 5 tests:
`test_invariants_derived::test_i5_missing_derived_flag`, `::test_i5_flag_on_ordinary_edge`,
`test_outbox::test_derived_flag_set_only_by_processor_writes`, `test_tk349_edge_batch_guards::test_a_row_that_keeps_a_path_is_no_longer_derived`,
`test_tk28_streaming_build::test_sabotage[a boolean pair is not marked derived]` (the plan names the first four).

No other missing guard was found. See section 6 for the guards this run could not test.

## 5. Class (a): the test is about the row form (245), REASONED unless marked

| module (failed, caused by the form) | what it is about |
|---|---|
| `test_tk367_pair_builder` (73) | compares the rows build with the sets build; both are sets here |
| `test_tk369_pair_reads` (32) | rows against sets, wrong guess of the form, `description == ''` after a rebuild |
| `test_tk349_overlay` (15 of 21) | counts `Edge` rows (2), statement text and plans of edge statements (2), exact statement numbers (5, constant in the size), sabotage that keeps `zanzibar_edge` rows (6) |
| `test_conformance_remove` (11) | anti-vacuity counts rows stamped `Edge.derived`; the flag is `None`. State, I9 and grid comparisons ran first and passed |
| `test_residue_ref_index` (10) | `residue_ref` rows |
| `test_tk339_paranoia_worklist` (9) | faults planted in `zanzibar_edge` or in the rows builder |
| `test_tk381_see_all` (8) | rows arms: statement text, plans, wrong guess, `_OtherForm` out of an internal call |
| `test_tk335_cache_probe` (6) | the benchmark reads `zanzibar_edge` as its truth: **the tool needs porting** |
| `test_tk344_autocommit_refusal` (6) | the instrument asserts that `Edge` has rows |
| `test_parity_engine` (6) | I1, I2, I3 faults planted in edge rows |
| `test_tk349_edge_batches` (6) | planted edge rows, `Edge` objects, edge statements and their number (83 against a limit of 50) |
| `test_tk371_self_checks` (6) | rows arms, no `derived` flag, mark expected to go |
| `test_invariants_derived` (3 of 5) | I6 faults planted in the residue row alone: the set audit refuses first, with another message (RUN: messages read) |
| `test_tk365_pairstore` (5) | edge rows read, damaged or mutated by the test |
| `test_tk345_closure_blobs` (5) | measures the closure from `zanzibar_edge` |
| `test_tk349_write_seams` (4) | its own "rebuild" deletes `Edge`, not the pair sets (`UNIQUE` on `reach_family`); 1 is the mark's session-wide epoch |
| `test_tk28_streaming_build` (3 of 4) | sabotage and a probe patched into the rows writer `PairRows` |
| `test_tk158_cheap_refusal` (3) | compares counts with loaded `Edge` rows |
| `test_outbox` (2 of 3), `test_outbox_snapshot` (2) | faults planted in edge rows |
| `test_tk349_edge_batch_guards` (2 of 3) | an `Edge` row read; a statement limit patched to 2, below what `overlay.py::_name_entities` divides by 4 |
| `test_graphindex` (2), `test_graphindex_models` (1) | `IndexStore.description`, which carries the mark until S10 |
| `test_reads` (2) | one edge statement; one node statement (**2 on sets**) |
| `test_tk318_lookup_bitmap` (2) | deletes `ResidueRef`; statement count (2 against 1) |
| `test_tk349_scope_counts` (2) | 45-statement limit of a team add, exceeded on sets |
| `test_tk378_build_statistics` (2), `test_tk382_ref_sets` (2), `test_tk366_pair_path` (2) | rows-form tables, rows writer `RowPairs`, rows arm |
| `test_tk121_stall_recovery` (2) | counts `residue_ref` rows |
| one each: `test_tk347_interrupted_write` (**50 statements against 29**), `test_bulk_build` (derived flags), `test_cascade_quiesce_gc` and `test_paranoia_wiring` (planted fault, other message), `test_reg_tk80`, `test_tk342`, `test_tk349_savepoints`, `_set_evaluation`, `_statement_lint` (`core.reached_names`, rows only), `test_tk386`, `test_userdocs_examples` (`explanation/graph-index.md` reads `Edge`) | edge or ref rows, statement shape |

Costs that stand out (statement numbers, not times): an uninterrupted write plus check 50 against 29; the team add above 45; checks
resolve node ids in 2 statements instead of 1. No time was measured.

## 6. False greens and what was not answered

**No module stayed on the row form.** What passes and proves less than it did:

- Every rows-against-sets comparison that passed (`test_tk356`, `tk370`, `tk382`, `tk386`, parts of `tk367`/`tk381`) compared sets
  with sets: forcing marks both sides (REASONED).
- `test_tk368_pair_facts` (48 passed): its referee `RowPairs` inserts edge rows (45 tests, RUN) and no store is write-locked: it
  keeps testing the reader against a rows mirror, not the writers.
- Passed while planting row-form rows (RUN): `test_tk353_edge_foreign_keys` (2), `test_tk339::test_a_core_write_to_edge_sets_verify_all`,
  `test_tk371` (edge row under the mark: a real set-form fault), `test_tk382_ref_sets` (ref rows: the same).
- `test_tk118::test_residue_catches_a_wildcard_node_deleted_under_a_live_middle` loops over `Edge` rows that are not there; it now
  deletes the node only (REASONED).
- Conformance leg "the two constructors give the same `derived` flags" compares `None` with `None`.
- Children that replace `PYTHONPATH` are NOT forced and not counted: `test_tk123_top_level`, `test_tk164_public_surface`,
  `test_tk344_release_contents` (installed wheel), one child of `test_bitmap_output_types`.

**NOT ANSWERED:**

- **739 conformance tests skip: `zcli` is not built here** (no Lean toolchain). `fragment` 384, `leaf_rules` 76, `spec` 76, `graph` 54,
  `tk149_ttu_derived` 31, `state` 30, `bulk_state` 27, `remove_graph` 25, `tk132_leaf_rows` 11, `enum` 7, `enum_state` 6, `cli_mode` 5,
  `enum_objstar` 4, `leaf_namespace_correspondence` 3. So the Lean state gate over a set store (plan, section 4, UNVERIFIED) is
  still unverified.
- **25 PostgreSQL tests skip** (`test_postgres_ha`), and nothing here ran on PostgreSQL.
- Excluded: `test_tasktool` and the benchmark modules `test_tk334*`, `test_tk362*`, `test_tk363*`.
- Guards whose fault the tests plant in `zanzibar_edge` (I1, I2, I3, cycle on a derived write, zero-count closure row, ghost and
  missing pairs) were not exercised on the set tables by those tests. `test_tk371` plants set faults; the two lists were not matched.
