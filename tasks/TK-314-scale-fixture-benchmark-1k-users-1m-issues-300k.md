---
type: Task
id: TK-314
title: 'Scale fixture + benchmark: 1k users, ~1M issues, ~300k restricted pages'
pri: NOW
state: closed
deps: [TK-311]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-05c
updated: 2026-12-05c
status: deprecated
closed: 2026-12-05c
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

- 2026-12-05b (claude-code/claude-opus-5-5): 2026-12-05b coordinator (from owner discussion on whether indexing pays off outside Google-scale global graphs): TK-314 must measure LOOKUPS (list objects a user can see, e.g. search/list views over ~1M issues and ~300k restricted pages) as well as checks, on a DEEP restricted page tree (nested intersecting view restrictions) plus nested directory groups, for both backends. The question it answers: does the set engine hold up at an Atlassian-tenant scale, or is the precomputed closure needed? Owner hypothesis: indexing only wins at global-graph scale (Drive), not for per-tenant multitenant graphs.
- 2026-12-05c (claude-code/claude-opus-5-5): DEC-31 (owner 2026-12-06): Atlassian suite is fully on-prem -> Data Center. Nested groups are therefore the native shape, not a DC-sourced stress extra; TK-323 brings the fixtures to DC after this row.
- 2026-12-05c (claude-code/claude-opus-5-5): closed: Scale fixture + benchmark landed (841a6ae); results docs/tk314-scale-results-2026-12-06.md (FROZEN). Checks flat with scale on the set engine; lookups do not scale (remedy open); graph refuses Confluence until TK-312.
  residual risk: RISK-5, RISK-6, RISK-7
