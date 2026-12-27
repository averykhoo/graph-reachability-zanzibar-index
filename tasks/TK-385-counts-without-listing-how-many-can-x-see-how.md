---
type: Task
id: TK-385
title: 'Counts without listing: how many can X see, how many can see Y'
brief: Count bits in the compressed blocks; no names built
pri: LATER
state: open
deps: [TK-382]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
---

Owner (DEC-45): "constant time reads for any query, albeit linear in the size of the response (unless I just ask for a count)". Today a count means listing.

Plan, PROVISIONAL: "how many can X see" and "how many can see Y" count bits in the compressed rows, without names, wildcards and exclusions included, for people and groups. That is linear in the number of blocks (objects / 4096), not in the answer: 5,062 rows and 530 KB for the largest person of full-size Jira (MEASURED). Strictly constant needs stored counters, kept right by every write: a layout decision, to be taken only if the block count is too slow.

## Read first
- docs/tk356-stored-group-answers-2026-12-27.md, section 4

## Log
