---
type: Task
id: TK-382
title: 'Compressed graph index: residue references as sets by subject'
brief: Part 2 of TK-379; goes in with TK-372, under new table names
pri: LATER
state: closed
deps: [TK-370, TK-379]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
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

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-27: "maybe that can be done in the same query with an \"and not\" section in the sql, which returns less from the db and might be faster in postgres since it reduces io". Asked of the builder: keep exclusions and grants apart in the subject-keyed sets, so a lookup fetches one subject's exclusions and subtracts them, instead of reading the exclusion list of every starred residue (READ on full Jira: 217,292 starred rows, 28.8 MB of lists). A missing entry would then be a wrong ALLOW, so the audit must compare it with the residue both ways. Still to measure, on both databases: the edge, the star and the exclusion of one check in ONE statement (three today).
- 2026-12-26a (claude-code/cloud): Built on wt/refsets (5bdc713) and checked independently: no wrong answer over 150 random histories on SQLite and PostgreSQL, 338 cut writes, and every full-Jira answer the same as before. Full Jira, first run, loaded: a group filtered by ticket 32.6 to 0.11 s; the heavy user filtered by ticket 26.5 to 4.6 s; the reverse index 555 to 15.7 MB. In fix: old set stores must be refused loudly (they miss grants in lookups), and 12 more tests, one for a lost exclusion no test saw. Merges after TK-356.
- 2026-12-26a (claude-code/cloud): closed: The reverse index over the residues is kept as compressed sets in set-form stores; checked twice by an agent that did not write it, no wrong answer on either database
  residual risk: RISK-40, RISK-41
