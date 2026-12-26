---
type: Task
id: TK-368
title: 'Compressed graph index: what a write reads, with counts'
brief: Row G6 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: open
deps: [TK-364, TK-366]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
---

What a write reads, from the new tables, with counts (never tried in the prototype).

Row G6 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
NEW modules of G1 and G2 only

## Acceptance
row and new form answer every method alike. Break: all counts read as 1; off by one. Stale ALLOW: a count too low, so a later removal leaves paths behind

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log
