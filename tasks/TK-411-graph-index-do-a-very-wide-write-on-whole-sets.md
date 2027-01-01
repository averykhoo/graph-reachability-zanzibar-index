---
type: Task
id: TK-411
title: 'Graph index: do a very wide write on whole sets from end to end'
brief: Three quarters of a wide write is per-pair Python; the sets themselves cost 1%. Same answers, memory bound kept.
pri: LATER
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
- docs/evidence/wide-write-profile-2027-01-01/README.md
- docs/tk403-bulk-write-design-2026-12-30.md, sections 3 to 5
- TK-351 (a third of the Jira pairs here are on an internal leaf)

## Log

- 2026-12-26a (claude-code/cloud): Filed from the profile of 2027-01-01: docs/evidence/wide-write-profile-2027-01-01/README.md. Packing is 9% of the Jira write and 2% of the Confluence one, SQLite 3 to 4%, per-pair Python most of the rest. Next action: design the set path through every step, memory bound first.
