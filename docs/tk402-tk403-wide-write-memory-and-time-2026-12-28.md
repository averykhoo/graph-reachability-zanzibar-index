# Why the wide write ran out of memory on the full-size graph index (ACTIVE-PLAN, 2026-12-28)

Measured at cf2f281 (records at 8c0d97a). SQLite, pairs as sets. Labels: RUN (a command run here),
RECORD (read from gj.jsonl / g5.jsonl / g50.jsonl), READ (source), REASONED. Nothing committed.

## Correction on top (supersedes this planner's earlier notes)
The 13 GB is NOT the write's memory, and it is not a matter of Jira's rules. It is the harness.

## The one account
1. Each wide write was still running at `--call-cap 900` and was cut (`full_scale.py::Stage.write`,
   `limit(call_cap)` raises `Cut`). READ.
2. The harness then calls `Engine.reopen`: `self.store = self.open()`. The old Store (set engine,
   4.4-4.8 GB settled) is still held, by `self.store` and by the caught exception's traceback, while a
   second open loads (peak 9.7-10.4 GB, about 90 s). Together they pass the 13,000 MB limit. READ.
3. The watchdog kills the process during that second open, so no `cut` record is written; the
   record says "memory of the process", and `where` still names the write. READ + REASONED.

| case | last join record | stopped | gap | 900 s + open | wide write | result |
|---|---|---|---|---|---|---|
| Jira | 20:16:02 | 20:32:31 | 989 s | 900 + 89 = 989 | longer than 900 s | cut, reopen, 13,003 MB |
| Confluence 5% | 21:16:35 | 21:33:04 | 989 s | 900 + ~89 (its open: 98 s) | longer than 900 s | cut, reopen, 13,139 MB |
| Confluence 50% | 18:59:07 | (none) | - | - | 398 s | not cut, 77 MB extra |

RECORD. Reproduced with the real harness, RUN (Jira 0.05, `--rss-cap-mb 650`, `cell.sh`):

| harness | `--call-cap` | outcome of the writes stage |
|---|---|---|
| as is | 100 | stopped, "memory of the process (limit 650 MB)", at "a big group gets a project insert 0" |
| as is | 900 (no cut) | completes; insert 265 s, delete 238 s; stage peak 494 MB |
| patched (below) | 100 | completes; "cut at 100 s and rolled back"; stage peak 613 MB |

## Q1. Pairs and keys
| world | scale | tickets or pages in the target | pairs changed | statements | CPU s | extra RSS below the Store |
|---|---|---|---|---|---|---|
| Jira | 0.02 | 3,099 | 2.30 M | 6,808 | 90-118 | 154-160 MB |
| Jira | 0.05 | 6,368 | 4.77 M | 18,081 | 212 | 177 MB |
| Jira | 0.1 | 11,083 | 8.27 M | 32,321 | 383 | 217 MB |
| Jira | 0.2 | 20,330 | 15.12 M | 69,527 | 795 | 327 MB |
| Jira | 0.4 | 37,355 | 27.74 M | 154,349 | 1,769 | 516 MB |
| Confluence 5% | 0.05 | 5,951 | 0.59 M | 12,026 | 30 | 137 MB |
| Confluence 5% | 0.1 | 11,179 | 1.85 M | 45,047 | 141 | 165 MB |
| Confluence 5% | 0.2 | 20,805 | 3.12 M | 86,001 | 200 | 182 MB |
| Confluence 5% | 0.3 | 30,254 | 5.42 M | 135,461 | 361 | 204 MB |
| Confluence 50% | 0.05 / 0.1 | 5,951 / 11,179 | 0.26 / 0.53 M | 4,868 / 19,408 | 16 / 51 | 120 / 137 MB |
| Confluence 50% | 1.0 (RECORD) | 91,687 | 3.57 M | 149,491 | 398 wall | 77 MB (mem stage) |

All RUN unless marked. Keys per round: Jira, level_member = tickets; then edit_grantee + level_blocked;
then can_edit. Confluence, about 2 keys a page (can_view, can_edit).
Full size, REASONED: Jira about 63 M pairs (85,344 tickets x ~745), about 70 min at 64 us a pair (the 0.4 point).
Confluence 5% about 16 M pairs (3x the 0.3 point), 18-22 min. Both pass 900 s, so both are cut again
with the harness fixed, unless the cap is raised.

## Q2. What grows
Path (READ + RUN): `store/apply.py::advance_index` -> `processor.py::_run_cascade` -> `_keys_heard` ->
`_evaluate_stratum` -> `blocks.py::evaluate`. Jira is non-recursive and IS evaluated in pieces of at
most 2,000 keys (`KEYS_IN_A_PIECE`); Confluence's recursive component too (TK-383). There is no
"non-recursive cascade without blocks".

| item | bounded? | size (RUN, Jira) |
|---|---|---|
| overlay pairs, `Overlay.flips` | yes (`PAIRS_IN_MEMORY` 50,000; held <= ~200k) | 14.6 + 15.8 MB traced at 0.02 |
| ORM `Node` objects in the identity map | yes (~15-30k) | ~1.5 KB each, ~25 MB at 0.02 |
| `keys` dict with its scope sets (`_keys_heard`) | grows | 20.6 MB at 0.02, 31 MB at 0.05 (deep size) |
| `proc._stored_cache` memo | one entry a key | 1.0 MB at 0.02, 2.0 MB at 0.05 |
| `Overlay.alike` | ints | 0.4-0.9 MB |
| cyclic garbage | no | gc off: 143k objects, ~3 MB |
| outbox rows | on disk, not RAM | ~80 B a pair in the db, plus WAL: db 93 -> 274 MB at 0.02 |

Peak traced heap at 0.02: 126 MB; at 0.05, end of the first stratum: 64 MB live, mostly the bounded
overlay pairs.

**Most of the growth per ticket is memory already freed that glibc keeps** (RUN, `wr1.py`: stop after
the first stratum, `level_member`):

| Jira scale | RSS there | after `malloc_trim(0)` | with `MALLOC_MMAP_THRESHOLD_=131072` |
|---|---|---|---|
| 0.05 | 219 MB | 169 MB | not run |
| 0.2 | 327-330 MB | 167-170 MB | 181 MB |

`MALLOC_ARENA_MAX=1` changes nothing (329 MB). The whole wide write at 0.2 with the threshold pinned:
extra 260 MB against 327, same CPU (785 s against 795). RUN.

Full size, Jira, REASONED from 0.2 -> 0.4 (11.1 KB a ticket, linear): extra about **1.0-1.1 GB** on
top of the 4.8 GB base, just over the 1 GB bound. With the threshold pinned about 0.75 GB (one point,
0.2; weak). Confluence 5% full: about 300-350 MB. The process stays near 5-6 GB, far under 13 GB.

## Q3. Freed memory of the open, and TK-400
- The writes stage does not collect after the open (`opened(collect=False)`), but its base is the
  settled RSS, 4.77 GB Jira / 4.39 GB Confluence 5%, not the 9.7-10.4 GB peak (RECORD). The open's
  freed memory is not what is resident: the set engine is.
- TK-400 (`SetEngine.rebuild` selects columns, not ORM rows) removes the open's spike. RUN, 0.05:
  open peak 562 -> 314 MB, settled 317 -> 301.
- So of the 13 GB: about 4.4-4.8 GB the first Store, the rest the second open part-way, of which about
  half is what TK-400 removes. REASONED for full size.

Reopen after a cut, Jira 0.05, `cut.py`, peak MB (first open 561 as is, 311 with columns), RUN:

| | old Store held | dropped first | dropped but traceback alive |
|---|---|---|---|
| ORM rebuild | 767 | 600 | 828 |
| column rebuild | 519 | 373 | not run |

## Q4. Smallest changes, in order
1. **Harness** (`benchmarks/full_scale.py`, ~6 lines; `trial.diff`). In `Stage.write`, clear
   `exc.__traceback__` and `__context__` before `e.reopen()` (or reopen outside the `except`); in
   `Engine.reopen`, set `self.store = None` and `gc.collect()` before opening. The other `reopen`
   sites (~lines 1615, 1629) need the same look. Risk: low, benchmark only. Proof: the three-row
   table above; add it as a test with the sabotage. Also worth a `writing a cut record before the
   reopen` so a kill there cannot hide the cut.
2. **TK-400** (`setengine/engine.py::SetEngine.rebuild`, ~6 lines; `trial.diff`). Halves the open's
   peak and every reopen or `refresh_evaluator` after a failed write (the library's own error path,
   `store/source.py::TupleSource.refresh_evaluator`, loads rows while the old state is held: READ).
   Risk: low; the tests of the touched modules passed with this edit in the earlier task's worktree
   (RUN, then).
3. **Re-run the two cells** with `--call-cap` raised for the wide writes (at least 5,400 s Jira (70 min a call),
   2,000 s Confluence 5%), or accept "cut at 900 s" as the published result. An owner-facing choice
   of budget, see open calls.
4. **Jira's write itself, only if 1 GB is a firm line**: run the cell with
   `MALLOC_MMAP_THRESHOLD_=131072` in its environment (`full_scale.py::Cell.spawn`, 1 line; glibc
   only; no time cost at 0.2). A deployment can set the same. Not a library change: it is a
   process-wide setting. Otherwise nothing in the cascade changes for memory; no step holds the
   changed set as objects per pair (kill rule met).

### Time
- Wide write: it is pairs x about 50-70 us (Python per pair, statements per page). The earlier
  plan (`../readcost/plan.md`) has the one-line `_reach_dependents(m, sorted(changed))`, which halved
  statements there; its effect on these writes is not measured. TK-238 (an outbox row per flip with no
  consumer) is the other lever; size M, not measured.
- Join (28 s Jira, 27-37 s Confluence 5%): not a memory problem (full: 225 MB Jira, 50 MB
  Confluence, RECORD). The time follows the keys evaluated again, not the pairs changed: every ticket
  or page of the spaces the group holds is evaluated for the one person, most unchanged. RUN:
  Jira 0.2, 8.7 s under cProfile, ~35% cumulative in node selection (`overlay.py::_select_nodes`,
  ORM rows); plain 4.7 s for 757 statements. SQL itself is under 0.4 s. Candidates: (a) read nodes as
  columns (size S-M, REASONED up to ~25% of the join, not tried); (b) narrow the keys to those a
  changed pair can affect (size L, changes the modelled algorithm, Lean work). Recommend neither now:
  "perf is a bound".

| Confluence 5% join | 0.05 | 0.1 | 0.2 | 0.3 | full (RECORD) |
|---|---|---|---|---|---|
| pairs | 1,284 | 2,366 | 4,297 | 5,789 | 21,814 |
| statements | 448 | 696 | 897 | 1,323 | 13,410 / 17,742 |
| CPU s | 1.1 | 1.9 | 3.6 | 5.3 | 27-37 wall |
| extra MB | 43 | 76 | 134 | 140 | 50 (forked from a loaded process) |

(Jira join, RUN: 900 / 2,672 / 5,192 / 11,235 pairs; 125 / 235 / 415 / 757 statements; 0.3 / 1.1 /
2.1 / 4.7 s; 20 / 42 / 77 / 147 MB at 0.02 / 0.05 / 0.1 / 0.2.)

## Not measured
- Nothing at full size run here; no run through the harness above Jira 0.05.
- No PostgreSQL.
- How the per-ticket growth after the first stratum divides between live and retained memory.
- The patched harness at full size; the Confluence worlds through the harness.
- Which allocation is retained (where the large freed blocks come from); the pinned threshold at
  any scale but 0.2 (and the first stratum at 0.05/0.2).
- The two other `reopen` sites.

## Open calls
1. The call cap for wide writes. (a) Keep 900 s: cheap, both cells publish "cut", no time or memory
   figure for the widest write. (b) Raise it for wide writes: a full Jira cell grows by about 2 h
   (insert and delete about 70 min each, plus the memory stage's calls), and gives real figures.
   Recommend (a) for the next run plus one separate long run of the wide write alone, if the figure
   is wanted.
2. Whether the library's error path should drop the old set-engine state before loading the new one
   (`SetEngine.rebuild` keeps it so that a failed read leaves the engine answering). (a) Keep: a
   rebuild needs old plus new memory. (b) Drop first: peak is new only, but a failed read leaves
   `SetEngineStateLost`. Recommend (a) with TK-400, which makes "new" much smaller.
3. Whether 1.0-1.1 GB extra on the full Jira wide write is acceptable. (a) Accept: no work, the
   process peaks near 6 GB of 13. (b) Pin the allocator threshold (step 4): one line, unproven at
   full size. (c) Find the retained allocations in `blocks.py`/`overlay.py`: size M, unmeasured
   gain. Recommend (a), with (b) in the benchmark if a figure under 1 GB is wanted.

## Scripts (beside this file)
`build.py`, `build_c.py` (databases), `wr.py` (the write below the Store), `wr1.py` (first stratum
only), `cut.py` (cut and reopen), `cell.sh` (the real harness), `trial.diff` (harness fix + TK-400).
