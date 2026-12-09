# TK-324: fast citation lint and engine-based ask receipts (2026-12-08)

FROZEN 2026-12-10 (session 2026-12-09b): TK-324 closed; below, the plan as it stood

**ACTIVE-PLAN, opened 2026-12-08.** Row: `context-engine task show TK-324`; decision: DEC-36.
Labels: READ = first-hand, REASONED = inferred, UNVERIFIED = not run.

## What landed (READ, this session)
- `scripts/handoff_lint.py::check_task_citations` (appended to `CHECKS`, 15 checks): every
  `TK<n>` / `TK-<n>` token in `.py/.md/.lean/.txt` outside `tasks/` must be in
  `_tree_ids()` (engine record frontmatter ids and aliases plus `tasks/retired-ids.txt`;
  never filenames). The run-together form is therefore legal only as an alias of a record.
  `MIN_CITATION_FILES` is the blind-scan control.
- `check_session_receipt` now reads the `asked:` receipt from `ENGINE_LEDGER`
  (`docs/ledger/session-log.md`, newest entry of any kind, which is where `ask raised`
  stamps it), not the FROZEN `ROOT_LEDGER`. The lint and read receipts still read the
  frozen ledger (REASONED: out of this row's scope).
- Tests: `tests/test_handoff_lint_citations.py` (new, 10 cases); `tests/test_handoff_lint_b_prime.py`
  asked-receipt cases now write the engine ledger via `_write_asked_ledger`, and the CHECKS
  position pin gained index 14.
- `tests/test_tasktool.py::test_shipped_config_is_measured_not_an_example` is untouched and stays the backstop.

## Measurements (READ)
- First run of the hyphenated scan found 3 unresolvable spelled examples (sabotage records
  in a frozen review doc, one test docstring, one test fixture id). They were rewritten to
  DESCRIBE the id (frozen doc edited minimally, text only). No live citation was wrong.

## Sabotage (READ, 2026-12-08)
Copy of scripts/tasks/docs with `docs/zz-sabotage.md` holding a run-together token (prefix plus five digits):
`FAIL: task citations: <token> (first seen in docs/zz-sabotage.md) resolves to no task. ...`, rc=1;
file removed: check returned no failures.

## Still owed
Coordinator: run the full gate (`lean` and tiles); nothing committed by this agent.

## Fix round 1 (2026-12-08, first-hand READ unless marked)
Applied all verifier fixes: `handoff_lint.py::_CITATION` is now `\bTK-?\d+\b` (hyphen-adjacent
tokens seen); planted test `test_a_token_with_a_hyphenated_suffix_is_red` (sabotage: old regex
back -> that test alone fails, 1 failed 11 passed; restored 12 passed); b_prime docstring
restored to the 2026-09-27 literal `docs/history/...` plus a dated note; FROZEN
`docs/tk123-api-review-2026-10-14.md` got a dated correction at the top; open-stub bullet test
added (`test_the_open_stub_bullet_ask_raised_writes_is_read`); citations docstring now says
4 tests failed, observed by the round-1 verifier. Tests: citations + b_prime + tk123 = 92
passed, `handoff_lint` clean (15 checks). Follow-up (not blocking) recorded on the row: newest-
entry-of-any-kind read vs a concurrent open stub; `ASK-3 and ASK-5` red here.

## Fix round 2 (2026-12-08, first-hand READ)

Verifier gap: dropping `.py` from `handoff_lint.CITATION_EXTS` left the tests green. Fix in
`tests/test_handoff_lint_citations.py`: `test_citation_exts_are_pinned` (tuple equals
`('.py', '.md', '.lean', '.txt')`) and `test_a_planted_token_is_seen_in_every_scanned_extension`
(a literal ext list x run-together/hyphenated token). Sabotage observed: `CITATION_EXTS =
('.md', '.lean', '.txt')` gave `3 failed, 18 passed` (the pin and both `.py` planted cases);
restored, `21 passed`, rc=0. The ext list in the test is a literal, not read from the module,
so a mutated tuple cannot shrink the test with it.
