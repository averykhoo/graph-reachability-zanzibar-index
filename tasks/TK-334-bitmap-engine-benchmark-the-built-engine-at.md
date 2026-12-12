---
type: Task
id: TK-334
title: 'Bitmap engine: benchmark the built engine at tenant scale vs DEC-42 and both backends'
brief: Benchmarks run alone; date every number; quote result size with every time
pri: LATER
state: open
deps: [TK-332]
source: session 2026-12-13a
created: 2026-12-13
moved: 2026-12-13a
updated: 2026-12-13a
---

Bitmap engine: benchmark the built engine at tenant scale against DEC-42 and both existing backends

Owner (DEC-43 amendment 2026-12-13): "building and benchmarking that should be one or two tasks on the board". Run the Atlassian scale bench (Jira and Confluence, up to f=1.0) on the TK-332 engine: lookup and lookup_bitmap latency per subject with result sizes, check p50, write cost (including big-group and subtree-restrict writes), storage size; compare against the set engine and graph index cells in docs/tk314-scale-results-2026-12-06.md; verdict against DEC-42 (under 0.5 s per lookup).

## Traps
- Benchmarks run alone; date every number; quote result size with every time.

## Read first
- docs/tk332-bitmap-engine-design-2026-12-12.md; docs/tk314-scale-results-2026-12-06.md; benchmarks/atlassian_scale_bench.py

## Log
