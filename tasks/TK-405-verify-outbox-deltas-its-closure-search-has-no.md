---
type: Task
id: TK-405
title: 'verify_outbox_deltas: its closure search has no test of its own and the audit covers it'
brief: Delete the search or give it a tier and a test; with or after TK-404
pri: LATER
state: closed
deps: [TK-404]
source: session 2026-12-26a
created: 2026-12-29
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Found by the independent check of cut-over step S10 (TK-372), 2026-12-29, first-hand by the verifier.

`src/zanzibar/graphindex/invariants.py::verify_outbox_deltas` searches the closure around the pairs a write touched. With the row form gone, no test reaches that search: replacing it by the stored closure, turning off the `verify_all` branch, the missing-pair list or the `touched` worklist each left every test of the related modules green. The whole-store audit refuses planted damage first. The comparison of the outbox's claims is live (turning it off is caught).

REASONED: the audit recounts everything the search could find, so nothing gets through; the search is dead cost at the `full` tier.

Decide: delete the search, or keep it for a tier that does not run the audit and give it a test there. TK-404 (log off by default) changes the same function, so do this with or after it.

## Log

- 2026-12-26a (claude-code/cloud): closed: The closure search is deleted with the log (TK-404 step 3): over the 33 planted faults of test_tk371 the verdicts were the same with it on and off. Evidence docs/evidence/tk404-step-3-2026-12-31/.
  residual risk: none
