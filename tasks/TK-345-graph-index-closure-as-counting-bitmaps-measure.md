---
type: Task
id: TK-345
title: 'Graph index closure as counting bitmaps: measure rows and bytes per write'
pri: LATER
state: closed
deps: []
source: session 2026-12-23a
created: 2026-12-23
moved: 2026-12-23a
updated: 2026-12-23a
status: deprecated
closed: 2026-12-23a
---

Would the graph index scale further if its path counts lived in roaring bitmaps instead of one row per link?

Owner, 2026-12-23 (verbatim): "Is there any data type like a roaring bit counter not a bit map? Does that idea make sense to you, like I want the count not existence for each item"; then, to filing this with a small measurement: "Okay yeah and if we have to implement out own anyway then let's see if there's a better ordering than all the bits for each entity sequentially, iirc run length encoding is part of how it works and maybe ordering the underlying bitmaps by msb then entity might work better"

## Known (RUN 2026-12-23, in memory, synthetic, one machine: docs/evidence/tk345-count-bitmap-layouts-2026-12-23.py)
- A count per entity can be kept as one bitmap per binary digit (a bit-sliced index); add and subtract to a whole set are a few bitmap operations, equal to a plain counter over 2,000 random steps.
- Layout, KB for 334k entities (interleaved = entity then bit / sliced = bit then entity / exist+extra = "count > 0" bitmap plus sliced count - 1): grouped ids, count per project 710 / 7.9 / 8.4; grouped ids, varying counts 719 / 231 / 129; scattered ids 721 / 248 / 255; counts 1 to 1000 3302 / 1286 / 1418. Interleaved loses everywhere.
- Lean: exist+extra. About as small or smaller, and "has any path" is one stored bitmap, which is what check and lookup read.

## What to measure (step 1, no product change)
1. On benchmarks/atlassian_scale_gen.py worlds, per write kind of tk314 table 3.3: closure rows touched today against (subject, 65,536-id block) blobs and bytes rewritten.
2. The real distribution of path counts and of id clustering: does allotting ids by project give runs?
3. Go / no-go: worth it only if routine writes at tenant scale become affordable; compare with TK-333's result for whole-set lookup first.

## Traps
- It does not shrink the reach of a write: the closure is still updated in advance, only in blobs. `but not` still needs the derived predicates and residues.
- A closure add multiplies ancestor by descendant counts (`src/zanzibar/graphindex/core.py::ReachabilityIndex._add_direct_edge_unsafe_impl`), so shift-and-add per slice, not only +1.
- The Lean model is of ref-counted rows; whether the proofs carry over because the counts are equal is REASONED only. docs/tk332-bitmap-engine-design-2026-12-12.md section 3 rejected COUNT-FREE bitmaps here; this is the counted form it did not weigh.
- A blob is up to 8 KB and two writers can meet in one: the per-store lock already serializes writers, but PostgreSQL row churn is unmeasured.

## Log

- 2026-12-23a (claude-code/cloud): Id layout, discussed with the owner 2026-12-23 (verbatim: "So we need IP addresses and defrag"). All REASONED, nothing run. (1) Reserve an aligned power-of-two id range per grouping object (project, space), sized to it, another range when full; the range is a HINT only, no answer depends on it. (2) No renumbering in place; defrag is a full rebuild with a new ordinal generation (BitmapEngine.rebuild() already re-allots ids, without grouping), added only if measured decay is worth it. (3) Never reuse an id within a generation: a leftover bit would grant access to the new entity. (4) One bitmap per count digit, separate rows per block. Also to measure in step 1: space lost to scattering as documents move and ranges spill. Split: counts are for the graph index (this task); the id ranges and the rebuild serve the roaring engine too (TK-332).
- 2026-12-23a (claude-code/cloud): Owner 2026-12-23: finish the roaring engine and index after 0.1.4 is pushed (DEC-43 amendment 2026-12-23). Design round started by workflow, read-only.
- 2026-12-23a (claude-code/cloud): Design finished for the engine and the index, attacked by two other agents (24 findings, 10 of them on stale or wrong answers or on tests that would prove nothing), all reconciled. Order, ownership and measurements: docs/roaring-build-plan-2026-12-23.md. Nothing built. Builds start after 0.1.4 is pushed (TK-347). Next: S1 and C1, the TK-333 probe at f=1.0 on the idle machine, then S2.
- 2026-12-23a (claude-code/cloud): closed: NO-GO, measured by stage C1 (docs/tk345-closure-blobs-2026-12-23.md): the best routine write packs 2.83 closure rows per blob where 10 were needed, changed bytes and statements outside the closure fail too. Nothing from I-plan section 4.3 is built.
