---
type: Task
id: TK-386
title: Store.lookup filtered by type and relation reads only what it answers
brief: 'The public what-can-X-see with names: 104 s and 6 GB on full Jira, though the fast read exists'
pri: LATER
state: closed
deps: [TK-381]
source: session 2026-12-26a
created: 2026-12-27
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

`Store.lookup(user, object_type=, relation=)` is the call an application makes for "which tickets can Alice view", with names. It runs the whole unfiltered lookup, then `WildcardIndex.filter_result` loads every reached node. MEASURED 2026-12-27 by the check of TK-381, full Jira, set form, `u121` (2,923,591 reached): 104 s, 5,980 MB. The filtered reads of TK-381 (`WildcardIndex._forward_ids`, 3.6 s and 109 MB for the same question with names) are reached only through `lookup_bitmap`.

Send a lookup with both filters down that path, with markers, exclusions and implicit keys unchanged, and answer the names in the same read. Then `lookup_reverse` with filters: look whether it has the same waste. The benchmark asks this public call.

## Traps
- Node ids go stale between statements: `StaleLookupIds` today is loud; keep it so.
- A leaf family is storage, never an answer (`_forward_ids`'s leaf test).
- Same functions as TK-356; one builder, in sequence.

## Read first
- docs/tk381-see-all-reads-2026-12-27.md; docs/evidence/tk381-check-2026-12-27.md, finding 3; docs/tk156-lookup-filter-2026-10-19.md

## Log

- 2026-12-26a (claude-code/cloud): closed: a filtered lookup reads only the kind it was asked for: one person, all tickets on full Jira, 144 s and 6.7 GB before, 9.4 s and 226 MB now, names included
  residual risk: RISK-36
- 2026-12-26a (claude-code/cloud): CI green on c9236d1, 21 of 21 jobs.
