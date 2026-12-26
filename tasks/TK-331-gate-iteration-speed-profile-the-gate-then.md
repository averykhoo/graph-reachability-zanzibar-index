---
type: Task
id: TK-331
title: 'Gate iteration speed: profile the gate, then tiers of gates and how often each runs'
brief: A lighter tier must never report the full gate COVERED; no floor lowered
pri: LATER
state: closed
deps: []
source: session 2026-12-12a
created: 2026-12-12
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

Gate iteration speed: tiers of gates and how often each runs

Owner (DEC-41, 2026-12-12, verbatim): "Yes let's do scale and let's also improve iteration speed, changing up the gates or running it less often or having tiers of gates might help"

The full gate took 7247 s on 2026-12-11a (two-lane, after TK-319). Scope: (1) measure where today's gate time goes, per phase and per tile, top modules/tests by wall time (the open "gate-profiling row" question from 2026-12-11a's close, folded in here); (2) propose gate tiers (e.g. a fast per-commit tier, an integration tier, the full pre-push tier) and when each is owed, building on DEC-33/DEC-34 and `scripts/gate_status.py` scoping; (3) land the tiering in `formal/verify.sh` / `gate_status.py` / CLAUDE.md without lowering any floor or letting a phase pass by skipping (sabotage each new tier). R6 triple TK-233/TK-234/TK-238 (paranoia cost) is the code-side half of the same milestone.

## Traps
- A tier that runs fewer tests must never report the full gate as covered (gate_status COVERED stays full-gate only).
- Floors MIN_CONF_ALL / MIN_TESTS_ALL have zero headroom; a tier must not change them.

## Read first
- docs/gate-runbook.md; formal/verify.sh; scripts/gate_status.py; docs/tk319-records-phase-2026-12-11.md

## Log

- 2026-12-22a (claude-code/claude-opus-5-6): Plan landed 2026-12-23: docs/tk331-gate-tiers-plan-2026-12-23.md (ACTIVE-PLAN, nothing built). Tests tiles set the length; the suite slowed after 2026-12-07 (which tests: UNVERIFIED). Recommended: a fast tier for code commits, full gate unchanged before a push, false reds fixed first (TK-337). Next action: land TK-337/338, then record per-test durations in every gate run so the integration gate is also the profile.
- 2026-12-22a (claude-code/claude-opus-5-6): Paused; only the plan exists (docs/tk331-gate-tiers-plan-2026-12-23.md). The timing build (steps 2 and 6) was not started. TK-337/338, which it had to wait for, are on local master now.
- 2026-12-26a (claude-code/cloud): Owner, 2026-12-26, verbatim: "I don't think we need a full 60 minute benchmark to tell whether postgres is fast enough, is this a correctness test? Are there really that many different things to test?" and "Any way you can speed up the gate? Get a subagent or ultracode to poke at that, iteration speed is a little slow". Measuring and design started the same day; the PostgreSQL job is being split into 4 parts (branch wt/pgsplit).
- 2026-12-26a (claude-code/cloud): Plan and its attack done (docs/tk331-gate-speed-2026-12-26.md, on wt/gatespeed, lands with the build). No test leaves the per-push gate, no floor falls. Now being built, in this order: step 5 with a memo owned by the caller, step 4 (one node lookup statement built once), step 1 (tests tiles 4 to 8, with a test that each matrix equals its /K: nothing checks that today), step 2 at 5 PostgreSQL tiles. Not now: step 3 (half a minute, flaky), 6, 7 (Lean cache, measure first). Predicted 11 to 14 min with free runners against 27 to 34 measured (REASONED).
- 2026-12-26a (claude-code/cloud): Steps 1, 2, 4 and 5 merged; checked by another agent, its two small findings closed. Now 8 tests tiles and 5 PostgreSQL tiles, 21 jobs per push. Next action: read the time of the first run on GitHub, then close. Steps 3, 6 and 7 are not built.
- 2026-12-26a (claude-code/cloud): closed: TK-331: closed, the gate takes 12m38s
  residual risk: RISK-25
