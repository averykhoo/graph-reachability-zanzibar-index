---
type: Task
id: TK-343
title: Run the full gate in CI on every branch push, not only on master
pri: LATER
state: closed
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

Run the full gate in CI on every branch, so work is gated before it reaches master.

Owner, 2026-12-23 (verbatim): "Btw is the full gate a branch ci job now or is it all local? It should be on the branch maybe this should be a task to move it if it isn't yet"

Before: `.github/workflows/gate.yml` started by itself only on a push to `master` and on pull requests; any other branch needed a manual dispatch. This repo works without pull requests, so a branch was never gated on GitHub unless someone remembered.

## What
1. `gate.yml` runs on a push to any branch; a newer push to a work branch cancels its older run, never one on `master` or a tag.
2. Seen working: a push to a work branch starts the gate with no dispatch.
3. Decide with the owner, not assumed here: whether the branch gate replaces the full LOCAL gate for good (CLAUDE.md still says CI does not replace it; docs/tk331-gate-tiers-plan-2026-12-23.md owner question 2), and whether the fuzz sweep and the PostgreSQL leg (in no workflow today) should run on branches too.

## Traps
- The canary, docs and fuzz workflows still start only on `master` (fuzz and canary also by dispatch): dispatch fuzz on the branch for an algorithm change.

## Read first
- .github/workflows/gate.yml; docs/tk331-gate-tiers-plan-2026-12-23.md

## Log

- 2026-12-23a (claude-code/cloud): Item 1 landed 70ff601 and item 2 seen: pushes 70ff601 and b7f49fa to the work branch started the gate with no dispatch. Owner 2026-12-23 (DEC-44 amendments): fuzz may be skipped on a branch (it stays on master pushes), and asked for the PostgreSQL tests in the cloud: being added as a job of gate.yml on branch wt/tk343.
- 2026-12-23a (claude-code/cloud): Owner 2026-12-23 (DEC-44 amendment): "the less we can run locally the better". That settles item 3: the green branch gate on GitHub is the gate for moving master; locally only the tests of the touched modules run. CLAUDE.md and docs/gate-runbook.md get reworded on wt/tk343. Feedback for the engine filed in docs/context-engine-feedback.md.
- 2026-12-23a (claude-code/cloud): Merged: verify.sh pg (scripts/pg_leg.py derives the modules and proves the server was used) and a postgres job in gate.yml; rules reworded to DEC-44 in CLAUDE.md and docs/gate-runbook.md. Local run on PostgreSQL 16 on the merged tree: 397 passed, 4 skipped, 350 held a server connection. OWED: the job seen green on GitHub.
- 2026-12-23a (claude-code/cloud): closed: Branch gate green on 435df2a (run 51268861340, 12 of 12 jobs, the PostgreSQL job included); master fast-forwarded to it 2026-12-23 on the owner word (DEC-44).
