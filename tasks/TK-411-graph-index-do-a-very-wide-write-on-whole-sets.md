---
type: Task
id: TK-411
title: 'Graph index: do a very wide write on whole sets from end to end'
brief: Three quarters of a wide write is per-pair Python; the sets themselves cost 1%. Same answers, memory bound kept.
pri: NEXT
state: open
deps: []
source: session 2026-12-26a
created: 2027-01-01
moved: 2026-12-26a
updated: 2026-12-26a
---

A group of 278 people getting the largest Jira project changes about 64 million pairs and takes 50 minutes, all CPU. Unpacking and packing every changed row once takes about 1% of that (measured, docs/evidence/wide-write-profile-2027-01-01/). The cost is that each pair is a Python object that is made, looked up, changed, put in a set and passed on. Keep the people as one set from the grant to the stored rows, in every step: closure, rule evaluation, both pair tables, and what the next rule hears. The earlier prototype did this for some of the steps only and gave about 2 times, for about 2 GB more memory.

## Traps
- A missed change is a stale ALLOW: state must equal the per-pair path row for row.
- The prototype went over the 1 GB memory bound on full Jira; flush in pieces.
- Small writes do not gain; keep a threshold.
- If the modelled algorithm changes, CORRESPONDENCE.md section 7 says so.

## Read first

- docs/evidence/wide-write-profile-2027-01-01/README.md: shares, pairs, floor, and the profiling steps to run it again
- docs/tk403-bulk-write-design-2026-12-30.md, sections 3 to 5
- TK-351 (a third of the Jira pairs here are on an internal leaf)

## Log

- 2026-12-26a (claude-code/cloud): Filed from the profile of 2027-01-01: docs/evidence/wide-write-profile-2027-01-01/README.md. Packing is 9% of the Jira write and 2% of the Confluence one, SQLite 3 to 4%, per-pair Python most of the rest. Next action: design the set path through every step, memory bound first.
- 2026-12-26a (claude-code/cloud): The owner asked for this to be written up and tied to TK-334 (2027-01-01). WHY JIRA IS SLOWER: it writes three relations a ticket (can_edit, edit_grantee, internal leaf level_member.1), Confluence one (can_view), and pages under a restricted page gain nothing. Full size, reasoned pairs: Jira 64 M in 3,005 s (47 us a pair), Confluence 5% 16 M in 793 s (50), 50% 3.6 M in 245 s (69). STORAGE of the SQLite file, set / roaring / graph: Jira 0.37 / 0.81 / 4.8 GB, Confluence 5% 0.45 / 0.91 / 1.9, Confluence 50% 0.46 / 0.89 / 1.8. TIME, measured at 1/20 size, Jira / Confluence: a Python object per pair 37 / 32%, pairs into sets one by one 17 / 12%, SQLAlchemy and node objects 13 / 19%, hearing, operands and upkeep 19 / 29%, packing 9 / 2%, SQLite 4 / 3%, the rules 1 / 3%. FLOOR: unpack and pack each changed Jira row once, 1.5 s, about 1%. PROFILING STEPS: section of that name in docs/evidence/wide-write-profile-2027-01-01/README.md. FIXES: whole sets through every step (this task); no stored internal leaf (TK-351). Order: after TK-384.
- 2026-12-26a (claude-code/cloud): See also TK-412: a Confluence grant of view, edit and both restriction permissions writes 5.2 times the pairs of view alone.
- 2026-12-26a (claude-code/cloud): Owner, 2027-01-01 (verbatim), DEC-51: "if the attempt to get the graph index reasonably performant on the current confluence and jira doesn't get it to within spitting distance from the other two we'll probably have to archive it or keep it as a small scale only engine". This task is that attempt. Test the gain on a cheap prototype first, and bring the owner the figures before building it in full.
