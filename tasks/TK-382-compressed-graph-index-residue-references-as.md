---
type: Task
id: TK-382
title: 'Compressed graph index: residue references as sets by subject'
brief: Part 2 of TK-379; goes in with TK-372, under new table names
pri: LATER
state: open
deps: [TK-370, TK-379]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
---

Compressed graph index: residue references as sets by subject, and star sets.

Part 2 of the decision on TK-379: `zanzibar_residue_ref` (9.8 million rows, 555 MB on full-size Jira) is replaced by one row of sets per subject and object family (233,600 rows, 15 MB), and a small table of star sets is added. Then names take 2.2-3.1 s, a bitmap 0.9-1.5 s (with stored ordinals). Goes in with TK-372, under new names, so that nobody rebuilds twice. `zanzibar_residue` keeps its form.

Table form, work by file and symbol: docs/tk379-see-all-2026-12-27.md.

## Acceptance
every write keeps the sets equal to the residue rows, checked both ways by the self-checks; equal to the oracle, both databases. Break: an exclusion not written; a star set left behind when a residue loses its star. Stale ALLOW: exactly those two

## Traps
- No store column in the by-subject table: each read asks for the owner.
- PostgreSQL was not measured at all.

## Read first
- docs/tk379-see-all-2026-12-27.md
