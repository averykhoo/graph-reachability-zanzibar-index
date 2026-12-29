---
type: Task
id: TK-404
title: 'Graph index: the change log (outbox) is off by default, the cascade hears from memory'
brief: Only after TK-403, which is checked against the log rows
pri: LATER
state: open
deps: [TK-403]
source: session 2026-12-26a
created: 2026-12-29
moved: 2026-12-26a
updated: 2026-12-26a
---

Graph index: the change log (outbox) becomes a setting, off by default (owner, 2026-12-29, see the decision record of that day).

After TK-403, which is built and checked with the log on. The cascade of derived relations then gets its changes from memory instead of from the table, and no row is written unless the store asks for it.

## Traps

- A change the cascade does not hear is a stale ALLOW on a `but not` operand, and nothing heals it later.
- The invariant checkers and the paranoia guard read the outbox: with it off they must check another way or say they did not, never pass empty.
- A reader that follows the log of a store that had it off must be refused (take a new copy), never be given an empty list.
- A pair can flip more than once in one write; a deleted node's id can be used again inside the write.

## Read first

- docs/tk403-outbox-format-opinion-2026-12-29.md; docs/r6-triple-plan-2026-12-22.md (TK-238 overlaps)

## Log

- 2026-12-26a (claude-code/cloud): Measured: the outbox took 11.0 GB on full Jira (one wide grant in and out) and 2.4 GB on Confluence 5%.
