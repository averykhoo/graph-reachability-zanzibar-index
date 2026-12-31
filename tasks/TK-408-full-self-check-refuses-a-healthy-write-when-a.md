---
type: Task
id: TK-408
title: Full self-check refuses a healthy write when a savepoint sits between it and its cascade
brief: False alarm at the full and fixpoint tiers only; fails closed; older than TK-404
pri: LATER
state: open
deps: []
source: session 2026-12-26a
created: 2026-12-31
moved: 2026-12-26a
updated: 2026-12-26a
---

Found by the independent check of TK-404 step 3, 2026-12-31, first-hand by the verifier; the same at `339ef32`, so older than the log's removal.

With `paranoia` at `full` or `fixpoint`, a healthy write can be refused with "pair sets: zanzibar_residue_by_subject_v2 keeps rows for dead node ids" when a savepoint opens or is released between a write and its cascade. Fuzz seeds 20278 and 21113 of the verifier's bare fuzz show it. It fails closed: no wrong answer, and no effect at `off` or `residue`.

REASONED, not checked: the audit runs at a flush inside the write, before the cascade has removed the residue of a node the write deleted.

Next action: a small failing test with one savepoint between the write and `run_cascade`, then make that check wait for the cascade as the other derived-state checks do.
