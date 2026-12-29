---
type: Task
id: TK-401
title: 'Graph index: a wide write asks for the readers of each changed page one at a time'
brief: 398 s and 149,491 statements for one group getting a 91,687 page space; ask once per block
pri: LATER
state: closed
deps: []
source: session 2026-12-26a
created: 2026-12-28
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Graph index: a wide write asks for the readers of each changed page one at a time.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Plan: docs/tk400-tk401-read-and-wide-write-cost-2026-12-28.md (Q2), steps 2 and 3. Step 6 (writing blocks as sets) is not recommended.
- 2026-12-26a (claude-code/cloud): Verified with TK-400. Halves the statements of the Confluence wide write; the Jira one does not go through this path and is unchanged; CPU hardly moves.
- 2026-12-26a (claude-code/cloud): closed: Built, verified by a non-author and merged. At Confluence 0.1 the wide add sends half the statements; CPU is unchanged.
  residual risk: none
