---
type: Task
id: TK-318
title: lookup_bitmap over caller-supplied stable id map + pg_roaringbitmap round-trip
pri: LATER
state: open
deps: [TK-315]
source: session 2026-12-03a
created: 2026-12-03
moved: 2026-12-12a
updated: 2026-12-12a
---

lookup_bitmap over a caller-supplied stable id map + pg_roaringbitmap round-trip (size M).

## What
A lookup variant returning a roaring bitmap over ids from a CALLER-supplied stable id map (the app owns the id space), with exclusions (but not) travelling with the result; plus a pg_roaringbitmap round-trip test (serialise, store, intersect in PG, read back).

## Why
Batching the app asked for (DEC-24) without reversing the "the (type,name,predicate) key is the surrogate" position: the id space stays the app's, the library accepts it. Set-engine ids are recycled int32, so library-internal ids cannot be exposed.

## Acceptance
- lookup_bitmap(ids=map) equals lookup() mapped through the map, on both backends, exclusions included; round-trip test green (PG leg opt-in, hard error under ZANZIBAR_PG_REQUIRED=1).
- Sabotage: drop exclusions, watch parity red; literal output recorded.

## Deps
F.

## Read first
docs/atlassian-integration-plan-2026-12-03.md §3 row G+H+I; src/zanzibar/setengine/setops.py; memberset.py.

## Traps
- Never isinstance-check the underlying set type (SetOps seam).

## Log

- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a: NEXT. G-3 (DEC-24 batching), parity-pinned with sabotage; dep TK-315 closed.
- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a (after DEC-41): back to LATER, PROVISIONAL. The owner set the milestone to scale + iteration speed and promoted the R6 triple; NEXT holds at most five, so this row (not in that milestone) yields its slot.
