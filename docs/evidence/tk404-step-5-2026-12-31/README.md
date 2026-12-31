# TK-404 step 5: the very wide writes without the change log, and what the set write still adds

FROZEN 2026-12-31: evidence measured on f7cc6d5. Not edited afterwards.

B is f7cc6d5 (TK-403 steps 1 and 2 in, cascade fed from memory, no log). P is B plus the prototype of the set write
(`prototype.patch`, one untracked module, not for merge). Labels: first-hand (run by the agent that wrote this),
READ (another doc), REASONED. One 4-core box, SQLite, Python 3.13, one timed process at a time, no tests beside.
Sites: Jira scale 0.05 and 0.2 (group of 278 gets a project), Confluence 0.05 and 0.2 with 5% restricted (group gets
a space; a page with many pages under it is restricted). The databases were built at 7ca35e7; every run works on a
copy, which gets the column `zanzibar_store_v2.change_seq` added (`run.py`). The originals are not written.

## 1. Before and after (first-hand)

Wall seconds, in / out. CPU time is within 1% of wall (`table.txt`). Extra MB is peak RSS above the RSS before the
action. 0.05 worlds: mean of two runs; 0.2: one run. "With log" columns: READ,
`docs/tk403-bulk-write-design-2026-12-30.md` section 3 and 1.3 (same box and databases, tree 7ca35e7, log on).

| write (pairs in) | with log: shipped then | with log: set prototype | B | P | B extra MB | P extra MB | file growth B / P |
|---|---|---|---|---|---|---|---|
| Jira 0.05 (4.77 M) | 210 / 227 | 86 / 102 | 134 / 153 | 74 / 87 | 145 / 57 | 191 / 45 | 1.1 / 1.0 MB |
| Jira 0.2 (15.1 M) | 792 / 904 (step 1 only) | 324 / 442 | 535 / 656 | 255 / 413 | 202 / 216 | 511 / 250 | 6 / 6 MB |
| Conf 0.05 space (0.59 M) | 25 / 27 | 14 / 15 | 22 / 23 | 15 / 16 | 79 / 12 | 71 / 6 | 0.5 |
| Conf 0.2 space (3.07 M) | not measured | not measured | 161 / 136 | 116 / 109 | 64 / 131 | 177 / 140 | 2.3 |
| Conf 0.05 page restrict / undo (0.14 M) | 8.1 / 9.0 | 5.8 / 6.9 | 5.5 / 6.6 | 4.4 / 4.5 | 62 / 4 | 23 / 10 | 0.1 |
| Conf 0.2 page restrict / undo (0.94 M) | 70 / 71 (steps 1, 2) | 62 / 76 | 40 / 44 | 40 / 36 | 101 / 18 | 145 / 6 | 1.1 |

The two 0.05 runs differ by up to 20% (page undo 5.0 and 8.2 s). Database growth with the log on was nearly all log:
11.0 GB of 11 GB on full Jira (READ, `docs/evidence/m2-graph-trials-2026-12-29/README.md`). Without it the file
grows by megabytes.

## 2. Where B's time goes (first-hand)

Exclusive wall seconds from timers around a few functions (`run.py::timed`), as shares. `timing.txt` has all.

| phase | Jira 0.05 in / out | Jira 0.2 in / out | Conf 0.2 space in / out | Conf 0.2 page in / out |
|---|---|---|---|---|
| send pair sets (`Overlay._send_edges`, `_insert_edges`) | 36 / 35 | 45 / 42 | 24 / 31 | 18 / 10 |
| derived edges, one pair at a time (`_change_edges_from_unreached`) | 23 / 19 | 18 / 15 | 18 / 18 | 18 / 20 |
| cascade: read operands (`blocks._read`) | 17 / 17 | 16 / 13 | 34 / 31 | 36 / 40 |
| cascade: records, nodes, GC | 8 / 10 | 7 / 11 | 8 / 8 | 10 / 11 |
| closure of the stored edge | 6 / 10 | 5 / 11 | 0 | 0 |
| cascade: hear and map changes | 7 / 7 | 5 / 4 | 8 / 6 | 5 / 5 |
| tell the cascade (`unheard.add`) | 2 / 2 | 3 / 3 | 1 / 1 | 1 / 1 |
| decide (the set operations) | 2 / 1 | 1 / 1 | 3 / 3 | 5 / 5 |

SQL is under 3% of the wide writes. py-spy (`profile.txt`, profiled runs, 0.05 and Conf 0.2): `PairSets._apply_out`
is 11 to 19% of samples (the `reach_out` rows of the same subjects are rewritten at every send), `Overlay.set_node`
6 to 8% innermost, ORM / SQLModel frames 8 to 16% innermost.

## 3. A one-number change measured beside it (first-hand)

`overlay.PAIRS_IN_MEMORY` (pairs waiting before a send), 50,000 today, set from outside (`run.py --bound`).

| write, in / out | 50,000 | 200,000 | 1,000,000 (0.05 only) |
|---|---|---|---|
| Jira 0.05 s | 134 / 153 | 108 / 117 | 101 / 131 |
| Jira 0.05 extra MB | 145 / 57 | 323 / 136 | 1459 / 924 |
| Jira 0.2 s | 535 / 656 | 494 / 489 | |
| Jira 0.2 extra MB | 202 / 216 | 387 / 219 | |
| Conf 0.05 space s | 22 / 23 | 18 / 16 | 15 / 16 |
| Conf 0.2 space s | 161 / 136 | 112 / 120 | |
| Conf 0.2 space extra MB | 64 / 131 | 325 / 57 | |

At 200,000 the stored state equals the default's (Jira 0.05 and Conf 0.05 grant, `equal.txt`). The test suite was not
run with the constant changed.

## 4. Full size (REASONED, not run)

A straight line in pairs through the 0.05 and 0.2 points (`extrapolation.txt`). Pairs at full size: 63.6 M Jira,
12.17 M Confluence (READ). The trials with the log took 4,190 / 6,160 s and 1,157 / 1,272 s on another, shared box
(READ, the trials README above; its removal also had the statement growth that step 1 has since removed).

| full size, in / out | with log (trial, measured) | B | P | B at 200,000 |
|---|---|---|---|---|
| Jira 1,000,000 issues | 4,190 / 6,160 s | 2,400 / 3,000 s | 1,100 / 1,900 s | 2,300 / 2,200 s |
| Confluence 600,800 pages | 1,157 / 1,272 s | 670 / 550 s | 490 / 450 s | 460 / 500 s |
| Jira extra memory | 0.68 / 0.69 GB | 0.5 / 1.0 GB | 2.0 / 1.2 GB | 0.7 / 0.6 GB |
| Confluence extra memory | 0.08 / 0.11 GB | under 0.6 GB | about 0.6 GB | under 0.6 GB |

The memory lines are weak: two noisy points (the Confluence lines even cross zero), and peak RSS depends on what the
allocator had already freed. Scaling the trial's Confluence times by B over "with log" at 0.05 (0.87) would give
1,000 / 1,100 s instead of 670 / 550: the two methods disagree by up to 2 times there.

## 5. The prototype: what was ported and checked (first-hand)

Ported from the TK-403 spike: the set write of one closure block and of a key's derived people. Removed: everything
that wrote or read log rows. New: `feed_sets`, which gives the cascade's memory (`unheard`) a set of subjects per
object in one union; the cascade hears and maps them as shipped. 522 lines with docstrings (`prototype.patch`).

* Stored state equal to B (`dump.py`: `reach_in` decoded, `reach_out`, `reach_where`, family, node, residue rows):
  Jira 0.05 grant, Conf 0.05 space and page, each after in and after in and out: 6 of 6 EQUAL (`equal.txt`).
* Planted difference (one subject left out of one row block, `plant.py`, Jira 0.01): DIFF in `reach_in` and
  `reach_out`.
* `fuzz.py` against B and `tests/oracle.py` after every operation, paranoia `full` (so every changed pair must have
  been told to the cascade), all thresholds zero: seeds 0-39, and 40-79 with tiny row layouts, pass. With one
  object's change not told to the cascade it failed at seed 0 (`InvariantViolation`).
* 660 tests (matrix, `tk339`, `tk349*`, `tk383*`, `tk403*`, `tk404*`, wildcard property, changes stream) with P forced
  on: 615 passed, 45 failed (`tests-proto.txt`). REASONED from the assertions: order of the reported changes,
  statement-count guards, tests whose premise is the per-pair path (a cut or a wait inside it), and sabotage tests
  whose patched function P goes round. Not proved one by one.
* Known gaps of P: `PathCountExceeded` is raised mid-write; pending rows do not mark the overlay as waiting.

## 6. Recommendation (REASONED from the above)

**Do not build the set write now.** On Confluence raising one constant gives what the prototype gives. On Jira the
prototype is still 2 times faster in and 1.2 times out than B at 200,000 (full size, extrapolated: about 1,100 against
2,300 s in, 1,900 against 2,200 s out), needs about 2 GB extra on the way in, is about 500 lines of a second write
path (size L with the tests to re-aim) where a mistake is a stale ALLOW, and needs a `formal/CORRESPONDENCE.md`
section 8 entry (same final state and same names told to the cascade, computed another way; no definition changes).
P's removal is held back by its own node collection (36% at 0.2, against 11% in B), which a build might fix.

Cheaper candidates, with what was measured:

| candidate | measured | size |
|---|---|---|
| 1. raise `PAIRS_IN_MEMORY` to about 200,000 | -8% to -31% on the wide writes, -5% on the page; +0.2 to 0.3 GB at these sizes | one line; choose the number against the memory bound, on PostgreSQL too |
| 2. one node-count update per node, or a cheaper `Overlay.set_node` | `set_node` is 6 to 8% of samples (upper bound of the gain) | S |
| 3. read operand nodes as columns, not ORM objects | ORM frames 8 to 16% of samples; "read operands" is 31 to 40% on Confluence | S to M |

Neither the prototype nor any of these reaches minutes at full Jira.

## Not checked

Anything at full size; PostgreSQL (no timing, no test of P there); P with the larger bound; 100,000 as the bound; the
suite with the bound raised; joins and leaves beyond the smoke at 0.01 (P does not take them, they are under its
thresholds); formal conformance.

## Files

`run.py` (one write on a copy, both halves, timers), `timing.sh`, `equal.sh`, `dump.py`, `plant.py`, `fuzz.py`,
`bulk_plugin.py` (`pytest -p`), `inner.py` (py-spy raw to shares), `prototype.patch`; outputs `*.txt`. The scripts
expect the databases in `/var/tmp/bulkspike_data` and are run from the worktree root with `PYTHONPATH=$PWD:$PWD/src`.
