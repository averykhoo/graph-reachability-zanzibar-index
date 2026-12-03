---
type: Task
id: TK-315
title: 'Batch check API: check_many with token semantics, parity-pinned'
pri: LATER
state: open
deps: []
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-03a
updated: 2026-12-03a
---

Batch check API: check_many with token semantics, parity-pinned (size S-M).

## What
check_many(requests, token=...) on SetEngine/Store/graph index: one freshness token for the batch, same stall/fallback behaviour as check. Parity-pinned against N single checks on both backends.

## Why
"Batching features" (DEC-24). No deps; promote to NEXT when a slot drains.

## Acceptance
- check_many(batch) == [check(x) for x in batch] on both backends under ParityEngine, tokened and untokened, incl. stalled-index fallback.
- Sabotage: break ordering/one element, watch parity red; literal output recorded.

## Deps
None.

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row F; src/zanzibar/store/ (Store.check, token handling).

## Traps
- Foreign-token refusal (TK-166) must hold per batch.

## Log
