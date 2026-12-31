---
type: Task
id: TK-375
title: 'Full-scale rehearsal: graph index with wide writes'
brief: Row M2 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-372, TK-363]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Rehearsal, graph: 0.11, 0.3, then full Jira; wide writes with the size limit on and off.

Row M2 of docs/tk334-breakdown-2026-12-26.md (size M).

## Files
the same folder

## Acceptance
every write figure with its pairs; each refusal expected and named. Decides whether wide writes need more work

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): Full Confluence BUILT on the graph index in the set form, SQLite (2026-12-28, RUN, busy machine): 453 s, 629 MB, 1.8 GB, 87.4 million pairs; about 51,700 answers against the oracle, none wrong. Opening a Store took 94 to 112 s because it loads the set engine. Evidence: docs/evidence/confluence-full-build-2026-12-28/README.md. Left here: writes at full size.
- 2026-12-26a (claude-code/cloud): Trial of the Confluence graph cell done (shared machine): loads, builds, reads; referee 14,615 right, 0 wrong. Group writes too slow and over memory: TK-383 first. Records: docs/evidence/m2-confluence-graph-trial-2026-12-28/. The roaring engine trials of both sites run now.
- 2026-12-26a (claude-code/cloud): RUN 2026-12-28: the roaring engine through every stage on full Confluence and full Jira (trial, shared machine): 32,065 answers right, 0 wrong; group changes about 10 ms; reads peak at 120 MB and 573 MB. docs/evidence/m1-roaring-trials-2026-12-28/README.md
- 2026-12-26a (claude-code/cloud): RUN 2026-12-28: team bitmap, confluence-5 bitmap and team graph ended with exit 0, referee 49,589 right, 0 wrong. docs/evidence/m1-second-trials-2026-12-28/README.md
- 2026-12-26a (claude-code/cloud): Trial of the confluence-50 graph cell: docs/evidence/m2-graph-trials-2026-12-28/README.md. 14,719 right, 0 wrong. Jira and confluence-5 follow in the same run.
- 2026-12-26a (claude-code/cloud): Full Jira graph cell, second trial at 6d7be7f, still running: check 0.38 ms p50 (was 7.7), store open peak 4.77 GB (was 9.7), big group gets a project 4190 s, the first time that write finished. Times taken beside other work.
- 2026-12-26a (claude-code/cloud): closed: Graph index: all four cells finished at full size as trials (docs/evidence/m2-graph-trials-2026-12-29), wide writes without a cut; again at a small scale after the change log went. Whether wide writes need more work was decided on TK-403.
  residual risk: none
