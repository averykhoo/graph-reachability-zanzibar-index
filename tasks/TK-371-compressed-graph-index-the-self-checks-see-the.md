---
type: Task
id: TK-371
title: 'Compressed graph index: the self-checks see the new tables'
brief: Row G8 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-365, TK-370]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

The self-checks see the new tables: they agree, no dead ids, no empty rows.

Row G8 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
`graphindex/invariants.py::check_invariants`, `::ParanoiaGuard._watch_edge_writes`, `::note_edge_flips`, `::snapshot_rows`; `formal/conformance/extractor.py::projection_ledger`

## Acceptance
one planted fault per rule, each refused at commit; the number of pairs seen must not be zero. Stale ALLOW: a check that reads the old, empty table and passes

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): From the check of TK-364: a node declared born in two families, or listed as born twice in one call, is still accepted by the pair sets; and the paranoia guard does not see these tables yet. Both belong here.
- 2026-12-26a (claude-code/cloud): closed: The self-checks read the new pair tables; every meaningful planted damage refused
  residual risk: RISK-35
