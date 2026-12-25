# A recursive component is solved inputs first (TK-349, step 2 of the fastest-glue plan)

> **ACTIVE-PLAN**, session 2026-12-23a, freeze at the merge. Plan: `docs/tk349-fastest-glue-plan-2026-12-25.md` on branch
> `wt/fastglue`, sections 4 and 5. Labels: **RUN** (executed for this note, 2026-12-25), **READ**, **REASONED**. Corrections go
> on top, dated. Script and raw figures: `docs/evidence/tk349-ordered-solve-2026-12-25/`.

## What changed

`src/zanzibar/graphindex/processor.py::DeltaProcessor._solve_scc`. Before: every key below the scheduled ones was cleared and
derived again. Now:

1. From the keys that wait, read UP: what they read inside the component, transitively (`::_scc_inputs`).
2. Cut what was found into strongly connected parts, inputs first (`::_scc_parts`).
3. A part without a waiting key is left alone. A key on no cycle is reconciled once, in place. A data cycle is cleared whole and
   iterated, as before (`::_solve_cycle`).
4. Only the readers of a key that CHANGED (or was cleared) wait next. Back to 1 for those not seen yet.

**The upward cycle check of the plan's section 5 is built.** The solve no longer walks the subtree. The argument that it gives the
least fixpoint, and that no key is taken twice, is in the docstring of `_solve_scc` (REASONED; not proved in Lean).

Also: what a key's evaluation reads and what the order knows of it now come from ONE method, `::_operands_of`, so they cannot drift
apart. `src/zanzibar/schema/boolean.py::_tarjan_sccs` is a loop, not a recursion (a chain of 1,000 pages would have overflowed the
stack); 30,000 random graphs give the same parts in the same order (RUN). The count of every node of the store before each solve is
gone: the iteration of a cycle is bounded by its number of keys.

**Given up:** the old solve repaired, by accident, wrong rows anywhere below a scheduled key. The new one repairs only what it
evaluates. `audit_fixpoint` finds such damage and `backfill` repairs it; both schedule every key.

**Upgrade:** none. Same rows. **Lean:** recursive components are not modelled; `formal/CORRESPONDENCE.md` section 7.1 says so.

## Before and after (RUN)

One space, 3 children a page, page P1 moved or restricted (12 pages below it of 40, 39 of 121). Before is `80021ac` (one run), after is this branch (median of 3).
The machine was shared by several agents (load 4 to 6): read statements and outbox rows as facts, times as factors. CPU ms are client, and client + server on
PostgreSQL. **After each of the 64 writes, and after the 8 builds, the digest of every node, edge, residue, reference and ordinal row is the same in both.**
The undo of each write costs about the same (`results.jsonl`).

| write | people, pages | statements | outbox rows | SQLite, ms | PostgreSQL, ms |
|---|---|---|---|---|---|
| move a page | 100, 40 | 941 to 55 | 2,628 to 2 | 369 to 29 | 921 to 32 |
| | 300, 40 | 941 to 55 | 7,828 to 2 | 858 to 21 | 1,229 to 63 |
| | 100, 121 | 2,939 to 55 | 8,082 to 2 | 1,754 to 32 | 3,264 to 25 |
| | 300, 121 | 2,939 to 55 | 24,082 to 2 | 2,144 to 21 | 6,856 to 27 |
| a person joins the site | 100, 40 | 3,657 to 1,910 | 8,179 to 99 | 2,013 to 728 | 2,873 to 1,158 |
| | 300, 40 | 3,657 to 1,910 | 24,179 to 99 | 3,740 to 1,002 | 7,733 to 2,156 |
| | 100, 121 | 11,232 to 5,609 | 24,703 to 261 | 5,561 to 2,443 | 12,650 to 4,751 |
| | 300, 121 | 11,232 to 5,609 | 73,103 to 261 | 7,762 to 2,279 | 26,772 to 3,306 |
| restrict a page | 100, 40 | 1,304 to 740 | 2,716 to 2,170 | 461 to 277 | 1,088 to 565 |
| | 300, 40 | 1,304 to 740 | 7,916 to 7,370 | 942 to 807 | 2,319 to 1,260 |
| | 100, 121 | 3,788 to 1,919 | 8,170 to 6,490 | 1,572 to 1,139 | 2,575 to 2,679 |
| | 300, 121 | 3,788 to 1,919 | 24,170 to 22,490 | 3,028 to 2,345 | 13,712 to 4,166 |
| new page | 100, 40 | **370 to 385** | 218 to 218 | 130 to 102 | 202 to 200 |
| | 300, 40 | **370 to 385** | 618 to 618 | 124 to 209 | 485 to 231 |
| | 100, 121 | **370 to 389** | 218 to 218 | 98 to 118 | 251 to 182 |
| | 300, 121 | **370 to 389** | 618 to 618 | 137 to 163 | 496 to 233 |

- **A move costs the same with 40 and with 121 pages, and with 100 and with 300 people.** The study's prototype, which walked the subtree, grew
  from 64 to 100 statements.
- **A new page costs 15 to 19 statements more**: it reads the parents of its ancestors to rule out a cycle, about 4 statements a level.
- A site join still evaluates everybody on every page, page by page. That is steps 3 and 4 of the plan.

## Tests

`tests/test_tk349_ordered_solve.py`: 13 directed worlds; seven permanent sabotages (the study's three, and four more: the last reader not told,
what a key reads not known, a cycle not cleared, a cycle derived in one pass), literal output in the docstring; a twin fuzz against the old solve
(kept only there) and the oracle; the cost of a move pinned as independent of what hangs below; a relation outside hears of the changed person only.
The fuzz also checks after each batch that the readers of a key and the inputs of a key are the same relation seen from both ends.
`tests/test_tk312_scc_solve.py`: the one-pass pin is re-aimed at a data cycle, because a chain no longer needs a second pass.

**Taking keys in the wrong ORDER gives no wrong answer:** a key taken too early is told of a change after it was solved, and the solve refuses the write.

**Twin fuzz (RUN), rows of the old solve, the oracle and both-ends check after every batch, 0 differences:** SQLite, 2,920 batches, 220 seeds, 7, 8 and 11
pages, four schemas (blocking, gating, two relations in one component with grants to another page's viewers, nested usersets), longest cycle 25
keys; PostgreSQL, 384 batches, 32 seeds, longest cycle 18. Data cycles solved in the runs that counted them: 2,137 and 467. No cycle needed more than
`n * (n + 1)` steps, the bound the cap is built on. In the first 1,120 batches the outbox got 16,144 rows against 17,932.
**The fuzz can fail:** with each of the seven sabotages, 6 seeds of 8 batches on two schemas: 8, 10, 9, 12, 4, 9 and 7 of 12 seeds red.

**Suites (RUN), all green:** `tests/` in 8 parts (6,442 tests), the PostgreSQL leg (1,056 passed, 4 skipped), `formal/conformance` (1,291).

## Not done, and limits

- `formal/FINAL_REVIEW.md` and the floors in `formal/verify.sh` were not touched: 28 tests were added, so
  `python -m formal.conformance.doc_counts --generate` is owed at the merge.
- Not run on a space larger than 121 pages. An object that reads a whole space inside its own component would make the upward read as wide as the space; the
  Confluence schema has none (READ).
- `check` of a USERSET (`page:x#view`) on densely linked data cycles is slow, up to seconds on 6 pages with two kinds of links. Seen while fuzzing; it
  is the read path, was so before, and is not touched here.
