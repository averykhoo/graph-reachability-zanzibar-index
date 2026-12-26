---
type: Task
id: TK-332
title: "Bitmap engine: a third backend, the set engine's semantics materialized as roaring bitmaps on disk"
brief: Oracle-equal to both backends; DEC-42 lookup bar; design (fable) and measure before building
pri: LATER
state: open
deps: [TK-333]
source: session 2026-12-12c
created: 2026-12-12
moved: 2026-12-12c
updated: 2026-12-26a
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
- 2026-12-12e (claude-code/claude-opus-5-5): Owner alternative (DEC-43 amendment 2026-12-12e): graph index as is + per-subject filter built on demand, cached in the DB, invalidated directly on update. Assessment in chat: the cache+invalidate logic is small on the graph (every closure flip already writes an outbox row naming the pair, graphindex/outbox.py), and a roaring cache beats an XOR one (same build cost, enumerable, SQL-pushable); but it inherits the graph build/write wall at tenant scale (docs/tk314-scale-results-2026-12-06.md: ~1-2k of 1M issues with 1,000 users). Usable as a stepping stone where the graph builds; it is TK-332 stage 5 (pins) on the graph backend.
- 2026-12-22a (claude-code/claude-opus-5-6): Started 2026-12-22a on the owner word (DEC-43 amendment 2026-12-22): design stages 1-2 as a prototype on branch tk332-bitmap-engine (worktree .scratch/wt-tk332), by workflow, with the TK-333 probe script built beside it. Provisional calls: admission delegated to the set engine, ordinals library-allocated and never reused, portable roaring bytes in a plain binary column, no pins. Tenant-scale timing is NOT part of this run: it needs an idle laptop.
- 2026-12-22a (claude-code/claude-opus-5-6): Paused; prototype on branch tk332-bitmap-engine (WIP commits, not merged, not gated). The attack on answers found no wrong answer in 5,100 fuzz cases; the attack on state found 9 problems, all reported fixed by the builder (rollback, stale reopen, store filters unpinned). The independent final check was stopped part way: storage 90 and evaluator 14 tests passed, parity, test_matrix and its own fuzz did not finish. Nothing timed. Reports: docs/evidence/tk332-333-agent-reports-2026-12-23.md there. Next: finish that check, then merge master in, move the pin in test_tk122_table_namespace.py from 10 to 14 tables, raise the floor and gate.
- 2026-12-23a (claude-code/cloud): The interrupted independent check was redone in full on the handoff tree. Answers clean: 3,180 own fuzz cases against the oracle with 0 wrong, all 9 earlier findings fixed, storage 90 / evaluator 14 / parity 49 / matrix 17 green (SQLite). NOT merged: one stale ALLOW, because Store-owned ids are refused only in the constructor (a Store that takes the id later is not noticed); five parts of earlier fixes had no guarding test. Being fixed on wt/tk332: ownership probed per transaction on reads, writes and rebuild (agent call, PROVISIONAL). Evidence on that branch: docs/evidence/tk332-check-2026-12-23/.
- 2026-12-23a (claude-code/cloud): Prototype (design stages 1 and 2) merged into claude/zealous-cray-qr926i after an independent PASS at ac3dc0b: ownership is probed once per transaction on every read, write and rebuild (2,210 takeover calls each on SQLite and PostgreSQL 16, 1,000 more fuzz seeds with 1,347 takeovers, no wrong bitmap answer), every formerly unguarded fix part has a test seen red, 14 tables pinned (a Store user still gets ten). Declared limit, pinned: a plain SetEngine writing while a BitmapEngine is live leaves a stale ALLOW until reopen; closing it needs a per-store version bumped in setengine/engine.py. Minor, open: a claim rolled back in the same transaction as a refused add keeps refusing later adds, and _refuse_store_owned's docstring says otherwise. OWED: full gate at integration. No timing exists.
- 2026-12-23a (claude-code/cloud): Owner idea 2026-12-23, for the ordinal allocator (REASONED, not run): reserve id ranges per project or space so that object bitmaps compress into runs, and let rebuild() re-allot ids in that grouping. Details and rules on TK-345. The base (L0) needs no counts; only the graph index does.
- 2026-12-23a (claude-code/cloud): Owner 2026-12-23: finish the roaring engine and index after 0.1.4 is pushed (DEC-43 amendment 2026-12-23). Design round started by workflow, read-only.
- 2026-12-23a (claude-code/cloud): Design finished for the engine and the index, attacked by two other agents (24 findings, 10 of them on stale or wrong answers or on tests that would prove nothing), all reconciled. Order, ownership and measurements: docs/roaring-build-plan-2026-12-23.md. Nothing built. Builds start after 0.1.4 is pushed (TK-347). Next: S1 and C1, the TK-333 probe at f=1.0 on the idle machine, then S2.
- 2026-12-23a (claude-code/cloud): Stages S1, S2 and E1 are built, each passed by another agent, merged and pushed on the work branch (ba838c8). E2 (object side) and E3 (admission) are being built now. Order and results: docs/roaring-build-plan-2026-12-23.md, dated updates at the top. Next: merge E2 and E3, then E4 (front door).
- 2026-12-23a (claude-code/cloud): E4 (BitmapStore, store/bitmap.py) built, PASS from two checkers after one fix round, merged. Next: M-P probe at f=1.0 (TK-333) on the idle machine, then E5 to E9. What E6 and D1 owe: docs/roaring-build-plan-2026-12-23.md, top update.
- 2026-12-26a (claude-code/cloud): b216f3d: TK-332: prototype merged, progress recorded
- 2026-12-26a (claude-code/cloud): bd76037: TK-332: no internal ids or repo paths in the public docstrings (branch gate, tests tile 3)
- 2026-12-26a (claude-code/cloud): 4bc1260: TK-345, TK-332: id ranges and rebuild-as-defrag noted
