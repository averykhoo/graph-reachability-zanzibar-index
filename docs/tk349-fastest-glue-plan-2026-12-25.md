# The fastest glue with the least compute: one plan after 3a + 3b (TK-349, 2026-12-25)

> **ACTIVE-PLAN**, session 2026-12-23a. Row: `TK-349`. Four more rows are meant below. Their records are on the main branch and not on this one, so their ids are written as bare numbers here
> (the id form would fail `scripts/handoff_lint.py` on this branch; restore it at the merge): **row 353**, the foreign keys of the edge table on PostgreSQL (step 1); **row 351**, leaf sinks (superseded by step 5 if this
> plan is taken); **row 350**, the storage form, planned elsewhere; **row 352**, each distinct audience stored once.
> Corrections are appended dated at the top. A decision document: nothing in `src/`, `tests/`, `tasks/` or `formal/` changed, and nothing here is built.
> Labels: **RUN** (executed; by the named report unless it says "here"), **READ** (first-hand in the code at `13ac403`, the head of `wt/glue3`, or in the named file), **REASONED** (argued, not run).
> Inputs, all read whole: `docs/tk349-changed-subjects-plan-2026-12-24.md` ("the plan"; its section 11 has the timings and the order 3a, step 4, 3b);
> `docs/tk350-full-size-plan-2026-12-25.md` on branch `wt/scale` ("the full-size plan"; its section 4 states the storage seam); and three independent reports of this session,
> filed only in scratch notes, so **their prototypes and logs still need a tracked home** (the coordinator's job): *profile* (`mem.py`, where the time goes and the floor),
> *schema* (`patch1.py`, a smaller compiled graph), *algorithm* (`topo.py`, the recursive component). Their figures are quoted, not re-run: this note ran two greps and no timing.
> "Floor" is the profile report's: the same row change replayed by the raw driver with only the reads no method can avoid.

## 1. Answer

**Zero cut-out hub nodes.** No change below cuts a node, reads live counts or touches a check. Every node stays closed and every declared relation stays stored.

**The target design, in four sentences.** (1) A write is worked out in memory against **one seam** that owns every statement on closure pairs: it reads whole sides or
rectangles (two id lists, never a list of pairs), keeps the write's pending rows, and hands storage ONE batch of changed rows at the end of the write call. That seam is the
full-size plan's storage seam, so the edge table can take its second form without the glue changing. (2) A recursive component (every Confluence page tree) is solved in
dependency order, in place; only a real data cycle is cleared and iterated. (3) A change crosses every boolean joint as the named people who changed (steps 1, 2 and 4 of the plan).
(4) An `and` / `but not` relation reads the real relations it names instead of private copies, which removes about half of all stored rows and so lowers the floor itself.

**Expected, CPU ms / statements, SQLite, one write** (300 Jira issues, 1,000 people; the Confluence world of the profile report). Columns up to "floor" are RUN by the profile report; the last column is REASONED.

| write | 3a + 3b (+ step 4 on Confluence) | + step 3, the seam (prototype) | floor | after steps 2, 4 and 5 |
|---|---|---|---|---|
| new issue | 292 / 458 | 62 / 55 | 27 | about 35 / 50: rows written fall 3,999 to 1,859 (RUN, schema report), and they are the floor |
| security level change | 81 / 256 | 16 / 42 | 5 | about 16 / 40 (rows 505 to 495: no gain) |
| widest group join (905 pairs) | 201 / 136 | 51 / 58 | 8 | about 45 / 55 (rows 905 to 756) |
| narrow group join (123 pairs) | 51 / 107 | 9 / 35 | 2 | about 9 / 35 |
| Confluence: a person joins the site | 200 / 904 | 16 / 130 | 1 | about 5 / 30 to 50: a few statements per tree depth, no clear-and-rewrite |
| Confluence: restrict a page | 684 / 1,950 | 125 / 191 | 24 | about 100 / 150: outbox rows written fall to the rows that differ (2,716 to 2,170 in the algorithm report's world) |

PostgreSQL, client + server ms, tables with step 1 (RUN, profile): 596 to 164 (floor 135); 118 to 26 (13); 461 to 109 (37); 89 to 21 (6); 350 to 42 (5); 1,448 to 248 (112).
At 1,000 issues the widest join goes 672 to 202 on SQLite (floor 38) and 2,114 to 372 on PostgreSQL (floor 123). One more write belongs in the list because step 2 is aimed at it:
**moving a page with 12 pages below it, 17,552 statements to 64** (RUN, algorithm report, on the half-built 3a; 59,240 to 100 with 39 pages below).

**What this plan changes in the decided order (3a, step 4, 3b):**
- **3a: keep as built.** Its batch (`src/zanzibar/graphindex/core.py::ReachabilityIndex._change_edges_from_unreached`) and its two-list read (`::_closure_rows`) become the first operations of the seam.
- **3b: do not build it as designed.** Its idea, one batch per stratum, stays; its reads and writes through the ORM are exactly what the seam replaces (RUN, profile: SQLAlchemy is 42% to 82% of client CPU after 3a + 3b). Build the stratum batch once, on the seam (step 3).
- **Step 4: build it on the ordered solve (step 2), not on today's clear-and-rebuild.** On a tree it is then the ordinary named pass with names handed down, with no over-delete; over-delete for named people remains only inside a real cycle, which is where its stale-ALLOW risk sits.

## 2. Three contradictions between the reports, settled

1. **"Keep one write in memory" (profile) against "a write buffer is where a stale ALLOW hides" (algorithm).** Both are right, and the owner's later direction decides it: the storage needs
   one batch per write, so the buffer must exist. The algorithm report's danger is a SQL read that misses a pending removal. The profile prototype guards it with session hooks that flush when
   anything else reads the tables (READ, `mem.py::_foreign`: it sees ORM statements only, and a Core statement on the connection would pass it). **Decided, three rules, each a mechanical refusal:**
   (a) no statement on pairs exists outside the seam module, pinned by a test that greps (RUN here: `Edge.` is on 90 lines today, `core.py` 54, `wildcard.py` 16, `invariants.py` 10, `processor.py` 10);
   (b) the buffer lives for ONE write call (the user's edges and their cascade, under the store lock) and is sent before the call returns, not at commit, so no caller's check, lookup or savepoint can ever sit
   between a pending row and the database, and the hooks and the savepoint problem go away; (c) the seam's own reads answer from pending rows first. Early sending is harmless: the prototype passed its
   tests with 19,278 forced flushes (RUN, profile). That is also its weak spot: **the long in-memory path has been exercised on 20 write steps only**, so step 3's first duty is a run with paranoia off.
2. **Operands by reference (schema) against leaf sinks (row 351).** By reference wins: it removes the copy nodes instead of keeping them unclosed, changes no closure rule, and none of the
   four conditions of row 351 arises (READ, `docs/graph-index-redesign-2026-12-24.md` on the main branch, corrections at its top). It reuses the plan nodes derived operands already have (READ, `patch1.py`: `PDerivedComputed`, `PDerivedTTU`).
   Row 351 should be closed as superseded once step 5 is accepted. It is last because its proof and upgrade costs are the largest and because alone it is a loss on wide writes (RUN, schema: a site join 187 to 710 statements until dependents are batched).
3. **One evaluation step for chained relations (schema proposal 3) against "keep the rounds" (algorithm).** Keep the rounds. The fused step saved statements, not CPU (RUN, schema), it changes the
   modelled order of strata, and 20 of 34 scope pins assert that order. After step 3 a statement saved is a read from memory. Rejected under the stop rule; re-measure once, on step 3.

## 3. The seam: taken from the full-size plan, with seven corrections

The full-size plan's section 4 lists `get(pairs)`, `out(subjects)`, `into(objects)`, `apply(changes) -> flips`, `drop_node`, `load(stream)`. Taken, with these changes and reasons:

1. **`get(subjects, objects)` takes two id lists (a rectangle), never a list of pairs.** PostgreSQL costs 32.0 ms for 400 pairs as tuples against 1.3 ms as lists (RUN, profile), and `::_closure_rows` already has this form (READ).
2. **`apply` is two operations.** `change(subject, object, direct, paths) -> flip or nothing` works in memory at once, because the cascade needs each flip before the next read; `send()` hands storage the net rows (new, changed, dead) once. A pair that flips and flips back sends no edge row but keeps both outbox rows, as today (READ, `mem.py::Mem.flush`).
3. **Two layers, and only the lower one has two forms.** The overlay (pending rows, which sides are known complete, flips) is one piece of code. Under it a small backend: read a side, read a rectangle, write one batch, drop nodes, load a stream. Today's rows are the first backend, the packed sets the second.
4. **`into(objects, direct_only)`**: the people who hold a derived edge on a key are that key's recorded answer, and reading only them is what keeps a level change small (READ, `mem.py::Mem.load_direct`). The packed form stores the direct set, so it can serve this.
5. **`drop_nodes(ids)` in one call**, and nodes, residues, residue references and the outbox stay in today's tables under both forms; they are batched in the same write but are not behind the form switch.
6. **A named scope never reads a whole side.** After 3a + 3b the widest join reads 460,260 closure rows to change 2,893 (RUN, profile, 1,000 issues), which grows with people times objects. The prototype reads a rectangle for up to 8 names and whole sides above that (READ, `mem.py::prefetch`); the build reads a rectangle for ANY named scope. Whole sides are for EVERYONE only.
7. **A bound on the buffer.** A person joining a group that sees a million issues changes millions of pairs. The overlay sends and forgets when it holds more than a fixed number of rows (first value 50,000; REASONED). Correct by rule (c) of section 2.

So the full-size plan's build row 2 ("the seam, rows only, no change in statement counts, after 3b") is **replaced by step 3 here**: the seam is where the statements fall, not a neutral refactor after them. Its kill rule 5 should read "the seam needs a change to the glue for the second form".

## 4. The ordered list

| # | change | needs | expected gain | risk |
|---|---|---|---|---|
| 1 | **Row 353: composite foreign keys** from the edge table to node `(store_id, id)`; unique node `(store_id, id)` replaces the `store_id` index | nothing | PostgreSQL, 1,000 issues: issue removed 4,481 to 1,252 ms, level undone 1,566 to 159 (RUN, profile); indexes 230.3 to 230.9 MB | low |
| 2 | **Recursive component solved in dependency order**; only a real data cycle is cleared | finished 3a | move a page 17,552 to 64 statements; site join 51,878 to 1,910; outbox rows written equal the rows that differ in 30 of 30 writes; rows identical to the shipped solve (RUN, algorithm, SQLite) | a cycle taken for a tree, or a reader missing from the list, is a stale ALLOW |
| 3 | **The seam with one write in memory** (section 3), including the stratum batch of 3b and the three small fixes the profile report calls g, k, l, n | 3a; replaces 3b | the table of section 1: 3x to 13x less CPU on SQLite, 3x to 12x on PostgreSQL; a new issue's removal at 1,000 issues 3,650 statements to 83 (RUN, profile, prototype) | the largest build: about 500 prototype lines under every write |
| 4 | **Step 4 on step 2**, and one batch per tree depth inside a component | 2, 3 | a site join no longer grows with people (RUN on 2 alone: 0.54 to 1.34 CPU s from 100 to 300 people) or with pages one by one (1,910 statements at 40 pages, 5,609 at 121) | not built; a wrong depth grouping evaluates a key before its input is final |
| 5 | **Operands by reference**, with dependents found in two statements a round, and a compile-form stamp | 3 (and 4 for Confluence) | closure rows 1,146,632 to 497,549 and 2,162,262 to 284,090; index 66.5 to 29.0 MB; build 45.2 to 25.1 CPU s; new issue 458 to 186 statements (RUN, schema, both Jira worlds; Confluence gains almost nothing) | a dropped "through the parent" dependency is a stale ALLOW that 40 fuzz seeds did not see |
| 6 | Only if measured after 5: named people's exceptions read from `zanzibar_residue_ref`; all objects of one plan evaluated together; `SET LOCAL jit = off` in `take_row_write_lock` | 3 | not measured; aimed at our own Python, 52% to 68% of what remains on joins (RUN share, profile) | touches the evaluator |

**What each step owes.**

1. **Tests:** the `pg` leg; a pin that deleting a node issues no scan (statement plan or timing-free row count). **Sabotage:** drop the unique index, the foreign key must fail to create. **Lean:** none.
   **Upgrade:** one written SQL step for PostgreSQL, 1.8 s per 3.6 million edges, both tables locked meanwhile (RUN, profile, `c.sql`). ⚠ **Open:** SQLite cannot alter a foreign key; say in the step that an
   existing SQLite store keeps its tables and needs nothing, and check that `src/zanzibar/store/schema_io.py` does not then refuse it as outdated (not checked here).
2. **Tests:** the three sabotages of the algorithm report as permanent tests, each on a world that needs what it breaks (every part treated as a tree: 16 of 38 red; order reversed: 6; a change not passed on: 6);
   the one-pass pin re-aimed at a data cycle; the twin fuzz with longer cycles and with a star entering a cycle; the `pg` leg (nothing of it ran on PostgreSQL). **Lean:** recursive components are not modelled; one line in
   `formal/CORRESPONDENCE.md` §7.1. **Upgrade:** none, same rows. **Also in this step:** `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_scc` counts every node of the store before each solve (READ); bound the cycle iteration by the region instead.
3. **Tests:** the stateful hypothesis machine and the scope fuzz with paranoia OFF and ON; row digests against 3a on all six writes, both databases; the `pg` leg and a two-writer test; the guards that count or break
   replaced functions rewritten for the seam (16 and 10 tests were red under the prototype, one a real bug, a stale count on a held ORM object; not every failure was read: RUN, profile). `ParanoiaGuard` is told
   the pairs by `send()`. **Sabotages:** a seam read that ignores a pending removal; `send()` loses the last new row, keeps the last dead row, loses the last outbox row; the fan-out limit and `MAX_PATH_COUNT`
   checked after instead of before; the buffer bound set to 1. **Lean:** no definition changes (same rows, flips and rounds); a §7 entry that the model writes row by row, and the anchors of renamed functions.
   **Upgrade:** none. **Kept from the list of the plan's section 11:** per-edge fan-out limit, cycle check, path limit before the first write, one outbox row per flip, the over-cap warning (missing in the prototype).
4. **Tests:** a permanent cycle witness for named people (the plan's section 8: its sabotage stayed green through 2,000 random batches); a count pin that a site join's statements do not move from 100 to 300 people.
   **Lean:** not modelled, one §7.1 line. **Upgrade:** none.
5. **Tests:** the directed witness for "through the parent" (2 stale ALLOWs when dropped) and for "same object" as permanent sabotage tests; the validation matrix and lookup oracle; the fallback shapes (a grant
   written on the boolean relation, a star parent, object wildcards) each with its own test. **Goldens:** 11 compiled snapshots change, a deliberate regeneration to be reviewed, not a refactor. **Lean, the largest cost:**
   the rules that write copies lose their job for these operands, the delta map changes, and the conformance state comparison, which compares copy rows, goes red until the extractor and model follow; `x from p`
   inside a boolean has no proof today either way. Decide then between updating the model and a §7 gap entry; do not start step 5 without that estimate. **Upgrade:** the stamp lives in the full-size plan's
   `zanzibar_index_form` row (one table for both stamps). A store without it is refused for WRITES with a message naming the step; the step is 7 SQL statements that delete the copies in place (RUN, schema: equal to a
   fresh build on both Jira worlds, SQLite only, 1.81 and 6.69 CPU s) or `rebuild_index`. A last 0.1.x release must refuse a stamped store, the same trap as the full-size plan's section 7.

## 5. Does any step cost time that grows with the size of the site?

A write must cost what it changes: the pairs that flip, and for EVERYONE the audience of the object. Checked against that:

| where | grows with | verdict |
|---|---|---|
| `::_solve_scc`, the node count before each solve (READ, here) | all nodes of the store | remove in step 2 |
| node deletion on PostgreSQL (RUN, plan and profile) | all edges of the store | step 1 |
| `::_keys_referencing` fetching every object that records a dying person (RUN, profile: 3,650 statements at 1,000 issues) | issues | an existence query, in step 3 |
| named scopes reading whole sides (RUN, profile: 460,260 rows read for 2,893) | people times objects touched | section 3, item 6 |
| the region walk of step 2 (RUN, algorithm: 64 statements with 12 pages below, 100 with 39, writing nothing) | the subtree below the changed page, up to the whole space | ⚠ **not solved.** Step 4's per-depth read makes it statements by depth but still rows by subtree. To try in the prototype: evaluate in place, go down only below keys that changed, and rule out a cycle by walking UP the changed key's inputs (REASONED, unproven) |
| the write buffer | pairs changed by one write | bounded, section 3, item 7 |
| the upgrade steps of 1 and 5 | the store, once | acceptable; a full-size store is built fresh in its form and never runs them |
| a new issue's 3,999 closure rows and 3,999 outbox rows | the issue's audience | the floor of this storage; step 5 halves it, and only row 352 (each audience stored once) goes below |

## 6. Rejected, and why

- **Any cut-out hub node, and leaf sinks (row 351):** not needed for any figure here; step 5 removes more rows with no special node.
- **One compiled `SELECT` per group of relations (schema proposal 4):** it joins pair rows in SQL, so it cannot run on the second storage form, and after step 3 it replaces reads that are already two lists.
- **Folding helper relations (schema proposal 5):** a check of a folded name is evaluated, not read, and listing it is no longer answer-sized.
- **A separate path for a new object (algorithm):** a second way to write closure rows, for a write step 3 already brings to 2.3 times its floor.
- **Counts at joints, and one pass replacing the rounds (algorithm's own rejections):** state that cannot heal; a model change for little.
- **Fixed SQL text with a list as one parameter, and `LATERAL` reads (profile, part D):** two dialect texts for 0 to 11 ms a write.
- **`INSERT ... SELECT` and a columnar database:** already rejected with measurements (the plan's section 11; the full-size plan's section 1).
- **`enable_seqscan = off`:** a planner override; if a scan survives step 3 on PostgreSQL, fix the statement's form instead. `jit = off` stays a candidate in step 6.

## 7. Stop rule

A change is built only if, measured on the six writes on BOTH databases with identical rows, it does at least one of: (a) removes a cost that grows with the site (section 5); (b) removes at least 30% of stored
closure rows on a Jira or Confluence world; (c) halves the CPU of at least one of the six writes, or cuts at least 30% on two of them. A change that alters a Lean-modelled definition needs (b), or (c) at twice those figures.
Stop altogether when every one of the six writes is within 3 times its floor or within 20 ms of it. By the step 3 prototype (RUN, profile) the new issue, the level change and the narrow join already meet it on both databases; the widest join (51 against 8 ms, 109 against 37)
and the Confluence restriction do not, nor does the Confluence site join on PostgreSQL (42 against 5), which is what steps 4 to 6 are for. Statements alone are never a reason: after step 3 a statement saved is often a dictionary read.

## 8. The smallest prototype that proves or kills this

Two pieces, both private, on `13ac403` plus the committed 3a + 3b prototype (`docs/evidence/tk349-step3-shape-2026-12-25/`), SQLite and PostgreSQL:

1. **The seam as section 3 states it**: the profile prototype reshaped into overlay plus rows backend, sent per write call, with the buffer bound, and with a SECOND toy backend (the two packed tables of the
   full-size plan's row 0, no compression needed) run beside it and compared pair for pair with counts after every write. Run the stateful hypothesis machine and the scope fuzz with paranoia off; the six writes on both
   databases; two writers on PostgreSQL. **Kills the plan:** an oracle difference that follows from holding rows back; the second backend needing any change in the glue; or less than half the prototype's gain surviving
   rules (a) to (c) of section 2.
2. **The ordered solve on top of 1, with named scopes handed down a tree** (step 4's tree case), on Confluence at 40 and 121 pages and 100 and 300 people, plus the page move and the upward cycle check of section 5.
   **Kills step 4 as planned:** statements that still grow with people; a cycle witness that passes without over-delete.

Step 5 already has stand-alone evidence; it needs no prototype to decide the plan, only the Lean estimate before it starts.

## 9. Limits of this note

- It decides from three reports and from reading code; it measured nothing. The last column of section 1 is arithmetic on rows, not a run.
- The reports used different bases: the algorithm report ran on a half-built 3a, the schema report on `c1128f0`, the profile report on `229a5d9`, each with the 3a + 3b prototype. No two proposals were ever run together except by the schema report.
- Nothing of steps 2, 4 or 5 ran its tests on PostgreSQL. The in-place upgrade of step 5 ran on SQLite only. Step 3 has no concurrency test and no test-suite run on PostgreSQL.
- Worlds are synthetic, 1,000 people, 300 or 1,000 issues, 40 to 121 pages. Nothing here was measured at 1,000,000 issues or 600,800 pages; section 5 is the argument that it need not be feared, not a measurement.
