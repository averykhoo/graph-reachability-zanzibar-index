---
type: Task
id: TK-262
aliases: [P19]
title: model the read surfaces (lookup / lookup_reverse / expand) in Lean
brief:
pri: SOMEDAY
state: open
size: L
deps: []
related: []
parent:
labels: [formal]
source: board
source_hash: 413b5da1fe2d
created: 2026-08-16
taskpy_moved: '2026-08-16'
taskpy_updated: '2026-08-16'
updated: 2026-12-03a
---

model the read surfaces (`lookup` / `lookup_reverse` / `expand`) in Lean

## Traps

None recorded. This row sits below `NEXT`, so it never had an item block; traps for it, if any, live at the pointer below.

## Read first

- [`formal/HANDOFF.md`](../formal/HANDOFF.md) — **first, for any formal item**: the proof frontier, what is proved and what the next lemma is (`HANDOFF.md`’s pointer rule. Enforced by nothing since 2026-09-07, when the checker was deleted with `.scratch/tasktool/`; `TK59` is the row that would re-enforce it.)
- [`FINAL_REVIEW.md`](formal/FINAL_REVIEW.md) §4(g)

## Log

### 2026-08-21

Migrated from the `HANDOFF.md` board by `migrate.py` (SPEC.md section 7). **`created` is an approximation**: the board never recorded one, so it is set to this row’s `moved` value (`2026-08-16`), which is an upper bound on the real creation date, not a measurement. Body is the board cell: summary line plus the row’s pointer.
- 2026-12-03a (claude-code/claude-opus-5-5): Plan 2026-12-03 (docs/atlassian-integration-plan-2026-12-03.md section 3, dropped candidate N): an explain/derivation path is noted as a future 4th read surface, unmodelled until the three existing ones are. The app derives a path from expand plus the schema meanwhile.
