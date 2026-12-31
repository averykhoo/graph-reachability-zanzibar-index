---
type: Task
id: TK-340
title: Paranoia guard raised from residue to full after rebuild_index refuses every later commit
brief: Healthy commits refused; repro first; never fix by skipping the check
pri: LATER
state: closed
deps: []
source: session 2026-12-22a
created: 2026-12-23
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Paranoia guard raised from `residue` to `full` after `rebuild_index` refuses every later commit.

Found 2026-12-23 while building TK-339 (reported by its lead; UNVERIFIED by anyone else). The behaviour was there before TK-339's change. Reported cause: the guard's watermark `wm` never advances at the `residue` tier, so raising the guard to `full` makes the verifier treat old outbox rows, whose claims the rebuild made stale, as this commit's claims.

Impact as reported: an availability failure (healthy commits refused), not a wrong answer. `ZANZIBAR_PARANOIA=residue` is the recommended production setting, so raising it to `full` to investigate a live store is a plausible path.

First step: a minimal repro as a red test. Then advance or reset `wm` correctly at the raise, without letting any flip made before the raise go unchecked (TK-339 sets `verify_all` on a raise, which should cover those).

## Traps

- Do not fix it by skipping the check after a raise.

## Read first

- src/zanzibar/graphindex/invariants.py::ParanoiaGuard; .scratch/tk339/lead.md (gitignored); docs/sabotage-procedure.md

## Log

- 2026-12-28a (claude-code/claude-sonnet-5-6): Repro saved in docs/evidence/tk340-raise-repro-2026-12-23/ (p6_head.py; a second verifier saw the refusal then). 2026-12-28, tree ce72a8a, SQLite: p6_head.py prints ok, with bulk True and False. READ in src/zanzibar/graphindex/invariants.py::verify_outbox_deltas: a SNAPSHOT outbox row voids the claims below it and sets verify_all; the ParanoiaGuard docstring no longer lists this case. Looks fixed; left open, no pinning test looked for. p5_new.py no longer runs (stubs the removed _flush_outbox).
- 2026-12-26a (claude-code/cloud): closed: The guard has no watermark over log rows any more. Pinned by tests/test_tk404_changes_reported.py::test_a_guard_raised_to_full_after_a_rebuild_accepts_a_healthy_commit.
  residual risk: RISK-49
