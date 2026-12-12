---
type: Task
id: TK-332
title: "Bitmap engine: a third backend, the set engine's semantics materialized as roaring bitmaps on disk"
brief: Oracle-equal to both backends; DEC-42 lookup bar; design (fable) and measure before building
pri: LATER
state: open
deps: []
source: session 2026-12-12c
created: 2026-12-12
moved: 2026-12-12c
updated: 2026-12-12d
---

Bitmap engine: a third backend, the set engine's semantics materialized as roaring bitmaps on disk

Owner (DEC-43, 2026-12-12): "New task to build the new engine and test it out, a whole new way to do it is not bad, helps with correctness too". Goal: lookups under the DEC-42 bar (0.5 s) at tenant scale, with an independent third backend that the oracle holds equal to the set engine and the graph index.

Step 1 (in flight 2026-12-12c): a fable design pass, docs/tk332-bitmap-engine-design-2026-12-12.md (ACTIVE-PLAN). Step 2: measure the design's write and lookup costs on the benchmarks/ Jira and Confluence worlds before building. Step 3: build behind the 4-way validation matrix, ParityEngine, oracle and hypothesis campaign, with a from-scratch-recompute invariant.

## Traps
- Never isinstance-check the underlying set type (SetOps seam).
- Set-engine ids are recycled int32; stored bitmaps need stable ids (see TK-318).
- Removals without counts need recompute-from-parents; group-in-group cycles sustain themselves (recompute an SCC from its outside inputs).
- `but not` must be applied after the union over a subject's usersets, not per userset.

## Read first
- docs/decisions/DEC-43 (owner words), DEC-42 (the bar)
- docs/tk314-scale-results-2026-12-06.md (why the graph index stops at tenant scale)
- src/zanzibar/setengine/ (memberset.py, setops.py, engine.py); src/zanzibar/graphindex/processor.py

## Log

- 2026-12-12c (claude-code/claude-opus-5-5): Design step 1 LANDED (fable, owner-asked): docs/tk332-bitmap-engine-design-2026-12-12.md (ACTIVE-PLAN, all costs REASONED/UNVERIFIED). Chosen: a transposed set engine on disk (L0 = tuples as two roaring adjacency rows over never-recycled per-type ordinals; subject-bound set-at-a-time lookup; optional per-relation pins maintained by re-evaluation). Not the full-closure framing as foundation (booleans would need residue again; every write pays for every relation). Correction: group-in-group data cycles are refused at admission (SetEngine::_would_cycle, cited tests exist). Next action: stage 0, a benchmark-only probe; KILL if Confluence f=1.0 typical-user can_view lookup > 0.5 s AND pinning makes a 31,997-page subtree restrict rewrite > ~20,000 containers. Owner call: is a constant-time per-user bitmap a requirement or a means?
- 2026-12-12d (claude-code/claude-opus-5-5): DEC-43 amended (owner, 2026-12-12d): a roaring bitmap per subject/entity is a REQUIRED output (search filtering, pushing into SQL); constant time not stated, bar stays DEC-42. Bloom/xor filters considered in chat and not recommended (cannot enumerate, page, intersect or go into SQL; build cost is the same membership computation).
