# The fastest glue with the least compute: one plan after 3a + 3b (TK-349, 2026-12-25)

FROZEN 2026-12-26 (session 2026-12-26a): TK-349 closed; below, the plan as it stood

> **ACTIVE-PLAN**, session 2026-12-23a. Row: `TK-349`. Four more rows are meant below. Their records are on the main branch and not on this one, so their ids are written as bare numbers here
> (the id form would fail `scripts/handoff_lint.py` on this branch; restore it at the merge): **row 353**, the foreign keys of the edge table on PostgreSQL (step 1); **row 351**, leaf sinks (superseded by step 5 if this
> plan is taken); **row 350**, the storage form, planned elsewhere; **row 352**, each distinct audience stored once.
> Corrections are appended dated at the top. A decision document: nothing in `src/`, `tests/`, `tasks/` or `formal/` changed, and nothing here is built.
> **2026-12-25, later the same day: the prototype of section 8 was built and measured. Results, predicted against measured, and build / do not build for each change: section 10.** Three statements above it are corrected there:
> the open question of section 5 (the region walk) is solved; one read of the seam scans the whole edge table on PostgreSQL unless it is written another way; `jit = off` moves from step 6 into step 3.
> **2026-12-25, later still: an independent check of the prototype found five faults that section 10 had not said.** All five are fixed and measured again: **section 11**, which also corrects sections 3, 5 and 10 where they are marked.
> No build decision is reversed; steps 3 and 5 each gain things they owe.
> **2026-12-25, last: a second check found two of those repairs incomplete** (one read still grew with the site, one count was forgotten). Repaired and measured in **section 12**, which also replaces section 11's list of what is not bounded.
> **2026-12-25, whole blocks:** the seam takes blocks and each change is evaluated once along its long side. The widest join at 1,000 issues falls from 233 to 130 ms on SQLite, under the limit of 150 by a thin margin; the hoped-for 95 was missed. **Section 13**, with the order to build it in.
> **2026-12-25, correction to section 13: a third check found a stale ALLOW, committed, at the default bound,** when edges and cascade are separate calls, as `Store` sends them. It dates from the buffer bound of section 11. Repaired, with two smaller faults found on the way: **section 13, "Correction"**.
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
7. **A bound on the buffer.** A person joining a group that sees a million issues changes millions of pairs. The overlay sends and forgets when it holds more than a fixed number of rows (first value 50,000; REASONED). Correct by rule (c) of section 2. **Corrected in section 11:** testing the bound between batches does not bound anything; the work itself must be cut into pieces.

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
| `::_keys_referencing` fetching every object that records a dying person (RUN, profile: 3,650 statements at 1,000 issues) | issues | an existence query, in step 3; missing in the first prototype, now there: section 11, item 1 |
| named scopes reading whole sides (RUN, profile: 460,260 rows read for 2,893) | people times objects touched | section 3, item 6 |
| the region walk of step 2 (RUN, algorithm: 64 statements with 12 pages below, 100 with 39, writing nothing) | the subtree below the changed page, up to the whole space | ⚠ **not solved.** Step 4's per-depth read makes it statements by depth but still rows by subtree. To try in the prototype: evaluate in place, go down only below keys that changed, and rule out a cycle by walking UP the changed key's inputs (REASONED, unproven) |
| the write buffer | pairs changed by one write | bounded, section 3, item 7, and only so with section 11, item 5; the list of objects still to be evaluated is not bounded by it |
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

## 10. Results of the prototype (2026-12-25)

A private prototype of steps 1 to 5, in `docs/evidence/tk349-fastest-glue-2026-12-25/`; nothing in `src/` changed. Everything here is **RUN** by this note unless marked.
`seam.py` (420 lines) is the seam and the write kept in memory, one piece of code; `glue.py` (425) is the glue on it, with the recursive solve; `packed.py` is a toy second storage form; `by_reference.py` is step 5,
applied to a copy. Each file's first lines say how to run it. Raw figures: `results.jsonl`; fuzz, sabotage and two-writer output: `runs.txt`.

### Verdict

**The plan holds, and none of the kills of section 8 fired.** No hub node is cut out, no live count is read to choose a method, and the glue did not change for the second storage form. Every write takes 24 to 97 statements,
and that number does not grow with people. With steps 1 to 4, every one of the listed writes on both databases costs 2.3 to 135 times less CPU than the 3a + 3b prototype.

| # | change | verdict | deciding figure |
|---|---|---|---|
| 1 | composite foreign keys (row 353) | **build** | PostgreSQL, 1,000 issues, on top of steps 2 to 4: issue removed 3,432 to 160 ms, level undone 1,476 to 57 ms. Without it these two grow with the store, whatever else is built |
| 2 | recursive component in dependency order | **build**, with the upward walk below | page move 597 to 5 ms, 1,767 to 26 statements, and the same 26 with 40 and with 121 pages |
| 3 | the seam, one write in memory, one batch per stratum | **build**, with the five amendments below and the four of section 11 | new issue 343 to 86 ms on SQLite and 617 to 224 on PostgreSQL (300 issues); widest join 666 to 225 and 2,326 to 929 (1,000 issues) |
| 4 | named people inside a recursive component | **build together with 2**: it is the same loop, 60 lines | a person joins the site: 199 to 17 ms, 904 to 66 statements, the same 66 with 100 and with 300 people |
| 5 | operands by reference | **build, last**, after the Lean estimate of section 4, **and only with the lookup repair of section 11, item 3** (without it "who has this permission" sends 32% to 39% more statements) | with driver text, new issue 67 to 56 ms and 153 to 86, site join at 1,000 issues 208 to 125 and 427 to 277. Passes the stop rule by (b), stored rows, not by (c). Confluence gains nothing |
| 6a | on PostgreSQL: one spelled-out index probe an id for "what do these lead to", and `SET LOCAL jit = off` | **build, inside step 3** | without them that read scans the whole edge table: widest join at 1,000 issues 929 to 326 ms |
| 6b | the two bulk inserts as driver text | **build for PostgreSQL** (new issue 224 to 153 ms; a page restriction 278 to 188, both together with 6a), **not for SQLite** (0% to 22%, inside the noise on most writes) | |
| 6c | the rest of step 6: exceptions read from `zanzibar_residue_ref`, all objects of one plan evaluated together | **not built, not measured**; the second is the only candidate left for the two writes still far from the floor | |

### Predicted against measured (SQLite, ms / statements; 300 issues, or Confluence with 40 pages)

| write | floor | predicted for steps 2, 4 and 5 | measured, steps 2 to 4 | measured, steps 2 to 5 | |
|---|---|---|---|---|---|
| new issue | 27 | 35 / 50 | 86 / 51 | 54 / 40 | slower than predicted: the 3,718 rows left are inserted by our own Python and the driver |
| level change | 5 | 16 / 40 | 19 / 39 | 17 / 36 | as predicted |
| widest join | 8 | 45 / 55 | 67 / 52 | 60 / 53 | slower |
| narrow join | 2 | 9 / 35 | 14 / 42 | 12 / 44 | slower by 3 ms |
| person joins the Confluence site | 1 | 5 / 30 to 50 | 17 / 66 | 18 / 68 | 3 times the prediction, 11 times less than before |
| restrict a page | 24 | 100 / 150 | 142 / 67 | 133 / 64 | fewer statements, more CPU |
| page move (13 pages move) | not measured | 64 statements | 5 / 26 | 5 / 27 | better |

Stop rule of section 7, corrected (the first text named misses on SQLite only, and called the new issue in): with steps 2 to 4 as measured in section 11, **on SQLite** the widest join (66 against 8) and the page restriction (151 against 24) miss it, and the new issue (79 against 27) and the
Confluence site join (20 against 1) pass with nothing to spare. **On PostgreSQL**, with 6a and 6b, the Confluence site join misses it (37 against 5) and the widest join does by a little (117 against 37); the restriction (198 against 112) is in.
What is left there is our Python per changed pair, not SQL: 13 pages times 282 people through the pointwise evaluator. By the rule, 6c is the next thing to try, and nothing else.

### All figures

CPU ms, client plus server, median of 3 after one warm-up, scaled to one machine speed by a fixed loop run before and after each write (other work shared the machine); each cell is the write, then its undo, then the statements of the write.
The graph index alone, without the `Store`, its own checks off. c1128f0 is the head of `wt/glue`; "3a + 3b" is the earlier prototype, with step 4 on Confluence. PostgreSQL columns have the composite foreign keys, except c1128f0.
"Driver text" is 6a and 6b together. c1128f0 on Confluence and PostgreSQL has 2 runs, not 3.

**Jira, 300 issues, SQLite**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference, driver text |
|---|---|---|---|---|---|
| new issue; removed | 6,335, 5,550 / 31,381 | 343, 487 / 458 | 86, 91 / 51 | 67, 81 / 51 | 56, 58 / 40 |
| security level; undone | 1,168, 1,334 / 6,148 | 92, 84 / 256 | 19, 21 / 39 | 17, 19 / 39 | 16, 17 / 36 |
| widest group join; leave | 4,564, 3,334 / 16,062 | 205, 240 / 136 | 67, 74 / 52 | 63, 66 / 52 | 55, 62 / 53 |
| narrow group join; leave | 573, 514 / 2,512 | 54, 53 / 107 | 14, 14 / 42 | 13, 12 / 42 | 12, 12 / 44 |
| person joins the site; leaves | 2,084, 1,837 / 9,298 | 311, 426 / 108 | 86, 80 / 48 | 82, 84 / 48 | 57, 65 / 52 |

**Jira, 300 issues, PostgreSQL**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference, driver text |
|---|---|---|---|---|---|
| new issue; removed | 7,122, 7,971 / 29,263 | 617, 784 / 460 | 224, 146 / 42 | 153, 126 / 37 | 86, 69 / 39 |
| security level; undone | 2,762, 3,474 / 6,143 | 139, 142 / 253 | 32, 50 / 33 | 27, 43 / 34 | 24, 36 / 36 |
| widest group join; leave | 6,524, 4,525 / 15,909 | 560, 629 / 136 | 156, 141 / 52 | 110, 94 / 53 | 101, 96 / 54 |
| narrow group join; leave | 1,049, 831 / 2,511 | 107, 106 / 107 | 25, 23 / 42 | 21, 19 / 43 | 24, 24 / 45 |
| person joins the site; leaves | 3,590, 3,408 / 8,650 | 571, 806 / 108 | 137, 149 / 48 | 116, 113 / 49 | 102, 87 / 53 |

**Jira, 1,000 issues, SQLite**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference, driver text |
|---|---|---|---|---|---|
| new issue; removed | 5,741, 4,886 / 31,381 | 292, 727 / 458 | 84, 93 / 51 | 82, 91 / 51 | 52, 43 / 40 |
| security level; undone | 1,845, 1,912 / 7,157 | 96, 88 / 259 | 25, 24 / 41 | 24, 21 / 41 | 21, 15 / 38 |
| widest group join; leave | 11,346, 10,705 / 52,142 | 666, 654 / 262 | 225, 223 / 80 | 179, 224 / 80 | 216, 254 / 77 |
| narrow group join; leave | 2,001, 1,845 / 8,911 | 149, 149 / 113 | 35, 35 / 42 | 35, 31 / 42 | 27, 31 / 44 |
| person joins the site; leaves | 6,230, 6,976 / 29,877 | 1,211, 1,853 / 201 | 268, 241 / 81 | 208, 196 / 81 | 125, 179 / 74 |

**Jira, 1,000 issues, PostgreSQL**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference, driver text |
|---|---|---|---|---|---|
| new issue; removed | 15,739, 13,868 / 29,263 | 619, 1,211 / 460 | 248, 160 / 42 | 157, 105 / 37 | 100, 84 / 39 |
| security level; undone | 2,648, 3,676 / 7,152 | 156, 169 / 256 | 38, 57 / 35 | 26, 36 / 36 | 24, 34 / 38 |
| widest group join; leave | 18,731, 17,621 / 51,687 | 2,326, 2,075 / 262 | 929, 921 / 84 | 326, 331 / 81 | 336, 277 / 78 |
| narrow group join; leave | 3,767, 3,201 / 8,910 | 257, 248 / 113 | 83, 55 / 42 | 62, 52 / 43 | 55, 49 / 45 |
| person joins the site; leaves | 12,877, 12,316 / 27,833 | 2,454, 3,635 / 205 | 690, 780 / 85 | 427, 359 / 82 | 277, 282 / 75 |

**Confluence, 40 pages, 300 people, SQLite**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference (without driver text) |
|---|---|---|---|---|---|
| person joins the site; leaves | 47,179, 58,103 / 328,921 | 199, 182 / 904 | 17, 17 / 66 | 16, 18 / 66 | 18, 18 / 68 |
| page restricted; lifted | 15,000, 20,011 / 96,874 | 639, 619 / 1,950 | 142, 152 / 67 | 154, 134 / 67 | 133, 142 / 64 |
| new page; removed | 1,941, 1,700 / 9,375 | 114, 112 / 373 | 19, 19 / 55 | 18, 19 / 55 | 19, 19 / 52 |
| page moved; back | - | 597, 602 / 1,767 | 5, 5 / 26 | 5, 5 / 26 | 5, 5 / 27 |

**Confluence, 40 pages, 300 people, PostgreSQL**

| write | c1128f0 | 3a + 3b | steps 2 to 4 | + driver text | + by reference (without driver text) |
|---|---|---|---|---|---|
| person joins the site; leaves | 67,307, 145,480 / 328,867 (one run) | 354, 338 / 904 | 39, 33 / 66 | 32, 32 / 67 | 39, 36 / 68 |
| page restricted; lifted | 30,747, 33,452 / 96,785 | 1,306, 1,682 / 1,940 | 278, 451 / 73 | 188, 302 / 67 | 258, 389 / 70 |
| new page; removed | 3,956, 3,228 / 9,371 | 230, 224 / 370 | 52, 43 / 46 | 40, 34 / 47 | 51, 39 / 46 |
| page moved; back | 50,016, 47,696 / 107,438 (one run) | 1,425, 1,420 / 1,754 | 11, 10 / 26 | 11, 11 / 27 | 11, 11 / 27 |

"-": the page move on c1128f0 was not waited for on SQLite. 3a + 3b on the tables as shipped, for step 1: `results.jsonl`, `tables: shipped`.

**Growth** (SQLite, steps 2 to 4; site join / restrict / page move, statements): 100 people and 40 pages 66 / 67 / 26; 300 people and 40 pages 66 / 67 / 26; 100 people and 121 pages 75 / 77 / 26; 300 people and 121 pages 75 / 78 / 26.
One more level of the tree costs 9 statements. CPU follows the pairs that change: a site join 14, 15, 37 and 36 ms; a restriction 50, 155, 134 and 407.

### Are the answers right?

- **Same rows.** After each of 138 measured steps one digest of all node, edge, residue, reference and ordinal rows, by name: equal between 3a + 3b, the prototype and the prototype with driver text, on both databases (1,000 issues on SQLite only);
  c1128f0's own Confluence site join gives it too. The outbox is equal on Jira. On Confluence it is shorter, as intended: a page move writes 2 rows for 7,828, a restriction 7,370 for 7,916 (7,202 pairs really change).
- **Oracle, steps 1 to 4: 1,080,546 facts, 0 wrong**, over 278 random schemas (101 with recursion through stored tuples) with stars, usersets, nested groups, removals and re-adds, and 3,502 whole row states equal to c1128f0's.
  Of these, 151,866 with the full invariant checks on in every commit; 169,506 with the buffer bound at 1 (867 early sends); 75,966 on PostgreSQL. After every write the outbox replays to the closure.
- **Oracle, with step 5: 441,210 facts, 0 wrong**, 59,712 of them on PostgreSQL.
- **Second storage form:** 131,196 of the facts were answered to the glue from the packed tables, with 1,333 reads and all pairs and counts after 470 batches equal to the rows. No line of `glue.py` knows about it.
- **Two writers** on PostgreSQL, 120 writes on shared objects: 0 errors, answers right, rows equal to a fresh store. Without the store lock: 17 errors and a red audit.
- **Suites on the prototype:** the hypothesis machine and the Atlassian fixtures, 439 of 439; the validation matrix, scope fuzz, processor, blind-audit and lookup-oracle modules green. **18 tests are red, all read:** 17 replace or count a method of the
  shipped processor that the prototype no longer calls, so what they break or count is not there; one pins that a two-page cycle tells its readers about everyone, and now it tells them only the person who changed. They are owed a rewrite in step 3, as section 4 says.

**Sabotage.** 9 of 10 rules went red in 60 fuzz seeds (0 wrong cases without a break), and the directed worlds of `witness.py` make 7 of them red by name:

| rule broken | fuzz: wrong cases | directed world |
|---|---|---|
| a read does not see a pair removed earlier in the same write | 5, all stale ALLOW | 2 stale ALLOW |
| the reverse read does not see pending pairs | 4 | none written |
| the batch loses its last new pair / keeps its last dead pair / loses its last outbox row | 26 / 26 / 22 | 1 wrong deny / 1 stale ALLOW / none |
| a data cycle is taken for a tree | 3 | 4 stale ALLOW |
| a cycle is not cleared for the named people first | 1, stale ALLOW | 4 stale ALLOW |
| a changed key does not tell the keys below it | 8 | 6 stale ALLOW |
| one changed person is dropped on the way down | 2 | 3 stale ALLOW |
| keys evaluated in any order | **0, stays green** | none |
| step 5: "through the parent" dependents dropped / "same object" dependents dropped | not run | 2 / 1 stale ALLOW |

The order is not a safety rule here: a key evaluated too early is told again when its input changes. It only saves work. That differs from the algorithm report's one-pass prototype, where reversing the order gave wrong answers, and it is safer: **build it this way.**
The cycle case, which stayed green through 2,000 random batches before, now has a directed world that needs the clearing (section 8's last kill).

### What changes in the plan

1. **Step 2, the open point of section 5 is solved.** The solve never walks the subtree. From each waiting key it reads UP (the keys it depends on, one read a level), evaluates every key none of whose ancestors waits, and goes down only below keys whose answer changed.
   A key found among its own ancestors is on a data cycle. Cost: the depth of the tree above, plus what changed.
2. **The seam needs one more operation than the full-size plan's section 4 lists:** `reach(subjects, types, relations)`, "which objects of these kinds do these lead to", by name, for finding dependents.
   It joins the node table today; the toy second form answers it from `out` plus node names. The full set used: `into`, `into` direct only, `out`, `rect` (two id lists, any size), `reach`, `write` (new, changed, dead: once), and `drop`.
3. **"Does anybody still hold this object directly?" must be arithmetic, not a read:** the node's reference count minus its outgoing direct edges. Asked of the table, a leave read 49,009 pairs, the whole audience of 260 issues.
4. **On PostgreSQL, a list of 900 ids in `out` reads the whole edge table** (3.6 million rows, 3 times a write, seen with `auto_explain`): the planner takes every id for an average source. That is a cost growing with the site, so 6a is part of step 3.
   A cheaper cure is open, REASONED: most of these objects can never lead anywhere, and the compiled schema knows which relations can.
5. **Whole-write entry points are part of the gain:** all edges of a write and their cascade must be one call. `Store` and `TupleSource` were not wired in the prototype; `src/zanzibar/store/apply.py::advance_index` is the place (REASONED).

**Upgrade steps.** 1: `composite_fk.sql`, PostgreSQL only; an existing SQLite store keeps its tables and is not refused (READ, `src/zanzibar/store/schema_io.py::refuse_reusable_node_ids` looks only for the node table's id rule). 2 to 4, 6: none, same rows.
5: `upgrade_by_reference.py`, 8 statements in one transaction: 649,083 of the edges of the 300-issue store and 2,121,828 of the 1,000-issue store deleted in 2.2 and 8.2 CPU seconds; the upgraded Confluence store equals a fresh build row for row
(27,473 edges, 124 residues, 734 nodes). The same statements on PostgreSQL left the same rows (counts and sums over ids and counts of edges, nodes and residues; Confluence and 300 issues). The form stamp was not built.

### Limits of this section

- Synthetic worlds of 300 and 1,000 issues, 40 and 121 pages. Nothing was run at 1,000,000 issues or 600,800 pages.
- The limits on fan-out and path count were not sabotaged here, and both had a fault: section 11, items 2 and 4.
- 6a and 6b were timed together on most writes, so their shares are not known apart; only the widest and site joins at 1,000 issues were seen with 6a's parts added one at a time.
- Two fuzz runs stopped on faults of the harness and were run again or dropped: the toy form's tables vanished with a refused first write (fixed), and the toy form alone cannot serve `check`, which reads the edge table (dropped).
- The engine-level refusal of SQL outside the seam covers the write call only. `check`, the lookups and the invariant checks still read the edge table directly.

## 11. Five faults found by an independent check, and their repair (2026-12-25)

Everything here is **RUN** by this note unless marked. Base of comparison: the prototype as committed at `4a2e106` ("before"), on the same worlds, in turn. The check could not break the answers, the equal rows, the speed or "no hub node".
`seam.py` is now 542 lines and `glue.py` 448. `limits.py` holds the four write cases as directed worlds, each also run with its rule broken; `lookups.py` the lookup one.

| # | fault, confirmed | repair | before | after |
|---|---|---|---|---|
| 1 | taking ONE grant of a group off one object read every residue that names the group, and every such object | `seam.py::Overlay.mentioned`: does ANY residue name this person, one index probe a person, pending changes counted | (the check's run) 2.6 ms at 100 objects, 25.6 at 8,000; statements 19 to 27 | 19 statements at 1, 100, 1,000 and 8,000 objects; 2.6, 2.6, 2.6 and 3.8 ms; the same 19 on PostgreSQL |
| 2 | a write refused by the fan-out limit first read both sides and the whole rectangle | the sides are COUNTED first, all edges of a write in one statement (`::sizes`, `::capped`) | (the check's run) 8,000 by 8,000: 347 statements, 28,918 ms | 5 statements, 3.2 ms, at every size; shipped code 9 and 6.0 |
| 3 | by reference made "who has this permission on this object" dearer | see below | Confluence, four permissions: 874 to 2,253 statements as shipped, 1,184 to 3,130 by reference | 233 to 449 by reference; 252 to 491 with today's rows and the same repair |
| 4 | the path-count limit was compared edge by edge, so one batch could store a count above it | the batch is summed per pair, then compared, before the first change (`::people_`) | limit 3, four ways to one object: accepted, 4 stored | refused, as shipped |
| 5 | the buffer bound was tested only between batches | the work is cut: one stratum into pieces of keys (`glue.py::cut`), one batch into pieces of pairs, one edge too large by itself into rectangles that are each read, written and forgotten (`::wide`) | bound 100, one person gains 3,000 objects: 9,001 pairs pending | 100 pending |

**Item 3: the cause is not the one the check argued.** The extra read per ordinary operand (`::_untainted_reverse_userset_keys`) adds only a few statements of several hundred. Counted by caller, the cost is that the lookup decides each userset that might be a member by a `check` of its own,
and each of those reads the object's stored parents again; by reference has more operands behind a parent, so it repeats more. A write already keeps those reads for the length of its cascade (`_stored_cache_scope`, `_node_cache_scope`). Opening the same two for the length of one
lookup is five lines, holds nothing afterwards (at READ COMMITTED it also makes one lookup read its parents at one moment, REASONED), and answers are equal by name on all 17 questions asked:

| sum of all questions | shipped | today's rows, parents read once | by reference, parents read once |
|---|---|---|---|
| Confluence, 40 pages: 5 permissions of a page, 2 people | 6,072 statements, 1,791 ms | 1,539, 591 ms | **1,417, 565 ms** |
| Jira, 300 issues: 8 permissions of an issue, 2 people | 2,502, 1,070 ms | 1,285, 740 ms | **1,235, 650 ms** |

So this repair is worth building **by itself, now, whatever becomes of step 5**: it needs no new form. With it by reference no longer makes this lookup slower on either measure; single questions differ by up to 3 statements either way.
It is still hundreds of statements for one lookup, because candidates are decided one by one: a separate piece of work, not this plan's.

**What is bounded, and what is not.** One person gaining 12,000 objects, 44,001 changed pairs in the largest batch: at a bound of 2,000 never more than 2,000 pairs pending or 7,998 read, peak memory 38 MB against 118 at the default 50,000. Nodes, residues and the flips already sent are forgotten too; the flips are read again from the outbox.
**Not bounded:** the list of objects whose answer must still be looked at, about 0.9 KB an object (from a memory trace), so about 1 GB for a person who gains 1,000,000 (REASONED). The shipped code holds that list as well. Bounding it means reading the rounds from the outbox in stretches; owed by step 3 if such joins must run on a small machine.
Nor is a single data cycle, or the audience of a single object, cut into pieces. A small bound costs statements (3,448 against 72 for 3,000 objects at a bound of 100), so 50,000 stays the first value. A very small one can be passed by one rectangle (9 pending at a bound of 5).
One more consequence: a refusal that comes after a piece was sent leaves that piece in the open transaction, as a refusal of a later edge always did. The caller must roll back, and step 3 owes a refusal to commit after such an error.

**What the repairs cost.** 1 to 8 more statements a write, and CPU up by 9% at the median of all measured pairs. A few rose by 25% to 38%: the Confluence site join does so repeatedly (15 to 20 ms on SQLite, 32 to 41 on PostgreSQL), the others do not repeat between rows and look like the noise of a shared machine (REASONED). CPU ms and statements, each "write; undo"; PostgreSQL with the composite foreign keys; other work shared the machine:

| write | SQLite before | SQLite after | PostgreSQL before, driver text | PostgreSQL after, driver text | the same, by reference |
|---|---|---|---|---|---|
| **300 issues:** new issue | 75; 77 / 51; 79 | 79; 80 / 52; 83 | 165; 119 / 37; 80 | 171; 120 / 38; 84 | 103; 78 / 40; 68 |
| security level | 16; 20 / 39; 61 | 17; 19 / 42; 64 | 24; 36 / 34; 62 | 27; 40 / 37; 65 | 26; 38 / 39; 58 |
| widest join | 62; 66 / 52; 54 | 66; 69 / 58; 60 | 108; 96 / 53; 55 | 116; 104 / 59; 61 | 108; 95 / 60; 61 |
| narrow join | 12; 11 / 42; 42 | 13; 12 / 48; 48 | 23; 22 / 43; 43 | 26; 24 / 49; 49 | 26; 24 / 51; 51 |
| site join | 72; 73 / 48; 55 | 78; 80 / 51; 58 | 121; 106 / 49; 56 | 121; 116 / 52; 59 | 93; 93 / 56; 57 |
| **1,000 issues:** new issue | 84; 88 / 51; 80 | 106; 82 / 52; 83 | 167; 125 / 37; 81 | 171; 123 / 38; 84 | not run again |
| security level | 22; 21 / 41; 62 | 24; 22 / 44; 64 | 29; 45 / 36; 63 | 30; 44 / 39; 65 | not run again |
| widest join | 205; 268 / 80; 86 | 249; 217 / 88; 94 | 350; 299 / 81; 87 | 389; 321 / 89; 95 | not run again |
| narrow join | 32; 31 / 42; 42 | 35; 35 / 48; 48 | 64; 57 / 43; 43 | 62; 56 / 49; 49 | not run again |
| site join | 265; 238 / 81; 95 | 214; 292 / 84; 98 | 350; 329 / 82; 96 | 425; 353 / 85; 99 | not run again |
| **Confluence:** site join | 15; 15 / 66; 67 | 20; 19 / 74; 75 | 34; 32 / 67; 68 | 37; 35 / 75; 76 | 35; 35 / 77; 78 |
| restrict a page | 136; 147 / 67; 65 | 151; 154 / 72; 70 | 192; 307 / 67; 66 | 198; 335 / 72; 71 | 198; 254 / 69; 67 |
| new page | 19; 19 / 55; 53 | 21; 21 / 56; 55 | 47; 35 / 47; 54 | 46; 40 / 48; 56 | 41; 33 / 48; 53 |
| page moved | 6; 6 / 26; 24 | 5; 5 / 27; 25 | 10; 9 / 27; 25 | 12; 12 / 28; 26 | 9; 9 / 29; 27 |

Against the 3a + 3b prototype, run again in the same turn, every one of these writes is still at least 1.95 times cheaper (the widest join at 1,000 issues on PostgreSQL without 6a; 5.4 times with it), and the page move about 150 times. All rows, all versions and both databases: `results.jsonl`, `run: section 11`.

**Are the answers still right?** Yes. **0 wrong in 1,507,944 facts against the oracle** and 228,522 against a second evaluator, over 444 random schemas (189 recursive), with 4,378 whole row states equal to c1128f0's; every accept and refuse equal too, also with a fan-out limit of 4 and path-count limits of 1 and 2.
Of these facts: 278,436 by reference, 112,782 on PostgreSQL, 39,768 with object wildcards, over 400,000 with a buffer bound of 1 to 8, where one write is cut into many pieces. The toy second form answered 2,104 more reads and equalled the rows after 399 batches; `glue.py` still does not know it.
One digest of all rows is equal between 3a + 3b and the repaired prototype after each of the 28 measured steps, on both databases (1,000 issues on SQLite only), and with a bound of 2,000. Two writers on PostgreSQL: no errors, rows equal to a fresh store, at bounds of 50,000 and 5.
Suites: 177 passed and the same 6 red as in section 10 (they patch methods the prototype does not call); hypothesis, Atlassian fixtures and scope fuzz 443 of 443 at a bound of 5; lookup oracle green in both forms.
**New, step 5 owes it:** by reference, 3 cases of `tests/test_matrix.py::test_matrix_4way_boolean` stop at their guard "boolean fixture minted no leaf families", because that form makes none there; with the guard taken out in the copy they pass. The fixture needs a relation that keeps a private family.

**Sabotage of the new rules.**

| rule broken | directed world (`limits.py`) | fuzz, 40 seeds |
|---|---|---|
| `staleref`: a residue removed in this write still counts as naming the person | red: a dead group's node is left, rows differ | red, 5 cases |
| `pairlimit`: each edge of a batch compared alone | red: 4 stored over a limit of 3 | green: random histories did not need it |
| `latecap`: no count before the reads | red: accepted | not run |
| `nobound`: nothing is cut | red: 9,001 pending at a bound of 100 | green, as it must be: cutting changes no answer |

**What step 3 owes on top of section 4:** the counts before the reads, the summed path limit, the existence probe and the cut, each with its row of `limits.py` as a permanent test; the bound at 1 as a permanent fuzz run (it is what exercises `wide`);
and four more reads in the storage seam, which the full-size plan's packed form must answer too: `sizes` (how many pairs on each side, not read), `page` (one stretch of one side, by id), `held` (the sum of one side's direct counts), beside `reach` of section 10. The toy second form has all of them.
On PostgreSQL the probe and the counts use index-only scans on the 1,000-issue store (RUN, `explain`). A count costs about 1 ms per 1,000 to 3,000 pairs of the side, so like the shipped limit it is cheap, not free.

**Not done:** nothing in this section ran at 1,000,000 issues. By reference was not run again at 1,000 issues. The prototype is still not wired into `Store`.

## 12. Two faults left by section 11, and their repair (2026-12-25, later)

A second independent check found that two repairs of section 11 were not complete. Both are confirmed here, and repaired. Everything is **RUN** by this note unless marked. "Before" is the prototype at `0b78709`; both databases, each with its own server or file.
`limits.py` has three new cases, `pages`, `after` and `climb`; each also runs with its rule broken. Neither fault could give a wrong answer: they cost time and memory.

| # | fault | repair | before | after |
|---|---|---|---|---|
| 1 | an edge larger than the buffer bound read the people who reach its subject in stretches ordered by person. No index has (store, object, person) in order, so both databases could walk the pair index of the whole store | `seam.py::Rows.who`: one unordered read of one object's people, kept as two number arrays, 16 bytes a person. **No new index** | SQLite without statistics: 41, 25,041 and 100,041 units of database work with 0, 500,000 and 2,000,000 unrelated pairs | 18, 18 and 18 |
| 2 | sending the buffer also dropped the counts of the sides, and asking for a dropped count read the whole side | a missing count is counted again, never read (`::Overlay.ahead`, `::behind`), all of one piece in one statement (`::edges`) | a refused grant of a 60,000-person group after one small edge: 60,001 pairs read, 180 to 266 ms on SQLite | 1 pair read, 10 to 22 ms |
| 3 | the walk up a recursive component had no bound | the bound is asked before each stretch of keys (`glue.py::solve`, `climb`) | bound 100, 3,000 pages below one: 3,000 pairs held | 500 |

**Item 1, figures.** One fixed edge: a group of 300 people joins a group that leads to 200 objects. A unit is 100 steps of SQLite's virtual machine, an exact count and not a time; on PostgreSQL it is CPU ms of the server.

| unrelated pairs | SQLite, no statistics: whole write / reading the people | SQLite, after `ANALYZE` | PostgreSQL, no statistics | PostgreSQL, after `VACUUM ANALYZE` | paged by person, as before: reading the people, in the same four settings |
|---|---|---|---|---|---|
| 0 | 48,165 / 18 | 47,260 / 18 | 1,176 / 0 | 1,127 / 2 | 41; 66; 2; 2 |
| 500,000 | 48,165 / 18 | 48,125 / 18 | 1,199 / 0 | 1,079 / 0 | 25,041; 66; 21; 0 |
| 2,000,000 | 48,165 / 18 | 48,125 / 18 | 1,258 / 0 | 1,123 / 0 | 100,041; 66; 69; 67 |

The plans, at 2,000,000 pairs (all of them, with buffers: `runs.txt`):

| read | SQLite, both settings | PostgreSQL, no statistics | PostgreSQL, with statistics |
|---|---|---|---|
| the people, now | `ix_zanzibar_edge_store_object (store_id=? AND object_id=?)` | bitmap scan of the same index, 6 pages | index scan of the same index, 6 pages; the same plan when asked through a cursor, as the prototype does (seen at 500,000) |
| the people, before | no statistics: the unique index, `(store_id=? AND subject_id>?)`; with them: the object index and a sort | the unique index, person open, 375 pages | the same, 376 pages |
| a stretch of the objects (unchanged) | the unique index, `(store_id=? AND subject_id=? AND object_id>?)` | the same index, then a sort of one side, 5 pages | the same index, in order, 4 pages |

- With statistics PostgreSQL chose right at 500,000 pairs and wrong at 2,000,000, so running `ANALYZE` was no cure.
- The new read does not leave the planner that choice: it has no order to satisfy. It is the same question as `into`, which every write asks. On a table of a few hundred pairs PostgreSQL reads the whole table, as it should.
- Statistics taken when the store was very different were not tried. They could mislead this read as they could mislead `into` and the shipped code (REASONED).
- Paging by the row's own id was considered. SQLite's object index holds that id in order, PostgreSQL's does not, so it would need two forms (REASONED). Not built.
- 299,999 people: `who` keeps 5.0 MB (6.5 at its peak), `into` 54 to 55, on both databases. It is closed before anything is written.
- Without statistics PostgreSQL sorts one side again for each stretch of objects. That grows with the edge, not with the site.

**Item 2, figures.** A group of 60,000 people is granted on one object. "Several" is small, large, small, large in one write. Most pairs read and held at once, before (the rule broken) and after:

| | bound 2,000 | bound 50,000 (default) |
|---|---|---|
| refused (limit 30,000), large edge alone | 0; 0 | 0; 0 |
| refused, after one small edge, or several | 60,001; **1** | 60,001; **1** |
| accepted, large edge alone | 1,800; 1,800 | 49,800; 49,800 |
| accepted, after one small edge, or several | 60,001; **1,800** | 60,001; **49,800** |

The same on PostgreSQL. With 150,000 people and the default limit of 100,000, the check's own script: the refusal went from 150,001 pairs and 86 MB to 1 pair and 0.1 MB or less.
A refused write after a small edge still sends that edge first (13 to 18 statements against 6 to 8 alone); the caller rolls it back.
Looking for the same mistake elsewhere found two more, both repaired:
- **Edges of one batch that make each other larger.** Each was weighed once, before the first was applied. A chain of nine edges at a bound of 100 held 469 pairs; now 100.
- **"Does anybody still hold this object?"** read everything the object leads to when its count had been dropped or never taken. It is now a sum made by the database (`::held`, one index probe an object). At a bound of 100, a last person leaving an object that leads to 3,000: 3,000 pairs held before, 201 now.

**What it costs: nothing measurable.** All 9 writes and their undos send exactly the statements of section 11's repaired prototype, on both databases and at 1,000 issues.
CPU after against before, in alternating runs: median 0.97 on SQLite (28 pairs, from 0.72 to 1.22) and 0.96 on PostgreSQL (18 pairs, 0.89 to 1.12); the spread is the noise of a shared machine (REASONED). CPU ms, write; undo, mean of two runs (1,000 issues: one run). PostgreSQL with driver text and the composite foreign keys:

| write | SQLite before | SQLite after | PostgreSQL before | PostgreSQL after |
|---|---|---|---|---|
| **300 issues:** new issue | 102; 93 | 87; 84 | 193; 124 | 173; 128 |
| security level | 20; 23 | 18; 22 | 26; 38 | 26; 39 |
| widest join | 73; 77 | 69; 74 | 119; 101 | 123; 109 |
| narrow join | 14; 14 | 14; 14 | 28; 26 | 26; 25 |
| site join | 85; 87 | 91; 84 | 126; 120 | 116; 112 |
| **1,000 issues:** new issue | 89; 95 | 109; 71 | not run | not run |
| security level | 27; 26 | 27; 25 | not run | not run |
| widest join | 245; 345 | 233; 249 | not run | not run |
| narrow join | 41; 40 | 36; 39 | not run | not run |
| site join | 339; 323 | 356; 319 | not run | not run |
| **Confluence:** site join | 19; 19 | 19; 20 | 39; 37 | 41; 40 |
| restrict a page | 160; 160 | 152; 160 | 228; 317 | 202; 292 |
| new page | 21; 21 | 22; 22 | 44; 36 | 41; 34 |
| page moved | 6; 5 | 6; 6 | 9; 9 | 10; 10 |

**Are the answers still right?** Yes.
- **Rows:** one digest of all rows equals that of 3a + 3b after each of the 18 steps (300 issues and Confluence), on both databases, at the default bound and at 2,000. The outbox is equal on Jira and shorter on Confluence, as in section 10.
- **Oracle:** 0 wrong in 565,074 facts of `fuzz.py`, with every accept, refuse and row state equal to c1128f0's. Of these, 382,398 with a buffer bound of 1 to 8 (194 edges were cut into rectangles), 64,938 on PostgreSQL and 55,308 by reference.
  A second generator added 66,408 oracle facts, 0 wrong, with object wildcards or a fan-out limit of 4. The toy second form agreed on 2,797 reads and 429 batches.
- **Suites:** hypothesis, Atlassian fixtures and scope fuzz 443 of 443 at a bound of 5; the other nine modules of section 11 177 passed and the same 6 red. Two writers on PostgreSQL clean at 50,000 and 5. `witness.py` green.

**Sabotage of the new rules** (`limits.py`; each red by the figures above, on both databases): `idpage` pages the people by person, `recount` reads instead of counting, `grown` weighs a batch once, `heldread` reads what an object leads to, `climbread` walks up without a bound.
The fuzz does not see them: they change no answer. As permanent tests in step 3 they must assert pairs held and database work. On SQLite `idpage` shows only without statistics.

**What is not bounded, the full list as known now.** It replaces the list in section 11.
1. The objects whose answer must still be looked at, about 0.9 KB each, and the outbox rows of the round being read (section 11).
2. One data cycle; and everyone's answers for one object, when its whole audience must be decided again (section 11).
3. New: the people on one side of an edge cut into rectangles, 16 bytes each.
4. In a recursive component, the NAMES of the keys above each waiting key; and the names of stored parents that the write keeps for its cascade. Pairs are bounded there now, names are not (READ).
5. Pairs read can pass four times the bound by about one stretch (500 at a bound of 100).

**Changes to the seam's list of reads** (sections 10 and 11): `page` serves only "what this leads to"; `who(object)` is new, everybody on one object without order; `held` takes many objects. The full-size plan's packed form must answer them; the toy form does.

**Not done:** nothing ran at 1,000,000 issues, and the 1,000-issue store was timed on SQLite only. By reference was fuzzed but not timed again. `limits.py` cannot see growth in a part of the write that this one world does not use.

## 13. Whole blocks: the seam takes them, and each change is evaluated once (2026-12-25, last)

Prototype only, in `docs/evidence/tk349-fastest-glue-2026-12-25/`: `seam.py` (674 lines), `glue.py` (626) and the new `sets.py` (245). "Before" is the prototype of section 12 (`8a32cb7`). Nothing in `src/` changed.

### Correction (2026-12-25, after an independent check of this section)

Everything here is **RUN** by this note unless marked. "Before" is the prototype as committed at `da09b01`. The verdict stands (B lives, thinly); the statement that the answers are right did not hold for one way of calling, and the checks of sections 10 to 13 had not used it.

**1. The fault: a stale ALLOW.** A caller may add or remove its edges first and then call `run_cascade(watermark)`. `Store` does (`src/zanzibar/store/apply.py::advance_index`), and so do the test worlds.
When such a cascade flipped more than four times the bound (200,000 pairs at the default), the flips it had already sent were dropped from memory **and not read back** in later rounds. Relations further down kept their old answers. `glue.write`, one call for everything, was right.

| world | before | now |
|---|---|---|
| **default bound**, ONE tuple removed: a group of 900 people out of a group granted on 500 documents (fan-out limit off to build it) | 421,200 of 450,000 pairs of `see` left | 0, on SQLite and PostgreSQL |
| bound 100, one person leaves 3,000 documents | 2,600 left; after the join 2,600 missing | 0; 0 |
| the real `Store` with the prototype installed, bound 20, one person leaves 300 documents | `Store.check` said yes for 260 | 0 |

- **Repair:** `seam.py::Since`. Asked for everything above an outbox id, the seam now gives the earlier calls' rows and the spilt rows, both read from the outbox in stretches, and then the blocks still in memory. The same large removal takes 22 s of CPU now against 59 with the rule broken, since rows read back come as blocks (on PostgreSQL 45 against 52, the client alone).
- **Why it was missed:** every fuzz run and, by `runs.txt`, every run of the repo's tests used the one-call form (`GLUE_WHOLE=1`). **The repo's own tests do not see it either:** 109 tests of `Store`, parity, hypothesis and the matrix, sent the public way at a bound of 5, pass with the fault and without it. Their worlds are too small to spill.

**2. The same question asked elsewhere** (an older watermark, several cascades in one transaction: the check had left these open). `routes.py` names five ways to send a write; all three generators now draw one for each write. That found two more faults, both repaired:
- *Edges after a cascade inside ONE open call* used the stored grants the first cascade had kept: 3 stale ALLOW in the fuzz. No public caller opens such a call (REASONED from `advance_index`); a batching caller could. `seam.py::Overlay.edges` now drops them.
- *A person whose last edge goes while a data cycle is being cleared* stopped a legal write with an `AttributeError`, in the one-call form too. Not a wrong answer: the write was refused. `glue.py::cycle` now starts that cycle again for everyone.

**3. Many different edges in one write** sent statements in proportion to the edges. Small rectangles are now read as one that covers them (at most 1,024 pairs, fewer at a small bound), lone pairs are deleted by key in one batch, and SQLite's new nodes are inserted in one batch.

| bans of N people on N documents, one write; undo | before | now |
|---|---|---|
| N = 400, documents granted to a group: statements | 1,218; 820 | 22; 40 |
| CPU ms, SQLite, the check's script | 89; 140 | 87; 87 |
| N = 400, documents open to everyone: statements | 2,023; 1,227 | 75; 48 |
| CPU ms | 176; 232 | 140; 133 |

On PostgreSQL a batch by key is still one round trip a row inside the driver (REASONED), so its count of statements flatters it there. `limits.py batch` holds the case on both databases.

**4. The base.** The prototype was only ever run on `c1128f0`. On this branch's own `src/`, which has step 3a since, clearing a data cycle for everyone reached 3a's own SQL and stopped with an error. One line in `glue.py::reads` closes that; both versions of `src/` now pass the fuzz.

**Speed, measured again.** Nothing got slower beyond noise.
- **The kill line, widest join at 1,000 issues on SQLite** (rule written down first: 8 alternating pairs of processes, 5 repeats, the median of the 8, no second run): **140 ms; undo 133**, against 131; 135 before the repair. Under 150.
  **These are scaled figures. Unscaled, on a machine at a load of about 9, the write's median was 165, and the check measured 163 to 206.** So the limit is met only on the plan's scale, and B's claim is "1.8 times as fast as before", not "safely under 150".
- The 9 ms more on the write are noise: the number of Python calls, which does not depend on load, went from 429,578 to 429,658. Over all writes at 300 issues and Confluence it moved between -1.5% and +3.1%.
- All nine writes, 3 alternating rounds of 3, CPU ms, write; undo. Median ratio after to before: 1.02 on SQLite, 1.00 on PostgreSQL.

| write | SQLite before | SQLite now | statements | PostgreSQL before | PostgreSQL now | statements |
|---|---|---|---|---|---|---|
| **300 issues:** new issue | 57; 72 | 64; 69 | 52/83 -> 53/75 | 147; 105 | 148; 103 | 38/84 -> 38/76 |
| security level | 16; 17 | 15; 18 | 42/64 -> 42/59 | 24; 37 | 24; 37 | 37/65 -> 37/60 |
| widest join | 39; 41 | 38; 43 | 58/60 | 88; 76 | 79; 75 | 59/61 |
| narrow join | 9; 10 | 8; 9 | 48/48 | 23; 22 | 22; 20 | 49/49 |
| site join | 40; 41 | 50; 45 | 51/56 | 88; 79 | 84; 80 | 52/57 |
| **1,000 issues:** new issue | 58; 63 | 54; 70 | 52/83 -> 53/75 | 153; 93 | 149; 103 | 38/84 -> 38/76 |
| security level | 21; 18 | 18; 17 | 44/64 -> 44/59 | 25; 39 | 26; 38 | 39/65 -> 39/60 |
| widest join | 137; 115 | 117; 117 | 88/94 | 278; 229 | 264; 219 | 89/95 |
| narrow join | 19; 22 | 20; 20 | 48/48 | 48; 42 | 50; 43 | 49/49 |
| site join | 140; 149 | 132; 144 | 84/96 | 266; 235 | 299; 242 | 85/97 |
| **Confluence:** site join | 11; 10 | 11; 14 | 74/75 | 30; 30 | 28; 27 | 75/76 |
| restrict a page | 76; 75 | 89; 72 | 72/70 -> 71/69 | 122; 262 | 126; 274 | 72/71 -> 71/70 |
| new page | 15; 13 | 16; 16 | 56/55 -> 57/52 | 34; 27 | 32; 26 | 48/56 -> 48/53 |
| page moved | 4; 4 | 5; 4 | 27/25 | 8; 8 | 8; 8 | 28/26 |

- `limits.py` holds the same most-pairs figures as before the repair, on SQLite.

**Answers, on the repaired code.** 0 wrong in 1.95 million oracle facts and 7.2 million facts of two other evaluators, over about 900 random schemas; rows equal to shipped code's after each of 5,281 states.
Of the oracle facts 357,000 are on PostgreSQL, 399,000 by reference and 283,000 with object wildcards. The one failure in these runs was the refused write of item 2, and most of them ran just before that repair; 2.7 million facts of the second evaluator ran after it, on both databases and by reference.
Digests of all rows and of the outbox equal `da09b01`'s after all 18 states (300 issues and Confluence, SQLite).

**Sabotage** (new switches; `witness.py`, `limits.py`): `spiltlost`, spilt flips not read back: 42 stale ALLOW of 60 through the real `Store`, 421,200 pairs at the default bound. `oldmemo`: 2 stale ALLOW. `midway`: the write is refused.
In the fuzz `fuzz.py` sees neither `spiltlost` nor `oldmemo` (3 objects a type); `fuzz2.py` sees them rarely (1 and 3 cases); **`fuzz3.py`, the check's own generator, now tracked here, sees them in 10 and 5 of about 50 schemas.** It is the one to make permanent.

**What this adds to the build order below.** Step 3 owes: the answer to "what flipped since" for BOTH kinds of cursor; the five routes as a permanent dimension of the fuzz, with worlds big enough to spill and a small bound; the `Store` world and the 900 by 500 world as tests; and the rule that an edge drops what a cascade of the same call kept.
Better still, let `advance_index` send edges and cascade as one call, but keep the separate form right, since it is public.
**Lean:** the model hands every round all rows above its cursor (`frontierRows`); the fault was code that did less. No definition changes (REASONED). The note owed at that anchor should say that the rows may come from the outbox or from memory, and that together they must be all of them.

**Two writers on PostgreSQL**, each write by a random one of the five routes: 275 calls, no error, rows equal to a fresh store, at bounds of 50,000 and 5; without the lock it fails, as it must.

**Still not done:** rows at 1,000 issues were not compared again; by reference was not timed; `limits.py pages` was not run again; a call refused half way through a wide edge, whose caller then commits, is still not refused (section 11).

### Verdict

**B lives, with a thin margin.** No kill rule fired. The widest join at 1,000 issues on SQLite costs **130 ms CPU, its undo 128** (before: 233 and 227); the limit was 150. It is about 1.8 times as fast as before.
**The hoped-for 28 ms (300 issues) and 95 ms (1,000) were not reached: 41 and 130.**

How sure the 150 is (RUN):
- Those figures are the medians of 12 processes in alternating order, 5 repeats each. The rule for reading them was written down before the run, because two earlier series disagreed: 137 ms, and **152 ms, over the limit**.
- They are scaled to one machine speed by a fixed loop, as every figure of this plan is. **Unscaled, the medians are 146 and 136, and 6 of the 12 processes were over 150 for the write.** Scaled, 1 of 12 was (162).
- The rule spoke of all repeats, but `bench.py` keeps one median per process; it was applied to those 12.
- The kill rule names the widest join only. **The site join at 1,000 issues is at 145 to 166 ms, its undo at 151 or 152:** on the line or over it.

| part | build? | what it gives by itself |
|---|---|---|
| A. blocks through the seam | yes, B needs it | no measurable time. Widest join at 1,000 issues 216 against 226 ms, at 300 issues 66 against 68; its rows are unchanged (RUN, 3 rounds) |
| B. one evaluation per relation and change, along the long side | yes | all of the gain. A and B in one step would hide that A alone pays nothing |
| C. undeclared reads are refused | yes | safety, not speed: 0 to 1 ms (RUN: the same code with the refusals off, 152.5 against 151.3 and 127.7 against 127.7) |

### What was built

- **A.** A change is a block: (people, objects, gained or lost). The seam applies it as one rectangle and reports what flipped as blocks. The outbox still gets one row per flip, since it is the replica's contract.
- **B.** `sets.py::across` holds, for each person, the set of objects that admit them. `sets.py::down` holds, for each object, the set of people it admits. Both walk the compiled plan with union, intersection and difference. The longer side is chosen for each group.
  "Once" means once per relation, per distinct set of changed people, per piece the bound cuts, and per depth of a recursive component. The rounds are kept, so a later round may visit a key again; how often was not measured.
- **C.** Every plan states its reads before anything is evaluated; they are read together and the seam is closed. A read of anything else raises `UndeclaredRead`. A second check, when the schema is loaded, refuses a plan that reads a relation whose changes no table hands on to it. No node was cut out of the graph.
- **Different from the study:** it wanted every object with a residue sent down the old per-object path, and dropped the design if that was more than a third of them. It would have been **531 of 926 keys of the widest join at 300 issues and 861 of 1,164 of the site join** (RUN). So residues are handled as sets too, and there is no second path.
- Two savings are not part of the design and are in the "after" figures: rows are fetched in one call, and equal residue texts are parsed once. Their share was not measured apart.

### All nine writes

CPU ms, write; undo. Median of 3 alternating rounds of 3. PostgreSQL is client and server together, with driver text and the composite foreign keys. RUN on the code before three later edits (two sabotage switches, hooks for the test suite, the by-reference arm of the table check); the kill-line series above ran on the final code.

| write | SQLite before | SQLite after | statements | PostgreSQL before | PostgreSQL after | statements |
|---|---|---|---|---|---|---|
| **300 issues:** new issue | 88; 80 | 65; 71 | 52/83 | 170; 125 | 148; 121 | 38/84 |
| security level | 17; 20 | 17; 19 | 42/64 | 28; 41 | 26; 41 | 37/65 |
| widest join | 75; 76 | 40; 42 | 58/60 | 120; 116 | 86; 72 | 59/61 |
| narrow join | 14; 14 | 9; 9 | 48/48 | 29; 27 | 21; 21 | 49/49 |
| site join | 82; 86 | 43; 43 | 51/58 -> 51/56 | 118; 127 | 90; 82 | 52/59 -> 52/57 |
| **1,000 issues:** new issue | 90; 90 | 66; 71 | 52/83 | 191; 122 | 141; 110 | 38/84 |
| security level | 23; 21 | 22; 21 | 44/64 | 32; 48 | 26; 40 | 39/65 |
| widest join | 240; 242 | 136; 134 | 88/94 | 342; 311 | 284; 235 | 89/95 |
| narrow join | 42; 37 | 24; 24 | 48/48 | 69; 61 | 47; 40 | 49/49 |
| site join | 304; 281 | 166; 151 | 84/98 -> 84/96 | 406; 354 | 237; 230 | 85/99 -> 85/97 |
| **Confluence:** site join | 19; 19 | 12; 12 | 74/75 | 42; 40 | 35; 31 | 75/76 |
| restrict a page | 140; 164 | 105; 75 | 72/70 | 213; 301 | 122; 257 | 72/71 |
| new page | 20; 19 | 16; 16 | 56/55 | 41; 37 | 36; 30 | 48/56 |
| page moved | 6; 6 | 5; 5 | 27/25 | 10; 8 | 10; 10 | 28/26 |

- Statements are the same but for the site join's undo, which sends two fewer.
- **PostgreSQL gains less:** the widest join at 1,000 issues goes from 342 to 283 ms, since the server's own work is untouched. **A page move gains nothing there** (10; 8 before, 10; 10 after). A security level gains nothing on SQLite.
- What is left of the widest join is mostly reading and writing rows, no longer deciding (RUN, one profile): looking up about 7,000 nodes, SQLAlchemy writing out lists of ids, and the commit.

### Are the answers right?

> Corrected above: these runs all sent a write as one call. Sent as `Store` sends it, large writes gave stale ALLOWs.

**0 wrong in 2,336,480 facts against the oracle**, over 541 random schemas (15 of them drawn twice, once with each side forced). The rows equalled those of c1128f0 after each of 4,791 writes compared (RUN).
- 420,626 of the facts are on PostgreSQL and 537,306 by reference. The runs include wildcard usersets, stars with exceptions, recursion, data cycles, removals, a buffer bound of 1 to 8, fan-out limits of 4, path limits of 2, and each side forced. `fuzz2.py` (new) adds object wildcards.
- 418,008 of the facts, on both databases and in both forms, are from the final code. The rest ran before the test hooks and two sabotage switches were added.
- By reference the rows are not compared with c1128f0's: that form stores others. Answers and rebuilds are compared.
- **Rows against 3a + 3b:** equal after each of the 10 states at 300 and at 1,000 issues and the 8 of Confluence on SQLite, and at 300 issues and Confluence on PostgreSQL; also at a bound of 700 on SQLite. The outbox is equal on Jira; on Confluence it differs from 3a + 3b's exactly as section 12's does. **Rows at 1,000 issues were not compared on PostgreSQL.**
- **Limits:** every case of `limits.py` holds the same pairs as in section 12 and refuses with the same error, on SQLite. Peak memory for a person who gains 12,000 documents is 95 MB (118 before). It was not run again on PostgreSQL.
- **Two writers on PostgreSQL:** clean at a bound of 50,000 and of 5.

**One fault found on the way, in C.** The check of the tables first refused legal schemas in the by-reference form, because it did not know the arm where a plan reads an ordinary relation directly. No answer was wrong. All by-reference figures here are from after the repair.

**The repo's own tests with the prototype plugged in:**
- At a bound of 5, 442 of 443 pass (scope fuzz, hypothesis, Atlassian fixtures). At the default bound 208 of 234 pass in eleven modules.
- The 26 red ones, sorted by their messages (READ), none by a wrong answer: 21 weaken a function the prototype no longer calls, so nothing breaks. One counts its park steps, one the lookups it saves.
  One lowers `IDS_PER_STATEMENT` to 12 and finds 36 ids: the prototype has its own piece size, and the version in `src/` must use the shipped limit. One expects two people handed on where the prototype hands on the one who changed; its answers are right.
  The last, the recursive seeds of `test_random_batches_leave_what_one_subject_at_a_time_leaves`, compares `changed` flags of calls a component no longer makes. 14 of the 26 were red with section 12's prototype too (RUN).
- **When a test replaces `reconcile` to watch it, the prototype goes object by object.** So those tests do not see the long side; the fuzz and `witness.py` do.

### Sabotage

`witness.py` has 16 worlds (24 since the correction above), all green as built, and one that must be refused, and is. Each rule broken once (RUN, SQLite):

| broken | result |
|---|---|
| a loss applied as a gain (`losssign`) | red, 4 stale ALLOW |
| a flip reported with the wrong sign (`lostsign`) | red in the fuzz: the outbox does not replay |
| a person's side used for an object (`side`) | red, 4 wrong denies |
| an exception ignored on the long side (`negignored`) | red, 3 stale ALLOW, both ways round |
| an undeclared read (`undeclared`, `unread`) | red: refused with `UndeclaredRead` |
| the same, answered as empty | red, 1 wrong deny |
| an entry missing from the change tables | red: refused. With that check off too: 1 stale ALLOW, and 2 by reference |
| one of several people not handed on (`mapname`) | red, 3 stale ALLOW |
| a change of exceptions not handed on (`nobump`) | red, 1 stale ALLOW |
| only the first parent read (`oneparent`) | red, 1 wrong deny |
| the dead-node barrier removed (`nobarrier`) | red: the write is refused |

**The short fuzz (60 seeds) did not see `negignored`, `oneparent` or `nobarrier`.** As permanent tests they need directed worlds. `nobarrier` shows only when the bound cuts a stratum: within one piece everything is read before anything is written.

### What must be built in `src/`, in which order

This refines step 3 of section 4 and adds one step after it. Each is a commit that can be shipped alone.
1. **Step 3 as sections 10 to 12 have it, with the seam's calls taking blocks from the start (A).** Building the one-pair form first would mean writing the seam twice. Its gain is step 3's.
2. **C, before B.** The declared reads and the check of the change tables, on today's per-object evaluation. It is what turns a forgotten read in B into an error instead of a wrong answer. It must accept the by-reference form.
3. **B.** `across`, `down` and the handling of residues as sets, replacing `_SetContext` for the cascade. Keep one-at-a-time evaluation in `tests/` as the twin. `witness.py`'s worlds become permanent tests, with both sides forced and a bound of 1 as permanent fuzz runs.
4. **Only then the recursive component on the same evaluator** (plan step 2; `glue.py::solve` already uses it).

If the site join must be under 150 ms with room to spare, the next thing to attack is reading: ids sent as one array on PostgreSQL, a temporary table or ready-made text on SQLite (REASONED, not measured).

### What Lean would have to say

No modelled definition changes (REASONED from the map and the scheduler's statement, no proof was opened): the same answers for each person and object, the same rows, the same rounds, the same keys.
- **The rounds are kept**, so `CascadeStrata.lean::ReachedByW3d2` and its hypotheses `hcover1` and `hscope1` still describe the code. Dropping them is what would cost.
- **Owed in `formal/CORRESPONDENCE.md`:** a dated note at the `reconcileResidueKey` row that one evaluation now serves many keys (the precedent is the note on `_SetContext`), and new anchors where a function is renamed or goes: the rows of `affectedKeys`, `frontierRows`, `cascadeKeysAbove`, `enumJobs2R1` and `enumJobs2R2`.
- **What the model does not cover, as before:** it has two rounds, and Jira and Confluence need more. That many keys evaluated together equal the same keys one after another is not proved; it rests on keys of one stratum not reading each other, and on the tests above.

### Limits of this section

- Not bounded, besides section 12's list: the declared names of one piece (at most 2,000 keys), with all their stored parents (READ).
- By reference was not timed. Nothing ran at 1,000,000 issues.
- Three rounds on a shared machine at a load of about 3: differences under a tenth are noise.
- PostgreSQL's data directory was under `/var/tmp`, not in the notes folder, since its user may not enter that folder.
