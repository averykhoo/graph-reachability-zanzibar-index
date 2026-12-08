---
type: Task
id: TK-266
aliases: [SD-4]
title: bulk-merge write path
brief:
pri: SOMEDAY
state: open
size: L
deps: [TK-314]
related: []
parent:
labels: [infra]
source: board
source_hash: 051bc26b11fd
created: 2026-08-16
taskpy_moved: '2026-08-16'
taskpy_updated: '2026-08-16'
moved: 2026-12-08b
updated: 2026-12-08b
---

bulk-merge write path

## Traps

None recorded. This row sits below `NEXT`, so it never had an item block; traps for it, if any, live at the pointer below.

## Read first

- [sketch](docs/architecture/bulk-merge-design.md)

## Log

### 2026-08-21

Migrated from the `HANDOFF.md` board by `migrate.py` (SPEC.md section 7). **`created` is an approximation**: the board never recorded one, so it is set to this row’s `moved` value (`2026-08-16`), which is an upper bound on the real creation date, not a measurement. Body is the board cell: summary line plus the row’s pointer.
- 2026-12-08b (claude-code/claude-opus-5-5): Rerank 2026-12-08b (owner-approved): to SOMEDAY. TK-314 is closed, but the graph wall is closure size (docs/tk314-scale-results-2026-12-06.md section 3.4), which a bulk-merge write path does not shrink; its design note says revisit only on a concrete large-batch ingest need.
