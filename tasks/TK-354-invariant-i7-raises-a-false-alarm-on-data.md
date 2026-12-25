---
type: Task
id: TK-354
title: Invariant I7 raises a false alarm on data cycles with residues (SQLite, paranoia full)
brief: The I7 check alarms on SQLite for a data cycle with residues, with right answers
pri: LATER
state: open
deps: []
source: session 2026-12-23a
created: 2026-12-25
moved: 2026-12-23a
updated: 2026-12-23a
---

## What
- Under paranoia `full` on SQLite, a store with a data cycle whose members carry residues can fail the invariant check I7 although every answer is right. 7 of 20 seeds, with both constructors (the incremental one and the bulk one), so it is older than the streaming builder that found it. RUN by the builder's agent, not yet reproduced by a second one.
- Repro: `docs/evidence/i7-false-alarm-2026-12-25/repro.py` (needs tests/test_tk28_streaming_build.py, which is on branch wt/stream until that merges).
- To do: decide whether the check or the stored row is wrong, before calling it a false alarm for good; then fix that side and add a directed test.
