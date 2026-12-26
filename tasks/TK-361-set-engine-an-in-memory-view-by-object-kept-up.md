---
type: Task
id: TK-361
title: 'Set engine: an in-memory view by object, kept up to date by every write'
brief: Row S2 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-359, TK-360]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

A small in-memory view of the set engine's tuples, by object, kept up to date by every write, rollback and rebuild.

Row S2 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
NEW `setengine/objectview.py`; `setengine/engine.py::_STATE_ATTRS`, `::SetEngine._reset_state`, `::SetEngine._apply_add`, `::SetEngine._apply_remove`

## Acceptance
after every random step, view equals one built afresh AND answers from it equal `check` over the whole question grid, under both `SetOps`. Break: skip the removal of a bit; skip the star; leave it out of `_STATE_ATTRS`. Stale ALLOW: a removed or rolled-back tuple left in the view

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): closed: the set engine keeps its tuples by object, built at the first lookup and kept by every change
  residual risk: RISK-30
