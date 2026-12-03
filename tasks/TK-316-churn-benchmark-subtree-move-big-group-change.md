---
type: Task
id: TK-316
title: 'Churn benchmark: subtree move, big-group change, restriction toggle near root'
pri: LATER
state: open
deps: [TK-314, TK-312]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-03a
updated: 2026-12-03a
---

Churn benchmark: subtree move, big-group membership change, restriction toggle near root (size M).

## What
Benchmark write cost on the app's real churn, on row D's dataset, for both Confluence encodings (every-level intersection and perm_parent split): subtree move, big-group membership change, restriction toggle near the root.

## Why
Measures what A's over-delete + re-derive revoke strategy costs; decides whether A needs counting/DRed refinement (plan §4 "Revokes").

## Acceptance
- Dated results table in a tracked doc; verdict on whether counting is needed; instrument control as in D.

## Deps
D, A (the every-level encoding on the graph side needs A; the perm_parent encoding and set-engine side can run earlier).

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row E, §4.

## Traps
- Do not report a graph number for the recursive encoding before A lands.

## Log
