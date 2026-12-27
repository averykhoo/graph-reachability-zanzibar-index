---
type: Task
id: TK-370
title: 'Compressed graph index: a write sends its changes to the new tables'
brief: Row G7 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-368]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

A write sends its changes to the new tables.

Row G7 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/overlay.py::Overlay.send`, `::Overlay._send_edges`, `::Overlay._insert_edges`, `::Overlay._send_nodes`, `::Overlay.create`, `::Overlay.kill`

## Acceptance
one history on both forms, everything compared, one write sent in many pieces, savepoints, two writers on PostgreSQL. Break: one table not sent; the store lock removed; a dead node kept. Stale ALLOW: half a change after a rollback

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): closed: a write to a store in the set form changes the compressed pair tables; the same answers as rows
  residual risk: RISK-34
