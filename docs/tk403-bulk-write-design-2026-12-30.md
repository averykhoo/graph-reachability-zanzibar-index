# TK-403: bulk write of the graph index, design from a measured prototype (ACTIVE-PLAN, 2026-12-30)

FROZEN 2026-12-31 (session 2026-12-26a): below, the doc as it stood

> **Correction, 2026-12-31:** step 4, the set write, is not built: see
> [`docs/evidence/tk404-step-5-2026-12-31/README.md`](evidence/tk404-step-5-2026-12-31/README.md). The change log is
> removed, so every row-write estimate below (one log row per pair) is void.

> **Coordinator, 2026-12-30 (REASONED):** steps 1 and 2 are to be built now. Open call 1 (set write: build or shelve) is
> NOT settled: it is decided after TK-404 (outbox off by default), from a run of the prototype with the outbox off on the
> same reduced sites, because the two gains have only been measured apart. The prototype, scripts and raw logs are tracked
> in [`docs/evidence/tk403-bulk-write-2026-12-30/`](evidence/tk403-bulk-write-2026-12-30/README.md).

Tree: branch `wt/bulkspike`, nothing committed. Prototype: `src/zanzibar/graphindex/bulkproto.py` (untracked, kept as
`$S/bulkspike/prototype.patch`; `S` is the session scratchpad, which does not survive the machine).
Labels: **RUN** (a command run for this doc), **READ** (source or another doc), **REASONED**, **UNVERIFIED**.
All timings: this 4-core box, SQLite, one process, one timing at a time, Python 3.13.

## 0. Recommendation

**Build part.**

1. **Build now, steps 1 and 2** (both S, no algorithm change): bound `Overlay.alike`, and create a piece's derived nodes
   in one statement. They remove the statement growth that makes removal and "undo a restriction" expensive. RUN.
2. **Do not build the set write path (steps 3 and 4) now.** It works, it matched today's state and outbox on every
   world compared, and it makes the wide Jira write 2.0 to 2.4 times faster. That still leaves about 25 to 40 minutes
   at full size (REASONED), not minutes. It is a second write path through the part of the library where a mistake is
   a stale ALLOW, and several sabotage tests stop touching it. Build it if a wide write under about an hour has a
   named user; keep the patch until then.
3. **Do not change the outbox or any table.** Nothing measured needs it.

The earlier estimate "bulk evaluation takes the write to 5 to 15 minutes"
(`docs/tk403-outbox-format-opinion-2026-12-29.md` section 2, REASONED, UNVERIFIED there) is **not supported** by this
prototype: what remains after the set write is Python that is also per pair or per key (section 3).

## 1. Where the time goes today

Reduced sites: Jira scale 0.05 (6,368 tickets, group of 278, 4.77 M pairs), Confluence scale 0.05 with 5% restricted
(5,951 pages in the space; the restricted page's tree has 3,841 pages).

### 1.1 Microseconds per pair, by step (py-spy shares, innermost match, times the unprofiled us a pair). RUN

| step | Jira group in / out | Conf space in / out | Conf page restrict / undo | Jira join / leave | Conf join / leave |
|---|---|---|---|---|---|
| total us a pair | 44.0 / 47.6 | 43.2 / 45.4 | 57.0 / 63.3 | 364 / 452 | 893 / 866 |
| pair sets: decode, put, encode, upsert (`pairsets.py::PairSets.apply`) | 9.2 / 11.5 | 5.1 / 5.9 | 6.7 / 9.1 | 40 / 75 | 62 / 55 |
| cascade: hear and map deltas (`processor.py::_keys_heard`, `::_map_deltas_to_keys`) | 8.7 / 8.4 | 5.9 / 6.4 | 5.9 / 4.5 | 5 / 6 | 3 / 4 |
| outbox rows: build and insert | 7.2 / 7.5 | 6.2 / 6.4 | 5.9 / 7.0 | 9 / 7 | 18 / 10 |
| block read: pairs into the overlay (`blocks.py::_read`) | 5.2 / 7.7 | 6.3 / 6.3 | 7.5 / 3.0 | 50 / 48 | 196 / 217 |
| derived edges written one pair at a time (`blocks.py::_write`) | 3.8 / 2.5 | 3.3 / 2.5 | 2.7 / 4.1 | 16 / 14 | 18 / 12 |
| block read: nodes | 1.9 / 1.7 | 3.7 / 3.3 | 4.4 / 5.4 | 103 / 100 | 292 / 204 |
| GC and node upkeep | 2.5 / 2.6 | 3.3 / 3.7 | 4.2 / 4.9 | 11 / 12 | 13 / 18 |
| block decide (the set operations themselves) | 0.5 / 0.4 | 1.3 / 1.3 | 1.8 / 1.8 | 12 / 19 | 67 / 111 |
| everything else | 5 / 5 | 8 / 9 | 17 / 24 | 118 / 162 | 223 / 202 |

No step is more than a quarter of a wide write. Evaluation itself (the boolean logic) is 1 to 3% of it.
A join is bound by reading operands for every key it re-evaluates (nodes and pairs), not by the pairs it changes.
The raw closure of the grant (`core.py::_add_direct_edge_unsafe`) is under a fifth of the Jira write; writing the
derived people (`core.py::_change_edges_from_unreached`) is about 40% cumulative. So **a bulk path must cover the
boolean cascade's writes, not only the closure**.

### 1.2 Why removal sends more statements than insertion on Jira. RUN (cause), REASONED (full size)

`src/zanzibar/graphindex/overlay.py::Overlay.alike` is added to by `blocks.py::_read` (and by the processor when it
declares) and **never cleared**. `Overlay.held_directly` and `Overlay.recorded` batch their query over every id in it,
100 at a time (`pairfacts.py::direct_counts_into`, `residuesets.py::recorders`), and their caches are dropped at every
`send`. Each later question therefore asks about every key seen so far: statements grow with the square of the keys.
Only removal asks these questions (`processor.py::_demote_released_node`, `::_gc_public_node_locked`).

| | insert | delete | delete, `alike` cleared per piece |
|---|---|---|---|
| Jira 0.05, statements | 18,078 | 20,956 | 18,294 |
| Jira 0.2, statements | 69,524 | 105,207 | 78,785 |
| Jira full (READ, TK-403 row) | 361,671 | 917,988 | not run |

At 0.2 the delete's two batched queries alone are 27,507 statements (`direct_counts_into` 20,409,
`residue_by_subject` 7,098). That the full-size excess is this same term is REASONED from the growth (3.2 times the
keys, about 10 times the excess); it was not run at full size.

### 1.3 Why undoing a restriction costs 8.5 times the statements. RUN at 0.2, REASONED for full size

Restricting a page (or undoing it) makes the derived nodes of its whole tree come into being. They are created **one at
a time** from `blocks.py::_write` -> `processor.py::_write_derived_people` -> `core.py::ReachabilityIndex.node`, four
statements a node (`INSERT node`, `SELECT reach_family`, `INSERT reach_family`, `SELECT index_entity`).

Confluence 0.2 (941,856 pairs):

| | statements in / out | CPU s in / out |
|---|---|---|
| today (statements traced, which costs time) | 33,520 / 82,151 | 80 / 124 |
| step 1 only | 33,327 / 82,144 | 73 / 103 |
| steps 1 and 2 | 11,794 / 28,267 | 70 / 71 |
| prototype with steps 1 and 2 | 67,192 / 97,925 | 62 / 76 |

Undo is the more expensive side because it creates more nodes (14,106 `INSERT node` against 5,393 on insert, after
batching). At full size the row reports 24,393 against 207,209 (READ, `TK-403` row and its measurement): the same
shape, not traced there.

## 2. The prototype

`bulkproto.py::install()` patches the running library; nothing tracked is changed.

**What it does.** A block of one edge (ancestors x descendants) or a batch of derived people is turned into
`(object, chunk of 65,536 subject ids) -> (BitMap, paths, direct)`, added to or subtracted from the row's bit planes
(count minus one, one plane per bit) with `BitMap` operations (`bulkproto.py::change_row`). A pair **appears** where the
old count was zero and **goes** only where the old count equals what is taken away, so a pair with another path stays.
`reach_out` is updated once per distinct subject set, outbox rows are written from the sets, and the cascade is handed
the sets (`map_sets`) instead of reading its own rows back. Flushes happen inside the write's transaction; additions
and removals are flushed as separate phases, so a pair that flips twice writes both rows.

**Used only when** the block has at least 256 pairs (`BULK_MIN_BLOCK`) or the key at least 32 people
(`BULK_MIN_PEOPLE`). Below that the shipped path runs: with no threshold the prototype made small writes send more
statements (56 to 83 on a join). RUN.

**Falls back** (shipped path): a derived write whose subjects are not bare, concrete people nothing reaches; object
shapes with wildcard bridges or crossable shapes; `change_direct`; `clear_block` and node removal.

**Known gaps, not acceptable in a real build:**
* `PathCountExceeded` is raised while writing, not before the first change, with its own message.
* The PostgreSQL outbox insert goes through `core.insert_rows`; only tests ran it, no timing.
* Interrupted writes (savepoint cut, commit refusal half way) are not tested on the new path.
* The block *reading* side still builds one `Pair` object per pair.

### 2.1 Checks. RUN

| check | result |
|---|---|
| stored state and outbox multiset against today's code, reduced sites (`scripts/dump.py`): Jira group in, and in then out; Confluence space and page, same | EQUAL, all six (up to 9.5 M outbox rows) |
| `count_row` arithmetic against a reference, 300 seeds (`planes_fuzz.py`) | ok, 8,157 steps, 507 refusals |
| random small worlds, two SQLite stores, path off and on, every threshold zero: state equal after each operation and `tests/oracle.py` answers (`scripts/fuzz.py`), default and tiny row layouts | pass; the last runs were seeds 100-139 and 200-239 (about 27,000 oracle checks each) |
| steps 1 and 2 alone (`install_alike`, `install_precreate`), the same 40 modules on SQLite | **971 passed** |
| `test_matrix`, `test_tk349_{edge_batches,blocks,named_scopes}`, `test_tk383_levels` on PostgreSQL 16 with the path forced on | 176 passed |
| 40 modules (`tk349*`, `tk383*`, `tk37*`, `tk38*`, matrix, wildcard property) on SQLite with the path forced on | 920 passed, 51 failed; classified below |

The 51 failures, none of which was a difference of stored state or of an answer (REASONED from the assertion that
failed, not proved for each): outbox row **order** (multiset equal); statement-count guards; tests whose premise is
rows still waiting in memory, or an interruption inside `Overlay._set`, which the path goes round; sabotage tests whose
patched per-pair function is no longer called (`count_referee`, `named_scopes`, `scope_fuzz`, overlay broken rule);
`outbox_chunks` (rows heard from memory are not read as rows); the refusal message at the path bound.
**The third and fourth groups are real work in a build**: those nets must be re-aimed at the new path.

### 2.2 Sabotage of the instrument. RUN

`fuzz.py 0 20` went red at once for each of: keep a pair whose last path went (`_equal(..., k)`; seed 0,
`InvariantViolation`); drop every pair a removal touches (seed 0); never cut `reach_out` (seed 0); ignore the sets
handed to the cascade (seed 0, state differs).

## 3. Before and after

Unprofiled, `scripts/run.py`. "Step 1" is `alike` cleared per piece; "prototype" is step 1 plus the set path.
CPU seconds; us a pair is wall over pairs; extra MB is peak RSS over the RSS before the write. RUN.

| write | pairs | today: s, us, stmts, MB | step 1: s, stmts | prototype: s, us, stmts, MB |
|---|---|---|---|---|
| Jira group in | 4.77 M | 210, 44.0, 18,078, 144 | 187, 18,078 | 86, 18.1, 10,894, 295 |
| Jira group out | 4.77 M | 227, 47.6, 20,956, 70 | 206, 18,294 | 102, 21.4, 25,450, 64 |
| Jira group in, 0.2 | 15.12 M | 792, 52.5, 69,524, 220 | (this is step 1) | 324, 21.5, 35,045, 698 |
| Jira group out, 0.2 | 15.12 M | not quoted (note), 105,207 | 904, 59.9, 78,785, 239 | 442, 29.3, 81,124, 204 |
| Conf space in | 0.59 M | 25.2, 43.2, 4,993, 99 | 24.9, 4,993 | 14.3, 24.5, 3,897, 124 |
| Conf space out | 0.59 M | 26.5, 45.4, 4,220, 22 | 26.3, 4,220 | 15.1, 25.8, 6,720, 9 |
| Conf page restrict | 0.14 M | 8.1, 57.0, 5,291, 82 | 7.8, 5,288 | 5.8, 40.6, 8,016, 30 |
| Conf page undo | 0.14 M | 9.0, 63.3, 9,583, 17 | 8.5, 9,581 | 6.9, 48.3, 10,579, 8 |
| Jira join / leave | 2,672 | 0.97 / 1.11 s, 232 / 245 | 0.92 / 1.05, 232 / 244 | 1.06 / 1.08 (leave 260) |
| Conf join / leave | 1,284 | 1.15 / 1.11 s, 445 / 451 | 1.05 / 1.02, 445 / 448 | 1.08 / 1.02, 445 / 448 (path not taken) |

"Step 1" for `alike` is exactly what was run: cleared at the start of `blocks.py::_read`; the processor's own additions
were left as they are.

Note: the 0.2 "today" insert was run with step 1 in place (insert statements are identical either way); the delete
without step 1 was only timed beside other work, so only its statement count is quoted.

The prototype sends more statements than today on some rows: it reads the object's rows before a derived removal (the
"no direct edge" refusal) and flushes per phase. A build batches that read; UNVERIFIED how far.

### 3.1 Extrapolation to full size. REASONED, not measured

Linear in pairs: the row work, outbox rows, hearing. Linear in keys (tickets, pages): node reads, residues, GC,
per-key statements. Quadratic in keys today: the `alike` term. us a pair also rises with scale (44 to 52 on Jira
between 0.05 and 0.2 today, 18 to 21.5 with the prototype).

Full Jira is 63.6 M pairs; measured there (READ, another box, with other work): 4,190 s in, 6,160 s out. Applying this
box's prototype/today ratios at 0.2 (0.41 in, about 0.49 out, against step 1):

| Jira full | today (measured) | prototype (extrapolated) |
|---|---|---|
| in | 4,190 s | about 1,700 s |
| out | 6,160 s | about 2,500 s (lower if the quadratic term is most of today's excess) |

Confluence full 5%: space in/out 1,157 / 1,272 s today, about 650 / 700 s with the prototype (ratio 0.57 at 0.05, one
point). Page: little gain from the set path (ratio about 0.75 at 0.05; at 0.2, 62 / 76 s against 70 / 71 with steps 1 and 2
alone, so none), the gain is steps 1 and 2.

Memory: the prototype's insert uses 3 times today's extra memory at 0.2 (698 MB against 220). Extrapolated linearly
that is about 2.5 GB at full Jira, **over the 1 GB bound**. Section 5.3 says what bounds it.

### 3.2 What is left as the bound, after the set path. RUN (profile of Jira 0.05 with the prototype)

| share, in / out | what |
|---|---|
| 30 / 36% | pair sets: `reach_out` inversion (a Python loop per subject per object chunk), row encode and decode |
| 16 / 19% | block read: still a `Pair` per pair |
| 12 / 8% | cascade hear and map: a Python loop per set member |
| 13 / 8% | `executemany` of outbox rows |
| 0 / 8% | residues |
| 27 / 19% | the rest (ORM node rows, SQL fetch) |

Outbox rows at full size: about 3 us and 100 B a row (READ, the opinion doc's RUN), so 3 to 4 minutes and 6 GB. TK-404
(outbox off by default) removes that and nothing else. To reach single-digit minutes all four of read-as-bitmaps,
`reach_out` without the per-subject loop, outbox off and hearing by sets would be needed (REASONED, UNVERIFIED).

## 4. The small write

A person joins or leaves a 16-member group, Jira 0.01: 55 pairs, **56 statements** each way, 0.06 to 0.08 s, of which
SQLite is 0.01 s. RUN (`scripts/sites.py`). The row's case (46 to 80 statements) is this shape.

| group | statements | can merge or avoid | after |
|---|---|---|---|
| source lock, log catch-up, tuple and log writes | 4 (join), 5 (leave) | `DELETE ... RETURNING` for the tuple | 4 |
| store lock, cursor, outbox watermark | 3 | watermark and cursor in one SELECT | 2 |
| admission: node, pairs, sizes, rows | 5 | `pairsets.py` size read and body read in one (`CASE` on length) | 4 |
| names for the cascade | 1 | keep | 1 |
| edge change: reach_in, family, reach_out, reach_where (read then write) | 8 | hand the row bodies the overlay read under the store lock to `PairSets.apply` | 5 |
| block reads, four strata: node, residue, pairs, sizes, outs | 26 | sizes and outs in one (saves 4 here); nodes and residues of all strata cannot be known before earlier strata decide | 22 |
| residue, record sets, node, send_new | 8 | upsert instead of select then insert for `residue_by_subject` | 6 |
| outbox insert, cursor update | 2 | the insert goes with TK-404 | 2 |

Expected: **56 to about 46** (REASONED). On PostgreSQL the same count applies.
**This will not give back the time.** The rows-to-sets slowdown (34 to 57 ms SQLite, 61 to 137 ms PostgreSQL, READ) is
mostly Python codec and object work: SQLite's share of the 56-statement write is a sixth (RUN). That 10 fewer
statements are worth more than a few ms on PostgreSQL is UNVERIFIED; it was not profiled there. The set path does not
help a small write and must keep its threshold.

## 5. The design to build

### 5.1 Steps, each mergeable alone

| step | what | modules | size | gain (RUN unless said) | risk |
|---|---|---|---|---|---|
| 1 | `alike` holds the piece being read (clear it at the start of `_read`, and where the processor declares) | `blocks.py`, `processor.py` | S | Jira removal statements -13% at 0.05, -25% at 0.2; CPU -9% | low: `alike` only widens a read; a missing id is read on demand. A test must show the answer of `held_directly` does not depend on it |
| 2 | create a piece's missing derived nodes in one call before writing its people (`Overlay.create` takes many keys) | `blocks.py` | S | page restrict/undo at 0.2: statements 33k/82k to 12k/28k, undo CPU 103 to 71 s | low to medium: node ids are handed out in another order; a node created and left without an edge must be collected (add a test) |
| 2b | the small-write merges of section 4, one at a time | `pairsets.py`, `residuesets.py`, `overlay.py`, `store/apply.py` | S each | about 10 of 56 statements (REASONED) | the "rows the overlay read" hand-over is the one with a trap: it must be dropped on any savepoint rollback |
| 3 | set write of one block and of derived people, rows still read back by the cascade | new `graphindex/setwrite.py`, `core.py::_change_paths`, `::_change_edges_from_unreached`, `blocks.py::_write` | L | about 2 times on the wide Jira write together with 4; alone UNVERIFIED | high |
| 4 | hand the flipped sets to the cascade; skip reading back exactly the rows it was handed | `overlay.py::_chunks`, `processor.py::_keys_heard` | M | hearing is 8 to 9 us of 44 today | high: a skipped row is a missed delta |
| 5 | (not designed) read `reach_in` rows as bitmaps into the decision | `blocks.py`, `overlay.py` | L | at most the 16 to 19% of section 3.2; UNVERIFIED | high |

### 5.2 Data flow and invariants for steps 3 and 4

`edge change -> (object, subject chunk) -> (who: BitMap, paths, direct)` -> read the rows (500 keys a statement) ->
plane add or subtract, giving `appeared` / `went` -> upsert and delete rows -> `reach_out`, `reach_family`,
`reach_where` once per distinct subject set -> node reference counts -> outbox rows -> sets to the cascade.

Invariants a build must keep and test:
* **I1** on every row: `count >= 1` for every member, `direct <= count`, members = the pairs.
* State equals the per-pair path, row for row; outbox rows equal as a multiset, and per pair in order.
* The cascade hears every flip exactly once: from the sets or from a row, never neither.
* `reach_out` of subject s holds object o exactly when `reach_in` of o holds s.
* Every refusal is raised before the first statement that changes anything.

### 5.3 Correctness traps

| trap | rule |
|---|---|
| a pair with another path | goes only where `old count == amount taken away`; the fuzz and sabotage of 2.2 guard it |
| repeat flips in one write | flush between the add phase and the remove phase of `blocks.py::_write`, and after each edge of the raw closure; never net across a flush, never across `Overlay.hear` |
| order of adds and removes | all adds of a piece, then all removes, then GC, as `blocks.py::_write` does today |
| recycled node ids (SQLite) | read the names before any node can be deleted; hand the cascade names, or ids with the name map taken at flush time |
| savepoints and cut calls | the flush runs inside the call's transaction and `one_change`; anything kept across statements (pending rows, the handed sets, the skip ranges) lives on the `Overlay` and dies with it. Test a cut at each statement of a flush (`test_tk349_cut_after_send` must cover the path) |
| missed delta | skip read-back only for outbox ids written while the cascade is listening (`heard_id` set), by exact range; otherwise read the rows. A missed name is stale for good and on a `but not` operand it is a stale ALLOW |
| wildcards and stars | bridged and crossable shapes and any star subject take the per-pair path; the refusal of the shape is checked, not assumed |
| exclusions and residues | the set path writes only edges; residues stay in `processor.py`. A removal under `but not` is an ADD of pairs: covered by the add phase |
| recursive components | a solve clears and derives again (CORRESPONDENCE section 8, TK-312): the clear is its own flush |
| path bound | ask before writing: the rows are read anyway, so check all of a batch before upserting any; the call's existing refusal and rollback cover earlier batches. Keep today's exception and message |
| paranoia | `note_edge_flips` must get every flip (the prototype does this only at the full level) |

**Memory bound.** RUN, Jira 0.05 insert: one flush raised the peak by 32 MB at most; a smaller flush threshold (3e5
pairs) and a pinned glibc threshold changed nothing (296, 295 MB). The peak is reached in the cascade (hearing and block
reads inside `_run_cascade`), after the raw block. REASONED, not confirmed: `map_sets` builds a new scope set for every
key whose flips arrive in more than one set, so keys x people entries are held at once; a build should share one set
among the objects with the same flips, and must measure it. Separately, the raw closure block (`members x reach`) is
not cut at all in the prototype: a build slices it by **objects** (rows are per object, so no row is written twice).
Step 3 is not done until a wide write stays within today's extra memory plus a fixed amount.

### 5.4 Lean correspondence

Steps 1, 2 and 2b change no modelled definition: which rows are read, and the order node ids are handed out, are not
in the model (REASONED; `formal/CORRESPONDENCE.md` section 8 needs no row, the anchors are unchanged).
Steps 3 and 4 keep the model's state and per-triple outbox (`writeLoggedOne`) but compute them another way. That is
the same standing as the block writes of 2026-12-24/25: a section 8 entry, "no definition changes, argued, netted by
these tests", plus the statement that the order of outbox rows within a flush differs. Step 4 also changes where the
cascade reads its frontier (`frontierRows`): state it there. No new theorem is asked for.

### 5.5 Tests and sabotages for a build

* A permanent differential: path forced on against forced off, state and outbox, on the `tk349` worlds and on the fuzz
  of 2.1 (move `fuzz.py` and `dump.py` into `tests/`).
* The four sabotages of 2.2, plus: skip one handed set; skip an outbox range not handed; do not flush between phases;
  read names after GC; drop the star fallback. Each must go red.
* Re-aim the sabotage tests of 2.1 that the path goes round.
* A memory bound test on one wide block, and a statement-count test for the small write.

### 5.6 Decided against

* **Outbox entry per block**: shelved already; nothing here asks for it.
* **A table format change**: the rows are already sets; the cost is in Python, not in the schema.
* **A set path for every write**: it made small writes slower (RUN).
* **Netting flips across a whole write**: loses rows a follower and the cascade rely on.
* **Covering node removal and `change_direct` in the first step**: not on any measured hot path.
* **Narrowing which keys a join re-evaluates**: it is what bounds the join (section 1.1), but it changes the modelled
  algorithm and needs Lean work; a different task.

## 6. Not checked

* Nothing at full size; Jira 0.4 and Confluence above 0.2 not run.
* PostgreSQL: no timing, no profile, no statement counts; a handful of modules only.
* Interrupted writes and concurrency on the new path.
* The prototype's extra memory: cause not confirmed (section 5.3).
* Step 4 off (rows read back) was run for tests only, not timed.
* The formal conformance suite with the path on.

## Open calls

1. **Build the set write (steps 3 and 4) or shelve it.** Build: size L plus M, a second write path, tests to re-aim,
   about 2 times on the wide write, still 25 to 40 minutes at full Jira. Shelve: no cost; the wide write stays at 70 to
   100 minutes (less after step 1 on removal). This doc recommends shelve; it turns on whether anyone needs the wide
   write in under an hour, which is an owner's priority, not a design fact.
