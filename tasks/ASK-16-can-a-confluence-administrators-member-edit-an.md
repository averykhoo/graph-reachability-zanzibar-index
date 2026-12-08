---
type: Question
id: ASK-16
title: Can a confluence-administrators member edit an unrestricted page on your instance?
pri: LATER
state: closed
deps: []
source: session 2026-12-05c
created: 2026-12-06
moved: 2026-12-05c
updated: 2026-12-08a
last_asked: 2026-12-08a
status: deprecated
closed: 2026-12-08a
answered: {on: 2026-12-08, session: 2026-12-08a, decision: DEC-38}
---

**Context:** DC docs say members of `confluence-administrators` view all pages but can't edit existing pages by virtue of the group (inspect-permissions; CONFSERVER-10214); both sources are old. TK-323 follows the docs unless the owner's instance says otherwise.

**Options:**
- Follow the docs: no edit via the group.
- Owner checks on their instance and reports.

**Recommendation:** follow the docs: two Atlassian sources agree, and a later owner check can only add an edit arm, which is a small change.

## Log

- 2026-12-08a (claude-code/claude-opus-5-5): answered by the owner: DEC-38
