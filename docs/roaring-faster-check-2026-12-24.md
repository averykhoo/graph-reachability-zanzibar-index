# Roaring index: a check in 6 to 8 statements, however deep the page (2026-12-24)

> **FROZEN** as of 2026-12-24: the measurement and the reasons behind one change to the roaring index's reads.
> Built on `db2750a`. Live state is the board. Every number is RUN here unless marked READ or REASONED.

> **Correction, 2026-12-25 (tests only; no number or design below changes).** The commit that built this (`c96abc5`) says all
> 21 sabotages went red. For its final tests that was false of one: names read from any store left them green, because
> both stores gave every shared name the same number. The cap on what one climb returns (`_ANCESTORS`) had no test.
> Both are tested now, and all 22 mutants were rerun one at a time on SQLite and are red (RUN; the table is in the test file).
> On PostgreSQL four were rerun: those two, no snapshot, and the climb in 32-bit numbers, which SQLite cannot show.

**Answer.** On PostgreSQL a check on a level 14 page went from 44 to 5.3 ms (98 statements to 8), a Jira check from 13.8 to
2.7 ms (27 to 6.3). Statements no longer grow with depth: 8 at levels 2 to 40. Batches and "who can see this" are faster in
every cell of the median. Nothing is stored that was not stored before, and nothing read is kept longer than one read.

## Timings: before -> after, ms, median (p99), full-size worlds

Both trees asked in turn, one question at a time, on a shared machine (load 3 to 5 on 4 cores: the p99 is noisy; compare
across a row, not down a column). Every answer of the one tree was equal to the other's (`timings.py` stops otherwise).

| question | statements | PostgreSQL, kept open | PostgreSQL, opened anew | SQLite, kept open | SQLite, opened anew |
|---|---|---|---|---|---|
| Jira | 27 -> 6 | 13.8 (27.5) -> 2.7 (5.9) | 18.6 (44.4) -> 7.8 (32.1) | 10.3 (24.0) -> 1.4 (5.6) | 19.8 (83.2) -> 10.2 (42.3) |
| Confluence level 1 | 18 -> 6 | 8.3 (23.9) -> 2.1 (10.5) | 13.5 (38.4) -> 7.3 (31.5) | 4.4 (6.5) -> 1.1 (1.6) | 13.5 (61.2) -> 8.7 (31.8) |
| Confluence level 2 | 24 -> 8 | 19.4 (42.5) -> 3.7 (16.0) | 16.4 (41.4) -> 8.7 (34.0) | 5.7 (7.4) -> 1.8 (2.4) | 11.0 (35.1) -> 7.2 (32.5) |
| Confluence level 4 | 36 -> 8 | 16.4 (40.8) -> 3.5 (14.1) | 21.6 (48.0) -> 9.1 (34.4) | 8.5 (13.4) -> 2.1 (2.8) | 23.5 (75.6) -> 12.5 (64.0) |
| Confluence level 8 | 61 -> 8 | 50.6 (91.1) -> 7.8 (21.8) | 32.6 (62.5) -> 10.2 (36.0) | 14.0 (55.0) -> 2.6 (8.4) | 20.5 (85.0) -> 8.8 (35.4) |
| Confluence level 14 | 98 -> 8 | 44.4 (115) -> 5.3 (23.5) | 47.9 (75.7) -> 10.9 (36.6) | 21.6 (40.3) -> 3.1 (5.4) | 27.9 (55.6) -> 9.2 (34.8) |
| Confluence level 40 | 262 -> 8 | 110 (275) -> 7.3 (27.8) | 116 (276) -> 13.1 (45.4) | 56.2 (128) -> 5.1 (9.4) | 63.5 (180) -> 11.0 (30.1) |

`check_many`, one person and k objects taken at random (medians):

| k | Jira statements | Jira PostgreSQL | Jira SQLite | Confluence statements | Confluence PostgreSQL | Confluence SQLite |
|---|---|---|---|---|---|---|
| 10 | 28 -> 7 | 18.5 -> 5.8 | 18.2 -> 7.8 | 112 -> 10 | 63.7 -> 13.8 | 36.0 -> 10.6 |
| 25 | 28 -> 7 | 22.6 -> 9.0 | 15.7 -> 8.3 | 125 -> 10 | 87.6 -> 25.4 | 53.0 -> 22.6 |
| 50 | 30 -> 8 | 29.5 -> 14.7 | 19.8 -> 12.0 | 129 -> 11 | 122 -> 46.2 | 79.2 -> 42.0 |
| 200 | 32 -> 11 | 54.8 -> 37.4 | 48.2 -> 35.4 | 129 -> 17 | 266 -> 193 | 207 -> 158 |
| 500 | 36 -> 11 | 104 -> 79.9 | 87.9 -> 78.8 | 164 -> 22 | 546 -> 425 | 478 -> 415 |

"Who can see this page" (`expand`), PostgreSQL: level 1 15.7 -> 9.1, level 8 36.7 -> 10.9, level 40 135 -> 15.4; Jira 24.2 -> 14.4.
With 40 batches per size a p99 is the slowest one; two of Jira's on SQLite got slower (k 50: 52 -> 83, k 200: 96 -> 111).
Asked again (`jira-again`): 116 -> 56 and 98 -> 107, medians as above. So k 200's worst batch did not improve there.
The PostgreSQL rows for levels 2 and 8 ran in a busier minute. All: `timings.jsonl`.

## What was built
1. **One statement per step, not per relation.** `src/zanzibar/bitmapengine/storage.py::BitmapView.obj_many` reads all the
   relations an object's answer needs; `src/zanzibar/bitmapengine/objects.py::Cone` asks it for the next objects.
2. **Statements are put together once** and get their values, the store id too, as parameters. Building six statements anew
   took 1.0 to 1.15 ms; a kept one takes 0.06 ms on SQLite and 0.17 ms on PostgreSQL to send.
3. **The chain of parents in one recursive statement**, `BitmapView.ancestors`: it is why depth costs nothing.
4. **A large rebuild analyzes all three tables**, not one. Without statistics PostgreSQL read every row of a type: at a tenth
   of the size a level 1 check took 129 ms before and still 62 ms after; with them 8.4 and 2.2 ms.

## The two ideas for depth
- **The chain in one statement: built.** It costs a statement and saves one per level after the second, so it pays from level 4: at
  level 8 about 5 statements, at level 40 about 37 (REASONED from the pinned counts). *Why it is safe*
  (REASONED, and tested with a hint made wrong on purpose): it only says what to read EARLY. The answer still goes from
  parent to parent by the rows themselves, in the same snapshot, and a page the climb missed is read when it is reached.
  The climb ends at a page with two parents or a wildcard one, since SQL cannot look into a compressed bitmap of several values.
  One trap: a check that stops at the first grant must not look for one on a page that was only read ahead (a false ALLOW).
- **Stopping early on the page's own restriction: not built.** The prototype (`early_stop.py`) was slower in every cell,
  SQLite, full size, now -> with early stop: level 8 allowed 3.23 -> 4.34 ms, denied 2.32 -> 2.74 (8 -> 7.1 statements); level 40
  denied 6.25 -> 8.07; Jira allowed 1.28 -> 1.61. With the chain already in one statement there is one statement
  left to save, and working out "cannot change any more" after each step costs more than that.

## The rule for batches
What is wanted of more than 50 objects gets a statement of its own; only smaller lists share one. The earlier trap (READ in the task:
200 scattered pages, 654 ms against 366) was reproduced as a plan: PostgreSQL runs a large `UNION ALL` under a `Gather`, and
starting the workers takes about 44 ms. `relation IN (...) AND object IN (...)` on one table is a single index scan, with no
workers even at 500 objects. Tested by counting statements and looking at what shares one, not by time.

## Limits
- A check on a level 2 page pays one statement for a climb of one page. A tree in which most pages have two parents
  is read level by level, as before, plus one wasted statement per read.
- A store object opened anew costs 3 statements and 5 to 6 ms more on PostgreSQL, as before: that part was not touched.
- The gain in a batch shrinks with its size (500 pages: 22 % on PostgreSQL, 13 % on SQLite): the rest is reading rows, not statements.
- The climb reads bytes 8, 9, 16 and 17 of a stored bitmap of one value; both `SetOps` write the same standard format
  (`tests/test_bitmap_one_statement.py` climbs over every size of ordinal, and past everything that is not one value).
- A view built by an older version has no statistics on the two row tables until PostgreSQL's autovacuum or the next rebuild.

## Again
`docs/evidence/roaring-faster-check-2026-12-24/`: `worlds.py` builds the worlds, `timings.py` asks two trees, `early_stop.py`
is the prototype that lost. Tests and sabotages: `tests/test_bitmap_one_statement.py`.
