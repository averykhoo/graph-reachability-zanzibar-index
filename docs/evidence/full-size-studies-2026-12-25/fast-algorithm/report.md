# The glue after 3a + 3b: which algorithm, and how near the floor (fast-algorithm, 2026-12-25)

> **FROZEN** 2026-12-25: a study report filed as its author left it, not yet independently checked. Raw logs were not kept; quoted output is in the text. Rows: `TK-349`, `TK-350`, `TK-351`, `TK-28`.

> Labels: **RUN** (executed here, literal output), **READ** (in the code at `09d40e5`, the head of `wt/glue3`, 2026-12-25), **REASONED** (argued, not run).
> No source changed. The prototype is a private replacement of one method, `src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_scc`,
> in `/tmp/claude-0/s/625499367457/scratchpad/notes/fast-algorithm/topo.py`. SQLite only; nothing here ran on PostgreSQL.
> The machine was shared (load 5 to 8), so statements and rows are the evidence; CPU seconds are for factors only.
> The head has only the first half of step 3a (adds of derived edges), so its absolute figures are higher than the plan's "3a" column.

## 1. Answer

1. **Keep today's direction: re-evaluate the changed (person, object) pairs from sets read beforehand.** It is the right algorithm for this
   storage. Delta rules with counts at the joints read the same rows and add state that cannot heal; they are not worth building (section 3).
2. **The largest thing left after 3a + 3b is not in any step of the plan: the recursive component is cleared and rebuilt whole, though the page
   tree has no cycle.** Solving it in dependency order, in place, and clearing only a real data cycle, brings every Confluence write I measured
   to the floor in rows written (outbox rows written = edge rows that differ, 10 of 10 writes), with rows identical to the shipped code (RUN, section 4).
   Moving a page: 17,552 statements to 64. It costs no Lean change (recursive components are not modelled). **Build it before step 4, and build step 4 on it**:
   on a tree, step 4 then needs no over-delete at all, which is where its stale-ALLOW risk sits.
3. **Zero cut-out hub nodes.** Nothing here needs one, and no number I found argues for one. The glue reaches the row floor without them.
4. **Not worth building:** a write buffer flushed once at the end; one pass replacing the rounds for non-recursive relations (it changes the modelled
   algorithm for a small gain); counts at joints.
5. **Optional, later:** a path for an object whose nodes are all new in this transaction (a new issue), and reading a tree level at a time.

## 2. The floor, and what separates today's design from it

**The storage fixes the floor** (REASONED). The index stores one counted row per (subject, object) pair, one outbox row per pair that flips, one
residue row per key. So for any write, any algorithm on this storage must write every row that differs afterwards, plus one outbox row per flip.
It must read at least the rows it changes and, for each pair where an operand changed, one fact of the other operands. Nothing below is cheaper than that.

A change always arrives as a **rectangle**: an edge `u -> v` changes the pairs `(everyone who reaches u) x (everything v reaches)`. Each derived
flip does the same one level up: `(the people who flipped) x (what the object's public node reaches)`. One person joining is a row of that rectangle
(1 x many); a new object is a column (many x few).

| write | least rows written | least rows read | statements, least | what today adds (after 3a + 3b, per the plan's section 11) |
|---|---|---|---|---|
| one person joins a group | one closure row per node the group reaches, one derived row and one outbox row per flip | what the group reaches; the person's own outgoing rows; the residues of the keys met that have a star or an exception | a few per stratum | 107 to 262 statements; each key evaluated once per round that names it; the round's own outbox rows read back |
| new object, `k` user edges | the audience of each of the `k` sources x the object's nodes; the flips | the `k` audiences | a few in all (it has no earlier state) | 455 to 460 statements, about 320 of them for the 16 edges and 21 nodes, one edge at a time |
| one object's rule inputs change (a level, a restriction) | the flips on that object and below it | that object's operand sets | a few per key | 250 to 260 statements |
| a subtree changes (a page moved or restricted, Confluence) | the flips only: **0 for a move that changes nobody** | the moved page's operands; the parent tuples of the subtree | a few per tree level | **every pair of the subtree deleted and written again, twice the outbox rows** (RUN below); step 4 does not help, the scope is EVERYONE |

What separates them, largest first:

1. **Over-delete of the whole recursive region** (`::DeltaProcessor._solve_scc`, READ). Section 4. Not addressed by steps 3a, 3b or 4.
2. **Everyone evaluated inside a recursive component** when one person moves. Step 4, decided.
3. **One statement group per key.** 3b for strata, decided. Inside a component the keys of one tree depth are independent and can share a batch the same way (REASONED, not built).
4. **The user's own edges one at a time** (about 320 of a new issue's 455 statements). Section 5.
5. **Reading its own writes back.** Each round re-reads the outbox rows it just wrote and maps them again, and a key at stratum 2 is evaluated in round 1 and again in round 2 for the people who flipped at stratum 1 (READ, `::DeltaProcessor._run_cascade`). Small after step 2: evaluation was 31 of 34,492 statements.
6. **One outbox row per flip, node collection, the limits.** These are the guarantees the set-SQL prototype leaves out. They stay.

## 3. The five candidates

| | reads and writes, least | state it needs | removals | cycles | wildcards and exceptions | where a stale ALLOW hides |
|---|---|---|---|---|---|---|
| **A. Re-evaluate changed pairs from sets read beforehand** (today) | reads: the operands of each key for its named people; writes: the flips | none beyond the index | the same evaluation; the answer does not depend on what was stored | needs an order or an over-delete (section 4) | a star change means EVERYONE on that key; exceptions travel as residue differences | a name or a dependent left out; a set read before a write of the same pass |
| **B. Delta rules per operator, counts at joints** | the same reads: the change of `A and B` at a pair still needs `B` at that pair. A count saves reading the other arms of an `or` on a removal | one count per pair per inner `or` / `and`, about as many rows again as the answers | exact by counts on acyclic data | counts do not work on a cycle; over-delete again | `but not` needs old and new of both sides; a star turns one delta into a whole object anyway | **a count off by one never heals**, and a replayed delta counts twice. Evaluation from operands is right whatever was stored; a delta is right only if the stored value was |
| **C. One pair of sets through a joint** | reads fall from `people x objects` values to `people + objects`; the read is driven from the smaller side | none | as A | as A | a star is never a member of the people set | treating the rectangle as the answer instead of the candidates: pairs already present must not be reported as flips; a pair lost at a chunk boundary |
| **D. Closure and booleans in one pass, in order** | saves one outbox read and one mapping per round, and the repeated evaluations | the changed pairs handed on in memory | as A | **this is where it pays: section 4** | as A | a key evaluated before an input is final has no later round to repair it; a data cycle taken for a tree |
| **E. In-memory picture, read once, written once** | statements fall to a few per write | an overlay of pending writes | as A | as A | as A | **any SQL read that misses a pending removal computes an ALLOW from a fact already taken away** |

Decisions (REASONED unless marked):

- **A stays.** Its property is worth more than B's saving: a re-evaluated pair is correct from its operands alone, so `reconcile` can judge and repair, and a past error on other people is at least findable. All operands are already stored per pair (the leaf nodes are exactly that), so B's "no need to read the other side" does not exist here.
  One piece of B is free and safe: a removal through an `and`, or an add through an `or`, is decided by the changed arm alone. The reads are batched either way, so it saves little.
- **C is how A's reads should be written**, not a different algorithm. `::_SetContext` already asks for `objects x named subjects` as two lists for one key (READ, `core.py::ReachabilityIndex._closure_rows`). 3b should keep that form across the keys of a stratum: two lists, driven from the smaller, never a list of pairs.
- **D only inside recursive components.** There the order is the whole gain. For the non-recursive strata the rounds are what Lean models (`runCascade`), the gain is item 5 of section 2, and a later round is a second chance that a single pass gives up. If the profile ever shows the read-back, keep the rounds and hand the round's rows on in memory instead of selecting them: same rows, no model change.
- **E: no.** The safe half exists (`::_stored_cache_scope` caches what cannot change in a cascade). The other half, holding writes back, is the one design here whose failure is silently a stale ALLOW.

## 4. The recursive component: solve it in order, clear only a real cycle (RUN)

**Today** (READ, `::_solve_scc`): the region is every key reachable from the scheduled ones through same-component readers. All of it is cleared, then rebuilt by a worklist. Clearing is needed because on a data cycle a pair can hold itself up. But a page tree is a tree.

**The prototype** (`topo.py`, 60 lines replacing that one method): the same region and the same reader lists; then the strongly connected parts of that key graph, taken sources first.
- A part of one key with no edge to itself is reconciled **once, in place, and only if it was scheduled or a key it reads changed**.
- A part that is a real data cycle is cleared and iterated exactly as today, and all its readers are told.

**Why it is sound** (REASONED): a key in a one-key part reads only keys outside the region (unchanged, right by the standing premise) or earlier parts (final). So one evaluation gives its only possible value. A cycle that contains a region key lies wholly in the region, because each member reads the one before; so no cycle is missed by looking at the region alone. A key not scheduled, none of whose inputs changed, keeps its value: that is Lemma 1 of the plan.

**Rows equal to the shipped solve, and written rows at the floor.** `conf2.py`, `tests/fga_schemas/confluence.fga`, one space, 3 children a page, SQLite. Cells: statements / CPU s / outbox rows written. The digest of all edge, residue and node rows by name was the same in both columns in every row.

100 people, 40 pages (the moved or restricted page has 12 below it):

| write | edge rows that differ | shipped solve | in order |
|---|---|---|---|
| move a page to another parent, nobody's access changes | 2 | 17,552 / 4.58 / 2,628 | **64 / 0.03 / 2** |
| move it back | 2 | 17,552 / 3.74 / 2,628 | 64 / 0.02 / 2 |
| restrict the page to a team | 2,170 | 30,278 / 7.11 / 2,716 | 25,462 / 9.32 / 2,170 |
| one person joins that team | 31 | 5,212 / 1.30 / 577 | 593 / 0.24 / 31 |
| one person leaves it | 31 | 5,406 / 1.49 / 577 | 669 / 0.31 / 31 |
| move the restricted page | 2 | 4,992 / 0.98 / 548 | 64 / 0.03 / 2 |
| lift the restriction | 2,170 | 5,363 / 1.51 / 2,716 | 744 / 0.59 / 2,170 |
| one person joins the site | 99 | 51,878 / 13.23 / 8,179 | 1,910 / 0.54 / 99 |
| one person leaves the site | 99 | 52,485 / 17.71 / 8,179 | 2,157 / 0.58 / 99 |

In order only, other sizes (the moved page: 1 key reconciled, the others skipped):

| write | 300 people, 40 pages | 100 people, 121 pages (39 below the page) |
|---|---|---|
| move a page | 64 / 0.03 / 2 | 100 / 0.06 / 2 |
| restrict | 87,862 / 24.31 / 7,370 | 77,995 / 31.29 / 6,490 |
| team join | 593 / 0.17 / 31 | 1,772 / 1.04 / 85 |
| lift | 744 / 1.11 / 7,370 | 1,923 / 1.95 / 6,490 |
| site join | 1,910 / 1.34 / 99 | 5,609 / 3.52 / 261 |

The shipped solve at 100 people, 121 pages, same digests as the column above: move 59,240 / 15.75 / 8,082; restrict 98,129 / 38.83 / 8,170; team join 21,466 / 7.81 / 1,765; lift 21,617 / 7.31 / 8,170; site join 156,896 / 53.88 / 24,703.
So at 121 pages a move is 59,240 statements against 100, a team join 21,466 against 1,772, a site join 156,896 against 5,609.

What this shows, and what it does not:

- **Outbox rows written equal the edge rows that differ in all 30 "in order" rows** (three worlds, ten writes each). The shipped solve writes 1.25 to 4,041 times as many.
- **A move costs the same at 100 and 300 people** (64 statements) and grows only with the pages below (64 at 12, 100 at 39): it reads their parent tuples and writes nothing.
- **A restriction is not fixed by this**: its cost is 2,170 or 7,370 single edge removals at about 12 statements each, which is the removal half of 3a, not yet in the head.
- A site join still evaluates everyone on every page (CPU 0.54 to 1.34 s from 100 to 300 people at the same 1,910 statements). That is step 4.
  **With this order, step 4 on a tree is the ordinary named pass of steps 1 and 2 with the names handed down** (REASONED, not built): no over-delete, no `_gc_public_node` sweep. Over-delete for named people remains only inside a real cycle.
- Statements still grow with the pages (1,910 for 40, 5,609 for 121). Keys of one depth share no input, so they can go in one batch per depth, as 3b does per stratum (REASONED).

**Nets, RUN with the prototype installed in every processor** (`plugin.py`):

- `tests/test_tk312_scc_solve.py`, `tests/test_tk312_scc_cascade.py`, `tests/test_tk349_named_scopes.py`, `tests/test_tk349_set_evaluation.py`: `1 failed, 113 passed`. The one red is `test_sabotage_one_pass_leaves_a_child_underived`: it disables the re-queue on a chain and expects a wrong answer, and a chain no longer needs a re-queue. It must be re-aimed at a data cycle.
- `tests/test_hypothesis.py -k "recursive or rec_"`: `4 passed, 38 deselected`.
- Twin fuzz `twin.py`: two stores on the Confluence schema, 6 pages and 5 people, batches of 1 to 3 random ops (parent tuples added and removed, **data cycles and self-parents included**, restrictions, joins, leaves), all rows compared by name after each batch against the shipped solve: 38 seeds, 950 batches, `differences 0` (stopped by its 15 minute limit; no batch was refused by one side only).
- Sabotages of the prototype over the two `tk312` files (38 tests; 1 red without a sabotage):
  every part treated as a tree: `16 failed, 22 passed`; readers taken before what they read: `6 failed, 32 passed`; a change not passed on: `6 failed, 32 passed`. The reds are wrong answers against the oracle or `InvariantViolation`.

**What the build owes** (REASONED): the three sabotages as permanent tests, each on a world that needs the thing it breaks; the re-aimed one-pass pin; the twin fuzz with larger cycles and with stars entering a cycle; `audit_fixpoint` on a planted self-supporting pair (it passed here: `test_audit_fixpoint_detects_a_planted_self_supporting_cycle_and_repairs_it`); the PostgreSQL leg; one line in `formal/CORRESPONDENCE.md` §7.1.

**Where a stale ALLOW could hide in it.** (1) A reader list that is incomplete: a missing edge both hides a cycle and stops a change from being passed on. The shipped solve trusts the same lists (`::_scc_dependents`), but it re-evaluates the whole region, so it forgives a missing edge between two region keys; this one does not. (2) A part taken for a tree: the `nocycle` sabotage. (3) The order reversed. (4) The standing premise of the plan's section 2: the prior state is right. The shipped solve repaired the whole region as a side effect; this one repairs only what it touches, as scoped passes already do.

**Cost of the region read.** It still walks the whole subtree, one reader lookup per key (64 statements for 13 keys). Stopping at unchanged keys would save it but is unsound without knowing the key is on no cycle. Read the subtree a level at a time instead (REASONED): rows read grow with the subtree, statements with its depth.

## 5. A new object, and the rest

- **An object whose nodes are all new in this transaction** has no stored rows to compare with and nothing below it. Its 16 edges could be worked out together from the 16 audiences and written once: perhaps 20 to 40 statements instead of 455 (REASONED; the set prototype's 0.08 to 0.13 s against 0.35 s is the size of the prize). It is a second way to write closure rows, so it needs its own proof of "new": created here, no edge in either direction at the start; otherwise the ordinary path. A missed descendant is a missing row, and under `but not` a missing row is a stale ALLOW. Later, and only if new-issue time matters.
- **Counts at joints, a write buffer, one pass for the strata:** not built, for the reasons of section 3.
- **Cut hubs:** not proposed. Every remaining cost above is removed without one.

## 6. Order proposed

1. Finish 3a (removals included).
2. **The component solved in order** (section 4), with its sabotages. Small, Python only, no model change.
3. Step 4 on top of it: names handed down the tree; over-delete only inside a real cycle.
4. 3b, with its reads as two lists; then one batch per tree depth inside a component.
5. Only if measured: the new-object path; the round's rows handed on in memory.

## 7. Not done

- Nothing on PostgreSQL. No CPU figure is evidence.
- Step 4 on the ordered solve, and batches per depth, are argued, not built.
- The floor of section 2 is argued from the storage; only the Confluence writes of section 4 were counted against it.
- The fuzz worlds are small (6 pages, 5 people), and its cycles are mostly short.
- Files: `topo.py` (prototype and sabotage switches), `conf2.py` (counts), `twin.py` (fuzz), `plugin.py` (installs the prototype in pytest), the `*.out` and `*.log` beside them.
