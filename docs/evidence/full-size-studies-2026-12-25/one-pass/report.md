# One pass, whole change sets handed down: how far the graph index's update can go (2026-12-25)

> **FROZEN** 2026-12-25: a study report filed as its author left it, not yet independently checked. Row: `TK-349`.

> Scratch report, not tracked. Nothing in any worktree or the main checkout changed, no commit. Labels: **RUN** (executed here on the seam prototype as it
> stood at 07:05 UTC, SQLite, one core, each script under 6 s; it was mid-edit, so figures can move), **READ** (first-hand in the named file), **REASONED**.
> Beside this file: `inst.py` (counts per write), `prof.py` (cProfile of one write), `conf.jsonl`, `300i.jsonl`, `1000i.jsonl` (raw output).
> Worlds: the prototype's own (`bench.py::writes`): Jira 300 and 1,000 issues with 1,000 people; Confluence 300 people, 40 pages.

## 1. Answer

1. **The owner's picture is right, and the seam prototype already is most of it.** A write is read once, worked out in memory, sent once
   (`seam.py::Overlay`); a recursive component is solved in dependency order, each key once, after everything above it (`glue.py::solve`);
   every round's changes are taken from memory, not selected back (`seam.py::Overlay.rows_after`). READ.
2. **What is still not "the complete change set" is the unit that is handed down.** It is a pair, then a key, then a person. A person joining a
   group is ONE change, but the cascade evaluates it once per object: 926 keys for 750 objects at 300 issues, 3,007 keys for 2,443 objects at
   1,000 issues, all carrying the same single change (RUN). That per-key Python is 63% of the join's CPU (RUN, `prof.py`), and it is the one
   cost left that grows with what a group sees at about 50 to 75 microseconds a key, against nanoseconds for a set operation.
3. **So: hand down rectangles (a set of people x a set of objects, with sign), and evaluate each (relation, change) once along its LONG side.**
   Five to seven evaluations for a join instead of 926 or 3,007. Expected: widest join 65 to about 28 ms at 300 issues and 224 to about 95 ms at
   1,000 (floor 8 and 38), which puts the last Jira write inside the plan's stop rule (3 times the floor). REASONED from the RUN shares.
4. **"One pass replacing the rounds" for the non-recursive strata: re-opened, measured, still no.** After the seam the rounds cost no statement and no
   row: 0 of 24 writes had a change that was written and taken back, and 0% to 24% of a join's key evaluations were repeats (RUN; 3 of 8 on a
   new page). After item 3 a repeat is a set operation. Against that stands a changed hypothesis of the Lean scheduler and about 12,000 lines of proof below it (section 5). The owner's wish
   is "pretty optimal"; the rounds are not where the distance to optimal is. Visit-once already holds where it pays: inside a recursive component.
5. **Sets all the way into the compressed storage is the same change seen from below.** The seam should take and return blocks; the packed tables
   then apply `row |= set` as they are, and the plan for "each audience stored once" (row 352) becomes a backend, not a new glue.
6. **Lean cost of items 3 and 5: no definition changes** (same answers per person and object, same rows, same rounds). Section 5.

## 2. What was measured (RUN, `inst.py`, "do" direction; undo is the mirror unless said)

| write | closure rows changed | keys evaluated / evaluations | objects whose stored answer changed | distinct changes among them | closure rows read from the database |
|---|---|---|---|---|---|
| Jira 300, widest group join | 905 | 926 / 926 | 750 | **1** (one person), in 5 relations | 928 |
| Jira 1,000, widest group join | 2,893 | 3,007 / 3,014 | 2,443 | 2, in 7 (relation, change) groups | 2,956 |
| Jira 300, narrow join | 123 | 121 / 121 | 120 | 1, in 5 relations | 126 |
| Jira 300, a person joins the site | 931 | 889 / 1,164 (275 twice) | 281 | 1, in 4 relations | 1,373 |
| Jira 1,000, a person joins the site | 2,944 | 2,902 / 3,790 (888 twice) | 894 | 1, in 4 relations | 4,466 |
| Jira 300, new issue | 3,999 | 7 / 9 | 7 (1,856 pairs) | 4 | 2,411 |
| Jira 300, level change | 505 | 4 / 5 | 4 (492 pairs) | 3 | 1,069 |
| Confluence, a person joins the site | 99 | 168 / 208 (40 twice) | 83 | 1, in 5 relations | 255 |
| Confluence, restrict a page | 7,370 | 52 / 52 | 52 (7,280 pairs) | **2** (140 people each, 26 pages each) | 7,990 |
| Confluence, new page / move a page | 618 / 2 | 5 / 8, 1 / 1 | 8 / 1 | 3 / 1 | 607 / 610 |

- **Read twice from the database: almost nothing.** Rows fetched twice in one write: 0 to 2 on every "do"; 0% to 12% on an undo (largest: 8,426
  fetched, 7,410 distinct). The seam has ended re-reading. The move of a page still reads 610 rows to change 2.
- **Asked twice in memory:** operand answers asked 2,253, distinct 1,997 (widest); 2,373 against 1,233 on the Jira site join; 451 against 176 on Confluence's.
- **Written and taken back in one write: 0 pairs in all 24 writes** (do and undo). The rounds produce no transient rows on these schemas.
- **A new object's nodes share subject sets:** a new issue's 3,999 rows land on 21 nodes with 11 distinct sets; a restriction's 31 closure nodes carry 4.
- **Where the join's time goes** (`prof.py`, shares under the profiler; plain run 65.5 ms at 300 issues, 224 ms at 1,000): the cascade is 89% to 90%;
  within the write, `glue.py::prefetch` 37% to 39%, the per-key `reconcile_subjects` 23% to 26%, writing the derived rows 18%, every SQL statement
  together 16% to 18%. On the Jira site join `prefetch` alone is 55%. Not measured: the share of `_map_deltas_to_keys`.

## 3. The design

**The unit.** A change is a block: (people set, object-node set, direct change, path change); for a boolean relation (relation, people set, object set,
gained or lost). A user's edge `u -> v` is already one block, (all who reach u) x (all v reaches), in `seam.py::Overlay.edges` (READ); today it is
taken apart into one `Flip` per pair, mapped per row, grouped again per key and evaluated per person.

**The pass** (rounds kept; inside a recursive component the ordered solve of plan step 2, as built in `glue.py::solve`):
1. The closure applies the user's blocks in memory and reports blocks back: per object node, the set gained and the set lost.
2. Mapping is done per object node and per (type, relation) family, not per row; the scope of every dependent key is the block's people set, one shared object for all of them (`processor.py::DeltaProcessor._schedule` already shares it, READ).
3. Keys of one stratum are grouped by (relation, scope). Each group is evaluated ONCE, along its long side:
   - few people, many objects (a join): for each person, each operand becomes the SET OF OBJECTS on which the person holds it, from one rectangle read {people} x {operand nodes of the group's objects}; `and` / `or` / `but not` are set operations over objects. An operand `x from parent` is the union of the children of the parents on which the person holds `x`; those children are exactly what the fan-out already found;
   - few objects, many people (a new issue, a level, a restriction): per object, sets of people, which `processor.py::_SetContext` does today. The old answer is the stored derived row, in the same rectangle. New xor old is the block handed to the next stratum and to the store.
4. `send()` hands the backend blocks. The rows backend expands them (its floor is one row per pair). The packed backend applies them as sets.

**What each thing the task named is worth.**
- *Old and new operand answers:* already in the overlay (pending rows answer first); reads are 1.0 to 1.5 rows per row written on a "do", 2 to 3 on an undo. A separate structure for them saves no read; the long-side evaluation simply never re-asks.
- *One shared change for hundreds of objects:* the main gain, item 3 above. It also fixes what grows: evaluations follow relations, not objects.
- *Sets instead of pairs to the storage:* the seam's `change`, `into`, `rect` and `send` take and return sets per object. A join of one person to 750 objects is 750 object rows and one or two rows on the person's side in the packed form (the full-size plan measured 843 rows for 432 objects, READ). Only "each audience stored once" makes it fewer rows than objects: full Jira has 281,128 distinct audiences for 20.7 million object nodes (READ, builder report).
- *"Nothing below can change" cut-offs:* have: only keys whose answer moved are passed on (`glue.py::moved`); the solve reads UP from waiting keys, not the whole subtree (a move: 26 statements). Add: a family with no reader in the compiled schema is never mapped; a block that comes out empty stops. Still open: a move reads 610 rows to change 2, because a parent change is EVERYONE on that page.
- *Residue and node counts:* reference counts per block are |objects| on each person and |people| on each object. Residues are the risky part, below.

**Every input final when a node is visited: how it holds.**
- *Nested `and` / `but not` inside one relation:* one plan, one evaluation; nothing to order.
- *A boolean relation reading another:* strata. Within a round keys go in stratum order and a stratum's rows are in memory before the next reads (`step3.py` guarded drain, READ). A key can still be visited again in a later round; the second visit re-evaluates from operands, so it can only repair. Add one mechanical refusal: while evaluating, record every (type, relation) actually read; anything that is not a closure leaf, a lower stratum or the same component raises. Today nothing checks that the compiled dependency lists cover the reads.
- *Recursion:* the ordered solve; a real cycle is cleared for the people in question and iterated (`glue.py::cycle`). Groups form per depth.
- *Stars:* a star's change has no names, so it is EVERYONE, as today. A person covered by a star on a boolean relation who should be excluded must enter the exception list; **the first version sends every object that has a residue, or a star operand, down the per-key path.**
- *Usersets:* through a grant the scope stays the changed MEMBERS; the grant is only the address (the existing warning in `::_fan_out`).
- *Node collection:* after the edges of its batch, as now; the settle pass stays per key and whole-object, because it judges the scopes.

**Where a stale ALLOW could hide in this.** (1) A rectangle read that returns fewer rows for a `but not` operand: a missing row reads as "not
excluded". (2) A star-covered person not entered as an exception because the group skipped the residue. (3) A lost `or` arm whose other arms were
not read, so the derived row stays. (4) A set handed down that holds the id of a node collected meanwhile (the dead-node barrier of
`glue.py::few` must run before a group forms). (5) "Known absent" confused with "not read" after the buffer bound forgets rows. (6) The long-side
evaluation of `x from parent` missing an object's second parent. None is new in kind; (1) to (3) are new in place.

## 4. The floor, how near, and what grows

| | must write | must read | this design | grows with |
|---|---|---|---|---|
| today's rows | one row per pair that differs, one outbox row per flip | those rows, and the other operands of each changed pair | rows at the floor already (RUN: written = differing in every write); CPU 2 to 3 times the floor after section 3 (REASONED) | pairs changed |
| packed sets | one row per object node touched, one per (person, 4,096 objects) touched, the outbox | the same rows | the same glue, blocks applied as sets | objects touched |
| each audience once (row 352) | one row per distinct audience touched | the same | needs the block interface, nothing else from the glue | distinct audiences |

- New issue: 3,999 + 3,999 rows today; packed about 21 + 1,000 + 3,999. **The outbox row per flip is then the largest write left.** A block form of it (object, set gained, set lost) would make it 21 rows, but it is the replica's contract (`outbox.py`, the TK79 tests) and Lean models the per-row read (`formal/CORRESPONDENCE.md`, the `frontierRows` row, READ). Not in this proposal; name it as the next floor.
- What still grows with the site after this: nothing per write beyond what the write changes, except the page move (the audience of the moved page) and the EVERYONE scopes (a star, a parent change), which are the audience of one object by definition.
- Not measured at full size. A join to a group seeing 100,000 issues is, at 50 microseconds a key and 5 relations, about 25 s of Python today and a few set operations plus 100,000 object rows after (REASONED).

## 5. Lean cost

- **Evaluation per group, blocks through the seam:** no modelled definition changes. Same answer per (person, object), same rows, same rounds, same keys. It is the precedent of `_SetContext` (TK-349 step 2), which got a dated note in the `reconcileResidueKey` row of `formal/CORRESPONDENCE.md` on `wt/glue3` (READ). Owed: that note, and anchors for renamed functions.
- **One pass replacing the rounds:** the model requires round 1 to cover EVERY affected key (`formal/lean/ZanzibarProofs/GraphIndex/CascadeStrata.lean::ReachedByW3d2`, constructor `cascade`, hypotheses `hcover1` and `hscope1`, READ). Deferring a key to its own stratum breaks that hypothesis. Below it: `CascadeStrataSettle.lean` 5,704 lines, `CascadeStrataResettle.lean` 2,690, `CascadeStrataAssemble.lean` 807, `CascadeStrataEnum.lean` 941, and the audited names `runCascade2_no_abort`, `cascade2_drains`, `enumJobs2R1T_eq`, `enumJobs2R2T_eq` (READ, `formal/audited_theorems.txt`). The deferred form is the easier invariant, but it is a re-proof: size L or more. Also 20 of 34 scope pins assert today's schedule (READ, the plan).
- If the owner still wants literal visit-once: Lean models two rounds only, and Jira (5 strata) and Confluence (6) are outside that fragment already (declared gap "Fixed two rounds"). Deferral only for schemas of more than two strata leaves the modelled wave untouched, at the price of two schedules in one function. Not recommended for a gain under 5% of CPU.

## 6. Changes to the plan, ordered by gain per complexity

| # | what | where in the plan | size | expected | risk |
|---|---|---|---|---|---|
| A | The seam speaks blocks: `change`, `into`, `rect`, the flips and `send` in sets per object; mapping per object node | add to step 3 (same code, decided now so the second backend never sees pairs) | S on top of the prototype | no CPU claim (mapping share not measured); makes B and the packed writes possible | low: same rows |
| B | One evaluation per (relation, change), along the long side; residue and star objects stay per key | **replaces step 6's "all objects of one plan evaluated together" and moves it into step 4**; step 4's "names handed down" becomes "blocks handed down", one group per tree depth | M, about 150 prototype lines | joins: 65 to about 28 ms, 224 to about 95, site join 79 to about 30 (SQLite); nothing on new issue, level, restriction | section 3's list, items 1 to 3 |
| C | The read-set refusal (a read outside the declared inputs raises) | add to step 3, paranoia only | S | assurance; it is what "every input final" rests on | none |
| D | Packed backend applies blocks as sets | full-size plan row 4 | already planned | rows written follow objects, not pairs | that plan's |
| E | Block outbox | not now | L | new issue's written rows 5,000 to about 1,050 | replica contract, Lean model of the frontier |
| no | One pass for the strata; a memo that skips repeat visits; counts at joints; a separate old/new answer structure | | | 0% to 24% of a join's evaluations, each a set operation after B | a model change, or state that cannot heal |

**Tests and deliberate breaks owed for B.** Row digests equal to the per-key path on all writes of `bench.py`, both databases, do and undo; the scope
fuzz and the stateful machine with every group forced through the long-side path (group size 1) and with paranoia off; `fuzz.py`'s oracle run.
Breaks, each to go red on a world that needs it: one row dropped from a `but not` operand's rectangle; a residue object let into a group; the other
arms of an `or` not read on a loss; a second parent ignored; a dead id left in a handed-down set; the long and short side swapped for one group.
For C: remove one entry from `compiled.dependents` and see the refusal fire before any answer is wrong.

## 7. The smallest prototype that proves or kills B

On top of `glue.py`, private: in `step3.py`'s per-stratum loop, before the per-key calls, group the keys by (relation, scope) when the scope is at
most `seam.FEW` named people and the group has more than a handful of keys; evaluate the group with sets of object names per operand, built from
the rows `glue.py::prefetch` already loads; hand the result to `step3.finish` as the same jobs. Residue or star objects fall through to `glue.py::few`.
Run: `bench.py` digests on widest, narrow, site join (300 and 1,000 issues) and the Confluence site join; `fuzz.py`; `witness.py` plus the six breaks.

**Kill numbers.** (1) Any digest or oracle difference that follows from grouping: dead. (2) Widest join at 1,000 issues, SQLite, still above 150 ms
(from 224; less than a third saved): not worth a second evaluation path, keep per key. (3) More than a third of the objects of the Jira joins fall
through to the per-key path because of residues: the first version is too narrow; decide then whether residues by set are worth their risk.
(4) After B, repeat visits above 20% of cascade CPU on any write: only then look at the rounds again.

## 8. Limits

- One run each on a prototype still being edited, shared machine, SQLite only; the shares include the profiler's overhead. Expected milliseconds are arithmetic on those shares. Nothing of B, C or E is built; nothing ran on PostgreSQL or on the packed backend.
- I read the Lean scheduler's constructor and the file sizes, not the proofs: "L or more" is an estimate.
- Synthetic worlds, flat groups. No wide group here had a star on a boolean relation, which is where B's fallback decides its value.
