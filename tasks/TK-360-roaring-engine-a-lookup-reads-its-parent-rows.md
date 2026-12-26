---
type: Task
id: TK-360
title: 'Roaring engine: a lookup reads its parent rows as one union'
brief: Row R1 of docs/tk334-breakdown-2026-12-26.md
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

A roaring lookup reads its parent rows as one union (2 to 4 times faster in a trial, RUN, small).

Row R1 of docs/tk334-breakdown-2026-12-26.md (size S).

## Files
`bitmapengine/storage.py::BitmapView.subj_rows` (a NEW read beside it), `bitmapengine/evaluator.py::Evaluation._image`, `::Evaluation._fetch`

## Acceptance
roaring tests on both databases. Break: keep only the last piece of the union, under a `but not`; drop the star. Stale ALLOW: a row lost on the subtracted side

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Being built on wt/unionread from dec54fe.
- 2026-12-26a (claude-code/cloud): Built, f95e3c6 on wt/unionread; independent check running. Confluence lookups 1.4 to 1.8 times faster on SQLite, 1.0 to 1.3 on PostgreSQL, Jira unchanged. Kept: Confluence is where this engine is slow. The S2 view must offer subj_union too.
- 2026-12-26a (claude-code/cloud): closed: TK-360: closed, merged as 3e81e50
  residual risk: RISK-29
