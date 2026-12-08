---
type: Question
id: ASK-15
title: 'Confluence archiving: whole spaces, or individual pages?'
pri: LATER
state: closed
deps: []
source: session 2026-12-05c
created: 2026-12-06
moved: 2026-12-05c
updated: 2026-12-08a
last_asked: 2026-12-08a
blocks: [TK-323]
status: deprecated
closed: 2026-12-08a
answered: {on: 2026-12-08, session: 2026-12-08a, decision: DEC-39, ruled_by: claude-code/claude-opus-5-5}
---

**Context:** Confluence DC documents space archiving (viewable by link under normal space permissions, out of search); per-page archiving appears only in Cloud docs (the DC page is a 404). Source: docs/tk323-dc-permission-research-2026-12-06.md, appendix "First-hand re-fetch".

**Options:**
- Space archiving only (documented DC behaviour).
- Also per-page archiving (Cloud-style), modelled as intended behaviour without a DC source.

**Recommendation:** space archiving only: it is the documented DC behaviour (DEC-31, DEC-32), and per-page archiving can be added later if the owner's instance has it.

## Log

- 2026-12-05c (claude-code/claude-opus-5-5): Filed at NEXT, moved to LATER the same session only because scripts/handoff_lint.py still reads the FROZEN docs/history/session-log.md for an asked: receipt on NEXT asks, while the engine writes that receipt to docs/ledger/session-log.md (raised in chat 2026-12-06). It still blocks TK-323; default if unanswered: space archiving only.
- 2026-12-08a (claude-code/claude-opus-5-5): answered on the owner's delegation, ruled by claude-code/claude-opus-5-5: DEC-39
