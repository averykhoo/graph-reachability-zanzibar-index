# TK-148: a broad seeded walk that catches a forward `SetEngine.lookup` exclusion drop (F1) (2026-12-06)

FROZEN 2026-12-06 (session 2026-12-05c): below, the doc as it stood

**Status: ACTIVE-PLAN** (docs/README.md §3), opened 2026-12-06 (session 2026-12-05c) for `TK-148`; freeze when TK-148 closes. Corrections are appended dated at the top. Provenance labels: **READ** = first-hand, run this session in the named command; **REASONED** = inference; **UNVERIFIED** = not checked. Numbers are dated 2026-12-06, tree `47781c2` plus the uncommitted TK-148 edits, conda env `graph-reachability-zanzibar-index`.

## 1. The question

F1 = `SetEngine.lookup` returns its marker result with `excluded_node_ids` emptied (a fail-open on a forward lookup). `tests/test_lookup_oracle.py::_check_set_forward` (S4 exclusion clause) catches it, but only the scripted pins did (TK142 C4); `_Gate.set_forward_excl` was counted and asserted nowhere. Done when a broad seeded walk is RED under F1 in each family and a `set_forward_excl > 0` tripwire is itself seen RED. Ruling 5 of the batch-2 arbiter (`.scratch/2026-12-05c/batch2-lead/arbiter.md`, PROVISIONAL): lengthen the walk 8 -> 12 -> 16 until most seeds reach the shape, then pick seeds from the table, keep the per-family tripwire, scripted prefix only if a family is unreached at 16.

## 2. Reach probe (READ, 2026-12-06)

`_run_gate(w.schema, w.owc, _witness_pool(w), seed, STEPS, allow_graph_absent=True)` over `tests/test_tk116_oracle_only_setengine.py::WITNESSES` families `owc-on-derived` (pool 12) and `owc-expands-onto-leaf` (pool 10), seeds 0..11, STEPS=8; probe script `.scratch/2026-12-05c/b148/probe.py`, rc=0 and unmutated, so no set-engine divergence. Value = `gate.set_forward_excl` (of `set_checks` 20..32; `set_lookup_refused` 0 everywhere; each gate 0.2-0.6 s).

| seed | owc-on-derived | owc-expands-onto-leaf |
|---|---|---|
| 0 | 0 | 0 |
| 1 | 2 | 4 |
| 2 | 0 | 2 |
| 3 | 20 | 28 |
| 4 | 18 | 12 |
| 5 | 0 | 0 |
| 6 | 12 | 4 |
| 7 | 12 | 2 |
| 8 | 0 | 8 |
| 9 | 8 | 18 |
| 10 | 14 | 0 |
| 11 | 12 | 0 |

Seeds reaching: 8/12 (owc-on-derived), 8/12 (owc-expands-onto-leaf). "Most seeds" is met at 8 steps, so by ruling 5(i) no lengthening (12, 16) and no scripted prefix were needed.

## 3. Decision

STEPS = 8, SEEDS = (1, 3, 4, 6, 9): the seeds that reach in BOTH families (REASONED: seeds 7, 8, 10, 11 reach in only one; none was avoided because of a red, there was none). Tripwire is per family (parametrized), `total > 0` summed over the five seeds (READ from the table: all five reach; sum owc-on-derived 60, owc-expands-onto-leaf 66). +2 collected tests: `tests/test_tk116_oracle_only_setengine.py::test_owc_witness_walk_reaches_forward_exclusions[owc-on-derived]` and `[owc-expands-onto-leaf]`. `_Gate.__init__` comment in `tests/test_lookup_oracle.py` now names the test.

## 4. Sabotage (READ, 2026-12-06; literal outputs are in the test docstring)

* Control, no mutant: `2 passed`, rc=0.
* F1 (in-process plugin, wrap `SetEngine.lookup`, call real, `res.excluded_node_ids.clear()`), `HYPOTHESIS_PROFILE=sabotage --hypothesis-seed=0`: both cases FAILED, rc=1, `Failed: lookup/oracle divergence (seed=1): set.lookup('...', 'user', 'n1') [py] vs oracle on viewer doc:n1: set=True oracle=False` (owc-on-derived) and `... on view doc:n2: set=True oracle=False` (owc-expands-onto-leaf).
* Tripwire, no mutant, `_FORWARD_EXCL_STEPS = 1`: both FAILED, rc=1, `AssertionError: TK-148 tripwire (<family>): the walk never reached a forward lookup with exclusions (set_forward_excl=0) ...`. Same with the `blocked`/`banned` tuples dropped from the pool.
* Broad F1 sweep: section 5.

## 5. Broad F1 sweep

READ, 2026-12-06, F1 plugin `.scratch/2026-12-05c/b148/plugins/mut_f1.py`, `HYPOTHESIS_PROFILE=sabotage --hypothesis-seed=0`, one module per command:

| module | rc | result |
|---|---|---|
| tests/test_lookup_oracle.py | 0 | 55 passed in 510 s (GREEN under F1) |
| tests/test_tk116_oracle_only_setengine.py | 1 | 8 failed, 31 passed in 30 s |
| tests/test_reads.py | 0 | 27 passed (GREEN under F1) |
| tests/test_lookup_hypothesis.py | 0 | 18 passed in 209 s (GREEN under F1) |

The 8 reds, exactly the plan's 6 old plus the 2 new: `test_lookup_surfaces_match_oracle_without_a_graph[owc-on-derived]`, `[owc-expands-onto-leaf]`, `test_lookup_marker_carries_its_exclusions[py]`, `[roaring]`, `test_set_forward_checker_sees_a_tampered_exclusion[clear]`, `[spurious]`, `test_owc_witness_walk_reaches_forward_exclusions[owc-on-derived]`, `[owc-expands-onto-leaf]`.

REASONED: the three GREEN modules stay green because every generated gate passes `object_wc=frozenset()` (TK142 C4: only an object wildcard under a boolean operator makes a forward marker carry exclusions), so F1 has nothing to drop there; that is why this walk is over the owc witnesses.
