---
type: Task
id: TK-379
title: 'Graph index: what can X see without naming every object'
brief: Decide before TK-372 fixes the new residue table; 0.5 s is a target, not a condition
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

Graph index: "what can X see" without naming every object.

Measured by the TK-369 builder on full-size Jira (SQLite, set form, busy machine; not yet checked by a second agent): 930,000 of 1,000,000 issues take 10 to 13 s as names and 14 to 25 s as a bitmap, 520 to 590 MB. About 6 s is one residue row per object, 3 s is names, and the bitmap maps names again. The unfiltered lookup loads all 2.58 million residues: about 100 s and 5.5 GB.

Idea (reasoned, not tried): residue grants kept as compressed sets like the pairs, and node ids used as the app ordinals or mapped to them in bulk.

## Acceptance
a prototype measured on the full-size database, then go or no-go recorded here BEFORE the residue table gets its new name and form in TK-372

## Traps
- A residue carries exclusions; dropping one is a wrong ALLOW.

## Read first
- docs/tk369-pair-reads-2026-12-26.md (arrives with TK-369)

## Log

- 2026-12-26a (claude-code/cloud): closed: go, in two parts: TK-381 now with no table change, TK-382 inside the cut-over
  residual risk: none
