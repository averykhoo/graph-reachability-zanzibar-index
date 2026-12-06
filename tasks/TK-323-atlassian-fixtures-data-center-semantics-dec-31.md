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
