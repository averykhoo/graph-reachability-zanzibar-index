---
type: Task
id: TK-314
title: 'Scale fixture + benchmark: 1k users, ~1M issues, ~300k restricted pages'
pri: NEXT
state: open
deps: [TK-311]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-03a
updated: 2026-12-03a
---

Scale fixture + benchmark: 1k users, nested groups, ~1M issues, ~300k restricted pages (size L).

## What
Generate the app-scale dataset (1k users, nested groups, ~1M Jira issues, ~300k restricted Confluence pages) from row B's schemas and measure on both backends: check, lookup, write latency, cold rebuild, bulk build (build_index bulk). Tracked benchmark under benchmarks/ with dated results.

## Why
DEC-24 names scalability. This is the motivating measurement the perf rows (TK-228, TK-230, TK-231, TK-159, TK-266) and TK-34 are fenced behind (docs/perf-next-round.md reopening rule).

## Acceptance
- Reproducible generator + benchmark script; results table in a tracked doc, date-stamped, with provenance (first-hand READ).
- Instrument controlled (a known-slow variant shows slower) before the numbers are believed.

## Deps
B (schemas).

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row D, §6; docs/perf-next-round.md; benchmarks/.

## Traps
- ~1M rows memory wall (TK-28, TK-159). Keep paranoia=False in benchmarks.

## Log
