---
type: Task
id: TK-327
title: 'Close the 2026-12-10a advisories: pin that TK-228 lookup actually consults the shared memo; fix TK-315 check_many docstring overstatement'
pri: NEXT
state: open
deps: []
source: session 2026-12-11a
created: 2026-12-11
moved: 2026-12-11a
updated: 2026-12-11a
---

Close the 2026-12-10a advisories: pin that TK-228 lookup actually consults the shared memo; fix TK-315 check_many docstring overstatement.

## Traps

- none yet

## Read first

- none yet

## Log

- 2026-12-11a (claude-code/claude-opus-5-5): Owner, 2026-12-11, verbatim: "When you're ready send out subagents to clean up the minor gaps you mentioned". The gaps: (1) TK-228 verifier sabotage D (_check_eval.sat never reads shared.memo) left tests/test_tk228_lookup_shared_memo.py green, so losing the speed-up passes the gate; (2) TK-315 docstring "Every request is shape-checked before any is answered" overstates.
