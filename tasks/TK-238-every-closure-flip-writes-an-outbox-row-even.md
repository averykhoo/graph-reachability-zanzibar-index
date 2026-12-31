---
type: Task
id: TK-238
aliases: [R6-16]
title: every closure flip writes an outbox row even with no boolean consumer (1.00 row/edge)
brief: CO-DESIGN TRIPLE with R6-7 + R6-8, ~16 symbols over 3 modules; may SIMPLIFY the Lean model
pri: NEXT
state: closed
size: L
deps: []
related: [R6-7, R6-8]
parent: R6
labels: [perf]
source: docs/perf-round6-audit-2026-08.md
source_hash:
created: 2026-08-15
taskpy_moved: 2026-09-22b
taskpy_updated: 2026-09-22b
moved: 2026-12-26a
updated: 2026-12-26a
status: deprecated
closed: 2026-12-26a
---

`src/zanzibar/graphindex/core.py::ReachabilityIndex._add_db_edges_unsafe`

**Measured (2026-08-17 motivating-measurement pass):** exactly **1.00 outbox row per closure edge** on a schema with **no derived relations** (14,868 rows, nothing consumes them, manual prune only). The biggest combined space+write win in the round.

**Verdict: MOTIVATED — still to land.** Position **7 of 10** in the audit’s recommended order (`R6-6 → R6-11 → R6-5 → R6-4 → R6-9 → R6-18 → R6-16 → R6-7 → R6-8 → R6-1`). That order is a RECOMMENDATION and is deliberately NOT encoded as `deps`; neither is `R6-16`’s co-design requirement, which is simultaneity rather than precedence and lives in the traps of `R6-16`/`R6-7`/`R6-8`. **No row in this round has `deps`.**

## Traps

⚠ **Read your id’s entry in [`perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) — INCLUDING its verifier corrections — and that file’s §"Traps the numbers do not carry", before taking this id.** The audit’s own rule: *do not implement from titles alone*. Eighteen findings survived adversarial verification with **0 refuted**, but several impacts were downgraded, several fix sketches were corrected, and one fix was refuted outright while its finding stood.

⚠ **`R6-16` MUST be co-designed with `R6-7`/`R6-8`, never separately — and it is the round’s most dangerous fix.** Paranoia FULL uses the outbox as its worklist on **ALL** schemas, so gating emission without gating that consumer silently blinds the checker: an assurance step that fails by PASSING, which is this repo’s named house failure mode. **Take all three in one session, or take none of them.**

⚠ **`deps` is EMPTY here on purpose, and that is not a downgrade of the trap above.** This row carried `deps: [R6-7, R6-8]` until 2026-08-21. Co-design is a SIMULTANEITY constraint; `deps` is PRECEDENCE — `task.py ready` lists a task once its deps are *closed*. The encoding therefore said the opposite of the audit twice over: it hid the round’s biggest combined space+write win from `ready` until two items the audit’s own land order puts AFTER it (positions 8 and 9, against this one at 7) were finished, while still leaving `R6-7`/`R6-8` takeable alone — which is exactly the "never separately" the trap forbids. **Corrected 2026-08-24b: this trap used to end "the vocabulary has no mutual edge (lint rejects the cycle)", and that was wrong.** `deps` rejects cycles; `related` does not — `docs/tasktool-spec.md` §`related` states that `A related B` + `B related A` is the normal state and that acyclicity is meaningless for it. `related: [R6-7, R6-8]` is now set here, so `show` names the triple from all three ends (the incoming half is computed). It is navigation, NOT the constraint: `related` is untyped and cannot say "simultaneity", so the co-design requirement still lives in the traps of all three files, which is what you must read.

⚠ The auto-prune half must respect the `prune_outbox` MIN-cursor contract (the head row is kept so SQLite cannot recycle outbox ids under a held cursor).

⚠ **This changes a MODELED algorithm** — Lean model update plus the full phased gate and fuzz, or a logged gap in `CORRESPONDENCE.md` §7.

⚠ **Decompose every cumulative share before quoting it as a target.** `R6-10`’s headline 59.8% was CUMULATIVE; decomposed it was `_direct_incoming` 28.4% + `_nodes_by_ids` 30.7%, and the realised win came from the two SELECTs, not the headline. `R6-19` is the same trap caught earlier.

## Read first

- [`docs/perf-round6-audit-2026-08.md`](docs/perf-round6-audit-2026-08.md) §`### R6-16` — the entry, **including its verifier corrections**
- the same file, §"Traps the numbers do not carry" — the round-wide traps. Read the section; it is short, and it is the only home for how many there are. (This line used to say "the five", attributed to the tree generator recounting them at generation time. That generator was deleted with `.scratch/tasktool/` on 2026-09-07, so the attribution named a mechanism that could not run — `TK61`, reworded 2026-09-07b. A bare "five" with no attribution would have been worse: that is an unsourced restated count.)
- [`R6_PROFILE_2026-08-17.md`](benchmarks/results/R6_PROFILE_2026-08-17.md) — verdicts, method, and the two honest limits (in-memory SQLite understates statement-count wins; cProfile depresses throughput)
- `src/zanzibar/graphindex/core.py::ReachabilityIndex._add_db_edges_unsafe` — the code
- [`docs/perf-next-round.md`](docs/perf-next-round.md) — the fence and the reopening rule
- `python scripts/task.py show R6` — the parent: round-wide order, traps and the re-run recipe (`python -m benchmarks.profile_r6[_write] --target <t>`, never beside another bench or a pytest run)

## Log

### 2026-08-21

**Migrated by `migrate.py`, and this row is a CORRECTION.** The first migration pass classified every id whose disposition string was not literally `closed` as retired, which wrote this live item into `retired-ids.txt` — an irreversible sink, since `task.py` refuses to re-mint a retired id. Its true disposition (`MOTIVATED, unlanded`) is taken from `docs/perf-round6-audit-2026-08.md`, the audit that owns these ids, not from the `R6` board row’s summary prose (which undercounts the land list by one and overcounts the declines by one). `parent: R6` makes the round a rollup: closing the last child is what reports that `R6` itself can close. **`created` (`2026-08-15`) is RECORDED, not approximated** — it is the date the audit doc that minted these ids states for itself; `moved` is the `R6` board row’s value.

### 2026-08-24b

related-edge sweep (trial finding F1): added `related: [R6-7, R6-8]`, and CORRECTED the second trap. It claimed 'the vocabulary has no mutual edge (lint rejects the cycle)' -- true of `deps`, false of `related`, which docs/tasktool-spec.md defines as untyped, symmetric-ish and deliberately NOT cycle-checked. The co-design requirement still lives in the traps of all three files: `related` navigates, it cannot say 'simultaneity'.

### 2026-09-22b

TWO CORRECTIONS, both verified first-hand 2026-09-22b.

(1) THIS ROW DESCRIBES HALF ITS OWN SURFACE. The row and the audit index name
`src/zanzibar/graphindex/core.py::ReachabilityIndex._add_db_edges_unsafe` as the emit site.
`grep -n "self\._emit(" src/zanzibar/graphindex/core.py` returns SIX: `:550`/`:578`/`:600` inside
`_add_db_edges_unsafe` (which starts `:506`) and `:664`/`:676`/`:696` inside
`::ReachabilityIndex._add_indirect_edges_batch_unsafe` (`:602`), which this row does not
mention anywhere. Line numbers dated 2026-09-22.

(2) THE LEAN COST MAY BE A CREDIT, NOT A DEBIT -- and nobody has asked this in this round.
Emission IS modelled: `CORRESPONDENCE.md:317` maps `_emit`/`_flush_outbox` to
`GraphIndex/Cascade.lean::GraphState.writeLoggedOne`/`::writeLoggedRules` ("delta row per
accepted flip", unconditional), and `:327` maps `DeltaOutbox` to `::pushDelta`/`::nextDeltaId`.
So the audit is right that conditional emission changes the modelled write algorithm. BUT the
verifier requires the gate derive from "schema boolean-ness", and the fragment can ALREADY
state exactly that: `GraphIndex/LeafRules.lean::writeRulesRaw_untaintedSchema` is stated at
hypothesis `forall d in S.defs, isDerived S d.1 = false` -- i.e. "no derived key" -- and proves
the write path collapses under it.

HYPOTHESIS (REASONED, not attempted in Lean): if emission is gated on untainted-ness, then on
an untainted schema the logged and unlogged write paths become provably equal, so the
`writeLoggedRules`/`writeRulesRaw` distinction COLLAPSES for pure-union stores -- retiring a
branch of reasoning rather than adding one. That is the single most valuable experiment in this
round: it converts this row's Lean cost from a debit into a possible credit. Try it BEFORE
sizing the triple.

The co-design trap is unchanged and was re-verified verbatim on this row: "Take all three in
one session, or take none of them." `invariants.py::ParanoiaGuard.before_commit` calls
`verify_outbox_deltas` at FULL tier on ALL schemas, so gating emission without gating that
consumer makes the verifier silently vacuous.

Full audit: docs/r6-sizing-census-2026-09-22.md
- 2026-11-20a (claude-code/claude-opus-5-5): rerank 2026-11-20a: LATER -> SOMEDAY. Perf work: docs/architecture/decision-log.md, section The project goal, 'Rejected: perf as the goal'; the goal is an honest, legible assurance surface (user 2026-09-22c). When perf reopens, its first move is TK-34.
- 2026-12-12a (claude-code/claude-opus-5-5): rerank 2026-12-12a: NEXT on the owner word (DEC-41: "Promote the three"); milestone iteration speed. Profile figures are from 2026-08-17: re-measure on today's tree first (TK-331 profiling).
- 2026-12-22a (claude-code/claude-opus-5-6): Plan for the triple landed 2026-12-22a: docs/r6-triple-plan-2026-12-22.md (ACTIVE-PLAN; nothing built, nothing measured). Verdict: build TK-233/234/238 together, but MEASURE FIRST; thresholds and commands in its section 6 (emission under 3% of suite time and under 10% of graph-write drops TK-238 and its worklist). Repair first: test_paranoia_runs_delta_verifier_per_commit fails on I10, so it never tests the verifier. Lean: log a CORRESPONDENCE.md 7.1 gap plus two small theorems, no model change. Next action: the re-measure, on an idle laptop.
- 2026-12-26a (claude-code/cloud): closed: Obsolete: no write leaves an outbox row any more, the log is removed (TK-404 step 3, DEC-50). Evidence docs/evidence/tk404-step-3-2026-12-31/.
  residual risk: none
