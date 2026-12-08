---
type: Task
id: TK-263
aliases: [SD-1]
title: lift the two scope rejections
brief:
pri: SOMEDAY
state: closed
size: L
deps: []
related: []
parent:
labels: [formal]
source: board
source_hash: cdf1f93357f1
created: 2026-08-16
taskpy_moved: 2026-09-27d
taskpy_updated: 2026-09-27d
status: deprecated
closed: 2026-12-08b
moved: 2026-12-08b
updated: 2026-12-08b
---

lift the two scope rejections

## Traps

None recorded. This row sits below `NEXT`, so it never had an item block; traps for it, if any, live at the pointer below.

## Read first

- [`formal/HANDOFF.md`](../formal/HANDOFF.md) — **first, for any formal item**: the proof frontier, what is proved and what the next lemma is (`HANDOFF.md`’s pointer rule. Enforced by nothing since 2026-09-07, when the checker was deleted with `.scratch/tasktool/`; `TK59` is the row that would re-enforce it.)
- [`FINAL_REVIEW.md`](formal/FINAL_REVIEW.md) §4(j)

## Log

### 2026-08-21

Migrated from the `HANDOFF.md` board by `migrate.py` (SPEC.md section 7). **`created` is an approximation**: the board never recorded one, so it is set to this row’s `moved` value (`2026-08-16`), which is an upper bound on the real creation date, not a measurement. Body is the board cell: summary line plus the row’s pointer.

### 2026-09-27d

P10 re-run (2026-09-27d): lifting either scope refusal removes that family from TK116's oracle-only witness set; until then TK116 owns set-vs-oracle coverage for it.
- 2026-12-08b (claude-code/claude-opus-5-5): closed: merged into TK-320 (rerank 2026-12-08b, owner-approved): the same question, settled there under DEC-29
