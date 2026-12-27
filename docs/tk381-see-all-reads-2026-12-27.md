# TK-381: "what can X see" on the graph index reads only what can grant

FROZEN 2026-12-27 (session 2026-12-26a): TK-381 closed; below, the plan as it stood

> **ACTIVE-PLAN**, 2026-12-27, row TK-381. Freeze when it closes. Plan and prototype: `docs/tk379-see-all-2026-12-27.md`.

Labels: **RUN** (executed, literal numbers), **READ** (first-hand in the code), **REASONED** (argued, not run).
4 cores shared with other agents' tests and builds; load beside the numbers.

## What was built (READ)

No table change, both forms.

- **(a)** `graphindex/wildcard.py::WildcardIndex._residues_that_can_grant` and the residue branch of
  `graphindex/pairreads.py::forward`: for a bare subject only rows with `stars != '[]'` are read, `upos` is given as
  `'[]'`. `forward` returns object **node ids**; the rows statement (`::_forward_rows`) takes the node column it
  answers with (name or id).
- **(b)** `::WildcardIndex._forward_ordinals` (only when `ids` is None and the subject reads no self-relation) and
  `graphindex/id_map.py::numbers_of`: node ids to ordinals by one join that names only what has no ordinal, read row
  by row. `BitmapIds`, an explicit `LibraryIds`, and self-relation subjects go by names as before.
- **(c)** `::WildcardIndex._collect_reachable` takes `::_reached_rows` / `::_reached_sets`
  (`pairreads.py::reached`: `reach_where` plus one branch per wildcard shape) when nothing keeps the ids (`_reach` is
  None, no open write overlay); otherwise the old path. `::_collect_residue_memberships` selects four columns of the
  rows that can grant, the subject's id in the same statement, and judges them by `::_granted_by_residues`.

`check`, `lookup_reverse` and `lookup_reverse_bitmap` are not touched.

## Why it is right

- **`upos` never matters for a bare subject.** READ: the three writers of a record put only userset subjects in
  `upos` (`processor.py::DeltaProcessor._record_answers`: a bare subject is recorded only when star-covered, so in
  `neg`; `blocks.py::_Piece._decide` records `g.usersets` only; `closure_stream.py` intersects with `self.usersets`).
  `invariants.py` I6 refuses anything else. A node's predicate never changes and ids are never reused. RUN:
  `tests/test_tk381_see_all.py::test_upos_holds_usersets_alone` over every family, after build and after writes; it
  goes red when the processor records a bare subject there.
- **Two statements for names or ordinals** (REASONED, and RUN for the retry). The first statement reads pairs and
  residues together, so exclusions and grants are of one moment. The second reads node, ordinal and generation
  together. A node keeps its name for life and its id is never reused, so an id is numbered truly or is gone; gone
  means a commit landed and all is read again, the last time left out. Nothing here has an exception list
  (`covers_all` has no exclusions in a forward lookup), so leaving out refuses. Pinned by
  `::test_a_commit_between_the_ids_and_the_numbers`.
- **Ownership and the form mark.** Every read of pairs by id asks `pairreads.py::_own` (or `store_id` on the row) and
  the mark in the same statement. The node and ordinal reads ask `store_id`; they read no pair table, so the form does
  not matter to them (as `::names_of`).
- **Unfiltered `lookup`** took several statements before and still does.

## Defect found on the way (RUN)

The first form of `_reached_rows` put the mark's `-1` in the `predicate` column: green on SQLite, on PostgreSQL
`DatatypeMismatch: UNION types character varying and integer cannot be matched`. Fixed before the commit.

## Times, full-size Jira, sets form (RUN)

`/var/tmp/tk367full/jira.sets`, `mode=ro&immutable=1`, `ticket#can_view` (unfiltered: everything). Warm (second
call) unless said; MB = peak RSS over the process before the first call. Before = `7aac324`. Load 4.4 to 7.2.

| question, subject (objects) | before | after |
|---|---|---|
| names, small `u101` (883,244) | 6.2 s, 512 MB | 3.7 s, 102 MB |
| names, typical `u121` (929,536) | 6.1 s, 520 MB | 3.6 s, 109 MB |
| names, heavy `u652` (945,164) | 6.2 s, 520 MB | 3.8 s, 110 MB |
| bitmap, small | 10.7 s, 596 MB | 6.3 s, 78 MB |
| bitmap, typical | 11.1 s, 587 MB | 6.0 s, 82 MB |
| bitmap, heavy | 11.0 s, 599 MB | 5.7 s, 82 MB |
| unfiltered, small (2,396,015 ids) | not run | 3.7 s, 263 MB |
| unfiltered, typical (2,923,591) | 86 s, 5,539 MB (one call) | 4.0 s, 343 MB |
| unfiltered, heavy (3,320,659) | not run | 4.0 s, 356 MB |

First calls of `before` with a cold file cache: names 102 / 22 / 17 s. The bitmap's load was higher after (6.5 to 7.2)
than before (4.7 to 5.1).

Compared **member by member**, 0 differences: names and bitmaps (ids, `covers_all`, `unmapped`, scope) before
against after for all three; unfiltered node ids and markers against the old `lookup` itself (typical) and against
the old reads taken in two parts (all three). This data has no wildcard marker for these subjects.

## Times, rows form (RUN)

Jira at f = 0.05 with **100** users instead of 1,000 (the generator's 1,000 would be about 2 x 10^8 edge rows):
156,129 tuples, 1,057,503 nodes, 28,529,774 edge rows, 116,777 residues; built by `build_index` on SQLite, 207 s.
Load 3.3 to 4.9. Small / typical / heavy by number of groups.

| question (typical; small and heavy alike) | before | after |
|---|---|---|
| names (48,236) | 0.93 s, 21 MB | 0.94 s, 7 MB |
| bitmap (48,236) | 1.17 s, 33 MB | 0.89 s, 7 MB |
| unfiltered (149,804) | 10.1 s, 504 MB | 1.4 s, 16 MB |

All nine answers equal member by member.

## Sabotage (RUN)

The literal red outputs are in the docstrings of `tests/test_tk381_see_all.py`: exclusions dropped (sets; and both
forms), every subject read as bare, star rows missed, another family's ids, no wildcard node asked, another type's
ordinal, names without ordinal dropped, no retry, the store test dropped (`numbers_of`, `reached`), a bare subject
written to `upos`.

## Checked (RUN, fast-checked: no gate run)

- SQLite: `tests/test_tk381_see_all.py`, then every module for lookups, the matrix, the property tests, the bitmap
  modules, the package-scanning ones and those naming a changed private symbol. Green. One long part was cut by the
  run's time limit; the modules it had not finished were run again.
- PostgreSQL 16 (own server): the modules among those that reach `tests/dbengine.py`, in two parts for the same
  reason. Green; the three skips are SQLite WAL schedules of `test_bitmap_read_isolation.py`.
- `scripts/lint_gate.py`, `claim_rot --generate` then `--check`, `scripts/handoff_lint.py`: clean.
- PostgreSQL plans of the new statements on a small world with `enable_seqscan` off: index scans only.

## Not done

- No timing on PostgreSQL; it was used for correctness and plans only.
- `pairreads.py::names_of` reads ids without the store test, as before; the ids it is given come from statements that
  have it.
- The `_own` test of the wildcard branch of `reached` cannot be made to fail by answers on a healthy index.
- A forward lookup of a userset subject that applies the self-relation is as slow as before (a `check` per derived
  entity), and its `_collect_reachable` calls take the old path.
- The residue scan of the unfiltered lookup still reads every residue row of the store to filter on `stars` (no index
  on it without a table change): TK-379's part 2.
