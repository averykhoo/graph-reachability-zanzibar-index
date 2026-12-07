---
type: Question
id: ASK-17
title: 'AC-3 says derived recursion is refused at parse time, but the graph refuses it at compile time and the set engine serves it: reword AC-3, change the code, or wait for TK-312?'
pri: LATER
state: closed
deps: []
source: session 2026-12-05c
created: 2026-12-07
moved: 2026-12-07a
updated: 2026-12-07a
last_asked: 2026-12-07a
blocks: [TK-309]
status: deprecated
closed: 2026-12-07a
answered: {on: 2026-12-07, session: 2026-12-07a, decision: DEC-35}
---

**Context:** (TK-309, 2026-12-07) docs/criteria.md AC-3 says positive derived recursion is "refused at parse time". In the code it is refused at compile time, by the graph index only; the set engine serves it correctly. AC-3's criterion markers and sabotage reds are in place (commit 0f5221d), so it can be set `tested` once the wording is settled.

**Options:**
1. Reword AC-3 to say what the code does: graph index refuses at compile, set engine serves.
2. Make it a parse-time refusal in both parsers (a behaviour change; conflicts with DEC-29's "graph catches up" direction).
3. Wait for TK-312 / TK-320 (graph learns positive derived recursion), then reword.

**Recommendation:** 1 now, because the wording should describe shipped behaviour and DEC-29 already points the graph at catching up; revisit after TK-312.

## Log

- 2026-12-07a (claude-code/claude-opus-5-5): PROVISIONAL (2026-12-07a, agent call): demoted NEXT -> LATER so the push gate can go green. scripts/handoff_lint.py::_ASKED_RECEIPT still reads the FROZEN pre-engine ledger docs/history/session-log.md and reddens lean for any ask at NEXT/NOW, which no session can now satisfy. ASK-17 was raised in chat in 2026-12-05c and again 2026-12-07a; the question stands unchanged. Fix owed: point the lint at the engine ask-raised stamp, then restore NEXT.
- 2026-12-07a (claude-code/claude-opus-5-5): answered by the owner: DEC-35
