---
type: Task
id: TK-333
title: 'Bitmap engine stage 0: probe set-at-a-time lookup at tenant scale (TK-332 design)'
brief: Benchmark-only; results doc tracked same hour; judged against DEC-42
pri: NEXT
state: closed
deps: []
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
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
- 2026-12-23a (claude-code/cloud): Probe ready and on claude/zealous-cray-qr926i without the engine prototype (it does not import it). The seven recheck problems and the six gaps of a second recheck are closed (82fdb39, 480843e on wt/tk333); independent verifier READY (12 of 12 own mutations red, decision rules matched its reference on 200,000 inputs). After the merge with the TK-325 benchmark: c1-c10 green at f=0.001 in both worlds. Shakedown f=0.1: docs/tk333-probe-2026-12-23.md section 2. NO time measured yet. NEXT: f=0.3 then f=1.0 with the section 3 command on an idle Linux machine (about 11 GB + 1 GB floor; Windows has no load average, so no verdicts there). Agent calls, PROVISIONAL: load limit 1.5, write limit 5 s.
- 2026-12-23a (claude-code/cloud): closed: Probe ran at f=0.3 and f=1.0 (docs/tk333-probe-2026-12-23.md, top). Predicted bitmap lookup on SQLite: Jira 0.02 to 0.04 s, Confluence typical 0.16 to 0.24 s, worst subject 0.52 s; DEC-42 asks 0.5 s. No pins now; TK-334 measures the built engine.
  residual risk: none
