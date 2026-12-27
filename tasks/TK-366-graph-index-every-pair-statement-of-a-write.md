---
type: Task
id: TK-366
title: 'Graph index: every pair statement of a write goes through one module'
brief: Row G3 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-365, TK-357, TK-349]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Every statement on pairs that a write makes goes through that module; still rows.

Row G3 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/overlay.py::Overlay.read_into`, `::Overlay.read_out`, `::Overlay.read_block`, `::Overlay.paths_into`, `::Overlay.paths_out`, `::Overlay.read_sizes`, `::Overlay.held_directly`, `::Overlay.direct_degrees`, `::Overlay._send_edges`, `::Overlay._insert_edges`

## Acceptance
same rows, outbox and statement counts. Break: a read that skips changes still in memory. That is also its stale ALLOW

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Started on wt/pairpath.
- 2026-12-26a (claude-code/cloud): closed: every pair statement of a write goes through pairstore.RowPairs; still rows, byte-identical to before
  residual risk: RISK-31
