# ACTIVE-PLAN: read and wide-write cost of the graph index (sets) - 2026-12-28

FROZEN 2026-12-29 (session 2026-12-26a): below, the doc as it stood

**Update 2026-12-28: built (TK-400, TK-401), branch wt/readcost.** RUN, Confluence scale 0.1,
SQLite, 372,514 tuples, before (0b0e64e) and after:

| | before | after |
|---|---|---|
| open | 8.2 to 8.9 s | 3.9 to 4.9 s |
| peak RSS at open | 1,145 MB | 543 MB |
| identity map after open | 20,971,600 bytes | 224 |
| check + rollback, CPU p50 | 0.64 to 0.66 ms | 0.30 to 0.32 ms |
| "a big group gets a space" add, CPU / statements | 33 to 35 s / 19,404 | 32 to 34 s / 9,257 |
| its remove, CPU / statements | 35 s / 18,263 | 33 to 39 s / 7,860 |
| extra memory of the add / remove | 66 / 19 MB | 89 to 90 / 18 to 20 MB |
| identity map after add / add and remove | 21 MB / 21 MB | 295 KB / 1.3 MB |

The extra memory of the add is measured from the RSS left after the open, which was higher before.
The wide write's CPU did not move: it is Python per changed pair (steps 4 to 6 below).

Census of ORM loads (READ, and by the instance counts of `tests/test_tk400_no_orm_bulk_loads.py`).
Now columns: `SetEngine.rebuild`, `store/source.py::log_rows`, `store/build.py::_materialise`,
`graphindex/outbox.py::drain_deltas`, `graphindex/core.py::ReachabilityIndex._node_facts` (the
lookups) and `::_stored_node_ids` (`resolve_node_ids` outside a write). Still objects, on purpose:

- `graphindex/overlay.py::Overlay._select_nodes` and `::create`: the `Node` objects of a write.
  They are what the write works with and what `ReachabilityIndex.node` hands to a caller. Bounded
  by the write's nodes (the 1.3 MB above).
- `resolve_node_ids` on a `_read_once` copy: the usersets one object reads, held for one moment.
- `graphindex/invariants.py::_load`, the `full` residue check, `_check_outbox_sanity`,
  `rows_since_snapshot`: paranoia `full` / `fixpoint` and `check_invariants`, opt-in, and O(store)
  at each commit anyway.
- `graphindex/outbox.py::outbox_rows`: public, returns the objects. The cascade does not use it.
- The error path of `store/_store.py::Store._node_keys` (builds `StaleLookupIds`).
- One row, or one entity's rows: `Store` cursor, `SchemaRecord`, `IndexStore`, `SetEngine._row`,
  `WildcardIndex._residue_state`, `::_entity_nodes`, `ReachabilityIndex._db_node`.

Step 3 (no second name check) is done in `WildcardIndex._write_people`, its only clean site: the
stored people are not checked again, the object is checked once. No gain was measured on its own.

**ACTIVE-PLAN** for TK-400 and TK-401. Branch claude/festive-lovelace-90qtk0 at cf2f281. Measurement and plan only; nothing committed.
Provenance labels: RUN (measured here), READ, REASONED, UNVERIFIED. Machine shared with a full-size Jira
benchmark, so times are upper bounds. SQLite, Python 3.13, confluence-50, 1,000 people, seed 20261206.

## Q1. The 9.3 ms of a check: the session's identity map, not the index (RUN)

- `src/zanzibar/setengine/engine.py::SetEngine.rebuild` (READ), run by `Store(...)`, loads EVERY tuple as an ORM
  object. The objects die, but the session's identity-map dict keeps its capacity. Every later `rollback()` /
  `commit()` of that session walks it (`sqlalchemy/orm/identity.py::all_states` = `list(dict.values())`).
- The benchmark calls `session.rollback()` after each call (`benchmarks/full_scale.py::GraphSide.check`, READ).

| scale | tuples | dict bytes | check, CPU p50 as is | with column-select rebuild | same session, no rollback/commit |
|---|---|---|---|---|---|
| 0.03 | 114,769 | 5.2 MB | 0.54 ms | 0.29 ms | 0.20 ms |
| 0.1 | 372,514 | 21 MB | 0.79 ms | 0.29 ms | 0.19 ms |
| 0.2 | 739,117 | 42 MB | 1.30 ms | 0.30 ms | 0.18 ms |
| 1.0 | 3,674,054 | 168 MB (emulated) | 8.8 ms for the walk alone (emulated dict) | - | - |

- RUN: emulation `dict` filled with N keys then emptied: `list(d.values())` 0.097 / 0.375 / 0.90 / 8.78 ms at the four
  sizes; its bytes equal the live identity map's at 0.03 to 0.2 exactly. 8.8 + 0.3 to 0.5 = the recorded 9.3 ms.
- Grows with: the number of tuples the store ever loaded into that session. NOT with the person's set, the page's set
  or the number of ids.
- What a check reads (RUN, all scales): 2 statements: the cursor row (`store/_store.py::Store.check`), then one
  compound statement (`graphindex/checkreads.py::derived`): the page's residue (stars/neg/upos JSON), ONE chunk of
  the subject's `reach_out` (4096 bits), the form marker, node ids by unique index. About 100 to 120 bytes.
- Full size (RUN, `/var/tmp/confl_full/conf.sqlite`, mode=ro, the same SQL with the old table names, 400 pages):
  p50 0.32 ms, p99 1.2 ms, 44 bytes p50 (176 max). Store-wide maxima: residue 40 bytes, reach_out body 254, reach_in 524.
- Earlier 1.7 to 2.0 ms (`docs/evidence/confluence-full-build-2026-12-28/answers.py`, READ): same path, no rollback
  between checks, so the walk was not paid. Not a regression; no commit to name.
- Team Jira 1.5 ms: REASONED to be the same walk over fewer tuples (not measured).
- A `commit` walks the dict too, so every write of a freshly opened Store pays the same (RUN for empty commits).

### "Who can see Y" (RUN)
| scale | answers <= 1 person, CPU p50 with the walk | without | statements |
|---|---|---|---|
| 0.03 | 4.8 ms | 2.2 to 2.9 ms | 7.2 |
| 0.1 | 4.0 ms | 2.1 to 2.3 ms | 7.2 |
| 0.2 | 4.4 ms | 2.2 to 2.8 ms | 7.2 |

Full size: 10 to 12 ms = the 8.8 ms walk plus these 2 ms (REASONED). Without the walk it is flat in scale and reads
about 120 bytes; the 2 ms is Python (statement building and compiling), not data (RUN, cProfile). The answers in
these rows were mostly empty (restricted pages), answer 1,000: 12 to 17 ms.

### The change (tried in the throwaway worktree, not committed)
`SetEngine.rebuild`: select the six columns, not the entity; drop `populate_existing` (nothing is held to be stale).
RUN: identity map 224 bytes; Store open 17 s -> 8 s and peak RSS 2.2 GB -> 1.0 GB at 0.2; 3.4 -> 1.2 s at 0.03.
No stored form change, no write or space cost. Also helps TK-396 (does not solve it).

### What still breaks "constant plus answer" (not seen on this data)
- `neg` / `upos` are JSON lists read and parsed whole by a check: 1,000 ids 0.09 ms, 100,000 ids 10 ms (RUN,
  micro-benchmark). Bounded by people and groups, not pages. Confluence here: at most 40 bytes.
- Other ORM bulk loads that can bloat a long-lived session the same way (READ, not measured):
  `store/build.py` non-bulk replay, `store/source.py` log tail, `graphindex/invariants.py` whole checks.

## Q2. The wide write (RUN at 0.03 / 0.1 / 0.2; `write_plan`'s "a big group gets a space", 278 members)

| scale | pages | changed pairs | add CPU | statements | per page | remove CPU | statements |
|---|---|---|---|---|---|---|---|
| 0.03 | 3,824 | 179,883 | 9.8 s | 2,809 | 0.73 | 11 s | 3,267 |
| 0.1 | 11,179 | 533,207 | 33 to 35 s | 19,405 | 1.74 | 34 to 40 s | 18,264 |
| 0.2 | 20,805 | 935,294 | 73 to 100 s | 34,267 | 1.65 | 65 s | 30,896 |
| 1.0 (given) | 91,687 | 3,569,381 | 398 s | 149,491 | 1.63 | 359 s | - |

- SQL execution is only 2.4 s of 35 s at 0.1 and 4.6 s of 73 s at 0.2. The write is Python, per changed pair
  (about 45 pairs a page: the people, times the pages), plus reads per page.
- Statements (0.2 add): node 15,467, reach_out 7,812, reach_where 3,973, reach_family 3,953, reach_in 2,062,
  outbox inserts 25 (935,294 rows), reach_out inserts 304. Writes are already batched; the per-page traffic is READS.
- Where the per-page reads come from (RUN, stack counter at 0.1): `processor.py::_solve_scc` calls
  `_scc_dependents` once per changed page -> `_fan_out` -> `Overlay.reach` for one source (where + out + family +
  2 node selects).
- cProfile of the 0.1 add (72 s under the profiler; cumulative, nested): `blocks.py::_read` 23%;
  `_write_derived_people` 53% (of it sending pairs and outbox rows about 18% of the total, `Overlay.set_node`
  9%, `validate_write_identifiers` 7% with 3.2 million regex matches on names already stored); `_keys_heard` 8%.
- Python's cycle collector: 11.1 s of 73 s at 0.2 (RUN, gc callbacks), more with a larger heap (REASONED: the
  loaded set engine is part of it). `gc.freeze()` after open did not remove it (8.0 s of 58).

Trials (throwaway worktree; final state identical: same hashes of reach_in, reach_out, reach_where, residue, node
and outbox rows):
- one line, `self._reach_dependents(m, sorted(changed))` before the `_scc_dependents` loop: statements 19,405 -> 9,258
  (0.1 add), 18,264 -> 7,861 (0.1 remove), 34,267 -> 12,275 (0.2 add). CPU -7% and -5% at 0.1, -17% at 0.2.
- gc off for the write (0.2 add): 73 -> 57 s; with the batching 73 -> 52 s. A measurement, not a proposal to disable
  a caller's collector.

## Steps, in order

1. `SetEngine.rebuild` selects columns. Gain: full-size check 9.3 -> about 0.5 ms, "who can see Y" 10-12 -> about
   2 ms, open time and RSS about halved (0.2). Size S. Risk low: same rows, same order; pin with a test that the
   session holds no `RelationTuple` and the identity map stays small after `Store(...)`. Check the CORRESPONDENCE
   anchor and apply the same to the other bulk loaders that only read.
2. Batch the dependents' reach in `_solve_scc` (the one line). Gain: statements -55 to -65% (full: about 150k ->
   60k, REASONED), CPU -5 to -17% on SQLite, more on PostgreSQL (UNVERIFIED). Size S. Risk low to moderate: a missed
   reader is a stale ALLOW; `reach` is already memoised and corrected for waiting changes, and `_reach_dependents`
   is used so for `found`. Needs the TK-349 / TK-383 equality tests and the differential gate.
3. Skip re-validating stored names in `WildcardIndex._write_people` (validate each person once per write, not per
   page). Gain about 5% (REASONED from the profile). Size S. Risk low.
4. Fewer objects per pair, or a bounded `gc` pause the library restores. Gain up to 15 to 20% (RUN with gc off).
   Size M. Risk: gc is process-wide, a library should not switch it; reducing allocations is the sound form.
5. Sum node reference counts per person per piece (`set_node`, 9%). Size M. Risk moderate: node death at zero must
   not move.
6. Only if wide writes must be minutes-to-seconds: write the block as SETS (one people mask OR-ed into each page's
   rows) instead of a `Pair` object per pair, and an outbox row per (chunk) instead of per pair. Gain maybe 5 to 10x
   (REASONED, UNVERIFIED). Size XL: path and direct counts, outbox consumers, Lean model of the edge change. Highest
   correctness risk. Not recommended under "perf is a bound".

Steps 2 to 5 together: REASONED 30 to 40% off 398 s. Nothing short of step 6 changes the order of magnitude.

## Not measured
PostgreSQL; full size for any change; the person-joins-a-16-member-group write; the restrict-a-page write; a
profile of the remove beyond statement counts; Jira; "who can see Y" with exactly one person in enough samples;
py-spy (cProfile and counters were enough); the full gate.

## Tests run on the trial edits
RUN, both edits in (the batching unconditional), SQLite: `tests/test_setengine*`, `test_tk312*`, `test_tk341*`,
`test_tk347*`, `test_tk349*`, `test_tk383*`, `test_tk391*`: 906 passed, exit 0, 872 s. Nothing else was run. The
trial diff: `trial.diff` beside this file (it carries a measuring switch `RC_BATCH`; do not merge as is).

## Open calls

- Where the fix for the walk belongs. (a) Column select in `rebuild` (and other loaders): costs a few lines, and a
  later ORM bulk load can bring it back unless a test pins it. (b) The library also calls `session.expunge_all()` or
  keeps the evaluator in a session of its own: covers every loader, but changes what happens to objects the caller
  holds (not acceptable for expunge). (c) Leave it and tell applications to use a fresh session per request: costs
  nothing here, but the next request on the same Store still needs that session. Recommendation: (a).
- The benchmark rolls back after every read. Keep (it is what an application's request does) or not (hides real cost).
  Recommendation: keep.
- `neg` / `upos` read whole by a check: leave (bounded by people), or make membership a one-chunk read in the next
  breaking form (more residue rows or a second bitmap: writes and space, unmeasured).
