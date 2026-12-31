---
type: Task
id: TK-374
title: 'Full-scale rehearsal: set and roaring engines'
brief: Row M1 of docs/tk334-breakdown-2026-12-26.md
pri: LATER
state: closed
deps: [TK-358, TK-360, TK-362, TK-363]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Rehearsal, set and roaring: all sites at 0.11, then one full-size set cell (Confluence, PostgreSQL), which tests the memory limit.

Row M1 of docs/tk334-breakdown-2026-12-26.md (size M, 4 to 6 machine hours (REASONED)).

## Files
NEW folder under `docs/evidence/`; small repairs

## Acceptance
all cells done, no WRONG, the oracle agrees. Break: one answer edited in a copy says WRONG

## Traps
- See section 3 of the breakdown for what must not run beside it. Built by one agent, checked by another.

## Read first
- docs/tk334-breakdown-2026-12-26.md, sections 2, 3 and 5

## Log

- 2026-12-26a (claude-code/cloud): The set engine RAN on full Confluence and full Jira, SQLite (2026-12-28, busy machine): open 75 to 98 s, peak 9.5 to 10.1 GB, no wrong answer against the oracle; can_view lookup as numbers 0.1 s (Confluence) and 4.7 to 6.7 s (Jira). Evidence: docs/evidence/set-engine-full-size-2026-12-28/README.md. Consequence for the final run: only one such process fits in 16 GB. Left: writes, memory per action, the comparison of the engines.
- 2026-12-26a (claude-code/cloud): RUN 2026-12-28 at 2f5de5c, a trial on a shared machine: the set engine ended all four full-size cells with exit 0, every action, referee 66,726 right and 0 wrong (docs/evidence/m1-set-trials-2026-12-28/). With the roaring trials (docs/evidence/m1-roaring-trials-2026-12-28/, docs/evidence/m1-second-trials-2026-12-28/) both engines of this row have been through all four datasets. Opening needs 9.7 to 10.4 GB at its peak. NEXT: the final run on an idle machine.
- 2026-12-26a (claude-code/cloud): closed: Set and roaring: all cells finished at full size as trials (docs/evidence/m1-set-trials-2026-12-28, m1-roaring-trials-2026-12-28) and again at a small scale on the current code (docs/evidence/final-run-rehearsal-2026-12-31/README.md); the referee found nothing wrong and a planted wrong answer turns it red. The full-size PostgreSQL cell was dropped by the owner (SQLite only is fine).
  residual risk: none
