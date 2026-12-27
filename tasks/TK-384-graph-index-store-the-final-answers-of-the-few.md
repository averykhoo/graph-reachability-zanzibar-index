---
type: Task
id: TK-384
title: 'Graph index: store the final answers of the few group shapes that the self rule moves'
brief: Cross shapes only; before the cut-over, since it changes stored data
pri: LATER
state: open
deps: [TK-356, TK-382]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
---

For the few userset shapes where "a group is a member of itself" changes answers on OTHER objects (cross shapes: none on Jira, only `organization#member` on Confluence), the processor stores the final answers by subject in a new set table, and reads use it. Step 3 of docs/tk356-stored-group-answers-2026-12-27.md, two pieces of size M: the table with the online writes, then the bulk builder and the block evaluator.

## Traps
- A missed update is a stale ALLOW. The random worlds missed one path (a change on the subject's own object must always tell its readers on other objects: `directed.py no-bump`). Expect others in the parts the prototype did not cover: blocks, bulk build, async, paranoia.
- It changes stored data, so it lands with the new tables, before TK-372. TK-371's checks must learn the table.

## Read first
- docs/tk356-stored-group-answers-2026-12-27.md, sections 1 to 3 and 6

## Log
