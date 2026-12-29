---
type: Task
id: TK-402
title: The full-scale tool opens a second store while the first is held, after a cut write, and is then stopped for its memory
brief: Broke the wide write of full Jira and Confluence 5%; drop the old store and the traceback first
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

The full-scale tool opens a second store while the first is held, after a cut write, and is then stopped for its memory.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-26a (claude-code/cloud): Cause and tried fix: docs/tk402-tk403-wide-write-memory-and-time-2026-12-28.md.
- 2026-12-26a (claude-code/cloud): closed: Built and merged. The second trials ran both wide writes to the end under the 13,000 MB limit. Evidence: docs/evidence/m2-graph-trials-2026-12-29/
  residual risk: none
