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

- 2026-12-26a (claude-code/cloud): The design's claim FAILED an independent check: the schema analysis misses cross shapes, and reads built on it give wrong ALLOWs (a 3-tuple example; no shipped schema has the shape). A repaired analysis had 0 misses over 54 M queries, exhaustive and random. The stored residue itself is right (1.17 M answers, 0 wrong). Build from docs/evidence/tk356-stored-group-answers-2026-12-27/check/README.md, with the tests it lists. Recursive cross shapes still recurse through data until TK-384.
- 2026-12-26a (claude-code/cloud): 2026-12-28, DEC-47: its brief says before the cut-over; ruled: after S10 of the cut-over plan, before the final run (TK-376) and before the breaking version is tagged.
- 2026-12-26a (claude-code/cloud): NOT MERGED, stopped half way 2027-01-01 (owner: token quota nearly used up). Read-time set evaluation instead of a stored table (agent call, PROVISIONAL). State, patch, verifier report and the next action: docs/evidence/tk384-organization-lookup-2026-12-31/README.md. The first version had a wrong ALLOW; the patch holds a fix that nobody has verified.
- 2026-12-26a (claude-code/cloud): Merged (c58d5fd); fuzz green there; its gate was red on the autoflush census only, fixed in c59aabe, whose gate had not ended when work stopped. Benchmark: confluence-50 graph ended, exit 0, output unchecked; confluence-5 graph stopped on the owner word. Everything and how to finish: docs/evidence/tk384-confluence-rerun-2027-01-01/README.md. Next: read the gate of the newest commit, then finish cell 2, check.sh and the referee, then close.
