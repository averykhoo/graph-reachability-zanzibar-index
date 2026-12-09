---
type: Task
id: TK-324
title: 'handoff_lint: fast citation-format check (TK-n resolves) and engine-based ask receipts'
brief: Describe a bad token, never spell one; keep test_tasktool as backstop; sabotage the lint red first
pri: NOW
state: closed
deps: []
source: session 2026-12-07a
created: 2026-12-07
moved: 2026-12-08b
updated: 2026-12-08b
status: deprecated
closed: 2026-12-08b
---

Move the citation-format check into a fast lint (DEC-36): every task-id-shaped token outside `tasks/` must be written `TK-n` and resolve to a known task, checked by `scripts/handoff_lint.py` so it runs in `verify.sh lean` (about a minute in), by hand before a commit that writes prose or ledger text, and at the clean close. Today the check lives only in `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example`, which runs in `tests-tile:2/4`; keep it there as the backstop.

Also owed in the same script: `_ASKED_RECEIPT` still reads the FROZEN `docs/history/session-log.md`, so any ask at NEXT/NOW reddens `lean` (ASK-15, ASK-17 were demoted to dodge it). Point it at the engine's ask-raised stamp.

Done when: a planted run-together id in a tracked `.md` turns `handoff_lint` red (sabotage seen, literal output in the docstring/commit), the frozen-ledger receipt check reads the engine's state, `test_tasktool` still passes, gate green.

## Traps
- A sabotage record must DESCRIBE an unresolvable token, never spell one: a spelled token reddens the pin forever (it happened twice on 2026-12-07a, ledger and DEC-36).
- The known-id set must include engine ids (`TK-n`) and the legacy task.py ids and aliases; build it from the engine, not filenames.

## Read first
- `scripts/handoff_lint.py` (`_ASKED_RECEIPT`)
- `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example`
- `docs/context-engine-feedback.md` (2026-12-06 frozen-ledger entry; 2026-12-07 id-format entry)

## Log

- 2026-12-08b (claude-code/claude-sonnet-5-5): Round-1 fix follow-up (not blocking): check_session_receipt reads the newest ledger entry of any kind, so a concurrent session newer open stub reddens lean for a session that already ran ask raised (verifier probe: red). Reading each ask last_asked avoids it. Also, "ASK-3 and ASK-5", which the engine ledger.py::asked_ids accepts, is red here.
- 2026-12-08b (claude-code/claude-sonnet-5-5): Plan: docs/tk324-citation-lint-2026-12-08.md; verify (SOUND): docs/tk-324-verify-2026-12-08.md. LANDED eca2366 (handoff_lint check_task_citations, engine-ledger asked receipt, 21 citation tests, sabotage seen red). BUILDS: 5 handoff_lint/tasktool/tk123 modules 239 passed. RED (not TK-324): test_tk123 runtime_strings (TK-312 processor.py _audit_scc) and handoff_lint on TK-312 plan doc line 198. Follow-ups in log (newest-open-stub receipt; "ASK-3 and ASK-5") still open. next: full gate (coordinator).
- 2026-12-08b (claude-code/claude-opus-5-5): closed: fast citation-format lint + engine-based ask receipts in handoff_lint (eca2366); verifier SOUND; full ten-phase gate COVERED on f039484 (2026-12-09)
  residual risk: none
