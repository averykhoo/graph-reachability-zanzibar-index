# A smaller closure for the graph index: slim rows, own compressed blocks, or stop (TK-350, 2026-12-24)

> **ACTIVE-PLAN.** Row: `TK-350` (it covers `TK-240`). Related: `docs/graph-columnar-2026-12-24.md` (products, not repeated here), `TK-349`.
> Prototype: `benchmarks/closure_blocks_probe.py`; controls: `tests/test_tk350_closure_blocks.py`; every raw number:
> `benchmarks/results/tk350_closure_blocks_2026-12-24.json`. No source under `src/` changed.
> Labels: **RUN** (executed, literal numbers), **READ** (first-hand in the code), **REASONED**. SQLite 3.55, PostgreSQL 16, Python 3.13,
> closures from the shipped bulk build. CPU times come from a shared machine: read them as rough ratios.

## 1. Recommendation: stop. Build neither now

- **B, slim rows: no.** They save 60% on SQLite but only **20% on PostgreSQL**, the server: 121.7 to 97.1 bytes per pair (RUN). The 53% in `TK-240`
  was a SQLite number. That does not pay for a hand migration.
- **C, own blocks: it works, and it is about 400 times smaller** (121.7 to 0.29, RUN), with one statement per check and the same pairs after
  every tested history. It is on the shelf, not on the plan.
- **The number that decides it: building the index needs 441 to 576 bytes of memory per pair** (RUN). That is 2.0 to 2.6 TB at 4.5 billion pairs
  (REASONED), next to 548 GB of disk today. C removes the disk and leaves the higher wall standing. At sizes the builder can reach, the disk is affordable.
- **Do this first, it is bigger than B and needs no new shape: the outbox.** The bulk build leaves one outbox row per pair, 151 bytes on PostgreSQL,
  **more than the closure's own 122** (RUN). `src/zanzibar/graphindex/outbox.py::prune_outbox` removes them; nothing calls it (READ).
- **Build C later only if all three hold:** `TK-349` has landed; the bulk build streams; and the roaring engine's full-size run
  (`TK-334`) is too slow, so that a store of pairs is needed at that size at all.

## 2. The three shapes

- **A, today.** `zanzibar_edge`: surrogate `id`, `store_id` text, three indexes (two and the row id on SQLite). Store id `gidx`, 4 letters: a UUID adds
  32 bytes to each stored copy (REASONED).
- **B, slim.** `(subject_id, object_id, direct, paths, derived)`, primary key on the pair, one index `(object_id, subject_id)`, `WITHOUT ROWID` on SQLite.
  No store id is needed: a node id belongs to one store (READ, `models.py::Node.id`).
- **C, blocks.** `closure_block(store_id, first, n, payload)`: 4,096 sorted pairs, delta coded, `zlib`, counts and flags kept, stored once per
  direction. `closure_change(store_id, pair, direct, paths, derived)`: the ABSOLUTE state of each pair changed since, once per direction, with 0
  paths meaning "gone". One statement reads both. `merge` rewrites a block when enough changes wait for it, one block at a time.

**Bytes per pair, tables and indexes, after VACUUM** (RUN; PostgreSQL `VACUUM FULL`):

| world (1,000 people unless said) | pairs | A SQLite / PG | B SQLite / PG | C SQLite / PG | C, random node ids | outbox SQLite / PG |
|---|---|---|---|---|---|---|
| Jira scoped, 100 issues | 429,629 | 57.0 / 122.0 | 22.9 / 97.3 | 0.33 / 0.57 | 1.18 / 1.26 | 79.9 / 150.2 |
| Jira scoped, 300 issues | 1,146,632 | 57.1 / 121.8 | 23.0 / 97.2 | 0.28 / 0.38 | 1.44 / 1.30 | not run |
| Jira scoped, 1,000 issues | 3,642,500 | 57.7 / 121.7 | 23.1 / 97.1 | 0.26 / 0.29 | 1.58 / 1.56 | 80.7 / 151.2 |
| Jira team, 738 issues | 2,162,262 | 57.3 / 121.8 | 23.1 / 97.1 | 0.22 / 0.28 | 1.46 / 1.16 | 80.2 / 150.8 |
| Jira team, 2,408 issues | 5,737,787 | 58.2 / 121.8 | 23.3 / 97.1 | 0.16 / 0.19 | 1.52 / 1.52 | 81.6 / 151.0 |
| Confluence, 200 pages, 100 people | 28,870 | 53.3 / 127.4 | 21.6 / 99.3 | 1.28 / 3.41 | 2.70 / 6.53 | not run |
| Confluence, 200 pages, 300 people | 41,154 | 54.7 / 125.6 | 22.5 / 98.9 | 1.10 / 2.59 | 2.49 / 5.38 | 79.7 / 153.7 |

- **Squeezing B on PostgreSQL:** second index on the object alone 82.0; plain pairs also stored with NULL counts 72.6, so 40% at best (RUN, 1,000 issues).
  A PostgreSQL row costs about 28 bytes before any column (REASONED).
- **Block size** (RUN, 1,000 issues, PG): 1,024 pairs 0.55, 4,096 pairs 0.29, 16,384 pairs 0.18.
- **Two cautions on C's ratio.** The worlds are synthetic, and equal teams compress well. Node ids in random order cost about 5 times more; a live
  index sits between the two (REASONED). The Confluence worlds are tiny (their bulk build took over 130 CPU s), so
  half-empty pages weigh on their figures.

**At 4.5 billion pairs, PostgreSQL (REASONED, the 1,000-issue figures stretched about 1,200 times):**

| | A | B | C |
|---|---|---|---|
| closure on disk | 548 GB | 437 GB (327 GB squeezed) | 1.3 GB; 7 GB with random ids |
| waiting changes | none | none | up to 13 GB if every block waits at 63 changes of 94 bytes |
| outbox until pruned | 680 GB | the same | the same |
| memory of today's bulk build | 2.0 to 2.6 TB | the same | the same until rewritten; loading sorted pairs into C took 10 MB over idle (RUN) |

## 3. Reads and writes

**Reads, Jira scoped, 1,000 issues** (RUN; every question is 1 statement in every shape; bytes are database pages touched; CPU is client plus server):

| question | answers | A SQLite / PG | B SQLite / PG | C SQLite / PG |
|---|---|---|---|---|
| check, bytes | | 18 KB / 29 KB | 12 KB / 29 KB | 21 KB / 57 KB |
| check, CPU | | 3 / 35 µs | 3 / 35 µs | **440 / 536 µs** |
| what can X see, bytes | 3,639 | 176 KB / 368 KB | 60 KB / 115 KB | 21 KB / 59 KB |
| who can see Y, bytes | 195 | **1,022 KB / 1,623 KB** | 14 KB / 37 KB | 20 KB / 57 KB |

- **C keeps checks constant-cost and lookups answer-sized**, the owner's gate: one statement, one block to unpack, whatever the store's size. But unpacking 4,096 pairs in Python costs about 15
  row probes on PostgreSQL and over 100 on SQLite. Blocks of 1,024 halve that on SQLite (80 against 161 µs, 100 issues) and hardly help on PostgreSQL (540 against 582 µs), where planning the
  statement is a large part: 168 µs unprepared, 39 µs prepared (RUN, the statement alone).
- **"Who can see Y" is A's weak read**, since its object index does not hold the subject. B's gain there is an index choice: A could have it too (REASONED).

**Routine writes** (RUN; the net changes of real shipped writes, applied in one transaction; log bytes are SQLite's WAL / PostgreSQL's WAL with
`full_page_writes` off; "merge" is the worst case, merging after this one write):

| write (world) | pairs changed | rows A and B / C | A log | B log | C log | C merge: blocks, log, CPU |
|---|---|---|---|---|---|---|
| new issue (scoped, 1,000 issues) | 3,999 | 3,999 / 7,998 | 17.4 / 1.23 MB | 17.0 / 0.82 MB | 0.19 / **1.63 MB** | 833, 0.75 / 1.12 MB, 2.1 s |
| team member added (same) | 432 | 432 / 864 | 5.8 / 0.13 MB | 4.7 / 0.10 MB | 0.03 / 0.18 MB | 140, 0.25 / 0.23 MB, 0.2 to 0.3 s |
| security level set (same) | 589 | 589 / 1,178 | 4.6 / 0.04 MB | 2.1 / 0.04 MB | 0.04 / 0.26 MB | 320, 0.79 / 0.33 MB, 0.6 to 0.7 s |
| team member removed (team world) | 42 | 42 / 84 | 161 / 2.4 KB | 107 / 2.4 KB | 4 / 17 KB | 18, 144 / 53 KB, 0.03 to 0.1 s |

- **Pages written after a checkpoint count too.** With `full_page_writes` on and a checkpoint before each write, a new issue (100-issue world) logs
  8.7 MB in A, 8.2 MB in B, 1.6 MB in C plus 1.1 MB of merge (RUN). So C writes more than A between checkpoints and less just after one.
- **A steady stream** (RUN, 200 cloned new issues, every fifth takes an older one back; 100-issue world, PostgreSQL; C merges every 10 issues, only blocks
  with 64 or more changes waiting). Log per issue: A 1.26, B 0.86, C 2.07 plus 0.45 MB. CPU per issue: A 68, B 46, C 118 plus 108 ms. At most 1,150 change
  rows waited; each changed pair made 17 pairs be repacked. C ended at 0.56 bytes per pair, but at **172 before the first VACUUM** (A: 148): C needs
  autovacuum to keep up, and until then "what can X see" touches as many dead pages as A.
- **Confluence writes are narrow here:** adding a page changed 20 to 194 pairs, restricting one 14 to 70 (RUN, 200 pages).
- **The shipped write around it dwarfs all this:** that one new issue is 48,849 statements, that one team add 819,160 (RUN).

## 4. Does it stay right?

`tests/test_tk350_closure_blocks.py`, green on SQLite and PostgreSQL (RUN). A random history of 60 writes goes through the SHIPPED index; every shape
follows it with merges at random moments. After each write, and again after each merge, every changed pair is checked; the full closure with counts
and flags is compared in both directions. The big worlds repeat both comparisons.

- Permanent controls, each refused: removals lost, one change dropped by a merge, changes cleared but not folded in, one direction merged,
  waiting changes ignored. Eight edits of the script were red too (outputs in the test's docstring).
- **The trap is real:** a reader that takes the block in one statement and the changes in the next is fooled by a merge committed in between, and
  answers ALLOW for a removed pair (RUN, `test_sabotage_two_statement_read_hides_a_removal`). The single statement is not.
- Not tested: two writers at once, a merge racing a writer, a crash in the middle of a merge.

## 5. What putting it in the product would cost (READ, unless marked)

| area | B, slim rows | C, blocks |
|---|---|---|
| Queries on the edge table: 26 places | all lose `Edge.store_id == ...` | all move behind a new seam |
| - `core.py`: 15, in `::ReachabilityIndex` (add, remove, cycle probe, fan-out count, lookups, `remove_node`) | small edits | the write path reads whole sides instead of 400 pairs per statement |
| - `wildcard.py`: 4 (`_check_internal`, `_forward_names`, `_reverse_names`, `_neighbour_entities`) | the check selects `Edge.id`: change it | up to 4 or more blocks per check; name lookups **join `Node` in SQL** and would need a second statement, so a second snapshot |
| - `processor.py`: 2, "direct edges into this object" | none | unpacks a side to find a few direct pairs |
| - `invariants.py`: 3, `bulk_build.py`: 1, `store/build.py`: 1 | store-wide reads must join `Node` | same, plus the paranoia guard, which watches `Edge` rows being flushed |
| Locking | as today | the merge must hold `::ReachabilityIndex._lock_store`: otherwise it deletes a newer change it never read (REASONED) |
| Transactions, rollback | as today | same tables, same transaction, so rollback works (RUN in the test); every read must stay ONE statement |
| Bulk build | same builder, other table | same builder; writing is easy, the memory is not solved |
| Lean | representation only, below the model; `CORRESPONDENCE.md` and the state extractor follow | the same for blocks; "a merge changes no answer" is new and needs a lemma or an entry in section 7 there |
| Public surface | `zanzibar.graphindex.Edge` loses `id` and `store_id` | `Edge` disappears |
| Size (REASONED) | M | L to XL, 1,500 to 2,500 lines with tests |

**Moving an existing database (REASONED; there is no migration tool in the repo).** Both: stop writers, take the store lock, then either
`src/zanzibar/store/build.py::rebuild_index` from the tuples (needs the builder's memory) or a copy.
- B: `insert into ... select` ordered by the pair, build the second index, compare counts and a digest, swap the table in the same transaction. Needs room for
  both tables. SQLite: the same, or rebuild.
- C: stream `zanzibar_edge` in subject order and again in object order through the packer. 3.6 million pairs took 10 CPU s (RUN), so 4.5 billion need about
  3.5 CPU hours, plus one sort for the object order. Compare every pair in both directions before the old table goes.

## 6. What `TK-349` changes

`TK-349` re-checks only the changed people and reads whole sides at once. Its design draft reports, for a prototype, the widest team add falling from
616,081 statements to 6,004, and, with all three steps, a new issue from 53,855 to 6,671 (READ, branch `wt/glue`, not merged and not checked here).

- **Before it, C would make writes slower.** That widest team add asks 606,853 single checks (READ, `docs/graph-columnar-2026-12-24.md`). At 0.4 to 0.5 ms more
  CPU each, that is 4 to 5 CPU minutes more (REASONED).
- **After it, C's weak spot mostly goes:** a few thousand reads, many of whole sides, which is what a block is good at (21 to 59 KB against up to 1.6 MB).
- **It does not shrink anything**, and B neither needs it nor gains from it. So it moves C from "harmful" to "possible"; it does not make C necessary.

## 7. What would change the recommendation

- `TK-334` shows the roaring engine too slow at full size: then a streaming bulk build first, C second.
- Somebody runs a store that grew past the builder's reach by single writes, and disk is what hurts: C, after `TK-349`.
- A schema change to `zanzibar_edge` is needed for another reason: take B's columns along, for free.
- **Not known:** C on real tenant data; node ids as a live index hands them out; merges beside other writers; a Confluence closure of realistic size.
