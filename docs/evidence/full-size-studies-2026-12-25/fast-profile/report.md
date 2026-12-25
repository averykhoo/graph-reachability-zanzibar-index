# Where 3a+3b spends its time, how low it can go, and what gets it there

> **FROZEN** 2026-12-25: a study report filed as its author left it, not yet independently checked. Raw logs were not kept; quoted output is in the text. Rows: `TK-349`, `TK-353`.

Base: the 3a+3b prototype (evidence copy `step3.py`, code `RpMAG`; Confluence with step 4, `RpMAGZN`) on 229a5d9.
All in `/tmp/claude-0/s/625499367457/scratchpad/notes/fast-profile/`. Nothing in the repo changed. No commit.
CPU = client process + PostgreSQL backend, median of 3 interleaved rounds. Labels: RUN, READ, REASONED.

## Answer

1. Most of the glue's cost after 3a+3b is not the graph. It is asking for the same rows again and again, one small
   statement at a time, through the ORM. [RUN]
2. Holding ONE write's rows in memory and sending the net change once, before the commit, cuts CPU 3x to 13x on SQLite and
   3x to 12x on PostgreSQL (with the two PostgreSQL fixes below), with the same tables row for row. [RUN, 20 write
   steps compared on each database]
3. What is left is 1.2x to 8x the floor on Jira, 1.5x to 13x on Confluence. The big ratios are small writes: 9 to 42 ms
   against a floor of 1 to 6. [RUN]
4. **No hub cut is needed.** Nothing here cuts a node, reads live counts, changes a stored row or changes a check. [RUN for
   rows; READ for checks: the read path is untouched]
5. On PostgreSQL two things cost more than all the Python and are small, separate fixes: the foreign-key scan (TK-353) and
   looking nodes up by a list of 4-part tuples. [RUN]

**This is a prototype, not a build.** Test state is under "Correctness"; it has known holes.

## Correction: some numbers were thrown away

Half way through I scaled CPU by a small calibration loop whose reference was a running minimum. One bogus reading drove it to
0.0, so every figure scaled with it was wrong. Those files are in `void/`. **Every ms below that is not marked otherwise is
from `fin.jsonl`** (table `fin-table.txt`), measured again with a constant reference (2.65 ms; 800 loops gave a minimum of
2.62). Raw CPU is kept beside it. No sample was discarded.

## 1. Where the time goes in 3a+3b [RUN]

Share of CLIENT CPU by layer (1 ms sampler, `p[a-f].jsonl`; shares, not ms, because sampling adds overhead):

| write (SQLite) | our Python | SQLAlchemy + SQLModel | driver + SQLite |
|---|---|---|---|
| new issue, 300 | 9% | 72% | 18% |
| new issue removed, 300 | 12% | 75% | 13% |
| level change, 300 | 6% | 79% | 15% |
| widest join, 300 | 30% | 43% | 27% |
| widest join, 1,000 | 31% | 42% | 27% |
| narrow join, 300 | 17% | 55% | 27% |
| Confluence site join | 12% | 82% | 7% |
| Confluence page restriction | 17% | 70% | 13% |

On PostgreSQL the split of the client part is similar (SQLAlchemy 41% to 79%); the server is 25% to 68% of the total.

By purpose, largest first (ms in the sampled runs, SQLite, 300 issues unless said):

| write | purposes |
|---|---|
| new issue | user edges 125, evaluate 85, derived edges 63, outbox 40, nodes 18, commit 14 |
| new issue removed | user edges 153, garbage collection 149, evaluate 87, derived 85, outbox 57 |
| same, 1,000 issues | garbage collection 373 (3,650 statements), user edges 152 |
| level | evaluate 20, user edges 19, nodes 18, derived 17 |
| widest join | evaluate 87, garbage collection 45, derived 34, residue 30 |
| widest join, 1,000 | evaluate 431, garbage collection 193, derived 179, residue 97 |
| Confluence restriction | derived 392, evaluate 185, garbage collection 154, outbox 67 |

Three causes explain most of it:
- **Re-reading.** Widest join at 1,000 issues reads 460,260 distinct closure rows to change 2,893. New issue is handed
  20,542 rows and needs 3,433. [RUN, `cap-*.json`]
- **ORM entities and statement building** for rows that are only looked at.
- **Garbage collection asks about objects that cannot have died**, and asks "does any residue name this person" by fetching
  every object that does (`_keys_referencing`), which grows with the number of issues.

## 2. The floor [RUN]

`floor.py` replays the captured row change with the raw driver in one transaction. `wr` = the writes plus the old rows any
method must read; it does NO thinking, so it cannot quite be reached.

SQLite, ms:

| write (do / undo) | 3a+3b | one write in memory | floor | gap before -> after | statements |
|---|---|---|---|---|---|
| new issue, 300 | 292 / 397 | 62 / 72 | 27 / 25 | 11x / 16x -> 2.3x / 2.8x | 458 / 1,409 -> 55 / 82 |
| level, 300 | 81 / 76 | 16 / 16 | 5 / 8 | 15x / 10x -> 3.0x / 2.0x | 256 / 237 -> 42 / 56 |
| widest join, 300 | 201 / 206 | 51 / 58 | 8 / 12 | 24x / 18x -> 6.1x / 5.0x | 136 / 139 -> 58 / 79 |
| narrow join, 300 | 51 / 51 | 9 / 10 | 2 / 1 | 32x / 39x -> 5.8x / 8.0x | 107 / 110 -> 35 / 55 |
| new issue, 1,000 | 296 / 591 | 67 / 82 | 31 / 29 | 10x / 21x -> 2.2x / 2.9x | 458 / 3,650 -> 55 / 83 |
| level, 1,000 | 92 / 82 | 23 / 18 | 12 / 11 | 8x / 7x -> 2.0x / 1.6x | 259 / 262 -> 44 / 61 |
| widest join, 1,000 | 672 / 652 | 202 / 194 | 38 / 37 | 18x / 18x -> 5.4x / 5.2x | 262 / 267 -> 131 / 159 |
| narrow join, 1,000 | 121 / 123 | 29 / 30 | 5 / 5 | 24x / 23x -> 5.6x / 5.7x | 113 / 116 -> 39 / 59 |
| Confluence site join | 200 / 185 | 16 / 16 | 1 / 1 | 167x / 154x -> 13x / 13x | 904 / 834 -> 130 / 146 |
| Confluence restriction | 684 / 640 | 125 / 131 | 24 / 27 | 28x / 23x -> 5.1x / 4.8x | 1,950 / 1,952 -> 191 / 182 |

PostgreSQL, client + server ms. First column: tables as shipped. The rest: composite key (4b) and the two settings (4d).

| write (do / undo) | 3a+3b as shipped | 3a+3b, fixed tables | one write in memory | floor | gap after |
|---|---|---|---|---|---|
| new issue, 300 | 600 / 1,341 | 596 / 650 | 164 / 132 | 135 / 65 | 1.2x / 2.0x |
| level, 300 | 136 / 533 | 118 / 136 | 26 / 35 | 13 / 21 | 1.9x / 1.7x |
| widest join, 300 | 485 / 453 | 461 / 514 | 109 / 103 | 37 / 24 | 3.0x / 4.2x |
| narrow join, 300 | 90 / 85 | 89 / 93 | 21 / 22 | 6 / 4 | 3.4x / 5.5x |
| new issue, 1,000 | 563 / 4,481 | 582 / 1,455 | 183 / 127 | 145 / 64 | 1.3x / 2.0x |
| level, 1,000 | 317 / 1,566 | 149 / 151 | 30 / 46 | 16 / 24 | 1.8x / 1.9x |
| widest join, 1,000 | 1,873 / 2,313 | 2,114 / 1,865 | 372 / 325 | 123 / 76 | 3.0x / 4.3x |
| narrow join, 1,000 | 239 / 207 | 294 / 267 | 56 / 54 | not measured | |
| Confluence site join | not in this table's setup | 350 / 336 | 42 / 41 | 5 / 4 | 7.9x / 11.6x |
| Confluence restriction | not in this table's setup | 1,448 / 1,602 | 248 / 353 | 112 / 228 | 2.2x / 1.5x |

(As shipped, 1,000 issues: 2 rounds. "Fixed tables" alone does not speed up joins; the differences there are noise.)

Row writes themselves are the wall for a new issue: 3,999 closure rows and 3,999 outbox rows. Going lower means writing fewer
rows, not faster code. [REASONED]

## 3. What each change is worth [RUN unless said]

ms saved per write from the step before, SQLite, 300 issues (do):

| change | new issue | level | widest | narrow |
|---|---|---|---|---|
| **A. one write in memory, sent once** (`m`) | 205 | 59 | 97 | 35 |
| B. read the whole write's rows together, bulk inserts by the raw driver (`w`,`r`) | 15 | 5 | 8 | 1 |
| C. for up to 8 named people, answer the plan step by step, no sets (`s`) | 8 | 1 | 34 | 4 |
| D. fixed SQL text, a list passed as ONE parameter (`j`) | 2 | 0 | 11 | 2 |

The small patches, without A (each alone against 3a+3b):

| patch | effect |
|---|---|
| g: collect only objects that LOST an edge, with an existence probe | widest 201 -> 154, narrow 51 -> 38; others within noise |
| k: "does any residue name this person" as one existence query | new issue removed 397 -> 289; 1,409 -> 397 statements |
| l: plain rows, not ORM entities, for look-only reads | new issue 292 -> 251, removed 397 -> 338; joins none |
| g+k+l | new issue 254 / 254, level 77 / 68, widest 163 / 156, narrow 36 / 38; new issue removed at 1,000: 591 -> 249 |
| n (PostgreSQL): names under one (predicate, type) as a list | widest 499 -> 310 at 300, 2,054 -> 1,481 at 1,000 |

g+k+l+n are about 60 lines and safe, but g+k+l reach 1% to 67% of what A to D save on SQLite, mostly 15% to 45%. A contains
g, k and l, so building them first is only worth it as a stopgap.

## 4. Ranked proposals

**a. One write in memory, sent once (A to D).** Per write and per store: nodes, closure rows with a record of which rows are
known complete, residues; flips are handed to the cascade in memory; before the commit, one set of multi-row statements. All
in one transaction, same SQL form on both databases, no new table. About 500 lines as a prototype. It replaces the write
plumbing 3a and 3b are being given now, so **decide before 3b is finished**: the batching by stratum stays, the reads and
writes under it change. [REASONED]
 What a build must get right, each seen here:
 - Anything else that reads those tables in the same transaction must trigger a flush first (done here with a session hook).
 - ORM objects a caller already holds must be expired after the flush. My first version did not, and the I13 check in
   `tests/test_cascade_quiesce_gc.py` caught a stale count. Fixed.
 - The outbox cursor is taken from memory before the rows have ids. [READ]
 - Savepoints inside a write are not handled: a rollback drops all memory. `remove_node` falls back to the old path.
 - The fan-out cap is checked after the region is loaded, not before, and the "materialised anyway" warning is not logged.
 - The Lean model describes the reads and writes one by one: needs an entry in `formal/CORRESPONDENCE.md` section 7. [REASONED]

**b. TK-353 without a big index (PostgreSQL).** Point the edge table's two foreign keys at (store_id, id) of the node table.
The existing edge indexes then serve the check. One unique index on node (store_id, id) replaces the one on (store_id).
 - Deleting 21 nodes at 1,000 issues: 3,522 -> 1.9 ms. New issue removed: 4,481 -> 1,252 ms; level undone: 1,566 -> 159.
 - Edge and node indexes: 230.3 -> 230.9 MB. The obvious fix, two more edge indexes: 282.8 MB for the same speed.
 - Upgrade: 1.8 s here for 3.6 million edges, one written step (`c.sql`); locks both tables while it runs. SQLite needs
   nothing for speed. Inserting 4,000 edges costs the same (54 vs 56 ms).
 - Independent of everything else. Do it first.

**c. Never look nodes up by a list of 4-part tuples (PostgreSQL).** 225 keys: 27.2 ms of server time against 1.1 ms as a name
list per (predicate, type). The same for 400 edge pairs: 32.0 against 1.3. Small, independent.

**d. Two settings for the write transaction (PostgreSQL): `SET LOCAL jit = off`, `enable_seqscan = off`.** Asking what 855
people-objects lead to (answer: nothing) made the planner expect 2.7 million rows and scan the whole edge table: 309 ms
against 1.5 by index. A form that forces the index still paid 24 ms to the JIT compiler. With both off, 3a+3b with g+k+l+n
went 1,363 -> 1,058 on the widest join at 1,000; plain 3a+3b did not move. I set them on the connection; the build should use
`SET LOCAL`, in `take_row_write_lock`. Alternative: the forced-index form plus `jit = off`.

**e. After that (not tried).** What remains on joins is our own Python (52% to 68% of samples) in evaluation and the cascade
loop. Next: load only the named people's residue membership from `zanzibar_residue_ref` instead of decoding whole lists, and
evaluate all objects of one plan together. Expect less than from A. [REASONED]

## Correctness

- **Same rows.** Digest of nodes, edges, residues, references, entities and outbox equal to 3a+3b after every step: new issue,
  level, widest, narrow at 300 and 1,000 issues, site join and restriction on Confluence, each done and undone: 20 steps, on
  both databases, on the final code (`dg.jsonl`). [RUN]
- **Tests with the patch loaded, SQLite** [RUN]: first set 16 failed, 171 passed; second set (overlapping) 10 failed, 216
  passed, matrix, lookup oracle, wildcard property and scope fuzz all green. Every failure read or placed:
  - 1 real bug (the stale count above), fixed, its module then 12 passed;
  - 4 checked the refusal's wording (fixed, module then 10 passed), 4 want the missing warning: the refusal or apply happened;
  - 1 wants an AssertionError and gets a KeyError for a key outside the component;
  - 1 expects two people to be passed on from a recursive component; the net change names only the one who changed, and the
    test's own answer grid passed before that line;
  - the others in the first set break or count a function the patch replaces, so **those guards do not guard this code** and
    must be rewritten for it. I read four of these, not each one.
- **Weak spot of that evidence.** The tests run with paranoia on, whose reads force a flush (19,278 in the second set). So
  they mostly exercise the patch in small pieces, not the long in-memory path. The digests do exercise it, on those 20 steps only.
- `test_hypothesis.py` and `test_lookup_hypothesis.py`: 60 passed. [RUN]
- No PostgreSQL test run, no concurrency test, no Lean.

## Files
`mem.py` the in-memory write; `patches.py` g k l n; `floor.py`, `capture.py`; `fp.py` measuring; `c.sql` composite key;
`del.py`, `explain2.py`, `pair2.py` PostgreSQL findings; `fin.jsonl`, `fin-table.txt` numbers; `t2.log`, `t4.log`, `t5.log` tests.
