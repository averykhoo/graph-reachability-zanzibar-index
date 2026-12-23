---
type: Task
id: TK-340
title: Paranoia guard raised from residue to full after rebuild_index refuses every later commit
brief: Healthy commits refused; repro first; never fix by skipping the check
pri: LATER
state: open
deps: []
source: session 2026-12-22a
created: 2026-12-23
moved: 2026-12-22a
updated: 2026-12-22a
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
