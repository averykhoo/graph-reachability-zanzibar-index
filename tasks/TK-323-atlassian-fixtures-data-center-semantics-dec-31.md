---
type: Task
id: TK-323
title: 'Atlassian fixtures: Data Center semantics (DEC-31) replace the Cloud-shaped deltas'
pri: LATER
state: open
deps: [TK-314]
source: session 2026-12-05c
created: 2026-12-06
moved: 2026-12-05c
updated: 2026-12-05c
---

Atlassian fixtures: Data Center semantics (DEC-31) replace the Cloud-shaped deltas (size M).

## What
DEC-31 (owner 2026-12-06): the owner's Atlassian suite is fully on-prem, so the fixtures model Data Center. TK-311 shipped Cloud-shaped (2026-12-05a provisional call 4). Re-derive, from Data Center documentation (cited, provenance-labelled), every rule in docs/tk311-atlassian-semantics-2026-12-05.md that differs between Cloud and DC, and update tests/fga_schemas/confluence.fga, tests/fga_schemas/jira.fga and tests/atlassian_worlds.py rows to match. Known deltas (from ASK-14's context, to be re-checked): DC's view-restricted/edit-open page mode, the DC system-admin bypass, anonymous users on a Jira security level granted to "Anyone" (JRACLOUD-38511); also nested groups via user directories (DC-native) and the absence of Jira team-managed projects / Confluence space roles in DC (UNVERIFIED, coordinator's knowledge).

## Why
DEC-24/DEC-31: the app's real schemas must answer identically on both backends; the real schemas are DC.

## Acceptance
- A cited DC delta table in a tracked ACTIVE-PLAN doc; each changed row re-derived, REASONED rows flagged.
- Fixtures and rows updated, 3-way green; sabotage seen red on one changed DC row.
- TK-314's generator still runs against the updated schemas (its smoke test green).

## Read first
docs/tk311-atlassian-semantics-2026-12-05.md; docs/tk311-fixtures-build-2026-12-05.md; tests/atlassian_worlds.py; DEC-31.

## Traps
- Never edit a golden/oracle result to make a fixture pass; the graph refusal pin on confluence stays positive.

## Log

- 2026-12-05c (claude-code/claude-opus-5-5): Owner 2026-12-06, verbatim: "As part of 323 send out a research agent to check the permission shapes, it is an old legacy product so it really might just be hardcoded things and not documented at all aside from bug reports or user guides." Research done (reader agent, sonnet): .scratch/2026-12-05c/tk323-research/report.md -- 32 shapes: 14 match, 8 differ, 10 unmodelled; quotes came via WebFetch summariser, re-fetch first-hand before any golden. It moves to a tracked docs/tk323-* ACTIVE-PLAN doc as the first build step (held back only so TK-314 gate is not staled). DEC-32: build intended DC behaviour, not bug-for-bug; note deviations with JRASERVER/CONFSERVER links in comments. Owner instance: AD with nested groups used in Confluence pages; recent DC version; support anonymous per space; support archiving; confluence-administrators bypass to be settled from the DC admin guide.
- 2026-12-05c (claude-code/claude-opus-5-5): Owner 2026-12-06, verbatim: "Anonymous as in logged in but anyone or fully unauthenticated? I would differentiate between the two cases - logged in vs not". So the fixtures model two distinct principals: any authenticated user (Confluence: all users who hold Can use, e.g. the confluence-users group; Jira: "Any logged in user") and fully unauthenticated (Confluence: anonymous global + per-space grant; Jira: "Anyone on the web"/public). A grant to unauthenticated also covers authenticated users (DC rule); not the reverse. Pin both directions with world rows.
