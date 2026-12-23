---
type: Task
id: TK-333
title: 'Bitmap engine stage 0: probe set-at-a-time lookup at tenant scale (TK-332 design)'
brief: Benchmark-only; results doc tracked same hour; judged against DEC-42
pri: NEXT
state: open
deps: []
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-13a
updated: 2026-12-22a
---

Bitmap engine stage 0: benchmark-only probe of set-at-a-time subject-bound lookup at tenant scale

Owner (DEC-43 amendment 2026-12-13): "yes let's do option 2 first". The probe from docs/tk332-bitmap-engine-design-2026-12-12.md stage 0: over the existing SetEngine state on the benchmarks/ Jira and Confluence worlds, time a subject-bound set-at-a-time evaluation of `page#can_view` / issue browse for typical, heavy, nested and ghost users, plus predicted row fetches; and the pin cost of restricting a 31,997-page subtree root. Results doc, tracked, the same hour. Judged against DEC-42 (under 0.5 s per lookup). Since the owner wants the engine built regardless (DEC-43), the design's kill bar now informs which stages (pins or not) TK-332 builds, rather than stopping it.

## Traps
- Benchmarks run alone on this shared laptop (no pytest, no other bench).
- Quote result size with every time; date every number.

## Read first
- docs/tk332-bitmap-engine-design-2026-12-12.md (stage 0, kill measurement); docs/tk314-scale-results-2026-12-06.md

## Log

- 2026-12-13a (claude-code/claude-opus-5-5): Owner 2026-12-13 (DEC-43 amendment): option 2 first; NEXT in place of TK-325 (owner pick).
- 2026-12-22a (claude-code/claude-opus-5-6): Probe benchmarks/bitmap_lookup_probe.py is built on branch tk332-bitmap-engine (uncommitted, f=0.001 only, nothing timed). An independent check passed its answers (c1/c2 full-set equality, own mutations red) but found that design section 9 kill rule cannot fire: at 1,000 users the container and pin-size limits pass whatever is measured. Corrected before the full-scale run; provisional replacement (agent call): a routine write, re-evaluation included, stays under 5 s. DEC-43 has the engine built whatever the probe says, so the rule informs pins, not go/no-go.
- 2026-12-22a (claude-code/claude-opus-5-6): Paused; no measurement exists. Probe on branch tk332-bitmap-engine: 7b431ce is the version an independent check found not ready for a full-scale run (7 problems, report probe-recheck in the evidence doc); b692714 on top holds unfinished fixes, stopped mid-edit. Next: finish the seven, re-check, run f=0.1, then 0.3, then 1.0. The 1.0 estimate is about 10 GB, possibly 12.
