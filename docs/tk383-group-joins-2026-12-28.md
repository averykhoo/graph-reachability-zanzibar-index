# TK-383: one person into a group, and a group onto a space, take minutes and gigabytes

## Progress, dated (newest first)

**2026-12-31:** the change log is removed (DEC-50); what B1 built, hearing the changes in chunks, is now
`src/zanzibar/graphindex/unheard.py::Unheard.chunks` behind `overlay.py::Overlay.hear`.

**2026-12-28, B1 to B3 are done; the branch is ready to be merged.** RUN, space write before / after (same state):
scale 0.03, peak above the open store 325 / 97 MB, CPU 13.2 / 15.9 s; scale 0.1, 1,149 / 69 MB, CPU 133 / 46 s.
`tests/` green on SQLite but for the live cases of `tests/test_tasktool.py` that need a commit a shallow clone does not
have; `formal/conformance/` green, the Lean-binary tests skipped. **Not run:** the Lean gate, the whole PostgreSQL
leg (the changed modules and most of the overlay, blocks and SCC ones were), full size (B4).

**2026-12-28, B3 (C3) DROPPED by its kill line.** RUN, scale 0.1, three runs of the join: `_select_nodes` takes
0.29 to 0.47 s of 1.5 to 2.4 s, and reading the same rows as plain Core rows takes 0.20 to 0.31 s, so plain
tuples save at most 0.08 to 0.16 s, **6 to 8%** (under 15%). Skipping SQLAlchemy altogether was not tried.

**2026-12-28, B2 BUILT.** `processor.py::DeltaProcessor._solve_scc` walks depth levels (`_scc_levels`); the keys
of a level that are on no data cycle go to `_evaluate_stratum` together, whole-object, which now returns the keys
whose stored answer changed; a data cycle is solved key by key as before. The solve one key at a time lives on as
`tests/one_at_a_time.py::per_key_solve_scc`, the twin's. RUN (`evidence/tk383-group-joins-build-2026-12-28/`):
join at 0.1, 2,127 + 541 keys, 1.5 to 2.2 s add / 1.7 to 2.7 s remove at the shipped bound against 1.6 to 2.4 /
2.6 to 2.9 s before; at bound 5,000, 1.6 to 2.7 / 2.2 to 3.3 s against 9.3 to 12.9 / 12.4 to 12.6 s. State and outbox equal to
the base by id. Kill lines: under 2.5 s (yes, medians 1.6 / 1.8); bound 5,000 at most 1.5 times the shipped
bound (medians 1.12 and 1.36; the worst run against its pair was 1.74, the machine was shared). Full size is not measured (B4).
A rows note: `tests/test_tk349_overlay.py::STATEMENTS` "many pages below one" went from 31 to 30 statements on the
add, and `test_tk349_set_evaluation.py::_dispatched` now records the rounds' keys only. Next: B4 (not this task).


**2026-12-28, B1 BUILT** (branch `wt/joins`). `overlay.py::Overlay.hear` gives the flips in chunks of at most
`OUTBOX_ROWS_AT_A_TIME` (5,000, and the pair bound), the sent ones through `outbox.py::_outbox_chunk` as plain rows
with `heard < id <= head`; `processor.py::DeltaProcessor._keys_heard` merges the maps, one object per distinct union.
RUN: space write at 0.03, peak above the open store **325 MB before, 106 MB after** (kill line 150), CPU 14.1 / 13.4 s,
state and outbox digest equal (`evidence/tk383-group-joins-build-2026-12-28/`). `tests/test_tk383_outbox_chunks.py`;
The outbox, overlay, blocks, SCC and cascade modules were green on SQLite. Sabotages in that module's
docstring. Next: B2.

**2026-12-28, the "subjects no outbox row names" case of section 5 is UNDERSTOOD: a bug of the trial, not of the
outbox rows, and not of the shipped road.** RUN: `t383plugin.py::solve` took the scopes with
`self.__dict__.pop('_t383_scope')`, ALL of them, at the first recursive component solved. In `test_tk349_blocks` seed
8 the first is `group.member` (stratum 0); it threw away the names of `folder:f0#v2`, which belongs to the second
component. Among them was the userset `group:g0#member`, named by the row of its own stored grant in the first round.
A later round parked the same key again with `{user:p4}` only, so the userset was never evaluated: no `upos` record,
from step 0 on (the grid first asked at step 5). The twin ran the same patched solve, hence equal rows.
With the plugin changed to take only the solved keys' names, `T383_SCOPE=named` passes `test_tk349_blocks`,
`test_tk312_scc_cascade`, `test_tk312_scc_solve`, `test_tk349_ordered_solve` (130 pass; the 4 failures are the three
sabotage tests that patch seams the plugin bypasses and the guard test it has no guard for); putting the `pop` back
reproduces `seed 8 step 5`. **Shipped road (READ):** `_park_scc_keys` keeps keys only, never names, so every
recursive key is evaluated for everyone; a stratum without recursion gets the `keys` of its round unfiltered, and no
code takes names of one stratum away while another is evaluated. So no live wrong answer comes from this. REASONED:
B5 (named scopes through the levels) has no known counterexample left; it is still not proved and not built.

> **ACTIVE-PLAN**, 2026-12-28, row TK-383, base `0d6e78d`. Nothing in `src/` changed. Evidence and the trial code:
> [`evidence/tk383-join-measure-2026-12-28/`](evidence/tk383-join-measure-2026-12-28/README.md).
> Labels: **RUN** (executed here, figures in `results.txt`), **READ** (first-hand in the code), **REASONED**.

## 1. Verdict

The slowness is not the size of the answer. Two faults, both only in how the shipped road handles a large change:
1. **Time, quadratic.** The recursive solve (`page#can_view`, "from parent") declares ALL waiting keys before each
   part. When they exceed `overlay.py::PAIRS_IN_MEMORY` the declare fails, one part is declared, and the next part
   tries all again. Jira has no recursive relation; this is why Confluence is about ten times Jira.
2. **Memory, linear in pairs at 2.2 KB each.** The cascade reads its own outbox rows back as ORM objects, all at once.

The fix for both needs no new algorithm and no stored-form change: solve the recursive relation **one depth level at a
time with `graphindex/blocks.py`** (which already does "one evaluation for the people over many objects" for every
other relation), and **read the outbox back as plain rows in bounded chunks**. Trial (patched in from outside) leaves
the same stored state and outbox multiset.

## 2. What the write changes and visits (RUN, shipped road, scale 0.1 = 60,080 pages)

One person into g56 (16 members): 283 restricted pages change `view_listed`; `page#can_view` gained on 215, `can_edit`
on 206, `blogpost#can_view` on 97; 4 to 5 spaces. 1,682 pairs (= outbox rows), 0 residue rows, 440 statements.
Derived keys visited: 2,127 by blocks and 541 one at a time (all `page#can_view`).

| scale | pairs | keys (blocks + per key) | CPU add / remove |
|---|---|---|---|
| 0.01 | 297 | 341 + 113 | 0.47 / 0.56 s |
| 0.03 | 514 | 524 + 169 | 0.78 / 0.62 s |
| 0.1 | 1,682 | 2,127 + 541 | 2.41 / 2.33 s |

Under the bound the work is about linear in the pages the group sees (exponent about 1 from 0.03 to 0.1).
Per page at 0.1: about 6 ms; per derived key about 1 ms. Phases at 0.1 (inclusive CPU, add / remove, of 1.6 / 2.5 s):
recursive solve 0.95 / 1.09 (per-key reconcile 0.38 / 0.43, declare 0.27 / 0.31); other strata as blocks 0.35 / 1.05;
send (pair sets, outbox) 0.15; raw closure the rest, about 0.2; mapping deltas 0.02. Self checks: none (off).
Profile of the trial: `overlay.py::Overlay._select_nodes` 1.2 of 3.45 s (ORM rows and expanding `IN` compile).

**Over the bound it is not linear (RUN, `bound.py`).** Full size has about ten times the keys, emulated by dividing the
bound by ten at 0.1: `_declare` is asked 56,381 keys in place of 541, CPU 1.6 to 3.2 s becomes 9 to 14 s, and 10.4 of
12.5 s is declare reads. At a fixed bound of 5,000, from 0.03 to 0.1 the CPU exponent is about 1.8, and the keys asked
about 2.4. REASONED: full size is ten times more keys again in that regime, so about 100 x 9 s, which fits the
measured 798 s add and 910 s remove.

## 3. A group onto a space: the memory case (required beside the join)

The trial's write: g0 (278 members) gets `perm_view` on SP0 (91,687 pages, 49,127 open; 256 members had no grant).
Killed at 11.7 GB, of which about 4.4 GB was the open `Store` (its set engine) before the write.

**Held per (object, person) pair now** (READ + RUN, tracemalloc at 0.01):
- `graphindex/overlay.py::Overlay.hear` calls `outbox.py::outbox_rows`, which loads every row the write has sent as a
  `DeltaOutbox` ORM object, in one list: most of the 2.2 KB. **Not bounded.**
- `processor.py::DeltaProcessor._map_deltas_to_keys` builds, per (relation, object), a set of subject name tuples:
  one entry per pair, each with fresh strings. **Not bounded.** (A full-tier paranoia guard also keeps one entry a pair,
  `invariants.py::note_edge_flips`.)
- `overlay.py::Pair` and the flip list: about 200 B a pair, bounded (sent and dropped at 50,000).

| scale | pairs | shipped: CPU, peak above open | trial: CPU, peak above open |
|---|---|---|---|
| 0.01 | 50,106 | 4.9 s, +127 MB | |
| 0.03 | 179,883 | 14.9 s, +324 MB | 16.5 s, +110 MB |
| 0.1 | 533,207 | 100.9 s, +1,149 MB | 43.0 s, +99 MB |

Same state digest on all roads. REASONED full size: about 5.3 M pairs (linear in scale), so the shipped road needs about
11 GB above the 4.4 GB open (it was killed at 11.7 GB, still growing) and, with fault 1, hours. The trial: about 7 min
CPU, and above the open store the flat 100 MB plus the per-key dictionaries (some 100,000s of keys, a few hundred MB).

## 4. Cheap wins (no algorithm change)

| # | change | saving | basis |
|---|---|---|---|
| C1 | `_solve_scc` declares a window of waiting keys, halved until it fits, not all | at the lowered bound 10-14 s to 2.5-3.2 s (window 50); window 200 did not help, so it must adapt | RUN |
| C2 | outbox read back as plain rows in keyset chunks; one shared object per distinct scope | memory 2.2 KB a pair to flat; 0.03 space write +324 to +105 MB, CPU 14.9 to 11.4 s | RUN |
| C3 | `Overlay._select_nodes` plain tuples and cached SQL | 20 to 30% of the join | REASONED from the profile |
| C4 | removal side: `_gc_public_node` 0.32 of 2.3 s | under 10% | estimate |

C1 is replaced by B2 below; build it only if B2 is put off.

## 5. The design: depth levels as blocks

**What exists** (READ): `blocks.py::evaluate` takes the keys of one stratum, groups them by (relation, people), and
evaluates each group once along its longer side with set algebra (TK-349 B), in pieces bounded by the overlay
(at most `blocks.py::KEYS_IN_A_PIECE`, halved when too large). The set engine and the stored group answers of TK-356 add
nothing here: the write must produce the rows, not answer a question. Missing only: `processor.py::_solve_scc`, which
calls `reconcile` once per key, whole-object.

**Change.** Keep `_solve_scc`'s walk (read up, strongly connected parts, inputs first). Give each part a depth: one more
than the deepest part it reads. Per depth, hand all acyclic waiting keys to `_evaluate_stratum` together (they read no
one another), then tell the readers of the keys whose stored answer changed. A data cycle keeps the present road
(`_solve_cycle`: clear, derive again per key). About 25 levels in place of 541 reconciles at 0.1.

**Version 1 evaluates whole-object (scope None), as today.** RUN: passing the changed people's names through the levels
is 35% faster on the join but **unsound**: `test_tk349_blocks` seed 8 step 5 wrongly denies the userset
`group:g0#member` on a folder, because the whole-object reconcile was covering subjects no outbox row names. The twin
runs the same solve, so the rows agree and only the oracle sees it. Named scopes are B5, after that case is understood.

**Soundness by kind of delta** (REASONED; the strata already run this code). New allow, lost allow without a cycle: each
key is recomputed from final inputs in depth order, so it is the only possible value. Lost allow on a data cycle:
unchanged road. Negation, stars, `neg` entries, usersets, implicit nodes, node collection, reference counts:
`blocks.py::_write` is the block form of `_record_answers`, pinned equal to one object at a time by
`tests/test_tk349_blocks.py`. Fan-out cap and path bound: derived edges still go through `_write_derived_people`, per
edge; the path bound can refuse differently by piece (documented for blocks). Outbox: same rows, different order within
a level. Residue `version`: one bump per key, as now. Stall, resume, refusal: one transaction as now,
`_refused_if_cut` stays on `_solve_scc`.

**Bounded pieces in one transaction.** (a) `hear` returns a reader over `id > heard AND id <= head` in chunks of 5,000,
plain tuples; (b) each chunk is mapped on its own and merged by union (scope None wins), equal scopes shared;
(c) keys are evaluated by `blocks.evaluate`, pieces of at most 2,000 keys and `PAIRS_IN_MEMORY` pairs, `breathe`
between; (d) pairs and flips are sent at the bound, as now. What still grows with the write: one small entry per
(relation, object) key. No commit in between: atomicity, the freshness token and the refusals are unchanged.

**When it falls back:** data cycles only. **What does not get faster:** 5 M pairs are the answer of the space write;
they are inserted one pair row and one outbox row each (43 s at 0.1, about 70 us a pair).

**Person removal.** Not served by levels: `core.py::ReachabilityIndex._remove_node_unsafe` first reads every pair and
neighbour of the node (2.2 KB a pair, TK-383 row; heaviest full-size node 5.6 M pairs). Same cure (bounded pieces,
plain rows), its own step; its cascade does gain from C2. Removing a tuple (leave a group, take a grant back) is served.

**Referee.** (1) `tests/one_at_a_time.py` must keep the per-key solve as a named method the twin selects, so rows and
the outbox multiset are compared per write; (2) `tests/oracle.py` on random recursive worlds with usersets, both bounds
and a chunk of 3; (3) digests on the Confluence worlds, both databases, rows and sets form; (4) `formal/conformance/`.
**Sabotages** (each must go red): readers not told (RUN: `fuzz.py` seed 0 step 18); a chunk replaces the scope in place
of the union (RUN: seed 0 step 58); two depths put in one batch; a changed flag taken from recorded usersets only;
cycle parts batched as acyclic; the last chunk dropped; the `old` residue read after the write. Six existing sabotage
tests (`test_tk349_ordered_solve`, `test_tk349_named_scopes`, `test_tk312_scc_solve`) patch seams the trial bypasses
and must be re-aimed, not dropped.

**Lean.** Recursion has no model (`formal/CORRESPONDENCE.md` section 7, the TK-312 entry), and blocks change no
definition (TK-349 part B entry). No proof changes. Owed: both entries say "recursive components are solved per key";
rewrite them, and note chunked mapping at the `frontierRows` row.

## 6. Trial result (RUN): the join on the trial, state and outbox multiset equal to the shipped road

| scale, bound | shipped add / remove | trial, whole-object | trial, named (unsound) |
|---|---|---|---|
| 0.1, 50,000 | 2.45 / 3.13 s | 1.76 / 1.81 s | 1.13 / 1.66 s |
| 0.1, 5,000 (full-size regime) | 9.21 / 10.99 s (bound.py) | 1.60 / 2.09 s | 1.12 / 1.49 s |

**Full size, REASONED:** ten times the 0.1 keys, so about 17 to 20 s CPU for the join (from 800 to 900 s), about 12 to
14 s with C3. "A few seconds" is not reached without named scopes and set-wise edge writes.
The affected-set answer is the shipped one; a separate per-person bitmap fixpoint was not built, because blocks does the
set algebra already and is pinned.

## 7. Steps (each leaves everything green; sizes S about a day of one agent, M two or three)

| step | what | files | size | kill rule |
|---|---|---|---|---|
| B1 | C2: plain chunked outbox read, shared scopes | `graphindex/overlay.py`, `outbox.py`, `processor.py`, new `tests/test_tk383_*.py` | S | space write at 0.03 above +150 MB, or any difference in state or outbox multiset |
| B2 | depth levels, whole-object; per-key solve kept for the twin and cycles | `processor.py`, `tests/one_at_a_time.py`, `test_tk312_scc_*.py`, `test_tk349_ordered_solve.py`, `formal/CORRESPONDENCE.md` | M | 0.1 join over 2.5 s CPU, or at bound 5,000 over 1.5 x the shipped-bound figure, or one difference from the twin or oracle |
| B3 | C3 | `overlay.py` | S | under 15% saved on the 0.1 join: drop |
| B4 | full-size join and space write | evidence only | S | join over 30 s CPU, or space write over +1 GB above the open store: stop and measure |
| B5 | named scopes through the levels | `processor.py` | M | only with the userset case proved by a directed test; under 25% saved: drop |
| B6 | bounded `_remove_node_unsafe` | `graphindex/core.py` | M | after S10; heaviest node over +1 GB: redo |

**Cut-over (S9, S10 of `tk372-cut-over-plan-2026-12-27.md`).** Nothing stored changes, so no step must wait for it and
no rebuild is needed (DEC-48 not used). Only ordering: S10 edits `graphindex/` too, so one writer at a time. B6 waits
for S10, so that there is one form to bound. B1 and B2 also work on rows (blocks is form-independent, READ; the trial
RUNs were on sets and, in `fuzz.py`, on rows).

## Limits
Confluence only, SQLite only, CPU time on a loaded machine, one person and one group each. PostgreSQL not run. The 0.1
runs used up to 1.7 GB, over the few hundred MB asked. Full-size figures are projections except those the trial log gave.

## Open calls
1. **Scopes in the levels (lead).** (a) whole-object first, recommended: sound today, join about 1.5 times dearer than
   named; (b) wait for named scopes: needs the userset case understood, a missed name is a stale answer for good.
2. **B1 before B2 (lead).** Recommended: B1 first, it alone stops the memory kill. The other order stops the time blow-up
   first; C1 is a third, smallest, choice if B2 slips.
3. **The space write stays minutes and writes millions of rows (owner: goals).** (a) accept: rare, off the request
   path by async apply; (b) a block outbox (object, people set), which changes the replica contract: L; (c) rely on
   the fan-out cap to refuse it on sync writes (the default 100,000 is per edge add and the trial switches it off).
4. **The open `Store` holds 4.4 GB at full size before any write (lead).** Its set engine. Its own row if it matters.
