---
type: Task
id: TK-358
title: 'Set engine: "what can X see" takes 5 to 9 minutes at full size'
brief: Item 4 of the 2026-12-26 handoff order; the full-scale test (TK-334) waits for it
pri: LATER
state: closed
deps: [TK-361]
source: session 2026-12-26a
created: 2026-12-26
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

"What can this person see" takes the set engine 5 to 9 minutes at full size: Jira 504 s median, 563 s for the heaviest person (1,000,000 issues); Confluence 317 to 327 s (600,800 pages). READ, docs/tk314-scale-results-2026-12-06.md section 3.2 (2026-12-06, a shared laptop). The walk confirms every candidate one by one with `check`, so its cost follows the store, not what the person can see.

To do: work over in-memory bitmaps instead (plan row 6 of docs/tk350-full-size-plan-2026-12-25.md). "Who can see this" is not slow there (11 ms Jira, 30 ms Confluence, same file) except with groups nested 6 deep (3.9 to 4.6 s, at 1% of full size).

## Traps
- Answers stay equal to `tests/oracle.py` and the other engines, under both `SetOps`; never isinstance-check the set type.
- A lookup whose subject is a group is another path (about 8 million checks at full size): do it with TK-356.

## Read first
- docs/tk350-full-size-plan-2026-12-25.md (row 6); docs/tk332-bitmap-engine-design-2026-12-12.md (F4); src/zanzibar/setengine/engine.py

## Log

- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "Set engine lookups from 5 mins to 0.5s might be a little too ambitious so give it a fair shot but if we can't then we can't and we'll take whatever numbers come out of it." So: 0.5 s is the target; one honest attempt, then the measured figure stands and TK-334 goes on.
- 2026-12-26a (claude-code/cloud): closed: lookup and lookup_bitmap answer from the view: Jira at 0.2 scale 38 s to 1.7-2.2 s, Confluence 15-18 s to 0.05-0.07 s
  residual risk: none
