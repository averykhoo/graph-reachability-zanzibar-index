---
type: Task
id: TK-364
title: 'Compressed graph index: new tables, packing, reads and apply, not wired in'
brief: Row G1 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

The new tables, their packing, reads and one `apply` for changes; not wired in.

Row G1 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
NEW `graphindex/pairsets.py`; four NEW models and one index in `graphindex/models.py`; `userdocs/reference/tables.md`

## Acceptance
random histories against a plain dictionary, all tables compared after each step, rows cut small so they cross borders, both databases. Break: a count lost; one table not written; off by one at a border; an empty row kept. Stale ALLOW: a removal reaches one table and not the one `check` reads

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Built (8b2228f, b39242d on wt/pairsets), checked by another agent: PASS, no wrong pair in 300 random histories on both databases, and a database made by 6d5cf37 stays untouched. Eight findings are being closed before the merge: a wrong born/died order loses answers silently, `leaf` is better derived than passed, `reached` needs snapshot_read, tests missing for the misfit check that guards a stale ALLOW.
- 2026-12-26a (claude-code/cloud): closed: Compressed pair tables built and merged, checked twice
  residual risk: RISK-22
