---
type: Question
id: ASK-14
title: Should the Atlassian fixtures model Confluence/Jira Cloud or Data Center semantics?
pri: LATER
state: closed
deps: []
source: session 2026-12-05a
created: 2026-12-05
moved: 2026-12-05a
updated: 2026-12-05c
last_asked: 2026-12-05c
status: deprecated
closed: 2026-12-05c
answered: {on: 2026-12-06, session: 2026-12-05c, decision: DEC-31}
---

**Context:** TK-311 builds Confluence/Jira fixtures from docs/tk311-atlassian-semantics-2026-12-05.md. Cloud and Data Center differ: DC's "view-restricted, edit open" page mode, the DC system-admin bypass, anonymous users on a Jira security level granted to "Anyone" (JRACLOUD-38511).

**Options:**
- Cloud
- Data Center
- Both, as two fixture variants

**Recommendation:** Cloud, the drafts' current shape; add DC deltas only if the app targets DC.

## Log

- 2026-12-05c (claude-code/claude-opus-5-5): answered by the owner: DEC-31
