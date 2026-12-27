---
type: Task
id: TK-381
title: 'Graph index: what can X see reads only what can grant'
brief: 'Part 1 of TK-379: no table change; three statements'
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: "what can X see" reads only what can grant, and names nothing for a bitmap.

Part 1 of the decision on TK-379, no table change. Measured by its prototype on full-size Jira (SQLite, set form), not checked by a second agent: names 10.8-12 s to 6.6 s and 515 to 132 MB; bitmap 18-27 s to 5-8 s and 588 to 55 MB; unfiltered lookup about 100 s to 2.1 s (node ids only) and 5.5 GB to 278 MB.

(a) a bare subject reads only residue rows with a star, and takes the node id, not the name; (b) the bitmap goes from node ids to ordinals by one join; (c) the unfiltered lookup reads only rows that can grant, columns only, and takes the ids of its pairs from `reach_where`.

## Acceptance
answers equal to the old ones and to the oracle in full, both forms, both databases; the old statement as a control. Break: exclusions dropped; a userset subject treated as bare

## Traps
- `upos` never matters for a bare subject. It does for a userset subject and for "who can see Y".
- One statement per answer (READ COMMITTED), and the store ownership test of `pairreads.py::_own`.
- Variants (b) and (c) of the prototype were compared by size only.

## Read first
- docs/tk379-see-all-2026-12-27.md

## Log

- 2026-12-26a (claude-code/cloud): closed: Unfiltered what-can-X-see on full Jira 86 s to 5 s and 5.5 GB to 0.3 GB; answers unchanged
  residual risk: none
