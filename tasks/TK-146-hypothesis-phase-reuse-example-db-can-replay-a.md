---
type: Task
id: TK-146
aliases: [TK146]
title: hypothesis Phase.reuse / example DB can replay a stored failure and fake a sabotage catch
brief: ci profiles keep Phase.reuse and the .hypothesis DB; a sabotage run can pass on a replay
pri: NOW
state: closed
size: S
deps: []
related: [TK142]
parent:
labels: []
source: docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md
source_hash:
created: 2026-10-14
taskpy_moved: '2026-10-14'
taskpy_updated: '2026-10-14'
moved: 2026-12-05c
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
---

Residual of TK142 (challenge C3, `docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md`), not closed by the TK142 build (worktree-wf_9a094007-20b-11 @69080d4 changed no hypothesis profile).

Hypothesis REPLAYS stored failures, so a sabotage run can fake a catch. READ 2026-10-14: the `ci` profiles in `tests/test_lookup_hypothesis.py` and `tests/test_hypothesis.py` include `Phase.reuse`, and no profile sets `database=None`. The challenge's G1 run saved a failing machine example under `.hypothesis/` (gitignored); a later sabotage of the same machine replays it and reads as a deterministic catch. That is an assurance step that can pass for the wrong reason, the house failure mode, applied to the sabotage instrument rather than the subject.

Options (REASONED, not measured): (a) a mechanical refusal or switch for sabotage runs, e.g. an env-driven profile (`HYPOTHESIS_PROFILE=sabotage`) with `database=None` and no `Phase.reuse`, named in `docs/sabotage-procedure.md`; (b) drop `Phase.reuse` from `ci` (cost: a real local failure no longer replays first); (c) at minimum, a dated line in `docs/sabotage-procedure.md` saying to run hypothesis tests under a mutant with `database=None` or to record that a replay was possible.

Done when: a sabotage run of a hypothesis test cannot be satisfied by a replayed example without that being visible, demonstrated by a run that would have replayed (stored failure present) and did not.

## Traps

- HYPOTHESIS_SEED does nothing (tests/conftest.py refuses it); only --hypothesis-seed=N.
- CI (`.github/workflows/`) also runs these profiles; a profile change reaches CI too.

## Read first

- `docs/tk142-lookup-oracle-exclusion-gap-2026-10-14.md` (Corrections, C3).
- `docs/sabotage-procedure.md`.
- `tests/test_lookup_hypothesis.py` (register_profile).

## Log

- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a: LATER -> NEXT. HONEST: the hypothesis example DB can make a sabotage run fake a catch (the house failure mode, on the instrument). Ranked ahead of TK-148 and TK-145 because their sabotage measurements are only trustworthy once this is fixed.
- 2026-11-22a (claude-code/claude-opus-5-5): PROVISIONAL (agent, 2026-11-22a): NEXT -> NOW as the top of NEXT, because TK-275 closed and the gate (handoff_lint: exactly one NOW) went red with NOW empty. A placeholder pick, cheap to undo: the owner may re-pick NOW from NEXT (TK-148, TK-288, TK-303, TK-304).
- 2026-12-05c (claude-code/claude-opus-5-5): closed: sabotage profile (no example DB, no reuse phase) landed in a28a396; ci/deep unchanged
  residual risk: RISK-11
